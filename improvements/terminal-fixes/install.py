#!/usr/bin/env python3
"""Install, check or remove the small terminal fixes, on Linux or macOS.

  install.py             install them, or update them to the version in this repo
  install.py --dry-run   show exactly what would change, and change nothing
  install.py check       say what is missing or out of date
  install.py uninstall   take them out again, and put back what they replaced

Only its own lines are added to or removed from your tmux file. In Claude Code's settings it sets
cleanupPeriodDays, unless you already keep conversations longer; what you had there is remembered in
~/.local/share/agentic-dev-setup/terminal-fixes-replaced.json. Every file it changes is first copied
to ~/.local/share/agentic-dev-setup/backups.
"""
import os, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
from settings_files import CLAUDE, MAC, SETTINGS, SHARE, Block, claude_folders, claude_text, configs_noted, find, folders_noted, read, remember, remembered, settings, short, start, still_remembered, tmux_conf, version

BLOCK = Block("terminal-fixes")
REPLACED = SHARE / "terminal-fixes-replaced.json"
KEEP = "cleanupPeriodDays"
DAYS = 365                  # Claude Code deletes conversations after 30 days unless told otherwise
OWN = ((r"\s*set(-option)?\s.*\bescape-time\b", "the delay after Esc"), (r"\s*set(-option)?\s.*\bfocus-events\b", "telling programs when you look away"),
       (r"""\s*bind(-key)?\s+(-N\s+("[^"]*"|\S+)\s+)?(c|%|'"'|\\")\s""", "the key for a new tab or a split"),
       (r"""\s*bind(-key)?\s+(-N\s+("[^"]*"|\S+)\s+)?["'\\]?[x&,$]["']?\s""", "the key that closes a split, closes a tab, or names a tab or a session"))


def needs():
    """Yield (must, message) for everything missing or too old."""
    if (version(find("tmux") or "tmux", "-V") or (9,)) < (3, 4):
        yield True, "tmux must be 3.4 or newer: 3.4 is the oldest version these lines were tested with."
    if not MAC and not os.environ.get("WAYLAND_DISPLAY") and not (find("xclip") or find("xsel")):
        yield False, "xclip was not found, so Ctrl+V cannot paste a picture into Claude Code. The README says how to get it without sudo."


def number(value):
    return isinstance(value, int) and not isinstance(value, bool)


def in_claude(folder, install):
    """What changes in this folder of Claude Code: its settings, as (path, text after), and what to remember of them: what they said before us, and
    what we put there."""
    now = settings(folder / "settings.json")
    after, old = dict(now[1]), remembered(REPLACED, folder)
    there = after.get(KEEP)
    if install and not (number(there) and there >= DAYS):      # a longer time of your own stays as it is
        old = {"yours": old.get("yours") if there == old.get("ours") else there, "ours": DAYS}
        after[KEEP] = DAYS
    elif not install and old and there == old.get("ours"):      # what you chose yourself since then stays
        if old.get("yours") is not None:
            after[KEEP] = old["yours"]                           # in its own place in the file
        else:
            after.pop(KEEP)
    return (folder / "settings.json", claude_text(folder / "settings.json", now, after)), old


def plan(install):
    """Every file of ours, as (path, text after)."""
    claude = [in_claude(folder, install) for folder in claude_folders("terminal-fixes", install)]
    old = claude[0][1]
    return [*BLOCK.in_tmux(read(HERE / "tmux.conf").splitlines(), install),
            configs_noted("terminal-fixes", install),
            (REPLACED, (remember(REPLACED, CLAUDE, old) if old else read(REPLACED)) if install else still_remembered(REPLACED)),
            *(file for file, _ in claude),
            folders_noted("terminal-fixes", install)]


def warnings():
    """Settings of yours that ours replace."""
    there, old = settings()[1].get(KEEP), remembered(REPLACED, CLAUDE)
    if there is not None and there != old.get("ours") and not (number(there) and there >= DAYS):
        yield f"Your own {KEEP} of {there} in {short(SETTINGS)} is replaced by {DAYS}. Uninstalling puts it back."
    inside = False
    for line in (read(tmux_conf()) or "").splitlines():
        inside = line == BLOCK.start or (inside and line != BLOCK.end)
        for pattern, what in OWN:
            if re.match(pattern, line) and not inside:
                yield f"{short(tmux_conf())} already has '{line.strip()}' for {what}: the one that comes last in the file wins."


if __name__ == "__main__":
    start(__doc__, "The set of terminal fixes", plan, needs, warnings, [],
          "To use them: run tmux source-file " + short(tmux_conf()) + " once. Esc and the keys for tabs and splits work at once."
          "\nFor programs to notice when you leave the window, close the Ghostty window and open it again; your tabs keep running."
          f"\nClaude Code now keeps conversations for at least {DAYS} days. Before, it deleted them after 30.",
          "Removed. tmux keeps the settings until it is restarted. To undo them now: tmux set -s escape-time 500 \\; set -s focus-events off")
