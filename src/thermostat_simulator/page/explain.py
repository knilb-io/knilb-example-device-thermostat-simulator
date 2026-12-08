"""The page the simulator serves at ``/``: how it works, then one page per plan.

Everything the page shows is worked out from the packaged files and the simulator
itself, by :mod:`~thermostat_simulator.page.walk`, so it is what the files ask and what
the simulator answers. Nothing here loads anything from the internet: the page works on
a bench LAN.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from html import escape
from typing import Any

from thermostat_simulator.airflow import (
    DEFAULT_FAN,
    DEFAULT_RPM,
    MODES,
    VENTS,
    FanSettings,
    airflow,
    damper_share,
    filter_share,
)
from thermostat_simulator.page.arazzo import GROUPS, Plan, contract, plan_named, plans
from thermostat_simulator.page.charts import chart_svg, legend
from thermostat_simulator.page.drawing import (
    AMBER,
    AMBER_FILL,
    FAINT,
    GRAY_FILL,
    GRID,
    INK,
    LINE,
    MONO,
    MUTED,
    RED,
    SANS,
    TEAL,
    TEAL_FILL,
    text,
)
from thermostat_simulator.page.images import plan_svg
from thermostat_simulator.page.walk import Call, case_calls, walk
from thermostat_simulator.readings import (
    DEFAULT_SETPOINT,
    RUNS,
    creep,
    drift,
    reading,
    setpoint_error,
)

# The How it works page: the API, the equations worked through, and the charts.

WORKED = (
    ("Temperature check", DEFAULT_SETPOINT, 1),
    ("Temperature soak, clause 6", DEFAULT_SETPOINT, 6),
    ("Setpoint hold, clause 5", 23.0, 5),
    ("Setpoint sweep, clause 1", 17.0, 1),
)
"""Temperatures the plans read, as (where, setpoint, count), to work through."""

WORKED_AIRFLOW = (
    ("Airflow check, vent 1", 1, DEFAULT_FAN),
    ("Airflow check, vent 3", 3, DEFAULT_FAN),
    ("Airflow check, exhaust", 1, FanSettings(mode="exhaust")),
    ("Fan grid, damper 30°, 600 rpm", 1, FanSettings(rpm=600, damper=30)),
)
"""Airflows the plans read, as (where, vent, fan), to work through."""


def _example(media: dict[str, Any]) -> dict[str, Any]:
    """The media type's own example, or one made from its schema's examples."""
    if "example" in media:
        example: dict[str, Any] = media["example"]
        return example
    name = media["schema"]["$ref"].rsplit("/", 1)[1]
    properties = contract()["components"]["schemas"][name]["properties"]
    return {k: v["examples"][0] for k, v in properties.items()}


@dataclass(frozen=True)
class _Operation:
    """One operation, as an API reference page lays it out."""

    method: str
    path: str
    summary: str
    description: str
    operation_id: str | None
    request: dict[str, Any] | None
    responses: tuple[tuple[str, str, dict[str, Any]], ...]
    parameters: tuple[tuple[str, str, str], ...] = ()
    """Each query parameter's name, type and description. All are required."""


def _contract_operations() -> list[_Operation]:
    found = []
    for path, item in contract()["paths"].items():
        for method, operation in item.items():
            body = operation.get("requestBody", {}).get("content", {})
            found.append(
                _Operation(
                    method.upper(),
                    path,
                    operation["summary"],
                    operation["description"],
                    operation["operationId"],
                    _example(body["application/json"]) if body else None,
                    tuple(
                        (
                            status,
                            response["description"],
                            _example(response["content"]["application/json"]),
                        )
                        for status, response in operation["responses"].items()
                    ),
                    tuple(
                        (p["name"], p["schema"]["type"], p["description"])
                        for p in operation.get("parameters", [])
                    ),
                )
            )
    return found


