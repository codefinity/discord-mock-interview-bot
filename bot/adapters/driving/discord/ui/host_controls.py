"""Discord UI for features 3 to 10: the host's control panel, and the popups and lists it opens.

The panel is posted in the new channel's text chat. Its buttons have fixed
custom IDs, and the channel they act on is the channel the panel is in.
Feature 10 is the interviewer tag: the host takes it, or gives it to a guest,
who becomes the host; either way the interviewer gets a crown before their
name (the user's request).
"""

import logging
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any, cast

import discord

from bot.adapters.driving.discord.ui.messages import (
    client_of,
    explain,
    refuse,
    reply,
    report_failure,
)
from bot.adapters.driving.discord.use_cases import UseCases
from bot.core.domain.errors import DomainError, InvalidUserLimit
from bot.core.domain.interview import CROWN
from bot.core.domain.temp_channel import (
    MAX_CANDIDATES,
    NAME_MAX_LENGTH,
    ROOM_ICON,
    USER_LIMIT_MAX,
    USER_LIMIT_MIN,
)
from bot.core.ports.driving.commands.host_controls import (
    GiveInterviewerTagUseCase,
    GuestActionRequest,
    HostActionRequest,
    KickGuestUseCase,
    MuteGuestUseCase,
    RenameChannelRequest,
    SetUserLimitRequest,
    UnmuteGuestUseCase,
)
from bot.core.ports.driving.queries.host_controls import (
    GetHostedChannelRequest,
    Guest,
    GuestAction,
    HostedChannel,
    ListGuestsRequest,
)

log = logging.getLogger(__name__)

# A Discord select menu can list at most 25 options.
MAX_LISTED_GUESTS = 25


# Added to the reply when Discord does not let the bot put the crown in a name.
NOT_CROWNED = (
    f" I couldn't put {CROWN} before the name, though: Discord doesn't let me change the name "
    "of the server's owner, or of anyone whose highest role is above mine."
)


def control_panel_embed(host_mention: str, *, interviewer: bool = False) -> discord.Embed:
    """The text of the control panel, naming the channel's host, and saying whether they are the interviewer."""
    if interviewer:
        description = (
            f"{CROWN} {host_mention} is the interviewer and hosts this channel. "
            "Only they can use these buttons."
        )
    else:
        description = (
            f"{host_mention} hosts this channel. Only they can use these buttons.\n"
            "Click **Take interviewer tag** if you're the interviewer, or **Give interviewer tag** "
            "to make a guest the interviewer: they then host the channel."
        )
    return discord.Embed(title="Channel controls", description=description, colour=discord.Colour.blurple())


async def post_control_panel(channel: discord.VoiceChannel, host: discord.abc.User) -> None:
    """Post the control panel in the channel's text chat."""
    view = HostControlsView()
    await channel.send(
        embed=control_panel_embed(host.mention),
        view=view,
        allowed_mentions=discord.AllowedMentions.none(),
    )
    # The HostControlsView registered in setup_hook handles clicks on every
    # panel, including panels posted before a restart. Stop this copy so
    # discord.py does not keep a view in memory for every panel ever posted.
    view.stop()


