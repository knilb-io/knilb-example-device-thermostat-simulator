"""The theory of operation, worked out by the simulator itself.

:func:`walk` plays one run of the four packaged Arazzo files against a fresh
:class:`~thermostat_simulator.thermostat.Thermostat`, step by step, so the page at
``/`` and the README's image show exactly what the files ask and what the
simulator answers. :func:`svg` draws a run as one picture; :func:`page` wraps it
in the page the simulator serves. Nothing here loads anything from the internet:
the page works on a bench LAN.
"""

from __future__ import annotations

import functools
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from html import escape
from typing import Any

from thermostat_simulator.page.arazzo import (
    Clause,
    Plan,
    Step,
    comparisons,
    contract,
    holds,
    plans,
)
from thermostat_simulator.readings import (
    DEFAULT_SETPOINT,
    RUNS,
    creep,
    drift,
    reading,
    setpoint_error,
)
from thermostat_simulator.thermostat import FIRMWARE_VERSION, Thermostat

RUN_SCRIPT = "Run script"
RUNNER = "Test runner"


@dataclass(frozen=True)
class Call:
    """One call in a run, who made it, and the simulator's state after it."""

    number: int
    caller: str
    plan: str
    clause: str
    step_id: str
    request: str
    response: str
    setpoint: float
    count: int
    conditions: tuple[str, ...] = ()
    passed: bool | None = None
    celsius: float | None = None


def _answer(thermostat: Thermostat, step: Step) -> tuple[int, dict[str, Any]]:
    if step.operation_id == "getStatus":
        return 200, {"online": True, "firmware_version": FIRMWARE_VERSION}
    if step.operation_id == "resetThermostat":
        return 200, {"celsius": thermostat.reset()}
    if step.operation_id == "getTemperature":
        return 200, {"celsius": thermostat.temperature()}
    if step.operation_id == "setSetpoint":
        payload = step.payload or {}
        return 200, {"celsius": thermostat.set_setpoint(float(payload["celsius"]))}
    raise ValueError(f"the simulator has no operation {step.operation_id}")


def walk(run: int) -> list[Call]:
    """Every call in ``run``: the run script's, then each Arazzo file's, in order.

    Raises:
        ValueError: ``run`` is not 1 to :data:`RUNS`.
    """
    return list(_walk(run))


@functools.cache
def _walk(run: int) -> tuple[Call, ...]:
    """Every call in ``run``, worked out once: the answers never change.

    Raises:
        ValueError: ``run`` is not 1 to :data:`RUNS`.
    """
    thermostat = Thermostat()
    state = thermostat.set_run(run)
    calls = [
        Call(
            1,
            RUN_SCRIPT,
            "",
            "",
            "",
            f'PUT /simulator {{"run": {run}}}',
            json.dumps({"run": run, "setpoint": 21.0, "count": 0}),
            state.setpoint,
            state.count,
        )
    ]
    for plan in plans():
        for clause in plan.clauses:
            for step in clause.steps:
                status, body = _answer(thermostat, step)
                state = thermostat.state()
                calls.append(
                    Call(
                        len(calls) + 1,
                        RUNNER,
                        plan.file,
                        f"{clause.kind}: {clause.summary}",
                        step.step_id,
                        step.request,
                        json.dumps(body),
                        state.setpoint,
                        state.count,
                        step.conditions,
                        all(holds(c, status, body) for c in step.conditions),
                        body.get("celsius")
                        if step.operation_id == "getTemperature"
                        else None,
                    )
                )
    return tuple(calls)


def readings(run: int, file: str) -> list[float]:
    """The temperatures the Arazzo ``file`` reads in ``run``, in order."""
    return [c.celsius for c in walk(run) if c.plan == file and c.celsius is not None]


def sequence_text(run: int) -> str:
    """Every call in ``run`` as plain text, one per line, under its file."""
    lines = []
    plan = None
    for call in walk(run):
        name = call.plan or call.caller
        if name != plan:
            lines.append(f"# {name}")
            plan = name
        lines.append(
            f"{call.number:>2}  {call.request:<34} -> {call.response}"
            f"   [setpoint {call.setpoint:g}, count {call.count}]"
        )
    return "\n".join(lines) + "\n"


# What each file does, in one line per step. Consecutive sequence clauses that
# call the same operations fold into one row group, "Sequence ×9".


@dataclass(frozen=True)
class Row:
    """One step of a file, folded across the clauses of its group."""

    label: str
    request: str
    check: str


