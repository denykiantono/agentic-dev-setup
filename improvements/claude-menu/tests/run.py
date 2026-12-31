#!/usr/bin/env python3
"""Checks for the Claude menu: what it shows, what each line does, and the installer. They need Python 3.9 and tmux,
and on a Mac also cc, which comes with Apple's developer tools.

Nothing of yours is touched: temporary home folders, two tmux servers of their own (one plays the terminal,
so that a menu has a screen to be drawn on) and a stand-in for Claude Code.
"""
import importlib.machinery, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MENU = HERE.parent
ALL = MENU.parent
TMUX = shutil.which("tmux") or shutil.which("tmux", path="/opt/homebrew/bin:/usr/local/bin:/opt/local/bin")
RESULTS = []
os.environ.pop("CLAUDE_CONFIG_DIR", None)        # the folder of your own Claude Code: nothing here is about that one
LINK = f"{'Cmd' if sys.platform == 'darwin' else 'Ctrl'} + Shift + click"        # opens a link; the keys page names the key of the system it runs on

STUB = r'''#!/usr/bin/python3 -IS
"""Stands in for Claude Code: notes how it was started, shows a prompt, notes what is typed."""
import json, os, subprocess, sys
if os.environ.get("STUB_NAMED") != "1":         # tmux on Linux names a program by the first word it was started with: be "claude", as the real one is. For a Mac see stand_in()
    os.environ["STUB_NAMED"] = "1"
    os.execv(sys.executable, ["claude", "-IS", os.path.abspath(sys.argv[0]), *sys.argv[1:]])
home, pane, args = os.environ["HOME"], os.environ.get("TMUX_PANE", ""), sys.argv[1:]
with open(home + "/starts.log", "a") as f:
    f.write(json.dumps({"pane": pane, "args": args, "cwd": os.getcwd()}) + "\n")
subprocess.run(["tmux", "set", "-p", "-t", pane, "@claude_pid", str(os.getpid())])
look = {"--box": "\n" + "\u2500" * 20, "--draft": "half a sentence", "--multi": "\n  a second line of mine", "--hint": '\x1b[2mTry "fix the tests"\x1b[0m', "--grey": '\x1b[38;2;108;112;134mTry "fix the tests"\x1b[39m'}
print("\n\u276f " + next((v for k, v in look.items() if k in args), ""), flush=True)
for line in sys.stdin:
    with open(home + "/typed.log", "a") as f:
        f.write(json.dumps({"pane": pane, "line": line.rstrip("\n")}) + "\n")
'''
STARTER = """#include <sys/wait.h>
#include <unistd.h>
int main(int count, char **words) {
    int status = 1;
    pid_t child = fork();
    if (child == 0) {
        execv(RUN, words);
        _exit(127);
    }
    if (child > 0)
        waitpid(child, &status, 0);
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
"""
COMEBACK = '#!/bin/sh\ncase "$1" in count) echo 3;; back) echo "reopened: one"; echo "Welcome back. 3 conversations are open again.";; esac\n'
# What it answers to "next --say" stands in the file say, which the checks write; without that file nobody waits
SIDEBAR = """#!/bin/sh
if [ "$1 $2" = "next --say" ]; then [ ! -f "$HOME/say" ] || . "$HOME/say"; exit; fi
echo "$@" >> "$HOME/sidebar.log"
"""
OLD_SIDEBAR = '#!/bin/sh\necho "$@" >> "$HOME/sidebar.log"\n'       # one from before the menu could ask
BROWSER_KEYS = 'bind -n C-S-t new-window\nbind -n M-1 select-window -t :=1\n'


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


def stand_in(path, run):
    """Build a small program at this path that runs `run` with the words it was given, and stays in front of it under its own name.
    By its source, tmux on a Mac names a program by the file it was loaded from, not by its first word. And by public reports,
    a Mac with Apple's own processor refuses to run a copy of its bash. So the stand-in for Claude is a few lines of C, built with cc.
    None of this could be tried on a Mac when it was written. False when there is no cc or it fails."""
    cc = shutil.which("cc")
    if not cc:
        return False
    source = Path(str(path) + ".c")
    source.write_text(STARTER)
    return subprocess.run([cc, f'-DRUN="{run}"', "-o", str(path), str(source)], capture_output=True).returncode == 0


