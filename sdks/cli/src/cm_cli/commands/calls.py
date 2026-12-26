"""``cm calls …``: send, list, inspect, stop, watch and download calls (specs/26 §4)."""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import httpx
import typer

from callmodal import CallModal, SyncCallList
from callmodal.models import CallListItem, CallObject, RecordingResponse, SendCallResponse, Transcript
from cm_cli.confirm import confirm_spending
from cm_cli.context import client, printer
from cm_cli.errors import CliRuntimeError, handles_errors
from cm_cli.events import follow, printing
from cm_cli.files import check_target
from cm_cli.inputs import parse_pairs, read_json_object, read_text_arg, runner_fields
from cm_cli.output import Column, Printer, to_jsonable

app = typer.Typer(name="calls", help="Send, list, inspect, watch and download calls.", no_args_is_help=True)

MAX_LIST = 1000
DOWNLOAD_TIMEOUT = 60.0
MS_PER_SECOND = 1000
SECONDS_PER_MINUTE = 60

CALL_FIELDS = (
    Column("Call id", "call_id"),
    Column("Status", "status"),
    Column("Direction", "direction"),
    Column("To", "to"),
    Column("From", "from_"),
    Column("Answered by", "answered_by"),
    Column("Length (min)", "call_length"),
    Column("Price ($)", "price"),
    Column("Ended by", "call_ended_by"),
    Column("End reason", "end_reason"),
    Column("Disposition", "disposition_tag"),
    Column("Created", "created_at"),
    Column("Started", "started_at"),
    Column("Ended", "end_at"),
    Column("Summary", "summary"),
    Column("Recording", "recording_url"),
)

LIST_COLUMNS = (
    Column("Call id", "call_id"),
    Column("Created", "created_at"),
    Column("Direction", "direction"),
    Column("To", "to"),
    Column("From", "from_"),
    Column("Status", "status"),
    Column("Answered by", "answered_by"),
    Column("Length (min)", "call_length"),
    Column("Price ($)", "price"),
)

SPEAKERS = {"user": "User", "assistant": "Assistant", "agent-action": "Action", "human_agent": "Human agent"}


class Direction(StrEnum):
    """Call directions the list can filter on."""

    outbound = "outbound"
    inbound = "inbound"
    web = "web"


class AnsweredBy(StrEnum):
    """Answering-machine detection outcomes the list can filter on."""

    human = "human"
    voicemail = "voicemail"
    ivr = "ivr"
    unknown = "unknown"
    no_answer = "no-answer"
    fax = "fax"


class Channel(StrEnum):
    """Recording channels."""

    mixed = "mixed"
    caller = "caller"
    agent = "agent"


def request_data(data: Sequence[str], data_json: str | None) -> dict[str, Any] | None:
    """``--data-json`` (an object) updated by the ``--data k=v`` pairs; None when neither is given."""
    if not data and data_json is None:
        return None
    merged = read_json_object(data_json, "--data-json") if data_json is not None else {}
    merged.update(parse_pairs(data, "--data"))
    return merged


def send_body(
    to: str,
    *,
    from_number: str | None = None,
    pathway: str | None = None,
    persona: str | None = None,
    agent: str | None = None,
    task: str | None = None,
    voice: str | None = None,
    first_sentence: str | None = None,
    record: bool | None = None,
    max_duration: float | None = None,
    webhook: str | None = None,
    data: Sequence[str] = (),
    data_json: str | None = None,
    metadata: Sequence[str] = (),
) -> dict[str, Any]:
    """The Send Call body of the ``cm calls send`` options; options left out are not sent."""
    optional: dict[str, Any] = {
        "from_": from_number,
        "task": read_text_arg(task, "--task") if task is not None else None,
        "voice": voice,
        "first_sentence": first_sentence,
        "record": record,
        "max_duration": max_duration,
        "webhook": webhook,
        "request_data": request_data(data, data_json),
        "metadata": parse_pairs(metadata, "--metadata") if metadata else None,
    }
    body: dict[str, Any] = {"phone_number": to}
    body.update(runner_fields(pathway, "--pathway", "pathway", numeric=True))
    body.update(runner_fields(persona, "--persona", "persona", numeric=True))
    body.update(runner_fields(agent, "--agent", "agent", numeric=False))
    body.update({key: value for key, value in optional.items() if value is not None})
    return body


