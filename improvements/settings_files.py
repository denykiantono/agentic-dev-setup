"""What the installers in this folder share: finding your settings files, adding or removing
only our own lines, and backing up what changes. Works on Linux and macOS with Python 3.9."""
import contextlib, difflib, glob, io, json, os, platform, pwd, re, shlex, shutil, subprocess, sys, tempfile, time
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


def allowed(path):
    """Whether this may be changed. In a trial, with another home folder than the one of your account, a variable that was inherited still points
    to your real settings, and so does a link in a copy of your home folder. So then only what really lies in that other home counts."""
    return not trial() or Path(os.path.realpath(HOME)) in Path(os.path.realpath(path)).parents


NOTES = []                                      # what a person should know about this run, in the order in which it was found


def note(message):
    if message not in NOTES:
        NOTES.append(message)


def refused(named):
    """Why the folder that a variable names is not used."""
    return "it lies outside this home folder" if os.path.isabs(named) else "it is not a whole path, which starts with /"


def folder_named(variable, usual):
    """The folder that this variable names, or else the usual one."""
    named = os.environ.get(variable) or ""
    if os.path.isabs(named) and allowed(named):
        return Path(os.path.normpath(named))
    if named and variable != "CLAUDE_CONFIG_DIR":           # claude_notes() tells about that one, where it matters
        note(f"{variable} names {named}, which is not used here, because {refused(named)}. Using {short(usual)}.")
    return usual


def config_folder():
    """Where tmux, Ghostty and others have their settings."""
    return folder_named("XDG_CONFIG_HOME", HOME / ".config")


def claude_folder():
    """Where Claude Code has its settings: the folder that CLAUDE_CONFIG_DIR names, or else ~/.claude."""
    named = folder_named("CLAUDE_CONFIG_DIR", HOME / ".claude")
    return HOME / ".claude" if os.path.realpath(named) == os.path.realpath(HOME / ".claude") else named       # also ~/.claude under another name


CLAUDE = claude_folder()
FOLDERS = SHARE / "claude-folders.json"         # which improvement went into which folder of Claude Code other than ~/.claude
CONFIGS = SHARE / "config-folders.json"         # and into the settings of tmux and Ghostty in which folder other than ~/.config
SETTINGS = CLAUDE / "settings.json"


class Problem(Exception):
    """Something a person has to decide or fix. Nothing has been changed, unless a second argument says what was."""

    def __str__(self):
        return self.args[0] + "\n" + (self.args[1] if len(self.args) > 1 else "Nothing was changed.")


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


def ghostty_confs(*configs):
    """The files that Ghostty reads its settings from, the one that counts first. On a Mac the one in Application Support is read last, so it wins."""
    folders = [folder / "ghostty" for folder in configs or [config_folder()]]
    if MAC:
        folders.insert(0, HOME / "Library/Application Support/com.mitchellh.ghostty")
    return [folder / name for folder in folders for name in ("config.ghostty", "config")]


def ghostty_conf():
    """The file Ghostty itself would pick."""
    return next((f for f in ghostty_confs() if f.is_file() and f.stat().st_size), config_folder() / "ghostty/config.ghostty")


def read(path):
    """The text of this file with its line ends as they are, or None when there is none."""
    try:
        if not path.exists():
            return None
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()
    except (OSError, UnicodeError) as error:
        raise Problem(f"{short(path)} could not be read ({getattr(error, 'strerror', None) or 'it is not text in UTF-8'}). Repair it first.")


def lines_of(text):
    """The lines of a text. Python's own way also ends one at rarer signs, which can stand in the middle of a line of yours."""
    return (text[:-1] if text.endswith("\n") else text).split("\n") if text else []


def short(path):
    return str(path).replace(str(HOME), "~", 1)


def noted(file, name):
    """The folders that this improvement went into, as this file of ours has them."""
    return [folder for folder in settings(file)[1].get(name, []) if allowed(folder)]


