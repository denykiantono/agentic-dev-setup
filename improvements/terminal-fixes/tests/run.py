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


def your_files(folder):
    """What the installers in this repo share: where they write, what they leave alone, and what they say when they cannot."""
    account = "import pwd, runpy, sys, types\naccount = types.SimpleNamespace(pw_dir=sys.argv[1])\npwd.getpwuid = lambda _: account\ndel sys.argv[:2]\nrunpy.run_path(sys.argv[0], run_name='__main__')"

    def home(name, files=(), linked=()):
        place = new_home(Path(folder, name, "home"))
        for path, text in {**dict(files), **{path: None for path in linked}}.items():
            (place / path).parent.mkdir(parents=True, exist_ok=True)
            if text is not None:
                (place / path).write_bytes(text.encode("utf-8", "surrogatepass"))
        for path, target in dict(linked).items():
            (place / path).symlink_to(target)
        env = {**{k: v for k, v in os.environ.items() if not k.startswith(("XDG_", "GH_"))}, "HOME": str(place), "SETUP_SYSTEM": "Linux", "PATH": stand_ins(folder) + os.pathsep + os.environ["PATH"]}

        def run(which, *args, real=False, **more):
            """real: as if this home folder were the one of the account, so that it is no trial."""
            done = subprocess.run([sys.executable, *(["-c", account, str(place)] if real else []), str(ALL / which / "install.py"), *args], env={**env, **more}, capture_output=True, text=True)
            return done.returncode, done.stdout + done.stderr
        return place, run

    def files(place):
        """What is there, byte for byte, without the backups. A link is named with what it leads to."""
        return {str(f.relative_to(place)): "-> " + os.readlink(f) if f.is_symlink() else f.read_bytes().decode("utf-8", "surrogateescape") for f in sorted(place.rglob("*"))
                if (f.is_symlink() or f.is_file()) and not {"backups", "Caches", "opt"} & set(f.parts)}

    copies = lambda place: {f.name: f.read_text() for f in place.glob(".local/share/agentic-dev-setup/backups/*/*")}
    keep = lambda days: json.dumps({"cleanupPeriodDays": days}, indent=2) + "\n"
    twice = lambda run, which="terminal-fixes", **more: (run(which, **more)[0], run(which, "uninstall", **more)[0])

    # where a trial may write
    real = {"tmux.conf": "set -g mouse on\n", "claude/settings.json": keep(20), "config/ghostty/config": "font-size = 14\n"}
    there = Path(folder, "real")
    for name, text in real.items():
        (there / name).parent.mkdir(parents=True, exist_ok=True)
        (there / name).write_text(text)
    place, run = home("links-out", linked={".tmux.conf": there / "tmux.conf", ".claude": there / "claude", ".config": there / "config"})
    before = files(place)
    said = {(which, *what): run(which, *what) for which in ("terminal-fixes", "look", "claude-sidebar", "brief", "understand-code") for what in ((), ("--dry-run",), ("check",))}
    record(files(there) == real and files(place) == before and all(code and "leads out of this home folder" in text and "Traceback" not in text for code, text in said.values()),
           "in a trial, a link that leads out of the home folder is not followed: nothing is changed, and it says so", (files(there), said))
    same("nor when it uninstalls, where nothing of ours is there", ([run(which, "uninstall")[0] for which in ("claude-sidebar", "brief")], files(there)), ([0, 0], real))
    three = "claude-sidebar", "look", "terminal-fixes"
    account_home, installed = home("of-the-account", {".tmux.conf": real["tmux.conf"], ".claude/settings.json": real["claude/settings.json"], ".config/ghostty/config": real["config/ghostty/config"]})
    codes = [installed(which, real=True)[0] for which in three]
    place, run = home("links-out-installed", linked={path: account_home / path for path in (".tmux.conf", ".claude", ".config")})
    before = files(account_home)
    said = [run(which, "uninstall") for which in three]
    record(codes == [0, 0, 0] and all(f"# >>> {which}" in before[".tmux.conf"] for which in three) and all(code == 1 and "leads out of this home folder" in text for code, text in said) and files(account_home) == before,
           "nor when it uninstalls there and our lines are in the files outside it: it refuses, and they stay", (codes, said, files(account_home) == before))
    kept = Path(folder, "real-state")
    (kept / "default-0123abcd").mkdir(parents=True)
    (kept / "default-0123abcd/for-you.json").write_text("mine")
    place, run = home("state-out", linked={".local/state/claude-sidebar": kept})
    run("claude-sidebar")
    code, said = run("claude-sidebar", "uninstall")
    same("and what the sidebar kept outside that home folder stays", (code, "so it stays" in said, files(kept)), (0, True, {"default-0123abcd/for-you.json": "mine"}))
    place, run = home("variables-out")
    said = run("claude-sidebar", "--dry-run", XDG_CONFIG_HOME=str(there / "config"), XDG_DATA_HOME="data")[1]
    record(f"XDG_CONFIG_HOME names {there}/config, which is not used here, because it lies outside this home folder. Using ~/.config." in said
           and "XDG_DATA_HOME names data, which is not used here, because it is not a whole path" in said, "a folder that XDG_CONFIG_HOME or XDG_DATA_HOME names and that is not used is named, with the reason", said)
    asked = Path(folder, "gh-asked")
    (Path(stand_ins(folder)) / "gh").write_text(f"#!/bin/sh\necho \"$*\" >> '{asked}'\nexit 1\n")
    (Path(stand_ins(folder)) / "gh").chmod(0o755)
    for which in ("understand-code", "metrics-review"):
        run(which, GH_TOKEN="made-up")
        run(which, "check", GH_TOKEN="made-up")
    first = asked.exists()
    said = run("understand-code", "check", real=True)[1]
    record(not first and asked.read_text() == "auth status\n" and "gh is not logged in" in said, "in a trial, gh is not asked for your login; else it is", (first, said))

    # copies
    place, run = home("two-outside")
    for name in ("one", "two"):
        Path(folder, name).mkdir()
        Path(folder, name, "settings.json").write_text(keep(20 if name == "one" else 25))
    for name in ("one", "two"):
        run("terminal-fixes", real=True, CLAUDE_CONFIG_DIR=str(Path(folder, name)))
    shutil.rmtree(place / ".local/share/agentic-dev-setup/backups")
    run("terminal-fixes", "uninstall", real=True)
    same("two files with one name outside the home folder both have their copy", ([Path(folder, name, "settings.json").read_text() for name in ("one", "two")], sorted(name for name in copies(place) if name.endswith("settings.json"))),
         ([keep(20), keep(25)], sorted(f"{folder}/{name}/settings.json".strip("/").replace("/", "__") for name in ("one", "two"))))
    place, run = home("draft", {".tmux.conf": "set -g mouse on\n", ".tmux.conf.new": "my draft\n"})
    run("terminal-fixes")
    same("a file of yours beside it with .new after the name stays", files(place).get(".tmux.conf.new"), "my draft\n")

    # what cannot be written or read
    if os.geteuid():                        # nothing is forbidden to root
        for name, path in (("settings-locked", ".claude/settings.json"), ("tmux-locked", ".tmux.conf")):
            locked = Path(folder, name, "home/store")
            place, run = home(name, {"store/file": keep(20) if "claude" in path else "set -g mouse on\n"}, linked={path: "../store/file" if "/" in path else "store/file"})
            before = files(place)
            locked.chmod(0o500)
            said = [run(which, *what) for which in ("claude-sidebar", "terminal-fixes") for what in ((), ("--dry-run",), ("check",))]
            locked.chmod(0o700)
            record(files(place) == before and all(code == 1 and f"~/{path} cannot be written: you may not change what is in {locked}" in text and "Traceback" not in text for code, text in said),
                   f"where a file cannot be written, nothing is changed and it names the file, --dry-run and check too ({path})", (files(place), said))
        for which in ("brief", "understand-code"):
            place, run = home("up-to-date-" + which)
            run(which)
            before, said = files(place), {}
            for name in (".claude/skills", f".claude/skills/{which}", ".local/share/agentic-dev-setup"):
                (place / name).mkdir(parents=True, exist_ok=True)
                (place / name).chmod(0o500)
                said.update({(name, *what): run(which, *what) for what in (("check",), ("--dry-run",), ())})
                (place / name).chmod(0o700)
            record(files(place) == before and all(not code and "is installed and up to date" in text and "cannot be written" not in text for code, text in said.values()),
                   f"a skill that is up to date needs no folder that it may write ({which})", said)
        place, run = home("no-place-for-copies")
        (place / ".local/share/agentic-dev-setup").mkdir(parents=True)
        (place / ".local/share/agentic-dev-setup").chmod(0o500)
        said = run("brief"), run("brief", "uninstall")
        same("nor does one that replaces nothing need the folder for copies", ([code for code, _ in said], files(place)), ([0, 0], {}))
        run("brief")
        (place / ".claude/skills/brief/SKILL.md").write_text("mine\n")
        said = run("brief"), run("brief", "uninstall")
        record(all(code == 1 and "/backups cannot be written" in text for code, text in said) and (place / ".claude/skills/brief/SKILL.md").read_text() == "mine\n", "one that you changed is left alone where no copy can be kept", said)
        (place / ".local/share/agentic-dev-setup").chmod(0o700)
        place, run = home("notes-locked")
        share, there = place / ".local/share/agentic-dev-setup", {"CLAUDE_CONFIG_DIR": str(place / "work")}
        (share / "backups").mkdir(parents=True)
        share.chmod(0o500)
        code, said = run("brief", **there)
        share.chmod(0o700)
        record(code == 1 and "claude-folders.json cannot be written" in said and said.rstrip().endswith("Nothing was changed.") and not files(place), "where the note about its folder cannot be written, a skill is not installed at all", (said, files(place)))
    place, run = home("notes-full")
    full = ("import os, runpy, sys\nreplace = os.replace\ndef stop(new, to):\n    if str(to).endswith('claude-folders.json'):\n        raise OSError(28, 'No space left on device')\n    replace(new, to)\n"
            "os.replace = stop\ndel sys.argv[0]\nrunpy.run_path(sys.argv[0], run_name='__main__')")
    done = subprocess.run([sys.executable, "-c", full, str(ALL / "brief/install.py")], env={**os.environ, "HOME": str(place), "CLAUDE_CONFIG_DIR": str(place / "work")}, capture_output=True, text=True)
    record(done.returncode == 1 and "claude-folders.json could not be written" in done.stderr and "Nothing was changed" not in done.stderr and "The skill itself is done" in done.stderr and "work/skills/brief/SKILL.md" in files(place),
           "and when that fails after all, it does not say that nothing was changed", (done.stdout, done.stderr, list(files(place))))
    place, run = home("not-utf-8")
    (place / ".tmux.conf").write_bytes(b"set -g status-left 'caf\xe9'\n")
    code, said = run("terminal-fixes")
    record(code == 1 and "~/.tmux.conf could not be read (it is not text in UTF-8)" in said and "Nothing was changed." in said and "Traceback" not in said, "a file that is not UTF-8 is named, not a reason for a traceback", said)
    place, run = home("a-folder", {".claude/settings.json/file": "x"})
    code, said = run("terminal-fixes")
    record(code == 1 and "~/.claude/settings.json could not be read" in said and "Traceback" not in said, "so is a settings file that is a folder", said)
    half = '{\n  "note": "\\ud83d and é",\n  "model": "opus"\n}\n'
    place, run = home("half-a-sign", {".claude/settings.json": half})
    code = run("terminal-fixes")[0]
    during = json.loads(files(place)[".claude/settings.json"]).get("note")
    run("terminal-fixes", "uninstall")
    same("half a sign in your settings stays as it is", (code, during, files(place)), (0, "\ud83d and é", {".claude/settings.json": half}))
    stops = ("import os, sys\nsys.dont_write_bytecode = True\nsys.path.insert(0, sys.argv[1])\nimport settings_files as s\none, two = s.HOME / 'one', s.HOME / 'two'\nreplace = os.replace\n"
             "def stop(new, to):\n    if to.name == sys.argv[2]:\n        raise OSError(28, 'No space left on device')\n    replace(new, to)\ns.os.replace = stop\n"
             "try:\n    s.apply([(one, None, '1'), (two, None, '2')])\nexcept s.Problem as problem:\n    print(problem)")
    told = []
    for name in ("one", "two"):
        place, _ = home("stops-" + name)
        told.append((subprocess.run([sys.executable, "-c", stops, str(ALL), name], env={**os.environ, "HOME": str(place)}, capture_output=True, text=True).stdout, files(place)))
    same("when writing itself fails, it says truly what was changed, and leaves nothing half done", told,
         [("~/one could not be written (No space left on device).\nNothing was changed.\n", {}),
          ("~/two could not be written (No space left on device).\nAlready changed: ~/one. The others are as they were.\n", {"one": "1"})])

    # another file counts now
    block = lambda place: sorted(name for name, text in files(place).items() if "# >>> " in text)
    conf, name = "set -g mouse on\n", ".config/tmux/tmux.conf"
    place, run = home("moved-tmux", {name: conf})
    run("terminal-fixes")
    first = block(place)
    (place / ".tmux.conf").write_text("set -g base-index 1\n")
    run("terminal-fixes")
    second, up_to_date = block(place), run("terminal-fixes", "check")[0]
    same("when another file of tmux counts now, our lines move there, and uninstalling leaves none in either", (first, second, up_to_date, run("terminal-fixes", "uninstall")[0], files(place)),
         ([name], [".tmux.conf"], 0, 0, {name: conf, ".tmux.conf": "set -g base-index 1\n"}))
    run("claude-menu")
    (place / ".tmux.conf").rename(place / name)
    (place / ".tmux.conf").write_text(conf)
    first = block(place)
    run("claude-menu", "uninstall")
    same("nor where it was moved without installing again", (first, block(place)), ([name], []))
    for system, first, later in (("Linux", ".config/ghostty/config", ".config/ghostty/config.ghostty"), ("Darwin", ".config/ghostty/config", "Library/Application Support/com.mitchellh.ghostty/config")):
        place, run = home("moved-ghostty-" + system, {first: "font-size = 14\n"})
        run("look", SETUP_SYSTEM=system)
        before = block(place)
        (place / later).parent.mkdir(parents=True, exist_ok=True)
        (place / later).write_text("theme = mine\n")
        run("look", SETUP_SYSTEM=system)
        same(f"the same with the files of Ghostty ({system})", (before, block(place), run("look", "uninstall", SETUP_SYSTEM=system)[0], files(place)),
             ([first, ".tmux.conf"], sorted([later, ".tmux.conf"]), 0, {first: "font-size = 14\n", later: "theme = mine\n"}))
    mine = {"cfg/tmux/tmux.conf": conf, "cfg/ghostty/config": "font-size = 14\n"}
    place, run = home("config-elsewhere", mine)
    for which in ("claude-sidebar", "look", "terminal-fixes", "claude-menu", "claude-comeback"):
        run(which, XDG_CONFIG_HOME=str(place / "cfg"))
    before = files(place)["cfg/tmux/tmux.conf"].count("# >>> "), files(place)["cfg/ghostty/config"].count("# >>> ")
    for which in ("claude-sidebar", "look", "terminal-fixes", "claude-menu", "claude-comeback"):
        run(which, "uninstall")
    same("installed with XDG_CONFIG_HOME and uninstalled without it, no line of ours is left in the folder that it named", (before, files(place)), ((5, 2), mine))

    # a folder of Claude Code that moved
    mine = json.dumps({"theme": "dark", "statusLine": {"type": "command", "command": "echo mine"}, "cleanupPeriodDays": 7}, indent=2) + "\n"
    place, run = home("file-moved", {"work/settings.json": mine})
    there = {"CLAUDE_CONFIG_DIR": str(place / "work")}
    for which in ("look", "terminal-fixes"):
        run(which, **there)
    (place / "dot").mkdir()
    (place / "work/settings.json").rename(place / "dot/s.json")
    (place / "work/settings.json").symlink_to(place / "dot/s.json")
    for which in ("look", "terminal-fixes"):
        run(which, "uninstall")
    same("settings that were moved and linked back get back what they had", files(place), {"work/settings.json": f"-> {place}/dot/s.json", "dot/s.json": mine})
    for label, again in (("", False), (", installed into again,", True)):
        place, run = home("folder-renamed" + "-again" * again, {"work/settings.json": mine})
        for which in ("look", "terminal-fixes", "claude-comeback", "brief"):
            run(which, CLAUDE_CONFIG_DIR=str(place / "work"))
        (place / "work").rename(place / "job")
        there = {"CLAUDE_CONFIG_DIR": str(place / "job")}
        if again:
            for which in ("look", "terminal-fixes", "claude-comeback", "brief"):
                run(which, **there)
        else:
            said = [run(which, "uninstall") for which in ("look", "terminal-fixes", "claude-comeback", "brief")]
            record(all(not code and "~/work is gone" in text and "CLAUDE_CONFIG_DIR=ITS-NEW-PATH ./install uninstall" in text for code, text in said), "a folder that is gone is named when you uninstall, with how to clean it", said)
        for which in ("look", "terminal-fixes", "claude-comeback", "brief"):
            run(which, "uninstall", **there)
        same("a folder with another name" + label + " gets back what it had", files(place)["job/settings.json"], mine)
        if not again:
            same("and then nothing of ours is left", list(files(place)), ["job/settings.json"])

    # settings without anything in them, and links
    empty = {".tmux.conf": "", ".claude/settings.json": "{}\n"}
    place, run = home("nothing-in-them", empty)
    same("files that were there before us with nothing in them stay when you uninstall", (twice(run), twice(run, "claude-comeback"), files(place)), ((0, 0), (0, 0), empty))
    links = {".tmux.conf": "dot/tmux.conf", ".claude/settings.json": "../dot/settings.json"}
    place, run = home("nothing-in-them-linked", {"dot/tmux.conf": "", "dot/settings.json": "{}\n"}, linked=links)
    same("so do the files behind links", (twice(run), twice(run, "claude-comeback"), files(place)),
         ((0, 0), (0, 0), {"dot/tmux.conf": "", "dot/settings.json": "{}\n", **{path: "-> " + target for path, target in links.items()}}))
    place, run = home("theme-linked", linked={"work/themes/catppuccin-mocha.json": "../../.claude/themes/catppuccin-mocha.json"})
    there = {"CLAUDE_CONFIG_DIR": str(place / "work")}
    codes = run("look")[0], run("look", **there)[0], run("look", "uninstall", **there)[0]
    same("where two folders of Claude Code share our theme through a link to the file, uninstalling takes both the link and the file", (codes, files(place)), ((0, 0, 0), {}))
    program = (ALL / "claude-menu/claude-menu").read_text()
    place, run = home("program-linked", {"checkout/claude-menu": program}, linked={".local/bin/claude-menu": "../../checkout/claude-menu"})
    same("of a program that is a link to a checkout only the link goes", (twice(run, "claude-menu"), files(place)), ((0, 0), {"checkout/claude-menu": program}))
    for which in ("brief", "understand-code", "metrics-review"):
        source = ALL / which / ("" if which == "brief" else "skill")
        place, run = home("linked-" + which, {"checkout/" + str(f.relative_to(source)): f.read_text() for f in source.rglob("*.md") if f.name != "README.md"}, linked={f".claude/skills/{which}": "../../checkout"})
        before = {name: text for name, text in files(place).items() if name.startswith("checkout/")}
        code, said = run(which, "uninstall")
        same(f"and of the folder of a skill that is one ({which})", (code, "which was a link" in said, files(place)), (0, True, before))

    # your own lines, byte for byte
    order = '{\n  "cleanupPeriodDays": 7,\n  "theme": "dark",\n  "model": "opus"\n}\n'
    odd = 'set -g status-left "a\u2028b\x85c"\n# a page ends here \x0c and goes on\nset -g mouse on\n'
    for name, conf in (("odd-signs", odd), ("from-windows", "set -g mouse on\r\n\r\n# mine\r\nset -g base-index 1\r\n")):
        mine = {".tmux.conf": conf, ".claude/settings.json": order}
        place, run = home(name, mine)
        codes = twice(run), run("terminal-fixes")[0]
        during = files(place)
        run("terminal-fixes")
        same(f"your own lines and settings stay as they are, in their order ({name})", (codes, during[".tmux.conf"].startswith(conf), files(place) == during, run("terminal-fixes", "uninstall")[0], files(place)),
             (((0, 0), 0), True, True, 0, mine))


if __name__ == "__main__":
    for test in (tmux_lines, questions, installer, your_files):
        with tempfile.TemporaryDirectory(prefix="fixes-", dir="/tmp") as folder:
            try:
                test(os.path.realpath(folder))
            except Exception as error:          # one group that breaks must not hide the others; each group ends its own tmux
                record(False, f"{test.__name__} ran to its end", repr(error))
    print(f"\n{sum(RESULTS)} passed, {len(RESULTS) - sum(RESULTS)} failed")
    sys.exit(0 if all(RESULTS) else 1)
