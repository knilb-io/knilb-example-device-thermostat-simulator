"""The Arazzo files fit the Thermostat Simulator API, and behave as described.

The structural checks follow what Knilb's public documentation says its Arazzo
import accepts (https://docs.knilb.com/reference/arazzo-files/). The behaviour
checks play each workflow against the app with a small evaluator for the
conditions the files use, over every run.
"""

from __future__ import annotations

import operator
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient

from tests.conftest import ROOT
from thermostat_simulator.api import load_contract
from thermostat_simulator.readings import RUNS

ARAZZO = ROOT / "src" / "thermostat_simulator" / "arazzo"
CHECK = ARAZZO / "knilb-plan-temperature-check.arazzo.yaml"
SOAK = ARAZZO / "knilb-plan-temperature-soak.arazzo.yaml"
HOLD = ARAZZO / "knilb-plan-setpoint-hold.arazzo.yaml"
SWEEP = ARAZZO / "knilb-plan-setpoint-sweep.arazzo.yaml"
PLANS = [CHECK, SOAK, HOLD, SWEEP]
IDS = ["check", "soak", "hold", "sweep"]
CONTRACT = ROOT / "src" / "thermostat_simulator" / "openapi" / "thermostat.openapi.yaml"

COMPARISONS: dict[str, Callable[[Any, Any], bool]] = {
    "==": operator.eq,
    "!=": operator.ne,
    ">=": operator.ge,
    "<=": operator.le,
    ">": operator.gt,
    "<": operator.lt,
}
COMPARISON = re.compile(
    r"^(\$statusCode|\$response\.body#(?:/[A-Za-z0-9_]+)+) (==|!=|>=|<=|>|<) (.+)$"
)


def load(path: Path) -> dict[str, Any]:
    document: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return document


def operations() -> dict[str, tuple[str, str]]:
    return {
        operation["operationId"]: (method.upper(), path)
        for path, item in load_contract()["paths"].items()
        for method, operation in item.items()
    }


def literal(text: str) -> Any:
    if text in ("true", "false", "null"):
        return {"true": True, "false": False, "null": None}[text]
    if text.startswith("'") and text.endswith("'"):
        return text[1:-1].replace("''", "'")
    return float(text)


def comparisons(condition: str) -> Iterator[tuple[str, str, Any]]:
    for part in condition.split(" && "):
        match = COMPARISON.match(part)
        assert match, f"not a condition this file may use: {part!r}"
        address, op, value = match.groups()
        yield address, op, literal(value)


def holds(condition: str, status: int, body: Any) -> bool:
    for address, op, expected in comparisons(condition):
        if address == "$statusCode":
            actual: Any = status
        else:
            actual = body
            for key in address.split("#", 1)[1].strip("/").split("/"):
                actual = actual.get(key) if isinstance(actual, dict) else None
        if actual is None and op not in ("==", "!="):
            return False
        if not COMPARISONS[op](actual, expected):
            return False
    return True


