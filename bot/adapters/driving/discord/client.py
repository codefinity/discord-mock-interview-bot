"""The Discord client: receives events from Discord and hands them to the core (driving adapter)."""

import asyncio
import logging
from collections.abc import Awaitable
from datetime import datetime

import discord

from bot.adapters.driving.discord.ui.countdown import redraw_countdown
from bot.adapters.driving.discord.ui.create_channel import (
    NamingPromptView,
    count_down,
    post_bug_report_reminder,
    post_naming_prompt,
)
from bot.adapters.driving.discord.ui.host_controls import HostControlsView
from bot.adapters.driving.discord.ui.interview import (
    InterviewView,
    follow_countdown,
    post_wrap_up,
    show_over,
    wrap_up_embed,
)
from bot.adapters.driving.discord.rate_limits import refuse_early_only_when_exhausted
from bot.adapters.driving.discord.ui.messages import creation_failure, creation_refusal
from bot.adapters.driving.discord.use_cases import UseCases
from bot.core.domain.errors import DomainError, NotInTriggerChannel, TryAgainLater
from bot.core.domain.temp_channel import NAMING_TIME_LIMIT
from bot.core.ports.driving.commands.create_channel import CreateChannelRequest
from bot.core.ports.driving.commands.housekeeping import ReleaseMuteRequest
from bot.core.ports.driving.commands.interview import CloseFinishedInterviewRequest
from bot.core.ports.driving.queries.interview import GetInterviewRequest, Interview

log = logging.getLogger(__name__)

# The shortest wait discord.py allows before it raises RateLimited instead of
# waiting, for example 10 minutes for a third rename. See voice_platform.py.
# rate_limits.py works around a discord.py bug this setting triggers.
MAX_RATE_LIMIT_WAIT = 30.0


