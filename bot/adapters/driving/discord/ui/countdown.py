"""The countdowns: the naming prompt's (feature 1g), the interview's and the wrap-up's before the channel is deleted (feature 11).

Each is a bar of squares and a clock in an embed, redrawn by editing the
message. Discord limits how often a bot can edit messages, so they are not
redrawn every second.
"""

import asyncio
import logging
import math
from collections.abc import Callable
from datetime import datetime, timedelta

import discord

log = logging.getLogger(__name__)

COUNTDOWN_BAR_LENGTH = 10  # squares
EMPTY_SQUARE = "\N{BLACK LARGE SQUARE}"

# How often the short countdowns (2 minutes) are redrawn.
COUNTDOWN_STEP = 5  # seconds


def countdown_bar(share_left: float) -> tuple[str, discord.Colour]:
    """A bar of squares for the share of the time left (1.0 at the start, 0.0 at the end), and its colour.

    The bar shrinks as the time runs out, and is green, then yellow from half
    the time left, then red below a fifth. The colour is the embed's.
    """
    share_left = max(share_left, 0.0)
    if share_left > 0.5:
        square, colour = "\N{LARGE GREEN SQUARE}", discord.Colour.green()
    elif share_left > 0.2:
        square, colour = "\N{LARGE YELLOW SQUARE}", discord.Colour.gold()
    else:
        square, colour = "\N{LARGE RED SQUARE}", discord.Colour.red()
    filled = min(math.ceil(share_left * COUNTDOWN_BAR_LENGTH), COUNTDOWN_BAR_LENGTH)
    return square * filled + EMPTY_SQUARE * (COUNTDOWN_BAR_LENGTH - filled), colour


def clock(left: timedelta) -> str:
    """The time left as a clock, such as "1:55", "45:00" or "1:05:30".

    A part of a second counts as a whole one, so the clock reaches 0:00 only
    at the end.
    """
    minutes, seconds = divmod(math.ceil(max(left.total_seconds(), 0)), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02}:{seconds:02}"
    return f"{minutes}:{seconds:02}"


def countdown_field(left: timedelta, total: timedelta) -> tuple[str, discord.Colour]:
    """The bar and the clock for the time left out of the total, such as "🟩🟩🟩⬛...  **1:05**", and the colour."""
    left = max(left, timedelta(0))
    bar, colour = countdown_bar(left / total if total > timedelta(0) else 0.0)
    return f"{bar}  **{clock(left)}**", colour


def minutes_label(minutes: int) -> str:
    """A whole number of minutes, such as "25 min", "2 h" or "1 h 30 min"."""
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} min"
    return f"{hours} h" + (f" {rest} min" if rest else "")


def seconds_to_next_redraw(left: float, step: float) -> tuple[float, float]:
    """How long to wait before the next redraw, and the seconds left then.

    The redraws fall on whole steps before the deadline (1:55, 1:50, ...), so
    the clock shows round numbers. The seconds left then are 0 or less once
    no redraw remains before the deadline.
    """
    next_redraw = (math.ceil(left / step) - 1) * step
    return max(left - max(next_redraw, 0.0), 0.0), next_redraw


async def redraw_countdown(
    message: discord.Message,
    deadline: datetime,
    draw: Callable[[datetime], discord.Embed],
    *,
    step: float = COUNTDOWN_STEP,
) -> None:
    """Redraw a message's countdown every step until the deadline, with draw(now).

    Stops early once the message is deleted. Only the embed changes: the
    buttons stay, and nobody is mentioned again.
    """
    while True:
        wait, next_redraw = seconds_to_next_redraw((deadline - discord.utils.utcnow()).total_seconds(), step)
        if next_redraw <= 0:
            return
        await asyncio.sleep(wait)
        try:
            await message.edit(embed=draw(discord.utils.utcnow()))
        except discord.NotFound:
            return
        except (discord.HTTPException, discord.RateLimited):
            log.warning("Could not redraw the countdown in message %s", message.id, exc_info=True)
