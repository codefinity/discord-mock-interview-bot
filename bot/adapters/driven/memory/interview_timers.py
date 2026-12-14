"""Remembers each channel's interview timer in memory only (driven adapter for the InterviewTimers port).

The cost: if the bot restarts, it forgets every timer. The channels are then
kept until everyone leaves, unless their host sets the interview time again.
"""

from bot.core.domain.interview import InterviewTimer
from bot.core.ports.driven.interview_timers import InterviewTimers


class InMemoryInterviewTimers(InterviewTimers):
    def __init__(self) -> None:
        self._timers: dict[int, InterviewTimer] = {}

    async def get(self, channel_id: int) -> InterviewTimer | None:
        return self._timers.get(channel_id)

    async def save(self, timer: InterviewTimer) -> None:
        self._timers[timer.channel_id] = timer

    async def remove(self, channel_id: int) -> None:
        self._timers.pop(channel_id, None)
