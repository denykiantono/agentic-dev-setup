#!/usr/bin/env python3
"""Checks for the Claude sidebar. They need only Python 3.9 and tmux, on Linux or macOS.

  python3 run.py              run everything
  python3 run.py map install  run only these groups

Nothing of yours is touched: everything happens in a temporary home folder, on tmux
servers of its own. The sidebar is put there by the real installer, so that is tested too.
Claude and Ghostty are simulated: events are sent by hand and another tmux plays the terminal.
"""
import json, os, re, shlex, shutil, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent
PLACES = ["/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"]
TMUX = shutil.which("tmux") or shutil.which("tmux", path=os.pathsep.join(PLACES))
SLEEP = "exec sleep 600"
PRINTING = threading.Lock()
BLUE, WHITE, PEACH = "137;180;250", "239;241;245", "250;179;135"
CARD = {"needs": "104;66;52", "work": "56;45;82", "done": "36;70;58", "turn": "33;60;66"}       # at the left; it fades to grey
LEAD, HIDE = "\x01", "\x1b[115;6u"           # Ctrl-a, and what Ghostty sends for Ctrl+Shift+S


def until(test, wait=10):
    end = time.monotonic() + wait
    while True:
        try:
            if test():
                return True
        except Exception:
            pass                            # for example, a session that is just being closed
        if time.monotonic() > end:
            return False
        time.sleep(0.04)


def link_tmux_files(home):
    """A tmux unpacked in ~/.local/opt, without a package manager, looks for its files through $HOME."""
    if (Path.home() / ".local/opt").is_dir():
        (home / ".local").mkdir(exist_ok=True)
        (home / ".local/opt").symlink_to(Path.home() / ".local/opt")


def make_home(folder):
    """A new home folder with the sidebar installed in it, and the environment that goes with it."""
    home = Path(folder)
    (home / "bin").mkdir(parents=True)
    (home / "work/folder").mkdir(parents=True)
    (home / ".tmux.conf").write_text((HERE / "tmux.conf").read_text())
    (home / ".profile").write_text('PATH="$HOME/bin:$PATH"\n')      # new tabs start a login shell, which may reset PATH
    (home / "bin/claude").write_text('#!/bin/sh\n[ "$1" = --version ] && { echo "9.9.9 (stub)"; exit; }\necho "STUB in $(basename "$PWD")"\nexec sleep 600\n')
    (home / "bin/claude").chmod(0o755)
    link_tmux_files(home)
    env = {"HOME": folder, "TMUX_TMPDIR": os.path.dirname(folder), "USER": os.environ.get("USER", "test"), "SHELL": "/bin/sh", "TERM": "xterm-256color",
           "LANG": os.environ.get("LANG") or "en_US.UTF-8",
           "PATH": os.pathsep.join([str(home / "bin"), str(home / ".local/bin"), os.path.dirname(TMUX), "/usr/bin", "/bin", "/usr/sbin", "/sbin"])}
    done = subprocess.run([sys.executable, str(TOOL / "install.py")], env=env, capture_output=True, text=True)
    if done.returncode:
        sys.exit("The installer failed in an empty home folder:\n" + done.stdout + done.stderr)
    if os.path.dirname(TMUX) not in PLACES:
        (home / ".local/bin/tmux").symlink_to(TMUX)
    return env


def ghostty_terminfo(home):
    """Ghostty's description of itself, or a close stand-in where it is not installed."""
    for place in ("/snap/ghostty/current/share/terminfo", "/Applications/Ghostty.app/Contents/Resources/terminfo", "/usr/share/terminfo"):
        if any(os.path.exists(f"{place}/{sub}/xterm-ghostty") for sub in ("x", "78")):
            return place
    source = Path(home, "ghostty.terminfo")
    source.write_text("xterm-ghostty|stand-in for Ghostty,\n\tTc,\n\tuse=xterm-256color,\n")
    subprocess.run(["tic", "-x", "-o", f"{home}/terminfo", str(source)], check=True, capture_output=True)
    return f"{home}/terminfo"


class Window:
    """A simulated Ghostty window: your tmux ("inner"), the sidebar's frame, and the terminal itself ("term")."""

    def __init__(self, group, view="map"):
        self.group, self.lines, self.failed, self.passed = group, [], 0, 0
        self.names = {"inner": group + "-inner", "frame": group + "-frame", "term": group + "-term"}
        self.env = dict(ENV, CLAUDE_SIDEBAR_SERVER=self.names["inner"], CLAUDE_SIDEBAR_OUTER=self.names["frame"], CLAUDE_SIDEBAR_VIEW=view)
        self.home, self.program = Path(ENV["HOME"]), ENV["HOME"] + "/.local/bin/claude-sidebar"

    def tmux(self, server, *args):
        done = subprocess.run([TMUX, "-u", "-L", self.names[server], *map(str, args)], env=self.env, capture_output=True, text=True, timeout=15)
        return done.stdout.rstrip("\n") if done.returncode == 0 else None

    def inner(self, *args): return self.tmux("inner", *args)
    def frame(self, *args): return self.tmux("frame", *args)
    def term(self, *args): return self.tmux("term", *args)

    def close(self):
        for server in self.names:
            self.tmux(server, "kill-server")

    # ---- set up

    def session(self, name, *tabs, run=SLEEP, folder=None):
        """A session with these tabs. The first one on a server also loads the installed tmux.conf."""
        first = ["-f", self.home / ".tmux.conf"] if self.inner("list-sessions") is None else []
        self.inner(*first, "new-session", "-d", "-s", name, "-n", tabs[0], "-x", 120, "-y", 40, "-c", folder or self.home, run)
        for tab in tabs[1:]:
            self.inner("new-window", "-d", "-t", name + ":", "-n", tab, run)

    def claude(self, pane, state, title=None, ago=0, why="", task="", said="", seen=False):
        since = int(time.time()) - ago
        values = {"why": why, "task": task, "said": said, "pid": os.getpid(), "since": since, "seen": since if seen else "", "state": state}
        args = []
        for key, value in values.items():
            args += ["set", "-p", "-t", pane, "@claude_" + key, value, ";"]
        self.inner(*args[:-1])
        if title:
            self.inner("select-pane", "-t", pane, "-T", "✳ " + title)

    def start(self, command, cols=160, rows=60, unset=(), **env):
        """Run a command in the simulated terminal, the way Ghostty would."""
        unset = "".join(f"-u {name} " for name in ("TMUX", "TMUX_PANE", *unset))
        extra = " ".join(f"{k}={shlex.quote(v)}" for k, v in env.items())
        command = f"env {unset}TERM=xterm-ghostty TERMINFO={shlex.quote(TERMINFO)} {extra} {command}"
        if self.term("list-sessions") is None:
            self.term("-f", "/dev/null", "new-session", "-d", "-s", "term", "-x", cols, "-y", rows, SLEEP)
            self.term("set", "-g", "remain-on-exit", "on")
            self.term("set", "-g", "status", "off")
            self.term("set", "-s", "set-clipboard", "on")
        self.term("respawn-pane", "-k", "-t", "term", command)

    def open(self, at=None, **size):
        self.start(self.program + " open", **size)
        until(lambda: "Urgent" in self.left() and self.client())
        if at:
            self.inner("switch-client", "-c", self.client(), "-t", at)
            until(lambda: self.at().startswith(at))

    # ---- look

    def screen(self, colours=False):
        return self.term("capture-pane", "-p", *(["-e"] if colours else []), "-t", "term") or ""

    def left(self):
        return "\n".join(line.split("│")[0] for line in self.screen().splitlines())

    def coloured(self, text, colour):
        """Whether a sidebar line with this text has this background."""
        lines = [line.split("│")[0] for line in self.screen(True).splitlines()]
        return any(text in plain(line) and f"48;2;{colour}" in line for line in lines)

    def selected(self):
        """Every selected line, because a tab and its Claude are selected together."""
        return "\n".join(plain(line).split("│")[0] for line in self.screen(True).splitlines() if f"48;2;{WHITE}" in line)

    def white(self):
        """Only the selected text itself: tabs without a Claude share a line."""
        text, on = "", False
        for codes, words in re.findall(r"\x1b\[([0-9;]*)m|([^\x1b]+)", self.screen(True)):
            if words:
                text += words if on else ""
            elif "48;2;" in codes or codes[:1] in ("", "0") or codes == "49":
                on = "48;2;" + WHITE in codes
        return text

    def here(self, tab):
        """Whether the tab or card with this text is the one that says "here", in blue."""
        lines = self.left().split("\n")
        for i, line in enumerate(lines):
            if re.search(r"\bhere *$", line) and self.coloured("here", BLUE):
                while i and lines[i - 1].startswith(" ▌"):
                    i -= 1
                return tab in "\n".join(lines[i:]).split("▀")[0] if line.startswith(" ▌") else tab in line
        return False

    def heading(self, name):
        """Whether Urgent is open and has a group with this heading."""
        return bool(re.search(f"^ {name} *$", self.left(), re.M))

    def word(self, tab):
        """The status that the line of this tab says."""
        line = next((line for line in self.left().split("\n") if re.search(r"^ [▌ ] " + re.escape(tab) + r"\b", line)), "")
        return next((word for word in ("Needs you", "Finished", "Your turn", "Working", "Idle") if word in line), line)

    def client(self): return (self.inner("list-clients", "-F", "#{client_name}") or "").split("\n")[0]
    def at(self): return self.inner("list-clients", "-F", "#{session_name}:#{window_name}.#{pane_index}") or ""
    def has(self, session): return session in (self.inner("list-sessions", "-F", "#{session_name}") or "").split("\n")
    def tabs(self, session): return (self.inner("list-windows", "-t", session, "-F", "#{window_name}") or "").split("\n")
    def state(self, pane): return self.inner("display", "-p", "-t", pane, "#{@claude_state}")
    def in_sidebar(self): return self.frame("display", "-p", "#{pane_index}") == "0"
    def width(self): return int(self.frame("display", "-p", "-t", ":.0", "#{pane_width}"))
    def hidden(self): return self.frame("display", "-p", "#{window_zoomed_flag}") == "1"
    def focused(self): return "focused" in self.frame("list-clients", "-F", "#{client_flags}")

    # ---- do

    def type(self, text): self.term("send-keys", "-t", "term", "-l", text)

    def keyboard(self):
        """Move the keyboard to the sidebar, and wait until it is really there before typing on."""
        until(lambda: "Enter open" not in self.left())      # it may still show the keys from last time
        self.type(LEAD)
        self.type("a")
        until(lambda: self.in_sidebar() and "Enter open" in self.left() and self.selected())

    def back(self):
        self.type("\x1b")
        until(lambda: not self.in_sidebar())
        time.sleep(0.05)            # nobody presses Esc and Ctrl-a 5 ms apart

    def go_to(self, text):
        for _ in range(40):
            if re.search(text, self.selected()):
                return
            self.type("j")
            time.sleep(0.08)
        self.record(False, f"could not select {text}")

    def click(self, text, button=0, wait=0.35):
        """tmux drops a press with another button within 0.3 s of the last, which is faster than a person."""
        time.sleep(wait)
        until(lambda: text in self.left())
        row, line = next(((i, line) for i, line in enumerate(self.left().split("\n"), 1) if text in line), (0, text))
        column = line.index(text) + 2       # on the text itself, because several tabs can share a line
        self.type(f"\x1b[<{button};{column};{row}M")
        self.type(f"\x1b[<{button};{column};{row}m")

    def ask_to_close(self):
        self.type("x")
        until(lambda: "Close " in self.left())

    # ---- report

    def record(self, good, label, detail=""):
        self.passed, self.failed = self.passed + bool(good), self.failed + (not good)
        self.lines.append(("ok    " if good else "FAIL  ") + label)
        if not good:
            self.lines.append("      " + (detail or "\n      ".join(line for line in self.screen().splitlines() if line.strip())[:4000]))

    def check(self, label, test, wait=10):
        self.record(until(test, wait), label)

    def same(self, label, got, want):
        self.record(got == want, label, f"got  {got!r}\n      want {want!r}")


