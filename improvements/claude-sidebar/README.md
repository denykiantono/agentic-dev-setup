# Claude sidebar

**The problem:** with many Claude Code sessions spread over tmux sessions and tabs, it is hard to see which one is waiting for you, which one is done, and where you are.

**What it does:** a list on the left of the terminal, always visible, showing every session, tab and Claude with its status. It opens by itself with Ghostty. It also sends a notification when a Claude needs you or finishes while you are in another app.

## What you see

| On screen | Meaning |
| --- | --- |
| Solid blue row with "here" | The tab you are in. Nothing else is ever blue. |
| Orange, **Needs you** | It is waiting for a permission, an answer or a plan review, or it stopped on an error |
| Green label, **Finished** | It is done and you have not looked yet. Below it is the start of the answer. The card lights up once when this happens. |
| Blue-green text, **Your turn** | You have seen the answer, or you stopped it yourself. It stays like this until you send a message or dismiss it. |
| Purple, **Working**, with a spinner | It is busy |
| Grey, **Idle** | You dismissed it, or have not asked it anything yet |
| White row | Selected with the keyboard. Below the list you can read your last request and its whole question or the start of its answer. |

**Map** lists everything in a fixed order. **Urgent** puts whoever needs you first, in the order of the shortcut below. Click the top line, or press `v`, to switch.

## Keys

`Ctrl-a` below stands for your own tmux prefix. Plain tmux uses `Ctrl-b`.

| Key | What it does |
| --- | --- |
| `Ctrl-a` then `u` | Go to who is **up next**: needs you, then Finished, then Your turn, and the longest wait first. Press it again for the next one; everybody gets one turn before it starts again. Works while the sidebar is hidden too. |
| `Ctrl-a` then `a` | Move the keyboard to the sidebar, on whoever needs you. Again to go back. |
| Arrows or `j` `k`, `Tab`, `Shift+Tab` | Move by row, or by session |
| `Enter` / `Esc` | Open / go back |
| `u` | Up next, the same as the shortcut |
| `d` | Dismiss a Claude you are done with: it becomes Idle. In Urgent the next one is selected, so you can clear several in a row. |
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
- **Looking at an answer does not make it Idle:** that is how finished ones got lost. "Your turn" is stored as `@claude_seen`, next to the state and not in it, because older versions stop on a state they do not know. It holds the time of the answer you saw, so it can never hide a newer one.
- **A Claude shares the line of its tab, and tabs without one share a line:** a line of its own for each status made the list half as long again. There are no empty lines between sessions; a grey band behind the name sets them apart instead.
- **Your last request is only shown for the selected Claude:** cut to one line it was mostly the start of a path.
- **The list does not move when you switch tabs:** the current tab takes as many lines as any other.
- **The shortcut remembers who had a turn, not a place in the list:** opening a finished one changes its place.
- **`u` and not `g`:** tmux 3.8 uses `g` itself.
- **Only lines that changed are redrawn:** with ten spinner steps a second the sidebar and its tmux calls still use about 1% of one processor core.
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
| A real Mac on GitHub: tmux 3.8, Apple's Python 3.9.6 | All checks passed on 19 Dec 2026, before "Your turn" and the shorter list. They run again whenever a change is pushed: `.github/workflows/check.yml` |
| A Mac with the real Ghostty and Claude Code | **Not yet tried.** Check the automatic opening and the notifications by hand. |
