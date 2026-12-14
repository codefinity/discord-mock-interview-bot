# Mock interview bot for Discord

This Discord bot gives members their own voice channel for a mock interview whenever they need one. Anyone joins the "Create Mock Interview" voice channel, and the bot creates a channel for them, moves them into it and makes them its host. The host picks the channel's name and how many people it holds: the interviewer and up to 5 candidates. The host takes the **interviewer tag**, which puts a 👑 crown before their name, or gives it to someone else, who then runs the channel. They set the interview time with a button, everyone sees the countdown, and time can be added. When the interview is over, the bot counts down 2 minutes and then deletes the channel.

It is a copy of the co-working space bot (the one behind "Create Your Workspace"), and works the same way, except that new channels are called "🎤<name>'s Mock Interview", the user limit is 2 to 6 people (an interviewer interviews at most 5 people at a time), the control panel has interviewer tag buttons instead of **Transfer Ownership**, the channel has an interview timer instead of pomodoro timers, and members talk normally, without push-to-talk.

## How it works

1. Anyone joins a **trigger channel**, such as "Create Mock Interview", one of the voice channels you choose. The bot creates a voice channel called "🎤<their name>'s Mock Interview" in that trigger channel's category, with the category's permissions and a user limit of 2. It moves the member into the channel and makes them its host.
2. In the new channel's text chat, the bot posts a reminder to report bugs, with a link to your bug report channel if you set one. Then it posts a message that asks the host to name the channel, with a countdown: the host has **2 minutes**. A bar of coloured squares shrinks and turns from green to yellow to red, next to the time left, redrawn every 5 seconds.
3. The host clicks **Change name and limit**. A popup asks for the channel's name, which is required, and how many people it holds: from "2 people: interviewer + 1 candidate" to "6 people: interviewer + 5 candidates", with 2 already chosen. The bot puts 🎤 in front of every room's name, including the one the host chooses. The bot then replaces the message with a control panel (see Host controls), followed by the interview timer (see The interview).
4. Instead, the host can click **Delete channel** on that message to delete the channel straight away.
5. If the host hasn't submitted the popup when the 2 minutes are up, the bot deletes the channel, and everyone in it is disconnected.
6. When the interview is over, or when everyone has left, the bot deletes the channel.

You can have several trigger channels, for example one per category, or one in each server the bot is in. Each one creates channels in its own category.

## Host controls

Everyone in the channel can see the control panel, but only the host can use it. Anyone else who clicks a button gets a refusal that only they can see.

| Button | What it does |
|---|---|
| Rename | Opens a popup with the current name filled in, without the 🎤, which the bot adds back. Discord allows only two renames every 10 minutes. After that, the bot tells the host how long to wait. |
| Set limit | Sets how many people can be in the channel: 2 to 6, the interviewer included, so at most 5 candidates. The popup starts with the current limit chosen. |
| Lock | Stops anyone new from joining, except the host. People already in the channel can stay. |
| Unlock | Lets anyone who could join before the lock join again. |
| Kick | Disconnects a guest the host chooses. They can rejoin unless the channel is locked. |
| Mute | Server-mutes a guest the host chooses. The mute is lifted when the guest moves to a different voice channel, or the next time they join voice after disconnecting. |
| Unmute | Lifts a mute that the host applied with the panel. Only those guests are listed, so the host can't undo a mute applied by a moderator. |
| 👑 Take interviewer tag | Makes the host the interviewer, with a crown before their name: "👑 Nikhil". |
| 👑 Give interviewer tag | Makes a guest the interviewer, with a crown, and the host. The host picks them from a list of the other members in the channel, bots left out. From then on only the new interviewer can use the panel, and the bot says so in the text chat. The old host loses their crown, stays in the channel as a guest, and can create a channel of their own. A locked channel stays locked, but it now lets the new host in instead of the old one. The bot refuses a guest who already hosts another channel that people are in. |

The crown is the interviewer's server nickname: the bot changes it to "👑 <their name>" and gives them their old nickname back when the tag goes to someone else or the channel ends. Discord doesn't let the bot change the server owner's nickname, or the nickname of anyone whose highest role is above the bot's. Such a member still gets the tag and the controls, and the control panel names them with 👑.

