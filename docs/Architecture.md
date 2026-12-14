# Architecture to be followed

## Hexagonal Architecture

The core holds the business logic and defines ports (interfaces) for everything it needs from outside. Adapters connect the core to the outside world:

```
Discord -> Driving adapters -> Core -> Driven adapters -> Discord, database
```

The core never imports `discord` or a database driver.

## Driving Adapters

All input comes from Discord, through discord.py. There is no REST API, because nothing outside Discord calls the bot. If something outside Discord ever needs to, add a new driving adapter for it; the core does not change.

Discord adapter (`adapters/driving/discord/`), which calls the core only through driving ports:
- Event handlers:
  - A member joins or leaves a voice channel (`on_voice_state_update`).
  - A channel is deleted, by an admin or by the bot (`on_guild_channel_delete`).
  - The bot connects (`on_ready`), which runs the reconcile use case.
- UI: Discord embeds, buttons and popups (modals). The UI has its own folder, `adapters/driving/discord/ui/`, with one module per feature, kept apart from the event handlers. It is still part of this adapter: like the event handlers, it calls the core only through driving ports.

Discord only lets a bot open a popup in reply to an interaction, such as a button click. Joining a voice channel is not an interaction. So the bot creates the channel with a temporary name ("🎤<host>'s Mock Interview"), and posts a button in it that opens the popup for its name and user limit (see Features.md). For the same reason, when the bot creates no channel for a member, it tells them in the trigger channel's text chat, and deletes that message when they leave.

## Core