def noted_after(file, name, folder, install, keep=()):
    """The change to those notes, as (path, text after). folder is the one to add, or None. keep has those that stay noted after uninstalling."""
    now = settings(file)
    after = {other: folders for other, folders in now[1].items() if other != name or install}
    if install and folder and str(folder) not in after.get(name, []):
        after[name] = [*after.get(name, []), str(folder)]
    if keep and not install:
        after[name] = list(keep)
    return file, settings_text(now, after)


def configs_noted(name, install):
    """The change to the notes on which improvement is in the settings below which XDG_CONFIG_HOME."""
    return noted_after(CONFIGS, name, config_folder() if config_folder() != HOME / ".config" else None, install)


def claude_folders(name, install):
    """The folders with settings of Claude Code in which this improvement changes something. To install, the one that is used now. To uninstall,
    every one that it was installed into, also when CLAUDE_CONFIG_DIR named another then: what stays there would call a program that is gone."""
    if install:
        return [CLAUDE]
    return list(dict.fromkeys([CLAUDE, *map(Path, noted(FOLDERS, name)), HOME / ".claude"]))


def lost(name):
    """The folders that this improvement went into and that are gone now, as (all of them, the one that got a new place). A person can give such
    a folder another name. When only one is gone, and the one that is used now was never noted, that is taken for its new place."""
    there = noted(FOLDERS, name)
    gone = [folder for folder in there if not os.path.isdir(folder)]
    return gone, gone[0] if len(gone) == 1 and CLAUDE != HOME / ".claude" and str(CLAUDE) not in there else None


def folders_noted(name, install):
    """The change to the notes on which improvement is in which folder, as (path, text after). A folder that is gone stays noted: what is in it
    was not taken out."""
    gone, moved = lost(name)
    keep = [folder for folder in gone if folder != moved]
    for folder in [] if install else keep:
        note(f"{short(folder)} is gone, a folder of Claude Code that {name} went into. If it has another name now, its settings may still call what is removed here. "
             f"To clean them: CLAUDE_CONFIG_DIR=ITS-NEW-PATH ./install uninstall. If you deleted it, delete {short(FOLDERS)} too, and this note is gone.")
    return noted_after(FOLDERS, name, CLAUDE if CLAUDE != HOME / ".claude" else None, install, keep)


def claude_notes():
    """What to know when Claude Code may read its settings in another folder than the one that is changed here."""
    named = os.environ.get("CLAUDE_CONFIG_DIR") or ""
    if named and not (os.path.isabs(named) and os.path.realpath(named) == os.path.realpath(CLAUDE)):
        yield f"CLAUDE_CONFIG_DIR names {named}, which is not used here, because {refused(named)}. Using {short(CLAUDE)}."
    try:
        named = settings(HOME / ".claude/settings.json")[1]["env"]["CLAUDE_CONFIG_DIR"]
        if named and os.path.realpath(named) != os.path.realpath(CLAUDE):
            yield (f"~/.claude/settings.json names another folder for Claude Code, {named}, in CLAUDE_CONFIG_DIR. This follows only the variable of your shell. "
                   "If Claude Code uses that folder, set the variable in your shell too and run this again.")
    except (Problem, KeyError, TypeError):          # there is none, or the file is damaged, which is said where it matters
        pass


def settings(path=SETTINGS):
    """Claude Code's settings, as (text, contents)."""
    text = read(path)
    try:
        found = json.loads(text or "{}")
        found.items()
    except (ValueError, AttributeError) as error:
        raise Problem(f"{path} could not be understood ({error}). Repair it first.")
    return text, found


def noted_as(folder):
    """The name for notes about the settings in this folder, or None for those in ~/.claude. It is the file itself, wherever a link leads to it:
    the folder can have two names, and two folders can share their settings."""
    file, usual = (os.path.realpath(place / "settings.json") for place in (folder, HOME / ".claude"))
    return file if file != usual else None


def place_of(entry, file):
    """The folder that a note about settings elsewhere belongs to, by the name that it had then."""
    return entry.get("folder") or str(Path(file).parent)


