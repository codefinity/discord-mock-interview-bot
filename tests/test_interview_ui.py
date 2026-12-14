"""Feature 11 in Discord: the interview message, its popups, its countdown, and the wrap-up before the channel closes."""

import asyncio
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import discord
import pytest

from bot.adapters.driving.discord.client import TempVoiceClient
from bot.adapters.driving.discord.ui.interview import (
    AddTimeModal,
    InterviewView,
    SetTimeModal,
    interview_embed,
    interview_view,
    wrap_up_embed,
)
from bot.adapters.driving.discord.ui.messages import explain
from bot.core.domain.errors import (
    AlreadyInterviewer,
    InterviewAlreadyStarted,
    InterviewOver,
    InvalidAddedTime,
    InvalidInterviewTime,
    NoInterviewTimer,
)
from bot.core.domain.interview import InterviewTimer
from bot.core.ports.driving.queries.interview import Interview, InterviewTimes
from bot.core.use_cases.commands.close_finished_interview import CloseFinishedInterview
from bot.core.use_cases.queries.get_interview import GetInterview
from tests.fakes import CHANNEL_ID, HOST_ID, FakeInterviewTimers, FakePlatform, FakeRepository, open_channel

START = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)
GREEN, YELLOW, RED, EMPTY = "🟩", "🟨", "🟥", "⬛"


def build[T](make: Callable[[], T]) -> T:
    async def run() -> T:
        return make()  # discord.py needs a running event loop for this

    return asyncio.run(run())


def interview(length=45, *, ends_after: float | None = None) -> Interview:
    """An interview that started at START and lasts `length` minutes, unless it ended after `ends_after`."""
    ends_at = START + timedelta(minutes=length if ends_after is None else ends_after)
    return Interview(
        channel_id=CHANNEL_ID,
        host_id=HOST_ID,
        interviewer_id=HOST_ID,
        times=InterviewTimes(
            started_at=START,
            ends_at=ends_at,
            closes_at=ends_at + timedelta(minutes=2),
            most_minutes_to_add=240 - length,
        ),
    )


NOT_SET = Interview(channel_id=CHANNEL_ID, host_id=HOST_ID, interviewer_id=None, times=None)


def at(minutes: float) -> datetime:
    return START + timedelta(minutes=minutes)


def buttons(view: discord.ui.View | None) -> list[tuple[str, str]]:
    if view is None:
        return []
    return [(item.label, item.custom_id) for item in view.children if isinstance(item, discord.ui.Button)]


# --- The interview message ----------------------------------------------------


def test_before_the_time_is_set_the_message_asks_the_host_to_set_it():
    embed = interview_embed(NOT_SET, START)

    assert embed.title == "🎤 Interview timer"
    assert "**Set interview time**" in embed.description
    assert "2 min to wrap up" in embed.description
    assert embed.fields == []


@pytest.mark.parametrize(
    ("elapsed", "bar", "clock", "colour"),
    [
        (0, GREEN * 10, "45:00", discord.Colour.green()),
        (0.5, GREEN * 10, "44:30", discord.Colour.green()),
        (20, GREEN * 6 + EMPTY * 4, "25:00", discord.Colour.green()),
        (25, YELLOW * 5 + EMPTY * 5, "20:00", discord.Colour.gold()),
        (40, RED * 2 + EMPTY * 8, "5:00", discord.Colour.red()),
        (44.9, RED + EMPTY * 9, "0:06", discord.Colour.red()),
    ],
)
def test_while_it_runs_the_bar_shrinks_and_changes_colour(elapsed, bar, clock, colour):
    embed = interview_embed(interview(45), at(elapsed))

    assert embed.title == "🎤 Interview in progress"
    assert [(field.name, field.value) for field in embed.fields] == [("Time left", f"{bar}  **{clock}**")]
    assert embed.colour == colour


def test_an_hour_or_more_shows_hours_on_the_clock():
    [field] = interview_embed(interview(90), START).fields

    assert field.value.endswith("**1:30:00**")


def test_the_running_message_says_how_long_it_lasts_and_when_it_ends():
    description = interview_embed(interview(90), START).description

    assert description.startswith("A 1 h 30 min interview, which ends at <t:")
    assert "2 min to wrap up" in description


def test_once_over_the_message_says_when_the_channel_closes():
    embed = interview_embed(interview(45), at(45))

    assert embed.title == "✅ Interview over"
    assert str(int(at(47).timestamp())) in embed.description
    assert embed.fields == []