def workflows(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {w["workflowId"]: w for w in document["workflows"]}


def cases(document: dict[str, Any]) -> list[dict[str, Any]]:
    """Workflows no other workflow names, as the import makes them into cases."""
    named: set[str] = set()
    for workflow in document["workflows"]:
        named.update(workflow.get("dependsOn", []))
        named.update(s["workflowId"] for s in workflow["steps"] if "workflowId" in s)
    return [w for w in document["workflows"] if w["workflowId"] not in named]


def clauses(document: dict[str, Any], case: dict[str, Any]) -> list[list[Any]]:
    """The case's clauses in run order: setups, then sequences."""
    by_id = workflows(document)
    found = [by_id[name]["steps"] for name in case.get("dependsOn", [])]
    own = [s for s in case["steps"] if "operationId" in s]
    if own:
        found.append(own)
    found.extend(
        by_id[s["workflowId"]]["steps"] for s in case["steps"] if "workflowId" in s
    )
    return found


def run_case(
    client: TestClient, document: dict[str, Any]
) -> tuple[list[str], list[float]]:
    """Run the file's one case: the stepIds that failed, and every reading."""
    by_operation = operations()
    (case,) = cases(document)
    failed, readings = [], []
    for clause in clauses(document, case):
        for step in clause:
            method, path = by_operation[step["operationId"]]
            payload = step.get("requestBody", {}).get("payload")
            response = client.request(method, path, json=payload)
            body = response.json()
            if step["operationId"] == "getTemperature" and response.is_success:
                readings.append(body["celsius"])
            criteria = [c["condition"] for c in step["successCriteria"]]
            if not all(holds(c, response.status_code, body) for c in criteria):
                failed.append(step["stepId"])
    return failed, readings


@pytest.mark.parametrize("path", PLANS, ids=IDS)
def test_files_fit_the_import(path: Path) -> None:
    document = load(path)
    assert document["arazzo"] in {"1.0.0", "1.0.1", "1.1.0"}
    assert len(document["info"]["title"]) <= 80
    assert len(document["info"]["summary"]) <= 255
    (source,) = document["sourceDescriptions"]
    assert source["type"] == "openapi"
    assert (path.parent / source["url"]).resolve() == CONTRACT
    known = operations()
    ids = [w["workflowId"] for w in document["workflows"]]
    assert len(ids) == len(set(ids))
    (case,) = cases(document)
    setup = clauses(document, case)[0]
    assert [s["operationId"] for s in setup] == ["getStatus", "resetThermostat"]
    for workflow in document["workflows"]:
        assert len(workflow["summary"]) <= 80
        assert len(workflow.get("description", "")) <= 255
        for step in workflow["steps"]:
            if "workflowId" in step:
                assert step["workflowId"] in ids
                continue
            assert step["operationId"] in known
            conditions = [c["condition"] for c in step["successCriteria"]]
            statuses = [c for c in conditions if "$statusCode" in c]
            assert len(statuses) <= 1, step["stepId"]
            for condition in conditions:
                assert list(comparisons(condition))
            if step["operationId"] == "setSetpoint":
                assert "celsius" in step["requestBody"]["payload"]


def sequences(path: Path) -> list[list[dict[str, Any]]]:
    document = load(path)
    (case,) = cases(document)
    return clauses(document, case)[1:]


def test_each_sweep_clause_sends_a_different_setpoint() -> None:
    sent = []
    for clause in sequences(SWEEP):
        assert [s["operationId"] for s in clause] == ["setSetpoint", "getTemperature"]
        sent.append(clause[0]["requestBody"]["payload"]["celsius"])
    assert sent == list(range(17, 26))


def test_each_hold_clause_sends_the_same_setpoint() -> None:
    sent = []
    for clause in sequences(HOLD):
        assert [s["operationId"] for s in clause] == ["setSetpoint", "getTemperature"]
        sent.append(clause[0]["requestBody"]["payload"]["celsius"])
    assert sent == [23] * 5


def test_each_soak_clause_only_reads() -> None:
    shapes = [[s["operationId"] for s in clause] for clause in sequences(SOAK)]
    assert shapes == [["getTemperature"]] * 6


def put_run(client: TestClient, run: int) -> None:
    assert client.put("/simulator", json={"run": run}).status_code == 200


def test_every_plan_passes_on_every_run(client: TestClient) -> None:
    for run in range(1, RUNS + 1):
        put_run(client, run)
        for path in PLANS:
            assert run_case(client, load(path))[0] == [], path.name


def test_what_ran_before_does_not_change_readings(client: TestClient) -> None:
    def series(order: list[Path]) -> dict[str, list[list[float]]]:
        found: dict[str, list[list[float]]] = {p.name: [] for p in order}
        for run in range(1, RUNS + 1):
            put_run(client, run)
            for path in order:
                found[path.name].append(run_case(client, load(path))[1])
        return found

    assert series(PLANS) == series(PLANS[::-1])


def test_the_explanation_plays_the_files(client: TestClient) -> None:
    """The page's steps, results and readings are what the Arazzo files produce."""
    from thermostat_simulator.page import arazzo, explain

    assert set(arazzo.FILES) == {p.name for p in ARAZZO.glob("*.arazzo.yaml")}
    assert [p.file for p in arazzo.plans()] == [p.name for p in PLANS]
    for run in (1, 17, RUNS):
        put_run(client, run)
        steps = {c.step_id for c in explain.walk(run) if c.passed is False}
        assert steps == set()
        for plan, path in zip(arazzo.plans(), PLANS, strict=True):
            document = load(path)
            (case,) = cases(document)
            shape = [
                [s["operationId"] for s in clause] for clause in clauses(document, case)
            ]
            assert shape == [[s.operation_id for s in c.steps] for c in plan.clauses]
            assert run_case(client, document)[1] == explain.readings(run, plan.file)


def test_the_shapes_within_one_run(client: TestClient) -> None:
    sweep = run_case(client, load(SWEEP))[1]
    error = [
        abs(value - setpoint)
        for value, setpoint in zip(sweep, range(17, 26), strict=True)
    ]
    assert max(error) in (error[0], error[-1])
    assert error[0] > error[2] and error[-1] > error[-3]
    for path in (HOLD, SOAK):
        values = run_case(client, load(path))[1]
        assert values == sorted(values)
        assert values[-1] > values[0]
