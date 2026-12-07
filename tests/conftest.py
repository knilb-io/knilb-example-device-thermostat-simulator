"""Shared fixtures: a fresh thermostat and an app client around it."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from thermostat_simulator.api import create_app
from thermostat_simulator.thermostat import Thermostat

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    for key in list(os.environ):
        if key.startswith("THERMOSTAT_SIMULATOR_"):
            monkeypatch.delenv(key, raising=False)


@pytest.fixture
def thermostat() -> Thermostat:
    return Thermostat()


@pytest.fixture
def client(thermostat: Thermostat) -> Iterator[TestClient]:
    with TestClient(create_app(thermostat)) as client:
        yield client
