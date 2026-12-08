"""The two images: how a run works, and one plan's calls with its charts."""

from __future__ import annotations

import json
import textwrap
from collections.abc import Sequence

from thermostat_simulator.page import charts
from thermostat_simulator.page.arazzo import Case, Plan, plans
from thermostat_simulator.page.drawing import (
    AMBER,
    AMBER_FILL,
    GRAY_FILL,
    INK,
    LINE,
    MUTED,
    PURPLE,
    PURPLE_FILL,
    RED,
    TEAL,
    TEAL_FILL,
    WIDTH,
    arrow,
    box,
    down,
    image,
    text,
)
from thermostat_simulator.page.walk import (
    RUN_SCRIPT,
    RUNNER,
    Call,
    Group,
    groups,
    span_object,
    walk,
)
from thermostat_simulator.readings import RUNS

SCRIPT_X, RUNNER_X, SIM_X = 110, 450, 790
SEQUENCE_HEIGHT = 520


def _sequence(run: int) -> list[str]:
    names = f"knilb-plan-<name>.arazzo.yaml, one of the {len(plans())} in arazzo/"
    parts = [
        text(30, 34, f"How a run works: run {run} of {RUNS}", size=18, weight=600),
        text(
            30,
            56,
            "A deployment runs one plan. Before each of its runs, the run script "
            "sets the run number here, so run n always reads the same values.",
            color=MUTED,
        ),
        box(RUNNER_X - 275, 72, 550, 52, AMBER_FILL, AMBER, dash=True),
        text(
            RUNNER_X,
            93,
            "Arazzo file: the deployment's plan",
            anchor="middle",
            weight=600,
        ),
        text(RUNNER_X, 113, names, size=11, anchor="middle", mono=True, color=AMBER),
        down(RUNNER_X, 124, 156, AMBER),
        text(RUNNER_X + 8, 145, "lists the plan's calls", size=11, color=AMBER),
    ]
    heads = (
        (SCRIPT_X, RUN_SCRIPT, "yours: sets, then starts", GRAY_FILL, LINE),
        (RUNNER_X, RUNNER, "runs the deployment", PURPLE_FILL, PURPLE),
        (SIM_X, "Thermostat simulator", "answers each call", TEAL_FILL, TEAL),
    )
    for x, title, sub, fill, stroke in heads:
        parts.append(box(x - 85, 158, 170, 46, fill, stroke))
        parts.append(text(x, 178, title, anchor="middle", weight=600))
        parts.append(text(x, 195, sub, size=12, anchor="middle", color=MUTED))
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
        parts.append(text(left + 12, y - 22, title, size=12, weight=600))
        parts.append(
            text(
                left + 12,
                y - 8,
                detail,
                size=11,
                color=INK if mono else MUTED,
                mono=mono,
            )
        )
        parts.append(
            arrow(
                start,
                y,
                end,
                color=TEAL if SIM_X in (start, end) else INK,
                dash=start == SIM_X,
            )
        )
    parts.append(
        text(
            SCRIPT_X - 85,
            500,
            f"Then the next run, up to run {RUNS}: one plan, {RUNS} runs, "
            f"{RUNS} results.",
            size=12,
            weight=600,
        )
    )
    return parts


def svg(run: int) -> str:
    """How a run works, for ``run``, as one SVG image: the README's first image.

    Raises:
        ValueError: ``run`` is not 1 to :data:`RUNS`.
    """
    walk(run)  # validates the run
    height = SEQUENCE_HEIGHT + 10
    body = _sequence(run)
    return image(
        body, height, f"How a run of the thermostat simulator works, run {run}"
    )


# One plan: each case's calls in one run, folded the way groups() folds them, then the
# case's chart.

PLAN_RUNNER_X, PLAN_SIM_X = 230, 720
STEP_H = 80
HEAD_H = 66
"""How far apart the steps are, and how much room the two heads above them take."""

DETAIL_CHARACTERS = 30
"""How much of a clause's name fits on a line, left of the test runner."""


