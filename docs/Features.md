# Features of the BOT

This bot is for mock interviews. It is a copy of the co-working space bot (discord-co-working-space-bot), whose trigger channel is "Create Your Workspace". Its trigger channel is "Create Mock Interview". It works the same way, except that a new channel is called "🎤<member>'s Mock Interview" (see 1a), the naming message's button that ends a channel is called "Delete channel" (see 1h), the user limit is 2 to 6 people, because an interviewer interviews at most 5 people at a time (see 1b, 1e and feature 4), the host can take the interviewer tag or give it to a guest, who then hosts the channel, and the interviewer has a crown before their name (feature 10, in place of Transfer Ownership), the host sets the interview time with a button and can add time, with a countdown everyone sees, and the channel is deleted 2 minutes after the interview is over (feature 11, in place of the pomodoro timers), and members talk normally, without push-to-talk (the user's request, see 1a).

## 1. Create new voice channel
When a member joins one of the voice channels whose ids are listed in the .env file (the trigger channels, such as "Create Mock Interview"), it should

a. Create a new voice channel in that trigger channel's category, called "🎤<member>'s Mock Interview" for now, with the member's name in the server (for example "🎤Nikhil's Mock Interview"). Move the member into it and make them its host. Anyone who can join a trigger channel can create a channel (the user's request); the bot checks no roles.
Members talk normally, with voice activity: the bot does not make anyone use push-to-talk (the user's request) and posts no push-to-talk card. The channel keeps its category's Use Voice Activity setting, so a server or category that requires push-to-talk still does.
Every room's name starts with 🎤, so members can tell these rooms from the server's own channels. The bot also puts it in front of the names the host chooses (in e and with Rename), so the host types only the rest, up to 98 characters, and the popups say so. A 🎤 the host types at the start is dropped, so a name never starts with two.
b. Set the initial number of people allowed to 2 (an interviewer and one candidate), the default of the user limit choice in e.
c. Record when the channel started.
d. If a bug report channel is set in the .env file (BUG_REPORT_CHANNEL_ID) and is in the same server, first post "In case you find any bugs in the bots, please report it in the #channel channel." in a card of its own in the new channel's text chat, where #channel is a link to that channel. Then post a message in the new channel's text chat that asks the host to choose the channel's name and user limit, with a "Change name and limit" button. Only the host can use it. (Discord only lets a bot open a popup in reply to a click or a command, not when someone joins a voice channel, so the popup needs this button.) The message shows a countdown of the 2 minutes the host has to do so (see g): a bar of 10 squares and the time left (2:00, 1:55, ...), redrawn every 5 seconds. The bar shrinks as time runs out, and turns from green to yellow (from 1:00) to red (in the last 20 seconds). The message also gives the time at which the channel will be deleted.
e. When the host clicks the button, ask for the channel name and user limit in a popup. The name starts empty and is required. The user limit is a choice of 2 to 6 people, each shown with the candidates it makes room for ("3 people: interviewer + 2 candidates"), with 2 chosen by default; it counts everyone in the channel, the interviewer included. When they submit it, rename the channel, set its user limit, delete the message, post the control panel (see Host controls), and then post the interview message (feature 11). Discord labels the popup's button "Submit", and a bot cannot change that label.
f. A member can host only one channel at a time. If they already host a channel that still has people in it, the bot creates no channel. It tells them so in the trigger channel's text chat, with a link to their channel, and deletes that message when they leave the trigger channel. They can get a new channel once everyone has left the old one. If their old channel has nobody in it, or no longer exists (for example, it emptied while the bot was offline), the bot closes it and creates the new one.
Discord limits how many channels a bot can create in a server in about a day (a few thousand). If the limit is reached, the bot creates no channel, and tells the member in the trigger channel's text chat when they can try again (the same message as in f, deleted when they leave).
g. If the host has not submitted the popup within 2 minutes of the channel's creation, delete the channel, which disconnects everyone in it, and record its end. Submitting it in time keeps the channel, even if Discord then refuses the rename. The bot remembers which channels are waiting for a name only in memory, so if it restarts during those 2 minutes, it keeps the channel.
h. Next to the "Change name and limit" button (see d), the message has a red "Delete channel" button. When the host clicks it, delete the channel, which disconnects everyone in it, and record its end. Only the host can use it; anyone else who clicks gets a private refusal. The bot sends no reply when it ends the channel, because its text chat goes with it.

## 2. Delete the voice channel
When everyone leaves the voice channel, the channel should automatically get deleted, and the bot should record when it ended. The channel is also deleted 2 minutes after its interview is over (feature 11).
If an admin deletes the channel by hand, or the channel empties while the bot is offline, the bot records the end when it notices (see Architecture.md).
However the channel ends, its interviewer loses their crown (feature 10).

## Host controls (features 3 to 10)
Once the host has named the channel (feature 1e), the bot posts a control panel in its text chat with these buttons: Rename, Set limit, Lock, Unlock, Kick, Mute, Unmute, Take interviewer tag and Give interviewer tag. Everyone in the channel can see the panel, but only the host can use it; anyone else who clicks gets a private refusal. The panel names the host, and, once there is one, says they are the interviewer, with 👑.
The panel has no button to end the channel. The host can end it straight away only from the naming message (feature 1h), before naming it. After that, the channel ends when the interview is over (feature 11) or when everyone has left (feature 2).

## 3. Rename the channel
The host can rename the channel
Rename opens a popup with the current name filled in, without the 🎤, which the bot adds back. Discord allows a channel to be renamed only twice every 10 minutes; past that, the bot tells the host how long to wait.

## 4. Set Number of users
The host can set the number of people allowed in the channel
Set limit opens a popup with a choice of 2 to 6 people, the same as the naming popup (feature 1e), with the channel's current limit chosen. The limit counts everyone in the channel, the interviewer included, so an interviewer can interview at most 5 people at a time (the user's request). If the current limit is something else, for example because an admin changed it in Discord, nothing is chosen and the host picks one.

