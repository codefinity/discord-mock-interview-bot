"""Port for remembering each channel's interview timer.

Like muted guests, the timers are not stored in the database, so
implementations may forget them when the bot restarts; the host of a channel
whose timer was forgotten can set the interview time again (see
docs/Architecture.md).
"""

from abc import ABC, abstractmethod

from bot.core.domain.interview import InterviewTimer


class InterviewTimers(ABC):
    @abstractmethod
    async def get(self, channel_id: int) -> InterviewTimer | None:
        """Return the channel's interview timer, running or over, or None if it has none."""

    @abstractmethod
    async def save(self, timer: InterviewTimer) -> None:
        """Remember the timer, in place of any the channel had before."""

    @abstractmethod
    async def remove(self, channel_id: int) -> None:
        """Forget the channel's timer, if it has one."""
