"""One run of the packaged Arazzo files, played step by step.

:func:`walk` plays a run against a fresh
:class:`~thermostat_simulator.thermostat.Thermostat`, so the page and the images show
exactly what the files ask and what the simulator answers. :func:`groups` folds a
case's repeated clauses together, for drawing.
"""

from __future__ import annotations

import functools
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from thermostat_simulator.airflow import FanSettings
from thermostat_simulator.page.arazzo import (
    Case,
    Clause,
    Plan,
    Step,
    comparisons,
    holds,
    plans,
)
from thermostat_simulator.thermostat import FIRMWARE_VERSION, State, Thermostat

RUN_SCRIPT = "Run script"
RUNNER = "Test runner"


@dataclass(frozen=True)
class Call:
    """One call in a run, who made it, and the simulator's state after it.

    ``read`` is the temperature or the airflow the call read, or None for a call that
    reads neither. ``clause`` is the clause's place in its case, from 0.
    """

    number: int
    caller: str
    request: str
    response: str
    state: State
    plan: str = ""
    case: str = ""
    clause: int = 0
    kind: str = ""
    label: str = ""
    step: Step | None = None
    passed: bool | None = None
    read: float | None = None


def _answer(thermostat: Thermostat, step: Step) -> tuple[int, dict[str, Any]]:
    payload = step.payload or {}
    if step.operation_id == "getStatus":
        return 200, {"online": True, "firmware_version": FIRMWARE_VERSION}
    if step.operation_id == "resetThermostat":
        return 200, {"celsius": thermostat.reset()}
    if step.operation_id == "getTemperature":
        return 200, {"celsius": thermostat.temperature()}
    if step.operation_id == "setSetpoint":
        return 200, {"celsius": thermostat.set_setpoint(float(payload["celsius"]))}
    if step.operation_id == "getAirflow":
        return 200, {"cfm": thermostat.airflow(step.query["vent"])}
    if step.operation_id == "setFan":
        return 200, asdict(thermostat.set_fan(FanSettings(**payload)))
    raise ValueError(f"the simulator has no operation {step.operation_id}")


READS = {"getTemperature": "celsius", "getAirflow": "cfm"}
"""The operations that read something, and the name of what they answer."""


def walk(run: int) -> list[Call]:
    """Every call in ``run``: the run script's, then each Arazzo file's, in order.

    Raises:
        ValueError: ``run`` is not 1 to :data:`~thermostat_simulator.readings.RUNS`.
    """
    return list(_walk(run))


@functools.cache
def _walk(run: int) -> tuple[Call, ...]:
    """Every call in ``run``, worked out once: the answers never change."""
    thermostat = Thermostat()
    state = thermostat.set_run(run)
    calls = [
        Call(
            1,
            RUN_SCRIPT,
            f'PUT /simulator {{"run": {run}}}',
            json.dumps(asdict(state)),
            state,
        )
    ]
    for plan in plans():
        for case in plan.cases:
            for place, clause in enumerate(case.clauses):
                for step in clause.steps:
                    status, body = _answer(thermostat, step)
                    calls.append(
                        Call(
                            len(calls) + 1,
                            RUNNER,
                            step.request,
                            json.dumps(body),
                            thermostat.state(),
                            plan.file,
                            case.name,
                            place,
                            clause.kind,
                            _label(case, place),
                            step,
                            all(holds(c, status, body) for c in step.conditions),
                            body.get(READS.get(step.operation_id, "")),
                        )
                    )
    return tuple(calls)


def _label(case: Case, place: int) -> str:
    """A clause's name: its summary, or its number where it has none."""
    clause = case.clauses[place]
    if clause.summary:
        return f"{clause.kind}: {clause.summary}"
    number = sum(1 for c in case.clauses[: place + 1] if c.kind == clause.kind)
    return f"{clause.kind} {number}"


def case_calls(run: int, plan: Plan, case: Case) -> list[Call]:
    """The calls one case makes in ``run``."""
    return [c for c in walk(run) if c.plan == plan.file and c.case == case.name]


def readings(run: int, file: str) -> list[float]:
    """What the Arazzo ``file`` reads in ``run``, in order: °C, or cfm for airflow."""
    return [c.read for c in walk(run) if c.plan == file and c.read is not None]


def _state_text(call: Call, airflow: bool) -> str:
    """The part of the state that the plan's readings depend on."""
    state = call.state
    if airflow:
        fan = state.fan
        return f"[fan {fan.mode}, {fan.rpm} rpm, damper {fan.damper}]"
    return f"[setpoint {state.setpoint:g}, count {state.count}]"


def sequence_text(run: int) -> str:
    """Every call in ``run`` as plain text, one per line, under its file."""
    calls = walk(run)
    lines = []
    for file in dict.fromkeys(c.plan for c in calls):
        own = [c for c in calls if c.plan == file]
        airflow = any(c.step and c.step.operation_id == "getAirflow" for c in own)
        width = max(len(c.request) for c in own)
        lines.append(f"# {file or RUN_SCRIPT}")
        lines += [
            f"{c.number:>3}  {c.request:<{width}} -> {c.response}"
            f"   {_state_text(c, airflow)}"
            for c in own
        ]
    return "\n".join(lines) + "\n"


