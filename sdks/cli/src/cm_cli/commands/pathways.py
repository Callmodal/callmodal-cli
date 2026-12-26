"""``cm pathways …``: list, inspect, pull/push JSON, publish, chat with and test pathways (specs/26 §4)."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.text import Text

from callmodal import CallModal, CallModalError
from callmodal.models import ChatCreated, ChatReply, Imported, PathwayDetail, RunDetail, ValidationView
from cm_cli import clock
from cm_cli.context import client, printer
from cm_cli.errors import EXIT_API, CliRuntimeError, CliUsageError, handles_errors
from cm_cli.files import check_target, write_text_atomic
from cm_cli.inputs import parse_pairs, read_json_object, version_value
from cm_cli.output import Column, Printer, to_jsonable
from cm_cli.paging import collect_pages, cursor_param

app = typer.Typer(
    name="pathways", help="List, pull, push, publish, chat with and test pathways.", no_args_is_help=True
)
tests_app = typer.Typer(name="tests", help="Run a pathway's unit tests.", no_args_is_help=True)
app.add_typer(tests_app)

LIST_PAGE_MAX = 100
MAX_LIST = 1000
DEFAULT_POLL_SECONDS = 2.0
DEFAULT_TIMEOUT_SECONDS = 1800.0
RUN_TERMINAL = ("passed", "failed", "error")
UPDATE_KEYS = ("name", "description", "nodes", "edges", "global_config")
RESULT_LABELS = {"passed": "PASS", "failed": "FAIL", "error": "ERROR"}
RESULT_STYLES = {"PASS": "green", "FAIL": "red", "ERROR": "red"}
EXIT_COMMANDS = ("/exit", "/quit")
RESET_COMMAND = "/reset"

LIST_COLUMNS = (
    Column("Pathway id", "pathway_id"),
    Column("Name", "name"),
    Column("Draft", "draft_version"),
    Column("Production", "production_version"),
    Column("Staging", "staging_version"),
    Column("Nodes", "node_count"),
    Column("Updated", "updated_at"),
)

DETAIL_FIELDS = (
    Column("Pathway id", "pathway_id"),
    Column("Name", "name"),
    Column("Description", "description"),
    Column("Version", "version_number"),
    Column("Version status", "version_status"),
    Column("Production", "production_version"),
    Column("Staging", "staging_version"),
    Column("Graph hash", "graph_hash"),
    Column("Nodes", "node_count"),
    Column("Edges", "edge_count"),
    Column("Updated", "updated_at"),
)


class Environment(StrEnum):
    """The environments a published version is pinned to."""

    production = "production"
    staging = "staging"


def version_params(version: str | None) -> dict[str, Any]:
    """``{"version": …}`` when ``--version`` is given (a number, ``draft``, ``production`` or ``staging``)."""
    return {"version": version} if version is not None else {}


def detail_summary(detail: PathwayDetail) -> dict[str, Any]:
    """The fields ``pathways get`` shows, node and edge counts included."""
    summary: dict[str, Any] = to_jsonable(detail)
    summary.update(node_count=len(detail.nodes), edge_count=len(detail.edges))
    return summary


def canonical_json(document: Mapping[str, Any]) -> str:
    """The export as stable JSON: sorted keys, 2-space indent, no ``exported_at``, a final newline."""
    kept = {key: value for key, value in document.items() if key != "exported_at"}
    return json.dumps(kept, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def read_graph(source: Path) -> dict[str, Any]:
    """A pathway JSON file: an object with ``nodes`` and ``edges`` lists."""
    document = read_json_object(f"@{source}", str(source))
    if not isinstance(document.get("nodes"), list) or not isinstance(document.get("edges"), list):
        msg = f"{source} must hold a pathway object with `nodes` and `edges` lists"
        raise CliUsageError(msg)
    return document


def issue_line(kind: str, issue: Mapping[str, Any]) -> str:
    """``<kind> <code>: <message> (node <id>)`` of one validation issue."""
    where = ""
    if issue.get("node_id"):
        where = f" (node {issue['node_id']})"
    elif issue.get("edge_id"):
        where = f" (edge {issue['edge_id']})"
    return f"{kind} {issue.get('code', 'UNKNOWN')}: {issue.get('message', '')}{where}"


def report_validation(out: Printer, view: ValidationView) -> None:
    """``valid`` or the number of errors, then one line per error (red) and warning (yellow)."""
    if view.valid and not view.warnings:
        out.message("Validation: valid")
        return
    head = "valid" if view.valid else f"{len(view.errors)} error(s)"
    out.message(f"Validation: {head}, {len(view.warnings)} warning(s)")
    for error in view.errors:
        out.message(issue_line("error", error), style="red")
    for warning in view.warnings:
        out.message(issue_line("warning", warning), style="yellow")


def report_imported(out: Printer, imported: Imported) -> None:
    """The new pathway, then its validation and the import warnings validation did not already list."""
    out.message(f"Created pathway {imported.pathway_id} (draft v{imported.version_number})")
    report_validation(out, imported.validation)
    for warning in imported.warnings:
        if warning not in imported.validation.warnings:
            out.message(issue_line("warning", warning), style="yellow")


@app.command("list")
@handles_errors
def list_pathways(
    ctx: typer.Context,
    search: Annotated[str | None, typer.Option("--search", help="Name contains this text.")] = None,
    folder: Annotated[str | None, typer.Option("--folder", help="Folder id.")] = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=MAX_LIST, help="Pathways to show.")] = 100,
) -> None:
    """List pathways, newest first."""
    filters: dict[str, Any] = {
        key: value for key, value in {"search": search, "folder_id": folder}.items() if value
    }
    with client(ctx) as sdk:

        def fetch(cursor: str | None) -> tuple[Sequence[Any], str | None]:
            page = sdk.pathways.list(limit=min(limit, LIST_PAGE_MAX), **filters, **cursor_param(cursor))
            return page.pathways, page.next_cursor

        rows = collect_pages(fetch, limit)
    printer(ctx).table(rows, LIST_COLUMNS, title="Pathways")


@app.command()
@handles_errors
def get(
    ctx: typer.Context,
    pathway_id: Annotated[str, typer.Argument(help="Pathway id.")],
    version: Annotated[
        str | None, typer.Option("--version", help="Version number, draft, production or staging.")
    ] = None,
) -> None:
    """Show one pathway version (with --json: the graph too)."""
    with client(ctx) as sdk:
        detail = sdk.pathways.get(pathway_id, **version_params(version))
    printer(ctx).record(detail_summary(detail), DETAIL_FIELDS, raw=detail, title=f"Pathway {pathway_id}")


@app.command()
@handles_errors
def pull(
    ctx: typer.Context,
    pathway_id: Annotated[str, typer.Argument(help="Pathway id.")],
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="File to write (default: stdout).")
    ] = None,
    version: Annotated[
        str | None, typer.Option("--version", help="Version number, draft, production or staging.")
    ] = None,
    force: Annotated[bool, typer.Option("--force", help="Overwrite an existing file.")] = False,
) -> None:
    """Export a pathway version as canonical JSON (byte-identical for the same version)."""
    if output is not None:
        check_target(output, force=force)
    with client(ctx) as sdk:
        exported = sdk.pathways.export(pathway_id, **version_params(version))
    document = canonical_json(to_jsonable(exported))
    if output is None:
        typer.echo(document, nl=False)
        return
    write_text_atomic(output, document)
    typer.echo(f"Wrote {output} ({exported.name}, {len(exported.nodes)} nodes)", err=True)


@app.command()
@handles_errors
def push(
    ctx: typer.Context,
    source: Annotated[Path, typer.Argument(help="Pathway JSON file (e.g. from `cm pathways pull`).")],
    pathway_id: Annotated[
        str | None, typer.Option("--id", help="Update this pathway's draft instead of creating a pathway.")
    ] = None,
) -> None:
    """Create a pathway from a JSON file, or replace an existing pathway's draft with it."""
    document = read_graph(source)
    out = printer(ctx)
    with client(ctx) as sdk:
        if pathway_id is None:
            imported = sdk.pathways.import_(
                **{key: value for key, value in document.items() if key != "exported_at"}
            )
            if out.json_output:
                out.json(imported)
                return
            report_imported(out, imported)
            return
        updated = sdk.pathways.update(
            pathway_id, **{key: document[key] for key in UPDATE_KEYS if key in document}
        )
    if out.json_output:
        out.json(updated)
        return
    out.message(f"Updated draft v{updated.version_number} of {updated.pathway_id}")
    report_validation(out, updated.validation)


