"""``cm tools …``: list, inspect, create and test custom HTTP tools (specs/26 §4)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Annotated, Any

import typer

from callmodal.models import ToolTestResult
from cm_cli.context import client, printer
from cm_cli.errors import EXIT_API, handles_errors
from cm_cli.inputs import read_json_object
from cm_cli.output import Column, Printer, to_jsonable
from cm_cli.paging import collect_pages, cursor_param

app = typer.Typer(name="tools", help="List, inspect, create and test custom tools.", no_args_is_help=True)

LIST_PAGE_MAX = 100
MAX_LIST = 1000

LIST_COLUMNS = (
    Column("Tool id", "tool_id"),
    Column("Name", "name"),
    Column("Method", "method"),
    Column("URL", "url"),
    Column("Updated", "updated_at"),
)

TOOL_FIELDS = (
    Column("Tool id", "tool_id"),
    Column("Name", "name"),
    Column("Description", "description"),
    Column("Method", "method"),
    Column("URL", "url"),
    Column("Timeout (ms)", "timeout_ms"),
    Column("Retries", "retries"),
    Column("Speech", "speech"),
    Column("Input schema", "input_schema"),
)


def json_file(value: str, option: str) -> dict[str, Any]:
    """A JSON object read from a file path (``@path`` works too)."""
    return read_json_object(value if value.startswith("@") else f"@{value}", option)


def pretty(data: Any) -> str:
    """Indented JSON of an API value."""
    return json.dumps(to_jsonable(data), indent=2, sort_keys=True, ensure_ascii=False)


def report_test(out: Printer, result: ToolTestResult) -> None:
    """Status, duration, error, extracted values and the response body."""
    status = f"HTTP {result.status_code}" if result.status_code is not None else "No HTTP response"
    out.message(
        f"{status} in {result.duration_ms} ms" + (" (response truncated)" if result.truncated else "")
    )
    if result.error:
        out.message(f"Error: {result.error}", style="red")
    out.message(f"Extracted: {pretty(result.extracted)}")
    out.message(f"Response: {pretty(result.response)}")


@app.command("list")
@handles_errors
def list_tools(
    ctx: typer.Context,
    search: Annotated[str | None, typer.Option("--search", help="Name contains this text.")] = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=MAX_LIST, help="Tools to show.")] = 100,
) -> None:
    """List tools, newest first."""
    filters: dict[str, Any] = {"search": search} if search else {}
    with client(ctx) as sdk:

        def fetch(cursor: str | None) -> tuple[Sequence[Any], str | None]:
            page = sdk.tools.list(limit=min(limit, LIST_PAGE_MAX), **filters, **cursor_param(cursor))
            return page.tools, page.next_cursor

        rows = collect_pages(fetch, limit)
    printer(ctx).table(rows, LIST_COLUMNS, title="Tools")


@app.command()
@handles_errors
def get(ctx: typer.Context, tool_id: Annotated[str, typer.Argument(help="Tool id (TL-…).")]) -> None:
    """Show one tool."""
    with client(ctx) as sdk:
        envelope = sdk.tools.get(tool_id)
    printer(ctx).record(envelope.tool, TOOL_FIELDS, raw=envelope, title=f"Tool {envelope.tool.tool_id}")


@app.command()
@handles_errors
def create(
    ctx: typer.Context,
    file: Annotated[str, typer.Option("--file", help="JSON file of the tool definition.")],
) -> None:
    """Create a tool from a JSON definition."""
    definition = json_file(file, "--file")
    with client(ctx) as sdk:
        created = sdk.tools.create(**definition)
    out = printer(ctx)
    if out.json_output:
        out.json(created)
        return
    out.message(f"Created tool {created.tool_id} ({created.tool.name})")


@app.command()
@handles_errors
def test(
    ctx: typer.Context,
    tool_id: Annotated[str, typer.Argument(help="Tool id (TL-…).")],
    input_json: Annotated[
        str | None, typer.Option("--input", help="The tool input: a JSON object, or @file.")
    ] = None,
    variables_json: Annotated[
        str | None, typer.Option("--variables", help="Call variables: a JSON object, or @file.")
    ] = None,
) -> None:
    """Call the tool once with sample input; exit code 1 when the call failed."""
    body: dict[str, Any] = {}
    if input_json is not None:
        body["input"] = read_json_object(input_json, "--input")
    if variables_json is not None:
        body["variables"] = read_json_object(variables_json, "--variables")
    with client(ctx) as sdk:
        result = sdk.tools.test(tool_id, **body)
    out = printer(ctx)
    if out.json_output:
        out.json(result)
    else:
        report_test(out, result)
    if result.error:
        raise typer.Exit(EXIT_API)
