# The look

**The problem:** Ghostty and Claude Code used their default colours while tmux and the sidebar used others, so the parts did not belong together. Finding the context, the usage limits or whether your work is committed took a command each time. And each Claude knew only the limits it had heard about last, so quiet ones showed old numbers.

**What it does:**

- **One palette:** Ghostty, tmux, the sidebar in its dark look and Claude Code all use [Catppuccin Mocha](https://catppuccin.com/palette). Blue only means "you are here", orange "needs you", green "finished", teal "your turn", purple "working", yellow "paused".
- **A line under each Claude about that Claude:** how full its context is, the folder and its Git branch, whether the work is committed and pushed, and the model. Colour only appears when something fills up: yellow from 70%, red from 90%.
- **A bar at the bottom about all of them:** the session, its tabs, your usage limits once, and your own date and time. Another tab whose Claude waits says "Needs you" or "Finished" after its name. Here "Finished" goes away once you have looked at the answer; in the sidebar it stays until you check the work with `x`.
- **A window that belongs to it:** the top row of the Ghostty window has the sidebar's colour, and text no longer touches the edge of the screen.
- **Forty spinner words** of our own, such as "Asking the rubber duck".

```
  context ▰▰▰▱▱▱▱▱ 42%   webshop on main   3 files not committed   Opus 5.6 xhigh

 webshop   1 api Needs you   2 checkout              usage   5 hours 35%, resets 14:00   week 20%   Mon 12 Jan 10:15
```

## What the words mean

| You see | It means |
| --- | --- |
| `94% nearly full` | Claude will soon have to summarise this conversation. A good moment to finish, or to start a new one |
| `3 files not committed` | Changed or new files that are in no commit yet. A whole new folder counts as one |
| `all committed, 2 not pushed` | Everything is in Git, but two commits are only on this computer |
| `5 hours 94%, resets 00:30` | You have used 94% of what you may use in five hours. At 00:30 you start again at 0% |

The five-hour limit always names its time when there is room; the week only from 70%, when it starts to matter. A limit that has started again disappears until a Claude has a new number.

When there is little room, whole parts go and the words stay plain. In Claude's line: the effort, the model, the drawing of the context, the word "files", the reset times, and then the count. The context and the folder always stay. In the bar: the word "usage", the reset time and the date, then the end of the session name, and then the names of the other tabs, which keep their number and their "Needs you".

## Change it to your taste

| What | Where |
| --- | --- |
| Spinner words, one per line | `spinner-words.txt` |
| Colours of Claude Code | `claude-theme.json` |
| Colours and the bar of tmux, and the look of the Ghostty window | `tmux.conf`, `ghostty.conf` |
| The line under Claude's prompt | `claude-statusline`: Python, no packages to install |

Then run `./install look` again.

## Why it is the way it is

- **`CLAUDE_CODE_TMUX_TRUECOLOR` is set:** inside tmux Claude Code otherwise rounds every colour to one of 256, and nothing matches exactly.
- **`status-right` is not touched:** your date and time are there, and tmux-continuum saves your sessions from there. The status line puts the limits in front of it, in the line from which tmux itself draws the bar (`status-format[0]`). It does that once, in the line your tmux has, so a newer tmux keeps its own. A line of your own without tmux's part for `status-right` is left alone, and the limits then stay under each Claude.
- **The newest limit wins without a clock:** a period that ends later is newer, and within one period the higher number is, because use only goes up. If you switch to another account, or a limit is lowered halfway, the bar can show the higher number until that period ends.
- **The status line asks Git, but not for long:** it is worth starting a program to know whether work is safe. After 0.3 seconds it goes on without the count, so a very large project shows only its branch. It never holds up a commit of yours.
- **It also refreshes every minute,** so that the count is right after you commit in another tab.
- **A clock time and not "in 2 hours":** a countdown would often be wrong between two refreshes.
- **No status colours for things that are not a status:** the model was purple and the branch green, all day, in Claudes that were neither working nor finished.
- **Code in Claude's answers is still orange:** it seems to share the colour name `permission` with the question whether Claude may do something. That question is the one place inside Claude where orange rightly means "needs you", so the colour stays.
- **What it replaces is remembered:** `./install uninstall` puts back the theme and status line you had, unless you chose something else since. When you use `CLAUDE_CONFIG_DIR`, all this is in the folder that it names. Uninstalling puts it back in every folder that the look was installed into.
- **The sidebar reads the context from here:** the status line notes on each Claude's tmux pane how full its context is (`@claude_context`), and the [sidebar](../claude-sidebar/README.md) shows it as `Context` when you have a single Claude. After uninstalling, the last note stays on the pane until that pane closes, and the sidebar no longer shows it. If you put another status line in the place of this one while the look stays installed, nobody renews the note, and the sidebar goes on showing the last number for that conversation.

## Requirements

Python 3.9 at `/usr/bin/python3`, Claude Code 2.1.353, tmux 3.4 and Ghostty 1.3. Git for the count of files. "Needs you" and "Finished" in the bar come from the [sidebar](../claude-sidebar/README.md); without it the tabs only have their names.

## Checking it

```sh
python3 improvements/look/tests/run.py
```

By hand: start a new Claude in tmux and send it a message. The spinner is purple with one of the words, and the limits appear in the bar at the bottom after the first answer. Change a file, and the line under the prompt counts it within a minute. Open a new Ghostty window: its top row is as dark as the sidebar, and there is a little space at the right edge.

The checks take about half a minute. All 126 pass on Ubuntu 24.04 with tmux 3.4 (31 Dec 2026). They touch nothing of yours, and one of them starts your own Ghostty: it asks whether that accepts the lines, with a home folder of its own and without a window. Without Ghostty it is left out. Ghostty 1.4 accepts the lines for its window, and how the window looks with them has **not been seen yet**. The new bar and line were tried with made-up data and a stand-in for Claude, and then read as text from a terminal with real Claudes. With tmux 3.8a and Python 3.9, on Linux set up like a Mac (`../claude-sidebar/tests/mac-like.Dockerfile`), 125 pass (31 Dec 2026). On GitHub's Mac 125 passed at commit a124f0d (31 Dec 2026); that Mac has no real window, so nobody has seen the look on one yet. A failure there does not turn GitHub's run red; it shows as a warning on the run's page under Actions.
