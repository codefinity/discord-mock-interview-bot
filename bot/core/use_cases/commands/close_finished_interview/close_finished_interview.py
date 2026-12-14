"""Feature 11: delete the channel once the interview is over and its wrap-up time has passed."""

from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.interview_timers import InterviewTimers
from bot.core.ports.driven.voice_platform import VoicePlatform
from bot.core.ports.driving.commands.interview import (
    CloseFinishedInterviewRequest,
    CloseFinishedInterviewUseCase,
)
from bot.core.use_cases.channel_end import end_channel


class CloseFinishedInterview(CloseFinishedInterviewUseCase):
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

    async def execute(self, request: CloseFinishedInterviewRequest) -> bool:
        # The client keeps the time; the core checks it again, in case the
        # timer changed or was forgotten meanwhile.
        timer = await self._interview_timers.get(request.channel_id)
        if timer is None or request.now < timer.closes_at:
            return False
        await self._interview_timers.remove(request.channel_id)
        if await self._repository.get_open(request.channel_id) is None:
            return False  # It ended already, for example because everyone left.
        # Deleting the channel disconnects everyone in it.
        await self._platform.delete_channel(request.channel_id)
        await end_channel(self._platform, self._repository, request.channel_id)
        return True
