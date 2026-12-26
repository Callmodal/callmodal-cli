"""``cm auth``: log in and out, show the calling principal, list profiles (specs/26 §4)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Any

import typer

from callmodal.models import MeView
from cm_cli.config import Config, Profile, config_path, load_config, save_config
from cm_cli.context import BASE_URL_ENV, build_client, client, options, printer, selected_profile
from cm_cli.errors import CliRuntimeError, CliUsageError, handles_errors
from cm_cli.output import Column

app = typer.Typer(name="auth", help="Log in, log out, and inspect credentials.", no_args_is_help=True)

DEFAULT_PROFILE = "default"
KEY_TAIL = 4

WHOAMI_FIELDS = (
    Column("Principal", "principal_type"),
    Column("Role", "role"),
    Column("Org", "org.name"),
    Column("Org id", "org.id"),
    Column("Plan", "org.plan_id"),
    Column("User", "user.email"),
    Column("API key", "api_key.prefix"),
    Column("Key environment", "api_key.environment"),
    Column("Scopes", "scopes"),
)

PROFILE_COLUMNS = (
    Column("Default", "default"),
    Column("Profile", "name"),
    Column("Base URL", "base_url"),
    Column("API key", "api_key"),
    Column("Org", "org_id"),
)


def mask_key(api_key: str) -> str:
    """``…`` plus the last four characters: enough to tell keys apart, never enough to use one."""
    return f"…{api_key[-KEY_TAIL:]}"


def principal_label(me: MeView) -> str:
    """Who the credentials act as: the user's email or the API key's prefix and environment."""
    if me.user is not None:
        return me.user.email
    if me.api_key is not None:
        return f"API key {me.api_key.prefix}… ({me.api_key.environment})"
    return me.principal_type.value


def _store(config: Config, path: Path) -> None:
    """Save the profiles; an unwritable location is reported, not raised as a traceback."""
    try:
        save_config(config, path)
    except OSError as error:
        msg = f"cannot write {path}: {error.strerror or error} (set CALLMODAL_CONFIG to a writable file)"
        raise CliRuntimeError(msg) from error


@app.command()
@handles_errors
def login(
    ctx: typer.Context,
    profile: Annotated[str | None, typer.Option("--profile", "-p", help="Profile name to store.")] = None,
    api_key: Annotated[str | None, typer.Option("--api-key", help="API key (prompted when omitted).")] = None,
    base_url: Annotated[str | None, typer.Option("--base-url", help="API base URL of the profile.")] = None,
    org: Annotated[str | None, typer.Option("--org", help="Org id the profile acts in.")] = None,
    make_default: Annotated[bool, typer.Option("--default", help="Make this the default profile.")] = False,
) -> None:
    """Validate an API key with GET /v1/me and store it as a profile (file mode 0600).

    The profile remembers the API it was checked against: --base-url, else $CALLMODAL_BASE_URL.
    """
    opts = options(ctx)
    name = profile or opts.profile or DEFAULT_PROFILE
    # A pasted key often carries a space or newline, which the API would reject as an unknown key.
    key = (api_key or opts.api_key or str(typer.prompt("API key", hide_input=True))).strip()
    if not key:
        msg = "the API key is empty"
        raise CliUsageError(msg)
    url = base_url or opts.base_url or os.environ.get(BASE_URL_ENV) or None
    org_id = org or opts.org
    with build_client(opts, api_key=key, base_url=url, org_id=org_id) as sdk:
        me = sdk.org.me()
    path = config_path()
    config = load_config(path)
    config.profiles[name] = Profile(api_key=key, base_url=url, org_id=org_id)
    if make_default or config.default_profile is None or config.default_profile not in config.profiles:
        config.default_profile = name
    _store(config, path)
    out = printer(ctx)
    if out.json_output:
        out.json({"profile": name, "default": config.default_profile == name, "me": me})
        return
    out.message(f"Logged in to {me.org.name} as {principal_label(me)} (profile {name}).")


def _remaining_default(config: Config, removed: str) -> str | None:
    if config.default_profile != removed:
        return config.default_profile
    return min(config.profiles) if config.profiles else None


@app.command()
@handles_errors
def logout(
    ctx: typer.Context,
    profile: Annotated[str | None, typer.Option("--profile", "-p", help="Profile to remove.")] = None,
    remove_all: Annotated[bool, typer.Option("--all", help="Remove every profile.")] = False,
) -> None:
    """Remove a stored profile (the selected one by default) or all of them."""
    opts = options(ctx)
    path = config_path()
    config = load_config(path)
    out = printer(ctx)
    if remove_all:
        removed = sorted(config.profiles)
        _store(Config(), path)
        out.message(f"Removed {len(removed)} profile(s).")
        return
    name = profile or opts.profile
    if name is None:
        name, _ = selected_profile(opts, config)
    if name is None or name not in config.profiles:
        msg = f"unknown profile {name!r}; see `cm auth profiles`" if name else "no profile to log out of"
        raise CliUsageError(msg)
    del config.profiles[name]
    config.default_profile = _remaining_default(config, name)
    _store(config, path)
    out.message(f"Removed profile {name}.")


@app.command()
@handles_errors
def whoami(ctx: typer.Context) -> None:
    """Show the principal, org, role and scopes the current credentials act as."""
    with client(ctx) as sdk:
        me = sdk.org.me()
    printer(ctx).record(me, WHOAMI_FIELDS)


@app.command()
@handles_errors
def profiles(ctx: typer.Context) -> None:
    """List stored profiles (API keys masked); `*` marks the default."""
    config = load_config(config_path())
    rows: list[dict[str, Any]] = [
        {
            "name": name,
            "default": "*" if name == config.default_profile else "",
            "base_url": profile.base_url,
            "api_key": mask_key(profile.api_key),
            "org_id": profile.org_id,
        }
        for name, profile in sorted(config.profiles.items())
    ]
    out = printer(ctx)
    if out.json_output:
        out.json([{**row, "default": row["default"] == "*"} for row in rows])
        return
    if not rows:
        out.message("No profiles: run `cm auth login`.")
        return
    out.table(rows, PROFILE_COLUMNS)
