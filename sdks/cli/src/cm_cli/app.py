"""The root ``cm`` Typer app: global options and command registration (specs/26 §4).

Later command groups add a module under ``cm_cli.commands`` and register it here.
"""

from __future__ import annotations

from typing import Annotated

import typer

from . import __version__
from .commands import auth, batches, calls, completion, kb, mcp, numbers, pathways, tools, voices, webhooks
from .commands.doctor import doctor
from .commands.usage import usage
from .context import GlobalOptions

app = typer.Typer(
    name="cm",
    help="CallModal command-line interface.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    add_completion=False,
)


def _print_version(value: bool) -> None:
    if value:
        typer.echo(f"cm {__version__}")
        raise typer.Exit


@app.callback()
def root(
    ctx: typer.Context,
    profile: Annotated[
        str | None, typer.Option("--profile", "-p", help="Profile to use (default: $CALLMODAL_PROFILE).")
    ] = None,
    api_key: Annotated[
        str | None, typer.Option("--api-key", help="API key (overrides $CALLMODAL_API_KEY and the profile).")
    ] = None,
    base_url: Annotated[
        str | None, typer.Option("--base-url", help="API base URL (overrides $CALLMODAL_BASE_URL).")
    ] = None,
    org: Annotated[str | None, typer.Option("--org", help="Org id to act in (sent as X-CM-Org-Id).")] = None,
    json_output: Annotated[bool, typer.Option("--json", help="Print raw JSON instead of tables.")] = False,
    no_color: Annotated[bool, typer.Option("--no-color", help="Disable coloured output.")] = False,
    version: Annotated[  # noqa: ARG001 - eager option, handled entirely by its callback
        bool,
        typer.Option("--version", callback=_print_version, is_eager=True, help="Print the version and exit."),
    ] = False,
) -> None:
    """CallModal command-line interface."""
    ctx.obj = GlobalOptions(
        profile=profile, api_key=api_key, base_url=base_url, org=org, json=json_output, no_color=no_color
    )


app.add_typer(auth.app)
app.add_typer(calls.app)
app.add_typer(batches.app)
app.add_typer(pathways.app)
app.add_typer(tools.app)
app.add_typer(kb.app)
app.add_typer(voices.app)
app.add_typer(numbers.app)
app.add_typer(webhooks.app)
app.add_typer(mcp.app)
app.add_typer(completion.app)
app.command(name="usage")(usage)
app.command(name="doctor")(doctor)
