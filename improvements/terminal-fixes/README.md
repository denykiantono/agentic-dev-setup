# Terminal fixes

**The problem:** a handful of small things grate all day when Claude Code runs inside tmux. Esc reaches Claude half a second late. A new tab opens in your home folder instead of the project you are in. Claude is never told that you looked away. And Claude Code deletes conversations after 30 days, so an old one cannot be continued.

**What it does:** it sets the few lines that fix these, and nothing else.

## What changes

| Before | After |
| --- | --- |
| Esc waits half a second before it reaches Claude. A key pressed in that time turns into an Alt shortcut: Esc then `p` opens the model list. | Esc arrives at once. |
| A new tab or split starts in your home folder. | It starts in the folder you are in. The keys are the same: `Ctrl-b` then `c`, `%` or `"`. |
| Claude Code shows "tmux focus-events off" and cannot tell whether you are looking. | It is told when you switch tabs or leave the window. Its one-line recap after a break depends on this. |
| Selecting text with the mouse copies it without a sign. | The same, and the bar at the bottom says "Copied" for a moment. |
| Closing a split or a tab asks "kill-pane 1? (y/n)", also when a Claude in it is in the middle of something. | It asks "Close this split?", says what is in it, and warns when the Claude in it is still busy. The keys are the same: `Ctrl-b` then `x` for a split, `&` for a tab. |
| Naming a tab asks "(rename-window)", naming a session "(rename-session)". | It asks in plain words. The keys are the same: `Ctrl-b` then `,` for a tab, `$` for a session. |
| These questions are on the last line of the window. | With Claude menu installed they are in a box in the middle of the window. Without it, or in a very small window, they stay on the last line. |
| tmux's own list of keys names these in tmux's words. | They are listed in plain words. |
| Conversations older than 30 days are deleted. | They are kept for 365 days. A longer time of your own stays as it is. |

This page writes `Ctrl-b`, tmux's own prefix: the key that you press before a tmux key. If you chose another, use yours.

## How to use it

```sh
./install terminal-fixes
tmux source-file ~/.tmux.conf
```

Esc and the keys for tabs and splits work at once. For programs to notice when you leave the Ghostty window, close the window and open it again once; your tabs keep running.

### Pasting a picture into Claude Code (Linux)

`Ctrl+V` with a screenshot on the clipboard needs a small program called `xclip`. Copying text does not need it. Without sudo, on Ubuntu or Debian:

```sh
cd "$(mktemp -d)" && apt-get download xclip
mkdir -p ~/.local/opt/xclip && dpkg -x xclip_*.deb ~/.local/opt/xclip
ln -s ~/.local/opt/xclip/usr/bin/xclip ~/.local/bin/xclip
```

The installer says when `xclip` is missing, except in a Wayland session or when it finds `xsel`. Without `xclip`, drag the picture file into the window instead.

## Why it is the way it is

- **10 thousandths of a second, not 0:** tmux needs a moment to tell Esc from the start of an Alt key or an arrow key. tmux itself changed its default from 500 to 10 in version 3.5.
- **Only on your own tmux:** the sidebar's frame around it already uses the same two settings.
- **`allow-passthrough` stays off:** many guides switch it on so that Claude's own alerts reach the terminal. Through the sidebar's frame they do not arrive anyway, and the sidebar already tells you who needs you.
- **`set-clipboard` stays as it is:** Claude Code copies without it, and switching it on would let any text printed in a tab change your clipboard.
- **365 days:** A year is enough to find an old conversation again without filling the disk.
- **The keys are tmux's own:** nothing new to learn. Only what they do and what they ask is corrected. Claude menu asks the same questions, in the same boxes.
- **Busy means Working or Needs you.** The sidebar notes that for each Claude; without the sidebar you get the question without the warning. After a Claude was killed from outside, the note can still be there and the warning comes once too often.

## Requirements

tmux 3.4 or newer. Claude Code for the last row of the table.

## Checking it

```sh
python3 improvements/terminal-fixes/tests/run.py
```

It takes about fifteen seconds and touches nothing of yours: tmux servers of its own (one plays the terminal, so that the questions can be read) and temporary home folders.

| Tested on | Result |
| --- | --- |
| Ubuntu 24.04, tmux 3.4, the checks above | 57 pass (30 Dec 2026) |
| Linux set up like a Mac, with tmux 3.8a and Python 3.9: `../claude-sidebar/tests/mac-like.Dockerfile` | 57 pass (30 Dec 2026) |
| macOS | GitHub runs these checks on a Mac as a trial (a step added on 27 Dec 2026): a failure there does not turn the run red; it shows as a warning on the run's page under Actions. The 50 checks of an earlier version passed there on 30 Dec 2026. By hand, nobody has tried it on a Mac yet. |
| In a real Ghostty window: Esc feels instant, the recap after a break | Not yet tried |
