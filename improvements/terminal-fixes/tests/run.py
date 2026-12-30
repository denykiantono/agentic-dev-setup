#!/usr/bin/env python3
"""Checks for the small terminal fixes: the tmux lines and the installer. They need Python 3.9 and tmux.

Nothing of yours is touched: everything happens in temporary home folders and on a tmux server of its own.
"""
import json, os, shlex, shutil, subprocess, sys, tempfile, time
from pathlib import Path

FIXES = Path(__file__).resolve().parent.parent
ALL = FIXES.parent
TMUX = shutil.which("tmux") or shutil.which("tmux", path="/opt/homebrew/bin:/usr/local/bin:/opt/local/bin")
RESULTS = []
os.environ.pop("CLAUDE_CONFIG_DIR", None)        # the folder of your own Claude Code: nothing here is about that one


def record(good, label, detail=""):
    RESULTS.append(bool(good))
    print(("ok    " if good else "FAIL  ") + label + ("" if good else "\n      " + str(detail)), flush=True)


def same(label, got, want):
    record(got == want, label, f"got  {got!r}\n      want {want!r}")


def until(ready, wait=8):
    end = time.time() + wait
    while time.time() < end:
        found = ready()
        if found:
            return found
        time.sleep(0.05)
    return ready()


def new_home(place):
    place.mkdir(parents=True)
    if (Path.home() / ".local/opt").is_dir():               # a tmux unpacked there looks for its files through $HOME
        (place / ".local").mkdir()
        (place / ".local/opt").symlink_to(Path.home() / ".local/opt")
    return place


def tmux_lines(folder):
    """The lines, loaded into a tmux of its own with a plain shell."""
    home, work = new_home(Path(folder, "home")), Path(folder, "webshop")
    (work / "src").mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    env.update(HOME=str(home), TMUX_TMPDIR=folder, SHELL="/bin/sh")

    def tmux(*args):
        return subprocess.run([TMUX, "-L", "fixes", *args], env=env, capture_output=True, text=True)

    def path(pane):
        return tmux("display", "-p", "-t", pane, "#{pane_current_path}").stdout.strip()

    tmux("-f", "/dev/null", "new-session", "-d", "-s", "main", "-c", str(work), "-x", "120", "-y", "30")
    try:
        before = tmux("show", "-sv", "escape-time").stdout.strip()
        loaded = tmux("source-file", str(FIXES / "tmux.conf"))
        record(loaded.returncode == 0 and not loaded.stderr.strip(), "tmux accepts every line", loaded.stderr)
        same(f"Esc waits 10 thousandths of a second (a bare tmux waits {before})", tmux("show", "-sv", "escape-time").stdout.strip(), "10")
        same("programs are told when you look away", tmux("show", "-sv", "focus-events").stdout.strip(), "on")
        again = tmux("source-file", str(FIXES / "tmux.conf"))
        record(again.returncode == 0 and not again.stderr.strip(), "loading the lines a second time is fine", again.stderr)
        help_text = tmux("list-keys", "-N", "-T", "prefix").stdout
        record(all(words in help_text for words in ("New tab, in this folder", "Split left and right, in this folder", "Split top and bottom, in this folder",
                                                    "Close this split (it asks first)", "Close this tab (it asks first)", "Name this tab", "Name this session")),
               "tmux's own help lists the seven keys in plain words", help_text)

        first = tmux("display", "-p", "-t", "main:", "#{pane_id}").stdout.strip()
        tmux("send-keys", "-t", first, "cd src", "Enter")
        record(until(lambda: path(first).endswith("/webshop/src")), "(the test shell moved into a folder)", path(first))
        for key, what in (("c", "a new tab"), ("%", "a split left and right"), ('"', "a split top and bottom")):
            bound = shlex.split(tmux("list-keys", "-T", "prefix", key).stdout.strip())[4:]      # what the key runs, without "bind-key -T prefix c"
            tmux("select-pane", "-t", first)
            tmux("select-window", "-t", first)
            made = tmux(*bound, "-P", "-F", "#{pane_id}").stdout.strip()
            record(made and until(lambda: path(made).endswith("/webshop/src")), f"{what} opens in the folder you are in", (bound, made, path(made) if made else ""))
        for table in ("copy-mode", "copy-mode-vi"):
            drag = tmux("list-keys", "-T", table, "MouseDragEnd1Pane").stdout
            record("copy-pipe-and-cancel" in drag and "Copied" in drag, f"selecting with the mouse still copies, and says so ({table})", drag)

        # The optional terminal-tools has lines for Shift+Enter. Only those are loaded, because the file also starts plugins.
        lines = [line for line in (ALL / "terminal-tools/tmux.conf").read_text().splitlines() if "extended-keys" in line and not line.startswith("#")]
        Path(folder, "keys.conf").write_text("\n".join(lines) + "\n")
        loaded = tmux("source-file", str(Path(folder, "keys.conf")))
        keys = tmux("show", "-sv", "extended-keys").stdout.strip()
        form = tmux("show", "-sv", "extended-keys-format")          # tmux 3.4 does not know this setting, and fails here
        record(lines and loaded.returncode == 0 and not loaded.stderr.strip() and keys == "always" and (form.returncode or form.stdout.strip() == "csi-u"),
               "the lines of terminal-tools for Shift+Enter load without a complaint and turn the long form of keys on" + ("" if form.returncode else ", in the form that tmux 3.4 uses"), (lines, loaded.stderr, keys, form.stdout))
    finally:
        tmux("kill-server")