# A made-up working day: 4 sessions, 10 tabs and 6 Claudes, for the checks and for pictures.
DAY = {"webshop": ["checkout", "orders", "server", "logs"], "travel-app": ["map", "search"], "notes": ["trips"], "home-lab": ["backup", "zsh", "dns"]}
CLAUDES = [
    ("webshop:checkout", "needs", 260, "Fix the total in the checkout",
     "the total in the checkout is wrong when somebody uses a discount code and a gift card together, find out why and fix it",
     "Should the discount be taken off before the gift card is used, or after it, as it is today?", ""),
    ("webshop:orders", "work", 720, "Refund mails arrive twice",
     "Read ~/Documents/projects/webshop/docs/incidents/refund-mails.md and find out why some customers get the refund mail twice", "", ""),
    ("travel-app:map", "done", 130, "Show train delays on the map",
     "show delayed trains in another colour on the map, with the number of minutes, and update it every thirty seconds", "",
     "Delayed trains are now red on the map, with the minutes next to them. I tested it with yesterday's data and all checks pass."),
    ("travel-app:search", "work", 65, "Let people search by station name",
     "people should be able to search by the name of a station, also with a typing mistake, and see the nearest five results", "", ""),
    ("notes:trips", "turn", 3700, "Packing list for a winter trip in Norway",
     "make a packing list for a week in the north of Norway in February, with a hut without electricity for two of the nights", "",
     "Here is the list, sorted by bag. Three things depend on you: do you ski, do you bring a camera, and who carries the stove?"),
    ("home-lab:backup", "idle", 90000, "Nightly photo backup",
     "check that the backup of the photos really runs every night and tell me how I can restore a single folder from last month", "",
     "The backup ran every night this month. To restore one folder, use the command at the end of the guide."),
]


def example(w, turn_is_idle=False):
    """Fill a window's tmux with the made-up day. Versions before "Your turn" called a finished one that was looked at idle."""
    for name, tabs in DAY.items():
        w.session(name, *tabs)
    for tab, state, ago, title, task, why, said in CLAUDES:
        seen = state == "turn"
        w.claude(tab + ".1", "idle" if seen and turn_is_idle else "done" if seen else state, title, ago, why, task, said, seen=seen)


def plain(text):
    return re.sub(r"\x1b\[[0-9;:]*m", "", text)


# ------------------------------------------------------------------ the groups

def hooks(w):
    """What each Claude Code event does to the status."""
    w.session("a", "one", "two")
    one, two = w.inner("list-panes", "-s", "-t", "a", "-F", "#{pane_id}").split()
    server = w.inner("display", "-p", "#{socket_path}") + ",1,0"
    settings = json.loads((w.home / ".claude/settings.json").read_text())

    def fire(pane, event, name=None, **more):
        """Send an event in the way the installed settings tell Claude to."""
        if name:
            event = dict(more, hook_event_name=name)
            call = settings["hooks"][name][0]["hooks"][0]
        else:
            call = settings["hooks"]["Stop"][0]["hooks"][0]
        return subprocess.run([call["command"], *call["args"]], input=event if isinstance(event, str) else json.dumps(event), text=True,
                              capture_output=True, env=dict(w.env, TMUX=server, TMUX_PANE=pane))

    def after(label, want, name, **more):
        fire(one, None, name, **more)
        w.same(label, w.inner("display", "-p", "-t", one, "#{@claude_state}|#{@claude_why}"), want)

    note = lambda key: w.inner("display", "-p", "-t", one, "#{@claude_" + key + "}")
    after("a new session is idle", "idle|", "SessionStart", source="startup")
    after("a message sets Working", "work|", "UserPromptSubmit")
    after("a permission request sets Needs you, with unsafe characters removed", "needs|Bash: Build the page,", "PermissionRequest",
          tool_name="Bash", tool_input={"command": "npm run build; echo #{x}", "description": "Build the page;"})
    after("a subagent finishing does not hide the request", "needs|Bash: Build the page,", "PostToolBatch", agent_id="sub1")
    after("a late notification keeps the reason", "needs|Bash: Build the page,", "Notification", notification_type="permission_prompt", message="x")
    after("tools finishing clears the request", "work|", "PostToolBatch")
    after("a background subagent still counts as working", "work|1 in background", "Stop", background_tasks=[{"type": "subagent"}])
    after("a dev server does not count as working", "done|1 still running in shell", "Stop", background_tasks=[{"type": "shell"}])
    after("an API error needs you", "needs|stopped: rate limit", "StopFailure", error="rate_limit")
    after("stopping it yourself", "done|you stopped it", "Interrupt", source="user", reason="stop")
    after("compaction changes nothing", "done|you stopped it", "SessionStart", source="compact")
    fire(one, None, "UserPromptSubmit", prompt="Please **fix** the [build](http://x) now")
    fire(one, None, "UserPromptSubmit", prompt="<task-notification>x")
    w.same("your last request is remembered, internal messages are not", note("task"), "Please fix the build now")
    fire(one, None, "Stop", last_assistant_message="## Done\n\n**All** checks pass.\n\n| a | b |\n|---|---|\n```\ncode\n```\nNext: ship `it`.")
    w.same("the answer is remembered as plain text", note("said"), "Done All checks pass. Next: ship it.")
    after("the actual question is shown", "needs|Tea or coffee?", "PermissionRequest", tool_name="AskUserQuestion", tool_input={"questions": [{"question": "Tea or coffee?"}]})
    bad = fire(one, "not json")
    w.same("bad input is ignored without a word", (note("state"), bad.stdout + bad.stderr, bad.returncode), ("needs", "", 0))
    w.same("the hook prints nothing", (lambda r: r.stdout + r.stderr)(fire(one, None, "UserPromptSubmit")), "")
    w.same("it remembers which process is Claude", note("pid"), str(os.getpid()))
    fire(two, None, "UserPromptSubmit")
    fire(two, None, "SessionEnd")
    w.same("closing Claude clears everything", w.inner("display", "-p", "-t", two, "#{@claude_state}|#{@claude_pid}"), "|")
    # a Claude started by another Claude must not change the status; looked up with /proc and with ps
    (w.home / "as").mkdir()
    (w.home / "as/claude").symlink_to(shutil.which("bash"))
    call = f"{shlex.quote(w.program)} hook; true"
    for way in ("", "1"):
        env = dict(w.env, TMUX=server, TMUX_PANE=two, CLAUDE_SIDEBAR_PS=way)
        event, how = json.dumps({"hook_event_name": "UserPromptSubmit"}), "as on a Mac" if way else "as on this system"
        subprocess.run([str(w.home / "as/claude"), "-c", f"bash -c {shlex.quote(call)}; true"], input=event, text=True, env=env)
        w.same(f"a Claude inside a Claude is ignored, {how}", w.state(two), "")
        subprocess.run(["bash", "-c", call], input=event, text=True, env=env)
        w.same(f"a normal one is not, {how}", w.state(two), "work")
        fire(two, None, "SessionEnd")


