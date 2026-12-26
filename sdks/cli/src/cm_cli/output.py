"""Rendering: Rich tables for people, plain JSON with ``--json`` (specs/26 §4)."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any
from uuid import UUID

import typer
from pydantic import BaseModel
from rich.console import Console
from rich.table import Table
from rich.text import Text

MISSING = "—"


@dataclass(frozen=True)
class Column:
    """A table column: its header and the dotted path of the value in each row."""

    header: str
    path: str


def to_jsonable(data: Any) -> Any:
    """``data`` with pydantic models, enums, UUIDs and dates turned into JSON values."""
    if isinstance(data, BaseModel):
        return data.model_dump(mode="json", by_alias=True)
    if isinstance(data, Mapping):
        return {str(key): to_jsonable(value) for key, value in data.items()}
    if isinstance(data, list | tuple):
        return [to_jsonable(item) for item in data]
    if isinstance(data, Enum):
        return to_jsonable(data.value)
    if isinstance(data, UUID | datetime | date):
        return data.isoformat() if isinstance(data, datetime | date) else str(data)
    return data


def lookup(row: Any, path: str) -> Any:
    """The value at dotted ``path`` of a model or mapping; ``None`` when any step is missing."""
    value = row
    for part in path.split("."):
        if value is None:
            return None
        value = value.get(part) if isinstance(value, Mapping) else getattr(value, part, None)
    return value


def cell(value: Any) -> str:
    """The text of one table cell (tables wrap it in ``Text``: ``[...]`` in data is not Rich markup)."""
    plain = to_jsonable(value)
    if plain is None or plain == "":
        return MISSING
    if isinstance(plain, bool):
        return "yes" if plain else "no"
    if isinstance(plain, list):
        return ", ".join(cell(item) for item in plain) if plain else MISSING
    if isinstance(plain, dict):
        return json.dumps(plain, sort_keys=True)
    return str(plain)


class Printer:
    """Writes command results to stdout: JSON in ``--json`` mode, Rich tables otherwise."""

    def __init__(self, *, json_output: bool, no_color: bool) -> None:
        self.json_output = json_output
        colourless = no_color or bool(os.environ.get("NO_COLOR"))
        self.console = Console(
            no_color=colourless, color_system=None if colourless else "auto", highlight=False, soft_wrap=True
        )

    def json(self, data: Any) -> None:
        """Pretty JSON, written as plain text so it parses whatever the terminal is."""
        typer.echo(json.dumps(to_jsonable(data), indent=2))

    def ndjson(self, data: Any) -> None:
        """One compact JSON line (a stream of these is NDJSON)."""
        typer.echo(json.dumps(to_jsonable(data), separators=(",", ":")))

    def line(self, text: Text) -> None:
        """One styled line of text for people."""
        self.console.print(text)

    def table(self, rows: Sequence[Any], columns: Sequence[Column], *, title: str | None = None) -> None:
        """A list result: one table row per item (``--json`` prints the list itself)."""
        if self.json_output:
            self.json(list(rows))
            return
        table = Table(title=title, header_style="bold")
        for column in columns:
            table.add_column(column.header)
        for row in rows:
            table.add_row(*(Text(cell(lookup(row, column.path))) for column in columns))
        self.console.print(table)

    def record(
        self, data: Any, fields: Sequence[Column], *, raw: Any = None, title: str | None = None
    ) -> None:
        """One object as a two-column field/value table (``--json`` prints ``raw``, else ``data``)."""
        if self.json_output:
            self.json(data if raw is None else raw)
            return
        table = Table(title=title, show_header=False)
        table.add_column("field", style="bold")
        table.add_column("value")
        for column in fields:
            table.add_row(column.header, Text(cell(lookup(data, column.path))))
        self.console.print(table)

    def warning(self, text: str) -> None:
        """A warning line, always on stderr."""
        typer.echo(f"Warning: {text}", err=True)

    def message(self, text: str, *, style: str | None = None) -> None:
        """A status line for people; ``--json`` mode keeps stdout for JSON, so it goes to stderr there."""
        if self.json_output:
            typer.echo(text, err=True)
            return
        self.console.print(text, style=style, markup=False)
