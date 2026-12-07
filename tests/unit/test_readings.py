from __future__ import annotations

import pytest

from thermostat_simulator.readings import (
    DEFAULT_SETPOINT,
    RUNS,
    reading,
    setpoint_error,
)

SWEEP = (17.0, 18.0, 19.0, 20.0, 21.0, 22.0, 23.0, 24.0, 25.0)


def test_there_are_twenty_five_runs() -> None:
    assert RUNS == 25


def test_readings_drift_warmer_over_the_runs() -> None:
    values = [reading(run, DEFAULT_SETPOINT) for run in range(1, RUNS + 1)]
    assert values[0] == 21.2
    assert sum(values[-10:]) / 10 > sum(values[:10]) / 10 + 0.5
    assert all(20.0 <= v <= 24.0 for v in values)


@pytest.mark.parametrize("run", range(1, RUNS + 1))
def test_the_ends_of_a_sweep_read_furthest_from_their_setpoints(run: int) -> None:
    base = reading(run, DEFAULT_SETPOINT) - DEFAULT_SETPOINT
    error = {s: abs(reading(run, s) - s - base) for s in SWEEP}
    assert error[17.0] > error[19.0] > error[21.0]
    assert error[25.0] > error[23.0] > error[21.0]
    assert max(error.values()) in (error[17.0], error[25.0])


@pytest.mark.parametrize("run", range(1, RUNS + 1))
def test_reads_at_one_setpoint_creep_up_and_level_off(run: int) -> None:
    values = [reading(run, 23.0, count) for count in range(1, 7)]
    assert values == sorted(values)
    assert values[-1] - values[0] >= 0.3
    assert values[-1] - values[0] <= 0.6


def test_the_setpoint_error_points_towards_the_room() -> None:
    assert setpoint_error(DEFAULT_SETPOINT) == 0
    assert setpoint_error(17.0) > 0 > setpoint_error(25.0)
    assert setpoint_error(17.0) == pytest.approx(-setpoint_error(25.0))


def test_readings_repeat() -> None:
    assert reading(3, 17.0, 2) == reading(3, 17.0, 2)
    assert reading(3, 21.0) == reading(3, 21.0, 1)


@pytest.mark.parametrize("run", [0, -1, RUNS + 1])
def test_a_run_outside_one_to_twenty_five_is_refused(run: int) -> None:
    with pytest.raises(ValueError, match="is not 1 to 25"):
        reading(run, DEFAULT_SETPOINT)


def test_a_count_below_one_is_refused() -> None:
    with pytest.raises(ValueError, match="below 1"):
        reading(1, DEFAULT_SETPOINT, 0)
