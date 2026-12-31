#!/usr/bin/env python3
"""Install, check or remove the Claude menu, on Linux or macOS.

  install.py             install it, or update it to the version in this repo
  install.py --dry-run   show exactly what would change, and change nothing
  install.py check       say what is missing or out of date
  install.py uninstall   take it out again

Only its own lines are added to or removed from your tmux file. Every file it changes
is first copied to ~/.local/share/agentic-dev-setup/backups.
"""
import re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
from settings_files import BIN, MAC, Block, configs_noted, find, python_version, read, short, start, tmux_conf, version

PROGRAM = BIN / "claude-menu"
BLOCK = Block("claude-menu")
KEYS = {"Space": "the menu", "N": "a new Claude", "v": "what a Claude changed", "h": "an old conversation", "b": "bringing conversations back",
        "?": "the keys page"}


def needs():
    """Yield (must, message) for everything missing or too old."""
    python = python_version("/usr/bin/python3")
    if not python or python < (3, 9):
        yield True, "/usr/bin/python3 must be 3.9 or newer. " + ("Run: xcode-select --install" if MAC else "Update your system's python3 package.")
    tmux = find("tmux")
    if not tmux:
        yield True, "tmux is not installed. " + ("brew install tmux" if MAC else "Install the package called tmux, for example: sudo apt install tmux")
    elif (version(tmux, "-V") or (0,)) < (3, 4):
        yield True, "tmux must be 3.4 or newer: 3.4 is the oldest version this was tested with."
    if not find("claude"):
        yield False, "Claude Code was not found. The menu opens, but its lines about Claude do nothing until it is installed."


def plan(install):
    """Every file of ours, as (path, text after)."""
    return [(PROGRAM, read(HERE / "claude-menu") if install else None),
            *BLOCK.in_tmux(read(HERE / "tmux.conf").splitlines(), install),
            configs_noted("claude-menu", install)]


def warnings():
    """Keys of yours that ours take over."""
    inside = False
    for line in (read(tmux_conf()) or "").splitlines():
        inside = line == BLOCK.start or (inside and line != BLOCK.end)
        found = re.match(r"""\s*bind(-key)?\s+(-N\s+("[^"]*"|'[^']*'|\S+)\s+)?["'\\]?(Space|[Nvhb?])["']?\s""", line)
        if found and not inside:
            yield f"{short(tmux_conf())} already has '{line.strip()[:60]}': that key is used for {KEYS[found.group(4)]}, and the one that comes last in the file wins."


if __name__ == "__main__":
    start(__doc__, "The Claude menu", plan, needs, warnings, [PROGRAM],
          "To use it: run tmux source-file " + short(tmux_conf()) + " once. Then press your tmux prefix and Space."
          "\nSpace used to switch between tmux's ready-made split layouts; that is gone. ? used to list every key of tmux; now it opens"
          "\nthe page with the keys worth knowing. The full list is still there: your prefix, then :, then type list-keys -N",
          "Removed. tmux keeps the keys until it is restarted. To have ? list every key again before that:"
          "\ntmux bind '?' list-keys -N")
