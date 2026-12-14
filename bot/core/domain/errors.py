"""Errors for requests the bot refuses because they break a business rule.

The Discord adapter turns each of these into a message for the member.
"""


class DomainError(Exception):
    """Base class for requests the bot refuses."""


class InvalidChannelName(DomainError):
    """The channel name is blank or too long."""


class InvalidUserLimit(DomainError):
    """The user limit is not one the host can choose (2 to 6: the interviewer and up to 5 candidates)."""


class NotInTriggerChannel(DomainError):
    """The member is not, or no longer, in the trigger channel they asked from."""


class AlreadyHostsChannel(DomainError):
    """The member already hosts a channel, and a member hosts only one at a time."""

    def __init__(self, channel_id: int) -> None:
        super().__init__(channel_id)
        self.channel_id = channel_id


class NotATempChannel(DomainError):
    """The channel is not an open channel created by the bot."""


class NotTheHost(DomainError):
    """Only the channel's host may do this."""


class CannotTargetHost(DomainError):
    """The host tried to kick, mute or unmute themselves."""


class GuestNotInChannel(DomainError):
    """The guest is not, or no longer, in the channel."""


class CannotTransferToBot(DomainError):
    """The host tried to make a bot the interviewer, and so the host, which cannot use the controls."""


class GuestHostsAnotherChannel(DomainError):
    """The member the host chose already hosts a channel with people in it, and a member hosts one at a time."""

    def __init__(self, channel_id: int) -> None:
        super().__init__(channel_id)
        self.channel_id = channel_id


class AlreadyInterviewer(DomainError):
    """The host already has the interviewer tag."""


class InvalidInterviewTime(DomainError):
    """The interview time is outside its limits (see interview.py)."""


class InterviewAlreadyStarted(DomainError):
    """The interview time is already set, and the interview is running: add time to it instead."""


class NoInterviewTimer(DomainError):
    """The interview time is not set, or the bot has restarted since and forgot it."""


class InterviewOver(DomainError):
    """The interview has ended, and the channel is about to be deleted."""


class InvalidAddedTime(DomainError):
    """The time to add to the interview is under 1 minute, or would take it past its longest."""

    def __init__(self, most_minutes: int) -> None:
        super().__init__(most_minutes)
        self.most_minutes = most_minutes
        """The most the host can still add to the interview, in minutes."""


class NotMutedByHost(DomainError):
    """The guest was not muted with the host controls, or the bot has restarted since."""


class TryAgainLater(DomainError):
    """Discord is limiting how often this can be done. Driven adapters raise it."""

    def __init__(self, retry_after: float) -> None:
        super().__init__(retry_after)
        self.retry_after = retry_after