## 5. Kick users
The host can kick guests
Kick shows the host a list of the other members in the channel, and disconnects the one they choose. A kicked guest can join again unless the channel is locked.

## 6. Lock channnel
The host can lock channel
After Lock, nobody new can join except the host; members already in the channel stay.

## 7. Unlock channel
The host can unlock channel
After Unlock, anyone who could join before the lock can join again.

## 8. Mute guest
The host can mute guest
Mute shows the guests who are not muted, and server-mutes the one the host chooses. The mute is lifted as soon as the guest is in voice outside this channel. A guest who disconnects is unmuted the next time they join a voice channel; if the bot restarts in between, a moderator has to unmute them. Muted guests are not recorded in the database.

## 9. UnMute guest
The host can UnMute guest
Unmute lists only the guests the host muted with the panel in this channel since the bot last started, so a guest muted by a moderator is not offered and the host cannot undo a moderator's mute.

## 10. The interviewer tag
The host can take the interviewer tag, or give it to a guest (the user's request)
The interviewer tag says who interviews in the channel. The interviewer is shown with a crown before their name (the user's request): the bot changes their server nickname to "👑 <their name>", such as "👑 Nikhil" (cut short to fit Discord's 32 characters). A crown already at the start of their name is not doubled. The interviewer is always the channel's host: a new channel has no interviewer until its host takes the tag or gives it away.
- Take interviewer tag (green) gives the host the tag, and the crown. The bot tells the host privately, posts "👑 @host is the interviewer." in the text chat without pinging anyone, and edits the panel to say so. A host who has the tag already is told so.
- Give interviewer tag shows the host a list of the other members in the channel, except bots, and gives the one they choose the tag and the crown. They also become the host, and from then on only they can use the panel (the user's request). The old host becomes a guest and loses their crown, if they had it; they can stay in the channel, and they can create a channel of their own. The bot edits the panel to name the new interviewer, and posts a message in the text chat that pings them. The new interviewer can give the tag on in the same way.
  - A member can host only one channel at a time, so the bot refuses a guest who hosts another channel that people are still in. If their other channel is empty or gone, the bot closes it and goes ahead.
  - A bot cannot be the interviewer, because the interviewer hosts the channel and a bot cannot use the panel.
  - If the channel is locked, it stays locked, but it now lets the new host join and no longer the old one, as if the new host had locked it. Members already in the channel stay. If Discord refuses the change for now (it limits how often a channel can be edited), nothing changes and the host is told when to try again.
  - If the host muted the new host with the panel, the bot lifts that mute, because the new host cannot unmute themselves. A mute applied by a moderator stays.
  - The name and user limit stay as they are. The database records the new host and interviewer in the channel's row, and does not keep who hosted it before.
Discord does not let a bot change the nickname of the server's owner, or of a member whose highest role is not below the bot's, and the bot needs Manage Nicknames. When it cannot show the crown, the member still has the tag and the controls, and the bot tells the host it couldn't put the crown before the name. The panel still names the interviewer with 👑.
The crown comes off when the tag goes to someone else, and when the channel ends, however that happens (feature 2): the bot gives the member back the nickname they had before (none if they had none). If they changed their name meanwhile, so it no longer starts with the crown, the bot leaves it alone. The bot remembers the nicknames it replaced only in memory; after a restart it takes the crown off the name the member has, and if what is left is just their own name, it leaves them without a nickname.

## 11. The interview timer
The host sets the interview time with a button, and can add time (the user's request)
After the control panel (feature 1e), the bot posts the interview message in the text chat. Everyone in the channel can see it, but only the host can use its buttons; anyone else who clicks gets a private refusal.
- Before the time is set, it says so, with a green "Set interview time" button. The button opens a popup with one required choice, "Interview length": 15, 20, 30 or 45 minutes, 1 hour, 1 hour 15, 1 hour 30, 2 hours, 2 hours 30 or 3 hours, with 45 minutes chosen to start with. When the host submits it, the interview starts at once.
- While the interview runs, the message shows a visual countdown (the user's request): a bar of 10 squares that shrinks and turns from green to yellow (from half the time left) to red (in the last fifth), next to the time left as a clock (44:50, or 1:29:50 from an hour), redrawn every 10 seconds, on whole steps. It also says how long the interview is and when it ends, as Discord timestamps, which count down by themselves in each member's own time zone. The message has a blue "Add time" button and a red "End interview" button. The bot also posts "⏱️ The interview has started: 45 min, until 15:45." in the text chat.
- Add time opens a popup with one required choice, "Time to add": 5, 10, 15, 20, 30 or 45 minutes, or 1 hour, with 10 minutes chosen to start with. The time goes on the end of the interview. An interview lasts at most 4 hours in all, so the popup offers only what it can still take, and the bot refuses more. The bot redraws the countdown at once and posts "⏱️ @host added 10 min. The interview now ends at 16:00." without pinging anyone. Time can be added only while the interview runs.
- End interview asks the host, in a reply only they see, to confirm ("End the interview now? Everyone then has 2 min to wrap up, and then the channel is deleted."), with a red "End interview now" button. Once confirmed, the interview is over at once.
When the interview is over, because its time is up or the host ended it (the user's request), the interview message says "✅ Interview over" and when the channel will be deleted, and loses its buttons. The bot posts a new message that mentions the host, with a 2-minute countdown, redrawn every 5 seconds like the naming countdown: "⏰ The interview is over. Wrap up and say goodbye: this channel will be deleted at 15:47, which disconnects everyone in it." When the 2 minutes are up, the bot deletes the channel, which disconnects everyone in it, records its end, and takes the interviewer's crown off. The interview cannot be extended or set again once it is over.
A channel whose time is never set stays until everyone leaves (feature 2).
The bot remembers each channel's interview only in memory, like muted guests. If it restarts, it forgets the interview, its countdown stops, and the channel is not deleted when the time is up. The interview message's buttons then say the time isn't set, the message shows "Set interview time" again, and the host can set a new time.

## Open questions
- If the host leaves without giving the interviewer tag to someone (feature 10) while guests stay, nobody can control the channel, and the host cannot create a new channel until that one ends (unless the interview time is set, and the channel is deleted when it is over). Should control pass to another member by itself, or should a member be able to claim it?
- The crown is the interviewer's server nickname, so it shows everywhere in the server, not only in the channel, until the tag moves on or the channel ends. Should it come off while the interviewer is out of the channel?
