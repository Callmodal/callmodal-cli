"""``cm kb …``: knowledge bases: list, create, upload files, crawl sites, ask questions (specs/26 §4)."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer

from callmodal.models import KbChatAnswer, KbIngestResult
from cm_cli.context import client, printer
from cm_cli.errors import CliUsageError, handles_errors
from cm_cli.files import check_files
from cm_cli.output import Column, Printer, to_jsonable
from cm_cli.paging import collect_cursor_page

app = typer.Typer(
    name="kb", help="Knowledge bases: list, create, upload, crawl and chat.", no_args_is_help=True
)

LIST_PAGE_MAX = 100
MAX_LIST = 1000
MAX_UPLOAD_FILES = 20

LIST_COLUMNS = (
    Column("Id", "id"),
    Column("Name", "name"),
    Column("Type", "type"),
    Column("Status", "status"),
    Column("Documents", "document_count"),
    Column("Chunks", "chunk_count"),
    Column("Updated", "updated_at"),
)

DOCUMENT_COLUMNS = (
    Column("Document", "name"),
    Column("Type", "type"),
    Column("Status", "status"),
    Column("Bytes", "size_bytes"),
    Column("Source", "source_url"),
)


class KbType(StrEnum):
    """Knowledge base types the list can filter on."""

    file = "FILE"
    web_scrape = "WEB_SCRAPE"
    text = "TEXT"


class KbStatus(StrEnum):
    """Knowledge base statuses the list can filter on."""

    processing = "PROCESSING"
    completed = "COMPLETED"
    failed = "FAILED"


def report_ingest(out: Printer, result: KbIngestResult) -> None:
    """The knowledge base's status and one row per added document (``--json``: the response)."""
    if out.json_output:
        out.json(result)
        return
    kb = result.kb
    out.message(f"Knowledge base {kb.id}: {to_jsonable(kb.status)} ({kb.document_count} documents)")
    out.table(result.documents, DOCUMENT_COLUMNS)


def source_line(index: int, source: Any) -> str:
    """``[n] name (page p) url: excerpt`` of one cited source."""
    page = f" (page {source.page_number})" if source.page_number is not None else ""
    url = f" {source.source_url}" if source.source_url else ""
    return f"[{index}] {source.name}{page}{url}: {source.excerpt}"


def report_answer(out: Printer, answer: KbChatAnswer) -> None:
    """The answer, then its numbered sources."""
    if out.json_output:
        out.json(answer)
        return
    out.message(answer.answer)
    if answer.sources:
        out.message("Sources:", style="bold")
        for index, source in enumerate(answer.sources, start=1):
            out.message(source_line(index, source))


@app.command("list")
@handles_errors
def list_kbs(
    ctx: typer.Context,
    kb_type: Annotated[KbType | None, typer.Option("--type", help="Knowledge base type.")] = None,
    status: Annotated[KbStatus | None, typer.Option("--status", help="Ingestion status.")] = None,
    limit: Annotated[
        int, typer.Option("--limit", min=1, max=MAX_LIST, help="Knowledge bases to show.")
    ] = 100,
) -> None:
    """List knowledge bases, newest first."""
    filters = {"type": kb_type.value if kb_type else None, "status": status.value if status else None}
    with client(ctx) as sdk:
        page = sdk.knowledge.list(
            limit=min(limit, LIST_PAGE_MAX), **{key: value for key, value in filters.items() if value}
        )
        rows = collect_cursor_page(page, limit)
    printer(ctx).table(rows, LIST_COLUMNS, title="Knowledge bases")


@app.command()
@handles_errors
def create(
    ctx: typer.Context,
    name: Annotated[str, typer.Argument(help="Knowledge base name.")],
    description: Annotated[str | None, typer.Option("--description", help="Description.")] = None,
) -> None:
    """Create an empty knowledge base."""
    body: dict[str, Any] = {"name": name}
    if description is not None:
        body["description"] = description
    with client(ctx) as sdk:
        kb = sdk.knowledge.create(**body)
    out = printer(ctx)
    if out.json_output:
        out.json(kb)
        return
    out.message(f"Created knowledge base {kb.id} ({kb.name})")


@app.command()
@handles_errors
def upload(
    ctx: typer.Context,
    kb_id: Annotated[str, typer.Argument(help="Knowledge base id (KB-…).")],
    files: Annotated[list[Path], typer.Argument(help="Files to add (pdf, txt, md, docx, html, csv; 1-20).")],
) -> None:
    """Upload documents into a knowledge base; ingestion continues in the background."""
    paths: list[Any] = check_files(files, "FILES", most=MAX_UPLOAD_FILES)  # SDK file inputs
    with client(ctx) as sdk:
        result = sdk.knowledge.upload(paths, kb_id=kb_id)
    report_ingest(printer(ctx), result)


@app.command()
@handles_errors
def crawl(
    ctx: typer.Context,
    kb_id: Annotated[str, typer.Argument(help="Knowledge base id (KB-…).")],
    url: Annotated[str, typer.Argument(help="Start URL.")],
    max_pages: Annotated[
        int | None, typer.Option("--max-pages", min=1, help="Pages to store at most.")
    ] = None,
    max_depth: Annotated[int | None, typer.Option("--max-depth", min=0, help="Link depth at most.")] = None,
    include: Annotated[
        list[str] | None, typer.Option("--include", help="Only URLs matching this pattern (repeatable).")
    ] = None,
    exclude: Annotated[
        list[str] | None, typer.Option("--exclude", help="Skip URLs matching this pattern (repeatable).")
    ] = None,
    page_only: Annotated[
        bool, typer.Option("--page-only", help="Add only this page, without crawling.")
    ] = False,
) -> None:
    """Add a web site (same-site crawl from URL) or a single page to a knowledge base."""
    crawl_options = {
        "max_pages": max_pages,
        "max_depth": max_depth,
        "include_patterns": include or None,
        "exclude_patterns": exclude or None,
    }
    given = {key: value for key, value in crawl_options.items() if value is not None}
    if page_only and given:
        msg = "--page-only adds one page; it cannot be combined with crawl options"
        raise CliUsageError(msg)
    body: dict[str, Any] = {"kb_id": kb_id} | ({"urls": [url]} if page_only else {"start_url": url} | given)
    with client(ctx) as sdk:
        result = sdk.knowledge.crawl(**body)
    report_ingest(printer(ctx), result)


@app.command()
@handles_errors
def chat(
    ctx: typer.Context,
    kb_id: Annotated[str, typer.Argument(help="Knowledge base id (KB-…).")],
    question: Annotated[str, typer.Argument(help="The question.")],
    top_k: Annotated[int | None, typer.Option("--top-k", min=1, help="Excerpts to retrieve.")] = None,
) -> None:
    """Ask the knowledge base a question; the answer cites its sources as [n]."""
    body: dict[str, Any] = {"message": question} | ({"top_k": top_k} if top_k is not None else {})
    with client(ctx) as sdk:
        answer = sdk.knowledge.chat(kb_id, **body)
    report_answer(printer(ctx), answer)
