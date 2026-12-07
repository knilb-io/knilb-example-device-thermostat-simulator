"""The example run script, with stand-ins for ``curl`` and ``knilb``."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from tests.conftest import ROOT

SCRIPT = ROOT / "examples" / "run-series.sh"


@pytest.fixture
def stand_ins(tmp_path: Path) -> Path:
    """A folder with a ``curl`` and a ``knilb`` that only log how they were called."""
    for name in ("curl", "knilb"):
        command = tmp_path / name
        command.write_text(
            f'#!/bin/sh\necho "{name} $*" >> "{tmp_path}/log"\n'
            f'[ ! -e "{tmp_path}/{name}-fails" ]\n',
            encoding="utf-8",
        )
        command.chmod(0o755)
    return tmp_path


def run_series(folder: Path, *args: str) -> tuple[int, list[str]]:
    env = {**os.environ, "PATH": f"{folder}:{os.environ['PATH']}"}
    result = subprocess.run([SCRIPT, *args], env=env, capture_output=True, check=False)
    return result.returncode, (folder / "log").read_text(encoding="utf-8").splitlines()


def test_sets_each_run_before_starting_it(stand_ins: Path) -> None:
    code, log = run_series(stand_ins)
    assert code == 0
    assert len(log) == 80
    for run, (put, start) in enumerate(zip(log[::2], log[1::2], strict=True), 1):
        assert "-X PUT http://localhost:8000/simulator/run" in put
        assert put.endswith(f'-d {{"run": {run}}}')
        assert start == "knilb run"


def test_takes_the_simulator_and_the_runs(stand_ins: Path) -> None:
    code, log = run_series(stand_ins, "http://bench:8100", "7", "8")
    assert code == 0
    assert len(log) == 4
    assert "http://bench:8100/simulator/run" in log[0]
    assert log[0].endswith('{"run": 7}') and log[2].endswith('{"run": 8}')


@pytest.mark.parametrize(("command", "calls"), [("curl", 1), ("knilb", 2)])
def test_stops_at_the_first_failure(stand_ins: Path, command: str, calls: int) -> None:
    (stand_ins / f"{command}-fails").touch()
    code, log = run_series(stand_ins)
    assert code != 0
    assert len(log) == calls
