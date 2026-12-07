from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from thermostat_simulator import __version__
from thermostat_simulator.api import contract_text
from thermostat_simulator.cli import main


def test_version() -> None:
    out = io.StringIO()
    assert main(["version"], out=out) == 0
    assert out.getvalue().strip() == __version__


def test_contract_to_stdout_and_file(tmp_path: Path) -> None:
    out = io.StringIO()
    assert main(["contract"], out=out) == 0
    assert out.getvalue() == contract_text()
    target = tmp_path / "api.yaml"
    assert main(["contract", "-o", str(target)]) == 0
    assert target.read_text(encoding="utf-8") == contract_text()


def test_readings() -> None:
    out = io.StringIO()
    assert main(["readings"], out=out) == 0
    lines = out.getvalue().splitlines()
    assert lines[:2] == ["run\t21", "1\t21.2"]
    assert len(lines) == 41


def test_readings_with_setpoints_and_a_read() -> None:
    out = io.StringIO()
    argv = ["readings", "--setpoint", "17", "--setpoint", "25", "--read", "3"]
    assert main(argv, out=out) == 0
    assert out.getvalue().splitlines()[1] == "1\t18.5\t24.6"


def test_diagram(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from thermostat_simulator.page.explain import svg

    out = io.StringIO()
    assert main(["diagram"], out=out) == 0
    assert out.getvalue() == svg(1)
    target = tmp_path / "run.svg"
    assert main(["diagram", "--run", "12", "-o", str(target)]) == 0
    assert target.read_text(encoding="utf-8") == svg(12)
    sweep = tmp_path / "sweep.svg"
    assert main(["diagram", "--plan", "setpoint-sweep", "-o", str(sweep)]) == 0
    from thermostat_simulator.page.explain import plan_named, plan_svg

    expected = plan_svg(1, plan_named("setpoint-sweep"))
    assert sweep.read_text(encoding="utf-8") == expected
    assert main(["diagram", "--run", "41"]) == 2
    assert "--run must be 1 to 40" in capsys.readouterr().err


def test_the_readme_image_is_generated() -> None:
    from tests.conftest import ROOT
    from thermostat_simulator.page.explain import plan_named, plan_svg, svg

    image = ROOT / "docs" / "theory-of-operation.svg"
    assert image.read_text(encoding="utf-8") == svg(1), (
        "regenerate with: thermostat-simulator diagram -o docs/theory-of-operation.svg"
    )
    sweep = ROOT / "docs" / "setpoint-sweep.svg"
    assert sweep.read_text(encoding="utf-8") == plan_svg(
        1, plan_named("setpoint-sweep")
    ), (
        "regenerate with: thermostat-simulator diagram --plan setpoint-sweep "
        "-o docs/setpoint-sweep.svg"
    )


def test_the_readme_call_list_is_run_one() -> None:
    from tests.conftest import ROOT
    from thermostat_simulator.page.explain import sequence_text

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    block = readme.split("```calls\n", 1)[1].split("```", 1)[0]
    assert block == sequence_text(1)


def test_serve(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("THERMOSTAT_SIMULATOR_PORT", "8100")
    calls: list[dict[str, Any]] = []

    def run(app: FastAPI, **kwargs: Any) -> None:
        assert isinstance(app, FastAPI)
        calls.append(kwargs)

    assert (
        main(["serve", "--host", "127.0.0.1", "--log-level", "DEBUG"], run_server=run)
        == 0
    )
    assert calls == [
        {"host": "127.0.0.1", "port": 8100, "log_level": "debug", "workers": 1}
    ]


def test_serve_bad_settings(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["serve", "--env-file", "missing.env"]) == 2
    assert "env file not found" in capsys.readouterr().err


def test_the_readme_table_is_the_readings() -> None:
    from tests.conftest import ROOT

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    block = "run" + readme.split("```text\nrun", 1)[1].split("```", 1)[0]
    out = io.StringIO()
    setpoints = ["21", "17", "25"]
    main(["readings", *(f"--setpoint={s}" for s in setpoints)], out=out)
    expected = [line.split("\t") for line in out.getvalue().splitlines()]
    assert [line.split() for line in block.splitlines()] == expected
