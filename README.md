# agentic-dev-setup

Improvements to how I work with AI coding agents in the terminal, kept in one place so I can set them up again on another computer. Works on Linux and macOS.

## Set up a new computer

Clone this repo, open Claude Code in it, and say:

> Set this computer up from this repo.

Claude follows [CLAUDE.md](CLAUDE.md). To do it yourself:

```sh
./install --dry-run    # show exactly what would change
./install              # install, or update after a git pull
./install check        # say what is missing or out of date
./install uninstall    # take it out again
```

The installer only adds its own lines to your settings files, and copies each file to `~/.local/share/agentic-dev-setup/backups` before changing it.

## What is in here

| Improvement | What it solves | Since | Set up by |
| --- | --- | --- | --- |
| [claude-sidebar](improvements/claude-sidebar/README.md) | Losing track of many Claude sessions: an always-visible list of what each one is doing, with notifications | 2026-12-19 | `./install` |
| [claude-topbar](improvements/claude-topbar/README.md) | Not seeing your Claudes while you are in another app: a dancer for each one in GNOME's top bar, and a list to jump to them. Linux with GNOME only | 2026-12-23 | `./install` |
| [look](improvements/look/README.md) | Parts that do not match and a status line that says little: one palette for Ghostty, tmux, the sidebar and Claude Code, a status line with model, context, limits and branch, and own spinner words | 2026-12-22 | `./install` |
| [brief](improvements/brief/README.md) | Vague requests: `/brief` asks what is missing and shows a short brief to approve before any work starts | 2026-12-22 | `./install` |
| [understand-code](improvements/understand-code/README.md) | Not understanding a pull request, a part of the code or a project that Claude built: `/understand-code` explains small changes in the chat and larger ones on a page with the real code | 2026-12-24 | `./install` |
| [metrics-review](improvements/metrics-review/README.md) | Metrics nobody looks at, and failures nobody sees: `/metrics-review` adds the few metrics and alerts worth having for a pull request | 2026-12-23 | `./install` |
| [terminal-tools](improvements/terminal-tools/README.md) | Rebuilding the terminal itself: tmux, Zsh, search and Git tools | 2026-09-26 | Claude, following its README |

## What does not belong in here

Logins, keys, tokens, conversations, project files and names of clients. Settings files are not copied whole either, only the lines an improvement needs.