@app.command()
@handles_errors
def publish(
    ctx: typer.Context,
    pathway_id: Annotated[str, typer.Argument(help="Pathway id.")],
    promote: Annotated[
        Environment | None, typer.Option("--promote", help="Environment to pin (default: production).")
    ] = None,
    version: Annotated[
        int | None, typer.Option("--version", min=1, help="Version to publish (default: the draft).")
    ] = None,
    label: Annotated[
        str | None,
        typer.Option("--label", help="Save the draft as a version with this name, then publish it."),
    ] = None,
    run_regression: Annotated[
        bool | None,
        typer.Option("--run-regression/--no-run-regression", help="Gate on the regression suite."),
    ] = None,
) -> None:
    """Publish a version to production or staging."""
    if label is not None and version is not None:
        msg = "--label saves and publishes the draft; it cannot be combined with --version"
        raise CliUsageError(msg)
    out = printer(ctx)
    with client(ctx) as sdk:
        if label is not None:
            saved = sdk.pathways.versions.save(pathway_id, name=label)
            version = saved.saved_version
            out.message(f"Saved the draft as v{version} ({label})")
        optional: dict[str, Any] = {
            "environment": promote.value if promote else None,
            "version_number": version,
            "run_regression": run_regression,
        }
        published = sdk.pathways.publish(
            pathway_id, **{key: value for key, value in optional.items() if value is not None}
        )
    if out.json_output:
        out.json(published)
        return
    if to_jsonable(published.status) == "pending_regression":
        out.message(
            f"Regression run {published.run_id} pending; v{published.version_number} publishes when it passes"
        )
        return
    out.message(f"Published v{published.version_number} to {to_jsonable(published.environment)}")