class World:
    """A temporary home, your tmux with the menu's keys, and a second tmux around it that plays the terminal."""

    def __init__(self, folder, extras=False, rows=30, cols=100, conf=""):
        self.folder, self.home, self.shop = Path(folder), new_home(Path(folder, "home")), Path(folder, "shop")
        for path in (self.home / "bin", self.home / ".local/bin", self.shop):
            path.mkdir(parents=True, exist_ok=True)
        programs = {"stand-in": STUB, ".local/bin/claude-menu": (MENU / "claude-menu").read_text()}
        programs.update({".local/bin/claude-comeback": COMEBACK, ".local/bin/claude-sidebar": SIDEBAR} if extras else {})
        for path, text in programs.items():
            (self.home / path).write_text(text)
            (self.home / path).chmod(0o755)
        if not stand_in(self.home / "bin/claude", self.home / "stand-in"):          # without cc it is the script itself, whose first word is enough on Linux
            shutil.copy(self.home / "stand-in", self.home / "bin/claude")
        # New tabs start a login shell, which may set a PATH of its own: Debian's does, and a Mac's puts its own folders first. The stand-in must stay in front.
        (self.home / ".profile").write_text(f'PATH="$HOME/bin:{os.path.dirname(TMUX)}:$PATH"\n')
        self.env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE", "XDG_CONFIG_HOME", "EDITOR") and not k.startswith("CLAUDE")}
        self.env.update(HOME=str(self.home), TMUX_TMPDIR=str(folder), SHELL="/bin/sh", PATH=f"{self.home}/bin:{os.path.dirname(TMUX)}:{os.environ['PATH']}")
        (self.home / "tmux.conf").write_text("set -g default-shell /bin/sh\nset -g prefix C-a\nset -g base-index 1\nset -g status-keys emacs\n"
                                              "set -as terminal-features ',*:RGB'\n" + conf + (MENU / "tmux.conf").read_text())
        self.inner("-f", str(self.home / "tmux.conf"), "new-session", "-d", "-s", "work", "-n", "first", "-c", str(self.shop), "-x", str(cols), "-y", str(rows))
        self.outer("-f", "/dev/null", "new-session", "-d", "-x", str(cols), "-y", str(rows), f"env -u TMUX {TMUX} -L menu-in attach", ";", "set", "-g", "status", "off")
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

    def colours(self):
        return self.outer("capture-pane", "-p", "-e") or ""

    def look(self, words):
        """The colour and the weight of these words on the screen, or None when they are not all drawn the same.
        Every version of tmux draws with other codes, in another order, so what counts is what they add up to."""
        text, looks, colour, bold = "", [], "", False
        for code, letters in re.findall(r"\x1b\[([\d;]*)m|([^\x1b]+)", self.colours()):
            text += letters
            looks += [(colour, bold)] * len(letters)
            if letters or code.startswith(("48;", "58;")):  # 48: a colour behind the letters, 58: the colour of a line under them
                continue
            if code.startswith("38;"):
                colour = code[3:]
                continue
            for part in code.split(";"):
                if part in ("", "0"):
                    colour, bold = "", False
                elif part == "1":
                    bold = True
                elif re.fullmatch("[39][0-79]", part):      # one of the terminal's own colours, or none
                    colour = "" if part == "39" else part
        found = set(looks[text.find(words):][:len(words)]) if words in text else set()
        return found.pop() if len(found) == 1 else None

    def says_next(self, script):
        (self.home / "say").write_text(script + "\n")

    def line(self, words):
        """The line of the screen with these words, without the frame and the spaces around it."""
        return next((" ".join(line.replace("\u2502", " ").split()) for line in self.screen().splitlines() if words in line), "")

    def gone(self, words, wait=8):
        return until(lambda: words not in self.screen(), wait)

    def client(self):
        return self.inner("list-clients", "-F", "#{client_name}")

    def press(self, *keys):
        for key in keys:
            self.outer("send-keys", key)
            time.sleep(0.15)

    def type(self, text):
        self.outer("send-keys", "-l", text)
        time.sleep(0.15)

    def click(self, words):
        """A click on these words, as a terminal reports it."""
        line, text = next(((i, text) for i, text in enumerate(self.screen().splitlines(), 1) if words in text), (0, words))
        for end in "Mm":
            self.outer("send-keys", "-H", *(f"{byte:02x}" for byte in f"\x1b[<0;{text.index(words) + 2};{line}{end}".encode()))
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
                                                "Continue an old conversation", "Bring back the conversations", "Keys and tips")), "tmux's own help lists the six keys in plain words", notes)
        w.press("C-a", "Space")
        record(w.sees("Menu", "New Claude ...", "(N)", "See what this Claude changed", "(v)", "Continue an old conversation", "(h)", "Tabs and splits ...", "Keys and tips", "(?)"),
               "prefix, then Space shows the menu, each line with its key", w.screen())
        record("Bring back" not in w.screen() and "Go to" not in w.screen() and "waiting" not in w.screen(), "without the sidebar and Claude comeback, their lines are left out", w.screen())
        w.press("N")
        record(w.sees("New Claude in shop", "Deep: Opus, extra high", "(1)", "Quick: Sonnet, high", "As Claude is set now", "Change these choices"),
               "N opens the choices for a new Claude, named after the folder", w.screen())
        w.press("1")
        record(w.sees("Name the new tab", "optional", "Enter start Claude", "Esc cancel"), "choosing one asks for a name, in a box", w.screen())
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
        w.sees("Name the new tab")
        w.press("Enter")
        start = until(lambda: len(w.log("starts.log")) == 2 and w.log("starts.log")[1])
        same("the same key works directly; without a name, and as Claude is set now, nothing is added", start and start["args"], [])
        (w.home / ".config/claude-menu").mkdir(parents=True)
        (w.home / ".config/claude-menu/levels").write_text("# mine\nMine: tiny = --model haiku   # the cheap one\nBroken = --x 'unclosed\nNo options here\n")
        w.inner("select-window", "-t", "work:1")
        w.press("C-a", "N")
        record(w.sees("Mine: tiny") and "Deep: Opus" not in w.screen() and "Broken" not in w.screen(), "your own choices replace the built-in ones; a line that cannot be read is left out", w.screen())
        w.press("1")
        w.sees("Name the new tab")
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
        pane = w.tab("asleep", "--box")             # with the line of the real prompt's box under it. Ctrl+Z then writes its ^Z below that line, and the prompt itself stays empty
        w.inner("send-keys", "-t", pane, "C-z")
        until(lambda: w.inner("display", "-p", "-t", pane, "#{pane_current_command}") in ("sh", "bash"))       # a Mac's sh is said to show as bash, which could not be tried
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
        w.press(",")
        w.sees("Esc cancel")
        w.press("C-u")
        w.type("it's \"mine\"; now")
        w.press("Enter")
        same("Name this tab keeps what you type, quotes too", until(lambda: w.inner("display", "-p", "-t", "work:", "#{window_name}") == "it's \"mine\"; now")
             or w.inner("display", "-p", "-t", "work:", "#{window_name}"), True)
        special = w.folder / "a #(touch pwned) folder;"
        special.mkdir()
        n = len(w.tabs())
        w.inner("new-window", "-t", "work:", "-n", "special", "-c", str(special).replace("#", "##")[:-1] + "\\;")
        until(lambda: len(w.tabs()) == n + 1)
        w.press("C-a", "h")
        start = until(lambda: any(s["cwd"] == str(special) for s in w.log("starts.log")))
        record(start and not list(w.folder.glob("**/pwned")), "a Claude opens in a folder named like a tmux command, and nothing is run", (w.tabs()[-2:], w.log("starts.log")[-1]))
        w.press("C-a", "Space", "Up", "Enter")
        record(w.sees("Keys and tips", "After Ctrl-a", "Inside a Claude", "With the mouse", "Shift+Tab", LINK, "?  this page") and "browser" not in w.screen() and "sidebar" not in w.screen() and "bring back" not in w.screen(),
               "Keys and tips shows the keys worth knowing, with your own prefix, and only for what is installed", w.screen())
        w.press("q")
        record(until(lambda: "Inside a Claude" not in w.screen()), "and any key closes it", w.screen())
        w.press("C-a", "?")
        record(w.sees("Keys and tips (any key closes)", "Inside a Claude"), "prefix, then ? opens the same page, instead of tmux's list of every key", w.screen())
        same("its title is in the colour of the text, and bold; how to close it is in grey", (w.look("Keys and tips"), w.look("(any key closes)")), (("2;205;214;244", True), ("2;166;173;200", False)))
        w.press("q")
    finally:
        w.close()


