"""Collecting at most ``--limit`` items from the API's two kinds of cursor lists."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from itertools import islice
from typing import Any, TypeVar

T = TypeVar("T")


def collect_pages(fetch: Callable[[str | None], tuple[Sequence[T], str | None]], limit: int) -> list[T]:
    """At most ``limit`` items of a legacy list, following ``next_cursor`` from page to page."""
    rows: list[T] = []
    cursor: str | None = None
    while True:
        items, cursor = fetch(cursor)
        rows.extend(items[: limit - len(rows)])
        if len(rows) >= limit or not cursor or not items:
            return rows


def cursor_param(cursor: str | None) -> dict[str, Any]:
    """``{"cursor": …}`` from the second page on (the first request carries none)."""
    return {"cursor": cursor} if cursor else {}


def collect_cursor_page(page: Iterable[T], limit: int) -> list[T]:
    """At most ``limit`` items of an envelope list (iterating a cursor page fetches the next pages lazily)."""
    return list(islice(page, limit))
