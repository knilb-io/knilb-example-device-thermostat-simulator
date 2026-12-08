from __future__ import annotations

from typing import Any

import pytest

from thermostat_simulator.page import arazzo
from thermostat_simulator.page.arazzo import Comparison, comparisons, holds, parse


def test_text_serves_only_the_packaged_files() -> None:
    assert arazzo.text("knilb-plan-temperature-soak.arazzo.yaml").startswith(
        "# The temperature soak"
    )
    with pytest.raises(KeyError):
        arazzo.text("../openapi/thermostat-simulator.openapi.yaml")


def test_comparisons() -> None:
    found = comparisons("$response.body#/a/b >= 2 && $statusCode == 200")
    assert found == [
        Comparison("$response.body#/a/b", ">=", 2.0),
        Comparison("$statusCode", "==", 200.0),
    ]
    assert [c.field for c in found] == ["b", None]
    assert comparisons("$response.body#/x == 'it''s'")[0].value == "it's"
    assert comparisons("$response.body#/x != null")[0].value is None
    assert comparisons("$response.body#/x == false")[0].value is False
    with pytest.raises(ValueError, match="not a condition"):
        comparisons("$request.body#/x == 1")


@pytest.mark.parametrize(
    ("condition", "status", "body", "expected"),
    [
        ("$statusCode == 200", 200, {}, True),
        ("$statusCode != 200", 200, {}, False),
        ("$response.body#/c > 1 && $response.body#/c < 3", 200, {"c": 2}, True),
        ("$response.body#/c > 1 && $response.body#/c < 3", 200, {"c": 3}, False),
        ("$response.body#/c >= 1", 200, {}, False),
        ("$response.body#/c/d == 1", 200, {"c": 5}, False),
        ("$response.body#/c == null", 200, {}, True),
        ("$response.body#/c <= 1", 200, [], False),
    ],
)
def test_holds(condition: str, status: int, body: Any, expected: bool) -> None:
    assert holds(condition, status, body) is expected


def test_a_file_may_hold_several_cases() -> None:
    document = {
        "info": {"title": "Thermostat two"},
        "workflows": [
            {"workflowId": "a", "summary": "A", "steps": [{"workflowId": "c"}]},
            {"workflowId": "b", "summary": "B", "steps": []},
            {"workflowId": "c", "steps": []},
        ],
    }
    plan = parse("knilb-plan-two.arazzo.yaml", document)
    assert (plan.name, plan.label) == ("two", "Two")
    first, second = plan.cases
    assert (first.name, second.name) == ("A", "B")
    assert [(c.kind, c.summary) for c in first.clauses] == [("Sequence", "")]
    assert second.clauses == ()


def test_plan_named() -> None:
    plan = arazzo.plan_named("temperature-soak")
    assert plan.file == "knilb-plan-temperature-soak.arazzo.yaml"
    with pytest.raises(KeyError):
        arazzo.plan_named("other")


def test_the_clauses_in_order() -> None:
    (check,) = arazzo.plan_named("temperature-check").cases
    (sweep,) = arazzo.plan_named("setpoint-sweep").cases
    assert [c.kind for c in check.clauses] == ["Setup", "Steps"]
    assert [c.kind for c in sweep.clauses] == ["Setup"] + ["Sequence"] * 9
    first = sweep.clauses[1].steps[0]
    assert first.request == 'POST /setpoint {"celsius": 17}'
    assert first.conditions == ("$statusCode == 200", "$response.body#/celsius == 17")


def test_a_query_parameter_is_part_of_the_request() -> None:
    vents, _, _ = arazzo.plan_named("airflow-check").cases
    assert vents.clauses[1].steps[0].request == "GET /airflow?vent=1"
