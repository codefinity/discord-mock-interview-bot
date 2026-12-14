"""Feature 11: the host sets the interview time, which starts the countdown."""

from bot.core.domain.errors import InterviewAlreadyStarted, InterviewOver
from bot.core.domain.interview import start_interview
from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.interview_timers import InterviewTimers
from bot.core.ports.driving.commands.interview import SetInterviewTimeRequest, SetInterviewTimeUseCase
from bot.core.use_cases.host_access import require_host


class SetInterviewTime(SetInterviewTimeUseCase):
    def __init__(self, *, repository: ChannelRepository, interview_timers: InterviewTimers) -> None:
        self._repository = repository
        self._interview_timers = interview_timers

    async def execute(self, request: SetInterviewTimeRequest) -> None:
        channel = await require_host(self._repository, request.channel_id, request.actor_id)
        timer = start_interview(channel.channel_id, request.now, request.minutes)
        current = await self._interview_timers.get(channel.channel_id)
        if current is not None:
            # One interview per channel: add time to it, or let it close.
            raise InterviewAlreadyStarted if current.is_running(request.now) else InterviewOver
        await self._interview_timers.save(timer)