def questions(folder):
    """The keys that close and name, pressed in a terminal that a second tmux plays, so that the questions can be read."""
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    env.update(HOME=str(new_home(Path(folder, "home"))), TMUX_TMPDIR=folder, SHELL="/bin/sh")

    def run(server, *args):
        return subprocess.run([TMUX, "-L", server, *args], env=env, capture_output=True, text=True).stdout.rstrip("\n")

    tmux, terminal = (lambda *args: run("fixes", *args)), (lambda *args: run("fixes-out", *args))
    screen = lambda: terminal("capture-pane", "-p")
    sees = lambda words: until(lambda: words in screen())
    tabs = lambda: tmux("list-windows", "-t", "main", "-F", "#{window_name}").splitlines()
    panes = lambda: tmux("list-panes", "-a", "-F", "#{pane_id}").split()

    def press(*keys):
        for key in keys:
            terminal("send-keys", key)
            time.sleep(0.15)

    def asks(key, words, label, warns=False):
        press("C-b", key)
        record(sees(words) and ("still busy" in screen()) == warns, label, screen())

    def leave(words):
        press("n")
        until(lambda: words not in screen())

    try:
        tmux("-f", "/dev/null", "new-session", "-d", "-s", "main", "-n", "first", "-x", "100", "-y", "20", ";", "set", "-g", "status-keys", "emacs")
        tmux("source-file", str(FIXES / "tmux.conf"))
        terminal("-f", "/dev/null", "new-session", "-d", "-x", "100", "-y", "20", f"env -u TMUX {TMUX} -L fixes attach", ";", "set", "-g", "status", "off")
        until(lambda: tmux("list-clients"))
        claude = tmux("new-window", "-P", "-F", "#{pane_id}", "-n", "login")
        shell = tmux("split-window", "-P", "-F", "#{pane_id}")
        asks("x", "Close this split? (y/n)", "the key that closes a split asks in plain words")
        leave("Close this split?")
        asks("&", "Close this tab? (y/n)", "so does the key that closes a tab")
        leave("Close this tab?")
        for state in ("work", "needs"):
            tmux("set", "-p", "-t", claude, "@claude_state", state)
            tmux("select-pane", "-t", shell)
            asks("&", "A Claude in it is still busy. Close this tab? (y/n)", f"with a busy Claude in one of its splits ({state}), closing the tab warns first", warns=True)
            leave("Close this tab?")
            asks("x", "Close this split? (y/n)", "closing the split next to that Claude does not")
            leave("Close this split?")
            tmux("select-pane", "-t", claude)
            asks("x", "The Claude in it is still busy. Close this split? (y/n)", "closing its own split does", warns=True)
            leave("Close this split?")
        record(claude in panes() and shell in panes(), "n closes nothing", panes())
        for state in ("done", "idle"):
            tmux("set", "-p", "-t", claude, "@claude_state", state)
            asks("&", "Close this tab? (y/n)", f"a Claude that is not busy ({state}) gives no warning")
            leave("Close this tab?")
        asks("x", "Close this split? (y/n)", "(closing the split)")
        press("y")
        record(until(lambda: claude not in panes()) and shell in panes(), "y closes that split and no other", panes())
        asks(",", "Name for this tab: login", "naming a tab asks in plain words, with the name it has")
        press("C-u")
        terminal("send-keys", "-l", "it's \"mine\"; now")
        press("Enter")
        record(until(lambda: tabs() == ["first", "it's \"mine\"; now"]), "and keeps what you type, quotes too", tabs())
        odd = f"C# #S #(touch {folder}/pwned)"
        press("C-b", ",")
        sees("Name for this tab:")
        press("C-u")
        terminal("send-keys", "-l", odd)
        press("Enter")
        until(lambda: tabs() != ["first", "it's \"mine\"; now"])
        time.sleep(0.5)
        record(tabs() == ["first", odd] and not Path(folder, "pwned").exists(), "a name with # is kept as typed: nothing is filled in, and nothing is run", tabs())
        press("C-b", "$")
        record(sees("Name for this session: main"), "naming a session asks in plain words too", screen())
        press("C-u")
        terminal("send-keys", "-l", "it's #S")
        press("Enter")
        record(until(lambda: tmux("list-sessions", "-F", "#{session_name}") == "it's #S"), "and keeps what you type", tmux("list-sessions"))
        tmux("rename-session", "main")
        asks("&", "Close this tab? (y/n)", "(closing the tab)")
        press("y")
        record(until(lambda: tabs() == ["first"]), "y closes the tab", tabs())
    finally:
        terminal("kill-server")
        tmux("kill-server")


