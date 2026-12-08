from __future__ import annotations

from dataclasses import replace

import pytest

from thermostat_simulator.page import walk
from thermostat_simulator.page.arazzo import Step, plan_named
from thermostat_simulator.readings import RUNS
from thermostat_simulator.thermostat import Thermostat

SETUP = [
    ("Setup", "GET /status", "online is true"),
    ("Setup", "POST /reset", "celsius is 21"),
]


def rows(name: str, case: int = 0) -> list[tuple[str, str, str]]:
    plan = plan_named(name)
    return [
        (group.label, row.request, row.check)
        for group in walk.groups(1, plan, plan.cases[case])
        for row in group.rows
    ]


def test_repeated_clauses_fold_together() -> None:
    read = "GET /temperature"
    sent = "celsius is the value sent"
    near = "celsius within 2.5 of the value sent"
    assert rows("temperature-check") == [*SETUP, ("Steps", read, "celsius 20 to 24")]
    assert rows("temperature-soak") == [
        *SETUP,
        ("Sequence ×6", read, "celsius 20 to 24"),
    ]
    assert rows("setpoint-hold") == [
        *SETUP,
        ("Sequence ×5", 'POST /setpoint {"celsius": 23}', sent),
        ("Sequence ×5", read, near),
    ]
    assert rows("setpoint-sweep") == [
        *SETUP,
        ("Sequence ×9", 'POST /setpoint {"celsius": 17…25}', sent),
        ("Sequence ×9", read, near),
    ]
    assert rows("fine-sweep") == [
        *SETUP,
        ("Sequence ×50", 'POST /setpoint {"celsius": 16.2…26}', sent),
        ("Sequence ×50", read, "celsius 16 to 28"),
    ]
    assert rows("setpoint-step")[2:] == [
        ("Sequence ×4", read, "celsius within 2.5 of the setpoint"),
        ("Sequence ×4", 'POST /setpoint {"celsius": 18…24}', sent),
        ("Sequence ×4", read, near),
    ]
    assert rows("guard-band")[3] == (
        "Sequence ×5",
        read,
        f"{near}, and no more than 1 below it",
    )
    labels = [label for label, _, _ in rows("sweep-with-room-checks")]
    assert (
        labels
        == [*["Setup"] * 3, *["Sequence"] * 2, *["Sequence ×9"] * 2] + ["Sequence"] * 2
    )


def test_airflow_calls_fold_together() -> None:
    limits = "cfm within each clause's own limits, {} in the first"
    assert rows("airflow-check", 0)[2:] == [
        ("Sequence ×3", "GET /airflow?vent=1…3", limits.format("96 to 144"))
    ]
    assert rows("airflow-check", 1)[2:] == [
        (
            "Sequence ×3",
            'POST /fan {"mode": "supply"…"exhaust", "rpm": 900, "damper": 90}',
            "status 200",
        ),
        ("Sequence ×3", "GET /airflow?vent=1", limits.format("96 to 144")),
    ]
    assert rows("fan-grid")[2] == (
        "Sequence ×9",
        'POST /fan {"mode": "supply", "rpm": 600…1200, "damper": 30…90}',
        "rpm is the value sent",
    )


def step(*conditions: str) -> Step:
    return Step("s", "getTemperature", "GET", "/temperature", None, conditions)


def test_checks_in_other_shapes() -> None:
    def check(*steps: Step, sent: list[dict[str, float]] | None = None) -> str:
        return walk.check_text(steps, sent or [{} for _ in steps], [21.0] * len(steps))

    assert check(step("$statusCode == 200")) == "status 200"
    assert check(step("$statusCode == 201")) == "status is 201"
    assert (
        check(step("$response.body#/c == 1"), step("$response.body#/c == 3"))
        == "c is 1…3"
    )
    assert check(step("$response.body#/c > 1")) == "c > a value"
    band = step("$response.body#/c >= 1 && $response.body#/c <= 5")
    assert check(band, sent=[{"c": 2}]) == "c 1 to 5"


def test_unknown_operations_are_refused() -> None:
    odd = replace(step(), operation_id="reboot")
    with pytest.raises(ValueError, match="no operation reboot"):
        walk._answer(Thermostat(), odd)


def test_walk_starts_with_the_run_script() -> None:
    first, second = walk.walk(5)[:2]
    assert (first.caller, first.request) == (
        "Run script",
        'PUT /simulator {"run": 5}',
    )
    assert (second.caller, second.plan, second.label) == (
        "Test runner",
        "knilb-plan-temperature-check.arazzo.yaml",
        "Setup: Thermostat is online and reset",
    )
    with pytest.raises(ValueError):
        walk.walk(RUNS + 1)


def test_a_clause_without_a_summary_is_numbered() -> None:
    plan = plan_named("guard-band")
    labels = [c.label for c in walk.case_calls(1, plan, plan.cases[0])]
    assert labels[2:5] == ["Sequence 1", "Sequence 1", "Sequence 2"]


def test_the_list_of_calls() -> None:
    lines = walk.sequence_text(1).splitlines()
    assert lines[0] == "# Run script"
    assert (
        '  4  GET /temperature -> {"celsius": 21.2}   [setpoint 21, count 1]' in lines
    )
    assert lines[-1].startswith("238  GET /airflow?vent=1 ")
    assert lines[-1].endswith('-> {"cfm": 160}   [fan supply, 1200 rpm, damper 90]')
