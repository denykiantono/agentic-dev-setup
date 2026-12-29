# Claude sidebar

**The problem:** with many Claude Code conversations spread over tmux sessions and tabs, it is hard to see which one is waiting for you, which one is done, and where you are.

**What it does:** a list on the left of the terminal, always visible, showing every session, tab and Claude with its status. It opens by itself with Ghostty. It also sends a notification when a Claude needs you or finishes while you are in another app.

## What you see

```
 Needs you 1        Finished 1       how many there are of each status
                    Working 1

 webshop                             a session, with its tabs below it
 ▌ 1 checkout                        a card: the tab first,
 ▌  Needs you             for 3m     then its status, and how long already,
 ▌ Fix the total in the checkout     then what the conversation is about,
 ▌ Should the discount be taken      then the question, or the start of
 ▌ off before the gift card?         the answer
   2 server                          a tab without a Claude

 Ctrl-a u goes to Needs you          where that key takes you now
 Ctrl-a Space menu
 View  Map  Urgent
```

| On screen | Meaning |
| --- | --- |
| Blue card or tab with "here" | The tab you are in. Nothing else is ever blue. |
| Orange card, **Needs you** | It is waiting for a permission, an answer or a plan review, or it stopped on an error. After ten minutes the time turns orange and bold too. |
| Green card, **Finished** | It is done and you have not looked yet. The card lights up once when this happens, or when you come back to the window. |
| Grey card, **Your turn** in blue-green | You have seen the answer, or you stopped it yourself. It stays like this until you send a message or dismiss it. |
| Dark card with moving bars, **Working** in purple | It is busy. With room to spare the card also says what you asked, or that something still runs in the background. |
| One grey line, **Idle** | You dismissed it, or have not asked it anything yet |
| A light block at the left edge of a card or line | Selected with the keyboard. A selected card opens up, to show more of the question or answer. |

- **At the top**, Needs you, Finished, Your turn and Working each have a fixed place. One that nobody has is left out. Click a count to go to the Claude that has had that status longest.
- **When the list is longer than the window**, its first and last line say what is out of sight, in the colour of the most urgent one there: `↓ Needs you 2, below`. When you go to a tab that is out of sight, the list scrolls to it.
- **At the bottom** you read where `Ctrl-a` `u` takes you, when somebody waits elsewhere, and how to open the [menu](../claude-menu/README.md). Without the menu that line names the key for the list.
- **Map** lists everything in a fixed order. **Urgent** puts whoever needs you first, in the order of the shortcut below. Click their names at the bottom, or press `v`, to switch.
- **A tab that you did not name** shows the title of its conversation instead of a word like zsh.

## Keys

`Ctrl-a` below stands for your own tmux prefix. Plain tmux uses `Ctrl-b`.

| Key | What it does |
| --- | --- |
| `Ctrl-a` then `u` | Go to who is **up next**: needs you, then Finished, then Your turn, and the longest wait first. Press it again for the next one; everybody gets one turn before it starts again. Works while the sidebar is hidden too. |
| `Ctrl-a` then `a` | Move the keyboard to the sidebar, on whoever needs you. Again to go back. |
| `Ctrl+Shift+S` | Hide or show the sidebar |

The keys you know from a browser work on your tabs, in Ghostty:

| Key | What it does |
| --- | --- |
| `Ctrl+Shift+T` | New tab, in the folder you are in |
| `Ctrl+Tab`, `Ctrl+Shift+Tab` | Next tab, previous tab |
| `Alt+1` to `Alt+9` | The tab with that number in this session. Not on a Mac. |

With the keyboard in the sidebar:

| Key | What it does |
| --- | --- |
| Arrows or `j` `k`, `Tab`, `Shift+Tab` | Move by row, or by session |
| `Enter` / `Esc` | Open / go back |
| `u` | Up next, the same as the shortcut |
| `d` | Dismiss a Claude you are done with: it becomes Idle. `d` again brings it back. In Urgent the next one is selected, so you can clear several in a row. |
| `c` | New Claude in a new tab, in the folder of that session |
| `n` | New session, in the folder you are in. With Claude menu installed you then choose a Claude for its first tab, as from the menu. |
| `r` `x` | Rename, close. Closing always asks first. With Claude menu installed, a name is asked in a box in the middle of the window. |
| `v` | Switch between Map and Urgent |

