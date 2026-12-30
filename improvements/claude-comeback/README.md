# Claude comeback

**The problem:** a restart of the computer ends every Claude. tmux-resurrect rebuilds your tabs, but each one is an empty shell. Which conversation was in which tab? You find out with `claude --resume` and guessing, once per tab. With several Claudes in one folder, `claude --continue` cannot tell them apart.

**What it does:** it remembers which conversation is in which tab. When tmux starts again, every conversation is resumed in its own tab, and the sidebar shows each one's status as it was.

## What you see

After a restart you open Ghostty. tmux-resurrect rebuilds the tabs. A line at the bottom says "Bringing back 7 conversations. Give it a moment before you type.", and a moment later each Claude is back in its tab. Then the line says "Welcome back. 7 conversations are open again."

| Before the restart | After it |
| --- | --- |
| Claude had finished | **Finished** again, with what Claude said. **Your turn** if you had checked its work or stopped it, and **Idle** when that was finished more than 12 hours ago. |
| Claude was in the middle of an answer, or waited for a permission | **Needs you**: "Cut off by the restart. Say: continue" |
| You had left the conversation yourself (`/exit`, Ctrl-D) | Stays closed |
| You had closed its tab | Stays closed, with two exceptions. The last tab of tmux comes back, because closing it ends tmux, and that looks the same as a crash. And on macOS, or on a Linux without systemd (the program that starts and stops most Linux systems), a tab that you closed can come back when little or nothing was noted between closing it and the restart: see "A shutdown is told apart" below |

Nothing is typed inside a conversation. A Claude that was cut off waits for you: continuing by itself would spend tokens and act without you.

## How to use it

```sh
./install claude-comeback
tmux source-file ~/.tmux.conf
claude-comeback adopt
```

The last line remembers the Claudes that are open right now. Without it, each one is remembered from its next message on. After that there is nothing to do.

| Command | What it does |
| --- | --- |
| `claude-comeback` | Lists what is remembered: open now, and open before the restart |
| `claude-comeback back` | Reopens the ones from before the restart, when that did not happen by itself |
| `claude-comeback forget` | Forgets the ones from before the restart |

To be told instead of having it done: put `set -g @claude-comeback ask` in `~/.tmux.conf`. It then says how many can come back and "Press Ctrl-b b to bring them back". `Ctrl-b` is tmux's own prefix, the key that you press before a tmux key; if you chose another, the message names yours. Without Claude menu there is no such key, and it names the command. To switch the automatic part off: `off`.

## Why it is the way it is

- **Only one command is ever typed:** `claude --resume` with the conversation's id. A conversation that is not in `~/.claude`, because you started that Claude with the variable `CLAUDE_CONFIG_DIR`, gets `CLAUDE_CONFIG_DIR=` and that folder in front of it: also when only an alias sets the variable. The installer puts its hooks only in the folder that the variable names when you run it, so to have both kinds remembered, install once with it and once without. Never the command you started Claude with: some of those hold a whole task, which would start that work a second time. Of your start options only these are passed again: `--settings`, `--permission-mode`, `--add-dir`, the tool lists, `--mcp-config`, `--strict-mcp-config`, the system prompt options, `--plugin-dir`, `--agents`, `--setting-sources`, `--dangerously-skip-permissions` and `--allow-dangerously-skip-permissions`. So a Claude that you started without permission checks comes back without them (not on a Mac, see below). The model and effort are left out on purpose: resuming restores what the conversation last used.
- **Only into a tab whose shell waits for you:** if a program or a script runs where a conversation was, or the tab is scrolled back, the conversation gets a new tab instead. A line you had begun to type there is cleared first; Ctrl-y gives it back.
- **Each conversation goes to the tab it was in:** when tmux-resurrect saves, the place of every conversation is noted, because that is exactly what a restore rebuilds. Tabs that were closed or renumbered since then do not confuse it.
- **A shutdown is told apart from closing a tab:** when everything dies at once, nobody is marked as closed. A Claude that vanished in the last 90 seconds before everything ended counts as a victim of the shutdown. Most Linux systems (those with systemd) say whether they are shutting down, so a tab that you close there counts as closed at once. On macOS, and on a Linux without systemd, the program cannot tell. There a conversation whose tab you closed comes back, unless something else was noted more than 90 seconds after you closed it, for example a message to another Claude, its answer, or a save of the tabs by tmux-resurrect.
- **It keeps its own notes** from six Claude Code hooks, in `~/.local/state/claude-comeback`, readable only by you. They hold, for each conversation: its id, folder, tab, title, the start of your last message and of Claude's last answer, and the start options listed above with their values. If you pass a secret in such an option, it is in those notes, and it is typed into the tab again when the conversation is resumed. It reads Claude Code's own files in two cases only: for `claude-comeback adopt`, to see which Claudes are open, and to follow a conversation that went on under a new id after it was sent to the background.
- **Once per start of tmux,** and only when tmux has just started. After a break of more than seven days nothing starts by itself; `claude-comeback back` still works.
- **The messages are short on purpose:** tmux before version 3.6 holds the screen still while it shows a message. They go after a few seconds, or as soon as you press a key. While conversations are still coming back, the first one is repeated.
- **Without tmux-resurrect** it also works: each conversation then comes back in a new tab with the old name, in a tmux session (a group of tabs) with the old name. With tmux-resurrect but without the automatic restore of tmux-continuum, the conversations wait until you restore the tabs yourself.

