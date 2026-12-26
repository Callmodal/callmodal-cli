"""``cm doctor``: check the installation, the stored configuration, the API and the credentials."""

from __future__ import annotations

import importlib.util
import os
import platform
import stat
from dataclasses import asdict, dataclass
from pathlib import Path

import typer

import callmodal
from callmodal import APIConnectionError, APIStatusError, CallModalError
from cm_cli import __version__
from cm_cli.commands.auth import mask_key, principal_label
from cm_cli.config import Config, config_path, load_config
from cm_cli.context import (
    API_KEY_ENV,
    BASE_URL_ENV,
    GlobalOptions,
    ResolvedAuth,
    build_client,
    options,
    printer,
    resolve,
)
from cm_cli.errors import EXIT_API, CliUsageError, describe_api_error, handles_errors
from cm_cli.output import Column

OK = "ok"
WARN = "warn"
FAIL = "fail"
OTHERS_CAN_ACCESS = 0o077
# The SDK client needs a key even for GET /v1/health, which ignores it.
NO_KEY = "none"

COLUMNS = (Column("Check", "name"), Column("Status", "status"), Column("Detail", "detail"))


@dataclass(frozen=True)
class Check:
    """One line of the report."""

    name: str
    status: str
    detail: str


def check_versions() -> Check:
    detail = f"cm {__version__}, callmodal SDK {callmodal.__version__}, Python {platform.python_version()}"
    return Check("versions", OK, detail)


def check_mcp_extra() -> Check:
    if importlib.util.find_spec("cm_mcp") is not None:
        return Check("mcp extra", OK, "installed: `cm mcp stdio` is available")
    return Check(
        "mcp extra", OK, "not installed (optional; Python 3.12 only): pip install 'callmodal-cli[mcp]'"
    )


def check_config(path: Path) -> tuple[Check, Config | None]:
    """The config file and, when it is readable, its contents (a missing file is an empty config)."""
    try:
        config = load_config(path)
    except CliUsageError as error:
        return Check("config file", FAIL, error.message), None
    if not path.exists():
        return Check("config file", OK, f"{path} does not exist yet (`cm auth login` creates it)"), config
    detail = f"{path}: {len(config.profiles)} profile(s)"
    if os.name == "posix" and stat.S_IMODE(path.stat().st_mode) & OTHERS_CAN_ACCESS:
        return Check("config file", WARN, f"{detail}; others can read your keys: chmod 600 {path}"), config
    return Check("config file", OK, detail), config


def key_source(opts: GlobalOptions, auth: ResolvedAuth) -> str:
    if opts.api_key:
        return "--api-key"
    if os.environ.get(API_KEY_ENV):
        return f"${API_KEY_ENV}"
    return f"profile {auth.profile}"


def check_credentials(opts: GlobalOptions, config: Config) -> tuple[Check, ResolvedAuth | None]:
    try:
        auth = resolve(opts, config)
    except CliUsageError as error:
        return Check("credentials", FAIL, error.message), None
    return Check("credentials", OK, f"key {mask_key(auth.api_key)} from {key_source(opts, auth)}"), auth


def check_api(opts: GlobalOptions, auth: ResolvedAuth | None) -> list[Check]:
    """Reachability (GET /v1/health, no authentication), then the key itself (GET /v1/me)."""
    base_url = auth.base_url if auth else opts.base_url or os.environ.get(BASE_URL_ENV) or None
    api_key = auth.api_key if auth else NO_KEY
    with build_client(opts, api_key=api_key, base_url=base_url, org_id=auth.org_id if auth else None) as sdk:
        try:
            sdk.health.get()
        except APIConnectionError as error:
            return [Check("API", FAIL, f"cannot reach {sdk.base_url}: {error.message}")]
        except CallModalError as error:
            detail = describe_api_error(error) if isinstance(error, APIStatusError) else str(error)
            return [Check("API", FAIL, f"{sdk.base_url} is not healthy: {detail}")]
        checks = [Check("API", OK, f"{sdk.base_url} is reachable")]
        if auth is None:
            return checks
        try:
            me = sdk.org.me()
        except CallModalError as error:
            detail = describe_api_error(error) if isinstance(error, APIStatusError) else str(error)
            return [*checks, Check("authentication", FAIL, detail)]
    return [*checks, Check("authentication", OK, f"{principal_label(me)} in {me.org.name}")]


@handles_errors
def doctor(ctx: typer.Context) -> None:
    """Check versions, the config file, credentials and the API; exit 1 when a check fails.

    Only the configured CallModal API is contacted (GET /v1/health and GET /v1/me).
    """
    opts = options(ctx)
    config_check, config = check_config(config_path())
    checks = [check_versions(), check_mcp_extra(), config_check]
    auth: ResolvedAuth | None = None
    if config is not None:
        credentials, auth = check_credentials(opts, config)
        checks.append(credentials)
    checks += check_api(opts, auth)
    healthy = all(check.status != FAIL for check in checks)
    out = printer(ctx)
    if out.json_output:
        out.json({"ok": healthy, "checks": [asdict(check) for check in checks]})
    else:
        out.table(checks, COLUMNS)
        out.message("Everything works." if healthy else "Some checks failed.")
    if not healthy:
        raise typer.Exit(EXIT_API)
