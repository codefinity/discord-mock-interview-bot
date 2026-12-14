"""Discord UI for feature 11: the interview timer, and the wrap-up countdown before the channel is deleted.

Once the host has named the channel, the bot posts the interview message
after the control panel. Its "Set interview time" button (the user's request)
opens a popup for the interview's length; the message then shows a countdown
that everyone in the channel can see, with a bar and a clock (the user's
request), and "Add time" and "End interview" buttons. Only the host can use
them. When the time is up, or the host ends the interview, the bot posts a
2-minute countdown and then deletes the channel (the user's request).

The buttons have fixed custom IDs and act on the channel the message is in.
The client redraws the message (see TempVoiceClient.follow_interview).
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from enum import Enum, auto
from typing import Any, cast

import discord

from bot.adapters.driving.discord.ui.countdown import countdown_field, minutes_label, seconds_to_next_redraw
from bot.adapters.driving.discord.ui.host_controls import chosen_number, hosted_channel, number_select
from bot.adapters.driving.discord.ui.messages import client_of, explain, refuse, report_failure
from bot.core.domain.errors import (
    DomainError,
    InterviewAlreadyStarted,
    InterviewOver,
    InvalidAddedTime,
    InvalidInterviewTime,
    NoInterviewTimer,
)
from bot.core.domain.interview import WRAP_UP_TIME
from bot.core.domain.temp_channel import ROOM_ICON
from bot.core.ports.driving.commands.interview import (
    AddInterviewTimeRequest,
    EndInterviewRequest,
    SetInterviewTimeRequest,
)
from bot.core.ports.driving.queries.interview import GetInterviewRequest, Interview

log = logging.getLogger(__name__)

# The interview lengths the Set interview time popup offers, and the one chosen to start with.
INTERVIEW_CHOICES = (15, 20, 30, 45, 60, 75, 90, 120, 150, 180)
DEFAULT_INTERVIEW_MINUTES = 45
# The time the Add time popup offers, and the one chosen to start with, if the interview can take it.
ADD_TIME_CHOICES = (5, 10, 15, 20, 30, 45, 60)
DEFAULT_ADDED_MINUTES = 10

# How often the interview's countdown is redrawn. An interview lasts much
# longer than the 2-minute countdowns, so it is redrawn less often.
INTERVIEW_STEP = 10  # seconds

# How long everyone has once the interview is over, such as "2 min".
WRAP_UP = minutes_label(int(WRAP_UP_TIME / timedelta(minutes=1)))

READY = (
    "The interview time isn't set yet. When you're ready to start, the host clicks "
    "**Set interview time**, and the countdown begins. They can add time later.\n"
    f"When the time is up, everyone has {WRAP_UP} "
    "to wrap up, and then the channel is deleted."
)


SET_TIME_ID = "tempvoice:interview:set"
ADD_TIME_ID = "tempvoice:interview:add"
END_ID = "tempvoice:interview:end"


class Stage(Enum):
    NOT_SET = auto()
    RUNNING = auto()
    OVER = auto()


def stage_of(interview: Interview | None, now: datetime) -> Stage:
    if interview is None or interview.times is None:
        return Stage.NOT_SET
    return Stage.RUNNING if interview.times.is_running(now) else Stage.OVER


def interview_embed(interview: Interview | None, now: datetime) -> discord.Embed:
    """The interview message as it looks at a given moment."""
    match stage_of(interview, now):
        case Stage.NOT_SET:
            return discord.Embed(
                title=f"{ROOM_ICON} Interview timer", description=READY, colour=discord.Colour.blurple()
            )
        case Stage.RUNNING:
            times = cast(Interview, interview).times
            assert times is not None
            field, colour = countdown_field(times.ends_at - now, times.length)
            length = round(times.length / timedelta(minutes=1))
            embed = discord.Embed(
                title=f"{ROOM_ICON} Interview in progress",
                description=(
                    f"A {minutes_label(length)} interview, which ends at "
                    f"{discord.utils.format_dt(times.ends_at, 'T')} ({discord.utils.format_dt(times.ends_at, 'R')}). "
                    f"Then everyone has {WRAP_UP} "
                    "to wrap up before the channel is deleted."
                ),
                colour=colour,
            )
            embed.add_field(name="Time left", value=field, inline=False)
            return embed
        case Stage.OVER:
            times = cast(Interview, interview).times
            assert times is not None
            return discord.Embed(
                title="\N{WHITE HEAVY CHECK MARK} Interview over",
                description=(
                    f"This channel will be deleted at {discord.utils.format_dt(times.closes_at, 'T')} "
                    f"({discord.utils.format_dt(times.closes_at, 'R')})."
                ),
                colour=discord.Colour.dark_grey(),
            )


def wrap_up_embed(closes_at: datetime, now: datetime) -> discord.Embed:
    """The wrap-up countdown as it looks at a given moment: the time left before the channel is deleted."""
    field, colour = countdown_field(closes_at - now, WRAP_UP_TIME)
    embed = discord.Embed(
        title="\N{ALARM CLOCK} The interview is over",
        description=(
            "Wrap up and say goodbye: this channel will be deleted at "
            f"{discord.utils.format_dt(closes_at, 'T')}, which disconnects everyone in it."
        ),
        colour=colour,
    )
    embed.add_field(name="Channel closes in", value=field, inline=False)
    return embed


class InterviewView(discord.ui.View):
    """The buttons under the interview message.

    With no stage, it has all of them: the copy registered in setup_hook
    handles clicks on every interview message, including those posted before
    a restart. Otherwise it has the buttons for that stage: Set interview time
    before the time is set, Add time and End interview while it runs.
    """

    def __init__(self, stage: Stage | None = None) -> None:
        super().__init__(timeout=None)
        if stage is not None:
            keep = {
                Stage.NOT_SET: {SET_TIME_ID},
                Stage.RUNNING: {ADD_TIME_ID, END_ID},
                Stage.OVER: set(),
            }[stage]
            for item in list(self.children):
                if getattr(item, "custom_id", None) not in keep:
                    self.remove_item(item)

    @discord.ui.button(
        label="Set interview time",
        emoji="\N{STOPWATCH}",
        style=discord.ButtonStyle.success,
        custom_id=SET_TIME_ID,
    )
    async def set_time(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        # Refuse anyone but the host before the popup opens.
        if await hosted_channel(interaction) is None:
            return
        interview, now = await read_interview(interaction), discord.utils.utcnow()
        match stage_of(interview, now):
            case Stage.NOT_SET:
                await interaction.response.send_modal(SetTimeModal())
            case Stage.RUNNING:
                await _refuse_and_redraw(interaction, InterviewAlreadyStarted(), interview, now)
            case Stage.OVER:
                await _refuse_and_redraw(interaction, InterviewOver(), interview, now)

    @discord.ui.button(
        label="Add time",
        emoji="\N{HEAVY PLUS SIGN}",
        style=discord.ButtonStyle.primary,
        custom_id=ADD_TIME_ID,
    )
    async def add_time(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        if await hosted_channel(interaction) is None:
            return
        interview, now = await read_interview(interaction), discord.utils.utcnow()
        refusal = _refusal_unless_running(interview, now)
        if refusal is not None:
            await _refuse_and_redraw(interaction, refusal, interview, now)
            return
        most = cast(Interview, interview).times.most_minutes_to_add  # type: ignore[union-attr]
        if most < 1:
            await refuse(interaction, InvalidAddedTime(most))
            return
        await interaction.response.send_modal(AddTimeModal(most))

    @discord.ui.button(
        label="End interview",
        emoji="\N{CHEQUERED FLAG}",
        style=discord.ButtonStyle.danger,
        custom_id=END_ID,
    )
    async def end(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        if await hosted_channel(interaction) is None:
            return
        interview, now = await read_interview(interaction), discord.utils.utcnow()
        refusal = _refusal_unless_running(interview, now)
        if refusal is not None:
            await _refuse_and_redraw(interaction, refusal, interview, now)
            return
        # A misclick would delete the channel 2 minutes later, so the host confirms.
        await interaction.response.send_message(
            "End the interview now? Everyone then has "
            f"{WRAP_UP} to wrap up, "
            "and then the channel is deleted.",
            view=EndConfirmation(interaction.message),
            ephemeral=True,
        )

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item[Any], /
    ) -> None:
        await report_failure(interaction, error)


def interview_view(interview: Interview | None, now: datetime) -> discord.ui.View | None:
    """The buttons for the interview message at a given moment, or None once it is over.

    The view is stopped: the InterviewView registered in setup_hook handles
    the clicks, so discord.py need not keep a view per message in memory.
    """
    stage = stage_of(interview, now)
    if stage is Stage.OVER:
        return None
    view = InterviewView(stage)
    view.stop()
    return view


async def post_interview_message(channel: discord.VoiceChannel) -> discord.Message:
    """Post the interview message, before its time is set, in the channel's text chat."""
    now = discord.utils.utcnow()
    return await channel.send(
        embed=interview_embed(None, now),
        view=interview_view(None, now),
        allowed_mentions=discord.AllowedMentions.none(),
    )


