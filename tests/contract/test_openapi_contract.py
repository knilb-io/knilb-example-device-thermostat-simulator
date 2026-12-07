"""The committed Thermostat bench API is the contract, and the app keeps to it."""

from __future__ import annotations

import json
from typing import Any

from fastapi.openapi.utils import get_openapi
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from openapi_spec_validator import validate

from thermostat_simulator.api import create_app, load_contract
from thermostat_simulator.readings import RUNS

OPERATIONS = {
    ("/status", "get"): "getStatus",
    ("/temperature", "get"): "getTemperature",
    ("/setpoint", "post"): "setSetpoint",
    ("/reset", "post"): "resetThermostat",
}


def generated() -> dict[str, Any]:
    """What FastAPI would generate from the routes and models, as plain JSON."""
    app = create_app()
    document = get_openapi(title="generated", version="0", routes=app.routes)
    plain: dict[str, Any] = json.loads(json.dumps(document))
    return plain


def test_contract_is_valid_openapi_31() -> None:
    document = load_contract()
    assert document["openapi"] == "3.1.0"
    validate(document)
    assert document["info"]["title"] == "Thermostat bench API"


def test_contract_lists_only_the_thermostat_bench_api() -> None:
    document = load_contract()
    found = {
        (path, method): operation["operationId"]
        for path, item in document["paths"].items()
        for method, operation in item.items()
    }
    assert found == OPERATIONS
    assert not any(path.startswith("/simulator") for path in document["paths"])


def test_fastapi_generates_exactly_the_committed_paths_and_schemas() -> None:
    committed = load_contract()
    ours = generated()
    assert ours["paths"] == committed["paths"]
    assert ours["components"] == committed["components"]


def test_responses_match_the_schemas(client: TestClient) -> None:
    schemas = load_contract()["components"]["schemas"]

    def check(name: str, body: Any) -> None:
        Draft202012Validator(schemas[name]).validate(body)

    check("Error", client.post("/setpoint", json={}).json())
    check("Setpoint", client.post("/setpoint", json={"celsius": 19.5}).json())
    check("Setpoint", client.post("/reset").json())
    for run in range(1, RUNS + 1):
        client.put("/simulator/run", json={"run": run})
        check("Status", client.get("/status").json())
        check("Temperature", client.get("/temperature").json())