def _control_operations(current: int) -> list[_Operation]:
    state = {
        "run": current,
        "setpoint": DEFAULT_SETPOINT,
        "count": 0,
        "fan": asdict(DEFAULT_FAN),
    }
    return [
        _Operation(
            "GET",
            "/simulator",
            "Read the simulator's state",
            "The run, the setpoint, the count (how many times the temperature has "
            "been read at that setpoint) and the fan.",
            None,
            None,
            (("200", "Successful Response", state),),
        ),
        _Operation(
            "PUT",
            "/simulator",
            "Set the run",
            "Goes to the start of that run: the setpoint goes back to "
            f"{DEFAULT_SETPOINT:g} °C, the count to 0 and the fan to its defaults. "
            "Send only the run; during a run, POST /setpoint changes the setpoint and "
            "POST /fan the fan.",
            None,
            {"run": current},
            (
                ("200", "Successful Response", state),
                (
                    "422",
                    f"The run is missing or not 1 to {RUNS}",
                    {
                        "detail": "Send a JSON object with only run, a whole number "
                        f"from 1 to {RUNS}."
                    },
                ),
            ),
        ),
    ]


def _json(value: dict[str, Any]) -> str:
    return f'<pre class="example">{escape(json.dumps(value, indent=2))}</pre>'


def _operation(op: _Operation) -> str:
    """One operation as a block in the style of an OpenAPI reference page."""
    operation_id = (
        f'<code class="opid">{escape(op.operation_id)}</code>'
        if op.operation_id
        else ""
    )
    request = ""
    for name, kind, description in op.parameters:
        request += (
            '<div class="op-section">Query parameter <span class="required">required'
            "</span></div>"
            f"<p><code><b>{escape(name)}</b></code> ({escape(kind)}): "
            f"{escape(description)}</p>"
        )
    if op.request is not None:
        request += (
            '<div class="op-section">Request body <span class="required">required'
            '</span><span class="media">application/json</span></div>'
            f"{_json(op.request)}"
        )
    responses = "".join(
        f'<tr><td class="status">{status}</td>'
        f"<td>{escape(description)}{_json(example)}</td></tr>"
        for status, description, example in op.responses
    )
    return f"""<details class="op {op.method.lower()}">
<summary><span class="method">{op.method}</span>
<code class="path">{escape(op.path)}</code>
<span class="op-summary">{escape(op.summary)}</span>{operation_id}</summary>
<div class="op-body">
<p>{escape(op.description)}</p>
{request}
<div class="op-section">Responses</div>
<table class="responses">
<tr><th>Code</th><th>Description</th></tr>
{responses}
</table>
</div>
</details>"""


def _api(current: int) -> str:
    """The API section: the contract's operations, then the simulator's controls."""
    contract_ops = "".join(_operation(op) for op in _contract_operations())
    control_ops = "".join(_operation(op) for op in _control_operations(current))
    return f"""<div class="tag"><b>Thermostat Simulator API</b>
<span class="muted">in the YAML; the test plans call them</span></div>
{contract_ops}
<div class="tag"><b>Simulator controls</b>
<span class="muted">not in the YAML; the run script uses them</span></div>
{control_ops}"""


def _signed(value: float) -> str:
    return f"{round(value, 2) + 0.0:+.2f}"  # + 0.0 turns -0.0 into 0.0


def _worked_table(run: int) -> str:
    """The temperatures worked through: the inputs, the terms and the output."""
    body = []
    for where, setpoint, count in WORKED:
        body.append(
            "<tr>"
            f"<td>{escape(where)}</td><td>{run}</td><td>{setpoint:g}</td>"
            f"<td>{count}</td>"
            f"<td>{_signed(setpoint_error(setpoint))}</td><td>{_signed(drift(run))}</td>"
            f"<td>{_signed(creep(count))}</td>"
            f'<td class="out"><b>{reading(run, setpoint, count):.1f}</b></td>'
            "</tr>"
        )
    return f"""<div class="wide"><table class="numbers worked">
<colgroup><col><col span="3" class="in"><col span="3" class="calc"><col class="out">
</colgroup>
<tr class="groups"><th></th><th colspan="3">Inputs</th>
<th colspan="3">Calculated from the inputs</th><th>Output</th></tr>
<tr><th>Example</th><th>Run</th><th>Setpoint</th><th>Count</th>
<th>Setpoint error<span>from setpoint</span></th><th>Drift<span>from run</span></th>
<th>Creep<span>from count</span></th><th>°C<span>setpoint + the three</span></th>
</tr>
{"".join(body)}
</table></div>"""