def stand_ins(folder):
    """A folder with stand-ins for Claude Code and Ghostty, first on the PATH of the installers: they ask both for their version, and yours are
    not started for a check."""
    place = Path(folder, "stand-ins")
    place.mkdir(exist_ok=True)
    for name in ("claude", "ghostty"):
        (place / name).write_text("#!/bin/sh\necho 9.9.9\n")
        (place / name).chmod(0o755)
    return str(place)


def installer(folder):
    def home(name, files):
        place = new_home(Path(folder, name))
        for path, text in files.items():
            (place / path).parent.mkdir(parents=True, exist_ok=True)
            (place / path).write_text(text)
        env = {**os.environ, "HOME": str(place), "SETUP_SYSTEM": "Linux", "XDG_CONFIG_HOME": "", "PATH": stand_ins(folder) + os.pathsep + os.environ["PATH"]}
        return place, lambda which, *args, **more: subprocess.run([sys.executable, str(ALL / which / "install.py"), *args], env={**env, **more}, capture_output=True, text=True)

    def contents(place):
        return {str(f.relative_to(place)): f.read_text(errors="replace") for f in place.rglob("*") if f.is_file() and "backups" not in f.parts and "Caches" not in f.parts}

    def days(place):
        return json.loads((place / ".claude/settings.json").read_text()).get("cleanupPeriodDays")

    def with_days(value):
        return dict(mine, **{".claude/settings.json": json.dumps({"model": "opus", "cleanupPeriodDays": value}, indent=2) + "\n"})

    mine = {".tmux.conf": "set -g mouse on\n\n# Plugins\nset -g @plugin 'tmux-plugins/tpm'\nrun '~/.tmux/plugins/tpm/tpm'\n",
            ".claude/settings.json": json.dumps({"model": "opus", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "say done"}]}]}, "voiceEnabled": True}, indent=2) + "\n"}
    place, run = home("usual", mine)
    said = run("terminal-fixes", "--dry-run").stdout
    record(contents(place) == mine and "escape-time 10" in said and "cleanupPeriodDays" in said, "--dry-run changes nothing, and shows what would change", said)
    done = run("terminal-fixes")
    record(done.returncode == 0 and "tmux source-file" in done.stdout, "it installs, and says what to do next", done.stdout + done.stderr)
    first = contents(place)
    same("then it says it is up to date", run("terminal-fixes", "check").returncode, 0)
    run("terminal-fixes")
    same("installing again moves nothing around", contents(place), first)
    kept = {f.read_text() for f in place.glob(".local/share/agentic-dev-setup/backups/*/*")}
    record(set(mine.values()) <= kept, "your files are backed up first", kept)
    record(first[".tmux.conf"].index("<<< terminal-fixes") < first[".tmux.conf"].index("run '~/.tmux"), "the tmux plugin line stays last")
    now = json.loads(first[".claude/settings.json"])
    record(now["cleanupPeriodDays"] == 365 and now["model"] == "opus" and now["voiceEnabled"] is True
           and now["hooks"]["Stop"][0] == {"hooks": [{"type": "command", "command": "say done"}]}, "conversations are kept for 365 days, and your other settings and hooks stay", now)
    for which in ("claude-sidebar", "look"):
        run(which)
    both = contents(place)[".tmux.conf"]
    record([run(which, "check").returncode for which in ("claude-sidebar", "look", "terminal-fixes")] == [0, 0, 0] and both.rstrip().endswith("run '~/.tmux/plugins/tpm/tpm'"),
           "next to the sidebar and the look, all three say they are up to date", both)
    for which in ("look", "claude-sidebar", "terminal-fixes"):
        run(which, "uninstall")
    same("after uninstalling, your files are exactly as before", contents(place), mine)

    place, run = home("longer", with_days(3650))
    run("terminal-fixes")
    record(days(place) == 3650 and run("terminal-fixes", "check").returncode == 0, "a longer time of your own stays as it is", days(place))
    run("terminal-fixes", "uninstall")
    same("and is still there after uninstalling", contents(place), with_days(3650))

    place, run = home("shorter", with_days(20))
    said = run("terminal-fixes", "--dry-run").stdout
    record("Your own cleanupPeriodDays of 20" in said, "a shorter time of your own is replaced, and you are told", said)
    run("terminal-fixes")
    run("terminal-fixes")
    same("it becomes 365", days(place), 365)
    run("terminal-fixes", "uninstall")
    same("and uninstalling puts your 20 back", contents(place), with_days(20))

    two = {**with_days(20), "claude work/settings.json": '{\n  "cleanupPeriodDays": 25\n}\n'}
    place, run = home("elsewhere", two)
    there_in = lambda place: {"CLAUDE_CONFIG_DIR": str(place / "claude work")}
    there = there_in(place)
    run("terminal-fixes", **there)
    same("with CLAUDE_CONFIG_DIR the folder that it names is changed, and ~/.claude is not", (json.loads((place / "claude work/settings.json").read_text())["cleanupPeriodDays"], days(place)), (365, 20))
    run("terminal-fixes")
    run("terminal-fixes", "uninstall", **there)
    same("and after installing both ways, uninstalling with the variable puts back the time of each", contents(place), two)

    place, run = home("changed", mine)
    run("terminal-fixes")
    path = place / ".claude/settings.json"
    path.write_text(json.dumps(dict(json.loads(path.read_text()), cleanupPeriodDays=100), indent=2) + "\n")
    run("terminal-fixes", "uninstall")
    same("a time you chose after installing stays when you uninstall", days(place), 100)

    place, run = home("own-lines", dict(mine, **{".tmux.conf": "set -s escape-time 0\nbind c new-window\nbind-key & kill-window\nbind x kill-pane\nbind '$' choose-tree\n" + mine[".tmux.conf"]}))
    said = run("terminal-fixes", "--dry-run").stdout
    record("already has 'set -s escape-time 0'" in said and "already has 'bind c new-window'" in said
           and "already has 'bind-key & kill-window' for the key that closes" in said and "already has 'bind x kill-pane'" in said
           and "already has 'bind '$' choose-tree'" in said, "your own lines for the same things are pointed out", said)

    place, run = home("elsewhere-first", two)
    for name in ("claude work", "claude other"):
        run("terminal-fixes", CLAUDE_CONFIG_DIR=str(place / name))
    run("terminal-fixes", "uninstall")
    same("installed with the variable and uninstalled without it, every folder that it named gets its own time back", contents(place), two)
    place, run = home("shared", with_days(20))
    (place / "claude work").mkdir()
    (place / "claude work/settings.json").symlink_to(place / ".claude/settings.json")
    for order in (({}, there_in(place)), (there_in(place), {}), (there_in(place), there_in(place))):
        run("terminal-fixes", **order[0])
        during = days(place)
        done = run("terminal-fixes", "uninstall", **order[1])
        same("where two folders share their settings through a link, uninstalling puts your 20 back" + (" without the variable" if not order[1] else ", installed without it" if not order[0] else ""),
             (during, done.returncode, days(place), (place / "claude work/settings.json").is_symlink()), (365, 0, 20, True))
    place, run = home("config-outside", {})
    real = {"tmux/tmux.conf": "set -g mouse on\n", "ghostty/config.ghostty": "font-size = 14\n"}
    for name, text in real.items():
        Path(folder, "real-config", name).parent.mkdir(parents=True)
        Path(folder, "real-config", name).write_text(text)
    run("terminal-fixes", XDG_CONFIG_HOME=folder + "/real-config")
    now = contents(place)
    run("terminal-fixes", "uninstall", XDG_CONFIG_HOME=folder + "/real-config")
    same("in a trial with another home folder, the settings outside it that an inherited variable names stay as they are", (contents(Path(folder, "real-config")), ".tmux.conf" in now, contents(place)), (real, True, {}))
    place, run = home("empty", {})
    run("terminal-fixes")
    run("terminal-fixes", "uninstall")
    same("in an empty home it leaves nothing behind", contents(place), {})

    place, run = home("broken", dict(mine, **{".claude/settings.json": "{ not json"}))
    done = run("terminal-fixes")
    record(done.returncode and "Nothing was changed" in done.stderr and contents(place)[".tmux.conf"] == mine[".tmux.conf"], "with damaged settings it stops before changing anything", done.stderr)


if __name__ == "__main__":
    for test in (tmux_lines, questions, installer):
        with tempfile.TemporaryDirectory(prefix="fixes-", dir="/tmp") as folder:
            try:
                test(os.path.realpath(folder))
            except Exception as error:          # one group that breaks must not hide the others; each group ends its own tmux
                record(False, f"{test.__name__} ran to its end", repr(error))
    print(f"\n{sum(RESULTS)} passed, {len(RESULTS) - sum(RESULTS)} failed")
    sys.exit(0 if all(RESULTS) else 1)
