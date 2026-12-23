# Claude in the top bar

**The problem:** the [sidebar](../claude-sidebar/README.md) is only visible inside the terminal. In any other app you cannot see whether your Claudes still work or wait for you.

**What it does:** shows them in GNOME's top bar, right next to the clock, with a little dancer for each one. Click it for the whole list, and click a Claude to go there.

## What you see

| In the bar | Meaning |
| --- | --- |
| Orange, hops and waves: **Needs you: alerts** | It is waiting for a permission, an answer or a plan review. With more than one: **2 need you** |
| Purple, dances: **3 working** | One dancer for each Claude that is busy, five at most; the number is always right |
| Green: **Finished: search** | Done, and you have not looked yet. It throws confetti once when it happens, then stands still |
| Blue-green: **2 your turn** | You have seen the answer. Only shown when there is nothing newer |
| Grey, asleep: **All quiet** | Nobody works or waits |

The list has the same cards, words and colours as the sidebar, most urgent first, and blue only means "here". A click on a card brings Ghostty to the front on that Claude. At the bottom you choose the dance: **Calm** or **Lively**.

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
- **It stands still when animations are switched off in GNOME.**

## Requirements

GNOME 46, as in Ubuntu 24.04, and claude-sidebar. On a Mac or another desktop the installer does nothing.

GNOME only loads an extension that names its version. After an upgrade: add the new version to `extension/metadata.json`, run the checks, fix what broke, and run `./install`.

After installing or updating, GNOME has to start again: on X11 press `Alt+F2`, type `r` and press `Enter`; your windows stay open. On Wayland log out and in.

## Checking it

```sh
python3 tests/run.py                # everything, about half a minute
python3 tests/run.py words bar      # only some groups: words, install, bar, list
python3 tests/shell.py some-folder  # pictures of the bar and the list
```

The checks run the extension in a real GNOME Shell without a window, with made-up Claudes and an empty window that plays Ghostty. So also try it once for real.

| Tested on | Result |
| --- | --- |
| Ubuntu 24.04, GNOME 46, hidden shell on Wayland | All checks pass |
