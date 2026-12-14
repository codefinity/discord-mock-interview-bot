# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

This is a Discord bot that creates temporary voice channels for mock interviews, written in Python. It was copied from `discord-co-working-space-bot` (the "Create Your Workspace" bot, itself a copy of the "Create Your Room" bot) on 2026-12-14, at the user's request, with these changes: the room icon (`ROOM_ICON`: 🎤 instead of 💼) and temporary name ("🎤<name>'s Mock Interview"); the naming prompt's red button that ends a channel is "Delete channel"; the user limit is 2 to 6 (`MAX_CANDIDATES` = 5: an interviewer interviews at most 5 people at a time, the user's request); the panel's Transfer Ownership became the interviewer tag (feature 10: Take interviewer tag, Give interviewer tag, with a 👑 crown before the interviewer's name); the per-member pomodoro timers became one interview timer per channel (feature 11: Set interview time, Add time, End interview, a visual countdown, and the channel deleted 2 minutes after the interview is over); and push-to-talk was removed (the user's request: members talk with voice activity; no deny of Use Voice Activity, no push-to-talk card). Deployment names use `mockinterview` (systemd service, user, `/opt/mockinterview`). The custom IDs keep the `tempvoice:` prefix, as in the co-working bot. Keep the codebases easy to diff: when porting a fix between them, keep names and structure the same. All features in `docs/Features.md` are built and tested, but the bot has not yet been run against a live Discord server. The specification lives in `docs/`, and you should read it before you design anything:

- `docs/Features.md`: the behaviour the bot must have, and the open questions.
- `docs/Architecture.md`: the hexagonal design you must follow.
- `docs/Technology.md`: the stack (Python, discord.py, aiosqlite, SQLite, python-dotenv, pytest).
- `docs/Documents.md`: the user docs required. They are written: `README.md` (at the root), `docs/Configure.md` (Discord setup, permissions, role order for the crown, `.env`), `docs/Install.md` (run locally) and `docs/Deploy.md` (systemd service on Ubuntu 20.04.6). Keep them in step when behaviour, settings or permissions change. The invite link in Configure.md encodes the permissions as the integer 281475401403408.

## Commands

The project is managed with **uv**. Python 3.14 is pinned in `.python-version`, and `pyproject.toml` requires `>=3.14`.

```sh
uv sync                                    # create .venv and install dependencies
uv run main.py                             # run the bot (needs a .env file; see .env.example)
uv run pytest                              # run all tests
uv run pytest tests/test_interview_ui.py   # run one test file
uv run pytest -k "wrap_up"                 # run tests whose names match
uv add <pkg>                               # add a runtime dependency
uv add --dev <pkg>                         # add a dev-only dependency
```

No linter or formatter is configured yet.

## Code layout

```
bot/core/domain/                temp_channel.py (TempChannel entity with interviewer_id, limits, name rules),
                                interview.py (InterviewTimer, its limits and WRAP_UP_TIME; crowned_name and the
                                other crown rules), errors.py (DomainError types)
bot/core/ports/driving/commands/  one ABC per command plus request types: create_channel.py (feature 1:
                                CreateChannel, SetNameAndLimit, CloseChannel), host_controls.py (features 3-10:
                                ... TakeInterviewerTag, GiveInterviewerTag), interview.py (feature 11:
                                SetInterviewTime, AddInterviewTime, EndInterview, CloseFinishedInterview),
                                housekeeping.py (feature 2, close_unnamed_channel, reconcile, release_mute)
bot/core/ports/driving/queries/   host_controls.py: GetHostedChannel, ListGuests and their read models;
                                interview.py: GetInterview and its read models Interview, InterviewTimes
bot/core/ports/driven/          ChannelRepository, VoicePlatform (changes, crowns, get_channel_state),
                                MutedGuests, UnnamedChannels, InterviewTimers
bot/core/use_cases/commands/    one folder per command, implementing its port
bot/core/use_cases/queries/     one folder per query, implementing its port
bot/core/use_cases/host_access.py   require_host / require_guest, shared by commands and queries
bot/core/use_cases/empty_channels.py  close_if_empty, shared by CloseEmptyChannel, CreateChannel, GiveInterviewerTag
bot/core/use_cases/channel_end.py   end_channel (records the end and takes the crown off) and take_crown_off
bot/adapters/driving/discord/   client.py (event handlers, naming countdowns, follow_interview),
                                use_cases.py (UseCases container given to the client)
bot/adapters/driving/discord/ui/  create_channel.py (naming prompt + popup), host_controls.py (panel, popups,
                                guest picker, interviewer tag), interview.py (interview message, its popups,
                                follow_countdown, wrap-up), countdown.py (bars, clock, redraw steps,
                                redraw_countdown), messages.py (replies; explain() maps every DomainError to text)
bot/adapters/driven/discord/    voice_platform.py (VoicePlatform, crowns as nicknames)
bot/adapters/driven/sqlite/     channel_repository.py (ChannelRepository), dbscript.sql
bot/adapters/driven/memory/     muted_guests.py, unnamed_channels.py, interview_timers.py (all in memory by choice)
main.py                         composition root: reads .env, build_use_cases() wires everything, starts the client
tests/                          fakes.py + conftest.py (fake driven ports); one test file per feature group;
                                test_interviewer_tag.py (feature 10), test_interview_timer.py (feature 11 core),
                                test_interview_ui.py (embeds, views, popups, and the client's follow-to-close flow on
                                a fake clock), test_interview_domain.py, test_crown.py (nicknames in the adapter),
                                the SQLite repository against a real file
```

