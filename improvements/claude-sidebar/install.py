#!/usr/bin/env python3
"""Install, check or remove the Claude sidebar, on Linux or macOS.

  install.py             install it, or update it to the version in this repo
  install.py --dry-run   show exactly what would change, and change nothing
  install.py check       say what is missing or out of date
  install.py uninstall   take it out again. What the sidebar kept is deleted for good, without a copy:
                         your own notes, the work to check, what Claudes left for you, and your settings of it

Only its own lines are added to or removed from your files. Every file it changes
is first copied to ~/.local/share/agentic-dev-setup/backups. Where Ghostty is a snap, it
also adds the small file without which GNOME drops Ghostty's notifications.
"""
import functools, os, re, shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
from settings_files import BIN, HOME, MAC, Block, Problem, allowed, claude_folders, claude_text, configs_noted, find, find_ghostty, folder_named, folders_noted, ghostty_conf, python_for, read, settings, short, start, tmux_conf, version, with_hooks, with_python

PROGRAM = BIN / "claude-sidebar"
VIEWS = BIN / "claude-sidebar-views.py"              # everything of the program that draws. It lies beside it, and only the list loads it
STATE = HOME / ".local/state/claude-sidebar"        # what the sidebar keeps about your Claudes, one folder for each tmux server
CHOSEN = HOME / ".config/claude-sidebar/settings"   # what you chose with claude-sidebar set. Only uninstalling touches it, so check never complains about a choice
# What older notes let you add by hand, as whole lines: the two keys in tmux, and the start in Ghostty. Any other line that names the sidebar is yours
BY_HAND = re.compile(r"""bind(-key)?\s+(-N\s+"[^"]*"\s+)?(a\s+run(-shell)?\s+(-b\s+)?"[^"]*/claude-sidebar focus|u\s+run(-shell)?\s+(-b\s+)?"[^"]*/claude-sidebar next) \#\{client_tty\}\""""
                     r"""|initial-command\s*=\s*shell:(/bin/sh -c ')?["']?[^;&|"']*/claude-sidebar["']? open\b.*""")


class Lines(Block):
    """Our block, which also replaces what older notes let you add by hand, and its Ghostty key.

    The other lines are settings that you may have chosen yourself, such as detach-on-destroy, so outside our block they stay.
    """

    def without(self, text, lines, path):
        return super().without(text, [line for line in lines if line.startswith("keybind = ctrl+shift+s=")], path)


BLOCK = Lines("claude-sidebar", by_hand=BY_HAND)

# GNOME shows a notification only from an app whose name it can look up. Ghostty calls itself GHOSTTY,
# but its snap describes it to GNOME as ghostty_ghostty, so GNOME drops its notifications without a word.
GHOSTTY = "com.mitchellh.ghostty.desktop"
SNAP = Path(os.environ.get("SETUP_SNAP_APPS") or "/var/lib/snapd/desktop/applications") / "ghostty_ghostty.desktop"      # SETUP_SNAP_APPS is for the tests
DATA = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
APP = folder_named("XDG_DATA_HOME", HOME / ".local/share") / "applications" / GHOSTTY
APP_OURS = "# Added by the Claude sidebar (agentic-dev-setup), which also removes it"

# The Claude Code events that tell the sidebar what each Claude is doing. Never name the
# ExitPlanMode tool in a matcher here: that switches off Claude's own plan screen, and
# PermissionRequest already covers permissions, questions and plans.
EVENTS = {"SessionStart": None, "UserPromptSubmit": None, "PermissionRequest": None, "PreToolUse": None, "PostToolBatch": None, "TaskCreated": None,
          "Notification": "permission_prompt|elicitation_dialog|elicitation_url_dialog|quota_auto_resume_fired|quota_auto_resume_stale|quota_auto_resume_disabled",
          "Stop": None, "StopFailure": None, "Interrupt": None, "SessionEnd": None}
NO_WAITING = ("PreToolUse",)        # Claude does not wait for these: they come before every tool, and only say what it is doing


@functools.lru_cache(maxsize=None)
def python():
    """The Python that the program is started with. Looked for once: each try starts one."""
    return python_for(PROGRAM)


