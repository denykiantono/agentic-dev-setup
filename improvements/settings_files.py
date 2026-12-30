"""What the installers in this folder share: finding your settings files, adding or removing
only our own lines, and backing up what changes. Works on Linux and macOS with Python 3.9."""
import difflib, json, os, platform, pwd, re, shutil, subprocess, sys, time
from pathlib import Path

HOME = Path.home()
MAC = (os.environ.get("SETUP_SYSTEM") or platform.system()) == "Darwin"       # SETUP_SYSTEM is for the tests
BIN = HOME / ".local/bin"
SHARE = HOME / ".local/share/agentic-dev-setup"
BACKUPS = SHARE / "backups"
PLUGINS = r"^\s*run(-shell)?\s.*\btpm\b"          # the line that starts tmux plugins has to stay last


def trial():
    """Whether HOME names another home folder than the one of your account."""
    try:
        return os.path.realpath(HOME) != os.path.realpath(pwd.getpwuid(os.getuid()).pw_dir)
    except KeyError:                                # an account without a name has no home folder of its own to compare with
        return False


def allowed(folder):
    """Whether files in this folder may be changed. In a trial, with another home folder than the one of your account, a variable that was
    inherited still points to your real settings, so then only what lies in that other home counts."""
    return not trial() or HOME in Path(os.path.normpath(folder)).parents or Path(os.path.realpath(HOME)) in Path(os.path.realpath(folder)).parents


def folder_named(variable, usual):
    """The folder that this variable names, or else the usual one."""
    named = os.environ.get(variable) or ""
    return Path(os.path.normpath(named)) if os.path.isabs(named) and allowed(named) else usual


def config_folder():
    """Where tmux, Ghostty and others have their settings."""
    return folder_named("XDG_CONFIG_HOME", HOME / ".config")


def claude_folder():
    """Where Claude Code has its settings: the folder that CLAUDE_CONFIG_DIR names, or else ~/.claude."""
    named = folder_named("CLAUDE_CONFIG_DIR", HOME / ".claude")
    return HOME / ".claude" if os.path.realpath(named) == os.path.realpath(HOME / ".claude") else named       # also ~/.claude under another name


CLAUDE = claude_folder()
FOLDERS = SHARE / "claude-folders.json"         # which improvement went into which folder of Claude Code other than ~/.claude
SETTINGS = CLAUDE / "settings.json"


class Problem(Exception):
    """Something a person has to decide or fix; nothing has been changed."""


# ---- programs

