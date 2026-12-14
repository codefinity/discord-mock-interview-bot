"""Feature 2: record the end of a temporary channel that was deleted, for example by an admin."""

from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.interview_timers import InterviewTimers
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.housekeeping import EndDeletedChannelUseCase
from bot.core.use_cases.channel_end import end_channel


class EndDeletedChannel(EndDeletedChannelUseCase):
    def __init__(
        self,
        *,
        platform: VoicePlatform,
        repository: ChannelRepository,
        interview_timers: InterviewTimers,
    ) -> None:
        self._platform = platform
        self._repository = repository
        self._interview_timers = interview_timers

    async def execute(self, channel_id: int) -> None:
        # end_channel does nothing for channels the bot did not create or that
        # have already ended, such as one the bot deleted itself a moment ago.
        await end_channel(self._platform, self._repository, channel_id)
        # Nobody can come back to the channel, so its interview is over too.
        await self._interview_timers.remove(channel_id)