def needs():
    """Yield (must, message) for everything missing or too old."""
    brew = lambda what, linux: f"brew install {what}" if MAC else linux
    if not python():
        yield True, ("No Python 3.9 or newer was found that the sidebar can use: one in a virtual environment, or with a space in its path, does not count. "
                     + ("Run: xcode-select --install" if MAC else "Install or update your system's python3 package."))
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
        yield False, "Ghostty was not found. Without it the sidebar does not open by itself: run claude-sidebar in any terminal. In other terminals there are no notifications yet."
    elif (version(ghostty, "+version") or (0,)) < (1, 3):
        yield True, "Ghostty must be 1.3 or newer, because older ones read a different settings file."
    if read(APP) is None and app_file(True)[1]:
        yield False, f"GNOME does not know Ghostty's snap by the name it uses, and drops its notifications. Installing adds {short(APP)}, which solves that."
    if str(PROGRAM.parent) not in os.environ.get("PATH", "").split(os.pathsep):
        yield False, "~/.local/bin is not on your PATH, so typing claude-sidebar will not work until you add it: put this line at the end of ~/.zshrc (for zsh) or ~/.bashrc (for bash), and open a new terminal: export PATH=\"$HOME/.local/bin:$PATH\""


def hooks(path, found, install):
    """Your settings in this file with our hooks added or removed."""
    call = {"type": "command", "command": str(PROGRAM), "args": ["hook"], "timeout": 5}
    return with_hooks(path, found, "claude-sidebar", {event: {**({"matcher": matcher} if matcher else {}), "hooks": [{**call, "async": True} if event in NO_WAITING else call]}
                                                      for event, matcher in EVENTS.items()} if install else {})


