"""The mock interview: its timer, and the crown that marks the interviewer.

The host sets the interview time with a button (the user's request), and can
add time while the interview runs. When the time is up, or the host ends the
interview early, the channel is deleted WRAP_UP_TIME later (the user's
request), so everyone can say goodbye.

The interviewer has the interviewer tag, shown as a crown before their name
(the user's request). The bot puts it in their server nickname, which Discord
limits to NICKNAME_MAX_LENGTH characters.
"""

import math
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from bot.core.domain.errors import InvalidAddedTime, InvalidInterviewTime

# The longest an interview can last, time added included, and the shortest
# time it can be set to. The popups offer fewer, in round steps; these are the
# limits the core enforces.
INTERVIEW_MINUTES_MIN = 5
INTERVIEW_MINUTES_MAX = 4 * 60

# How long the channel stays once the interview is over (the user's request).
WRAP_UP_TIME = timedelta(minutes=2)

CROWN = "\N{CROWN}"
CROWN_PREFIX = CROWN + " "
# Discord allows nicknames of 1 to 32 characters. Like channel names (see
# temp_channel.py), they are counted in UTF-16 here, in case Discord does.
NICKNAME_MAX_LENGTH = 32


@dataclass(frozen=True)
class InterviewTimer:
    """A channel's interview: when it started and when it ends."""

    channel_id: int
    started_at: datetime
    ends_at: datetime

    @property
    def closes_at(self) -> datetime:
        """When the channel is deleted: WRAP_UP_TIME after the interview ends."""
        return self.ends_at + WRAP_UP_TIME

    @property
    def length(self) -> timedelta:
        return self.ends_at - self.started_at

    def is_running(self, now: datetime) -> bool:
        """Whether the interview is still under way at a given moment. Only a running interview takes more time."""
        return now < self.ends_at

    @property
    def most_minutes_to_add(self) -> int:
        """How much time can still be added before the interview lasts the longest an interview can."""
        return max(INTERVIEW_MINUTES_MAX - math.ceil(self.length / timedelta(minutes=1)), 0)

    def with_added_time(self, minutes: int) -> "InterviewTimer":
        """The same interview, ending later, or raise InvalidAddedTime.

        Add time only while the interview runs: once it is over, the channel
        is about to be deleted.
        """
        if not 1 <= minutes <= self.most_minutes_to_add:
            raise InvalidAddedTime(self.most_minutes_to_add)
        return replace(self, ends_at=self.ends_at + timedelta(minutes=minutes))

    def ended(self, now: datetime) -> "InterviewTimer":
        """The same interview, ended at a given moment, so the channel closes WRAP_UP_TIME later."""
        return replace(self, ends_at=min(now, self.ends_at))


def start_interview(channel_id: int, now: datetime, minutes: int) -> InterviewTimer:
    """An interview of the given length, starting now, or raise InvalidInterviewTime."""
    if not INTERVIEW_MINUTES_MIN <= minutes <= INTERVIEW_MINUTES_MAX:
        raise InvalidInterviewTime
    return InterviewTimer(channel_id=channel_id, started_at=now, ends_at=now + timedelta(minutes=minutes))


def crowned_name(display_name: str) -> str:
    """The nickname that shows a member is the interviewer, such as "👑 Nikhil".

    A crown the member already has at the start of their name is dropped, so
    a name never starts with two. A name too long for a nickname is cut short.
    """
    name = display_name.strip().removeprefix(CROWN).strip()
    return CROWN_PREFIX + _cut_to_utf16(name, NICKNAME_MAX_LENGTH - _utf16_length(CROWN_PREFIX))


def is_crowned(nickname: str | None) -> bool:
    """Whether a nickname starts with the interviewer's crown."""
    return nickname is not None and nickname.startswith(CROWN)


def without_crown(nickname: str) -> str:
    """A crowned nickname without its crown, such as "Nikhil" for "👑 Nikhil"."""
    return nickname.removeprefix(CROWN).strip()


def _utf16_length(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _cut_to_utf16(text: str, most: int) -> str:
    """The longest start of the text that is at most `most` UTF-16 units long, without splitting a character."""
    length = 0
    for index, character in enumerate(text):
        length += _utf16_length(character)
        if length > most:
            return text[:index]
    return text
