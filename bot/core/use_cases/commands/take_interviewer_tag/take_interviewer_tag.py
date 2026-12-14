"""Feature 10: the host takes the interviewer tag, and gets a crown before their name."""

from bot.core.domain.errors import AlreadyInterviewer
from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.host_controls import HostActionRequest, TakeInterviewerTagUseCase
from bot.core.use_cases.host_access import require_host


class TakeInterviewerTag(TakeInterviewerTagUseCase):
    def __init__(self, *, platform: VoicePlatform, repository: ChannelRepository) -> None:
        self._platform = platform
        self._repository = repository

    async def execute(self, request: HostActionRequest) -> bool:
        channel = await require_host(self._repository, request.channel_id, request.actor_id)
        if channel.interviewer_id == request.actor_id:
            raise AlreadyInterviewer
        await self._repository.set_interviewer(channel.channel_id, request.actor_id)
        # The tag is theirs even if Discord does not let the bot show the crown.
        return await self._platform.add_crown(guild_id=channel.guild_id, member_id=request.actor_id)