With the mouse: click opens, right-click closes.

## Leaving and coming back

- **Closing the Ghostty window** only closes the view, so Ghostty does not ask. Your tabs and Claudes keep running, and are there when you open Ghostty again. Only a program that you started outside tmux ends with the window.
- **Leaving tmux** (`Ctrl-a` then `d`) ends in a plain shell. It says what keeps running, and that typing `claude-sidebar` brings you back. In that shell the browser keys type a few stray characters.
- **Closing the last tab** of a session shows another session. After the very last one you are in a plain shell.

## Notifications

You get one when a Claude needs you or finishes while you are in another app. It gives the title of the conversation, and the question or the start of the answer. What happened more than 30 seconds ago, for example before a restart, is not announced again.

**On Ubuntu with Ghostty from the snap** they need one extra file, which the installer adds: `~/.local/share/applications/com.mitchellh.ghostty.desktop`. GNOME drops a notification from an app whose name it cannot look up. Ghostty calls itself `com.mitchellh.ghostty`, but the snap describes it as `ghostty_ghostty`. The file only connects the two: you get no second icon. It is not written when GNOME already finds a file with that name, and uninstalling removes it only if it is ours.

## How it works

- **Status:** Claude Code hooks call `claude-sidebar hook`, which stores the status on Claude's own tmux split, as `@claude_state` and other `@claude_` options. It disappears when the split does. What changes with every tool, such as what a Claude is doing now, is in a small file per split below `~/.local/state/claude-sidebar`, only for you to read: tmux draws every window again when an option is set. The hooks of one Claude take turns, so two events of the same moment do not undo each other. Uninstalling removes that folder.
- **What outlives a tab:** in the same folder, one file `for-you.json` for each tmux server, only for you to read. It holds the work that finished and that you have not checked, with the size of the change, the last request and answer of each conversation, your own notes, and a few counts per day. What came from a Claude goes by itself after 14 days, also that of a tmux server you no longer use: a list looks for those when it starts. Your notes stay until you close them, or until you uninstall: that deletes this file and your settings for good, without a copy in the backups. A conversation that you open again in another tab gets its last request and answer back from it. Nothing on screen shows the rest yet.
- **The size of a change** is what is different in the whole checkout since your request, or since you last checked its work, so your own edits and those of another Claude in the same folder count too. The program asks Git, beside Claude, which does not wait for it: at your request it notes the files as they are, through a copy of Git's index, and at the finish it counts from there. What you had staged, and your stashes, stay as they are. The files as they were are kept in the repository's own store, which Git cleans by itself. There is no size outside Git, after a change of branch, with more than 200 files that Git does not know, or when Git needs more than 10 seconds.
- **What a hook costs:** about 60 ms for each event, the middle of 15 runs, 61 to 63 at different moments (29 Dec 2026, Ubuntu, tmux 3.4). The one before each tool runs beside Claude, which does not wait for it. The hooks of one Claude take turns, but the tools of its helpers do not wait for each other.
- **The frame:** the sidebar runs in a second, bare tmux wrapped around yours. Closing the window only detaches, so your sessions keep running.
- **"Here" follows you at once:** three tmux hooks, in place 90 of `session-window-changed`, `client-session-changed` and `window-pane-changed`, call `claude-sidebar poke`, and every open list looks again. Without them the list looks once a second. Hooks of your own on the same events stay, if you give them a number or use `set-hook -ga`; a plain `set-hook -g` below ours replaces ours.
- **The browser keys** have two halves. Ghostty turns the key into the bytes that a terminal sends for it, and tmux binds what arrives. Install both, or neither. For `Ctrl+Shift+T`, `Ctrl+Tab` and `Ctrl+Shift+Tab` those bytes are the long form of a key, which names every key that is held. The frame passes them on to your tmux, and with a newer tmux (seen with 3.8a) it keeps the long form of `Ctrl+Shift+T` and `Ctrl+Shift+Tab` only when your tmux has asked for it. So the sidebar turns `extended-keys` on, the tmux setting that asks, unless you set it to `always` yourself. For programs inside tmux this means that one that asks for the long form gets it, for example to tell Shift+Enter from Enter. Nothing changes for a program that does not ask.
- **Files:** `claude-sidebar` is the whole program: Python, no packages to install. `install.py` adds the lines from `tmux.conf` and `ghostty.conf` to your settings, the hooks to `~/.claude/settings.json`, and the notification file.
- **After an update** in a running tmux: `claude-sidebar reload` first, then `tmux source-file ~/.tmux.conf`. A list that still runs the old program does not know the poke. Then close the Ghostty window (on a Mac, quit Ghostty) and open it again; your tabs keep running. With tmux 3.8a, `Ctrl+Shift+T` and `Ctrl+Shift+Tab` did nothing after the setting `extended-keys` was turned on in a running tmux, until the window was opened again.