def send_question(to: str, from_number: str | None) -> str:
    """What ``cm calls send`` asks before it calls."""
    caller = f" from {from_number}" if from_number is not None else ""
    return f"Call {to}{caller}? This places a real phone call, billed to your balance."


def show_call(out: Printer, call: CallObject) -> None:
    """The call's summary fields (``--json``: the whole Call Object)."""
    out.record(call, CALL_FIELDS, title=f"Call {call.call_id}")


def format_transcript(turns: Sequence[Transcript]) -> list[str]:
    """``[mm:ss] Speaker: text`` per turn, with ``(interrupted)`` after cut-off turns."""
    lines = []
    for turn in turns:
        minutes, seconds = divmod(turn.start_ms // MS_PER_SECOND, SECONDS_PER_MINUTE)
        role = str(to_jsonable(turn.user))
        suffix = " (interrupted)" if turn.interrupted else ""
        lines.append(f"[{minutes:02d}:{seconds:02d}] {SPEAKERS.get(role, role)}: {turn.text}{suffix}")
    return lines


def report_sent(out: Printer, sent: SendCallResponse) -> None:
    """The queued call's id (``--json``: the response)."""
    if out.json_output:
        out.json(sent)
        return
    out.message(f"Call queued: {sent.call_id}")
    if sent.scheduled_for is not None:
        out.message(f"Scheduled for {sent.scheduled_for.isoformat()}")


def wait_for_call(sdk: CallModal, out: Printer, call_id: str) -> None:
    """Tail the call's events until ``call.completed``, then print the call (``--json``: only the call)."""
    out.message(f"Waiting for call {call_id} to complete…")
    show = None if out.json_output else printing(out)  # --json keeps stdout for the final Call Object
    if not follow(sdk.calls.events(call_id), show, until_completed=True):
        out.warning("the event stream ended before the call completed")
    show_call(out, sdk.calls.get(call_id))


@app.command()
@handles_errors
def send(
    ctx: typer.Context,
    to: Annotated[str, typer.Option("--to", help="Number to call (E.164).")],
    from_number: Annotated[str | None, typer.Option("--from", help="Caller id (E.164).")] = None,
    pathway: Annotated[str | None, typer.Option("--pathway", help="Pathway ID[@version|label].")] = None,
    persona: Annotated[str | None, typer.Option("--persona", help="Persona ID[@version|label].")] = None,
    agent: Annotated[str | None, typer.Option("--agent", help="Agent ID[@version].")] = None,
    task: Annotated[str | None, typer.Option("--task", help="Task prompt, or @file to read it.")] = None,
    voice: Annotated[str | None, typer.Option("--voice", help="Voice name or id.")] = None,
    first_sentence: Annotated[str | None, typer.Option("--first-sentence", help="Opening line.")] = None,
    record: Annotated[bool | None, typer.Option("--record/--no-record", help="Record the call.")] = None,
    max_duration: Annotated[
        float | None, typer.Option("--max-duration", help="Maximum length in minutes.")
    ] = None,
    webhook: Annotated[str | None, typer.Option("--webhook", help="Post-call webhook URL.")] = None,
    data: Annotated[
        list[str] | None, typer.Option("--data", help="request_data entry key=value (repeatable).")
    ] = None,
    data_json: Annotated[
        str | None, typer.Option("--data-json", help="request_data as a JSON object, or @file.")
    ] = None,
    metadata: Annotated[
        list[str] | None, typer.Option("--metadata", help="metadata entry key=value (repeatable).")
    ] = None,
    wait: Annotated[bool, typer.Option("--wait", help="Tail live events until the call completes.")] = False,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Do not ask for confirmation.")] = False,
) -> None:
    """Send an outbound call (a real, billed phone call); asks first unless --yes."""
    body = send_body(
        to,
        from_number=from_number,
        pathway=pathway,
        persona=persona,
        agent=agent,
        task=task,
        voice=voice,
        first_sentence=first_sentence,
        record=record,
        max_duration=max_duration,
        webhook=webhook,
        data=data or (),
        data_json=data_json,
        metadata=metadata or (),
    )
    out = printer(ctx)
    with client(ctx) as sdk:
        confirm_spending(send_question(to, from_number), yes=yes)
        sent = sdk.calls.send(**body)
        if not wait:
            report_sent(out, sent)
            return
        out.message(f"Call queued: {sent.call_id}")
        wait_for_call(sdk, out, str(sent.call_id))


def collect_calls(listing: SyncCallList, limit: int) -> tuple[list[CallListItem], int | None]:
    """At most ``limit`` calls across pages, and the first page's ``total_count``."""
    rows: list[CallListItem] = []
    total: int | None = None
    for index, page in enumerate(listing.iter_pages()):
        if index == 0:
            total = page.total_count
        rows.extend(page.calls[: limit - len(rows)])
        if len(rows) >= limit:
            break
    return rows, total


@app.command("list")
@handles_errors
def list_calls(
    ctx: typer.Context,
    status: Annotated[str | None, typer.Option("--status", help="Call status (e.g. completed).")] = None,
    to: Annotated[str | None, typer.Option("--to", help="Callee number (E.164).")] = None,
    from_number: Annotated[str | None, typer.Option("--from", help="Caller id (E.164).")] = None,
    direction: Annotated[Direction | None, typer.Option("--direction", help="Call direction.")] = None,
    batch: Annotated[str | None, typer.Option("--batch", help="Batch id.")] = None,
    pathway: Annotated[str | None, typer.Option("--pathway", help="Pathway id.")] = None,
    start_date: Annotated[
        str | None, typer.Option("--start-date", help="Created on or after (date).")
    ] = None,
    end_date: Annotated[str | None, typer.Option("--end-date", help="Created on or before (date).")] = None,
    answered_by: Annotated[
        AnsweredBy | None, typer.Option("--answered-by", help="Answering-machine detection outcome.")
    ] = None,
    query: Annotated[str | None, typer.Option("--q", help="Search text.")] = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=MAX_LIST, help="Calls to show.")] = 20,
) -> None:
    """List calls, newest first."""
    filters = {
        "status": status,
        "to": to,
        "from_": from_number,
        "direction": direction.value if direction else None,
        "batch_id": batch,
        "pathway_id": pathway,
        "start_date": start_date,
        "end_date": end_date,
        "answered_by": answered_by.value if answered_by else None,
        "q": query,
    }
    with client(ctx) as sdk:
        listing = sdk.calls.list(
            limit=limit, **{key: value for key, value in filters.items() if value is not None}
        )
        rows, total = collect_calls(listing, limit)
    out = printer(ctx)
    out.table(rows, LIST_COLUMNS, title="Calls")
    if not out.json_output:
        out.message(f"Showing {len(rows)} of {total}" if total is not None else f"Showing {len(rows)} calls")