- `domain/`: the temporary channel entity and the business rules, such as the starting user limit of 2 and the user limits of 2 to 6 the host can choose (the interviewer and up to 5 candidates) in `temp_channel.py`, and the interview timer's limits, its 2-minute wrap-up and the interviewer's crowned nickname in `interview.py`.
- `ports/`: the interfaces that the core defines. Every method is async (`async def`), because discord.py runs on asyncio and a blocking call would stall every other event.
  - `driving/`: what the core offers to driving adapters. There is one port per use case, together with its request type, split into commands and queries (see Commands and Queries). The use cases implement these ports.
    - `commands/`: `create_channel.py` (feature 1: creating a channel, then naming it), `host_controls.py` (features 3 to 10, the interviewer tag included), `interview.py` (feature 11: setting the interview time, adding to it, ending it, and deleting the channel once it is over) and `housekeeping.py` (feature 2 and other work the bot does by itself).
    - `queries/`: `host_controls.py` (what the popups and the control panel's lists show) and `interview.py` (features 10 and 11: the interviewer and the interview timer).
  - `driven/`: what the core needs from outside. Driven adapters implement these ports.
    - `ChannelRepository`: saves and loads temporary channels, and records the interviewer, who is also the host, when the host takes the tag or gives it to a guest.
    - `VoicePlatform`: makes changes in Discord: create, rename and delete channels; set the user limit; lock and unlock, and let a new host into a locked channel in place of the old one; move, disconnect, server-mute and unmute members; put the interviewer's crown before their name and take it off. It also reads a channel's current state: its name, user limit and members, and which of them are bots or server-muted.
    - `MutedGuests`: remembers which guests the bot has server-muted, and in which channel.
    - `UnnamedChannels`: remembers which new channels are still waiting for their host to name them.
    - `InterviewTimers`: remembers each channel's interview: when it started and when it ends.
- `use_cases/`: one folder per use case, split like the driving ports.
  - `commands/`: one for each feature in Features.md, plus `set_name_and_limit`, `close_channel` (the naming prompt's Delete channel button) and `close_unnamed_channel` (feature 1, naming or ending the channel), `take_interviewer_tag` and `give_interviewer_tag` (feature 10), `set_interview_time`, `add_interview_time`, `end_interview` and `close_finished_interview` (feature 11), `reconcile` and `release_mute`.
  - `queries/`: `get_hosted_channel`, `list_guests` and `get_interview`.
  - `host_access.py`, `empty_channels.py` and `channel_end.py` hold rules that several use cases share: the host and guest checks, closing a channel nobody is in, and recording a channel's end, which takes its interviewer's crown off.

Host-only use cases take the ID of the member who acted, load the channel from the repository, and refuse if that member is not the host. Every member in the channel can see and click the control buttons and the interview message's buttons, so hiding or disabling buttons does not count as a check.

## Commands and Queries

The core uses a light form of CQRS: use cases that change something (commands) are kept apart from use cases that only read (queries). There is no separate read database, no events and no command bus. Discord owns the current state, so a read model would be one more copy to keep in step, and the `UseCases` container given to the Discord client already plays the part of a bus.

- Commands change Discord, the database, the muted guests or the interview timers. They return at most what the caller needs to reply: `CreateChannel` returns the new channel's ID, `SetNameAndLimit` and `RenameChannel` the name they set, and `TakeInterviewerTag` and `GiveInterviewerTag` whether the crown could be shown. `SetInterviewTime`, `AddInterviewTime` and `EndInterview` return nothing, and the UI then asks `GetInterview` what to show.
- Queries never change anything. They return read models (frozen dataclasses defined with their port, such as `HostedChannel`, `Guest` and `Interview`), not domain entities.
  - `GetHostedChannel` returns the channel's current name and user limit, to fill in the Rename and Set limit popups. The Change name and limit button, and the interview message's buttons, run it only to refuse anyone but the host before a popup opens; the naming popup starts with an empty name and a user limit of 2.
  - `ListGuests` returns the guests the host can pick for Kick, Mute, Unmute or Give interviewer tag. For Unmute it applies the same rule as the `UnmuteGuest` command, so the list never offers a guest that a moderator muted. For Give interviewer tag it leaves out bots, which the `GiveInterviewerTag` command refuses.
  - `GetInterview` returns the channel's host, its interviewer, and its interview's times (when it started and ends, when the channel closes, and how much time can still be added), or None for a channel that is not open. It answers anyone, because everyone sees the countdown. The interview message's buttons ask it which stage the interview is at before they open a popup, and the client asks it at every redraw, so time added or an early end shows; the commands check again.
- Every host command and host query checks the host. The UI runs a query first, so it can refuse a member before asking them for input; the command checks again when it runs.
- The UI does not read Discord to decide what to show. It asks a query, so the rules behind the lists live in the core and are tested there.

## Driven Adapters

- Discord adapter (`adapters/driven/discord/`): implements `VoicePlatform` with discord.py. It is kept apart from the event handlers in `adapters/driving/discord/`, even though both use discord.py. A channel it creates gets its category's permission overwrites, except that nobody else may set its status. It shows the crown by changing the member's server nickname, and remembers the nickname it replaced, in memory, to give it back.
- SQLite adapter (`adapters/driven/sqlite/`): implements `ChannelRepository` with aiosqlite, and owns the schema (`dbscript.sql`). It must be replaceable with a Postgres adapter without any change to the core.
- Memory adapter (`adapters/driven/memory/`): implements `MutedGuests`, `UnnamedChannels` and `InterviewTimers` in memory, so a restart forgets muted guests, the channels waiting for a name and the interviews (see Data Ownership).

## Composition Root

`main.py` reads `.env`, builds the adapters, passes them to the use cases and starts the bot. It is the only file that knows whether SQLite or Postgres is in use.

## Data Ownership

Discord owns each channel's current state: its name, status (which the bot does not set), user limit, whether it is locked, and who is in it. It also owns each member's nickname, crown included. The database stores only what Discord does not know:
- the host of each channel: its creator, or the guest they gave the interviewer tag to;
- the channel's interviewer, if the host has taken the tag or given it away. The interviewer is always the host, and a check in the schema enforces it;
- when each channel started and ended;
- the name and topic the channel was created with. A channel is created with its host's name and no topic, so the topic is always empty;
- the ID of the message that holds the host's control buttons. The column exists but is not filled in yet: the buttons work without it.

Do not copy Discord's current state into the database. A copy goes out of date as soon as someone changes the channel in Discord.

Muted guests are not stored in the database, by the user's choice. The bot remembers them in memory, through the `MutedGuests` port, so that it can lift each mute later.

Nor are the channels waiting for their host to name them. The bot remembers them in memory, through the `UnnamedChannels` port. A restart forgets them, and those channels are then kept.

Nor are the interviews, which follow the same choice. The bot remembers each channel's interview in memory, through the `InterviewTimers` port. A restart forgets them: the countdown stops, the channel is not deleted when the time is up, and the interview message's buttons give way to Set interview time, so the host can start again. The task that redraws the countdown, posts the wrap-up countdown and then deletes the channel lives in the Discord client (`TempVoiceClient.follow_interview`), one per channel, and a restart stops it too. Like the naming countdown, the client keeps the time and the core decides: `CloseFinishedInterview` deletes the channel only if its interview's wrap-up time is over.

Nor are the nicknames the crown replaced: the Discord adapter keeps them in memory. After a restart it takes the crown off the nickname the member has instead.

## Keeping Discord and the Database in Step

The two can disagree. The bot may be offline when a channel empties, an admin may delete a channel by hand, or the bot may stop between creating a channel and saving its row.

- Reconcile: when the bot connects, record the end of open channels that no longer exist in Discord, and delete open channels that are empty and record their end.
- When an admin deletes a channel by hand, record its end. Discord reports every deleted channel, those the bot deletes too, so the same event also forgets the channel's interview, and the client stops following it.
- Every use case that ends a channel records the end through `end_channel` (`use_cases/channel_end.py`), which also takes the crown off the channel's interviewer, unless they are the interviewer of another open channel in that server.
- A member hosts one channel at a time. If the open channel they host has nobody in it, or no longer exists, it should already have been closed; creating a new channel closes it first, so a stale row never stops them. Giving the interviewer tag to a guest follows the same rule: `GiveInterviewerTag` refuses a guest who hosts another channel with people in it, and closes it first if it is empty or gone. The database also enforces the rule, with a unique index on the host of open channels.
- When creating a channel: create it in Discord, save its row, add it to `UnnamedChannels`, then move the host in. If saving fails, delete the Discord channel. If the host has left the trigger channel by then, delete the new channel and record its end. Otherwise it would stay empty for good, because the clean-up only runs when someone leaves.
- Naming countdown: `CreateChannel` adds the new channel to `UnnamedChannels` before it moves the host in, so the channel is never seen without its countdown. If creating the channel fails after that, `CreateChannel` takes it off the list again. The Discord client then posts the naming prompt and starts a timer that redraws the prompt's countdown every 5 seconds and, when `NAMING_TIME_LIMIT` (2 minutes) has passed, runs `CloseUnnamedChannel`, which deletes the channel and records its end if it is still waiting. `SetNameAndLimit` takes the channel off the list as soon as the host's answer is valid, before it changes anything in Discord, so the countdown cannot run out while the name is being changed. The timers live in the client only, so a restart cancels them; the list is forgotten too, so nothing is deleted late.
- Interview: when the host sets the time, adds to it or ends the interview, the UI asks the client to follow the interview again (`follow_interview`), replacing the task before. The task redraws the countdown every 10 seconds, reading `GetInterview` each time, until the interview is over; it then shows that, posts the 2-minute wrap-up countdown, waits until the wrap-up is over and runs `CloseFinishedInterview`, which checks the time again before deleting the channel. Deleting the channel makes Discord report it deleted, which cancels the task; the last step is shielded, so it still records the end and takes the crown off.
- Mutes: a server mute applies in every voice channel, so the bot lifts it as soon as the guest is in voice outside the channel they were muted in. Discord only lets the bot unmute members who are in voice, so a guest who disconnects is unmuted the next time they join a channel. If the bot restarts in between, it has forgotten the mute, and a moderator has to lift it.

## Folder Layout

```
bot/
  core/
    domain/         # temporary channel entity, interview and crown rules, errors
    ports/
      driving/
        commands/   # create_channel.py, host_controls.py, interview.py, housekeeping.py
        queries/    # host_controls.py, interview.py
      driven/       # ChannelRepository, VoicePlatform, MutedGuests, UnnamedChannels, InterviewTimers
    use_cases/      # host_access.py, empty_channels.py and channel_end.py, shared by use cases
      commands/     # one folder per command
      queries/      # one folder per query
  adapters/
    driving/
      discord/      # event handlers, and the UseCases the client is given
        ui/         # create_channel.py, host_controls.py, interview.py, countdown.py, messages.py
    driven/
      discord/      # VoicePlatform implementation
      sqlite/       # ChannelRepository implementation, dbscript.sql
      memory/       # MutedGuests, UnnamedChannels and InterviewTimers implementations
main.py             # composition root
```

## Database

SQLite. Postgres later, through a new driven adapter.
