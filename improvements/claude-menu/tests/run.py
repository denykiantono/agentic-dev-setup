#!/usr/bin/env python3
"""Checks for the Claude menu: what it shows, what each line does, and the installer. They need Python 3.9 and tmux.

Nothing of yours is touched: temporary home folders, two tmux servers of their own (one plays the terminal,
so that a menu has a screen to be drawn on) and a stand-in for Claude Code.
"""
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MENU = HERE.parent
ALL = MENU.parent
TMUX = shutil.which("tmux") or shutil.which("tmux", path="/opt/homebrew/bin:/usr/local/bin:/opt/local/bin")
RESULTS = []

STUB = r'''#!/usr/bin/python3 -IS
"""Stands in for Claude Code: notes how it was started, shows a prompt, notes what is typed."""
import json, os, subprocess, sys
if os.environ.get("STUB_NAMED") != "1":         # tmux names a program by the first word it was started with: be "claude", as the real one is
    os.environ["STUB_NAMED"] = "1"
    os.execv(sys.executable, ["claude", "-IS", os.path.abspath(sys.argv[0]), *sys.argv[1:]])
home, pane, args = os.environ["HOME"], os.environ.get("TMUX_PANE", ""), sys.argv[1:]
with open(home + "/starts.log", "a") as f:
    f.write(json.dumps({"pane": pane, "args": args, "cwd": os.getcwd()}) + "\n")
subprocess.run(["tmux", "set", "-p", "-t", pane, "@claude_pid", str(os.getpid())])
look = {"--draft": "half a sentence", "--multi": "\n  a second line of mine", "--hint": '\x1b[2mTry "fix the tests"\x1b[0m', "--grey": '\x1b[38;2;108;112;134mTry "fix the tests"\x1b[39m'}
print("\n\u276f " + next((v for k, v in look.items() if k in args), ""), flush=True)
for line in sys.stdin:
    with open(home + "/typed.log", "a") as f:
        f.write(json.dumps({"pane": pane, "line": line.rstrip("\n")}) + "\n")
'''
COMEBACK = '#!/bin/sh\ncase "$1" in count) echo 3;; back) echo "reopened: one"; echo "Welcome back. 3 conversations are open again.";; esac\n'
SIDEBAR = '#!/bin/sh\necho "$@" >> "$HOME/sidebar.log"\n'


def record(good, label, detail=""):
    RESULTS.append(bool(good))
    print(("ok    " if good else "FAIL  ") + label + ("" if good else "\n      " + str(detail)[:1800]), flush=True)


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


