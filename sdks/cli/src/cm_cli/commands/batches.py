"""``cm batches …``: create from a CSV, follow, list, inspect, stop, read the logs (specs/26 §4)."""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer

from callmodal import CallModal
from callmodal.models import BatchCreateResponse, BatchDetailResponse
from cm_cli import clock
from cm_cli.confirm import confirm_spending, count_recipients
from cm_cli.context import client, printer
from cm_cli.errors import EXIT_API, CliUsageError, handles_errors
from cm_cli.inputs import nest_dotted, parse_instant, parse_pairs, read_json_object
from cm_cli.output import Column, Printer, to_jsonable
from cm_cli.paging import collect_pages, cursor_param

app = typer.Typer(name="batches", help="Create, follow, list and stop batch campaigns.", no_args_is_help=True)

# Mirror of cm_domain.batch_outcomes.BATCH_TERMINAL_STATUSES (the CLI only depends on the SDK).
TERMINAL = ("completed", "stopped", "failed")
DEFAULT_POLL_SECONDS = 5.0
LIST_PAGE_MAX = 500
LOGS_PAGE_MAX = 1000
MAX_LIST = 1000
MAX_LOGS = 100_000

BATCH_FIELDS = (
    Column("Batch id", "batch_id"),
    Column("Label", "label"),
    Column("Status", "status"),
    Column("Total", "calls_total"),
    Column("Dispatched", "calls_dispatched"),
    Column("Completed", "calls_completed"),
    Column("Successful", "calls_successful"),
    Column("Failed", "calls_failed"),
    Column("Created", "created_at"),
    Column("Started", "started_at"),
    Column("Finished", "completed_at"),
    Column("Failure", "failure_reason"),
    Column("Schedule", "schedule"),
    Column("Status webhook", "status_webhook"),
    Column("Answered", "analysis.answered"),
    Column("Voicemail", "analysis.voicemail"),
    Column("No answer", "analysis.no_answer"),
    Column("Avg length (min)", "analysis.avg_call_length"),
    Column("Total cost ($)", "analysis.total_cost"),
    Column("Dispositions", "analysis.dispositions"),
)

LIST_COLUMNS = (
    Column("Batch id", "batch_id"),
    Column("Label", "label"),
    Column("Status", "status"),
    Column("Total", "calls_total"),
    Column("Completed", "calls_completed"),
    Column("Failed", "calls_failed"),
    Column("Created", "created_at"),
)

LOG_COLUMNS = (
    Column("Ordinal", "ordinal"),
    Column("Phone", "phone_number"),
    Column("Status", "status"),
    Column("Attempts", "attempts"),
    Column("Call id", "call_id"),
    Column("Last call status", "last_call_status"),
    Column("Answered by", "answered_by"),
    Column("Disposition", "disposition_tag"),
)

SKIP_COLUMNS = (Column("Skip reason", "reason"), Column("Items", "count"))


class ItemStatus(StrEnum):
    """Batch item statuses the logs can filter on."""

    pending = "pending"
    skipped = "skipped"
    dispatched = "dispatched"
    completed = "completed"
    failed = "failed"
    canceled = "canceled"


def column_mapping(maps: Sequence[str]) -> dict[str, Any]:
    """The CSV ``mapping`` of ``--map field=Column`` items (dotted fields nest); needs ``phone_number``."""
    mapping = nest_dotted(parse_pairs(maps, "--map"))
    if not isinstance(mapping.get("phone_number"), str):
        msg = "--map must name the phone number column: --map phone_number=<column>"
        raise CliUsageError(msg)
    return mapping


def schedule_body(start_at: str | None, timezone: str | None) -> dict[str, Any] | None:
    """The batch ``schedule`` of ``--start-at`` / ``--timezone``; None when neither is given."""
    schedule: dict[str, Any] = {}
    if start_at is not None:
        schedule["start_at"] = parse_instant(start_at, "--start-at").isoformat()
    if timezone is not None:
        schedule["timezone"] = timezone
    return schedule or None


