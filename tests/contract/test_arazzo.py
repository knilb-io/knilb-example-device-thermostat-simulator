"""The Arazzo files fit the Thermostat Simulator API, and behave as described.

The structural checks follow what Knilb's public documentation says its Arazzo
import accepts (https://docs.knilb.com/reference/arazzo-files/). The behaviour
checks play each workflow against the app with a small evaluator for the
conditions the files use, over every run.
"""

from __future__ import annotations

import functools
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
IDS = [
    "temperature-check",
    "temperature-soak",
    "setpoint-hold",
    "setpoint-sweep",
    "fine-sweep",
    "sweep-with-room-checks",
    "setpoint-step",
    "guard-band",
    "airflow-check",
    "fan-grid",
]
PLANS = [ARAZZO / f"knilb-plan-{name}.arazzo.yaml" for name in IDS]
CHECK, SOAK, HOLD, SWEEP, FINE, ROOM, STEP, GUARD, AIRFLOW, GRID = PLANS
CONTRACT = ROOT / "src/thermostat_simulator/openapi/thermostat-simulator.openapi.yaml"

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


@functools.cache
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


READS = {"getTemperature": "celsius", "getAirflow": "cfm"}


def run_plan(
    client: TestClient, document: dict[str, Any]
) -> tuple[list[str], list[float]]:
    """Run the file's cases in order: the stepIds that failed, and every reading."""
    by_operation = operations()
    failed, readings = [], []
    for case in cases(document):
        for step in (s for clause in clauses(document, case) for s in clause):
            method, path = by_operation[step["operationId"]]
            payload = step.get("requestBody", {}).get("payload")
            query = {p["name"]: p["value"] for p in step.get("parameters", [])}
            response = client.request(method, path, params=query, json=payload)
            body = response.json()
            if step["operationId"] in READS and response.is_success:
                readings.append(body[READS[step["operationId"]]])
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
    for case in cases(document):
        assert case["summary"]
        setup = clauses(document, case)[0]
        assert [s["operationId"] for s in setup][:2] == ["getStatus", "resetThermostat"]
    for workflow in document["workflows"]:
        assert len(workflow.get("summary", "")) <= 80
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
            payload = step.get("requestBody", {}).get("payload", {})
            parameters = [(p["name"], p["in"]) for p in step.get("parameters", [])]
            assert (set(payload), parameters) == {
                "setSetpoint": ({"celsius"}, []),
                "setFan": ({"mode", "rpm", "damper"}, []),
                "getAirflow": (set(), [("vent", "query")]),
            }.get(step["operationId"], (set(), []))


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


def shapes(path: Path) -> list[list[str]]:
    return [[s["operationId"] for s in clause] for clause in sequences(path)]


def sent(path: Path, operation: str) -> list[dict[str, Any]]:
    return [
        step["requestBody"]["payload"]
        for clause in sequences(path)
        for step in clause
        if step["operationId"] == operation
    ]


def test_the_fine_sweep_sends_50_setpoints_and_checks_one_range() -> None:
    assert shapes(FINE) == [["setSetpoint", "getTemperature"]] * 50
    setpoints = [p["celsius"] for p in sent(FINE, "setSetpoint")]
    assert setpoints == [round(16.2 + 0.2 * i, 1) for i in range(50)]
    ranges = {str(clause[1]["successCriteria"]) for clause in sequences(FINE)}
    assert len(ranges) == 1


def test_the_sweep_with_room_checks_reads_the_room_on_both_sides() -> None:
    room = ["resetThermostat", "getTemperature"]
    sweep = [["setSetpoint", "getTemperature"]] * 9
    assert shapes(ROOM) == [room, *sweep, room]
    assert [p["celsius"] for p in sent(ROOM, "setSetpoint")] == list(range(17, 26))
    document = load(ROOM)
    (case,) = cases(document)
    assert clauses(document, case)[0][-1]["operationId"] == "getTemperature"


def test_the_setpoint_step_describes_each_of_its_reads() -> None:
    assert shapes(STEP) == [["getTemperature", "setSetpoint", "getTemperature"]] * 4
    setpoints = [p["celsius"] for p in sent(STEP, "setSetpoint")]
    assert setpoints == [18, 20, 22, 24]
    described = [
        step["description"]
        for clause in sequences(STEP)
        for step in clause
        if step["operationId"] == "getTemperature"
    ]
    assert described == [
        f"Read {when} {setpoint} °C"
        for setpoint in setpoints
        for when in ("before", "after")
    ]


def test_the_guard_band_has_three_separate_limits_and_no_summaries() -> None:
    document = load(GUARD)
    (case,) = cases(document)
    named = [s["workflowId"] for s in case["steps"]]
    assert all("summary" not in workflows(document)[name] for name in named)
    for clause, payload in zip(
        sequences(GUARD), sent(GUARD, "setSetpoint"), strict=True
    ):
        setpoint = payload["celsius"]
        conditions = [c["condition"] for c in clause[1]["successCriteria"]]
        assert [next(comparisons(c))[1:] for c in conditions[1:]] == [
            (">=", setpoint - 2.5),
            (">=", setpoint - 1),
            ("<=", setpoint + 2.5),
        ]
        assert all(" && " not in c for c in conditions)