class World:
    """A temporary home, your tmux with the menu's keys, and a second tmux around it that plays the terminal."""

    def __init__(self, folder, extras=False, rows=30):
        self.folder, self.home, self.shop = Path(folder), new_home(Path(folder, "home")), Path(folder, "shop")
        for path in (self.home / "bin", self.home / ".local/bin", self.shop):
            path.mkdir(parents=True, exist_ok=True)
        programs = {"bin/claude": STUB, ".local/bin/claude-menu": (MENU / "claude-menu").read_text()}
        programs.update({".local/bin/claude-comeback": COMEBACK, ".local/bin/claude-sidebar": SIDEBAR} if extras else {})
        for path, text in programs.items():
            (self.home / path).write_text(text)
            (self.home / path).chmod(0o755)
        self.env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE", "XDG_CONFIG_HOME", "EDITOR") and not k.startswith("CLAUDE")}
        self.env.update(HOME=str(self.home), TMUX_TMPDIR=str(folder), SHELL="/bin/sh", PATH=f"{self.home}/bin:{os.path.dirname(TMUX)}:{os.environ['PATH']}")
        (self.home / "tmux.conf").write_text("set -g default-shell /bin/sh\nset -g prefix C-a\nset -g base-index 1\nset -g status-keys emacs\n" + (MENU / "tmux.conf").read_text())
        self.inner("-f", str(self.home / "tmux.conf"), "new-session", "-d", "-s", "work", "-n", "first", "-c", str(self.shop), "-x", "100", "-y", str(rows))
        self.outer("-f", "/dev/null", "new-session", "-d", "-x", "100", "-y", str(rows), f"env -u TMUX {TMUX} -L menu-in attach", ";", "set", "-g", "status", "off")
        until(lambda: self.inner("list-clients"))

    def run(self, server, *args):
        r = subprocess.run([TMUX, "-L", server, *args], env=self.env, capture_output=True, text=True)
        return r.stdout.rstrip("\n") if r.returncode == 0 else None

    def inner(self, *args):
        return self.run("menu-in", *args)

    def outer(self, *args):
        return self.run("menu-out", *args)

    def screen(self):
        return self.outer("capture-pane", "-p") or ""

    def press(self, *keys):
        for key in keys:
            self.outer("send-keys", key)
            time.sleep(0.15)

    def type(self, text):
        self.outer("send-keys", "-l", text)
        time.sleep(0.15)

    def sees(self, *words, wait=8):
        return until(lambda: all(word in self.screen() for word in words), wait)

    def log(self, name):
        path = self.home / name
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def tab(self, name, *claude):
        pane = self.inner("new-window", "-P", "-F", "#{pane_id}", "-t", "work:", "-n", name, "-c", str(self.shop))
        if claude:
            n = len(self.log("starts.log"))
            self.inner("send-keys", "-t", pane, "claude " + " ".join(claude), "Enter")
            until(lambda: len(self.log("starts.log")) > n and "\u276f" in (self.inner("capture-pane", "-p", "-t", pane) or ""))
        return pane

    def tabs(self):
        return (self.inner("list-windows", "-t", "work", "-F", "#{window_name}|#{pane_current_path}") or "").splitlines()

    def close(self):
        self.outer("kill-server")
        self.inner("kill-server")