def log_line(entry: Mapping[str, Any]) -> str:
    """One pathway log entry: routes and extractions spelled out, other types as compact JSON."""
    kind = entry.get("type")
    if kind == "route":
        label = f" ({entry['label']})" if entry.get("label") else ""
        return f"  route {entry.get('from')} → {entry.get('to')}{label}"
    if kind == "extraction":
        variables = json.dumps(entry.get("variables", {}), sort_keys=True, ensure_ascii=False)
        return f"  extraction {entry.get('node_id')} {variables}"
    rest = {key: value for key, value in entry.items() if key != "type"}
    return f"  {kind}: {json.dumps(rest, sort_keys=True, ensure_ascii=False, separators=(',', ':'))}"


class ChatSession:
    """A test chat with a pathway version; ``close`` deletes the server-side chat."""

    def __init__(self, sdk: CallModal, out: Printer, body: Mapping[str, Any]) -> None:
        self.sdk = sdk
        self.out = out
        self.body = dict(body)
        self.chat_id: str | None = None
        self.ended = False

    def show(self, turn: ChatCreated | ChatReply) -> None:
        """The agent's messages, the turn's logs and actions (``--json``: the turn as one JSON line)."""
        self.ended = turn.ended
        if self.out.json_output:
            self.out.ndjson(turn)
            return
        for entry in to_jsonable(turn.logs):
            self.out.line(Text(log_line(entry), style="dim"))
        for action in to_jsonable(turn.actions):
            self.out.line(Text(f"  action: {json.dumps(action, sort_keys=True)}", style="dim"))
        for message in turn.assistant_messages:
            self.out.message(f"Agent: {message}", style="bold")
        if turn.ended:
            self.out.message(f"Conversation ended at node {turn.current_node_id}")

    def start(self) -> None:
        """Create the chat; the start node's opening is shown."""
        created = self.sdk.pathways.chat_create(**self.body)
        self.chat_id = str(created.chat_id)
        self.show(created)

    def say(self, message: str) -> None:
        """Send one caller message and show the reply."""
        if self.chat_id is None:
            return
        self.show(self.sdk.pathways.chat_send(self.chat_id, message=message))

    def reset(self) -> None:
        """Delete the chat and start a new one."""
        self.close()
        self.out.message("Chat reset.")
        self.start()

    def close(self) -> None:
        """Delete the chat (once; best effort, so a failed delete never hides the command's own error)."""
        if self.chat_id is not None:
            chat_id, self.chat_id = self.chat_id, None
            try:
                self.sdk.pathways.chat_reset(chat_id)
            except CallModalError as error:
                self.out.warning(f"could not delete chat {chat_id}: {error}")


def read_lines(prompt: Callable[[], None]) -> Iterator[str]:
    """Lines typed on stdin (without their newline) until EOF, prompting before each."""
    stream = typer.get_text_stream("stdin")
    while True:
        prompt()
        line = stream.readline()
        if not line:
            return
        yield line.rstrip("\r\n")


def repl(session: ChatSession) -> None:
    """Read caller messages until ``/exit``, EOF or the end of the conversation; ``/reset`` starts over."""

    def prompt() -> None:
        typer.echo("You: ", nl=False, err=True)

    for line in read_lines(prompt):
        text = line.strip()
        if text in EXIT_COMMANDS:
            return
        if text == RESET_COMMAND:
            session.reset()
        elif text:
            session.say(text)
        if session.ended:
            return