def extras(folder):
    """With the sidebar and Claude comeback installed, and in a window that is too small."""
    w = World(folder, extras=True)
    try:
        w.says_next("printf 'needs\\tshop\\t2\\tlogin\\tFix the login page\\n'")
        w.press("C-a", "Space")
        record(w.sees("Go to login", "(u)", "Bring back 3 conversations", "(b)"), "with the sidebar and Claude comeback, their lines are in the menu", w.screen())
        w.press("b")
        record(w.sees("Welcome back. 3 conversations are open again."), "b brings the conversations back and says so", w.screen())
        w.press("C-a", "Space")
        w.sees("Go to login")
        w.press("u")
        client = w.client()
        same("u goes to who is up next, through the sidebar", until(lambda: (w.home / "sidebar.log").exists() and (w.home / "sidebar.log").read_text().strip()), f"next {client}")
        until(lambda: "Welcome back" not in w.screen(), 6)
        w.press("C-a", "b")
        record(w.sees("Bring back 3 conversations?", "From before the restart", " y  bring back", " n  not now"), "the b key asks first, in a box", w.screen())
        w.press("n")
        record(w.gone("From before the restart") and not w.sees("Welcome back", wait=0.7), "n brings nothing back", w.screen())
        w.press("C-a", "b")
        w.sees("From before the restart")
        w.press("y")
        record(w.sees("Welcome back. 3 conversations are open again."), "and brings them back when you say y", w.screen())
        until(lambda: "Welcome back" not in w.screen(), 6)
        w.press("C-a", "Space", "Up", "Enter")
        record(w.sees("go to who is up next", "keyboard to the sidebar", "bring back after a restart", "Click a sidebar card to go there."), "with them installed, the keys page lists their keys too", w.screen())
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
        record(w.sees("After Ctrl-a", "Inside a Claude", "With the mouse", LINK), "in a low window the keys page drops its empty lines and its frame, and still fits", w.screen())
    finally:
        w.close()


def up_next(folder):
    """The first line of the menu asks the sidebar who is next. It must never be wrong, and never make you wait."""
    w = World(folder, extras=True, conf='set -g menu-selected-style "bg=#cdd6f4,fg=#1e1e2e"\n')
    opened = lambda: w.press("C-a", "Space") or w.sees("Menu", "New Claude ...")

    def closed():
        w.press("q")
        w.gone("New Claude ...")

    def answers(script, want, label):
        w.says_next(script)
        opened()
        same(label, w.line("Go to") or w.line("waiting"), want)
        closed()

    try:
        for state, words, colour in (("needs", "Needs you", "250;179;135"), ("done", "Finished", "166;227;161"), ("turn", "Your turn", "148;226;213")):
            w.says_next(f"printf '{state}\\tshop\\t2\\tlogin\\tFix the login page\\n'")
            opened()
            record(w.line("Go to") == f"Go to login {words} (u)" and f"48;2;{colour}m {words} " in w.colours(), f"the first line names who is next, with the status {words} in its own colour", (w.line("Go to"), w.colours()))
            closed()
        answers("printf 'done\\tshop\\t2\\tzsh\\tFix the login page\\n'", "Go to Fix the login page Finished (u)", "when the name of the tab says nothing, the title of the conversation is used")
        answers("printf 'done\\tshop\\t2\\t2.1.357\\t\\n'", "Go to shop, tab 2 Finished (u)", "and without a title, the place")
        answers("printf 'turn\\tshop\\t2\\t#[fg=red]#(touch pwned) a \\033[31mvery long name for one single tab\\tx\\n'", "Go to #[fg=red]#(touch pwned) a [31mv\u2026, Your turn (u)",
                "an odd name is only shown, and a long one is cut; where the coloured label has no room, there is a comma")
        record(not list(w.folder.glob("**/pwned")), "and nothing in it is run")
        (w.home / "say").unlink()
        opened()
        same("when nobody waits it says so", w.line("waiting"), "Nobody is waiting")
        record("\x1b[2mNobody is waiting" in w.colours() and "48;2;205;214;244m New Claude ..." in w.colours(), "in grey, and the line under it is the one that is chosen", w.colours())
        w.press("Up", "Down")
        w.press("Enter")
        record(w.sees("New Claude in shop"), "so the grey line cannot be chosen", w.screen())
        closed()
        w.press("q")
        w.inner("set", "-p", "@claude_state", "needs")
        opened()
        same("when only the Claude in front of you waits, it says that", w.line("waiting"), "Only this Claude is waiting")
        closed()
        w.inner("set", "-pu", "@claude_state")
        general = "Go to who is up next (u)"
        answers("echo something else", general, "an answer that makes no sense gives the general line")
        answers("printf 'work\\ta\\t1\\tb\\tc\\n'", general, "so does a status that does not wait for you")
        answers("printf 'needs\\ta\\t1\\tb\\tc\\nneeds\\ta\\t2\\tb\\tc\\n'", general, "so do two lines")
        answers("printf 'needs\\ta\\t1\\tb\\tc\\n'; exit 3", general, "so does a sidebar that fails")
        w.says_next("printf 'needs\\ta\\t1\\tb\\tc\\n'; sleep 47.11")
        begin = time.time()
        opened()
        took = time.time() - begin
        record(w.line("Go to") == general and took < 2, f"a slow sidebar does not hold up the menu ({took:.1f} seconds, with the keys)", (took, w.screen()))
        record(until(lambda: "sleep 47.11" not in subprocess.run(["ps", "-axo", "args="], capture_output=True, text=True).stdout, 3), "and what it started is ended")
        closed()
        (w.home / ".local/bin/claude-sidebar").write_text(OLD_SIDEBAR)
        (w.home / "sidebar.log").unlink(missing_ok=True)
        opened()
        record(w.line("Go to") == general and not (w.home / "sidebar.log").exists(), "an older sidebar would go there when asked, so it is not asked", (w.line("Go to"), w.screen()))
        closed()
        (w.home / ".local/bin/claude-sidebar").chmod(0o644)
        (w.home / ".local/bin/claude-sidebar").write_text(SIDEBAR)
        opened()
        same("one that cannot be started gives the general line too", w.line("Go to"), general)
        closed()
        (w.home / ".local/bin/claude-sidebar").unlink()
        opened()
        record("Go to" not in w.screen() and "waiting" not in w.screen(), "and when the sidebar is gone, so is the line, because the key does nothing then", w.screen())
        closed()
    finally:
        w.close()


