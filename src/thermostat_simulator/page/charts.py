"""One chart for each case: what it reads in one run, with every other run behind it.

The run shown is in color and the other runs are gray. A case that reads once is
charted run by run instead. The dashed lines are the setpoint, or the limits that the
plan checks the readings against.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from thermostat_simulator.page.arazzo import Case, Plan, comparisons
from thermostat_simulator.page.drawing import (
    BLUE,
    FAINT,
    GRID,
    LINE,
    MUTED,
    PURPLE,
    SANS,
    TEAL,
    WIDTH,
    halo,
    image,
    text,
)
from thermostat_simulator.page.walk import Call, case_calls
from thermostat_simulator.readings import RUNS

HEIGHT = 260
HALF = 430
"""The width of a chart that shares its row with another."""

COLORS = (BLUE, PURPLE, TEAL)
"""The lines of the run shown, in order."""


@dataclass(frozen=True)
class Reference:
    """A dashed line: the setpoint or a limit, one value for each place along x.

    ``upper`` is True for an upper limit, whose name goes above its line.
    """

    label: str
    values: tuple[float, ...]
    upper: bool = False


@dataclass(frozen=True)
class Chart:
    """What one case reads, ready to draw.

    ``lines`` holds the run shown, and ``others`` the same lines in every other run,
    in gray. ``joined`` is False where the places along x have no order, such as the
    fan's modes: the readings are then points, not a line.
    """

    subtitle: str
    ylabel: str
    xlabel: str
    ticks: tuple[str, ...]
    lines: dict[str, tuple[float, ...]]
    others: tuple[tuple[float, ...], ...]
    references: tuple[Reference, ...]
    joined: bool = True
    highlight: int | None = None


def _reads(run: int, plan: Plan, case: Case) -> list[Call]:
    """The case's readings, without any its setup takes."""
    calls = case_calls(run, plan, case)
    return [c for c in calls if c.read is not None and c.kind != "Setup"]


def _limits(call: Call) -> list[tuple[str, float]]:
    """The limits the call's reading is checked against, lowest first."""
    conditions = call.step.conditions if call.step else ()
    found = [
        c
        for condition in conditions
        for c in comparisons(condition)
        if c.op in (">=", "<=")
    ]
    return sorted((c.op, float(c.value)) for c in found)


def _limit_lines(calls: Sequence[Call]) -> tuple[Reference, ...]:
    """The limits along the line, the highest first.

    A second lower limit, inside the first, is the guard limit.
    """
    per_call = [_limits(c) for c in calls]
    lines = []
    for i, (op, _) in enumerate(per_call[0]):
        values = tuple(limits[i][1] for limits in per_call)
        guard = (
            op == ">="
            and len(per_call[0]) > 2
            and values[0] == max(v for o, v in per_call[0] if o == ">=")
        )
        name = "guard limit" if guard else "check limit"
        if len(set(values)) == 1:
            name += f" {values[0]:g}"
        lines.append(Reference(name, values, upper=op == "<="))
    return tuple(lines)


def _split(calls: Sequence[Call]) -> dict[str, list[Call]]:
    """The readings as lines: before and after a change, or one for each damper."""
    per_clause: dict[int, list[Call]] = {}
    for call in calls:
        per_clause.setdefault(call.clause, []).append(call)
    if all(len(found) == 2 for found in per_clause.values()):
        return {
            "before": [found[0] for found in per_clause.values()],
            "after": [found[1] for found in per_clause.values()],
        }
    fans = [c.state.fan for c in calls]
    if len({f.rpm for f in fans}) > 1 and len({f.damper for f in fans}) > 1:
        lines: dict[str, list[Call]] = {}
        for call in calls:
            lines.setdefault(f"damper {call.state.fan.damper}°", []).append(call)
        return lines
    return {"": list(calls)}


def _airflow_axis(calls: Sequence[Call]) -> tuple[str, str, list[str], bool]:
    """What an airflow case changes: its subtitle, its x label, ticks, and joined."""
    fans = [c.state.fan for c in calls]
    if len({f.mode for f in fans}) > 1:
        return "by mode", "Mode", [f.mode for f in fans], False
    if len({f.rpm for f in fans}) > 1:
        return "by fan speed", "Fan speed, rpm", [str(f.rpm) for f in fans], True
    vents = [str(c.step.query["vent"]) for c in calls if c.step]
    return "by vent", "Vent", vents, False


