#!/usr/bin/env python3
"""Install, check or remove Claude comeback, on Linux or macOS.

  install.py             install it, or update it to the version in this repo
  install.py --dry-run   show exactly what would change, and change nothing
  install.py check       say what is missing or out of date
  install.py uninstall   take it out again

Only its own lines are added to or removed from your files. Every file it changes
is first copied to ~/.local/share/agentic-dev-setup/backups.
"""
import re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
from settings_files import BIN, HOME, MAC, Block, claude_folders, claude_text, configs_noted, find, folders_noted, python_version, read, settings, short, start, tmux_conf, version, with_hooks

PROGRAM = BIN / "claude-comeback"
BLOCK = Block("claude-comeback")
# The Claude Code events that say which conversation is in which tab, and whether Claude was in the middle of an answer
EVENTS = ["SessionStart", "UserPromptSubmit", "Stop", "StopFailure", "Interrupt", "SessionEnd"]
RESURRECT = r"\s*set(-option)?\s.*@resurrect-hook-post-(restore|save)-all\b"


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
    claude = find("claude")
    if not claude:
        yield False, "Claude Code was not found. Nothing is remembered until it is installed."
    elif (version(claude, "--version") or (0,)) < (2, 1, 353):
        yield True, "Claude Code is older than 2.1.353, the version these hooks were tested with. Run: claude update"
    if not any((HOME / place / "tmux-resurrect").is_dir() for place in (".tmux/plugins", ".config/tmux/plugins")):
        yield False, "tmux-resurrect was not found. It works without: each conversation then comes back in a new tab instead of its rebuilt one."


def hooks(path, found, install):
    """Your settings in this file with our hooks added or removed."""
    call = {"type": "command", "command": str(PROGRAM), "args": ["hook"], "timeout": 5}
    return with_hooks(path, found, "claude-comeback", {event: {"hooks": [call]} for event in EVENTS} if install else {})


def plan(install):
    """Every file of ours, as (path, text after)."""
    claude = [(folder / "settings.json", settings(folder / "settings.json")) for folder in claude_folders("claude-comeback", install)]
    return [(PROGRAM, read(HERE / "claude-comeback") if install else None),
            *BLOCK.in_tmux(read(HERE / "tmux.conf").splitlines(), install),
            configs_noted("claude-comeback", install),
            *((path, claude_text(path, now, hooks(path, now[1], install))) for path, now in claude),
            folders_noted("claude-comeback", install)]


def warnings():
    """Settings of yours that ours would replace."""
    inside = False
    for line in (read(tmux_conf()) or "").splitlines():
        inside = line == BLOCK.start or (inside and line != BLOCK.end)
        if re.match(RESURRECT, line) and not inside:
            yield f"{short(tmux_conf())} already has '{line.strip()[:70]}': tmux keeps only one such line, and the last one in the file wins."


if __name__ == "__main__":
    start(__doc__, "Claude comeback", plan, needs, warnings, [PROGRAM],
          "To switch it on: run tmux source-file " + short(tmux_conf()) + " once."
          "\nConversations that are already open are remembered from their next message on. To remember them right away: claude-comeback adopt"
          "\nAfter the next restart they come back by themselves. To see what is remembered: claude-comeback",
          "Removed. What it remembered stays in ~/.local/state/claude-comeback; delete that folder if you like.")