def sessions(folder):
    """A new session from the menu."""
    w = World(folder)
    here = lambda: w.inner("list-clients", "-F", "#{session_name}|#{pane_current_path}")       # what is on the screen; "display -c" can describe another session than that
    count = lambda: len((w.inner("list-sessions") or "").splitlines())

    def named(name):
        w.press("C-a", "Space")
        w.sees("New session ...")
        w.press("Down", "Enter")
        asked = w.sees("Name the new session", "a group of tabs", "Enter create", "Esc cancel")
        if name:
            w.type(name)
        w.press("Enter")
        return asked

    try:
        record(named("webshop"), "New session asks for a name, and says what a session is", w.screen())
        record(w.sees("New Claude in shop", "Deep: Opus, extra high"), "then it offers the choices for a new Claude", w.screen())
        same("you are in the new session, in the folder you were in", here(), f"webshop|{w.shop}")
        w.press("4")
        w.sees("Name the new tab")
        w.type("cart")
        w.press("Enter")
        start = until(lambda: len(w.log("starts.log")) == 1 and w.log("starts.log")[0])
        same("Claude starts in its first tab, which gets the name; no empty tab is left", (start and start["args"], w.inner("list-windows", "-t", "=webshop:", "-F", "#{window_index}|#{window_name}|#{pane_id}")),
             (["--model", "sonnet", "--effort", "high", "-n", "cart"], f"1|cart|{start and start['pane']}"))
        w.tab("back")
        w.inner("switch-client", "-c", w.client(), "-t", "=work:")
        record(named("it's #(touch pwned) \"new\"; kill-server $HOME `x`"), "(an odd name)")
        record(w.sees("New Claude in shop"), "an odd name makes a session too", w.screen())
        same("with its words, and without the signs that tmux or a shell could take for a command", here(), f"its (touch pwned) new kill-server HOME x|{w.shop}")
        record(not list(w.folder.glob("**/pwned")) and w.inner("list-sessions"), "nothing in it is run")
        w.press("q")
        n = count()
        named("")
        record(w.sees("Without a name, no session was made.") and count() == n, "an empty name makes nothing, and says so", w.screen())
        named("  #;  ")
        record(w.sees("Without a name, no session was made.") and count() == n, "nor does a name of only such signs", w.screen())
        w.press("C-a", "Space", "Down", "Enter")
        w.sees("Name the new session")
        w.press("Escape")
        record(w.gone("Name the new session") and count() == n, "Esc at the question makes nothing", w.screen())
        named("webshop")
        record(w.sees("The session webshop was already there. You are in it now.") and here().startswith("webshop|") and count() == n, "a name that exists takes you there, and says so", (here(), w.screen()))
        record("New Claude in" not in w.screen(), "without offering a Claude", w.screen())
        time.sleep(4.2)
        named("v2.0: next")
        w.sees("New Claude in shop")
        w.press("q")
        dotted = here()
        record(dotted in (f"v2.0: next|{w.shop}", f"v2_0_ next|{w.shop}"), "a name can have a dot and a colon; tmux 3.4 writes them as _, tmux 3.8a keeps them", dotted)
        n = count()
        w.inner("switch-client", "-c", w.client(), "-t", "=work:")
        named("v2.0: next")
        record(w.sees("The session v2.0: next was already there.") and here() == dotted and count() == n, "and such a name is found again", (here(), w.screen()))
        named("a_b")
        w.sees("New Claude in shop")
        w.press("q")
        named("a.b")
        w.sees("New Claude in shop" if dotted.startswith("v2.0") else "The session a.b was already there.")
        right = f"{'a.b' if dotted.startswith('v2.0') else 'a_b'}|{w.shop}"
        same("where tmux keeps the dot, a.b is not taken for the session a_b", here(), right)
        w.press("q")
        w.inner("switch-client", "-c", w.client(), "-t", "=work:")
        w.gone("was already there")
        named("a.b")
        record(w.sees("The session a.b was already there.") and here() == right, "and a.b leads to the same session when you ask for it again", (here(), w.screen()))
        w.press("q")
        w.inner("switch-client", "-c", w.client(), "-t", "=work:")
        w.gone("was already there")
        named("100%done")
        w.sees("New Claude in shop")
        w.press("q")
        w.inner("switch-client", "-c", w.client(), "-t", "=work:")
        named("100%done")
        record(w.sees("The session 100%done was already there.") and here().startswith("100%done|"), "a % sign in a name is shown as it is, not as part of a date", (here(), w.screen()))
        w.inner("switch-client", "-c", w.client(), "-t", "=work:")
        w.gone("was already there")
        w.inner("new-session", "-d", "-s", "c_d")
        # A tmux in front of the real one that refuses to make a session, for a reason other than the name
        (w.home / "bin/tmux").write_text(f'#!/bin/sh\ncase "$*" in *"new-session -d -P"*) echo "create window failed: fork failed" >&2; exit 1;; esac\nexec {TMUX} "$@"\n')
        (w.home / "bin/tmux").chmod(0o755)
        named("c.d")
        record(w.sees("Could not make the session.") and here().startswith("work|"), "when tmux cannot make a session, it says so, and does not take you to one with a name like it", (here(), w.screen()))
        w.gone("Could not make the session.")
        # And one that makes the session, but whose answer is lost, as when tmux takes too long to give it
        (w.home / "bin/tmux").write_text(f'#!/bin/sh\ncase "$*" in *"new-session -d -P"*) {TMUX} "$@" > /dev/null 2>&1; exit 1;; esac\nexec {TMUX} "$@"\n')
        named("late")
        record(w.sees("The session late was already there. You are in it now.") and here().startswith("late|"), "when the session was made but tmux's answer was lost, you are taken there all the same", (here(), w.screen()))
        (w.home / "bin/tmux").unlink()
        w.inner("switch-client", "-c", w.client(), "-t", "=work:")
        w.gone("was already there")
        special = w.folder / "a #(touch pwned) folder;"
        special.mkdir()
        w.inner("new-window", "-n", "special", "-c", str(special).replace("#", "##")[:-1] + "\\;")
        until(lambda: here().endswith("folder;"))
        named("notes")
        w.sees("New Claude in a #(touch pwned) folder;")
        record(here() == f"notes|{special}" and not list(w.folder.glob("**/pwned")), "a folder named like a tmux command is only a folder", here())
    finally:
        w.close()