def _airflow_table(run: int) -> str:
    """The airflows worked through: the inputs, the shares and the output."""
    body = []
    for where, vent, fan in WORKED_AIRFLOW:
        body.append(
            "<tr>"
            f"<td>{escape(where)}</td><td>{run}</td><td>{vent}</td><td>{fan.mode}</td>"
            f"<td>{fan.rpm}</td><td>{fan.damper}</td>"
            f"<td>{VENTS[vent]}</td><td>{MODES[fan.mode]:.2f}</td>"
            f"<td>{fan.rpm / DEFAULT_RPM:.3f}</td>"
            f"<td>{damper_share(fan.damper):.2f}</td>"
            f"<td>{filter_share(run):.3f}</td>"
            f'<td class="out"><b>{airflow(run, vent, fan)}</b></td>'
            "</tr>"
        )
    return f"""<div class="wide"><table class="numbers worked">
<colgroup><col><col span="5" class="in"><col span="5" class="calc"><col class="out">
</colgroup>
<tr class="groups"><th></th><th colspan="5">Inputs</th>
<th colspan="5">Calculated from the inputs</th><th>Output</th></tr>
<tr><th>Example</th><th>Run</th><th>Vent</th><th>Mode</th><th>Rpm</th><th>Damper</th>
<th>Vent<span>cfm</span></th><th>Mode<span>share</span></th>
<th>Speed<span>rpm / {DEFAULT_RPM}</span></th><th>Damper<span>share</span></th>
<th>Filter<span>from run</span></th><th>cfm<span>the five multiplied</span></th>
</tr>
{"".join(body)}
</table></div>"""


def _charts(view: View) -> str:
    """Every plan's charts in the run shown, two to a row, under their headings."""
    parts = []
    for group, names in GROUPS.items():
        drawn = "".join(
            f'<a href="{view.link(plan=plan)}">{chart_svg(view.run, plan, case)}</a>'
            for plan in map(plan_named, names)
            for case in plan.cases
        )
        parts.append(f'<h4>{group} plans</h4>\n<div class="charts">{drawn}</div>')
    return f'<p class="muted">{legend(view.run)}</p>\n' + "\n".join(parts)


