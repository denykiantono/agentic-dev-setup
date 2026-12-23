# Instructions for Claude

This repo sets up one person's AI coding workflow on a new computer. They are not always familiar with tmux or shell terms, so explain in plain words what you are doing and what they will see.

## Setting up a computer

1. Run `./install check`. It lists what is missing, with the command that fixes it. Ask before installing software such as tmux or Ghostty. On a Mac that is `brew install tmux` and `brew install --cask ghostty`.
2. Run `./install --dry-run` and read the result. Look for lines starting with `note`: they mean a setting on this computer clashes with ours. Explain the clash and let the person choose.
3. Run `./install`.
4. Run `python3 improvements/claude-sidebar/tests/run.py` and `python3 improvements/look/tests/run.py`. They usually take less than a minute and touch nothing of theirs. Everything should pass. On Linux with GNOME, also run `python3 improvements/claude-topbar/tests/without_desktop.py`, never `run.py` next to it (it starts a hidden desktop, which can crash the one they are working in), and tell them how to see it: save their work, then log out and in again.
5. Ask them to quit Ghostty completely and open it again. Closing the window is not enough on a Mac. If you are running inside Ghostty yourself, tell them this ends your session too, and that `claude --continue` brings it back.
6. Check the parts the tests cannot: ask them to send a message to a Claude and confirm that it changes from Working to Finished, and to Your turn after they opened it, then to switch to another app while a Claude works and confirm that a notification appears. With GNOME, also ask whether the dancer in the top bar moves meanwhile, and whether a click on a card in its list opens that Claude. On a Mac, notifications for Ghostty must be allowed in System Settings.
7. Ask whether they also want `improvements/terminal-tools`. It changes more, so follow its README with them.

If something does not work on this system, fix it in this repo rather than only on this computer, run the checks again, and offer to commit it.

## Rules

- Never replace a whole settings file. Add or remove only the lines that belong to an improvement.
- Nothing private goes in this repo: no logins, tokens, email addresses, real project or client names. Use made-up names in tests and examples.
- Ask before pushing.

## Adding an improvement

1. Make a folder in `improvements/` with a `README.md`: the problem, what it does, how to use it, why it was made this way, and how to check that it works.
2. If a script can set it up, add an `install.py` that understands no argument, `--dry-run`, `check` and `uninstall`. `./install` finds it by itself. It must be safe to run twice, back up what it changes, and work on Linux and macOS. `improvements/settings_files.py` has the shared parts for that.
3. Add a row to the table in `README.md`.