@app.command("test")
@handles_errors
def test_chat(
    ctx: typer.Context,
    pathway_id: Annotated[str, typer.Argument(help="Pathway id.")],
    version: Annotated[
        str | None, typer.Option("--version", help="Version number, draft, production or staging.")
    ] = None,
    messages: Annotated[
        list[str] | None,
        typer.Option("--message", "-m", help="Caller message to send (repeatable, in order)."),
    ] = None,
    interactive: Annotated[
        bool, typer.Option("--interactive", "-i", help="Keep chatting after the --message turns.")
    ] = False,
    data: Annotated[
        list[str] | None, typer.Option("--data", help="request_data entry key=value (repeatable).")
    ] = None,
    start_node: Annotated[str | None, typer.Option("--start-node", help="Node to start at.")] = None,
) -> None:
    """Chat with a pathway in text with per-turn logs (a REPL unless only --message turns are given)."""
    optional: dict[str, Any] = {
        "version": version_value(version) if version is not None else None,
        "request_data": parse_pairs(data, "--data") if data else None,
        "start_node_id": start_node,
    }
    body = {"pathway_id": pathway_id} | {key: value for key, value in optional.items() if value is not None}
    out = printer(ctx)
    with client(ctx) as sdk:
        session = ChatSession(sdk, out, body)
        try:
            session.start()
            for message in messages or ():
                if session.ended:
                    break
                if not out.json_output:
                    out.message(f"You: {message}")
                session.say(message)
            if not session.ended and (interactive or not messages):
                repl(session)
        finally:
            session.close()


def result_line(item: Any) -> tuple[str, str]:
    """``PASS|FAIL|ERROR <name> (<ms> ms)[: error]`` of one run result, and its label."""
    plain = to_jsonable(item)  # results are JsonValue root models
    entry: Mapping[str, Any] = plain if isinstance(plain, Mapping) else {}
    status = entry.get("status")
    label = RESULT_LABELS.get(status) if isinstance(status, str) else None
    if label is None:
        label = "PASS" if entry.get("passed") else "FAIL"
    name = entry.get("name") or entry.get("test_id") or "test"
    duration = f" ({entry['duration_ms']} ms)" if entry.get("duration_ms") is not None else ""
    error = f": {entry['error']}" if entry.get("error") else ""
    return f"{label} {name}{duration}{error}", label


def wait_for_run(
    sdk: CallModal, pathway_id: str, run: RunDetail, *, interval: float, timeout: float, out: Printer
) -> RunDetail:
    """Poll the run every ``interval`` seconds until it passes, fails or errors; give up after ``timeout``."""
    waited = 0.0
    shown = to_jsonable(run.status)
    out.message(f"Run {run.run_id}: {shown}")
    while to_jsonable(run.status) not in RUN_TERMINAL:
        if waited >= timeout:
            last = to_jsonable(run.status)
            msg = f"run {run.run_id} did not finish within {timeout:g} s (last status {last})"
            raise CliRuntimeError(msg)
        clock.sleep(interval)
        waited += interval
        run = sdk.pathways.runs_get(pathway_id, str(run.run_id)).run
        status = to_jsonable(run.status)
        if status != shown:
            out.message(f"Run {run.run_id}: {status}")
            shown = status
    return run


def report_run(out: Printer, run: RunDetail) -> None:
    """One line per result and the summary (``--json``: the run)."""
    if out.json_output:
        out.json(run)
        return
    for item in run.results:
        line, label = result_line(item)
        out.message(line, style=RESULT_STYLES[label])
    summary = run.summary
    out.message(
        f"{summary.passed} passed, {summary.failed} failed, {summary.error} error of {summary.total}",
        style="bold",
    )


@tests_app.command("run")
@handles_errors
def run_tests(
    ctx: typer.Context,
    pathway_id: Annotated[str, typer.Argument(help="Pathway id.")],
    version: Annotated[
        str | None, typer.Option("--version", help="Version number, draft, production or staging.")
    ] = None,
    test_ids: Annotated[
        list[str] | None, typer.Option("--test", help="Run only this unit test id (repeatable).")
    ] = None,
    poll_interval: Annotated[
        float, typer.Option("--poll-interval", min=0.1, help="Seconds between polls.")
    ] = DEFAULT_POLL_SECONDS,
    timeout: Annotated[
        float, typer.Option("--timeout", min=1.0, help="Give up after this many seconds.")
    ] = DEFAULT_TIMEOUT_SECONDS,
) -> None:
    """Run the pathway's unit tests and wait for the result; exit code 1 unless every test passed."""
    optional: dict[str, Any] = {
        "version": version_value(version) if version is not None else None,
        "test_ids": test_ids,
    }
    out = printer(ctx)
    with client(ctx) as sdk:
        started = sdk.pathways.tests.run(
            pathway_id, **{key: value for key, value in optional.items() if value is not None}
        )
        run = wait_for_run(sdk, pathway_id, started.run, interval=poll_interval, timeout=timeout, out=out)
    report_run(out, run)
    if to_jsonable(run.status) != "passed":
        raise typer.Exit(EXIT_API)