For other programs:

| Command | What it does |
| --- | --- |
| `claude-sidebar watch` | Prints the list as a line of JSON whenever it changes. Work that you have checked, and a Claude that you put away, are idle there. The [top bar](../claude-topbar/README.md) uses it. |
| `claude-sidebar go ID` | Shows the Claude with this id from that list |
| `claude-sidebar next --say [CLIENT]` | Prints who the shortcut would open, and opens nothing: one line with status (`needs`, `done` or `turn`), session, tab number, tab name and title, with a tab character between them. Nothing when nobody waits elsewhere. The [menu](../claude-menu/README.md) uses it. |
| `claude-sidebar tab N [CLIENT]` | Opens tab N of the session you are in, or says that there is none |

`CLIENT` is tmux's `#{client_tty}`; without it they take the window you used last. The last two are a contract: they always end well and never print an error, so change them only together with who uses them.

## Settings

`claude-sidebar set` shows them, `claude-sidebar set NAME` shows one with what it can be, and `claude-sidebar set NAME VALUE` changes it. They are in `~/.config/claude-sidebar/settings`, which you can also change by hand. A wrong value counts as no choice. Uninstalling removes the file, without a copy in the backups.

| Name | Values, the usual one first | What it does |
| --- | --- | --- |
| `for_you` | `off`, `on` | With `on`, each Claude is told to end an answer with a list of what it leaves for you, when there is something. Those lines are kept apart from the answer once it has finished; while helpers still run they stay in it. It costs a few sentences of context in every conversation. |
| `theme`, `motion`, `round_labels` | `dark` `light` `plain` `none`; `lively` `calm` `still`; `yes` `no` | For the new look. Today's look does not use them yet. `NO_COLOR` counts as `none` as long as you have not chosen a theme. |

## Why it is the way it is

- **A fixed sidebar, not a popup:** a popup is easily forgotten.
- **Closing asks in the sidebar, not in the box of Claude menu:** the question stays next to the list, and the keyboard too, so you can close several in a row.
- **Words plus colour, never icons alone:** icons were not clear enough.
- **The tab comes first on a card:** it is the name you chose and the one tmux's bar shows. It used to stand small at the bottom, cut to a few letters.
- **Blue only means "you are here":** it used to mean Working and the selected view as well, which hid the current tab.
- **Cards are filled, and calm where nothing is asked of you:** orange and green are the fills that call you. Colours fade to grey on the right, so text stays easy to read.
- **No white block for the selection:** it was the brightest thing on the screen, and hid the colour of the status. A light block in the margin says the same, and the selected card opens up in place instead of being repeated below the list.
- **No hook matcher names `ExitPlanMode`:** that switches off Claude's own plan screen. `PermissionRequest` already covers it.
- **Looking at an answer does not make it Idle:** that is how finished ones got lost. "Your turn" is stored as `@claude_seen`, next to the state and not in it, because older versions stop on a state they do not know. It holds the time of the answer you saw, so it can never hide a newer one.
- **Cards take the room there is:** in a tall window they have space around them and show more of a question or answer. When it gets full they shrink in steps, down to one line for each Claude, and only then does the list scroll. A fixed short list looked cramped while half the window was empty.
- **Only who is busy or waits gets a card:** idle ones and tabs without a Claude are one quiet line, so the cards stand out.
- **The list does not move when you switch tabs:** "here" takes the place of the time, and a card keeps its size.
- **The shortcut remembers who had a turn, not a place in the list:** opening a finished one changes its place.
- **`u` and not `g`:** tmux 3.8 uses `g` itself.
- **A notification file instead of another way to notify:** Ghostty sends the notification itself, so a click on it can bring you back to its window.
- **On Linux, Ghostty's own keys for a new tab and for a split are taken over or switched off:** such a tab or split would open without the sidebar, and nothing in it survives closing the window. On a Mac its Cmd keys for them are left as they are.
- **No Alt and a number on a Mac:** on many keyboards there Option and a number type brackets and other signs.
- **Only lines that changed are redrawn:** the bars move ten times a second, and that should cost next to nothing.
- **The end of the screen is read after a permission request:** Claude sends no event when you approve something.
- **The Ghostty line is wrapped in `sh -c '…'`:** a Mac puts `exec` in front of it, which would drop everything after the first `;` and close the window when you detach.