def version(*command):
    try:
        out = subprocess.run(command, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = re.search(r"\d+(\.\d+)+", out.stdout + out.stderr)
    return tuple(map(int, found[0].split("."))) if found else None


def find(name, *places):
    places = [str(BIN), "/opt/homebrew/bin", "/usr/local/bin", *places]
    return shutil.which(name) or shutil.which(name, path=os.pathsep.join(places))


PYTHON = os.environ.get("SETUP_PYTHON") or "/usr/bin/python3"       # the one of the system. SETUP_PYTHON is for the tests


def python_version(path):
    """The version of this Python, such as (3, 9), or None when it does not start. What it prints then can have a number in it too, such as the
    name of a file that is gone, so only a good end counts, and nothing that it writes as an error."""
    try:
        done = subprocess.run([path, "-IS", "-c", "import sys; print(*sys.version_info[:2])"], capture_output=True, text=True, timeout=20)
        return tuple(map(int, done.stdout.split())) if not done.returncode else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def of_an_environment(path):
    """Whether this program lies in an environment, or is a link to one that does: it goes away when you delete that. The base of conda, which
    has a folder condabin, stays."""
    there = lambda place, name: os.path.exists(os.path.join(place, name))
    for _ in range(40):                             # links that go round in a circle
        folder = os.path.dirname(path)
        if any(there(place, "pyvenv.cfg") or (there(place, "conda-meta") and not there(place, "condabin")) for place in (folder, os.path.dirname(folder))):
            return True
        if not os.path.islink(path):
            return False
        path = os.path.normpath(os.path.join(folder, os.readlink(path)))
    return True


def good_python(path):
    """Whether the first line of a program of ours can name this Python: a whole path without a space, because that line ends at one, to a
    Python of 3.9 or newer that stays."""
    return bool(re.fullmatch(r"/\S+", path)) and not of_an_environment(path) and (python_version(path) or (0,)) >= (3, 9)


def python_for(program):
    """The Python for the first line of this program, or None when there is no good one. The one that is named there already stays as long as
    it is good, so that it does not depend on the terminal from which you install or check. Then the system's own, and then the others
    on your PATH and in the usual places."""
    named = re.match(r"#!(\S+) -IS$", (read(program) or "").split("\n", 1)[0])
    folders = [*(folder for folder in os.environ.get("PATH", "").split(os.pathsep) if folder.startswith("/")), "/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"]
    for path in dict.fromkeys([*([named[1]] if named else []), PYTHON, *(os.path.join(folder, "python3") for folder in folders)]):
        try:
            with open(path, "rb") as f:
                script = f.read(2) == b"#!"
            # A stand-in that starts another one: pyenv has scripts, which a Mac does not take in that line, and mise has links to itself
            if script or not os.path.basename(os.path.realpath(path)).startswith("python"):
                path = subprocess.run([path, "-IS", "-c", "import sys; print(sys.executable)"], capture_output=True, text=True, timeout=20).stdout.strip()
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        if good_python(path):
            return path
    return None


def with_python(text, path):
    """This program with that Python in its first line."""
    return f"#!{path} -IS\n" + text.split("\n", 1)[1]


def find_ghostty():
    return find("ghostty", "/Applications/Ghostty.app/Contents/MacOS", str(HOME / "Applications/Ghostty.app/Contents/MacOS"))


# ---- your files

def tmux_conf():
    xdg = config_folder() / "tmux/tmux.conf"
    return xdg if xdg.exists() and not (HOME / ".tmux.conf").exists() else HOME / ".tmux.conf"


def ghostty_conf():
    """The file Ghostty itself would pick. On a Mac the one in Application Support is read last, so it wins."""
    folders = [config_folder() / "ghostty"]
    if MAC:
        folders.insert(0, HOME / "Library/Application Support/com.mitchellh.ghostty")
    files = [folder / name for folder in folders for name in ("config.ghostty", "config")]
    return next((f for f in files if f.is_file() and f.stat().st_size), folders[-1] / "config.ghostty")


def read(path):
    return path.read_text(encoding="utf-8") if path.exists() else None


def short(path):
    return str(path).replace(str(HOME), "~", 1)


def claude_folders(name, install):
    """The folders with settings of Claude Code in which this improvement changes something. To install, the one that is used now. To uninstall,
    every one that it was installed into, also when CLAUDE_CONFIG_DIR named another then: what stays there would call a program that is gone."""
    if install:
        return [CLAUDE]
    return list(dict.fromkeys([CLAUDE, *(Path(folder) for folder in settings(FOLDERS)[1].get(name, []) if allowed(folder)), HOME / ".claude"]))


def folders_noted(name, install):
    """The change to the notes on which improvement is in which folder, as (path, text after)."""
    now = settings(FOLDERS)
    after = {other: folders for other, folders in now[1].items() if other != name or install}
    if install and CLAUDE != HOME / ".claude" and str(CLAUDE) not in after.get(name, []):
        after[name] = [*after.get(name, []), str(CLAUDE)]
    return FOLDERS, settings_text(now, after)


def claude_notes():
    """What to know when Claude Code may read its settings in another folder than the one that is changed here."""
    named = os.environ.get("CLAUDE_CONFIG_DIR") or ""
    if named and not (os.path.isabs(named) and os.path.realpath(named) == os.path.realpath(CLAUDE)):
        why = "it lies outside this home folder" if os.path.isabs(named) else "it is not a whole path, which starts with /"
        yield f"CLAUDE_CONFIG_DIR names {named}, which is not used here, because {why}. Using {short(CLAUDE)}."
    try:
        named = settings(HOME / ".claude/settings.json")[1]["env"]["CLAUDE_CONFIG_DIR"]
        if named and os.path.realpath(named) != os.path.realpath(CLAUDE):
            yield (f"~/.claude/settings.json names another folder for Claude Code, {named}, in CLAUDE_CONFIG_DIR. This follows only the variable of your shell. "
                   "If Claude Code uses that folder, set the variable in your shell too and run this again.")
    except (Problem, KeyError, TypeError):          # there is none, or the file is damaged, which is said where it matters
        pass


def settings(path=SETTINGS):
    """Claude Code's settings, as (text, contents)."""
    try:
        found = json.loads(read(path) or "{}")
        found.items()
    except (ValueError, AttributeError) as error:
        raise Problem(f"{path} could not be understood ({error}). Repair it first.")
    return read(path), found


def noted_as(folder):
    """The name for notes about the settings in this folder, or None for those in ~/.claude. It is the file itself, wherever a link leads to it:
    the folder can have two names, and two folders can share their settings."""
    file, usual = (os.path.realpath(place / "settings.json") for place in (folder, HOME / ".claude"))
    return file if file != usual else None


def remembered(file, folder):
    """What an improvement noted in this file of its own when it replaced settings of yours in this folder of Claude Code. The notes about
    other settings than those in ~/.claude are apart."""
    found, name = settings(file)[1], noted_as(folder)
    return found.get("elsewhere", {}).get(name, {}) if name else {key: value for key, value in found.items() if key != "elsewhere"}


def remember(file, folder, notes):
    """The text of that file with these notes about this folder, and those about any other as they are."""
    found, name = settings(file)[1], noted_as(folder)
    elsewhere = found.get("elsewhere", {})
    if name:
        found["elsewhere"] = {**elsewhere, name: notes}
    else:
        found = {**notes, **({"elsewhere": elsewhere} if elsewhere else {})}
    return json.dumps(found, indent=2, ensure_ascii=False) + "\n"


def settings_text(before, after):
    """The new text of the settings, and the old text itself if nothing in it changes."""
    text, found = before
    return text if after == found else json.dumps(after, indent=2, ensure_ascii=False) + "\n" if after else None


class Block:
    """Our lines in a settings file, between two marks."""

    def __init__(self, name, by_hand=None):
        self.start, self.end, self.by_hand = f"# >>> {name} >>>", f"# <<< {name} <<<", by_hand

    def without(self, text, lines, path):
        """Take out our block. With by_hand, also the same lines if they were once added by hand."""
        if text.count(self.start) != text.count(self.end):
            raise Problem(f"{path} has only one end of the block marked '{self.start}'. Repair that by hand first.")
        out, inside, gone = [], False, None         # gone: what was just removed, "block" or "line"
        for line in text.splitlines():
            if inside or line == self.start:
                inside, gone = line != self.end, "block"
            elif self.by_hand and (self.by_hand.search(line) or line.strip() in lines):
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

    def added(self, text, lines, path, before=None):
        """Our block where it already is, or else just before the first line that matches, or at the end.

        It keeps its place, because two improvements that both want to be last would move each other forever.
        """
        out, block = self.without(text, lines, path), [self.start, *lines, self.end]
        old = text.splitlines()
        if self.start in old:
            head, tail = old[:old.index(self.start)], old[old.index(self.end) + 1:]
            return self.without("\n".join(head), lines, path) + [""] * (head[-1:] == [""]) + block + tail
        at = next((i for i, line in enumerate(out) if before and re.search(before, line)), None)
        return out + [""] * bool(out) + block if at is None else out[:at] + block + [""] + out[at:]

    def change(self, path, lines, install, before=None):
        """The change to this file, as (path, text after). None means no file."""
        now = read(path) or ""
        after = self.added(now, lines, path, before) if install else self.without(now, lines, path)
        return path, "\n".join(after) + "\n" if after else None


# ---- doing it

def different(files, programs=()):
    """Every file that has to change, as (path, text now, text after). One that has two names, because two folders of Claude Code share it
    through a link, changes once."""
    once = {}
    for path, after in files:
        once.setdefault(os.path.realpath(path), (path, read(path), after))
    found = list(once.values())
    return [(path, now, after) for path, now, after in found
            if now != after or (path in programs and after and not os.access(path, os.X_OK))]


def apply(changes, programs=()):
    folder = BACKUPS / time.strftime("%Y%m%d-%H%M%S")
    for path, now, after in changes:
        real = Path(os.path.realpath(path))         # keep a link a link
        if now is not None:
            folder.mkdir(parents=True, exist_ok=True)
            copy = folder / str(path.relative_to(HOME) if HOME in path.parents else path.name).replace("/", "__")
            if not copy.exists():                   # another installer may have saved it in this same second
                shutil.copy2(real, copy)
        if after is None:
            real.unlink()
            continue
        real.parent.mkdir(parents=True, exist_ok=True)
        new = real.with_name(real.name + ".new")    # replaced in one step, so a crash cannot leave half a file
        new.write_text(after, encoding="utf-8")
        if now is not None:
            shutil.copymode(real, new)
        if path in programs:
            new.chmod(0o755)
        os.replace(new, real)
    return folder


def show(changes, programs=()):
    for path, now, after in changes:
        print(f"\n{short(path)}: " + ("remove" if after is None else "new file" if now is None else "change"))
        if path not in programs:
            for line in list(difflib.unified_diff((now or "").splitlines(), (after or "").splitlines(), lineterm="", n=1))[2:]:
                print("    " + line)


def run(args, doc, name, plan, needs, warnings, programs, afterwards, removed):
    """The four things every installer can do: install, --dry-run, check and uninstall."""
    if [a for a in args if a not in ("--dry-run", "check", "uninstall")] or len(args) > 1:
        sys.exit(doc)
    what = args[0] if args else "install"
    missing = [] if what == "uninstall" else list(needs())
    for must, message in missing:
        print(("MISSING  " if must else "note     ") + message)
    files = plan(what != "uninstall")
    changes = different(files, programs)
    for message in [*(claude_notes() if any(path == SETTINGS for path, _ in files) else ()), *(warnings() if what != "uninstall" else ())]:
        print("note     " + message)
    if what == "check":
        for path, now, _ in changes:
            print("MISSING  " + short(path) + (" is not there yet" if now is None else " misses our lines or has an older version"))
        wrong = changes or any(must for must, _ in missing)
        print(f"{name} is not completely installed." if wrong else f"{name} is installed and up to date.")
        return 1 if wrong else 0
    if what == "--dry-run":
        show(changes, programs)
        print("\nNothing was changed." if changes else "Nothing would change.")
        return 0
    if any(must for must, _ in missing):
        raise Problem("Fix what is marked MISSING first.")
    if not changes:
        print("Already up to date." if what == "install" else "There is nothing to remove.")
        return 0
    folder = apply(changes, programs)
    print("Changed: " + ", ".join(short(path) for path, _, _ in changes))
    if folder.exists():
        print("Backups: " + short(folder))
    print("\n" + (afterwards if what == "install" else removed))
    return 0


def start_skill(name, main):
    """The start of an installer for a skill, whose main() takes the arguments and a folder of Claude Code: the one that is used now, and to
    uninstall every one that the skill went into."""
    args = sys.argv[1:]
    try:
        (path, after), now = folders_noted(name, args != ["uninstall"]), read(FOLDERS)
        for message in claude_notes():
            print("note     " + message)
        ended = [main(args, folder) for folder in claude_folders(name, args != ["uninstall"])]
        if args in ([], ["uninstall"]) and after != now:
            apply([(path, now, after)])
        sys.exit(max(ended))
    except Problem as problem:
        sys.exit(f"{problem}\nNothing was changed.")


def start(*args, **more):
    try:
        sys.exit(run(sys.argv[1:], *args, **more))
    except Problem as problem:
        sys.exit(f"{problem}\nNothing was changed.")
