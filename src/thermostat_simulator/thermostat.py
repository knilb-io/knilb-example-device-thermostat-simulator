"""The simulated thermostat: the run, the case, the setpoint and the script."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from thermostat_simulator.script import DEFAULT_SETPOINT, RUNS, reading

FIRMWARE_VERSION = "2.4.1"


@dataclass(frozen=True)
class State:
    """A snapshot of the simulator's state, for the control endpoints."""

    run: int
    setpoint: float
    read: int


class Thermostat:
    """One simulated thermostat. Thread-safe: the server may call it concurrently."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._run = 1
        self._setpoint = DEFAULT_SETPOINT
        self._read = 0

    def set_run(self, run: int) -> State:
        """Go to ``run``, with the setpoint back to its default and reads at zero.

        Raises:
            ValueError: ``run`` is outside the script.
        """
        if not 1 <= run <= RUNS:
            raise ValueError(f"run {run} is outside the script (1 to {RUNS})")
        with self._lock:
            self._run = run
            self._setpoint = DEFAULT_SETPOINT
            self._read = 0
        return self.state()

    def reset(self) -> float:
        """For ``POST /reset``: the setpoint back to its default, reads to zero."""
        with self._lock:
            self._setpoint = DEFAULT_SETPOINT
            self._read = 0
            return self._setpoint

    def temperature(self) -> float:
        """The next reading at the current setpoint."""
        with self._lock:
            self._read += 1
            return reading(self._run, self._setpoint, self._read)

    def set_setpoint(self, celsius: float) -> float:
        """Change the setpoint. A new value starts the read count again."""
        with self._lock:
            if celsius != self._setpoint:
                self._setpoint = celsius
                self._read = 0
            return self._setpoint

    def state(self) -> State:
        """The run, the setpoint and the read count."""
        with self._lock:
            return State(
                run=self._run,
                setpoint=self._setpoint,
                read=self._read,
            )
