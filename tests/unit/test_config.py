from __future__ import annotations

from pathlib import Path

import pytest

from thermostat_simulator.config import Settings, load_settings


def test_defaults(tmp_path: Path) -> None:
    assert load_settings(environ={}, cwd=tmp_path) == Settings()
    assert Settings().port == 8000


def test_precedence(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        "THERMOSTAT_SIMULATOR_PORT=8001\nTHERMOSTAT_SIMULATOR_HOST=a\n"
    )
    extra = tmp_path / "extra.env"
    extra.write_text(
        "THERMOSTAT_SIMULATOR_PORT=8002\nTHERMOSTAT_SIMULATOR_LOG_LEVEL=\n"
    )
    settings = load_settings(
        extra, environ={"THERMOSTAT_SIMULATOR_PORT": "8003"}, cwd=tmp_path
    )
    assert (settings.host, settings.port, settings.log_level) == ("a", 8003, "INFO")


def test_missing_env_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_settings(tmp_path / "nope.env", environ={}, cwd=tmp_path)


def test_bad_value(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        load_settings(environ={"THERMOSTAT_SIMULATOR_PORT": "0"}, cwd=tmp_path)
