import asyncio
from datetime import UTC, datetime, timedelta

from bot.adapters.driven.memory.interview_timers import InMemoryInterviewTimers
from bot.core.domain.interview import InterviewTimer

NOW = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)


def timer(channel_id: int, length: int = 45) -> InterviewTimer:
    return InterviewTimer(channel_id=channel_id, started_at=NOW, ends_at=NOW + timedelta(minutes=length))


def test_remembers_one_timer_per_channel_until_removed():
    async def scenario():
        timers = InMemoryInterviewTimers()
        await timers.save(timer(600))
        await timers.save(timer(601))
        await timers.save(timer(600, length=60))  # replaces the first
        first = await timers.get(600)
        await timers.remove(600)
        await timers.remove(602)  # never saved
        return first, await timers.get(600), await timers.get(601)

    assert asyncio.run(scenario()) == (timer(600, length=60), None, timer(601))