def _fmt(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return f"{value:g}"
    return str(value)


def _span(values: Sequence[Any]) -> str:
    if all(v == values[0] for v in values):
        return _fmt(values[0])
    return f"{_fmt(min(values))}…{_fmt(max(values))}"


def _request(steps: Sequence[Step]) -> str:
    first = steps[0]
    if first.payload is None:
        return f"{first.method} {first.path}"
    fields = ", ".join(
        f'"{key}": {_span([s.payload[key] for s in steps if s.payload])}'
        for key in first.payload
    )
    return f"{first.method} {first.path} {{{fields}}}"


def _sent(clause: Clause) -> dict[str, Any]:
    sent: dict[str, Any] = {}
    for step in clause.steps:
        sent.update(step.payload or {})
    return sent


def _check(steps: Sequence[Step], sent: Sequence[dict[str, Any]]) -> str:
    """What the steps check, beyond status 200, in words."""
    found: dict[str | None, list[dict[str, list[Any]]]] = {}
    for step in steps:
        ops: dict[str | None, dict[str, list[Any]]] = {}
        for condition in step.conditions:
            for c in comparisons(condition):
                if c.field is None and c.op == "==" and c.value == 200:
                    continue
                ops.setdefault(c.field, {}).setdefault(c.op, []).append(c.value)
        for field, by_op in ops.items():
            found.setdefault(field, []).append(by_op)
    words = []
    for field, per_step in found.items():
        name = "status" if field is None else field
        sent_values = [s.get(name) for s in sent]
        if all(set(o) == {"=="} for o in per_step):
            values = [o["=="][0] for o in per_step]
            if values == sent_values:
                words.append(f"{name} is the value sent")
            else:
                words.append(f"{name} is {_span(values)}")
        elif all(set(o) == {">=", "<="} for o in per_step):
            lows = [o[">="][0] for o in per_step]
            highs = [o["<="][0] for o in per_step]
            gaps = {
                (h - s, s - lo)
                for lo, h, s in zip(lows, highs, sent_values, strict=True)
                if s is not None
            }
            if len(gaps) == 1 and None not in sent_values:
                (gap,) = gaps
                if gap[0] == gap[1]:
                    words.append(f"{name} within {gap[0]:g} of the value sent")
                    continue
            words.append(f"{name} {_fmt(min(lows))} to {_fmt(max(highs))}")
        else:
            used = sorted({op for o in per_step for op in o})
            words.append(f"{name} {' and '.join(used)} a value")
    return ", ".join(words) or "status 200"


def _groups(plan: Plan) -> list[list[Clause]]:
    """The plan's clauses, with consecutive same-shape sequence clauses together."""
    groups: list[list[Clause]] = []
    for clause in plan.clauses:
        shape = [s.operation_id for s in clause.steps]
        if (
            groups
            and clause.kind == "Sequence"
            and groups[-1][0].kind == "Sequence"
            and [s.operation_id for s in groups[-1][0].steps] == shape
        ):
            groups[-1].append(clause)
        else:
            groups.append([clause])
    return groups


def rows(plan: Plan) -> list[Row]:
    """The file's steps as rows, with repeated sequence clauses folded together."""
    found = []
    for group in _groups(plan):
        count = len(group)
        label = group[0].kind if count == 1 else f"{group[0].kind} ×{count}"
        sent = [_sent(c) for c in group]
        for i in range(len(group[0].steps)):
            steps = [c.steps[i] for c in group]
            found.append(
                Row(label if i == 0 else "", _request(steps), _check(steps, sent))
            )
    return found


# Drawing. Fixed colours on a white background, so the image reads the same on a
# light or dark page.

WIDTH = 900
SANS = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, 'SF Mono', Menlo, Consolas, monospace"
INK = "#1a1a1a"
MUTED = "#5f5e5a"
LINE = "#888780"
GRID = "#e7e7e7"
FAINT = "#d3d1c7"
BLUE = "#185fa5"
PURPLE = "#534ab7"
PURPLE_FILL = "#eeedfe"
GRAY_FILL = "#f1efe8"
TEAL = "#0f6e56"
TEAL_FILL = "#e1f5ee"
AMBER = "#8a5a00"
AMBER_FILL = "#fdf3dc"
RED = "#a32d2d"


def _text(
    x: float,
    y: float,
    text: str,
    *,
    size: int = 13,
    anchor: str = "start",
    weight: int = 400,
    color: str = INK,
    mono: bool = False,
) -> str:
    family = MONO if mono else SANS
    return (
        f'<text x="{x:g}" y="{y:g}" font-family="{family}" font-size="{size}" '
        f'font-weight="{weight}" fill="{color}" text-anchor="{anchor}">'
        f"{escape(text)}</text>"
    )


def _halo(text: str) -> str:
    """Give a ``<text>`` a white outline, so it reads over the lines under it."""
    return text.replace(
        "<text ", '<text stroke="#ffffff" stroke-width="3" paint-order="stroke" ', 1
    )


def _box(
    x: float, y: float, w: float, h: float, fill: str, stroke: str, dash: bool = False
) -> str:
    dashes = ' stroke-dasharray="5 3"' if dash else ""
    return (
        f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="6" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="1"{dashes}/>'
    )


def _arrow(x1: float, y: float, x2: float, color: str = INK, dash: bool = False) -> str:
    head = -8 if x2 > x1 else 8
    dashes = ' stroke-dasharray="6 4"' if dash else ""
    return (
        f'<line x1="{x1:g}" y1="{y:g}" x2="{x2:g}" y2="{y:g}" stroke="{color}" '
        f'stroke-width="1.5"{dashes}/>'
        f'<path d="M{x2 + head:g} {y - 5:g} L{x2:g} {y:g} L{x2 + head:g} {y + 5:g}" '
        f'fill="none" stroke="{color}" stroke-width="1.5"/>'
    )


def _down(x: float, y1: float, y2: float, color: str) -> str:
    return (
        f'<line x1="{x:g}" y1="{y1:g}" x2="{x:g}" y2="{y2:g}" stroke="{color}" '
        f'stroke-width="1.5"/>'
        f'<path d="M{x - 5:g} {y2 - 8:g} L{x:g} {y2:g} L{x + 5:g} {y2 - 8:g}" '
        f'fill="none" stroke="{color}" stroke-width="1.5"/>'
    )


SCRIPT_X, RUNNER_X, SIM_X = 110, 450, 790
SEQUENCE_HEIGHT = 520


def _sequence(run: int) -> list[str]:
    names = "one of " + " · ".join(p.name for p in plans())
    parts = [
        _text(30, 34, f"How a run works: run {run} of {RUNS}", size=18, weight=600),
        _text(
            30,
            56,
            "A deployment runs one plan. Before each of its runs, the run script "
            "sets the run number here, so run n always reads the same values.",
            color=MUTED,
        ),
        _box(RUNNER_X - 275, 72, 550, 52, AMBER_FILL, AMBER, dash=True),
        _text(
            RUNNER_X,
            93,
            "Arazzo file: the deployment's plan",
            anchor="middle",
            weight=600,
        ),
        _text(RUNNER_X, 113, names, size=11, anchor="middle", mono=True, color=AMBER),
        _down(RUNNER_X, 124, 156, AMBER),
        _text(RUNNER_X + 8, 145, "lists the plan's calls", size=11, color=AMBER),
    ]
    heads = (
        (SCRIPT_X, RUN_SCRIPT, "yours: sets, then starts", GRAY_FILL, LINE),
        (RUNNER_X, RUNNER, "runs the deployment", PURPLE_FILL, PURPLE),
        (SIM_X, "Thermostat simulator", "answers each call", TEAL_FILL, TEAL),
    )
    for x, title, sub, fill, stroke in heads:
        parts.append(_box(x - 85, 158, 170, 46, fill, stroke))
        parts.append(_text(x, 178, title, anchor="middle", weight=600))
        parts.append(_text(x, 195, sub, size=12, anchor="middle", color=MUTED))
        parts.append(
            f'<line x1="{x}" y1="204" x2="{x}" y2="472" stroke="{LINE}" '
            f'stroke-width="1" stroke-dasharray="4 4"/>'
        )
    messages = (
        (
            SCRIPT_X,
            SIM_X,
            250,
            "1. Set the run",
            f'PUT /simulator {{"run": {run}}}',
        ),
        (SCRIPT_X, RUNNER_X, 300, f"2. Start run {run}", "of the deployment"),
        (RUNNER_X, SIM_X, 350, "3. The plan's calls", "in its file's order"),
        (SIM_X, RUNNER_X, 400, "4. The answers", "checked against each step"),
        (RUNNER_X, SCRIPT_X, 450, f"5. Run {run}'s result", "pass or fail"),
    )
    for start, end, y, title, detail in messages:
        left = min(start, end)
        mono = detail.startswith("PUT ")
        parts.append(_text(left + 12, y - 22, title, size=12, weight=600))
        parts.append(
            _text(
                left + 12,
                y - 8,
                detail,
                size=11,
                color=INK if mono else MUTED,
                mono=mono,
            )
        )
        parts.append(
            _arrow(
                start,
                y,
                end,
                color=TEAL if SIM_X in (start, end) else INK,
                dash=start == SIM_X,
            )
        )
    parts.append(
        _text(
            SCRIPT_X - 85,
            500,
            f"Then the next run, up to run {RUNS}: one plan, {RUNS} runs, "
            f"{RUNS} results.",
            size=12,
            weight=600,
        )
    )
    return parts


@dataclass(frozen=True)
class _Series:
    values: Sequence[float]
    color: str
    dashed: bool = False
    label: str = ""


def _chart(
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    xlabel: str,
    xticks: Sequence[str],
    series: Sequence[_Series],
    ylim: tuple[float, float],
    *,
    highlight: int | None = None,
    every: int = 1,
    background: Sequence[Sequence[float]] = (),
) -> list[str]:
    left, right, top, bottom = x + 52, x + w - 12, y + 30, y + h - 44
    low, high = ylim
    count = len(xticks)

    def px(i: int) -> float:
        return left + (right - left) * (i / (count - 1) if count > 1 else 0.5)

    def py(v: float) -> float:
        return bottom - (bottom - top) * (v - low) / (high - low)

    parts = [_text(x, y + 14, title, size=13, weight=600)]
    step = 1 if high - low <= 6 else 2
    value = low
    while value <= high + 1e-9:
        parts.append(
            f'<line x1="{left:g}" y1="{py(value):g}" x2="{right:g}" y2="{py(value):g}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        parts.append(
            _text(
                left - 6,
                py(value) + 4,
                f"{value:g}",
                size=11,
                anchor="end",
                color=MUTED,
            )
        )
        value += step
    for i, label in enumerate(xticks):
        if i % every == 0 or i == count - 1:
            parts.append(
                _text(px(i), bottom + 16, label, size=11, anchor="middle", color=MUTED)
            )
    parts.append(
        _text(
            (left + right) / 2,
            bottom + 34,
            xlabel,
            size=12,
            anchor="middle",
            color=MUTED,
        )
    )
    parts.append(
        f'<text x="{x + 12:g}" y="{(top + bottom) / 2:g}" font-family="{SANS}" '
        f'font-size="12" fill="{MUTED}" text-anchor="middle" '
        f'transform="rotate(-90 {x + 12:g} {(top + bottom) / 2:g})">'
        "Temperature, °C</text>"
    )
    for values in background:
        points = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in enumerate(values))
        parts.append(
            f'<polyline points="{points}" fill="none" stroke="{FAINT}" '
            f'stroke-width="1"/>'
        )
    for s in series:
        points = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in enumerate(s.values))
        dash = ' stroke-dasharray="6 4"' if s.dashed else ""
        width = 1.5 if s.dashed else 2
        parts.append(
            f'<polyline points="{points}" fill="none" stroke="{s.color}" '
            f'stroke-width="{width}"{dash}/>'
        )
        if not s.dashed:
            for i, v in enumerate(s.values):
                radius = 5 if highlight == i else (2 if count > 12 else 3)
                parts.append(
                    f'<circle cx="{px(i):.1f}" cy="{py(v):.1f}" r="{radius}" '
                    f'fill="{s.color}"/>'
                )
        if s.label and s.dashed:
            last = s.values[-1]
            parts.append(
                _text(
                    right, py(last) - 6, s.label, size=11, anchor="end", color=s.color
                )
            )
        elif s.label:
            first = s.values[0]
            parts.append(
                _halo(
                    _text(
                        px(0) + 8,
                        py(first) - 10,
                        s.label,
                        size=11,
                        weight=600,
                        color=s.color,
                    )
                )
            )
    if highlight is not None:
        hx, hv = px(highlight), series[0].values[highlight]
        anchor = "middle"
        if highlight < count / 8:
            anchor = "start"
        elif highlight > count * 7 / 8:
            anchor = "end"
        parts.append(
            _text(
                hx,
                py(hv) - 10,
                f"run {highlight + 1}: {hv:.1f}",
                size=11,
                anchor=anchor,
                weight=600,
                color=BLUE,
            )
        )
    return parts


