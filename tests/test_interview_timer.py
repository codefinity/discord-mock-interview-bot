"""Feature 11: the host sets the interview time, adds to it or ends the interview; the channel then closes."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from bot.core.domain.errors import (
    InterviewAlreadyStarted,
    InterviewOver,
    InvalidAddedTime,
    InvalidInterviewTime,
    NoInterviewTimer,
    NotATempChannel,
    NotTheHost,
)
from bot.core.domain.interview import InterviewTimer
from bot.core.ports.driving.commands.interview import (
    AddInterviewTimeRequest,
    CloseFinishedInterviewRequest,
    EndInterviewRequest,
    SetInterviewTimeRequest,
)
from bot.core.ports.driving.queries.interview import GetInterviewRequest
from bot.core.use_cases.commands.add_interview_time import AddInterviewTime
from bot.core.use_cases.commands.close_finished_interview import CloseFinishedInterview
from bot.core.use_cases.commands.end_deleted_channel import EndDeletedChannel
from bot.core.use_cases.commands.end_interview import EndInterview
from bot.core.use_cases.commands.set_interview_time import SetInterviewTime
from bot.core.use_cases.queries.get_interview import GetInterview
from tests.fakes import CHANNEL_ID, GUEST_ID, HOST_ID, open_channel

NOW = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)


def minutes(n: float) -> timedelta:
    return timedelta(minutes=n)


@pytest.fixture(autouse=True)
def channel(platform, repository):
    return open_channel(platform, repository, interviewer=True)


def running(length=45) -> InterviewTimer:
    """An interview that started at NOW."""
    return InterviewTimer(channel_id=CHANNEL_ID, started_at=NOW, ends_at=NOW + minutes(length))


def set_time(repository, interview_timers, length=45, actor_id=HOST_ID, now=NOW) -> None:
    use_case = SetInterviewTime(repository=repository, interview_timers=interview_timers)
    asyncio.run(use_case.execute(SetInterviewTimeRequest(CHANNEL_ID, actor_id, minutes=length, now=now)))


def add_time(repository, interview_timers, added=10, actor_id=HOST_ID, now=NOW) -> None:
    use_case = AddInterviewTime(repository=repository, interview_timers=interview_timers)
    asyncio.run(use_case.execute(AddInterviewTimeRequest(CHANNEL_ID, actor_id, minutes=added, now=now)))


def end(repository, interview_timers, actor_id=HOST_ID, now=NOW) -> None:
    use_case = EndInterview(repository=repository, interview_timers=interview_timers)
    asyncio.run(use_case.execute(EndInterviewRequest(CHANNEL_ID, actor_id, now=now)))


def close(platform, repository, interview_timers, now) -> bool:
    use_case = CloseFinishedInterview(platform=platform, repository=repository, interview_timers=interview_timers)
    return asyncio.run(use_case.execute(CloseFinishedInterviewRequest(CHANNEL_ID, now=now)))


def get(repository, interview_timers, channel_id=CHANNEL_ID):
    use_case = GetInterview(repository=repository, interview_timers=interview_timers)
    return asyncio.run(use_case.execute(GetInterviewRequest(channel_id)))


# --- Setting the time ---------------------------------------------------------


def test_the_host_sets_the_time_and_the_countdown_starts_now(repository, interview_timers):
    set_time(repository, interview_timers, length=45)

    assert interview_timers.timers[CHANNEL_ID] == running(45)


def test_a_guest_cannot_set_the_time(repository, interview_timers):
    with pytest.raises(NotTheHost):
        set_time(repository, interview_timers, actor_id=GUEST_ID)
    assert interview_timers.timers == {}


@pytest.mark.parametrize("length", [0, 4, 241])
def test_refuses_a_time_outside_5_minutes_to_4_hours(repository, interview_timers, length):
    with pytest.raises(InvalidInterviewTime):
        set_time(repository, interview_timers, length=length)
    assert interview_timers.timers == {}


def test_the_time_cannot_be_set_again_while_the_interview_runs(repository, interview_timers):
    interview_timers.timers[CHANNEL_ID] = running(45)

    with pytest.raises(InterviewAlreadyStarted):
        set_time(repository, interview_timers, length=60, now=NOW + minutes(10))
    assert interview_timers.timers[CHANNEL_ID] == running(45)


def test_the_time_cannot_be_set_again_once_the_interview_is_over(repository, interview_timers):
    interview_timers.timers[CHANNEL_ID] = running(45)

    with pytest.raises(InterviewOver):
        set_time(repository, interview_timers, now=NOW + minutes(46))


def test_the_time_cannot_be_set_in_a_channel_that_has_ended(repository, interview_timers):
    repository.ended.append(CHANNEL_ID)

    with pytest.raises(NotATempChannel):
        set_time(repository, interview_timers)


# --- Adding time --------------------------------------------------------------


def test_the_host_adds_time_to_the_end(repository, interview_timers):
    interview_timers.timers[CHANNEL_ID] = running(45)

    add_time(repository, interview_timers, added=10, now=NOW + minutes(40))

    assert interview_timers.timers[CHANNEL_ID].ends_at == NOW + minutes(55)


def test_a_guest_cannot_add_time(repository, interview_timers):
    interview_timers.timers[CHANNEL_ID] = running(45)

    with pytest.raises(NotTheHost):
        add_time(repository, interview_timers, actor_id=GUEST_ID)
    assert interview_timers.timers[CHANNEL_ID] == running(45)


def test_no_time_can_be_added_before_it_is_set(repository, interview_timers):
    with pytest.raises(NoInterviewTimer):
        add_time(repository, interview_timers)


def test_no_time_can_be_added_once_the_interview_is_over(repository, interview_timers):
    interview_timers.timers[CHANNEL_ID] = running(45)

    with pytest.raises(InterviewOver):
        add_time(repository, interview_timers, now=NOW + minutes(45))


def test_an_interview_lasts_at_most_4_hours(repository, interview_timers):
    interview_timers.timers[CHANNEL_ID] = running(180)

    with pytest.raises(InvalidAddedTime) as refusal:
        add_time(repository, interview_timers, added=61)
    assert refusal.value.most_minutes == 60
    assert interview_timers.timers[CHANNEL_ID] == running(180)


# --- Ending early -------------------------------------------------------------


def test_the_host_ends_the_interview_early_and_the_channel_closes_two_minutes_later(repository, interview_timers):
    interview_timers.timers[CHANNEL_ID] = running(45)

    end(repository, interview_timers, now=NOW + minutes(30))

    timer = interview_timers.timers[CHANNEL_ID]
    assert timer.ends_at == NOW + minutes(30)
    assert timer.closes_at == NOW + minutes(32)


def test_a_guest_cannot_end_the_interview(repository, interview_timers):
    interview_timers.timers[CHANNEL_ID] = running(45)

    with pytest.raises(NotTheHost):
        end(repository, interview_timers, actor_id=GUEST_ID)
    assert interview_timers.timers[CHANNEL_ID] == running(45)


def test_an_interview_without_a_time_cannot_be_ended(repository, interview_timers):
    with pytest.raises(NoInterviewTimer):
        end(repository, interview_timers)


def test_an_interview_cannot_be_ended_twice(repository, interview_timers):
    interview_timers.timers[CHANNEL_ID] = running(45)
    end(repository, interview_timers, now=NOW + minutes(30))

    with pytest.raises(InterviewOver):
        end(repository, interview_timers, now=NOW + minutes(31))
    assert interview_timers.timers[CHANNEL_ID].closes_at == NOW + minutes(32)


# --- Closing the channel ------------------------------------------------------


def test_the_channel_stays_during_the_wrap_up(platform, repository, interview_timers):
    interview_timers.timers[CHANNEL_ID] = running(45)

    assert close(platform, repository, interview_timers, now=NOW + minutes(46.9)) is False

    assert platform.deleted == [] and repository.ended == []


def test_the_channel_is_deleted_once_the_wrap_up_is_over(platform, repository, interview_timers):
    interview_timers.timers[CHANNEL_ID] = running(45)

    assert close(platform, repository, interview_timers, now=NOW + minutes(47)) is True

    assert platform.deleted == [CHANNEL_ID]
    assert repository.ended == [CHANNEL_ID]
    assert interview_timers.timers == {}


def test_the_interviewer_loses_the_crown_when_the_channel_closes(platform, repository, interview_timers):
    interview_timers.timers[CHANNEL_ID] = running(45)

    close(platform, repository, interview_timers, now=NOW + minutes(47))

    assert not platform.has_crown(HOST_ID)


def test_time_added_keeps_the_channel_open_longer(platform, repository, interview_timers):
    interview_timers.timers[CHANNEL_ID] = running(45)
    add_time(repository, interview_timers, added=10, now=NOW + minutes(44))

    assert close(platform, repository, interview_timers, now=NOW + minutes(47)) is False
    assert close(platform, repository, interview_timers, now=NOW + minutes(57)) is True


def test_a_channel_without_an_interview_is_not_closed(platform, repository, interview_timers):
    # For example, the bot restarted and forgot the timer.
    assert close(platform, repository, interview_timers, now=NOW + minutes(600)) is False

    assert platform.deleted == []


def test_a_channel_that_already_ended_is_not_deleted_again(platform, repository, interview_timers):
    interview_timers.timers[CHANNEL_ID] = running(45)
    repository.ended.append(CHANNEL_ID)  # everyone left during the wrap-up

    assert close(platform, repository, interview_timers, now=NOW + minutes(47)) is False

    assert platform.deleted == []
    assert interview_timers.timers == {}


def test_a_deleted_channel_forgets_its_interview(platform, repository, interview_timers):
    interview_timers.timers[CHANNEL_ID] = running(45)
    del platform.channels[CHANNEL_ID]

    end_deleted = EndDeletedChannel(platform=platform, repository=repository, interview_timers=interview_timers)
    asyncio.run(end_deleted.execute(CHANNEL_ID))

    assert interview_timers.timers == {}


# --- Reading the interview ----------------------------------------------------


def test_reads_the_host_and_interviewer_before_the_time_is_set(repository, interview_timers):
    interview = get(repository, interview_timers)

    assert (interview.channel_id, interview.host_id, interview.interviewer_id) == (CHANNEL_ID, HOST_ID, HOST_ID)
    assert interview.times is None


def test_reads_the_interviews_times(repository, interview_timers):
    interview_timers.timers[CHANNEL_ID] = running(180)

    times = get(repository, interview_timers).times

    assert (times.started_at, times.ends_at, times.closes_at) == (NOW, NOW + minutes(180), NOW + minutes(182))
    assert times.length == minutes(180)
    assert times.most_minutes_to_add == 60
    assert times.is_running(NOW + minutes(179))
    assert not times.is_running(NOW + minutes(180))


def test_reads_nothing_for_a_channel_that_has_ended_or_the_bot_did_not_create(repository, interview_timers):
    repository.ended.append(CHANNEL_ID)

    assert get(repository, interview_timers) is None
    assert get(repository, interview_timers, channel_id=777) is None
