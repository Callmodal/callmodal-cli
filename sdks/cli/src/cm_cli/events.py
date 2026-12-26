"""Live call events on the terminal (specs/26 §4 ``cm calls watch``; specs/19 §5 ``compat-live`` bodies)."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime

from rich.text import Text

from callmodal import CallLiveEvent

from .output import Printer, to_jsonable

COMPLETED = "call.completed"
DEFAULT_STYLE = "white"
CATEGORY_WIDTH = 12

CATEGORY_STYLES: dict[str, str] = {
    "call": "cyan",
    "queue": "dim",
    "voicemail": "magenta",
    "interrupt": "yellow",
    "latency": "blue",
    "route": "green",
    "extraction": "green",
    "tool": "bright_magenta",
    "dynamic_data": "magenta",
    "webhook": "blue",
    "guard_rail": "red",
    "transfer": "bright_cyan",
    "error": "bold red",
}
LEVEL_STYLES: dict[str, str] = {"error": "bold red", "warning": "yellow"}


def event_style(event: CallLiveEvent) -> str:
    """Warnings and errors stand out whatever their category; other events take the category's colour."""
    level = str(to_jsonable(event.level))
    category = str(to_jsonable(event.category))
    return LEVEL_STYLES.get(level) or CATEGORY_STYLES.get(category, DEFAULT_STYLE)


def clock_time(created_at: str) -> str:
    """``HH:MM:SS.mmm`` of an ISO 8601 timestamp (the raw text when it does not parse)."""
    try:
        parsed = datetime.fromisoformat(created_at)
    except ValueError:
        return created_at
    return parsed.strftime("%H:%M:%S.%f")[:-3]


def event_line(event: CallLiveEvent) -> Text:
    """``HH:MM:SS.mmm  <category>  <type>  <message>``, styled for the event."""
    category = str(to_jsonable(event.category))
    text = f"{clock_time(event.created_at)}  {category:<{CATEGORY_WIDTH}}  {event.type}  {event.message}"
    return Text(text, style=event_style(event))


def printing(out: Printer) -> Callable[[CallLiveEvent], None]:
    """Print each event: an NDJSON line with ``--json``, a coloured line otherwise."""

    def show(event: CallLiveEvent) -> None:
        if out.json_output:
            out.ndjson(event)
        else:
            out.line(event_line(event))

    return show


def follow(
    stream: Iterable[CallLiveEvent],
    on_event: Callable[[CallLiveEvent], None] | None,
    *,
    until_completed: bool,
) -> bool:
    """Hand every event to ``on_event`` (None drops them); True once ``call.completed`` was seen (the stream
    stops there when ``until_completed``)."""
    iterator = iter(stream)
    completed = False
    try:
        for event in iterator:
            if on_event is not None:
                on_event(event)
            completed = completed or event.type == COMPLETED
            if completed and until_completed:
                break
    finally:
        close = getattr(iterator, "close", None)
        if callable(close):
            close()
    return completed
