"""The popups for naming the channel (feature 1e) and setting the limit (feature 4), and the control panel."""

import asyncio
from collections.abc import Callable

import discord

from bot.adapters.driving.discord.ui.create_channel import NameAndLimitModal, NamingPromptView
from bot.adapters.driving.discord.ui.host_controls import HostControlsView, UserLimitModal


def build[T](make: Callable[[], T]) -> T:
    async def run() -> T:
        return make()  # discord.py needs a running event loop for this

    return asyncio.run(run())


def chosen(select: discord.ui.Select) -> list[str]:
    return [option.value for option in select.options if option.default]


def label_texts(modal: discord.ui.Modal) -> list[str]:
    return [item.text for item in modal.children if isinstance(item, discord.ui.Label)]


def test_offers_a_user_limit_from_2_to_6_with_2_chosen():
    # The interviewer and up to 5 candidates (the user's request).
    select = build(NameAndLimitModal).user_limit

    assert [option.value for option in select.options] == ["2", "3", "4", "5", "6"]
    assert chosen(select) == ["2"]
    assert select.required
    assert (select.min_values, select.max_values) == (1, 1)


def test_each_user_limit_says_how_many_candidates_it_makes_room_for():
    labels = [option.label for option in build(NameAndLimitModal).user_limit.options]

    assert labels[0] == "2 people: interviewer + 1 candidate"
    assert labels[-1] == "6 people: interviewer + 5 candidates"


def test_set_limit_offers_2_to_6_with_the_current_limit_chosen():
    select = build(lambda: UserLimitModal(current_limit=4)).user_limit

    assert [option.value for option in select.options] == ["2", "3", "4", "5", "6"]
    assert chosen(select) == ["4"]
    assert select.required


def test_set_limit_chooses_nothing_when_the_current_limit_is_outside_2_to_6():
    # For example, an admin set the limit in Discord.
    assert chosen(build(lambda: UserLimitModal(current_limit=10)).user_limit) == []


def test_the_naming_popup_asks_for_the_name_then_the_user_limit_and_no_topic():
    assert label_texts(build(NameAndLimitModal)) == ["Channel name", "User limit"]


def panel_rows() -> list[list[str]]:
    buttons = [item for item in build(HostControlsView).children if isinstance(item, discord.ui.Button)]
    rows = sorted({button.row for button in buttons})
    return [[button.label for button in buttons if button.row == row] for row in rows]


def test_the_interviewer_tag_buttons_are_on_their_own_row_last():
    assert panel_rows() == [
        ["Rename", "Set limit", "Lock", "Unlock"],
        ["Kick", "Mute", "Unmute"],
        ["Take interviewer tag", "Give interviewer tag"],
    ]


def test_the_panel_has_no_button_to_end_the_channel_or_transfer_it():
    # Once named, the channel ends with the interview; the tag replaces Transfer Ownership.
    labels = [label for row in panel_rows() for label in row]

    assert "Delete channel" not in labels
    assert "Transfer Ownership" not in labels


def test_the_naming_prompt_can_delete_the_channel():
    labels = [item.label for item in build(NamingPromptView).children if isinstance(item, discord.ui.Button)]

    assert labels == ["Change name and limit", "Delete channel"]