def _result(calls: Sequence[Call]) -> tuple[str, str]:
    passed = sum(1 for c in calls if c.passed)
    if passed == len(calls):
        return ("pass" if len(calls) == 1 else f"all {len(calls)} pass"), TEAL
    return f"{len(calls) - passed} of {len(calls)} fail", RED


def _heads(y: float) -> list[str]:
    parts = []
    for x, title, sub, fill, stroke in (
        (PLAN_RUNNER_X, RUNNER, "runs the plan", PURPLE_FILL, PURPLE),
        (PLAN_SIM_X, "Thermostat simulator", "answers each call", TEAL_FILL, TEAL),
    ):
        parts.append(box(x - 85, y, 170, 46, fill, stroke))
        parts.append(text(x, y + 20, title, anchor="middle", weight=600))
        parts.append(text(x, y + 37, sub, size=12, anchor="middle", color=MUTED))
    return parts


def _group(group: Group, top: float) -> tuple[list[str], float]:
    """One group of clauses in its frame, from ``top``, and where the frame ends."""
    end = top + 34 + STEP_H * len(group.rows)
    parts = [
        box(40, top, WIDTH - 80, end - top, "none", AMBER, dash=True),
        text(52, top + 18, group.label, size=12, weight=600, color=AMBER),
    ]
    for i, line in enumerate(textwrap.wrap(group.detail, DETAIL_CHARACTERS)):
        parts.append(text(52, top + 34 + 14 * i, line, size=11, color=MUTED))
    left = PLAN_RUNNER_X + 12
    for i, row in enumerate(group.rows):
        y = top + 30 + STEP_H * i
        answer = row.calls[0].response
        if any(c.response != answer for c in row.calls):
            answer = span_object([json.loads(c.response) for c in row.calls])
        result, color = _result(row.calls)
        parts += [
            text(left, y + 14, row.request, size=12, mono=True),
            arrow(PLAN_RUNNER_X, y + 22, PLAN_SIM_X, color=TEAL),
            text(left, y + 46, answer, size=12, mono=True),
            arrow(PLAN_SIM_X, y + 54, PLAN_RUNNER_X, color=TEAL, dash=True),
            text(left, y + 70, f"check: {row.check}", size=11, color=MUTED),
            text(
                PLAN_SIM_X - 12,
                y + 70,
                result,
                size=11,
                weight=600,
                color=color,
                anchor="end",
            ),
        ]
    return parts, end


def _case(run: int, plan: Plan, case: Case, top: float) -> tuple[list[str], float]:
    """One case's calls and its chart, from ``top``, and where they end."""
    parts = []
    y = top + HEAD_H
    for group in groups(run, plan, case):
        drawn, end = _group(group, y)
        parts += drawn
        y = end + 12
    lifelines = [
        f'<line x1="{x}" y1="{top + 46:g}" x2="{x}" y2="{y - 8:g}" stroke="{LINE}" '
        f'stroke-width="1" stroke-dasharray="4 4"/>'
        for x in (PLAN_RUNNER_X, PLAN_SIM_X)
    ]
    parts = lifelines + _heads(top) + parts
    parts += charts.wide_chart(run, plan, case, y + 16)
    return parts, y + 16 + 12 + charts.HEIGHT + 20


def plan_svg(run: int, plan: Plan) -> str:
    """One plan's calls in ``run``, folded, with each case's chart, as one SVG image.

    Raises:
        ValueError: ``run`` is not 1 to :data:`RUNS`.
    """
    parts = [
        text(30, 34, f"{plan.label}: run {run} of {RUNS}", size=18, weight=600),
        text(
            30,
            56,
            f"The calls {plan.file} lists, in order, each answer checked "
            "against its step.",
            color=MUTED,
        ),
    ]
    y = 74.0
    for number, case in enumerate(plan.cases, 1):
        if len(plan.cases) > 1:
            name = f"Case {number} of {len(plan.cases)}: {case.name}"
            parts.append(text(30, y + 18, name, size=15, weight=600))
            y += 34
        drawn, y = _case(run, plan, case, y)
        parts += drawn
    return image(parts, y, f"{plan.label}, run {run}: its calls and readings")
