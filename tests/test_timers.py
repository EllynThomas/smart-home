import pytest

from kitchen.timers import TimerManager, parse_duration


class FakeClock:
    """A clock we move forward by hand, so tests never wait."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.mark.parametrize(
    "amount, unit, expected",
    [("10", "min", 600), ("90", "sec", 90), ("1.5", "min", 90), ("2", "HR", 7200)],
)
def test_parse_duration_units(amount, unit, expected):
    assert parse_duration(amount, unit) == expected


@pytest.mark.parametrize("amount, unit", [("0", "min"), ("-1", "min"), ("5", "weeks")])
def test_parse_duration_rejects(amount, unit):
    with pytest.raises(ValueError):
        parse_duration(amount, unit)


def test_default_names_and_list_order():
    timers = TimerManager(clock=FakeClock())
    timers.start(600)
    timers.start(60)
    assert timers.list_timers() == [("timer 2", 60), ("timer 1", 600)]


def test_default_name_reuses_lowest_free_number():
    timers = TimerManager(clock=FakeClock())
    timers.start(600)
    timers.start(600)
    timers.cancel("timer 1")
    assert timers.start(60).name == "timer 1"
    assert timers.start(60).name == "timer 3"


def test_pop_expired_once():
    clock = FakeClock()
    timers = TimerManager(clock=clock)
    timers.start(60, "pasta")
    clock.now = 61
    assert timers.pop_expired() == ["pasta"]
    assert timers.pop_expired() == []


def test_cancel():
    timers = TimerManager(clock=FakeClock())
    timers.start(60, "pasta")
    assert timers.cancel("pasta") is True
    assert timers.cancel("pasta") is False
