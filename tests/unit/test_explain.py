from __future__ import annotations

import json

from thermostat_simulator.api import FAN_ERROR, RUN_ERROR, VENT_ERROR
from thermostat_simulator.page import explain, images, walk
from thermostat_simulator.page.arazzo import plan_named, plans
from thermostat_simulator.readings import RUNS, reading


def test_the_page() -> None:
    current = explain.page(3, 3)
    assert "Simulator on run <b>3</b> of 25" in current
    assert (
        '<pre class="equation"><code>temperature = setpoint + setpoint error '
        "+ drift(run) + creep(count)</code></pre>"
    ) in current
    assert '<a class="button" href="/?preview=2#runs">&larr; Run 2</a>' in current
    assert '<a class="button" href="/?preview=4#runs">Run 4 &rarr;</a>' in current
    assert "How a run works" not in current
    assert "OF 25" not in current
    assert "airflow = vent × mode × speed × damper × filter(run)</code>" in current
    assert "It comes with 10 test\nplans" in current
    assert "the airflow falls about 9% over the 25 runs" in current
    assert "<code>PUT /simulator</code>" in current
    assert "worked through" not in current and "Try another run" in current
    assert '<a href="/" aria-current="page">How it works</a>' in current
    assert '<a href="/openapi.yaml">thermostat-simulator.openapi.yaml</a>' in current
    assert "Knilb" not in current
    sweep = plan_named("setpoint-sweep")
    first = explain.page(1, 3, sweep)
    assert '<span class="button" aria-disabled="true">&larr; Run 1</span>' in first
    assert "A preview" not in first and "Back to run" not in first
    preview = explain.page(18, 2)
    assert "Try it: set run 2," in preview and "-d '{\"run\": 2}'" in preview
    assert "{&quot;run&quot;: 18}" not in preview
    assert "Four of the temperatures the plans read in run 18:" in preview
    assert "<h3>What the simulator keeps</h3>" in preview
    assert "the length of the series the charts below draw" in preview
    assert 'href="/?preview=1&amp;plan=setpoint-sweep" aria-current="page"' in first
    assert 'href="/arazzo/knilb-plan-setpoint-sweep.arazzo.yaml"' in first
    last = explain.page(RUNS, 3)
    assert f'aria-disabled="true">Run {RUNS} &rarr;</span>' in last
    assert "Knilb" not in images.svg(1)


def test_the_thermostat_steps_the_setpoint() -> None:
    room = reading(3, 21, 1)
    face = explain.page(3, 3)
    assert f"Thermostat: {room:.1f} °C, set to 21 °C, run 3" in face
    assert ">RUN 3</text>" in face
    assert '<a href="/?setpoint=20" aria-label="Set 20 °C">' in face
    assert '<a href="/?setpoint=22" aria-label="Set 22 °C">' in face
    cold = explain.page(5, 3, None, setpoint=17)
    assert f"Thermostat: {reading(3, 17, 1):.1f} °C, set to 17 °C, run 3" in cold
    assert ">RUN 3</text>" in cold and "setpoint in run 3:" in cold
    assert '<a href="/?preview=5&amp;setpoint=16" aria-label="Set 16 °C">' in cold
    assert '<a class="button" href="/?preview=6&amp;setpoint=17#runs">' in cold
    lowest = explain.page(3, 3, None, setpoint=explain.MIN_SETPOINT)
    assert "Set 4 °C" not in lowest and "Set 6 °C" in lowest
    highest = explain.page(3, 3, None, setpoint=explain.MAX_SETPOINT)
    assert "Set 36 °C" not in highest and "Set 34 °C" in highest


def test_the_page_escapes_its_address() -> None:
    page = explain.page(1, 1, None, "http://x<script>")
    assert "<script>" not in page and "http://x&lt;script&gt;" in page


def test_the_api_is_the_contract_then_the_controls() -> None:
    api = explain._api(7)
    for method, path in (
        ("get", "/status"),
        ("get", "/temperature"),
        ("post", "/setpoint"),
        ("get", "/airflow"),
        ("post", "/fan"),
        ("get", "/simulator"),
        ("put", "/simulator"),
    ):
        assert f'<details class="op {method}">' in api
        assert f'<code class="path">{path}</code>' in api
    assert (
        api.index("/setpoint<")
        < api.index("Simulator controls")
        < api.index("/simulator<")
    )
    assert '<code class="opid">setSetpoint</code>' in api
    assert "The setpoint is missing or out of range" in api
    assert "&quot;run&quot;: 7" in api
    assert "<code><b>vent</b></code> (integer): The vent to read, 1 to 3." in api
    for error in (VENT_ERROR, FAN_ERROR):
        assert error in api
    refusal = explain._control_operations(7)[1].responses[1][2]
    assert refusal == {"detail": RUN_ERROR}


def test_the_worked_readings_are_what_the_plans_read() -> None:
    def read(run: int, name: str, place: int) -> float:
        return walk.readings(run, plan_named(name).file)[place]

    def outputs(table: str) -> list[str]:
        return [c.split("</b>")[0] for c in table.split('<td class="out"><b>')[1:]]

    for run in (1, 2, RUNS):
        table = explain._worked_table(run)
        assert outputs(table) == [
            f"{value:.1f}"
            for value in (
                read(run, "temperature-check", 0),
                read(run, "temperature-soak", 5),
                read(run, "setpoint-hold", 4),
                read(run, "setpoint-sweep", 0),
            )
        ]
        assert '<th colspan="3">Calculated from the inputs</th>' in table
        assert outputs(explain._airflow_table(run)) == [
            str(value)
            for value in (
                read(run, "airflow-check", 0),
                read(run, "airflow-check", 2),
                read(run, "airflow-check", 5),
                read(run, "fan-grid", 0),
            )
        ]
    assert explain._signed(-0.0001) == "+0.00"


def test_the_navigation_lists_every_plan_in_its_group() -> None:
    page = explain.page(2, 2, plan_named("fan-grid"))
    navigation = page.split('<nav class="tabs"')[1].split("</nav>")[0]
    places = [navigation.index(f">{p.label}</a>") for p in plans()]
    assert places == sorted(places)
    assert navigation.index("Setpoint plans") < navigation.index(">Setpoint hold<")
    assert navigation.index(">Guard band<") < navigation.index("Airflow plans")
    assert '<a href="/?plan=fan-grid" aria-current="page">Fan grid</a>' in navigation
    assert navigation.count("aria-current") == 1


def test_how_it_works_draws_every_case() -> None:
    page = explain.page(4, 4)
    for plan in plans():
        for case in plan.cases:
            assert f'aria-label="{case.name}: ' in page


def test_a_plan_page_lists_every_call() -> None:
    for plan in plans():
        page = explain.page(3, 3, plan)
        calls = [c for c in walk.walk(3) if c.plan == plan.file]
        assert page.count('<td class="pass">pass</td>') == len(calls)
        assert "Knilb" not in page and ">fail<" not in page
    several = explain.page(3, 3, plan_named("airflow-check"))
    assert "<h4>Airflow in each mode</h4>" in several


def test_the_controls_show_the_state_the_simulator_answers() -> None:
    state = explain._control_operations(1)[0].responses[0][2]
    assert json.loads(walk.walk(1)[0].response) == state
