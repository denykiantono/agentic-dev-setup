# Claude menu

**The problem:** the keys exist, but nothing shows them. tmux's own help lists 88 keys in tmux's words. Starting a Claude that thinks harder takes `/model` and then `/effort`, every time. `/diff` shows what a Claude changed, and is easy to forget.

**What it does:** one key opens a short menu of what you can do with your Claudes. Most lines name the key that does the same directly, so the menu teaches the keys while you use it.

## What you see

This page writes `Ctrl-b`, tmux's own prefix: the key that you press before a tmux key. If you chose another, use yours.

Press `Ctrl-b`, let go, then press `Space`:

```
┌─ Menu ───────────────────────────────┐
│ Go to login  Needs you           (u) │
│ New Claude ...                   (N) │
│ New session ...                      │
│ See what this Claude changed     (v) │
│ Continue an old conversation     (h) │
│ Bring back 3 conversations       (b) │
├──────────────────────────────────────┤
│ Tabs and splits ...                  │
│ Keys and tips                    (?) │
└──────────────────────────────────────┘
```

Arrows and Enter choose, or the letter. The same letter works without the menu: `Ctrl-b` then `N` goes straight to a new Claude, and `Ctrl-b` then `?` straight to the page with the keys worth knowing.

| Line | What it does |
| --- | --- |
| Go to ... | Names who is up next and its status, and takes you there: first who needs you, then who finished, then finished work that you looked at but did not check and Claudes that you stopped. The menu calls these last two Your turn; for work that you looked at, the sidebar says Finished until you press `x` there. Work that you checked is not named. When nobody waits it says so, in grey. Needs the sidebar. |
| New Claude ... | Asks how hard it should think, then for a name. Opens a tab in the folder you are in, named the same, and starts Claude there. |
| New session ... | Asks for a name and makes a session, which is a group of tabs, in the folder you are in. You go there, and choose a Claude for its first tab. Esc at that choice leaves you with an empty tab. A name that exists takes you to that session. |
| See what this Claude changed | Types `/diff` for you when Claude's prompt is empty. With words of yours at the prompt it types nothing and tells you to type `/diff`. With the sidebar installed, the same holds while Claude works. |
| Continue an old conversation | Opens Claude's own list of old conversations in a new tab. |
| Bring back N conversations | Only there after a restart, when some are not back yet. Needs Claude comeback. The key by itself asks first. |
| Tabs and splits ... | tmux's own actions in plain words, each with its real key. Closing asks first, and warns when a Claude in there is busy (it learns that from the sidebar). |
| Keys and tips | One page with the keys worth knowing. Any key closes it. With the sidebar installed it also has the keys of the list, and the browser keys (`Ctrl+Shift+T` and so on). |

### The choices for a new Claude

```
Deep: Opus, extra high      (1)
Deepest: Fable, max         (2)
Normal: Opus, high          (3)
Quick: Sonnet, high         (4)
As Claude is set now        (0)
Change these choices
```

### The boxes that ask you something

```
┌─ Name this tab ──────────────────────────────┐
│                                              │
│   login                                      │
│                                              │
│  Enter save   Esc cancel   Ctrl+U clear      │
│                                              │
└──────────────────────────────────────────────┘
```

```
┌─ Close this tab? ────────────────────────────┐
│                                              │
│  login                                       │
│  A Claude in it is still busy                │
│                                              │
│   y  close it    n  keep it                  │
│                                              │
└──────────────────────────────────────────────┘
```

Naming and closing ask in a box like these, in the middle of the window:

| You want to | From the menu | With a key |
| --- | --- | --- |
| Name a tab | Tabs and splits, Name this tab | `Ctrl-b` then `,` (terminal-fixes), or `r` in the sidebar |
| Name a session | | `Ctrl-b` then `$` (terminal-fixes) |
| Start a Claude, make a session | New Claude, New session | `Ctrl-b` then `N` for a Claude, `s` in the sidebar for a session |
| Close a split or a tab | Tabs and splits | `Ctrl-b` then `x` or `&` (terminal-fixes) |
| Bring back conversations | | `Ctrl-b` then `b` |

