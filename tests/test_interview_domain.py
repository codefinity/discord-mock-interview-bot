"""The interview's rules (feature 11) and the interviewer's crown (feature 10), in the domain."""

from datetime import UTC, datetime, timedelta

import pytest

from bot.core.domain.errors import InvalidAddedTime, InvalidInterviewTime
from bot.core.domain.interview import (
    CROWN,
    WRAP_UP_TIME,
    crowned_name,
    is_crowned,
    start_interview,
    without_crown,
)

NOW = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)
CHANNEL_ID = 600


def minutes(n: float) -> timedelta:
    return timedelta(minutes=n)


# --- The timer ----------------------------------------------------------------


def test_an_interview_starts_now_and_ends_after_its_length():
    timer = start_interview(CHANNEL_ID, NOW, 45)

    assert (timer.channel_id, timer.started_at, timer.ends_at) == (CHANNEL_ID, NOW, NOW + minutes(45))
    assert timer.length == minutes(45)


def test_the_channel_closes_two_minutes_after_the_interview_ends():
    timer = start_interview(CHANNEL_ID, NOW, 45)

    assert WRAP_UP_TIME == minutes(2)
    assert timer.closes_at == NOW + minutes(47)


def test_an_interview_runs_until_its_end():
    timer = start_interview(CHANNEL_ID, NOW, 45)

    assert timer.is_running(NOW)
    assert timer.is_running(NOW + minutes(44.99))
    assert not timer.is_running(NOW + minutes(45))


@pytest.mark.parametrize("length", [5, 45, 240])
def test_an_interview_lasts_5_minutes_to_4_hours(length):
    assert start_interview(CHANNEL_ID, NOW, length).length == minutes(length)


@pytest.mark.parametrize("length", [-1, 0, 4, 241])
def test_refuses_an_interview_too_short_or_too_long(length):
    with pytest.raises(InvalidInterviewTime):
        start_interview(CHANNEL_ID, NOW, length)


def test_added_time_goes_on_the_end():
    timer = start_interview(CHANNEL_ID, NOW, 45).with_added_time(10)

    assert timer.started_at == NOW
    assert timer.ends_at == NOW + minutes(55)
    assert timer.closes_at == NOW + minutes(57)


def test_an_interview_takes_time_until_it_lasts_4_hours():
    timer = start_interview(CHANNEL_ID, NOW, 180)

    assert timer.most_minutes_to_add == 60
    assert timer.with_added_time(60).most_minutes_to_add == 0


@pytest.mark.parametrize("added", [0, 61])
def test_refuses_to_add_nothing_or_too_much(added):
    timer = start_interview(CHANNEL_ID, NOW, 180)

    with pytest.raises(InvalidAddedTime) as refusal:
        timer.with_added_time(added)
    assert refusal.value.most_minutes == 60


def test_ending_early_ends_now_and_closes_two_minutes_later():
    timer = start_interview(CHANNEL_ID, NOW, 45).ended(NOW + minutes(30))

    assert timer.ends_at == NOW + minutes(30)
    assert not timer.is_running(NOW + minutes(30))
    assert timer.closes_at == NOW + minutes(32)


def test_ending_after_the_end_keeps_the_end():
    timer = start_interview(CHANNEL_ID, NOW, 45).ended(NOW + minutes(50))

    assert timer.ends_at == NOW + minutes(45)


# --- The crown ----------------------------------------------------------------


def test_the_crown_goes_before_the_name():
    assert crowned_name("Nikhil") == "👑 Nikhil"
    assert CROWN == "👑"


def test_the_crowned_name_is_trimmed():
    assert crowned_name("  Nikhil  ") == "👑 Nikhil"


def test_a_crown_the_member_already_has_is_not_doubled():
    assert crowned_name("👑King") == "👑 King"
    assert crowned_name("👑 King") == "👑 King"


def utf16(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def test_a_long_name_is_cut_to_fit_a_nickname():
    name = crowned_name("x" * 40)

    assert name == "👑 " + "x" * 29
    assert utf16(name) == 32


def test_a_cut_never_splits_a_character():
    # Each 🙂 is 2 UTF-16 units: 14 of them fill 28 of the 29 left after "👑 ".
    name = crowned_name("🙂" * 20)

    assert name == "👑 " + "🙂" * 14
    assert utf16(name) <= 32


def test_tells_crowned_names_apart():
    assert is_crowned("👑 Nikhil")
    assert not is_crowned("Nikhil")
    assert not is_crowned(None)


def test_takes_the_crown_off_a_name():
    assert without_crown("👑 Nikhil") == "Nikhil"
    assert without_crown("👑Nikhil") == "Nikhil"
