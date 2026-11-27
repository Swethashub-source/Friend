# Friend private beta: instructions for testers

You are testing a Windows desktop activity companion. This beta supports accounts, optional
activity tracking, uploads, editable reminder rules and reminder popups while Friend is running.
No Python, VS Code, SQL or Supabase administrator access is needed.

## Start

1. Obtain the versioned ZIP and release notes from the person who invited you. Verify the release
   ID and supplied SHA-256 if needed using `Get-FileHash -Algorithm SHA256 <zip-path>`.
2. Extract the entire ZIP into a permanent folder you control. Keep `Friend.exe`, `_internal`,
   `.env` and `START_HERE.txt` together. Do not run the app inside the ZIP.
3. Double-click `Friend.exe`. If Windows or your organization blocks it, report the message to
   the publisher; do not disable device security to run it.
4. Open Account. Use your own email/name/password to create an account, confirm the email, then
   return to Friend to sign in. Do not share someone else's account. This beta allows one account
   to claim a Friend installation; a second account on the same installed copy must be released by
   the administrator first. If email does not arrive, contact the beta organizer.
5. Read Activity's description and enable tracking only if you choose. Windows startup is a
   separate optional choice on Account.

## What is collected

Tracking uses elapsed time since Windows keyboard/mouse input plus lock/power signals. It saves
interval start/end times and estimated active/idle seconds. It does not collect typed keys, mouse
coordinates, window titles, browser history, screenshots, clipboard, microphone or camera data.
Your name/email, account registration, saved reminders, and character metadata are also stored.
Saving a character uploads a private copy of the selected image to your account and keeps a local
cache. Moving/deleting the original is safe after a successful save. Older images need to be
selected and saved once to back them up. Project administrators can access
cloud records; other ordinary users should not see yours.

Remembered tokens and unsent activity intervals are encrypted locally. Pausing stops new
collection; existing queued records may finish uploading. Pausing, quitting or signing out does
not delete earlier cloud records. Request data/account deletion from the beta organizer; a
self-service deletion screen is not available yet.

## Try these checks

| Check | Expected result |
|---|---|
| Start without enabling tracking | Tracking remains off. |
| Enable tracking, use the computer for 2 minutes | Active duration starts accumulating; an upload appears after a checkpoint and network cycle. |
| Leave computer untouched beyond the idle threshold | State changes to idle. Default threshold is 5 minutes. |
| Pause for 2 minutes, then resume | The paused period is not newly tracked. |
| Lock/unlock; then sleep/resume | Tracking pauses while suspended and resumes according to your previous choice. |
| Disconnect internet after signing in, then reconnect | Pending uploads accumulate, then drain. A fresh offline start cannot authenticate. |
| Close the window | Friend normally remains in the tray. Use Open Friend to return. |
| Quit through the tray, then reopen | Tracking stops on Quit; login/consent restore after successful authentication. |
| Enable startup and restart Windows | Friend starts after Windows sign-in in the tray. |
| Save or edit a reminder | It remains after refresh; fixed-time reminders pop up when due while Friend is running. Active-use reminders pop up after their configured active interval when tracking is enabled. |

Daily history uses UTC. The current tracking counters and cloud daily totals have different
time ranges, so they need not match exactly. Use refresh to load recent cloud data.

## Report a problem

Send this information privately to your beta organizer:

```text
Release ZIP name:
Windows version and CPU architecture (Settings > System > About):
Date/time and timezone:
Action I took:
What I expected:
What actually happened / safe error message:
Tracking enabled? Online or offline? Recently locked/asleep?
Can I reproduce it? Steps:
How much does this block me? Minor / workaround available / cannot continue
```

Do not send passwords, tokens, private app-data folders, or screenshots containing other personal
information. Optional feedback after a week: Was Friend useful? What was confusing? Would you
keep using it? Which single improvement matters most?

## Stop testing

Pause tracking, disable Windows startup in Account, then use **Quit Friend** in the tray.
Use Sign out first if you want remembered login removed. If you want uploaded data erased, ask
the organizer. Moving/deleting the program folder alone does not delete cloud records or the
separate private application-data files. Do not copy private files to another person or laptop.