def _how_it_works(view: View, base_url: str) -> str:
    run, current = view.run, view.current
    answer = reading(current, DEFAULT_SETPOINT, 1)
    air = airflow(current, 1)
    fan = DEFAULT_FAN
    fan_text = f"{fan.mode}, {fan.rpm} rpm, damper {fan.damper}"
    modes = ", ".join(f"{name} {share:.0%}" for name, share in MODES.items())
    vents = ", ".join(f"{cfm} at vent {vent}" for vent, cfm in VENTS.items())
    fall = 1 - airflow(RUNS, 1) / airflow(1, 1)
    base_url = escape(base_url)  # it comes from the request's Host header
    put = (
        f"curl -X PUT {base_url}/simulator "
        f"-H 'Content-Type: application/json' -d '{{\"run\": {current}}}'"
    )
    return f"""<p class="source">Thermostat Simulator API, from
<a href="/openapi.yaml">thermostat-simulator.openapi.yaml</a>.</p>
<p>A stand-in for a thermostat that also runs a fan. It comes with {len(plans())} test
plans, listed above. Every temperature it answers comes from one fixed equation, and
every airflow from another.</p>
<h3>The API</h3>
{_api(current)}
<p>Try it: set run {current}, reset the thermostat, then read the temperature and the
airflow at vent 1. Repeat the reset and the reads as often as you like and the answers
are the same.</p>
<pre><code>{put}
curl -X POST {base_url}/reset
curl {base_url}/temperature         # {{"celsius": {answer}}}, every time
curl '{base_url}/airflow?vent=1'    # {{"cfm": {air}}}, every time</code></pre>
<h3>What the simulator keeps</h3>
<p>Four values, held in memory by the one simulator process. Nothing is written to
disk, so a restart goes back to run 1. <code>GET /simulator</code> shows them.</p>
<div class="wide"><table>
<tr><th>Value</th><th>Starts at</th><th>Changed by</th><th>Goes back when</th></tr>
<tr><td>Run</td><td>1</td><td><code>PUT /simulator</code>, from 1 to {RUNS}:
the length of the series the charts below draw. Any other run gets a 422.</td>
<td>The simulator restarts</td></tr>
<tr><td>Setpoint</td><td>{DEFAULT_SETPOINT:g} °C</td>
<td><code>POST /setpoint</code></td>
<td><code>POST /reset</code> or <code>PUT /simulator</code></td></tr>
<tr><td>Count</td><td>0</td><td>Each <code>GET /temperature</code> adds 1</td>
<td>The setpoint changes to a new value, <code>POST /reset</code> or
<code>PUT /simulator</code></td></tr>
<tr><td>Fan</td><td>{fan_text}</td>
<td><code>POST /fan</code>, all three settings at once</td>
<td><code>POST /reset</code> or <code>PUT /simulator</code></td></tr>
</table></div>
<p>This page never changes them. Its run buttons (<code>?preview=</code>) and the
thermostat's arrows (<code>?setpoint=</code>) only change what the page shows.</p>
<h3>Every temperature is one fixed equation</h3>
<pre class="equation"><code>temperature = setpoint + setpoint error + drift(run) \
+ creep(count)</code></pre>
<ul>
<li><b>Setpoint error</b>: the reading falls short of the setpoint, back towards
the room's {DEFAULT_SETPOINT:g} °C, by 0.06 °C times the square of the distance.</li>
<li><b>Drift</b>: the room warms about 1 °C over the {RUNS} runs, with a small
wobble.</li>
<li><b>Creep</b>: the reading rises a little as the count goes up, by 0.6 °C at
most. The count is how many times the temperature has been read at this setpoint; a
new setpoint puts it back to 0.</li>
</ul>
<h3>Every airflow is one fixed equation too</h3>
<pre class="equation"><code>airflow = vent × mode × speed × damper \
× filter(run)</code></pre>
<ul>
<li><b>Vent</b>: what each vent gives after a reset, in cubic feet per minute (cfm):
{vents}.</li>
<li><b>Mode</b>: the share of the air each mode sends to the vents: {modes}.</li>
<li><b>Speed</b>: the fan's rpm divided by {DEFAULT_RPM}, so half the speed is half the
airflow.</li>
<li><b>Damper</b>: the sine of its angle. Open 90 degrees, it lets all the air through;
at 30 degrees, half.</li>
<li><b>Filter</b>: it clogs, so the airflow falls about {fall:.0%} over the {RUNS} runs,
with a small wobble.</li>
</ul>
<p>The two equations have nothing to do with each other: no fan setting changes a
temperature, and no setpoint changes the airflow. <code>POST /reset</code> puts the
setpoint back to {DEFAULT_SETPOINT:g} °C, the count to 0 and the fan to {fan_text}.
Every plan calls it in its Setup clause, so every case starts from the same state.
<code>GET /status</code> changes nothing.</p>
<p>Nothing else goes in: no clock, no random numbers, no memory of earlier runs.
The same inputs give the same reading on any machine, any day, so repeating a series
repeats its history exactly, as the curl calls under The API show.</p>
<h3>Try another run</h3>
<p class="muted">Step through the runs to see what each plan reads. The
thermostat's arrows only preview; during a test, <code>POST /setpoint</code> sets
it.</p>
{_run_toggle(view)}
{_charts(view)}
<h3>Examples: how a reading is built</h3>
<p>Four of the temperatures the plans read in run {run}:</p>
{_worked_table(run)}
<p>And four of the airflows:</p>
{_airflow_table(run)}"""


