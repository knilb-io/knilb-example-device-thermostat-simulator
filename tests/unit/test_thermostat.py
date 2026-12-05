from __future__ import annotations

import pytest

from thermostat_simulator.script import DEFAULT_SETPOINT, RUNS, reading
from thermostat_simulator.thermostat import Thermostat


def test_starts_at_run_one(thermostat: Thermostat) -> None:
    state = thermostat.state()
    assert (state.run, state.setpoint, state.read) == (1, DEFAULT_SETPOINT, 0)
    assert thermostat.temperature() == reading(1, DEFAULT_SETPOINT, 1)


def test_reads_are_counted_at_one_setpoint(thermostat: Thermostat) -> None:
    values = [thermostat.temperature() for _ in range(3)]
    assert values == [reading(1, DEFAULT_SETPOINT, read) for read in (1, 2, 3)]
    assert thermostat.state().read == 3


def test_the_same_setpoint_keeps_the_count(thermostat: Thermostat) -> None:
    thermostat.set_setpoint(23.0)
    thermostat.temperature()
    thermostat.set_setpoint(23.0)
    assert thermostat.temperature() == reading(1, 23.0, 2)


def test_a_new_setpoint_starts_the_count_again(thermostat: Thermostat) -> None:
    thermostat.temperature()
    assert thermostat.set_setpoint(17.0) == 17.0
    assert thermostat.state().read == 0
    assert thermostat.temperature() == reading(1, 17.0, 1)


def test_reset_starts_afresh(thermostat: Thermostat) -> None:
    thermostat.set_setpoint(25.0)
    thermostat.temperature()
    assert thermostat.reset() == DEFAULT_SETPOINT
    state = thermostat.state()
    assert (state.setpoint, state.read) == (DEFAULT_SETPOINT, 0)


def test_set_run_goes_to_any_run_and_starts_a_case(thermostat: Thermostat) -> None:
    for run in (RUNS, 1, 17):
        thermostat.set_setpoint(19.0)
        thermostat.temperature()
        state = thermostat.set_run(run)
        assert (state.run, state.setpoint, state.read) == (run, DEFAULT_SETPOINT, 0)
        assert thermostat.temperature() == reading(run, DEFAULT_SETPOINT)


@pytest.mark.parametrize("run", [0, RUNS + 1, -3])
def test_a_run_outside_the_script_is_refused(thermostat: Thermostat, run: int) -> None:
    thermostat.set_run(5)
    with pytest.raises(ValueError, match=f"outside the script \\(1 to {RUNS}\\)"):
        thermostat.set_run(run)
    assert thermostat.state().run == 5
