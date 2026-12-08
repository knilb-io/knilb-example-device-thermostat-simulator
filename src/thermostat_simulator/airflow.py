"""The airflow: a fixed, repeatable reading for every run, vent and fan setting.

A reading depends on three things, and nothing else:

- **The run**, 1 to :data:`~thermostat_simulator.readings.RUNS`. Over the runs the
  filter clogs, so the airflow falls about 9%, with a small wobble.
- **The vent.** Each of the three vents gets its own share of the air.
- **The fan**: its mode, its speed and how far its damper is open.

The fan and the temperature have nothing to do with each other: no fan setting changes
a temperature reading, and no setpoint changes the airflow.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from thermostat_simulator.readings import RUNS

VENTS = {1: 120, 2: 90, 3: 60}
"""Each vent's airflow in cubic feet per minute, with the fan as a reset leaves it."""

MODES = {"supply": 1.0, "recirculate": 0.8, "exhaust": 0.5}
"""The fan's modes, and the share of the air each one sends to the vents."""

DEFAULT_RPM = 900
"""The fan's speed after a reset. The airflow follows the speed: half of it, half."""

CLOG = 0.10
"""Where the filter's loss of airflow would level off, as a share of the whole."""

CLOG_RUNS = 12.0
"""How many runs the filter takes to lose about two thirds of :data:`CLOG`."""

WOBBLE = 0.006
"""The run-to-run wobble on top of the filter's loss, as a share of the whole."""


@dataclass(frozen=True)
class FanSettings:
    """The fan as it is set. The defaults are what a reset leaves."""

    mode: str = "supply"
    rpm: int = DEFAULT_RPM
    damper: int = 90


DEFAULT_FAN = FanSettings()


def filter_share(run: int) -> float:
    """The share of the air that the filter lets through in ``run``."""
    clogged = CLOG * (1 - math.exp(-run / CLOG_RUNS))
    return 1 - clogged + WOBBLE * math.sin(1.7 * run)


def damper_share(damper: float) -> float:
    """The share of the air that the damper lets through, open ``damper`` degrees."""
    return math.sin(math.radians(damper))


def airflow(run: int, vent: int, fan: FanSettings = DEFAULT_FAN) -> int:
    """The airflow at ``vent`` in ``run``, in whole cubic feet per minute.

    Raises:
        ValueError: ``run`` is not 1 to :data:`RUNS`, or there is no such vent.
    """
    if not 1 <= run <= RUNS:
        raise ValueError(f"run {run} is not 1 to {RUNS}")
    if vent not in VENTS:
        raise ValueError(f"vent {vent} is not 1 to {max(VENTS)}")
    speed = fan.rpm / DEFAULT_RPM
    through = damper_share(fan.damper) * filter_share(run)
    return round(VENTS[vent] * MODES[fan.mode] * speed * through)
