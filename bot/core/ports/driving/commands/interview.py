"""Command ports for feature 11: the interview timer, and deleting the channel once the interview is over.

The host sets the interview time with a button, adds time while the
interview runs, or ends it early (the user's request). Each checks that the
member who acted (the actor) hosts the channel, and raises NotATempChannel or
NotTheHost if not. Once the interview is over, the channel is deleted
WRAP_UP_TIME later.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from bot.core.ports.driving.commands.host_controls import HostActionRequest


@dataclass(frozen=True)
class SetInterviewTimeRequest(HostActionRequest):
    minutes: int
    """How long the interview lasts, from now."""
    now: datetime


@dataclass(frozen=True)
class AddInterviewTimeRequest(HostActionRequest):
    minutes: int
    """The time to add to the end of the interview."""
    now: datetime


@dataclass(frozen=True)
class EndInterviewRequest(HostActionRequest):
    now: datetime


@dataclass(frozen=True)
class CloseFinishedInterviewRequest:
    channel_id: int
    now: datetime


class SetInterviewTimeUseCase(ABC):
    @abstractmethod
    async def execute(self, request: SetInterviewTimeRequest) -> None:
        """Start the interview's countdown. Ask GetInterview for what to show.

        Raises InvalidInterviewTime unless it is 5 minutes to 4 hours,
        InterviewAlreadyStarted while the interview runs (add time instead),
        and InterviewOver once it has ended.
        """


class AddInterviewTimeUseCase(ABC):
    @abstractmethod
    async def execute(self, request: AddInterviewTimeRequest) -> None:
        """Make the running interview end later. Ask GetInterview for what to show.

        Raises NoInterviewTimer if the time is not set (or the bot has
        restarted since), InterviewOver once it has ended, and
        InvalidAddedTime unless the time added is at least 1 minute and the
        interview then lasts at most 4 hours.
        """


class EndInterviewUseCase(ABC):
    @abstractmethod
    async def execute(self, request: EndInterviewRequest) -> None:
        """End the running interview now. The channel is deleted WRAP_UP_TIME later.

        Raises NoInterviewTimer if the time is not set (or the bot has
        restarted since), and InterviewOver once it has ended.
        """


class CloseFinishedInterviewUseCase(ABC):
    @abstractmethod
    async def execute(self, request: CloseFinishedInterviewRequest) -> bool:
        """Delete the channel, which disconnects everyone in it, and record its end, once its wrap-up time is over.

        Call it WRAP_UP_TIME after the interview ended. Return whether it
        deleted the channel. Does nothing if the channel has no interview, or
        its wrap-up time is not over (the timer was set again after a restart),
        or it has ended already.
        """