## Requirements

tmux 3.4, Python 3.9 at `/usr/bin/python3`, Claude Code 2.1.353, and Ghostty 1.3 for the automatic opening. `install.py check` tests for these.

## Checking it

```sh
python3 tests/run.py              # everything, usually under a minute
python3 tests/run.py map install  # only some groups
python3 tests/run.py rows         # how cards share the room; no tmux, under a second
```

The checks simulate Claude and Ghostty, so also try both for real once: see step 6 in [CLAUDE.md](../../CLAUDE.md). Press the browser keys once too.

| Tested on | Result |
| --- | --- |
| Ubuntu 24.04, tmux 3.4, Python 3.12 | 710 checks pass (29 Dec 2026) |
| The same with real Claude conversations | A real Claude showed the right status in the version before the tab-first cards. With them, a real Claude read as Working and "here" in a running sidebar while it worked in the tab in front; the other statuses were not checked again |
| Ubuntu with the real Ghostty 1.4 | It accepts the settings file. **Not yet tried by hand:** the browser keys on a real keyboard, and a notification that reaches GNOME with the extra file |
| Linux set up like a Mac, with tmux 3.8a and Python 3.9: `tests/mac-like.Dockerfile` | 709 checks pass (29 Dec 2026). The one that is left out needs a program that is not in it. The same number passes with `-e SETUP_SYSTEM=Darwin` after `docker run`, which makes the installer set things up as on a Mac. Run it after a change to the keys, because tmux 3.8a treats two of them differently from 3.4: it calls Ctrl+Shift+Tab by another name, and it needs `extended-keys` for that key and for Ctrl+Shift+T (see "The browser keys" above). Until both were corrected on 27 Dec 2026, Ctrl+Shift+Tab did not go back there, and Ctrl+Shift+T opened no tab where your tmux settings said nothing about `extended-keys` |
| A real Mac on GitHub: the tmux that `brew install tmux` gives, Apple's Python 3.9.6 | The checks run there when a change to the programs they check is pushed (`.github/workflows/check.yml`); the last result is under Actions on GitHub. All passed on 19 Dec 2026, before "Your turn", the cards and the browser keys. On 27 Dec 2026, with tmux 3.8a, 335 passed and 5 failed, and most checks of the browser keys did not run, because their group stopped early. One failure was a real fault: Ctrl+Shift+Tab did not go back. The other four were put down to the checks. One of them, a right-click that asked nothing, could not be looked into on a Mac. On a slowed Linux the same failure came from a click made while the list was being drawn again; such a click can still hit the row next to the one that was meant. What failed was corrected the same day and tried on Linux with tmux 3.8a. No Mac had run the corrections when this was written: only a later run there can say whether they hold. When GitHub has no Mac free, that part is cancelled without having run |
| A Mac with the real Ghostty and Claude Code | **Not yet tried.** Check the automatic opening and the notifications by hand. |