def chart(run: int, plan: Plan, case: Case) -> Chart:
    """What ``case`` reads in ``run``, with every other run behind it.

    Raises:
        ValueError: the case reads nothing.
    """
    calls = _reads(run, plan, case)
    if not calls:
        raise ValueError(f"{case.name} reads nothing")
    ylabel = "Airflow, cfm" if "cfm" in calls[0].response else "Temperature, °C"
    if len(calls) == 1:
        reads = [_reads(r, plan, case)[0] for r in range(1, RUNS + 1)]
        return Chart(
            f"all {RUNS} runs",
            ylabel,
            "Run",
            tuple(str(r) for r in range(1, RUNS + 1)),
            {"": tuple(c.read or 0.0 for c in reads)},
            (),
            _limit_lines(reads),
            highlight=run - 1,
        )

    def values(found: Sequence[Call]) -> tuple[float, ...]:
        return tuple(c.read or 0.0 for c in found)

    split = _split(calls)
    others = tuple(
        values(line)
        for r in range(1, RUNS + 1)
        if r != run
        for line in _split(_reads(r, plan, case)).values()
    )
    along = list(split.values())[-1]  # the reads that set the places along x
    lines = {name: values(line) for name, line in split.items()}
    if ylabel.startswith("Airflow"):
        subtitle, xlabel, ticks, joined = _airflow_axis(along)
        references = _limit_lines(along) if len(split) == 1 else ()
        return Chart(
            f"run {run}, {subtitle}",
            ylabel,
            xlabel,
            tuple(ticks),
            lines,
            others,
            references,
            joined,
        )
    setpoints = tuple(c.state.setpoint for c in along)
    limits = _limit_lines(along)
    sent = any(
        c.step and c.step.operation_id == "setSetpoint"
        for c in case_calls(run, plan, case)
    )
    references = (Reference("setpoint", setpoints),) if sent else ()
    fixed = all(len(set(r.values)) == 1 for r in limits)
    if fixed or any(r.label == "guard limit" for r in limits):
        references += limits  # limits that only follow the setpoint are left out
    if len(set(setpoints)) > 1:
        subtitle, xlabel = f"run {run}, by setpoint", "Setpoint, °C"
        ticks = [f"{s:g}" for s in setpoints]
    else:
        subtitle = f"run {run}, {setpoints[0]:g} °C in each clause"
        xlabel, ticks = "Clause", [str(i + 1) for i in range(len(along))]
    return Chart(subtitle, ylabel, xlabel, tuple(ticks), lines, others, references)


def _scale(drawn: Chart) -> tuple[float, float, int]:
    """The lowest and highest value on the y axis, and the step between its lines."""
    values = [v for line in (*drawn.lines.values(), *drawn.others) for v in line] + [
        v for r in drawn.references for v in r.values
    ]
    if drawn.ylabel.startswith("Airflow"):
        step = 20
        low = step * math.floor(min(values) / step - 0.5)
        return low, step * math.ceil(max(values) / step + 0.25), step
    low, high = math.floor(min(values)) - 1, math.ceil(max(values)) + 1
    return low, high, 1 if high - low <= 6 else 2


