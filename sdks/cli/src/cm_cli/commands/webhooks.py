"""``cm webhooks listen``: forward the org's live events to a local URL, re-signed (specs/26 §4 P18-T04d).

The CLI fetches the caller's derived secret (``GET /v1/webhooks/cli-secret``, ``whsec_cli_...``), tails
``GET /v1/events/stream`` and POSTs every frame's exact JSON text to ``--forward-to`` with the headers a real
delivery carries, signed with that secret (never the org signing secret). One line per forward; a failed POST
is reported and the next event is still forwarded (no retries). When the stream ends (the server closes it
after 4 h, on overflow, or after the SDK gave up reconnecting) the CLI reconnects after
:data:`RECONNECT_DELAY_S`.
"""

from __future__ import annotations

import itertools
import json
from collections.abc import Generator
from dataclasses import dataclass
from typing import Annotated, Any
from urllib.parse import urlsplit

import httpx
import typer
from rich.text import Text

from callmodal import APIConnectionError, CallModal, ServerSentEvent
from callmodal import webhooks as signing
from cm_cli import __version__, clock
from cm_cli.context import client, printer
from cm_cli.errors import CliUsageError, handles_errors
from cm_cli.output import Printer

app = typer.Typer(name="webhooks", help="Work with webhooks locally.", no_args_is_help=True)

RECONNECT_DELAY_S = 2.0
DEFAULT_TIMEOUT_S = 10.0
MS_PER_SECOND = 1000
ALL_EVENTS = "*"
USER_AGENT = f"CallModal-CLI/{__version__}"
SUCCESS_STYLE = "green"
FAILURE_STYLE = "yellow"
ERROR_STYLE = "red"


@dataclass(frozen=True)
class Forwarded:
    """The outcome of one forward: a status code, or the transport error that prevented one."""

    event_id: str
    event_type: str
    status_code: int | None
    error: str | None
    response_ms: int


def check_forward_url(url: str) -> str:
    """``url`` when it is an absolute ``http(s)`` URL with a host; :class:`CliUsageError` otherwise."""
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        msg = f"--forward-to must be an absolute http(s) URL, got {url!r}"
        raise CliUsageError(msg)
    return url


def joined_types(events: list[str] | None) -> str:
    """The ``types`` filter: every ``--events`` value, each possibly comma-separated (default ``*``)."""
    parts = [part.strip() for value in events or [] for part in value.split(",")]
    return ",".join(part for part in parts if part) or ALL_EVENTS


def _decoded(frame: ServerSentEvent) -> dict[str, Any]:
    try:
        body = json.loads(frame.data)
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def identity(frame: ServerSentEvent) -> tuple[str, str]:
    """The event id and type of a frame (from ``id:``/``event:``, else from the JSON body)."""
    body = _decoded(frame)
    event_id = frame.id or str(body.get("id", ""))
    event_type = frame.event if frame.event != "message" else str(body.get("type", "message"))
    return event_id, event_type


def delivery_headers(body: bytes, secret: str, event_id: str, event_type: str) -> dict[str, str]:
    """The headers of a real delivery (specs/19 §11), signed with the CLI secret at the current second."""
    return {
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "X-CM-Event-Id": event_id,
        "X-Event-Id": event_id,
        "X-CM-Event-Type": event_type,
        **signing.sign(body, secret, timestamp=int(clock.now().timestamp())),
    }


def forward(http: httpx.Client, url: str, frame: ServerSentEvent, secret: str) -> Forwarded:
    """POST the frame's exact JSON text to ``url``; a transport error is returned, never raised."""
    event_id, event_type = identity(frame)
    body = frame.data.encode()
    started = clock.monotonic()
    status: int | None = None
    error: str | None = None
    try:
        response = http.post(url, content=body, headers=delivery_headers(body, secret, event_id, event_type))
        status = response.status_code
    except httpx.HTTPError as failure:
        error = f"{type(failure).__name__}: {failure}"
    elapsed = round((clock.monotonic() - started) * MS_PER_SECOND)
    return Forwarded(event_id, event_type, status, error, elapsed)


def forward_line(result: Forwarded) -> Text:
    """``HH:MM:SS  <type>  <event id>  -> <status> (<ms> ms)``: green 2xx, yellow otherwise, red on error."""
    stamp = clock.now().astimezone().strftime("%H:%M:%S")
    prefix = f"{stamp}  {result.event_type}  {result.event_id}  -> "
    if result.status_code is None:
        return Text(f"{prefix}error: {result.error}", style=ERROR_STYLE)
    style = SUCCESS_STYLE if httpx.codes.is_success(result.status_code) else FAILURE_STYLE
    return Text(f"{prefix}{result.status_code} ({result.response_ms} ms)", style=style)


def show(out: Printer, result: Forwarded) -> None:
    """One NDJSON object with ``--json``, a coloured status line otherwise."""
    if out.json_output:
        out.ndjson(
            {
                "event_id": result.event_id,
                "event_type": result.event_type,
                "status_code": result.status_code,
                "error": result.error,
                "response_ms": result.response_ms,
            }
        )
        return
    out.line(forward_line(result))


def frames(sdk: CallModal, types: str, out: Printer) -> Generator[ServerSentEvent]:
    """Every frame of the org stream, reopened after :data:`RECONNECT_DELAY_S` whenever it ends."""
    while True:
        try:
            yield from sdk.webhooks.events(types=types).raw()
        except APIConnectionError as error:
            out.warning(f"event stream lost: {error.message}")
        out.warning(f"Event stream closed; reconnecting in {RECONNECT_DELAY_S:g} s")
        clock.sleep(RECONNECT_DELAY_S)


def relay(
    sdk: CallModal, out: Printer, *, url: str, types: str, timeout: float, max_events: int | None
) -> None:
    """Fetch the CLI secret, announce it, then forward frames until ``max_events`` (forever without it)."""
    secret = sdk.webhooks.cli_secret_get().secret
    typer.echo(f"Ready. Forwarding {types} events to {url}", err=True)
    typer.echo(f"Webhook signing secret: {secret}", err=True)
    source = frames(sdk, types, out)
    with httpx.Client(timeout=timeout, follow_redirects=False) as http:
        try:
            for frame in itertools.islice(source, max_events):
                show(out, forward(http, url, frame, secret))
        finally:
            source.close()


@app.command()
@handles_errors
def listen(
    ctx: typer.Context,
    forward_to: Annotated[
        str,
        typer.Option(
            "--forward-to", help="Local URL to POST every event to, e.g. http://localhost:3000/hooks."
        ),
    ],
    events: Annotated[
        list[str] | None,
        typer.Option(
            "--events", help="Event type globs (repeatable or comma-separated; default every type)."
        ),
    ] = None,
    max_events: Annotated[
        int | None, typer.Option("--max-events", min=1, help="Exit after forwarding this many events.")
    ] = None,
    timeout: Annotated[
        float, typer.Option("--timeout", min=0.1, help="Seconds to wait for the local URL to answer.")
    ] = DEFAULT_TIMEOUT_S,
) -> None:
    """Forward the org's live events to a local URL, signed with your CLI secret (whsec_cli_...)."""
    url = check_forward_url(forward_to)
    types = joined_types(events)
    out = printer(ctx)
    with client(ctx) as sdk:
        try:
            relay(sdk, out, url=url, types=types, timeout=timeout, max_events=max_events)
        except KeyboardInterrupt:
            typer.echo("Stopped.", err=True)
