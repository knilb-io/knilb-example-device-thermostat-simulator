from __future__ import annotations

from fastapi.testclient import TestClient

from thermostat_simulator.api import contract_text
from thermostat_simulator.readings import RUNS, reading
from thermostat_simulator.thermostat import FIRMWARE_VERSION


def state(client: TestClient) -> dict[str, object]:
    body: dict[str, object] = client.get("/simulator").json()
    return body


def test_status_only_reads(client: TestClient) -> None:
    client.post("/setpoint", json={"celsius": 25})
    client.get("/temperature")
    response = client.get("/status")
    assert response.status_code == 200
    assert response.json() == {"online": True, "firmware_version": FIRMWARE_VERSION}
    assert state(client) == {"run": 1, "setpoint": 25.0, "count": 1}


def test_reset_starts_afresh(client: TestClient) -> None:
    client.post("/setpoint", json={"celsius": 25})
    client.get("/temperature")
    response = client.post("/reset")
    assert response.status_code == 200
    assert response.json() == {"celsius": 21.0}
    assert state(client) == {"run": 1, "setpoint": 21.0, "count": 0}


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


def test_set_run(client: TestClient) -> None:
    client.post("/setpoint", json={"celsius": 25})
    response = client.put("/simulator", json={"run": 7})
    assert response.status_code == 200
    assert response.json() == {
        "run": 7,
        "setpoint": 21.0,
        "count": 0,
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
        "temperature-check, temperature-soak, setpoint-hold, setpoint-sweep."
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
