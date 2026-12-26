"""Global options and credential resolution (specs/26 §4).

Each setting resolves as: command-line flag > environment variable > selected profile > SDK default.
The profile is ``--profile``, else ``$CALLMODAL_PROFILE``, else the config's ``default_profile``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import typer

from callmodal import AsyncCallModal, CallModal

from .config import Config, Profile, config_path, load_config
from .errors import CliUsageError
from .output import Printer

API_KEY_ENV = "CALLMODAL_API_KEY"
BASE_URL_ENV = "CALLMODAL_BASE_URL"
ORG_ENV = "CALLMODAL_ORG_ID"
PROFILE_ENV = "CALLMODAL_PROFILE"


@dataclass
class GlobalOptions:
    """The options every command shares; the app callback stores them on ``typer.Context.obj``."""

    profile: str | None = None
    api_key: str | None = None
    base_url: str | None = None
    org: str | None = None
    json: bool = False
    no_color: bool = False
    base_url_used: str | None = None


@dataclass(frozen=True)
class ResolvedAuth:
    """The credentials a command calls the API with."""

    api_key: str
    base_url: str | None
    org_id: str | None
    profile: str | None


def options(ctx: typer.Context) -> GlobalOptions:
    """The global options of the running command (defaults when a test invokes a command directly)."""
    obj = ctx.find_root().obj
    if isinstance(obj, GlobalOptions):
        return obj
    fresh = GlobalOptions()
    ctx.find_root().obj = fresh
    return fresh


def _env(name: str) -> str | None:
    return os.environ.get(name) or None


def selected_profile_name(opts: GlobalOptions, config: Config) -> tuple[str | None, bool]:
    """The profile to use and whether it was named explicitly (flag or environment)."""
    explicit = opts.profile or _env(PROFILE_ENV)
    if explicit:
        return explicit, True
    return config.default_profile, False


def selected_profile(opts: GlobalOptions, config: Config) -> tuple[str | None, Profile | None]:
    """The selected profile; a profile named by flag, environment or ``default_profile`` must exist."""
    name, explicit = selected_profile_name(opts, config)
    if name is None:
        return None, None
    profile = config.profiles.get(name)
    if profile is None:
        source = "" if explicit else " (default_profile in the config file)"
        msg = f"unknown profile {name!r}{source}; see `cm auth profiles`"
        raise CliUsageError(msg)
    return name, profile


def resolve(opts: GlobalOptions, config: Config | None = None) -> ResolvedAuth:
    """Credentials by precedence flag > environment > profile; no API key anywhere is a usage error."""
    loaded = config if config is not None else load_config(config_path())
    name, profile = selected_profile(opts, loaded)
    api_key = opts.api_key or _env(API_KEY_ENV) or (profile.api_key if profile else None)
    if not api_key:
        msg = "no API key: run `cm auth login`, pass --api-key, or set CALLMODAL_API_KEY"
        raise CliUsageError(msg)
    base_url = opts.base_url or _env(BASE_URL_ENV) or (profile.base_url if profile else None)
    org_id = opts.org or _env(ORG_ENV) or (profile.org_id if profile else None)
    return ResolvedAuth(api_key=api_key, base_url=base_url, org_id=org_id, profile=name)


def build_client(opts: GlobalOptions, *, api_key: str, base_url: str | None, org_id: str | None) -> CallModal:
    """An SDK client for these credentials; remembers its base URL for connection error messages."""
    client = CallModal(api_key=api_key, base_url=base_url, org_id=org_id)
    opts.base_url_used = client.base_url
    return client


def build_async_client(
    opts: GlobalOptions, *, api_key: str, base_url: str | None, org_id: str | None
) -> AsyncCallModal:
    """The async flavour of :func:`build_client` (``cm mcp stdio`` serves tool calls concurrently)."""
    client = AsyncCallModal(api_key=api_key, base_url=base_url, org_id=org_id)
    opts.base_url_used = client.base_url
    return client


def client(ctx: typer.Context) -> CallModal:
    """An SDK client for the running command's resolved credentials (use it as a context manager)."""
    opts = options(ctx)
    auth = resolve(opts)
    return build_client(opts, api_key=auth.api_key, base_url=auth.base_url, org_id=auth.org_id)


def printer(ctx: typer.Context) -> Printer:
    """The output writer for the running command's ``--json``/``--no-color`` options."""
    opts = options(ctx)
    return Printer(json_output=opts.json, no_color=opts.no_color)