Only a clear `y` closes something; any other key keeps it. With tmux's mouse setting on, a click on an answer works too. In a window with fewer than 48 columns or 9 lines, the question is at the bottom instead. Closing from the sidebar asks in the sidebar itself, with the same answers, so that you can close several in a row.

### Changing the choices

"Change these choices" opens `~/.config/claude-menu/levels` in your editor. One choice per line: the words you see, `=`, the options `claude` is started with.

## How to use it

```sh
./install claude-menu
tmux source-file ~/.tmux.conf
```

## Why it is the way it is

- **tmux draws the menu itself:** it opens at once, needs no extra program and already has your colours. Only two things have a colour of their own: the titles, because tmux gives them the colour of the frame, which is hard to read; and the status of who is up next, in the colour it has in the sidebar.
- **The first line never holds up the menu:** the sidebar gets 0.3 seconds to say who is up next. After that, or when the answer makes no sense, the line says "Go to who is up next", and the key works all the same.
- **A letter never lies:** a line shows a letter only when that key does the same after your prefix. That is why "New session" and "Tabs and splits" have none.
- **Space:** the biggest key, and the least missed. It used to switch between tmux's ready-made split layouts.
- **`?`:** the key where tmux keeps its help. Its own list of every key is still there: `Ctrl-b` then `:`, and type `list-keys -N`. After uninstalling, `?` is tmux's again from the next start of tmux; to have it at once, run `tmux bind '?' list-keys -N`.
- **`/diff` is typed, not rebuilt:** Claude Code's own view already shows what changed, also for files that its helpers wrote. It only lists files inside Git projects.
- **Your draft is safe:** grey text at the prompt is Claude's own suggestion; anything else counts as yours, and then nothing is typed.
- **The name you give goes to the tab and to the conversation,** so the sidebar, the tab bar and Claude's list of old conversations all say the same. Quotes and the signs `` \ # ; $ ` `` are left out of it, because tmux or a shell could take them for a command.
- **Questions are asked in a box, not at the bottom:** tmux's own question stands on the last line of the window. Where the terminal carries the colours of that line on to the edge of the window, as the Ghostty settings of look do, the line and its cursor look almost twice as high.
- **tmux opens the box, and only then starts the program in it:** so a letter typed right after the key goes into the box, not to Claude. That is why the keys of terminal-fixes and the sidebar open the box themselves, with the same size and title, and run `claude-menu name-box` or `close-box` in it. Change those three together; the checks compare them.
- **Claude is typed into a new tab, not started as the tab:** when Claude ends, the tab stays, and Claude comeback can use it after a restart.

## Requirements

tmux 3.4 or newer, and Python 3.9 or newer at `/usr/bin/python3` (on a Mac it comes with `xcode-select --install`). The sidebar and Claude comeback add their lines when they are installed.

## Checking it

```sh
python3 improvements/claude-menu/tests/run.py
```

It takes about a minute and three quarters and touches nothing of yours: temporary home folders, two tmux servers of its own (one plays the terminal, so the menu has a screen to be drawn on) and a stand-in for Claude Code.

| Tested on | Result |
| --- | --- |
| Ubuntu 24.04, tmux 3.4, the checks above | 149 pass (30 Dec 2026) |
| Linux set up like a Mac, with tmux 3.8a and Python 3.9: `../claude-sidebar/tests/mac-like.Dockerfile` | 149 pass (30 Dec 2026). tmux 3.8a keeps a dot and a colon in the name of a session, where 3.4 writes them as _; a name is found again either way |
| From the key to the menu on the screen, with six tabs with a stand-in Claude | About 90 thousandths of a second |
| `/diff` typed into a real Claude Code 2.1.357 | Opens the list of changed files; tried by hand |
| Grey suggestion text of a real Claude Code told apart from your own words | Not yet tried |
| macOS | GitHub runs these checks on a Mac as a trial (a step added on 27 Dec 2026): a failure there does not turn the run red; it shows as a warning on the run's page under Actions. The 145 checks of an earlier version passed there on 30 Dec 2026. By hand, nobody has tried it on a Mac yet. |