def create_body(
    maps: Sequence[str],
    *,
    global_json: str | None = None,
    label: str | None = None,
    start_at: str | None = None,
    timezone: str | None = None,
    status_webhook: str | None = None,
    test_mode: bool = False,
) -> dict[str, Any]:
    """The ``POST /v2/batches/csv`` form fields (besides the file) of the ``cm batches create`` options."""
    optional: dict[str, Any] = {
        "global_": read_json_object(global_json, "--global") if global_json is not None else None,
        "label": label,
        "schedule": schedule_body(start_at, timezone),
        "status_webhook": status_webhook,
        "test_mode": True if test_mode else None,
    }
    body: dict[str, Any] = {"mapping": column_mapping(maps)}
    body.update({key: value for key, value in optional.items() if value is not None})
    return body


def create_question(csv_file: Path, body: dict[str, Any]) -> str:
    """What ``cm batches create`` asks before it uploads: how many people it calls, and from when."""
    count = count_recipients(csv_file, body["mapping"]["phone_number"])
    people = "1 recipient" if count == 1 else f"{count} recipients"
    start_at = body.get("schedule", {}).get("start_at")
    start = f" starting {start_at}" if start_at is not None else ""
    return f"Call {people} from {csv_file}{start}? This places real phone calls, billed to your balance."


def progress_line(batch: BatchDetailResponse) -> str:
    """``<status>: <completed>/<total> completed, <failed> failed``."""
    status = to_jsonable(batch.status)
    return f"{status}: {batch.calls_completed}/{batch.calls_total} completed, {batch.calls_failed} failed"


def wait_for_batch(sdk: CallModal, batch_id: str, interval: float, out: Printer) -> BatchDetailResponse:
    """Poll the batch every ``interval`` seconds until it ends, printing progress when the counters change."""
    shown: str | None = None
    while True:
        batch = sdk.batches.get(batch_id)
        line = progress_line(batch)
        if line != shown:
            out.message(line)
            shown = line
        if to_jsonable(batch.status) in TERMINAL:
            return batch
        clock.sleep(interval)


def show_batch(out: Printer, batch: BatchDetailResponse) -> None:
    """The batch's settings, counters and analysis (``--json``: the response)."""
    out.record(batch, BATCH_FIELDS, title=f"Batch {batch.batch_id}")


def report_created(out: Printer, created: BatchCreateResponse) -> None:
    """The new batch's id, size and skipped items (``--json``: the response)."""
    if out.json_output:
        out.json(created)
        return
    validation = created.validation
    out.message(
        f"Batch created: {created.batch_id} ({created.calls_total} calls, {validation.skipped} skipped)"
    )
    reasons = getattr(validation, "skip_reasons", None) or {}
    if reasons:
        out.table([{"reason": key, "count": value} for key, value in reasons.items()], SKIP_COLUMNS)


