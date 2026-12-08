from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from tests.conftest import ROOT
from thermostat_simulator import __version__
from thermostat_simulator.cli import main


def test_version() -> None:
    out = io.StringIO()
    assert main(["version"], out=out) == 0
    assert out.getvalue().strip() == __version__


def test_export_writes_the_packaged_files(tmp_path: Path) -> None:
    out = io.StringIO()
    target = tmp_path / "new" / "folder"
    assert main(["export", "-o", str(target)], out=out) == 0
    written = sorted(path for path in target.rglob("*") if path.is_file())
    assert sorted(out.getvalue().splitlines()) == [str(path) for path in written]
    package = ROOT / "src" / "thermostat_simulator"
    packaged = [*package.glob("openapi/*.yaml"), *package.glob("arazzo/*.yaml")]
    assert len(written) == 11
    assert {p.relative_to(target): p.read_bytes() for p in written} == {
        p.relative_to(package): p.read_bytes() for p in packaged
    }


def test_export_defaults_to_the_current_folder(tmp_path: Path) -> None:
    assert main(["export"], out=io.StringIO()) == 0
    assert (tmp_path / "openapi" / "thermostat-simulator.openapi.yaml").is_file()


def test_export_never_overwrites(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    edited = tmp_path / "arazzo" / "knilb-plan-temperature-soak.arazzo.yaml"
    edited.parent.mkdir()
    edited.write_text("mine", encoding="utf-8")
    assert main(["export", "-o", str(tmp_path)]) == 2
    assert (
        "knilb-plan-temperature-soak.arazzo.yaml already exists; nothing written"
        in capsys.readouterr().err
    )
    assert edited.read_text(encoding="utf-8") == "mine"
    assert not (tmp_path / "openapi").exists()


def test_export_to_a_file_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "file"
    target.touch()
    assert main(["export", "-o", str(target)]) == 2
    assert capsys.readouterr().err.startswith("thermostat-simulator: ")


def test_readings() -> None:
    out = io.StringIO()
    assert main(["readings"], out=out) == 0
    lines = out.getvalue().splitlines()
    assert lines[:2] == ["run\t21", "1\t21.2"]
    assert len(lines) == 26


def test_readings_with_setpoints_and_a_count() -> None:
    out = io.StringIO()
    argv = ["readings", "--setpoint", "17", "--setpoint", "25", "--count", "3"]
    assert main(argv, out=out) == 0
    assert out.getvalue().splitlines()[1] == "1\t18.5\t24.6"


def test_the_readme_image_is_generated() -> None:
    from thermostat_simulator.page.arazzo import plan_named
    from thermostat_simulator.page.images import plan_svg, svg

    image = ROOT / "docs" / "theory-of-operation.svg"
    assert image.read_text(encoding="utf-8") == svg(1), "regenerate with: make docs"
    for name in ("setpoint-sweep", "fan-grid"):
        drawn = (ROOT / "docs" / f"{name}.svg").read_text(encoding="utf-8")
        assert drawn == plan_svg(1, plan_named(name)), "regenerate with: make docs"


def test_the_list_of_calls_is_run_one() -> None:
    from thermostat_simulator.page.walk import sequence_text

    calls = (ROOT / "docs" / "calls-in-run-1.txt").read_text(encoding="utf-8")
    assert calls == sequence_text(1), "regenerate with: make docs"


def test_the_readme_lists_every_plan_and_what_it_reads() -> None:
    from thermostat_simulator.page.arazzo import plans
    from thermostat_simulator.page.walk import case_calls

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for plan in plans():
        assert f"[`{plan.file}`](src/thermostat_simulator/arazzo/{plan.file})" in readme
        if plan.name in ("temperature-check", "fine-sweep"):
            continue  # one reading, in the table of every run, and 50
        for case in plan.cases:
            calls = [c for c in case_calls(1, plan, case) if c.kind != "Setup"]
            reads = ", ".join(str(c.read) for c in calls if c.read is not None)
            assert f"| {reads} |" in readme, plan.name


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
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    block = "run" + readme.split("```text\nrun", 1)[1].split("```", 1)[0]
    out = io.StringIO()
    setpoints = ["21", "17", "25"]
    main(["readings", *(f"--setpoint={s}" for s in setpoints)], out=out)
    expected = [line.split("\t") for line in out.getvalue().splitlines()]
    assert [line.split() for line in block.splitlines()] == expected
