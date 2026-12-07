"""The four Arazzo files, read the way a test runner reads them.

The files ship inside the package, so the page at ``/`` draws what they say rather
than a copy of it, and the service hands them out at ``/arazzo/<file>``. Each file
holds one case: the workflow no other workflow names. Its ``dependsOn`` workflows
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
from dataclasses import dataclass
from importlib.resources import files
from typing import Any

import yaml

FILES = (
    "knilb-plan-temperature-check.arazzo.yaml",
    "knilb-plan-temperature-soak.arazzo.yaml",
    "knilb-plan-setpoint-hold.arazzo.yaml",
    "knilb-plan-setpoint-sweep.arazzo.yaml",
)
"""The files, in the order the page shows them."""

PREFIX, SUFFIX = "knilb-plan-", ".arazzo.yaml"
"""What a file name has around the plan's own name."""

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

    @property
    def request(self) -> str:
        """The request as one line, such as ``POST /setpoint {"celsius": 17}``."""
        body = "" if self.payload is None else f" {json.dumps(self.payload)}"
        return f"{self.method} {self.path}{body}"


@dataclass(frozen=True)
class Clause:
    """One clause of the case: ``Setup``, ``Steps`` (the case's own) or ``Sequence``."""

    kind: str
    summary: str
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class Plan:
    """One Arazzo file: its title, its one case and the case's clauses in order."""

    file: str
    title: str
    case: str
    clauses: tuple[Clause, ...]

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
    )


def _clause(kind: str, workflow: dict[str, Any]) -> Clause:
    steps = tuple(_step(s) for s in workflow["steps"] if "operationId" in s)
    return Clause(kind, workflow["summary"], steps)


def parse(name: str, document: dict[str, Any]) -> Plan:
    """Read one Arazzo document into its plan.

    Raises:
        ValueError: the document does not hold exactly one case.
    """
    workflows = document["workflows"]
    by_id = {w["workflowId"]: w for w in workflows}
    named: set[str] = set()
    for workflow in workflows:
        named.update(workflow.get("dependsOn", []))
        named.update(s["workflowId"] for s in workflow["steps"] if "workflowId" in s)
    cases = [w for w in workflows if w["workflowId"] not in named]
    if len(cases) != 1:
        raise ValueError(f"{name} holds {len(cases)} cases, not one")
    (case,) = cases
    clauses = [_clause("Setup", by_id[n]) for n in case.get("dependsOn", [])]
    own = _clause("Steps", case)
    if own.steps:
        clauses.append(own)
    clauses += [
        _clause("Sequence", by_id[s["workflowId"]])
        for s in case["steps"]
        if "workflowId" in s
    ]
    return Plan(name, document["info"]["title"], case["summary"], tuple(clauses))


@functools.cache
def plans() -> tuple[Plan, ...]:
    """The four packaged files, read once."""
    return tuple(parse(name, yaml.safe_load(text(name))) for name in FILES)