MIN_SETPOINT, MAX_SETPOINT = 5.0, 35.0
"""The setpoints the API accepts, and the thermostat's dial."""


@dataclass(frozen=True)
class View:
    """What the page shows: a run, the simulator's own, a tab and a setpoint."""

    run: int
    current: int
    plan: Plan | None = None
    setpoint: float = DEFAULT_SETPOINT

    def link(self, **changes: Any) -> str:
        """The page's address with ``changes`` applied, as an HTML attribute."""
        view = replace(self, **changes)
        parts = [] if view.run == view.current else [f"preview={view.run}"]
        if view.plan is not None:
            parts.append(f"plan={view.plan.name}")
        if view.setpoint != DEFAULT_SETPOINT:
            parts.append(f"setpoint={view.setpoint:g}")
        return "/?" + "&amp;".join(parts) if parts else "/"


def _point(cx: float, cy: float, r: float, degrees: float) -> tuple[float, float]:
    angle = math.radians(degrees)
    return cx + r * math.cos(angle), cy + r * math.sin(angle)


def _arc(cx: float, cy: float, r: float, start: float, sweep: float) -> str:
    x1, y1 = _point(cx, cy, r, start)
    x2, y2 = _point(cx, cy, r, start + sweep)
    large = 1 if sweep > 180 else 0
    return f"M{x1:.1f} {y1:.1f} A{r} {r} 0 {large} 1 {x2:.1f} {y2:.1f}"


def _dial_button(x: float, y: float, glyph: str, label: str, href: str | None) -> str:
    fill, ink = (GRAY_FILL, INK) if href else ("#ffffff", FAINT)
    button = (
        f'<circle cx="{x:g}" cy="{y:g}" r="15" fill="{fill}" stroke="{LINE}"/>'
        f'<text x="{x:g}" y="{y + 6:g}" font-family="{SANS}" font-size="18" '
        f'font-weight="600" fill="{ink}" text-anchor="middle">{glyph}</text>'
    )
    if href is None:
        return f'<g aria-hidden="true">{button}</g>'
    return f'<a href="{href}" aria-label="{label}"><title>{label}</title>{button}</a>'


def _thermostat(view: View) -> str:
    """A thermostat face: the room temperature on the dial, the setpoint below.

    It reads from the simulator's own run, whichever run the page previews. Its
    arrows step the setpoint by 1 °C, and only preview: the face shows what the
    equation answers at that setpoint.
    """
    room = reading(view.current, view.setpoint, 1)
    cx, cy, r = 120.0, 112.0, 88.0
    start, sweep = 135.0, 270.0

    def angle(celsius: float) -> float:
        share = (celsius - MIN_SETPOINT) / (MAX_SETPOINT - MIN_SETPOINT)
        return start + sweep * min(max(share, 0.0), 1.0)

    knob_x, knob_y = _point(cx, cy, r, angle(room))
    tick_in = _point(cx, cy, r - 9, angle(view.setpoint))
    tick_out = _point(cx, cy, r + 9, angle(view.setpoint))
    lower, higher = view.setpoint - 1, view.setpoint + 1
    parts = [
        f'<rect x="1" y="1" width="238" height="228" rx="30" fill="#fafaf7" '
        f'stroke="{LINE}"/>',
        f'<circle cx="{cx:g}" cy="{cy:g}" r="{r + 10:g}" fill="#ffffff" '
        f'stroke="{GRID}"/>',
        f'<path d="{_arc(cx, cy, r, start, sweep)}" fill="none" stroke="{GRID}" '
        f'stroke-width="8" stroke-linecap="round"/>',
        f'<path d="{_arc(cx, cy, r, start, angle(room) - start)}" fill="none" '
        f'stroke="{AMBER}" stroke-opacity="0.45" stroke-width="8" '
        'stroke-linecap="round"/>',
        f'<line x1="{tick_in[0]:.1f}" y1="{tick_in[1]:.1f}" x2="{tick_out[0]:.1f}" '
        f'y2="{tick_out[1]:.1f}" stroke="{TEAL}" stroke-width="3"/>',
        f'<circle cx="{knob_x:.1f}" cy="{knob_y:.1f}" r="8" fill="#ffffff" '
        f'stroke="{AMBER}" stroke-width="3"/>',
        text(cx, 112, f"{room:.1f}°", size=44, anchor="middle", weight=600),
        text(cx, 132, "ROOM, °C", size=10, anchor="middle", color=MUTED),
        text(
            cx,
            160,
            f"SET {view.setpoint:g}°",
            size=15,
            anchor="middle",
            weight=600,
            color=TEAL,
        ),
        text(cx, 178, f"RUN {view.current}", size=11, anchor="middle", color=MUTED),
        _dial_button(
            cx - 32,
            200,
            "‹",
            f"Set {lower:g} °C",
            view.link(setpoint=lower) if lower >= MIN_SETPOINT else None,
        ),
        _dial_button(
            cx + 32,
            200,
            "›",
            f"Set {higher:g} °C",
            view.link(setpoint=higher) if higher <= MAX_SETPOINT else None,
        ),
    ]
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="240" height="230" '
        'viewBox="0 0 240 230" role="group" '
        f'aria-label="Thermostat: {room:.1f} °C, set to {view.setpoint:g} °C, '
        f'run {view.current}">' + "".join(parts) + "</svg>"
    )


