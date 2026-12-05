"""The reading script: a fixed, repeatable temperature for every run, setpoint and read.

A reading depends on three things, and nothing else:

- **The run**, 1 to :data:`RUNS`, which the run script sets with
  ``PUT /simulator/run`` before each run of the deployment. Over the runs the
  room drifts slowly warmer, with a small wobble, levelling off about 1.2 °C up.
- **The setpoint.** The further it is from the room's 21 °C, the further the
  reading falls short of it, so in a sweep the ends read furthest from their
  setpoints.
- **The read**: how many temperature reads the thermostat has answered at this
  setpoint since the case began. The reading creeps up over the reads, levelling
  off about 0.6 °C up, so a hold or a soak moves from clause to clause. Changing the
  setpoint to a new value starts the count again, so every clause of a sweep is a
  first read.

The same run, setpoint and read always give the same reading. There is no run
outside 1 to :data:`RUNS`, so the simulator never invents a value.
"""

from __future__ import annotations

import math

DEFAULT_SETPOINT = 21.0
"""Setpoint in °C at the start of every case; also the room's own temperature."""

RUNS = 40
"""The number of runs in the script."""

DRIFT = 1.2
"""How far the room drifts over the runs, in °C."""

DRIFT_RUNS = 12.0
"""How many runs the drift takes to cover about two thirds of :data:`DRIFT`."""

WOBBLE = 0.12
"""The run-to-run wobble on top of the drift, in °C."""

SETPOINT_ERROR = 0.06
"""How fast the setpoint error grows: ``SETPOINT_ERROR * distance²`` °C."""

SOAK = 0.6
"""How far the reading creeps over a long hold or soak, in °C."""

SOAK_RATE = 0.7
"""What is left of the creep after each further read."""


def drift(run: int) -> float:
    """How far the room has drifted by ``run``, in °C."""
    return DRIFT * (1 - math.exp(-run / DRIFT_RUNS)) + WOBBLE * math.sin(1.7 * run)


def setpoint_error(setpoint: float) -> float:
    """How far a reading falls short of ``setpoint``, signed towards the room."""
    distance = setpoint - DEFAULT_SETPOINT
    return -SETPOINT_ERROR * distance * abs(distance)


def soak(read: int) -> float:
    """How far the reading has crept by the ``read``-th read at one setpoint."""
    return SOAK * (1 - SOAK_RATE ** (read - 1))


def reading(run: int, setpoint: float, read: int = 1) -> float:
    """The temperature in °C for ``run`` at ``setpoint``, on the ``read``-th read.

    Raises:
        ValueError: ``run`` is outside the script, or ``read`` is below 1.
    """
    if not 1 <= run <= RUNS:
        raise ValueError(f"run {run} is outside the script (1 to {RUNS})")
    if read < 1:
        raise ValueError(f"read {read} is below 1")
    value = setpoint + setpoint_error(setpoint) + drift(run) + soak(read)
    return round(value, 1)
