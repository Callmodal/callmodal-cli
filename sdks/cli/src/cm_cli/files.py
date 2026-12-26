"""Local files of the command groups: output targets, atomic writes, input file lists."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from .errors import CliRuntimeError, CliUsageError


def check_target(target: Path, *, force: bool) -> None:
    """An output file must be new (unless ``force``) and its directory must exist."""
    if target.exists() and not force:
        msg = f"{target} already exists; pass --force to overwrite it"
        raise CliUsageError(msg)
    if not target.parent.is_dir():
        msg = f"directory {target.parent} does not exist"
        raise CliUsageError(msg)


def write_bytes_atomic(target: Path, content: bytes) -> int:
    """Write ``content`` to ``<target>.part``, then rename it to ``target``; returns the size written.

    A failed write leaves neither file behind and exits 1.
    """
    partial = target.with_name(f"{target.name}.part")
    try:
        partial.write_bytes(content)
        partial.replace(target)
    except OSError as error:
        partial.unlink(missing_ok=True)
        msg = f"cannot write {target}: {error.strerror or error}"
        raise CliRuntimeError(msg) from error
    return len(content)


def write_text_atomic(target: Path, text: str) -> int:
    """:func:`write_bytes_atomic` of ``text`` encoded as UTF-8."""
    return write_bytes_atomic(target, text.encode("utf-8"))


def check_files(paths: Sequence[Path], option: str, *, most: int) -> list[Path]:
    """1 to ``most`` existing regular files (a usage error otherwise)."""
    if not paths:
        msg = f"{option}: give at least one file"
        raise CliUsageError(msg)
    if len(paths) > most:
        msg = f"{option}: at most {most} files, got {len(paths)}"
        raise CliUsageError(msg)
    for item in paths:
        if not item.is_file():
            msg = f"{option}: {item} is not a file"
            raise CliUsageError(msg)
    return list(paths)