def _limits(plan: Plan) -> tuple[float, float]:
    """The band the file's temperature reads check, from its first one."""
    for clause in plan.clauses:
        for step in clause.steps:
            if step.operation_id == "getTemperature":
                found = {
                    c.op: c.value for cond in step.conditions for c in comparisons(cond)
                }
                return float(found[">="]), float(found["<="])
    raise ValueError(f"{plan.file} reads no temperature")


def _setpoints(plan: Plan) -> list[float]:
    """The setpoint each sequence clause sends, or the case's own, 21 °C."""
    return [
        float(_sent(c).get("celsius", DEFAULT_SETPOINT))
        for c in plan.clauses
        if c.kind == "Sequence"
    ]


def svg(run: int) -> str:
    """How a run works, for ``run``, as one SVG image: the README's first image.

    Raises:
        ValueError: ``run`` is not 1 to :data:`RUNS`.
    """
    walk(run)  # validates the run
    height = SEQUENCE_HEIGHT + 10
    body = _sequence(run)
    return _svg(body, height, f"How a run of the thermostat simulator works, run {run}")


def _svg(body: list[str], height: float, label: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height:g}" '
        f'viewBox="0 0 {WIDTH} {height:g}" role="img" aria-label="{escape(label)}">\n'
        f'<rect width="{WIDTH}" height="{height:g}" fill="#ffffff"/>\n'
        + "\n".join(body)
        + "\n</svg>\n"
    )


