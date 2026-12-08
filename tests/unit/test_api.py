from __future__ import annotations

from fastapi.testclient import TestClient

from thermostat_simulator.airflow import FanSettings, airflow
from thermostat_simulator.api import contract_text
from thermostat_simulator.readings import RUNS, reading
from thermostat_simulator.thermostat import FIRMWARE_VERSION

FAN = {"mode": "supply", "rpm": 900, "damper": 90}
"""The fan as a reset leaves it."""

EXHAUST = {"mode": "exhaust", "rpm": 1200, "damper": 45}


def state(client: TestClient) -> dict[str, object]:
    body: dict[str, object] = client.get("/simulator").json()
    return body


def test_status_only_reads(client: TestClient) -> None:
    client.post("/setpoint", json={"celsius": 25})
    client.get("/temperature")
    response = client.get("/status")
    assert response.status_code == 200
    assert response.json() == {"online": True, "firmware_version": FIRMWARE_VERSION}
    assert state(client) == {"run": 1, "setpoint": 25.0, "count": 1, "fan": FAN}


def test_reset_starts_afresh(client: TestClient) -> None:
    client.post("/fan", json=EXHAUST)
    client.post("/setpoint", json={"celsius": 25})
    client.get("/temperature")
    response = client.post("/reset")
    assert response.status_code == 200
    assert response.json() == {"celsius": 21.0}
    assert state(client) == {"run": 1, "setpoint": 21.0, "count": 0, "fan": FAN}


def test_temperature_gives_the_reading(client: TestClient) -> None:
    for count in (1, 2):
        assert client.get("/temperature").json() == {"celsius": reading(1, 21.0, count)}


def test_setpoint(client: TestClient) -> None:
    response = client.post("/setpoint", json={"celsius": 17})
    assert response.status_code == 200
    assert response.json() == {"celsius": 17.0}
    assert client.get("/temperature").json() == {"celsius": reading(1, 17.0)}


def test_a_bad_setpoint_is_refused(client: TestClient) -> None:
    for body in ({"celsius": 50}, {"celsius": "warm"}, {}, {"celsius": 20, "x": 1}):
        response = client.post("/setpoint", json=body)
        assert response.status_code == 422, body
        assert response.json() == {
            "detail": "The setpoint must be a JSON object with celsius, "
            "a number from 5 to 35."
        }
    assert state(client)["setpoint"] == 21.0


def test_airflow(client: TestClient) -> None:
    for vent, cfm in ((1, 120), (2, 90), (3, 60)):
        response = client.get("/airflow", params={"vent": vent})
        assert response.status_code == 200
        assert response.json() == {"cfm": cfm}


def test_a_bad_vent_is_refused(client: TestClient) -> None:
    for query in ("", "?vent=0", "?vent=4", "?vent=1.5", "?vent=left", "?vent="):
        response = client.get(f"/airflow{query}")
        assert response.status_code == 422, query
        assert response.json() == {
            "detail": "The vent must be a whole number from 1 to 3, "
            "as in /airflow?vent=1."
        }


def test_fan(client: TestClient) -> None:
    response = client.post("/fan", json=EXHAUST)
    assert response.status_code == 200
    assert response.json() == EXHAUST
    assert state(client)["fan"] == EXHAUST
    expected = airflow(1, 2, FanSettings("exhaust", 1200, 45))
    assert client.get("/airflow?vent=2").json() == {"cfm": expected}


def test_a_bad_fan_is_refused(client: TestClient) -> None:
    for change in (
        {"mode": "turbo"},
        {"rpm": 299},
        {"rpm": 1501},
        {"rpm": 900.5},
        {"rpm": "900"},
        {"damper": 9},
        {"damper": 91},
        {"vent": 1},
    ):
        response = client.post("/fan", json={**FAN, **change})
        assert response.status_code == 422, change
        assert response.json() == {
            "detail": "The fan must be a JSON object with mode (supply, recirculate or "
            "exhaust), rpm, a whole number from 300 to 1500, and damper, a whole "
            "number from 10 to 90."
        }
    for missing in FAN:
        body = {key: value for key, value in FAN.items() if key != missing}
        assert client.post("/fan", json=body).status_code == 422, missing
    assert state(client)["fan"] == FAN