def map_(w):
    """The Map view, and the mouse."""
    w.session("client-app", "dev", "cmd")
    w.session("writing", "main", "ai-notes")
    w.session("remote", "zsh")
    w.inner("split-window", "-t", "writing:main", SLEEP)
    w.claude("writing:main.1", "done", "Blog outline", 3700)
    w.claude("writing:main.2", "work", "Website tracker page", 5)
    w.claude("writing:ai-notes.1", "done", "Research notes", 2400)
    w.inner("resize-pane", "-Z", "-t", "writing:main.1")
    w.open("client-app", rows=50)
    want = ["client-app", "1 dev", "2 cmd", "remote", "1 zsh", "writing", "1 main", "Blog outline", "Website tracker", "Research notes", "2 ai-notes"]
    order = lambda: re.findall("|".join(want), w.left())
    zoomed = lambda: w.at() + " " + w.inner("list-clients", "-F", "#{window_zoomed_flag}")
    w.check("lists every session, its tabs and the Claudes in them", lambda: order() == want)
    w.claude("writing:main.2", "needs", ago=130, why="Bash: Build the page")
    w.check("a waiting Claude shows its reason", lambda: "Bash: Build the page" in w.left())
    w.check("the summary counts who is waiting", lambda: "Needs 1" in "".join(w.left().split("\n")[:2]))
    w.check("nothing moves when a status changes", lambda: order() == want)
    w.click("Website tracker")
    w.check("clicking a Claude opens its exact pane, still zoomed", lambda: zoomed() == "writing:main.2 1")
    w.click("2 ai-notes")
    w.check("clicking a tab opens it", lambda: zoomed() == "writing:ai-notes.1 0")
    w.click("2 cmd")
    w.check("clicking a tab without Claude opens it", lambda: zoomed() == "client-app:cmd.1 0")
    w.check("the tab you are in is blue and says here", lambda: w.coloured("2 cmd", BLUE) and len(re.findall(r"  here +$", w.left(), re.M)) == 1)
    w.click("remote")
    w.check("clicking a session opens it", lambda: w.at() == "remote:zsh.1")
    w.check("the keyboard is back in tmux", lambda: not w.in_sidebar())
    w.click("Urgent")
    w.check("clicking Urgent shows the Urgent view", lambda: w.heading("Needs you"))
    w.click("Urgent")
    w.check("clicking it again returns to the Map", lambda: "2 cmd" in w.left())
    w.term("resize-window", "-t", "term", "-x", 160, "-y", 9)
    w.check("a short window says there is more", lambda: "more, scroll down" in w.left())
    for _ in range(8):
        w.type("\x1b[<65;8;4M")
    w.check("scrolling reaches the last row", lambda: "Research notes" in w.left() and "scroll down" not in w.left())
    w.check("the summary stays visible while scrolled", lambda: "Needs 1" in "".join(w.left().split("\n")[:2]))
    w.click("Research notes")
    w.check("clicks still match after scrolling", lambda: w.at() == "writing:ai-notes.1")
    w.term("resize-window", "-t", "term", "-x", 160, "-y", 50)
    old = w.frame("display", "-p", "-t", ":.0", "#{pane_pid}")
    subprocess.run([w.program, "reload"], env=w.env)
    w.check("claude-sidebar reload restarts the list in place",
            lambda: w.frame("display", "-p", "-t", ":.0", "#{pane_pid}") != old and "1 dev" in w.left() and w.width() == 34)
    w.click("1 dev")
    w.check("and it works as before", lambda: w.at() == "client-app:dev.1" and not w.in_sidebar())


def manage(w):
    """Keyboard control, closing, renaming and new sessions."""
    w.session("alpha", "main", "notes", "research")
    w.session("beta", "dev", "cmd")
    for name in ("gamma", "old"):
        w.session(name, "zsh")
    w.session("start", "home")
    w.inner("split-window", "-t", "alpha:main", SLEEP)
    w.claude("alpha:main.1", "needs", "Website tracker", 130, "Bash: Build the page")
    w.claude("alpha:main.2", "work", "Other work", 5)
    w.claude("alpha:research.1", "done", "Research notes", 2400)
    w.claude("beta:dev.1", "done", "Beta task", 60)
    w.claude("old:zsh.1", "idle", "Old chat")
    w.open("start")
    w.check("statuses are written out in words", lambda: all(word in w.left() for word in ("Needs you", "Working", "Finished", "Idle")))
    w.check("Needs you stands out with a filled label", lambda: w.coloured("Needs you", PEACH))
    w.check("each status has its own card colour", lambda: w.coloured("Website tracker", CARD["needs"]) and w.coloured("Other work", CARD["work"])
            and w.coloured("Research notes", CARD["done"]) and not any(w.coloured("Old chat", c) for c in CARD.values()))
    w.check("the hint names your own tmux prefix", lambda: "Ctrl-a a use the keyboard" in w.left())
    w.keyboard()
    w.check("prefix, a moves the keyboard in, on whoever needs you", lambda: w.in_sidebar() and "Website tracker" in w.selected())
    w.type("\r")
    w.check("Enter opens it and returns the keyboard", lambda: w.at() == "alpha:main.1" and not w.in_sidebar())
    w.keyboard()
    w.type("\t")
    until(lambda: "beta" in w.selected())
    w.type("\x1b[B")
    w.check("Tab and the arrow keys move the selection", lambda: "1 dev" in w.selected())
    w.type("\x1b")
    w.check("Esc goes back without changing anything", lambda: w.at() == "alpha:main.1" and not w.in_sidebar() and not w.selected())
    w.check("a finished Claude you have not opened stays Finished", lambda: w.state("beta:dev.1") == "done")
    w.keyboard()
    w.go_to("Beta task")
    w.type("\r")
    w.check("opening it marks it as looked at", lambda: w.at() == "beta:dev.1" and w.word("1 dev") == "Your turn" and w.state("beta:dev.1") == "done")
    w.check("and leaves the others alone", lambda: w.word("3 research") == "Finished")
    panes = lambda: len(w.inner("list-panes", "-a").split("\n"))
    before = panes()
    w.keyboard()
    w.go_to("^ old")
    w.ask_to_close()
    w.check("x asks before closing", lambda: "Close old?" in w.left() and w.has("old"))
    w.type("n")
    w.check("n keeps it", lambda: "Close old" not in w.left() and w.has("old"))
    for key in ("j", "\r", "\x1b", " ", "X"):
        w.ask_to_close()
        w.type(key)
        until(lambda: "Close " not in w.left())
        if not w.in_sidebar():
            w.keyboard()
        w.go_to("^ old")
    w.same("any key other than y closes nothing", panes(), before)
    w.ask_to_close()
    w.type("y")
    w.check("y closes that session and nothing else", lambda: not w.has("old") and panes() == before - 1)
    w.check("the keyboard stays in the sidebar for the next one", w.in_sidebar)
    w.back()
    w.keyboard()
    w.go_to("^ alpha")
    w.ask_to_close()
    w.check("closing warns when a Claude is busy", lambda: "2 Claudes still busy" in w.left())
    w.type("n")
    w.back()
    w.click("2 cmd", 2)
    w.check("right-click on a tab asks too", lambda: "Close cmd?" in w.left())
    w.click("n  keep it")
    w.check("clicking keep it keeps it", lambda: "Close cmd" not in w.left() and "cmd" in w.tabs("beta") and not w.in_sidebar())
    w.click("2 cmd", 2)
    until(lambda: "Close cmd?" in w.left())
    w.click("y  close it")
    w.check("clicking close it closes only that tab", lambda: w.tabs("beta") == ["dev"] and not w.in_sidebar())
    w.keyboard()
    w.go_to("Other work")
    w.ask_to_close()
    w.type("y")
    w.check("closing one Claude leaves its neighbour in the same tab", lambda: w.inner("list-panes", "-t", "alpha:main", "-F", "#{pane_title}") == "✳ Website tracker")
    w.back()
    w.keyboard()
    w.go_to("^ beta")
    w.ask_to_close()
    w.type("y")
    w.check("closing the session you are in moves you to another one first", lambda: not w.has("beta") and w.at() and w.frame("list-sessions"))
    w.back()
    w.keyboard()
    w.go_to("^ gamma")
    w.type("r")
    w.check("r asks for a new name", lambda: re.search("Rename session: *gamma", w.screen()))
    w.type("\x15")
    w.type("it's \"new\"")
    w.type("\r")
    w.check("and renames the session, quotes included", lambda: w.has("it's \"new\""))
    w.keyboard()
    w.type("n")
    w.check("n asks for a session name", lambda: "New session name:" in w.screen())
    w.type("fresh")
    w.type("\r")
    w.check("and opens the new session", lambda: w.at().startswith("fresh:"))
    w.type(HIDE)
    until(w.hidden)
    w.keyboard()
    w.check("the keyboard shortcut brings a hidden sidebar back", lambda: not w.hidden() and w.width() == 34 and w.in_sidebar())
    w.back()
    for name in ("alpha", "start", "it's \"new\""):
        w.inner("kill-session", "-t", "=" + name)
    until(lambda: "alpha" not in w.left())
    w.keyboard()
    w.type("\t")
    w.type("x")
    w.check("it refuses to close your only session", lambda: "This is your only session" in w.left() and w.has("fresh"))
    w.back()
    # the short command, typed inside plain tmux
    w.type(LEAD)
    w.type("d")
    until(lambda: w.frame("list-sessions") is None)
    w.inner("new-window", "-t", "fresh:", "-n", "shell", "bash --norc")
    w.start(f"{shlex.quote(TMUX)} -L {w.names['inner']} attach -t fresh")
    until(w.client)
    w.inner("send-keys", "-t", "fresh:shell", w.program, "Enter")
    w.check("typing claude-sidebar inside tmux opens the full view", lambda: "Urgent" in w.left() and w.at().startswith("fresh:shell"))
    w.inner("send-keys", "-t", "fresh:shell", "clear; " + w.program, "Enter")
    w.check("typing it again just points to the sidebar", lambda: "already open on the left" in w.screen() and len(w.frame("list-sessions").split("\n")) == 1)