def questions(folder):
    """Closing and naming from the menu ask in a box, the same as the keys themselves and the sidebar."""
    w = World(folder)
    direct = (MENU.parent / "terminal-fixes/tmux.conf").read_text()
    program = (MENU / "claude-menu").read_text()
    texts = [re.search(rf'^{name} = "(.*)"$', program, re.M).group(1) for name in ("CLOSE_SPLIT", "CLOSE_TAB", "NAME_TAB")]
    record(all(f'-p "{text}"' in direct for text in texts), "in a small window, the menu and the keys of terminal-fixes use the same three questions", texts)
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_loader("menu", importlib.machinery.SourceFileLoader("menu", str(MENU / "claude-menu")))
    menu = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(menu)
    boxes = [(menu.NAMES[kind][0], menu.NAME_HIGH, f"name-box {kind}") for kind in ("tab", "session")] + [(menu.CLOSES[kind][0], menu.ASK_HIGH, f"close-box {kind}") for kind in ("split", "tab")]
    missing = [title for title, high, words in boxes if not re.search(re.escape(f"-w {menu.WIDE} -h {high} -T '#[fg={menu.TEXT},bold] {title} ' -E ") + ".*" + re.escape(f"claude-menu' {words} "), direct)]
    record(not missing and f"#{{client_width}} -ge {menu.WIDE} ]" in direct and f"#{{client_height}} -ge {menu.ASK_HIGH + 1} ]" in direct, "and otherwise the same boxes", missing)
    side = (ALL / "claude-sidebar/claude-sidebar").read_text()
    record(all(f'"{menu.NAMES[kind][0]}", "{kind}"' in side for kind in ("tab", "session", "new-session")) and f'"-w", "{menu.WIDE}", "-h", "{menu.NAME_HIGH}"' in side
           and f"cols < {menu.WIDE} or rows < {menu.ASK_HIGH + 1}" in side and f"#[fg={menu.TEXT},bold]" in side, "and so does the sidebar for a name")

    asked, menu.tmux, there = menu.tmux, lambda *args: "bound", []
    for menu.MAC in (True, False):
        there.append(sorted({key for line in menu.keys_lines() for key in ("Ctrl+Tab", "Alt+1 to 9") if key in line}))
    menu.tmux = asked
    same("the keys page leaves out Alt and a number on a Mac, where Ghostty does not send them", there, [["Ctrl+Tab"], ["Alt+1 to 9", "Ctrl+Tab"]])

    # A box is drawn again when its size changes, from the place where that signal arrives. A drawing that fails there must not come up
    # wherever the menu is at that moment: while it waits for tmux that could leave it waiting for ever.
    resized = ("import importlib.machinery, importlib.util, os, signal, sys, threading, time\nsys.dont_write_bytecode = True\n"
               "spec = importlib.util.spec_from_loader('menu', importlib.machinery.SourceFileLoader('menu', sys.argv[1]))\nmenu = importlib.util.module_from_spec(spec)\nspec.loader.exec_module(menu)\n"
               "drawn = []\ndef draw():\n    drawn.append(1)\n    if len(drawn) == 2:\n        raise OSError('the terminal has no size')\n    return []\n"
               "def later():\n    time.sleep(0.4)\n    os.kill(os.getpid(), signal.SIGWINCH)\n    time.sleep(0.4)\n    os.write(int(sys.argv[2]), b'k')\n"
               "threading.Thread(target=later, daemon=True).start()\nprint('key', next(menu.listen(draw)), len(drawn), flush=True)\n")
    import pty
    master, slave = pty.openpty()
    done = subprocess.run([sys.executable, "-c", resized, str(MENU / "claude-menu"), str(master)], stdin=slave, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, pass_fds=[master], timeout=20)
    os.close(master), os.close(slave)
    same("a box whose drawing fails when the window changes its size goes on, and reads the next key", (done.stdout.strip()[-7:], done.stderr.strip()[-200:]), ("key k 2", ""))

    def choose(key, pane=None):
        w.press("C-a", "Space", "Up", "Up", "Enter")
        w.sees("Close this tab")
        w.press(key)

    try:
        pane = w.tab("busy")
        pane_left = w.inner("split-window", "-P", "-F", "#{pane_id}", "-t", pane, "-c", str(w.shop))     # a split without a Claude, which you are in
        choose("x")
        record(w.sees("Close this split?", "in the tab busy", "No Claude in it", " y  close it", " n  keep it") and "(y/n)" not in w.screen(), "closing a split asks first, in a box that says what is in it", w.screen())
        w.press("n")
        w.gone("keep it")
        w.inner("set", "-p", "-t", pane, "@claude_state", "work")
        choose("x")
        record(w.sees("Close this split?", "keep it") and "still busy" not in w.screen(), "a busy Claude in the other split is not the one you close", w.screen())
        w.press("Enter")
        record(w.gone("keep it") and pane_left in w.inner("list-panes", "-a", "-F", "#{pane_id}"), "Enter closes nothing: only a clear y does", w.screen())
        choose("&")
        record(w.sees("Close this tab?", "A Claude in it is still busy", "keep it"), "but closing the tab warns about it", w.screen())
        same("in the colour that Needs you has", w.look("A Claude in it is still busy"), ("2;250;179;135", False))
        w.press("n")
        w.gone("keep it")
        w.inner("select-pane", "-t", pane)
        choose("x")
        record(w.sees("Close this split?", "The Claude in it is still busy", "keep it"), "and so does closing its own split", w.screen())
        w.press("y")
        record(until(lambda: pane not in (w.inner("list-panes", "-a", "-F", "#{pane_id}") or "")) and "busy" in "".join(w.tabs()), "y closes the split, and only that", w.tabs())
        choose(",")
        record(w.sees("Name this tab", " busy ", "Enter save", "Esc cancel"), "naming a tab asks in a box, with the name it has", w.screen())
        w.press("Escape")
        w.gone("Esc cancel")
        odd = f"C# #S #(touch {w.folder}/pwned)"
        choose(",")
        w.sees("Esc cancel")
        w.press("C-u")
        w.type(odd)
        w.press("Enter")
        until(lambda: "busy|" not in "".join(w.tabs()))
        time.sleep(0.5)
        record(any(line.startswith(odd + "|") for line in w.tabs()) and not (w.folder / "pwned").exists(), "a name with # typed there is kept as typed, and nothing is run", w.tabs())
        w.inner("rename-window", "-t", pane_left, "busy")
        choose("&")
        record(w.sees("Close this tab?", "keep it") and "still busy" not in w.screen(), "without a busy Claude it only asks", w.screen())
        w.press("y")
        record(until(lambda: "busy" not in "".join(w.tabs())), "and y closes the tab", w.tabs())
    finally:
        w.close()