# One plan: its calls in one run, folded the way rows() folds them, then its chart.

PLAN_RUNNER_X, PLAN_SIM_X = 230, 720
STEP_H = 80
CHART_H = 260


def plan_named(name: str) -> Plan:
    """The plan whose file is ``<name>.arazzo.yaml``.

    Raises:
        KeyError: no plan has that name.
    """
    for plan in plans():
        if plan.name == name:
            return plan
    raise KeyError(name)


def _answer_text(bodies: Sequence[dict[str, Any]]) -> str:
    if all(b == bodies[0] for b in bodies):
        return json.dumps(bodies[0])
    fields = ", ".join(
        f'"{key}": {_span([b[key] for b in bodies])}' for key in bodies[0]
    )
    return f"{{{fields}}}"


def _result_text(calls: Sequence[Call]) -> tuple[str, str]:
    passed = sum(1 for c in calls if c.passed)
    if passed == len(calls):
        return ("pass" if len(calls) == 1 else f"all {len(calls)} pass"), TEAL
    return f"{len(calls) - passed} of {len(calls)} fail", RED


def _plan_chart(
    run: int,
    plan: Plan,
    y: float,
    *,
    x: float = 30,
    w: float = WIDTH - 60,
    grid: bool = False,
) -> list[str]:
    sequences = [c for c in plan.clauses if c.kind == "Sequence"]
    low, high = _limits(plan)
    limits = [
        (f"check limit {high:g}", high),
        (f"check limit {low:g}", low),
    ]
    if not sequences:
        values = [readings(r, plan.file)[0] for r in range(1, RUNS + 1)]
        title = f"Across all {RUNS} runs: the one reading in each run"
        short = f"all {RUNS} runs"
        xlabel, ticks, highlight, every = (
            "Run",
            [str(r) for r in range(1, RUNS + 1)],
            run - 1,
            5,
        )
        dashed = [_Series([v] * RUNS, LINE, True, label) for label, v in limits]
        others: list[list[float]] = []
    else:
        values = readings(run, plan.file)
        others = [readings(r, plan.file) for r in range(1, RUNS + 1) if r != run]
        sent = [_sent(c).get("celsius") for c in sequences]
        highlight, every = None, 1
        if None in sent:
            title = f"Run {run}: the reading in each clause"
            short = f"run {run}, by clause"
            xlabel, ticks = "Clause", [str(i) for i in range(1, len(values) + 1)]
            dashed = [
                _Series([v] * len(values), LINE, True, label) for label, v in limits
            ]
        else:
            setpoints = [float(s) for s in sent if s is not None]
            dashed = [_Series(setpoints, LINE, True, "setpoint")]
            if len(set(setpoints)) > 1:
                title = f"Run {run}: the reading against the setpoint sent"
                short = f"run {run}, by setpoint"
                xlabel, ticks = "Setpoint sent, °C", [f"{s:g}" for s in setpoints]
            else:
                title = (
                    f"Run {run}: the reading in each clause, all at {setpoints[0]:g} °C"
                )
                short = f"run {run}, {setpoints[0]:g} °C each clause"
                xlabel, ticks = "Clause", [str(i) for i in range(1, len(values) + 1)]
    every_value = (
        values + [v for s in dashed for v in s.values] + [v for o in others for v in o]
    )
    ylim = (math.floor(min(every_value)) - 1, math.ceil(max(every_value)) + 1)
    parts = (
        []
        if grid
        else [
            _text(
                30,
                y,
                f"Blue: run {run}. Gray: the other runs. Dashed: the setpoint sent, "
                "or the check's limits.",
                size=12,
                color=MUTED,
            )
        ]
    )
    parts += _chart(
        x,
        y + 12,
        w,
        CHART_H,
        f"{plan.case}: {short}" if grid else title,
        xlabel,
        ticks,
        [
            _Series(values, BLUE, label="" if highlight is not None else f"run {run}"),
            *dashed,
        ],
        ylim,
        highlight=highlight,
        every=every,
        background=others,
    )
    return parts


