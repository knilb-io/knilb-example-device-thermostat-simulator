"""The Arazzo files, read the way a test runner reads them.

The files ship inside the package, so the page at ``/`` draws what they say rather
than a copy of it, and the service hands them out at ``/arazzo/<file>``. A file's
cases are the workflows no other workflow names. A case's ``dependsOn`` workflows
run first as setup clauses, then its own operation steps, then each workflow it
names in a step, as a sequence clause. The conditions are the small part of the
Arazzo runtime expression syntax the files use: ``$statusCode`` or a
``$response.body#/`` pointer, compared with a literal, joined with ``&&``.
"""

from __future__ import annotations

import functools
import json
import operator
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib.resources import files
from typing import Any
from urllib.parse import urlencode

import yaml

PREFIX, SUFFIX = "knilb-plan-", ".arazzo.yaml"
"""What a file name has around the plan's own name."""

GROUPS = {
    "Temperature": ("temperature-check", "temperature-soak"),
    "Setpoint": (
        "setpoint-hold",
        "setpoint-sweep",
        "fine-sweep",
        "sweep-with-room-checks",
        "setpoint-step",
        "guard-band",
    ),
    "Airflow": ("airflow-check", "fan-grid"),
}
"""The plans by what they change or read, in the order the page shows them."""

FILES = tuple(f"{PREFIX}{name}{SUFFIX}" for names in GROUPS.values() for name in names)
"""The files, in the same order."""

COMPARISONS: dict[str, Callable[[Any, Any], bool]] = {
    "==": operator.eq,
    "!=": operator.ne,
    ">=": operator.ge,
    "<=": operator.le,
    ">": operator.gt,
    "<": operator.lt,
}
_COMPARISON = re.compile(
    r"^(\$statusCode|\$response\.body#(?:/[A-Za-z0-9_]+)+) (==|!=|>=|<=|>|<) (.+)$"
)


def text(name: str) -> str:
    """Return one Arazzo file exactly as packaged.

    Raises:
        KeyError: ``name`` is not one of :data:`FILES`.
    """
    if name not in FILES:
        raise KeyError(name)
    return (
        files("thermostat_simulator")
        .joinpath("arazzo", name)
        .read_text(encoding="utf-8")
    )


@dataclass(frozen=True)
class Comparison:
    """One comparison in a condition: ``address op value``."""

    address: str
    op: str
    value: Any

    @property
    def field(self) -> str | None:
        """The response body field compared, or None for ``$statusCode``."""
        if self.address == "$statusCode":
            return None
        return self.address.rsplit("/", 1)[1]


def _literal(raw: str) -> Any:
    if raw in ("true", "false", "null"):
        return {"true": True, "false": False, "null": None}[raw]
    if len(raw) >= 2 and raw[0] == raw[-1] == "'":
        return raw[1:-1].replace("''", "'")
    return float(raw)


def comparisons(condition: str) -> list[Comparison]:
    """Split a condition into its comparisons.

    Raises:
        ValueError: part of the condition is not a comparison this module reads.
    """
    found = []
    for part in condition.split(" && "):
        match = _COMPARISON.match(part.strip())
        if match is None:
            raise ValueError(f"not a condition this simulator reads: {part!r}")
        address, op, raw = match.groups()
        found.append(Comparison(address, op, _literal(raw)))
    return found


def holds(condition: str, status: int, body: Any) -> bool:
    """Whether ``condition`` holds for a response with ``status`` and ``body``."""
    for comparison in comparisons(condition):
        if comparison.field is None:
            actual: Any = status
        else:
            actual = body
            for key in comparison.address.split("#", 1)[1].strip("/").split("/"):
                actual = actual.get(key) if isinstance(actual, dict) else None
        if actual is None and comparison.op not in ("==", "!="):
            return False
        if not COMPARISONS[comparison.op](actual, comparison.value):
            return False
    return True