async def read_interview(interaction: discord.Interaction) -> Interview | None:
    request = GetInterviewRequest(channel_id=cast(int, interaction.channel_id))
    return await client_of(interaction).use_cases.get_interview.execute(request)


def _refusal_unless_running(interview: Interview | None, now: datetime) -> DomainError | None:
    match stage_of(interview, now):
        case Stage.NOT_SET:
            return NoInterviewTimer()
        case Stage.OVER:
            return InterviewOver()
        case Stage.RUNNING:
            return None


async def _refuse_and_redraw(
    interaction: discord.Interaction, error: DomainError, interview: Interview | None, now: datetime
) -> None:
    """Refuse, and bring the clicked message up to date.

    After a restart, for example, the bot has forgotten the timer, and the
    message's Add time and End interview buttons give way to Set interview time.
    """
    await refuse(interaction, error)
    if interaction.message is None:
        return
    try:
        await interaction.message.edit(embed=interview_embed(interview, now), view=interview_view(interview, now))
    except discord.HTTPException:
        log.warning("Could not redraw the interview message %s", interaction.message.id, exc_info=True)


async def _show_and_follow(interaction: discord.Interaction, announcement: Callable[[datetime], str]) -> None:
    """Redraw the interview message the host clicked, have the client follow the interview, and tell the channel.

    announcement(ends_at) is the text for the channel.
    """
    interview, now = await read_interview(interaction), discord.utils.utcnow()
    await interaction.response.edit_message(embed=interview_embed(interview, now), view=interview_view(interview, now))
    client_of(interaction).follow_interview(cast(int, interaction.channel_id), interaction.message)
    if interview is not None and interview.times is not None:
        await _announce(interaction, announcement(interview.times.ends_at))


