"""Settings, read from the environment, ``--env-file`` and ``./.env``.

Settings come from the process environment, ``--env-file`` and ``./.env`` (in that
order of precedence), then defaults. Empty values count as unset.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field

PREFIX = "THERMOSTAT_SIMULATOR_"

ENV_VARS: dict[str, str] = {
    f"{PREFIX}{name.upper()}": name for name in ("host", "port", "log_level")
}


class Settings(BaseModel):
    """Validated configuration."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    host: str = "0.0.0.0"  # binds the bench LAN by design
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: str = "INFO"


def load_settings(
    env_file: Path | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    cwd: Path | None = None,
) -> Settings:
    """Merge the sources in precedence order and validate.

    Raises:
        FileNotFoundError: ``env_file`` was given but does not exist.
        ValueError: a value fails validation.
    """
    sources: list[Mapping[str, str | None]] = []
    local_env = (cwd or Path.cwd()) / ".env"
    if local_env.is_file():
        sources.append(dotenv_values(local_env))
    if env_file is not None:
        if not env_file.is_file():
            raise FileNotFoundError(f"env file not found: {env_file}")
        sources.append(dotenv_values(env_file))
    sources.append(os.environ if environ is None else environ)
    data: dict[str, str] = {}
    for source in sources:  # later sources win; empty values count as unset
        data.update({ENV_VARS[k]: v for k, v in source.items() if k in ENV_VARS and v})
    return Settings.model_validate(data)
