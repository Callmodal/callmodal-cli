"""The CLI's clock: "now" and the polling sleep, as functions so tests can pin or record them."""

from __future__ import annotations

import time
from datetime import UTC, datetime


def now() -> datetime:
    """The current UTC time."""
    return datetime.now(UTC)


def sleep(seconds: float) -> None:
    """Wait between polls (kept apart from the SDK's retry sleeps)."""
    time.sleep(seconds)


def monotonic() -> float:
    """Seconds on a monotonic clock, for measuring durations."""
    return time.monotonic()
