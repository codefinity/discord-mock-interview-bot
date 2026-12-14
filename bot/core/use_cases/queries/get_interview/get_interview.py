"""Features 10 and 11: a channel's interviewer and interview timer, as the UI shows them."""

from bot.core.ports.driven.channel_repository import ChannelRepository
from bot.core.ports.driven.interview_timers import InterviewTimers
from bot.core.ports.driving.queries.interview import (
    GetInterviewRequest,
    GetInterviewUseCase,
    Interview,
    InterviewTimes,
)


class GetInterview(GetInterviewUseCase):
    def __init__(self, *, repository: ChannelRepository, interview_timers: InterviewTimers) -> None:
        self._repository = repository
        self._interview_timers = interview_timers

    async def execute(self, request: GetInterviewRequest) -> Interview | None:
        channel = await self._repository.get_open(request.channel_id)
        if channel is None:
            return None
        timer = await self._interview_timers.get(channel.channel_id)
        times = (
            InterviewTimes(
                started_at=timer.started_at,
                ends_at=timer.ends_at,
                closes_at=timer.closes_at,
                most_minutes_to_add=timer.most_minutes_to_add,
            )
            if timer is not None
            else None
        )
        return Interview(
            channel_id=channel.channel_id,
            host_id=channel.host_id,
            interviewer_id=channel.interviewer_id,
            times=times,
        )
