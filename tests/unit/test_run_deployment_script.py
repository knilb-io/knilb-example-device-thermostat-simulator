"""The example run script, with stand-ins for ``curl``, ``knilb`` and ``sleep``."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from tests.conftest import ROOT
from thermostat_simulator.page.arazzo import plans
from thermostat_simulator.readings import RUNS

SCRIPT = ROOT / "examples" / "run-your-deployment-many-times.sh"
STATUS = """
Account:  someone@example.com (someone)

This machine (0a1b2c):
  Deployment:  Thermostat (on my desk) (5f0c7c1e-0000-4000-8000-000000000000)
  Plan:        Thermostat setpoint sweep
  Status:      Ready

Resources:
  Plans          4
"""


@pytest.fixture
def stand_ins(tmp_path: Path) -> Path:
    """A folder with commands that only log how they were called.

    ``knilb status`` prints the file ``status`` and is not logged.
    """
    (tmp_path / "status").write_text(STATUS, encoding="utf-8")
    (tmp_path / "log").touch()
    for name in ("curl", "knilb", "sleep"):
        command = tmp_path / name
        command.write_text(
            "#!/bin/sh\n"
            f'if [ "{name} $1" = "knilb status" ]; then\n'
            f'  cat "{tmp_path}/status"; [ ! -e "{tmp_path}/status-fails" ]; exit\n'
            "fi\n"
            f'echo "{name} $*" >> "{tmp_path}/log"\n'
            f'[ ! -e "{tmp_path}/{name}-fails" ]\n',
            encoding="utf-8",
        )
        command.chmod(0o755)
    return tmp_path


def run_series(
    folder: Path, *args: str, answer: str = "y\n"
) -> tuple[int, str, list[str]]:
    """The exit code, everything printed, and the commands called."""
    env = {**os.environ, "PATH": f"{folder}:{os.environ['PATH']}"}
    result = subprocess.run(
        [SCRIPT, *args],
        env=env,
        input=answer,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    log = (folder / "log").read_text(encoding="utf-8").splitlines()
    return result.returncode, result.stdout, log


def test_sets_each_run_before_starting_it(stand_ins: Path) -> None:
    code, out, log = run_series(stand_ins, "--fast")
    assert code == 0
    assert len(log) == 2 * RUNS
    for run, (put, start) in enumerate(zip(log[::2], log[1::2], strict=True), 1):
        assert "-X PUT http://localhost:8000/simulator " in put
        assert put.endswith(f'-d {{"run": {run}}}')
        assert start == "knilb run"
    assert f"Done: {RUNS} runs." in out
    assert f"To add {RUNS} more, run this script again." in out


def test_takes_the_simulator_and_the_runs(stand_ins: Path) -> None:
    code, out, log = run_series(stand_ins, "--fast", "http://bench:8100", "7", "8")
    assert code == 0
    assert len(log) == 4
    assert "http://bench:8100/simulator " in log[0]
    assert log[0].endswith('{"run": 7}') and log[2].endswith('{"run": 8}')
    assert "Runs:        7 to 8\n" in out


def test_shows_the_plan_and_asks_before_starting(stand_ins: Path) -> None:
    code, out, log = run_series(stand_ins, answer="n\n")
    assert code == 1
    assert log == []
    assert out.startswith(
        "\nPlan:        Thermostat setpoint sweep\n"
        "Deployment:  Thermostat (on my desk)\n"
        "Simulator:   http://localhost:8000\n"
        "Runs:        1 to 25\n"
        "\nThis series is slowed down to stay within the rate limits"
    )
    assert out.endswith("Start? [y/N] Nothing was started.\n")


@pytest.mark.parametrize("answer", ["", "\n", "no\n"])
def test_anything_but_yes_starts_nothing(stand_ins: Path, answer: str) -> None:
    code, _, log = run_series(stand_ins, answer=answer)
    assert (code, log) == (1, [])


def test_waits_between_runs_and_says_why(stand_ins: Path) -> None:
    code, out, log = run_series(stand_ins)
    assert code == 0
    assert log.count("sleep 300") == RUNS - 1
    assert log[-1] == "knilb run"  # no wait after the last run
    assert (
        "This series is slowed down to stay within the rate limits of the Knilb API.\n"
        "The script waits 5 minutes between runs, so 25 runs take about 2 hours.\n"
    ) in out
    waits = re.findall(
        r"Waiting 5 minutes\. Run (\d+) starts at \d\d:\d\d\. About (.+) left\.", out
    )
    assert waits[0] == ("2", "2 hours")
    assert waits[1] == ("3", "1 hour 55 minutes")
    assert waits[-1] == ("25", "5 minutes")


def name_the_plan(folder: Path, name: str) -> None:
    status = STATUS.replace("Thermostat setpoint sweep", name)
    (folder / "status").write_text(status, encoding="utf-8")


@pytest.mark.parametrize("title", [p.title for p in plans()])
@pytest.mark.parametrize("added", ["", " (2)"])
def test_each_plan_has_its_own_pause(stand_ins: Path, title: str, added: str) -> None:
    name_the_plan(stand_ins, title + added)
    _, out, _ = run_series(stand_ins, answer="n\n")
    if title == "Thermostat fine sweep":
        assert "waits 20 minutes between runs, so 25 runs take about 8 hours.\n" in out
    else:
        assert "waits 5 minutes between runs, so 25 runs take about 2 hours.\n" in out
    assert "doesn't know" not in out


def test_the_fine_sweep_waits_longer(stand_ins: Path) -> None:
    name_the_plan(stand_ins, "Thermostat fine sweep")
    code, out, log = run_series(stand_ins)
    assert code == 0
    assert log.count("sleep 1200") == RUNS - 1
    assert "Waiting 20 minutes. Run 3 starts at " in out
    assert " About 7 hours 40 minutes left.\n" in out


def test_a_renamed_plan_gets_the_longest_pause(stand_ins: Path) -> None:
    name_the_plan(stand_ins, "My sweep")
    code, out, log = run_series(stand_ins, "http://localhost:8000", "1", "2")
    assert code == 0
    assert log.count("sleep 1200") == 1
    assert (
        "The script waits 20 minutes between runs, so 2 runs take about 20 minutes.\n"
        "It doesn't know a plan with this name, so it waits as long as it does for\n"
        "the longest plan, the fine sweep.\n"
    ) in out


def test_fast_has_no_pause_and_warns(stand_ins: Path) -> None:
    code, out, log = run_series(stand_ins, "--fast")
    assert code == 0
    assert not [call for call in log if call.startswith("sleep")]
    assert "Fast mode: there is no pause between runs." in out
    assert "leave out --fast: 25 runs then take about 2 hours.\n" in out
    assert "Waiting" not in out


def test_one_run_has_no_pause_to_explain(stand_ins: Path) -> None:
    code, out, log = run_series(stand_ins, "http://localhost:8000", "3", "3")
    assert code == 0
    assert len(log) == 2
    assert "Run:         3\n\nStart?" in out
    assert "Done: 1 run." in out


@pytest.mark.parametrize(
    ("status", "fails"),
    [
        ('Error: authentication failed. Run "knilb auth login".\n', True),
        ("\nThis machine (0a1b2c):  not assigned to a deployment\n", False),
        ("  Deployment:  Bench (5f0c7c1e)\n  Plan:        -\n", False),
    ],
)
def test_without_a_plan_nothing_starts(
    stand_ins: Path, status: str, fails: bool
) -> None:
    (stand_ins / "status").write_text(status, encoding="utf-8")
    if fails:
        (stand_ins / "status-fails").touch()
    code, out, log = run_series(stand_ins)
    assert (code, log) == (1, [])
    assert out.startswith("Can't tell which plan this machine runs.")
    assert f"  {status.strip().splitlines()[0].strip()}\n" in out
    assert out.endswith("Nothing was started.\n")


@pytest.mark.parametrize(
    "args",
    [
        ("--slow",),
        ("http://localhost:8000", "0"),
        ("http://localhost:8000", "1", str(RUNS + 1)),
        ("http://localhost:8000", "5", "4"),
        ("http://localhost:8000", "one"),
        ("http://localhost:8000", "1", "2", "3"),
    ],
)
def test_wrong_arguments_show_the_usage(stand_ins: Path, args: tuple[str, ...]) -> None:
    code, out, log = run_series(stand_ins, *args)
    assert (code, log) == (2, [])
    assert out.startswith("Usage: ")
    assert f"from 1 to {RUNS}." in out


def test_help(stand_ins: Path) -> None:
    code, out, _ = run_series(stand_ins, "--help")
    assert code == 0
    assert out.startswith("Usage: ")


@pytest.mark.parametrize(("command", "calls"), [("curl", 1), ("knilb", 2)])
def test_stops_at_the_first_failure(stand_ins: Path, command: str, calls: int) -> None:
    (stand_ins / f"{command}-fails").touch()
    code, out, log = run_series(stand_ins, "http://localhost:8000", "4")
    assert code != 0
    assert len(log) == calls
    assert "Stopped at run 4. To carry on from there:\n" in out
    assert out.endswith(
        "run-your-deployment-many-times.sh http://localhost:8000 4 25\n"
    )


def test_carrying_on_stays_fast(stand_ins: Path) -> None:
    (stand_ins / "knilb-fails").touch()
    _, out, _ = run_series(stand_ins, "http://localhost:8000", "4", "--fast")
    assert out.endswith(
        "run-your-deployment-many-times.sh --fast http://localhost:8000 4 25\n"
    )