def remembered(file, folder):
    """What an improvement noted in this file of its own when it replaced settings of yours in this folder of Claude Code. The notes about
    other settings than those in ~/.claude are apart. They are found by the file itself, by the name of its folder when the file was moved, and
    by the place that the folder had when that was moved."""
    found, name = settings(file)[1], noted_as(folder)
    if not name:
        return {key: value for key, value in found.items() if key != "elsewhere"}
    elsewhere = found.get("elsewhere", {})
    moved = lost(improvement(file))[1] if folder == CLAUDE else None
    entry = elsewhere.get(name) or next((entry for wanted in (str(folder), moved) for path, entry in elsewhere.items() if place_of(entry, path) == wanted), {})
    return {key: value for key, value in entry.items() if key != "folder"}


def improvement(file):
    """Whose notes these are: look-replaced.json is of look."""
    return file.name[:-len("-replaced.json")]


def remember(file, folder, notes):
    """The text of that file with these notes about this folder, and those about any other as they are."""
    found, name = settings(file)[1], noted_as(folder)
    elsewhere = found.get("elsewhere", {})
    if name:
        others = {path: entry for path, entry in elsewhere.items() if place_of(entry, path) != str(folder)}
        found["elsewhere"] = {**others, name: {**notes, "folder": str(folder)}}
    else:
        found = {**notes, **({"elsewhere": elsewhere} if elsewhere else {})}
    return dumped(found)


def still_remembered(file):
    """The text of that file after uninstalling: only the notes about folders that are gone, because nothing was put back there."""
    gone, moved = lost(improvement(file))
    left = {path: entry for path, entry in settings(file)[1].get("elsewhere", {}).items() if place_of(entry, path) in gone and place_of(entry, path) != moved}
    return dumped({"elsewhere": left}) if left else None


def dumped(found):
    """Settings as text. Half of a sign that needs two, which JSON can hold and a file cannot, is written the way JSON writes it."""
    return re.sub("[\ud800-\udfff]", lambda half: "\\u%04x" % ord(half[0]), json.dumps(found, indent=2, ensure_ascii=False)) + "\n"


def settings_text(before, after):
    """The new text of the settings, and the old text itself if nothing in it changes."""
    text, found = before
    return text if after == found else dumped(after) if after else None


def nothing_left(path, empty):
    """What a settings file of yours becomes when only our lines were in it: None, so that it is removed, unless it was there before us without
    any settings, which the copies tell. Where it is a link, the file that it leads to stays."""
    if not path.exists():
        return None
    for copy in sorted(BACKUPS.glob("*/" + glob.escape(backup_name(path)))):
        try:
            text = read(copy)
        except Problem:
            continue
        if text.strip() in ("", "{}"):
            return text
    return empty if path.is_symlink() else None


def claude_text(path, before, after):
    """The new text of this settings file of Claude Code."""
    text = settings_text(before, after)
    return nothing_left(path, "{}\n") if text is None else text


def calls(hook, program):
    """Whether this hook of Claude Code is ours: it runs the program with this name and says "hook" to it, and nothing else. One of your own can
    name the program too, and does something else with it."""
    command, more = hook.get("command") or "", hook.get("args")
    try:
        words = [command, *more] if more else shlex.split(command)
        return len(words) == 2 and os.path.basename(words[0]) == program and words[1] == "hook"
    except (TypeError, ValueError):
        return False


def with_hooks(path, found, program, wanted):
    """The settings with the hooks that this program needs, as {event: group}, or without any of ours when wanted is empty. Other hooks keep
    their place."""
    kept, there = {}, found.get("hooks") or {}
    for event, groups in there.items():
        left = []
        for group in groups:
            others = [hook for hook in group.get("hooks", []) if not calls(hook, program)]
            if others or not group.get("hooks"):
                left.append(group if others == group.get("hooks", []) else dict(group, hooks=others))
            for hook in others if not wanted else ():
                if program in str(hook.get("command")):
                    note(f"{short(path)} keeps your own hook for {event} that names {program}: {hook['command']}")
        if left:
            kept[event] = left
    ours = [group for groups in there.values() for group in groups if any(calls(hook, program) for hook in group.get("hooks", []))]
    if wanted and len(ours) == len(wanted) and all(group in there.get(event, []) for event, group in wanted.items()):
        return found                    # already there: keep its place, or two improvements would move each other's hooks forever
    for event, group in wanted.items():
        kept.setdefault(event, []).append(group)
    result = {k: v for k, v in found.items() if k != "hooks" or kept}
    if kept:
        result["hooks"] = kept
    return result