What it cannot bring back: a Claude that never got a message (there is nothing to resume), settings given as words before `claude` on the command line, such as `NAME=value claude` (but for `CLAUDE_CONFIG_DIR`, see above), a start option that is too long to type, and a conversation in a folder of Claude Code whose name cannot be typed, such as one with a tab character in it: that one is named instead. On macOS no start options are passed again, because macOS does not show where one option ends and the next begins. For the same reason a job started with `claude -p` cannot be told from a conversation there, and it comes back as one. So does a job that had already ended, however long ago, unless another Claude was started in its tab since, or at least two things were noted after its end (for example a message, an answer or a save of the tabs), more than 90 seconds apart.

Three more limits hold on Linux as well. A request of yours of more than 1000 signs that begins with the same 1000 signs as one that this Claude has planned is taken for the planned one: the notes, and the sidebar after a restart, then have the request before it. When the computer restarts again while conversations are still coming back, some of them may wait for `claude-comeback back`. And a tab that asks you something before its shell is ready can take the line that is typed for it as your answer. The conversation then does not come back and stays in the list. That happens in a new tab when you have set tmux to start every tab with a command of your own that asks (the setting `default-command`). It happens in the old tab too when the question comes from your shell's own startup file, such as `.profile` or `.zshrc`: the program cannot tell such a question from a shell that waits for you.

## Requirements

tmux 3.4 or newer, Claude Code 2.1.353 or newer, and Python 3.9 or newer at `/usr/bin/python3` (on a Mac it comes with `xcode-select --install`). tmux-resurrect and tmux-continuum are optional; [terminal-tools](../terminal-tools/README.md) says how to get them. The sidebar is optional too; without it only the status is missing.

## Checking it

```sh
python3 improvements/claude-comeback/tests/run.py
```

It takes about a minute and touches nothing of yours: temporary home folders, tmux servers of its own, and a stand-in for Claude Code. One group runs the real save and restore scripts of tmux-resurrect, from a copy that saves into the temporary home.

| Tested on | Result |
| --- | --- |
| Ubuntu 24.04, tmux 3.4, tmux-resurrect, the checks above | 153 pass (30 Dec 2026) |
| Linux set up like a Mac, with tmux 3.8a and Python 3.9: `../claude-sidebar/tests/mac-like.Dockerfile` | 127 pass (30 Dec 2026). The ones with tmux-resurrect are left out there, because the plugin is not in it |
| Real Claude Code 2.1.357: the events and what they carry, `claude --resume` typed into a tab that just opened | Measured by hand, see below |
| A real restart of the computer | Not yet tried |
| macOS | GitHub runs these checks on a Mac as a trial (a step added on 27 Dec 2026): a failure there does not turn the run red; it shows as a warning on the run's page under Actions. 122 checks of an earlier version passed there on 30 Dec 2026. By hand, nobody has tried it on a Mac yet. One thing that a Mac lacks was tried on Linux: `/proc`, the folder where Linux shows its running programs. With `CLAUDE_COMEBACK_PS=1` in front of the command above, the program does without it, and without the id for each start of the computer, which it reads from a file in that same folder. All checks pass then too: 153 with tmux 3.4, 127 with 3.8a. Two of them then expect the gap described above, that a job started with `claude -p` counts as a conversation, and two others expect that no start options are kept. That says nothing about a Mac's own `ps` (the command that lists running programs) or its shell |

Measured with a real Claude Code: a resumed conversation keeps its model, and a Claude that never got a message leaves nothing to resume. For developers: `/exit` ends with the reason `prompt_input_exit`, a closed tab and a killed tmux with `other`, and a hook registered with `args` runs as a child of Claude itself.