def draw(drawn: Chart, title: str, x: float, y: float, w: float, run: int) -> list[str]:
    """The chart as SVG elements, ``w`` wide and :data:`HEIGHT` high, at ``x, y``."""
    several = len(drawn.lines) > 1  # each line's name goes to the right of its end
    left, right = x + 52, x + w - (82 if several else 12)
    top, bottom = y + 30, y + HEIGHT - 44
    low, high, step = _scale(drawn)
    count = len(drawn.ticks)
    every = 5 if count > 12 else 1
    inset = 0 if drawn.joined else (right - left) / count / 2

    def px(i: int) -> float:
        share = i / (count - 1)
        return left + inset + (right - left - 2 * inset) * share

    def py(v: float) -> float:
        return bottom - (bottom - top) * (v - low) / (high - low)

    def polyline(values: Sequence[float], look: str) -> str:
        points = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in enumerate(values))
        return f'<polyline points="{points}" fill="none" {look}/>'

    def dots(values: Sequence[float], color: str, radius: float) -> list[str]:
        return [
            f'<circle cx="{px(i):.1f}" cy="{py(v):.1f}" '
            f'r="{5 if drawn.highlight == i else radius:g}" fill="{color}"/>'
            for i, v in enumerate(values)
        ]

    def reference_label(reference: Reference) -> str:
        """A limit's name above the end of its line, any other's under its lowest."""
        values = reference.values
        if len(set(values)) == 1:
            at, anchor = right, "end"
            down = 14 if reference.label == "setpoint" else -6
        else:
            at, anchor = px(values.index(min(values))) + 8, "start"
            down = -14 if reference.upper else 15
        label = text(
            at,
            py(min(values)) + down,
            reference.label,
            size=11,
            anchor=anchor,
            color=MUTED,
        )
        return halo(label)

    parts = [text(x, y + 14, title, size=13, weight=600)]
    for value in range(int(low), int(high) + 1, step):
        parts.append(
            f'<line x1="{left:g}" y1="{py(value):g}" x2="{right:g}" y2="{py(value):g}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        parts.append(
            text(
                left - 6, py(value) + 4, f"{value}", size=11, anchor="end", color=MUTED
            )
        )
    for i, label in enumerate(drawn.ticks):
        if i % every == 0 or i == count - 1:
            parts.append(
                text(px(i), bottom + 16, label, size=11, anchor="middle", color=MUTED)
            )
    middle = (left + right) / 2
    parts.append(
        text(middle, bottom + 34, drawn.xlabel, size=12, anchor="middle", color=MUTED)
    )
    parts.append(
        f'<text x="{x + 12:g}" y="{(top + bottom) / 2:g}" font-family="{SANS}" '
        f'font-size="12" fill="{MUTED}" text-anchor="middle" '
        f'transform="rotate(-90 {x + 12:g} {(top + bottom) / 2:g})">'
        f"{drawn.ylabel}</text>"
    )
    for values in drawn.others:
        if drawn.joined:
            parts.append(polyline(values, f'stroke="{FAINT}" stroke-width="1"'))
        else:
            parts += dots(values, FAINT, 3)
    for reference in drawn.references:
        values = reference.values
        if drawn.joined:
            look = f'stroke="{LINE}" stroke-width="1.5" stroke-dasharray="6 4"'
            parts.append(polyline(values, look))
            parts.append(reference_label(reference))
            continue
        for i, v in enumerate(values):
            parts.append(
                f'<line x1="{px(i) - 30:.1f}" y1="{py(v):.1f}" x2="{px(i) + 30:.1f}" '
                f'y2="{py(v):.1f}" stroke="{LINE}" stroke-width="1.5" '
                f'stroke-dasharray="6 4"/>'
            )
    for (name, values), color in zip(drawn.lines.items(), COLORS, strict=False):
        if drawn.joined:
            parts.append(polyline(values, f'stroke="{color}" stroke-width="2"'))
        parts += dots(values, color, 2 if count > 12 else 3 if drawn.joined else 4)
        if drawn.highlight is None:
            label = text(
                right + 8 if several else px(0) + 8,
                py(values[-1]) + 4 if several else py(values[0]) - 10,
                name or f"run {run}",
                size=11,
                weight=600,
                color=color,
            )
            parts.append(halo(label))
    if drawn.highlight is not None:
        at = drawn.highlight
        shown = next(iter(drawn.lines.values()))[at]
        anchor = "middle"
        if at < count / 8:
            anchor = "start"
        elif at > count * 7 / 8:
            anchor = "end"
        parts.append(
            text(
                px(at),
                py(shown) - 10,
                f"run {run}: {shown:.1f}",
                size=11,
                anchor=anchor,
                weight=600,
                color=BLUE,
            )
        )
    return parts


def legend(run: int) -> str:
    """What the colors and the dashes mean, in every chart."""
    return (
        f"In color: run {run}. Gray: the other {RUNS - 1} runs. Dashed: the setpoint, "
        "or the limits the plan checks."
    )


def chart_svg(run: int, plan: Plan, case: Case) -> str:
    """One case's chart as an image of its own, half a page wide.

    Raises:
        ValueError: ``run`` is not 1 to :data:`RUNS`.
    """
    drawn = chart(run, plan, case)
    title = f"{case.name}: {drawn.subtitle}"
    body = draw(drawn, title, 0, 0, HALF, run)
    return image(body, HEIGHT, title, HALF)


def wide_chart(run: int, plan: Plan, case: Case, y: float) -> list[str]:
    """One case's chart across the whole width of a plan's image, at ``y``."""
    drawn = chart(run, plan, case)
    title = f"Readings: {drawn.subtitle}"
    return [
        text(30, y, legend(run), size=12, color=MUTED),
        *draw(drawn, title, 30, y + 12, WIDTH - 60, run),
    ]