class Block:
    """Our lines in a settings file, between two marks. by_hand matches a whole line that older notes let you add yourself, before there was
    a block: ours replaces it."""

    def __init__(self, name, by_hand=None):
        self.name, self.start, self.end, self.by_hand = name, f"# >>> {name} >>>", f"# <<< {name} <<<", by_hand

    def without(self, text, lines, path):
        """The lines of the text without our block. With by_hand, also without the same lines if they were once added by hand, and without the
        comment right above such a line that those notes gave with it."""
        if text.count(self.start) != text.count(self.end):
            raise Problem(f"{path} has only one end of the block marked '{self.start}'. Repair that by hand first.")
        out, inside, gone = [], False, None         # gone: what was just removed, "block" or "line"
        for line in lines_of(text):
            bare = line.rstrip("\r")                # a file from Windows ends its lines with this sign, and keeps them so
            if inside or bare == self.start:
                inside, gone = bare != self.end, "block"
            elif self.by_hand and (self.by_hand.fullmatch(bare.strip()) or bare.strip() in lines):
                note(f"{short(path)}: this line of older notes goes, because it is ours: {bare.strip()}")
                if out and out[-1].startswith(f"# {self.name.replace('-', ' ').capitalize()}: "):
                    note(f"{short(path)}: so does the comment above it: {out.pop()}")
                gone = gone or "line"
            else:
                if gone and not bare and (gone == "block" or not out or not out[-1].rstrip("\r")):
                    gone = None                     # this empty line came with what was removed
                    continue
                gone = None
                out.append(line)
        if gone and out and not out[-1].rstrip("\r"):
            out.pop()
        return out

    def added(self, text, lines, path, before=None):
        """Our block where it already is, or else just before the first line that matches, or at the end.

        It keeps its place, because two improvements that both want to be last would move each other forever.
        """
        out, block = self.without(text, lines, path), [self.start, *lines, self.end]
        old = [line.rstrip("\r") for line in lines_of(text)]
        if self.start in old:
            head, tail = ("".join(line + "\n" for line in part) for part in (lines_of(text)[:old.index(self.start)], lines_of(text)[old.index(self.end) + 1:]))
            return self.without(head, lines, path) + block + self.without(tail, lines, path)
        at = next((i for i, line in enumerate(out) if before and re.search(before, line)), None)
        return out + [""] * bool(out) + block if at is None else out[:at] + block + [""] + out[at:]

    def change(self, path, lines, install, before=None):
        """The change to this file, as (path, text after). None means no file."""
        now = read(path)
        after = self.added(now or "", lines, path, before) if install else self.without(now or "", lines, path)
        if after == lines_of(now or ""):
            return path, now
        return path, "\n".join(after) + "\n" if after else nothing_left(path, "")

    def mention(self, path, text):
        """Name the lines of your own that call the program that is taken out. They stay. Those in the block of another improvement are not yours."""
        inside = False
        for line in lines_of(text or "") if self.name.startswith("claude-") else ():
            inside = line.startswith("# >>> ") or (inside and not line.startswith("# <<< "))
            if not inside and self.name in line and not line.lstrip().startswith("#"):
                note(f"{short(path)} keeps your own line that names {self.name}: {line.strip()}")

    def there(self, path):
        """Whether our block is in this file. One that cannot be read and that does not count is no reason to stop."""
        try:
            return self.start in (read(path) or "")
        except Problem:
            return False

    def everywhere(self, used, others, lines, install, before=None):
        """The changes to the file that counts, and to every other one where our block still is, because that one counted before."""
        found = [self.change(used, lines, install, before),
                 *(self.change(path, lines, False) for path in dict.fromkeys(others) if path != used and allowed(path) and self.there(path))]
        for path, after in () if install else found:
            self.mention(path, after)
        return found

    def configs(self):
        return [config_folder(), *map(Path, noted(CONFIGS, self.name)), HOME / ".config"]

    def in_tmux(self, lines, install):
        """The changes to your settings of tmux."""
        return self.everywhere(tmux_conf(), [HOME / ".tmux.conf", *(folder / "tmux/tmux.conf" for folder in self.configs())], lines, install, PLUGINS)

    def in_ghostty(self, lines, install):
        """The changes to your settings of Ghostty."""
        return self.everywhere(ghostty_conf(), ghostty_confs(*self.configs()), lines, install)