@app.command()
@handles_errors
def create(
    ctx: typer.Context,
    csv_file: Annotated[
        Path, typer.Option("--csv", exists=True, dir_okay=False, readable=True, help="CSV file of the calls.")
    ],
    maps: Annotated[
        list[str],
        typer.Option("--map", help="field=Column (repeatable; dotted fields nest, e.g. request_data.name)."),
    ],
    global_json: Annotated[
        str | None, typer.Option("--global", help="Send Call parameters shared by every row: JSON or @file.")
    ] = None,
    label: Annotated[str | None, typer.Option("--label", help="Batch label.")] = None,
    start_at: Annotated[str | None, typer.Option("--start-at", help="Start time (ISO 8601).")] = None,
    timezone: Annotated[str | None, typer.Option("--timezone", help="Schedule time zone (IANA).")] = None,
    status_webhook: Annotated[
        str | None, typer.Option("--status-webhook", help="Batch status webhook URL.")
    ] = None,
    test_mode: Annotated[
        bool, typer.Option("--test-mode", help="Validate every row without dialing.")
    ] = False,
    wait: Annotated[bool, typer.Option("--wait", help="Poll until the batch ends.")] = False,
    poll_interval: Annotated[
        float, typer.Option("--poll-interval", min=1.0, help="Seconds between polls with --wait.")
    ] = DEFAULT_POLL_SECONDS,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Do not ask for confirmation.")] = False,
) -> None:
    """Create a batch from a CSV file (real, billed phone calls); asks first unless --yes or --test-mode."""
    body = create_body(
        maps,
        global_json=global_json,
        label=label,
        start_at=start_at,
        timezone=timezone,
        status_webhook=status_webhook,
        test_mode=test_mode,
    )
    out = printer(ctx)
    with client(ctx) as sdk:
        if not (yes or test_mode):
            confirm_spending(create_question(csv_file, body), yes=False)
        created = sdk.batches.csv(csv_file, **body)
        if not wait:
            report_created(out, created)
            return
        out.message(f"Batch created: {created.batch_id}")
        batch = wait_for_batch(sdk, str(created.batch_id), poll_interval, out)
    show_batch(out, batch)
    if to_jsonable(batch.status) == "failed":
        raise typer.Exit(EXIT_API)


@app.command("list")
@handles_errors
def list_batches(
    ctx: typer.Context,
    limit: Annotated[int, typer.Option("--limit", min=1, max=MAX_LIST, help="Batches to show.")] = 20,
) -> None:
    """List batches, newest first."""
    with client(ctx) as sdk:

        def fetch(cursor: str | None) -> tuple[Sequence[Any], str | None]:
            page = sdk.batches.list(take=min(limit, LIST_PAGE_MAX), **cursor_param(cursor))
            return page.batches, page.next_cursor

        rows = collect_pages(fetch, limit)
    printer(ctx).table(rows, LIST_COLUMNS, title="Batches")


@app.command()
@handles_errors
def get(ctx: typer.Context, batch_id: Annotated[str, typer.Argument(help="Batch id.")]) -> None:
    """Show one batch with its counters and analysis."""
    with client(ctx) as sdk:
        batch = sdk.batches.get(batch_id)
    show_batch(printer(ctx), batch)


@app.command()
@handles_errors
def stop(
    ctx: typer.Context,
    batch_id: Annotated[str, typer.Argument(help="Batch id.")],
    hangup_active: Annotated[
        bool, typer.Option("--hangup-active", help="Also hang up the calls in progress.")
    ] = False,
) -> None:
    """Stop a batch: pending items are canceled; calls in progress finish unless --hangup-active."""
    body: dict[str, Any] = {"hangup_active": True} if hangup_active else {}
    with client(ctx) as sdk:
        stopped = sdk.batches.stop(batch_id, **body)
    out = printer(ctx)
    if out.json_output:
        out.json(stopped)
        return
    out.message(stopped.message or f"Batch {stopped.batch_id} stopped.")


@app.command()
@handles_errors
def logs(
    ctx: typer.Context,
    batch_id: Annotated[str, typer.Argument(help="Batch id.")],
    status: Annotated[ItemStatus | None, typer.Option("--status", help="Only items in this status.")] = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=MAX_LOGS, help="Items to show.")] = 50,
) -> None:
    """The batch's items in ordinal order with their last call."""
    filters: dict[str, Any] = {"status": status.value} if status else {}
    with client(ctx) as sdk:

        def fetch(cursor: str | None) -> tuple[Sequence[Any], str | None]:
            page = sdk.batches.logs(
                batch_id, limit=min(limit, LOGS_PAGE_MAX), **filters, **cursor_param(cursor)
            )
            return page.logs, page.next_cursor

        rows = collect_pages(fetch, limit)
    printer(ctx).table(rows, LOG_COLUMNS, title=f"Batch {batch_id} logs")
