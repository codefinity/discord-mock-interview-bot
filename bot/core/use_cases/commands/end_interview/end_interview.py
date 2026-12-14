"""Feature 11: the host ends the interview early. The channel is deleted WRAP_UP_TIME later."""

from bot.core.domain.errors import InterviewOver, NoInterviewTimer
from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.interview_timers import InterviewTimers
from bot.core.ports.driving.commands.interview import EndInterviewRequest, EndInterviewUseCase
from bot.core.use_cases.host_access import require_host


class EndInterview(EndInterviewUseCase):
    def __init__(self, *, repository: ChannelRepository, interview_timers: InterviewTimers) -> None:
        self._repository = repository
        self._interview_timers = interview_timers

    async def execute(self, request: EndInterviewRequest) -> None:
        channel = await require_host(self._repository, request.channel_id, request.actor_id)
        timer = await self._interview_timers.get(channel.channel_id)
        if timer is None:
            raise NoInterviewTimer
        if not timer.is_running(request.now):
            raise InterviewOver
        await self._interview_timers.save(timer.ended(request.now))
