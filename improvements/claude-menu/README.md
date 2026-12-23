# Claude menu

**The problem:** the keys exist, but nothing shows them. tmux's own help lists 88 keys in tmux's words. Starting a Claude that thinks harder takes `/model` and then `/effort`, every time. `/diff` shows what a Claude changed, and is easy to forget.

**What it does:** one key opens a short menu of what you can do with your Claudes. Every line names the key that does the same directly, so the menu teaches the keys while you use it.

## What you see

Press your tmux prefix (`Ctrl-a` here), then `Space`:

```
┌─ Menu ───────────────────────────────┐
│ Go to who needs you              (u) │
│ New Claude ...                   (N) │
│ See what this Claude changed     (v) │
│ Continue an old conversation     (h) │
│ Bring back 3 conversations       (b) │
├──────────────────────────────────────┤
│ Tabs and splits ...                  │
│ Keys and tips                        │
└──────────────────────────────────────┘
```

Arrows and Enter choose, or the letter. The same letter works without the menu: `Ctrl-a` then `N` goes straight to a new Claude.

| Line | What it does |
| --- | --- |
| Go to who needs you | Jumps to the next Claude that waits for you. Needs the sidebar. |
| New Claude ... | Asks how hard it should think, then for a name. Opens a tab in the folder you are in, named the same, and starts Claude there. |
| See what this Claude changed | Types `/diff` for you when Claude's prompt is empty. With words of yours at the prompt it types nothing and tells you to type `/diff`. With the sidebar installed, the same holds while Claude works. |
| Continue an old conversation | Opens Claude's own list of old conversations in a new tab. |
| Bring back N conversations | Only there after a restart, when some are not back yet. Needs Claude comeback. The key by itself asks first. |
| Tabs and splits ... | tmux's own actions in plain words, each with its real key. |
| Keys and tips | One page with the keys worth knowing. Any key closes it. |

### The choices for a new Claude

```
Deep: Opus, extra high      (1)
Deepest: Fable, max         (2)
Normal: Opus, high          (3)
Quick: Sonnet, high         (4)
As Claude is set now        (0)
Change these choices
```

"Change these choices" opens `~/.config/claude-menu/levels` in your editor. One choice per line: the words you see, `=`, the options `claude` is started with.

## How to use it

```sh
./install claude-menu
tmux source-file ~/.tmux.conf
```

## Why it is the way it is

- **tmux draws the menu itself:** it opens at once, needs no extra program and already has your colours.
- **A letter never lies:** a line shows a letter only when that key does the same after your prefix. That is why "Tabs and splits" and "Keys and tips" have none.
- **Space:** the biggest key, and the least missed. It used to switch between tmux's ready-made split layouts.
- **`/diff` is typed, not rebuilt:** Claude Code's own view already shows what changed, also for files that its helpers wrote. It only lists files inside Git projects.
- **Your draft is safe:** grey text at the prompt is Claude's own suggestion; anything else counts as yours, and then nothing is typed.
- **The name you give goes to the tab and to the conversation,** so the sidebar, the tab bar and Claude's list of old conversations all say the same.
- **Claude is typed into a new tab, not started as the tab:** when Claude ends, the tab stays, and Claude comeback can use it after a restart.

## Requirements

tmux 3.4 or newer and Python 3.9. The sidebar and Claude comeback add their lines when they are installed.

## Checking it

```sh
python3 improvements/claude-menu/tests/run.py
```

It takes about a minute and touches nothing of yours: temporary home folders, two tmux servers of its own (one plays the terminal, so the menu has a screen to be drawn on) and a stand-in for Claude Code.

| Tested on | Result |
| --- | --- |
| Ubuntu 24.04, tmux 3.4, the checks above | 37 pass |
| `/diff` typed into a real Claude Code 2.1.357 | Opens the list of changed files; tried by hand |
| Grey suggestion text of a real Claude Code told apart from your own words | Not yet tried |
| macOS | Not yet tried |
