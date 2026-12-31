# Claude in the top bar

**The problem:** the [sidebar](../claude-sidebar/README.md) is only visible inside the terminal. In any other app you cannot see whether your Claudes still work or wait for you.

**What it does:** shows them in GNOME's top bar, right next to the clock, with a little dancer for each one. Click it for the whole list, and click a Claude to go there.

## What you see

| In the bar | Meaning |
| --- | --- |
| Orange, hops and waves: **Needs you: alerts** | It is waiting for a permission, an answer or a plan review. With more than one: **2 need you** |
| Purple, dances: **3 working** | One dancer for each Claude that is busy, five at most; the number is always right |
| Green: **Finished: search** | Done, and you have not looked yet. It throws confetti once when it happens, then stands still |
| Blue-green: **Your turn: 2** | You have seen the answer, and Claude waits for yours. With characters when there is nothing newer, otherwise only these words |
| Grey, asleep: **All quiet** | Nobody works or waits. **No Claude open** when there is none at all |
| Grey: **Cannot read the list** | Reading it failed three times. It is tried again every half a minute; `claude-sidebar watch` in a terminal shows what is wrong. If the bar says **claude-sidebar is not installed** or **claude-sidebar is too old** instead, run `./install claude-sidebar` |

The list has the sidebar's words and colours, most urgent first, but not Paused: a Claude that waits for a usage limit counts as Working here. Each card says what the conversation is about, the start of the answer (two lines) or of the question (three lines), then the session and tab, the status and since when. A blue "here" instead of the time marks the tab you are in. A click on a card brings Ghostty to the front on that Claude; if that fails, for example because its tab was just closed, a notification says so. At the bottom you choose the dance: **Calm** or **Lively**.

**Finished** goes away here once you have opened the answer. In the sidebar it stays until you check the work with `x`; work that you checked there counts as idle here.

Every Claude has hair, headphones, a cap or an antenna, and keeps it for as long as its tab is open.

The bar is hidden while an app is fullscreen. The notifications of the sidebar still arrive.

## How it works

- **The list:** `claude-sidebar watch` prints it as JSON whenever something changes. The extension only shows it, and starts `claude-sidebar watch` again when it stops, for example after an update.
- **Going to a Claude:** `claude-sidebar go` switches tmux, and then the extension brings the Ghostty window to the front.
- **Files:** `extension.js` is the bar and the list, `words.js` decides what they say, `dancer.js` draws the characters.

## Why it is the way it is

- **An extension and not an app:** on Wayland, GNOME does not let an app keep itself at the edge of the screen. An extension works there too.
- **All thinking stays in claude-sidebar:** a mistake in an extension can freeze the whole desktop, so it has to stay small.
- **One dancer for each Claude:** you see how many work without reading. One mascot and only moving bars were the other two ideas.
- **Words next to every character:** icons alone were not clear enough.
- **Showing an answer here does not count as seeing it:** only opening it does.
- **Twelve pictures a second, and none when nobody moves:** dancing takes about 3% of one processor core, standing still nothing. Reading the list takes about 1%.
- **It stands still when animations are switched off in GNOME, and after five minutes without mouse or keyboard.** It moves again as soon as you are back. While an app keeps the screen awake, such as a video player, it goes on dancing.
- **Only what finished in the last half a minute is celebrated:** after a restart, yesterday's answers are not news.

## Requirements

GNOME 46, as in Ubuntu 24.04, and claude-sidebar. On a Mac or another desktop the installer does nothing.

GNOME only loads an extension that names its version. After an upgrade: add the new version to `extension/metadata.json`, run the checks, fix what broke, and run `./install`.

GNOME only reads an extension when you log in. To see it after installing or updating it: save your work, then log out and in again. Logging out closes your windows.

## Checking it

| Checks | What they do | Where they are safe |
| --- | --- | --- |
| `tests/without_desktop.py` | The words, the drawings and the installer, and the real extension with stand-ins for GNOME and a clock that runs ahead. A few seconds | Everywhere, also while you work. They open no window and use no graphics hardware |
| `tests/run.py`, `tests/shell.py` | The extension in a real GNOME Shell without a window, about half a minute. `shell.py` takes pictures | **Not on a laptop with an NVIDIA chip.** They start a hidden desktop, which can crash the desktop you are working in. Elsewhere: save your work first |

Everything that needs no desktop, or only some groups of it (syntax, words, logic, install):

```sh
python3 improvements/claude-topbar/tests/without_desktop.py
python3 improvements/claude-topbar/tests/without_desktop.py words install
```

These start hidden desktops. The first has the groups words, install, bar and list; the second takes pictures of the bar and the list:

```sh
python3 improvements/claude-topbar/tests/run.py
python3 improvements/claude-topbar/tests/shell.py some-folder
```

The stand-ins only know the rules of GNOME that we wrote into them. So after a change, also log out and in once and look at it.

| Tested on | Result |
| --- | --- |
| Ubuntu 24.04, GNOME 46, without a desktop | All checks pass |
| Ubuntu 24.04, GNOME 46, hidden shell on Wayland | All checks passed on 23 December 2026. The changes since then have not run in a real GNOME yet: the new cards, "Your turn" next to other news, resting while you are away, and the messages when something fails |