def _run_toggle(view: View) -> str:
    """Buttons to show the run before or after, and which run is showing."""

    def button(run: int, text: str) -> str:
        if not 1 <= run <= RUNS:
            return f'<span class="button" aria-disabled="true">{text}</span>'
        return f'<a class="button" href="{view.link(run=run)}#runs">{text}</a>'

    return f"""<nav class="run-toggle" id="runs" aria-label="Show another run">
{button(view.run - 1, f"&larr; Run {max(view.run - 1, 1)}")}
<span class="viewing">Run {view.run}</span>
{button(view.run + 1, f"Run {min(view.run + 1, RUNS)} &rarr;")}
</nav>"""


def _calls_table(run: int, calls: Sequence[Call]) -> str:
    body = []
    for call in calls:
        conditions = call.step.conditions if call.step else ()
        checks = "<br>".join(f"<code>{escape(c)}</code>" for c in conditions)
        result = "pass" if call.passed else "fail"
        body.append(
            "<tr>"
            f"<td>{escape(call.label)}</td>"
            f"<td><code>{escape(call.request)}</code></td><td>{checks}</td>"
            f"<td><code>{escape(call.response)}</code></td>"
            f'<td class="{result}">{result}</td>'
            "</tr>"
        )
    return f"""<div class="wide"><table>
<tr><th>Clause</th><th>Request</th><th>Success criteria</th>
<th>Answer in run {run}</th><th>Result</th></tr>
{"".join(body)}
</table></div>"""


def _plan_panel(view: View, plan: Plan) -> str:
    run = view.run
    tables = []
    for case in plan.cases:
        if len(plan.cases) > 1:
            tables.append(f"<h4>{escape(case.name)}</h4>")
        tables.append(_calls_table(run, case_calls(run, plan, case)))
    return f"""<p class="source">{escape(plan.title)}, from
<a href="/arazzo/{escape(plan.file)}">{escape(plan.file)}</a>.</p>
{_run_toggle(view)}
<div class="wide">{plan_svg(run, plan)}</div>
<h3>Every call in run {run}</h3>
{"".join(tables)}"""


def _navigation(view: View) -> str:
    """The links to How it works and to each plan, the plans in their groups."""

    def link(plan: Plan | None, label: str) -> str:
        current = ' aria-current="page"' if plan == view.plan else ""
        return f'<a href="{view.link(plan=plan)}"{current}>{escape(label)}</a>'

    rows = [f"<div>{link(None, HOW_IT_WORKS)}</div>"]
    for group, names in GROUPS.items():
        links = "\n".join(link(p, p.label) for p in map(plan_named, names))
        rows.append(f"<div><b>{group} plans</b>\n{links}</div>")
    return '<nav class="tabs" aria-label="Sections">\n' + "\n".join(rows) + "\n</nav>"