def app_file(install):
    """The file that tells GNOME who com.mitchellh.ghostty is, as (path, text after). One that is not ours stays as it is."""
    now = read(APP)
    if now is not None and not now.startswith(APP_OURS):
        return APP, now
    folders = [DATA, *map(Path, (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"))]
    known = any(file != APP and file.exists() for file in (folder / "applications" / GHOSTTY for folder in folders))
    snap = read(SNAP)
    if not install or MAC or known or snap is None:
        return APP, None
    main = re.split(r"^\[", snap.split("[Desktop Entry]", 1)[-1], maxsplit=1, flags=re.M)[0]       # not the actions, which have a Name and Exec too
    same = [line for line in main.splitlines() if re.match(r"(Name|Exec|Icon)\s*=", line)]
    # No second icon among your apps, and no StartupWMClass, so that the window keeps the icon it has in the dock.
    return APP, "\n".join([APP_OURS, "[Desktop Entry]", "Type=Application", *same, "Comment=Lets GNOME show Ghostty's notifications. The snap describes Ghostty under another name.",
                           "Terminal=false", "NoDisplay=true"]) + "\n"


def ghostty_lines():
    """On a Mac without Alt and a number: many keyboards there type brackets and other signs with those keys."""
    lines = read(HERE / "ghostty.conf").splitlines()
    if MAC:
        lines = [line for line in lines if not re.search(r"\balt\+", line, re.I)] + read(HERE / "ghostty.mac.conf").splitlines()
    return lines


def plan(install):
    """Every file of ours, as (path, text after)."""
    program = read(HERE / "claude-sidebar")
    claude = [(folder / "settings.json", settings(folder / "settings.json")) for folder in claude_folders("claude-sidebar", install)]
    return [(PROGRAM, (with_python(program, python()) if python() else program) if install else None),
            (VIEWS, read(HERE / "claude-sidebar-views.py") if install else None),
            *BLOCK.in_tmux(read(HERE / "tmux.conf").splitlines(), install),
            *BLOCK.in_ghostty(ghostty_lines(), install),
            configs_noted("claude-sidebar", install),
            *((path, claude_text(path, now, hooks(path, now[1], install))) for path, now in claude),
            folders_noted("claude-sidebar", install),
            app_file(install)]


def warnings():
    """Settings of yours that ours will override, or the other way round."""
    bind = lambda key: r"""\s*bind(-key)?\s+(-N\s+("[^"]*"|'[^']*'|\S+)\s+)?""" + key + r"\s"
    last = "the one that comes last in the file wins"
    same = {*read(HERE / "tmux.conf").splitlines(), *ghostty_lines()}
    for path, name, means in ((ghostty_conf(), r"\s*initial-command\s*=", "Ghostty can run only one, and the last one in the file wins"),
                              (ghostty_conf(), r"\s*confirm-close-surface\s*=", "the sidebar sets it to false, and " + last),
                              (ghostty_conf(), r"\s*keybind\s*=\s*(ctrl\+shift\+[steo]|(ctrl\+|shift\+){1,2}tab" + ("" if MAC else r"|alt\+(digit_)?[1-9]") + r")\s*=",
                               "the sidebar uses this key too, and " + last),
                              (tmux_conf(), bind("a"), "this key now moves to the sidebar"),
                              (tmux_conf(), bind("u"), "this key now goes to the next Claude that waits for you"),
                              (tmux_conf(), bind(r"(-n|-T\s*root)\s+(M-[1-9]|C-S-t|S-C-t|C-Tab|C-S-Tab|S-C-Tab|C-BTab)"), "the sidebar uses this key for your tabs, and " + last),
                              (tmux_conf(), r"\s*set(-option)?\s.*\bextended-keys\s+[\"']?off\b", "the sidebar turns it on, because Ctrl+Shift+T and Ctrl+Shift+Tab need it in a newer tmux, and " + last),
                              (tmux_conf(), r"\s*set(-option)?\s.*\bdetach-on-destroy\b", "the sidebar sets it to off, and " + last)):
        inside = False
        for line in (read(path) or "").splitlines():
            inside = line == BLOCK.start or (inside and line != BLOCK.end)
            if re.match(name, line) and not inside and not BY_HAND.fullmatch(line.strip()) and line.strip() not in same:
                yield f"{short(path)} already has '{line.strip()}': {means}."


def forget():
    """Remove what the sidebar kept about your Claudes, and your settings of it. Not through the list of files, because every file there is
    first copied to the backups, and texts of requests and answers must not stay there.

    Where you made that folder a link, only what the sidebar itself makes goes: other things of yours can be there too, and the name of a
    folder does not tell, because a date such as 20261229 looks like the end of ours."""
    if not allowed(STATE) or not allowed(CHOSEN):       # a trial, in a home folder with links into another one
        print("note     what the sidebar kept lies outside this home folder, so it stays")
        return
    linked = STATE.is_symlink()
    ours = lambda: [folder / name for folder in STATE.glob("*") if re.search(r"-[0-9a-f]{8}$", folder.name)
                    for name in ("panes", "for-you.json", "for-you.json.new") if os.path.lexists(folder / name)]
    there = [path for path in (STATE, CHOSEN) if os.path.lexists(path)]
    if linked:
        for path in ours():
            try:
                shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink()
            except OSError:
                pass                        # it stays, and the last lines say so
            try:
                path.parent.rmdir()         # stays when something of yours is in it
            except OSError:
                pass
        if not ours():
            STATE.unlink()
    elif STATE in there:
        shutil.rmtree(STATE, ignore_errors=True)
    try:
        CHOSEN.unlink()
    except OSError:
        pass
    try:
        half = CHOSEN.with_name("settings.new")         # one that was being written when the computer stopped
        if os.path.lexists(half):
            half.unlink()
        CHOSEN.parent.rmdir()               # stays when something of yours is in it
    except OSError:
        pass
    for path in there:
        print("note     could not remove " + short(path) + ", so delete it by hand" if os.path.lexists(path) else "Removed: " + short(path))


def for_you():
    """What to say about the one setting that costs something, as long as you have not chosen."""
    try:
        if re.search(r"^\s*for_you\s*=", CHOSEN.read_text(encoding="utf-8", errors="replace"), re.M):
            return ""
    except OSError:                         # there is none, or it cannot be read, which must not stop anything here
        pass
    return ("\nTo decide: Claude can end its answers with what it leaves for you, and the sidebar collects that. It is off, because it adds a few sentences"
            "\nto the context of every conversation. To switch it on: claude-sidebar set for_you on")


def last_lines(ghostty):
    """What to do after installing. An update is loaded into the windows that are open; nothing has to be closed for it. Asked before
    installing, because it depends on the program that is there now."""
    try:
        before = read(PROGRAM)
    except Problem:                         # installing stops at it, and says so
        before = None
    load = "claude-sidebar reload ; tmux source-file " + short(tmux_conf())
    appear = "Claude sessions that are already open appear after their next message."
    if before is None:
        return (("To see it: quit Ghostty completely and open it again." if ghostty else "To see it: open a terminal and type claude-sidebar.") + " " + appear
                + "\nIf tmux or the sidebar was already running, first run: " + load)
    letters = ("" if VIEWS.name in before else "\nSome letters in the list do something else now: x marks work as checked (X closes), d shows the changes, "
               "n goes to the next who needs you, and s makes a session.")
    return ("Now run: " + load + "\nThat loads the new version into the windows that are open. Only if something still looks wrong then, "
            + ("quit Ghostty completely" if ghostty else "close the window with the sidebar") + " and open it again; your tmux sessions keep running." + letters)


if __name__ == "__main__":
    ghostty = find_ghostty()
    try:
        start(__doc__, "The sidebar", plan, needs, warnings, [PROGRAM, VIEWS],       # both as programs: of any other file a dry run prints every line
              last_lines(ghostty) + for_you(),
              "Removed. " + ("Quit Ghostty completely" if ghostty else "Close the window with the sidebar") + " and open it again; your tmux sessions keep running. tmux forgets the sidebar's keys when it is restarted."
              "\nWhat the sidebar kept is deleted for good, without a copy: your own notes, the work to check, what Claudes left for you, and your settings of it.")
    except SystemExit as end:
        if sys.argv[1:] == ["uninstall"] and not end.code:
            forget()
        raise