def box(folder):
    """The boxes, opened with the keys of terminal-fixes: typing a name, clicking, and what they do."""
    keys = (ALL / "terminal-fixes/tmux.conf").read_text()
    w = World(folder, conf="set -g mouse on\nset -s extended-keys always\n" + keys)            # as terminal-tools sets it: programs then get Shift+Space and the like in a long form
    name = lambda: w.inner("display", "-p", "-t", "work:", "#{window_name}")
    field = lambda: next((" ".join(after.replace("\u2502", " ").split()) for line, after in zip(w.screen().splitlines(), w.screen().splitlines()[2:]) if "Name this tab" in line), None)

    def opened(clear=True):
        w.press("C-a", ",")
        good = w.sees("Name this tab", "Esc cancel")
        if clear:
            w.press("C-u")
        return good

    def closed():
        return w.gone("Esc cancel")

    try:
        record(opened(clear=False) and field() == "first" and "Name for this tab" not in w.screen(), "with Claude menu installed, the key that names a tab opens the box, with the name it has", w.screen())
        w.type(" one")
        w.press("Escape")
        record(closed() and name() == "first", "Esc closes it and changes nothing", (name(), w.screen()))
        w.outer("send-keys", "C-a", ",")
        time.sleep(0.05)
        w.outer("send-keys", "-l", "ly")                    # before the box can be there to look at
        until(lambda: field() == "firstly")
        w.press("Enter")
        record(closed() and until(lambda: name() == "firstly"), "what you type while it is still opening is not lost", (name(), w.screen()))
        opened()
        record(until(lambda: field() == "leave empty to keep the old name"), "Ctrl+U empties it, and it says what an empty name does", field())
        w.press("Enter")
        record(closed() and name() == "firstly", "an empty name keeps the old one", name())
        opened()
        w.type("fix the logn")
        w.press("Left", "i", "End", "Space", "x", "BSpace", "Home", "Right", "Right", "Right", "Space", "a", "l", "l", "DC", "Space", "End")
        same("arrows, Home, End, Backspace and Delete work", until(lambda: field() == "fix all the login") or field(), True)
        w.press("M-BSpace", "M-BSpace")
        same("Alt+Backspace takes a word away", until(lambda: field() == "fix all") or field(), True)
        w.outer("send-keys", "-H", *(f"{byte:02x}" for byte in b"B\x1b[32;2u\x1b[65;2u\x1b[27;2;67~"))        # Shift+Space and capitals, as some terminals send them
        w.press("Enter")
        closed()
        same("Shift+Space is a space", until(lambda: name() == "fix all B AC") or name(), True)
        long = "a long name that goes on well past the end of the field \u65e5\u672c\u8a9e caf\u00e9"
        opened()
        w.type(long)
        record(until(lambda: (field() or "").endswith("of the field \u65e5\u672c\u8a9e caf\u00e9")) and len({len(line.rstrip()) + sum(ord(c) > 0x3000 for c in line) for line in w.screen().splitlines() if "\u2502" in line}) == 1,
               "a long name moves along inside the field, and the frame stays whole", w.screen())
        w.press("Enter")
        closed()
        same("and is kept whole", until(lambda: name() == long) or name(), True)
        odd = f"C# #S #(touch {w.folder}/pwned) 50% it's \"x\";"
        opened()
        w.type(odd[:-1] + "\\;")            # the tmux that plays the terminal would keep a last semicolon for itself
        w.press("Enter")
        closed()
        same("a name with signs that tmux or a shell could take for a command is kept as typed", until(lambda: name() == odd) or name(), True)
        w.inner("rename-window", "-t", "work:", "a\\b $HOME")
        before = name()
        opened(clear=False)
        w.press("Enter")
        closed()
        time.sleep(0.3)
        same("Enter without a change changes nothing, also with a backslash in the name", name(), before)
        record(not (w.folder / "pwned").exists(), "nothing in a name is run")
        w.press("C-a", "N")
        w.sees("New Claude in shop")
        w.press("1")
        w.sees("Name the new tab")
        w.type("x")
        w.press("Escape")
        closed()
        time.sleep(0.5)
        record(not w.log("starts.log") and len(w.tabs()) == 1, "Esc at the name of a new Claude starts none", (w.log("starts.log"), w.tabs()))
        w.inner("new-session", "-d", "-s", "blog")
        w.press("C-a", "$")
        record(w.sees("Name this session", " work ", "Enter save"), "the key that names a session opens the same box", w.screen())
        w.press("C-u")
        w.type("blog")
        w.press("Enter")
        record(w.sees("Another session has that name.") and "Name this session" in w.screen() and w.inner("has-session", "-t", "=work") is not None, "with a name that is taken it says so, and stays open", w.screen())
        w.type(" #S")
        record(w.gone("Another session has that name."), "until you type on", w.screen())
        w.click("Enter save")
        record(closed() and until(lambda: "blog #S" in w.inner("list-sessions", "-F", "#{session_name}").splitlines()), "a click on Enter does what Enter does, and # is kept as typed", w.inner("list-sessions"))
        w.inner("rename-session", "-t", "=blog #S", "work")
        w.press("C-a", ",")
        w.sees("Esc cancel")
        w.click("Name this tab")
        record("Esc cancel" in w.screen(), "a click beside the answers does nothing", w.screen())
        w.click("Esc cancel")
        record(closed(), "a click on Esc closes it", w.screen())
        w.tab("cart", "--empty")
        w.press("C-a", "&")
        record(w.sees("Close this tab?", " cart ", "Its conversation stays saved"), "the key that closes a tab says that Claude's conversation stays", w.screen())
        w.click("keep it")
        record(w.gone("keep it") and len(w.tabs()) == 2, "a click on keep it keeps it", w.tabs())
        w.press("C-a", "x")
        record(w.sees("Close this split?", "Claude, in the tab cart"), "the key that closes a split names what is in it", w.screen())
        w.click("close it")
        record(w.gone("keep it") and until(lambda: len(w.tabs()) == 1), "and a click on close it closes it", w.tabs())
        w.press("C-a", "&")
        w.sees("keep it")
        w.press("y")
        record(until(lambda: w.inner("has-session", "-t", "=work") is None) and w.inner("has-session", "-t", "=blog") is not None, "closing the last tab of a session closes that session and no other", w.inner("list-sessions"))
        w.close()
        shutil.rmtree(w.home)
        w = World(folder, conf=keys)
        before = name()
        opened()
        w.inner("detach-client", "-t", w.client())
        record(until(lambda: not re.search(re.escape(str(w.home)) + ".*name-box", subprocess.run(["ps", "-Ao", "args"], capture_output=True, text=True).stdout)) and name() == before,
               "leaving tmux with the box open leaves nothing behind", name())
    finally:
        w.close()

    w = World(Path(folder, "small"), conf=keys, cols=44)
    try:
        w.press("C-a", ",")
        record(w.sees("Name for this tab: first"), "in a window too small for the box, the key asks at the bottom", w.screen())
        w.press("Escape")
        w.gone("Name for this tab")             # tmux 3.8a gives the question a key that comes 0.15 seconds after Esc
        w.press("C-a", "&")
        record(w.sees("Close this tab? (y/n)"), "and so does the key that closes a tab", w.screen())
        w.press("n")
        w.gone("(y/n)")
        w.press("C-a", "$")
        record(w.sees("Name for this session: work"), "and the one that names a session", w.screen())
        w.press("Escape")
        w.gone("Name for this session")
        w.press("C-a", "Space", "Up", "Up", "Enter")
        w.sees("Close this split")
        w.press("x")
        record(w.sees("Close this split? (y/n)"), "and the menu's own line", w.screen())
        w.press("n")
        w.gone("(y/n)")
        w.press("C-a", ",")
        w.sees("Name for this tab")
        w.press("C-u")
        w.type("cart")
        w.press("Enter")
        same("and that works too", until(lambda: name() == "cart") or name(), True)
        for start, question, answer in (("N", "Name for the tab (Enter for none):", "till"), ("Space", "Name for the session (a", "webshop")):
            w.press("C-a", start)
            w.sees("New Claude in shop" if start == "N" else "New session ...")
            w.press(*(["1"] if start == "N" else ["Down", "Enter"]))
            asked = w.sees(question)
            w.type(answer)
            w.press("Enter")
            record(asked and (until(lambda: any(s["args"][-2:] == ["-n", "till"] for s in w.log("starts.log"))) if start == "N" else w.sees("New Claude in shop") and "webshop" in w.inner("list-sessions")),
                   f"so does the question for a new {'Claude' if start == 'N' else 'session'}", (w.screen(), w.log("starts.log")))
    finally:
        w.close()