# ---- doing it

def different(files, programs=()):
    """Every file that has to change, as (path, text now, text after). One that has two names, because two folders of Claude Code share it
    through a link, changes once. Where it is removed, the link and the file itself both go."""
    once = {}
    for path, after in files:
        once.setdefault(real_place(path, after is None), (path, read(path), after))
    found = list(once.values())
    return [(path, now, after) for path, now, after in found
            if now != after or (path in programs and after and not os.access(path, os.X_OK))]


def backup_name(path):
    """The name of its copy in the backups. For a file outside your home folder it is the whole path, because two of them can have one name."""
    return str(path.relative_to(HOME) if HOME in path.parents else path).strip("/").replace("/", "__")


def real_place(path, removed=False):
    """The file that is written when this one changes: a link stays a link. What is removed is the link itself."""
    return Path(os.path.realpath(path.parent), path.name) if removed else Path(os.path.realpath(path))


def obstacles(changes):
    """Why these changes cannot be made, seen before anything is changed: one sentence for each reason."""
    places = [(path, real_place(path, after is None)) for path, _, after in changes]
    if any(now is not None for _, now, _ in changes):
        places.append((BACKUPS, real_place(BACKUPS / "copy")))
    for path, real in places:
        folder = real.parent
        while not os.path.lexists(folder):
            folder = folder.parent
        if not allowed(real):
            yield f"{short(path)} leads out of this home folder, to {real}. HOME names another home folder than the one of your account, so this is a trial, and a trial changes nothing outside it."
        elif not os.path.isdir(folder):
            yield f"{short(path)} cannot be written, because {folder} is not a folder."
        elif not os.access(folder, os.W_OK | os.X_OK):
            yield f"{short(path)} cannot be written: you may not change what is in {folder}."


def apply(changes, programs=()):
    """Make the changes. First everything that can go wrong, the copies and the new texts beside the old ones, and only then the files themselves,
    each in one step, so that neither an error nor a crash leaves half of anything."""
    found = list(dict.fromkeys(obstacles(changes)))
    if found:
        raise Problem("\n".join(found))
    folder, new, made, done = BACKUPS / time.strftime("%Y%m%d-%H%M%S"), {}, [], []
    umask = os.umask(0)
    os.umask(umask)

    def there(place):
        missing = [one for one in (place, *place.parents) if not one.exists()]
        place.mkdir(parents=True, exist_ok=True)
        made.extend(missing[::-1])

    try:
        for path, now, after in changes:
            real = real_place(path, after is None)
            if now is not None:
                there(folder)
                copy = folder / backup_name(path)
                if not copy.exists():               # another installer may have saved it in this same second
                    shutil.copy2(path, copy)
            if after is not None:
                there(real.parent)
                handle, new[path] = tempfile.mkstemp(dir=real.parent, prefix=f".{real.name}.")
                with open(handle, "w", encoding="utf-8", newline="") as f:
                    f.write(after)
                os.chmod(new[path], 0o755 if path in programs else os.stat(real).st_mode & 0o7777 if now is not None else 0o666 & ~umask)
        for path, _, after in changes:
            real = real_place(path, after is None)
            real.unlink() if after is None else os.replace(new[path], real)
            new.pop(path, None)
            done.append(path)
    except (OSError, UnicodeError) as error:
        why = f"{short(path)} could not be {'removed' if after is None else 'written'} ({getattr(error, 'strerror', None) or error})."
        if done:
            raise Problem(why, "Already changed: " + ", ".join(map(short, done)) + ". The others are as they were." + (" Backups: " + short(folder) if folder.exists() else ""))
        raise Problem(why)
    finally:
        for left in new.values():
            os.unlink(left)
        for place in () if done else made[::-1]:
            if not any(place.iterdir()):
                place.rmdir()
    return folder


