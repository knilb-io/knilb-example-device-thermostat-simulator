"""The example script that sets the specification's URL in the exported plans."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml

from tests.conftest import ROOT
from thermostat_simulator.cli import main
from thermostat_simulator.page.arazzo import FILES

SCRIPT = ROOT / "examples" / "update-plans-with-your-specification-url.sh"
URL = "https://app.knilb.com/specs/0a1b2c3d-0000-4000-8000-00000000000f"
LOCAL = "http://127.0.0.1:8080/specs/0a1b2c3d-0000-4000-8000-00000000000e"


@pytest.fixture
def exported(tmp_path: Path) -> Path:
    """A folder holding ``knilb-files``, as ``export`` writes it."""
    assert main(["export", "-o", str(tmp_path / "knilb-files")]) == 0
    return tmp_path


def set_url(cwd: Path, *args: str) -> tuple[int, str]:
    result = subprocess.run(
        [SCRIPT, *args],
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    return result.returncode, result.stdout


def contents(folder: Path) -> dict[str, str]:
    files = sorted(folder.rglob("*.yaml"))
    return {str(f.relative_to(folder)): f.read_text(encoding="utf-8") for f in files}


def urls(folder: Path) -> list[str]:
    return [
        yaml.safe_load(text)["sourceDescriptions"][0]["url"]
        for name, text in contents(folder).items()
        if "arazzo/" in name
    ]


def test_sets_the_url_and_changes_nothing_else(exported: Path) -> None:
    before = contents(exported)
    code, out = set_url(exported, URL)
    assert code == 0
    assert urls(exported) == [URL] * len(FILES)
    packaged = "../openapi/thermostat-simulator.openapi.yaml"
    after = {name: t.replace(URL, packaged) for name, t in contents(exported).items()}
    assert after == before
    assert [line.strip() for line in out.splitlines() if line.startswith("  ")] == [
        f"knilb-files/arazzo/{file}" for file in sorted(FILES)
    ]
    assert "Done: 10 plans.\n" in out


def test_can_be_run_again_and_takes_a_folder(exported: Path) -> None:
    (exported / "knilb-files").rename(exported / "my files")
    assert set_url(exported, URL, "my files")[0] == 0
    assert set_url(exported, LOCAL, "my files")[0] == 0
    assert urls(exported) == [LOCAL] * len(FILES)


@pytest.mark.parametrize("extra", ["/", "?tab=operations", "#operations"])
def test_drops_what_follows_the_id(exported: Path, extra: str) -> None:
    assert set_url(exported, URL + extra)[0] == 0
    assert urls(exported) == [URL] * len(FILES)


@pytest.mark.parametrize(
    "url",
    [
        "",
        "/specs/0a1b2c3d…",
        "https://app.knilb.com/specs/0a1b2c3d",
        "https://app.knilb.com/plans/0a1b2c3d-0000-4000-8000-00000000000f",
        "app.knilb.com/specs/0a1b2c3d-0000-4000-8000-00000000000f",
        f"{URL}|e",
        f"{URL}\n{URL}",
    ],
)
def test_any_other_url_changes_nothing(exported: Path, url: str) -> None:
    before = contents(exported)
    code, out = set_url(exported, url)
    assert code == 1
    assert out.startswith("This is not the URL of a specification in Knilb: ")
    assert contents(exported) == before


def test_updates_the_plans_that_are_there(exported: Path) -> None:
    for file in FILES[1:]:
        (exported / "knilb-files" / "arazzo" / file).unlink()
    code, out = set_url(exported, URL)
    assert code == 0
    assert urls(exported) == [URL]
    assert "Done: 1 plan.\n" in out


def test_a_folder_without_plans_changes_nothing(exported: Path) -> None:
    for file in FILES:
        (exported / "knilb-files" / "arazzo" / file).unlink()
    before = contents(exported)
    code, out = set_url(exported, URL)
    assert code == 1
    assert out.startswith("Can't find any plans in knilb-files/arazzo.")
    assert "thermostat-simulator export -o knilb-files\n" in out
    assert contents(exported) == before


def test_a_plan_without_its_url_line_changes_nothing(exported: Path) -> None:
    plan = exported / "knilb-files/arazzo/knilb-plan-setpoint-sweep.arazzo.yaml"
    text = plan.read_text(encoding="utf-8").replace("    url: ", "    link: ")
    plan.write_text(text, encoding="utf-8")
    before = contents(exported)
    code, out = set_url(exported, URL)
    assert code == 1
    assert out.endswith("Nothing was changed.\n")
    assert contents(exported) == before


def test_usage(exported: Path) -> None:
    code, out = set_url(exported, "--help")
    assert code == 0 and out.startswith("Usage: ")
    for args in ((), (URL, "knilb-files", "more")):
        code, out = set_url(exported, *args)
        assert code == 2 and out.startswith("Usage: ")