def plan_svg(run: int, plan: Plan) -> str:
    """One plan's calls in ``run``, folded, with its chart, as one SVG image.

    Raises:
        ValueError: ``run`` is not 1 to :data:`RUNS`.
    """
    calls = [c for c in walk(run) if c.plan == plan.file]
    parts = [
        _text(30, 34, f"{plan.case}: run {run} of {RUNS}", size=18, weight=600),
        _text(
            30,
            56,
            f"Run {run} of a deployment of this plan: the calls {plan.file} lists, "
            "in order, each answer checked against its step.",
            color=MUTED,
        ),
    ]
    heads = (
        (PLAN_RUNNER_X, RUNNER, "runs the plan", PURPLE_FILL, PURPLE),
        (PLAN_SIM_X, "Thermostat simulator", "answers each call", TEAL_FILL, TEAL),
    )
    for x, title, sub, fill, stroke in heads:
        parts.append(_box(x - 85, 74, 170, 46, fill, stroke))
        parts.append(_text(x, 94, title, anchor="middle", weight=600))
        parts.append(_text(x, 111, sub, size=12, anchor="middle", color=MUTED))
    y = 140.0
    index = 0
    frames: list[str] = []
    for group in _groups(plan):
        top = y
        count = len(group)
        label = group[0].kind if count == 1 else f"{group[0].kind} ×{count}"
        detail = (
            group[0].summary if count == 1 else f"{count} clauses, one after another"
        )
        frames.append(_box(40, top, WIDTH - 80, 0, "none", AMBER, dash=True))
        parts.append(_text(52, top + 18, label, size=12, weight=600, color=AMBER))
        parts.append(_text(52, top + 34, detail, size=11, color=MUTED))
        y += 30
        sent = [_sent(c) for c in group]
        per_clause = len(group[0].steps)
        group_calls = calls[index : index + count * per_clause]
        index += count * per_clause
        for i in range(per_clause):
            steps = [c.steps[i] for c in group]
            step_calls = group_calls[i::per_clause]
            bodies = [json.loads(c.response) for c in step_calls]
            result, color = _result_text(step_calls)
            parts.append(
                _text(PLAN_RUNNER_X + 12, y + 14, _request(steps), size=12, mono=True)
            )
            parts.append(_arrow(PLAN_RUNNER_X, y + 22, PLAN_SIM_X, color=TEAL))
            parts.append(
                _text(
                    PLAN_RUNNER_X + 12, y + 46, _answer_text(bodies), size=12, mono=True
                )
            )
            parts.append(
                _arrow(PLAN_SIM_X, y + 54, PLAN_RUNNER_X, color=TEAL, dash=True)
            )
            parts.append(
                _text(
                    PLAN_RUNNER_X + 12,
                    y + 70,
                    f"check: {_check(steps, sent)}",
                    size=11,
                    color=MUTED,
                )
            )
            parts.append(
                _text(
                    PLAN_SIM_X - 12,
                    y + 70,
                    result,
                    size=11,
                    weight=600,
                    color=color,
                    anchor="end",
                )
            )
            y += STEP_H
        frames[-1] = _box(40, top, WIDTH - 80, y - top + 4, "none", AMBER, dash=True)
        y += 16
    for x, *_ in heads:
        parts.insert(
            0,
            f'<line x1="{x}" y1="120" x2="{x}" y2="{y - 12:g}" stroke="{LINE}" '
            f'stroke-width="1" stroke-dasharray="4 4"/>',
        )
    parts = frames + parts
    parts += _plan_chart(run, plan, y + 16)
    height = y + 16 + 12 + CHART_H + 20
    return _svg(parts, height, f"{plan.case}, run {run}: its calls and readings")


