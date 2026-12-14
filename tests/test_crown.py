"""How DiscordVoicePlatform shows the interviewer's crown (feature 10): in their server nickname."""

import asyncio
from types import SimpleNamespace

import discord
import pytest

from bot.adapters.driven.discord.voice_platform import DiscordVoicePlatform

GUILD_ID = 1
OWNER_ID = 5
MEMBER_ID = 10
BOT_ROLE, MEMBER_ROLE, ADMIN_ROLE = 50, 10, 90  # role positions: higher is above


class Member:
    """A member, with the parts of discord.Member the crown uses."""

    def __init__(self, member_id=MEMBER_ID, *, nick=None, name="nikhil_p", global_name="Nikhil", top_role=MEMBER_ROLE):
        self.id = member_id
        self.nick = nick
        self.name = name
        self.global_name = global_name
        self.top_role = top_role
        self.edits: list[str | None] = []
        self.refuse: Exception | None = None

    @property
    def display_name(self) -> str:
        return self.nick or self.global_name or self.name

    async def edit(self, *, nick, reason):
        if self.refuse is not None:
            raise self.refuse
        self.edits.append(nick)
        self.nick = nick


class Guild:
    def __init__(self, *members: Member, in_voice=True, manage_nicknames=True) -> None:
        self.id = GUILD_ID
        self.owner_id = OWNER_ID
        self.me = SimpleNamespace(
            guild_permissions=SimpleNamespace(manage_nicknames=manage_nicknames), top_role=BOT_ROLE
        )
        self._members = {member.id: member for member in members}
        self._in_voice = in_voice  # discord.py only caches members who are in voice
        self.fetched: list[int] = []

    def get_member(self, member_id):
        return self._members.get(member_id) if self._in_voice else None

    async def fetch_member(self, member_id):
        self.fetched.append(member_id)
        if member_id not in self._members:
            raise discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "Unknown Member")
        return self._members[member_id]


def platform_for(guild: Guild) -> DiscordVoicePlatform:
    client = SimpleNamespace(get_guild=lambda guild_id: guild if guild_id == GUILD_ID else None)
    return DiscordVoicePlatform(client)  # type: ignore[arg-type]


def add(platform: DiscordVoicePlatform, member_id=MEMBER_ID) -> bool:
    return asyncio.run(platform.add_crown(guild_id=GUILD_ID, member_id=member_id))


def remove(platform: DiscordVoicePlatform, member_id=MEMBER_ID) -> None:
    asyncio.run(platform.remove_crown(guild_id=GUILD_ID, member_id=member_id))


def test_crowns_a_member_without_a_nickname_and_gives_them_none_back():
    member = Member()
    platform = platform_for(Guild(member))

    assert add(platform) is True
    assert member.nick == "👑 Nikhil"

    remove(platform)
    assert member.nick is None


def test_crowns_a_member_with_a_nickname_and_gives_it_back():
    member = Member(nick="Nik the interviewer")
    platform = platform_for(Guild(member))

    add(platform)
    assert member.nick == "👑 Nik the interviewer"

    remove(platform)
    assert member.nick == "Nik the interviewer"


def test_crowning_twice_renames_once_and_still_gives_the_first_name_back():
    member = Member(nick="Nik")
    platform = platform_for(Guild(member))

    add(platform)
    assert add(platform) is True

    assert member.edits == ["👑 Nik"]
    remove(platform)
    assert member.nick == "Nik"


def test_a_member_who_chose_a_crown_gets_their_own_name_back():
    member = Member(nick="👑King")
    platform = platform_for(Guild(member))

    add(platform)
    assert member.nick == "👑 King"

    remove(platform)
    assert member.nick == "👑King"


def test_fetches_a_member_who_is_not_in_voice():
    member = Member()
    guild = Guild(member, in_voice=False)

    assert add(platform_for(guild)) is True
    assert guild.fetched == [MEMBER_ID]


def test_cannot_crown_a_member_who_left_the_server():
    assert add(platform_for(Guild())) is False


def test_cannot_crown_the_servers_owner():
    owner = Member(OWNER_ID)

    assert add(platform_for(Guild(owner)), member_id=OWNER_ID) is False
    assert owner.edits == []


@pytest.mark.parametrize("top_role", [BOT_ROLE, ADMIN_ROLE])
def test_cannot_crown_a_member_whose_highest_role_is_not_below_the_bots(top_role):
    member = Member(top_role=top_role)

    assert add(platform_for(Guild(member))) is False
    assert member.edits == []


def test_cannot_crown_anyone_without_manage_nicknames():
    member = Member()

    assert add(platform_for(Guild(member, manage_nicknames=False))) is False
    assert member.edits == []


def test_a_refused_crown_is_not_taken_off_later():
    member = Member(nick="Nik")
    member.refuse = discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Missing Permissions")
    platform = platform_for(Guild(member))

    assert add(platform) is False

    member.refuse = None
    remove(platform)
    assert member.nick == "Nik" and member.edits == []


def test_leaves_alone_a_member_who_changed_their_name_since():
    member = Member()
    platform = platform_for(Guild(member))
    add(platform)
    member.nick = "Something else"

    remove(platform)

    assert member.nick == "Something else"


def test_a_failure_to_take_the_crown_off_is_not_raised():
    member = Member()
    platform = platform_for(Guild(member))
    add(platform)
    member.refuse = discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Missing Permissions")

    remove(platform)  # does not raise

    assert member.nick == "👑 Nikhil"


# After a restart, the bot no longer knows the name it replaced.


def test_after_a_restart_a_crown_over_the_members_own_name_leaves_no_nickname():
    member = Member(nick="👑 Nikhil")

    remove(platform_for(Guild(member)))

    assert member.nick is None


def test_after_a_restart_a_crown_over_a_nickname_leaves_the_nickname():
    member = Member(nick="👑 Nik the interviewer")

    remove(platform_for(Guild(member)))

    assert member.nick == "Nik the interviewer"


def test_after_a_restart_a_name_without_a_crown_is_left_alone():
    member = Member(nick="Nik")

    remove(platform_for(Guild(member)))

    assert member.edits == []
