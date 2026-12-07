"""The readings: a fixed, repeatable temperature for every run, setpoint and count.

A reading depends on three things, and nothing else:

- **The run**, 1 to :data:`RUNS`, which the run script sets with
  ``PUT /simulator`` before each run of the deployment. Over the runs the
  room drifts about 1 °C warmer, more slowly towards the end, with a small wobble.
- **The setpoint.** The further it is from the room's 21 °C, the further the
  reading falls short of it, so in a sweep the ends read furthest from their
  setpoints.
- **The count**: how many times the temperature has been read at this setpoint since
  the last reset, this time included. The reading creeps up with the count, levelling
  off about 0.6 °C up, so a hold or a soak moves from clause to clause. Changing the
  setpoint to a new value puts the count back to 0, so every clause of a sweep reads
  at count 1.

The same run, setpoint and count always give the same reading. There is no run
outside 1 to :data:`RUNS`, so the simulator never invents a value.
"""

from __future__ import annotations

import math

DEFAULT_SETPOINT = 21.0
"""Setpoint in °C after a reset; also the room's own temperature."""

RUNS = 25
"""The number of runs the simulator has readings for."""

DRIFT = 1.2
"""Where the room's drift would level off, in °C. Run 25 is most of the way there."""

DRIFT_RUNS = 12.0
"""How many runs the drift takes to cover about two thirds of :data:`DRIFT`."""

WOBBLE = 0.12
"""The run-to-run wobble on top of the drift, in °C."""

SETPOINT_ERROR = 0.06
"""How fast the setpoint error grows: ``SETPOINT_ERROR * distance²`` °C."""

CREEP = 0.6
"""How far the reading creeps over a long hold or soak, in °C."""

CREEP_RATE = 0.7
"""What is left of the creep each time the count goes up."""


def drift(run: int) -> float:
    """How far the room has drifted by ``run``, in °C."""
    return DRIFT * (1 - math.exp(-run / DRIFT_RUNS)) + WOBBLE * math.sin(1.7 * run)


def setpoint_error(setpoint: float) -> float:
    """How far a reading falls short of ``setpoint``, signed towards the room."""
    distance = setpoint - DEFAULT_SETPOINT
    return -SETPOINT_ERROR * distance * abs(distance)


def creep(count: int) -> float:
    """How far the reading has crept up at ``count``, in °C."""
    return CREEP * (1 - CREEP_RATE ** (count - 1))


def reading(run: int, setpoint: float, count: int = 1) -> float:
    """The temperature in °C for ``run`` at ``setpoint`` and ``count``.

    Raises:
        ValueError: ``run`` is not 1 to :data:`RUNS`, or ``count`` is below 1.
    """
    if not 1 <= run <= RUNS:
        raise ValueError(f"run {run} is not 1 to {RUNS}")
    if count < 1:
        raise ValueError(f"count {count} is below 1")
    value = setpoint + setpoint_error(setpoint) + drift(run) + creep(count)
    return round(value, 1)