def page(folder):
    """The keys page with everything on it, in a window as on a laptop and in a low one."""
    everything = ("After Ctrl-a", "Space  the menu", "in it, New session ... makes a new group of tabs", "u  go to who is up next", "?  this page", "Tabs, as in a browser", "Ctrl+Shift+T  new tab", "Ctrl+Tab  next tab",
                  *([] if sys.platform == "darwin" else ["Alt+1 to 9    tab by number"]), "In the sidebar, after a", "s new session", "Inside a Claude", "With the mouse", LINK + " opens a link.")
    for rows, framed in ((47, True), (30, False)):
        w = World(Path(folder, str(rows)), extras=True, rows=rows, cols=150, conf=BROWSER_KEYS)
        try:
            w.press("C-a", "?")
            record(w.sees(*everything), f"at {rows} lines the whole page fits, with the browser keys when the sidebar has bound them", w.screen())
            same(f"{'with' if framed else 'and without'} its frame", "(any key closes)" in w.screen(), framed)
            if framed:
                list_keys = subprocess.run([sys.executable, str(ALL / "claude-sidebar/claude-sidebar"), "--help"], capture_output=True, text=True).stdout
                known = set(re.findall(r"^  ([A-Za-z]) {8,}", list_keys.split("In the sidebar:")[1], re.M)) - {"u"}         # that one stands above, after the prefix
                page_ = w.screen().split("In the sidebar, after a")[-1].split("Tabs, as in a browser")[0]
                same("the sidebar's keys on it are the letters that the sidebar itself lists", set(re.findall(r"(?:^\W*|  )([A-Za-z]) \w", page_, re.M)), known)
                # The words in short on this page, and what the help of the sidebar has to say of that key
                means = {"n": ("next who needs you", "next Claude that needs you"), "d": ("changes", "the changes in its files"), "x": ("done with it", "done with it"), "t": ("your note", "a note for yourself"),
                         "r": ("name", "rename its tab"), "v": ("next view", "the next view"), "f": ("whole window", "the whole window"), "c": ("new Claude", "start a new Claude"), "s": ("new session", "make a new session"),
                         "X": ("close", "close it")}
                there = {key: next((text for text in re.findall(rf"^  {key} {{8,}}(.*)", list_keys, re.M)), "") for key in means}
                same("and each means there what the page says", [key for key, (short, long) in means.items() if not re.search(rf"(^\W*|  ){key} {short}(  |\W*$)", page_, re.M) or long not in there[key]], [])
            w.press("q")
        finally:
            w.close()


