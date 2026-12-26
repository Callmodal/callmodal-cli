"""The question asked before a command spends money or reaches real people (specs/26 §4).

``--yes`` skips it. Without ``--yes`` the answer must come from a person at a terminal: when stdin is a pipe,
a file or closed, the command refuses with exit code 2 instead of reading an answer from it. The question goes
to stderr, so ``--json`` keeps stdout for JSON.
"""

from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

import typer

from .errors import CliUsageError

# Mirror of cm_domain.batch_csv: the delimiters the API detects (the CLI only depends on the SDK).
DELIMITERS = (",", ";", "\t")


def stdin_is_terminal() -> bool:
    """Whether a person can answer a question on stdin."""
    return sys.stdin is not None and sys.stdin.isatty()


def confirm_spending(question: str, *, yes: bool) -> None:
    """Ask ``question`` unless ``yes``; declining aborts (exit 1), no terminal is a usage error (exit 2)."""
    if yes:
        return
    if not stdin_is_terminal():
        msg = (
            f"confirmation needed, but stdin is not a terminal; pass --yes to go ahead. Not done: {question}"
        )
        raise CliUsageError(msg)
    typer.confirm(question, abort=True, err=True)


def _delimiter(text: str) -> str:
    """The delimiter occurring most often outside quotes in the header record, as the API detects it."""
    counts = dict.fromkeys(DELIMITERS, 0)
    quoted = False
    for char in text:
        if char == '"':
            quoted = not quoted
        elif not quoted and char in "\r\n":
            break
        elif not quoted and char in counts:
            counts[char] += 1
    return max(DELIMITERS, key=lambda candidate: counts[candidate])


def count_recipients(path: Path, column: str) -> int:
    """The rows of the CSV at ``path`` with a phone number in ``column``.

    The API may still skip some of them (invalid, duplicate or do-not-call numbers), never add any.
    """
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as error:
        msg = f"--csv: {path} is not UTF-8"
        raise CliUsageError(msg) from error
    except OSError as error:
        msg = f"--csv: cannot read {path}: {error.strerror or error}"
        raise CliUsageError(msg) from error
    records = csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text), strict=True)
    try:
        header = [cell.strip() for cell in next(records, [])]
        if column not in header:
            msg = f"--map: {path} has no column {column!r}"
            raise CliUsageError(msg)
        position = header.index(column)
        return sum(1 for row in records if len(row) > position and row[position].strip())
    except csv.Error as error:
        msg = f"--csv: {path} line {records.line_num}: malformed CSV ({error})"
        raise CliUsageError(msg) from error