class HostControlsView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    # Discord shows each button's emoji before its label.
    @discord.ui.button(label="Rename", emoji="\u270f\ufe0f", custom_id="tempvoice:rename", row=0)  # ✏️
    async def rename(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        channel = await hosted_channel(interaction)
        if channel is not None:
            await interaction.response.send_modal(RenameModal(channel.name))

    @discord.ui.button(label="Set limit", emoji="\N{BUSTS IN SILHOUETTE}", custom_id="tempvoice:limit", row=0)
    async def set_limit(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        channel = await hosted_channel(interaction)
        if channel is not None:
            await interaction.response.send_modal(UserLimitModal(channel.user_limit))

    @discord.ui.button(label="Lock", emoji="\N{LOCK}", custom_id="tempvoice:lock", row=0)
    async def lock(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await _set_locked(interaction, locked=True)

    @discord.ui.button(label="Unlock", emoji="\N{OPEN LOCK}", custom_id="tempvoice:unlock", row=0)
    async def unlock(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await _set_locked(interaction, locked=False)

    @discord.ui.button(
        label="Kick",
        emoji="\N{WOMANS BOOTS}",
        style=discord.ButtonStyle.danger,
        custom_id="tempvoice:kick",
        row=1,
    )
    async def kick(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await _pick_guest(interaction, KICK)

    @discord.ui.button(
        label="Mute", emoji="\N{SPEAKER WITH CANCELLATION STROKE}", custom_id="tempvoice:mute", row=1
    )
    async def mute(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await _pick_guest(interaction, MUTE)

    @discord.ui.button(
        label="Unmute", emoji="\N{SPEAKER WITH THREE SOUND WAVES}", custom_id="tempvoice:unmute", row=1
    )
    async def unmute(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await _pick_guest(interaction, UNMUTE)

    @discord.ui.button(
        label="Take interviewer tag",
        emoji="\N{CROWN}",
        style=discord.ButtonStyle.success,
        custom_id="tempvoice:interviewer:take",
        row=2,
    )
    async def take_interviewer_tag(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await _take_interviewer_tag(interaction)

    @discord.ui.button(
        label="Give interviewer tag",
        emoji="\N{CROWN}",
        style=discord.ButtonStyle.primary,
        custom_id="tempvoice:interviewer:give",
        row=2,
    )
    async def give_interviewer_tag(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await _pick_guest(interaction, INTERVIEWER)

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item[Any], /
    ) -> None:
        await report_failure(interaction, error)


def _host_request(interaction: discord.Interaction) -> HostActionRequest:
    return HostActionRequest(channel_id=cast(int, interaction.channel_id), actor_id=interaction.user.id)


async def hosted_channel(interaction: discord.Interaction) -> HostedChannel | None:
    """Return the channel to fill in a popup, or refuse a member who is not the host."""
    request = GetHostedChannelRequest(
        channel_id=cast(int, interaction.channel_id), actor_id=interaction.user.id
    )
    try:
        return await client_of(interaction).use_cases.get_hosted_channel.execute(request)
    except DomainError as error:
        await refuse(interaction, error)
        return None


async def end_channel(interaction: discord.Interaction) -> None:
    """Delete the channel if the member is its host, for the naming prompt's Delete channel button.

    The control panel has no such button: once named, the channel ends when
    the interview is over, or when everyone has left.
    """
    # Acknowledge the click without a visible reply: deleting the channel
    # deletes its text chat, the clicked message included, so the bot only
    # replies if it refuses.
    await interaction.response.defer()
    try:
        await client_of(interaction).use_cases.close_channel.execute(_host_request(interaction))
    except DomainError as error:
        await refuse(interaction, error)


# --- Features 6 and 7: lock and unlock ----------------------------------------


async def _set_locked(interaction: discord.Interaction, *, locked: bool) -> None:
    await interaction.response.defer(ephemeral=True, thinking=True)
    use_cases = client_of(interaction).use_cases
    use_case = use_cases.lock_channel if locked else use_cases.unlock_channel
    try:
        await use_case.execute(_host_request(interaction))
    except DomainError as error:
        await refuse(interaction, error)
        return
    if locked:
        await reply(interaction, "Locked. Nobody new can join except you; everyone here can stay.")
    else:
        await reply(interaction, "Unlocked. Anyone who could join before can join again.")


# --- Feature 3: rename --------------------------------------------------------


class RenameModal(discord.ui.Modal, title="Rename your channel"):
    def __init__(self, current_name: str) -> None:
        super().__init__()
        self.new_name: discord.ui.TextInput = discord.ui.TextInput(
            default=current_name[:NAME_MAX_LENGTH], min_length=1, max_length=NAME_MAX_LENGTH
        )
        self.add_item(
            discord.ui.Label(
                text="New name",
                description=f"The bot puts {ROOM_ICON} in front of it.",
                component=self.new_name,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        request = RenameChannelRequest(
            channel_id=cast(int, interaction.channel_id),
            actor_id=interaction.user.id,
            name=self.new_name.value,
        )
        try:
            name = await client_of(interaction).use_cases.rename_channel.execute(request)
        except DomainError as error:
            await refuse(interaction, error)
            return
        await reply(interaction, f"Renamed the channel to **{discord.utils.escape_markdown(name)}**.")

    async def on_error(self, interaction: discord.Interaction, error: Exception, /) -> None:
        await report_failure(interaction, error)


# --- Feature 4: user limit ----------------------------------------------------


def number_select(
    numbers: Iterable[int], chosen: int, label: Callable[[int], str] = str
) -> discord.ui.Select:
    """A required choice of whole numbers, with the chosen one selected to start with, if it is one of them.

    Each option shows label(number); its value is the number.
    """
    return discord.ui.Select(
        options=[
            discord.SelectOption(label=label(number), value=str(number), default=number == chosen)
            for number in numbers
        ],
        required=True,
    )


def people_label(user_limit: int) -> str:
    """A user limit as the interviewer and candidates it makes room for, such as "3 people: interviewer + 2 candidates"."""
    candidates = user_limit - 1
    return f"{user_limit} people: interviewer + {candidates} candidate" + ("s" if candidates != 1 else "")


def user_limit_select(chosen: int) -> discord.ui.Select:
    """A required choice of USER_LIMIT_MIN to USER_LIMIT_MAX people, for the naming and Set limit popups.

    The chosen limit is selected to start with. If it is not one of the
    choices, for example because an admin changed the limit in Discord,
    none is, and the host must pick one.
    """
    return number_select(range(USER_LIMIT_MIN, USER_LIMIT_MAX + 1), chosen, label=people_label)


def chosen_number(select: discord.ui.Select) -> int | None:
    """The number the host picked in a number_select, or None if Discord sent something that is not one number.

    The select is required, so Discord sends exactly one of its values. The
    use cases check the range themselves.
    """
    choices = select.values
    if len(choices) != 1 or not choices[0].isdecimal():
        return None
    return int(choices[0])


class UserLimitModal(discord.ui.Modal, title="Set the user limit"):
    def __init__(self, current_limit: int) -> None:
        super().__init__()
        self.user_limit = user_limit_select(chosen=current_limit)
        self.add_item(
            discord.ui.Label(
                text="Maximum number of people",
                description=f"The interviewer and up to {MAX_CANDIDATES} candidates.",
                component=self.user_limit,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        user_limit = chosen_number(self.user_limit)
        if user_limit is None:
            await refuse(interaction, InvalidUserLimit())
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        request = SetUserLimitRequest(
            channel_id=cast(int, interaction.channel_id),
            actor_id=interaction.user.id,
            user_limit=user_limit,
        )
        try:
            await client_of(interaction).use_cases.set_user_limit.execute(request)
        except DomainError as error:
            await refuse(interaction, error)
            return
        await reply(interaction, f"Set the user limit to {request.user_limit}.")

    async def on_error(self, interaction: discord.Interaction, error: Exception, /) -> None:
        await report_failure(interaction, error)


# --- Feature 10: the interviewer tag ----------------------------------------


async def _take_interviewer_tag(interaction: discord.Interaction) -> None:
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        crowned = await client_of(interaction).use_cases.take_interviewer_tag.execute(_host_request(interaction))
    except DomainError as error:
        await refuse(interaction, error)
        return
    await reply(interaction, f"You're the interviewer now. {CROWN}" + ("" if crowned else NOT_CROWNED))
    await _announce_interviewer(interaction, interaction.message, interaction.user.id)


async def _announce_interviewer(
    interaction: discord.Interaction, panel: discord.Message | None, interviewer_id: int
) -> None:
    """Show the interviewer on the control panel, and tell the channel.

    If the host gave the tag to a guest, the message pings the new
    interviewer, who now hosts the channel. A failure is only logged: the
    interviewer already has the tag.
    """
    interviewer = f"<@{interviewer_id}>"
    if panel is not None:
        try:
            await panel.edit(embed=control_panel_embed(interviewer, interviewer=True))
        except discord.HTTPException:
            log.warning("Could not show the interviewer on the control panel %s", panel.id, exc_info=True)
    channel = interaction.client.get_channel(cast(int, interaction.channel_id))
    if not isinstance(channel, discord.VoiceChannel):
        return
    if interviewer_id == interaction.user.id:
        text = f"{CROWN} {interviewer} is the interviewer."
    else:
        text = (
            f"{CROWN} {interaction.user.mention} gave the interviewer tag to {interviewer}, "
            "who now hosts this channel and can use the controls."
        )
    try:
        await channel.send(
            text,
            allowed_mentions=discord.AllowedMentions(
                users=[discord.Object(id=interviewer_id)] if interviewer_id != interaction.user.id else False
            ),
        )
    except discord.HTTPException:
        log.warning("Could not announce the interviewer in channel %s", channel.id, exc_info=True)


# --- Features 5, 8, 9 and 10: kick, mute, unmute and give the interviewer tag -


GuestUseCase = KickGuestUseCase | MuteGuestUseCase | UnmuteGuestUseCase | GiveInterviewerTagUseCase

# Runs once the use case has succeeded, with the interaction, the control panel
# the host clicked (if Discord sent it) and the guest's ID.
FollowUp = Callable[[discord.Interaction, discord.Message | None, int], Awaitable[None]]


@dataclass(frozen=True)
class GuestControl:
    """A button that lists guests and acts on the one the host picks."""

    action: GuestAction  # which guests the ListGuests query returns
    verb: str
    done: str  # {guest} is replaced with a mention of the guest
    use_case: Callable[[UseCases], GuestUseCase]
    follow_up: FollowUp | None = None


KICK = GuestControl(
    action=GuestAction.KICK,
    verb="kick",
    done="Kicked {guest}.",
    use_case=lambda use_cases: use_cases.kick_guest,
)
MUTE = GuestControl(
    action=GuestAction.MUTE,
    verb="mute",
    done="Muted {guest}. The mute is lifted when they leave this channel.",
    use_case=lambda use_cases: use_cases.mute_guest,
)
UNMUTE = GuestControl(
    action=GuestAction.UNMUTE,
    verb="unmute",
    done="Unmuted {guest}.",
    use_case=lambda use_cases: use_cases.unmute_guest,
)
INTERVIEWER = GuestControl(
    action=GuestAction.INTERVIEWER,
    verb="make the interviewer",
    done=f"{{guest}} is now the interviewer {CROWN} and hosts this channel. Only they can use the controls.",
    use_case=lambda use_cases: use_cases.give_interviewer_tag,
    follow_up=_announce_interviewer,
)


async def _pick_guest(interaction: discord.Interaction, control: GuestControl) -> None:
    request = ListGuestsRequest(
        channel_id=cast(int, interaction.channel_id),
        actor_id=interaction.user.id,
        action=control.action,
    )
    try:
        guests = await client_of(interaction).use_cases.list_guests.execute(request)
    except DomainError as error:
        await refuse(interaction, error)
        return
    if not guests:
        await reply(interaction, f"There's nobody in this channel you can {control.verb}.")
        return
    await interaction.response.send_message(
        f"Who do you want to {control.verb}?",
        view=GuestPicker(control, guests, panel=interaction.message),
        ephemeral=True,
    )


class GuestPicker(discord.ui.View):
    """A list of guests, shown only to the host, to choose who to kick, mute, unmute or make the interviewer."""

    def __init__(
        self, control: GuestControl, guests: list[Guest], *, panel: discord.Message | None = None
    ) -> None:
        super().__init__(timeout=120)
        self._control = control
        self._panel = panel  # the control panel whose button opened this list
        placeholder = f"Choose who to {control.verb}"
        if len(guests) <= MAX_LISTED_GUESTS:
            self._select: discord.ui.Select | discord.ui.UserSelect = discord.ui.Select(
                placeholder=placeholder,
                options=[
                    discord.SelectOption(label=guest.display_name[:100], value=str(guest.member_id))
                    for guest in guests
                ],
            )
        else:
            # Too many to list: let the host search members instead.
            self._select = discord.ui.UserSelect(placeholder=placeholder)
        self._select.callback = self._chosen
        self.add_item(self._select)

    async def _chosen(self, interaction: discord.Interaction) -> None:
        [choice] = self._select.values
        guest_id = int(choice) if isinstance(choice, str) else choice.id
        await interaction.response.defer()
        request = GuestActionRequest(
            channel_id=cast(int, interaction.channel_id),
            actor_id=interaction.user.id,
            guest_id=guest_id,
        )
        try:
            result = await self._control.use_case(client_of(interaction).use_cases).execute(request)
        except DomainError as error:
            message = explain(error)
            succeeded = False
        else:
            message = self._control.done.format(guest=f"<@{guest_id}>")
            if result is False:  # GiveInterviewerTag could not show the crown.
                message += NOT_CROWNED
            succeeded = True
        await interaction.edit_original_response(
            content=message, view=None, allowed_mentions=discord.AllowedMentions.none()
        )
        self.stop()
        if succeeded and self._control.follow_up is not None:
            await self._control.follow_up(interaction, self._panel, guest_id)

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item[Any], /
    ) -> None:
        await report_failure(interaction, error)
