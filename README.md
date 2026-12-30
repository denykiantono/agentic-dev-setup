# agentic-dev-setup

Improvements to how I work with AI coding agents in the terminal, kept in one place so I can set them up again on another computer. Made for Linux and macOS, and tried mostly on Linux so far: most improvements say in their README what was tried where.

## Set up a new computer

Clone this repo, open Claude Code in it, and say:

> Set this computer up from this repo.

Claude follows [CLAUDE.md](CLAUDE.md). To do it yourself, you need Claude Code, tmux 3.4 or newer and Python 3.9 or newer, for most parts at `/usr/bin/python3` (on a Mac it comes with `xcode-select --install`). Ghostty 1.3 or newer, a terminal program, is recommended: in another terminal the sidebar does not open by itself, and there are no notifications yet. `./install check` says what is missing. A part that lacks something it needs is not installed and says so, while the others are. Run `./install` again when it is there.

| Command | What it does |
| --- | --- |
| `./install --dry-run` | Shows exactly what would change, and changes nothing |
| `./install` | Installs, or updates after a git pull |
| `./install check` | Says what is missing or out of date |
| `./install uninstall` | Takes it out again |

The installer adds its own lines to your settings files, and copies each file to `~/.local/share/agentic-dev-setup/backups` before changing it. Your other lines stay as they are. Claude Code's `settings.json` keeps all your settings too, but is laid out anew, with two spaces for each level; the copy has your own layout. Where yours and ours set the same thing, ours normally wins while it is installed. `./install --dry-run` names most such clashes, but not all: your own colours and bar for tmux, for example, get no note. Uninstalling gives yours back (in tmux after you restart it), and the backups have what it cannot.

## A day with it

1. Open Ghostty. The list of your Claudes is on the left and your tabs are as you left them. After a restart of the computer, each conversation comes back in its own tab. Tabs without a Claude come back only with tmux-resurrect and tmux-continuum, which [terminal-tools](improvements/terminal-tools/README.md) sets up.
2. Press your tmux prefix and then Space. A short menu shows what you can do, and most lines name the key that does it directly. It is the one key to remember; the prefix and ? show the keys worth knowing on one page.
3. Start a Claude from the menu. You choose how hard it thinks and you name its tab.
4. Work on something else. The list says for each Claude what it is doing and since when, with whoever needs you at the top: Needs you, Finished, Working, Paused, Your turn or Idle. Finished work stays Finished until you check it: the prefix and a bring the keyboard to the list, and x on its row checks it. In another app, a notification and GNOME's top bar tell you who needs you or finished.
5. The prefix and u take you to who is up next. Alt and a number go to the tab with that number (not on a Mac), and Ctrl+Shift+T opens a new tab.
6. Close the window when you are done. Nothing stops: open Ghostty again and everything is as it was.

## What is in here

| Improvement | What it solves | Since | Set up by |
| --- | --- | --- | --- |
| [claude-sidebar](improvements/claude-sidebar/README.md) | Losing track of many Claude sessions: an always-visible list of who needs you, who finished and what the others are doing. It keeps unchecked work and your own notes after a tab is closed, gives every Claude a desk on the whole window, and sends notifications | 2026-12-19 | `./install` |
| [claude-topbar](improvements/claude-topbar/README.md) | Not seeing your Claudes while you are in another app: a dancer for each one in GNOME's top bar, and a list to jump to them. Linux with GNOME only | 2026-12-23 | `./install` |
| [claude-comeback](improvements/claude-comeback/README.md) | A restart ending every Claude: each conversation is resumed in its own tab when tmux starts again, and the sidebar shows the status it had | 2026-12-23 | `./install` |
| [claude-menu](improvements/claude-menu/README.md) | Keys nobody remembers: one key opens a short menu of what you can do with your Claudes, and most lines name the key that does it directly. A new Claude with the thinking level you choose, in a named tab | 2026-12-23 | `./install` |
| [terminal-fixes](improvements/terminal-fixes/README.md) | Small things that grate all day: Esc reaching Claude half a second late, new tabs opening in the home folder, conversations deleted after 30 days | 2026-12-23 | `./install` |
| [look](improvements/look/README.md) | Parts that do not match and a status line that says little: one palette for Ghostty, tmux, the sidebar and Claude Code, a status line that says how full the context is and what is not committed yet, your usage limits once in the bar at the bottom, and own spinner words | 2026-12-22 | `./install` |
| [brief](improvements/brief/README.md) | Vague requests: `/brief` asks what is missing and shows a short brief to approve before any work starts | 2026-12-22 | `./install` |
| [understand-code](improvements/understand-code/README.md) | Not understanding a pull request, a part of the code or a project that Claude built: `/understand-code` explains small changes in the chat and larger ones on a page with the real code | 2026-12-24 | `./install` |
| [metrics-review](improvements/metrics-review/README.md) | Metrics nobody looks at, and failures nobody sees: `/metrics-review` adds the few metrics and alerts worth having for a pull request | 2026-12-23 | `./install` |
| [terminal-tools](improvements/terminal-tools/README.md) | Rebuilding the terminal itself: tmux, Zsh, search and Git tools | 2026-09-26 | Claude, following its README |

## What does not belong in here

Logins, keys, tokens, conversations, project files and names of clients. Settings files are not copied whole either, only the lines an improvement needs.
