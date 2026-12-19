#!/usr/bin/env python3
"""Install, check or remove the Claude sidebar, on Linux or macOS.

  install.py             install it, or update it to the version in this repo
  install.py --dry-run   show exactly what would change, and change nothing
  install.py check       say what is missing or out of date
  install.py uninstall   take it out again

Only its own lines are added to or removed from your files. Every file it changes
is first copied to ~/.local/share/agentic-dev-setup/backups.
"""
import difflib, json, os, platform, re, shutil, subprocess, sys, time
from pathlib import Path

HERE, HOME = Path(__file__).resolve().parent, Path.home()
MAC = (os.environ.get("SETUP_SYSTEM") or platform.system()) == "Darwin"       # SETUP_SYSTEM is for the tests
PROGRAM = HOME / ".local/bin/claude-sidebar"
SETTINGS = HOME / ".claude/settings.json"
BACKUPS = HOME / ".local/share/agentic-dev-setup/backups"
START, END = "# >>> claude-sidebar >>>", "# <<< claude-sidebar <<<"
OURS = re.compile(r"claude[- ]sidebar", re.I)

# The Claude Code events that tell the sidebar what each Claude is doing. Never name the
# ExitPlanMode tool in a matcher here: that switches off Claude's own plan screen, and
# PermissionRequest already covers permissions, questions and plans.
EVENTS = {"SessionStart": None, "UserPromptSubmit": None, "PermissionRequest": None, "PostToolBatch": None,
          "Notification": "permission_prompt|elicitation_dialog|elicitation_url_dialog",
          "Stop": None, "StopFailure": None, "Interrupt": None, "SessionEnd": None}


class Problem(Exception):
    """Something a person has to decide or fix; nothing has been changed."""


# ---- what has to be there

