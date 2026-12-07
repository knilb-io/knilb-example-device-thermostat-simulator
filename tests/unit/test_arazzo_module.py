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


def test_a_file_must_hold_one_case() -> None:
    document = {
        "info": {"title": "Two"},
        "workflows": [
            {"workflowId": "a", "summary": "A", "steps": []},
            {"workflowId": "b", "summary": "B", "steps": []},
        ],
    }
    with pytest.raises(ValueError, match="holds 2 cases, not one"):
        parse("two.arazzo.yaml", document)


def test_the_clauses_in_order() -> None:
    check, _, _, sweep = arazzo.plans()
    assert check.name == "temperature-check"
    assert [c.kind for c in check.clauses] == ["Setup", "Steps"]
    assert [c.kind for c in sweep.clauses] == ["Setup"] + ["Sequence"] * 9
    first = sweep.clauses[1].steps[0]
    assert first.request == 'POST /setpoint {"celsius": 17}'
    assert first.conditions == ("$statusCode == 200", "$response.body#/celsius == 17")
