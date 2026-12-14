"""Feature 10: the host takes the interviewer tag, or gives it to a guest, who becomes the host.

The interviewer has a crown before their name, which they lose when the tag
moves on or the channel ends.
"""

import asyncio

import pytest

from bot.core.domain.errors import (
    AlreadyInterviewer,
    CannotTargetHost,
    CannotTransferToBot,
    GuestHostsAnotherChannel,
    GuestNotInChannel,
    NotATempChannel,
    NotTheHost,
    TryAgainLater,
)
from bot.core.ports.driving.commands.host_controls import GuestActionRequest, HostActionRequest
from bot.core.use_cases.channel_end import take_crown_off
from bot.core.use_cases.commands.close_channel import CloseChannel
from bot.core.use_cases.commands.close_empty_channel import CloseEmptyChannel
from bot.core.use_cases.commands.end_deleted_channel import EndDeletedChannel
from bot.core.use_cases.commands.give_interviewer_tag import GiveInterviewerTag
from bot.core.use_cases.commands.lock_channel import LockChannel
from bot.core.use_cases.commands.reconcile import Reconcile
from bot.core.use_cases.commands.take_interviewer_tag import TakeInterviewerTag
from tests.fakes import CHANNEL_ID, GUEST_ID, GUILD_ID, HOST_ID, OTHER_GUEST_ID, open_channel

BOT_ID = 300
GUESTS_CHANNEL_ID = 601  # a channel the guest hosts


@pytest.fixture(autouse=True)
def channel(platform, repository):
    return open_channel(platform, repository, members=(HOST_ID, GUEST_ID, OTHER_GUEST_ID))


def take(platform, repository, actor_id=HOST_ID) -> bool:
    use_case = TakeInterviewerTag(platform=platform, repository=repository)
    return asyncio.run(use_case.execute(HostActionRequest(CHANNEL_ID, actor_id)))


def give(platform, repository, muted_guests, guest_id=GUEST_ID, actor_id=HOST_ID) -> bool:
    use_case = GiveInterviewerTag(platform=platform, repository=repository, muted_guests=muted_guests)
    return asyncio.run(use_case.execute(GuestActionRequest(CHANNEL_ID, actor_id, guest_id)))


def host_and_interviewer(repository) -> tuple[int, int | None]:
    channel = repository.channels[CHANNEL_ID]
    return channel.host_id, channel.interviewer_id


# --- Taking the tag -----------------------------------------------------------


def test_the_host_takes_the_tag_and_gets_a_crown(platform, repository):
    assert take(platform, repository) is True

    assert host_and_interviewer(repository) == (HOST_ID, HOST_ID)
    assert platform.has_crown(HOST_ID)


def test_a_new_channel_has_no_interviewer(repository):
    assert host_and_interviewer(repository) == (HOST_ID, None)


def test_a_guest_cannot_take_the_tag(platform, repository):
    with pytest.raises(NotTheHost):
        take(platform, repository, actor_id=GUEST_ID)
    assert host_and_interviewer(repository) == (HOST_ID, None)
    assert not platform.has_crown(GUEST_ID)


def test_the_interviewer_cannot_take_the_tag_twice(platform, repository):
    take(platform, repository)

    with pytest.raises(AlreadyInterviewer):
        take(platform, repository)
    assert platform.crowned[(GUILD_ID, HOST_ID)] == 1


def test_the_host_has_the_tag_even_when_discord_wont_show_the_crown(platform, repository):
    platform.uncrownable.add(HOST_ID)  # the server's owner, say

    assert take(platform, repository) is False

    assert host_and_interviewer(repository) == (HOST_ID, HOST_ID)


def test_the_tag_cannot_be_taken_in_a_channel_that_has_ended(platform, repository):
    repository.ended.append(CHANNEL_ID)

    with pytest.raises(NotATempChannel):
        take(platform, repository)


# --- Giving the tag to a guest ------------------------------------------------


def test_the_guest_becomes_the_interviewer_and_the_host_with_a_crown(platform, repository, muted_guests):
    assert give(platform, repository, muted_guests) is True

    assert host_and_interviewer(repository) == (GUEST_ID, GUEST_ID)
    assert platform.has_crown(GUEST_ID)


def test_the_old_host_loses_their_crown(platform, repository, muted_guests):
    take(platform, repository)

    give(platform, repository, muted_guests)

    assert not platform.has_crown(HOST_ID)
    assert platform.has_crown(GUEST_ID)