@functools.cache
def contract() -> dict[str, Any]:
    """The Thermostat Simulator API document, parsed once."""
    document: dict[str, Any] = yaml.safe_load(
        files("thermostat_simulator")
        .joinpath("openapi", "thermostat-simulator.openapi.yaml")
        .read_text(encoding="utf-8")
    )
    return document


@functools.cache
def _operations() -> dict[str, tuple[str, str]]:
    return {
        operation["operationId"]: (method.upper(), path)
        for path, item in contract()["paths"].items()
        for method, operation in item.items()
    }


@dataclass(frozen=True)
class Step:
    """One step: the operation it calls, what it sends and what it checks."""

    step_id: str
    operation_id: str
    method: str
    path: str
    payload: dict[str, Any] | None
    conditions: tuple[str, ...]
    query: dict[str, Any] = field(default_factory=dict)

    @property
    def request(self) -> str:
        """The request as one line, such as ``POST /setpoint {"celsius": 17}``."""
        query = f"?{urlencode(self.query)}" if self.query else ""
        body = "" if self.payload is None else f" {json.dumps(self.payload)}"
        return f"{self.method} {self.path}{query}{body}"


@dataclass(frozen=True)
class Clause:
    """One clause of a case: ``Setup``, ``Steps`` (the case's own) or ``Sequence``.

    ``summary`` is empty for a workflow that has none.
    """

    kind: str
    summary: str
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class Case:
    """One case: its name and its clauses in order."""

    name: str
    clauses: tuple[Clause, ...]


@dataclass(frozen=True)
class Plan:
    """One Arazzo file: its title and its cases in order."""

    file: str
    title: str
    cases: tuple[Case, ...]

    @property
    def label(self) -> str:
        """The title without its "Thermostat": ``Setpoint sweep``."""
        short = self.title.removeprefix("Thermostat ")
        return short[0].upper() + short[1:]

    @property
    def name(self) -> str:
        """The file name without ``.arazzo.yaml``."""
        return self.file.removeprefix(PREFIX).removesuffix(SUFFIX)


def _step(raw: dict[str, Any]) -> Step:
    method, path = _operations()[raw["operationId"]]
    payload = raw.get("requestBody", {}).get("payload")
    return Step(
        raw["stepId"],
        raw["operationId"],
        method,
        path,
        payload,
        tuple(c["condition"] for c in raw.get("successCriteria", [])),
        {p["name"]: p["value"] for p in raw.get("parameters", [])},
    )


def _clause(kind: str, workflow: dict[str, Any]) -> Clause:
    steps = tuple(_step(s) for s in workflow["steps"] if "operationId" in s)
    return Clause(kind, workflow.get("summary", ""), steps)


def parse(name: str, document: dict[str, Any]) -> Plan:
    """Read one Arazzo document into its plan."""
    workflows = document["workflows"]
    by_id = {w["workflowId"]: w for w in workflows}
    named: set[str] = set()
    for workflow in workflows:
        named.update(workflow.get("dependsOn", []))
        named.update(s["workflowId"] for s in workflow["steps"] if "workflowId" in s)
    cases = [_case(w, by_id) for w in workflows if w["workflowId"] not in named]
    return Plan(name, document["info"]["title"], tuple(cases))


def _case(case: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> Case:
    clauses = [_clause("Setup", by_id[n]) for n in case.get("dependsOn", [])]
    own = _clause("Steps", case)
    if own.steps:
        clauses.append(own)
    clauses += [
        _clause("Sequence", by_id[s["workflowId"]])
        for s in case["steps"]
        if "workflowId" in s
    ]
    return Case(case["summary"], tuple(clauses))


@functools.cache
def plans() -> tuple[Plan, ...]:
    """The packaged files, read once."""
    return tuple(parse(name, yaml.safe_load(text(name))) for name in FILES)


def plan_named(name: str) -> Plan:
    """The plan whose file is ``knilb-plan-<name>.arazzo.yaml``.

    Raises:
        KeyError: no plan has that name.
    """
    for plan in plans():
        if plan.name == name:
            return plan
    raise KeyError(name)
