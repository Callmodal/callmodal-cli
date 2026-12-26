"""Exit codes and the mapping of SDK errors to them (specs/26 §4).

0 success, 1 API error (printed with its code and request id), 2 usage error.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import ParamSpec, TypeVar

import typer
from rich.console import Console

from callmodal import APIConnectionError, APIStatusError, CallModalError

EXIT_OK = 0
EXIT_API = 1
EXIT_USAGE = 2

P = ParamSpec("P")
R = TypeVar("R")


class CliUsageError(Exception):
    """A usage error the CLI reports itself (bad option values, missing credentials, unknown profile)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class CliRuntimeError(Exception):
    """A failure outside the API the CLI reports itself with exit code 1 (a recording download, …)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def stderr_console() -> Console:
    """The console error messages go to (never coloured: messages must stay greppable)."""
    return Console(stderr=True, no_color=True, highlight=False, soft_wrap=True)


def describe_api_error(error: APIStatusError) -> str:
    """``Error <code> (HTTP <status>): <message> (request id <id>)`` for an API error."""
    code = error.code or "UNKNOWN_ERROR"
    request_id = error.request_id or "unknown"
    return f"Error {code} (HTTP {error.status_code}): {error.message} (request id {request_id})"


def report(error: Exception, *, base_url: str | None = None) -> int:
    """Print ``error`` to stderr and return the exit code it maps to."""
    console = stderr_console()
    if isinstance(error, CliUsageError):
        console.print(f"Error: {error.message}", markup=False)
        return EXIT_USAGE
    if isinstance(error, CliRuntimeError):
        console.print(f"Error: {error.message}", markup=False)
        return EXIT_API
    if isinstance(error, APIStatusError):
        console.print(describe_api_error(error), markup=False)
        return EXIT_API
    if isinstance(error, APIConnectionError):
        target = base_url or "the API"
        console.print(f"Error: cannot reach {target}: {error.message}", markup=False)
        return EXIT_API
    console.print(f"Error: {error}", markup=False)
    return EXIT_API


def handles_errors(command: Callable[P, R]) -> Callable[P, R]:
    """Turn the CLI's and the SDK's exceptions into a printed message and the matching exit code."""

    @functools.wraps(command)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return command(*args, **kwargs)
        except (CliUsageError, CliRuntimeError, CallModalError) as error:
            raise typer.Exit(report(error, base_url=_base_url_used(kwargs.get("ctx")))) from error

    return wrapper


def _base_url_used(ctx: object) -> str | None:
    """The base URL of the client the running command built, if any (kept on the root context's options).

    Typer hands commands its vendored click context, so this duck-types instead of checking the class.
    """
    find_root = getattr(ctx, "find_root", None)
    if find_root is None:
        return None
    base_url = getattr(find_root().obj, "base_url_used", None)
    return base_url if isinstance(base_url, str) else None
