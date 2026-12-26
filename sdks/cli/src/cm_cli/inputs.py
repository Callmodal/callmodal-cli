"""Option values shared by the command groups: ``@file``, ``k=v`` pairs, ``ID[@version]``, instants."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .errors import CliUsageError


def read_text_arg(value: str, option: str) -> str:
    """``@path`` reads the file as UTF-8; any other value is the text itself."""
    if not value.startswith("@"):
        return value
    source = Path(value[1:])
    try:
        return source.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        reason = error.strerror if isinstance(error, OSError) and error.strerror else str(error)
        msg = f"{option}: cannot read {source}: {reason}"
        raise CliUsageError(msg) from error


def read_json_arg(value: str, option: str) -> Any:
    """Inline JSON, or ``@path`` to a JSON file."""
    text = read_text_arg(value, option)
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        msg = f"{option} is not valid JSON: {error.msg} (line {error.lineno}, column {error.colno})"
        raise CliUsageError(msg) from error


def read_json_object(value: str, option: str) -> dict[str, Any]:
    """Like :func:`read_json_arg`, and the value must be a JSON object."""
    parsed = read_json_arg(value, option)
    if not isinstance(parsed, dict):
        msg = f"{option} must be a JSON object"
        raise CliUsageError(msg)
    return parsed


def parse_pairs(values: Sequence[str], option: str) -> dict[str, str]:
    """``key=value`` items (split on the first ``=``); a later key wins."""
    pairs: dict[str, str] = {}
    for item in values:
        key, separator, value = item.partition("=")
        if not separator or not key:
            msg = f"{option} expects key=value, got {item!r}"
            raise CliUsageError(msg)
        pairs[key] = value
    return pairs


def _conflict(key: str) -> CliUsageError:
    return CliUsageError(f"{key!r} is used both as a value and as a parent of other keys")


def nest_dotted(pairs: Mapping[str, str]) -> dict[str, Any]:
    """Dotted keys as nested objects: ``request_data.name=Name`` → ``{"request_data": {"name": "Name"}}``."""
    nested: dict[str, Any] = {}
    for key, value in pairs.items():
        parts = key.split(".")
        if "" in parts:
            msg = f"invalid key {key!r}"
            raise CliUsageError(msg)
        node = nested
        for part in parts[:-1]:
            child = node.setdefault(part, {})
            if not isinstance(child, dict):
                raise _conflict(part)
            node = child
        if isinstance(node.get(parts[-1]), dict):
            raise _conflict(key)
        node[parts[-1]] = value
    return nested


def split_version(value: str, option: str) -> tuple[str, str | None]:
    """``ID`` or ``ID@version`` (split on the last ``@``)."""
    if "@" not in value:
        return value, None
    identifier, _, version = value.rpartition("@")
    if not identifier or not version:
        msg = f"{option} expects ID or ID@version, got {value!r}"
        raise CliUsageError(msg)
    return identifier, version


def version_value(version: str) -> int | str:
    """A version number as an integer, a label (``production``, ``draft``…) as it is."""
    return int(version) if version.isdigit() else version


def runner_fields(value: str | None, option: str, kind: str, *, numeric: bool) -> dict[str, Any]:
    """``<kind>_id`` and ``<kind>_version`` of an ``ID[@version]`` option (numeric versions as integers)."""
    if value is None:
        return {}
    identifier, version = split_version(value, option)
    fields: dict[str, Any] = {f"{kind}_id": identifier}
    if version is not None:
        fields[f"{kind}_version"] = version_value(version) if numeric else version
    return fields


def parse_instant(value: str, option: str) -> datetime:
    """An ISO 8601 date or date-time; a value without an offset is UTC."""
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        msg = f"{option} must be an ISO 8601 date or date-time, got {value!r}"
        raise CliUsageError(msg) from error
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