def test_only_the_new_interviewer_can_use_the_controls_afterwards(platform, repository, muted_guests):
    give(platform, repository, muted_guests)
    lock = LockChannel(platform=platform, repository=repository)

    with pytest.raises(NotTheHost):
        asyncio.run(lock.execute(HostActionRequest(CHANNEL_ID, HOST_ID)))
    asyncio.run(lock.execute(HostActionRequest(CHANNEL_ID, GUEST_ID)))


def test_the_new_interviewer_can_give_the_tag_on(platform, repository, muted_guests):
    give(platform, repository, muted_guests)

    give(platform, repository, muted_guests, guest_id=HOST_ID, actor_id=GUEST_ID)

    assert host_and_interviewer(repository) == (HOST_ID, HOST_ID)
    assert platform.has_crown(HOST_ID)
    assert not platform.has_crown(GUEST_ID)


def test_the_old_host_may_then_host_a_channel_of_their_own(platform, repository, muted_guests):
    give(platform, repository, muted_guests)

    assert asyncio.run(repository.get_open_hosted_by(HOST_ID)) is None
    assert asyncio.run(repository.get_open_hosted_by(GUEST_ID)).channel_id == CHANNEL_ID


def test_a_guest_cannot_give_the_tag(platform, repository, muted_guests):
    with pytest.raises(NotTheHost):
        give(platform, repository, muted_guests, guest_id=OTHER_GUEST_ID, actor_id=GUEST_ID)
    assert host_and_interviewer(repository) == (HOST_ID, None)


def test_the_host_cannot_give_the_tag_to_themselves(platform, repository, muted_guests):
    # They take it with Take interviewer tag instead.
    with pytest.raises(CannotTargetHost):
        give(platform, repository, muted_guests, guest_id=HOST_ID)


def test_refuses_a_member_who_is_not_in_the_channel(platform, repository, muted_guests):
    platform.voice.pop(GUEST_ID)

    with pytest.raises(GuestNotInChannel):
        give(platform, repository, muted_guests)
    assert host_and_interviewer(repository) == (HOST_ID, None)


def test_refuses_a_bot(platform, repository, muted_guests):
    platform.voice[BOT_ID] = CHANNEL_ID
    platform.bots.add(BOT_ID)

    with pytest.raises(CannotTransferToBot):
        give(platform, repository, muted_guests, guest_id=BOT_ID)
    assert host_and_interviewer(repository) == (HOST_ID, None)
    assert not platform.has_crown(BOT_ID)


def test_refuses_a_guest_who_hosts_another_channel_with_people_in_it(platform, repository, muted_guests):
    # The guest came over to this channel; someone stayed in theirs.
    open_channel(platform, repository, channel_id=GUESTS_CHANNEL_ID, host_id=GUEST_ID, members=(202,))

    with pytest.raises(GuestHostsAnotherChannel) as refusal:
        give(platform, repository, muted_guests)
    assert refusal.value.channel_id == GUESTS_CHANNEL_ID
    assert host_and_interviewer(repository) == (HOST_ID, None)


def test_closes_an_empty_channel_the_guest_hosts_and_gives_the_tag(platform, repository, muted_guests):
    open_channel(
        platform, repository, channel_id=GUESTS_CHANNEL_ID, host_id=GUEST_ID, members=(), interviewer=True
    )

    give(platform, repository, muted_guests)

    assert platform.deleted == [GUESTS_CHANNEL_ID]
    assert repository.ended == [GUESTS_CHANNEL_ID]
    assert host_and_interviewer(repository) == (GUEST_ID, GUEST_ID)
    assert platform.has_crown(GUEST_ID)


def test_a_locked_channel_lets_the_new_interviewer_rejoin_instead_of_the_old_host(
    platform, repository, muted_guests
):
    platform.channels[CHANNEL_ID].update(locked=True, lock_host_id=HOST_ID)

    give(platform, repository, muted_guests)

    assert platform.channels[CHANNEL_ID]["lock_host_id"] == GUEST_ID


def test_when_discord_refuses_to_change_the_lock_nothing_changes(platform, repository, muted_guests):
    take(platform, repository)
    platform.rate_limited = True

    with pytest.raises(TryAgainLater):
        give(platform, repository, muted_guests)
    assert host_and_interviewer(repository) == (HOST_ID, HOST_ID)
    assert platform.has_crown(HOST_ID)
    assert not platform.has_crown(GUEST_ID)


