"""``cm voices …``: browse the voice library, clone a voice, save a preview (specs/26 §4)."""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer

from cm_cli.context import client, printer
from cm_cli.errors import handles_errors
from cm_cli.files import check_files, check_target, write_bytes_atomic
from cm_cli.inputs import parse_pairs
from cm_cli.output import Column
from cm_cli.paging import collect_pages, cursor_param

app = typer.Typer(name="voices", help="List, clone and preview voices.", no_args_is_help=True)

LIST_PAGE_MAX = 200
MAX_LIST = 1000
MAX_CLONE_FILES = 25

LIST_COLUMNS = (
    Column("Id", "id"),
    Column("Name", "name"),
    Column("Provider", "provider"),
    Column("Gender", "gender"),
    Column("Accent", "accent"),
    Column("Languages", "language_codes"),
    Column("Category", "category"),
    Column("Rating", "average_rating"),
)


class Scope(StrEnum):
    """Which voices the list covers."""

    all = "all"
    platform = "platform"
    org = "org"


class PreviewFormat(StrEnum):
    """Preview audio formats."""

    mp3 = "mp3_44100_128"
    ulaw = "ulaw_8000"


EXTENSIONS = {PreviewFormat.mp3: ".mp3", PreviewFormat.ulaw: ".ulaw"}


def default_preview_path(voice_id: str, audio_format: PreviewFormat) -> Path:
    """``<voice_id>.mp3`` (``.ulaw`` for μ-law) in the current directory."""
    return Path(Path(f"{voice_id}{EXTENSIONS[audio_format]}").name)


@app.command("list")
@handles_errors
def list_voices(
    ctx: typer.Context,
    search: Annotated[
        str | None, typer.Option("--filter", help="Name or description contains this text.")
    ] = None,
    scope: Annotated[
        Scope | None, typer.Option("--scope", help="Platform voices, the org's, or all.")
    ] = None,
    language: Annotated[str | None, typer.Option("--language", help="Language code (e.g. en).")] = None,
    gender: Annotated[str | None, typer.Option("--gender", help="Gender.")] = None,
    tag: Annotated[str | None, typer.Option("--tag", help="Tag.")] = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=MAX_LIST, help="Voices to show.")] = 100,
) -> None:
    """List voices, newest first."""
    filters = {
        "search": search,
        "scope": scope.value if scope else None,
        "language": language,
        "gender": gender,
        "tag": tag,
    }
    given: dict[str, Any] = {key: value for key, value in filters.items() if value}
    with client(ctx) as sdk:

        def fetch(cursor: str | None) -> tuple[Sequence[Any], str | None]:
            page = sdk.voices.list(limit=min(limit, LIST_PAGE_MAX), **given, **cursor_param(cursor))
            return page.voices, page.next_cursor

        rows = collect_pages(fetch, limit)
    printer(ctx).table(rows, LIST_COLUMNS, title="Voices")


@app.command()
@handles_errors
def clone(
    ctx: typer.Context,
    name: Annotated[str, typer.Option("--name", help="Name of the new voice.")],
    files: Annotated[
        list[Path], typer.Argument(help="Audio samples (mp3, wav, m4a, ogg, flac, webm; 1-25).")
    ],
    description: Annotated[str | None, typer.Option("--description", help="Description.")] = None,
    labels: Annotated[
        list[str] | None, typer.Option("--label", help="Label key=value, e.g. accent=american (repeatable).")
    ] = None,
    languages: Annotated[
        list[str] | None, typer.Option("--language", help="Language code (repeatable; default en).")
    ] = None,
    remove_background_noise: Annotated[
        bool, typer.Option("--remove-background-noise", help="Clean the samples before cloning.")
    ] = False,
) -> None:
    """Clone a voice from audio samples; it is ready once its clone status is no longer processing."""
    paths: list[Any] = check_files(files, "FILES", most=MAX_CLONE_FILES)  # SDK file inputs
    optional: dict[str, Any] = {
        "description": description,
        "labels": parse_pairs(labels, "--label") if labels else None,
        "language_codes": languages or None,
        "remove_background_noise": True if remove_background_noise else None,
    }
    with client(ctx) as sdk:
        accepted = sdk.voices.clone(
            paths, name=name, **{key: value for key, value in optional.items() if value is not None}
        )
    out = printer(ctx)
    if out.json_output:
        out.json(accepted)
        return
    out.message(f"Voice {accepted.voice_id}: clone {accepted.clone_status}")
    for warning in accepted.warnings:
        out.warning(warning)


@app.command()
@handles_errors
def preview(
    ctx: typer.Context,
    voice_id: Annotated[str, typer.Argument(help="Voice id or name.")],
    text: Annotated[str, typer.Argument(help="Text to speak (at most 300 characters).")],
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="File to write (default: <voice_id>.mp3).")
    ] = None,
    audio_format: Annotated[
        PreviewFormat, typer.Option("--format", help="Audio format.")
    ] = PreviewFormat.mp3,
    force: Annotated[bool, typer.Option("--force", help="Overwrite an existing file.")] = False,
) -> None:
    """Render a voice preview and save it to a file."""
    target = output or default_preview_path(voice_id, audio_format)
    check_target(target, force=force)
    with client(ctx) as sdk:
        audio = sdk.voices.preview(voice_id, text=text, output_format=audio_format.value)
    size = write_bytes_atomic(target, audio)
    out = printer(ctx)
    if out.json_output:
        out.json({"path": str(target), "bytes": size, "format": audio_format.value})
        return
    out.message(f"Saved {size} bytes to {target}")
