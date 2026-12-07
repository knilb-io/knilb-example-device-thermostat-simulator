from __future__ import annotations

import pytest

from thermostat_simulator.api import RUN_ERROR
from thermostat_simulator.page import explain
from thermostat_simulator.page.arazzo import Clause, Plan, Step, plans
from thermostat_simulator.readings import RUNS, reading
from thermostat_simulator.thermostat import Thermostat


def test_the_rows_fold_repeated_clauses() -> None:
    assert [
        (r.label, r.request, r.check) for p in plans() for r in explain.rows(p)
    ] == [
        ("Setup", "GET /status", "online is true"),
        ("", "POST /reset", "celsius is 21"),
        ("Steps", "GET /temperature", "celsius 20 to 24"),
        ("Setup", "GET /status", "online is true"),
        ("", "POST /reset", "celsius is 21"),
        ("Sequence ×6", "GET /temperature", "celsius 20 to 24"),
        ("Setup", "GET /status", "online is true"),
        ("", "POST /reset", "celsius is 21"),
        ("Sequence ×5", 'POST /setpoint {"celsius": 23}', "celsius is the value sent"),
        ("", "GET /temperature", "celsius within 2.5 of the value sent"),
        ("Setup", "GET /status", "online is true"),
        ("", "POST /reset", "celsius is 21"),
        (
            "Sequence ×9",
            'POST /setpoint {"celsius": 17…25}',
            "celsius is the value sent",
        ),
        ("", "GET /temperature", "celsius within 2.5 of the value sent"),
    ]


def step(conditions: tuple[str, ...], payload: dict[str, float] | None = None) -> Step:
    return Step("s", "getTemperature", "GET", "/temperature", payload, conditions)


def test_checks_in_other_shapes() -> None:
    def check(*steps: Step, sent: list[dict[str, float]] | None = None) -> str:
        return explain._check(steps, sent or [{} for _ in steps])

    assert check(step(("$statusCode == 200",))) == "status 200"
    assert check(step(("$statusCode == 201",))) == "status is 201"
    assert (
        check(
            step(("$response.body#/c == 1",)),
            step(("$response.body#/c == 3",)),
        )
        == "c is 1…3"
    )
    assert check(step(("$response.body#/c > 1",))) == "c > a value"
    band = ("$response.body#/c >= 1 && $response.body#/c <= 5",)
    assert check(step(band), sent=[{"c": 2}]) == "c 1 to 5"


def test_unknown_operations_are_refused() -> None:
    odd = Step("s", "reboot", "POST", "/reboot", None, ())
    with pytest.raises(ValueError, match="no operation reboot"):
        explain._answer(Thermostat(), odd)


def test_a_file_without_a_temperature_read() -> None:
    plan = Plan("x.arazzo.yaml", "X", "X", (Clause("Steps", "X", ()),))
    with pytest.raises(ValueError, match="reads no temperature"):
        explain._limits(plan)


def test_walk_starts_with_the_run_script() -> None:
    first, second = explain.walk(5)[:2]
    assert (first.caller, first.request) == (
        "Run script",
        'PUT /simulator/run {"run": 5}',
    )
    assert (second.caller, second.plan, second.step_id) == (
        "Test runner",
        "knilb-plan-temperature-check.arazzo.yaml",
        "read-status",
    )
    with pytest.raises(ValueError):
        explain.walk(RUNS + 1)