def charts_svg(run: int) -> str:
    """What each of the four plans reads, as one 2 by 2 grid of charts.

    Raises:
        ValueError: ``run`` is not 1 to :data:`RUNS`.
    """
    walk(run)  # validates the run
    w = (WIDTH - 60 - 20) / 2
    parts = [
        _text(
            30,
            20,
            f"Blue: run {run}. Gray: the other {RUNS - 1} runs. Dashed: the setpoint "
            "sent, or the check's limits.",
            size=12,
            color=MUTED,
        )
    ]
    for i, plan in enumerate(plans()):
        x = 30 + (i % 2) * (w + 20)
        y = 30 + (i // 2) * (CHART_H + 20)
        parts += _plan_chart(run, plan, y, x=x, w=w, grid=True)
    height = 30 + 2 * (CHART_H + 20) + 10
    return _svg(parts, height, f"What each plan reads, run {run}")


# The How it works tab: the API, the equation worked through, and the charts.

WORKED = (
    ("Temperature check", DEFAULT_SETPOINT, 1),
    ("Temperature soak, clause 6", DEFAULT_SETPOINT, 6),
    ("Setpoint hold, clause 5", 23.0, 5),
    ("Setpoint sweep, clause 1", 17.0, 1),
)
"""Readings the plans take, as (where, setpoint, count), to work through."""


def _example(schema: dict[str, Any]) -> dict[str, Any]:
    name = schema["$ref"].rsplit("/", 1)[1]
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
                    _example(body["application/json"]["schema"]) if body else None,
                    tuple(
                        (
                            status,
                            response["description"],
                            _example(response["content"]["application/json"]["schema"]),
                        )
                        for status, response in operation["responses"].items()
                    ),
                )
            )
    return found


