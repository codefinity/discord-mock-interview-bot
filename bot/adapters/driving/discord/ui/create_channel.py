"""Discord UI for feature 1: the message that asks a new channel's host to name it, and the popup.

The bot creates the channel as soon as a member joins a trigger channel, called
"<member>'s Mock Interview". Discord only lets a bot open a popup in reply to a
click, so the bot then posts a message in the new channel with a button that
opens it, and a countdown to when the channel is deleted unless the host names
it. The popup asks for the name and the user limit (2 to 6: the interviewer
and up to 5 candidates). Once the host has submitted it, the message is
replaced by the control panel, followed by the interview message (see
interview.py).
"""

import logging
from datetime import datetime
from typing import Any, cast

import discord

from bot.adapters.driving.discord.ui.countdown import countdown_field, redraw_countdown
from bot.adapters.driving.discord.ui.host_controls import (
    chosen_number,
    end_channel,
    hosted_channel,
    post_control_panel,
    user_limit_select,
)
from bot.adapters.driving.discord.ui.interview import post_interview_message
from bot.adapters.driving.discord.ui.messages import client_of, refuse, reply, report_failure
from bot.core.domain.errors import DomainError, InvalidUserLimit
from bot.core.domain.temp_channel import (
    MAX_CANDIDATES,
    NAME_MAX_LENGTH,
    NAMING_TIME_LIMIT,
    ROOM_ICON,
    STARTING_USER_LIMIT,
)
from bot.core.ports.driving.commands.create_channel import SetNameAndLimitRequest

log = logging.getLogger(__name__)


async def post_bug_report_reminder(channel: discord.VoiceChannel, bug_report_channel_id: int) -> None:
    """Point the members of a new channel to the channel for bug reports, in a card of its own.

    The mention shows as the channel's name, as a link to it.
    """
    embed = discord.Embed(
        description="In case you find any bugs in the bots, please report it in the "
        f"<#{bug_report_channel_id}> channel.",
        colour=discord.Colour.blurple(),
    )
    await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())


async def post_naming_prompt(
    channel: discord.VoiceChannel, host: discord.abc.User, deadline: datetime
) -> discord.Message:
    """Ask the host, in the new channel's text chat, to choose its name and user limit before the deadline.

    Return the message, so count_down can redraw its countdown.
    """
    view = NamingPromptView()
    message = await channel.send(
        content=host.mention,
        embed=naming_prompt_embed(deadline, discord.utils.utcnow()),
        view=view,
        allowed_mentions=discord.AllowedMentions(users=[host]),
    )
    # The NamingPromptView registered in setup_hook handles clicks on every
    # prompt, including prompts posted before a restart (see post_control_panel).
    view.stop()
    return message


async def count_down(prompt: discord.Message, deadline: datetime) -> None:
    """Redraw the prompt's countdown every COUNTDOWN_STEP seconds until the deadline.

    Stops early once the prompt is deleted, because the host named the
    channel or the channel was deleted. The redraws fall on whole steps before
    the deadline (1:55, 1:50, ...), so the clock shows round numbers.
    """
    await redraw_countdown(prompt, deadline, lambda now: naming_prompt_embed(deadline, now))


def naming_prompt_embed(deadline: datetime, now: datetime) -> discord.Embed:
    """The prompt as it looks at a given moment: a bar and a clock showing the time left."""
    field, colour = countdown_field(deadline - now, NAMING_TIME_LIMIT)

    embed = discord.Embed(
        title="Name your channel",
        description="Click **Change name and limit** to choose your channel's name and user limit. "
        f"If you don't, it will be deleted at {discord.utils.format_dt(deadline, 'T')}.",
        colour=colour,
    )
    embed.add_field(name="Time left", value=field, inline=False)
    return embed


class NamingPromptView(discord.ui.View):
    """The buttons under the prompt. Their fixed custom IDs act on the channel the prompt is in."""

    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Change name and limit",
        emoji="\N{MEMO}",
        style=discord.ButtonStyle.primary,
        custom_id="tempvoice:name",
    )
    async def change(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        # Refuse anyone but the host before the popup opens.
        if await hosted_channel(interaction) is not None:
            await interaction.response.send_modal(NameAndLimitModal())

    @discord.ui.button(
        label="Delete channel",
        emoji="\N{OCTAGONAL SIGN}",
        style=discord.ButtonStyle.danger,
        custom_id="tempvoice:end",
    )
    async def end(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await end_channel(interaction)

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item[Any], /
    ) -> None:
        await report_failure(interaction, error)


class NameAndLimitModal(discord.ui.Modal, title="Name your channel"):
    """The popup that asks for the channel's name and user limit.

    The name starts empty and is required. The user limit is a choice from 2
    to 6 people (the interviewer and up to 5 candidates), with 2 already chosen.
    """

    def __init__(self) -> None:
        super().__init__()
        self.channel_name: discord.ui.TextInput = discord.ui.TextInput(
            min_length=1,
            max_length=NAME_MAX_LENGTH,
        )
        self.user_limit = user_limit_select(chosen=STARTING_USER_LIMIT)
        self.add_item(
            discord.ui.Label(
                text="Channel name",
                description=f"The bot puts {ROOM_ICON} in front of it.",
                component=self.channel_name,
            )
        )
        self.add_item(
            discord.ui.Label(
                text="User limit",
                description=f"The interviewer and up to {MAX_CANDIDATES} candidates.",
                component=self.user_limit,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        user_limit = chosen_number(self.user_limit)
        if user_limit is None:
            await refuse(interaction, InvalidUserLimit())
            return

        # Renaming and setting the user limit are two requests to Discord, which
        # can take longer than the 3 seconds Discord allows for a reply.
        await interaction.response.defer(ephemeral=True, thinking=True)
        request = SetNameAndLimitRequest(
            channel_id=cast(int, interaction.channel_id),
            actor_id=interaction.user.id,
            name=self.channel_name.value,
            user_limit=user_limit,
        )
        try:
            name = await client_of(interaction).use_cases.set_name_and_limit.execute(request)
        except DomainError as error:
            await refuse(interaction, error)
            return

        # The prompt has done its job: the control panel takes its place.
        if interaction.message is not None:
            try:
                await interaction.message.delete()
            except discord.NotFound:
                pass  # Already deleted, for example from a second popup.
            except discord.HTTPException:
                log.warning("Could not delete the naming prompt %s", interaction.message.id, exc_info=True)

        candidates = request.user_limit - 1
        message = (
            f"Your channel is now called **{discord.utils.escape_markdown(name)}**, "
            f"with room for {request.user_limit} people: the interviewer and "
            f"{candidates} candidate{'s' if candidates != 1 else ''}."
        )
        channel = interaction.client.get_channel(request.channel_id)
        try:
            if not isinstance(channel, discord.VoiceChannel):
                raise LookupError(f"Voice channel {request.channel_id} not found")
            await post_control_panel(channel, interaction.user)
        except (discord.HTTPException, LookupError):
            log.exception("Could not post the control panel in channel %s", request.channel_id)
            message += " I couldn't post your channel's controls, though."
        if isinstance(channel, discord.VoiceChannel):
            try:
                await post_interview_message(channel)
            except discord.HTTPException:
                log.exception("Could not post the interview message in channel %s", request.channel_id)
                message += " I couldn't post the interview timer, though."
            else:
                message += " Click **Set interview time** when you're ready to start the countdown."
        await reply(interaction, message)

    async def on_error(self, interaction: discord.Interaction, error: Exception, /) -> None:
        await report_failure(interaction, error)