## The interview

After the control panel, the bot posts the interview timer, which everyone in the channel can see. Only the host can use its buttons.

1. The host clicks **Set interview time** and chooses how long the interview lasts, from 15 minutes to 3 hours (45 minutes is chosen to start with). The countdown starts as soon as they click **Submit**.
2. While the interview runs, the message shows a bar of coloured squares that shrinks and turns from green to yellow to red, next to the time left (44:50, or 1:29:50 from an hour), redrawn every 10 seconds, and when the interview ends, in each member's own time zone.
3. **Add time** adds 5 minutes to 1 hour to the end of the interview (10 minutes is chosen to start with). An interview lasts at most 4 hours in all. The bot tells the channel the new end time.
4. **End interview** ends it early, after the host confirms.
5. When the time is up, or the host ends the interview, the bot posts a message with a **2-minute countdown** so everyone can wrap up and say goodbye. Then it deletes the channel, which disconnects everyone, and takes the interviewer's crown off.

If the host never sets the time, the channel stays until everyone leaves.

## Limitations

- The bot keeps mutes in memory only, so a restart forgets them. A guest who is muted when the bot restarts stays server-muted until a moderator unmutes them.
- The bot keeps the interview timers in memory too. If it restarts during an interview, the countdown stops and the channel isn't deleted when the time is up; the timer's buttons then show **Set interview time** again, so the host can start a new countdown.
- The bot also keeps the 2-minute naming countdowns in memory. If it restarts during one, it keeps that channel, even if the host never names it.
- The bot doesn't make anyone use push-to-talk, but it can't change a member's Discord app. Members who switched their **Input Mode** to **Push to Talk** for the co-working space bot are still on it here; they set it back to **Voice Activity** in **User Settings > Voice & Video**. A category that denies Use Voice Activity still requires push-to-talk in the channels it holds.
- The crown is part of the interviewer's server nickname, so it shows everywhere in the server while they have the tag, not only in the channel. If the bot restarts while someone wears it, it still takes the crown off later, but if their nickname was just their own name, they are left with no nickname, which Discord shows the same way.
- Discord limits how many channels a bot can create in each server in about a day, to a few thousand. If a server ever reaches it, members who join a trigger channel are told when they can try again.
- A member can host only one channel at a time. If they leave their channel while others stay in it, they can't create a new one until it ends, unless they first give the interviewer tag to a guest. If they join a trigger channel meanwhile, the bot tells them so in its text chat.
- The host stays the host even after leaving, unless they gave the interviewer tag to a guest first. Nobody else can use the controls or claim them.
- If the bot is offline when a channel empties, it deletes the channel when it starts again.

## What the bot stores

The bot keeps a small SQLite database with one row for each channel it created. Each row holds the channel's ID, the server's ID, the host's user ID (the current host, after the interviewer tag was given away), the interviewer's user ID (the host, once they take or give the tag), the name the channel was created with (such as "🎤Nikhil's Mock Interview"), and when the channel started and ended. Rows are kept after their channel ends. The bot does not store messages, mutes, interview times, nicknames, which guests were in a channel, or who hosted it before.

## Getting started

1. [Configure](docs/Configure.md): create the bot in Discord, invite it to your server, set up the trigger channels and fill in the `.env` file. Put the bot's role above your members' roles, so it can show the interviewer's crown.
2. [Install](docs/Install.md): install the bot on your own computer and run it there.
3. [Deploy](docs/Deploy.md): run the bot as a service on an Ubuntu 20.04.6 LTS server.

## Development

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.14.

```sh
uv sync          # install Python 3.14 if needed, and the dependencies
uv run pytest    # run the tests (they don't connect to Discord)
uv run main.py   # run the bot (needs a .env file)
```

These documents describe the design:

- [Features](docs/Features.md): what the bot does, and the questions still open.
- [Architecture](docs/Architecture.md): the hexagonal design that the code follows.
- [Technology](docs/Technology.md): the libraries and tools used.