def menus(folder):
    w = World(folder)
    try:
        notes = w.inner("list-keys", "-N", "-T", "prefix") or ""
        record(all(words in notes for words in ("Menu: everything you can do", "New Claude: choose how hard it thinks", "See what the Claude in this tab changed",
                                                "Continue an old conversation", "Bring back the conversations")), "tmux's own help lists the five keys in plain words", notes)
        w.press("C-a", "Space")
        record(w.sees("Menu", "New Claude ...", "(N)", "See what this Claude changed", "(v)", "Continue an old conversation", "(h)", "Tabs and splits ...", "Keys and tips"),
               "prefix, then Space shows the menu, each line with its key", w.screen())
        record("Bring back" not in w.screen() and "Go to who needs you" not in w.screen(), "without the sidebar and Claude comeback, their lines are left out", w.screen())
        w.press("N")
        record(w.sees("New Claude in shop", "Deep: Opus, extra high", "(1)", "Quick: Sonnet, high", "As Claude is set now", "Change these choices"),
               "N opens the choices for a new Claude, named after the folder", w.screen())
        w.press("1")
        record(w.sees("Name for the tab (Enter for none):"), "choosing one asks for a name", w.screen())
        w.type("fix login; 'now'")
        w.press("Enter")
        start = until(lambda: len(w.log("starts.log")) == 1 and w.log("starts.log")[0])
        same("a Claude starts with that choice and that name, in the same folder",
             (start and start["args"], start and start["cwd"]), (["--model", "opus", "--effort", "xhigh", "-n", "fix login now"], str(w.shop)))
        record(f"fix login now|{w.shop}" in w.tabs(), "in a new tab with the same name", w.tabs())
        w.inner("select-window", "-t", "work:1")
        w.press("C-a", "N")
        w.sees("New Claude in shop")
        w.press("0")
        w.sees("Name for the tab")
        w.press("Enter")
        start = until(lambda: len(w.log("starts.log")) == 2 and w.log("starts.log")[1])
        same("the same key works directly; without a name, and as Claude is set now, nothing is added", start and start["args"], [])
        (w.home / ".config/claude-menu").mkdir(parents=True)
        (w.home / ".config/claude-menu/levels").write_text("# mine\nMine: tiny = --model haiku   # the cheap one\nBroken = --x 'unclosed\nNo options here\n")
        w.inner("select-window", "-t", "work:1")
        w.press("C-a", "N")
        record(w.sees("Mine: tiny") and "Deep: Opus" not in w.screen() and "Broken" not in w.screen(), "your own choices replace the built-in ones; a line that cannot be read is left out", w.screen())
        w.press("1")
        w.sees("Name for the tab")
        w.press("Enter")
        start = until(lambda: len(w.log("starts.log")) == 3 and w.log("starts.log")[2])
        same("and they are what Claude is started with; a note after # is not passed on", start and start["args"], ["--model", "haiku"])

        w.inner("select-window", "-t", "work:1")
        w.press("C-a", "h")
        start = until(lambda: len(w.log("starts.log")) == 4 and w.log("starts.log")[3])
        same("h opens Claude's own list of old conversations in a new tab", (start and start["args"], start and start["cwd"]), (["--resume"], str(w.shop)))

        typed = lambda pane: [t["line"] for t in w.log("typed.log") if t["pane"] == pane]
        for kind, types in (("--empty", True), ("--hint", True), ("--grey", True), ("--draft", False), ("--multi", False)):
            pane = w.tab("c" + kind, kind)
            w.press("C-a", "v")
            if types:
                same(f"v types /diff for you when the prompt is empty ({kind[2:]})", until(lambda: typed(pane)), ["/diff"])
            else:
                time.sleep(0.6)
                record(w.sees("Type /diff in this Claude to see what it changed.") and not typed(pane),
                       "with words of yours at the prompt it types nothing, and says how" + (", also when they start on the second line" if kind == "--multi" else ""), (w.screen(), typed(pane)))
        pane = w.tab("busy", "--empty")
        w.inner("set", "-p", "-t", pane, "@claude_state", "work")
        w.press("C-a", "v")
        record(w.sees("Type /diff in this Claude to see what it changed.") and not typed(pane), "while Claude works it types nothing either", (w.screen(), typed(pane)))
        pane = w.tab("asleep", "--empty")
        w.inner("send-keys", "-t", pane, "C-z")
        until(lambda: w.inner("display", "-p", "-t", pane, "#{pane_current_command}") == "sh")
        w.inner("send-keys", "-t", pane, "-l", "echo half-typed")
        w.press("C-a", "v")
        time.sleep(0.6)
        shown = w.inner("capture-pane", "-p", "-t", pane) or ""
        record("half-typed" in shown and "/diff" not in shown and not typed(pane), "with Claude put to sleep by Ctrl+Z it types nothing into the shell", shown)
        w.tab("shell")
        w.press("C-a", "v")
        record(w.sees("There is no Claude in this tab."), "in a tab without Claude it says so", w.screen())

        time.sleep(4.2)                 # let the message go away
        n = len(w.tabs())
        w.press("C-a", "Space", "Up", "Up", "Enter")
        record(w.sees("Tabs and splits", "New tab in this folder", "(c)", "Split left and right", "(%)", "Name this tab", "Close this tab", "Leave tmux, everything keeps running"),
               "Tabs and splits shows tmux's own actions in plain words, with their real keys", w.screen())
        w.press("c")
        record(until(lambda: len(w.tabs()) == n + 1) and w.tabs()[-1].endswith(str(w.shop)), "and a line does what its key does", w.tabs())
        odd = w.folder / 'z"; set -g @pwned yes; display "'
        odd.mkdir()
        w.inner("new-window", "-t", "work:", "-n", "odd", "-c", str(odd))
        n = len(w.tabs())
        w.press("C-a", "Space", "Up", "Up", "Enter")
        w.sees("New tab in this folder")
        w.press("c")
        record(until(lambda: len(w.tabs()) == n + 1) and w.tabs()[-1].endswith(str(odd)) and not w.inner("show", "-gqv", "@pwned"),
               "a folder with quotes and a tmux command in its name is only a folder", (w.tabs()[-2:], w.inner("show", "-gqv", "@pwned")))
        w.press("C-a", "Space", "Up", "Up", "Enter")
        w.sees("Name this tab")
        w.press(",", "C-u")
        w.type("it's \"mine\"; now")
        w.press("Enter")
        same("Name this tab keeps what you type, quotes too", until(lambda: w.inner("display", "-p", "-t", "work:", "#{window_name}") == "it's \"mine\"; now")
             or w.inner("display", "-p", "-t", "work:", "#{window_name}"), True)
        w.press("C-a", "Space", "Up", "Enter")
        record(w.sees("Keys and tips", "After Ctrl-a", "Inside a Claude", "With the mouse", "Shift+Tab", "Ctrl + Shift + click") and "sidebar" not in w.screen() and "bring back" not in w.screen(),
               "Keys and tips shows the keys worth knowing, with your own prefix, and only for what is installed", w.screen())
        w.press("q")
        record(until(lambda: "Inside a Claude" not in w.screen()), "and any key closes it", w.screen())
    finally:
        w.close()


