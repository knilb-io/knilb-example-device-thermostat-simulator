"""The simulated thermostat: the run, the setpoint and the count."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from thermostat_simulator.readings import DEFAULT_SETPOINT, RUNS, reading

FIRMWARE_VERSION = "2.4.1"


@dataclass(frozen=True)
class State:
    """A snapshot of the simulator's state, for the control endpoints."""

    run: int
    setpoint: float
    count: int


class Thermostat:
    """One simulated thermostat. Thread-safe: the server may call it concurrently."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._run = 1
        self._setpoint = DEFAULT_SETPOINT
        self._count = 0

    def set_run(self, run: int) -> State:
        """Go to ``run``, with the setpoint back to its default and the count at 0.

        Raises:
            ValueError: ``run`` is not 1 to :data:`RUNS`.
        """
        if not 1 <= run <= RUNS:
            raise ValueError(f"run {run} is not 1 to {RUNS}")
        with self._lock:
            self._run = run
            self._setpoint = DEFAULT_SETPOINT
            self._count = 0
        return self.state()

    def reset(self) -> float:
        """For ``POST /reset``: the setpoint back to its default, the count to 0."""
        with self._lock:
            self._setpoint = DEFAULT_SETPOINT
            self._count = 0
            return self._setpoint

    def temperature(self) -> float:
        """The next reading at the current setpoint."""
        with self._lock:
            self._count += 1
            return reading(self._run, self._setpoint, self._count)

    def set_setpoint(self, celsius: float) -> float:
        """Change the setpoint. A new value puts the count back to 0."""
        with self._lock:
            if celsius != self._setpoint:
                self._setpoint = celsius
                self._count = 0
            return self._setpoint

    def state(self) -> State:
        """The run, the setpoint and the count."""
        with self._lock:
            return State(
                run=self._run,
                setpoint=self._setpoint,
                count=self._count,
            )