def _control_operations(current: int) -> list[_Operation]:
    state = {"run": current, "setpoint": DEFAULT_SETPOINT, "count": 0}
    return [
        _Operation(
            "GET",
            "/simulator",
            "Read the simulator's state",
            "The run, the setpoint and the count: how many times the temperature has "
            "been read at that setpoint.",
            None,
            None,
            (("200", "Successful Response", state),),
        ),
        _Operation(
            "PUT",
            "/simulator",
            "Set the run",
            "Goes to the start of that run: the setpoint goes back to "
            f"{DEFAULT_SETPOINT:g} °C and the count to 0. Send only the run; during a "
            "run, POST /setpoint changes the setpoint.",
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
    if op.request is not None:
        request = (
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
    """The readings worked through, grouped into inputs, the terms and the output."""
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
    return f"""<table class="numbers worked">
<colgroup><col><col span="3" class="in"><col span="3" class="calc"><col class="out">
</colgroup>
<tr class="groups"><th></th><th colspan="3">Inputs</th>
<th colspan="3">Calculated from the inputs</th><th>Output</th></tr>
<tr><th>Example</th><th>Run</th><th>Setpoint</th><th>Count</th>
<th>Setpoint error<span>from setpoint</span></th><th>Drift<span>from run</span></th>
<th>Creep<span>from count</span></th><th>Reading<span>setpoint + the three</span></th>
</tr>
{"".join(body)}
</table>"""


def _how_it_works(view: View, base_url: str) -> str:
    run, current = view.run, view.current
    answer = reading(current, DEFAULT_SETPOINT, 1)
    base_url = escape(base_url)  # it comes from the request's Host header
    put = (
        f"curl -X PUT {base_url}/simulator "
        f"-H 'Content-Type: application/json' -d '{{\"run\": {current}}}'"
    )
    names = ", ".join(escape(p.case) for p in plans())
    taken = sum(len(readings(run, p.file)) for p in plans())
    return f"""<p class="source">Thermostat Simulator API, from
<a href="/openapi.yaml">thermostat-simulator.openapi.yaml</a>.</p>
<p>A stand-in for a thermostat. Four test plans are included ({names}). Every
temperature it answers comes from one fixed equation.</p>
<h3>The API</h3>
{_api(current)}
<p>Try it: set run {current}, reset the thermostat and read the temperature. Repeat
the reset and the read as often as you like and the answer is the same.</p>
<pre><code>{put}
curl -X POST {base_url}/reset
curl {base_url}/temperature     # {{"celsius": {answer}}}, every time</code></pre>
<h3>What the simulator keeps</h3>
<p>Three values, held in memory by the one simulator process. Nothing is written to
disk, so a restart goes back to run 1. <code>GET /simulator</code> shows them.</p>
<table>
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
</table>
<p>This page never changes them. Its run buttons (<code>?preview=</code>) and the
thermostat's arrows (<code>?setpoint=</code>) only change what the page shows.</p>
<h3>Every reading is one fixed equation</h3>
<pre class="equation"><code>temperature = setpoint + setpoint error + drift(run) \
+ creep(count)</code></pre>
<ul>
<li><b>Setpoint error</b>: the reading falls short of the setpoint, back towards
the room's {DEFAULT_SETPOINT:g} °C, by 0.06 °C times the square of the distance.</li>
<li><b>Drift</b>: the room warms about 1.2 °C over the {RUNS} runs, with a small
wobble.</li>
<li><b>Creep</b>: the reading rises a little as the count goes up, by 0.6 °C at
most. The count is how many times the temperature has been read at this setpoint; a
new setpoint puts it back to 0.</li>
<li><code>POST /reset</code> puts the setpoint back to {DEFAULT_SETPOINT:g} °C and
the count to 0. Every plan calls it in its Setup clause, so every case starts
from the same state. <code>GET /status</code> changes nothing.</li>
</ul>
<p>Nothing else goes in: no clock, no random numbers, no memory of earlier runs.
The same run, setpoint and count give the same reading on any machine, any day, so
repeating a series repeats its history exactly, as the curl calls under The API
show.</p>
<h3>Try another run</h3>
<p class="muted">Step through the runs to see what each plan reads. The
thermostat's arrows only preview; during a test, <code>POST /setpoint</code> sets
it.</p>
{_run_toggle(view)}
{charts_svg(run)}
<h3>Examples: how a reading is built</h3>
<p>These are only {len(WORKED)} of the {taken} readings the plans take in run {run}: one
example from each plan. The charts above show all {taken}.</p>
{_worked_table(run)}"""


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
        _text(cx, 112, f"{room:.1f}°", size=44, anchor="middle", weight=600),
        _text(cx, 132, "ROOM, °C", size=10, anchor="middle", color=MUTED),
        _text(
            cx,
            160,
            f"SET {view.setpoint:g}°",
            size=15,
            anchor="middle",
            weight=600,
            color=TEAL,
        ),
        _text(cx, 178, f"RUN {view.current}", size=11, anchor="middle", color=MUTED),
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


def _calls_table(run: int, calls: list[Call]) -> str:
    body = []
    for call in calls:
        checks = "<br>".join(f"<code>{escape(c)}</code>" for c in call.conditions)
        result = "pass" if call.passed else "fail"
        body.append(
            "<tr>"
            f"<td>{escape(call.clause)}</td>"
            f"<td><code>{escape(call.request)}</code></td><td>{checks}</td>"
            f"<td><code>{escape(call.response)}</code></td>"
            f'<td class="{result}">{result}</td>'
            "</tr>"
        )
    return f"""<table>
<tr><th>Clause</th><th>Request</th><th>Success criteria</th>
<th>Answer in run {run}</th><th>Result</th></tr>
{"".join(body)}
</table>"""


def _plan_panel(view: View, plan: Plan) -> str:
    run = view.run
    calls = [c for c in walk(run) if c.plan == plan.file]
    return f"""<p class="source">{escape(plan.title)}, from
<a href="/arazzo/{escape(plan.file)}">{escape(plan.file)}</a>.</p>
{_run_toggle(view)}
{plan_svg(run, plan)}
<h3>Every call in run {run}</h3>
{_calls_table(run, calls)}"""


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
    plan tab open, or None for the How it works tab. ``base_url`` is the
    simulator's own address, for the page's curl examples. ``setpoint`` is the
    one the thermostat face shows.
    """
    walk(run)  # validates the run
    view = View(run, current, plan, setpoint)
    tabs = [
        f'<a href="{view.link(plan=None)}"'
        + (' aria-current="page"' if plan is None else "")
        + f">{HOW_IT_WORKS}</a>"
    ] + [
        f'<a href="{view.link(plan=p)}"'
        + (' aria-current="page"' if p == plan else "")
        + f">{escape(p.case)}</a>"
        for p in plans()
    ]
    panel = _how_it_works(view, base_url) if plan is None else _plan_panel(view, plan)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Thermostat simulator: run {current} of {RUNS}</title>
<style>
body {{ font-family: {SANS}; color: {INK}; max-width: 940px; margin: 2rem auto;
  padding: 0 1rem; line-height: 1.5; }}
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
  padding: 8px 12px; border-radius: 4px; }}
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
.tabs {{ display: flex; gap: 4px; border-bottom: 1px solid {LINE};
  margin-top: 1rem; }}
.tabs a {{ padding: 8px 16px; border: 1px solid transparent; border-bottom: none;
  border-radius: 6px 6px 0 0; color: {MUTED}; text-decoration: none; }}
.tabs a[aria-current] {{ border-color: {LINE}; background: #fff; color: {INK};
  font-weight: 600; margin-bottom: -1px; }}
.pass {{ color: {TEAL}; font-weight: 600; }}
.fail {{ color: {RED}; font-weight: 600; }}
svg {{ max-width: 100%; height: auto; }}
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
<nav class="tabs" aria-label="Sections">
{chr(10).join(tabs)}
</nav>
<section>
{panel}
</section>
<p class="muted">API: <a href="/docs">/docs</a> ·
<a href="/openapi.yaml">/openapi.yaml</a> ·
state: <a href="/simulator">/simulator</a></p>
</body>
</html>
"""
