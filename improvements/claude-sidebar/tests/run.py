#!/usr/bin/env python3
"""Checks for the Claude sidebar. They need only Python 3.9 and tmux, on Linux or macOS.

  python3 run.py              run everything
  python3 run.py map install  run only these groups
  python3 run.py --write-expected   draw the pictures in expected/ again, on purpose: git diff then shows what changed on screen

Nothing of yours is touched: everything happens in a temporary home folder, on tmux
servers of its own. The sidebar is put there by the real installer, so that is tested too.
Claude and Ghostty are simulated: events are sent by hand and another tmux plays the terminal.
"""
import base64, fcntl, importlib.machinery, importlib.util, json, os, platform, random, re, shlex, shutil, statistics, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent
PLACES = ["/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"]
TMUX = shutil.which("tmux") or shutil.which("tmux", path=os.pathsep.join(PLACES))
SLEEP = "exec sleep 600"
PRINTING = threading.Lock()
BLUE, WHITE, PEACH = "137;180;250", "60;62;78", "250;179;135"        # WHITE: behind a tab without a Claude that the keyboard is on
CARD = {"needs": "92;58;46", "done": "36;70;58", "turn": "46;47;66", "work": "30;30;45"}       # at the left; it fades to grey
STATUSES = ("Needs you", "Finished", "Your turn", "Working", "Idle")
LEAD, HIDE = "\x01", "\x1b[115;6u"           # Ctrl-a, and what Ghostty sends for Ctrl+Shift+S
# Whether the installer sets up a Mac, decided as it decides. SETUP_SYSTEM=Darwin in front of the command tries a Mac's set-up on Linux.
MAC = (os.environ.get("SETUP_SYSTEM") or platform.system()) == "Darwin"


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
    env = {"HOME": folder, "SETUP_SNAP_APPS": folder + "/no-snap", "TMUX_TMPDIR": os.path.dirname(folder), "USER": os.environ.get("USER", "test"), "SHELL": "/bin/sh", "TERM": "xterm-256color",
           "LANG": os.environ.get("LANG") or "en_US.UTF-8",
           "PATH": os.pathsep.join([str(home / "bin"), str(home / ".local/bin"), os.path.dirname(TMUX), "/usr/bin", "/bin", "/usr/sbin", "/sbin"])}
    env.update({"SETUP_SYSTEM": os.environ["SETUP_SYSTEM"]} if os.environ.get("SETUP_SYSTEM") else {})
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
        self.conf = self.home / ".tmux.conf"        # your tmux settings. A group can put a file of its own here before its first session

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
        first = ["-f", self.conf] if self.inner("list-sessions") is None else []
        self.inner(*first, "new-session", "-d", "-s", name, "-n", tabs[0], "-x", 120, "-y", 40, "-c", folder or self.home, run)
        for tab in tabs[1:]:
            self.inner("new-window", "-d", "-t", name + ":", "-n", tab, run)

    def claude(self, pane, state, title=None, ago=0, why="", task="", said="", seen=False, command="", **more):
        """A stand-in for a Claude with this status. More are other facts that a hook keeps on the pane: sid, kind, paused, until and so on."""
        since = int(time.time()) - ago
        values = {"why": why, "task": task, "said": said, "pid": os.getpid(), "since": since, "seen": since if seen else "",
                  "cmd": base64.b64encode(command.encode()).decode(), **more, "state": state}
        args = []
        for key, value in values.items():
            args += ["set", "-p", "-t", pane, "@claude_" + key, value, ";"]
        self.inner(*args[:-1])
        if title:
            self.inner("select-pane", "-t", pane, "-T", "✳ " + title)

    def option(self, pane, key):
        """What is kept on this pane, as @claude_KEY."""
        return (self.inner("display", "-p", "-t", pane, "#{@claude_" + key + "}") or "").replace("\\$", "$")       # tmux writes \$ for a $

    def kept(self, pane):
        """What the hook keeps in a file about the Claude in this pane, or None without a file."""
        file = next(self.home.glob(f".local/state/claude-sidebar/{self.names['inner']}-*/panes/{pane}.json"), None)
        return json.loads(file.read_text()) if file else None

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

    def wait_for(self, what, test, wait=9):
        """Wait for something that every later check needs. Without it the group stops here: to go on would cost ten seconds for each
        step that waits for the same thing, and the checks after it would say nothing."""
        if not until(test, wait):
            raise TimeoutError(f"{what} did not come within {wait} seconds")

    def open(self, at=None, word="Urgent", wait=9, **size):
        """Open the sidebar and wait until this word is in it."""
        self.start(self.program + " open", **size)
        self.wait_for(f"the sidebar with '{word}' in it", lambda: word in self.left() and self.client(), wait)
        if at:
            self.inner("switch-client", "-c", self.client(), "-t", at)
            self.wait_for(f"the session {at}", lambda: self.at().startswith(at))

    def hook_env(self, pane, **more):
        """What Claude Code gives a hook of the Claude in this pane."""
        return dict(self.env, TMUX=self.inner("display", "-p", "#{socket_path},#{pid},0"), TMUX_PANE=pane, **more)

    def fire(self, pane, name, text=None, env=None, wait=True, **event):
        """Send an event in the way the installed settings tell Claude to. text is sent instead of an event. wait=False goes on at once.

        Claude Code starts a hook only when its matcher fits the event, so an event that no installed matcher fits is a mistake here."""
        subject = str(event.get({"Notification": "notification_type", "SessionStart": "source"}.get(name, "tool_name"), ""))
        groups = json.loads((self.home / ".claude/settings.json").read_text())["hooks"][name]
        call = next((group["hooks"][0] for group in groups if not group.get("matcher") or re.fullmatch(group["matcher"], subject)), None)
        if not call:
            raise LookupError(f"the installed settings do not ask Claude Code for {name} '{subject}'")
        text = json.dumps(dict(event, hook_event_name=name)) if text is None else text
        run = subprocess.Popen([call["command"], *call["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env or self.hook_env(pane))
        if not wait:
            run.stdin.write(text)
            run.stdin.close()
            return run
        out, err = run.communicate(text)
        return subprocess.CompletedProcess(call["command"], run.returncode, out, err)

    def facts(self, ahead=0):
        """What the list knows about each Claude, by the name of its tab, this many seconds from now."""
        found = self.ask_program(f"json.dumps((lambda data: (m.facts(data, time.time() + {ahead}), data)[1])(m.load()))")
        return {**{a["window"]: a for a in json.loads(found)["agents"]}, "": json.loads(found)}

    def ask_program(self, what):
        """What a function of the installed program gives, asked in the environment of this window. The program is called m there."""
        script = ("import importlib.machinery, importlib.util, json, sys, time\nsys.dont_write_bytecode = True\nloader = importlib.machinery.SourceFileLoader('m', sys.argv[1])\n"
                  "m = importlib.util.module_from_spec(importlib.util.spec_from_loader('m', loader))\nloader.exec_module(m)\nprint(" + what + ")")
        done = subprocess.run([sys.executable, "-c", script, self.program], env=self.env, capture_output=True, text=True, timeout=30)
        return done.stdout if not done.returncode else done.stderr

    def pace(self):
        """How fast this computer is: seconds for starting Python once, as the program does, and asking tmux twice, the least that most things need.
        The program under test has no part in it, so being slow does not excuse it."""
        def least():
            started = time.monotonic()
            for _ in range(5):          # five in a row, because a computer that is given only part of a processor is fast for a moment and then waits
                subprocess.run(["/usr/bin/python3", "-IS", "-c", "pass"])
                self.inner("list-panes", "-a")
                self.inner("list-panes", "-a")
            return (time.monotonic() - started) / 5
        return statistics.median(least() for _ in range(3))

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
        return "\n".join(" " + plain(line).split("│")[0][1:] for line in self.screen(True).splitlines()
                         if f"48;2;{WHITE}" in line.split("│")[0] or plain(line).startswith("█"))

    def white(self):
        """Only the selected text itself: tabs without a Claude share a line."""
        text, on = "", False
        for codes, words in re.findall(r"\x1b\[([0-9;]*)m|([^\x1b]+)", self.screen(True)):
            if words:
                text += words if on else ""
            elif "48;2;" in codes or codes[:1] in ("", "0") or codes == "49":
                on = "48;2;" + WHITE in codes
        return text or "\n".join(line[1:] for line in self.selected().split("\n"))

    def flat(self):
        """The words of the sidebar in one line, to look for a text that continues on the next row."""
        return " ".join(re.sub("[▌█▄▀▁-▇]", " ", self.left()).split())

    def edges(self):
        """The lines that say what is out of sight, when the list is longer than the window."""
        return [line.strip() for line in re.findall(r"^ [↑↓] .*", self.left(), re.M)]

    def glare(self):
        """Backgrounds in the sidebar that are brighter than any label: a selection must never be a white block."""
        colours = set(re.findall(r"48;2;(\d+;\d+;\d+)", "\n".join(line.split("│")[0] for line in self.screen(True).splitlines())))
        return sorted(c for c in colours if min(map(int, c.split(";"))) >= 180)

    def here(self, tab):
        """Whether the tab or card with this text is the one that says "here", in blue."""
        lines = self.left().split("\n")
        for i, line in enumerate(lines):
            if re.search(r"\bhere *$", line) and self.coloured("here", BLUE):
                if line[1:2] != "▌":
                    return tab in line
                top = i         # on a card, "here" ends the line of the status; its tab is on the lines above that
                while top and lines[top - 1][1:2] == "▌" and not any(word in lines[top - 1] for word in STATUSES):
                    top -= 1
                return tab in "\n".join(lines[top:i + 1])
        return False

    def heading(self, name):
        """Whether Urgent is open and has a group with this heading."""
        return bool(re.search(f"^ {name} *$", self.left(), re.M))

    def word(self, tab):
        """The status that the line of this tab says."""
        lines = self.left().split("\n")
        at = next((i for i, line in enumerate(lines) if re.search(r"^[ █][▌ ] " + re.escape(tab) + r"\b", line)), None)
        if at is None:
            return ""
        for line in lines[at:at + 3]:           # on a card the status is on the line under the tab
            found = [word for word in STATUSES if word in line]
            if found or line[1:2] != "▌":
                return found[0] if found else lines[at]
        return lines[at]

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

    def keyboard(self, word="Enter open", wait=9):
        """Move the keyboard to the sidebar, and wait until it is really there before typing on. The word is one that it shows only then."""
        self.wait_for(f"a sidebar without '{word}'", lambda: word not in self.left(), wait)      # it may still show the keys from last time
        self.type(LEAD)
        self.type("a")
        self.wait_for(f"the keyboard in the sidebar, with '{word}'", lambda: self.in_sidebar() and word in self.left() and self.selected(), wait)

    def back(self, word="Enter open", wait=9):
        self.type("\x1b")
        self.wait_for(f"the keyboard in tmux, and a sidebar without '{word}'",
                      lambda: not self.in_sidebar() and word not in self.left(), wait)      # the list is drawn without the keyboard too, because the next step reads it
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
        where = lambda: next(((i, line.index(text) + 2) for i, line in enumerate(self.left().split("\n"), 1) if text in line), (0, 2))
        spot = where()                      # on the text itself, because several tabs can share a line
        for _ in range(20):                 # a slow computer may still be drawing: click where the text has stayed. A change that the list has yet to read cannot be seen here: wait for that before the click
            time.sleep(0.05)
            row, column = where()
            if (row, column) == spot:
                break
            spot = row, column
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
    fire = lambda pane, event, name=None, **more: w.fire(pane, name or "Stop", event if name is None else None, **more)

    def after(label, want, name, **more):
        fire(one, None, name, **more)
        w.same(label, w.inner("display", "-p", "-t", one, "#{@claude_state}|#{@claude_why}"), want)

    note = lambda key: w.inner("display", "-p", "-t", one, "#{@claude_" + key + "}")
    after("a new session is idle", "idle|", "SessionStart", source="startup")
    after("a message sets Working", "work|", "UserPromptSubmit")
    after("a permission request sets Needs you", "needs|Allow this command?", "PermissionRequest",
          tool_name="Bash", tool_input={"command": "npm run build; echo #{x}", "description": "Build the page;"})
    after("the name of a file has unsafe characters removed", "needs|Allow the edit to notes,1.txt?", "PermissionRequest", tool_name="Write", tool_input={"file_path": "notes;#1.txt"})
    after("and the next request takes its place", "needs|Allow this command?", "PermissionRequest", tool_name="Bash", tool_input={"command": "npm run build"})
    after("a subagent finishing does not hide the request", "needs|Allow this command?", "PostToolBatch", agent_id="sub1")
    after("a late notification keeps the reason", "needs|Allow this command?", "Notification", notification_type="permission_prompt", message="x")
    after("tools finishing clears the request", "work|", "PostToolBatch")
    after("a background helper still counts as working, and the note says what it waits for", "work|1 still running in background", "Stop", background_tasks=[{"type": "subagent"}])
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
        # the usual case: the Claude around it is known, and working
        fire(two, None, "SessionStart", source="startup", session_id="outer")
        fire(two, None, "UserPromptSubmit", session_id="outer", prompt="Compare the two offers")
        fire(two, None, "PreToolUse", session_id="outer", tool_name="Bash", tool_input={"command": "claude -p 'Read them'"})
        kept = lambda: (w.inner("show", "-p", "-t", two), w.kept(two))
        before = kept()
        for name, more in (("SessionStart", dict(source="startup")), ("UserPromptSubmit", dict(prompt="Read them")), ("PreToolUse", dict(tool_name="Read", tool_input={"file_path": "/a"})),
                           ("TaskCreated", dict(task_id="1", task_subject="x")), ("PostToolBatch", dict(tool_calls=[{"tool_name": "Edit", "tool_input": {"file_path": "/a"}}])),
                           ("Stop", dict(last_assistant_message="Read")), ("SessionEnd", dict(reason="exit"))):
            event = json.dumps(dict(more, hook_event_name=name, session_id="inner"))
            subprocess.run([str(w.home / "as/claude"), "-c", f"bash -c {shlex.quote(call)}; true"], input=event, text=True, env=env)
        w.same(f"nothing that it does changes what is known about the Claude around it, {how}", kept(), before)
        fire(two, None, "SessionEnd")

    # The shapes of these fields come from web pages. One that turns out to be different costs that fact, never the status.
    fire(two, None, "SessionStart", source="startup")
    for want, name, more in (("work", "UserPromptSubmit", dict(prompt=["x"])), ("needs", "PermissionRequest", dict(tool_name="AskUserQuestion", tool_input={"questions": "Tea or coffee?"})),
                             ("work", "PostToolBatch", dict(tool_calls=[{"tool_name": "TodoWrite", "tool_input": {"todos": "x"}}, "x"])),
                             ("needs", "PermissionRequest", dict(tool_name="Bash", tool_input="x")), ("work", "PostToolBatch", dict(tool_calls="x")),
                             ("done", "Stop", dict(session_crons=["x"], background_tasks="x", last_assistant_message=["x"])), ("work", "UserPromptSubmit", dict(prompt="x")),
                             ("work", "Stop", dict(background_tasks=["x", {"type": "subagent"}], session_crons=5)), ("needs", "StopFailure", dict(error=["x"], last_assistant_message=5)),
                             ("work", "UserPromptSubmit", dict(prompt="x")), ("work", "TaskCreated", dict(task_id=["x"], task_subject=5)), ("work", "PreToolUse", dict(tool_name=["x"], tool_input=["x"])),
                             ("done", "Interrupt", dict(source=["x"])), ("needs", "Notification", dict(notification_type="permission_prompt", message=["x"])), ("idle", "SessionStart", dict(source=["x"]))):
        fire(two, None, name, **more)
        w.same(f"{name} with fields of another shape still says {want}: {json.dumps(more)}", w.state(two), want)


    m = load_program(w, "claude_sidebar_hooks")
    m.doing = lambda *_: 1 // 0
    found = m.event({"hook_event_name": "PreToolUse", "tool_name": "Read", "session_id": "s1", "cwd": "/srv"}, 0)
    w.same("also when working out the details fails altogether", (found["what"], found["agent"], found["sid"], "doing" in found), ("before_tool", "main", "s1", False))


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
    want = ["client-app", "1 dev", "2 cmd", "remote", "1 zsh", "writing", "1 main", "Blog outline", "Website tracker", "2 ai-notes", "Research notes"]
    order = lambda: re.findall("|".join(want), w.left())
    zoomed = lambda: w.at() + " " + w.inner("list-clients", "-F", "#{window_zoomed_flag}")
    w.check("lists every session, its tabs and the Claudes in them", lambda: order() == want)
    w.claude("writing:main.2", "needs", ago=130, why="Bash: Build the page")
    w.check("a waiting Claude shows its reason", lambda: "Bash: Build the page" in w.left())
    top = lambda: [line.rstrip() for line in w.left().split("\n")[1:3]]       # the two lines of the summary
    places = lambda first, second: (" " + first.ljust(19) + second).rstrip()   # each count has a place of its own
    w.check("the summary counts who is waiting, each status by its full name", lambda: top() == [places("Needs you 1", "Finished 2"), ""])
    w.check("nothing moves when a status changes", lambda: order() == want)
    w.claude("writing:main.2", "work", ago=130)
    w.check("a count of zero leaves its place empty, and the others stay where they were", lambda: top() == [places("", "Finished 2"), places("", "Working 1")])
    w.claude("writing:ai-notes.1", "done", ago=2400, seen=True)
    w.check("your turn and who works share the second line", lambda: top() == [places("", "Finished 1"), places("Your turn 1", "Working 1")])
    w.claude("writing:main.1", "work", ago=20)
    w.claude("writing:ai-notes.1", "work", ago=20)
    w.check("when nobody waits it says so, with who works in the same place", lambda: top() == [places("Nobody is waiting", "Working 3"), ""])
    w.claude("writing:main.1", "done", ago=3700)
    w.claude("writing:ai-notes.1", "done", ago=2400)
    w.claude("writing:main.2", "needs", ago=130, why="Bash: Build the page")
    until(lambda: top() == [places("Needs you 1", "Finished 2"), ""])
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
    time.sleep(0.6)
    w.record(w.heading("Needs you") and not w.in_sidebar(), "a click on the view that is open changes nothing")
    w.click("Map")
    w.check("a click on Map returns to the Map", lambda: "2 cmd" in w.left() and not w.heading("Needs you"))
    w.click("Finished")
    w.check("a click on a count at the top goes to the one of that status that waited longest", lambda: w.at() == "writing:main.1")
    w.click("remote")
    until(lambda: w.at() == "remote:zsh.1")
    w.term("resize-window", "-t", "term", "-x", 160, "-y", 9)
    edge = lambda arrow: next((line for line in w.edges() if line.startswith(arrow)), "")
    w.check("a short window says who is out of sight below, most urgent first", lambda: edge("↓") == "↓ Needs you 1, below")
    w.check("in the colour of that status", lambda: any("↓" in line and "38;2;" + PEACH in line.split("↓")[0] for line in w.screen(True).splitlines()))
    w.check("and where you are stays in sight", lambda: w.here("1 zsh"))
    for _ in range(8):
        w.type("\x1b[<65;8;4M")
    w.check("scrolling reaches the last row", lambda: "2 ai-notes" in w.left() and not edge("↓"))
    w.check("and then says that there is more above", lambda: re.fullmatch("↑ (more|1 Claude|Finished 1,) above", edge("↑")))
    w.check("the summary stays visible while scrolled", lambda: "Needs you 1" in w.left().split("\n")[0])
    w.click("2 ai-notes")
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
    w.session("start", "home", folder=w.home / "work/folder")
    w.inner("split-window", "-t", "alpha:main", SLEEP)
    w.claude("alpha:main.1", "needs", "Website tracker", 130, "Bash: Build the page")
    w.claude("alpha:main.2", "work", "Other work", 5)
    w.claude("alpha:research.1", "done", "Research notes", 2400)
    w.claude("beta:dev.1", "done", "Beta task", 60)
    w.claude("old:zsh.1", "idle", "Old chat")
    w.open("start")
    w.check("statuses are written out in words", lambda: all(word in w.left() for word in ("Needs you", "Working", "Finished", "Idle")))
    w.check("Needs you stands out with a filled label", lambda: w.coloured("Needs you", PEACH))
    w.check("how much a card is filled says how much it wants you: Needs you and Finished coloured, Working hardly at all",
            lambda: w.coloured("Website tracker", CARD["needs"]) and w.coloured("Other work", CARD["work"])
            and w.coloured("Research notes", CARD["done"]) and not any(w.coloured("Old chat", c) for c in CARD.values()))
    w.check("the hint says where the shortcut goes right now, with your own tmux prefix", lambda: "Ctrl-a u goes to Needs you" in w.left())
    w.check("and names that status in its colour", lambda: any("goes to" in line and "38;2;" + PEACH in line.split("goes to")[1].split("│")[0] for line in w.screen(True).splitlines()))
    w.check("without the menu, the second hint is the key for the keyboard", lambda: "Ctrl-a a keyboard to this list" in w.left())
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
    w.inner("select-pane", "-t", "alpha:main.1", "-T", "✳ Website tracker for the spring campaign")
    until(lambda: "Website tracker for" in w.left())
    w.go_to("Website tracker")
    w.ask_to_close()
    w.check("closing one that waits for you says that it still needs an answer", lambda: "It still needs an answer" in w.left())
    w.check("a long name is shortened before the question mark, which stays", lambda: re.search(r"Close Website tracker for th…\? *$", w.left(), re.M))
    w.type("n")
    w.inner("select-pane", "-t", "alpha:main.1", "-T", "✳ Website tracker")
    until(lambda: "Website tracker for" not in w.left())        # the shorter title makes its card a line shorter. Aimed before the list shows that, the click could land one row too low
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
    w.inner("switch-client", "-c", w.client(), "-t", "start")
    until(lambda: w.at().startswith("start:"))
    w.keyboard()
    w.type("n")
    w.check("n asks for a session name", lambda: "New session name:" in w.screen())
    w.type("fresh")
    w.type("\r")
    w.check("and opens the new session", lambda: w.at().startswith("fresh:"))
    w.check("in the folder of the tab you were in, not in the home folder",
            lambda: w.inner("display", "-p", "-t", "fresh:", "#{pane_current_path}") == os.path.realpath(w.home / "work/folder"))
    w.inner("rename-window", "-t", "fresh:", "tea, 50% ##1")
    until(lambda: "tea, 50% #1" in w.left())
    w.keyboard()
    w.go_to("tea, 50% #1")
    w.type("r")
    until(lambda: "Rename tab:" in w.screen())
    w.type(" ok\r")
    w.check("a name with a comma, % or # comes back whole when you rename it", lambda: w.tabs("fresh") == ["tea, 50% #1 ok"])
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
    w.term("resize-window", "-t", "term", "-x", 160, "-y", 14)
    w.check("cards shrink when space is short: the texts go, the tabs stay, and nothing scrolls",
            lambda: "The report is" not in w.left() and "A title that" not in w.left() and all(tab in w.left() for tab in ("2 one", "3 two", "4 three", "1 dev"))
            and not w.edges())
    w.term("resize-window", "-t", "term", "-x", 160, "-y", 60)
    w.check("and grow back", lambda: "The report is" in w.left())
    w.keyboard()
    w.check("with nobody waiting, the oldest unread answer is selected", lambda: "A title that" in w.selected())
    w.check("the selected card keeps its status colour", lambda: "▌" in w.selected() and w.coloured("Finished", "166;227;161"))
    w.check("and is marked by a light block in the margin, on its own colour a little lighter",
            lambda: all(line.startswith(" ▌") for line in w.selected().split("\n")) and not w.coloured("A title that", CARD["done"]))
    w.same("nothing on screen is a white block", w.glare(), [])
    w.go_to("Invoices")
    w.check("a selected working Claude shows your whole request, in its card", lambda: "You asked: tidy the invoice export" in w.flat())
    w.same("still without a white block", w.glare(), [])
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
    w.check("in a short window the selected card shows its answer first, and your request only if there is room for it",
            lambda: "The second answer in short" in w.flat() and "You asked" not in w.flat().split("The second answer")[0] and not w.edges())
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
    w.claude("alpha:four.1", "needs", "Fourth task", 100, "Tea or coffee?", kind="question")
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
            lambda: all(text in w.flat() for text in ("The first answer", "Read plan.md and do it")) and "Documents" not in w.flat())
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
    w.check("a note says how to take that back", lambda: "Dismissed. d again brings it back" in w.flat())
    w.type("d")
    w.check("d again brings back one that was stopped by an error, as it was", lambda: w.word("6 five") == "Needs you" and w.state("alpha:five.1") == "needs")
    w.go_to("3 two")
    w.type("d")
    w.check("and an answer comes back as Your turn, where it can be read again", lambda: w.word("3 two") == "Your turn" and "The second answer" in w.flat())
    w.type("d")
    until(lambda: w.word("3 two") == "Idle")
    w.go_to("6 five")
    w.type("d")
    until(lambda: w.word("6 five") == "Idle")
    w.go_to("1 home")
    w.type("d")
    w.check("d on a tab without a Claude says what it is for", lambda: "Select a Claude to dismiss" in w.left())
    w.go_to("5 four")
    w.type("d")
    w.check("but not one that still needs an answer", lambda: "It still needs an answer" in w.left() and w.word("5 four") == "Needs you")
    w.same("and it leaves the others alone", w.word("4 three"), "Finished")
    w.claude("alpha:four.1", "work", "Fourth task", 2, "usage limit", paused=1, until=int(time.time()) + 3600)
    until(lambda: w.word("5 four") == "Working")
    for _ in range(2):
        w.type("d")
    w.check("nor one that waits for a usage limit and goes on by itself", lambda: "It is still working" in w.left())
    time.sleep(0.3)
    w.same("which stays as it was, also when you press it twice", (w.state("alpha:four.1"), w.option("alpha:four.1", "paused")), ("work", "1"))
    w.claude("alpha:four.1", "needs", "Fourth task", 1, "Tea or coffee?", kind="", paused="", until="")
    until(lambda: w.word("5 four") == "Needs you")
    w.type("d")
    w.check("nor one whose question was stored by an older version, which did not say that it is one", lambda: "It still needs an answer" in w.left() and w.state("alpha:four.1") == "needs")
    w.claude("alpha:four.1", "needs", "Fourth task", 1, "Your limit is over. Press Enter to go on", kind="", paused="", until="", sid="talk-four")
    until(lambda: "Your limit is over" in w.flat())
    w.type("d")
    w.check("one that stopped for any other reason can be dismissed, whatever the words are", lambda: w.word("5 four") == "Idle")
    w.type("d")
    w.check("and comes back as it was", lambda: w.word("5 four") == "Needs you" and w.state("alpha:four.1") == "needs")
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

    call = lambda *args: (lambda done: (done.stdout, done.stderr, done.returncode))(
        subprocess.run([w.program, *args], env=w.env, capture_output=True, text=True, timeout=15))
    w.same("next --say prints who is up next: state, session, tab number, tab name and title, with tabs between them",
           call("next", "--say", w.client()), ("needs\tbeta\t2\te\tOld question\n", "", 0))
    w.same("it says the same without the name of a client, for the window you used last", call("next", "--say")[0], "needs\tbeta\t2\te\tOld question\n")
    w.same("and it opens nothing", w.at(), "alpha:home.1")
    w.same("needs me, then Finished, then Your turn, and the longest wait first, so asking gave nobody's turn away", "".join(press() for _ in range(7)), "ebgafdi")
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
    w.same("next --say prints nothing when nobody waits, and still ends well", call("next", "--say", w.client()), ("", "", 0))
    call("tab", "3", w.client())
    w.check("tab 3 opens tab number 3 of the session you are in", lambda: w.at() == "alpha:b.1")
    until(lambda: "Nobody" not in w.screen())
    w.same("tab 9 ends well too", call("tab", "9", w.client()), ("", "", 0))
    w.check("and says in tmux's message line that this session has no tab 9", lambda: "This session has no tab 9." in w.screen())
    w.same("staying where you are", w.at(), "alpha:b.1")
    started = time.monotonic()
    until(lambda: "This session has no tab" not in w.screen(), 6)
    w.record(1.0 < time.monotonic() - started < 3.5, f"the message stays for two seconds: {time.monotonic() - started:.1f}")
    elsewhere = dict(w.env, CLAUDE_SIDEBAR_SERVER="cst-no-tmux-here")
    quiet = [subprocess.run([w.program, *args], env=elsewhere, capture_output=True, text=True, timeout=15) for args in (("next", "--say"), ("tab", "2"))]
    w.same("without tmux both say nothing and end well", [(done.stdout, done.stderr, done.returncode) for done in quiet], [("", "", 0)] * 2)
    w.inner("select-window", "-t", "alpha:d")
    until(lambda: w.at() == "alpha:d.1")
    w.claude("alpha:d.1", "done", "Seen a while ago", 10, seen=True)
    until(lambda: "Nobody" not in w.screen())
    w.type(LEAD)
    w.type("u")
    w.check("if only the one in front of you waits, it says that", lambda: "Only this Claude is waiting for you" in w.screen())
    w.same("and next --say has nobody to name", call("next", "--say", w.client()), ("", "", 0))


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
    cut = [text for _, state, _, title, _, why, said in CLAUDES if state != "idle" for text in (title, why, said) if text not in w.flat()]
    free = 60 - 4 - max(counts.values())            # rows between the list and the four lines at the bottom
    w.record(free < 3 or not cut, f"no text is cut while rows are free: the Map takes {max(counts.values())} of 60 lines, and {len(cut)} texts are cut", str(cut))
    w.same("and the list does not move when you switch tabs", len(set(counts.values())), 1)
    rows = lambda: [i for i, line in enumerate(w.left().split("\n")) if re.search(r"^ [▌ ] ?\d \w", line)]
    before = rows()
    w.inner("switch-client", "-c", w.client(), "-t", "travel-app:map")
    until(lambda: w.word("1 map") == "Your turn")
    w.same("nor when a Finished one becomes Your turn, because you looked at its answer", rows(), before)
    w.claude("travel-app:map.1", "done", ago=130)
    w.inner("switch-client", "-c", w.client(), "-t", "webshop:logs")
    until(lambda: w.word("1 map") == "Finished" and w.here("4 logs"))
    w.record(all(text in w.left() for text in ("as it is", "today?")), "the whole question can be read")
    w.record("Here is the list, sorted by" in w.left(), "with this much room, one that is Your turn reminds you of its answer")
    w.record("~/" not in w.left() and "/docs" not in w.left(), "no line is spent on a path")
    w.term("resize-window", "-t", "term", "-x", 160, "-y", 47)        # a laptop screen
    until(lambda: len(w.left().split("\n")) == 47)
    w.keyboard()
    seen, picked, scrolled = [], lambda: re.sub("[▁-▇]", "", w.white()), []     # without the bars, which move by themselves
    while picked() not in seen and len(seen) < 40:
        seen.append(picked())
        scrolled += w.edges()
        w.type("j")
        until(lambda: picked() not in ("", seen[-1]), 2)
    w.same("the keyboard reaches 4 sessions and 10 tabs, 6 of them with a Claude", len(seen), 14)
    w.same("and with 5 cards in 47 rows the list never scrolls while the keyboard moves through it", scrolled, [])
    w.back()
    w.term("resize-window", "-t", "term", "-x", 160, "-y", 60)
    for tab in tabs:
        index = DAY[tab.split(":")[0]].index(tab.split(":")[1]) + 1
        w.click(f"{index} {tab.split(':')[1]}")
        w.check(f"a click opens {tab}", lambda: w.at() == tab + ".1")
    w.claude("travel-app:map.1", "done", ago=5)
    w.inner("switch-client", "-c", w.client(), "-t", "webshop:orders")
    w.click("Urgent")
    until(lambda: w.heading("Finished"))
    w.check("Urgent says in full where each one is: its tab, and its session on the line below",
            lambda: all(re.search(place, w.flat()) for place in ("checkout webshop", "map travel-app", "trips notes", "orders webshop")))
    for lines in (44, 36, 30, 26):
        w.term("resize-window", "-t", "term", "-x", 160, "-y", lines)
        for view, last, other in (("Urgent", "  backup", "Map"), ("Map", "4 logs", "Urgent")):
            w.check(f"in {lines} lines the whole {view} still fits", lambda: last in w.left() and not w.edges() and "checkout" in w.left())
            w.click(other)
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
    side = w.home / "notify-sidebar.log"
    w.frame("pipe-pane", "-t", ":.0", "cat >> " + shlex.quote(str(side)))
    sparks = lambda: len(re.findall("[·✧✦] Finished", side.read_text(errors="replace") if side.exists() else ""))
    w.claude("alpha:one.1", "done", "Task one", 13 * 3600, said="The answer of yesterday")      # as after a restart, when old statuses are put back
    until(lambda: "The answer of" in w.left())
    time.sleep(2.3)
    w.same("an answer of hours ago that turns up again is not announced as new", (len(sent()), sparks()), (4, 0))
    status("four", "work")
    until(lambda: "Working 1" in w.left())
    status("four", "done", said="Done while you were away")
    w.check("one that finishes while you are elsewhere is announced", lambda: "Finished: Task four;Done while you were away" in sent())
    time.sleep(2.3)
    w.same("but its card keeps its light for when you are back", sparks(), 0)
    w.type("\x1b[I")
    until(w.focused)
    w.check("and lights up when you look at the window again", sparks, 3)
    w.record("777" not in w.screen(), "no stray text on the screen")


def names(w):
    """What a card is called: the tab you named, or the title of the conversation where nobody named the tab."""
    log = w.home / "names-terminal.log"
    sent = lambda: re.findall(r"\x1b\]777;notify;([^\x07\x1b]*)", log.read_text(errors="replace") if log.exists() else "")
    title = lambda: w.term("display", "-p", "-t", "term", "#{pane_title}")
    w.session("webshop", "invoice-export-per-client", "zsh", "brief-notes", "home")
    w.inner("new-window", "-d", "-t", "webshop:", SLEEP)            # no name given: tmux calls the tab after the program in it
    w.session("notes", "trips")
    w.inner("new-window", "-d", "-t", "notes:", SLEEP)
    w.claude("webshop:1.1", "work", "Invoice export as one PDF", 60)
    w.claude("webshop:2.1", "work", "Refund mails arrive twice", 60)
    w.claude("webshop:3.1", "work", "brief-notes", 60, task="yes, do that please")
    w.claude("webshop:5.1", "work", "Show train delays", 60)
    w.claude("notes:1.1", "idle", "Packing list")
    w.claude("notes:2.1", "idle", "Dark mode", 5)       # a few seconds older than the one above. Urgent lists idle ones newest first, and with the same age the two swapped whenever the clock went to the next second between them
    w.open("webshop:home")
    w.term("pipe-pane", "-t", "term", "cat >> " + shlex.quote(str(log)))
    w.check("a tab name of 25 letters is shown whole in the 34 columns", lambda: " ▌ 1 invoice-export-per-client " in w.left() and w.width() == 34)
    w.check("with its status on the line below, and then the title", lambda: w.word("1 invoice-export-per-client") == "Working" and "Invoice export as one PDF" in w.left())
    w.check("where tmux named the tab after a program, the title of the conversation takes its place",
            lambda: " ▌ 5 Show train delays " in w.left() and "sleep" not in w.left() and w.word("5 Show train delays") == "Working")
    w.check("and so it does in a tab that is called after a shell", lambda: " ▌ 2 Refund mails arrive twice " in w.left() and "zsh" not in w.left())
    w.same("such a card says its title once, not again below the status", [w.flat().count(text) for text in ("Show train delays", "Refund mails arrive twice")], [1, 1])
    w.check("a Claude that has the name you gave its tab shows that name once, and your last message does not take its place",
            lambda: " ▌ 3 brief-notes " in w.left() and w.flat().count("brief-notes") == 1 and "▌ yes, do that" not in w.left())
    w.check("with rows to spare, a working one says in one grey line what you asked", lambda: "▌ You asked: yes, do that…" in w.left())
    w.check("an idle Claude is called by its tab, or by its title where the tab has no name", lambda: re.search("1 trips +Idle", w.left()) and re.search("2 Dark mode +Idle", w.left()))
    w.click("Urgent")
    until(lambda: w.heading("Idle"))
    w.check("and it has the same name in Urgent", lambda: re.search(r"^ Idle *\n   trips +now *\n   Dark mode +now *$", w.left(), re.M) and "Packing list" not in w.left())
    w.check("there too the name you chose leads its card, above its session", lambda: re.search("▌ brief-notes *\n *▌ webshop", w.left()) and "▌ yes, do that" not in w.left())
    w.click("Map")
    until(lambda: not w.heading("Idle"))
    w.type("\x1b[O")
    until(lambda: not w.focused())
    w.claude("webshop:3.1", "done", "brief-notes", 0, task="yes, do that please", said="All of it is done.")
    w.check("the notification says the name you gave it", lambda: "Finished: brief-notes;All of it is done." in sent())
    w.check("and so does the title of the window", lambda: title() == "Finished: brief-notes")
    w.type("\x1b[I")
    until(w.focused)
    w.keyboard()
    w.go_to("3 brief-notes")
    w.check("your last message can still be read when you select it", lambda: "You asked: yes, do that please" in w.flat())
    w.back()
    w.claude("webshop:2.1", "needs", "Refund mails arrive twice", 30, "Bash: echo $HOME/notes")
    w.check("a dollar sign in a command is shown as it is, without a backslash before it", lambda: "▌ Bash: echo $HOME/notes " in w.left() and "\\" not in w.left())
    w.claude("webshop:1.1", "work", "Invoice export as one PDF", 60, "1 still running in background")
    w.check("a working one whose turn ended while a helper still runs says so on its card", lambda: "▌ 1 still running in background " in w.left())
    w.claude("webshop:1.1", "done", "Two\x85lines\u2028in a title", 60, said="\u26a0\ufe0f mind the \u2764\ufe0f gap")
    w.check("a title with a rare line break in it does not make its tab disappear", lambda: "1 invoice-export" in w.left() and "Two lines in a title" in w.left())
    w.check("signs without a width of their own are left out, because they leave stray letters behind", lambda: "▌ \u26a0 mind the \u2764 gap  " in w.left() and "\ufe0f" not in w.left())
    w.inner("rename-window", "-t", "webshop:2", "\U0001f680")
    w.check("a tab that you named with only a picture keeps that name", lambda: "▌ 2 \U0001f680 " in w.left())
    w.inner("rename-session", "-t", "webshop", "shop $b")
    w.check("a session with a dollar sign in its name still says where you are", lambda: "$b" in w.left() and w.here("4 home"))


def poke(w):
    """The blue card follows you at once, because tmux tells the list when you go to another tab."""
    w.session("alpha", "home", "one", "two", "three")
    w.claude("alpha:one.1", "work", "Task one", 60)
    w.claude("alpha:three.1", "done", "Task three", 20, said="Ready")
    w.open("alpha")
    run = lambda **more: subprocess.run([w.program, "poke"], env=dict(w.env, **more), capture_output=True, text=True, timeout=15)
    started = time.monotonic()
    quiet = run(CLAUDE_SIDEBAR_OUTER="cst-no-frame")
    w.same("poke says nothing and ends well when no sidebar is open", (quiet.stdout, quiet.stderr, quiet.returncode), ("", "", 0))
    w.record(time.monotonic() - started < 1 and subprocess.run([TMUX, "-L", "cst-no-frame", "has-session"], env=w.env, capture_output=True).returncode,
             "quickly, and without starting anything")
    hooked = w.inner("show-hooks", "-g") + "\n" + w.inner("show-hooks", "-gw")
    w.same("your tmux settings call it when you go to another tab, session or split",
           [event for event in ("session-window-changed", "client-session-changed", "window-pane-changed") if re.search(rf"^{event}\[90\] .*poke", hooked, re.M)],
           ["session-window-changed", "client-session-changed", "window-pane-changed"])

    unit = w.pace()

    def follow(tab):
        """Seconds from going to a tab until the sidebar says "here" on it."""
        time.sleep(0.15)        # the list has just shown the last tab, so by itself it looks again most of a second from now
        started = time.monotonic()
        w.inner("select-window", "-t", "alpha:" + tab.split()[1])
        while not w.here(tab) and time.monotonic() < started + 3:
            time.sleep(0.02)    # without a pause, looking here takes the processor away from the list, and a slow computer seems slower than it is
        return time.monotonic() - started

    times = [follow(tab) for tab in ("3 two", "1 home", "3 two", "1 home", "3 two", "1 home", "3 two")]
    middle, each = statistics.median(times), " ".join(f"{t * 1000:.0f}" for t in times)
    w.record(middle < 0.7, f"the blue card follows you to another tab sooner than the list's own look, once a second, could show it: {middle * 1000:.0f} ms, the middle of 7", each)
    most = max(0.25, 13 * unit)         # measured on 27 Dec 2026: 4 to 5 times on a fast Linux computer, 7 in the container with tmux 3.8a, and up to 11 when that got only 0.6 of a processor
    w.record(middle < most, f"and within {most * 1000:.0f} ms: a quarter of a second, or on a slow computer 13 times what it needs to start Python once and ask tmux twice, which took {unit * 1000:.0f} ms", each)
    time.sleep(0.35)
    w.inner("select-window", "-t", "alpha:three")
    for _ in range(3):
        run()
        time.sleep(0.05)
    w.same("looking again that often does not make an answer count as seen before you could read it", w.inner("display", "-p", "-t", "alpha:three.1", "#{@claude_seen}"), "")
    w.check("it becomes Your turn after the usual moment", lambda: w.word("4 three") == "Your turn", 3)
    w.keyboard()
    w.go_to("2 one")
    w.ask_to_close()
    run()
    time.sleep(0.5)
    w.record("Close " in w.left() and w.in_sidebar(), "a poke changes nothing while the sidebar asks you something")
    w.type("n")
    w.back()


def leave(w):
    """What you read after you left, and the hint for the menu where that is installed."""
    w.session("one", "a", "b")
    w.session("two", "c")
    w.session("three", "d")
    w.claude("one:a.1", "work", "First", 60)
    w.claude("one:b.1", "work", "Second", 60)
    w.claude("two:c.1", "needs", "Third", 60, "Tea or coffee?")
    other = w.home / "home-with-menu"
    (other / ".local/bin").mkdir(parents=True)
    (other / ".local/bin/claude-menu").write_text("#!/bin/sh\n")
    link_tmux_files(other)
    dead = lambda: w.term("display", "-p", "-t", "term", "#{pane_dead}") == "1"

    def detach():
        w.type(LEAD)
        w.type("d")
        until(lambda: w.frame("list-sessions") is None and dead())

    w.open("three", HOME=str(other))
    w.check("where the menu is installed, the hint under the list names its key", lambda: "Ctrl-a Space menu" in w.left() and "keyboard to this list" not in w.left())
    w.keyboard()
    w.type("r")
    w.check("with a menu from before the box, r asks at the bottom", lambda: "Rename " in w.screen())
    w.type("\x1b")
    until(lambda: "Rename " not in w.screen())
    (other / ".local/bin/claude-menu").write_text((TOOL.parent / "claude-menu/claude-menu").read_text())
    (other / ".local/bin/claude-menu").chmod(0o755)
    w.keyboard()
    w.go_to("^ one")
    w.type("r")
    w.check("with this menu, r asks in its box, with the name it has", lambda: "Name this session" in w.screen() and re.search("│ +one +│", w.screen()) and "Enter save" in w.screen())
    w.type("\x15")
    w.type("first\r")
    w.check("and renames the session that was selected, not the one you are in", lambda: w.has("first") and w.has("three") and "Enter save" not in w.screen())
    w.inner("rename-session", "-t", "=first", "one")
    until(lambda: re.search("^ one", w.left(), re.M))
    w.keyboard()
    w.go_to("^ three")
    w.type("j")
    until(lambda: "1 d" in w.selected())
    w.type("r")
    until(lambda: "Name this tab" in w.screen())
    w.type("!\r")
    w.check("on a tab, r renames that tab", lambda: w.tabs("three") == ["d!"])
    w.keyboard()
    w.type("n")
    w.check("n asks for the name of a new session in the same box", lambda: "Name the new session" in w.screen() and "Enter create" in w.screen())
    w.type("four\r")
    w.check("then you are in it, and choose a Claude for its first tab, as from the menu", lambda: w.at().startswith("four:") and "New Claude in" in w.screen())
    w.type("q")
    w.inner("switch-client", "-c", w.client(), "-t", "=three")
    w.inner("kill-session", "-t", "=four")
    detach()
    w.check("after leaving you read what keeps running", lambda: "You left the sidebar. 3 sessions keep running: 2 Claudes working, 1 needs you." in w.screen())
    w.check("and how to go back", lambda: "To go back, type claude-sidebar and press Enter." in w.screen())
    for name in ("two", "three"):
        w.inner("kill-session", "-t", name)
    w.claude("one:a.1", "done", "First", 60, said="Done")
    w.claude("one:b.1", "idle", "Second")
    w.open("one")
    detach()
    w.check("one session and one Claude are said as one", lambda: re.search(r"You left the sidebar\. 1 session keeps running: 1 Claude finished\. *$", w.screen(), re.M))
    w.inner("kill-server")
    until(lambda: w.inner("list-sessions") is None)
    w.start(w.program + " open")
    until(lambda: "Urgent" in w.left() and w.client())
    w.type("exit\r")
    w.check("closing your last tab ends the sidebar too", lambda: w.frame("list-sessions") is None and w.inner("list-sessions") is None and dead())
    w.record("You left" not in w.screen() and "keep" not in w.screen(), "and then nothing is said, because nothing is left to go back to")


def tabs(w):
    """The browser keys, from the bytes in the installed Ghostty file to your tabs, and closing the last tab of a session."""
    keys = {}
    for line in (w.home / ".config/ghostty/config.ghostty").read_text().splitlines():
        found = re.match(r"keybind = ([^=]+)=text:(.*)", line)
        if found:
            keys[found[1]] = found[2].encode().decode("unicode_escape")
    if MAC:         # there those keys type signs on many keyboards. tmux is set up for them all the same, for a keyboard that sends them
        w.same("on a Mac the Ghostty file leaves Alt and a number alone", [key for key in keys if key.startswith("alt+")], [])
        keys.update({f"alt+{name}{n}": "\x1b" + str(n) for n in range(1, 10) for name in ("", "digit_")})
    else:
        w.same("each Alt and number is bound for both ways a keyboard can name it", [n for n in range(1, 10) if keys.get(f"alt+{n}") != "\x1b" + str(n) or keys.get(f"alt+digit_{n}") != "\x1b" + str(n)], [])
    typed = {name: w.home / f"tabs-{name}.bin" for name in ("first", "second")}
    listen = lambda name: " ".join(map(shlex.quote, [sys.executable, str(HERE / "typed.py"), str(typed[name])]))
    got = lambda name: typed[name].read_bytes() if typed[name].exists() else b""
    w.session("webshop", "first", run=listen("first"), folder=w.home / "work/folder")
    w.inner("new-window", "-d", "-t", "webshop:", "-n", "second", listen("second"))
    w.inner("new-window", "-d", "-t", "webshop:", "-n", "third", SLEEP)
    w.session("blog", "drafts", run="exec sh")
    w.same("tmux reads the whole file of settings without a complaint", w.inner("source-file", "-n", w.home / ".tmux.conf"), "")
    bound = w.inner("list-keys", "-T", "root")
    w.same("Ctrl+Shift+Tab is bound under both names that a tmux gives it: 3.4 says C-S-Tab, 3.8a says C-BTab",
           [name for name in ("C-S-Tab", "C-BTab") if not re.search(rf"^bind-key +-T root +{name} +previous-window$", bound, re.M)], [])
    w.same("where you set extended-keys to always yourself, it stays that way", w.inner("show", "-sv", "extended-keys"), "always")
    w.open("webshop")
    until(lambda: "READY" in w.screen())
    at = lambda: w.at().split(":")[-1][:-2]

    def press(key, pause=0.0):
        """The tab you are in after this key, or the same one if it does not move you."""
        old = w.at()
        w.type(keys[key])
        until(lambda: w.at() != old, 3)
        time.sleep(pause)
        return at()

    w.same("Ctrl+Tab goes to the next tab, and after the last one to the first", [press("ctrl+tab") for _ in range(3)], ["second", "third", "first"])
    w.same("Ctrl+Shift+Tab goes back", [press("ctrl+shift+tab") for _ in range(3)], ["third", "second", "first"])
    w.same("Alt and a number go to that tab", [press("alt+3"), press("alt+digit_1"), press("alt+2")], ["third", "first", "second"])
    w.check("and the list shows it at once", lambda: w.here("2 second"), 0.6)
    w.type(keys["alt+1"] + "straight on")
    until(lambda: got("first").endswith(b"on"), 3)
    w.same("what you type right after it arrives in that tab, and nothing else ever does", (got("first"), got("second")), (b"straight on", b""))
    w.type(keys["alt+9"])
    w.check("a number without a tab says so in plain words", lambda: "This session has no tab 9." in w.screen(), 3)
    w.same("and you stay where you are", at(), "first")
    w.inner("copy-mode", "-t", "webshop:first")
    w.same("the keys work while you are scrolling back too", [press("alt+2"), press("alt+1"), press("ctrl+tab"), press("ctrl+shift+tab")], ["second", "first", "second", "first"])
    w.record("(repeat)" not in w.screen(), "without tmux asking for a repeat count")
    w.inner("send-keys", "-t", "webshop:first", "-X", "cancel")
    w.type(keys["ctrl+shift+t"])
    w.check("Ctrl+Shift+T opens a new tab", lambda: len(w.tabs("webshop")) == 4 and w.at().startswith("webshop:"))
    w.check("in the folder you are in", lambda: w.inner("display", "-p", "-t", "webshop:", "#{pane_current_path}") == str(w.home / "work/folder"))
    w.inner("kill-window", "-t", "webshop:4")
    w.type("\x14\x1b[13;2u")
    enter = (b"\x1b[13;2u", b"\x1b[27;2;13~")       # tmux 3.4 passes Shift+Enter on as it came; 3.8a passes it on in xterm's form, unless told otherwise
    until(lambda: got("first").endswith(enter), 3)
    w.record(got("first") in [b"straight on\x14" + form for form in enter], "Ctrl+T and Shift+Enter still go to the program", repr(got("first")))
    before = w.tabs("webshop"), w.at(), got("first")
    w.keyboard()
    for key in ("ctrl+shift+t", "ctrl+tab", "ctrl+shift+tab", "alt+2"):
        w.type(keys[key])
        time.sleep(0.15)
    w.same("with the keyboard in the list these keys change nothing in your tabs", (w.tabs("webshop"), w.at(), got("first")), before)
    until(lambda: not w.in_sidebar(), 2) or w.back()

    def home(folder):
        """Your settings as tmux reads them with this home folder. The program itself stays: the other groups are using it."""
        w.inner("set-environment", "-g", "HOME", folder)
        w.inner("source-file", w.home / ".tmux.conf")

    (w.home / "home-without").mkdir()
    home(w.home / "home-without")
    for target in ("webshop:third", "blog:drafts", "webshop:first"):
        w.inner("switch-client", "-c", w.client(), "-t", target)
        time.sleep(0.2)
    w.inner("split-window", "-t", "webshop:first", SLEEP)
    w.inner("kill-pane", "-t", "webshop:first.2")
    w.type(keys["alt+2"])
    time.sleep(0.5)
    log = [line for line in (w.inner("show-messages", "-t", w.client()) or "").splitlines() if re.search("returned|not found|No such", line)]
    covered = [pane for pane in w.inner("list-panes", "-a", "-F", "#{pane_in_mode} #{window_name}").splitlines() if pane[0] != "0"]      # where tmux put a message over a tab
    w.same("when the program is missing, going to another tab, session or split says nothing", (at(), covered, log), ("first", [], []))
    home(w.home)

    w.inner("switch-client", "-c", w.client(), "-t", "blog:drafts")
    until(lambda: w.here("1 drafts"))
    time.sleep(0.3)
    w.type("exit\r")
    w.check("closing the last tab of a session shows your other session", lambda: not w.has("blog") and w.at().startswith("webshop:"))
    w.check("with the list still on the screen", lambda: "Urgent" in w.left() and "webshop" in w.left() and "blog" not in w.left() and "exited" not in w.screen())

    # Once more next to settings of yours that say nothing about extended-keys. tmux 3.8a then hands on Ctrl+Shift+T and Ctrl+Shift+Tab only because our lines ask for them
    w.close()
    until(lambda: w.inner("list-sessions") is None)
    w.conf = w.home / "tmux-without-extended-keys.conf"
    w.conf.write_text((w.home / ".tmux.conf").read_text().replace("set -s extended-keys always\n", ""))
    w.session("webshop", "first", "second")
    w.same("where your tmux settings do not set extended-keys, ours turn it on", w.inner("show", "-sv", "extended-keys"), "on")
    w.open("webshop")
    w.type(keys["ctrl+shift+t"])
    w.check("and Ctrl+Shift+T opens a new tab there too", lambda: len(w.tabs("webshop")) == 3 and w.at().startswith("webshop:") and at() not in ("first", "second"))
    w.same("and Ctrl+Shift+Tab goes back", press("ctrl+shift+tab"), "second")


# Made-up Claudes with texts as long as real ones, to see how rows are handed out.
WORK = [("checkout-discount-codes", "Fix the total in the checkout"), ("refund-mails", "Refund mails arrive twice for some customers"),
        ("train-delays-on-the-map", "Show train delays on the map"), ("station-search", "Let people search by station name"),
        ("packing-list-norway", "Packing list for a winter trip in Norway"), ("photo-backup", "Nightly photo backup and restore"),
        ("invoice-export", "Invoice export as one PDF per client"), ("newsletter-signup", "Newsletter signup form with double opt-in"),
        ("price-alerts", "Price alerts by mail"), ("login-with-passkeys", "Login with passkeys"), ("dark-mode", "Dark mode for the settings pages"),
        ("release-notes", "Release notes for version 4.2"), ("search-speed", "Make the search faster"), ("map-legend", "A legend for the map"),
        ("gift-cards", "Gift cards that expire"), ("order-history", "Order history as a table"), ("trip-photos", "Sort the trip photos by day"),
        ("dns-records", "Tidy the DNS records"), ("backup-report", "A weekly report of the backups"), ("station-names", "Station names in two languages")]
ASKED = ["Should the discount be taken off before the gift card is used, or after it, as it is today?", "Bash: rm -rf node_modules and reinstall, 412 packages",
         "The export can group invoices by client or by month. Which one do you want as the default, and should the other stay as an option in the settings?"]
ANSWERS = ["Delayed trains are now red on the map, with the minutes next to them. I tested it with yesterday's data and all checks pass.",
           "Here is the list, sorted by bag. Three things depend on you: do you ski, do you bring a camera, and who carries the stove?",
           "The backup ran every night this month. To restore one folder, use the command at the end of the guide. I also added a check that warns you when a night is missed.",
           "Fixed: the form handler was registered twice. One test added."]
MIXED = ["needs", "done", "turn", "work", "work", "turn", "done", "work", "needs", "work", "turn", "done"]


def moment(states, here=0):
    """What the list knows, made up: one Claude for each status given, spread over four sessions."""
    sessions, agents, now = [], [], int(time.time())
    # What load() and facts() add to that. Nothing in it draws anything today.
    more = {"kind": "", "command": "", "sid": "", "asked": 0, "told": True, "paused": False, "until": 0, "checked": 0, "context": None, "work": "edit", "doing": "", "did": [], "step": "",
            "steps": None, "touched": [0, 0], "folder": "/srv/shop", "top": "/srv/shop", "branch": "main", "shares": "", "quiet": 0, "waits": False, "overdue": None, "moved": 0, "was": "",
            "away": False, "approved": 0, "unanswered": 0, "unseen": False, "changed": [], "asks": [], "entry": ""}
    for i, state in enumerate(states):
        at, (tab, title) = min(i * 4 // len(states), len(sessions)), WORK[i]
        if at == len(sessions):
            sessions.append({"name": list(DAY)[at], "target": f"${at}", "windows": {}, "here": False})
        number = str(len(sessions[at]["windows"]) + 1)
        a = {"target": f"%{i}", "pid": str(1000 + i), "state": state, "why": ASKED[i % 3] if state == "needs" else "", "task": "",
             "said": ANSWERS[i % 4] if state in ("done", "turn") else "", "since": now - 60 * (3 + 7 * i) if state != "idle" else 0, "title": title,
             "session": sessions[at]["name"], "window": tab, "tab": number, "here": i == here, "seen": i == here, "named": True, "name": tab,
             **more, "status": state, "stored": "done" if state == "turn" else state, "checked": now - 60 * (3 + 7 * i) if state == "turn" else 0}
        sessions[at]["windows"][f"@{i}"] = {"name": tab, "index": number, "here": i == here, "agents": [a], "panes": 1, "target": f"${at}:@{i}", "named": True}
        sessions[at]["here"] = sessions[at]["here"] or i == here
        agents.append(a)
    store = {"work": [], "left": [], "notes": [], "today": {"finished": 0, "checked": 0, "waited": 0, "closed": 0}, "yesterday": None}
    return {"now": now, "socket": "", "server": "1", "started": now - 90000, "store": store, "panes": [a["target"] for a in agents], "usage": {}, "client": "/dev/pts/1", "prefix": "Ctrl-a", "sessions": sessions, "agents": agents}


def rows_(w):
    """How rows are handed out. The installed program draws made-up moments here, without tmux, so many cases cost no time."""
    m = load_program(w, "claude_sidebar_drawn")

    def sidebar(data, view="map", cursor=None):
        s = m.Sidebar()
        s.frame.on, s.data, s.view, s.cursor = True, data, view, cursor
        waits = [a for a in data["agents"] if a["state"] in m.WAITING and not a["here"]]
        s.up_next = min(waits, key=lambda a: (m.WAITING.index(a["state"]), a["since"])) if waits else None
        return s

    def screen(s, lines, cols=34):
        return [m.moving(line, 3) for line in s.picture(cols, lines)]

    def look(data, lines, view="map", cursor=None):
        """(rows that stay free above the hints, texts that cannot be read whole, lines that say the list scrolls, where each tab starts)."""
        text = [plain(line) for line in screen(sidebar(data, view, cursor), lines)]
        foot = next(i for i, line in enumerate(text) if line.startswith((" Ctrl-a", " ↑↓")))
        free = next(n for n in range(foot) if text[foot - 2 - n].strip())
        words = " ".join(re.sub("[▌█▄▀▁-▇]", " ", "\n".join(text[:foot])).split())
        cut = [value for a in data["agents"] if a["state"] != "idle"
               for value in ((a["tab"] + " " if view == "map" else "") + a["window"], a["title"], a["why"], a["said"]) if value not in words]
        starts = [next((i for i, line in enumerate(text) if a["window"] in line), None) for a in data["agents"]]
        return free, cut, [line for line in text if re.match(" [↑↓] ", line)], starts

    table = {}
    for view in ("map", "urgent"):
        for lines in (47, 40, 30):
            cases = [look(moment(MIXED[:n]), lines, view) for n in (3, 5, 7, 9, 12)]
            table[view, lines] = cases
            broken = [n for n, (free, cut, edges, _) in zip((3, 5, 7, 9, 12), cases) if edges or (cut and free >= 3)]
            w.record(not broken, f"{view}, {lines} rows, with 3, 5, 7, 9 and 12 Claudes: fewer than 3 rows stay free whenever a text is cut, and nothing scrolls "
                     f"(free rows {' '.join(str(case[0]) for case in cases)}, texts cut {' '.join(str(len(case[1])) for case in cases)})", f"it breaks with {broken} Claudes")
    w.record(all(not case[1] for case in table["map", 47][:1]) and all(case[1] for case in table["map", 30][2:]),
             "the sweep can tell: with 3 Claudes in 47 rows every text is whole, with 7 or more in 30 rows some are cut")
    calm = moment(MIXED[:7], here=0)
    w.same("where you are does not change the size of any card", look(moment(MIXED[:7], here=3), 40)[3], look(calm, 40)[3])
    seen = MIXED[:7]
    seen[1] = "turn"
    w.same("nor does a Finished one that becomes Your turn: it keeps the rows of its answer", look(moment(seen), 40)[3], look(calm, 40)[3])
    five = moment(MIXED[:5])
    reach = sidebar(five)
    reach.picture(34, 47)
    scrolled = [(target, edges) for target in reach.targets for _, _, edges, _ in [look(five, 47, cursor=target)] if edges]
    w.record(len(reach.targets) == 9 and not scrolled, "with 5 Claudes in 47 rows the list never scrolls, whichever of its 9 rows the keyboard is on", str(scrolled))
    bright = lambda line: [c for c in re.findall(r"48;2;(\d+;\d+;\d+)", line) if min(map(int, c.split(";"))) >= 180]
    marked = []
    for target in reach.targets:
        picture = screen(sidebar(five, cursor=target), 47)
        marked.append((sum(plain(line).startswith("█") for line in picture), sum(bool(bright(line)) for line in picture)))
    w.record(all(blocks >= 1 and not glare for blocks, glare in marked), "whatever the keyboard is on has a light block in the margin, and no row is a white block", str(marked))
    opened = [plain(line) for line in screen(sidebar(five, cursor="%0"), 47) if plain(line).startswith("█")]
    w.record(len(opened) >= 6 and "today?" in " ".join(opened), "the card under the keyboard opens up and shows its whole question", "\n".join(opened))

    crowd = ["needs", "turn"] + ["work", "turn"] * 7 + ["work", "needs", "needs", "done"]
    full = sidebar(moment(crowd))
    first = [plain(line).strip() for line in screen(full, 30)]
    w.record(first[-5] == "↓ Needs you 2, below" and "38;2;" + PEACH in screen(full, 30)[-5].split("↓")[0],
             "20 Claudes in 30 rows: the last line of the list says who needs you out of sight below, in that colour", "\n".join(first))
    full.top = 99
    last = [plain(line).strip() for line in screen(full, 30)]
    w.record(last[4] == "↑ Needs you 1, above" and not [line for line in last if line.startswith("↓")], "scrolled to the end, the first line says who is above", "\n".join(last))
    full.top = 0
    full.data = moment(crowd, here=19)
    full.stamp += 1
    moved = [plain(line) for line in screen(full, 30)]
    w.record(any("station-names" in line and line.rstrip().endswith("here") for line in moved), "when you go to a tab that is out of sight, the list scrolls just enough to show it", "\n".join(moved))
    quiet = moment(["work", "turn"] * 10)
    grey = screen(sidebar(quiet), 20)
    below = next((line for line in grey if "↓" in plain(line)), "")
    w.record(re.search(r"↓ \d+ Claudes below", plain(below)) and "38;2;166;173;200" in below.split("↓")[0], "when nobody out of sight needs you or finished, that line is grey and counts them", plain(below))

    wide = []
    for cols in range(20, 61, 4):
        for lines in (8, 12, 20, 30, 45, 60):
            for view, cursor in (("map", None), ("urgent", "%0")):
                picture = screen(sidebar(moment(MIXED[:7]), view, cursor), lines, cols)
                wide += [(cols, lines, plain(line)) for line in picture if m.width(plain(line)) > cols]
    w.same("from 20 to 60 columns and 8 to 60 rows no line is wider than the list, so none goes on in the next row", wide[:3], [])

    grid = {}
    for counts in range(16):
        states = [state for bit, state in enumerate(("needs", "done", "turn", "work")) if counts >> bit & 1 for _ in range(bit + 1)]
        top = [plain(line) for line in screen(sidebar(moment(states + ["idle"])), 47)[:4]]
        for word in STATUSES[:4]:
            grid.setdefault(word, set()).update((line.index(word), i) for i, line in enumerate(top) if word in line)
    w.same("in the summary each status has one fixed place, whatever the other counts are",
           {word: sorted(places) for word, places in grid.items()}, {"Needs you": [(1, 1)], "Finished": [(20, 1)], "Your turn": [(1, 1), (1, 2)], "Working": [(20, 1), (20, 2)]})

    busy = sidebar(moment(MIXED))
    started = time.perf_counter()
    for _ in range(50):
        busy.stamp += 1
        busy.picture(34, 47)
    fresh = (time.perf_counter() - started) / 50
    started = time.perf_counter()
    for _ in range(50):
        busy.picture(34, 47)
    again = (time.perf_counter() - started) / 50
    w.record(fresh < 0.05, f"drawing 12 Claudes in 47 rows takes {fresh * 1000:.1f} ms after a refresh, and {again * 1000:.1f} ms for a frame of the flourish, which keeps the layout")
    for label, sign in (("without a space", "x"), ("of short words", "ab ")):
        took = []
        for n in range(5):                      # another text each time, because one that was drawn before is remembered
            asks = moment(["needs", "work"], here=1)
            asks["agents"][0].update(why="Allow this command?", command=(str(n) + sign * 1500)[:1500])
            started = time.perf_counter()
            sidebar(asks, cursor="%0").picture(34, 47)
            took.append(time.perf_counter() - started)
        w.record(statistics.median(took) < 0.05, f"a command of 1500 letters {label} is drawn in {statistics.median(took) * 1000:.1f} ms", str(took))
    started = time.perf_counter()
    m.wrap("ab " * 4000, 30, 4)
    w.record(time.perf_counter() - started < 0.5, f"and 4000 words are cut to four lines in {(time.perf_counter() - started) * 1000:.0f} ms")
    w.same("a long word is broken where the line is full, also when signs are two columns wide or have none", [m.pieces(word, 4) for word in ("abcdefghij", "ab漢字cd", "e\u0301" * 5, "abcd", "")],
           [["abcd", "efgh", "ij"], ["ab漢", "字cd"], ["e\u0301" * 4, "e\u0301"], ["abcd"], [""]])
    late = moment(["needs", "needs", "work"], here=2)
    late["agents"][1]["since"] = late["now"] - 660

    def style(when):
        """How the letters of this time are drawn, on the line that shows it."""
        line = next(line for line in screen(sidebar(late), 47) if when in plain(line))
        cells, codes = [], ""
        for now, letter in re.findall(r"\x1b\[([0-9;]*)m|(.)", line):
            codes = now or codes
            cells += [codes] * bool(letter)
        return {(codes.startswith("0;1;"), codes.endswith("38;2;" + PEACH)) for codes in cells[plain(line).index(when):][:len(when)]}
    w.same("after ten minutes of waiting for you, the time on a card is drawn in orange and bold, and not before", (style("for 11m"), style("for 3m")), ({(True, True)}, {(False, False)}))


def load_program(w, name="claude_sidebar_read"):
    """The installed program as a module, to call one of its functions."""
    loader = importlib.machinery.SourceFileLoader(name, w.program)
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(m)
    return m


def facts_(w):
    """What the sidebar knows about each Claude, how it gets there, and what takes it away again."""
    m = load_program(w)

    # a view drawn once, from a moment
    data = moment(MIXED[:7])
    data["now"] -= 1000                         # not the time it is, to show that the clock on the wall is not used
    for a in data["agents"]:
        a["since"] -= 1000 * bool(a["since"])

    def drawn(*more, env=None):
        done = subprocess.run([w.program, "draw", *more], input=json.dumps(data), env=env or {"PATH": "/nowhere", "HOME": "/nowhere"}, capture_output=True, text=True)
        return done.stdout.split("\n")[:-1] if not done.returncode else [done.stderr]

    words = drawn("--text")
    w.record(len(words) == 47 and any(line.endswith(" 10m") for line in words) and not any("\x1b" in line for line in words) and "Update not complete" not in " ".join(words),
             "claude-sidebar draw draws a moment without tmux and without a home folder, and its times are counted from the time in the moment, not from the clock", "\n".join(words))
    data["now"] += 3600
    w.record(any(line.endswith(" 1h") for line in drawn("--text")) and not any(line.endswith(" 10m") for line in drawn("--text")), "so with another time in the moment they are different", "\n".join(drawn("--text")))
    del data["now"]
    w.record("not a moment" in drawn()[0], "what is not a moment is refused, with the reason", drawn()[0])

    # what a hook keeps
    w.session("alpha", "home", "one", "two", "three")
    one, two, three = (w.inner("display", "-p", "-t", "alpha:" + tab, "#{pane_id}") for tab in ("one", "two", "three"))
    about = dict(session_id="11111111-aaaa", transcript_path=str(w.home / "talk.jsonl"), cwd=str(w.home / "work"))
    fire = lambda name, pane=one, **more: w.fire(pane, name, **{**about, **more})
    use = lambda tool, pane=one, **given: fire("PreToolUse", pane, tool_name=tool, tool_input=given)
    now_ = lambda: (w.kept(one) or {}).get("doing", [0, "", ""])[1:]
    options = lambda pane: re.findall(r"^@claude_(\w+)", w.inner("show", "-p", "-t", pane) or "", re.M)

    use("Read", file_path="/tmp/early.txt")
    w.same("a tool of a Claude that is not known yet leaves nothing behind", (options(one), w.kept(one)), ([], None))
    fire("SessionStart", source="startup")
    fire("UserPromptSubmit", prompt="Tidy the export")
    w.same("the conversation, its file, its folder and the time of the request are kept",
           (w.option(one, "sid"), w.kept(one)["log"], w.kept(one)["cwd"], abs(int(w.option(one, "asked")) - time.time()) < 5), (about["session_id"], about["transcript_path"], about["cwd"], True))
    file = next(w.home.glob(f".local/state/claude-sidebar/facts-inner-*/panes/{one}.json"))
    w.same("only for you to read", [oct(path.stat().st_mode & 0o777) for path in (file, file.parent, file.parents[1], file.parents[2])], ["0o600", "0o700", "0o700", "0o700"])
    use("Read", file_path="/srv/shop/export.py")
    w.same("before each tool it notes what it is doing, with the kind of work", now_(), ["read", "reading export.py"])
    fire("PreToolUse", tool_name="Edit", tool_input={"file_path": "/srv/shop/other.py"}, agent_id="helper1")
    w.same("what a helper does is not what this Claude does", now_(), ["read", "reading export.py"])
    fire("PostToolBatch", tool_calls=[])
    w.same("when the tools are done, it thinks", now_(), ["think", ""])
    # An event that Claude does not wait for can arrive late. This one starts first, and is held up after it asked tmux whose pane this is.
    slow = w.home / "slow"
    slow.mkdir()
    (slow / "tmux").write_text(f"#!/bin/sh\n{shlex.quote(TMUX)} \"$@\"\nsleep 0.6\n")
    (slow / "tmux").chmod(0o755)
    late = lambda: dict(w.hook_env(one), PATH=str(slow) + os.pathsep + w.env["PATH"])
    slowly = lambda: w.fire(one, "PreToolUse", env=late(), wait=False, tool_name="Read", tool_input={"file_path": "/srv/old.py"}, **about)
    held = slowly()
    time.sleep(0.2)
    use("Edit", file_path="/srv/new.py")
    held.wait()
    w.same("an older one that arrives later changes nothing", now_(), ["edit", "editing new.py"])
    held = slowly()
    time.sleep(0.2)
    fire("PostToolBatch", tool_calls=[])
    held.wait()
    w.same("also when the tools are done by then", now_(), ["think", ""])
    for name, more in (("Stop", {}), ("StopFailure", dict(error="server_error")), ("Interrupt", dict(source="user"))):
        fire("UserPromptSubmit", prompt="Go on")
        use("Read", file_path="/srv/shop/export.py")
        before = now_()
        fire(name, **more)
        w.same(f"{name} ends what it was doing", (before, now_()), (["read", "reading export.py"], ["think", ""]))
    use("Read", tool_use_id="t0", file_path="/srv/a.py")            # a very quick tool: the notes about its start and its end are made at the same time, and can swap
    w.fire(one, "PostToolBatch", tool_calls=[{"tool_name": "Read", "tool_input": {}, "tool_use_id": "t1"}, {"tool_name": "Read", "tool_input": {}, "tool_use_id": "t2"}], **about)
    w.fire(one, "PreToolUse", tool_use_id="t1", tool_name="Read", tool_input={"file_path": "/srv/b.py"}, **about)
    w.same("a tool that is known to be over does not start any more", now_(), ["think", ""])
    w.fire(one, "PreToolUse", tool_use_id="t3", tool_name="Read", tool_input={"file_path": "/srv/c.py"}, **about)
    w.same("the next one does", now_(), ["read", "reading c.py"])
    limit = f"You've hit your session limit · resets {time.strftime('%H:%M', time.localtime(time.time() + 7200))}"
    fire("StopFailure", error="rate_limit", last_assistant_message=limit)
    held = slowly()
    time.sleep(0.2)
    paused = w.option(one, "paused")
    fire("SessionEnd", reason="exit")
    held.wait()
    w.same("and one that arrives after Claude has left leaves nothing behind, also when that Claude was waiting for a limit", (paused, options(one), w.kept(one)), ("1", [], None))
    fire("SessionStart", source="startup")
    w.inner("set", "-p", "-t", one, "@claude_context", about["session_id"] + " 14")
    fire("SessionStart", source="clear", session_id="33333333-cccc")
    w.record("context" not in options(one), "how full the context was goes with /clear")
    use("Edit", file_path="/srv/old.py")
    w.same("a tool of the conversation before that is not what this one does", now_(), ["think", ""])
    w.inner("set", "-p", "-t", one, "@claude_context", "33333333-cccc 14")
    fire("SessionEnd", reason="exit", session_id="33333333-cccc")
    w.same("and it goes when Claude leaves", options(one), [])

    fifth = "a-file-with-a-name-of-forty-letters-1.py"
    table = [("Bash", dict(command="grep -rn 'a && b' src"), "read", "searching the code"),
             ("Bash", dict(command="grep -rn total src | head -5", description="Find where the total is made"), "read", "find where the total"),
             ("Bash", dict(command="git status --short"), "read", "reading files"),
             ("Bash", dict(command="cd shop && git -C . log -3 2>/dev/null", description="Show the last commits"), "read", "show the last commits"),
             ("Bash", dict(command="pytest -q tests/checkout"), "test", "running tests"),
             ("Bash", dict(command="cd shop && CI=1 npm run test:unit", description="Check the shop"), "test", "running tests"),
             ("Bash", dict(command="make build"), "edit", "running a command"),
             ("Bash", dict(command="make build", description="Build the whole project again"), "edit", "build the whole"),
             ("Bash", dict(command="cat > notes.txt <<'EOF'\nhello\nEOF"), "edit", "running a command"),
             ("Bash", dict(command="python3 tools/tests/run.py rows; echo done"), "test", "running tests"),
             ("Bash", dict(command="test -f run.py && ./deploy", description="API check"), "edit", "API check"),
             ("Read", dict(file_path="/srv/" + fifth), "read", "reading files"), ("Read", dict(file_path="/srv/C#; notes.md"), "read", "reading C#; notes.md"),
             ("Edit", dict(file_path="/srv/checkout.py"), "edit", "editing checkout.py"),
             ("NotebookEdit", dict(notebook_path="/srv/" + fifth), "edit", "editing files"),
             ("Grep", dict(pattern="total"), "read", "searching the code"), ("WebSearch", dict(query="x"), "read", "looking on the web"),
             ("Agent", dict(prompt="x"), "edit", "working with a helper"), ("mcp__shop__orders", {}, "edit", "using a connected tool"),
             ("Skill", {}, "edit", "using Skill")]
    fire("SessionStart", source="startup")
    said = []
    for tool, given, *_ in table:
        use(tool, **given)
        said.append(now_())
    w.same(f"{len(table)} tools and commands give these kinds of work and words", said, [want for *_, given, a, b in table for want in [[a, b]]])
    w.record(all(m.width(words) <= 22 for _, words in said), "none of them is wider than the room beside the figure", str(said))

    writers = ("[m.os.fork() or (m.edit_json('/tmp/x', lambda found: (time.sleep(0.03), {**found, str(n): n})[1]), m.os._exit(0)) for n in range(8)], "
               "[m.os.wait() for n in range(8)], len(m.read_json('/tmp/x')))").replace("/tmp/x", str(w.home / "written/by-many.json"))
    w.same("eight that write the same file in the same moment lose nothing of each other", w.ask_program("(" + writers + "[-1]").strip(), "8")
    steps = lambda: [state for _, state, _ in w.kept(one).get("steps", [])]
    for run in [w.fire(one, "TaskCreated", wait=False, task_id=str(n), task_subject=f"Step {n}", **about) for n in (1, 2, 3)]:
        run.wait()
    update = lambda *ids, state="completed": fire("PostToolBatch", tool_calls=[{"tool_name": "TaskUpdate", "tool_input": {"taskId": n, "status": state}} for n in ids])
    update("1")
    w.same("three steps that are made in the same moment and one that is done: 1 of 3", (sorted(steps()), len(steps())), (["completed", "pending", "pending"], 3))
    fire("UserPromptSubmit", prompt="And the totals")
    w.same("a new request keeps steps that are not all done", len(steps()), 3)
    update("2", "3")
    w.same("3 of 3", steps(), ["completed"] * 3)
    fire("UserPromptSubmit", prompt="Now the invoices")
    w.same("and a request after that starts without steps", steps(), [])
    fire("PostToolBatch", tool_calls=[{"tool_name": "TodoWrite", "tool_input": {"todos": [{"content": "One", "status": "completed"}, {"content": "Fix #12;\x1b[31m\u202e now", "status": "in_progress"}]}}])
    w.same("a list that is written whole replaces the one before. Its words stay as they are, without signs that have no shape", w.kept(one)["steps"], [["0", "completed", "One"], ["1", "in_progress", "Fix #12; [31m now"]])
    calls = [("Edit", {"file_path": "/a"}), ("Write", {"file_path": "/b"}), ("Edit", {"file_path": "/a"}), ("Bash", {"command": "x"}), ("Bash", {"command": "y"}), ("Read", {"file_path": "/c"})]
    fire("PostToolBatch", tool_calls=[{"tool_name": tool, "tool_input": given} for tool, given in calls])
    fire("PostToolBatch", tool_calls=[{"tool_name": "Edit", "tool_input": {"file_path": "/helper"}}], agent_id="helper1")
    turn, took = os.open(next(w.home.glob(f".local/state/claude-sidebar/facts-inner-*/panes/{one}.lock")), os.O_RDWR), []
    fcntl.flock(turn, fcntl.LOCK_EX)
    for more in (dict(agent_id="helper1"), {}):
        started = time.perf_counter()
        fire("PostToolBatch", tool_calls=[], **more)
        took.append(time.perf_counter() - started)
    os.close(turn)
    w.record(took[1] - took[0] > 0.5, "the tools of helpers do not wait for each other, because they change no status. Those of the Claude itself wait for their turn", str(took))
    w.same("the files it changed and the number of its commands since your request are counted", w.kept(one)["touched"], {"files": ["/a", "/b"], "commands": 2})

    w.same("a made-up moment for the checks has everything that a real one has", (sorted(moment(["work"])["agents"][0]), sorted(moment([]))), (sorted(w.facts()["one"]), sorted(w.facts()[""])))

    # what it asks
    command = "echo a; b # c\n  second line \\$HOME " + "x" * 500
    ask = lambda tool, **given: (fire("PermissionRequest", tool_name=tool, tool_input=given), tuple(m.unpacked(w.option(one, "cmd")) if key == "cmd" else w.option(one, key) for key in ("kind", "why", "cmd")))[1]
    w.same("two questions at once: the first one is shown, as a question", ask("AskUserQuestion", questions=[{"question": "Tea or coffee?"}, {"question": "Milk?"}]), ("question", "Tea or coffee?", ""))
    w.same("a plan is a question too", ask("ExitPlanMode", plan="..."), ("question", "It has a plan to review.", ""))
    w.same("a command is kept whole, with every sign and line of it", ask("Bash", command=command, description="Say hello"), ("permission", "Allow this command?", command))
    signs = "ls \x1b[2J\x07 a\u202eb\r\n\u200bc"
    w.same("also signs that would change your screen", ask("Bash", command=signs)[2], signs)
    out = [subprocess.run([w.program, *more], env=w.env, input=given, capture_output=True, text=True).stdout for more, given in
           ((("draw", "--cursor", one), w.ask_program("json.dumps(dict(m.load(), client='/dev/pts/9'))")), (("watch",), ""))]
    said = [c["say"] for c in json.loads(out[1].split("\n")[0])["claudes"]]
    w.record("Allow this command? ls [2J ab ⏎ c" in " ".join(re.sub("[▌█▄▀▐▛▜▙▟▗▖▘▝]", " ", plain(out[0])).split()) and not re.search("[\x07\r\u202e\u200b]|\x1b(?!\\[[0-9;]*m)", out[0]),
             "but none of them is drawn", repr(out[0]))
    w.same("nor told to other programs", said, ["Allow this command? ls [2J ab ⏎ c"])
    ask("Bash", command=command)
    kept = lambda text: m.unpacked(m.packed(text))
    w.record(kept("é" * 3000).endswith("é…") and len(m.packed("é" * 3000)) <= 2000 and kept("é" * 700) == "é" * 700, "a command of thousands of letters is cut, and says so")
    out = subprocess.run([w.program, "draw", "--text", "--cursor", one], input=w.ask_program("json.dumps(dict(m.load(), client='/dev/pts/9'))"), capture_output=True, text=True).stdout
    said_ = " ".join(re.sub("[▌█▄▀▐▛▜▙▟▗▖▘▝]", " ", out).split())
    w.record("Allow this command? echo a; b # c ⏎ second line \\$HOME xxx" in said_ and re.search(r"x… ", said_) and out.count("\n") == 47,
             "it is drawn over lines of its own, with a sign where a line ends and where it is cut", out)
    for label, tool, given, want in (("a web page", "WebFetch", dict(url="https://example.com/a#b", prompt="x"), ("Allow a web page?", "https://example.com/a#b")),
                                     ("a web search", "WebSearch", dict(query="trains to Bergen"), ("Allow a web search?", "trains to Bergen")),
                                     ("a file in its folder", "Edit", dict(file_path=about["cwd"] + "/config/retry.yml"), ("Allow the edit to config/retry.yml?", "")),
                                     ("a file elsewhere", "Write", dict(file_path="/etc/hosts"), ("Allow the edit to /etc/hosts?", "")),
                                     ("a notebook", "NotebookEdit", dict(notebook_path=about["cwd"] + "/sums.ipynb"), ("Allow the edit to sums.ipynb?", "")),
                                     ("a connected tool", "mcp__calendar__add_event", dict(minutes=30, title="Dentist"), ("Allow add_event from calendar?", "Dentist")),
                                     ("any other tool", "Skill", dict(description="Make a page"), ("Allow Skill?", "Make a page"))):
        w.same(f"it says what is to be allowed: {label}", ask(tool, **given), ("permission", *want))
    fire("PostToolBatch", tool_calls=[])
    w.same("once the tool is done, none of that is left", [w.option(one, key) for key in ("state", "why", "kind", "cmd")], ["work", "", "", ""])
    fire("Notification", notification_type="elicitation_dialog", message="Which calendar?")
    w.same("a connected tool that asks is a question", [w.option(one, key) for key in ("kind", "why")], ["question", "Which calendar?"])
    fire("PostToolBatch", tool_calls=[])
    fire("Notification", notification_type="permission_prompt", message="Claude needs your permission")
    w.same("a permission that only a notice tells about is a permission", w.option(one, "kind"), "permission")

    # your requests
    task = lambda: w.option(one, "task")
    fire("Stop", last_assistant_message="All invoices are there.")
    fire("UserPromptSubmit", prompt='<pasted_content name="log">\nTotal: 12\n</pasted_content>\nWhy is this total wrong?')
    w.same("a request that starts with pasted text is kept, without the marks around that text", task(), "Total: 12 Why is this total wrong?")
    w.same("and the answer to the request before it is gone", w.option(one, "said"), "")
    w.same("so is what it touched for that", w.kept(one).get("touched"), None)
    fire("Stop", last_assistant_message="A rounding error.", session_crons=[{"schedule": "0 9 * * *", "prompt": "Look at the build again"}])
    fire("UserPromptSubmit", prompt="<task-notification>done</task-notification>")
    w.same("what Claude Code writes to itself is not kept, and your request stays", (task(), w.option(one, "task_old"), w.option(one, "said")), ("Total: 12 Why is this total wrong?", "", "A rounding error."))
    fire("UserPromptSubmit", prompt="Look at the build again")
    w.same("nor is a request that it planned itself", (task(), w.option(one, "task_old")), ("Total: 12 Why is this total wrong?", "1"))
    w.same("then the list quotes none", json.loads(w.ask_program("json.dumps([a['task'] for a in m.load()['agents']])")), [""])
    fire("UserPromptSubmit", prompt="Now the refunds")
    w.same("the next one of yours counts again", (task(), w.option(one, "task_old")), ("Now the refunds", ""))
    fire("PostToolBatch", tool_calls=[], agent_id="helper1", cwd="/srv/helper", transcript_path="/srv/helper.jsonl")
    w.same("the folder of a helper is not the folder of this Claude", (w.kept(one)["cwd"], w.kept(one)["log"]), (about["cwd"], about["transcript_path"]))
    fire("SessionStart", source="compact")
    w.same("making the conversation shorter changes nothing", (task(), w.option(one, "state")), ("Now the refunds", "work"))
    fire("SessionStart", source="clear", session_id="22222222-bbbb")
    w.same("a new conversation starts with nothing", (sorted(options(one)), sorted(w.kept(one))), (["pid", "sid", "since", "state", "who", "why"], ["cwd", "doing", "log", "pid", "sid", "steps"]))

    # what it costs
    fire("SessionStart", pane=three, source="startup")
    fire("UserPromptSubmit", pane=three, prompt="Work on")
    count = w.home / "ps-count"
    (w.home / "counted").mkdir()
    (w.home / "counted/ps").write_text(f'#!/bin/sh\necho x >> {shlex.quote(str(count))}\nexec {shlex.quote(shutil.which("ps"))} "$@"\n')
    (w.home / "counted/ps").chmod(0o755)
    env = dict(w.hook_env(three), CLAUDE_SIDEBAR_PS="1", PATH=str(w.home / "counted") + os.pathsep + w.env["PATH"])
    for name, more in (("PreToolUse", dict(tool_name="Read", tool_input={})), ("PostToolBatch", {}), ("Stop", {}), ("UserPromptSubmit", dict(prompt="More"))):
        w.fire(three, name, env=env, **about, **more)
    w.record(not count.exists() and w.option(three, "task") == "More", "events of a Claude that is known need no list of processes, as on a Mac")
    w.fire(two, "PreToolUse", env=dict(env, TMUX_PANE=two), tool_name="Read", tool_input={}, **about)
    w.record(not count.exists(), "nor do the ones before each tool of one that is not")
    w.fire(two, "SessionStart", env=dict(env, TMUX_PANE=two), source="startup", **about)
    w.record(count.exists(), "the first event of a new one looks once whether a Claude started it")

    w.inner("set", "-g", "status", "off")
    w.start(f"{shlex.quote(TMUX)} -L {w.names['inner']} attach -t alpha")
    until(w.client)
    sent = w.home / "redrawn.log"
    time.sleep(0.5)
    w.term("pipe-pane", "-t", "term", "cat >> " + shlex.quote(str(sent)))
    for n in range(10):
        use("Read", three, file_path=f"/srv/{n}.py")
        fire("PostToolBatch", three, tool_calls=[])
    time.sleep(0.3)
    w.same("20 events of tools send nothing to your terminal", sent.read_text() if sent.exists() else "", "")
    w.inner("set", "-p", "-t", three, "@claude_test", "1")
    w.check("while one option that is set does", lambda: sent.exists() and sent.read_text())
    w.inner("set", "-pu", "-t", three, "@claude_test")
    w.inner("detach-client")

    took, unit = [], w.pace()               # measured on 29 Dec 2026: 3 times on a fast Linux computer, 5 in the container while the other groups ran
    for n in range(15):
        started = time.perf_counter()
        fire("PostToolBatch", three, tool_calls=[])
        took.append((time.perf_counter() - started) * 1000)
    w.record(statistics.median(took) < max(150, 8000 * unit), f"an event that changes nothing takes {statistics.median(took):.0f} ms, the middle of 15. 150 is the most, or on a slow computer 8 times "
             f"what it needs to start Python once and ask tmux twice, which took {unit * 1000:.0f} ms", str(took))
    w.claude(two, "done", "Second", 60)
    folder = file.parents[1]                # of this group's own tmux: the others are using theirs
    folder.chmod(0)
    started = time.perf_counter()
    answer = subprocess.run([w.program, "next", "--say"], env=w.env, capture_output=True, text=True).stdout
    wait = time.perf_counter() - started
    fire("UserPromptSubmit", three, prompt="Without the folder")
    folder.chmod(0o700)
    w.record(answer.startswith("done\talpha") and wait < max(0.3, 8 * unit), f"who is up next is known in {wait * 1000:.0f} ms, also when the folder with the notes cannot be read", answer)
    w.same("and the status is still kept then", (w.option(three, "task"), w.option(three, "state")), ("Without the folder", "work"))

    # the helpers of these checks themselves
    try:
        w.open("alpha", word="No such word", wait=1)
        w.record(False, "a word that never comes stops the checks that wait for it")
    except TimeoutError as error:
        w.record("No such word" in str(error), "a word that never comes stops the checks that wait for it", str(error))


def limit_(w):
    """A Claude that waits for a usage limit, and what else the list works out about each of them."""
    w.session("alpha", "home", "one", "two", "three", "four", folder=w.home / "work")
    one, two, three, four = (w.inner("display", "-p", "-t", "alpha:" + tab, "#{pane_id}") for tab in ("one", "two", "three", "four"))
    about = lambda pane: dict(session_id="session-" + pane[1:], transcript_path=str(w.home / f"talk-{pane[1:]}.jsonl"), cwd=str(w.home / "work"))
    fire = lambda name, pane=one, **more: w.fire(pane, name, **{**about(pane), **more})
    fail = lambda text, pane=one, error="rate_limit": fire("StopFailure", pane, error=error, last_assistant_message=text)
    options = lambda *keys, pane=one: tuple(w.option(pane, key) for key in keys)
    watched = lambda: {c["window"]: (c["state"], c["say"]) for c in json.loads(subprocess.run([w.program, "watch"], env=w.env, stdin=subprocess.DEVNULL, capture_output=True, text=True).stdout.split("\n")[0])["claudes"]}
    clock = lambda away, how="%I:%M%p": time.strftime(how, time.localtime(time.time() + away)).lower().lstrip("0")
    screen = lambda pane, *lines: w.inner("respawn-pane", "-k", "-t", pane, "printf '%s\\n' " + " ".join(map(shlex.quote, lines)) + "; " + SLEEP)
    notice = lambda kind, **more: fire("Notification", notification_type="quota_auto_resume_" + kind, message=f"The notice {kind}", **more)

    held_up = lambda pane, seconds: dict(w.hook_env(pane), PATH=str(slow) + os.pathsep + w.env["PATH"], SLOW=str(seconds))      # each question to tmux takes this much longer
    slow = w.home / "slow-tmux"
    slow.mkdir()
    (slow / "tmux").write_text(f"#!/bin/sh\n{shlex.quote(TMUX)} \"$@\"\nsleep $SLOW\n")
    (slow / "tmux").chmod(0o755)
    put = lambda key, value, pane=one: w.inner("set", "-p", "-t", pane, "@claude_" + key, value)

    # which errors are a wait
    fire("SessionStart", source="startup")
    fire("UserPromptSubmit", prompt="Fix the $HOME page")
    fail(f"You've hit your session limit · resets {clock(7200)}")
    until_ = int(options("until")[0] or 0)
    w.same("a limit of your plan that ends within a day is a wait: nobody has to do anything", options("state", "why", "paused"), ("work", "usage limit", "1"))
    w.record(abs(until_ - time.time() - 7200) <= 61, "with the time in the error as its end", str(until_ - time.time()))
    fire("PostToolBatch", tool_calls=[], agent_id="helper1")
    fire("PreToolUse", tool_name="Read", tool_input={}, agent_id="helper1")
    fire("TaskCreated", task_id="1", task_subject="Of a helper", agent_id="helper1")
    w.same("a helper that goes on does not end the wait, and its steps are not steps of this Claude", (options("state", "paused"), w.kept(one)["steps"]), (("work", "1"), []))
    fire("TaskCreated", task_id="1", task_subject="Its own")
    w.same("a step that it plans itself does", options("state", "why", "paused", "until"), ("work", "", "", ""))
    fail(f"You've hit your session limit · resets {clock(7200)}")
    fire("PreToolUse", tool_name="Read", tool_input={})
    w.same("a tool of its own does", options("state", "why", "paused", "until"), ("work", "", "", ""))
    fail(f"You've hit your weekly limit · resets {time.strftime('%a', time.localtime(time.time() + 3 * 3600))} {clock(3 * 3600)}")
    w.same("a time with its day is read too", (options("state", "paused"), abs(int(options("until")[0] or 0) - time.time() - 3 * 3600) <= 61), (("work", "1"), True))
    fire("PostToolBatch", tool_calls=[])
    w.same("the end of a batch of tools ends the wait as well", options("state", "why", "paused", "until"), ("work", "", "", ""))
    away = time.strftime("%a", time.localtime(time.time() + 3 * 86400))
    for label, text, error in (("a server that refuses for a moment", "API Error: Rate limit reached", "rate_limit"), ("one that says when to try again", f"API Error: Rate limit reached, resets {clock(7200)}", "rate_limit"),
                               ("a limit that ends in three days", f"You've hit your weekly limit · resets {away} 9:00am", "rate_limit"),
                               ("a limit without a time", "You've hit your session limit", "rate_limit"), ("any other error", f"You've hit your session limit · resets {clock(7200)}", "server_error")):
        fail(text, error=error)
        w.same(f"{label} needs you", options("state", "why", "paused", "until"), ("needs", "stopped: " + error.replace("_", " "), "", ""))
    times = json.loads(w.ask_program("json.dumps([m.next_time(text, now) - now for now in [int(time.mktime((2026, 3, 3, 15, 0, 0, 0, 0, -1)))] for text in "
                                     "('3:45pm', '12am', '17:30 (Europe/Oslo)', '2:58pm', 'Wed 1:00am', 'Tue 9am', 'Mon 12:00am', 'soon', '25:00', '7', '3:45\u2026', '3:45 \u2026', '3:45p\u2026')])"))
    w.same("times are read as people write them; 0 where there is none, where it is cut off, or when it is a day or more away",
           [t if t > -10 ** 6 else 0 for t in times], [2700, 32400, 9000, -120, 36000] + [0] * 8)

    # how it goes on
    hit = lambda: fail(f"You've hit your session limit · resets {clock(7200)}")
    fire("UserPromptSubmit", prompt="Fix the $HOME page")
    hit()
    notice("fired")
    w.same("when it goes on by itself it is Working", options("state", "why", "paused", "until"), ("work", "", "", ""))
    fire("UserPromptSubmit", prompt="Continue from where you left off.")
    w.same("and the request that Claude Code makes for that does not take the place of yours", options("task", "state"), ("Fix the $HOME page", "work"))
    hit()
    put("asked", "1000")
    fire("UserPromptSubmit", prompt="Continue from where you left off.")
    first = options("task")
    notice("fired")
    w.same("also when that request comes before the notice, and then the time of yours is back too", (first, options("task", "task_before", "asked")), (("Continue from where you left off.",), ("Fix the $HOME page", "", "1000")))
    both = []
    for turn in range(4):
        hit()
        events = [("Notification", dict(notification_type="quota_auto_resume_fired", message="x")), ("UserPromptSubmit", dict(prompt="Continue from where you left off."))]
        for run in [w.fire(one, name, env=held_up(one, 0.15 * (turn < 2)), wait=False, **about(one), **more) for name, more in events[::1 if turn % 2 else -1]]:
            run.wait()
        both.append(options("task", "state", "paused"))
    w.same("and when both come in the same moment", both, [("Fix the $HOME page", "work", "")] * 4)
    fire("UserPromptSubmit", prompt="Fix the menu")
    hit()
    notice("fired")
    w.same("a request that you typed just before the limit stays", options("task"), ("Fix the menu",))
    put("fired", str(int(time.time()) - 60))
    fire("UserPromptSubmit", prompt="Now the footer")
    w.same("a minute after it went on, a request is yours again", options("task", "task_before"), ("Now the footer", "Fix the menu"))
    put("asked", str(int(time.time()) - 60))
    notice("fired")
    w.same("and a request of a minute ago is not taken back", options("task"), ("Now the footer",))
    hit()
    fire("UserPromptSubmit", prompt="Forget that, tidy the menu")
    w.same("a request that you type during the wait is yours", options("task", "paused"), ("Forget that, tidy the menu", ""))
    hit()
    notice("stale")
    w.same("a wait that is over but wants you to press a key needs you", options("state", "why", "kind", "paused"), ("needs", "The notice stale", "", ""))
    notice("fired")
    w.same("and works when it then goes on", options("state", "why"), ("work", ""))
    hit()
    notice("disabled")
    w.same("one that will not go on by itself needs you", options("state", "why", "paused"), ("needs", "The notice disabled", ""))
    fire("PermissionRequest", tool_name="AskUserQuestion", tool_input={"questions": [{"question": "Tea or coffee?"}]})
    notice("fired")
    notice("stale")
    w.same("none of these takes the place of a question", options("state", "why", "kind"), ("needs", "Tea or coffee?", "question"))

    # without a list
    fire("UserPromptSubmit", prompt="Again")
    hit()
    w.same("while it waits, other programs hear that it works", watched()["one"], ("work", ""))
    w.inner("set", "-p", "-t", one, "@claude_until", str(int(time.time()) - 290))
    w.same("also shortly after its end", watched()["one"][0], "work")
    hour_ago = str(int(time.time()) - 3600)
    put("since", hour_ago)
    put("until", str(int(time.time()) - 302))
    w.same("five minutes after the end they hear that it needs you, also without a list that looks", watched()["one"], ("needs", "usage limit: it did not go on by itself"))

    # with a list, which reads what Claude shows
    told, shown = w.home / "announced.txt", time.time()         # the time on the screen is counted from now, to the minute: however long the
    screen(two, "Some answer", "", "> ", f"  Continuing automatically at {clock(5400)}", "  esc to cancel")       # checks below take, they compare with this
    screen(one, "Some answer", "", "> ", f"  Continuing automatically at {clock(-302)}")
    screen(three, "Some answer", "", "> ", "  ? for shortcuts")
    screen(four, "Some answer", "", "> ", "  esc to interrupt")
    for pane in (two, three, four):
        fire("SessionStart", pane, source="startup")
        fire("UserPromptSubmit", pane, prompt="Go")
        fail(f"You've hit your session limit · resets {clock(7200)}", pane)
    known = w.facts()
    w.same("a wait that Claude shows is Paused, until the time that stands there", (known["two"]["status"], known["two"]["waits"], abs(known["two"]["until"] - shown - 5400) <= 61), ("paused", True, True))
    w.same("one that shows that it is busy is Working", known["four"]["status"], "work")
    w.same("one that still shows a time that is over needs you", known["one"]["status"], "needs")
    put("since", hour_ago, two)
    put("until", str(int(time.time()) - 302), two)
    known = w.facts()["two"]
    w.same("one that shows a later time than its error did still waits, for as long as it shows", (known["status"], known["state"], known["why"], known["since"], abs(known["until"] - shown - 5400) <= 61),
           ("paused", "work", "usage limit", int(hour_ago), True))
    w.open("alpha", CLAUDE_SIDEBAR_NOTIFY=str(told))
    w.type("\x1b[O")
    until(lambda: not w.focused())
    w.check("on screen a wait still reads Working", lambda: w.word("3 two") == "Working")
    w.check("a wait that Claude does not show needs you, because it will not go on by itself",
            lambda: options("state", "why", "paused", pane=three) == ("needs", "usage limit: it will not go on by itself", ""), 15)
    w.check("the time that Claude shows is kept, so that other programs do not call you either", lambda: abs(int(options("until", pane=two)[0]) - shown - 5400) <= 61 and watched()["two"] == ("work", ""))
    w.check("and you are told", lambda: re.search("^Needs you: .*\tusage limit: it will not go on by itself$", told.read_text(), re.M))
    w.check("the one whose limit ended long ago is stored as well", lambda: options("state", "why", "paused") == ("needs", "usage limit: it did not go on by itself", ""))
    time.sleep(1.5)
    w.same("the one that shows its wait still waits", options("state", "paused", pane=two), ("work", "1"))
    w.record(not re.search("did not go on", told.read_text()), "what was over long before the list looked is no news", told.read_text())
    screen(two, "> ", "  Continuing shortly")
    until(lambda: "shortly" in w.inner("capture-pane", "-p", "-t", two))
    put("until", str(int(time.time()) - 302), two)
    w.check("one that says it goes on shortly gets more time", lambda: abs(int(options("until", pane=two)[0]) - time.time()) < 20)
    w.same("and still waits", options("state", "paused", pane=two), ("work", "1"))
    screen(three, "Some answer", "", "> ")
    fire("UserPromptSubmit", three, prompt="Go")
    fail(f"You've hit your session limit · resets {clock(7200)}", three)
    time.sleep(3)
    w.same("right after the error the line may not be there yet, so nobody is called", options("state", "paused", pane=three), ("work", "1"))
    screen(three, "Some answer", "", "> ", "  Continuing shortly")
    time.sleep(4)
    w.same("and when it appears it is a wait", options("state", "paused", pane=three), ("work", "1"))

    # the same without waiting: every look and its time are made up here
    m, sent, now = load_program(w, "claude_sidebar_waits"), [], int(time.time())
    side = m.Sidebar()

    def look(away, more=(), pane=three, since=now):
        """What the list sends to tmux after a look at one Claude that should wait and does not show it, this long after the error."""
        side.data = dict(moment(["work"]), now=since + away)
        side.data["agents"][0].update({"target": pane, "since": since, "status": "paused", "paused": True, "why": "usage limit", **dict(more)})
        sent.clear()
        side.check_waits()
        return len(sent)
    m.tmux = lambda *args, server=(): sent.append(args)
    w.same("it needs you after two looks without that line, almost a second apart, and not in the first five seconds", [look(away) for away in (1, 4.9, 5.1, 5.6, 6.2)], [0, 0, 0, 0, 1])
    over = dict(why="usage limit: it did not go on by itself", state="needs", status="needs", paused=False)
    w.same("once that is stored, nothing more is sent", [look(9, dict(over, overdue=[now, now])), look(9, over), look(9, over)], [1, 0, 0])
    m.tmux = lambda *args, server=(): (sent.append(args), w.inner(*args))
    began = int(options("since", pane=three)[0])
    before = w.inner("show", "-p", "-t", three)
    calls = [look(away, since=began - 60) for away in (70, 72)]
    w.same("tmux itself compares, so what has changed since the look is not lost", (calls, w.inner("show", "-p", "-t", three)), ([0, 1], before))
    calls = [look(away, since=began) for away in (70, 72)]
    w.same("and the same for what has not changed does store it", (calls, options("state", "paused", pane=three)), ([0, 1], ("needs", "")))

    # the rest of what the list works out
    screen(one, "> ")
    shop = w.home / "work/shop"
    for path, text in ((shop / ".git/HEAD", "ref: refs/heads/gift-cards\n"), (w.home / "work/other/.git", "gitdir: ../shop/.git/worktrees/other\n"),
                       (shop / ".git/worktrees/other/HEAD", "ref: refs/heads/orders\n"), (w.home / "work/new/.git/HEAD", "ref: refs/heads/.invalid\n")):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    (shop / "src").mkdir()
    for pane, folder in ((one, shop), (two, shop / "src"), (three, w.home / "work/other"), (four, w.home / "work/new")):
        fire("SessionStart", pane, source="startup", cwd=str(folder))
        fire("UserPromptSubmit", pane, prompt="Go", cwd=str(folder))
    w.record("context" not in options("context") and w.facts()["one"]["context"] is None, "without the status line nobody knows how full the context is")
    put("context", w.option(one, "sid") + " 14")
    w.same("nor when it was removed, although its last number is still there", w.facts()["one"]["context"], None)
    line = w.home / ".local/bin/claude-statusline"
    line.write_text("")
    w.same("with it the list does", w.facts()["one"]["context"], 14)
    line.unlink()
    fire("TaskCreated", task_id="1", task_subject="Read it")
    fire("TaskCreated", task_id="2", task_subject="Change it")
    fire("PostToolBatch", cwd=str(shop), tool_calls=[{"tool_name": "TaskUpdate", "tool_input": given} for given in ({"taskId": "1", "status": "completed"}, {"taskId": "2", "status": "in_progress"})]
         + [{"tool_name": "Edit", "tool_input": {"file_path": "/a"}}])
    fire("PreToolUse", cwd=str(shop), tool_name="Bash", tool_input={"command": "pytest"})
    known = w.facts()
    w.same("the branch is read from Git's own files, also in a worktree, and left out where they do not say it", [known[tab]["branch"] for tab in ("one", "two", "three", "four")], ["gift-cards", "gift-cards", "orders", ""])
    then, head = time.time(), w.home / "work/moved/.git/HEAD"
    head.parent.mkdir(parents=True)
    branches = []
    for name, later in (("fix/#12;-login", 0), ("next", 4), ("next", 6)):
        head.write_text(f"ref: refs/heads/{name}\n")
        branches.append(m.checkout(str(head.parents[1]), then + later)[1])
    w.same("every sign of its name stays, and it is read again after five seconds", branches, ["fix/#12;-login"] * 2 + ["next"])
    w.same("two that are busy in one checkout name each other, whatever folder below it they are in", [known[tab]["shares"] for tab in ("one", "two", "three", "four")], ["two", "one", "", ""])
    w.same("the list knows its steps, what it does and what it touched",
           {key: known["one"][key] for key in ("steps", "did", "step", "work", "doing", "touched")}, {"steps": [1, 2], "did": ["Read it"], "step": "Change it", "work": "test", "doing": "running tests", "touched": [1, 0]})
    fire("Stop", two, last_assistant_message="Done", cwd=str(shop))
    w.same("one that is finished is not in the way of anybody", w.facts()["one"]["shares"], "")
    w.check("but it still says who worked in the same checkout meanwhile", lambda: w.facts()["two"]["shares"] == "one")
    talk = Path(about(one)["transcript_path"])
    w.same("without a sign of life for ten minutes it is quiet, and it is still Working", (w.facts(590)["one"]["quiet"], w.facts(700)["one"]["quiet"] // 10, w.facts(700)["one"]["status"]), (0, 70, "work"))
    talk.write_text("{}")
    os.utime(talk, (time.time() + 400, time.time() + 400))
    w.same("a conversation that grows is a sign of life", (w.facts(900)["one"]["quiet"], w.facts(1100)["one"]["quiet"] // 10), (0, 70))
    screen(one, "> ", "  Continuing shortly")
    w.same("a quiet one that says it waits is Paused", [w.facts(1100)["one"][key] for key in ("status", "quiet")], ["paused", 0])
    screen(one, "> ", f"  Continuing automatically at {clock(-3600)}")
    until(lambda: "automatically" in w.inner("capture-pane", "-p", "-t", one))
    os.utime(talk, (time.time() - 7200, time.time() - 7200))
    file_ = next(w.home.glob(f".local/state/claude-sidebar/limit-inner-*/panes/{one}.json"))
    os.utime(file_, (time.time() - 7200, time.time() - 7200))
    w.same("but not when the time that still stands there is over: then it is quiet", [w.facts()["one"][key] for key in ("status", "waits")] + [w.facts()["one"]["quiet"] // 100], ["work", False, 72])
    screen(one, "> ", "  Continuing shortly")
    since = w.option(two, "since")
    w.inner("set", "-p", "-t", two, "@claude_seen", since)
    w.same("looking at an answer does not make it less Finished", w.facts()["two"]["status"], "done")
    w.inner("set", "-p", "-t", two, "@claude_checked", str(int(since) - 3))      # one or two seconds are the same finish: see "started again" in the group store
    w.same("nor does a check of the answer before it", w.facts()["two"]["status"], "done")
    w.inner("set", "-p", "-t", two, "@claude_checked", since)
    w.same("checked work is Your turn, and Idle twelve hours later, with your request still there", [(k["two"]["status"], k["two"]["task"]) for k in (w.facts(), w.facts(13 * 3600))], [("turn", "Go"), ("idle", "Go")])
    w.inner("set", "-g", "@claude_usage_5h", "100", ";", "set", "-g", "@claude_usage_5h_until", str(int(time.time()) + 3600), ";", "set", "-g", "@claude_usage_week", "40", ";",
            "set", "-g", "@claude_usage_week_until", str(int(time.time()) - 5))
    w.same("usage comes from what the status line stored, and a limit that has started again counts from nothing, without a time", w.facts()[""]["usage"], {"5h": [100, w.facts()[""]["usage"]["5h"][1]], "week": [0, 0]})
    w.inner("set", "-gu", "@claude_usage_week", ";", "set", "-gu", "@claude_usage_week_until")
    w.same("one that was never stored is not known", list(w.facts()[""]["usage"]), ["5h"])
    w.record(abs(w.facts(1100)["one"]["until"] - time.time() - 3600) < 10, "a wait without a time goes on when the limit that is used up starts again")
    if sys.platform.startswith("linux"):        # a Mac names a program by the file it was loaded from, so there this link would be called sleep
        (w.home / "as-claude").mkdir()
        (w.home / "as-claude/claude").symlink_to(shutil.which("sleep"))
        w.inner("new-window", "-d", "-t", "alpha:", "-n", "five", f"exec {w.home}/as-claude/claude 600")
        until(lambda: "claude" in w.inner("list-panes", "-a", "-F", "#{pane_current_command}"))
        w.same("a Claude whose hooks say nothing has no known status", w.facts().get("five", {}).get("status"), "unknown")
    left = next(w.home.glob(f".local/state/claude-sidebar/limit-inner-*/panes/{four}.json"))
    w.inner("kill-pane", "-t", four)
    w.facts()
    w.record(left.exists(), "the notes of a pane stay for a minute after it is gone, because a new pane can be younger than the last look")
    w.record(left.with_suffix(".lock").exists(), "(as does the file with which its hooks took turns)")
    w.facts(100)
    w.same("and both are removed after that", [path.name for path in left.parent.glob(f"{four}.*")], [])
    file = w.home / f".local/state/claude-sidebar/{left.parents[1].name}/panes/{one}.json"
    whole = json.loads(file.read_text())
    file.write_text(json.dumps(dict(whole, doing=5, steps="x", planned=5)))
    fire("UserPromptSubmit", prompt="After the damage")
    w.same("a damaged file costs only what was in it", (w.option(one, "task"), w.facts()["one"]["status"], w.facts()["one"]["doing"]), ("After the damage", "work", ""))
    fire("PreToolUse", tool_name="Read", tool_input={"file_path": "/srv/a.py"})
    w.same("and from the next event on it is whole again", w.facts()["one"]["doing"], "reading a.py")
    fail(f"You've hit your session limit · resets {clock(7200)}")
    file.write_text(json.dumps(dict(whole, doing=5, steps="x")))
    fire("PreToolUse", tool_name="Read", tool_input={"file_path": "/srv/b.py"})
    w.same("also when that is a tool, which still ends a wait", (options("state", "paused"), w.facts()["one"]["doing"]), (("work", ""), "reading b.py"))
    for label, other in (("conversation", dict(sid="another")), ("process", dict(pid="1"))):
        file.write_text(json.dumps(dict(whole, **other)))
        w.same(f"notes of another {label} in this pane are not used", [w.facts(100)["one"][key] for key in ("steps", "doing", "quiet")], [None, "", 0])


def store_(w):
    """What outlives a tab: work to check, what Claudes leave for you, your own notes, the counts of a day. And your settings."""
    m, home = load_program(w, "claude_sidebar_store"), w.home
    work = home / "work"
    w.session("alpha", "home", *(f"t{n}" for n in range(1, 13)), folder=work)
    panes = dict(line.split() for line in w.inner("list-panes", "-s", "-t", "alpha", "-F", "#{window_name} #{pane_id}").splitlines())
    chosen = home / "chosen/settings"               # of this group only: the others share the home folder
    w.env["CLAUDE_SIDEBAR_SETTINGS"] = str(chosen)
    file = lambda server="inner": next(home.glob(f".local/state/claude-sidebar/{w.names[server]}-*/for-you.json"), None)
    kept = lambda: m.shaped(json.loads(file().read_text())) if file() else m.shaped({})
    today = lambda: kept()["days"].get(time.strftime("%Y-%m-%d"), {"finished": 0, "checked": 0, "waited": 0, "closed": 0})
    about = lambda tab, **more: {**dict(session_id="talk-" + tab, cwd=str(work), transcript_path=str(home / f"{tab}.jsonl")), **more}
    fire = lambda name, tab="t1", env=None, **more: w.fire(panes[tab], name, env=env, **about(tab, **more))
    options = lambda *keys, tab="t1": tuple(w.option(panes[tab], key) for key in keys)
    put = lambda key, value, tab="t1": w.inner("set", "-p", "-t", panes[tab], "@claude_" + key, value)
    screen = lambda tab, *lines: w.inner("respawn-pane", "-k", "-t", panes[tab], "printf '%s\\n' " + " ".join(map(shlex.quote, lines)) + "; " + SLEEP)
    watched = lambda: {c["window"]: c["state"] for c in json.loads(subprocess.run([w.program, "watch"], env=w.env, stdin=subprocess.DEVNULL, capture_output=True, text=True).stdout.split("\n")[0])["claudes"]}
    say_next = lambda: subprocess.run([w.program, "next", "--say"], env=w.env, capture_output=True, text=True).stdout
    set_ = lambda *args, **more: subprocess.run([w.program, "set", *args], env=dict(w.env, **more), capture_output=True, text=True)

    def do(what, ahead=0, before=""):
        """Call one of the functions that the keys of the list will call, with what the list knows at that moment as data."""
        script = f"(lambda data, now: (m.facts(data, now), {before or 'None'}, {what})[-1])(m.load(), time.time() + {ahead})"
        return json.loads(w.ask_program(f"json.dumps({script})"))

    def finish(tab, asked="Do it", said="Done", **more):
        fire("UserPromptSubmit", tab, prompt=asked)
        return fire("Stop", tab, last_assistant_message=said, **more)

    # settings
    shown = lambda **more: dict(re.findall(r"^(\w+) = (\w+)", set_(**more).stdout, re.M))
    usual = {"theme": "dark", "motion": "lively", "round_labels": "yes", "for_you": "off"}
    w.same("without a file every setting has its usual value", (shown(), chosen.exists()), (usual, False))
    w.same("NO_COLOR means no colours", shown(NO_COLOR="1")["theme"], "none")
    w.same("a setting is written and read back", (set_("theme", "light").returncode, shown()), (0, dict(usual, theme="light")))
    w.same("a theme that you chose counts for more than NO_COLOR", shown(NO_COLOR="1")["theme"], "light")
    wrong, value = set_("colour", "light"), set_("theme", "blue")
    w.record(wrong.returncode == 1 and all(name in wrong.stderr for name in usual), "a wrong name fails, and names the ones there are", wrong.stderr)
    w.record(value.returncode == 1 and "dark, light, plain, none" in value.stderr and shown()["theme"] == "light", "a wrong value too, and changes nothing", value.stderr)
    wrong, name = set_("colour"), set_("theme")
    w.record(wrong.returncode == 1 and all(name in wrong.stderr for name in usual), "a wrong name without a value fails in the same way", wrong.stdout + wrong.stderr)
    w.record(name.returncode == 0 and name.stdout.startswith("theme = light ") and "dark, light, plain, none" in name.stdout and "motion" not in name.stdout, "and a right one shows that setting, with what it can be", name.stdout)
    chosen.write_bytes(b"# mine\ntheme = pink\nmotion=CALM   # less busy\nround_labels\n\xff\xfe = no\nfor_you = \n=\nround_labels = no\nshape = round\n")
    w.same("spoiled lines and unknown names are skipped", shown(), dict(usual, motion="calm", round_labels="no"))
    set_("motion", "still")
    set_("for_you", "on")
    w.same("your remarks and all other lines stay when one is changed", chosen.read_bytes(),
           b"# mine\ntheme = pink\nmotion = still  # less busy\nround_labels\n\xff\xfe = no\nfor_you = on\n=\nround_labels = no\nshape = round\n")
    if os.geteuid():                        # nothing is forbidden to root
        before = chosen.read_bytes()
        chosen.chmod(0)
        failed = set_("motion", "calm")
        chosen.chmod(0o600)
        w.record(failed.returncode == 1 and "Could not read" in failed.stderr and chosen.read_bytes() == before, "a file that cannot be read is not replaced", failed.stdout + failed.stderr)
    chosen.write_text("# x\n" * 40000 + "theme = light\n")
    set_("motion", "calm")
    w.same("nor is a long one cut", len(chosen.read_text().splitlines()), 40002)
    chosen.unlink()
    chosen.mkdir()
    w.same("a folder in place of that file stops nothing, and nothing is left beside it", (shown(), set_("theme", "light").returncode, os.listdir(chosen.parent)), (usual, 1, ["settings"]))
    chosen.rmdir()
    import resource
    full = subprocess.run([w.program, "set", "theme", "light"], env=w.env, capture_output=True, text=True, preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0)))
    w.same("when the file cannot be written, as on a full disk, it says so and leaves no half file", (full.returncode, "Could not write" in full.stderr, os.listdir(chosen.parent)), (1, True, []))

    # many writers
    for tab in list(panes)[1:]:
        fire("SessionStart", tab, source="startup")
        fire("UserPromptSubmit", tab, prompt=f"Work for {tab}")
    for run in [w.fire(panes[tab], "Stop", wait=False, **about(tab), last_assistant_message=f"Did {tab}") for tab in list(panes)[1:]]:
        run.wait()
    w.same("12 that finish at the same moment leave 12 entries", (sorted(kept()["work"]), today()["finished"]), (sorted("talk-" + tab for tab in list(panes)[1:]), 12))
    w.same("in a file that only you can read", oct(file().stat().st_mode & 0o777), "0o600")
    one = kept()["work"]["talk-t1"]
    w.same("an entry says whose work it is, and where", {key: one[key] for key in ("sid", "pane", "server", "pid", "name", "project", "title", "ended", "closed")},
           {"sid": "talk-t1", "pane": panes["t1"], "server": w.inner("display", "-p", "#{pid}"), "pid": str(os.getpid()), "name": "t1", "project": "alpha", "title": "Work for t1", "ended": "", "closed": 0})
    w.record(abs(one["since"] - time.time()) < 60 and one["since"] == int(options("since")[0]) and one["asked"] == int(options("asked")[0]), "and when you asked and it finished", str(one))
    w.same("its request and answer are kept for when it comes back", {key: kept()["last"]["talk-t1"][key] for key in ("task", "said")}, {"task": "Work for t1", "said": "Did t1"})

    # a finish
    fire("UserPromptSubmit", "t1", prompt="Next")
    before = today()["finished"], kept()["work"]["talk-t1"]["since"]
    put("asked", "1000")
    fire("Stop", "t1", last_assistant_message="Started a helper", background_tasks=[{"type": "subagent"}])
    w.same("a stop while a helper still runs is no finish", (today()["finished"], kept()["work"]["talk-t1"]["since"], options("state")), (*before, ("work",)))
    fire("Stop", "t1", last_assistant_message="All done")
    w.same("the stop after it is", (today()["finished"], kept()["work"]["talk-t1"]["asked"]), (before[0] + 1, 1000))
    fire("UserPromptSubmit", "t1", prompt="<task-notification>x")
    fire("Stop", "t1", last_assistant_message="One more thing")
    w.same("a second finish for the same request is not counted again, and its answer is the one that is kept", (today()["finished"], kept()["last"]["talk-t1"]["said"]), (before[0] + 1, "One more thing"))

    # what a Claude leaves for you
    block = "All green.\n\n**For you:**\n\n- ask: Say when it may **go live**\n- note: The messages are `English` only\n\nThat is all."
    out = finish("t2", said=block)
    w.same("while the setting is off, nothing is taken out of an answer and nothing is said to Claude", (kept()["left"], "Say when" in options("said", tab="t2")[0], out.stdout, fire("SessionStart", "t2", source="startup").stdout), ([], True, "", ""))
    set_("for_you", "on")
    told = [fire("SessionStart", "t2", source=source).stdout for source in ("startup", "resume", "clear", "compact")]
    w.record(len(set(told)) == 1 and "`For you:`" in told[0] and "- ask:" in told[0] and len(told[0]) < 10000, "while it is on, Claude is told of it at every start, also after the conversation was made shorter", str(told))
    (home / "as-store").mkdir()
    (home / "as-store/claude").symlink_to(shutil.which("bash"))
    inside = subprocess.run([str(home / "as-store/claude"), "-c", f"bash -c {shlex.quote(shlex.quote(w.program) + ' hook; true')}; true"], text=True, capture_output=True,
                            input=json.dumps(dict(about("t2", session_id="inner"), hook_event_name="SessionStart", source="startup")), env=w.hook_env(panes["home"]))
    w.same("a Claude inside a Claude is told nothing", inside.stdout, "")
    out = finish("t2", said=block)
    left = [(one["kind"], one["text"], one["sid"], one["name"]) for one in kept()["left"]]
    w.same("its asks and notes are kept", left, [("ask", "Say when it may go live", "talk-t2", "t2"), ("note", "The messages are English only", "talk-t2", "t2")])
    w.same("the answer on the list is without them, and the hook says nothing then", (options("said", tab="t2")[0], out.stdout), ("All green. That is all.", ""))
    finish("t2", said=block)
    w.same("the same ask in the next answer is not kept twice", len(kept()["left"]), 2)
    fire("UserPromptSubmit", "t2", prompt="x")
    for _ in range(2):
        fire("Stop", "t2", last_assistant_message=block.replace("live", "out"), background_tasks=[{"type": "subagent"}])
    w.same("nothing is kept before it is really finished, so until then it stays in the answer", (len(kept()["left"]), "Say when it may go out" in options("said", tab="t2")[0]), (2, True))
    fire("UserPromptSubmit", "t2", prompt="Also this")
    fire("Stop", "t2", last_assistant_message="All done.")
    w.same("at the finish it is, once, also when the last answer does not say it again", ([one["text"] for one in kept()["left"]][2:], options("said", tab="t2")), (["Say when it may go out"], ("All done.",)))
    fire("UserPromptSubmit", "t2", prompt="x")
    fire("Stop", "t2", last_assistant_message="All done.")
    w.same("and not at the one after that", len(kept()["left"]), 3)
    do("m.edit_store(data['socket'], lambda kept: kept['left'].pop(), now)")
    w.same("the list gives each Claude its own asks", (w.facts()["t2"]["asks"], w.facts()["t3"]["asks"]), (["Say when it may go live"], []))
    cases = [("in a block of code", "Write it like this:\n```\nFor you:\n- ask: x\n```\nOk.", []), ("in a block that shows a block", "````\n```\nFor you:\n- ask: x\n```\nFor you:\n- ask: y\n````", []),
             ("in a block that is never closed", "~~~\nFor you:\n- ask: x", []), ("after such a block", "```\nx\n```\n## For you:\n- note: y", [("note", "y")]),
             ("two of them: the last", "For you:\n- ask: x\nText\nFor you:\n* **note:** y", [("note", "y")]), ("up to the first other line", "for you:\n- ask: x\n- done\n- ask: y", [("ask", "x")]),
             ("words in a sentence", "This is for you: a list\n- ask: x", []), ("nothing under it", "For you:\nHave fun", []), ("signs that change your screen", "For you:\n- ask: a\x1b[2J\u202eb #1; c", [("ask", "a [2J b #1; c")]),
             ("at most ten", "For you:\n" + "- ask: x\n" * 14, [("ask", "x")] * 10), ("at most 200 letters", "For you:\n- ask: " + "y" * 900, [("ask", "y" * 200)])]
    for label, answer, want in cases:
        w.same(f"what is left for you: {label}", m.left_for_you(answer)[1], want)
    w.same("an answer without the block stays as it is, and the rest of one with it too", [m.left_for_you(text)[0] for text in ("a\n- ask: b", "a\nFor you:\nb", "a\nFor you:\n" + "- ask: x\n" * 14 + "b")], ["a\n- ask: b", "a\nFor you:\nb", "a\nb"])
    started = time.perf_counter()
    for text in ("[" * 300000, "`" * 300000, "For you:\n" * 30000, "- " * 150000, "For you:\n- ask:" + " " * 300000 + "x", "For you:\n" + "- ask: x\n" * 30000):
        m.left_for_you(text), m.plain(text, 240)
    w.record(time.perf_counter() - started < 3, f"answers made of 300,000 odd signs take {time.perf_counter() - started:.2f} seconds together")
    w.same("a field of another shape costs only that", (finish("t2", said=["x"]).returncode, options("state", tab="t2")), (0, ("done",)))

    # what you do with finished work
    set_("for_you", "off")
    status = lambda tab, ahead=0: w.facts(ahead)[tab]["status"]
    shelf = lambda ahead=0: {one["name"]: one["where"] for one in w.facts(ahead)[""]["store"]["work"]}
    done_before, since = today()["checked"], options("since", tab="t3")[0]
    w.same("finished work is Finished, and other programs hear that", (status("t3"), watched()["t3"], shelf()["t3"], w.facts()["t3"]["entry"]), ("done", "done", "finished", "talk-t3"))
    w.same("checking it works", do(f"m.check_work(data, '{panes['t3']}', now)"), True)
    w.same("then it is Your turn, and marked as seen", (status("t3"), options("checked", "seen", tab="t3")), ("turn", (since, since)))
    w.same("its entry is gone, and the day counts it", ("talk-t3" in kept()["work"], today()["checked"]), (False, done_before + 1))
    w.same("other programs hear that it is idle", (watched()["t3"], w.facts()["t3"]["state"]), ("idle", "idle"))
    w.same("checking it once more changes nothing", (do(f"m.check_work(data, '{panes['t3']}', now)"), today()["checked"]), (False, done_before + 1))
    w.same("thirteen hours later it is Idle, and your request is still there", (status("t3", 13 * 3600), w.facts(13 * 3600)["t3"]["task"]), ("idle", "Work for t3"))
    time.sleep(1.1)                 # the time of a finish is in whole seconds
    finish("t3")
    w.same("a newer finish is Finished again", (status("t3"), "talk-t3" in kept()["work"], watched()["t3"]), ("done", True, "done"))
    later = int(time.time()) + 50           # of a finish that came after the look, on the pane and in the store
    stale = do(f"m.check_work(data, '{panes['t3']}', now)", before=f"(m.tmux('set', '-p', '-t', '{panes['t3']}', '@claude_since', '{later}', server=m.SERVER), m.edit_store(data['socket'], lambda kept: kept['work']['talk-t3'].update(since={later}), now))")
    w.same("one that finished again since the list looked is not marked, and its entry stays", (stale, options("checked", tab="t3"), "talk-t3" in kept()["work"], today()["checked"]), (False, ("",), True, done_before + 1))
    finish("t3")
    again = do("(m.edit_store(data['socket'], lambda kept: kept['work']['talk-t3'].update(since=int(now) + 60), now), m.check_work(data, 'talk-t3', now), 'talk-t3' in m.read_json(m.store_file(data['socket']))['work'])[2]")
    w.same("nor does a newer entry go with the older one", again, True)
    finish("t3")
    do("m.edit_store(data['socket'], lambda kept: kept['work'].pop('talk-t3'), now)")
    before = today()["checked"]
    w.same("a finish that could not be written down can be checked too, and counts once", (do(f"m.check_work(data, '{panes['t3']}', now)"), options("checked", tab="t3") == options("since", tab="t3"), today()["checked"] - before), (True, True, 1))
    for tab in ("t4", "t5", "t6"):
        do(f"m.check_work(data, '{panes[tab]}', now)")
    for tab in list(panes)[1:]:
        if kept()["work"].get("talk-" + tab):
            do(f"m.check_work(data, 'talk-{tab}', now)")
    w.same("when all of it is checked, nobody is up next", (say_next(), kept()["work"], shelf()), ("", {}, {}))
    fire("UserPromptSubmit", "t4", prompt="Stop this")
    fire("Interrupt", "t4", source="user")
    w.same("one that you stopped yourself has nothing to check", (status("t4"), do(f"m.check_work(data, '{panes['t4']}', now)"), "talk-t4" in kept()["work"]), ("turn", False, False))

    # put away
    away = lambda tab, more="": do(f"m.put_away(data, '{panes[tab]}')" + more)
    w.same("a Claude that you do not need now can be put away", (away("t4"), options("away", tab="t4"), w.facts()["t4"]["away"], w.facts()["t4"]["status"], watched()["t4"]), ("", (str(os.getpid()),), True, "turn", "idle"))
    do(f"m.bring_back('{panes['t4']}')")
    w.same("and brought back", (options("away", tab="t4"), w.facts()["t4"]["away"], watched()["t4"]), (("",), False, "turn"))
    fire("UserPromptSubmit", "t4", prompt="Work on")
    away("t4")
    w.same("one that works too, and it still counts as working", (w.facts()["t4"]["away"], status("t4"), watched()["t4"]), (True, "work", "work"))
    fire("PermissionRequest", "t4", tool_name="Bash", tool_input={"command": "ls"})
    w.same("it comes back by itself when it asks something", (options("away", "state", tab="t4"), w.facts()["t4"]["away"], watched()["t4"]), (("", "needs"), False, "needs"))
    w.same("a question cannot be put away", (away("t4"), options("away", tab="t4")), ("It still needs an answer", ("",)))
    race = do(f"m.put_away(data, '{panes['t4']}')", before="data['agents'][[a['window'] for a in data['agents']].index('t4')].update(status='work', kind='')")
    w.same("also not when it asked just after the list looked", (race, options("away", tab="t4")), ("It changed just now. Try it again", ("",)))
    put("away", str(os.getpid()), tab="t4")
    w.same("and a mark that is there anyway hides no question", (w.facts()["t4"]["away"], watched()["t4"]), (False, "needs"))
    fire("PermissionRequest", "t4", tool_name="Bash", tool_input={"command": "make"})
    screen("t4", "> ", "  esc to interrupt")
    until(lambda: "esc to" in w.inner("capture-pane", "-p", "-t", panes["t4"]))
    approved = do(f"m.put_away(data, '{panes['t4']}')", before="m.note_answers(data, now)")
    w.same("one whose question you have answered can be, while it is at work with that", (approved, options("away", "state", tab="t4"), w.facts()["t4"]["away"], watched()["t4"]), ("", (str(os.getpid()), "needs"), True, "work"))
    fire("PermissionRequest", "t4", tool_name="Bash", tool_input={"command": "make install"})
    screen("t4", "> ")
    w.same("and its next question brings it back", (options("away", "answered", tab="t4"), watched()["t4"]), (("", ""), "needs"))
    fire("PostToolBatch", "t4", tool_calls=[])
    away("t4")
    fire("Stop", "t4", last_assistant_message="Finished out of sight")
    w.same("one that finishes stays away, and its work is under To check", (w.facts()["t4"]["away"], watched()["t4"], shelf(), say_next()), (True, "idle", {"t4": "away"}, ""))
    put("away", "1", tab="t4")
    w.same("the mark of a Claude that was in this tab before means nothing", (w.facts()["t4"]["away"], watched()["t4"]), (False, "done"))
    w.same("finished work is checked, not put away", (away("t4"), options("away", tab="t4")), ("Its work is not checked yet", ("1",)))
    fire("UserPromptSubmit", "t4", prompt="Work on")
    fire("StopFailure", "t4", error="server_error")
    w.same("one that something stopped can be put away: it asks nothing", (away("t4"), w.facts()["t4"]["away"], watched()["t4"]), ("", True, "idle"))
    fire("SessionStart", "t4", source="clear", session_id="talk-t4")
    w.same("a new conversation starts in sight", options("away", tab="t4"), ("",))
    limit = f"You've hit your session limit · resets {time.strftime('%H:%M', time.localtime(time.time() + 7200))}"
    fire("StopFailure", "t4", error="rate_limit", last_assistant_message=limit)
    screen("t4", "> ", "  Continuing shortly")
    until(lambda: "shortly" in w.inner("capture-pane", "-p", "-t", panes["t4"]))
    away("t4")
    w.same("one that waits for a limit too", (status("t4"), w.facts()["t4"]["away"]), ("paused", True))
    screen("t4", "> ")
    put("until", str(int(time.time()) - 302), tab="t4")
    known = w.facts()["t4"]
    w.same("and it is back when it did not go on by itself", (known["status"], known["away"], watched()["t4"]), ("needs", False, "needs"))
    do("[side := m.Sidebar(), setattr(side, 'data', data), side.check_waits()][-1]")
    w.same("also once the list has stored that", options("state", "away", tab="t4"), ("needs", ""))

    # how long they waited for you
    waited = lambda: today()["waited"]
    ago = lambda **facts_: [put(key, str(int(time.time()) - seconds), tab="t5") for key, seconds in facts_.items()]
    ask = lambda: (fire("UserPromptSubmit", "t5", prompt="Go"), fire("PermissionRequest", "t5", tool_name="Bash", tool_input={"command": "make"}))
    start = waited()
    fire("UserPromptSubmit", "t5", prompt="Go")
    fire("PermissionRequest", "t5", tool_name="AskUserQuestion", tool_input={"questions": [{"question": "Tea or coffee?"}]})
    ago(since=120)
    fire("PostToolBatch", "t5", tool_calls=[], agent_id="helper1")
    between = waited() - start
    fire("PostToolBatch", "t5", tool_calls=[])
    w.record(between == 0 and 119 <= waited() - start <= 125, "a question waits for you until the next thing that Claude itself does", f"{between} {waited() - start}")
    start = waited()
    ask()
    ago(since=360)
    screen("t5", "> ", "  esc to interrupt")
    until(lambda: "esc to" in w.inner("capture-pane", "-p", "-t", panes["t5"]))
    do("(m.note_answers(data, now), m.note_answers(data, now + 100))[0]", ahead=-300)           # twice from one look, as two lists do that are open side by side
    first = options("answered", tab="t5")[0]
    do("m.note_answers(data, now)")
    w.record(abs(int(first or 0) - time.time() + 300) < 10 and options("answered", tab="t5")[0] == first, "when the list first sees that you approved something, it keeps that time", first)
    fire("PostToolBatch", "t5", tool_calls=[])
    w.record(50 <= waited() - start <= 70, "a tool that then runs for five minutes does not count as waiting for you", str(waited() - start))
    w.same("and the mark is gone", options("answered", tab="t5"), ("",))
    start = waited()
    ask()
    ago(since=360)
    fire("PostToolBatch", "t5", tool_calls=[])
    w.same("without that mark the wait is left out, because nobody knows how long it was", waited(), start)
    ask()
    do("m.note_answers(data, now)", before=f"m.tmux('set', '-p', '-t', '{panes['t5']}', '@claude_since', '5', server=m.SERVER)")
    w.same("a new request that came after the look is not marked as approved", options("answered", tab="t5"), ("",))
    for label, footer in (("", "  Esc to cancel"), (", also where a narrow pane cuts the last line of the question short", "  Esc to can…")):
        screen("t5", "> ", "  esc to interrupt")
        until(lambda: "esc to int" in w.inner("capture-pane", "-p", "-t", panes["t5"]))
        ask()
        do("m.note_answers(data, now)")
        early = options("answered", tab="t5")[0]
        screen("t5", "Do you want to proceed?", footer)
        until(lambda: "proceed" in w.inner("capture-pane", "-p", "-t", panes["t5"]))
        do("m.note_answers(data, now)")
        w.same(f"a look just before the question was on the screen does not count as your answer{label}", (early != "", options("answered", tab="t5")), (True, ("",)))
    screen("t5", "> ", "  esc to interrupt")
    until(lambda: "esc to int" in w.inner("capture-pane", "-p", "-t", panes["t5"]))
    do("m.note_answers(data, now)")
    marked = options("answered", tab="t5")[0]
    for label, lines in (("that shows something else than Claude's last line", ("Building the site", "step 3 of 9")), ("that is empty", ())):
        screen("t5", *lines)
        until(lambda: ("step 3" in w.inner("capture-pane", "-p", "-t", panes["t5"])) == bool(lines) and "esc to" not in w.inner("capture-pane", "-p", "-t", panes["t5"]))
        do("m.note_answers(data, now)")
        w.same(f"a screen {label} does not take your answer back: only a question on it does", (marked != "", options("answered", tab="t5")[0]), (True, marked))
    screen("t5", "> ", "  esc to interrupt")
    until(lambda: "esc to int" in w.inner("capture-pane", "-p", "-t", panes["t5"]))
    old_ones = home / ".local/state/claude-sidebar"
    long_ago = time.time() - 15 * 86400
    for name, notes, when in (("demo-0123abcd", [], long_ago), ("noted-0123abcd", [{"id": "1", "text": "Mine"}], long_ago), ("young-0123abcd", [], time.time()), ("no-store-0123abcd", None, long_ago), ("something-else", [], long_ago)):
        (old_ones / name / "panes").mkdir(parents=True)
        for path, text in (("panes/%0.json", "{}"), ("panes/%0.lock", ""), ("for-you.json", None if notes is None else json.dumps({"notes": notes, "last": {"x": {"task": "Old request", "since": int(when)}}}))):
            if text is not None:
                (old_ones / name / path).write_text(text)
                os.utime(old_ones / name / path, (when, when))
    mine = file().parent / "panes"
    for path in (mine / f"{panes['t1']}.json", mine / f"{panes['t1']}.lock", mine / f"{panes['t5']}.lock"):
        os.utime(path, (long_ago, long_ago))
    fire("PostToolBatch", "t5", tool_calls=[])
    w.record(time.time() - (mine / f"{panes['t5']}.lock").stat().st_mtime < 60, "a lock says when it was last used, so the one of a Claude that is at work is never an old one")
    ask()
    w.open("alpha")
    there = lambda name: sorted(str(path.relative_to(old_ones / name)) for path in (old_ones / name).rglob("*"))
    all_ = ["for-you.json", "panes", "panes/%0.json", "panes/%0.lock"]
    w.check("when a list starts, what Claudes left 14 days ago in another tmux goes, and your notes there stay",
            lambda: [there(name) for name in ("demo-0123abcd", "noted-0123abcd", "young-0123abcd", "no-store-0123abcd", "something-else")] == [[], ["for-you.json"], all_, [], all_]
            and not (old_ones / "demo-0123abcd").exists() and "Old request" not in (old_ones / "noted-0123abcd/for-you.json").read_text() and "Mine" in (old_ones / "noted-0123abcd/for-you.json").read_text())
    w.same("but nothing goes of the tmux that the list is in: a Claude that has been open for weeks keeps its file and its lock", [(mine / f"{panes['t1']}.{end}").exists() for end in ("json", "lock")], [True, True])
    ask()
    w.check("a list that is open does all this by itself", lambda: options("answered", tab="t5")[0])
    w.term("respawn-pane", "-k", "-t", "term", SLEEP)
    screen("t5", "> ")
    fire("Stop", "t5", last_assistant_message="Made")
    since = options("since", tab="t5")[0]
    do(f"m.check_work(data, '{panes['t5']}', now)")
    w.inner("set", "-pu", "-t", panes["t5"], "@claude_seen")          # as after a restart: another program puts the finish back, and not that you have seen it
    lost_ = options("seen", tab="t5")[0]
    do("m.note_answers(data, now)")
    w.same("work that you checked is marked as seen again where that mark was lost: the bar at the bottom reads nothing else", (lost_, options("seen", "state", tab="t5")), ("", (since, "done")))

    # your own notes, and what was left for you
    ids = [do(f"m.add_note(data, {text!r}, now)") for text in ("Call the printer today", "Water the plants  Tomorrow", "today", "  ", "x" * 300, "Look at #4; then `b`")]
    day = lambda more: time.strftime("%Y-%m-%d", time.localtime(time.mktime((*time.localtime()[:2], time.localtime().tm_mday + more, 12, 0, 0, 0, 0, -1))))
    w.same("your own notes are kept as you typed them. A last word today or tomorrow is the day it is for", [(one["text"], one["due"]) for one in kept()["notes"]],
           [("Call the printer", day(0)), ("Water the plants", day(1)), ("today", ""), ("x" * 200, ""), ("Look at #4; then `b`", "")])
    w.same("one without words is not", (ids[3], [bool(one) for one in ids]), ("", [True, True, True, False, True, True]))
    ask_ = next(one["id"] for one in kept()["left"] if one["kind"] == "ask")
    closed = [do(f"m.close_item(data, '{one}', now)") for one in (ids[2], ask_, ask_, "nobody")]
    w.same("closing a note or an ask takes it away and counts it, once", (closed, today()["closed"], [one["kind"] for one in kept()["left"]], len(kept()["notes"])), ([True, True, False, False], 2, ["note"], 4))
    known = w.facts()[""]["store"]
    w.same("the list gets them, with the counts of today", (len(known["notes"]), len(known["left"]), known["today"]["closed"], known["yesterday"]), (4, 1, 2, None))
    w.same("and tomorrow as those of yesterday", w.facts(86400)[""]["store"]["yesterday"], today())

    # a conversation ends, comes back, or its tab goes
    fire("UserPromptSubmit", "t6", prompt="Tidy the export")
    asked = options("asked", tab="t6")[0]
    fire("Stop", "t6", last_assistant_message="Tidied")
    fire("SessionEnd", "t6", reason="clear")
    fire("SessionStart", "t6", source="clear", session_id="talk-new")
    w.same("after /clear the work of the old conversation is still there, as ended and not as closed", [kept()["work"]["talk-t6"][key] for key in ("ended", "closed")] + [shelf()["t6"]], ["clear", 0, "ended"])
    w.same("and the new one starts with nothing", options("task", "said", tab="t6"), ("", ""))
    fire("SessionEnd", "t7", reason="exit")
    fire("SessionStart", "t7", source="resume", session_id="talk-t6")
    entry = kept()["work"]["talk-t6"]
    w.same("a conversation that comes back in another tab takes its work with it", (entry["pane"], entry["ended"], entry["closed"], shelf()["t7"]), (panes["t7"], "", 0, "open"))
    w.same("and has its request and answer again", options("task", "said", "asked", "state", tab="t7"), ("Tidy the export", "Tidied", asked, "idle"))
    note_ = do(f"[side := m.Sidebar(), setattr(side, 'data', data), side.dismiss('{panes['t7']}'), side.note][-1]")
    w.same("d has nothing to bring back then", (note_, options("state", "seen", tab="t7")), ("It is already idle", ("idle", "")))
    fire("SessionEnd", "t6", reason="exit", session_id="talk-t6")
    w.same("an end that is told late by the tab it was in before does not end it", kept()["work"]["talk-t6"]["ended"], "")
    count = today()["finished"]
    fire("Stop", "t7", session_id="talk-t6", last_assistant_message="Still tidy")
    w.same("a finish without a new request is not counted after that either", today()["finished"], count)
    fire("UserPromptSubmit", "t7", session_id="talk-t6", prompt="Go on")
    w.same("work that you did not check stays while its Claude works on", shelf()["t7"], "working")
    fire("PermissionRequest", "t7", session_id="talk-t6", tool_name="Bash", tool_input={"command": "ls"})
    w.same("also while it needs you, and it says so", shelf()["t7"], "needs")
    fire("PostToolBatch", "t7", session_id="talk-t6", tool_calls=[])
    w.same("and can be checked then", (do("m.check_work(data, 'talk-t6', now)"), options("checked", "state", tab="t7"), "talk-t6" in kept()["work"]), (True, ("", "work"), False))
    fire("Stop", "t7", session_id="talk-t6", last_assistant_message="Went on")

    finish("t8", "Sort the photos")
    finish("t9", "Sort the mails")
    w.inner("kill-pane", "-t", panes["t8"])
    w.same("a tab that is gone is closed, and its work stays", (shelf()["t8"], kept()["work"]["talk-t8"]["closed"] > 0, kept()["work"]["talk-t9"]["closed"]), ("closed", True, 0))
    young = do(f"data['panes'].remove('{panes['t9']}') or [a.update(sid='') for a in data['agents']] and m.kept_for_you(data, now) and 0")
    w.same("a tab that is only missing from the last look is not", (young, kept()["work"]["talk-t9"]["closed"]), (0, 0))
    fire("SessionStart", "t12", source="resume", session_id="talk-t8")
    entry = kept()["work"]["talk-t8"]
    w.same("a conversation whose tab was closed takes its work with it too when you open it again", (entry["pane"], entry["ended"], entry["closed"], shelf()["t12"]), (panes["t12"], "", 0, "open"))
    w.inner("kill-pane", "-t", panes["t12"])
    w.same("and when that tab goes as well, it is closed again", shelf()["t8"], "closed")
    w.same("you can check it all the same", (do("m.check_work(data, 'talk-t8', now)"), "talk-t8" in kept()["work"]), (True, False))
    finish("t10", "Sort the bills")
    w.inner("kill-pane", "-t", panes["t10"])
    w.facts()
    old = kept()
    w.facts(13 * 86400)
    w.same("after 13 days everything is still there", (kept()["work"], kept()["left"], kept()["last"]), (old["work"], old["left"], old["last"]))
    w.facts(15 * 86400)
    w.same("after 15 days all that came from Claudes is gone, and your notes stay", (kept()["work"], kept()["left"], kept()["last"], kept()["days"], len(kept()["notes"])), ({}, [], {}, {}, 4))

    # a damaged store
    finish("t9", "Sort the mails")
    whole = json.loads(file().read_text())
    file().write_text(json.dumps(dict(whole, left="x", days={"x": 5}, extra=1, notes=[5, {"id": "1", "text": "Mine"}, {"text": "no id"}], work={"a": 5, "b": {"since": "x"}, "c": {"since": int(time.time()), "size": [1], "shares": [5, "t1"], "base": "x"}, **whole["work"]})))
    known = w.facts()[""]["store"]
    w.same("a damaged entry costs only itself", (sorted(one["id"] for one in known["work"]), next(one["shares"] for one in known["work"] if one["id"] == "c"), known["left"], [one["text"] for one in known["notes"]]), (["c", "talk-t9"], ["t1"], [], ["Mine"]))
    time.sleep(1.1)
    finish("t9", "Sort the letters")
    w.same("and the next finish is stored, beside what is still whole", (today()["finished"], json.loads(file().read_text())["extra"], len(kept()["notes"])), (1, 1, 1))
    file().write_text("{ not json")
    w.same("a file that is not whole stops neither the list nor the hook", (w.facts()[""]["store"]["work"], finish("t9", "Sort it").returncode, sorted(kept()["work"])), ([], 0, ["talk-t9"]))
    if os.geteuid():                        # nothing is forbidden to root
        folder = file().parent
        folder.chmod(0o500)
        fire("UserPromptSubmit", "t9", prompt="Without a place to write")
        fire("Stop", "t9", last_assistant_message="Done anyway")
        failed = do("m.add_note(data, 'x', now)"), do(f"m.check_work(data, '{panes['t9']}', now)")
        folder.chmod(0o700)
        w.same("where nothing can be written, the status is still right, and a note says that it was not kept", (options("state", "said", tab="t9"), failed[0]), (("done", "Done anyway"), ""))

    # another tmux, and this one started again. w.names is what the checks call the servers
    inner, second = w.names["inner"], "store-other"
    try:
        fire("UserPromptSubmit", "t9", prompt="On the first tmux")
        fire("Stop", "t9", last_assistant_message="One")
        mine_, w.names["inner"] = panes, second
        w.env["CLAUDE_SIDEBAR_SERVER"] = second
        w.session("beta", "home", "t9", folder=work)
        w.names["other"] = second
        panes = {"t9": w.inner("list-panes", "-t", "beta:t9", "-F", "#{pane_id}")}
        w.inner("new-window", "-d", "-t", "beta:", "-n", "same", SLEEP)
        while mine_["t9"] not in w.inner("list-panes", "-a", "-F", "#{pane_id}").split():
            w.inner("new-window", "-d", "-t", "beta:", "-n", "same", SLEEP)
        panes["t9"] = mine_["t9"]
        fire("SessionStart", "t9", source="startup")
        finish("t9", "On the second tmux")
        w.same("a second tmux with the same number for a tab has a store of its own", (kept()["last"]["talk-t9"]["task"], len(kept()["work"])), ("On the second tmux", 1))
        w.inner("kill-pane", "-t", panes["t9"])
        w.facts()
        w.same("where a tab is closed there, it is closed only there", kept()["work"]["talk-t9"]["closed"] > 0, True)
        w.inner("kill-server")
        w.names["inner"], w.env["CLAUDE_SIDEBAR_SERVER"], panes = inner, inner, mine_
        w.facts()
        w.same("and here nothing changed", (kept()["last"]["talk-t9"]["task"], kept()["work"]["talk-t9"]["closed"]), ("On the first tmux", 0))
        fire("UserPromptSubmit", "t11", prompt="Another one")
        fire("Stop", "t11", last_assistant_message="Two")
        w.inner("kill-server")
        until(lambda: w.inner("list-sessions") is None)
        w.session("gamma", "home", "one", folder=work)
        w.facts()
        w.same("a tmux that was just started again gets time to bring conversations back", [kept()["work"][key]["closed"] for key in ("talk-t9", "talk-t11")], [0, 0])
        panes = {"back": w.inner("list-panes", "-t", "gamma:one", "-F", "#{pane_id}")}
        fire("SessionStart", "back", source="resume", session_id="talk-t9")
        fire("Stop", "back", session_id="talk-t9", last_assistant_message="One")          # as another program does that puts the status back
        w.facts(200)
        w.same("after three minutes, what did not come back is closed, and what did is not", [kept()["work"][key]["closed"] > 0 for key in ("talk-t9", "talk-t11")], [False, True])
        w.same("and checking that reaches the living Claude", (do("m.check_work(data, 'talk-t9', now)"), options("checked", tab="back") == options("since", tab="back"), w.facts()["one"]["status"]), (True, True, "turn"))
        count = today()["checked"]
        for apart in (0, 2):                    # seconds between the finish that was checked and the one that is put back
            fire("SessionEnd", "back", session_id="talk-t9", reason="exit")
            fire("SessionStart", "back", source="resume", session_id="talk-t9")
            since = str(kept()["last"]["talk-t9"]["since"] + apart)
            for key, value in (("state", "done"), ("since", since), ("seen", since)):
                put(key, value, tab="back")     # what claude-comeback puts back after a restart
            w.same(f"work that you checked before a restart is not Finished again, with {apart} seconds between the two times",
                   (w.facts()["one"]["status"], watched()["one"], do(f"m.check_work(data, '{panes['back']}', now)"), today()["checked"] - count), ("turn", "idle", False, 0))
        fire("UserPromptSubmit", "back", session_id="talk-t9", prompt="More")
        fire("Stop", "back", session_id="talk-t9", last_assistant_message="Two")
        w.same("but the next finish is", w.facts()["one"]["status"], "done")
        fire("SessionStart", "back", source="resume", session_id="talk-t9")
        since = str(kept()["last"]["talk-t9"]["since"])
        for key, value in (("state", "done"), ("since", since)):
            put(key, value, tab="back")
        w.same("also after a restart", w.facts()["one"]["status"], "done")
    finally:
        w.names["inner"], w.env["CLAUDE_SIDEBAR_SERVER"] = inner, inner


def change(w):
    """How much a Claude changed: counted with Git from your request on, in a repository made up here."""
    if not shutil.which("git"):
        return
    m, home, slow = load_program(w, "claude_sidebar_change"), w.home, w.home / "slow-git"
    shop = home / "repositories/shop"       # not in work: the other groups have folders there
    shop.mkdir(parents=True)
    clean_ = dict(w.env, GIT_CONFIG_GLOBAL="/dev/null", GIT_AUTHOR_NAME="Ada", GIT_AUTHOR_EMAIL="ada@example.com", GIT_COMMITTER_NAME="Ada", GIT_COMMITTER_EMAIL="ada@example.com")

    def git(*args, folder=shop):
        done = subprocess.run(["git", "-C", str(folder), *args], env=clean_, capture_output=True, text=True)
        return done.stdout if not done.returncode else done.stderr
    git("init", "-q", "-b", "main")
    for name, text in (("one.txt", "a\nb\nc\n"), ("two.txt", "a\nb\n"), ("src/three.txt", "a\n"), (".gitignore", "*.log\n")):
        (shop / name).parent.mkdir(exist_ok=True)
        (shop / name).write_text(text)
    git("add", ".")
    git("commit", "-qm", "Start")
    (shop / "one.txt").write_text("staged before\n")
    git("add", "one.txt")
    (shop / "two.txt").write_text("changed before\n")
    (shop / "unknown.txt").write_text("there before\n")
    w.session("alpha", "home", "one", "two", "three", "four", folder=shop)
    panes = dict(line.split() for line in w.inner("list-panes", "-s", "-t", "alpha", "-F", "#{window_name} #{pane_id}").splitlines())
    file = lambda: next(home.glob(f".local/state/claude-sidebar/{w.names['inner']}-*/for-you.json"))
    entry = lambda tab="one": m.shaped(json.loads(file().read_text()))["work"].get("talk-" + tab, {})
    fire = lambda name, tab="one", env=None, cwd=shop / "src", **more: w.fire(panes[tab], name, env=env, session_id="talk-" + tab, cwd=str(cwd), **more)
    changed = lambda tab="one": w.option(panes[tab], "changed")
    base = lambda tab="one": (lambda found: found if found.get("at") else None)((w.kept(panes[tab]) or {}).get("base") or {})     # None while it is still being made
    check = lambda tab="one", before="None", one=None: w.ask_program(f"(lambda data: (m.facts(data, time.time()), {before}, m.check_work(data, '{one or panes[tab]}', time.time())))(m.load())").split()[-1].rstrip(")")

    def ask(tab="one", **more):
        """A request, and the wait for what a hook leaves running. Claude needs longer than that before it changes something."""
        fire("UserPromptSubmit", tab, prompt="Go", **more)
        w.wait_for("the files as they were at the request", lambda: base(tab))

    w.env["CLAUDE_SIDEBAR_LOG"] = str(home / "change.log")          # there the program says when a size is known, also when there is none
    counted = lambda: [line for line in (home / "change.log").read_text().splitlines() if json.loads(line)[2] == "size"]

    def finish(tab="one", **more):
        """A finish, the wait until its change is counted, and what its entry says then."""
        before = len(counted())
        fire("Stop", tab, last_assistant_message="Done", **more)
        w.wait_for("the size of the change", lambda: len(counted()) > before, 25)
        return entry(tab)["size"]

    for tab in ("one", "two", "three", "four"):
        fire("SessionStart", tab, source="startup")
    before = git("status", "--porcelain"), git("diff", "--cached"), (shop / ".git/index").read_bytes(), git("stash", "list")
    (shop / ".git/hooks").mkdir(exist_ok=True)
    (shop / ".git/hooks/post-index-change").write_text(f"#!/bin/sh\necho x >> {shlex.quote(str(home / 'started-a-hook'))}\n")
    (shop / ".git/hooks/post-index-change").chmod(0o755)
    ask(env=dict(w.hook_env(panes["one"]), GIT_DIR="/nowhere", GIT_WORK_TREE="/nowhere", GIT_INDEX_FILE="/nowhere/index"))         # as when Claude itself was started by a hook of Git
    w.record("tree" in base() and not (home / "started-a-hook").exists(), "what Claude's environment says about Git does not matter, and no hook of the repository is started", str(base()))
    (shop / ".git/hooks/post-index-change").unlink()
    w.same("your files, what you have staged and your stashes stay as they are", (git("--no-optional-locks", "status", "--porcelain"), git("diff", "--cached"), (shop / ".git/index").read_bytes(), git("stash", "list")), before)
    w.same("nothing done: no numbers", (finish(), changed()), ([], ""))
    (shop / "one.txt").write_text("staged before\nand one more\n")
    (shop / "src/three.txt").write_text("other\n")
    (shop / "new.txt").write_text("x\ny\nz")
    (shop / "left-out.log").write_text("x\n")
    w.same("two files changed and one new, not counting what was different before the request, nor what Git ignores", (finish(), changed()), ([3, 5, 1], "3 5 1"))
    w.same("the list knows it", (w.facts()["one"]["changed"], w.facts()[""]["store"]["work"][0]["size"]), ([3, 5, 1], [3, 5, 1]))
    w.same("still nothing staged that was not", git("diff", "--cached", "--name-only"), "one.txt\n")
    git("add", "-A")
    git("commit", "-qm", "Work")
    w.same("a commit in between is still counted, and a file that was there before and is only added now is not", finish(), [3, 5, 1])
    ask()
    w.same("the size is gone while it works", changed(), "")
    (shop / "two.txt").unlink()
    git("mv", "src/three.txt", "src/four.txt")
    (shop / "picture.bin").write_bytes(b"\0\1\n" * 50)
    (shop / "unknown.txt").write_text("there before\nnow more\n")
    w.same("work that you did not check is counted together with what came after it: also a file that is gone, one with another name and one that is no text", finish(), [7, 7, 2])
    check()
    w.record(base() is None and not entry(), "when you check it, that is where the next count starts")
    ask()
    (shop / "one.txt").write_text("staged before\n")
    w.same("so what you checked is not counted again, although nobody committed it", finish(), [1, 0, 1])
    live = next(home.glob(f".local/state/claude-sidebar/{w.names['inner']}-*/panes/{panes['one']}.json"))
    before = live.stat().st_mtime_ns
    check()
    w.same("checking is no sign of life of that Claude", (live.stat().st_mtime_ns, base()), (before, None))
    start = lambda what, *whose: subprocess.run([w.program, what, panes["one"], *whose], env=w.hook_env(panes["one"]))
    start("base", str(os.getpid()), "another", "0")
    start("base", "1", "talk-one", "0")
    w.same("a base that comes late, for a Claude that has left this tab, is not kept", base(), None)

    ask()
    ask("two")
    (shop / "one.txt").write_text("both\n")
    apart = home / "repositories/apart"
    apart.mkdir()
    fire("PostToolBatch", "two", tool_calls=[])
    fire("PostToolBatch", "three", tool_calls=[], cwd=apart)
    size = finish()
    w.same("another Claude that worked in the same checkout meanwhile is named beside the size, but not one that worked elsewhere, nor one that did nothing since then",
           (size, entry()["shares"], w.facts()["one"]["shares"]), ([1, 1, 1], ["two"], "two"))
    git("switch", "-qc", "other")
    w.same("after a change of branch there is no size", (finish(), changed()), ([], ""))
    git("switch", "-q", "main")
    git("commit", "-qam", "Both")
    check()
    ask()
    git("reset", "-q", "--hard", "HEAD~1")
    w.same("nor after going back to an earlier commit", finish(), [])
    check()
    ask()
    elsewhere = home / "repositories/elsewhere"
    elsewhere.mkdir()
    git("init", "-q", "-b", "main", folder=elsewhere)
    (shop / "one.txt").write_text("changed here\n")
    w.same("nor when it went to another repository", finish(cwd=elsewhere), [])
    check()
    git("checkout", "-q", "--detach")
    git("worktree", "add", "-q", "--detach", str(home / "repositories/beside"))
    ask()
    (home / "repositories/beside/two.txt").write_text("changed there\n")
    w.same("nor when it went to another folder of the same repository, at the same commit", finish(cwd=home / "repositories/beside"), [])
    check()
    (elsewhere / "first.txt").write_text("a\nb\n")
    fire("SessionStart", "three", source="startup", cwd=elsewhere)
    ask("three", cwd=elsewhere)
    (elsewhere / "second.txt").write_text("a\nb\n")
    os.mkfifo(elsewhere / "pipe")
    w.same("a repository without a commit works too, and a pipe in it holds nobody up", finish("three", cwd=elsewhere), [1, 2, 0])
    check("three")
    for n in range(201):
        (elsewhere / f"many-{n}.txt").write_text("x")
    ask("three", cwd=elsewhere)
    w.same("with more than 200 files that Git does not know there is no size", (finish("three", cwd=elsewhere), "tree" in base("three")), ([], False))
    bare = home / "repositories/no-git"
    bare.mkdir()
    fire("SessionStart", "three", source="startup", cwd=bare)
    ask("three", cwd=bare)
    (bare / "x.txt").write_text("x\n")
    w.same("outside Git there is no size", (finish("three", cwd=bare), changed("three")), ([], ""))
    git("init", "-q", folder=bare)
    ask("three", cwd=bare)
    w.same("also not of a part of the work, when Git came later", finish("three", cwd=bare), [])

    # what is counted from where, when you check at another moment than between two requests
    git("checkout", "-q", "-f", "main")
    git("reset", "-q", "--hard")
    check()
    parts = [shop / f"part-{n}.txt" for n in range(6)]
    write = lambda *numbers: [parts[n].write_text("x\n") for n in numbers]
    ask()
    write(0)
    finish()
    fire("UserPromptSubmit", prompt="And the rest")
    w.same("work can be checked while its Claude is at work with your next request", (entry()["size"], check(one="talk-one"), entry()), ([1, 1, 0], "True", {}))
    w.wait_for("the files as they were at the check", base)
    write(1, 2)
    w.same("what it does after that is counted from your check on", finish(), [2, 2, 0])
    fire("UserPromptSubmit", prompt="And one more")
    write(3)
    w.same("and stays counted at the next finish", finish(), [3, 3, 0])
    later = int(time.time()) + 50
    stale = check(before=f"m.tmux('set', '-p', '-t', '{panes['one']}', '@claude_since', '{later}', server=m.SERVER), m.edit_store(data['socket'], lambda kept: kept['work']['talk-one'].update(since={later}), time.time())")
    w.same("a check that comes too late, because it finished again, leaves the count as it is", (stale, base() is not None, bool(entry())), ("False", True, True))
    stale = check(before=f"m.tmux('set', '-p', '-t', '{panes['one']}', '@claude_since', '{later + 50}', server=m.SERVER)")
    w.same("also in the moment when only the tab tells of the new finish, and the work to check is still the old one", (stale, base() is not None, bool(entry())), ("False", True, True))
    ask()
    write(4)
    w.same("so nothing is missing from the next one", finish(), [4, 4, 0])
    check()
    fire("UserPromptSubmit", prompt="<task-notification>x")
    w.check("a turn that Claude Code starts itself is counted from its start too", base)
    write(5)
    finish()
    ask()
    (shop / "one.txt").write_text("a small thing\n")
    w.same("and what it did is still in the count after your next request", finish()[:1], [2])

    # it takes time, and Claude does not wait for it
    slow.mkdir()
    (slow / "git").write_text(f"#!/bin/sh\nsleep ${{SLOW:-0.6}}\nexec {shlex.quote(shutil.which('git'))} \"$@\"\n")
    (slow / "git").chmod(0o755)
    held = dict(w.hook_env(panes["one"]), PATH=str(slow) + os.pathsep + w.env["PATH"])
    check()
    ask()
    (shop / "one.txt").write_text("slowly\n")
    started = time.perf_counter()
    fire("Stop", env=held, last_assistant_message="Done")
    took = time.perf_counter() - started
    w.record(took < 1 and entry()["size"] == [], f"the hook is done after {took:.2f} seconds, while the size is still being counted", str(entry().get("size")))
    w.check("which then comes", lambda: changed().startswith("1 1 ") and entry()["size"])
    fire("Stop", env=held, last_assistant_message="Done")
    fire("UserPromptSubmit", prompt="Next")
    time.sleep(5)
    w.same("a size that comes when it works again is not put on the row, only on the work to check", (changed(), entry()["size"][:1]), ("", [1]))
    fire("Stop", last_assistant_message="Done")
    since = str(entry()["since"])
    fire("SessionEnd", reason="exit")
    until(lambda: entry()["size"])
    start("size", str(os.getpid()), "talk-one", str(int(since) - 1))
    file().write_text(file().read_text().replace('"size": [1, ', '"size": [9, '))
    start("size", str(os.getpid()), "talk-one", str(int(since) - 1))
    first = entry()["size"][:1]
    start("size", str(os.getpid()), "talk-one", since)
    w.same("one that comes after Claude has left still belongs to its work, but not that of an earlier finish", (first, entry()["size"][:1], entry()["ended"]), ([9], [1], "exit"))
    w.same("and it leaves nothing on the tab", w.inner("show", "-p", "-t", panes["one"]), "")

    # an answer that is there before the files as they were are noted, a file that is very large, and a Git that takes too long
    before = entry()["base"]
    fire("SessionStart", source="resume")
    w.same("a conversation that comes back counts on from where it was", (base(), "tree" in before), (before, True))
    finish()
    check()
    fire("UserPromptSubmit", prompt="Quick", env=dict(held, SLOW="0.9"))
    early = base()
    size = finish()
    w.same("a very quick answer waits for the files as they were, as long as that can take, and its hook does not", (early, size, "tree" in base(), "tree" in entry()["base"]), (None, [], True, True))
    (shop / "large.txt").write_text("x\n" * 600000)
    w.same("a file of more than a megabyte counts, without its lines", finish(), [1, 0, 0])
    folder, began = str(shop), time.monotonic()
    before, m.git_program = m.git_program, lambda: str(slow / "git")
    try:
        m.Git(folder, patience=0.2)
        said = "it went on"
    except (m.NoSize, subprocess.TimeoutExpired):
        said = "stopped"
    m.git_program = before
    w.same("a Git that takes too long is stopped", (said, time.monotonic() - began < 3, m.PATIENCE), ("stopped", True, 10))

    # a base that was asked for and never came, and who may write one
    check()
    began = time.monotonic()
    start("size", str(os.getpid()), "talk-one", "1")
    w.record(time.monotonic() - began < 2, f"where no files as they were are noted and none are coming, counting ends at once ({time.monotonic() - began:.1f} seconds)")
    note = lambda base_: live.write_text(json.dumps(dict(json.loads(live.read_text()), base=base_)))
    note({"asked": 5})
    began = time.monotonic()
    start("size", str(os.getpid()), "talk-one", "1")
    w.record(time.monotonic() - began < 2, f"nor where they were asked for long ago and never came, and no request has replaced that since ({time.monotonic() - began:.1f} seconds)")
    start("base", str(os.getpid()), "talk-one", "7")
    other = (w.kept(panes["one"]) or {}).get("base")
    start("base", str(os.getpid()), "talk-one", "5")
    w.same("the files as they were are only noted by the one that was asked for them, not by one that was started for another moment", (other, "tree" in (base() or {})), ({"asked": 5}, True))
    check()
    note({"asked": int((time.time() - 60) * 1000)})                 # its program was stopped, or could not start
    fire("UserPromptSubmit", prompt="Go")
    (shop / "one.txt").write_text("after a base that never came\n")
    began = time.monotonic()
    size = finish()
    w.record(size == [] and time.monotonic() - began < 6 and base() and "tree" not in base(), f"a base that was asked for a minute ago and never came is given up: no size, and nobody waits for it ({time.monotonic() - began:.1f} seconds)", f"{size} {base()}")
    check()
    ask()
    (shop / "one.txt").write_text("and after the next check\n")
    w.same("and after your next check there is a size again", finish(), [1, 1, 1])
    check()
    fire("UserPromptSubmit", prompt="Which one?")
    fire("PermissionRequest", tool_name="AskUserQuestion", tool_input={"questions": [{"question": "Tea or coffee?"}]})
    w.wait_for("the files as they were at the request", base)
    first = base()["at"]
    (shop / "one.txt").write_text("while it asks\n")
    finish()
    fire("UserPromptSubmit", prompt="And?")
    fire("PermissionRequest", tool_name="AskUserQuestion", tool_input={"questions": [{"question": "Milk?"}]})
    w.same("work can be checked while its Claude waits for your answer", check(one="talk-one"), "True")
    w.wait_for("the files as they were at the check", lambda: base() and base()["at"] > first)
    (shop / "after-the-answer.txt").write_text("x\n")
    w.same("and what it does after your answer is counted from that check on", finish(), [1, 1, 0])
    check()
    ask()
    (shop / "one.txt").write_text("slow and gone\n")
    fire("Stop", env=held, last_assistant_message="Done")
    fire("SessionEnd", reason="exit")
    w.record("tree" in entry().get("base", {}), "a Claude that leaves right after it finished takes the files as they were along to its work to check", str(entry()))
    w.check("so the size still comes, although the tab knows nothing of it any more", lambda: entry()["size"][:1] == [1], 25)
    fire("SessionStart", source="resume")

    # a Mac, where Git can be a stand-in that asks to install it
    m.shutil = type("Which", (), {"which": staticmethod(lambda name, path=None: "/usr/bin/git")})
    m.sys = type("Mac", (), {"platform": "darwin"})
    real, answers = m.subprocess, []
    m.subprocess = type("Asked", (), {"run": staticmethod(lambda args, **more: (answers.append(args), subprocess.CompletedProcess(args, 2))[1])})
    w.same("on a Mac without the command line tools, Git is not started", (m.git_program(), answers), (None, [["xcode-select", "-p"]]))
    m.subprocess = type("Asked", (), {"run": staticmethod(lambda args, **more: subprocess.CompletedProcess(args, 0))})
    w.same("with them it is", m.git_program(), "/usr/bin/git")
    m.subprocess = real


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
        w.check(f"{how}, detaching says what keeps running and how to go back",
                lambda: "You left the sidebar. 1 session keeps running." in w.screen() and "To go back, type claude-sidebar and press Enter." in w.screen())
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
    state = folder / ".local/state/claude-sidebar/default-0123abcd/panes/%0.json"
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
    (folder / ".local/bin/claude-sidebar-views.py").write_text("old")
    w.same("the same for the file that draws, which lies beside the program", (run("check").returncode, run().returncode, contents(folder) == first, sorted(name for name in first if "claude-sidebar" in name and "bin/" in name)),
           (1, 0, True, [".local/bin/claude-sidebar", ".local/bin/claude-sidebar-views.py"]))
    (folder / ".local/bin/claude-sidebar-views.py").unlink()
    w.same("and when it is missing", (run("check").returncode, run().returncode, contents(folder) == first), (1, 0, True))
    hooks_ = json.loads(first[".claude/settings.json"])["hooks"]
    w.same("it asks Claude Code to tell it 11 kinds of event, and Claude waits for all of them but the one before every tool",
           (len(hooks_), [name for name, groups in hooks_.items() if groups[0]["hooks"][0].get("async")]), (11, ["PreToolUse"]))
    asked = hooks_["Notification"][0]["matcher"].split("|")
    w.same("and for every kind of notice that the program understands, and no other", sorted(asked), sorted(load_program(w, "claude_sidebar_installed").NOTICES))
    state.parent.mkdir(parents=True)
    state.write_text('{"cwd": "/home/somebody/secret-plan"}')
    (state.parents[1] / "for-you.json").write_text('{"notes": [{"id": "1", "text": "secret-plan"}]}')
    settings = folder / ".config/claude-sidebar/settings"
    settings.parent.mkdir(parents=True)
    settings.write_text("theme = light\nround_labels = perhaps\n# secret-plan\n")
    w.same("a file with settings that you changed by hand is no reason for check to complain", (run("check").returncode, "Already up to date" in run().stdout), (0, True))
    run("uninstall")
    w.same("uninstalling leaves nothing behind", contents(folder), {})
    w.record(not state.parents[2].exists() and not [f for f in folder.rglob("*") if f.is_file() and "secret-plan" in f.read_text(errors="replace")],
             "also no copy in the backups of what the sidebar kept about your Claudes, and none of your settings")
    said = run().stdout
    w.record("claude-sidebar set for_you on" in said and "context" in said, "installing says how to switch on what costs something, and what it costs", said)
    settings.parent.mkdir(parents=True)
    settings.write_text("for_you = off\n")
    (folder / ".local/bin/claude-sidebar").write_text("old")
    said = run().stdout
    w.record("Changed" in said and "for_you" not in said, "but not to somebody who has chosen", said)
    (settings.parent / "mine").write_text("x")
    (settings.parent / "settings.new").write_text("half")       # what a computer that stopped in that moment leaves
    if os.geteuid():                        # nothing is forbidden to root
        settings.chmod(0)
        w.same("settings that cannot be read stop neither check nor uninstalling", (run("check").returncode, run("--dry-run").returncode), (0, 0))
    said = run("uninstall").stdout
    w.record("your own notes" in said and "without a copy" in said, "uninstalling says that your notes and settings are gone for good", said)
    w.same("a file of your own beside the settings stays", contents(folder), {".config/claude-sidebar/mine": "x"})

    folder, run = home("notes-elsewhere", SETUP_SYSTEM="Linux")
    other = w.home / "other-disk"
    for path in (other / "default-0123abcd/panes/%0.json", other / "default-0123abcd/panes/%0.lock", other / "default-0123abcd/for-you.json", other / "work-0123abcd/for-you.json.new",
                 other / "shared-0123abcd/panes/%1.json", other / "shared-0123abcd/mine.txt", other / "holiday/plan.txt", other / "photos-20261229/beach.jpg"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("text")
    run()
    (folder / ".local/state").mkdir(parents=True)
    (folder / ".local/state/claude-sidebar").symlink_to(other)
    said = run("uninstall").stdout
    w.same("where that folder is a link, the notes behind it go too, and nothing else there", ("Removed: ~/.local/state/claude-sidebar" in said, os.path.lexists(folder / ".local/state/claude-sidebar"),
           sorted(str(f.relative_to(other)) for f in other.rglob("*") if f.is_file())), (True, False, ["holiday/plan.txt", "photos-20261229/beach.jpg", "shared-0123abcd/mine.txt"]))
    if os.geteuid():                        # nothing is forbidden to root
        folder, run = home("notes-stay", SETUP_SYSTEM="Linux")
        run()
        locked = folder / ".local/state/claude-sidebar/default-0123abcd/panes"
        locked.mkdir(parents=True)
        (locked / "%0.json").write_text("text")
        locked.chmod(0o500)
        said = run("uninstall").stdout
        locked.chmod(0o700)
        w.record("could not remove ~/.local/state/claude-sidebar" in said and "Removed: ~/.local/state" not in said, "what cannot be removed is not called removed", said)
        folder, run = home("notes-elsewhere-stay", SETUP_SYSTEM="Linux")
        other = w.home / "other-disk-locked"
        (other / "default-0123abcd").mkdir(parents=True)
        (other / "default-0123abcd/for-you.json").write_text("text")
        run()
        (folder / ".local/state").mkdir(parents=True)
        (folder / ".local/state/claude-sidebar").symlink_to(other)
        (other / "default-0123abcd").chmod(0o500)
        done = run("uninstall")
        (other / "default-0123abcd").chmod(0o700)
        w.record(not done.returncode and "Traceback" not in done.stderr and "could not remove ~/.local/state/claude-sidebar" in done.stdout and not (folder / ".local/bin/claude-sidebar").exists(),
                 "nor does a file behind that link that cannot be removed stop uninstalling", done.stdout[-600:] + done.stderr[-600:])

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
    w.same("lines once added by hand are replaced, not doubled", [now[".tmux.conf"].count("claude-sidebar focus"), *(now[".config/ghostty/config.ghostty"].count(x) for x in ("initial-command", "keybind = ctrl+shift+s="))], [1, 1, 1])
    run("uninstall")
    w.same("and the rest of those files is untouched", contents(folder), {".tmux.conf": "set -g mouse on\n\n# Plugins\nset -g @plugin 'x'\n", ".config/ghostty/config.ghostty": "font-size = 14\n"})

    own = {".tmux.conf": "set -g detach-on-destroy off\nset -g detach-on-destroy on\nbind -n M-1 select-window -t :1\nbind -N 'x y' -n C-Tab last-window\nset -s extended-keys always\nset -s extended-keys off\nset-hook -g session-window-changed[3] 'display hi'\n",
           ".config/ghostty/config.ghostty": "confirm-close-surface = false\nkeybind = ctrl+shift+e=unbind\nkeybind = alt+2=text:x\nkeybind = ctrl+shift+t=new_tab\nkeybind = ctrl+shift+c=copy_to_clipboard\n"}
    folder, run = home("own-lines", own, SETUP_SYSTEM="Linux")
    said = run().stdout
    w.same("it names each setting and key of yours that it also sets, and not the ones that are the same", re.findall(r"already has '(.*)':", said),
           ["keybind = alt+2=text:x", "keybind = ctrl+shift+t=new_tab", "bind -n M-1 select-window -t :1", "bind -N 'x y' -n C-Tab last-window", "set -s extended-keys off", "set -g detach-on-destroy on"])
    now = contents(folder)
    hooks_there = lambda text: re.findall(r"^set-hook -g (\S+)", text, re.M)
    w.same("the lines for the hooks and the browser keys come with it", (hooks_there(now[".tmux.conf"]), now[".tmux.conf"].count(" -n M-"), now[".config/ghostty/config.ghostty"].count("keybind = alt+")),
           (["session-window-changed[3]", "session-window-changed[90]", "client-session-changed[90]", "window-pane-changed[90]"], 10, 19))
    for name, line in ((".tmux.conf", "set-hook -g window-pane-changed[90]"), (".tmux.conf", 'bind -N "Go to tab 4"'), (".config/ghostty/config.ghostty", "keybind = ctrl+tab=")):
        (folder / name).write_text("".join(x for x in now[name].splitlines(True) if not x.startswith(line)))
        w.record(run("check").returncode == 1 and "misses our lines" in run("check").stdout, f"check notices that a line is gone: {line}")
        run()
    w.same("installing puts them back, once each", contents(folder), now)
    run("uninstall")
    w.same("uninstalling leaves your own lines, also the ones that are the same as ours", contents(folder), own)

    # GNOME and Ghostty's snap, in made-up folders
    snap = "[Desktop Entry]\nX-SnapInstanceName=ghostty\nVersion=1.0\nName=Ghostty\nType=Application\nExec=/snap/bin/ghostty --one\nIcon=/snap/ghostty/ghostty.png\nStartupWMClass=com.mitchellh.ghostty\nTerminal=false\nActions=new-window;\n\n[Desktop Action new-window]\nName=New Window\nExec=/snap/bin/ghostty --another\n"
    snaps, elsewhere = w.home / "snaps", w.home / "elsewhere"
    for path, text in ((snaps / "ghostty_ghostty.desktop", snap), (elsewhere / "applications/com.mitchellh.ghostty.desktop", snap)):
        path.parent.mkdir(parents=True)
        path.write_text(text)
    app = ".local/share/applications/com.mitchellh.ghostty.desktop"
    with_snap = dict(SETUP_SYSTEM="Linux", SETUP_SNAP_APPS=str(snaps), XDG_DATA_DIRS=str(w.home / "nothing-here"))
    folder, run = home("snap", **with_snap)
    said = run("--dry-run").stdout
    w.record(f"~/{app}: new file" in said and "+NoDisplay=true" in said and "drops its notifications" in said and not contents(folder), "--dry-run shows the file that lets GNOME show Ghostty's notifications, and why", said)
    w.record(f"MISSING  ~/{app} is not there yet" in run("check").stdout, "check says when it is missing")
    run()
    text = contents(folder).get(app, "")
    w.record(text.startswith("# Added by the Claude sidebar") and "[Desktop Entry]\nType=Application\nName=Ghostty\nExec=/snap/bin/ghostty --one\nIcon=/snap/ghostty/ghostty.png\n" in text
             and "\nNoDisplay=true\n" in text and not any(word in text for word in ("StartupWMClass", "New Window", "--another", "X-Snap")),
             "it has the name and icon of the snap, no second icon among your apps, and says that it is ours", text)
    if shutil.which("desktop-file-validate"):
        done = subprocess.run(["desktop-file-validate", str(folder / app)], capture_output=True, text=True)
        w.same("the system's own check of such files accepts it", (done.returncode, done.stdout + done.stderr), (0, ""))
    w.record(run("check").returncode == 0 and "Already up to date" in run().stdout, "with it, check is satisfied and a second install changes nothing")
    (snaps / "ghostty_ghostty.desktop").rename(snaps / "gone")
    w.record(run("check").returncode == 1 and "Changed" in run().stdout and app not in contents(folder), "when the snap is gone, installing again removes the file")
    (snaps / "gone").rename(snaps / "ghostty_ghostty.desktop")
    run()
    run("uninstall")
    w.same("uninstalling removes it", contents(folder), {})

    folder, run = home("snap-own", {app: snap}, **with_snap)
    run()
    w.record(contents(folder)[app] == snap and run("check").returncode == 0, "a file of your own with that name stays as it is")
    run("uninstall")
    w.same("also when you uninstall", contents(folder), {app: snap})
    for label, more in (("where GNOME finds Ghostty in another folder, nothing is added", dict(XDG_DATA_DIRS=f"/nowhere:{elsewhere}")), ("nor where Ghostty is not a snap", dict(SETUP_SNAP_APPS="/nowhere")),
                        ("nor on a Mac", dict(SETUP_SYSTEM="Darwin"))):
        folder, run = home(label.replace(" ", "-").replace(",", ""), **dict(with_snap, **more))
        run()
        w.record(app not in contents(folder) and run("check").returncode == 0, label)
    folder, run = home("snap-outside", **dict(with_snap, XDG_DATA_HOME=str(w.home / "real-home/.local/share")))
    run()
    w.record(app in contents(folder) and not (w.home / "real-home").exists(), "with another home folder, nothing is written outside it")

    outside = {"ghostty/config": "font-size = 14\n", "tmux/tmux.conf": "set -g mouse on\n"}
    for name, text in outside.items():
        (w.home / "real-config" / name).parent.mkdir(parents=True)
        (w.home / "real-config" / name).write_text(text)
    folder, run = home("config-outside", SETUP_SYSTEM="Linux", XDG_CONFIG_HOME=str(w.home / "real-config"))
    run()
    w.same("nor in the settings of the real one", (contents(w.home / "real-config"), ".tmux.conf" in contents(folder)), (outside, True))

    broken = dict(mine, **{".claude/settings.json": "{ not json"})
    folder, run = home("broken", broken, SETUP_SYSTEM="Linux")
    result = run()
    w.record(result.returncode and "Nothing was changed" in result.stderr and contents(folder) == broken, "with damaged settings it stops before changing anything", result.stdout + result.stderr)

    support = "Library/Application Support/com.mitchellh.ghostty/config"
    folder, run = home("mac", {support: "font-size = 14\n", ".config/ghostty/config": "theme = x\n"}, SETUP_SYSTEM="Darwin")
    run()
    now = contents(folder)
    w.record("quit-after-last-window-closed = true" in now[support] and now[".config/ghostty/config"] == "theme = x\n", "on a Mac it changes the Ghostty file that counts, with the Mac setting")
    w.record("keybind = ctrl+tab=" in now[support] and "alt+" not in now[support].lower(), "and leaves Alt and a number alone there, because those keys type signs on many Mac keyboards")
    folder, run = home("linked", {"dotfiles/tmux.conf": "set -g mouse on\n"}, SETUP_SYSTEM="Linux")
    (folder / ".tmux.conf").symlink_to(folder / "dotfiles/tmux.conf")
    run()
    w.record((folder / ".tmux.conf").is_symlink() and "claude-sidebar" in (folder / "dotfiles/tmux.conf").read_text(), "a linked settings file stays a link")


# ------------------------------------------------------------------ the pictures of the new look

MOMENTS, EXPECTED = HERE / "moments", HERE / "expected"
NAMED = {30: "black", 31: "red", 32: "green", 33: "yellow", 34: "blue", 35: "magenta", 36: "cyan", 37: "white", 90: "bright"}
SWITCHES = {1: "b", 2: "d", 3: "i", 4: "u", 7: "r"}
REDS = {"red", "#f38ba8", "#eba0ac", "#d20f39", "#e64553"}       # the red of the 16 colours, and red and maroon of both themes
BARE = {"PATH": "/nowhere", "HOME": "/nowhere"}                     # for a program that may read nothing but its input


def cells(line):
    """A row of terminal text as cells: (sign, text colour, background, switches). A colour is #rrggbb, the name of one of the 16, or ""
    for the terminal's own. The switches are letters: b bold, d dim, i italic, u underline, r reverse, and ? for a code that is none of these."""
    out, fg, bg, on = [], "", "", ""
    for codes, sign in re.findall(r"\x1b\[([0-9;]*)m|([^\x1b])", line):
        if sign:
            out.append((sign, fg, bg, on))
            continue
        parts = [int(part or 0) for part in codes.split(";")]
        while parts:
            code = parts.pop(0)
            if code == 0:
                fg, bg, on = "", "", ""
            elif code in (38, 48) and parts[:1] == [2] and len(parts) >= 4:
                colour = "#%02x%02x%02x" % tuple(parts[1:4])
                fg, bg, parts = (colour, bg, parts[4:]) if code == 38 else (fg, colour, parts[4:])
            elif code in NAMED:
                fg = NAMED[code]
            elif code - 10 in NAMED:
                bg = NAMED[code - 10]
            else:
                on = "".join(sorted(set(on + SWITCHES.get(code, "?"))))
    return out


def look_of(grid):
    """How each row looks, as text: its runs of cells with the same text colour, background and switches. The text colour of a cell with
    nothing in it cannot be seen, so it is left out: the order in which a program sends its codes changes nothing here."""
    out = []
    for row in grid:
        runs = []
        for sign, fg, bg, on in row:
            key = (fg or "-", bg or "-", on or "-") if sign != " " or set(on) & set("ur") else ("-", bg or "-", "".join(sorted(set(on) & set("r"))) or "-")
            if runs and runs[-1][1] == key:
                runs[-1][0] += 1
            else:
                runs.append([1, key])
        out.append("  ".join("%d %s %s %s" % (n, *key) for n, key in runs))
    return out


def words_of(grid):
    return ["".join(cell[0] for cell in row).rstrip() for row in grid]


def stored_pictures():
    """Every picture that is kept in expected/, from pictures.json: (name, the entry's name, the moment, the options of draw)."""
    table = json.loads((HERE / "pictures.json").read_text())

    def changed(entry, once=None):
        if entry["moment"] is None:
            return None
        data = json.loads((MOMENTS / (entry["moment"] + ".json")).read_text())
        data.update(entry.get("set", {}))
        for x in data["sessions"]:
            for tab in x["windows"].values():
                for a in tab["agents"]:
                    a.update(entry.get("claude", {}).get(a["target"], {}))
        for one in data["store"]["work"]:
            one.update(entry.get("work", {}).get(one["id"], {}))
        if once:
            data["flourish"] = {once[1]: [once[0], once[2]]}
        return data

    sized = lambda entry: ([] if "--size" in entry.get("options", []) else ["--size", "34x47"]) + entry.get("options", [])
    for name, entry in table["stills"].items():
        yield name, name, changed(entry), sized(entry)
    for name, entry in table["frames"].items():
        if "once" in entry:                     # something a figure does once: the frames after the one in which it started
            kind, pane, count = entry["once"]
            for k in range(1, count + 1):
                yield "%s-%d" % (name, k), name, changed(entry, (kind, pane, k)), sized(entry)
        else:
            for k in range(entry["frames"]):
                yield "%s-%d" % (name, k), name, changed(entry), sized(entry) + ["--frame", str(k)]


def draw_once(program, data, *options):
    """What claude-sidebar draw prints for this moment, as lines. It gets no tmux, no home folder and no PATH."""
    done = subprocess.run([str(program), "draw", *options], input=json.dumps(data), env=BARE, capture_output=True, text=True, timeout=60)
    return done.stdout.split("\n")[:-1] if not done.returncode else ["draw failed: " + done.stderr]


def draw_here(v, data, *options):
    """The same picture without starting the program: its file that draws, called as `draw` calls it. For the many checks that are about
    what is drawn and not about the program, which takes a tenth of a second to start."""
    given, flags, options = {"--view": "overview", "--size": "34x47", "--theme": "dark", "--motion": "lively", "--frame": "0", "--cursor": None}, set(), list(options)
    while options:
        one = options.pop(0)
        if one in given:
            given[one] = options.pop(0)
        else:
            flags.add(one)
    cols, rows = map(int, given["--size"].split("x"))
    if "--bar" in flags:
        screen = v.bar(data, cols, given["--view"], given["--theme"], "--square-labels" not in flags)
    else:
        screen = v.picture(data, cols, rows, "overview" if given["--view"] == "wide" else given["--view"], given["--theme"], given["--motion"], int(given["--frame"]), given["--cursor"],
                           "--no-header" not in flags, "--square-labels" not in flags, data.get("top", 0) if data else 0)
    return screen.text() if "--text" in flags else screen.lines()


def write_expected():
    """Write every stored picture again, from the program in this repo. Do this only on purpose: git diff then shows what changed on screen."""
    EXPECTED.mkdir(exist_ok=True)
    kept = {"DIFFERENCES.md"}
    for name, _, data, options in stored_pictures():
        grid = [cells(line) for line in draw_once(TOOL / "claude-sidebar", data, *options)]
        for ending, lines in ((".txt", words_of(grid)), (".look", look_of(grid))):
            (EXPECTED / (name + ending)).write_text("".join(line + "\n" for line in lines), encoding="utf-8")
            kept.add(name + ending)
    for file in EXPECTED.iterdir():
        if file.name not in kept:
            file.unlink()
    print(f"{(len(kept) - 1) // 2} pictures written to {EXPECTED}")


def load_views(w):
    """The installed file that draws, as a module."""
    loader = importlib.machinery.SourceFileLoader("claude_sidebar_views_checked", str(Path(w.program).parent / "claude-sidebar-views.py"))
    v = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(v)
    return v


def crowd(n):
    """A made-up moment with n Claudes in every status, with work to check, things left for you, notes and usage: for the sweeps."""
    kinds = ["needs", "done", "paused", "work", "turn", "idle", "work", "done", "needs", "work", "unknown", "turn"]
    data = moment([kinds[i % len(kinds)] for i in range(n)], here=min(3, n - 1))
    now, store = data["now"], data["store"]
    for i, a in enumerate(data["agents"]):
        a["sid"] = "talk-%d" % i
        a["task"] = ASKED[i % 3] if i % 4 else "Fix it"
        if a["state"] == "paused":
            a.update(state="work", stored="work", paused=True, waits=True, until=now + 3600, why="usage limit")
        elif a["state"] == "unknown":
            a.update(state="idle", stored="idle", told=False, since=0)
        elif a["state"] == "work":
            a.update(doing=("", "running tests", "editing retry_policy_tables_for_webhooks")[i // 3 % 3], steps=[i % 5, 4 + i] if i % 9 else None, work=("read", "edit", "test", "think")[i % 4],
                     quiet=900 * (i % 6 == 0), shares="search-speed" if i == 3 else "")           # every third: nothing known of what it does, or 40 letters of it
        elif a["state"] == "needs":
            a.update(kind="permission" if i % 2 else "question", command="git log --oneline v2.3.0..v2.4.0\n  | head -40" if i % 2 else "")
        elif a["state"] == "done":
            a.update(changed=[3 + i, 120, 31], entry=a["sid"], asks=["Say when it may go live"] if i == 1 else [])
            store["work"].append({"id": a["sid"], "sid": a["sid"], "pane": a["target"], "server": "1", "pid": a["pid"], "since": a["since"], "asked": a["since"] - 600, "name": a["name"],
                                  "project": a["session"], "title": a["title"], "top": a["top"], "size": a["changed"], "shares": [], "ended": "", "closed": 0, "where": "finished"})
            store["left"] += [{"id": "left-%d-%d" % (i, k), "kind": kind, "text": text, "sid": a["sid"], "name": a["name"], "time": a["since"]}
                              for k, (kind, text) in enumerate((("ask", "Say when it may go live"), ("note", "The error messages are only in English")))]
    if n >= 5:
        data["agents"][7 % n]["away"] = True
        store["work"].append({"id": "talk-gone", "sid": "talk-gone", "pane": "", "server": "1", "pid": "", "since": now - 7000, "asked": now - 8000, "name": "gift-wrap", "project": "",
                              "title": "Gift wrap as an option", "top": "", "size": [11, 340, 85], "shares": [], "ended": "", "closed": now - 6000, "where": "closed"})
        store["left"].append({"id": "left-gone", "kind": "note", "text": "Try the new retry settings on staging", "sid": "talk-other", "name": "retry-settings", "time": now - 3600})
        store["notes"] = [{"id": "note-1", "text": "Ask Sam about the staging database", "time": now - 7200, "due": time.strftime("%Y-%m-%d", time.gmtime(now))},
                          {"id": "note-2", "text": "Read the pull request on caching", "time": now - 7000, "due": ""}]
        store["today"] = {"finished": 4, "checked": 2, "waited": 240, "closed": 1}
        data["usage"] = {"5h": [96 if n > 5 else 30, now + 3600], "week": [41, now + 3 * 86400]}
    data.update(zone=0, keyboard=bool(n % 2), home="/srv")
    return data


def faults(v, theme, grid, cols, rows, spans=(), cursor=None):
    """Which of the rules that hold for every picture this one breaks: its size, blue only for "here", no red, a status word only in its
    own colour, and whatever the keyboard is on in view. grid: the picture as cells. Nothing found is an empty list."""
    out = []
    if len(grid) != rows or any(sum(v.wide(sign) for sign in "".join(cell[0] for cell in row)) != cols for row in grid):
        out.append("size")
    colour = lambda role: v.LOOKS[theme][role] if theme in ("dark", "light") else {"dim": "white", "text": "", "ground": ""}.get(v.PLAIN[role], v.PLAIN[role])
    if theme != "none":
        for row in grid:
            text, run = "".join(cell[0][:1] or " " for cell in row), ""
            for sign, fg, bg, on in row + [(" ", "", "", "")]:
                if fg == colour("HERE") and (sign.strip() or run):
                    run += sign
                elif run:
                    out += ["blue"] * (run.strip() != "here")
                    run = ""
            out += ["red"] * any(cell[1] in REDS and cell[0].strip() or cell[2] in REDS for cell in row)
            for state, word in v.WORDS.items():
                at = text.find(word)
                if at >= 0 and row[at][1] not in (colour("w_" + state), colour("QUIET_TEXT"), colour("INK")):
                    out.append("word")
    if cursor is not None:
        span = next(((y0, y1) for y0, y1, what in spans if what == cursor), None)
        if not span or not 1 <= span[0] < rows - 3 or grid[span[0]][1][0] in ("↑", "↓"):
            out.append("selected")
    return sorted(set(out))


WORDS_PLAIN = {"needs": "Needs you", "done": "Finished", "paused": "Paused", "work": "Working", "turn": "Your turn", "idle": "Idle"}
HEADER = re.compile(r" ?(Overview +List +For you( \d+)?|Over List For( \d+)?|O L F|[OLF])? *((\d+ needs? you|Nothing needs you|\d+ with status not known)( {3}\d+ working)?( {3}\d+ paused)?( {3}\d+ to check)?)? *"
                    r"((Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d+ [A-Z][a-z][a-z])? *(\d\d:\d\d)?")
FOOT = re.compile(r"[ndxvft] (next who needs you|needs you|changes|done with it|done|checked|bring it back|back|next view|view|whole window|window|note|back to the sidebar)"
                  r"|\d+ put away|\S+ (a|Space)|keys to this list|menu|.*…")


def lost(v, data, view, text, spans, spots, cols, rows):
    """Which of the rules about words this picture breaks. Nothing found is an empty list.
      header    every part of the first row is whole or not there: nothing is written over something else, nothing is cut; the three
                views are all named, in full, by four letters or by one, and below 7 columns only the open one
      foot      the same for the rows of keys, where a cut ends in "…"
      status    every Claude that is in view whole has its whole status word
      question  one that needs you and is in view shows the start of its question; on a desk all of it, or a sign that it goes on
      unsaid    one that needs you and is not in view is told of by a row that says what is out of sight
      spill     nothing of a desk stands in its margin or beside it
      empty     with a Claude to show and 11 rows or more, the rows between the first row and the foot are not all blank
      clock     the row that says when a usage limit starts again has the whole time
      dot       no row ends in a middle dot: a dot joins two facts, and stands only where the second one is
    (and one more that sweep() looks at itself, since it needs what was written and not what is on the screen:
      past      no text with a letter or a digit is written past the edge of the pane, where it would be cut without a sign)
    text: the rows as words. spans, spots: what the picture says about its rows and its places to click. data: the moment; one from a
    file names its Claudes under their sessions."""
    out, desks = [], cols >= v.WIDE and rows >= v.LOW
    everyone = (data.get("agents") or [a for x in data.get("sessions", []) for tab in x["windows"].values() for a in tab["agents"]]) if data else []
    if everyone and rows >= 11 and (desks or view != "foryou") and not any(line.strip() and not re.match(r" *[↑↓]", line) for line in text[1:rows - 3]):
        out.append("empty")
    out += ["clock"] * any(re.match(r" *(starts|again)\b", line) and not re.search(r"\b\d\d:\d\d\b", line) for line in text[1:])
    out += ["dot"] * any(line.rstrip().endswith(" ·") for line in text[1:])
    bare = [re.sub("[\ue0b6\ue0b4▌▎]", " ", line) for line in text]
    if not HEADER.fullmatch(bare[0].rstrip()):
        out.append("header")
    for line in bare[-1:] if desks else bare[-3:]:
        out += ["foot"] * any(part and not FOOT.fullmatch(part) for part in re.split(r" {2,}", line.strip()))
    said = any(re.match(r" *[↑↓]", line) for line in text)
    high = next((y1 - y0 for y0, y1, what in spans if any(spot[3] == "desk-" + what for spot in spots)), 0)
    for a in everyone if not (view == "foryou" and not desks) else ():
        if a["away"] and (desks or view == "overview"):
            continue
        span, state = next(((y0, y1) for y0, y1, what in spans if what == a["target"]), None), a["status"]
        if not span:
            out += ["unsaid"] * (state == "needs" and rows >= 8 and not said)
            continue
        across = next(((x0, x1) for _, x0, x1, what in spots if what == "desk-" + a["target"]), (0, cols))
        lines = [line[across[0]:across[1]].rstrip() for line in text[max(span[0], 0):span[1]]]
        words, whole = " ".join(" ".join(lines).split()), desks or (span[0] >= 1 and span[1] <= rows - 3 and not any(re.match(r" *[↑↓]", line) for line in lines))
        if whole and not (v.WORDS[state] in words if state in v.WORDS else "not known" in words):
            out.append("status")
        if state == "needs" and a["why"] and (whole or (rows >= 8 and not said)):
            asked = (a["why"] + " " + a["command"]).split()
            if asked[0] not in words or (desks and not all(word in words for word in asked) and not any(line.endswith("…") for line in lines)):
                out.append("question")
    for y, x0, x1, what in spots if desks and high else ():
        if what.startswith("desk-") or what == "put-away":
            for line in (line.ljust(cols + 2) for line in text[y + 1:y + high - 1]):
                out += ["spill"] * bool(line[x1 - 2:x1 + 2].strip() or line[x0 + 1].strip() or line[x0] not in " ▎")
    return sorted(set(out))


def past_the_edge(v):
    """Watch what the file that draws writes: (a list that gets every text with a letter or a digit that is written past the edge of
    its screen, a call that ends the watching). What is written there is dropped, so the picture itself does not show the loss."""
    found, put = [], v.Screen.put

    def watched(self, x, y, text, *style, **more):
        if (x < 0 or x + v.width(text) > self.cols) and re.search(r"[^\W_]", text):
            found.append(text)
        return put(self, x, y, text, *style, **more)
    v.Screen.put = watched
    return found, lambda: setattr(v.Screen, "put", put)


def sweep(v, part):
    """Draw very many pictures and say which break a rule: [(what was drawn, the rules)] and how many were drawn. part: "columns" for the
    three views in a column of 20 to 89 cells, "wide" for the whole window of 90 to 240."""
    found, drawn = [], 0
    cut_, done = past_the_edge(v) if hasattr(v, "Screen") else ([], lambda: None)
    for n in (0, 1, 5, 12, 20):
        data = crowd(n)
        things, shown = [a["target"] for a in data["agents"]], [a["target"] for a in data["agents"] if not a["away"]]       # one that is put away has a row only in the List
        mine = [one["id"] for kind in ("work", "left", "notes") for one in data["store"][kind]]
        if part == "wide":
            cases = [("overview", cols, 6 + (cols * 7 + n) % 55, None, ("dark", "light", "plain", "none")[cols % 4]) for cols in range(90, 241)]
        else:
            cases = [(view, cols, rows, ids[(cols + k) % len(ids)] if ids and k else None, ("dark", "dark", "light", "plain", "none")[(cols + k) % 5])
                     for view, ids in (("overview", shown), ("list", things), ("foryou", mine))
                     for cols in range(20, 90) for k in range(3) for rows in [6 + (cols * 5 + k * 19 + n) % 55]]
            cases += [(view, 34, rows, ids[rows % len(ids)] if ids else None, "dark") for view, ids in (("overview", shown), ("list", things), ("foryou", mine)) for rows in range(6, 61)]
        for view, cols, rows, cursor, theme in cases:
            drawn += 1
            del cut_[:]
            try:
                c = v.picture(data, cols, rows, view, theme, "lively", cols % 8, cursor)
                broken = faults(v, theme, [cells(line) for line in c.lines()], cols, rows, c.spans, cursor) + lost(v, data, view, c.text(), c.spans, c.spots, cols, rows) + ["past: " + text for text in cut_[:1]]
            except Exception as error:
                broken = ["error: %s: %s" % (type(error).__name__, error)]
            if broken:
                found.append(("%d Claudes, %s, %dx%d, %s, on %s" % (n, view, cols, rows, theme, cursor), broken))
    done()
    return found, drawn


def more_pictures(w, v, m, draw, kept, claude, with_, grid_of):
    """What the pictures say in moments that the stored ones do not cover: every check here draws without starting the program."""
    here = lambda data, *options: draw_here(v, data, *options)
    words = lambda data, *options: " ".join(" ".join(here(data, *options, "--text")).split())
    lines_with = lambda text, word: [i for i, line in enumerate(text) if word in line]

    # nobody, and nobody that needs you
    nobody = {"now": 1800000000, "zone": 0, "sessions": [], "store": {}, "usage": {}}
    w.same("without a Claude, the Overview, the List and the whole window say that none is running",
           ["No Claude is running." in words(nobody, "--size", size, "--view", view) for view, size in (("overview", "34x20"), ("list", "34x20"), ("wide", "120x20"), ("wide", "95x14"))], [True] * 4)
    two = moment(["work", "work"])
    w.record("Nothing needs you." in words(two, "--size", "34x30") and "Nothing needs you" in here(two, "--size", "60x30", "--text")[0], "with two at work it says that nothing needs you, in the block and on the first row", words(two, "--size", "60x30")[:300])
    text = here(with_("ordinary", "%2", status="work", state="work", stored="work", why="", kind=""), "--size", "34x60", "--text")
    w.same("and with things to check and notes it says so on the row under the heading of For you", text[lines_with(text, " For you ─")[0] + 1].strip(), "Nothing needs you.")
    strangers = moment(["idle"] * 5)
    for a in strangers["agents"]:
        a.update(told=False, since=0, status="unknown")
    text = here(strangers, "--size", "34x47", "--text")
    w.record("5 with status not known." in " ".join(text) and "Nothing needs you." not in " ".join(text) and not ("▀" * 34 in text and "z" in text[2] + text[3]) and sum("not known" in line for line in text) >= 5,
             "Claudes whose status is not known are not drawn as everyone asleep, and nothing says that nothing needs you", "\n".join(text[:24]))
    dozing = kept("ordinary")
    for a in (a for x in dozing["sessions"] for tab in x["windows"].values() for a in tab["agents"]):
        a.update(status="idle", state="idle", stored="idle", why="", kind="")
    claude(dozing, "%2").update(status="unknown", away=True, told=False, since=0)
    text = here(dozing, "--size", "34x35", "--text")
    w.same("nor with one put away whose status is not known while the others sleep: no scene of sleep, and no row says that nothing needs you while another says that one is not known",
           ("Nothing needs you." in " ".join(text), "▀" * 34 in text, [line.strip() for line in text if "not known" in line]), (False, False, ["1 with status not known."]))
    one = moment(["idle"])
    one["agents"][0].update(told=False, since=0, status="unknown")
    text = words(one, "--size", "34x30")
    w.record("status not known" in text and "Idle" not in text and "Working" not in text, "one alone whose status is not known says so beside its figure", text[:300])
    cut_ = []
    for status, word, fact, more in (("work", "Working", "1 of 4 done", {}), ("done", "Finished", "not checked", {}), ("paused", "Paused", "usage limit", {"until": kept("one")["now"] + 3600}), ("turn", "Your turn", "", {}),
                                     ("unknown", "status", "not known", {"told": False, "since": 0})):
        for cols in range(20, 41):
            text = here(with_("one", "%1", status=status, **more), "--size", f"{cols}x60", "--text")
            found = [line.strip() for line in text[1:lines_with(text, " For you ─")[0]] for part in (word, fact) if part and re.search(r"(^| )%s($| )" % part, line)]
            cut_ += [(status, cols, found)] * (len(found) != (2 if fact else 1) or any(len(line) > cols for line in text))
    w.same("one Claude alone has its whole status word and the short fact with it in a pane of 20 to 40 columns: beside its figure, or under it where that is too narrow", cut_[:4], [])
    grey = v.DARK["FIGURE_GREY"]
    for label, data, cols, rows in (("in the sidebar", with_("ordinary", "%6", status="unknown", told=False, since=0), 34, 60), ("alone", with_("one", "%1", status="unknown", state="idle", stored="idle", told=False, since=0), 34, 47),
                                    ("on a desk", with_("ordinary", "%6", status="unknown", told=False, since=0), 163, 47), ("on a small desk", with_("ordinary", "%6", status="unknown", told=False, since=0), 100, 40)):
        c = v.picture(data, cols, rows, "overview", "dark", "lively", 4)
        grid, drawn = grid_of(c.lines()), {}
        for pane in ("%6", "%5") if label != "alone" else ("%1",):
            y0, y1 = next((y0, y1) for y0, y1, what in c.spans if what == pane)
            x0, x1 = next(((x0, x1) for _, x0, x1, what in c.spots if what == "desk-" + pane), (0, cols))
            mine = [row[x0:x1] for row in grid[y0:y1]]
            drawn[pane] = (sum(fg == grey or bg == grey for row in mine for _, fg, bg, _ in row) > 8, sum(sign == "z" and not row[x - 1][0].strip() and not row[x + 1][0].strip() for row in mine for x, (sign, _, _, _) in enumerate(row[:-1]) if x))
        w.same(f"one whose status is not known is the grey figure without the z's of sleep, and an Idle one beside it keeps them: {label}", drawn, {"%1": (True, 0)} if label == "alone" else {"%6": (True, 0), "%5": (True, 2)})
    hidden = with_("one", "%1", away=True)
    text = words(hidden, "--size", "34x30")
    w.record("1 put away, still working." in text and "No Claude is running." not in text, "when the only Claude is put away, the Overview says that, and not that none is running", text[:300])
    alone = {state: words(with_("one", "%1", away=True, status=state, state=state, stored=state, paused=state == "paused"), "--size", "34x30") for state in ("done", "paused", "idle")}
    w.same("and what it says of that one fits its status: finished, paused, and of an Idle one only that it is put away",
           {state: [part for part in ("1 put away, finished.", "1 put away, paused.", "1 put away.", "still working") if part in text] for state, text in alone.items()},
           {"done": ["1 put away, finished."], "paused": ["1 put away, paused."], "idle": ["1 put away."]})
    endless = {view: words(with_("ordinary", "%1", status="paused", state="paused", stored="work", paused=True, waits=True, until=0, why="usage limit"), "--view", view, "--size", size)
               for view, size in (("overview", "34x60"), ("list", "34x60"), ("wide", "163x47"))}
    w.same("a pause whose end nobody knows says so, in the Overview, in the List and on its desk", {view: ("end not known" in text, "goes on at" in text) for view, text in endless.items()}, {view: (True, False) for view in endless})
    for name, facts, said in (("three put away", {"%2": "needs", "%4": "done", "%1": "work"}, "3 put away: 1 needs you, 1 working, 1 finished."),):
        data = kept("ordinary")
        for x in data["sessions"]:
            for tab in x["windows"].values():
                for a in tab["agents"]:
                    a["away"] = True
        text = words(data, "--size", "34x47")
        w.record("Needs you" in text and "4 put away" in text, "one that needs you is never out of sight, whatever the moment says about it", text[:400])
        claude(data, "%2").update(status="work", state="work", stored="work")
        text = words(data, "--size", "34x47")
        w.record("5 put away: 3 working, 1 finished." in text and "No Claude is running." not in text, "with all of them put away it says how many, and what they are doing", text[:400])

    # the facts under a row
    data = with_("ordinary", "%1", did=[], touched=[3, 2], step="")
    w.record("edited 3 files, ran 2 commands" in words(data, "--size", "34x47", "--cursor", "%1"), "without steps, an opened row says how many files it edited and how many commands it ran", words(data, "--size", "34x47", "--cursor", "%1")[:900])
    data = with_("ordinary", "%1", did=["Read the test files", "Wrote the refund test", "Ran all of them"], step="Fix the two that fail")
    text = here(data, "--size", "34x47", "--cursor", "%1", "--text")
    did = [line + " / " + text[i + 1] for i, line in enumerate(text) if "It did" in line] + [""]
    w.record(re.search(r"It did +Wrote the refund test / +Ran all of them", did[0]) and "Read the test files" not in " ".join(text), "of the steps it did, an opened row shows the newest two, the newest last", "\n".join(text[20:40]))
    text = here(with_("ordinary", "%4", asks=["Say when it may go live"], step="Deploy to staging"), "--size", "34x47", "--cursor", "%4", "--text")
    w.record(any(re.search(r"Open +Say when it may go", line) for line in text), "what a Claude asks of you stands under Open before the step it is at", "\n".join(text[14:30]))
    data = kept("busy")
    for a in (a for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"]):
        a["doing"] = ""
    w.same("in a List of many, a Working row has a dot only with a fact after it: its steps where nothing is known of what it does, and nothing where it has neither",
           [line.strip() for line in here(data, "--view", "list", "--size", "34x47", "--text") if "Working" in line], ["Working · 3 of 8", "Working · 1 of 4", "Working", "Working · quiet for 12m", "Working · 1 of 3"])
    long_doing = with_("busy", "%1", doing="reading the test files")
    claude(long_doing, "%4")["doing"] = "reading the test files"
    text = here(long_doing, "--view", "list", "--size", "34x47", "--text")
    w.same("the steps stand there too where what it does is too long for that row, and without steps that goes to the next row, whole",
           [[line.strip() for line in text[at + 1:at + 3]] for at in (lines_with(text, "checkout-tests")[0], lines_with(text, "4 price-rounding")[0])], [["Working · 3 of 8", "2 retry-webhooks              1h"], ["Working", "reading the test files"]])
    loose = []
    for doing in (None, "", "reading the test files"):
        data = kept("busy")
        for a in (a for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"]):
            a["doing"] = a["doing"] if doing is None else doing
        loose += [(cols, doing, line) for cols in range(20, 90) for line in here(data, "--view", "list", "--size", f"{cols}x80", "--text") if line.rstrip().endswith("·")]
    w.same("and at 20 to 89 columns no row of the List ends in a dot with nothing after it, whatever is known of what they do", loose[:4], [])
    moved = v.picture(kept("busy"), 34, 30, "list", "dark", "still", 0, None, True, True, 9)
    w.record(moved.top == 9 and re.search(r"↑ \d+ Claudes? above", moved.text()[2]) and "checkout-tests" not in " ".join(moved.text()), "a List that you scrolled starts where you left it, and says what is above", "\n".join(moved.text()))
    scrolled_ = {}
    for label, cols, rows, view, top in (("the Overview", 34, 40, "overview", 5), ("the whole window", 163, 30, "overview", 1), ("For you", 34, 30, "foryou", 5)):
        moved, still = (v.picture(kept("busy"), cols, rows, view, "dark", "still", 0, None, True, True, n) for n in (top, 0))
        said = [re.sub(r"\d+", "N", line.strip()[:24]).strip() for line in moved.text() if "↑" in line[:4]]
        scrolled_[label] = (moved.top, still.top, said, ["%6" in [what for _, _, what in c.spans] for c in (still, moved)])        # the one that waits longest is the first thing of each
    w.same("and so do the Overview, the whole window and For you: each starts where you left it and says what is above, and the first Claude is out of view", scrolled_,
           {"the Overview": (5, 0, ["↑ N needs you, above"], [True, False]), "the whole window": (1, 0, ["↑↓ N desks out of sight"], [True, False]), "For you": (5, 0, ["↑ N need you, above"], [True, False])})
    data = kept("ordinary")
    data["store"]["work"][-1]["shares"] = ["search-speed"]
    w.record("same folder as search-speed" in words(data, "--view", "foryou", "--size", "34x47"), "work to check that shared its folder with another Claude says so", words(data, "--view", "foryou", "--size", "34x47")[:500])
    data = kept("ordinary")
    data["store"]["notes"][0]["due"] = time.strftime("%Y-%m-%d", time.gmtime(data["now"] + data["zone"] + 86400))
    w.record(re.search(r"Ask Sam about the staging\s+database\s+tomorrow|tomorrow", words(data, "--view", "foryou")) and "tomorrow" in words(data, "--view", "foryou"), "a note that is due tomorrow says tomorrow", words(data, "--view", "foryou")[-400:])
    data = kept("ordinary")
    data["store"]["notes"][1]["text"] = "https://example.com/" + "a-very-long-address/" * 6 + "end"
    text = here(data, "--view", "foryou", "--text")
    w.record("".join(line.strip() for line in text).count("a-very-long-address/") == 6 and "end" in "".join(line.strip() for line in text) and all(len(line) <= 34 for line in text),
             "a note that is one long address without a space is broken over lines and is all there", "\n".join(text))
    address, data = "https://example.org/docs/a/page-with-a-long-name-v12", kept("ordinary")
    data["store"]["notes"][1].update(text=address + " and more", due=time.strftime("%Y-%m-%d", time.gmtime(data["now"] + data["zone"])))
    data["store"]["left"][0].update(kind="ask", text=address + " and more")

    def thing(cols, id, x, beside, after=0):
        """The rows of one thing in For you, from column x, without what stands at the right end of its first row."""
        c = v.picture(data, cols, 300, "foryou", "dark", "still", 0)
        y0, y1 = next((y0, y1) for y0, y1, what in c.spans if what == id)
        text = [line[x:] for line in c.text()[y0:y1 - after]]
        return [re.sub(" +%s$" % beside, "", text[0])] + text[1:]
    w.same("an address in a note with its day beside it, and in something a Claude left with its time beside it, fills every line to the edge: the first line has less room, the others all of it",
           (thing(30, "note-2", 1, "today"), thing(34, "left-1", 7, "4m", 1)),
           (["https://example.org/do", "cs/a/page-with-a-long-name-v", "12 and more"], ["https://example.org/doc", "s/a/page-with-a-long-name-", "v12 and more"]))
    broken = [(cols, id, rows) for cols in range(20, 90) for id, x, beside, after in (("note-2", 1, "today", 0), ("left-1", 7, "4m", 1)) for rows in [thing(cols, id, x, beside, after)]
              if address not in "".join(rows) or any(len(line) > cols - x - 1 for line in rows)]
    w.same("and at 20 to 89 columns the address is all there, its parts in rows that follow each other with nothing put between them", broken[:3], [])
    for label, yesterday, there in (("nothing happened", {"finished": 0, "checked": 0, "waited": 0, "closed": 0}, False), ("something happened", {"finished": 3, "checked": 2, "waited": 1500, "closed": 1}, True)):
        data = kept("quiet")
        data["store"]["yesterday"] = yesterday
        text = words(data, "--size", "34x47")
        w.same(f"yesterday is told when {label} then, and only then", ("Yesterday" in text, "3 finished, 2 checked" in text), (there, there))
    back = kept("back")
    for label, since, above in (("became yours while you were away stands above", back["away"][0] + 60, True), ("was yours before you left stands under", back["away"][0] - 60, False)):
        claude(back, "%5").update(status="turn", state="done", stored="done", seen=True, since=since)
        claude(back, "%1").update(since=back["away"][0] - 600)
        text = here(back, "--size", "34x60", "--text")
        line, same = lines_with(text, "architecture-"), lines_with(text, "No change")
        w.record(line and "Your turn" in " ".join(text) and ((not same or line[0] < same[0]) if above else (same and line[0] > same[0])), f"a Claude whose turn {label} the line that says no change", "\n".join(text))

    # what is typed or asked, in every view and width
    for view, size in (("overview", "34x47"), ("list", "34x47"), ("foryou", "34x47"), ("wide", "163x47"), ("wide", "100x30")):
        said = [words(with_("ordinary", **more), "--view", view, "--size", size) for more in ({"note": "Saved your note."}, {"asking": {"name": "signup-form", "detail": "Its work is not checked yet."}}, {"typing": "Call Kim"})]
        w.same(f"a short message, a question and what you type are shown in every view: {view} {size}", ["Saved your note." in said[0], "Close signup-form?" in said[1] and "y" in said[1].split("checked yet.")[-1], "Call Kim▏" in said[2]], [True] * 3)
    long_name = "a-name-that-is-much-longer-than-the-sidebar-is-wide-today"
    text = here(with_("ordinary", asking={"name": long_name, "detail": "Its work is not checked yet."}), "--size", "34x47", "--cursor", "%4", "--text")
    asked = "".join(line.strip() for line in text[lines_with(text, "Close")[0]:])
    w.record(long_name + "?" in asked.replace("Close", "", 1) and "…" not in asked.split("Its work")[0], "the name in the question whether to close it is written whole, over lines", "\n".join(text[-9:]))
    for view, ids in (("overview", ["%8", "%11"]), ("list", ["%8", "%11"]), ("foryou", ["note-2"])):
        for more in ({"asking": {"name": "x", "detail": "Its work is not checked yet."}}, {"typing": "one two three four five six seven eight nine ten eleven twelve"}):
            for cursor in ids:
                c = v.picture(with_("busy", **more), 34, 30, view, "dark", "lively", 0, cursor)
                span = next(((y0, y1) for y0, y1, what in c.spans if what == cursor), None)
                low = min(lines_with(c.text(), "Close x?") + lines_with(c.text(), "one two"))
                w.record(span and span[0] >= 1 and span[1] <= low, f"what the keyboard is on stays in view above a question or what you type: {view}, {cursor}, {list(more)[0]}", f"{span}, {low}\n" + "\n".join(c.text()))

    # the row the keyboard is on
    for theme in ("dark", "light", "plain", "none"):
        for view, size, cursor, data in (("overview", "34x47", "%2", kept("ordinary")), ("overview", "34x47", "%6", kept("ordinary")), ("list", "34x47", "%2", kept("ordinary")), ("list", "34x47", "%1", kept("busy")),
                                         ("foryou", "34x47", "sid-4", kept("ordinary")), ("foryou", "34x47", "note-1", kept("ordinary")), ("foryou", "34x47", "left-1", kept("ordinary"))):
            cols, rows = map(int, size.split("x"))
            on, off = (v.picture(data, cols, rows, view, theme, "still", 0, one) for one in (cursor, None))
            span = next(((y0, y1) for y0, y1, what in on.spans if what == cursor), None)
            marked = span and any(a != b for a, b in zip((on.text() if theme == "none" else on.lines())[span[0]:span[1]], ((off.text() if theme == "none" else off.lines()) + [""] * 9)[span[0]:span[1]]))
            w.record(bool(marked), f"the row the keyboard is on looks different from the same row without it: {view}, {cursor}, {theme}", f"{span}\n" + "\n".join(on.text()[span[0]:span[1]] if span else on.text()))
    for cursor, data in (("%2", kept("ordinary")), ("%6", kept("busy"))):
        c = v.picture(data, 34, 47, "list", "dark", "still", 0, cursor)
        y0, y1 = next((y0, y1) for y0, y1, what in c.spans if what == cursor)
        warm = "Needs you" in " ".join(c.text()[y0:y1])
        w.same(f"in the List, a card of one that needs you keeps its tint and gets the bar of the keyboard: {cursor}", (warm, {cells(line)[0][0] for line in c.lines()[y0 + 1:y1 - 1]}), (True, {"▌"}))

    # scrolling
    for view, cursor in (("overview", None), ("overview", "%11"), ("list", None), ("list", "%11")):
        for rows in (20, 26, 33, 40):
            data = kept("busy")
            c = v.picture(data, 34, rows, view, "dark", "lively", 0, cursor)
            text, everyone = c.text(), [a for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"] if view == "list" or not a["away"]]
            seen = [what for y0, y1, what in c.spans if what.startswith("%") and y0 >= 1 and y1 <= rows - 2]
            out, edges = [a for a in everyone if a["target"] not in seen], [line for line in text if re.match(" [↑↓]", line)]
            counted, needing = [sum(map(int, re.findall(r"\d+", line))) for line in edges if re.search(r"\d+ (Claudes?|needs? you|finished)", line)], sum(int(n) for line in edges for n in re.findall(r"(\d+) needs? you", line))
            w.record(bool(edges) == bool(out) and needing == sum(a["status"] == "needs" for a in out) and len(counted) == len(edges) and sum(counted) == len(out),
                     f"a scrolled picture says how many need you out of sight, and the numbers in its edge rows are together all Claudes that are not in view: {view}, {rows} rows, on {cursor}", f"{len(seen)} of {len(everyone)}\n" + "\n".join(text))
            cut_ = [text[y] for y0, y1, what in c.spans if what.startswith("%") and what not in seen for y in range(max(y0, 1), min(y1, rows - 2)) if text[y].strip() and not re.match(" [↑↓]", text[y])]
            w.same(f"and nothing of a Claude that is not in view whole is drawn: {view}, {rows} rows, on {cursor}", cut_, [])
    w.same("an edge row that names a status says how many more Claudes are on its side, without the last word where the pane is too narrow for it, and only the first number in a narrower one still",
           {cols: [line.strip() for line in here(kept("busy"), "--size", f"{cols}x20", "--text") if re.match(" [↑↓]", line)] for cols in (34, 28, 20)},
           {34: ["↓ 3 finished, 5 more below"], 28: ["↓ 1 needs you, 8 more"], 20: ["↓ 1 needs you"]})
    empty, drawn = [], 0
    for which, widths, facts in (("one", range(20, 61), {}), ("quiet", range(20, 61), {}), ("ordinary", range(20, 61), {}), ("ordinary", (24, 34, 45), {"command": ". /srv/shop/env-setup.sh -f"})):
        data = with_(which, "%2" if facts else None, **facts)
        for cols in widths:
            for rows in range(8, 61):
                c = v.picture(data, cols, rows, "overview", "dark", "still", 0)
                broken, drawn = lost(v, data, "overview", c.text(), c.spans, c.spots, cols, rows), drawn + 1
                empty += [(which, cols, rows, broken)] * bool(broken)
    w.record(not empty and drawn > 6000, f"{drawn} pictures of one Claude alone, of a quiet moment and of the ordinary one, at 20 to 60 columns and 8 to 60 rows, break no rule about their words: "
             "no pane is empty because its only Claude, or the first, is one row too tall", "\n      ".join(map(str, empty[:8])))
    edge = {}
    for label, data, view, rows, cursor, top in (("two that need you", kept("busy"), "overview", 40, "%11", 0), ("one that needs you", kept("ordinary"), "overview", 20, "%5", 0),
                                                 ("one that finished", kept("busy"), "list", 30, None, 9), ("others", kept("busy"), "overview", 40, None, 0)):
        c = v.picture(data, 34, rows, view, "dark", "lively", 0, cursor, True, True, top)
        edge[label] = [("".join(cell[0] for cell in row).strip(), {(fg, on) for sign, fg, _, on in row if sign.strip()}) for row in grid_of(c.lines()) if re.match(" [↑↓]", "".join(cell[0] for cell in row))
                       and not re.search(r"\d Claudes? above", "".join(cell[0] for cell in row))]
    w.same("the row that says who is out of sight uses the words of the first row and of For you, in the colour of that status, and counts the others as Claudes", edge,
           {"two that need you": [("↑ 2 need you, above", {(v.DARK["w_needs"], "b")})], "one that needs you": [("↑ 1 needs you, 2 more above", {(v.DARK["w_needs"], "b")})],
            "one that finished": [("↓ 1 finished, 1 more below", {(v.DARK["w_done"], "b")})], "others": [("↓ 3 Claudes below", {(v.DARK["BODY"], "b")})]})

    # the whole window
    c = v.picture(kept("busy"), 163, 30, "overview", "dark", "lively", 4)
    text = c.text()
    w.record(re.search(r"↓ \d+ desks? out of sight", " ".join(text)) and re.search(r"↓ \d+ more, in For you", " ".join(text)) and any(what == "view-foryou" and y > 1 for y, _, _, what in c.spots),
             "a low whole window says how many desks are out of sight, and its list ends with how much more is in For you, which a click opens", "\n".join(text))
    lone, headings = [], 0
    for which in ("ordinary", "busy", "back", "limit"):
        for rows in range(11, 60):
            right = [line[120:] for line in here(kept(which), "--view", "wide", "--size", f"163x{rows}", "--text")]
            heads = [i for i, line in enumerate(right[:-1]) if re.search(r"(To check|Left for you|Your notes) ─", line)]
            lone, headings = lone + [(which, rows, right[i].strip("│ ")) for i in heads if not right[i + 1].strip("│ ") or "↓" in right[i + 1]], headings + len(heads)
    w.record(not lone and headings > 300, f"and none of its {headings} headings stands there without a thing under it, in windows of 11 to 59 rows", "\n".join(map(str, lone[:8])))
    data = kept("busy")
    data["store"]["work"] += [dict(data["store"]["work"][0], id=f"sid-closed-{n}", sid=f"sid-closed-{n}", pane="", where="closed", name=f"old-tab-{n}", title=f"Old work number {n}") for n in range(12)]
    w.same("with 12 more closed tabs to check than the list has rows for, its last row counts the ones it does not show", [line[120:].strip("│ ") for line in here(data, "--view", "wide", "--size", "163x47", "--text") if "↓" in line[120:]], ["↓ 9 more, in For you"])
    for cols, rows in ((141, 47), (120, 47), (110, 40), (163, 30), (100, 40)):
        data = kept("busy")
        c = v.picture(data, cols, rows, "overview", "dark", "lively", 4)
        missing = []
        for a in (a for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"] if a["status"] == "needs" and not a["away"]):
            span = next(((y0, y1) for y0, y1, what in c.spans if what == a["target"]), None)
            x0, x1 = next(((x0, x1) for _, x0, x1, what in c.spots if what == "desk-" + a["target"]), (0, 0))
            desk = " ".join(" ".join(line[x0:x1] for line in c.text()[span[0]:span[1]]).split()) if span else ""
            missing += [a["name"]] * bool(span and a["why"].split()[0] not in desk)
        w.same(f"every desk in view of one that needs you shows its question: {cols}x{rows}", missing, [])
    data = kept("busy")
    for n, a in enumerate(a for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"]):
        a["away"] = n % 2 == 0

    def away_desk(data, rows):
        """The desk of the ones put away: its title, the names on it, and its row about the List."""
        c = v.picture(data, 163, rows, "overview", "dark", "still", 0)
        (y, x0, x1, _), high = next(spot for spot in c.spots if spot[3] == "put-away"), next(y1 - y0 for y0, y1, what in c.spans if what.startswith("%"))
        desk = [line[x0:x1].strip() for line in c.text()[y:y + high]]
        return desk[2], [line.split()[1] for line in desk if re.fullmatch(r"\d+ \S+ +(%s|not known)( \d+\w)?" % "|".join(v.WORDS.values()), line)], [line for line in desk if "List" in line]
    title, names, more = away_desk(data, 47)
    w.same("the desk of the ones that are put away names them all where it has the rows, and then says nothing about the List", (title, sorted(names), more),
           ("4 put away", sorted(a["name"] for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"] if a["away"] and a["status"] != "needs"), []))
    many = moment(["needs", "work"] + ["idle"] * 9 + ["done"] * 9)
    for a in many["agents"][2:]:
        a["away"] = True
    many.update(zone=0, keyboard=True)
    away_ = {rows: (title, len(names), more) for rows in (24, 14, 13) for title, names, more in [away_desk(many, rows)]}
    w.same("and when it is too low for all of them, it says how many more the List has: the names on it and that number are all 18, and with no row for a name it says where they are",
           away_, {24: ("18 put away", 9, ["9 more, in the List"]), 14: ("18 put away", 1, ["17 more, in the List"]), 13: ("18 put away", 0, ["They are in the List."])})
    data = kept("busy")
    for x in data["sessions"]:
        x["windows"] = {(str(int(index) + 9) if index.isdigit() else index): dict(tab, index=str(int(tab["index"]) + 9) if str(tab.get("index", "")).isdigit() else tab.get("index")) for index, tab in x["windows"].items()}
    for view, size in (("list", "34x60"), ("wide", "163x47")):
        text = here(data, "--view", view, "--size", size, "--text")
        w.record(not [line for line in text if re.search(r"1\d[a-z]{2}", line)] and any(re.search(r"(^|[ ▎▌│])1\d [a-z]", line) for line in text), f"a tab number of two digits does not touch the name after it: {view}", "\n".join(text[:30]))
    low = here(kept("ordinary"), "--view", "wide", "--size", "120x9", "--text")
    w.record(len(low) == 9 and "Needs you" in " ".join(low), "a window of 9 rows at 120 columns still names who needs you", "\n".join(low))
    lined = [sum(any(sign == "│" and fg != bg and fg != v.LOOKS["light"]["PANEL"] for sign, fg, bg, _ in row) for row in grid_of(here(kept("ordinary"), "--view", "wide", "--size", "163x47", "--theme", "light")))]
    w.record(lined[0] > 30, "in the light look the line between the desks and the list has another colour than the ground", str(lined))

    # fixed words in a narrow pane
    narrow = {cols: here(kept("limit"), "--size", f"{cols}x60", "--text") for cols in range(16, 41)}
    w.same("when a usage limit starts again is said with its whole time in a pane of any width: in fewer words where it is narrow, never cut",
           {cols: [line.strip() for line in text if "again" in line] for cols, text in narrow.items()},
           {cols: ["starts again at 17:30" if cols >= 23 else "again at 17:30"] for cols in range(16, 41)})
    w.same("and a count of For you that is wider than the pane goes on in the next row", [cols for cols, text in narrow.items() if cols >= 20 and "1 more to check below" not in " ".join(" ".join(text).split())], [])
    w.same("with nothing for you, a narrow pane says so in whole words, over two rows", [line.strip() for line in here(moment(["work", "work"]), "--size", "24x30", "--text") if "no" in line.split()[-1:] or line.strip() == "notes."], ["Nothing to check, no", "notes."])

    # no colour
    none = grid_of(here(kept("limit"), "--size", "34x47", "--theme", "none"))
    usage = [row for row in none if re.search(r"(5 hours|week)\s+[━─]", "".join(c[0] for c in row))]
    w.record(usage and all({"━", "─"} <= {c[0] for c in row} for row in usage if "100%" not in "".join(c[0] for c in row)), "without colour, the used part of a limit and the rest are two different signs", "\n".join("".join(c[0] for c in row) for row in usage))
    asleep = here(kept("quiet"), "--size", "34x47", "--theme", "none")
    w.record(any("\x1b[7m" in line or ";7m" in line for line in asleep[1:9]), "and the window of the sleeping scene is drawn in reverse, since it has no colour of its own", repr(asleep[1:9]))

    # places to click
    at_spots = lambda c: {what: (c.text() + [""])[min(y, c.rows)][x0:x1].strip("\ue0b6\ue0b4▌▎ ") for y, x0, x1, what in c.spots}          # a place under the last row holds nothing
    for label, header in (("with the first row", True), ("without it, where every row stands one higher", False)):
        rows, bar_ = 47 if header else 46, {"view-overview": "Overview", "view-list": "List", "view-foryou": "For you 8"} if header else {}
        c = v.picture(kept("ordinary"), 34, rows, "overview", "dark", "lively", 0, "%4", header)
        w.same(f"every place to click holds the words that it stands for: the keys in the foot and the view names, {label}", at_spots(c),
               dict(bar_, **{"key-n": "n next who needs you", "key-d": "d changes", "key-x": "x checked", "key-f": "f whole window"}))
        c = v.picture(with_("ordinary", asking={"name": "signup-form", "detail": "Its work is not checked yet."}), 34, rows, "overview", "dark", "lively", 0, "%4", header)
        w.same(f"yes and no under a question, each on its own row: {label}", at_spots(c), dict(bar_, yes="y close it", no="n keep it"))
        c = v.picture(with_("ordinary", keyboard=False), 34, rows, "overview", "dark", "lively", 0, None, header)
        w.same(f"the row that names the key to the list, while the keyboard is somewhere else: {label}", at_spots(c),
               dict(bar_, **{"keyboard": "Ctrl-b a  keys to this list", "key-n": "n next who needs you", "key-v": "v next view", "key-f": "f whole window"}))
        c = v.picture(kept("busy"), 34, rows, "overview", "dark", "lively", 0, None, header)
        w.same(f"and the count of the ones that are put away: {label}", at_spots(c), dict({key: word.replace("For you 8", "For you 11") for key, word in bar_.items()}, **{"key-n": "n next who needs you", "key-f": "f whole window", "put-away": "2 put away"}))
    c = v.picture(kept("busy"), 163, 47, "overview", "dark", "lively", 0)
    desks_, text = {}, c.text()
    for y, x0, x1, what in c.spots:
        if what.startswith("desk-"):
            y0, y1 = next((y0, y1) for y0, y1, pane in c.spans if pane == what[5:])
            bold = "".join(sign for row in c.cells[y0:y1] for sign, _, _, on in row[x0:x1] if "b" in on and sign.strip())           # a name is bold, and a long one stands on two rows
            desks_[what] = (y == y0, bold == claude(kept("busy"), what[5:])["name"])
        elif what == "put-away":
            desks_[what] = text[y + 2][x0:x1].strip()
    w.same("on the whole window every desk is a place to click that starts on its first row and holds its Claude's name, and the desk of the ones put away holds their count",
           desks_, dict({"desk-" + a["target"]: (True, True) for x in kept("busy")["sessions"] for tab in x["windows"].values() for a in tab["agents"] if not a["away"]}, **{"put-away": "2 put away"}))
    w.same("and its keys are on its last row", {what: word for what, word in at_spots(c).items() if what.startswith(("key-", "view-"))},
           {"view-overview": "Overview", "view-list": "List", "view-foryou": "For you 11", "key-f": "f back to the sidebar", "key-n": "n next who needs you", "key-t": "t note", "key-v": "v next view"})
    c = v.picture(kept("busy"), 163, 30, "overview", "dark", "lively", 0)
    w.same("the row that says how much more For you has is a place to click that opens it", [c.text()[y][x0:x1].strip() for y, x0, x1, what in c.spots if what == "view-foryou" and y > 0], ["↓ 2 more, in For you"])
    c = v.picture(kept("ordinary"), 34, 47, "overview", "dark", "lively", 0, "%4")
    foot = {what for y, _, _, what in c.spots if y >= 44}
    w.record({"key-n", "key-d", "key-x", "key-f"} <= foot and {"view-overview", "view-list", "view-foryou"} <= {what for y, _, _, what in c.spots if y == 0}, "the keys in the foot and the three view names are places to click", str(sorted(c.spots)))
    c = v.picture(kept("ordinary"), 34, 46, "overview", "dark", "lively", 0, "%4", False)
    w.record(not any(what.startswith("view-") for _, _, _, what in c.spots) and {"key-n", "key-x"} <= {what for _, _, _, what in c.spots}, "without the first row there are no view names to click, and the keys stay", str(sorted(c.spots)))
    c = v.picture(with_("ordinary", asking={"name": "signup-form", "detail": "Its work is not checked yet."}), 34, 47, "overview", "dark", "lively", 0, "%4")
    w.record({"yes", "no"} <= {what for _, _, _, what in c.spots}, "yes and no under a question are places to click", str(sorted(c.spots)))
    c = v.picture(kept("busy"), 34, 47, "overview", "dark", "lively", 0)
    w.record(any(what == "put-away" and y == 46 for y, _, _, what in c.spots), "and the count of the ones that are put away", str(sorted(c.spots)))
    c = v.picture(kept("busy"), 163, 47, "overview", "dark", "lively", 0)
    w.record(any(what.startswith("desk-") for _, _, _, what in c.spots) and any(what == "put-away" for _, _, _, what in c.spots), "on the whole window every desk is one, and the desk of the ones put away", str(sorted({what for _, _, _, what in c.spots})))

    # movement switched off, order, speed
    data = kept("ordinary")
    data["flourish"] = {"%2": ["stand", 3], "%4": ["finish", 2]}
    w.same("with the movement switched off, a Claude that just changed is drawn like any other", here(data, "--motion", "still"), here(kept("ordinary"), "--motion", "still"))
    turned = kept("busy")
    turned["sessions"] = turned["sessions"][::-1]
    order = lambda data: [what for _, _, what in v.picture(data, 34, 200, "overview").spans if what.startswith("%")]
    w.same("the Overview has the same order whatever order tmux lists the sessions in", order(turned), order(kept("busy")))

    def in_turn(change):
        """The order of the Claudes in the Overview, on the desks, and on the desk of the ones put away, with the sessions as they are and reversed."""
        found = []
        for back in (False, True):
            data = kept("busy")
            for n, a in enumerate(a for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"]):
                a.update(change(n, a))
            data["sessions"] = data["sessions"][::-1] if back else data["sessions"]
            wide_ = v.picture(data, 163, 90, "overview")
            y, x0, x1 = next(((y, x0, x1) for y, x0, x1, what in wide_.spots if what == "put-away"), (0, 0, 0))
            found.append(([what for _, _, what in v.picture(data, 34, 300, "overview").spans if what.startswith("%")], [what for _, _, what in wide_.spans if what.startswith("%")],
                          [line[x0:x1].split()[1] for line in wide_.text()[y + 4:y + 20] if re.match(r" *\d+ \S+ +(%s|not known)" % "|".join(v.WORDS.values()), line[x0:x1])]))
        return found
    for label, change in (("everyone who needs you or has finished since the same second", lambda n, a: {"since": 1799765000} if a["status"] in ("needs", "done") else {}),
                          ("nobody at work, so many Idle", lambda n, a: dict(status="idle", state="idle", stored="idle") if a["status"] == "work" else {}),
                          ("all but the two that need you put away", lambda n, a: {"away": True})):
        there, back = in_turn(change)
        w.record(there == back and len(there[0]) >= 2 and len(there[1]) >= 2 and len(there[2]) >= 2, f"and so have the desks and the desk of the ones put away, in the Overview and on the whole window: {label}", f"{there}\n{back}")
    many = crowd(12)
    for a in many["agents"]:
        a.update(name="検索の速さを上げる" * 4, task="検索を速くしてください。" * 20, said="終わりました。" * 30, why="どちらにしますか？" * 12 if a["state"] == "needs" else a["why"])
    took = []
    for n in range(9):
        many["now"] += 1
        started = time.perf_counter()
        v.picture(many, 34, 47, "overview", "dark", "lively", n).lines()
        took.append(time.perf_counter() - started)
    w.record(statistics.median(took) < 0.05, f"12 Claudes with long texts in signs of two cells are drawn in {statistics.median(took) * 1000:.1f} ms", str(took))
    took = {}
    for n in (20, 80):
        data, took[n] = crowd(20), []
        data["sessions"] = [dict(x, name=x["name"] + str(k), windows={index: dict(tab, agents=[dict(a, target="%%%d%s" % (k, a["target"][1:])) for a in tab["agents"]]) for index, tab in x["windows"].items()})
                            for k in range(n // 20) for x in data["sessions"]]
        for k in range(5):
            data["now"] += 1
            started = time.perf_counter()
            v.picture(data, 34, 47, "overview", "dark", "lively", k).lines(), v.picture(data, 34, 47, "list", "dark", "lively", k).lines()
            took[n].append(time.perf_counter() - started)
    w.record(statistics.median(took[80]) < 0.25 and statistics.median(took[80]) < 8 * statistics.median(took[20]) + 0.02,
             f"80 Claudes take {statistics.median(took[80]) * 1000:.0f} ms for the Overview and the List, 20 take {statistics.median(took[20]) * 1000:.0f} ms: not more than their number", str(took))

    # text is never lost or misplaced
    lost_, rng = [], random.Random(7)
    for n in range(4000):
        text = " ".join("".join(rng.choice("abcdefghij-/検索é") for _ in range(rng.randint(1, 30))) for _ in range(rng.randint(1, 9)))
        room = rng.randint(2, 40)
        got, short = v.wrap(text, room, whole=True), v.wrap(text, room, rng.randint(1, 3))
        if "".join(got).replace(" ", "") != text.replace(" ", "") or any(v.width(line) > room for line in list(got) + list(short)):
            lost_.append((text, room, got, short))
    w.same("breaking a text over lines keeps every sign of it and no line is too wide: 4000 made-up texts", lost_[:3], [])
    lost_ = []
    for n in range(4000):                           # short words in narrow rooms: there a last line of one or two signs takes a word from the line above
        text = " ".join("".join(rng.choice("abcdefghij-/検索é") for _ in range(rng.randint(1, 6))) for _ in range(rng.randint(1, 9)))
        room = rng.randint(3, 12)
        first = rng.choice((None, rng.randint(2, room)))
        got, short = v.wrap(text, room, whole=True, first=first), v.wrap(text, room, rng.randint(1, 3), first=first)
        if "".join(got).replace(" ", "") != text.replace(" ", "") or any(v.width(line) > (room if i or first is None else first) for lines in (got, short) for i, line in enumerate(lines)):
            lost_.append((text, room, first, got, short))
    w.same("nor do short words in a narrow room, with a first line that has less room: 4000 more", lost_[:3], [])
    w.same("a last line of two signs takes a word from the line above only where the two then fit", (v.wrap("I bb ok", 4, None, whole=True), v.wrap("one two a", 7, None, whole=True)), (["I bb", "ok"], ["one", "two a"]))
    marks = {"a sign with a warning form": "wait ⚠️ here", "a number in a key": "step 1️⃣ done", "a hand with a skin tone": "fine 👍🏽 so", "a sound mark on a letter": "か\u3099き", "an accent that is its own sign": "cafe\u0301 au lait",
             "two flags that touch": "🇯🇵🇩🇪 shop", "a flag after a sign of two cells": "検🇯🇵 x"}
    for label, name in marks.items():
        for view in ("overview", "list"):
            c = v.picture(with_("ordinary", "%2", name=name, why=name + " in the question"), 34, 47, view)
            w.same(f"every row is exactly as wide as the pane with {label}: {view}", {sum(v.wide(sign) for sign in "".join(cell[0] for cell in cells(line))) for line in c.lines()}, {34})

    for view in ("overview", "list"):
        text = words(with_("ordinary", "%2", name="か\u3099き\u3099-page", why="検\u0301 in the question"), "--view", view)
        w.same(f"a letter keeps its sound mark, which makes it another letter, and a sign that has no form with its accent keeps the accent: {view}", ("がぎ-page" in text, "かき" in text, "検\u0301 in" in text), (True, False, True))
    c = v.Screen(12, 1)
    c.put(1, 0, "漢\u3099字")
    c.put(8, 0, "a\u0301\u0302")
    w.same("a mark that follows a sign of two cells is put on that sign, not on the empty cell after it, and two marks on one letter both stay", [cell[0] for cell in c.cells[0][1:5]] + [c.cells[0][8][0]], ["漢\u3099", "", "字", "", "a\u0301\u0302"])

    # facts of another shape, one at a time
    shapes = [None, 7, -3, 2.5, True, "x", "2026-²-01", [], [1, "a", None], {"a": 1}, {"due": "2026-²-01"}, [[3]], "９", 10 ** 30, float("1e308")]
    broken, drawn = [], 0
    base = kept("busy")
    places = [("moment", key) for key in base] + [("claude", key) for key in claude(base, "%2")] + [("store", key) for key in base["store"]] + [(kind, key) for kind in ("work", "left", "notes") for key in base["store"][kind][0]] + [("today", key) for key in base["store"]["today"]]
    for n, (where, key) in enumerate(places):
        for k in range(3):
            data, shape = kept("busy"), shapes[(n * 3 + k) % len(shapes)]
            target = data if where == "moment" else claude(data, "%2") if where == "claude" else data["store"] if where == "store" else data["store"]["today"] if where == "today" else data["store"][where][0]
            target[key] = shape
            for view, size in (("overview", "34x47"), ("list", "34x47"), ("foryou", "34x47"), ("wide", "163x47")):
                drawn += 1
                try:
                    text = here(data, "--view", view, "--size", size, "--text")
                    if view != "foryou" and where != "moment" and "signup-form" not in " ".join(text):
                        broken.append((where, key, shape, view, "the others are not drawn"))
                except Exception as error:
                    broken.append((where, key, repr(shape), view, type(error).__name__ + ": " + str(error)))
    w.record(not broken and drawn > 600, f"{drawn} pictures with one fact of another shape each are all drawn, with everybody else in them", "\n      ".join(map(str, broken[:8])))

    # the bar, the file itself, and the list without the file that draws
    # Not checked here, and due when the live bar is built: that a real tmux shows this row. Then set status-style to bar_style() and
    # status-format[0] to bar_tmux() on a private server, take the terminal's first row with `capture-pane -e` in all four looks, and
    # compare it with bar().lines() through cells(), up to the end of the answer. A review did this by hand on tmux 3.4 on 29 Dec 2026: equal,
    # and `none` had no colour. A bar whose style is set for dark and light only turns green again in plain and none.
    w.same("the bar for tmux names the style that tmux's own line needs: its colours in a look with colours, the terminal's own without",
           [v.bar_style(theme) for theme in ("dark", "light", "plain", "none")], ["fg=%s,bg=%s" % (v.LOOKS["dark"]["NAME"], v.LOOKS["dark"]["BAR"]), "fg=%s,bg=%s" % (v.LOOKS["light"]["NAME"], v.LOOKS["light"]["BAR"]), "default", "default"])
    views = Path(w.program).parent / "claude-sidebar-views.py"
    done = subprocess.run([str(views)], env=BARE, capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
    w.same("the file that draws is installed as a program, as the installer says, and started by itself it prints nothing and ends well", (os.access(views, os.X_OK), done.returncode, done.stdout + done.stderr), (True, 0, ""))
    for cols, rows in ((34, 12), (20, 8), (60, 30)):
        many = crowd(15)
        many["agents"][9].update(state=["odd"], status=["odd"], name=None)
        many["agents"][10].update(state="something new", status="something new")
        text = m.fallback(many, cols, rows)
        w.record(len(text) <= rows and all(len(line) <= cols for line in text) and (rows >= 30 or re.search(r"\d+ more", text[-1])) and (rows < 12 or "Needs you" in text[4] or "Needs you" in " ".join(text[:6]))
                 and (rows < 30 or sum("not known" in line for line in text) == 2) and "None" not in " ".join(text),
                 f"without the file that draws, {cols}x{rows} shows who needs you first, says how many more there are, and calls a status it does not know not known", "\n".join(text))
    twelve = moment(["needs", "done", "paused", "work", "turn", "idle"] * 2)
    text = m.fallback(twelve, 34, 47)
    w.same("and it has a word for every status", [line[1:11].strip() for line in text if any(a["name"][:12] in line for a in twelve["agents"])][:12],
           sorted([{"needs": "Needs you", "done": "Finished", "paused": "Paused", "work": "Working", "turn": "Your turn", "idle": "Idle"}[a["state"]] for a in twelve["agents"]], key=lambda word: word != "Needs you"))

    # the rules about words that the sweeps use
    five = crowd(5)
    good = v.picture(five, 60, 47, "overview", "dark", "lively", 0)
    rules = lambda text=None, spans=None, spots=None, data=five, c=good, cols=60, rows=47: lost(v, data, "overview", text or c.text(), c.spans if spans is None else spans, c.spots if spots is None else spots, cols, rows)
    change = lambda old, new, c=good: [line.replace(old, new, 1) for line in c.text()]
    needing = next(a for a in five["agents"] if a["status"] == "needs")
    wide_ = v.picture(five, 163, 47, "overview", "dark", "lively", 0)
    free = next(i for i, line in enumerate(good.text()) if i > 1 and not line.strip())           # a blank row of it
    y, x0, x1, _ = next(spot for spot in wide_.spots if spot[3].startswith("desk-"))
    beside = [line if i != y + 3 else line[:x1 - 1].ljust(x1 - 1) + "xx" + line[x1 + 1:] for i, line in enumerate(wide_.text())]
    w.same("a picture as it should be breaks none of the rules about words, in a column and on the whole window", (rules(), rules(c=wide_, cols=163)), ([], []))
    for label, got, want in (("a first row where one part is written over another", rules([good.text()[0].replace("needs you", "needs yTue 12")] + good.text()[1:]), ["header"]),
                             ("a first row that leaves out the view in the middle", rules([good.text()[0].replace("List", "    ")] + good.text()[1:]), ["header"]),
                             ("a first row that cuts one name and not the others", rules([good.text()[0].replace("Overview", "Over    ")] + good.text()[1:]), ["header"]),
                             ("a word in the foot that is cut without a sign", rules(change("next who needs you", "next who nee")), ["foot"]),
                             ("a status word that is not whole", rules(change("Working", "Workin")), ["status"]),
                             ("a question that is not there", rules(change(needing["why"].split()[0], "")), ["question"]),
                             ("one that needs you and is neither in view nor told of", rules(spans=[span for span in good.spans if span[2] != needing["target"]]), ["unsaid"]),
                             ("a desk that writes into the gap beside it", rules(beside, c=wide_, cols=163), ["spill"]),
                             ("a time of a usage limit that is cut", rules(["          starts again at 13" if i == free else line for i, line in enumerate(good.text())]), ["clock"]),
                             ("a dot that joins a status word to nothing", rules(["   Working ·" if i == free else line for i, line in enumerate(good.text())]), ["dot"]),
                             ("a pane with nothing between its first row and its foot", rules(good.text()[:1] + [""] * 42 + [" ↓ 5 Claudes below"] + good.text()[-3:], spans=[]), ["empty"])):
        w.same(f"the rules notice a spoiled picture: {label}", got, want)
    written, done = past_the_edge(v)
    try:
        v.picture(five, 60, 47, "overview", "dark", "lively", 0), v.picture(five, 163, 47, "overview", "dark", "lively", 0)
        clean = list(written)
        for x, text in ((40, "starts again at 17:30"), (39, "starts again at 17:30"), (55, "──────────"), (-2, "12 closed tabs")):
            v.Screen(60, 3).put(x, 1, text)
    finally:
        done()
    w.same("and the sweeps notice a text that is written past the edge of its pane, where it would be cut without a sign: not a line, and not a text that ends at the edge",
           (clean, written, v.Screen.put.__name__), ([], ["starts again at 17:30", "12 closed tabs"], "put"))

    # the row of view names in a narrow pane
    forms, places, marked, clicks = {}, {}, [], []
    for cols in range(20, 41):
        for view, name in (("overview", "Over"), ("list", "L"), ("foryou", "F")):
            for theme in ("dark", "plain"):
                row = grid_of(here(kept("ordinary"), "--size", f"{cols}x12", "--view", view, "--theme", theme))[0]
                text = re.sub("[\ue0b6\ue0b4]", " ", "".join(cell[0] for cell in row))
                found = re.fullmatch(r" ?(Overview|Over|O)( +)(List|L)( +)(For you|For|F)( 8)? *", text)
                if not found:
                    forms.setdefault(cols, set()).add(text.rstrip())
                    continue
                spots = sorted((x0, x1, what) for y, x0, x1, what in v.picture(kept("ordinary"), cols, 12, view, theme).spots if y == 0)
                names = [(found.start(1), found.end(1)), (found.start(3), found.end(3)), (found.start(5), found.end(6) if found[6] else found.end(5))]
                if [what for _, _, what in spots] != ["view-overview", "view-list", "view-foryou"] or any(a[1] > b[0] for a, b in zip(spots, spots[1:])) or any(not (x0 <= a and b <= x1) for (x0, x1, _), (a, b) in zip(spots, names)):
                    clicks.append((cols, view, theme, spots, names))
                forms.setdefault(cols, set()).add((found[1], len(found[2]), found[3], len(found[4]), found[5], bool(found[6])))
                places.setdefault(cols, set()).add((found.start(1), found.start(3), found.start(5)))
                part = {"Over": 1, "L": 3, "F": 5}[name]
                mine = {x for x in range(found.start(part), found.end(6) if part == 5 and found[6] else found.end(part)) if text[x].strip()}
                on = {x for x, (sign, fg, bg, switches) in enumerate(row) if (bg == v.DARK["VIEW"] if theme == "dark" else "u" in switches) and sign.strip() and sign not in "\ue0b6\ue0b4"}
                marked += [(cols, view, theme, sorted(on))] * (on != mine)
    full, short = ("Overview", "List", "For you"), ("Over", "List", "For")
    w.same("in a narrow pane the view names first move together, then the count goes, and then every name is cut to four letters, where the count is back beside them: all three are always named, each width in one way",
           forms, {cols: {(names[0], gap, names[1], gap, names[2], counted)} for cols in range(20, 41)
                   for names, gap, counted in [(full, 3, True) if cols >= 29 else (full, 2, True) if cols >= 27 else (full, 1, True) if cols >= 25 else (full, 1, False) if cols >= 23 else (short, 1, True)]})
    w.same("beside the short names the number on For you is there again from 18 columns on, also one of two digits, so that a narrow pane says how much waits",
           {cols: re.sub("[\ue0b6\ue0b4]", " ", here(kept("busy"), "--size", f"{cols}x12", "--view", "list", "--text")[0]).split() for cols in (17, 18, 20, 22, 24, 26)},
           {17: ["Over", "List", "For"], 18: ["Over", "List", "For", "11"], 20: ["Over", "List", "For", "11"], 22: ["Over", "List", "For", "11"], 24: ["Overview", "List", "For", "you"], 26: ["Overview", "List", "For", "you", "11"]})
    w.same("the open view is the one that is marked there, as a label or underlined, and no name moves when another view is opened", (marked, {cols: len(found) for cols, found in places.items() if len(found) != 1}), ([], {}))
    w.same("and the three places to click there each cover their own name, and none reaches into the next", clicks[:4], [])
    tiny = {cols: [re.sub("[\ue0b6\ue0b4]", " ", here(kept("ordinary"), "--size", f"{cols}x12", "--view", view, "--text")[0]).strip() for view in ("overview", "list", "foryou")] for cols in (14, 7, 6, 3)}
    w.same("under 15 columns each is named by its first letter, and under 7 only the open one", tiny, {14: ["O L F"] * 3, 7: ["O L F"] * 3, 6: ["O", "L", "F"], 3: ["O", "L", "F"]})

    # a name that is longer than its row
    marks, rng, wrong = "-_./", random.Random(11), []
    place = lambda text, at: text[at - 1] in marks and text[at] not in marks          # a name may be broken here: after such a sign
    for n in range(3000):
        name = "".join(rng.choice("abcdefgh検é") * rng.randint(1, 12) + rng.choice(marks) for _ in range(rng.randint(1, 6)))[:-1]
        first, later = rng.randint(2, 30), rng.randint(2, 30)
        lines, rest = v.split_name(name, first, later), name
        if "".join(lines).rstrip("…") != name[:len("".join(lines).rstrip("…"))] or (len(lines) < 5 and "".join(lines) != name) or any(v.width(line) > (later if i else first) for i, line in enumerate(lines)):
            wrong.append(("not whole, or too wide", name, first, later, lines))
        for i, line in enumerate(lines[:-1]):
            reach = len(rest) if len(line) >= len(rest) else max(v.fitting(rest, later if i else first), 1)
            if line[-1] not in marks and any(place(rest, at) for at in range(2, min(reach, len(rest) - 1) + 1)):
                wrong.append(("broken in a word", name, first, later, lines))
            rest = rest[len(line):]
            wrong += [("a line starts with the sign", name, first, later, lines)] * (rest[:1] in tuple(marks) and len(line) > 1)      # one sign cannot be broken a sign earlier
    w.same("a name is broken only after a hyphen, underscore, dot or slash, at the edge only where none is in reach, and no line starts with such a sign: 3000 made-up names", wrong[:3], [])

    def names_drawn(data, cols, rows):
        """Per Claude in view: what is known of it, the lines of its name (the bold signs of its rows), the row above the first of them, that
        row, for a desk its last row, which is its lower edge, and the room that the last line of the name has."""
        c = v.picture(data, cols, rows, "overview", "dark", "still", 0)
        found = []
        for a in v.Facts(data).all:
            span = next(((y0, y1) for y0, y1, what in c.spans if what == a["id"]), None)
            x0, x1, desk = next(((x0, x1, True) for _, x0, x1, what in c.spots if what == "desk-" + a["id"]), (0, cols, False))
            bold = [(y, "".join(sign for sign, _, _, on in c.cells[y][x0:x1] if "b" in on).strip()) for y in range(*span)] if span else []
            bold = [(y, text) for y, text in bold if text]
            if bold:
                y, text = bold[0][0], lambda y: "".join(cell[0] for cell in c.cells[y][x0:x1 - (2 if desk else 1)])
                start = next(x for x, cell in enumerate(c.cells[bold[-1][0]]) if x >= x0 and "b" in cell[3] and cell[0].strip())
                found.append((a, [line for _, line in bold], text(y - 1) if y > span[0] else "", text(y), text(span[1] - 1) if desk else "", x1 - (2 if desk else 1) - start))
        return found
    wrong, seen, tails = [], 0, 0

    def judge(label, data, cols, rows):
        """What is wrong with the names of this picture, and with here and the time beside them."""
        nonlocal wrong, seen, tails
        for a, lines, above, beside, edge, room in names_drawn(data, cols, rows):
            name, rest, word, tail = a["name"], a["name"], v.WORDS.get(a["state"], "not known"), (("here " if a["here"] else "") + a["for"]).strip()
            seen, tails = seen + 1, tails + bool(tail)
            if "".join(lines) != name and not (lines[-1].endswith("…") and name.startswith("".join(lines)[:-1])):
                wrong.append((label, cols, rows, "not the name: something is written over it, or a part is missing", lines))
            for i, line in enumerate(lines[:-1]):           # a place after a sign counts where the rest of the name then fits in the lines that follow
                least = 2 if lines[-1].endswith("…") else max(2, len(rest) - (len(lines) - i - 1) * room)
                if line[-1] not in marks and any(place(rest, at) for at in range(least, len(line) + 1)):
                    wrong.append((label, cols, rows, "broken in a word", lines))
                rest = rest[len(line):]
                wrong += [(label, cols, rows, "a line starts with the sign", lines)] * (rest[:1] in tuple(marks))
            free = len(above) - above.index(word) - len(word) - (a["state"] == "needs") if word in above else 0       # beside the status word, on the row above
            if lines[0][-1] not in marks and "".join(lines) != lines[0] != name and tail and beside.rstrip().endswith(tail) and v.tail_of(a) <= free and not above[above.index(word) + len(word):].strip():
                wrong.append((label, cols, rows, "broken in a word although here and the time fit beside the status word", lines, above, beside))
            if tail and not (beside.rstrip().endswith(tail) or above.rstrip().endswith(tail)):
                wrong.append((label, cols, rows, "here and the time end neither the row of the name nor the row above it", lines, above, beside))
            if edge.strip("▀ "):
                wrong.append((label, cols, rows, "something is written in the lower edge of the desk", edge))
    for which in ("ordinary", "busy", "quiet"):
        for cols in range(20, 200):
            judge(which, kept(which), cols, 200 if cols < 90 else 90)
    w.record(not wrong and seen > 1000 and tails > 1000, f"{seen} names on desks and in columns of every width are whole or broken after such a sign, none is broken in a word while here and the time could stand beside the status word, "
             "and here and the time are there", "\n      ".join(map(str, wrong[:8])))
    wrong, seen, tails = [], 0, 0
    for which, also in (("ordinary", ({}, {"status": "unknown", "told": False})), ("busy", ({},)), ("limit", ({},))):
        for pane in [a["target"] for x in kept(which)["sessions"] for tab in x["windows"].values() for a in tab["agents"]]:
            for more in also:
                data = kept(which)
                for one in (a for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"]):
                    one.update(dict(more, here=True, since=data["now"] - 840) if one["target"] == pane else {"here": False})
                for cols, rows in [(cols, 200) for cols in range(20, 90, 3)] + [(cols, 140) for cols in range(90, 241)] + [(cols, rows) for cols in (98, 100, 110, 142, 150) for rows in (11, 12, 13, 14)]:
                    judge(f"{which}, you are at {pane}{', its status not known' if more else ''}", data, cols, rows)
    w.record(not wrong and seen > 20000 and tails > 20000, f"and so are {seen} more, with you at each Claude in turn for 14 minutes, on desks of every width and in low windows: no name has another text written over it, "
             "and none stands in the lower edge of its desk", "\n      ".join(map(str, wrong[:8])))
    row_of = lambda text, word: next((i for i, line in enumerate(text) if word in line), -9)
    for cols, top, name_rows in ((100, "Working here 9m", ["1 checkout-", "  tests"]), (101, "Working  here 9m", ["1 checkout-tests"])):
        text = here(kept("ordinary"), "--view", "wide", "--size", f"{cols}x40", "--text")
        at, x = row_of(text, top), 2 * ((cols - 8) // 3 + 2) + 15          # the third desk, and where its text starts beside the figure
        w.same(f"on a desk with {(cols - 8) // 3 - 15} columns for text, here and the time stand beside the status word and the name under it, with its short fact a row lower: {cols} columns",
               ([line[x:].rstrip() for line in text[at:at + 1 + len(name_rows)]], "2 of 5 done" in text[at + 1 + len(name_rows)][x - 11:]), ([top] + name_rows, True))
    text = here(kept("ordinary"), "--view", "wide", "--size", "100x40", "--text")
    w.same("a long name there breaks after its hyphens, and the time stands beside the status word",
           [line[47:64].rstrip() for line in text[row_of(text, "Idle"):row_of(text, "Idle") + 3]], ["Idle         3d", "1 architecture-", "  overview-page"])
    text = here(with_("ordinary", "%1", name="checkout-tests-again"), "--size", "34x47", "--text")
    at = row_of(text, "checkout-tests-again")
    w.same("in the sidebar too: a name that does not fit beside here and the time stands whole under them, and the short fact gives way to the row below",
           [line[11:].split() for line in text[at - 1:at + 2]], [["Working", "here", "9m"], ["checkout-tests-again"], ["2", "of", "5", "done"]])
    text = here(kept("ordinary"), "--size", "34x47", "--text")
    w.same("a name that is whole on two lines broken after a hyphen keeps the time beside it, as the design draws it",
           [line[11:].split() for line in text[row_of(text, "architecture-") - 1:row_of(text, "architecture-") + 2]], [["Idle"], ["architecture-", "3d"], ["overview-page"]])
    text = here(kept("ordinary"), "--size", "24x47", "--text")
    w.same("where here and the time do not fit beside the status word they keep a row of their own, and the name breaks after its hyphen under it",
           [line[11:].split() for line in text[row_of(text, "here 9m") - 1:row_of(text, "here 9m") + 3]], [["Working"], ["here", "9m"], ["checkout-"], ["tests"]])
    text = here(kept("ordinary"), "--size", "22x60", "--text")
    w.same("and so does the time alone, where the name would be broken in a word beside it and not without it",
           [line[11:].split() for line in text[row_of(text, "changelog-") - 2:row_of(text, "changelog-") + 2]], [["Working"], ["31m"], ["changelog-"], ["script"]])
    you_at = lambda which, pane, **facts: dict(with_(which, pane, here=True, **facts), sessions=[dict(x, windows={i: dict(tab, agents=[dict(a, here=a["target"] == pane) for a in tab["agents"]]) for i, tab in x["windows"].items()})
                                                                                                    for x in with_(which, pane, here=True, **facts)["sessions"]])
    square = lambda text: [re.sub("[\ue0b6\ue0b4]", " ", line) for line in text]              # without the round ends of a label
    text = square(here(you_at("ordinary", "%2"), "--view", "wide", "--size", "100x40", "--text"))
    at = row_of(text, "Needs you")
    w.same("on a small desk where here and the time get a row of their own, the name stands whole under them on two rows, and the question starts under the name, not over it",
           [line[:32].split() for line in text[at:at + 6]], [["█▐▛███▜▌", "Needs", "you"], ["▀▜█████▛", "here", "2m"], ["▌▌", "▐▐", "2", "retry-"], ["webhooks"], ["permission"], ["Allow", "the", "edit", "to"]])
    low = {rows: here(you_at("ordinary", "%2", name="checkout-tests", since=kept("ordinary")["now"] - 840), "--view", "wide", "--size", f"100x{rows}", "--text") for rows in (11, 12)}
    w.same("a desk too low for that row keeps here and the time beside the name, and its lower edge stays an edge",
           {rows: ([line[15:32].strip() for line in text if "here 14m" in line], [line[:32].strip("▀ ") for line in text if line.startswith("  ▀▀")]) for rows, text in low.items()},
           {11: (["2 che… here 14m"], [""]), 12: (["2 chec here 14m"], [""])})
    kinds = {}
    for label, data, cols, view in (("a card, here", you_at("ordinary", "%2", since=kept("ordinary")["now"] - 840), 34, "overview"), ("a card, a longer name", with_("ordinary", "%2", name="password-reset-flow", since=kept("ordinary")["now"] - 840), 34, "overview"),
                                    ("a wider card, here", you_at("ordinary", "%2", name="password-reset-flow", since=kept("ordinary")["now"] - 840), 36, "overview"),
                                    ("a desk, here", you_at("ordinary", "%2", name="checkout-tests", since=kept("ordinary")["now"] - 840), 163, "wide")):
        text = square(here(data, "--view", view, "--size", f"{cols}x40", "--text"))
        at = row_of(text, "Needs you")
        kinds[label] = [line[10 if view == "overview" else 13:39].split() for line in text[at:at + 3]]
    w.same("the time never takes the place of permission or question beside the label of one that needs you: the name breaks after its hyphen beside the time",
           kinds, {"a card, here": [["Needs", "you", "permission"], ["retry-", "here", "14m"], ["webhooks"]], "a card, a longer name": [["Needs", "you", "permission"], ["password-reset-", "14m"], ["flow"]],
                   "a wider card, here": [["Needs", "you", "permission"], ["password-reset-", "here", "14m"], ["flow"]], "a desk, here": [["Needs", "you", "permission"], ["2", "checkout-", "here", "14m"], ["tests"]]})
    text = square(here(with_("ordinary", "%2", name="signup-form"), "--size", "25x60", "--text"))
    w.same("on a card too narrow for that word, the time of one that needs you stands beside the label and the name is whole under it",
           [line[10:].strip() for line in text[row_of(text, "Needs you"):row_of(text, "Needs you") + 2]], ["Needs you  2m", "signup-form"])
    text = here(kept("quiet"), "--size", "28x60", "--text")
    w.same("and the time of the only Claude of a quiet moment stands beside its status word, over its whole name",
           [line.split() for line in text[row_of(text, "Idle"):row_of(text, "Idle") + 2]], [["Idle", "4d"], ["architecture-overview-page"]])
    early = {name: [line[x:x + 15].strip() for line in text[4:8] if line[x:x + 15].strip()[:2] in ("1 ", "2 ") or (line[x:x + 2] == "  " and line[x + 2:x + 3].strip() and "…" in line[x:x + 15] + "…" and line[x:x + 15].strip().isascii() and " " not in line[x:x + 15].strip())]
             for name, pane, x in (("api_authentication", "%1", 79), ("fix/webhookretries-v2", "%4", 47)) for text in [here(with_("ordinary", pane, name=name), "--view", "wide", "--size", "100x40", "--text")]}
    w.same("an early slash or underscore does not cost the end of a name that fits on its two lines: it is then broken at the edge",
           early, {"api_authentication": ["1 api_a here 9m", "uthentication"], "fix/webhookretries-v2": ["2 fix/webhoo 4m", "kretries-v2"]})
    lost_, rng = [], random.Random(5)
    for n in range(3000):
        name = "".join(rng.choice("abcdefgh") * rng.randint(1, 12) + rng.choice(marks) * rng.choice((1, 1, 1, 2)) for _ in range(rng.randint(1, 6)))[:-1]
        first, later = rng.randint(4, 30), rng.randint(4, 30)
        lines = v.split_name(name, first, later, 2)
        fits = len(name) <= first + later - 4               # also where the edge gives way by up to three signs
        if (fits and (len(lines) != 2 or "".join(lines) != name) and len(name) > first) or any(len(line) > (later if i else first) for i, line in enumerate(lines)):
            lost_.append((name, first, later, lines))
        elif fits and len(lines) == 2 and lines[0][-1] not in marks and any(place(name, at) for at in range(max(2, len(name) - later), min(first, len(name) - 1) + 1)):
            lost_.append(("broken in a word", name, first, later, lines))
    w.same("a name that fits on two lines is never cut, and is broken after a sign wherever one is in reach that leaves the rest its room: 3000 made-up names", lost_[:3], [])
    w.same("before a long run of such signs a name is not broken after its first letter", (v.split_name("ab" + "-" * 30, 30, 30), v.split_name("abcdefgh--ij", 8, 8)), (["ab" + "-" * 28, "--"], ["abcdefg", "h--ij"]))
    long_ = "authenticationrefactoring"
    text = here(with_("ordinary", "%1", name=long_, since=kept("ordinary")["now"] - 1860), "--view", "list", "--size", "34x47", "--text")
    alone = here(with_("one", "%1", name=long_, since=kept("one")["now"] - 1860), "--size", "34x47", "--text")
    w.same("in the List and for one Claude alone, the row of the name starts with the name: here and the time get no row of their own above it",
           ([line.split() for line in text[row_of(text, "here 31m"):row_of(text, "here 31m") + 2]], [line.split() for line in alone[row_of(alone, "here 31m"):row_of(alone, "here 31m") + 2]]),
           ([["1", long_[:21], "here", "31m"], [long_[21:]]], [[long_[:23], "here", "31m"], [long_[23:]]]))

    # rows without a figure, and panes that are too narrow for one
    text = here(kept("busy"), "--size", "28x47", "--text")
    w.same("in a row without a figure, a name that does not fit beside here and the time stands whole on the next row, and they stay beside the status word",
           [line.rstrip() for line in text[row_of(text, "here 3m"):row_of(text, "here 3m") + 3]], [" Working            here 3m", "           rate-limiter", "   running tests · 1 of 4"])
    whole_at = {}
    for cols in range(24, 61):
        c = v.picture(kept("busy"), cols, 47, "overview", "dark", "still", 0)
        for a in v.Facts(kept("busy")).shown:
            span = next(((y0, y1) for y0, y1, what in c.spans if what == a["id"]), None)
            if span:
                whole_at.setdefault(a["name"], {})[cols] = "".join(sign for y in range(*span) for sign, _, _, on in c.cells[y] if "b" in on and sign.strip()) == a["name"]
    w.same("so from 24 columns on, where a pane has a column for names, none is cut at a width where a narrower pane shows it whole: the busy moment up to 60 columns",
           (sorted((name, cols) for name, seen in whole_at.items() for cols in seen if not seen[cols] and any(seen[n] for n in seen if n < cols)), len(whole_at) >= 8), ([], True))
    paid = {cols: ("".join(line.strip()[:9] for line in text if line.startswith(" For you ─")), [line.split()[1] for line in text if "here 9m" in line]) for cols in (33, 38) for text in [here(kept("ordinary"), "--size", f"{cols}x30", "--text")]}
    w.same("a row for a name is never paid for with the For you block: where the rows are just enough for the block, the name is cut as before", paid, {33: ("For you ─", ["checkout-tes…"]), 38: ("For you ─", ["checkout-tests"])})
    cards = {}
    for cols in (20, 23, 24):
        text = here(kept("ordinary"), "--size", f"{cols}x47", "--text")
        cards[cols] = ([line.rstrip() for line in text[2:6]], "\ue0b6Needs you\ue0b4" in text[2], any(sign in "".join(text[2:6]) for sign in "█▛▜"))
    w.same("in a pane under 24 columns a card of one that needs you has no figure: its label ends inside the pane, and name and question start at the left edge, whole",
           cards, {20: ([" \ue0b6Needs you\ue0b4", " retry-webhooks  2m", " Allow the edit to", " config/retry.yml?"], True, False),
                   23: ([" \ue0b6Needs you\ue0b4", " retry-webhooks     2m", " Allow the edit to", " config/retry.yml?"], True, False),
                   24: (["  █       \ue0b6Needs you\ue0b4", "  █▐▛███▜▌ retry-    2m", "  ▀▜█████▛ webhooks", "    ▌▌ ▐▐  Allow the"], True, True)})
    text = here(kept("busy"), "--size", "20x47", "--text")
    w.same("and there a name in a row without a figure starts at the column of the lines under it, where it is whole",
           [line.rstrip() for line in text[row_of(text, "Finished"):row_of(text, "Finished") + 3]], [" Finished       25m", "   rust-practice", "   not checked"])
    first = {(which, cols): [line.rstrip() for line in here(kept(which), "--view", "foryou", "--size", f"{cols}x47", "--text")[2:5] if line.strip()] for which, cols in (("ordinary", 20), ("busy", 24), ("busy", 34))}
    w.same("For you starts with who needs you, by name: where a name does not fit after the count, the count has a row of its own and every name the whole width under it",
           first, {("ordinary", 20): [" 1 needs you", " retry-webhooks  2m"], ("busy", 24): [" 2 need you", " signup-form        14m", " changelog-script    1m"],
                   ("busy", 34): [" 2 need you · signup-form     14m", "            · changelog-script 1m"]})
    nameless = [(which, cols, a["name"]) for which in ("ordinary", "busy", "limit") for cols in range(20, 90) for text in [" ".join(here(kept(which), "--view", "foryou", "--size", f"{cols}x47", "--text")[2:5])]
                for a in v.Facts(kept(which)).all if a["state"] == "needs" and a["name"] not in text and len(a["name"]) + 1 + len(a["for"]) <= cols - 2]
    w.same("and at 20 to 89 columns it names everyone who needs you whose name fits the pane beside its wait", nameless[:4], [])

    # what a second reading of the pictures found
    def window(theme, hour):
        """The window of the sleeping scene as half cells, # where the frame is, read from the cells as a terminal shows them."""
        data = kept("quiet")
        data["now"] += (hour - time.gmtime(data["now"] + data["zone"]).tm_hour) % 24 * 3600
        frame, out = {v.LOOKS[theme][role] for role in ("LINE", "DESK")}, []
        for row in grid_of(here(data, "--theme", theme))[2:6]:
            halves = [(fg in frame, bg in frame) if theme == "dark" else ("r" not in on, "r" in on) if sign == "▀" else ("r" in on, "r" in on) for sign, fg, bg, on in row[21:30]]
            out += ["".join(".#"[half[k]] for half in halves) for k in (0, 1)]
        return out
    w.same("without colour the window of the sleeping scene has four panes of glass in its frame, by day and at night, as in the dark look: a pane is not filled like the frame",
           {(theme, hour): window(theme, hour) for theme in ("dark", "none") for hour in (12, 23)},
           {(theme, hour): ["#########", "#...#...#", "#...#...#", "#########", "#...#...#", "#...#...#", "#...#...#", "#########"] for theme in ("dark", "none") for hour in (12, 23)})
    barred = {}
    for theme in ("plain", "none"):
        for view, cursor, data in (("overview", "%6", kept("ordinary")), ("list", "%4", kept("ordinary")), ("list", "%1", kept("busy")), ("foryou", "sid-4", kept("ordinary")), ("foryou", "note-1", kept("ordinary"))):
            c = v.picture(data, 34, 47, view, theme, "still", 0, cursor)
            y0, y1 = next((y0, y1) for y0, y1, what in c.spans if what == cursor)
            barred[theme, view, cursor] = {row[0][:2] for row in grid_of(c.lines())[y0:y1]}
    w.same("in a look without areas, a thin bar in the text colour stands at the left of every row under the keyboard, in the Overview, the List and For you: the terminal's black "
           "behind those rows cannot be seen where black is the terminal's own ground", barred, {key: {("▎", "")} for key in barred})

    def desk_of(which, pane, cols, rows):
        """The rows of one desk of the whole window, without its edges, and the Claude on it."""
        c = v.picture(kept(which), cols, rows, "overview", "dark", "still", 4)
        y0, y1 = next(((y0, y1) for y0, y1, what in c.spans if what == pane), (0, 0))
        x0, x1 = next(((x0, x1) for _, x0, x1, what in c.spots if what == "desk-" + pane), (0, 0))
        return [re.sub("[\ue0b6\ue0b4]", " ", line[x0:x1]).strip() for line in c.text()[y0 + 1:y1 - 1]], claude(kept(which), pane)
    kinds = {}
    for which, pane, cols, rows in (("ordinary", "%2", 100, 40), ("ordinary", "%2", 142, 47), ("busy", "%6", 120, 47), ("busy", "%10", 120, 47)):
        desk, a = desk_of(which, pane, cols, rows)
        named, kind, asked = (next((i for i, line in enumerate(desk) if re.search(found, line)), None) for found in (a["name"].split("-")[-1] + r"\b", a["kind"] + "$", "^" + a["why"].split()[0] + " "))
        kinds[which, pane, cols] = (desk[kind] if kind is not None else None, None not in (named, kind, asked) and named <= kind < asked) if not re.search("Needs you +" + a["kind"], " ".join(desk)) else "beside the label"
    w.same("on a desk too narrow for permission or question beside the label, the word stands under the name and over the question: alone on its row, or beside the figure where that row is free",
           kinds, {("ordinary", "%2", 100): ("permission", True), ("ordinary", "%2", 142): ("permission", True), ("busy", "%6", 120): "beside the label", ("busy", "%10", 120): ("▌▌ ▐▐   permission", True)})
    unsaid, drawn = [], 0
    for which, panes in (("ordinary", ["%2"]), ("busy", ["%6", "%10"])):
        for cols in range(90, 164, 3):
            for rows in (47, 30, 24, 20, 16, 13):
                for pane in panes:
                    desk, a = desk_of(which, pane, cols, rows)
                    drawn, words = drawn + 1, " ".join(" ".join(desk).split())
                    unsaid += [(which, pane, cols, rows)] * bool(desk and (not all(word in words for word in (a["why"] + " " + a["command"]).split()) or (rows in (47, 30, 20) and a["kind"] not in words)))
    w.record(not unsaid and drawn > 300, f"and so on {drawn} desks of 90 to 163 columns: on 20, 30 and 47 rows each says permission or question, and on lower ones too the word never costs a line of the question", str(unsaid[:8]))

    cut_, facts_ = [], []
    for which in ("busy", "ordinary", "limit"):
        for cols in range(20, 41):
            text = here(kept(which), "--view", "list", "--size", f"{cols}x99", "--text")
            cut_ += [(which, cols, line.strip()) for line in text if re.match(r" +(Finished|Working|Paused)\b.*…$", line)]
            finished = sum(a["state"] == "done" and not a["away"] for a in v.Facts(kept(which)).all)
            facts_ += [(which, cols)] * (sum("not checked" in line for line in text) != finished or (which == "busy" and not any("quiet for 12m" in line for line in text)))
    w.same("in a List of 20 to 40 columns, the fact beside a status word is never cut in a word: where the two do not fit on one row, it stands whole on the next", (cut_[:4], facts_[:4]), ([], []))
    text = here(kept("busy"), "--view", "list", "--size", "24x99", "--text")
    w.same("so at 24 columns a finished one says so on three rows, and nothing of it is lost",
           [line.rstrip() for line in text[row_of(text, "4 dark-mode"):row_of(text, "4 dark-mode") + 4]], [" 4 dark-mode         9m", "   Finished", "   not checked", "   11 files +340 −85"])

    holes, moved, lone, bare, drawn = [], [], [], [], 0
    for which, view, cols, rows in (("busy", "overview", 34, 30), ("busy", "overview", 34, 40), ("ordinary", "overview", 34, 20), ("busy", "overview", 24, 30), ("ordinary", "list", 34, 30), ("busy", "list", 34, 30),
                                    ("ordinary", "list", 20, 30), ("busy", "foryou", 34, 26), ("ordinary", "foryou", 24, 20)):
        top = 0
        while True:
            c = v.picture(kept(which), cols, rows, view, "dark", "still", 0, None, True, True, top)
            text, drawn = c.text(), drawn + 1
            up = next((i for i, line in enumerate(text) if line.startswith(" ↑")), None)
            holes += [(which, view, cols, rows, top)] * (up is not None and not text[up + 1].strip() and not any(y0 <= up + 1 < y1 for y0, y1, _ in c.spans))
            moved += [(which, view, cols, rows, top, c.top, c.shown)] * (c.top != top or c.shown < top)
            if top >= c.most:
                break
            top += 1
    w.record(not holes and drawn > 120, f"at each of {drawn} places that a list can be scrolled to, the row under the one that says what is above is not empty: a thing that the upper edge cuts leaves no hole", str(holes[:8]))
    w.same("and the place you scrolled to is kept as you left it, with the row that the part starts at beside it, which is never before it", moved[:4], [])
    c = v.picture(kept("busy"), 34, 30, "overview", "dark", "still", 0, None, True, True, 3)
    grid, text = grid_of(c.lines()), c.text()
    under = next(i for i, line in enumerate(text) if line.startswith(" ↑")) + 1
    half = lambda row: {cell[:3] for cell in row}
    w.same("where the first of two cards that need you is out of view, the second keeps the half row above it, and its arm does not stand on the edge of its band",
           (half(grid[under]), "Needs you" in text[under + 1]), ({("▄", v.DARK["WARM"], v.DARK["PANEL"])}, True))
    c = v.picture(kept("busy"), 34, 14, "overview", "dark", "still", 0)
    after = next(y1 for y0, y1, what in c.spans if what == "%6")
    w.same("and where the second one is out of view, the first keeps the half row under it", (half(grid_of(c.lines())[after]), [what for _, _, what in c.spans]), ({("▀", v.DARK["WARM"], v.DARK["PANEL"])}, ["%6"]))
    c = v.picture(with_("busy", asking={"name": "lint-rules", "detail": "It is still working."}), 34, 47, "overview", "dark", "still", 0, "%11")
    text, span = c.text(), next((y0, y1) for y0, y1, what in c.spans if what == "%11")
    w.record(text[1].startswith(" ↑ 2 need you") and text[2].startswith(" Finished") and span[1] <= row_of(text, "Close lint-rules?"),
             "with the keyboard on the last Claude and the question before closing, the list starts right under the row that says who is above, and the row of the keyboard is whole above the question", "\n".join(text))
    c = v.picture(kept("ordinary"), 20, 11, "list", "dark", "still", 0, None, True, True, 99)
    w.record(c.top == c.most and any(line.strip() and not line.startswith(" ↑") for line in c.text()[2:8]), "a list scrolled to its end shows the end of its last thing, not an empty pane", "\n".join(c.text()))

    for which in ("busy", "ordinary", "back"):
        projects = [x["name"] for x in kept(which)["sessions"]]
        for view in ("overview", "list", "foryou"):
            for cols in (20, 24, 28, 34, 45):
                for rows in range(11, 61):
                    text = here(kept(which), "--view", view, "--size", f"{cols}x{rows}", "--text")
                    body, drawn = [line for line in text[1:rows - 3] if line.strip() and not re.match(" [↑↓]", line)], drawn + 1
                    if body and any(line.startswith(" ↓") for line in text) and (re.search(r"\S ─+( \d+)?$", body[-1]) or (view == "list" and body[-1].strip() in [v.cut(name, cols - 2) for name in projects])):
                        lone.append((which, view, cols, rows, body[-1].strip()))
                    bare += [(which, cols, rows, line.strip()) for line in text if view == "foryou" and re.match(" [↑↓] more", line)]
    w.record(not lone and drawn > 2000, "in the three views at 20 to 45 columns and 11 to 60 rows, no heading and no project name is the last thing before the row that says what is below: one with nothing left under it goes too", str(lone[:8]))
    w.same("and For you has no row that says more below without a number: the line of what was done today is left out of a list that scrolls", bare[:4], [])
    w.record(any("3 done today" in line for line in here(kept("ordinary"), "--view", "foryou", "--text")), "while a For you that fits ends with what was done today")
    narrow = [(view, cols, rows, top, line.strip()) for view in ("overview", "list") for cols in range(16, 20) for rows in (12, 20, 30) for top in (0, 12, 40)
              for line in v.picture(kept("busy"), cols, rows, view, "dark", "still", 0, None, True, True, top).text() if re.match(" [↑↓].*…", line)]
    w.same("a row that counts the Claudes out of sight loses its last word before it is cut, also in a pane of 16 to 19 columns, wherever it is scrolled to", narrow[:4], [])

    keys_ = {label: [re.split(" {2,}", line.strip()) for line in here(data, "--size", "34x47", "--text")[-2:]]
             for label, data in (("one put away, nobody needs you", with_("one", "%1", away=True)), ("one put away, one needs you", with_("ordinary", "%6", away=True)), ("nobody put away", kept("one")))}
    w.same("with a Claude put away, the foot offers next who needs you only while someone does: else it has the keys of a moment without one, and the count",
           keys_, {"one put away, nobody needs you": [["t note", "v next view"], ["f whole window", "1 put away"]], "one put away, one needs you": [["n next who needs you"], ["f whole window", "1 put away"]],
                   "nobody put away": [["t note", "v next view"], ["f whole window"]]})


def pictures(w):
    """The new look. The installed program draws made-up moments once, without tmux; the pictures are compared with the stored ones, which
    were compared with the approved pictures cell by cell before they were written."""
    v = load_views(w)
    draw = lambda data, *options, program=w.program: draw_once(program, data, *options)
    kept = lambda name: json.loads((MOMENTS / (name + ".json")).read_text())
    claude = lambda data, pane: next(a for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"] if a["target"] == pane)
    grid_of = lambda lines: [cells(line) for line in lines]

    def with_(which, pane=None, /, **facts):
        data = kept(which)
        if pane:
            claude(data, pane).update(facts)
        else:
            data.update(facts)
        return data

    # against the stored pictures
    wrong, seen = {}, set()
    for name, entry, data, options in stored_pictures():
        grid = grid_of(draw(data, *options))
        seen |= {name + ".txt", name + ".look"}
        for ending, got in ((".txt", words_of(grid)), (".look", look_of(grid))):
            file = EXPECTED / (name + ending)
            want = file.read_text(encoding="utf-8").split("\n")[:-1] if file.exists() else ["(no such file)"]
            row = next((i for i, (a, b) in enumerate(zip(got + [None] * len(want), want + [None] * len(got))) if a != b), None)
            if row is not None:
                wrong.setdefault(entry, f"{name}{ending}, row {row}:\n      got  {got[row] if row < len(got) else None!r}\n      want {want[row] if row < len(want) else None!r}")
        wrong.update({entry: name + " is the picture that says that an update is not complete"} if "Update not complete" in " ".join(words_of(grid)) else {})
    table = json.loads((HERE / "pictures.json").read_text())
    for entry in list(table["stills"]) + list(table["frames"]):
        w.record(entry not in wrong, f"the picture {entry} is drawn as it is stored, words and look", wrong.get(entry, ""))
    w.same("and expected/ holds no picture that is not drawn any more", sorted(file.name for file in EXPECTED.iterdir() if file.name not in seen), ["DIFFERENCES.md"])
    differences = (EXPECTED / "DIFFERENCES.md").read_text()
    from_mock = [name for name in list(table["stills"]) + list(table["frames"]) if not name.startswith("own-")]
    w.same("every picture that the design has is named in DIFFERENCES.md, with its rows or as equal", [name for name in from_mock if f"`{name}`" not in differences], [])

    # the rules that hold for every picture
    good = v.picture(kept("ordinary"), 34, 47, "overview", "dark", "lively", 4, "%6")
    grid = grid_of(good.lines())
    w.same("a picture as it should be breaks none of the rules for every picture", faults(v, "dark", grid, 34, 47, good.spans, "%6"), [])
    paint = lambda word, fg: [[(sign, fg if word in "".join(c[0] for c in row) and "".join(c[0] for c in row).find(word) <= x < "".join(c[0] for c in row).find(word) + len(word) else was, bg, on)
                               for x, (sign, was, bg, on) in enumerate(row)] for row in grid]

    class Broken:
        LOOKS, PLAIN, WORDS, wide = v.LOOKS, v.PLAIN, v.WORDS, staticmethod(v.wide)

        @staticmethod
        def picture(*args):
            raise ValueError("drawn wrong")

    spoiled = [("a row that is wider than the pane", faults(v, "dark", [grid[0] + [(" ", "", "", "")]] + grid[1:], 34, 47, good.spans, "%6"), ["size"]),
               ("blue on another word than here", faults(v, "dark", paint("31m", "#89b4fa"), 34, 47, good.spans, "%6"), ["blue"]),
               ("red", faults(v, "dark", paint("31m", "#f38ba8"), 34, 47, good.spans, "%6"), ["red"]),
               ("a status word in the colour of another status", faults(v, "dark", paint("Working", "#a6e3a1"), 34, 47, good.spans, "%6"), ["word"]),
               ("the row that the keyboard is on out of sight", faults(v, "dark", grid, 34, 47, [(y0 + 40, y1 + 40, what) for y0, y1, what in good.spans], "%6"), ["selected"]),
               ("and the same in the terminal's own colours", faults(v, "plain", grid_of(v.picture(kept("ordinary"), 34, 47, "overview", "plain").lines()[:8]) + [[("x", "blue", "", "")] * 34] * 39, 34, 47), ["blue"])]
    for label, got, want in spoiled:
        w.same(f"the rules notice a spoiled picture: {label}", got, want)
    w.same("and a picture that cannot be drawn at all", [broken[0][:5] for _, broken in sweep(Broken, "wide")[0][:1]], ["error"])
    runs = [subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--sweep", str(Path(w.program).parent / "claude-sidebar-views.py"), part], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=dict(ENV))
            for part in ("columns", "wide")]
    try:
        for part, run in zip(("20 to 89 columns, 6 to 60 rows, three views", "the whole window, 90 to 240 columns and 6 to 60 rows"), runs):
            try:
                out, err = run.communicate(timeout=120)
                found, drawn = json.loads(out) if not run.returncode else ([["the sweep stopped", err[-2000:]]], 0)
            except subprocess.TimeoutExpired:
                found, drawn = [["the sweep took more than two minutes", ""]], 0
            w.record(not found and drawn > 700, f"{drawn} pictures of 0, 1, 5, 12 and 20 Claudes break none of them, nor a rule about their words: {part}", "\n      ".join(f"{what}: {broken}" for what, broken in found[:12]))
    finally:
        for run in runs:                # also when this group stops early: nothing of it may go on drawing
            if run.poll() is None:
                run.kill()
            run.wait()

    # levels of giving way
    level = lambda name, rows=47, cursor=None: v.picture(kept(name), 34, rows, "overview", "dark", "lively", 4, cursor).level
    w.same("the ordinary moment is drawn in full, coming back, a limit and an opened row give way once, the busy one as far as it goes",
           [level("ordinary"), level("back"), level("limit"), level("ordinary", cursor="%6"), level("busy")], [0, 1, 1, 1, 5])
    tall, short = (draw(kept("busy"), "--size", f"34x{rows}", "--text") for rows in (47, 40))
    w.record(short[-2:] == tall[-2:] and short[-2].strip().startswith("n ") and re.search(r"↓ \d+ Claudes? below", short[-4]) and len(short) == 40,
             "the busy moment on 40 rows keeps its foot, and the row above it says how much is below", "\n".join(short))

    # the card of one that needs you
    def card(rows, cursor=None, which="ordinary", pane="%2", **facts):
        c = v.picture(with_(which, pane, **facts), 34, rows, "overview", "dark", "lively", 4, cursor)
        y0, y1 = next((y0, y1) for y0, y1, what in c.spans if what == pane)
        return c.level, grid_of(c.lines())[y0:y1], c.text()
    request = lambda grid: [text.strip() for row, text in zip(grid, words_of(grid)) if any("i" in cell[3] for cell in row)]
    rest = lambda grid: [text for row, text in zip(grid, words_of(grid)) if not any("i" in cell[3] for cell in row)]
    for which, pane, high, low in (("ordinary", "%2", 47, next(rows for rows in range(46, 10, -1) if card(rows)[0] == 5)), ("busy", "%6", 120, 47)):
        full, tight = card(high, None, which, pane), card(low, None, which, pane)
        w.same(f"a card of one that needs you has the same rows when everything else has given way as far as it goes, except its request: {which}",
               (full[0], tight[0], rest(tight[1]) == rest(full[1]), len(rest(full[1])) >= 5, len(request(full[1])), request(tight[1]) == request(full[1]) or len(request(tight[1])) == 1 and request(tight[1])[0].endswith("…”")),
               (0, 5, True, True, 2, True))
    _, on, text = card(47, "%2", did=["Read the retry code", "Add the counter"], step="Write the test", branch="retry-fix")
    w.same("with the keyboard on it, a bar in the bright text colour stands at its left on every row, and the card keeps its tint",
           ({(row[0][0], row[0][1]) for row in on}, {row[20][2] for row in on[1:-1]}), ({("▌", "#cdd6f4")}, {"#433e4a"}))
    under = [line for line in words_of(on) if re.search(r"^▌ ?(It did|Open|Branch) ", line)]
    w.same("under its request stand what it did, what is open and its branch", [re.search(r"^▌ ?(It did|Open|Branch) ", line)[1] for line in under], ["It did", "Open", "Branch"])
    w.record("Read the retry code" in " ".join(words_of(on)) and "Write the test" in " ".join(words_of(on)) and "retry-fix" in " ".join(words_of(on)), "with what is stored about them", "\n".join(words_of(on)))
    w.same("and the foot offers no key that would put it away", [line.strip() for line in text[-2:]], ["n next who needs you", "f whole window"])
    w.same("while on a row of finished work it does", [line.strip() for line in card(47, "%4")[2][-2:]], ["n next who needs you  d changes", "x checked  f whole window"])

    # long things
    path = "src/payments/webhooks/retry_policy_tables.py"
    long_ = with_("ordinary", "%2", why=f"Allow the edit to {path}?")
    claude(long_, "%1")["steps"], claude(long_, "%6")["steps"] = [3, 8], [7, 20]
    text = draw(long_, "--size", "34x47", "--text")
    asked = "".join(line[11:].strip() for line in text[4:9])
    w.record(len(path) >= 40 and path + "?" in asked and "…" not in asked and all(len(line) <= 34 for line in text), "a path of 40 letters in a question is broken over lines and is all there", "\n".join(text[:12]))
    listed = draw(long_, "--size", "34x47", "--view", "list", "--text")
    steps = {count: next(line for line in listed if f"of {count}" in line) for count in (8, 20)}
    w.same("8 steps take a cell each, and 20 only their number, so both stay inside 34 columns", ([sum(line.count(sign) for sign in "━─") for line in steps.values()], [len(line) <= 34 for line in listed if line] == [True] * len([line for line in listed if line]),
                                                                                           any("3 of 8 done" in line for line in text), any("7 of 20 done" in line for line in text)), ([8, 0], True, True, True))
    wide_ = []
    for done, total in ((3, 7), (3, 8), (5, 16), (5, 17)):
        claude(long_, "%1")["steps"] = [done, total]
        line = next(line for line in draw(long_, "--size", "60x47", "--view", "list", "--text") if f"{done} of {total}" in line)
        wide_.append(sum(line.count(sign) for sign in "━─"))
    w.same("where there is room, 7 steps take two cells each, 8 to 16 one each, and 17 only their number", wide_, [14, 8, 16, 0])
    for label, facts, view in (("a name", {"name": "x" * 1500}, "overview"), ("a request", {"task": "y" * 1500}, "list"), ("a question", {"why": "z" * 1500}, "overview"),
                               ("a command", {"command": "c" * 1500}, "list"), ("a last answer", {"said": "s" * 1500, "doing": "d" * 1500}, "wide")):
        took = []
        for n in range(5):
            data = with_("busy", "%2", **{key: str(n) + value for key, value in facts.items()})
            started = time.perf_counter()
            v.picture(data, 163 if view == "wide" else 34, 47, view).lines()
            took.append(time.perf_counter() - started)
        w.record(statistics.median(took) < 0.1, f"{label} of 1500 letters without a space is laid out in {statistics.median(took) * 1000:.0f} ms", str(took))
    took = []
    for n in range(5):
        data = kept("busy")
        data["store"]["notes"][0]["text"] = data["store"]["left"][0]["text"] = data["store"]["work"][0]["title"] = str(n) + "n" * 1500
        started = time.perf_counter()
        v.picture(data, 34, 47, "foryou").lines(), v.picture(data, 34, 47, "overview").lines()
        took.append(time.perf_counter() - started)
    w.record(statistics.median(took) < 0.1, f"a note, a thing left for you and a title of 1500 letters are laid out in {statistics.median(took) * 1000:.0f} ms", str(took))
    signs = "a\x1b[2J\x07b\u202ec\r\nd\u200be\x9b31mf\x00"
    nasty = with_("ordinary", "%2", name=signs, why=signs, task=signs, command=signs, said=signs, branch=signs, doing=signs, window=signs, session=signs)
    nasty["store"]["notes"][0]["text"] = nasty["store"]["left"][0]["text"] = nasty["store"]["work"][0]["title"] = signs
    out = "\n".join(line for view in ("overview", "list", "foryou") for line in draw(nasty, "--size", "34x47", "--view", view, "--cursor", "%2") + draw(nasty, "--bar", "--size", "120x1"))
    w.record("[2J" in out and "Update not complete" not in out and not re.search("[\x00-\x09\x0b-\x1a\x1c-\x1f\x7f-\x9f\u202e\u200b]|\x1b(?!\\[[0-9;]*m)", out),
             "signs that would change your screen reach the terminal from no text of a Claude", repr(out[:600]))
    odd = with_("ordinary", "%2", name=["x"], why={"a": 1}, task=7, command=None, steps="many", changed="few", asks="one", did="this", quiet="long", until=[], since="then")
    odd["store"]["notes"][0].update(text=None, due=5)
    odd["usage"], odd["away"], odd["flourish"] = {"5h": "full", "week": [None, "soon"]}, "long", {"%2": "stand"}
    text = [line for view in ("overview", "list", "foryou") for line in draw(odd, "--size", "34x47", "--view", view, "--text")] + draw(odd, "--view", "wide", "--size", "163x47", "--text")
    w.record("Update not complete" not in " ".join(text) and sum("checkout-tests" in line for line in text) >= 3 and sum("signup-form" in line for line in text) >= 3,
             "a fact of another shape costs only that fact: everything else is drawn", "\n".join(text[:50]))

    # the looks
    every = moment(["needs", "done", "paused", "work", "turn", "idle"], here=3)
    every["agents"][2].update(state="work", stored="work", paused=True, waits=True, until=every["now"] + 3600, why="usage limit")
    every.update(zone=0, keyboard=True)
    plain_, none = ("\n".join(line for data, options in ((every, ("--size", "34x60")), (kept("busy"), ("--size", "34x47", "--view", "list")), (kept("limit"), ("--view", "wide", "--size", "163x47")))
                               for line in draw(data, *options, "--theme", theme)) for theme in ("plain", "none"))
    w.record("38;2" not in plain_ and "48;2" not in plain_ and re.search(r"\x1b\[[0-9;]*\b3[1-7]\b", plain_), "the plain look uses the terminal's own colours and no 24-bit colour", repr(plain_[:300]))
    used = {int(code or 0) for codes in re.findall(r"\x1b\[([0-9;]*)m", none) for code in codes.split(";")}
    w.same("without colour there is no colour code at all, only bold, italic, underline and reverse, and every status is still there as a word",
           (sorted(used - {0, 1, 3, 4, 7}), [word for word in v.WORDS.values() if word not in plain(none)]), ([], []))
    blue = {}
    for theme, colour in (("dark", "#89b4fa"), ("light", "#1c5ee1"), ("plain", "blue")):
        for view, size in (("overview", "34x47"), ("list", "34x47"), ("foryou", "34x47"), ("wide", "163x47")):
            for row in grid_of(draw(kept("busy"), "--view", view, "--size", size, "--theme", theme)):
                blue.setdefault(theme, set()).update(re.findall(r"\S+", "".join(sign if fg == colour else " " for sign, fg, _, _ in row)))
    w.same("in every look, blue is the word here and nothing else", blue, {"dark": {"here"}, "light": {"here"}, "plain": {"here"}})
    for theme in ("dark", "light", "plain", "none"):
        rows = [row for row in grid_of(draw(kept("ordinary"), "--size", "34x47", "--theme", theme)) if "“" in "".join(c[0] for c in row) or "”" in "".join(c[0] for c in row)]
        slanted = {("i" in on) for row in rows for sign, _, _, on in row[1:] if sign.strip()}           # not the first cell: a mark beside a card stands there
        w.same(f"what you asked is written in italics, in quotes: {theme}", (len(rows) >= 8, slanted), (True, {True}))
    for theme, want in (("plain", {"bu"}), ("none", {"bu"}), ("dark", {"b"})):
        top = grid_of(draw(kept("ordinary"), "--size", "34x47", "--view", "list", "--theme", theme))[0]
        at = "".join(c[0] for c in top).index("List")
        w.same(f"the open view is {'bold and underlined, the others are not' if 'u' in ''.join(want) else 'a label, not underlined'}: {theme}",
               ({on for _, _, _, on in top[at:at + 4]}, any("u" in on for _, _, _, on in top[:at] + top[at + 4:])), (want, False))

    # the bar as tmux wants it
    for theme in ("dark", "light", "plain", "none"):
        for view in ("overview", "list", "foryou"):
            form = v.bar_tmux(nasty, view, theme)
            words = re.sub(r"#\[[^\]]*\]", "", form)
            ranges = re.findall(r"#\[range=user\|(\w+)\]((?:(?!#\[range|#\[norange).)*)#\[norange\]", form)
            cells_ = v.bar(nasty, 163, view, theme)
            w.same(f"the bar for tmux has the words of the drawn bar without date and clock, and every view name is a place to click that ends: {theme}, {view}",
                   (words.rstrip(), [(name, re.sub(r"#\[[^\]]*\]", "", inside).strip("\ue0b6\ue0b4 ").split(" ")[0]) for name, inside in ranges], form.count("#[range="), form.endswith("#[norange]#[default]")),
                   (cells_.text()[0][:cells_.text()[0].index("Tue 12 Jan")].rstrip(), [("overview", "Overview"), ("list", "List"), ("foryou", "For")], 3, True))
    form = v.bar_tmux(kept("busy"), "list", "dark") + v.bar_tmux(kept("busy"), "list", "plain") + v.bar_tmux(kept("busy"), "list", "none")
    w.same("its open view is bold in every look and underlined where no label can be drawn, and without colour it names none",
           (re.findall(r"#\[([^\]]*)\]List", form), sorted(set(re.findall(r"(?:fg|bg)=([^,\]]+)", v.bar_tmux(kept("busy"), "list", "none"))))),
           (["fg=#cdd6f4,bg=#45475a,none,bold", "fg=default,bg=default,none,bold,underscore", "fg=default,bg=default,none,bold,underscore"], ["default"]))
    w.record("#" not in re.sub(r"#\[[^\]]*\]", "", form) and "\x1b" not in form, "and nothing in it but its own switches would be read by tmux as one", form)

    # movement
    here = lambda data, *options: draw_here(v, data, *options)          # the program itself is started for the stored pictures and where it matters

    def frames(data, *options, count=8, first=0):
        return [grid_of(here(data, *options, "--frame", str(k))) for k in range(first, first + count)]

    def once(kind, pane, count, **facts):
        out = []
        for k in range(1, count + 1):
            data = with_("ordinary", pane, **facts)
            data["flourish"] = {pane: [kind, k]}
            out.append(here(data, "--size", "34x47", "--frame", "2"))
        return [out.index(one) for one in out]
    w.same("standing up: it leaves the desk, rises, and waves three times before it stands still", once("stand", "%2", 10), [0, 1, 2, 3, 2, 3, 2, 3, 2, 2])
    finish = lambda: once("finish", "%4", 6)
    w.same("finishing: it stands up, cheers for two frames and then holds out its work", finish(), [0, 1, 2, 2, 4, 4])
    kinds = {}
    for kind in ("read", "edit", "test", "think"):
        moving = frames(with_("one", "%1", work=kind), "--view", "wide", "--size", "100x30")
        kinds[kind] = [words_of(grid) for grid in moving]
    w.same("on the whole window, each kind of work moves in its own way through 8 frames, and reading is not editing",
           ([len({"\n".join(one) for one in kinds[kind]}) > 1 for kind in kinds], len({"\n".join("\n".join(one) for one in kinds[kind]) for kind in kinds})), ([True] * 4, 4))
    w.same("with the movement switched off, 8 frames are the same picture", len({"\n".join(here(with_("one", "%1", work="test"), "--view", "wide", "--size", "100x30", "--motion", "still", "--frame", str(k))) for k in range(8)}), 1)
    for label, data, options, columns in (("in the sidebar", with_("ordinary", "%6", quiet=900), ("--size", "34x47"), range(1, 10)),
                                          ("with calm on the whole window", kept("busy"), ("--view", "wide", "--size", "163x47", "--motion", "calm"), None)):
        c = v.picture(data, 163 if columns is None else 34, 47, "overview", "dark", "calm")
        working = {a["target"]: (a["quiet"] or 0) for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"] if a["status"] == "work"}
        rows_of = {what: (range(y0, y1), next((range(x0, x1) for _, x0, x1, desk in c.spots if desk == "desk-" + what), columns)) for y0, y1, what in c.spans if what in working}
        moving, changed = frames(data, *options), {}
        for a, b in zip(moving, moving[1:] + moving[:1]):
            for y, (one, two) in enumerate(zip(a, b)):
                for x, (cell, other) in enumerate(zip(one, two)):
                    if cell != other:
                        owner = next((what for what, (rows, across) in rows_of.items() if y in rows and x in across), None)
                        changed.setdefault(owner, set()).add((x, y))
        quiet = [pane for pane, seconds in working.items() if seconds]
        w.record(changed and None not in changed and not set(quiet) & set(changed) and quiet and all(len(places) <= 4 for places in changed.values()),
                 f"{label}, frames differ only in a few cells of the screens of working figures, and one that has gone quiet does not move", str({k: sorted(val)[:8] for k, val in changed.items()}))
    for name, options in (("quiet", ("--size", "34x47")), ("quiet", ("--view", "wide", "--size", "163x47")), ("limit", ("--size", "34x47"))):
        w.same(f"with nobody at work all frames are the same picture: {name} {options[-1]}", len({"\n".join(here(kept(name), *options, "--frame", str(k))) for k in range(8)}), 1)

    # the whole window
    def desks(cols, name="busy", rows=47):
        c = v.picture(kept(name), cols, rows, "overview", "dark", "lively", 4)
        found = [(y, x1 - x0) for y, x0, x1, what in c.spots if what.startswith("desk-")]
        return max((sum(1 for y, _ in found if y == row) for row, _ in found), default=0), min((width for _, width in found), default=0), c.text()
    w.same("the whole window has 3 desks in a row from 142 columns, and 2 at 141 and at 110", [desks(cols)[0] for cols in (163, 142, 141, 110)], [3, 3, 2, 2])
    lined = {theme: sum(any(sign == "│" and fg != bg for sign, fg, bg, _ in row) for row in grid_of(draw(kept("ordinary"), "--view", "wide", "--size", "163x47", "--theme", theme))) for theme in ("dark", "plain")}
    w.record(min(lined.values()) > 30 and "│" in "".join(draw(kept("ordinary"), "--view", "wide", "--size", "163x47", "--theme", "none", "--text")), "a line stands between the desks and the list at their right, also in a look without areas", str(lined))
    w.same("the list at its right is there from 110 columns", ["To check" in "\n".join(desks(cols)[2]) for cols in (109, 110)], [False, True])
    narrow = desks(100, "ordinary", 40)[2]
    w.record("n next who needs you" in narrow[-1] and "5 hours 15%" in narrow[-2] and "week 33%" in narrow[-2], "at 100 columns usage stands on the row above the keys", "\n".join(narrow[-8:]))
    w.same("and no desk is ever narrower than 30 columns", [cols for cols in range(90, 241) for name in ("busy", "one") if desks(cols, name)[1] < 30], [])

    spilled = []
    for cols in (100, 110, 120, 142, 163):
        c = v.picture(kept("busy"), cols, 47, "overview", "dark", "lively", 4)
        text = c.text()
        for y, x0, x1, what in c.spots:
            rows = next((range(y0, y1) for y0, y1, desk in c.spans if "desk-" + desk == what), ())
            spilled += [(cols, what, row) for row in rows if text[row][x1:x1 + 2].strip()]
    w.same("nothing of a desk is written beside it, also where desks are only 30 columns wide", spilled, [])
    c = v.picture(with_("busy", "%6", why="Should the form block a wrong address, or " * 12 + "only warn?"), 163, 47, "overview", "dark", "lively", 4)
    y0, y1 = next((y0, y1) for y0, y1, what in c.spans if what == "%6")
    x0, x1 = next((x0, x1) for _, x0, x1, what in c.spots if what == "desk-%6")
    desk = [line[x0:x1].rstrip() for line in c.text()[y0:y1] if line[x0:x1].strip()]
    w.record(desk[-2].endswith("…") and set(desk[-1]) == {"▀"} and sum("Should the form" in line for line in desk) >= 2, "a question that is longer than its desk ends with a sign that says so", "\n".join(desk))

    more_pictures(w, v, load_program(w, "claude_sidebar_pictures"), draw, kept, claude, with_, grid_of)
    same = [(view, options) for view, options in (("overview", ("--cursor", "%6", "--frame", "3")), ("list", ("--theme", "plain")), ("foryou", ("--theme", "light")), ("wide", ("--size", "163x47", "--motion", "calm")))
            if draw(kept("busy"), "--view", view, *options) != here(kept("busy"), "--view", view, *options)]
    w.same("what is drawn without starting the program is what the program prints", same, [])

    # rules of the statuses and of "For you"
    w.session("alpha", "home", "one")
    one = w.inner("display", "-p", "-t", "alpha:one", "#{pane_id}")
    marks = {"a sign with a warning form": "wait ⚠️ here", "a number in a key": "step 1️⃣ done", "a hand with a skin tone": "fine 👍🏽 so", "a sound mark on a letter": "か\u3099き", "an accent that is its own sign": "cafe\u0301 au lait",
             "signs of two cells": "検索の速さ", "a sign made of two": "a 👩\u200d💻 b", "two flags that touch": "🇯🇵🇩🇪 shop", "three flags": "a🇯🇵🇩🇪🇫🇷b", "a flag after a sign of two cells": "検🇯🇵 x",
             "a flag after a hand": "👍🏽🇯🇵", "half a flag": "x🇯y"}
    at = {}
    for label, text in marks.items():
        (w.home / "signs.txt").write_text(v.said(text, 99), encoding="utf-8")
        w.inner("respawn-pane", "-k", "-t", one, f"cat {shlex.quote(str(w.home / 'signs.txt'))}; {SLEEP}")
        until(lambda: (w.inner("capture-pane", "-p", "-t", one) or "").strip())
        at[label] = (w.inner("display", "-p", "-t", one, "#{cursor_x}"), str(v.width(v.said(text, 99))))
    w.same("tmux puts its cursor where the file that draws thinks a text ends, also with signs that are made of several", {label: got for label, (got, want) in at.items() if got != want}, {})
    w.inner("respawn-pane", "-k", "-t", one, SLEEP)
    about = dict(session_id="33333333-cccc", transcript_path=str(w.home / "talk-pictures.jsonl"), cwd=str(w.home / "work"))
    w.fire(one, "UserPromptSubmit", prompt="Tidy the fixtures", **about)
    w.fire(one, "Stop", last_assistant_message="All fixtures are tidy.", **about)
    told = lambda ahead, then="None": json.loads(w.ask_program(f"json.dumps((lambda data, now: (m.facts(data, now), {then}, data)[2])(m.load(), time.time() + {ahead}))"))
    was = told(0)
    told(0, f"m.check_work(data, '{one}', now)")            # what x does on finished work
    text = ["\n".join(draw(dict(data, zone=0, keyboard=True, client="/dev/pts/9"), "--size", "34x40", "--text")) for data in (was, told(60), told(13 * 3600))]
    asleep = lambda picture: "z" in picture.split("\n")[2] and "z" in picture.split("\n")[3] and "▀" * 34 in picture         # the scene: a sleeper at its desk between a wall and a floor
    w.same("a moment made by the program from a finish, a check of it and thirteen hours draws everyone asleep, and not before",
           [[word for word in ("Finished", "Your turn", "Idle") if word in picture] + [asleep(picture)] for picture in text], [["Finished", False], ["Your turn", False], ["Idle", True]])
    again = with_("ordinary", "%4", state="work", status="work", stored="work", doing="editing files", said="", changed=[])
    again["store"]["work"][-1]["where"] = "working"
    text = draw(again, "--size", "34x47", "--text")
    block = text[next(i for i, line in enumerate(text) if line.startswith(" For you ─")):]
    block = block[:block.index("")]
    counted = sum(line.startswith((" ask", " check")) for line in block) + sum(int(n) for line in block for n in re.findall(r"(\d+) (?:more to check|notes?\b|of your own|waiting)", line))
    w.record(any("signup-form" in line for line in block[1:]) and any("working again" in line for line in block) and not any("to check below" in line for line in block),
             "work to check whose Claude works again is written out, with whose it is and that it works again", "\n".join(block))
    w.same("and what the block shows and counts adds up to the number on the tab", (counted, re.search(r"For you (\d+)", text[0])[1]), (8, "8"))
    for where, words in (("needs", "signup-form · asking you"), ("open", "signup-form · open"), ("away", "signup-form · put away")):
        again["store"]["work"][-1]["where"] = where
        claude(again, "%4").update(dict(state="needs", status="needs", stored="needs", why="Which one?") if where == "needs" else dict(status="unknown") if where == "open" else dict(away=True, state="done", status="done", stored="done"))
        text = " ".join(" ".join(draw(again, "--size", "40x47", "--view", "foryou", "--text")).split())
        w.record(words in text and "Needs you" not in text.replace("1 needs you", ""), f"work to check whose Claude is somewhere else says where in quiet words: {words}", text)

    # speed, half an update, the installer
    twelve = crowd(12)
    took = []
    for n in range(9):
        twelve["now"] += 1
        started = time.perf_counter()
        v.picture(twelve, 34, 47, "overview", "dark", "lively", n).lines()
        took.append(time.perf_counter() - started)
    w.record(statistics.median(took) < 0.05, f"12 Claudes in 47 rows are laid out and drawn in {statistics.median(took) * 1000:.1f} ms", str(took))
    half = w.home / "half-an-update"
    names = [a["name"] for a in twelve["agents"]]
    for case, change in (("without the file that draws", None), ("with one of another version", lambda text: text.replace("VIEWS = 1 ", "VIEWS = 2 ", 1)),
                         ("with one that fails when it is loaded", lambda text: "1 / 0\n" + text), ("with one that fails when it draws", lambda text: text + "\ndef picture(*args, **more):\n    raise KeyError('x')\n")):
        folder = half / case.replace(" ", "-")
        folder.mkdir(parents=True)
        shutil.copy2(w.program, folder / "claude-sidebar")
        if change:
            (folder / "claude-sidebar-views.py").write_text(change((Path(w.program).parent / "claude-sidebar-views.py").read_text()))
        text = draw(twelve, "--size", "34x47", "--text", program=folder / "claude-sidebar")
        w.record("Update not complete." in " ".join(text) and "Run the installer again." in " ".join(text) and all(any(name[:20] in line for line in text) for name in names) and len(text) == 47
                 and [line[1:11].strip() for line in text[4:16]] == sorted([WORDS_PLAIN.get(a["status"], "not known") for a in twelve["agents"]], key=lambda word: word != "Needs you"),
                 f"{case}, the list says that the update is not complete, and names every Claude with its status", "\n".join(text[:20]))
        w.same("and nothing is left behind beside the program", sorted(file.name for file in folder.iterdir()), ["claude-sidebar"] + ["claude-sidebar-views.py"] * bool(change))
    w.same("the installed one draws the same moment itself", "Update not complete." in " ".join(draw(twelve, "--size", "34x47", "--text")), False)
    empty = w.home / "homes/pictures-empty"
    empty.mkdir(parents=True)
    link_tmux_files(empty)
    said = subprocess.run([sys.executable, str(TOOL / "install.py"), "--dry-run"], env=dict(ENV, HOME=str(empty), SETUP_SYSTEM="Linux"), capture_output=True, text=True).stdout
    w.record("~/.local/bin/claude-sidebar-views.py" in said, "the installer's dry run in an empty home names the file that draws", said[:3000])
    w.record("def picture" not in said and "CREATURE" not in said, "and prints none of its text", said[:3000])
    made = sorted(str(f.relative_to(empty)) for f in empty.rglob("*") if f.is_file())          # Apple's own Python keeps a cache in the home folder
    w.same("and leaves no file in that home", [name for name in made if not name.startswith("Library/Caches/")], [])


GROUPS = {"hooks": (hooks, "map"), "map": (map_, "map"), "manage": (manage, "map"), "cards": (cards, "map"), "notify": (notify, "map"),
          "turns": (turns, "map"), "next": (next_, "map"), "outside": (outside, "map"), "size": (size_, "map"), "alive": (alive_, "map"),
          "names": (names, "map"), "poke": (poke, "map"), "leave": (leave, "map"), "tabs": (tabs, "map"), "rows": (rows_, "map"), "facts": (facts_, "map"), "limit": (limit_, "map"), "store": (store_, "map"), "change": (change, "map"),
          "frame": (frame, "urgent"), "ghostty": (ghostty, "urgent"), "install": (install, "map"), "pictures": (pictures, "map")}


def run_group(name):
    test, view = GROUPS[name]
    w = Window(name, view)
    try:
        test(w)
    except Exception as error:
        where = error.__traceback__
        while where.tb_next:
            where = where.tb_next
        w.record(False, f"the group stopped early in line {where.tb_lineno}: {type(error).__name__}: {error}")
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
    if sys.argv[1:] == ["--write-expected"]:
        sys.exit(write_expected())
    if sys.argv[1:2] == ["--sweep"]:                # started by the group pictures, as a program of its own so that it does not slow the other groups down
        loader = importlib.machinery.SourceFileLoader("claude_sidebar_views_swept", sys.argv[2])
        views_ = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(views_)
        sys.exit(print(json.dumps(sweep(views_, sys.argv[3]))))
    asked = sys.argv[1:] or list(GROUPS)
    if [name for name in asked if name not in GROUPS]:
        sys.exit(f"{__doc__}\nGroups: {', '.join(GROUPS)}")
    if not TMUX:
        sys.exit("These checks need tmux.")
    os.environ.pop("TMUX", None)
    sys.exit(main(asked) if os.environ.get("CST_INSIDE") else detached(asked))