def extras(folder):
    """With the sidebar and Claude comeback installed, and in a window that is too small."""
    w = World(folder, extras=True)
    try:
        w.press("C-a", "Space")
        record(w.sees("Go to who needs you", "(u)", "Bring back 3 conversations", "(b)"), "with the sidebar and Claude comeback, their lines are in the menu", w.screen())
        w.press("b")
        record(w.sees("Welcome back. 3 conversations are open again."), "b brings the conversations back and says so", w.screen())
        w.press("C-a", "Space")
        w.sees("Go to who needs you")
        w.press("u")
        client = w.inner("list-clients", "-F", "#{client_name}")
        same("u asks the sidebar for whoever needs you", until(lambda: (w.home / "sidebar.log").exists() and (w.home / "sidebar.log").read_text().strip()), f"next {client}")
        until(lambda: "Welcome back" not in w.screen(), 6)
        w.press("C-a", "b")
        record(w.sees("Bring back 3 conversations from before the restart? (y/n)"), "the b key asks first", w.screen())
        w.press("y")
        record(w.sees("Welcome back. 3 conversations are open again."), "and brings them back when you say y", w.screen())
        until(lambda: "Welcome back" not in w.screen(), 6)
        w.press("C-a", "Space", "Up", "Enter")
        record(w.sees("go to who needs you", "keyboard to the sidebar", "bring back after a restart", "Click a card in the sidebar"), "with them installed, the keys page lists their keys too", w.screen())
        w.press("q")
    finally:
        w.close()
    w = World(Path(folder, "small"), rows=8)
    try:
        w.press("C-a", "Space")
        record(w.sees("The window is too small for the menu."), "in a window too small for the menu it says so, instead of showing nothing", w.screen())
        w.press("C-a", "b")
        record(w.sees("Nothing to bring back."), "b without anything to bring back says so", w.screen())
        time.sleep(4.2)
        w.inner("run-shell", "-b", f"'{w.home}/.local/bin/claude-menu' keys '{w.inner('list-clients', '-F', '#{client_name}')}'")
        record(w.sees("The window is too small for the keys page."), "and so does the keys page", w.screen())
    finally:
        w.close()
    w = World(Path(folder, "low"), rows=20)
    try:
        w.press("C-a", "Space", "Up", "Enter")
        record(w.sees("After Ctrl-a", "Inside a Claude", "With the mouse", "Ctrl + Shift + click"), "in a low window the keys page drops its empty lines and its frame, and still fits", w.screen())
    finally:
        w.close()


