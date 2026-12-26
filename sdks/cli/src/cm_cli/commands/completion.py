"""``cm completion``: print or install the shell completion script (specs/26 §4)."""

from __future__ import annotations

import os
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from typer._completion_shared import get_completion_script

from cm_cli.context import printer
from cm_cli.errors import CliUsageError, handles_errors

app = typer.Typer(name="completion", help="Shell completion for cm.", no_args_is_help=True)

PROG_NAME = "cm"
COMPLETE_VAR = "_CM_COMPLETE"
RC_MARKER = "# cm shell completion"


class Shell(StrEnum):
    """Shells click can complete for."""

    bash = "bash"
    zsh = "zsh"
    fish = "fish"


def detect_shell() -> Shell:
    """The shell named by ``$SHELL``; anything else is a usage error."""
    name = Path(os.environ.get("SHELL", "")).name
    try:
        return Shell(name)
    except ValueError as error:
        msg = f"cannot detect a supported shell from $SHELL={name!r}; pass --shell bash|zsh|fish"
        raise CliUsageError(msg) from error


def completion_script(shell: Shell) -> str:
    """The completion script for ``cm`` (Typer's format, answered by ``cm_cli.main``)."""
    return get_completion_script(prog_name=PROG_NAME, complete_var=COMPLETE_VAR, shell=shell.value) + "\n"


def script_path(shell: Shell) -> Path:
    """Where ``install`` writes the script (fish loads its completions directory by itself)."""
    home = Path.home()
    if shell is Shell.fish:
        return home / ".config" / "fish" / "completions" / "cm.fish"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else home / ".config"
    return base / "callmodal" / f"completion.{shell.value}"


def rc_path(shell: Shell) -> Path | None:
    """The startup file that must source the script (none for fish)."""
    if shell is Shell.fish:
        return None
    return Path.home() / (".bashrc" if shell is Shell.bash else ".zshrc")


def ensure_sourced(rc: Path, script: Path) -> bool:
    """Append ``source <script>`` under the marker line once; ``True`` when the file changed."""
    rc.parent.mkdir(parents=True, exist_ok=True)
    existing = rc.read_text(encoding="utf-8") if rc.exists() else ""
    if RC_MARKER in existing:
        return False
    separator = "" if not existing or existing.endswith("\n") else "\n"
    with rc.open("a", encoding="utf-8") as handle:
        handle.write(f'{separator}{RC_MARKER}\nsource "{script}"\n')
    return True


ShellOption = Annotated[
    Shell | None, typer.Option("--shell", help="bash, zsh or fish (default: from $SHELL).")
]


@app.command()
@handles_errors
def show(shell: ShellOption = None) -> None:
    """Print the completion script (e.g. `eval "$(cm completion show --shell bash)"`)."""
    typer.echo(completion_script(shell or detect_shell()), nl=False)


@app.command()
@handles_errors
def install(ctx: typer.Context, shell: ShellOption = None) -> None:
    """Write the completion script and source it from the shell's startup file."""
    chosen = shell or detect_shell()
    target = script_path(chosen)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(completion_script(chosen), encoding="utf-8")
    out = printer(ctx)
    out.message(f"Wrote {chosen.value} completion to {target}.")
    rc = rc_path(chosen)
    if rc is not None:
        changed = ensure_sourced(rc, target)
        out.message(f"{'Added it to' if changed else 'Already sourced from'} {rc}; restart your shell.")