@pytest.mark.parametrize(
    ("seconds_left", "bar", "clock"),
    [
        (120, GREEN * 10, "2:00"),
        (60, YELLOW * 5 + EMPTY * 5, "1:00"),
        (20, RED * 2 + EMPTY * 8, "0:20"),
        (0, EMPTY * 10, "0:00"),
    ],
)
def test_the_wrap_up_counts_down_the_two_minutes(seconds_left, bar, clock):
    closes_at = at(47)
    embed = wrap_up_embed(closes_at, closes_at - timedelta(seconds=seconds_left))

    assert embed.title == "⏰ The interview is over"
    assert [(field.name, field.value) for field in embed.fields] == [("Channel closes in", f"{bar}  **{clock}**")]


# --- Its buttons --------------------------------------------------------------


def test_the_registered_view_handles_every_button():
    assert buttons(build(InterviewView)) == [
        ("Set interview time", "tempvoice:interview:set"),
        ("Add time", "tempvoice:interview:add"),
        ("End interview", "tempvoice:interview:end"),
    ]


def test_before_the_time_is_set_there_is_only_set_interview_time():
    view = build(lambda: interview_view(NOT_SET, START))

    assert buttons(view) == [("Set interview time", "tempvoice:interview:set")]
    assert view.is_finished()  # the registered view handles the clicks


def test_while_it_runs_the_host_can_add_time_or_end_it():
    view = build(lambda: interview_view(interview(45), at(10)))

    assert buttons(view) == [("Add time", "tempvoice:interview:add"), ("End interview", "tempvoice:interview:end")]
    assert view.is_finished()


def test_once_over_the_message_has_no_buttons():
    assert build(lambda: interview_view(interview(45), at(45))) is None


# --- Its popups ---------------------------------------------------------------


def options(select: discord.ui.Select) -> list[tuple[str, bool]]:
    return [(option.label, option.default) for option in select.options]


def test_set_interview_time_offers_15_minutes_to_3_hours_with_45_minutes_chosen():
    select = build(SetTimeModal).minutes

    assert [label for label, _ in options(select)] == [
        "15 min", "20 min", "30 min", "45 min", "1 h", "1 h 15 min", "1 h 30 min", "2 h", "2 h 30 min", "3 h",
    ]  # fmt: skip
    assert [label for label, chosen in options(select) if chosen] == ["45 min"]
    assert select.required


def test_add_time_offers_5_minutes_to_an_hour_with_10_minutes_chosen():
    select = build(lambda: AddTimeModal(most_minutes=195)).minutes

    assert [label for label, _ in options(select)] == ["5 min", "10 min", "15 min", "20 min", "30 min", "45 min", "1 h"]
    assert [label for label, chosen in options(select) if chosen] == ["10 min"]


def test_add_time_offers_only_what_the_interview_can_still_take():
    assert options(build(lambda: AddTimeModal(most_minutes=25)).minutes) == [
        ("5 min", False), ("10 min", True), ("15 min", False), ("20 min", False),
    ]  # fmt: skip
    assert options(build(lambda: AddTimeModal(most_minutes=7)).minutes) == [("5 min", True)]
    assert options(build(lambda: AddTimeModal(most_minutes=3)).minutes) == [("3 min", True)]


@pytest.mark.parametrize(
    "error",
    [
        AlreadyInterviewer(),
        InvalidInterviewTime(),
        InterviewAlreadyStarted(),
        NoInterviewTimer(),
        InterviewOver(),
        InvalidAddedTime(0),
        InvalidAddedTime(30),
    ],
)
def test_every_refusal_is_explained(error):
    assert explain(error) != "I couldn't do that."


def test_explains_how_much_time_can_still_be_added():
    assert explain(InvalidAddedTime(30)) == "Add 1 min to 30 min: an interview lasts at most 4 h."
    assert explain(InvalidAddedTime(0)) == "The interview already lasts 4 h, the longest it can."


# --- Following the interview: the countdown, the wrap-up, and closing ----------


class Message:
    """A message in the channel's text chat. Records its edits."""

    def __init__(self, message_id: int = 1) -> None:
        self.id = message_id
        self.edits: list[dict] = []
        self.gone = False

    async def edit(self, **changes) -> None:
        if self.gone:
            raise discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "Unknown Message")
        self.edits.append(changes)


class TextChat(discord.VoiceChannel):
    """A voice channel's text chat. Records what the bot posts there."""

    def __init__(self) -> None:
        self.id = CHANNEL_ID
        self.posted: list[dict] = []
        self.messages: list[Message] = []

    async def send(self, content=None, **message):  # type: ignore[override]
        self.posted.append({"content": content, **message})
        self.messages.append(Message(len(self.messages) + 2))
        return self.messages[-1]


@pytest.fixture
def world():
    platform, repository, timers = FakePlatform(), FakeRepository(), FakeInterviewTimers()
    open_channel(platform, repository, interviewer=True)
    timers.timers[CHANNEL_ID] = InterviewTimer(channel_id=CHANNEL_ID, started_at=START, ends_at=at(5))
    return SimpleNamespace(platform=platform, repository=repository, timers=timers)


