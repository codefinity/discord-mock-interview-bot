"""Commands: driving ports for the use cases that change something.

A command changes Discord, the database, the muted guests or the interview
timers, and returns at most what the caller needs to reply: CreateChannel
returns the new channel's ID, SetNameAndLimit and RenameChannel the name they
set, and TakeInterviewerTag and GiveInterviewerTag whether the crown could be
shown.
"""
