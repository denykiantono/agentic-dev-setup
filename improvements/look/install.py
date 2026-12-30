#!/usr/bin/env python3
"""Install, check or remove the shared look of Ghostty, tmux and Claude Code, the status line and the spinner words.

  install.py             install it, or update it to the version in this repo
  install.py --dry-run   show exactly what would change, and change nothing
  install.py check       say what is missing or out of date
  install.py uninstall   take it out again, and put back what it replaced

In Claude Code's settings it changes theme, statusLine, spinnerVerbs and one variable in env, which
lets Claude Code use exact colours inside tmux. What you had there is remembered in
~/.local/share/agentic-dev-setup/look-replaced.json. In the settings of tmux and Ghostty it adds one block
of lines each. Every file it changes is first copied to ~/.local/share/agentic-dev-setup/backups.
"""
import re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
import settings_files
from settings_files import BIN, CLAUDE, MAC, SETTINGS, SHARE, Block, claude_folders, claude_text, configs_noted, find, find_ghostty, folders_noted, ghostty_conf, python_version, read, remember, settings, short, start, still_remembered, tmux_conf, version

PROGRAM = BIN / "claude-statusline"
THEME = "themes/catppuccin-mocha.json"          # in the folder of Claude Code
REPLACED = SHARE / "look-replaced.json"
BLOCK = Block("look")
# refreshInterval: every minute as well, so that "not committed" is still right after you commit somewhere else
OURS = {"theme": "custom:catppuccin-mocha", "statusLine": {"type": "command", "command": str(PROGRAM), "refreshInterval": 60},
        "spinnerVerbs": {"mode": "replace", "verbs": read(HERE / "spinner-words.txt").split("\n")[:-1]},
        "env/CLAUDE_CODE_TMUX_TRUECOLOR": "1"}          # without it Claude Code uses only 256 colours inside tmux, so nothing matches exactly


def remembered(folder):
    """What the settings in this folder said before us, and what we last put there."""
    return {"yours": {}, "ours": {}, **settings_files.remembered(REPLACED, folder)}


def ours(key, value, old):
    """Whether this is what we put there, now or in an earlier version. Our status line with a padding added is still ours."""
    command = value.get("command") if key == "statusLine" and isinstance(value, dict) else None
    return value is not None and (value in (OURS[key], old["ours"].get(key)) or command == str(PROGRAM))


def needs():
    """Yield (must, message) for everything missing or too old."""
    python = python_version("/usr/bin/python3")
    if not python or python < (3, 9):
        yield True, "/usr/bin/python3 must be 3.9 or newer. " + ("Run: xcode-select --install" if MAC else "Update your system's python3 package.")
    if (version(find("tmux") or "tmux", "-V") or (9,)) < (3, 4):
        yield True, "tmux must be 3.4 or newer, because older ones do not know all of these colour settings."
    if (version(find("claude") or "claude", "--version") or (9,)) < (2, 1, 353):
        yield True, "Claude Code is older than 2.1.353, the version this was tested with. Run: claude update"
    if (version(find_ghostty() or "ghostty", "+version") or (9,)) < (1, 3):
        yield True, "Ghostty must be 1.3 or newer, because older ones do not have the theme under this name."


def pick(found, key):
    """A setting by its name; "env/X" is X inside env."""
    outer, _, inner = key.partition("/")
    return (found.get(outer) or {}).get(inner) if inner else found.get(outer)


def put(found, key, value):
    """Change a setting, or remove it when value is None. It keeps its place in the file."""
    outer, _, inner = key.partition("/")
    if inner:
        value = {**(found.get(outer) or {}), inner: value}
        value = {k: v for k, v in value.items() if v is not None} or None
    if value is None:
        found.pop(outer, None)
    else:
        found[outer] = value


def in_claude(folder, install):
    """What changes in this folder of Claude Code: the files in it, as (path, text after), and what to remember of it."""
    now = settings(folder / "settings.json")
    after, old = dict(now[1]), remembered(folder)
    for key, value in OURS.items():
        there = pick(after, key)
        if install:
            if not ours(key, there, old):
                old["yours"][key] = there
            elif key == "statusLine":
                value = {**value, **there, "type": "command", "command": str(PROGRAM)}      # with the padding or the interval you may have chosen
            old["ours"][key] = OURS[key]
            put(after, key, value)
        elif ours(key, there, old):                     # what you chose yourself since then stays
            put(after, key, old["yours"].get(key))
    return [(folder / THEME, read(HERE / "claude-theme.json") if install else None), (folder / "settings.json", claude_text(folder / "settings.json", now, after))], old


def plan(install):
    """Every file of ours, as (path, text after)."""
    lines = lambda name: read(HERE / name).splitlines()
    claude = [in_claude(folder, install) for folder in claude_folders("look", install)]
    return [(PROGRAM, read(HERE / "claude-statusline") if install else None),
            *BLOCK.in_tmux(lines("tmux.conf"), install),
            *BLOCK.in_ghostty(lines("ghostty.conf"), install),
            configs_noted("look", install),
            (REPLACED, remember(REPLACED, CLAUDE, claude[0][1]) if install else still_remembered(REPLACED)),
            *(file for files, _ in claude for file in files),
            folders_noted("look", install)]


def yours(path):
    """The lines of a settings file that are not in our block."""
    inside = False
    for line in (read(path) or "").splitlines():
        inside = line == BLOCK.start or (inside and line != BLOCK.end)
        if not inside and line != BLOCK.end:
            yield line


def warnings():
    """Settings of yours that ours replace."""
    now = settings()[1]
    for key, what in (("theme", "colour theme"), ("statusLine", "status line"), ("spinnerVerbs", "spinner words")):
        if now.get(key) is not None and not ours(key, now[key], remembered(CLAUDE)):
            yield f"Your own {what} in {short(SETTINGS)} is replaced. Uninstalling puts it back."
    setting = lambda line: tuple(part.strip() for part in line.partition("=")[::2])
    ghostty = dict(setting(line) for line in read(HERE / "ghostty.conf").splitlines() if not line.startswith("#"))
    for line in yours(ghostty_conf()):
        name, value = setting(line)
        if name in ghostty and value != ghostty[name]:
            yield f"{short(ghostty_conf())} already has '{line.strip()}': the last one in the file wins."
    for line in yours(tmux_conf()):
        if re.match(r"\s*set(-option)?\s.*\bstatus-format\b", line):
            yield f"{short(tmux_conf())} has its own status-format. If tmux's own part for status-right is not in it, your usage limits stay in Claude's status line."


if __name__ == "__main__":
    start(__doc__, "The look", plan, needs, warnings, [PROGRAM],
          "To see it: press Ctrl+Shift+, in Ghostty (on a Mac Cmd+Shift+,) to load its colours, and run: tmux source-file " + short(tmux_conf()) +
          "\nThe space at the edges comes with the next Ghostty window you open."
          "\nClaude Code picks up the theme and the status line by itself, and your usage limits appear in the bar at the bottom"
          "\nafter the next answer. Spinner words appear in new conversations.",
          "Removed. In Ghostty press Ctrl+Shift+, (on a Mac Cmd+Shift+,). tmux keeps the bar and its colours until you restart it."
          "\nWhat was noted on open panes about how full each context is stays there until they close. The sidebar no longer shows it.")