def narrow(folder):
    """A window that is half of the screen: the page does not fit, and pressing the key must not do nothing."""
    w = World(folder, rows=40, cols=70)
    try:
        w.press("C-a", "?")
        record(w.sees("The window is too small for the keys page."), "in a narrow window the key for the keys page says that it does not fit", w.screen())
    finally:
        w.close()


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
    record(all(f" {key} " in loaded.stdout for key in ("Space", "N", "v", "h", "b", "u", "a", "c", "x", "&", ",")) and "claude-menu' keys" in loaded.stdout and "claude-menu' show" in loaded.stdout,
           "tmux loads the file with all four improvements, and every key is bound", loaded.stdout[-1500:] + loaded.stderr)
    for which in ("claude-comeback", "terminal-fixes", "claude-sidebar", "claude-menu"):
        run(which, "uninstall")
    same("after uninstalling, your file is exactly as before", contents(place), mine)
    place, run = home("own-key", {".tmux.conf": "bind N next-window\n" + mine[".tmux.conf"]})
    said = run("claude-menu", "--dry-run").stdout
    record("already has 'bind N next-window'" in said and "a new Claude" in said, "a key of your own that the menu takes over is pointed out", said)
    place, run = home("own-help", {".tmux.conf": "bind-key -N 'my list' '?' list-keys\n" + mine[".tmux.conf"]})
    said = run("claude-menu", "--dry-run").stdout
    record("that key is used for the keys page" in said, "also when it is the ? key", said)
    place, run = home("config-outside", {})
    real = {"tmux/tmux.conf": "set -g mouse on\n", "ghostty/config.ghostty": "font-size = 14\n"}
    for name, text in real.items():
        Path(folder, "real-config", name).parent.mkdir(parents=True)
        Path(folder, "real-config", name).write_text(text)
    run("claude-menu", XDG_CONFIG_HOME=folder + "/real-config")
    now = contents(place)
    run("claude-menu", "uninstall", XDG_CONFIG_HOME=folder + "/real-config")
    same("in a trial with another home folder, the settings outside it that an inherited variable names stay as they are", (contents(Path(folder, "real-config")), ".tmux.conf" in now, contents(place)), (real, True, {}))
    place, run = home("empty", {})
    run("claude-menu")
    run("claude-menu", "uninstall")
    same("in an empty home it leaves nothing behind", contents(place), {})


if __name__ == "__main__":
    groups, chosen = (menus, extras, up_next, sessions, questions, box, page, narrow, installer), sys.argv[1:]
    names = [test.__name__ for test in groups]
    unknown = [name for name in chosen if name not in names]
    if unknown:                                     # a misspelled name would check nothing, and look as if all is well
        print(f"There is no group called {', '.join(unknown)}. The groups are: {', '.join(names)}")
        sys.exit(2)
    for test in groups:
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
                    for place in ("", "small", "low", "47", "30"):
                        subprocess.run([TMUX, "-L", server, "kill-server"], env={**os.environ, "TMUX_TMPDIR": os.path.join(os.path.realpath(folder), place)}, capture_output=True)
    print(f"\n{sum(RESULTS)} passed, {len(RESULTS) - sum(RESULTS)} failed")
    sys.exit(0 if all(RESULTS) else 1)
