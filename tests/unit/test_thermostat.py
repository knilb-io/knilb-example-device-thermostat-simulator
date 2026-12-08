from __future__ import annotations

import pytest

from thermostat_simulator.airflow import DEFAULT_FAN, FanSettings, airflow
from thermostat_simulator.readings import DEFAULT_SETPOINT, RUNS, reading
from thermostat_simulator.thermostat import Thermostat


def test_starts_at_run_one(thermostat: Thermostat) -> None:
    state = thermostat.state()
    assert (state.run, state.setpoint, state.count) == (1, DEFAULT_SETPOINT, 0)
    assert thermostat.temperature() == reading(1, DEFAULT_SETPOINT, 1)


def test_reads_are_counted_at_one_setpoint(thermostat: Thermostat) -> None:
    values = [thermostat.temperature() for _ in range(3)]
    assert values == [reading(1, DEFAULT_SETPOINT, count) for count in (1, 2, 3)]
    assert thermostat.state().count == 3


def test_the_same_setpoint_keeps_the_count(thermostat: Thermostat) -> None:
    thermostat.set_setpoint(23.0)
    thermostat.temperature()
    thermostat.set_setpoint(23.0)
    assert thermostat.temperature() == reading(1, 23.0, 2)


def test_a_new_setpoint_starts_the_count_again(thermostat: Thermostat) -> None:
    thermostat.temperature()
    assert thermostat.set_setpoint(17.0) == 17.0
    assert thermostat.state().count == 0
    assert thermostat.temperature() == reading(1, 17.0, 1)


def test_reset_starts_afresh(thermostat: Thermostat) -> None:
    thermostat.set_setpoint(25.0)
    thermostat.temperature()
    assert thermostat.reset() == DEFAULT_SETPOINT
    state = thermostat.state()
    assert (state.setpoint, state.count) == (DEFAULT_SETPOINT, 0)


def test_set_run_goes_to_any_run_and_starts_a_case(thermostat: Thermostat) -> None:
    for run in (RUNS, 1, 17):
        thermostat.set_setpoint(19.0)
        thermostat.temperature()
        state = thermostat.set_run(run)
        assert (state.run, state.setpoint, state.count) == (run, DEFAULT_SETPOINT, 0)
        assert thermostat.temperature() == reading(run, DEFAULT_SETPOINT)


def test_the_fan_changes_the_airflow_and_nothing_else(thermostat: Thermostat) -> None:
    fan = FanSettings("recirculate", 600, 30)
    assert thermostat.set_fan(fan) == fan
    assert thermostat.airflow(1) == airflow(1, 1, fan) != airflow(1, 1)
    assert thermostat.temperature() == reading(1, DEFAULT_SETPOINT, 1)
    assert thermostat.airflow(1) == airflow(1, 1, fan)


def test_the_fan_goes_back_with_a_reset_or_a_new_run(thermostat: Thermostat) -> None:
    thermostat.set_fan(FanSettings("exhaust", 300, 10))
    thermostat.reset()
    assert thermostat.state().fan == DEFAULT_FAN
    thermostat.set_fan(FanSettings("exhaust", 300, 10))
    assert thermostat.set_run(9).fan == DEFAULT_FAN
    assert thermostat.airflow(1) == airflow(9, 1)


@pytest.mark.parametrize("run", [0, RUNS + 1, -3])
def test_a_run_outside_the_series_is_refused(thermostat: Thermostat, run: int) -> None:
    thermostat.set_run(5)
    with pytest.raises(ValueError, match=f"is not 1 to {RUNS}"):
        thermostat.set_run(run)
    assert thermostat.state().run == 5