def cards(w):
    """What the cards say, where you are, and reading an answer."""
    w.session("alpha", "home", "one", "two", "three", folder=w.home / "work/folder")
    w.session("beta", "dev")
    w.claude("alpha:one.1", "work", "Invoices", 200, task="tidy the invoice export")
    w.claude("alpha:two.1", "done", "A title that is far too long to fit on one single line", 900, said="The report is ready and has three open questions for you")
    w.claude("alpha:three.1", "done", "Newer answer", 100, said="Second answer")
    w.claude("beta:dev.1", "idle", "Quiet one")
    w.open("alpha")
    title = lambda: w.term("display", "-p", "-t", "term", "#{pane_title}")
    w.check("long titles continue on a second line", lambda: "A title that is far too long" in w.left() and "to fit on one single line" in w.left())
    w.check("a finished one shows the start of its answer", lambda: "The report is ready and has" in w.left() and "three open questions for you" in w.left())
    w.check("the window title tells you what finished", lambda: title() == "2 Claudes finished")
    w.term("resize-window", "-t", "term", "-x", 160, "-y", 17)
    w.check("cards shrink when space is short", lambda: "The report is" not in w.left() and "Newer answer" in w.left() and "scroll down" not in w.left())
    w.term("resize-window", "-t", "term", "-x", 160, "-y", 60)
    w.check("and grow back", lambda: "The report is" in w.left())
    w.keyboard()
    w.check("with nobody waiting, the oldest unread answer is selected", lambda: "A title that" in w.selected())
    w.check("the selected card keeps its status colour", lambda: "▌" in w.selected() and w.coloured("Finished", "166;227;161"))
    w.go_to("Invoices")
    w.check("a selected working Claude shows your whole request", lambda: "You asked" in w.left() and "tidy the invoice export" in w.left())
    w.type(LEAD)
    w.type("a")
    w.check("the same shortcut again takes you back", lambda: not w.in_sidebar())
    w.keyboard()
    w.type("v")
    w.check("v switches the view", lambda: w.heading("Finished"))
    w.check("Urgent says where you are, even without a Claude there", lambda: w.here("alpha › home"))
    w.type("v")
    w.check("and back", lambda: not w.heading("Finished"))
    w.type("\t")
    until(lambda: "beta" in w.selected())
    w.type("\x1b[Z")
    w.check("Shift+Tab goes to the previous session", lambda: "alpha" in w.selected())
    w.type("j")
    w.check("selecting the tab you are in still shows that you are there", lambda: re.search("1 home .*here", w.selected()))
    w.back()
    w.type("\x1b[O")                    # what Ghostty sends when you switch to another app
    until(lambda: not w.focused())
    w.inner("select-window", "-t", "alpha:three")
    until(lambda: w.here("4 three"))
    time.sleep(2.5)
    w.same("an answer stays Finished while you are in another app", w.word("4 three"), "Finished")
    w.type("\x1b[I")
    w.check("and becomes Your turn when you come back", lambda: w.word("4 three") == "Your turn")
    w.claude("alpha:one.1", "needs", "Invoices", 5, "Which colour should the button be in the new design")
    w.check("a question is shown in full", lambda: "Which colour should the" in w.left() and "new design" in w.left())
    w.check("the window title names who needs you", lambda: title() == "Needs you: Invoices")
    w.inner("select-window", "-t", "alpha:home")
    w.keyboard()
    w.type("\t")
    w.type("\x1b[Z")
    until(lambda: "alpha" in w.selected())
    w.type("c")
    w.check("c opens a new Claude tab in the same folder", lambda: len(w.tabs("alpha")) == 5 and "STUB in folder" in w.screen())
    w.check("and puts you in it", lambda: not w.in_sidebar() and w.inner("list-clients", "-F", "#{window_index}") == "5")
    # no event is sent after you approve something, so the sidebar reads the last lines of the screen
    w.inner("respawn-pane", "-k", "-t", "beta:dev.1", "printf 'Bash command\\n\\n Esc to cancel\\n'; " + SLEEP)
    w.claude("beta:dev.1", "needs", "Quiet one", 1, "Bash: Wait")
    w.check("an open request stays under Needs you", lambda: "Bash: Wait" in w.left())
    w.inner("respawn-pane", "-k", "-t", "beta:dev.1", "printf 'Waiting\\n\\n esc to interru…\\n'; " + SLEEP)
    w.check("once approved it shows as Working again", lambda: "Bash: Wait" not in w.left() and w.word("1 dev") == "Working")
    for title, want in (("Fix test_checkout_total_with_discount_code", "test_checkout_total_with"), ("See https://example.com/a-very-long-address/1234", "https://example.com/a-very"),
                        ("GET /api/v1/users/12 fails", "GET /api/v1/users/12 fails")):
        w.claude("alpha:three.1", "work", "Claude Code", 5, task=title)
        w.check(f"of a title with one long word you see as much as fits: {want}", lambda: want in w.left())
    w.claude("alpha:three.1", "done", "Newer answer", 100, task="Compare the two offers and tell me which one is cheaper over three years", said="The second answer in short", seen=True)
    w.keyboard()
    w.go_to("4 three")
    w.term("resize-window", "-t", "term", "-x", 160, "-y", 24)
    w.check("in a short window the answer of the selected one comes before your request", lambda: re.search(r"It said ─+ *\n *The second answer", w.left()))
    w.term("resize-window", "-t", "term", "-x", 160, "-y", 60)
    w.back()
    if sys.platform.startswith("linux"):
        (w.home / "bin/2.1.353").symlink_to(shutil.which("sleep"))
        w.inner("set", "-p", "-t", "alpha:two.1", "-u", "@claude_state")
        w.inner("respawn-pane", "-k", "-t", "alpha:two.1", f"exec {w.home}/bin/2.1.353 600")
        w.check("a Claude that tmux calls by its version number is recognised", lambda: "2.1.353" in w.inner("list-panes", "-a", "-F", "#{pane_current_command}")
                and "Finished 1" not in w.left() and w.word("3 two") == "Idle")