@app.command()
@handles_errors
def get(
    ctx: typer.Context,
    call_id: Annotated[str, typer.Argument(help="Call id.")],
    transcript: Annotated[bool, typer.Option("--transcript", help="Also print the transcript.")] = False,
) -> None:
    """Show one call (with --json: the whole Call Object, transcript included)."""
    with client(ctx) as sdk:
        call = sdk.calls.get(call_id)
    out = printer(ctx)
    show_call(out, call)
    if transcript and not out.json_output:
        for line in format_transcript(call.transcripts):
            out.message(line)


@app.command()
@handles_errors
def stop(ctx: typer.Context, call_id: Annotated[str, typer.Argument(help="Call id.")]) -> None:
    """Hang up a call."""
    with client(ctx) as sdk:
        stopped = sdk.calls.stop(call_id)
    out = printer(ctx)
    if out.json_output:
        out.json(stopped)
        return
    out.message(stopped.message)


@app.command()
@handles_errors
def watch(
    ctx: typer.Context,
    call_id: Annotated[str, typer.Argument(help="Call id.")],
    from_seq: Annotated[
        int | None, typer.Option("--from-seq", min=0, help="Resume after this event seq.")
    ] = None,
) -> None:
    """Tail a call's live events until the server closes the stream (--json: one JSON object per line)."""
    out = printer(ctx)
    last_event_id = str(from_seq) if from_seq is not None else None
    with client(ctx) as sdk:
        try:
            follow(
                sdk.calls.events(call_id, last_event_id=last_event_id), printing(out), until_completed=False
            )
        except KeyboardInterrupt:
            typer.echo("Stopped watching.", err=True)


