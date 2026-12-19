# Claude sidebar

**The problem:** with many Claude Code sessions spread over tmux sessions and tabs, it is hard to see which one is waiting for you, which one is done, and where you are.

**What it does:** a list on the left of the terminal, always visible, showing every session, tab and Claude with its status. It opens by itself with Ghostty. It also sends a notification when a Claude needs you or finishes while you are in another app.

## What you see

| On screen | Meaning |
| --- | --- |
| Solid blue row with "here" | The tab you are in. Nothing else is ever blue. |
| Orange, **Needs you** | It is waiting for a permission, an answer or a plan review, or it stopped on an error |
| Purple, **Working** | It is busy. Below it is your last request. |
| Green, **Finished** | It is done and you have not looked yet. Below it is the start of the answer. |
| Grey, **Idle** | Nothing new since you last looked |
| White row | Selected with the keyboard |

**Map** lists everything in a fixed order. **Urgent** puts whoever needs you first. Click the top line, or press `v`, to switch.

## Keys

`Ctrl-a` below stands for your own tmux prefix. Plain tmux uses `Ctrl-b`.

| Key | What it does |
| --- | --- |
| `Ctrl-a` then `a` | Move the keyboard to the sidebar, on whoever needs you. Again to go back. |
| Arrows or `j` `k`, `Tab`, `Shift+Tab` | Move by row, or by session |
| `Enter` / `Esc` | Open / go back |
| `c` | New Claude in a new tab, in the folder of that session |
| `n` `r` `x` | New session, rename, close. Closing always asks first. |
| `Ctrl+Shift+S` | Hide or show the sidebar |

With the mouse: click opens, right-click closes.

## How it works

- **Status:** Claude Code hooks call `claude-sidebar hook`, which stores the status on Claude's own tmux pane. It disappears when the pane does.
- **The frame:** the sidebar runs in a second, bare tmux wrapped around yours. Closing the window only detaches, so your sessions keep running.
- **Files:** `claude-sidebar` is the whole program: Python, no packages to install. `install.py` adds the lines from `tmux.conf` and `ghostty.conf` to your settings, and the hooks to `~/.claude/settings.json`.

## Why it is the way it is

- **A fixed sidebar, not a popup:** a popup is easily forgotten.
- **Words plus colour, never icons alone:** icons were not clear enough.
- **Blue only means "you are here":** it used to mean Working and the selected view as well, which hid the current tab.
- **No hook matcher names `ExitPlanMode`:** that switches off Claude's own plan screen. `PermissionRequest` already covers it.
- **The end of the screen is read after a permission request:** Claude sends no event when you approve something.
- **The Ghostty line is wrapped in `sh -c '…'`:** a Mac puts `exec` in front of it, which would drop everything after the first `;` and close the window when you detach.

## Requirements

tmux 3.4, Python 3.9 at `/usr/bin/python3`, Claude Code 2.1.353, and Ghostty 1.3 for the automatic opening. `install.py check` tests for these.

## Checking it

```sh
python3 tests/run.py              # everything, usually under a minute
python3 tests/run.py map install  # only some groups
```

The checks simulate Claude and Ghostty, so also try both for real once: see step 6 in [CLAUDE.md](../../CLAUDE.md).

| Tested on | Result |
| --- | --- |
| Ubuntu 24.04, tmux 3.4, Python 3.12, with real Claude sessions | All checks pass, and a real Claude shows the right status |
| Linux set up like a Mac, with tmux 3.8a and Python 3.9: `tests/mac-like.Dockerfile` | All checks pass |
| A real Mac on GitHub: tmux 3.8, Apple's Python 3.9.6 | All checks pass. They run again whenever the sidebar changes: `.github/workflows/check.yml` |
| A Mac with the real Ghostty and Claude Code | **Not yet tried.** Check the automatic opening and the notifications by hand. |