def turns(w):
    """Finished stays visible until you act on it."""
    w.session("alpha", "home", "one", "two", "three", "four", "five")
    pane = w.inner("display", "-p", "-t", "alpha:one", "#{pane_id}")
    server = w.inner("display", "-p", "#{socket_path}") + ",1,0"
    words = lambda *tabs: [w.word(tab) for tab in tabs]
    states = lambda: set((w.inner("list-panes", "-a", "-F", "#{@claude_state}") or "").split())

    def fire(name, **more):
        subprocess.run([w.program, "hook"], input=json.dumps(dict(more, hook_event_name=name)), text=True, env=dict(w.env, TMUX=server, TMUX_PANE=pane))

    fire("SessionStart", source="startup")
    w.claude("alpha:two.1", "done", "Second task", 300, said="The second answer")
    w.claude("alpha:three.1", "done", "Third task", 200, said="The third answer")
    w.claude("alpha:four.1", "needs", "Fourth task", 100, "Tea or coffee?")
    w.claude("alpha:five.1", "needs", "Fifth task", 50, "stopped: rate limit")
    w.open("alpha")
    w.check("one that was not asked anything is Idle", lambda: w.word("2 one") == "Idle")
    fire("UserPromptSubmit", prompt="Read ~/Documents/some/long/path/plan.md and do it")
    w.check("a message makes it Working", lambda: w.word("2 one") == "Working")
    fire("Stop", last_assistant_message="The first answer")
    w.check("then it is Finished, with the start of its answer", lambda: w.word("2 one") == "Finished" and "The first answer" in w.left())
    time.sleep(2.5)
    w.same("and it stays Finished while you do not open it", words("2 one", "3 two", "4 three"), ["Finished"] * 3)
    w.inner("select-window", "-t", "alpha:one")
    w.check("once you looked at it, it says Your turn", lambda: w.word("2 one") == "Your turn")
    time.sleep(2.5)
    w.same("not Idle, also while you keep looking", w.word("2 one"), "Your turn")
    w.inner("select-window", "-t", "alpha:home")
    until(lambda: w.here("1 home"))
    time.sleep(1.5)
    w.same("and not when you leave without answering", words("2 one", "3 two"), ["Your turn", "Finished"])
    w.keyboard()
    w.go_to("2 one")
    w.check("its answer and your request can still be read, without the folders of a path",
            lambda: all(text in w.left() for text in ("It said", "The first answer", "Read plan.md and do it")))
    w.back()
    fire("UserPromptSubmit", prompt="And now the rest")
    w.check("a new message makes it Working again", lambda: w.word("2 one") == "Working")
    fire("Stop", last_assistant_message="The rest is done")
    w.check("and a new answer is Finished again, not already looked at", lambda: w.word("2 one") == "Finished")
    fire("UserPromptSubmit", prompt="More")
    fire("Interrupt", source="user", reason="stop")
    w.check("one that you stopped yourself is Your turn at once", lambda: w.word("2 one") == "Your turn")
    w.keyboard()
    for tab, was in (("2 one", "Your turn"), ("3 two", "Finished"), ("6 five", "stopped by an error")):
        w.go_to(tab)
        w.type("d")
        w.check(f"d dismisses one that was {was}", lambda: w.word(tab) == "Idle")
    w.go_to("5 four")
    w.type("d")
    w.check("but not one that still needs an answer", lambda: "It still needs an answer" in w.left() and w.word("5 four") == "Needs you")
    w.same("and it leaves the others alone", w.word("4 three"), "Finished")
    w.back()
    fire("UserPromptSubmit", prompt="Again")
    w.check("a dismissed one works again after a new message", lambda: w.word("2 one") == "Working")
    for tab, ago in (("two", 300), ("three", 200), ("five", 100)):
        w.claude(f"alpha:{tab}.1", "done", f"Old {tab}", ago, said=f"Answer {tab}")
    w.keyboard()
    w.type("v")
    until(lambda: w.heading("Finished"))
    w.go_to("Old two")
    for tab, then in (("two", "Old three"), ("three", "Old five")):
        w.type("d")
        w.check(f"after dismissing {tab} in Urgent, the next one is selected", lambda: w.state(f"alpha:{tab}.1") == "idle" and then in w.selected())
    w.type("d")
    w.check("so pressing d again and again clears them all", lambda: w.state("alpha:five.1") == "idle" and not w.heading("Finished"))
    w.type("v")
    w.back()
    w.record(states() <= {"needs", "work", "done", "idle"}, "older versions still understand every status that is stored", str(states()))


def next_(w):
    """The shortcut to the next Claude that waits for you."""
    w.inner("-f", "/dev/null", "new-session", "-d", "-s", "bare", SLEEP)
    w.same("the key is not one that tmux uses itself", w.inner("list-keys", "-T", "prefix", "u") or "", "")
    w.inner("kill-server")
    until(lambda: w.inner("list-sessions") is None)
    w.session("alpha", "home", "a", "b", "c", "d")
    w.session("beta", "home", "e", "f", "g", "h", "i")
    w.claude("alpha:a.1", "done", "New answer", 100)
    w.claude("alpha:b.1", "needs", "New question", 20, "This?")
    w.claude("alpha:c.1", "work", "Busy", 5)
    w.claude("alpha:d.1", "done", "Seen a while ago", 500, seen=True)
    w.claude("beta:e.1", "needs", "Old question", 200, "That?")
    w.claude("beta:f.1", "done", "Seen long ago", 900, seen=True)
    w.claude("beta:g.1", "done", "Old answer", 300)
    w.claude("beta:h.1", "idle", "Quiet")
    w.claude("beta:i.1", "done", "Seen just now", 50, seen=True)
    w.open("alpha")

    def press(pause=0.0):
        """Where the shortcut takes you, or the same place if it does not move you."""
        old = w.at()
        w.type(LEAD)
        w.type("u")
        until(lambda: w.at() != old, 3)
        time.sleep(pause)
        return w.at().split(":")[1][0]

    w.same("needs me, then Finished, then Your turn, and the longest wait first", "".join(press() for _ in range(7)), "ebgafdi")
    w.same("after the last one a new round starts", press(), "e")
    # Now stay long enough at each one for a finished Claude to become Your turn, which changes the order.
    w.same("opening a Finished one makes the shortcut skip or repeat nobody", press() + press(2.3) + press(2.3) + "".join(press() for _ in range(3)), "bgafdi")
    until(lambda: w.word("2 a") == "Your turn" and w.word("4 g") == "Your turn")
    w.same("the next round has the new order", "".join(press() for _ in range(7)), "ebfdgai")
    w.type(HIDE)
    until(w.hidden)
    w.same("it works while the sidebar is hidden", press() + press(), "eb")
    w.record(w.hidden(), "and leaves it hidden")
    w.claude("alpha:b.1", "work", "New question")
    w.claude("beta:e.1", "work", "Old question")
    w.same("one you answered is no longer visited", press(), "f")
    w.claude("beta:e.1", "needs", "Old question", 1, "And this?")
    w.same("one that waits again gets its next turn in the next round", "".join(press() for _ in range(5)), "dgaie")
    w.type(HIDE)
    until(lambda: not w.hidden() and "Map" in w.left())
    w.keyboard()
    w.type("u")
    w.check("u does the same in the sidebar", lambda: w.at().startswith("beta:f") and not w.in_sidebar())
    w.keyboard()
    w.type(LEAD)
    w.type("u")
    w.check("and so does the whole shortcut", lambda: w.at().startswith("alpha:d") and not w.in_sidebar())
    for tab in ("alpha:a", "alpha:d", "beta:e", "beta:f", "beta:g", "beta:i"):
        w.claude(tab + ".1", "idle")
    w.type(LEAD)
    w.type("u")
    w.check("if nobody waits, it says so", lambda: "Nobody is waiting for you, 2 still working" in w.screen())
    w.same("and stays where you are", w.at(), "alpha:d.1")
    w.claude("alpha:d.1", "done", "Seen a while ago", 10, seen=True)
    until(lambda: "Nobody" not in w.screen())
    w.type(LEAD)
    w.type("u")
    w.check("if only the one in front of you waits, it says that", lambda: "Only this Claude is waiting for you" in w.screen())