class TempVoiceClient(discord.Client):
    def __init__(
        self, *, trigger_channel_ids: frozenset[int], bug_report_channel_id: int | None = None
    ) -> None:
        intents = discord.Intents.none()
        intents.guilds = True  # channels and categories
        intents.voice_states = True  # who joins and leaves voice channels
        refuse_early_only_when_exhausted()
        super().__init__(intents=intents, max_ratelimit_timeout=MAX_RATE_LIMIT_WAIT)
        self.trigger_channel_ids = trigger_channel_ids
        # Where members are asked to report bugs, in each new channel's text
        # chat. None (not set in .env) leaves the reminder out.
        self.bug_report_channel_id = bug_report_channel_id
        self._use_cases: UseCases | None = None
        # The notice posted in a trigger channel for a member who got no channel
        # there, so it can be removed when they leave. A member is in one voice
        # channel at a time, so they have at most one notice. Notices posted
        # before a restart are not tracked.
        self._notices: dict[int, discord.Message] = {}
        # The timers that delete each new channel unless its host names it in
        # time. asyncio keeps only weak references to tasks, so they are kept
        # here until they finish. A restart loses them, and the channels they
        # were for are kept.
        self._countdowns: set[asyncio.Task[None]] = set()
        # The task that follows each channel's interview, by channel ID: it
        # redraws the countdown, then posts the wrap-up countdown and deletes
        # the channel. A restart loses them, as it loses the timers.
        self._interviews: dict[int, asyncio.Task[None]] = {}

    # The use cases need a VoicePlatform, which needs this client, so main.py
    # sets them after creating the client instead of passing them in.
    @property
    def use_cases(self) -> UseCases:
        if self._use_cases is None:
            raise RuntimeError("main.py must set use_cases before the bot starts")
        return self._use_cases

    @use_cases.setter
    def use_cases(self, use_cases: UseCases) -> None:
        self._use_cases = use_cases

    async def setup_hook(self) -> None:
        # Handle clicks on every control panel, naming prompt and interview
        # message, including those posted before a restart.
        self.add_view(HostControlsView())
        self.add_view(NamingPromptView())
        self.add_view(InterviewView())

    async def on_ready(self) -> None:
        for channel_id in sorted(self.trigger_channel_ids):
            channel = self.get_channel(channel_id)
            if isinstance(channel, discord.VoiceChannel):
                log.info("Watching trigger channel %r in %r", channel.name, channel.guild.name)
            else:
                log.error(
                    "Trigger channel %s in TRIGGER_CHANNEL_IDS is not a voice channel the bot can see",
                    channel_id,
                )
        if self.bug_report_channel_id is not None:
            report_channel = self.get_channel(self.bug_report_channel_id)
            if isinstance(report_channel, discord.abc.GuildChannel):
                log.info(
                    "Pointing members to %r in %r for bug reports",
                    report_channel.name,
                    report_channel.guild.name,
                )
            else:
                log.error(
                    "Channel %s in BUG_REPORT_CHANNEL_ID is not a channel the bot can see",
                    self.bug_report_channel_id,
                )
        # Channels may have emptied or been deleted while the bot was offline.
        await _log_failure("reconcile channels", self.use_cases.reconcile.execute())

    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        before_id = before.channel.id if before.channel is not None else None
        after_id = after.channel.id if after.channel is not None else None
        if before_id == after_id:
            return  # Muted, deafened, started a stream...: they did not move.

        if not member.bot:
            if before_id in self.trigger_channel_ids:
                await self._remove_notice(member.id)
            if after_id in self.trigger_channel_ids and isinstance(after.channel, discord.VoiceChannel):
                await self._create_channel(member, after.channel)

        await _log_failure(
            "release a mute",
            self.use_cases.release_mute.execute(
                ReleaseMuteRequest(guild_id=member.guild.id, member_id=member.id, channel_id=after_id)
            ),
        )
        if before_id is not None:
            await _log_failure(
                "close an empty channel", self.use_cases.close_empty_channel.execute(before_id)
            )

    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        # Discord sends this for every deleted channel, those the bot deletes included.
        await _log_failure(
            "record a deleted channel", self.use_cases.end_deleted_channel.execute(channel.id)
        )
        _cancel(self._interviews.pop(channel.id, None))

    async def _create_channel(self, member: discord.Member, trigger: discord.VoiceChannel) -> None:
        """Create a channel named after a member who joined a trigger channel, and move them in."""
        request = CreateChannelRequest(
            guild_id=member.guild.id,
            member_id=member.id,
            member_name=member.display_name,
            trigger_channel_id=trigger.id,
        )
        try:
            channel_id = await self.use_cases.create_channel.execute(request)
        except NotInTriggerChannel:
            return  # They left before their channel was ready, and it was deleted.
        except DomainError as error:
            if isinstance(error, TryAgainLater):
                log.warning(
                    "Discord refuses to create more channels in %r for %.0f seconds",
                    member.guild.name,
                    error.retry_after,
                )
            await self._post_notice(member, trigger, creation_refusal(error))
            return
        except Exception as error:
            log.exception("Could not create a channel for %s", member)
            await self._post_notice(member, trigger, creation_failure(error))
            return

        # The control panel is posted once the host has named the channel.
        deadline = discord.utils.utcnow() + NAMING_TIME_LIMIT
        prompt: discord.Message | None = None
        channel = self.get_channel(channel_id)
        try:
            if not isinstance(channel, discord.VoiceChannel):
                raise LookupError(f"Voice channel {channel_id} not found")
            await self._post_bug_report_reminder(channel)
            prompt = await post_naming_prompt(channel, member, deadline)
        except (discord.HTTPException, LookupError):
            log.exception(
                "Could not post the naming prompt in channel %s, which will be deleted "
                "when its naming time runs out",
                channel_id,
            )
        # The countdown runs whether or not the prompt could be posted: a
        # channel whose host has not named it in time is deleted either way.
        self._start_countdown(channel_id, deadline, prompt)

    async def _post_bug_report_reminder(self, channel: discord.VoiceChannel) -> None:
        """Point the channel's members to the bug report channel, if it is in the same server.

        A link to a channel in another server would not work, so the reminder
        is left out there. A failure is only logged, so the naming prompt still
        follows.
        """
        if self.bug_report_channel_id is None:
            return
        report_channel = self.get_channel(self.bug_report_channel_id)
        if not isinstance(report_channel, discord.abc.GuildChannel):
            return  # on_ready has logged it.
        if report_channel.guild.id != channel.guild.id:
            return
        try:
            await post_bug_report_reminder(channel, report_channel.id)
        except discord.HTTPException:
            log.warning("Could not post the bug report reminder in channel %s", channel.id, exc_info=True)

    # --- The interview (feature 11) -------------------------------------------

    def follow_interview(self, channel_id: int, message: discord.Message | None) -> None:
        """Follow a channel's interview, in place of any task that followed it before.

        Redraw its countdown in the message, if there is one, until it is over.
        Then show that it is over, count down the wrap-up time in a new
        message, and delete the channel. Call it again whenever the interview
        changes (time set or added, ended early), so the redraws stay on whole
        steps.
        """
        _keep_one_task(self._interviews, channel_id, asyncio.create_task(self._follow_interview(channel_id, message)))

    async def _follow_interview(self, channel_id: int, message: discord.Message | None) -> None:
        # The work starts here, inside the task, so a task replaced before it
        # runs leaves no coroutine unawaited.
        await _log_failure("follow an interview", self._run_interview(channel_id, message))

    async def _run_interview(self, channel_id: int, message: discord.Message | None) -> None:
        def read() -> Awaitable[Interview | None]:
            return self.use_cases.get_interview.execute(GetInterviewRequest(channel_id=channel_id))

        interview = await follow_countdown(message, read)
        if interview is None or interview.times is None:
            return  # The channel has ended, or the bot forgot the timer.
        closes_at = interview.times.closes_at
        if message is not None:
            await show_over(message, interview)

        notice: discord.Message | None = None
        channel = self.get_channel(channel_id)
        if isinstance(channel, discord.VoiceChannel):
            try:
                notice = await post_wrap_up(channel, interview.host_id, closes_at)
            except discord.HTTPException:
                log.warning("Could not post the wrap-up countdown in channel %s", channel_id, exc_info=True)
        if notice is not None:
            await _log_failure(
                "redraw the wrap-up countdown",
                redraw_countdown(notice, closes_at, lambda now: wrap_up_embed(closes_at, now)),
            )
        # The channel is deleted whether or not the countdown could be shown.
        # The core checks the time again, so wait until it has surely passed.
        while (left := (closes_at - discord.utils.utcnow()).total_seconds()) > 0:
            await asyncio.sleep(left)
        # Deleting the channel makes Discord report it deleted, and
        # on_guild_channel_delete then cancels this task: shielded, recording
        # the end and taking the crown off still finish.
        await asyncio.shield(
            self.use_cases.close_finished_interview.execute(
                CloseFinishedInterviewRequest(channel_id=channel_id, now=discord.utils.utcnow())
            )
        )

    def _start_countdown(
        self, channel_id: int, deadline: datetime, prompt: discord.Message | None
    ) -> None:
        task = asyncio.create_task(self._count_down(channel_id, deadline, prompt))
        self._countdowns.add(task)
        task.add_done_callback(self._countdowns.discard)

    async def _count_down(
        self, channel_id: int, deadline: datetime, prompt: discord.Message | None
    ) -> None:
        """Redraw the prompt's countdown, then delete the channel unless its host has named it."""
        if prompt is not None:
            await _log_failure("redraw a countdown", count_down(prompt, deadline))
        await asyncio.sleep(max(0.0, (deadline - discord.utils.utcnow()).total_seconds()))
        await _log_failure(
            "close an unnamed channel", self.use_cases.close_unnamed_channel.execute(channel_id)
        )

    async def _post_notice(self, member: discord.Member, trigger: discord.VoiceChannel, text: str) -> None:
        """Tell a member why they got no channel, in the trigger channel's text chat.

        Joining a voice channel is not an interaction, so the bot cannot reply
        to them alone. The notice mentions them, and is deleted when they leave.
        """
        try:
            message = await trigger.send(
                f"{member.mention} {text}", allowed_mentions=discord.AllowedMentions(users=[member])
            )
        except discord.HTTPException:
            log.exception("Could not post a notice in %r", trigger.name)
            return

        await self._remove_notice(member.id)  # In case an older one is still there.
        self._notices[member.id] = message
        if member.id not in trigger.voice_states:
            # They left while the notice was being posted.
            await self._remove_notice(member.id)

    async def _remove_notice(self, member_id: int) -> None:
        message = self._notices.pop(member_id, None)
        if message is None:
            return
        try:
            await message.delete()
        except discord.NotFound:
            pass  # Already deleted.
        except discord.HTTPException:
            log.warning("Could not delete the notice %s", message.id, exc_info=True)


def _cancel(task: asyncio.Task[None] | None) -> None:
    """Cancel a task, unless it is the one running this code."""
    if task is not None and task is not asyncio.current_task():
        task.cancel()


def _keep_one_task(tasks: dict[int, asyncio.Task[None]], key: int, task: asyncio.Task[None]) -> None:
    """Keep the task as the one for the key, cancelling the one before, and forget it once it is done.

    asyncio keeps only weak references to tasks, so they must be kept somewhere.
    """
    _cancel(tasks.pop(key, None))
    tasks[key] = task

    def forget(done: asyncio.Task[None]) -> None:
        if tasks.get(key) is done:
            del tasks[key]

    task.add_done_callback(forget)


async def _log_failure(what: str, work: Awaitable[None]) -> None:
    """Run one piece of housekeeping, logging a failure so the next piece still runs."""
    try:
        await work
    except Exception:
        log.exception("Could not %s", what)