# What a case does, in one row per step. Consecutive sequence clauses that call the
# same operations fold into one group, "Sequence ×9".


@dataclass(frozen=True)
class Row:
    """One step of a case, folded across the clauses of its group."""

    request: str
    check: str
    calls: tuple[Call, ...]


@dataclass(frozen=True)
class Group:
    """Clauses that make the same calls, one after another."""

    label: str
    detail: str
    rows: tuple[Row, ...]


def _fmt(value: Any) -> str:
    """A value the way JSON writes it, without a whole number's ``.0``."""
    if isinstance(value, int | float) and not isinstance(value, bool):
        return f"{value:g}"
    return json.dumps(value)


def _span(values: Sequence[Any]) -> str:
    if all(v == values[0] for v in values):
        return _fmt(values[0])
    if all(isinstance(v, int | float) for v in values):
        return f"{_fmt(min(values))}…{_fmt(max(values))}"
    return f"{_fmt(values[0])}…{_fmt(values[-1])}"


def span_object(bodies: Sequence[dict[str, Any]]) -> str:
    """Several JSON objects with the same keys as one: ``{"celsius": 17…25}``."""
    fields = ", ".join(
        f'"{key}": {_span([body[key] for body in bodies])}' for key in bodies[0]
    )
    return f"{{{fields}}}"


def _request(steps: Sequence[Step]) -> str:
    first = steps[0]
    text = f"{first.method} {first.path}"
    if first.query:
        text += "?" + "&".join(
            f"{name}={_span([s.query[name] for s in steps])}" for name in first.query
        )
    if first.payload is not None:
        text += f" {span_object([s.payload or {} for s in steps])}"
    return text


def _band(
    name: str,
    lows: Sequence[Sequence[float]],
    highs: Sequence[Sequence[float]],
    aim: Sequence[float | None],
    of: str,
) -> str:
    """A lower and an upper limit, in words: around the value aimed for, if they are."""
    low, high = [min(v) for v in lows], [max(v) for v in highs]
    if None not in aim:
        sides = {
            (round(a - lo, 6), round(hi - a, 6))
            for lo, hi, a in zip(low, high, aim, strict=True)
            if a is not None
        }
        guards = {
            round(a - max(v), 6)
            for v, a in zip(lows, aim, strict=True)
            if a is not None and len(v) > 1
        }
        if len(sides) == 1:
            ((under, over),) = sides
            if under == over:
                text = f"{name} within {under:g} of {of}"
                if len(guards) == 1:
                    text += f", and no more than {guards.pop():g} below it"
                return text
    first = f"{_fmt(low[0])} to {_fmt(high[0])}"
    if len(set(low)) > 1 or len(set(high)) > 1:
        return f"{name} within each clause's own limits, {first} in the first"
    return f"{name} {first}"


def check_text(
    steps: Sequence[Step],
    sent: Sequence[dict[str, Any]],
    setpoints: Sequence[float],
) -> str:
    """What the steps check, beyond status 200, in words.

    ``sent`` is what each step's clause has sent by then, and ``setpoints`` the
    setpoint each step ran at.
    """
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
            aim: Sequence[float | None] = sent_values
            of = "the value sent"
            if name == "celsius" and None in sent_values:
                aim, of = setpoints, "the setpoint"
            lows, highs = [o[">="] for o in per_step], [o["<="] for o in per_step]
            words.append(_band(name, lows, highs, aim, of))
        else:
            used = sorted({op for o in per_step for op in o})
            words.append(f"{name} {' and '.join(used)} a value")
    return ", ".join(words) or "status 200"


def _folded(case: Case) -> list[list[Clause]]:
    """The case's clauses, with consecutive same-shape sequence clauses together."""
    found: list[list[Clause]] = []
    for clause in case.clauses:
        shape = [s.operation_id for s in clause.steps]
        if (
            found
            and clause.kind == "Sequence"
            and found[-1][0].kind == "Sequence"
            and [s.operation_id for s in found[-1][0].steps] == shape
        ):
            found[-1].append(clause)
        else:
            found.append([clause])
    return found


def groups(run: int, plan: Plan, case: Case) -> list[Group]:
    """The case's steps in ``run``, with repeated sequence clauses folded together."""
    calls = case_calls(run, plan, case)
    found = []
    first = 0
    for clauses in _folded(case):
        count = len(clauses)
        rows = []
        for i in range(len(clauses[0].steps)):
            steps = [c.steps[i] for c in clauses]
            made = tuple(
                c
                for c in calls
                if first <= c.clause < first + count
                and c.step is clauses[c.clause - first].steps[i]
            )
            sent = [
                {k: v for s in c.steps[: i + 1] for k, v in (s.payload or {}).items()}
                for c in clauses
            ]
            rows.append(
                Row(
                    _request(steps),
                    check_text(steps, sent, [c.state.setpoint for c in made]),
                    made,
                )
            )
        kind = clauses[0].kind
        label = kind if count == 1 else f"{kind} ×{count}"
        detail = clauses[0].summary
        if count > 1:
            detail = f"{count} clauses, one after another"
        found.append(Group(label, detail, tuple(rows)))
        first += count
    return found
