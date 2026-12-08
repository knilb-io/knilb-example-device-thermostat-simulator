from __future__ import annotations

import pytest

from thermostat_simulator.page import charts, images, walk
from thermostat_simulator.page.arazzo import Case, Clause, Plan, plan_named, plans
from thermostat_simulator.page.drawing import FAINT, RED, TEAL
from thermostat_simulator.readings import RUNS


def chart(name: str, case: int = 0, run: int = 3) -> charts.Chart:
    plan = plan_named(name)
    return charts.chart(run, plan, plan.cases[case])


def test_one_reading_is_charted_run_by_run() -> None:
    check = chart("temperature-check")
    assert (check.xlabel, len(check.ticks), check.highlight) == ("Run", RUNS, 2)
    assert check.others == ()
    assert [r.label for r in check.references] == ["check limit 24", "check limit 20"]


def test_every_other_run_is_behind_the_one_shown() -> None:
    sweep = chart("setpoint-sweep")
    assert len(sweep.others) == RUNS - 1
    assert sweep.lines == {
        "": tuple(walk.readings(3, plan_named("setpoint-sweep").file))
    }
    plan = plan_named("setpoint-sweep")
    assert charts.chart_svg(3, plan, plan.cases[0]).count(FAINT) == RUNS - 1


def test_what_each_chart_puts_along_x() -> None:
    assert chart("temperature-soak").xlabel == "Clause"
    assert chart("setpoint-hold").xlabel == "Clause"
    assert chart("fine-sweep").ticks[:2] == ("16.2", "16.4")
    room = chart("sweep-with-room-checks").ticks
    assert (room[0], room[1], room[-1]) == ("21", "17", "21")
    assert chart("airflow-check", 0).ticks == ("1", "2", "3")
    assert chart("airflow-check", 1).ticks == ("supply", "recirculate", "exhaust")
    assert chart("airflow-check", 2).ticks == ("600", "900", "1200")
    assert chart("fan-grid").ticks == ("600", "900", "1200")
    joined = [chart("airflow-check", case).joined for case in range(3)]
    assert joined == [False, False, True]


def test_some_charts_draw_several_lines() -> None:
    assert list(chart("setpoint-step").lines) == ["before", "after"]
    grid = chart("fan-grid", run=1)
    assert grid.lines == {
        "damper 30°": (40, 60, 80),
        "damper 60°": (69, 104, 138),
        "damper 90°": (80, 120, 160),
    }
    assert grid.ylabel == "Airflow, cfm"


def test_the_guard_band_names_its_tighter_limit() -> None:
    labels = [(r.label, r.values[0], r.upper) for r in chart("guard-band").references]
    assert sorted(labels) == [
        ("check limit", 16.5, False),
        ("check limit", 21.5, True),
        ("guard limit", 18.0, False),
        ("setpoint", 19.0, False),
    ]


def test_a_case_that_reads_nothing() -> None:
    case = Case("X", (Clause("Steps", "X", ()),))
    with pytest.raises(ValueError, match="X reads nothing"):
        charts.chart(1, Plan("x.arazzo.yaml", "X", (case,)), case)


@pytest.mark.parametrize("plan", plans(), ids=lambda p: p.name)
def test_every_plan_draws(plan: Plan) -> None:
    for run in (1, 7, RUNS):
        image = images.plan_svg(run, plan)
        assert image.startswith("<svg") and "Knilb" not in image
        assert " fail<" not in image
        for case in plan.cases:
            assert case.name in image


def test_a_failing_step_is_drawn_as_failing() -> None:
    calls = walk.walk(1)[1:3]
    failed = [
        walk.Call(**{**c.__dict__, "passed": i == 0}) for i, c in enumerate(calls)
    ]
    assert images._result(failed) == ("1 of 2 fail", RED)
    assert images._result(calls[:1]) == ("pass", TEAL)