def outside(w):
    """What other programs use, such as the one in the top bar: watch and go."""
    example(w)
    env = {k: v for k, v in w.env.items() if k != "TMUX"}
    watch = subprocess.Popen([w.program, "watch"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    lines = []
    threading.Thread(target=lambda: lines.extend(iter(watch.stdout.readline, "")), daemon=True).start()
    last = lambda: {c["window"]: c for c in json.loads(lines[-1])["claudes"]}
    w.check("watch gives every Claude with its state", lambda: {name: c["state"] for name, c in last().items()} ==
            {"checkout": "needs", "orders": "work", "map": "done", "search": "work", "trips": "turn", "backup": "idle"})
    w.record(last()["checkout"]["say"].startswith("Should the discount") and last()["map"]["say"].startswith("Delayed trains") and not last()["orders"]["say"],
             "with the question or the answer", str(last()))
    now = len(lines)
    time.sleep(2.2)
    w.same("it stays silent while nothing changes", len(lines), now)
    w.claude("travel-app:search.1", "done", "Let people search by station name", said="Found it.")
    w.check("and tells a change right away", lambda: len(lines) == now + 1 and last()["search"]["say"] == "Found it.", 3)

    go = lambda pane: subprocess.run([w.program, "go", pane], env=env, capture_output=True, text=True, timeout=15)
    gone = go("%999")
    w.record(gone.returncode and "not there any more" in gone.stderr, "go to a Claude that is closed says so", gone.stderr)
    going = subprocess.Popen([w.program, "go", last()["search"]["id"]], env=env)
    time.sleep(0.5)
    waited = going.poll() is None
    w.start(f"{TMUX} -L {w.names['inner']} attach -t webshop")
    w.check("go waits for a window that is still opening, and then shows that Claude", lambda: waited and w.at() == "travel-app:search.1")
    w.check("watch knows where you are", lambda: [name for name, c in last().items() if c["here"]] == ["search"])
    time.sleep(2.2)
    w.same("and never marks an answer as seen", last()["search"]["state"], "done")
    watch.stdin.close()
    w.check("watch stops when its reader goes away", lambda: watch.poll() == 0, 4)


def size_(w):
    """The made-up day has to fit in a short list, and everything in it has to stay within reach."""
    example(w)
    w.open("webshop:logs")
    until(lambda: "Nightly photo backup" in w.left())

    def used():
        """Lines from the top to the last row of the list. Below it are the key hints."""
        lines = w.left().split("\n")
        end = next(i for i, line in enumerate(lines) if line.startswith(" Ctrl-a u"))
        return max(i for i, line in enumerate(lines[:end], 1) if line.strip())

    tabs = [f"{session}:{tab}" for session, names in DAY.items() for tab in names]
    counts = {}
    for tab in tabs:
        if tab != "travel-app:map":                 # opening this one would turn it into Your turn
            w.inner("switch-client", "-c", w.client(), "-t", tab)
            until(lambda: w.here(tab.split(":")[1]))
            counts[tab] = used()
    w.record(max(counts.values()) <= 50, f"the Map takes {max(counts.values())} lines with all the room it wants, at most 50 are allowed", str(counts))
    w.same("and the list does not move when you switch tabs", len(set(counts.values())), 1)
    w.record(all(text in w.left() for text in ("as it is", "today?")), "the whole question can be read")
    w.record("Here is the list, sorted by" in w.left(), "with this much room, one that is Your turn reminds you of its answer")
    w.record("~/" not in w.left() and "/docs" not in w.left(), "no line is spent on a path")
    w.keyboard()
    seen, picked = [], lambda: re.sub("[▁-▇]", "", w.white())     # without the bars, which move by themselves
    while picked() not in seen and len(seen) < 40:
        seen.append(picked())
        w.type("j")
        until(lambda: picked() not in ("", seen[-1]), 2)
    w.same("the keyboard reaches 4 sessions and 10 tabs, 6 of them with a Claude", len(seen), 14)
    w.back()
    for tab in tabs:
        index = DAY[tab.split(":")[0]].index(tab.split(":")[1]) + 1
        w.click(f"{index} {tab.split(':')[1]}")
        w.check(f"a click opens {tab}", lambda: w.at() == tab + ".1")
    w.claude("travel-app:map.1", "done", ago=5)
    w.inner("switch-client", "-c", w.client(), "-t", "webshop:orders")
    w.click("Urgent")
    until(lambda: w.heading("Finished"))
    w.record(all(text in w.left() for text in ("webshop › checkout", "travel-app › map", "notes › trips", "webshop › orders")), "Urgent says in full where each one is")
    for lines in (44, 36, 30, 26):
        w.term("resize-window", "-t", "term", "-x", 160, "-y", lines)
        for view, last in (("Urgent", "Nightly photo"), ("Map", "4 logs")):
            w.check(f"in {lines} lines the whole {view} still fits", lambda: last in w.left() and "scroll down" not in w.left() and "Fix the" in w.left())
            w.click("Urgent")
            time.sleep(0.1)


def alive_(w):
    """The spinner, and the flourish when a Claude finishes."""
    log = w.home / "sidebar.log"
    text = lambda: log.read_text(errors="replace") if log.exists() else ""
    w.session("alpha", "home", "one", "two", "three")
    for tab in ("one", "two", "three"):
        w.claude(f"alpha:{tab}.1", "work", f"Task {tab}", 60)
    w.open("alpha")
    until(lambda: w.word("4 three") == "Working")
    w.frame("pipe-pane", "-t", ":.0", "cat >> " + shlex.quote(str(log)))
    until(text)
    old = len(text())
    time.sleep(3)
    turns = re.findall("[▁▂▃▄▅▆▇]{4}", re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", text()[old:]))
    steps = [a for a, b in zip(turns, turns[1:] + [""]) if a != b]
    w.record(len(steps) >= 15 and len(set(steps)) >= 5, f"the bars show {len(steps) / 3:.1f} new heights a second, 5 are needed", str(steps))
    w.record("Working" in w.left(), "next to the word, not instead of it")
    sparks = lambda: len(re.findall("[·✧✦] Finished", text()))
    w.same("no flourish while nothing finishes", sparks(), 0)
    calm = set(re.findall(r"48;2;(\d+;\d+;\d+)", text())) | {BLUE, "166;227;161"}       # that green is the label
    w.claude("alpha:two.1", "done", "Task two", 0, said="It works")
    until(sparks)
    start, last, count = time.monotonic(), time.monotonic(), sparks()
    while time.monotonic() < start + 4:
        if sparks() != count:
            last, count = time.monotonic(), sparks()
        time.sleep(0.02)
    w.record(count > 8 and 0.6 < last - start < 1.6, f"a card lights up for {last - start:.1f} s when its Claude finishes", f"{count} frames")
    w.check("and then rests in its own colour", lambda: w.coloured("Task two", CARD["done"]) and w.coloured("It works", CARD["done"]))
    opened = len(text())
    w.inner("select-window", "-t", "alpha:two")
    until(lambda: w.word("3 two") == "Your turn")
    w.inner("select-window", "-t", "alpha:home")
    time.sleep(2.5)
    w.same("it does that only once, also after you looked at it", sparks(), count)
    light = max(int(green) for green in re.findall(r"48;2;\d+;(\d+);\d+", text()[opened:].replace(BLUE, "").replace("166;227;161", "")))
    w.record(light < 90, "and the card does not light up again either", f"a background with green {light}, a card at rest has at most 78")
    for tab in ("one", "three"):
        w.claude(f"alpha:{tab}.1", "idle")
    until(lambda: "Working" not in w.left())
    old = len(text())
    time.sleep(2.2)
    w.same("nothing moves when nobody works", len(text()) - old, 0)


def notify(w):
    """Desktop notifications, read from what the terminal receives."""
    log = w.home / "terminal.log"
    sent = lambda: re.findall(r"\x1b\]777;notify;([^\x07\x1b]*)", log.read_text(errors="replace") if log.exists() else "")
    w.session("alpha", "home", "one", "two", "three", "four")
    clock = [int(time.time())]

    def status(tab, state, why="", said=""):
        clock[0] += 1
        w.claude(f"alpha:{tab}.1", state, f"Task {tab}", int(time.time()) - clock[0], why, said=said)

    status("one", "done", said="Old answer")
    for tab in ("two", "three", "four"):
        status(tab, "work")
    w.open("alpha")
    w.term("pipe-pane", "-t", "term", "cat >> " + shlex.quote(str(log)))
    until(lambda: "Task four" in w.left() and w.focused())
    status("two", "done", said="Seen while here")
    until(lambda: "Seen while here" in w.left())
    time.sleep(1.2)                     # one full refresh while you are looking
    w.type("\x1b[O")
    until(lambda: not w.focused())
    status("three", "needs", "Tea; or coffee?")
    w.check("you are notified when a Claude needs you and you are elsewhere", lambda: "Needs you: Task three;Tea, or coffee?" in sent())
    status("four", "done", said="The export works now.")
    w.check("and when one finishes", lambda: "Finished: Task four;The export works now." in sent())
    status("four", "work")
    until(lambda: "Working 1" in w.left())
    status("four", "done", "you stopped it")
    until(lambda: w.word("5 four") == "Your turn")
    status("two", "needs", "First")
    status("three", "done", said="Second")
    w.check("two at once both arrive", lambda: {"Needs you: Task two;First", "Finished: Task three;Second"} <= set(sent()))
    w.same("nothing for old answers, ones you watched finish, or ones you stopped", len(sent()), 4)
    w.type("\x1b[I")
    until(w.focused)
    w.record("777" not in w.screen(), "no stray text on the screen")


def frame(w):
    """Your own tmux must work inside the frame exactly as without it."""
    typed = lambda name: w.home / f"typed-{name}.bin"
    listen = lambda name, *more: " ".join(map(shlex.quote, [sys.executable, str(HERE / "typed.py"), str(typed(name)), *more]))
    got = lambda name: typed(name).read_bytes() if typed(name).exists() else b""
    w.session("work", "app", "second", run=listen("plain"))
    w.inner("respawn-pane", "-k", "-t", "work:second", SLEEP)
    w.inner("new-window", "-d", "-t", "work:", "-n", "words", "printf 'alpha wonderful omega\\n'; " + SLEEP)
    for how in ("plain", "framed"):
        w.inner("new-window", "-d", "-t", "work:", "-n", "clicks-" + how, listen("clicks-" + how, "mouse"))
    w.session("other", "claude")
    w.claude("other:claude.1", "needs", "Waiting task")
    keys = ["hello é✓", "\x1b\x7f", "\x1b[13;2u", "\x1b[27;2;13~", "\x1bb", "\x1b[A", "\x1b[1;5C", "\x1b[1;2D", "\x1b[Z", "\x1bOP", "\x1b[15~", "\x1b[3~",
            "\x1b[H", "\x1b[5~", "\x03", "\x0f", "\x12", "\x1a", "\x1b[99;6u", "\x1b[200~pasted text\x1b[201~", "\t", "\r", "\x1b", "Z"]

    def feed(name):
        until(lambda: "READY" in w.screen())
        for key in keys:
            w.type(key)
            time.sleep(0.06 if key != "\x1b" else 0.7)      # tmux waits after Esc to see if more follows
        until(lambda: got(name).endswith(b"Z"))
        return got(name)

    def press(col, times, server="term"):
        for _ in range(times):
            w.type(f"\x1b[<0;{col + 8};1M\x1b[<0;{col + 8};1m")

    def select(col, times):
        w.inner("select-window", "-t", "work:words")
        until(lambda: "wonderful" in w.screen())
        time.sleep(0.5)
        while w.inner("delete-buffer") is not None:
            pass
        press(col, times)
        until(lambda: w.inner("show-buffer"))
        return (w.inner("show-buffer") or "").strip()

    def clicks(how, col):
        w.inner("select-window", "-t", "work:clicks-" + how)
        until(lambda: w.inner("display", "-p", "-t", "work:clicks-" + how, "#{mouse_any_flag}") == "1" and "READY" in w.screen())
        time.sleep(0.5)
        press(col, 3)
        until(lambda: got("clicks-" + how).count(b"m") >= 3)
        w.inner("select-window", "-t", "work:app")
        return got("clicks-" + how)

    def copied(text):
        while w.term("delete-buffer") is not None:
            pass
        w.inner("set-buffer", "-w", text)
        return until(lambda: w.term("show-buffer") == text)

    colour = lambda: "38;2;1;2;3" in w.screen(True)
    w.start(f"{shlex.quote(TMUX)} -L {w.names['inner']} attach -t work", rows=50)
    plain_ = (feed("plain"), colour(), copied("one"), select(0, 2), select(0, 3), clicks("plain", 0))
    w.same("without the frame, everything works as the checks expect", plain_[1:5], (True, True, "wonderful", "alpha wonderful omega"))
    w.type(LEAD)
    w.type("d")
    until(lambda: not w.client())
    w.inner("respawn-pane", "-k", "-t", "work:app", listen("framed"))
    w.inner("select-window", "-t", "work:app")
    w.start(f"{shlex.quote(w.program)} open")
    w.check("the sidebar and your tmux open side by side", lambda: w.heading("Needs you") and "READY" in w.screen())
    w.check("links with a hidden address are passed on to the terminal", lambda: "hyperlinks" in (w.frame("show", "-sv", "terminal-features[90]") or ""))
    framed = (feed("framed"), colour(), copied("two"), select(35, 2), select(35, 3), clicks("framed", 35))
    for label, a, b in zip((f"all {len(keys)} key tests give identical bytes", "exact colours are kept", "copying reaches the clipboard",
                            "double-click selects a word", "triple-click selects a line", "programs receive quick clicks identically"), framed, plain_):
        w.same(label, a, b)
    w.check("the sidebar is 34 columns", lambda: w.width() == 34)
    for cols, rows in ((210, 55), (160, 50)):
        w.term("resize-window", "-t", "term", "-x", cols, "-y", rows)
        w.check(f"still 34 in a window of {cols} columns", lambda: w.frame("display", "-p", "#{window_width}") == str(cols) and w.width() == 34)
    until(lambda: "Urgent" in w.left())
    w.click("Waiting task")
    w.check("clicking a row jumps to that Claude", lambda: w.at() == "other:claude.1" and not w.in_sidebar())
    w.type(LEAD)
    w.type("L")
    w.check("your own tmux shortcuts still work", lambda: w.at() == "work:app.1")
    until(lambda: "2:second" in w.screen())
    row, line = [(i, text) for i, text in enumerate(w.screen().split("\n"), 1) if "2:second" in text][-1]
    w.type(f"\x1b[<0;{line.index('2:second') + 3};{row}M\x1b[<0;{line.index('2:second') + 3};{row}m")
    w.check("clicking a tab in your status bar works", lambda: w.at().startswith("work:second"))
    w.type(HIDE)
    w.check("Ctrl+Shift+S hides the sidebar", lambda: w.hidden() and not w.heading("Needs you"))
    w.type(HIDE)
    w.check("and shows it again at 34 columns", lambda: w.heading("Needs you") and w.width() == 34)
    w.term("kill-server")
    w.check("closing the window removes the frame but keeps your sessions", lambda: w.frame("list-sessions") is None and w.has("work") and w.has("other"))
    refused = subprocess.run([w.program, "open"], env=dict(w.env, TMUX="x"), capture_output=True, text=True)
    w.record("Detach from tmux first" in refused.stderr, "it refuses to run inside a tmux it cannot reach", refused.stderr)


def ghostty(w):
    """Run the installed Ghostty line as Linux and as a Mac would."""
    conf = (w.home / ".config/ghostty/config.ghostty").read_text()
    line = next(x for x in conf.splitlines() if x.startswith("initial-command")).split("shell:", 1)[1]
    ways = {"on Linux": f"/bin/sh -c {shlex.quote(line)}", "on a Mac": "/bin/bash --noprofile --norc -c " + shlex.quote("exec -l " + line)}
    for how, command in ways.items():
        # like an app started from the Dock: a short PATH and no language set
        w.start(command, unset=["LANG"], PATH="/usr/bin:/bin:/usr/sbin:/sbin")
        w.check(f"{how}, it opens the sidebar and starts tmux by itself", lambda: "NO CLAUDE" in w.left() or "here" in w.left())
        w.check(f"{how}, your tmux settings are loaded", lambda: w.inner("show", "-gv", "prefix") == "C-a")
        found = w.home / f"found {how}"
        w.inner("run-shell", f"command -v tmux > {shlex.quote(str(found))}")
        w.check(f"{how}, tmux plugins can find tmux", lambda: found.read_text().strip())
        w.type(LEAD)
        w.type("d")
        until(lambda: w.frame("list-sessions") is None)
        w.type("echo BACK$((1+1))\r")
        w.check(f"{how}, detaching leaves you in a shell", lambda: "BACK2" in w.screen())
        w.inner("kill-server")
        until(lambda: w.inner("list-sessions") is None)


def install(w):
    """The installer, on homes in different states."""
    def home(name, files=(), **more):
        folder = w.home / "homes" / name
        for path, text in dict(files).items():
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text(text)
        folder.mkdir(parents=True, exist_ok=True)
        link_tmux_files(folder)
        env = dict(ENV, HOME=str(folder), **more)
        run = lambda *args: subprocess.run([sys.executable, str(TOOL / "install.py"), *args], env=env, capture_output=True, text=True)
        return folder, run

    def contents(folder):
        """Every file except the backups, and the cache that Apple's own Python keeps in the home folder."""
        files = {str(f.relative_to(folder)): f for f in folder.rglob("*") if f.is_file() and "backups" not in f.parts}
        return {name: f.read_text(encoding="utf-8", errors="replace") for name, f in files.items() if not name.startswith("Library/Caches/")}

    folder, run = home("empty", SETUP_SYSTEM="Linux")
    w.same("check says when it is not installed", run("check").returncode, 1)
    run("--dry-run")
    w.same("--dry-run changes nothing", contents(folder), {})
    w.same("it installs into an empty home", (run().returncode, run("check").returncode), (0, 0))
    first = contents(folder)
    w.record("Already up to date" in run().stdout and contents(folder) == first, "running it again changes nothing")
    (folder / ".local/bin/claude-sidebar").write_text("old")
    w.same("check notices an old version", run("check").returncode, 1)
    run()
    w.same("and installing updates it", contents(folder), first)
    run("uninstall")
    w.same("uninstalling leaves nothing behind", contents(folder), {})

    mine = {".tmux.conf": "set -g mouse on\n\n# Plugins\nset -g @plugin 'tmux-plugins/tpm'\nrun '~/.tmux/plugins/tpm/tpm'\n",
            ".config/ghostty/config.ghostty": "font-size = 14\ninitial-command = fish\n",
            ".claude/settings.json": json.dumps({"model": "opus", "note": "é", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "say done"}]}]}}, indent=2, ensure_ascii=False) + "\n"}
    folder, run = home("used", mine, SETUP_SYSTEM="Linux")
    said = run().stdout
    now = contents(folder)
    stop = [h["command"] for g in json.loads(now[".claude/settings.json"])["hooks"]["Stop"] for h in g["hooks"]]
    w.record(stop[0] == "say done" and len(stop) == 2, "your own hooks stay", str(stop))
    w.record(now[".tmux.conf"].index("<<< claude-sidebar") < now[".tmux.conf"].index("run '~/.tmux"), "the tmux plugin line stays last")
    w.record("already has 'initial-command = fish'" in said, "it says when a setting of yours is overridden", said)
    w.same("your files are backed up first", {f.read_text() for f in folder.glob(".local/share/agentic-dev-setup/backups/*/*")}, set(mine.values()))
    run("uninstall")
    w.same("uninstalling puts your files back exactly", contents(folder), mine)

    program = f"{w.home}/homes/byhand/.local/bin/claude-sidebar"
    by_hand = {".tmux.conf": "set -g mouse on\n\n# Claude sidebar: Ctrl-a a moves the keyboard to it\nbind a run-shell -b \"$HOME/.local/bin/claude-sidebar focus #{client_tty}\"\n\n# Plugins\nset -g @plugin 'x'\n",
               ".config/ghostty/config.ghostty": f"font-size = 14\n# Claude sidebar: opens by itself\ninitial-command = shell:{program} open; exec zsh\nkeybind = ctrl+shift+s=text:\\x1b[115;6u\n"}
    folder, run = home("byhand", by_hand, SETUP_SYSTEM="Linux")
    run()
    now = contents(folder)
    w.same("lines once added by hand are replaced, not doubled", [now[".tmux.conf"].count("claude-sidebar focus"), *(now[".config/ghostty/config.ghostty"].count(x) for x in ("initial-command", "keybind"))], [1, 1, 1])
    run("uninstall")
    w.same("and the rest of those files is untouched", contents(folder), {".tmux.conf": "set -g mouse on\n\n# Plugins\nset -g @plugin 'x'\n", ".config/ghostty/config.ghostty": "font-size = 14\n"})

    broken = dict(mine, **{".claude/settings.json": "{ not json"})
    folder, run = home("broken", broken, SETUP_SYSTEM="Linux")
    result = run()
    w.record(result.returncode and "Nothing was changed" in result.stderr and contents(folder) == broken, "with damaged settings it stops before changing anything", result.stdout + result.stderr)

    support = "Library/Application Support/com.mitchellh.ghostty/config"
    folder, run = home("mac", {support: "font-size = 14\n", ".config/ghostty/config": "theme = x\n"}, SETUP_SYSTEM="Darwin")
    run()
    now = contents(folder)
    w.record("quit-after-last-window-closed = true" in now[support] and now[".config/ghostty/config"] == "theme = x\n", "on a Mac it changes the Ghostty file that counts, with the Mac setting")
    folder, run = home("linked", {"dotfiles/tmux.conf": "set -g mouse on\n"}, SETUP_SYSTEM="Linux")
    (folder / ".tmux.conf").symlink_to(folder / "dotfiles/tmux.conf")
    run()
    w.record((folder / ".tmux.conf").is_symlink() and "claude-sidebar" in (folder / "dotfiles/tmux.conf").read_text(), "a linked settings file stays a link")