def show(changes, programs=()):
    for path, now, after in changes:
        print(f"\n{short(path)}: " + ("remove" if after is None else "new file" if now is None else "change"))
        if path not in programs:
            for line in list(difflib.unified_diff(lines_of(now or ""), lines_of(after or ""), lineterm="", n=1))[2:]:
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
    blocked = list(dict.fromkeys(obstacles(changes)))
    for message in [*NOTES, *(claude_notes() if any(path == SETTINGS for path, _ in files) else ()), *(warnings() if what != "uninstall" else ())]:
        print("note     " + message)
    if what == "check":
        for path, now, _ in changes:
            print("MISSING  " + short(path) + (" is not there yet" if now is None else " misses our lines or has an older version"))
        for message in blocked:
            print("MISSING  " + message)
        wrong = changes or any(must for must, _ in missing)
        print(f"{name} is not completely installed." if wrong else f"{name} is installed and up to date.")
        return 1 if wrong else 0
    if what == "--dry-run":
        for message in blocked:
            print("MISSING  " + message)
        show(changes, programs)
        print(("\nInstalling stops at what is marked MISSING above." if blocked else "") + "\nNothing was changed." if changes else "Nothing would change.")
        return 1 if blocked else 0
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
    args, ended = sys.argv[1:], []
    remove = args == ["uninstall"]
    try:
        (path, after), now = folders_noted(name, not remove), read(FOLDERS)
        for message in [*NOTES, *claude_notes()]:
            print("note     " + message)
        places = [(folder, folder / "skills" / name) for folder in claude_folders(name, not remove)]

        def in_the_way(folder, skill):
            """What stops this for one folder. A skill that is as it has to be is not written, and is taken out without a copy."""
            found = list(obstacles([(skill if remove else skill / "SKILL.md", "" if os.path.lexists(skill) else None, None if remove else "")]))
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    ready = bool(found) and not main(["check"], folder)
            except (OSError, UnicodeError):         # it cannot be read either
                ready = False
            return found if not ready else list(obstacles([(skill, None, None)])) if remove else []
        blocked = [message for folder, skill in places if not remove or os.path.lexists(skill) for message in in_the_way(folder, skill)]
        if args in ([], ["uninstall"]) and after != now:
            blocked += obstacles([(path, now, after)])
        blocked = list(dict.fromkeys(blocked))
        if blocked and args == ["check"]:
            print("\n".join("MISSING  " + message for message in blocked))
            sys.exit(1)
        if blocked:
            raise Problem("\n".join(blocked))
        for folder, skill in places:
            if remove and skill.is_symlink():       # a link that you made, such as to a checkout: what is there is yours
                target = os.path.realpath(skill)
                skill.unlink()
                print(f"Removed: {short(skill)}, which was a link. What it led to stays: {short(target)}")
                ended.append(0)
            else:
                ended.append(main(args, folder))
        if args in ([], ["uninstall"]) and after != now:
            try:
                apply([(path, now, after)])
            except Problem as problem:
                raise Problem(problem.args[0], "The skill itself is done, as it says above. Run this again when that is solved.")
        sys.exit(max(ended))
    except Problem as problem:
        sys.exit(str(problem))
    except (OSError, UnicodeError) as error:
        sys.exit(f"It stopped halfway: {error}. Solve that and run this again.")


def start(*args, **more):
    try:
        sys.exit(run(sys.argv[1:], *args, **more))
    except Problem as problem:
        sys.exit(str(problem))