def test_the_page() -> None:
    current = explain.page(3, 3)
    assert "Simulator on run <b>3</b> of 40" in current
    assert (
        '<pre class="equation"><code>temperature = setpoint + setpoint error '
        "+ drift(run) + creep(count)</code></pre>"
    ) in current
    assert '<a class="button" href="/?preview=2#runs">&larr; Run 2</a>' in current
    assert '<a class="button" href="/?preview=4#runs">Run 4 &rarr;</a>' in current
    assert "How a run works" not in current
    assert "OF 40" not in current
    assert "<code>PUT /simulator/run</code>" in current
    assert "worked through" not in current and "Try another run" in current
    assert '<a href="/" aria-current="page">How it works</a>' in current
    assert '<a href="/openapi.yaml">thermostat.openapi.yaml</a>' in current
    assert "Knilb" not in current
    sweep = explain.plan_named("setpoint-sweep")
    first = explain.page(1, 3, sweep)
    assert '<span class="button" aria-disabled="true">&larr; Run 1</span>' in first
    assert "A preview" not in first and "Back to run" not in first
    preview = explain.page(18, 2)
    assert "Try it: set run 2," in preview and "-d '{\"run\": 2}'" in preview
    assert "{&quot;run&quot;: 18}" not in preview
    assert "readings the plans take in run 18:" in preview
    assert "<h3>What the simulator keeps</h3>" in preview
    assert "the length of the series the charts below draw" in preview
    assert 'href="/?preview=1&amp;plan=setpoint-sweep" aria-current="page"' in first
    assert 'href="/arazzo/knilb-plan-setpoint-sweep.arazzo.yaml"' in first
    last = explain.page(RUNS, 3)
    assert f'aria-disabled="true">Run {RUNS} &rarr;</span>' in last
    assert "Knilb" not in explain.svg(1)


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


def test_each_chart_names_its_blue_run() -> None:
    charts = explain.charts_svg(7)
    assert charts.count(f'fill="{explain.BLUE}" text-anchor="start">run 7</text>') == 3
    assert "run 7: " in charts


def test_the_page_escapes_its_address() -> None:
    page = explain.page(1, 1, None, "http://x<script>")
    assert "<script>" not in page and "http://x&lt;script&gt;" in page


def test_the_api_is_the_contract_then_the_controls() -> None:
    api = explain._api(7)
    for method, path in (
        ("get", "/status"),
        ("get", "/temperature"),
        ("post", "/setpoint"),
        ("get", "/simulator"),
        ("put", "/simulator/run"),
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
    refusal = explain._control_operations(7)[1].responses[1][2]
    assert refusal == {"detail": RUN_ERROR}


def test_the_worked_readings_are_what_the_plans_read() -> None:
    for run in (1, 2, RUNS):
        read = {p.case: explain.readings(run, p.file) for p in plans()}
        expected = [
            read["Temperature check"][0],
            read["Temperature soak"][5],
            read["Setpoint hold"][4],
            read["Setpoint sweep"][0],
        ]
        table = explain._worked_table(run)
        cells = [c.split("</b>")[0] for c in table.split('<td class="out"><b>')[1:]]
        assert cells == [f"{v:.1f}" for v in expected]
        assert '<th colspan="3">Calculated from the inputs</th>' in table
        assert (
            f"These are only 4 of the 21 readings the plans take in run {run}: one\n"
            "example from each plan."
        ) in explain.page(run, run)
    assert explain._signed(-0.0001) == "+0.00"


def test_the_charts() -> None:
    image = explain.charts_svg(3)
    faint = image.count(f'stroke="{explain.FAINT}"')
    assert faint == 3 * (RUNS - 1)  # every other run, in the three per-run charts
    for plan in plans():
        assert f"{plan.case}:" in image
    with pytest.raises(ValueError):
        explain.charts_svg(0)


def test_plan_named() -> None:
    assert (
        explain.plan_named("temperature-soak").file
        == "knilb-plan-temperature-soak.arazzo.yaml"
    )
    with pytest.raises(KeyError):
        explain.plan_named("other")


@pytest.mark.parametrize(
    "name", ["temperature-check", "temperature-soak", "setpoint-hold", "setpoint-sweep"]
)
def test_every_plan_draws(name: str) -> None:
    image = explain.plan_svg(7, explain.plan_named(name))
    assert image.startswith("<svg") and "Knilb" not in image
    assert "fail" not in image


def test_a_failing_step_is_drawn_as_failing() -> None:
    calls = explain.walk(1)[1:3]
    failed = [
        explain.Call(**{**c.__dict__, "passed": i == 0}) for i, c in enumerate(calls)
    ]
    assert explain._result_text(failed) == ("1 of 2 fail", explain.RED)
    assert explain._result_text(calls[:1]) == ("pass", explain.TEAL)