def test_the_airflow_check_changes_one_thing_in_each_case() -> None:
    document = load(AIRFLOW)
    vents, modes, speeds = (clauses(document, c)[1:] for c in cases(document))
    assert [c[0]["parameters"][0]["value"] for c in vents] == [1, 2, 3]
    assert [c[0]["requestBody"]["payload"] for c in modes] == [
        {"mode": mode, "rpm": 900, "damper": 90}
        for mode in ("supply", "recirculate", "exhaust")
    ]
    assert [c[0]["requestBody"]["payload"] for c in speeds] == [
        {"mode": "supply", "rpm": rpm, "damper": 90} for rpm in (600, 900, 1200)
    ]


def test_the_fan_grid_sends_the_speed_and_the_damper_in_one_call() -> None:
    assert shapes(GRID) == [["setFan", "getAirflow"]] * 9
    assert sent(GRID, "setFan") == [
        {"mode": "supply", "rpm": rpm, "damper": damper}
        for damper in (30, 60, 90)
        for rpm in (600, 900, 1200)
    ]


def put_run(client: TestClient, run: int) -> None:
    assert client.put("/simulator", json={"run": run}).status_code == 200


def test_every_plan_passes_on_every_run(client: TestClient) -> None:
    for run in range(1, RUNS + 1):
        put_run(client, run)
        for path in PLANS:
            assert run_plan(client, load(path))[0] == [], path.name


def test_what_ran_before_does_not_change_readings(client: TestClient) -> None:
    def series(order: list[Path]) -> dict[str, list[list[float]]]:
        found: dict[str, list[list[float]]] = {p.name: [] for p in order}
        for run in range(1, RUNS + 1):
            put_run(client, run)
            for path in order:
                found[path.name].append(run_plan(client, load(path))[1])
        return found

    assert series(PLANS) == series(PLANS[::-1])


def test_the_explanation_plays_the_files(client: TestClient) -> None:
    """The page's steps, results and readings are what the Arazzo files produce."""
    from thermostat_simulator.page import arazzo, walk

    assert set(arazzo.FILES) == {p.name for p in ARAZZO.glob("*.arazzo.yaml")}
    assert [p.file for p in arazzo.plans()] == [p.name for p in PLANS]
    for run in (1, 17, RUNS):
        put_run(client, run)
        steps = {c.label for c in walk.walk(run) if c.passed is False}
        assert steps == set()
        for plan, path in zip(arazzo.plans(), PLANS, strict=True):
            document = load(path)
            assert [
                [[s["operationId"] for s in clause] for clause in clauses(document, c)]
                for c in cases(document)
            ] == [
                [[s.operation_id for s in clause.steps] for clause in case.clauses]
                for case in plan.cases
            ]
            assert run_plan(client, document)[1] == walk.readings(run, plan.file)


def test_the_shapes_within_one_run(client: TestClient) -> None:
    sweep = run_plan(client, load(SWEEP))[1]
    error = [
        abs(value - setpoint)
        for value, setpoint in zip(sweep, range(17, 26), strict=True)
    ]
    assert max(error) in (error[0], error[-1])
    assert error[0] > error[2] and error[-1] > error[-3]
    for path in (HOLD, SOAK):
        values = run_plan(client, load(path))[1]
        assert values == sorted(values)
        assert values[-1] > values[0]
    room = run_plan(client, load(ROOM))[1]
    assert room[0] == room[1] == room[-1]


def test_the_fan_changes_no_temperature(client: TestClient) -> None:
    before = run_plan(client, load(CHECK))[1]
    client.post("/reset")
    client.post("/fan", json={"mode": "exhaust", "rpm": 300, "damper": 10})
    assert [client.get("/temperature").json()["celsius"]] == before


# Readings people may have charted already, from before the fan was added. They must
# never change: a change here means a new series no longer matches an old one.
PUBLISHED = {
    1: [
        [21.2],
        [21.2, 21.4, 21.5, 21.6, 21.7, 21.7],
        [23.0, 23.2, 23.3, 23.4, 23.4],
        [18.2, 18.8, 19.5, 20.3, 21.2, 22.2, 23.0, 23.7, 24.3],
    ],
    25: [
        [21.9],
        [21.9, 22.1, 22.2, 22.3, 22.4, 22.4],
        [23.7, 23.9, 24.0, 24.1, 24.1],
        [18.9, 19.5, 20.2, 21.0, 21.9, 22.9, 23.7, 24.4, 25.0],
    ],
}


@pytest.mark.parametrize("run", PUBLISHED)
def test_the_published_readings_never_change(client: TestClient, run: int) -> None:
    put_run(client, run)
    found = {p: run_plan(client, load(p))[1] for p in (CHECK, SOAK, HOLD, SWEEP)}
    assert list(found.values()) == PUBLISHED[run]