HOW_IT_WORKS = "How it works"


def page(
    run: int,
    current: int,
    plan: Plan | None = None,
    base_url: str = "http://localhost:8000",
    setpoint: float = DEFAULT_SETPOINT,
) -> str:
    """The page the simulator serves at ``/``.

    ``run`` is the run shown and ``current`` the simulator's own. ``plan`` is the
    plan shown, or None for How it works. ``base_url`` is the
    simulator's own address, for the page's curl examples. ``setpoint`` is the
    one the thermostat face shows.
    """
    walk(run)  # validates the run
    view = View(run, current, plan, setpoint)
    panel = _how_it_works(view, base_url) if plan is None else _plan_panel(view, plan)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Thermostat simulator: run {current} of {RUNS}</title>
<style>
body {{ font-family: {SANS}; color: {INK}; max-width: 940px; margin: 2rem auto;
  padding: 0 1rem; line-height: 1.5; text-size-adjust: 100%; }}
code, pre {{ font-family: {MONO}; font-size: 12px; }}
pre {{ background: {GRAY_FILL}; padding: 10px 14px; border-radius: 6px;
  overflow-x: auto; }}
pre.equation code {{ font-size: 15px; font-weight: 600; }}
table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
td, th {{ text-align: left; padding: 4px 8px; border-bottom: 1px solid {GRID};
  vertical-align: top; }}
.numbers td:not(:first-child), .numbers th:not(:first-child) {{ text-align: right;
  font-variant-numeric: tabular-nums; }}
.worked col.in {{ background: {TEAL_FILL}; }}
.worked col.calc {{ background: {GRAY_FILL}; }}
.worked col.out {{ background: {AMBER_FILL}; }}
.worked .groups th {{ text-align: center; font-size: 11px; text-transform: uppercase;
  letter-spacing: 0.04em; color: {MUTED}; border-bottom: none; }}
.worked th span {{ display: block; font-weight: 400; font-size: 11px;
  color: {MUTED}; }}
.muted {{ color: {MUTED}; }}
.source {{ margin-top: 1rem; }}
.route {{ white-space: nowrap; }}
.tag {{ display: flex; align-items: baseline; gap: 12px; margin: 1.25rem 0 0.5rem;
  padding-bottom: 6px; border-bottom: 1px solid {GRID}; font-size: 16px; }}
.tag .muted {{ font-size: 13px; }}
.op {{ border: 1px solid; border-radius: 4px; margin: 0 0 10px;
  box-shadow: 0 0 3px rgba(0, 0, 0, 0.12); }}
.op > summary {{ display: flex; align-items: center; gap: 12px; padding: 6px;
  cursor: pointer; list-style: none; }}
.op > summary::-webkit-details-marker {{ display: none; }}
.op > summary::after {{ content: "\\25BE"; margin-left: auto; padding: 0 8px;
  color: {MUTED}; }}
.op:not([open]) > summary::after {{ content: "\\25B8"; }}
.method {{ min-width: 72px; padding: 6px 0; border-radius: 3px; color: #fff;
  font-weight: 700; font-size: 13px; text-align: center; }}
.path {{ font-size: 14px; font-weight: 600; color: {INK}; }}
.op-summary {{ font-size: 13px; color: {INK}; }}
.opid {{ color: {MUTED}; }}
.op-body {{ padding: 4px 20px 14px; border-top: 1px solid; border-color: inherit; }}
.op-body p {{ margin: 0.5rem 0; }}
.op-section {{ margin: 10px -20px 8px; padding: 8px 20px; font-weight: 700;
  font-size: 13px; background: rgba(255, 255, 255, 0.8);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.1); }}
.op-section .required {{ margin-left: 6px; color: {RED}; font-size: 11px;
  font-weight: 600; }}
.op-section .media {{ float: right; font-weight: 400; font-family: {MONO};
  font-size: 12px; }}
