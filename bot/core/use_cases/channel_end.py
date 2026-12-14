"""Recording a channel's end, shared by every use case that ends one, and taking the interviewer's crown off."""

from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.voice_platform import VoicePlatform


async def end_channel(platform: VoicePlatform, repository: ChannelRepository, channel_id: int) -> None:
    """Record that the channel ended now, and take the crown off its interviewer, if it has one.

    Does nothing if the channel has ended already or the bot did not create it.
    """
    channel = await repository.get_open(channel_id)
    await repository.end(channel_id)
    if channel is not None and channel.interviewer_id is not None:
        await take_crown_off(platform, repository, guild_id=channel.guild_id, member_id=channel.interviewer_id)


async def take_crown_off(
    platform: VoicePlatform, repository: ChannelRepository, *, guild_id: int, member_id: int
) -> None:
    """Take the crown off a member who is no longer an interviewer.

    A crown is part of the member's name in the whole server, so it stays if
    they are the interviewer of another open channel in that server.
    """
    hosted = await repository.get_open_hosted_by(member_id)
    if hosted is not None and hosted.guild_id == guild_id and hosted.interviewer_id == member_id:
        return
    await platform.remove_crown(guild_id=guild_id, member_id=member_id)
