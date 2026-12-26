"""The CLI's TOML profile store (specs/26 §4).

Layout::

    default_profile = "default"

    [profiles.default]
    api_key = "cm_live_..."
    base_url = "https://api.callmodal.com"   # optional
    org_id = "..."                            # optional

The file holds API keys, so it is written atomically with mode 0600 inside a 0700 directory.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import tomli_w

from .errors import CliUsageError

CONFIG_ENV = "CALLMODAL_CONFIG"
CONFIG_DIR_NAME = "callmodal"
FILE_MODE = 0o600
DIR_MODE = 0o700


@dataclass(frozen=True)
class Profile:
    """One named set of credentials."""

    api_key: str
    base_url: str | None = None
    org_id: str | None = None

    def to_toml(self) -> dict[str, str]:
        data = {"api_key": self.api_key, "base_url": self.base_url, "org_id": self.org_id}
        return {key: value for key, value in data.items() if value is not None}


@dataclass
class Config:
    """Every profile plus the name of the default one."""

    profiles: dict[str, Profile] = field(default_factory=dict)
    default_profile: str | None = None


def config_path() -> Path:
    """``$CALLMODAL_CONFIG``, else ``$XDG_CONFIG_HOME/callmodal/config.toml``, else under ``~/.config``."""
    override = os.environ.get(CONFIG_ENV)
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / CONFIG_DIR_NAME / "config.toml"


def _text(value: Any, where: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        msg = f"{where} must be a string"
        raise CliUsageError(msg)
    return value


def _profile(name: str, raw: Any, path: Path) -> Profile:
    if not isinstance(raw, dict):
        msg = f"invalid config file {path}: [profiles.{name}] must be a table"
        raise CliUsageError(msg)
    api_key = _text(raw.get("api_key"), f"invalid config file {path}: profiles.{name}.api_key")
    if not api_key:
        msg = f"invalid config file {path}: profiles.{name}.api_key is missing"
        raise CliUsageError(msg)
    return Profile(
        api_key=api_key,
        base_url=_text(raw.get("base_url"), f"invalid config file {path}: profiles.{name}.base_url"),
        org_id=_text(raw.get("org_id"), f"invalid config file {path}: profiles.{name}.org_id"),
    )


def load_config(path: Path) -> Config:
    """Read ``path``; a missing file is an empty config, an unreadable one a usage error."""
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Config()
    except OSError as error:
        msg = f"cannot read config file {path}: {error.strerror or error}"
        raise CliUsageError(msg) from error
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        msg = f"invalid config file {path}: {error}"
        raise CliUsageError(msg) from error
    profiles_raw = raw.get("profiles", {})
    if not isinstance(profiles_raw, dict):
        msg = f"invalid config file {path}: [profiles] must be a table"
        raise CliUsageError(msg)
    profiles = {name: _profile(name, value, path) for name, value in profiles_raw.items()}
    default = _text(raw.get("default_profile"), f"invalid config file {path}: default_profile")
    return Config(profiles=profiles, default_profile=default)


def save_config(config: Config, path: Path) -> None:
    """Write ``config`` atomically: a 0600 temporary file in the same directory replaces ``path``.

    A new directory is 0700. An existing one is tightened only when it is the CLI's own: ``$CALLMODAL_CONFIG``
    may name a file in a shared directory (a project, ``$HOME``, ``/tmp``) whose mode is not ours to change.
    """
    if not path.parent.is_dir():
        path.parent.mkdir(mode=DIR_MODE, parents=True, exist_ok=True)
        path.parent.chmod(DIR_MODE)
    elif path.parent.name == CONFIG_DIR_NAME:
        path.parent.chmod(DIR_MODE)
    document: dict[str, Any] = {}
    if config.default_profile is not None:
        document["default_profile"] = config.default_profile
    document["profiles"] = {name: profile.to_toml() for name, profile in sorted(config.profiles.items())}
    payload = tomli_w.dumps(document).encode("utf-8")
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, FILE_MODE)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
        tmp.chmod(FILE_MODE)
        tmp.replace(path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