@pytest.fixture
def clock(monkeypatch):
    """A clock that starts at START, and that asyncio.sleep moves on. Each wait is recorded in seconds."""
    state = SimpleNamespace(now=START, waits=[], during_wait=lambda waits: None)

    async def sleep(seconds: float) -> None:
        state.waits.append(seconds)
        state.during_wait(state.waits)
        state.now += timedelta(seconds=seconds)

    monkeypatch.setattr(discord.utils, "utcnow", lambda: state.now)
    monkeypatch.setattr(asyncio, "sleep", sleep)
    return state


def follow(world, chat: TextChat | None, message: Message | None) -> None:
    """Run the client's task that follows the channel's interview, until it is done."""
    client = TempVoiceClient(trigger_channel_ids=frozenset({10}))
    client.use_cases = SimpleNamespace(  # type: ignore[assignment]
        get_interview=GetInterview(repository=world.repository, interview_timers=world.timers),
        close_finished_interview=CloseFinishedInterview(
            platform=world.platform, repository=world.repository, interview_timers=world.timers
        ),
    )
    client.get_channel = lambda channel_id: chat if channel_id == CHANNEL_ID else None  # type: ignore[method-assign]
    asyncio.run(client._run_interview(CHANNEL_ID, message))  # type: ignore[arg-type]


def clocks(edits: list[dict]) -> list[str]:
    return [edit["embed"].fields[0].value.split("**")[1] for edit in edits if edit["embed"].fields]


def test_redraws_every_10_seconds_then_wraps_up_and_deletes_the_channel(world, clock):
    chat, message = TextChat(), Message()

    follow(world, chat, message)

    # The countdown, on whole 10-second steps; the message was drawn at 5:00 when the time was set.
    running = clocks(message.edits)
    assert running[:3] == ["4:50", "4:40", "4:30"] and running[-1] == "0:10" and len(running) == 29
    # Then the message says it is over, without its buttons.
    over = message.edits[-1]
    assert over["embed"].title == "✅ Interview over" and over["view"] is None
    # The wrap-up countdown mentions the host, and counts down every 5 seconds.
    [wrap_up] = chat.posted
    assert wrap_up["content"] == f"<@{HOST_ID}>"
    assert wrap_up["embed"].title == "⏰ The interview is over"
    [notice] = chat.messages
    assert clocks(notice.edits)[:2] == ["1:55", "1:50"] and clocks(notice.edits)[-1] == "0:05"
    # Then the channel is deleted, its end recorded, and the interviewer's crown taken off.
    assert clock.now == at(7)
    assert world.platform.deleted == [CHANNEL_ID]
    assert world.repository.ended == [CHANNEL_ID]
    assert not world.platform.has_crown(HOST_ID)


def test_follows_time_added_meanwhile(world, clock):
    message = Message()

    def add_10_minutes(waits):
        if len(waits) == 1:
            world.timers.timers[CHANNEL_ID] = world.timers.timers[CHANNEL_ID].with_added_time(10)

    clock.during_wait = add_10_minutes
    follow(world, TextChat(), message)

    assert clocks(message.edits)[0] == "14:50"
    assert world.platform.deleted == [CHANNEL_ID]
    assert clock.now == at(17)


def test_an_interview_ended_early_wraps_up_at_once(world, clock):
    message = Message()
    world.timers.timers[CHANNEL_ID] = replace(world.timers.timers[CHANNEL_ID], ends_at=START)  # ended at the start

    follow(world, TextChat(), message)

    assert [edit["embed"].title for edit in message.edits] == ["✅ Interview over"]
    assert clock.now == at(2)
    assert world.platform.deleted == [CHANNEL_ID]


def test_stops_when_the_channel_ends_meanwhile(world, clock):
    chat, message = TextChat(), Message()

    def everyone_leaves(waits):
        if len(waits) == 3:
            world.repository.ended.append(CHANNEL_ID)

    clock.during_wait = everyone_leaves
    follow(world, chat, message)

    assert len(message.edits) == 2
    assert chat.posted == []
    assert world.platform.deleted == []


def test_the_channel_closes_even_if_the_message_was_deleted(world, clock):
    message = Message()
    message.gone = True

    follow(world, TextChat(), message)

    assert world.platform.deleted == [CHANNEL_ID]


def test_the_channel_closes_even_if_the_wrap_up_cannot_be_posted(world, clock):
    follow(world, None, Message())  # get_channel finds no text chat

    assert world.platform.deleted == [CHANNEL_ID]
    assert clock.now == at(7)
