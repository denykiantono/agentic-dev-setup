#!/usr/bin/env python3
"""Install, check or remove the Claude sidebar, on Linux or macOS.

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
from settings_files import BIN, MAC, PLUGINS, Block, find, find_ghostty, ghostty_conf, read, settings, settings_text, short, start, tmux_conf, version, SETTINGS

PROGRAM = BIN / "claude-sidebar"
OURS = re.compile(r"claude[- ]sidebar", re.I)
BLOCK = Block("claude-sidebar", by_hand=OURS)

# The Claude Code events that tell the sidebar what each Claude is doing. Never name the
# ExitPlanMode tool in a matcher here: that switches off Claude's own plan screen, and
# PermissionRequest already covers permissions, questions and plans.
EVENTS = {"SessionStart": None, "UserPromptSubmit": None, "PermissionRequest": None, "PostToolBatch": None,
          "Notification": "permission_prompt|elicitation_dialog|elicitation_url_dialog",
          "Stop": None, "StopFailure": None, "Interrupt": None, "SessionEnd": None}


def needs():
    """Yield (must, message) for everything missing or too old."""
    brew = lambda what, linux: f"brew install {what}" if MAC else linux
    python = version("/usr/bin/python3", "-IS", "-c", "import sys; print(sys.version)")
    if not python or python < (3, 9):
        yield True, "/usr/bin/python3 must be 3.9 or newer. " + ("Run: xcode-select --install" if MAC else "Update your system's python3 package.")
    tmux = find("tmux")
    if not tmux:
        yield True, "tmux is not installed. " + brew("tmux", "Install the package called tmux, for example: sudo apt install tmux")
    elif (version(tmux, "-V") or (0,)) < (3, 4):
        yield True, "tmux must be 3.4 or newer. " + brew("tmux", "Your system's package is older; see improvements/terminal-tools")
    claude = find("claude")
    if not claude:
        yield False, "Claude Code was not found. The sidebar stays empty until it is installed."
    elif (version(claude, "--version") or (0,)) < (2, 1, 353):
        yield True, "Claude Code is older than 2.1.353, the version these hooks were tested with. Run: claude update"
    ghostty = find_ghostty()
    if not ghostty:
        yield False, "Ghostty was not found. Without it the sidebar does not open by itself; run claude-sidebar in any terminal."
    elif (version(ghostty, "+version") or (0,)) < (1, 3):
        yield True, "Ghostty must be 1.3 or newer, because older ones read a different settings file."
    if str(PROGRAM.parent) not in os.environ.get("PATH", "").split(os.pathsep):
        yield False, "~/.local/bin is not on your PATH, so typing claude-sidebar will not work until you add it."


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
        call = {"type": "command", "command": str(PROGRAM), "args": ["hook"], "timeout": 5}
        wanted = {event: {**({"matcher": matcher} if matcher else {}), "hooks": [call]} for event, matcher in EVENTS.items()}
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
    lines = lambda name: read(HERE / name).splitlines()
    now = settings()
    return [(PROGRAM, read(HERE / "claude-sidebar") if install else None),
            BLOCK.change(tmux_conf(), lines("tmux.conf"), install, PLUGINS),
            BLOCK.change(ghostty_conf(), lines("ghostty.conf") + (lines("ghostty.mac.conf") if MAC else []), install),
            (SETTINGS, settings_text(now, hooks(now[1], install)))]


def warnings():
    """Settings of yours that ours will override, or the other way round."""
    for path, name, means in ((ghostty_conf(), r"\s*initial-command\s*=", "Ghostty can run only one, and the last one in the file wins"),
                              (tmux_conf(), r"\s*bind(-key)?\s+a\s", "this key now moves to the sidebar"),
                              (tmux_conf(), r"\s*bind(-key)?\s+u\s", "this key now goes to the next Claude that waits for you")):
        inside = False
        for line in (read(path) or "").splitlines():
            inside = line == BLOCK.start or (inside and line != BLOCK.end)
            if re.match(name, line) and not inside and not OURS.search(line):
                yield f"{short(path)} already has '{line.strip()}': {means}."


if __name__ == "__main__":
    start(__doc__, "The sidebar", plan, needs, warnings, [PROGRAM],
          "To see it: quit Ghostty completely and open it again. Claude sessions that are already open appear after their next message."
          "\nIf tmux or the sidebar was already running: tmux source-file " + short(tmux_conf()) + " ; claude-sidebar reload",
          "Removed. Quit Ghostty completely and open it again; your tmux sessions keep running.")