All ports are async ABCs. A new use case is either a command or a query, and needs a driving port in `ports/driving/commands/` or `ports/driving/queries/`, an implementation in `use_cases/commands/<name>/` or `use_cases/queries/<name>/`, a field in `UseCases`, wiring in `main.build_use_cases`, and its `DomainError` types in `domain/errors.py` with a message in `ui/messages.explain`. Driving adapters import only driving ports, request types and read models, never use case classes; only `main.py` imports use case classes.

## Architecture

`docs/Architecture.md` has the full design. These are the rules that are easiest to break:

- **The core stays pure.** `bot/core/` must not import `discord`, `sqlite3` or `aiosqlite`. Test use cases with the fakes in `tests/fakes.py`.
- **Discord is on both sides.** Its event handlers and UI (embeds, buttons, popups) are the only driving adapter, and there is no REST API. The calls the bot makes to Discord go through the `VoicePlatform` port. Keep the event handlers and the `VoicePlatform` implementation in separate modules.
- **The database is behind a port.** `SqliteChannelRepository` implements `ChannelRepository`, and it must be replaceable with a Postgres adapter without changes to the core.
- **Ports are async.** discord.py runs on asyncio, and a blocking database call would stall every other event.
- **Host-only checks live in the use cases.** Each check compares the ID of the member who acted with the host stored in the repository. Every guest can click the control buttons and the interview message's buttons, so a check in the UI alone is not enough.
- **Light CQRS, by the user's choice.** Commands change something and return at most what the reply needs (`CreateChannel` the channel ID, `SetNameAndLimit` and `RenameChannel` the name, the interviewer tag commands whether the crown could be shown). Queries never change anything and return read models (frozen dataclasses defined in the query port), not domain entities. The UI asks a query for what to show (popup defaults, guest lists, the interview's stage) instead of reading Discord itself. Keep `ListGuests`'s Unmute rule the same as `UnmuteGuest`'s, and its INTERVIEWER rule (every guest but bots) the same as `GiveInterviewerTag`'s.
- **`main.py` is the composition root.** It is the only place that reads `.env` and chooses the adapters. The use cases need a `VoicePlatform` that needs the client, so `main.py` creates the client first and then sets `client.use_cases`.
- **Discord owns current channel state** (name, status, user limit, locked, members) and nicknames. Do not add database columns that copy them. `RenameChannel` and `SetNameAndLimit` deliberately leave the database's `name` alone.
- **No empty channel may be left behind.** Empty channels are only cleaned up when someone leaves them. `CreateChannel` therefore deletes the new channel, and records its end, whenever a step after creating it fails. Follow the same rule in new use cases.
- **Every end goes through `end_channel`** (`use_cases/channel_end.py`), which records the end and takes the crown off the channel's interviewer (unless they interview in another open channel of that server). Never call `repository.end` directly in a use case, or a crown is left behind.
- **Discord and the database can disagree.** `on_voice_state_update` runs `close_empty_channel` for the channel a member left, `on_guild_channel_delete` runs `end_deleted_channel` (which also forgets the channel's interview timer) and cancels the client's interview task, and `on_ready` runs `reconcile`. Each runs through `_log_failure`, so one failing step does not skip the rest.
- **Muted guests, unnamed channels and interview timers live only in memory** (`InMemoryMutedGuests`, `InMemoryUnnamedChannels`, `InMemoryInterviewTimers`), by the user's choice for the first two, followed for the third. Do not move any of them into the database without asking.

## Domain rules (from `docs/Features.md`)

- **Trigger channels:** when a member joins one of the voice channels whose IDs are in `.env` (`TRIGGER_CHANNEL_IDS`, comma-separated, possibly in several servers), `on_voice_state_update` runs `CreateChannel` straight away. Anyone who can join a trigger channel can create a channel (the user's request).
- **Creation:** the bot creates the channel with a temporary name (`temporary_name`: "🎤<display name>'s Mock Interview"), with a user limit of **2** (`STARTING_USER_LIMIT`), and the category and permission overwrites of the trigger channel's category. It then moves the member in and makes them its **host**. A new channel has no interviewer.
- **Bug report reminder:** just before the naming prompt, the client posts a card saying "In case you find any bugs in the bots, please report it in the <#id> channel.", where the ID is `BUG_REPORT_CHANNEL_ID`. It is left out when that is unset, when the bot can't see the channel, or when the channel is in another server. A failure to post it is only logged.
- **Room icon:** every name the bot sets starts with `ROOM_ICON` (🎤). `temporary_name` adds it, and `room_name` (used by `SetNameAndLimit` and `RenameChannel`) validates the host's part (1 to `NAME_MAX_LENGTH`, 98) and puts it in front, dropping an icon the host typed. `GetHostedChannel` returns the name without it.
- **Naming:** the naming prompt mentions the host and has "Change name and limit" (popup: name, and a user limit select of 2 to 6 labelled by `people_label`, "3 people: interviewer + 2 candidates", 2 preselected) and a red "Delete channel" (`tempvoice:end`, runs `CloseChannel`, host only; defers without a reply because the text chat is deleted with the channel). `SetNameAndLimit` renames only if the name changed, then sets the limit only if it changed; `clean_user_limit` enforces 2 to 6 with `InvalidUserLimit`. On success the popup deletes the prompt, posts the control panel, then posts the interview message (`post_interview_message`), and tells the host to click Set interview time.
- **Naming countdown:** the host has `NAMING_TIME_LIMIT` (2 minutes) or the channel is deleted. `CreateChannel` adds the channel to `UnnamedChannels` before moving the host in; the client starts one task per channel (`_start_countdown`) that redraws the prompt (`create_channel.count_down`, via `countdown.redraw_countdown`, every `COUNTDOWN_STEP` = 5 s on whole steps, editing only the embed) and runs `close_unnamed_channel` at the deadline. Discord limits message edits, so do not redraw every second. A restart forgets both the timers and the list, so the channel is kept.
- **Refusals in trigger channels:** joining voice is not an interaction, so when `CreateChannel` refuses or fails, the client posts a notice mentioning the member in the trigger channel's text chat, and deletes it when they leave. `NotInTriggerChannel` gets no notice.
- **One channel per host** (the user's decision): `CreateChannel` raises `AlreadyHostsChannel` while the member hosts an open channel that still has people in it; an empty or gone one is closed instead (`close_if_empty`). `GiveInterviewerTag` applies the rule to the guest (`GuestHostsAnotherChannel`).
- **Automatic deletion:** the channel is deleted, and its end recorded, as soon as its last member (bots included) leaves, or 2 minutes after its interview is over.
- **Host controls:** panel rows: Rename, Set limit, Lock, Unlock / Kick, Mute, Unmute / Take interviewer tag (green, `tempvoice:interviewer:take`), Give interviewer tag (`tempvoice:interviewer:give`). Only the host may use them. The panel has no button to end the channel. `control_panel_embed(host, interviewer=...)` names the host and, once they have the tag, says they are the interviewer with 👑. The host stays the host after leaving, unless they give the tag away first (an open question).
- **Interviewer tag** (feature 10, the user's request): the interviewer is always the host (`TempChannel.interviewer_id` is None or `host_id`; a CHECK in `dbscript.sql` enforces it; `ChannelRepository.set_interviewer` sets both in one statement). `TakeInterviewerTag` gives the host the tag (`AlreadyInterviewer` if they have it) and calls `VoicePlatform.add_crown`. `GiveInterviewerTag` is the old TransferOwnership plus the tag: require_guest, bots refused (`CannotTransferToBot`), one channel per host, `hand_over_lock` first (may raise `TryAgainLater`, nothing changed), `set_interviewer`, lift the bot's mute on the new host, `take_crown_off` the old interviewer, `add_crown` the new one. Both return whether the crown could be shown; the UI adds `NOT_CROWNED` to the reply when not. `_announce_interviewer` edits the panel and posts in the chat (pings the new interviewer only when the tag was given).
- **The crown** is a server nickname, "👑 <name>" (`crowned_name`: trimmed, an existing leading crown dropped, cut to 32 UTF-16 units without splitting a character). `DiscordVoicePlatform.add_crown` returns False without trying for the server owner, without Manage Nicknames, or when the member's top role is not below the bot's; it catches Discord's refusals (`HTTPException`, `RateLimited`) and returns False. It keeps the replaced nickname (None if none) in memory, by (guild, member), and does not rename again when it already crowned them. `remove_crown` does nothing unless the current nickname `is_crowned`, restores the stored nickname, or after a restart strips the crown (no nickname if the rest is the member's global name or username), and never raises for Discord's refusals. Members not in voice are not cached, so `_find_member` falls back to `guild.fetch_member`.
- **Interview timer** (feature 11, the user's request): one `InterviewTimer(channel_id, started_at, ends_at)` per channel in `InterviewTimers`; `closes_at = ends_at + WRAP_UP_TIME` (2 min). `SetInterviewTime` (host only; `start_interview` enforces 5 min to 4 h, `InvalidInterviewTime`; `InterviewAlreadyStarted` while running, `InterviewOver` after) starts it now. `AddInterviewTime` (`NoInterviewTimer`, `InterviewOver`, `with_added_time` raises `InvalidAddedTime(most_minutes)` past 4 h in all) moves the end. `EndInterview` (confirmed in an ephemeral `EndConfirmation`) sets the end to now. No extension or new time once over. `CloseFinishedInterview` deletes the channel and calls `end_channel` only when `now >= closes_at` and the channel is still open; it forgets the timer. `GetInterview` returns `Interview(host_id, interviewer_id, times)` for anyone, None for a channel that is not open.
- **Interview message** (`ui/interview.py`): posted after the panel; `InterviewView(stage)` shows Set interview time (green, `tempvoice:interview:set`) before the time is set, Add time (blue, `:add`) and End interview (red, `:end`) while it runs, nothing once over (`interview_view` returns None, which removes the buttons). Buttons check the host with `hosted_channel`, read `GetInterview`, and refuse with `_refuse_and_redraw`, which also brings a stale message up to date (after a restart, Set interview time comes back). Popups: `SetTimeModal` (`INTERVIEW_CHOICES` 15 min to 3 h, default 45), `AddTimeModal(most)` (`ADD_TIME_CHOICES` 5 min to 1 h capped by `most`, default 10). On success, `_show_and_follow` edits the message with `interaction.response.edit_message`, calls `client.follow_interview(channel_id, message)` and posts an announcement without pings. `interview_embed` draws `countdown_field` (bar + `clock`, H:MM:SS from an hour) with the length and end timestamps.
- **Following the interview** (`TempVoiceClient.follow_interview`, one task per channel in `_interviews`, replaced on every set/add/end): `follow_countdown` redraws every `INTERVIEW_STEP` (10 s) on whole steps, re-reading `GetInterview` each time, until it is over (stops editing on `NotFound` but keeps following); then `show_over`, `post_wrap_up` (mentions the host) with `redraw_countdown` of `wrap_up_embed` every 5 s, a loop that sleeps until `closes_at` has surely passed, and `close_finished_interview` inside `asyncio.shield`, because the channel's deletion makes `on_guild_channel_delete` cancel the task.
- **Locking** denies Connect to @everyone and to every role with its own overwrite in the channel, and allows it to the host and to the bot's own member. **Unlocking** sets Connect back to the category's value for each of them. `hand_over_lock` treats the channel as locked when the old host's overwrite allows Connect and the category's does not, and moves that allow to the new host.
- **Muting** is a server mute. Unmute only lifts mutes the bot applied in that channel, so a host cannot undo a moderator's mute.
- **Open questions:** `docs/Features.md` lists the questions that are not settled yet, such as what happens when the host leaves, and whether the crown should come off while the interviewer is out of the channel. Ask the user instead of guessing.

## discord.py details that matter here

- `Guild.create_voice_channel` always sends an empty permission overwrite list, so a new channel does not inherit its category's permissions. `DiscordVoicePlatform` passes the category's overwrites explicitly; keep it that way, or channels in private categories become public. `_new_channel_overwrites` copies them, then denies Set Voice Channel Status to @everyone and to every role and member in them, and allows it to the bot's own member (Discord refuses an overwrite edit that sets a permission the bot lacks). Use Voice Activity is left alone (push-to-talk was removed at the user's request), so members talk normally and a category that denies it still does; `tests/test_locking.py` checks both. Lock, Unlock and `hand_over_lock` change only Connect.
- The control panel (`HostControlsView`, `tempvoice:<action>`), the naming prompt (`NamingPromptView`, `tempvoice:name` and `tempvoice:end`) and the interview message (`InterviewView`, `tempvoice:interview:*`) are persistent views registered once in `setup_hook`; `InterviewView()` with no stage has all three buttons so it handles every stage. Their buttons act on `interaction.channel_id`. `post_control_panel` and `post_naming_prompt` stop the copy they send, and `interview_view` returns a stopped view, so discord.py does not keep one view in memory per message.
- A modal opened from a message's button can edit that message with `interaction.response.edit_message`, which the interview popups use.
- Discord always labels a modal's submit button "Submit"; a bot cannot change it.
- The client is created with `max_ratelimit_timeout=30` (the smallest discord.py allows). A request that would wait longer, such as a third rename within 10 minutes, raises `discord.RateLimited`, which `DiscordVoicePlatform` turns into `TryAgainLater` (creating a channel included). The crown methods catch it instead.
- **That setting triggers a discord.py bug** ([#10559](https://github.com/Rapptz/discord.py/issues/10559), open, not fixed in 2.7.1): `Ratelimit.acquire` refuses any request whose bucket resets more than the timeout away, even with requests left. `adapters/driving/discord/rate_limits.py` patches `acquire` to refuse early only when the bucket is exhausted; `TempVoiceClient.__init__` applies it. `tests/test_rate_limits.py` fails when a discord.py release fixes the bug; then delete the workaround. Do not remove `max_ratelimit_timeout` instead.
- Discord only lets a bot mute, unmute, move or disconnect members who are in voice, and answers error code 40032 otherwise.
- Discord answers every request about a voice channel the bot cannot Connect to with 403 Missing Access (50001), even edits and deletion. So any change to permission overwrites must leave the bot able to connect; `tests/test_locking.py` checks this for Lock.
- Discord never lets a bot change the server owner's nickname, and only lets it change the nickname of members whose highest role is below the bot's (with Manage Nicknames). Configure.md tells admins to put the bot's role above their members' roles.
- On Python 3.14, `discord.utils.escape_markdown` triggers a `DeprecationWarning` from inside discord.py. It is harmless.
- Put `TextInput`s and `Select`s in a modal inside `discord.ui.Label`. A `TextInput`'s own `label` is deprecated since discord.py 2.6; `required` only applies in modals.
- Building a `View` or `Modal` needs a running event loop, so tests build them inside `asyncio.run` (`build` in `tests/test_popups.py` and `tests/test_interview_ui.py`).
- The client only uses the `guilds` and `voice_states` intents, neither of them privileged. discord.py caches every member who is in a voice channel, so `guild.get_member` returning `None` means the member is not connected to voice (`fetch_member` still finds them, without a privileged intent).

## Database schema

The schema is in `bot/adapters/driven/sqlite/dbscript.sql`, and `SqliteChannelRepository.open` runs it on every start-up. It has one table, `temp_channels`, with one row per channel the bot created. The row holds the channel's host (its creator, or who they gave the interviewer tag to), its interviewer (NULL until the host takes or gives the tag; a CHECK keeps it equal to the host), its start and end times, the name and topic it was created with (always its temporary name, such as "🎤Nikhil's Mock Interview", and no topic), and the ID of the message with the control buttons (`control_message_id`, not filled in yet). The script uses `IF NOT EXISTS` throughout, so running it again is harmless, but it also means a change to a table or index does not alter an existing database. It sticks to SQL that Postgres also accepts.

Rows are kept after the channel is deleted: closing a channel sets `ended_at` with `CURRENT_TIMESTAMP` and does not delete the row. Any query for current channels must filter on `ended_at IS NULL`.

A partial unique index on `host_id WHERE ended_at IS NULL` enforces one open channel per host in the database too.

The user decided not to record muted guests in the database, so do not add a table for them. Interview timers and nicknames are not stored either.

## Configuration and deployment

- Settings come from `.env` (ignored by git): `DISCORD_TOKEN`, `TRIGGER_CHANNEL_IDS` (comma-separated; parsed by `main.parse_channel_ids`), and optionally `BUG_REPORT_CHANNEL_ID` (`main.parse_optional_channel_id`) and `DATABASE_PATH` (default `bot.db`). `.env.example` documents them.
- The bot needs these permissions: View Channels, Send Messages, Embed Links, Connect, Manage Channels, Manage Roles (locking, and denying Set Voice Channel Status in new channels), Manage Nicknames (the crown), Move Members, Mute Members and Set Voice Channel Status. Its role must be above the members' roles for the crown.
- The deployment target is **Ubuntu 20.04.6 LTS** (see `docs/Documents.md`). Ubuntu 20.04's system Python is 3.8, so the deployment instructions provision Python through uv (`uv python install`) and not through apt.