async def _announce(interaction: discord.Interaction, text: str) -> None:
    """Tell everyone in the channel what the host did, without pinging anyone. A failure is only logged."""
    channel = interaction.client.get_channel(cast(int, interaction.channel_id))
    if not isinstance(channel, discord.VoiceChannel):
        return
    try:
        await channel.send(text, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        log.warning("Could not announce an interview change in channel %s", channel.id, exc_info=True)


class SetTimeModal(discord.ui.Modal, title="Set the interview time"):
    def __init__(self) -> None:
        super().__init__()
        self.minutes = number_select(INTERVIEW_CHOICES, DEFAULT_INTERVIEW_MINUTES, label=minutes_label)
        self.add_item(
            discord.ui.Label(
                text="Interview length",
                description="The countdown starts when you click Submit. You can add time later.",
                component=self.minutes,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        minutes = chosen_number(self.minutes)
        if minutes is None:
            await refuse(interaction, InvalidInterviewTime())
            return
        request = SetInterviewTimeRequest(
            channel_id=cast(int, interaction.channel_id),
            actor_id=interaction.user.id,
            minutes=minutes,
            now=discord.utils.utcnow(),
        )
        try:
            await client_of(interaction).use_cases.set_interview_time.execute(request)
        except DomainError as error:
            await refuse(interaction, error)
            return
        await _show_and_follow(
            interaction,
            lambda ends_at: f"\N{STOPWATCH} The interview has started: **{minutes_label(minutes)}**, "
            f"until {discord.utils.format_dt(ends_at, 't')}.",
        )

    async def on_error(self, interaction: discord.Interaction, error: Exception, /) -> None:
        await report_failure(interaction, error)


class AddTimeModal(discord.ui.Modal, title="Add time to the interview"):
    def __init__(self, most_minutes: int) -> None:
        super().__init__()
        choices = [minutes for minutes in ADD_TIME_CHOICES if minutes <= most_minutes] or [most_minutes]
        chosen = DEFAULT_ADDED_MINUTES if DEFAULT_ADDED_MINUTES in choices else choices[0]
        self.minutes = number_select(choices, chosen, label=minutes_label)
        self.add_item(
            discord.ui.Label(
                text="Time to add",
                description="It goes on the end of the interview.",
                component=self.minutes,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        minutes = chosen_number(self.minutes)
        if minutes is None:
            await refuse(interaction, InvalidInterviewTime())
            return
        request = AddInterviewTimeRequest(
            channel_id=cast(int, interaction.channel_id),
            actor_id=interaction.user.id,
            minutes=minutes,
            now=discord.utils.utcnow(),
        )
        try:
            await client_of(interaction).use_cases.add_interview_time.execute(request)
        except DomainError as error:
            await refuse(interaction, error)
            return
        await _show_and_follow(
            interaction,
            lambda ends_at: f"\N{STOPWATCH} {interaction.user.mention} added **{minutes_label(minutes)}**. "
            f"The interview now ends at {discord.utils.format_dt(ends_at, 't')}.",
        )

    async def on_error(self, interaction: discord.Interaction, error: Exception, /) -> None:
        await report_failure(interaction, error)


class EndConfirmation(discord.ui.View):
    """Asks the host, in a reply only they see, to confirm ending the interview."""

    def __init__(self, interview_message: discord.Message | None) -> None:
        super().__init__(timeout=60)
        self._interview_message = interview_message  # the message whose End interview button was clicked

    @discord.ui.button(label="End interview now", emoji="\N{CHEQUERED FLAG}", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self.stop()
        request = EndInterviewRequest(
            channel_id=cast(int, interaction.channel_id),
            actor_id=interaction.user.id,
            now=discord.utils.utcnow(),
        )
        try:
            await client_of(interaction).use_cases.end_interview.execute(request)
        except DomainError as error:
            await interaction.response.edit_message(content=explain(error), view=None)
            return
        await interaction.response.edit_message(content="You ended the interview.", view=None)
        # The client shows it is over at once, and counts down to deleting the channel.
        client_of(interaction).follow_interview(request.channel_id, self._interview_message)

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item[Any], /
    ) -> None:
        await report_failure(interaction, error)


async def follow_countdown(
    message: discord.Message | None, read: Callable[[], Awaitable[Interview | None]]
) -> Interview | None:
    """Redraw the interview's countdown every INTERVIEW_STEP seconds until it is over.

    Return the interview then, or None once the channel has ended. Each step
    reads the interview again, so time added or an early end shows. If the
    message is deleted, the countdown goes on without it.
    """
    redraw = False  # The message was just drawn by whoever started following.
    while True:
        interview = await read()
        now = discord.utils.utcnow()
        if stage_of(interview, now) is not Stage.RUNNING:
            return interview
        times = cast(Interview, interview).times
        assert times is not None
        if redraw and message is not None:
            try:
                await message.edit(embed=interview_embed(interview, now))
            except discord.NotFound:
                message = None
            except (discord.HTTPException, discord.RateLimited):
                log.warning("Could not redraw the interview's countdown in message %s", message.id, exc_info=True)
        wait, left_then = seconds_to_next_redraw((times.ends_at - now).total_seconds(), INTERVIEW_STEP)
        redraw = left_then > 0
        await asyncio.sleep(wait)


async def post_wrap_up(channel: discord.VoiceChannel, host_id: int, closes_at: datetime) -> discord.Message:
    """Post the wrap-up countdown, mentioning the host, so everyone knows the channel is about to be deleted."""
    return await channel.send(
        content=f"<@{host_id}>",
        embed=wrap_up_embed(closes_at, discord.utils.utcnow()),
        allowed_mentions=discord.AllowedMentions(users=[discord.Object(id=host_id)]),
    )


async def show_over(message: discord.Message, interview: Interview) -> None:
    """Show on the interview message that the interview is over, without its buttons."""
    try:
        await message.edit(embed=interview_embed(interview, discord.utils.utcnow()), view=None)
    except discord.NotFound:
        pass
    except (discord.HTTPException, discord.RateLimited):
        log.warning("Could not show that the interview is over in message %s", message.id, exc_info=True)