def version(*command):
    try:
        out = subprocess.run(command, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = re.search(r"\d+(\.\d+)+", out.stdout + out.stderr)
    return tuple(map(int, found[0].split("."))) if found else None


def find(name, *places):
    places = [str(HOME / ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin", *places]
    return shutil.which(name) or shutil.which(name, path=os.pathsep.join(places))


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
    ghostty = find("ghostty", "/Applications/Ghostty.app/Contents/MacOS", str(HOME / "Applications/Ghostty.app/Contents/MacOS"))
    if not ghostty:
        yield False, "Ghostty was not found. Without it the sidebar does not open by itself; run claude-sidebar in any terminal."
    elif (version(ghostty, "+version") or (0,)) < (1, 3):
        yield True, "Ghostty must be 1.3 or newer, because older ones read a different settings file."
    if str(PROGRAM.parent) not in os.environ.get("PATH", "").split(os.pathsep):
        yield False, "~/.local/bin is not on your PATH, so typing claude-sidebar will not work until you add it."


# ---- your files, with and without our lines

def tmux_conf():
    xdg = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "tmux/tmux.conf"
    return xdg if xdg.exists() and not (HOME / ".tmux.conf").exists() else HOME / ".tmux.conf"


def ghostty_conf():
    """The file Ghostty itself would pick. On a Mac the one in Application Support is read last, so it wins."""
    folders = [Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "ghostty"]
    if MAC:
        folders.insert(0, HOME / "Library/Application Support/com.mitchellh.ghostty")
    files = [folder / name for folder in folders for name in ("config.ghostty", "config")]
    return next((f for f in files if f.is_file() and f.stat().st_size), folders[-1] / "config.ghostty")


def read(path):
    return path.read_text(encoding="utf-8") if path.exists() else None


def without_ours(text, lines, path):
    """Take out our block, and the same lines if they were once added by hand."""
    if text.count(START) != text.count(END):
        raise Problem(f"{path} has only one end of the block marked '{START}'. Repair that by hand first.")
    out, inside, gone = [], False, None         # gone: what was just removed, "block" or "line"
    for line in text.splitlines():
        if inside or line == START:
            inside, gone = line != END, "block"
        elif OURS.search(line) or line.strip() in lines:
            gone = gone or "line"
        else:
            if gone and not line and (gone == "block" or not out or not out[-1]):
                gone = None                     # this empty line came with what was removed
                continue
            gone = None
            out.append(line)
    if gone and out and not out[-1]:
        out.pop()
    return out


def with_block(text, lines, path, before=None):
    """Add our block at the end, or just before the first line that matches."""
    out = without_ours(text, lines, path)
    at = next((i for i, line in enumerate(out) if before and re.search(before, line)), None)
    block = [START, *lines, END]
    return out + [""] * bool(out) + block if at is None else out[:at] + block + [""] + out[at:]


def hooks(settings, install):
    """Your settings with our hooks added or removed; other hooks keep their place."""
    kept = {}
    for event, groups in (settings.get("hooks") or {}).items():
        left = []
        for group in groups:
            mine = [h for h in group.get("hooks", []) if OURS.search(h.get("command", ""))]
            others = [h for h in group.get("hooks", []) if h not in mine]
            if others or not mine:
                left.append(dict(group, hooks=others) if mine else group)
        if left:
            kept[event] = left
    if install:
        for event, matcher in EVENTS.items():
            call = {"type": "command", "command": str(PROGRAM), "args": ["hook"], "timeout": 5}
            kept.setdefault(event, []).append({**({"matcher": matcher} if matcher else {}), "hooks": [call]})
    result = {k: v for k, v in settings.items() if k != "hooks" or kept}
    if kept:
        result["hooks"] = kept
    return result


def plan(install):
    """Every file that has to change, as (path, text now, text after). None means no file."""
    files = [(PROGRAM, read(HERE / "claude-sidebar") if install else None)]
    ghostty_lines = read(HERE / "ghostty.conf").splitlines() + (read(HERE / "ghostty.mac.conf").splitlines() if MAC else [])
    for path, lines, before in ((tmux_conf(), read(HERE / "tmux.conf").splitlines(), r"^\s*run(-shell)?\s.*\btpm\b"),
                                (ghostty_conf(), ghostty_lines, None)):
        now = read(path) or ""
        after = with_block(now, lines, path, before) if install else without_ours(now, lines, path)
        files.append((path, "\n".join(after) + "\n" if after else None))
    try:
        settings = json.loads(read(SETTINGS) or "{}")
        after = hooks(settings, install)
    except (ValueError, AttributeError) as error:
        raise Problem(f"{SETTINGS} could not be understood ({error}). Repair it first.")
    files.append((SETTINGS, read(SETTINGS) if after == settings else json.dumps(after, indent=2, ensure_ascii=False) + "\n" if after else None))
    found = [(path, read(path), after) for path, after in files]
    return [(path, now, after) for path, now, after in found
            if now != after or (path == PROGRAM and after and not os.access(path, os.X_OK))]


def warnings():
    """Settings of yours that ours will override, or the other way round."""
    for path, name, means in ((ghostty_conf(), r"\s*initial-command\s*=", "Ghostty can run only one, and the last one in the file wins"),
                              (tmux_conf(), r"\s*bind(-key)?\s+a\s", "this key now moves to the sidebar")):
        for line in (read(path) or "").splitlines():
            if re.match(name, line) and not OURS.search(line):
                yield f"{short(path)} already has '{line.strip()}': {means}."


# ---- doing it

def short(path):
    return str(path).replace(str(HOME), "~", 1)


def apply(changes):
    folder = BACKUPS / time.strftime("%Y%m%d-%H%M%S")
    for path, now, after in changes:
        real = Path(os.path.realpath(path))         # keep a link a link
        if now is not None:
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copy2(real, folder / str(path.relative_to(HOME) if HOME in path.parents else path.name).replace("/", "__"))
        if after is None:
            real.unlink()
            continue
        real.parent.mkdir(parents=True, exist_ok=True)
        new = real.with_name(real.name + ".new")    # replaced in one step, so a crash cannot leave half a file
        new.write_text(after, encoding="utf-8")
        if now is not None:
            shutil.copymode(real, new)
        if path == PROGRAM:
            new.chmod(0o755)
        os.replace(new, real)
    return folder


def show(changes):
    for path, now, after in changes:
        print(f"\n{short(path)}: " + ("remove" if after is None else "new file" if now is None else "change"))
        if path != PROGRAM:
            for line in list(difflib.unified_diff((now or "").splitlines(), (after or "").splitlines(), lineterm="", n=1))[2:]:
                print("    " + line)


def main(args):
    if [a for a in args if a not in ("--dry-run", "check", "uninstall")] or len(args) > 1:
        sys.exit(__doc__)
    what = args[0] if args else "install"
    missing = [] if what == "uninstall" else list(needs())
    for must, message in missing:
        print(("MISSING  " if must else "note     ") + message)
    changes = plan(what != "uninstall")
    if what != "uninstall":
        for message in warnings():
            print("note     " + message)
    if what == "check":
        for path, now, _ in changes:
            print("MISSING  " + short(path) + (" is not there yet" if now is None else " is missing the sidebar's lines or has an older version"))
        wrong = changes or any(must for must, _ in missing)
        print("The sidebar is not completely installed." if wrong else "The sidebar is installed and up to date.")
        return 1 if wrong else 0
    if what == "--dry-run":
        show(changes)
        print("\nNothing was changed." if changes else "Nothing would change.")
        return 0
    if any(must for must, _ in missing):
        raise Problem("Fix what is marked MISSING first.")
    if not changes:
        print("Already up to date." if what == "install" else "There is nothing to remove.")
        return 0
    folder = apply(changes)
    print("Changed: " + ", ".join(short(path) for path, _, _ in changes))
    if folder.exists():
        print("Backups: " + short(folder))
    print("\nTo see it: quit Ghostty completely and open it again. Claude sessions that are already open appear after their next message."
          "\nIf tmux or the sidebar was already running: tmux source-file " + short(tmux_conf()) + " ; claude-sidebar reload"
          if what == "install" else "\nRemoved. Quit Ghostty completely and open it again; your tmux sessions keep running.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as problem:
        sys.exit(f"{problem}\nNothing was changed.")