def default_recording_path(call_id: str, channel: Channel) -> Path:
    """``<call_id>.wav`` for the mixed recording, ``<call_id>-<channel>.wav`` for one side."""
    suffix = "" if channel is Channel.mixed else f"-{channel.value}"
    return Path(Path(f"{call_id}{suffix}.wav").name)


def check_download(response: httpx.Response) -> None:
    """A storage answer other than 2xx fails the download."""
    if not response.is_success:
        msg = f"recording download failed (HTTP {response.status_code})"
        raise CliRuntimeError(msg)


def download(url: str, target: Path) -> int:
    """Stream ``url`` into ``target`` through ``<target>.part`` (no API key: the URL is presigned)."""
    partial = target.with_name(f"{target.name}.part")
    try:
        with httpx.stream("GET", url, timeout=DOWNLOAD_TIMEOUT, follow_redirects=True) as response:
            check_download(response)
            size = 0
            with partial.open("wb") as sink:
                for chunk in response.iter_bytes():
                    sink.write(chunk)
                    size += len(chunk)
        partial.replace(target)
    except httpx.HTTPError as error:
        partial.unlink(missing_ok=True)
        msg = f"recording download failed: {error}"
        raise CliRuntimeError(msg) from error
    except OSError as error:
        partial.unlink(missing_ok=True)
        msg = f"cannot write {target}: {error.strerror or error}"
        raise CliRuntimeError(msg) from error
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    return size


def report_saved(out: Printer, target: Path, size: int, link: RecordingResponse) -> None:
    """Where the recording went (``--json``: path, size, link expiry, duration)."""
    if out.json_output:
        out.json(
            {
                "path": str(target),
                "bytes": size,
                "url_expires_at": link.expires_at,
                "duration_ms": link.duration_ms,
            }
        )
        return
    duration = f", {link.duration_ms / MS_PER_SECOND:g}s" if link.duration_ms is not None else ""
    out.message(f"Saved {target} ({size} bytes{duration})")


@app.command()
@handles_errors
def recording(
    ctx: typer.Context,
    call_id: Annotated[str, typer.Argument(help="Call id.")],
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="File to write (default: <call_id>.wav).")
    ] = None,
    channel: Annotated[Channel, typer.Option("--channel", help="Audio channel(s).")] = Channel.mixed,
    force: Annotated[bool, typer.Option("--force", help="Overwrite an existing file.")] = False,
) -> None:
    """Download a call's recording (WAV)."""
    target = output or default_recording_path(call_id, channel)
    check_target(target, force=force)
    with client(ctx) as sdk:
        link = sdk.calls.recording(call_id, format="json", channel=channel.value)
    size = download(link.url, target)
    report_saved(printer(ctx), target, size, link)
