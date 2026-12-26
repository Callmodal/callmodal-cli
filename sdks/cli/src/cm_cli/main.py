"""Console entry point of the ``cm`` and ``va`` scripts."""

from __future__ import annotations

from typer._completion_classes import completion_init

from .app import app


def main() -> None:
    """Run the CLI (also answers shell completion requests via ``_CM_COMPLETE``)."""
    completion_init()
    app(prog_name="cm")