GROUPS = {"hooks": (hooks, "map"), "map": (map_, "map"), "manage": (manage, "map"), "cards": (cards, "map"), "notify": (notify, "map"),
          "turns": (turns, "map"), "next": (next_, "map"), "outside": (outside, "map"), "size": (size_, "map"), "alive": (alive_, "map"),
          "frame": (frame, "urgent"), "ghostty": (ghostty, "urgent"), "install": (install, "map")}


def run_group(name):
    test, view = GROUPS[name]
    w = Window(name, view)
    try:
        test(w)
    except Exception as error:
        w.record(False, f"the group stopped early: {type(error).__name__}: {error}")
    finally:
        w.close()
    with PRINTING:
        print("\n".join([f"--- {name}: {w.passed} passed" + (f", {w.failed} FAILED" if w.failed else "")] + w.lines), flush=True)
    return w.passed, w.failed


def main(names):
    global ENV, TERMINFO
    # In /tmp because the path of a tmux socket has to be short, and a Mac's own temporary folder is not.
    with tempfile.TemporaryDirectory(prefix="cst-", dir="/tmp") as folder:
        folder = os.path.realpath(folder)
        ENV = make_home(folder + "/home")
        TERMINFO = ghostty_terminfo(folder)
        print(f"{subprocess.run([TMUX, '-V'], capture_output=True, text=True).stdout.strip()}, Python {sys.version.split()[0]}, {sys.platform}", flush=True)
        with ThreadPoolExecutor(min(len(names), max(2, (os.cpu_count() or 2) // 2))) as pool:
            results = list(pool.map(run_group, names))
    passed, failed = map(sum, zip(*results))
    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


def detached(names):
    """Run in a tmux server of its own, because the hook ignores everything started by a Claude, also these checks."""
    with tempfile.TemporaryDirectory(prefix="cst-", dir="/tmp") as folder:
        log, server = Path(folder, "log"), ["-L", "run"]
        log.touch()
        inside = " ".join(map(shlex.quote, [sys.executable, str(Path(__file__).resolve()), *names]))
        env = dict({k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}, TMUX_TMPDIR=folder)
        subprocess.run([TMUX, "-u", *server, "-f", "/dev/null", "new-session", "-d", "-x", "80", "-y", "24",
                        f"CST_INSIDE=1 {inside} > {shlex.quote(str(log))} 2>&1; echo \"exit $?\" >> {shlex.quote(str(log))}"], env=env, check=True)
        shown = 0
        while True:
            # ask this before reading, so that nothing written just before the end is missed
            ended = subprocess.run([TMUX, *server, "has-session"], env=env, capture_output=True).returncode
            text = log.read_text(encoding="utf-8", errors="replace")
            whole = text[:text.rfind("\n") + 1]
            for line in whole[shown:].splitlines():
                if line.startswith("exit "):
                    return int(line.split()[1])
                print(line, flush=True)
            shown = len(whole)
            if ended:
                return 1
            time.sleep(0.1)


if __name__ == "__main__":
    asked = sys.argv[1:] or list(GROUPS)
    if [name for name in asked if name not in GROUPS]:
        sys.exit(f"{__doc__}\nGroups: {', '.join(GROUPS)}")
    if not TMUX:
        sys.exit("These checks need tmux.")
    os.environ.pop("TMUX", None)
    sys.exit(main(asked) if os.environ.get("CST_INSIDE") else detached(asked))