def test_set_run(client: TestClient) -> None:
    client.post("/fan", json=EXHAUST)
    client.post("/setpoint", json={"celsius": 25})
    response = client.put("/simulator", json={"run": 7})
    assert response.status_code == 200
    assert response.json() == {
        "run": 7,
        "setpoint": 21.0,
        "count": 0,
        "fan": FAN,
    }
    assert client.get("/temperature").json() == {"celsius": reading(7, 21.0)}


def test_a_bad_run_is_refused(client: TestClient) -> None:
    client.put("/simulator", json={"run": 3})
    for body in (
        {"run": 0},
        {"run": RUNS + 1},
        {"run": "2"},
        {"run": 2.5},
        {"run": 2, "setpoint": 19},
        {},
    ):
        response = client.put("/simulator", json=body)
        assert response.status_code == 422, body
        assert response.json() == {
            "detail": "Send a JSON object with only run, "
            f"a whole number from 1 to {RUNS}."
        }
    assert state(client)["run"] == 3


def test_the_page_shows_the_current_run(client: TestClient) -> None:
    client.put("/simulator", json={"run": 4})
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "<svg" in response.text
    assert "Simulator on run <b>4</b> of 25" in response.text


def test_the_page_previews_another_run(client: TestClient) -> None:
    response = client.get("/?preview=9")
    assert response.status_code == 200
    assert '<span class="viewing">Run 9</span>' in response.text
    assert 'href="/?preview=10#runs"' in response.text
    assert state(client)["run"] == 1
    refused = client.get("/?preview=99")
    assert refused.status_code == 422
    assert refused.json() == {
        "detail": f"The run to preview must be a whole number from 1 to {RUNS}, "
        "and the setpoint a number from 5 to 35."
    }


def test_the_page_previews_another_setpoint(client: TestClient) -> None:
    response = client.get("/?setpoint=17")
    assert response.status_code == 200
    assert "SET 17°" in response.text
    assert state(client)["setpoint"] == 21.0
    assert client.get("/?setpoint=4").status_code == 422
    assert "Run 1</span>" in client.get("/?run=9").text  # not the preview


def test_the_page_shows_its_own_address(client: TestClient) -> None:
    response = client.get("/", headers={"host": "bench-pi:8000"})
    assert "curl http://bench-pi:8000/temperature" in response.text


def test_the_page_opens_a_plan_tab(client: TestClient) -> None:
    response = client.get("/?plan=temperature-soak")
    assert response.status_code == 200
    assert (
        '<a href="/?plan=temperature-soak" aria-current="page">Temperature soak</a>'
        in response.text
    )
    missing = client.get("/?plan=other")
    assert missing.status_code == 404
    assert missing.json() == {
        "detail": "No plan other. The plans are: "
        "temperature-check, temperature-soak, setpoint-hold, setpoint-sweep, "
        "fine-sweep, sweep-with-room-checks, setpoint-step, guard-band, "
        "airflow-check, fan-grid."
    }


def test_the_arazzo_files_are_served(client: TestClient) -> None:
    from tests.conftest import ROOT

    folder = ROOT / "src" / "thermostat_simulator" / "arazzo"
    response = client.get("/arazzo/knilb-plan-temperature-soak.arazzo.yaml")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/yaml")
    assert response.text == (
        folder / "knilb-plan-temperature-soak.arazzo.yaml"
    ).read_text(encoding="utf-8")
    missing = client.get("/arazzo/other.yaml")
    assert missing.status_code == 404
    assert missing.json()["detail"].startswith("No Arazzo file other.yaml.")


def test_the_image(client: TestClient) -> None:
    client.put("/simulator", json={"run": 2})
    response = client.get("/theory-of-operation.svg")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/svg+xml"
    assert response.text.startswith("<svg")
    assert response.text != client.get("/theory-of-operation.svg?run=3").text


def test_the_contract_is_served_as_committed(client: TestClient) -> None:
    response = client.get("/openapi.yaml")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/yaml")
    assert response.text == contract_text()
    title = client.get("/openapi.json").json()["info"]["title"]
    assert title == "Thermostat Simulator API"
    assert client.get("/docs").status_code == 200
