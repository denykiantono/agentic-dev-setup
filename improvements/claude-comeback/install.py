#!/usr/bin/env python3
"""Install, check or remove Claude comeback, on Linux or macOS.

  install.py             install it, or update it to the version in this repo
  install.py --dry-run   show exactly what would change, and change nothing
  install.py check       say what is missing or out of date
  install.py uninstall   take it out again

Only its own lines are added to or removed from your files. Every file it changes
is first copied to ~/.local/share/agentic-dev-setup/backups.
"""
import os, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
from settings_files import BIN, MAC, PLUGINS, Block, claude_folders, find, folders_noted, python_version, read, settings, settings_text, short, start, tmux_conf, version, HOME

PROGRAM = BIN / "claude-comeback"
OURS = re.compile(r"claude-comeback")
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


def hooks(found, install):
    """Your settings with our hooks added or removed; other hooks keep their place."""
    kept = {}
    for event, groups in (found.get("hooks") or {}).items():
        left = []
        for group in groups:
            mine = [h for h in group.get("hooks", []) if OURS.search(h.get("command", ""))]
            others = [h for h in group.get("hooks", []) if h not in mine]
            if others or not mine:
                left.append(dict(group, hooks=others) if mine else group)
        if left:
            kept[event] = left
    if install:
        wanted = {event: {"hooks": [{"type": "command", "command": str(PROGRAM), "args": ["hook"], "timeout": 5}]} for event in EVENTS}
        ours = [g for groups in (found.get("hooks") or {}).values() for g in groups if any(OURS.search(h.get("command", "")) for h in g.get("hooks", []))]
        if len(ours) == len(wanted) and all(group in (found.get("hooks") or {}).get(event, []) for event, group in wanted.items()):
            return found                # already there: keep its place, or two improvements would move each other's hooks forever
        for event, group in wanted.items():
            kept.setdefault(event, []).append(group)
    result = {k: v for k, v in found.items() if k != "hooks" or kept}
    if kept:
        result["hooks"] = kept
    return result


def plan(install):
    """Every file of ours, as (path, text after)."""
    claude = [(folder / "settings.json", settings(folder / "settings.json")) for folder in claude_folders("claude-comeback", install)]
    return [(PROGRAM, read(HERE / "claude-comeback") if install else None),
            BLOCK.change(tmux_conf(), read(HERE / "tmux.conf").splitlines(), install, PLUGINS),
            *((path, settings_text(now, hooks(now[1], install))) for path, now in claude),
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
