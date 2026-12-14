"""Query ports for features 10 and 11: who the interviewer is, and the interview timer.

Unlike the host's controls, these answer anyone in the channel: everyone sees
the countdown.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class GetInterviewRequest:
    channel_id: int


@dataclass(frozen=True)
class InterviewTimes:
    """When the interview started and ends, and when the channel is deleted."""

    started_at: datetime
    ends_at: datetime
    closes_at: datetime
    """When the channel is deleted: WRAP_UP_TIME after the interview ends."""
    most_minutes_to_add: int
    """How much time the host can still add, so the interview lasts at most 4 hours."""

    @property
    def length(self) -> timedelta:
        return self.ends_at - self.started_at

    def is_running(self, now: datetime) -> bool:
        """Whether the interview is still under way at a given moment. Only a running interview takes more time."""
        return now < self.ends_at


@dataclass(frozen=True)
class Interview:
    """A channel's interview: its host, its interviewer and its timer."""

    channel_id: int
    host_id: int
    interviewer_id: int | None
    """None until the host takes or gives the interviewer tag. Otherwise the host."""
    times: InterviewTimes | None
    """None until the host sets the interview time, or after the bot restarts."""


class GetInterviewUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetInterviewRequest) -> Interview | None:
        """The channel's interview, or None if it is not an open channel the bot created."""