def installer(folder):
    def home(name, files):
        place = new_home(Path(folder, name))
        for path, text in files.items():
            (place / path).parent.mkdir(parents=True, exist_ok=True)
            (place / path).write_text(text)
        env = {**os.environ, "HOME": str(place), "SETUP_SYSTEM": "Linux", "XDG_CONFIG_HOME": ""}
        return place, lambda which, *args: subprocess.run([sys.executable, str(ALL / which / "install.py"), *args], env=env, capture_output=True, text=True)

    def contents(place):
        return {str(f.relative_to(place)): f.read_text(errors="replace") for f in place.rglob("*") if f.is_file() and "backups" not in f.parts and "Caches" not in f.parts}

    mine = {".tmux.conf": "set -g mouse on\n\n# Plugins\nset -g @plugin 'tmux-plugins/tpm'\nrun '~/.tmux/plugins/tpm/tpm'\n"}
    place, run = home("usual", mine)
    said = run("claude-menu", "--dry-run").stdout
    record(contents(place) == mine and "claude-menu' show" in said, "--dry-run changes nothing, and shows what would change", said)
    done = run("claude-menu")
    record(done.returncode == 0 and "press your tmux prefix and Space" in done.stdout, "it installs, and says what to do next", done.stdout + done.stderr)
    first = contents(place)
    same("then it says it is up to date", run("claude-menu", "check").returncode, 0)
    run("claude-menu")
    same("installing again moves nothing around", contents(place), first)
    same("the program is in place", first[".local/bin/claude-menu"], (MENU / "claude-menu").read_text())
    record(first[".tmux.conf"].index("<<< claude-menu") < first[".tmux.conf"].index("run '~/.tmux"), "the tmux plugin line stays last")
    for which in ("claude-sidebar", "terminal-fixes", "claude-comeback"):
        run(which)
    same("next to the others, all four say they are up to date", [run(which, "check").returncode for which in ("claude-sidebar", "terminal-fixes", "claude-comeback", "claude-menu")], [0, 0, 0, 0])
    loaded = subprocess.run([TMUX, "-L", "menu-conf", "-f", str(place / ".tmux.conf"), "new-session", "-d", ";", "list-keys", "-T", "prefix", ";", "kill-server"],
                            env={**os.environ, "HOME": str(place), "TMUX_TMPDIR": str(folder)}, capture_output=True, text=True)
    record(all(f" {key} " in loaded.stdout for key in ("Space", "N", "v", "h", "b", "u", "a", "c")) and "claude-menu' show" in loaded.stdout,
           "tmux loads the file with all four improvements, and every key is bound", loaded.stdout[-1500:] + loaded.stderr)
    for which in ("claude-comeback", "terminal-fixes", "claude-sidebar", "claude-menu"):
        run(which, "uninstall")
    same("after uninstalling, your file is exactly as before", contents(place), mine)
    place, run = home("own-key", {".tmux.conf": "bind N next-window\n" + mine[".tmux.conf"]})
    said = run("claude-menu", "--dry-run").stdout
    record("already has 'bind N next-window'" in said and "a new Claude" in said, "a key of your own that the menu takes over is pointed out", said)
    place, run = home("empty", {})
    run("claude-menu")
    run("claude-menu", "uninstall")
    same("in an empty home it leaves nothing behind", contents(place), {})


if __name__ == "__main__":
    chosen = sys.argv[1:]
    for test in (menus, extras, installer):
        if chosen and test.__name__ not in chosen:
            continue
        with tempfile.TemporaryDirectory(prefix="menu-", dir="/tmp") as folder:
            print(f"--- {test.__name__}", flush=True)
            try:
                test(os.path.realpath(folder))
            except Exception as error:          # one group that breaks must not hide the others
                record(False, f"{test.__name__} ran to its end", repr(error))
            finally:
                for server in ("menu-in", "menu-out", "menu-conf"):
                    subprocess.run([TMUX, "-L", server, "kill-server"], env={**os.environ, "TMUX_TMPDIR": os.path.realpath(folder)}, capture_output=True)
                    subprocess.run([TMUX, "-L", server, "kill-server"], env={**os.environ, "TMUX_TMPDIR": os.path.join(os.path.realpath(folder), "small")}, capture_output=True)
    print(f"\n{sum(RESULTS)} passed, {len(RESULTS) - sum(RESULTS)} failed")
    sys.exit(0 if all(RESULTS) else 1)
