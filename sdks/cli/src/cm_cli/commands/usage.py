"""``cm usage``: metered usage per UTC day and/or meter (specs/26 §4; GET /v1/usage)."""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import StrEnum
from typing import Annotated

import typer

from cm_cli import clock
from cm_cli.context import client, printer
from cm_cli.errors import CliUsageError, handles_errors
from cm_cli.inputs import parse_instant
from cm_cli.output import Column

DEFAULT_WINDOW = timedelta(days=30)
MAX_WINDOW = timedelta(days=92)

USAGE_COLUMNS = (
    Column("Day", "day"),
    Column("Meter", "meter"),
    Column("Quantity", "quantity"),
    Column("Amount ($)", "amount"),
)


class GroupBy(StrEnum):
    """How usage rows are grouped (the API's ``group_by``)."""

    day = "day"
    meter = "meter"
    day_meter = "day,meter"


def window(start: str | None, end: str | None) -> tuple[datetime, datetime]:
    """The ``[from, to)`` window: ``to`` defaults to now, ``from`` to 30 days before ``to``."""
    to = parse_instant(end, "--to") if end else clock.now()
    since = parse_instant(start, "--from") if start else to - DEFAULT_WINDOW
    if since >= to:
        msg = "--from must be before --to"
        raise CliUsageError(msg)
    if to - since > MAX_WINDOW:
        msg = "the window is at most 92 days"
        raise CliUsageError(msg)
    return since, to


@handles_errors
def usage(
    ctx: typer.Context,
    start: Annotated[
        str | None, typer.Option("--from", help="Window start (ISO 8601; default: 30 days before --to).")
    ] = None,
    end: Annotated[
        str | None, typer.Option("--to", help="Window end, exclusive (ISO 8601; default: now).")
    ] = None,
    by: Annotated[GroupBy, typer.Option("--by", help="Group rows by day, meter, or both.")] = GroupBy.day,
    meter: Annotated[
        str | None, typer.Option("--meter", help="Only this meter (e.g. tts_characters).")
    ] = None,
) -> None:
    """Show metered usage (quantity and price) per UTC day and/or meter."""
    since, to = window(start, end)
    with client(ctx) as sdk:
        view = sdk.usage.get(from_=since.isoformat(), to=to.isoformat(), group_by=by.value, meter=meter)
    out = printer(ctx)
    if out.json_output:
        out.json(view)
        return
    out.table(view.rows, USAGE_COLUMNS, title=f"Usage {since.isoformat()} to {to.isoformat()}")
    out.message(f"Total: ${view.totals.amount}")
