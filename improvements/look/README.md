# The look

**The problem:** Ghostty and Claude Code used their default colours while tmux and the sidebar used others, so the parts did not belong together. The line under Claude's prompt said only who and where you are, so finding the model, the context or the usage limits took a command each time.

**What it does:**

- **One palette:** Ghostty, tmux, the sidebar and Claude Code all use [Catppuccin Mocha](https://catppuccin.com/palette). Blue only means "you are here", orange "needs you", green "finished", purple "working".
- **A quiet tmux bar:** plain names, the current tab in blue. The sidebar already lists the tabs.
- **A useful status line:** model and effort, context used, the 5-hour and weekly limits with the time they start again, and the folder with its Git branch. A part without data is left out. A percentage turns yellow at 70 and red at 90. In a narrow window the line gets shorter.
- **Forty spinner words** of our own, such as "Asking the rubber duck".

```
Opus 5.6 xhigh   context ▰▰▰▱▱▱▱▱ 42%   5 hours 23% until 18:00   week 41% until Thu 09:00   webshop on main
```

## Change it to your taste

| What | Where |
| --- | --- |
| Spinner words, one per line | `spinner-words.txt` |
| Colours of Claude Code | `claude-theme.json` |
| Colours of tmux and Ghostty | `tmux.conf`, `ghostty.conf` |
| The status line | `claude-statusline`: Python, no packages to install |

Then run `./install look` again.

## Why it is the way it is

- **`CLAUDE_CODE_TMUX_TRUECOLOR` is set:** inside tmux Claude Code otherwise rounds every colour to one of 256, and nothing matches exactly.
- **`status-right` is not touched:** tmux-continuum saves your sessions from there.
- **The status line reads the branch from Git's own files:** it runs after every answer, so it should not start other programs.
- **A clock time and not "in 2 hours":** the line is only redrawn when something happens, so a countdown would often be wrong.
- **What it replaces is remembered:** `./install uninstall` puts back the theme and status line you had, unless you chose something else since.

## Requirements

Python 3.9 at `/usr/bin/python3`, Claude Code 2.1.353, tmux 3.4 and Ghostty 1.3.

## Checking it

```sh
python3 tests/run.py
```

By hand: start a new Claude in tmux and send it a message. The spinner is purple with one of the words, and the limits appear in the status line after the first answer.

Tested on Ubuntu 24.04 with Ghostty 1.4, tmux 3.4 and Claude Code 2.1.355. **Not yet tried on a Mac.**