def test_lifts_a_mute_the_old_host_put_on_the_new_interviewer(platform, repository, muted_guests):
    platform.server_muted.add(GUEST_ID)
    muted_guests.channels[GUEST_ID] = CHANNEL_ID

    give(platform, repository, muted_guests)

    assert GUEST_ID not in platform.server_muted
    assert GUEST_ID not in muted_guests.channels


def test_leaves_a_moderators_mute_on_the_new_interviewer(platform, repository, muted_guests):
    platform.server_muted.add(GUEST_ID)  # not muted by the bot

    give(platform, repository, muted_guests)

    assert GUEST_ID in platform.server_muted


def test_the_guest_has_the_tag_even_when_discord_wont_show_the_crown(platform, repository, muted_guests):
    platform.uncrownable.add(GUEST_ID)

    assert give(platform, repository, muted_guests) is False

    assert host_and_interviewer(repository) == (GUEST_ID, GUEST_ID)


def test_the_tag_cannot_be_given_in_a_channel_that_has_ended(platform, repository, muted_guests):
    repository.ended.append(CHANNEL_ID)

    with pytest.raises(NotATempChannel):
        give(platform, repository, muted_guests)


# --- The crown comes off when the channel ends ----------------------------------


def test_the_interviewer_loses_the_crown_when_everyone_has_left(platform, repository):
    take(platform, repository)
    platform.voice.clear()

    asyncio.run(CloseEmptyChannel(platform=platform, repository=repository).execute(CHANNEL_ID))

    assert repository.ended == [CHANNEL_ID]
    assert not platform.has_crown(HOST_ID)


def test_the_interviewer_keeps_the_crown_while_anyone_is_in_the_channel(platform, repository):
    take(platform, repository)
    platform.voice.pop(HOST_ID)  # the interviewer stepped out; candidates stayed

    asyncio.run(CloseEmptyChannel(platform=platform, repository=repository).execute(CHANNEL_ID))

    assert platform.has_crown(HOST_ID)


def test_the_interviewer_loses_the_crown_when_an_admin_deletes_the_channel(
    platform, repository, interview_timers
):
    take(platform, repository)
    del platform.channels[CHANNEL_ID]

    end_deleted = EndDeletedChannel(platform=platform, repository=repository, interview_timers=interview_timers)
    asyncio.run(end_deleted.execute(CHANNEL_ID))

    assert repository.ended == [CHANNEL_ID]
    assert not platform.has_crown(HOST_ID)


def test_the_interviewer_loses_the_crown_when_the_host_deletes_the_channel(platform, repository):
    take(platform, repository)

    asyncio.run(CloseChannel(platform=platform, repository=repository).execute(HostActionRequest(CHANNEL_ID, HOST_ID)))

    assert not platform.has_crown(HOST_ID)


def test_reconcile_takes_the_crown_off_the_interviewers_of_channels_that_emptied_while_offline(
    platform, repository
):
    take(platform, repository)
    platform.voice.clear()

    close_empty = CloseEmptyChannel(platform=platform, repository=repository)
    asyncio.run(Reconcile(repository=repository, close_empty_channel=close_empty).execute())

    assert not platform.has_crown(HOST_ID)


def test_a_crown_stays_while_its_member_interviews_in_another_channel_of_the_server(platform, repository):
    repository.channels.clear()
    open_channel(platform, repository, channel_id=GUESTS_CHANNEL_ID, host_id=GUEST_ID, interviewer=True)

    asyncio.run(take_crown_off(platform, repository, guild_id=GUILD_ID, member_id=GUEST_ID))

    assert platform.has_crown(GUEST_ID)


def test_a_crown_in_another_server_comes_off(platform, repository):
    repository.channels.clear()
    open_channel(platform, repository, channel_id=GUESTS_CHANNEL_ID, host_id=GUEST_ID, interviewer=True)
    platform.crowned[(2, GUEST_ID)] = 1  # crowned in server 2 for a channel that has ended

    asyncio.run(take_crown_off(platform, repository, guild_id=2, member_id=GUEST_ID))

    assert not platform.has_crown(GUEST_ID, guild_id=2)
    assert platform.has_crown(GUEST_ID)
