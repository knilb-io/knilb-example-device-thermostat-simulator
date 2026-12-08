from __future__ import annotations

import pytest

from thermostat_simulator.airflow import (
    DEFAULT_FAN,
    MODES,
    VENTS,
    FanSettings,
    airflow,
    filter_share,
)
from thermostat_simulator.readings import RUNS


def test_the_first_run_gives_each_vent_its_own_airflow() -> None:
    assert [airflow(1, vent) for vent in VENTS] == [120, 90, 60]


def test_the_airflow_falls_about_nine_percent_over_the_runs() -> None:
    values = [airflow(run, 1) for run in range(1, RUNS + 1)]
    assert (values[0], values[-1]) == (120, 109)
    assert values[0] == max(values) and min(values) >= 108
    assert 1 - filter_share(RUNS) / filter_share(1) == pytest.approx(0.09, abs=0.01)


def test_the_fan_settings_scale_the_airflow() -> None:
    assert [airflow(1, 1, FanSettings(mode=mode)) for mode in MODES] == [120, 96, 60]
    assert [airflow(1, 1, FanSettings(rpm=rpm)) for rpm in (450, 900, 1350)] == [
        60,
        120,
        180,
    ]
    assert [airflow(1, 1, FanSettings(damper=d)) for d in (30, 60, 90)] == [
        60,
        104,
        120,
    ]


def test_a_reading_is_always_the_same() -> None:
    fan = FanSettings("recirculate", 1100, 40)
    assert airflow(7, 2, fan) == airflow(7, 2, fan)
    assert airflow(7, 2) == airflow(7, 2, DEFAULT_FAN)


def test_what_is_refused() -> None:
    with pytest.raises(ValueError, match="run 0 is not 1 to 25"):
        airflow(0, 1)
    with pytest.raises(ValueError, match="vent 4 is not 1 to 3"):
        airflow(1, 4)
