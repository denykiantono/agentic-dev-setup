# Instructions for Claude

This repo sets up one person's AI coding workflow on a new computer. They are not always familiar with tmux or shell terms, so explain in plain words what you are doing and what they will see.

## Setting up a computer

1. Run `./install check`. Lines that end in `is not there yet` or `misses our lines or has an older version` are normal before step 3, which puts those in place. So are the two of the top bar about `claude-sidebar` and about an extension that is not switched on. Act on the other lines with `MISSING` now, such as those about tmux, Python or a Ghostty that is too old: they say what to do. Ask before installing software such as tmux or Ghostty. On a Mac that is `brew install tmux` and `brew install --cask ghostty`.
2. Run `./install --dry-run` and read the result. Look for lines starting with `note`: they mean a setting on this computer clashes with ours, or that something optional is missing. Explain it and let the person choose. If a note says that `~/.local/bin` is not on the PATH, offer to add it; until a new shell has it, type `claude-sidebar` and `claude-comeback` in steps 3, 6 and 7 with that folder in front, as in `~/.local/bin/claude-sidebar reload`. Their own colours for tmux, their own left side or list of tabs in its bar, and their own line for copying with the mouse (`MouseDragEnd1Pane`) get no note, although ours normally replace them while installed: look in their tmux settings and tell them.
3. Run `./install`. Each improvement ends by saying what to do next. If tmux was already running, that is `claude-sidebar reload` and then `tmux source-file ~/.tmux.conf` (or the other file that the installer names), and `claude-comeback adopt` for Claudes that are already open.
4. Run the checks, one after the other: `python3 improvements/claude-sidebar/tests/run.py`, `python3 improvements/look/tests/run.py`, `python3 improvements/claude-comeback/tests/run.py`, `python3 improvements/claude-menu/tests/run.py` and `python3 improvements/terminal-fixes/tests/run.py`. The sidebar's takes two and a half minutes on a laptop, and longer on a slow computer; the menu's a minute and three quarters, comeback's one minute, the look's half a minute and the terminal fixes' fifteen seconds. They touch nothing of theirs. Everything should pass. On a Mac, a failure can also come from the check itself, because the checks have run there far less than on Linux: each README says under "Tested on" what has run where. In the sidebar's README, "Open on a Mac" follows it: the checks of the demo that fail on GitHub's Mac, what is known about them, what to try first, and what to look at in the first real window. Read that before you change anything on their computer because of a failed check. On Linux with GNOME, also run `python3 improvements/claude-topbar/tests/without_desktop.py`, never `run.py` next to it (it starts a hidden desktop, which can crash the one they are working in), and tell them how to see it: save their work, then log out and in again.
5. Ask them to quit Ghostty completely and open it again. Closing the window is not enough on a Mac. If you are running inside Ghostty yourself, tell them this ends your session too, unless you run in tmux (then `echo $TMUX` prints something, and your tab is still there). To bring it back, they open Ghostty, go to the folder of this repo with `cd` (give them the whole path) and type `claude --continue` there: that continues the last conversation of the folder it is started in. Give them the path and the command before they quit. Steps 6 to 8 follow then.
6. Check the parts the tests cannot: ask them to send a message to a Claude and confirm that it changes from Working to Finished, then to press their tmux prefix (`Ctrl-b` unless they changed it) and then `a`, go to that row with the arrows and press `x`, and confirm that it becomes Your turn. Then ask them to switch to another app while a Claude works and confirm that a notification appears. With GNOME, also ask whether the dancer in the top bar moves meanwhile, and whether a click on a card in its list opens that Claude. On a Mac, notifications for Ghostty must be allowed in System Settings. Then ask them to press the prefix and then Space, and confirm that the menu opens. Last, run `claude-comeback` and check that the Claude they just used is listed under "Open now": those come back after a restart.
7. Ask whether Claude should end its answers with what it leaves for them, which the sidebar then collects in For you. It is off, because it adds a few sentences to the context of every conversation. If they want it: `claude-sidebar set for_you on`. It works in conversations that start after that.
8. Ask whether they also want `improvements/terminal-tools`. It changes more, so follow its README with them.

If something does not work on this system, fix it in this repo rather than only on this computer, run the checks again, and offer to commit it.

The sidebar is two files: `claude-sidebar` is the program, and `claude-sidebar-views.py` next to it draws everything. After a change to either, run its installer and then `claude-sidebar reload`.

## Rules

- Never replace a whole settings file. Add or remove only the lines that belong to an improvement.
- Nothing private goes in this repo: no logins, tokens, email addresses, real project or client names. Use made-up names in tests and examples.
- Ask before pushing.

## Adding an improvement

1. Make a folder in `improvements/` with a `README.md`: the problem, what it does, how to use it, why it was made this way, and how to check that it works.
2. If a script can set it up, add an `install.py` that understands no argument, `--dry-run`, `check` and `uninstall`. `./install` finds it by itself. It must be safe to run twice, back up what it changes, and work on Linux and macOS. `improvements/settings_files.py` has the shared parts for that.
3. Add a row to the table in `README.md`.