.responses td, .responses th {{ border-bottom: none; vertical-align: top; }}
.responses .status {{ width: 60px; font-weight: 700; font-family: {MONO}; }}
pre.example {{ background: #333333; color: #ffffff; margin: 6px 0 0;
  padding: 8px 12px; border-radius: 4px; white-space: pre-wrap; }}
.op.get {{ border-color: #61affe; background: rgba(97, 175, 254, 0.1); }}
.op.get .method {{ background: #61affe; }}
.op.post {{ border-color: #49cc90; background: rgba(73, 204, 144, 0.1); }}
.op.post .method {{ background: #49cc90; }}
.op.put {{ border-color: #fca130; background: rgba(252, 161, 48, 0.1); }}
.op.put .method {{ background: #fca130; }}
.top {{ display: flex; gap: 32px; align-items: center; margin-bottom: 1rem; }}
.top h1 {{ margin: 0 0 0.5rem; }}
.now {{ border: 1.5px solid {TEAL}; background: {TEAL_FILL}; color: {TEAL};
  border-radius: 6px; padding: 4px 12px; font-weight: 600; }}
.now b {{ font-size: 18px; }}
.top p {{ margin: 0.75rem 0 0; }}
#runs {{ scroll-margin-top: 6rem; }}
.run-toggle {{ display: flex; align-items: center; gap: 12px; margin: 0.5rem 0 1rem; }}
.button {{ display: inline-block; padding: 4px 12px; border: 1px solid {LINE};
  border-radius: 6px; color: {INK}; text-decoration: none; background: #fff;
  min-width: 80px; text-align: center; }}
a.button:hover {{ background: {GRAY_FILL}; }}
.button[aria-disabled] {{ color: {LINE}; border-color: {GRID}; }}
.viewing {{ font-weight: 600; min-width: 60px; text-align: center; }}
.top svg a:hover circle {{ fill: {GRID}; }}
.top > svg {{ flex: none; width: 240px; height: 230px; }}
.tabs {{ border: 1px solid {GRID}; border-width: 1px 0; padding: 8px 0;
  margin-top: 1rem; font-size: 14px; }}
.tabs div {{ display: flex; flex-wrap: wrap; align-items: center; gap: 2px 4px; }}
.tabs b {{ width: 130px; padding-left: 10px; }}
.tabs a {{ padding: 4px 10px; border-radius: 6px; color: {MUTED};
  text-decoration: none; }}
.tabs a:hover {{ background: {GRAY_FILL}; }}
.tabs a[aria-current] {{ background: {TEAL_FILL}; color: {TEAL}; font-weight: 600; }}
.charts {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }}
.charts svg {{ display: block; width: 100%; }}
h4 {{ margin: 1.5rem 0 0.5rem; }}
.wide {{ overflow-x: auto; }}
.pass {{ color: {TEAL}; font-weight: 600; }}
.fail {{ color: {RED}; font-weight: 600; }}
svg {{ max-width: 100%; height: auto; }}
@media (max-width: 700px) {{
  .top {{ flex-direction: column; align-items: flex-start; gap: 16px; }}
  .charts {{ grid-template-columns: 1fr; }}
  .tabs b {{ width: 100%; margin-top: 6px; }}
  .op > summary {{ flex-wrap: wrap; }}
  .wide svg {{ max-width: none; width: 760px; }}
  .wide table {{ min-width: 640px; }}
}}
</style>
</head>
<body>
<header class="top">
{_thermostat(view)}
<div>
<h1>Thermostat simulator</h1>
<span class="now">Simulator on run <b>{current}</b> of {RUNS}</span>
<p class="muted">Try the setpoint with the thermostat's arrows. It shows what the
equation answers at that setpoint in run {current}: the further from
{DEFAULT_SETPOINT:g} °C, the further the room falls short.</p>
</div>
</header>
{_navigation(view)}
<section>
{panel}
</section>
<p class="muted">API: <a href="/docs">/docs</a> ·
<a href="/openapi.yaml">/openapi.yaml</a> ·
state: <a href="/simulator">/simulator</a></p>
</body>
</html>
"""
