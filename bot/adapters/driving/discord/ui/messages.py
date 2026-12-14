"""Replies and error handling shared by the Discord UI."""

import logging
from datetime import timedelta
from typing import TYPE_CHECKING, cast

import discord

from bot.adapters.driving.discord.ui.countdown import minutes_label
from bot.core.domain.errors import (
    AlreadyHostsChannel,
    AlreadyInterviewer,
    CannotTargetHost,
    CannotTransferToBot,
    DomainError,
    GuestHostsAnotherChannel,
    GuestNotInChannel,
    InterviewAlreadyStarted,
    InterviewOver,
    InvalidAddedTime,
    InvalidChannelName,
    InvalidInterviewTime,
    InvalidUserLimit,
    NoInterviewTimer,
    NotATempChannel,
    NotInTriggerChannel,
    NotMutedByHost,
    NotTheHost,
    TryAgainLater,
)
from bot.core.domain.interview import INTERVIEW_MINUTES_MAX, INTERVIEW_MINUTES_MIN
from bot.core.domain.temp_channel import (
    MAX_CANDIDATES,
    NAME_MAX_LENGTH,
    USER_LIMIT_MAX,
    USER_LIMIT_MIN,
)

if TYPE_CHECKING:
    from bot.adapters.driving.discord.client import TempVoiceClient

log = logging.getLogger(__name__)


def client_of(interaction: discord.Interaction) -> "TempVoiceClient":
    return cast("TempVoiceClient", interaction.client)


def explain(error: DomainError) -> str:
    """Tell the member, in plain words, why the bot refused."""
    match error:
        case InvalidChannelName():
            return f"The channel name must be 1 to {NAME_MAX_LENGTH} characters long."
        case AlreadyInterviewer():
            return "You already have the interviewer tag."
        case InvalidInterviewTime():
            return (
                f"Set an interview time from {minutes_label(INTERVIEW_MINUTES_MIN)} "
                f"to {minutes_label(INTERVIEW_MINUTES_MAX)}."
            )
        case InterviewAlreadyStarted():
            return "The interview time is already set. Click **Add time** to make the interview longer."
        case NoInterviewTimer():
            return (
                "The interview time isn't set, or I lost it when I restarted. "
                "Click **Set interview time** to start the countdown."
            )
        case InterviewOver():
            return "The interview is over, and this channel is about to be deleted."
        case InvalidAddedTime(most_minutes=most) if most < 1:
            return f"The interview already lasts {minutes_label(INTERVIEW_MINUTES_MAX)}, the longest it can."
        case InvalidAddedTime(most_minutes=most):
            return (
                f"Add 1 min to {minutes_label(most)}: "
                f"an interview lasts at most {minutes_label(INTERVIEW_MINUTES_MAX)}."
            )
        case InvalidUserLimit():
            return (
                f"Choose a user limit from {USER_LIMIT_MIN} to {USER_LIMIT_MAX}: "
                f"the interviewer and up to {MAX_CANDIDATES} candidates."
            )
        case NotInTriggerChannel():
            return "You left the channel before yours was ready. Join it again to get one."
        case AlreadyHostsChannel(channel_id=channel_id):
            return (
                f"You already host <#{channel_id}>, and you can host only one channel at a time. "
                "Join it, or come back here once everyone has left it."
            )
        case NotATempChannel():
            return "These controls no longer work: this channel has ended, or I didn't create it."
        case NotTheHost():
            return "Only the channel's host can use these controls."
        case CannotTargetHost():
            return "You can't do that to yourself."
        case GuestNotInChannel():
            return "That member isn't in this channel any more."
        case CannotTransferToBot():
            return "A bot can't be the interviewer, because the interviewer hosts the channel and a bot can't use these controls."
        case GuestHostsAnotherChannel(channel_id=channel_id):
            return (
                f"They already host <#{channel_id}>, and a member can host only one channel "
                "at a time. They can be the interviewer here once everyone has left theirs."
            )
        case NotMutedByHost():
            return (
                "I can only unmute guests you muted with these controls, "
                "and only since I last restarted. Ask a moderator instead."
            )
        case TryAgainLater(retry_after=seconds):
            return f"Discord limits how often this can change. Try again {_when(seconds)}."
        case _:
            return "I couldn't do that."


def _when(seconds: float) -> str:
    """When a wait of this many seconds ends, as a timestamp Discord shows as "in 9 minutes",
    "in 17 hours" and so on, in each reader's own time, and counts down by itself."""
    return discord.utils.format_dt(discord.utils.utcnow() + timedelta(seconds=seconds), "R")


async def reply(interaction: discord.Interaction, message: str) -> None:
    """Send a reply only the member can see, whether or not the interaction was answered yet."""
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


async def refuse(interaction: discord.Interaction, error: DomainError) -> None:
    await reply(interaction, explain(error))


async def report_failure(interaction: discord.Interaction, error: Exception) -> None:
    """Log an unexpected error and tell the member something went wrong."""
    log.error("Handling an interaction failed", exc_info=error)
    if isinstance(error, discord.Forbidden):
        message = (
            "I'm missing a permission I need for that. "
            "Ask a server admin to check my permissions."
        )
    else:
        message = "Something went wrong. Please try again."
    await reply(interaction, message)


def creation_refusal(error: DomainError) -> str:
    """Tell a member in a trigger channel why the bot created no channel for them."""
    if isinstance(error, TryAgainLater):
        return (
            "Discord isn't letting me create any more channels in this server for now. "
            f"Try again {_when(error.retry_after)}."
        )
    return explain(error)


def creation_failure(error: Exception) -> str:
    """Tell a member in a trigger channel that something unexpected stopped their channel."""
    if isinstance(error, discord.Forbidden):
        return (
            "I couldn't create your channel because I'm missing a permission. "
            "Ask a server admin to check my permissions."
        )
    return "Something went wrong while creating your channel. Leave this channel and join it again."
