#!/usr/bin/env python3
"""Checks for the Claude sidebar. They need only Python 3.9 and tmux, on Linux or macOS.

  python3 run.py              run everything
  python3 run.py map install  run only these groups
  python3 run.py --write-expected   draw the pictures in expected/ again, on purpose: git diff then shows what changed on screen

Nothing of yours is touched: everything happens in a temporary home folder, on tmux
servers of its own. The sidebar is put there by the real installer, so that is tested too.
Claude and Ghostty are simulated: events are sent by hand and another tmux plays the terminal.
"""
import ast, base64, fcntl, importlib.machinery, importlib.util, json, os, platform, pty, pwd, random, re, select, shlex, shutil, signal, statistics, struct, subprocess, sys, tempfile, termios, threading, time
from concurrent.futures import ThreadPoolExecutor
from itertools import product, zip_longest
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent
PLACES = ["/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"]
TMUX = shutil.which("tmux") or shutil.which("tmux", path=os.pathsep.join(PLACES))
SLEEP = "exec sleep 600"
PRINTING = threading.Lock()
BLUE, PEACH, GREEN = "137;180;250", "250;179;135", "166;227;161"
RAISED, PICKED, OPEN = "49;50;68", "58;59;78", "69;71;90"            # behind the opened row of the Overview, the selected row of the other views, and the name of the open view
STATUSES = ("Needs you", "Finished", "Paused", "Your turn", "Working", "Idle", "status not known")
LEAD, HIDE = "\x01", "\x1b[115;6u"           # Ctrl-a, and what Ghostty sends for Ctrl+Shift+S
# Whether the installer sets up a Mac, decided as it decides. SETUP_SYSTEM=Darwin in front of the command tries a Mac's set-up on Linux.
MAC = (os.environ.get("SETUP_SYSTEM") or platform.system()) == "Darwin"


def private(text):
    """What a check prints, without the home folder of whoever runs it: a report is likely to be pasted somewhere."""
    try:
        home = pwd.getpwuid(os.getuid()).pw_dir.rstrip("/")
    except KeyError:
        return text
    return text.replace(home, "~") if home else text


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
    (home / "bin/ghostty").write_text("#!/bin/sh\necho 9.9.9\n")          # the installer asks both for their version, and yours are not started for a check
    for name in ("claude", "ghostty"):
        (home / "bin" / name).chmod(0o755)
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


def family(pids):
    """These processes and everything that they started, however far down, as numbers. Without ps only they themselves."""
    found, children = {int(pid) for pid in pids}, {}
    try:
        table = subprocess.run(["ps", "-A", "-o", "pid=", "-o", "ppid="], capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.TimeoutExpired):
        return found
    for line in table.splitlines():
        if len(line.split()) == 2:
            children.setdefault(int(line.split()[1]), []).append(int(line.split()[0]))
    look = list(found)
    while look:
        fresh = [pid for pid in children.get(look.pop(), ()) if pid not in found]
        found.update(fresh)
        look += fresh
    return found


class Window:
    """A simulated Ghostty window: your tmux ("inner"), the sidebar's frame, and the terminal itself ("term")."""

    def __init__(self, group, view="list"):
        self.group, self.lines, self.failed, self.passed = group, [], 0, 0
        self.names, self.started = {"inner": group + "-inner", "frame": group + "-frame", "term": group + "-term"}, set()
        self.env = dict(ENV, CLAUDE_SIDEBAR_SERVER=self.names["inner"], CLAUDE_SIDEBAR_OUTER=self.names["frame"], CLAUDE_SIDEBAR_VIEW=view)
        self.home, self.program = Path(ENV["HOME"]), ENV["HOME"] + "/.local/bin/claude-sidebar"
        self.conf = self.home / ".tmux.conf"        # your tmux settings. A group can put a file of its own here before its first session

    def tmux(self, server, *args):
        self.started.add(self.names[server])
        done = subprocess.run([TMUX, "-u", "-L", self.names[server], *map(str, args)], env=self.env, capture_output=True, text=True, timeout=15)
        return done.stdout.rstrip("\n") if done.returncode == 0 else None

    def inner(self, *args): return self.tmux("inner", *args)
    def frame(self, *args): return self.tmux("frame", *args)
    def term(self, *args): return self.tmux("term", *args)

    def close(self, wait=16):
        """Stop every server that was asked for anything, also one whose name a group has put another in the place of. And wait for what ran in
        them: a list stores something when it ends, and would make its folder again after that was removed. The process of a pane is often
        only the shell around the program, which ends at once, so everything that those started is waited for too. A list has 13 seconds
        for its last steps before it is ended by force."""
        ran = set()
        for server in sorted(self.started):
            try:
                ran |= family(subprocess.run([TMUX, "-L", server, "list-panes", "-a", "-F", "#{pane_pid}"], env=self.env, capture_output=True, text=True, timeout=15).stdout.split())
                subprocess.run([TMUX, "-L", server, "kill-server"], env=self.env, capture_output=True, timeout=15)
            except subprocess.TimeoutExpired:
                pass                        # the others have to go all the same
        until(lambda: not any(map(alive, ran)), wait)
        left = sorted(pid for pid in ran if alive(pid))
        self.record(not left, "what ran in the terminals of this group ended with them",
                    subprocess.run(["ps", "-o", "pid=", "-o", "args=", "-p", ",".join(map(str, left))], capture_output=True, text=True).stdout.strip()[:2000] if left else "")

    # ---- set up

    def session(self, name, *tabs, run=SLEEP, folder=None):
        """A session with these tabs. The first one on a server also loads the installed tmux.conf."""
        first = ["-f", self.conf] if self.inner("list-sessions") is None else []
        self.inner(*first, "new-session", "-d", "-s", name, "-n", tabs[0], "-x", 120, "-y", 40, "-c", folder or self.home, run)
        for tab in tabs[1:]:
            self.inner("new-window", "-d", "-t", name + ":", "-n", tab, run)

    def claude(self, pane, state, title=None, ago=0, why="", task="", said="", seen=False, command="", **more):
        """A stand-in for a Claude with this status. More are other facts that a hook keeps on the pane: sid, kind, paused, until and so on.
        A finished one has a conversation: without one, the list takes it for one of the version before this one."""
        since = int(time.time()) - ago
        values = {"why": why, "task": task, "said": said, "pid": os.getpid(), "since": since, "seen": since if seen else "", "sid": f"talk-{pane}" if state == "done" else "",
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

    def open(self, at=None, word="Overview", wait=9, **size):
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
        rows = self.screen().splitlines()
        rows[:1] = [re.sub(r"(\w+ +\d+ \w+ +)?\d\d:\d\d$", "", row.rstrip()) for row in rows[:1]]          # the clock in the bar moves by itself
        return "\n".join(line.split("│")[0] for line in rows)

    def coloured(self, text, colour):
        """Whether the sidebar has this text on this background."""
        return any(text in "".join(sign for sign, codes in row if f"48;2;{colour}" in codes) for row in self.rows())

    def rows(self):
        """The sidebar as signs with the two colours of each, as the codes for them."""
        code = lambda which, colour: f"{which};2;" + ";".join(str(int(colour[i:i + 2], 16)) for i in (1, 3, 5)) if colour[:1] == "#" else ""
        rows = [[]]
        for sign, fg, bg, _ in cells(self.screen(True)):       # all rows together: tmux sends a colour only where it changes, also from one row to the next
            if sign == "\n":
                rows.append([])
            else:
                rows[-1].append((sign, code(38, fg) + " " + code(48, bg)))
        return [row[:next((i for i, (sign, _) in enumerate(row) if sign == "│"), None)] for row in rows]

    def view(self):
        """The name of the open view: the one on a label, in the first row."""
        return "".join(sign for sign, codes in (self.rows() or [[]])[0] if f"48;2;{OPEN}" in codes).strip().rstrip("0123456789 ")

    def selected(self):
        """The rows that the keyboard is on: on a lighter band, or with the bright bar on the band of one that needs you."""
        band = RAISED if self.view() == "Overview" else PICKED
        found = ["".join(sign for sign, _ in row) for row in self.rows() if row and (row[0][0] == "▌" or f"48;2;{band}" in row[0][1] and row[0][0] not in "▄▀")]
        return "\n".join(found)

    def flat(self):
        """The words of the sidebar in one line, to look for a text that continues on the next row."""
        return " ".join(re.sub("[▀-▟]", " ", self.left()).split())

    def shows(self, word):
        return bool(re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", self.left()))

    def edges(self):
        """The lines that say what is out of sight, when the list is longer than the window."""
        return [line.strip() for line in re.findall(r"^ [↑↓] .*", self.left(), re.M)]

    def here(self, tab):
        """Whether the row with this text is the one that says "here", in blue."""
        found = [row for row in self.rows() if "here" in "".join(sign for sign, codes in row if f"38;2;{BLUE}" in codes)]
        return len(found) == 1 and tab in "".join(sign for sign, _ in found[0])

    def word_line(self, tab):
        """The line with the status of this tab: in the List the one under its name, in the Overview the one of its name or the one above."""
        lines = self.left().split("\n")
        at = next((i for i, line in enumerate(lines) if i and re.search(r"(?<![\w-])" + re.escape(tab) + r"(?![\w-])", line)), None)
        near = [] if at is None else lines[at + 1:at + 4] if re.match(r"^[ ▎▌]\d", lines[at]) else [lines[at][:11], lines[at - 1]]
        return next((line for line in near if any(word in line for word in STATUSES)), "")

    def word(self, tab):
        """The status that is said about this tab."""
        line = self.word_line(tab)
        return next((word for word in STATUSES if word in line), "")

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

    def keyboard(self, wait=9):
        """Move the keyboard to the sidebar, and wait until it is really there, on a row, before typing on."""
        self.type(LEAD)
        self.type("a")
        self.wait_for("the keyboard in the sidebar", lambda: self.in_sidebar() and self.selected(), wait)

    def back(self, wait=9):
        self.type("\x1b")
        self.wait_for("the keyboard in tmux, and a sidebar without a selected row",
                      lambda: not self.in_sidebar() and not self.selected(), wait)      # the list is drawn without the keyboard too, because the next step reads it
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
        self.type("X")
        until(lambda: "Close " in self.left())

    # ---- report

    def record(self, good, label, detail=""):
        self.passed, self.failed = self.passed + bool(good), self.failed + (not good)
        self.lines.append(("ok    " if good else "FAIL  ") + label)
        if not good:
            self.lines.append("      " + private(str(detail) if detail else "\n      ".join(line for line in self.screen().splitlines() if line.strip())[:4000]))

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


def pose_of(v, picture, name, poses):
    """Which of these poses the figure beside this name has in a picture of the Overview, or nothing."""
    rows = picture.split("\n")
    at = next((i for i, row in enumerate(rows) if row[11:].startswith(name)), None)
    for pose in poses if at else ():
        c = v.Screen(12, 6)
        high = v.figure(c, 1, 0, "work" if pose == "desk" else pose, colour="c_done", screen=False)
        if [row[1:10].ljust(9) for row in rows[at - 1:at - 1 + high]] == [row[1:10].ljust(9) for row in c.text()[:high]]:
            return pose
    return None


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
    # the three kinds that a real finish has carried at once
    monitor = {"description": "Watch the log", "id": "b1", "status": "running", "type": "monitor"}
    workflow = {"description": "Build in steps", "id": "w1", "status": "running", "type": "workflow", "name": "build"}
    shell = {"description": "Dev server", "id": "b2", "status": "running", "type": "shell", "command": "npm run dev"}
    after("a finish with a monitor, a workflow and a shell goes on as Working for the workflow alone", "work|1 still running in background", "Stop", background_tasks=[monitor, workflow, shell])
    after("and is finished when only the monitor and the shell are left", "done|2 still running in shell", "Stop", background_tasks=[monitor, shell])
    after("an API error needs you", "needs|stopped: rate limit", "StopFailure", error="rate_limit")
    after("stopping it yourself", "done|you stopped it", "Interrupt", source="user", reason="stop")
    after("compaction changes nothing", "done|you stopped it", "SessionStart", source="compact")

    # a helper has a session of its own to start, to be asked something and to end. None of that is about the Claude in the pane
    everything = lambda: (w.inner("show", "-p", "-t", one), w.kept(one), [json.loads(file.read_text()) for file in w.home.glob(f".local/state/claude-sidebar/{w.names['inner']}-*/for-you.json")])

    def at_rest():
        """What a request and a finish start in the background has been written: the note of what the files are like, and the size of the
        change. A fixed wait was too short on a slow computer, and then everything that was compared afterwards differed."""
        try:
            busy = subprocess.run(["pgrep", "-f", f"{w.home}.*claude-sidebar (base|size) "], capture_output=True).returncode == 0
        except OSError:
            busy = False                    # no pgrep: then the note alone says it
        return not busy and "asked" not in ((w.kept(one) or {}).get("base") or {})

    for status, name, more in (("Working", "UserPromptSubmit", {"prompt": "Mend the export"}), ("Finished", "Stop", {"last_assistant_message": "The export is mended"})):
        fire(one, None, name, session_id="talk", cwd=str(w.home), **more)
        until(at_rest, 30)
        time.sleep(0.3)
        before, changed = everything(), []
        for name, more in (("SessionStart", {"source": "startup"}), ("SessionStart", {"source": "compact"}), ("UserPromptSubmit", {"prompt": "Look for the callers"}), ("Stop", {"last_assistant_message": "Seven callers"}),
                           ("StopFailure", {"error": "rate_limit", "last_assistant_message": "You've hit your session limit · resets 3pm"}), ("Interrupt", {"source": "user"}), ("SessionEnd", {"reason": "other"})):
            out = fire(one, None, name, session_id="talk", cwd="/srv/elsewhere", agent_id="sub1", **more).stdout
            changed += [name] * (everything() != before or bool(out))
        w.same(f"the start, the requests and the end of a helper leave a {status} Claude as it was, with its request, answer and folder", changed, [])
    after("but a helper that asks for permission needs you", "needs|Allow this command?", "PermissionRequest", tool_name="Bash", tool_input={"command": "ls"}, session_id="talk", agent_id="sub1")
    after("and is at work again with its next tool", "work|", "PostToolBatch", session_id="talk", agent_id="sub1")
    after("stopping it yourself again", "done|you stopped it", "Interrupt", source="user", reason="stop", session_id="talk")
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
    """The List, and the mouse."""
    w.session("client-app", "dev", "cmd")
    w.session("writing", "main", "ai-notes")
    w.session("remote", "zsh")
    w.inner("split-window", "-t", "writing:main", SLEEP)
    w.claude("writing:main.1", "done", "Blog outline", 3700)
    w.claude("writing:main.2", "work", "Website tracker page", 5)
    w.claude("writing:ai-notes.1", "done", "Research notes", 2400)
    w.inner("resize-pane", "-Z", "-t", "writing:main.1")
    w.open("client-app", rows=50)
    want = ["client-app", "1 dev", "2 cmd", "remote", "1 zsh", "writing", "1 Blog outline", "1 Website tracker", "2 ai-notes"]
    order = lambda: re.findall("|".join(want), w.left())
    zoomed = lambda: w.at() + " " + w.inner("list-clients", "-F", "#{window_zoomed_flag}")
    w.check("the List has every session, its tabs and the Claudes in them, in their own order", lambda: order() == want)
    w.claude("writing:main.2", "needs", ago=130, why="Allow the edit to site/tracker.py?", kind="permission")
    w.check("a Claude that needs you shows its whole question there", lambda: "Allow the edit to site/tracker.py?" in w.flat() and w.word("1 Website") == "Needs you")
    w.check("nothing moves when a status changes", lambda: order() == want)
    w.click("Website tracker")
    w.check("clicking a Claude opens its exact pane, still zoomed", lambda: zoomed() == "writing:main.2 1")
    w.click("2 ai-notes")
    w.check("clicking a tab opens it", lambda: zoomed() == "writing:ai-notes.1 0")
    w.click("2 cmd")
    w.check("clicking a tab without Claude opens it", lambda: zoomed() == "client-app:cmd.1 0")
    w.check("the tab you are in says here in blue, and no other does", lambda: w.here("2 cmd") and len(re.findall(r"\bhere\b", w.left())) == 1)
    w.check("the keyboard is back in tmux", lambda: not w.in_sidebar())
    w.click("Overview")
    w.check("a click on Overview opens it", lambda: w.view() == "Overview" and "For you ───" in w.left())
    w.click("Overview")
    time.sleep(0.6)
    w.record(w.view() == "Overview" and not w.in_sidebar(), "a click on the view that is open changes nothing")
    w.click("Website tracker")
    w.check("in the Overview too, a click on a Claude opens it", lambda: w.at() == "writing:main.2")
    w.click("For you")
    w.check("a click on For you shows what waits for you", lambda: w.view() == "For you" and "To check ──" in w.left() and "1 needs you Website tracker page" in w.flat())
    w.click("Website tracker")
    w.check("and a click there on who needs you opens it", lambda: w.at() == "writing:main.2")
    w.click("List")
    w.check("a click on List returns to the List", lambda: w.view() == "List" and "2 cmd" in w.left())
    w.click("1 zsh")
    until(lambda: w.at() == "remote:zsh.1")
    w.click("next who needs")
    w.check("a click on a key at the bottom does what the key does: to who needs you", lambda: w.at() == "writing:main.2")
    w.click("next view")
    w.check("and to the next view", lambda: w.view() == "For you" and not w.in_sidebar())
    w.click("List")
    until(lambda: w.view() == "List")
    w.click("keys to this")
    w.check("a click on the line that names the key to this list brings the keyboard", lambda: w.in_sidebar() and w.selected())
    w.back()
    w.click("1 zsh")
    until(lambda: w.at() == "remote:zsh.1")
    w.term("resize-window", "-t", "term", "-x", 160, "-y", 14)
    edge = lambda arrow: next((line for line in w.edges() if line.startswith(arrow)), "")
    w.check("a short window says who is out of sight below, who needs you first", lambda: edge("↓").startswith("↓ 1 needs you"))
    w.check("and where you are stays in sight", lambda: w.here("1 zsh"))
    w.inner("switch-client", "-c", w.client(), "-t", "client-app:dev")
    w.check("when you go to a tab that is out of sight, the list scrolls to show it", lambda: w.here("1 dev"))
    screens = [w.left()]

    def wheel(button):
        w.type(f"\x1b[<{button};8;4M")
        until(lambda: w.left() != screens[-1], 0.6)
        time.sleep(0.1)
        screens.append(w.left())
    for _ in range(12):
        wheel(65)
    down = [a != b for a, b in zip(screens, screens[1:])]
    for _ in range(sum(down)):
        wheel(64)
    w.record("2 ai-notes" in screens[12] and "↓" not in screens[12], "the wheel reaches the last row", screens[12])
    w.record("↑" in screens[12] and "Overview" in screens[12].split("\n")[0], "and then the first row says that there is more above, under the names of the views", screens[12])
    w.record(down == sorted(down, reverse=True) and sum(down) > 2, "every step of the wheel moves the list as long as there is more to see", str(down))
    w.same("and the same steps back end where you began", screens[-1], screens[0])
    for _ in range(12):
        w.type("\x1b[<65;8;4M")
    until(lambda: "2 ai-notes" in w.left())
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
    w.session("old", "archive")
    w.session("start", "home")
    w.inner("respawn-pane", "-k", "-c", w.home / "work/folder", "-t", "start:home", SLEEP)         # not the folder that the session was made in
    w.inner("split-window", "-t", "alpha:main", SLEEP)
    w.claude("alpha:main.1", "needs", "Website tracker", 130, "Which colour?", kind="question")
    w.claude("alpha:main.2", "work", "Other work", 5)
    w.claude("alpha:research.1", "done", "Research notes", 2400)
    w.claude("beta:dev.1", "done", "Beta task", 60)
    w.claude("old:archive.1", "idle", "Old chat")
    w.open("start")
    w.check("statuses are written out in words", lambda: all(word in w.left() for word in ("Needs you", "Working", "Finished", "Idle")))
    w.check("Needs you stands out with a filled label", lambda: w.coloured("Needs you", PEACH))
    w.check("under the list stands the key that brings the keyboard here, with your own tmux prefix", lambda: "Ctrl-a a  keys to this list" in w.left())
    w.keyboard()
    w.check("prefix, a moves the keyboard in, on whoever needs you", lambda: w.in_sidebar() and "Website tracker" in w.selected() and "Ctrl-a" not in w.left())
    w.type("\r")
    w.check("Enter opens it and returns the keyboard", lambda: w.at() == "alpha:main.1" and not w.in_sidebar())
    w.keyboard()
    w.type("\t")
    until(lambda: "1 dev" in w.selected())
    w.type("\x1b[B")
    w.check("Tab goes to the first tab of the next session, and the arrow keys to the next tab", lambda: "2 cmd" in w.selected())
    w.type("\x1b")
    w.check("Esc goes back without changing anything", lambda: w.at() == "alpha:main.1" and not w.in_sidebar() and not w.selected())
    w.check("a finished Claude you have not opened stays Finished", lambda: w.state("beta:dev.1") == "done")
    w.keyboard()
    w.go_to("1 dev")
    w.type("\r")
    w.check("opening it marks its answer as seen, and it is Finished until you check it", lambda: w.at() == "beta:dev.1" and w.option("beta:dev.1", "seen") == w.option("beta:dev.1", "since") and w.word("1 dev") == "Finished")
    panes = lambda: len(w.inner("list-panes", "-a").split("\n"))
    before = panes()
    w.keyboard()
    w.go_to("1 archive")
    w.ask_to_close()
    w.check("X asks before closing, and says that the conversation stays", lambda: "Close archive?" in w.left() and "Its conversation stays saved" in w.left() and w.has("old"))
    w.type("n")
    w.check("n keeps it", lambda: "Close archive" not in w.left() and w.has("old"))
    for key in ("j", "\r", "\x1b", " ", "X"):
        w.ask_to_close()
        w.type(key)
        until(lambda: "Close " not in w.left())
        if not w.in_sidebar():
            w.keyboard()
        w.go_to("1 archive")
    w.same("any key other than y closes nothing", panes(), before)
    w.ask_to_close()
    w.type("y")
    w.check("y closes that one and nothing else", lambda: not w.has("old") and panes() == before - 1)
    w.check("the keyboard stays in the sidebar for the next one", lambda: w.in_sidebar() and w.selected())
    w.go_to("1 Website tracker")
    w.ask_to_close()
    w.check("closing one that waits for you says that it still needs an answer", lambda: "It still needs an answer" in w.left())
    w.type("n")
    w.go_to("1 Other work")
    w.ask_to_close()
    w.check("closing one at work says that it is busy", lambda: "It is still busy" in w.left())
    w.type("y")
    w.check("closing one Claude leaves its neighbour in the same tab", lambda: w.inner("list-panes", "-t", "alpha:main", "-F", "#{pane_title}") == "✳ Website tracker")
    w.back()
    w.click("2 cmd", 2)
    w.check("right-click on a tab asks too", lambda: "Close cmd?" in w.left())
    w.click("n keep it")
    w.check("clicking keep it keeps it", lambda: "Close cmd" not in w.left() and "cmd" in w.tabs("beta") and not w.in_sidebar())
    w.click("2 cmd", 2)
    until(lambda: "Close cmd?" in w.left())
    w.click("y close it")
    w.check("clicking close it closes only that tab", lambda: w.tabs("beta") == ["dev"] and not w.in_sidebar())
    w.keyboard()
    w.go_to("1 dev")
    w.ask_to_close()
    w.type("y")
    w.check("closing the last tab of the session you are in moves you to another one first", lambda: not w.has("beta") and w.at() and w.frame("list-sessions"))
    w.back()
    w.inner("switch-client", "-c", w.client(), "-t", "start")
    until(lambda: w.at().startswith("start:"))
    w.keyboard()
    w.type("s")
    w.check("s asks for a session name", lambda: "New session name:" in w.screen())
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
    w.check("r asks for a new name for that tab, with the name it has", lambda: re.search("Rename tab: *tea, 50% #1", w.screen()))
    w.type(" ok\r")
    w.check("a name with a comma, % or # comes back whole when you rename it", lambda: w.tabs("fresh") == ["tea, 50% #1 ok"])
    w.type(HIDE)
    until(w.hidden)
    w.keyboard()
    w.check("the keyboard shortcut brings a hidden sidebar back", lambda: not w.hidden() and w.width() == 34 and w.in_sidebar())
    w.back()
    for name in ("alpha", "start"):
        w.inner("kill-session", "-t", "=" + name)
    until(lambda: "alpha" not in w.left())
    w.keyboard()
    w.type("X")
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
    w.check("typing claude-sidebar inside tmux opens the full view", lambda: w.view() == "List" and w.at().startswith("fresh:shell"))
    w.inner("send-keys", "-t", "fresh:shell", "clear; " + w.program, "Enter")
    w.check("typing it again just points to the sidebar", lambda: "already open on the left" in w.screen() and len(w.frame("list-sessions").split("\n")) == 1)

    # The tmux around the sidebar does not answer, as it was seen on a Mac in the demo: the key ends without an error, which tmux would
    # lay over your page, and says so in one line of your own tmux.
    server, yours = int(w.frame("display", "-p", "#{pid}")), w.inner("display", "-p", "#{socket_path},#{pid},#{session_id}").replace("$", "")
    tty = (w.inner("list-clients", "-F", "#{client_tty}") or "").split("\n")[0]
    w.session("late", "one", "two")
    w.claude("late:one.1", "idle", "One")
    w.claude("late:two.1", "needs", "Two", 5, "Which one?", kind="question")
    pane, start = w.inner("display", "-p", "-t", "late:one.1", "#{pane_id}"), lambda *args: subprocess.Popen([w.program, *args], env=dict(w.env, TMUX=yours), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    os.kill(server, signal.SIGSTOP)
    try:
        done = subprocess.run([w.program, "focus", tty], env=dict(w.env, TMUX=yours), capture_output=True, text=True, timeout=40)
        typed = [start(), start("reload"), start("go", pane)]                   # at the same time, because each waits five seconds or more
        typed = [(*one.communicate(timeout=40), one.returncode) for one in typed]
        went = [w.at()]
        next_ = start("next", tty)
        went.append((*next_.communicate(timeout=40), next_.returncode, w.at()))
    finally:
        os.kill(server, signal.SIGCONT)
    w.same("when the tmux around the sidebar does not answer, the key ends without an error and says so in one line of your tmux",
           (bool(tty), done.returncode, done.stdout, done.stderr, (w.inner("show-messages") or "").count(" message: The sidebar did not answer")), (True, 0, "", "", 1))        # it lists the commands too, with their words
    sentence = "The tmux around the sidebar did not answer within 5 seconds. Your tabs keep running. Try again in a moment.\n"
    w.same("then claude-sidebar and reload end with one sentence, and what is shown in your own tmux goes on without it: go, and the key to who is up next",
           (typed, went), ([("", sentence, 1), ("", sentence, 1), ("", "", 0)], ["late:one.1", ("", "", 0, "late:two.1")]))


def cards(w):
    """What the rows say, where you are, and reading an answer."""
    w.session("alpha", "home", "one", "two", "three", folder=w.home / "work/folder")
    w.session("beta", "dev")
    w.claude("alpha:one.1", "work", "Invoices", 200, task="tidy the invoice export")
    w.claude("alpha:two.1", "done", "The report", 900, said="The report is ready and has three open questions for you")
    w.claude("alpha:three.1", "done", "Newer answer", 100, said="Second answer")
    w.claude("beta:dev.1", "idle", "Quiet one")
    w.open("alpha")
    title = lambda: w.term("display", "-p", "-t", "term", "#{pane_title}")
    w.check("the window title tells you what finished", lambda: title() == "2 Claudes finished")
    w.check("a working one shows your request", lambda: "“tidy the invoice export”" in w.flat())
    w.keyboard()
    w.check("with nobody who needs you, the oldest unchecked answer is selected", lambda: "3 two" in w.selected())
    w.check("its row stands on a lighter band", lambda: w.coloured("3 two", PICKED) and not w.coloured("4 three", PICKED))
    w.type("v")
    w.check("v goes from the List to For you", lambda: w.view() == "For you")
    w.type("v")
    w.check("then to the Overview, where the same one is selected, and its row opens and says what it did", lambda: w.view() == "Overview" and "two" in w.selected() and "The report is ready" in " ".join(w.selected().split()))
    w.type("v")
    w.check("and back to the List", lambda: w.view() == "List" and "3 two" in w.selected())
    w.type(LEAD)
    w.type("a")
    w.check("the same shortcut again takes you back", lambda: not w.in_sidebar())
    w.keyboard()
    w.type("\t")
    until(lambda: "1 dev" in w.selected())
    w.type("\x1b[Z")
    w.check("Shift+Tab goes to the previous session", lambda: "1 home" in w.selected())
    w.check("the tab you are in still says that you are there while it is selected", lambda: re.search("1 home .*here", w.selected()))
    w.back()
    w.type("\x1b[O")                    # what Ghostty sends when you switch to another app
    until(lambda: not w.focused())
    w.inner("select-window", "-t", "alpha:three")
    until(lambda: w.here("4 three"))
    time.sleep(2.5)
    w.same("an answer does not count as seen while you are in another app", w.option("alpha:three.1", "seen"), "")
    w.type("\x1b[I")
    w.check("and does when you come back", lambda: w.option("alpha:three.1", "seen") == w.option("alpha:three.1", "since"))
    w.claude("alpha:one.1", "needs", "Invoices", 5, "Which colour should the button be in the new design", kind="question")
    w.check("a question is shown in full", lambda: "Which colour should the button be in the new design" in w.flat())
    w.check("the window title names who needs you", lambda: title() == "Needs you: Invoices")
    w.inner("select-window", "-t", "alpha:home")
    until(lambda: w.here("1 home"))
    w.keyboard()
    w.go_to("1 home")
    w.type("c")
    w.check("c opens a new Claude tab in the same folder", lambda: len(w.tabs("alpha")) == 5 and "STUB in folder" in w.screen())
    w.check("and puts you in it", lambda: not w.in_sidebar() and w.inner("list-clients", "-F", "#{window_index}") == "5")
    # no event is sent after you approve something, so the sidebar reads the last lines of the screen
    w.inner("respawn-pane", "-k", "-t", "beta:dev.1", "printf 'Bash command\\n\\n Esc to cancel\\n'; " + SLEEP)
    w.claude("beta:dev.1", "needs", "Quiet one", 1, "Allow this command?", command="make install", kind="permission")
    w.check("a command that waits for you stands under its question", lambda: "Allow this command? make install" in w.flat() and w.word("1 dev") == "Needs you")
    w.inner("respawn-pane", "-k", "-t", "beta:dev.1", "printf 'Waiting\\n\\n esc to interru…\\n'; " + SLEEP)
    w.check("once approved it shows as Working again", lambda: "make install" not in w.left() and w.word("1 dev") == "Working")
    if sys.platform.startswith("linux"):
        (w.home / "bin/2.1.353").symlink_to(shutil.which("sleep"))
        w.inner("set", "-p", "-t", "alpha:two.1", "-u", "@claude_state")
        w.inner("respawn-pane", "-k", "-t", "alpha:two.1", f"exec {w.home}/bin/2.1.353 600")
        w.check("a Claude that tmux calls by its version number is recognised, and a status that nobody told is not made up",
                lambda: "2.1.353" in w.inner("list-panes", "-a", "-F", "#{pane_current_command}") and "status not known" in w.left())


def turns(w):
    """Finished stays visible until you check it, and x says that you are done with one."""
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
    w.check("a message makes it Working, and stands there without the folders of a path", lambda: w.word("2 one") == "Working" and "“Read plan.md and do it”" in w.flat() and "Documents" not in w.left())
    fire("Stop", last_assistant_message="The first answer")
    w.check("then it is Finished and not checked", lambda: w.word("2 one") == "Finished" and "not checked" in w.left())
    w.inner("select-window", "-t", "alpha:one")
    until(lambda: w.option("alpha:one", "seen"))
    w.inner("select-window", "-t", "alpha:home")
    until(lambda: w.here("1 home"))
    time.sleep(1.5)
    w.same("and it stays Finished after you looked at it, because looking is not checking", words("2 one", "3 two", "4 three"), ["Finished"] * 3)
    fire("UserPromptSubmit", prompt="And now the rest")
    w.check("a new message makes it Working again", lambda: w.word("2 one") == "Working")
    fire("Stop", last_assistant_message="The rest is done")
    until(lambda: w.word("2 one") == "Finished")
    fire("UserPromptSubmit", prompt="More")
    fire("Interrupt", source="user", reason="stop")
    w.check("one that you stopped yourself is Your turn at once", lambda: w.word("2 one") == "Your turn")
    w.keyboard()
    w.go_to("3 two")
    w.check("on finished work the foot says what x does there", lambda: "x checked" in w.left())
    w.type("x")
    w.check("x on it says that you checked it: it is Your turn, and that is kept with this finish", lambda: w.word("3 two") == "Your turn" and w.option("alpha:two.1", "checked") == w.option("alpha:two.1", "since"))
    w.go_to("5 four")
    w.type("x")
    w.check("a question cannot be put away, and it says why", lambda: "It still needs an answer." in w.left() and w.word("5 four") == "Needs you")
    w.go_to("6 five")
    w.type("x")
    w.check("one that was stopped by an error can", lambda: w.option("alpha:five.1", "away") == str(os.getpid()) and "put away" in w.word_line("6 five"))
    w.check("and a note says how to bring it back", lambda: "Put away. x on it in the List brings it back." in w.flat())
    w.check("its row stays in the List, and the foot says that x brings it back", lambda: "x bring it back" in w.left(), 8)
    w.type("x")
    w.check("x there brings it back as it was", lambda: w.word("6 five") == "Needs you" and w.option("alpha:five.1", "away") == "")
    w.go_to("1 home")
    w.type("x")
    w.check("x on a tab without a Claude says what it is for", lambda: "Only a Claude can be put away." in w.left())
    w.same("and all of this leaves the others alone", words("4 three", "5 four"), ["Finished", "Needs you"])
    w.claude("alpha:four.1", "work", "Fourth task", 2, kind="")
    until(lambda: w.word("5 four") == "Working")
    w.type("v")
    w.type("v")
    until(lambda: w.view() == "Overview")
    w.go_to("three")
    w.type("x")
    w.check("in the Overview x on finished work takes the keyboard to the next one that waits for you", lambda: w.option("alpha:three.1", "checked") and "five" in w.selected())
    w.go_to("four +now")
    w.type("x")
    until(lambda: not w.shows("four"))
    w.back()
    w.check("one that you put away goes out of the Overview, which counts it", lambda: not w.shows("four") and "1 put away" in w.left())
    w.claude("alpha:four.1", "needs", "Fourth task", 2, "Milk?", kind="question")
    w.check("and it comes back by itself when it needs you", lambda: w.shows("four") and "Milk?" in w.left())
    fire("UserPromptSubmit", prompt="Again")
    w.check("a checked one works again after a new message", lambda: re.search("Working[^\n]*\n.* one +now", w.left()))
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
    until(lambda: w.option("alpha:a", "seen") and w.option("beta:g", "seen"))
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
    until(lambda: not w.hidden() and w.view() == "List")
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
    until(lambda: "1 backup" in w.left())
    tabs = [f"{session}:{tab}" for session, names in DAY.items() for tab in names]
    number = lambda tab: f"{DAY[tab.split(':')[0]].index(tab.split(':')[1]) + 1} {tab.split(':')[1]}"
    rows = lambda: [i for i, line in enumerate(w.left().split("\n")) if re.search(r"^ \d \w", line)]
    places = {}
    for tab in tabs:
        w.inner("switch-client", "-c", w.client(), "-t", tab)
        until(lambda: w.here(number(tab)))
        places[tab] = rows()
    w.same("the list does not move when you go to another tab", len(set(map(str, places.values()))), 1)
    w.record("discount be taken off before the gift card is used, or after it, as it is today?" in w.flat(), "the whole question can be read", w.flat())
    w.record("~/" not in w.left() and "/docs" not in w.left(), "no line is spent on a path")
    w.keyboard()
    seen, scrolled = [], []
    picked = lambda: next(iter(re.findall(r"\d [\w-]+", w.selected())), "")
    while picked() not in seen and len(seen) < 40:
        seen.append(picked())
        scrolled += w.edges()
        w.type("j")
        until(lambda: picked() not in ("", seen[-1]), 2)
    w.same("the keyboard reaches all 10 tabs, 6 of them with a Claude", sorted(seen), sorted(map(number, tabs)))
    w.same("and the list never scrolls while it moves through them in 60 rows", scrolled, [])
    w.term("resize-window", "-t", "term", "-x", 160, "-y", 24)
    until(lambda: len(w.left().split("\n")) == 24)
    hidden = []
    for _ in range(12):
        w.type("j")
        time.sleep(0.12)
        hidden += [w.screen()] * (not picked())
    w.same("in 24 rows the row that the keyboard is on is always in sight", hidden[:1], [])
    w.back()
    w.term("resize-window", "-t", "term", "-x", 160, "-y", 60)
    until(lambda: not w.edges())
    for tab in tabs:
        w.click(number(tab))
        w.check(f"a click opens {tab}", lambda: w.at() == tab + ".1")
    w.click("Overview")
    until(lambda: w.view() == "Overview")
    w.check("the Overview names every Claude, and no tab without one", lambda: all(re.search(rf"\b{tab}\b", w.left()) for tab in ("checkout", "orders", "map", "search", "trips", "backup")) and not re.search(r"\b(logs|dns)\b", w.left()))
    for lines in (47, 40, 34):
        w.term("resize-window", "-t", "term", "-x", 160, "-y", lines)
        w.check(f"in {lines} rows all six still fit, and nothing scrolls", lambda: len(w.left().split("\n")) == lines and "backup" in w.left() and "checkout" in w.left() and not w.edges())


def alive_(w):
    """What moves, and when."""
    log = w.home / "sidebar.log"
    text = lambda: log.read_text(errors="replace") if log.exists() else ""
    frames = lambda: text().count("\x1b[?2026h")
    w.session("alpha", "home", "one", "two", "three")
    for tab in ("one", "two", "three"):
        w.claude(f"alpha:{tab}.1", "idle", f"Task {tab}", 60)
    w.open("alpha", CLAUDE_SIDEBAR_VIEW="overview")
    until(lambda: w.shows("three"))
    time.sleep(1.2)
    # A terminal of 34 columns that gets the same signs, looked at many times a second: every picture that you could have seen.
    w.frame("pipe-pane", "-t", ":.0", "cat >> " + shlex.quote(str(log)))
    time.sleep(2.4)
    w.same("nothing at all is written while nobody works", text(), "")
    w.claude("alpha:one.1", "work", "Task one", 60)
    until(lambda: w.word("one") == "Working")
    time.sleep(0.5)
    old = frames()
    time.sleep(4)
    changes = (frames() - old) / 4
    w.record(0.6 <= changes <= 3, f"with one Claude at work the picture changes {changes:.1f} times a second: 1 to 3 are meant", text()[-800:])
    w.record(max(map(len, text().split("\x1b[?2026h")[old + 1:]), default=0) < 200 and "\x1b[2J" not in text(), "and only the few cells of its screen that differ are sent, never the whole pane", text()[-1500:])
    v = load_views(w)

    def movement(tab, state, colour, poses, moving):
        """What its figure does when this Claude gets this status: the poses in their order, and how long it is in one of those that only the movement has."""
        stop, seen = threading.Event(), []

        def watch():
            while not stop.is_set():
                seen.append((time.monotonic(), w.left()))
                time.sleep(0.03)
        there = lambda: "38;2;" + colour in text()
        w.record(not there(), f"so far no figure got up in the colour of {state}")
        watcher = threading.Thread(target=watch)
        watcher.start()
        w.claude(f"alpha:{tab}.1", state, f"Task {tab}", 0, "Tea or coffee?" if state == "needs" else "", said="It works", kind="question" if state == "needs" else "")
        until(there)
        time.sleep(3)
        stop.set()
        watcher.join()
        shown = [pose_of(v, picture, tab, poses) for _, picture in seen]
        times = [when for (when, _), pose in zip(seen, shown) if pose in moving]
        said = lambda rows: any(row[11:].startswith(tab) and ("Needs you" if state == "needs" else "Finished") in above for above, row in zip(rows, rows[1:]))
        word = next((when for when, picture in seen if said(picture.split("\n"))), None)
        early[tab] = word is not None and bool(times) and word <= times[0]
        return [pose for pose, before in zip(shown, [None] + shown) if pose and pose != before], times[-1] - times[0] if times else 0
    early = {}
    order, took = movement("two", "done", GREEN, ["desk", "stand", "cheer", "done"], ["desk", "stand", "cheer"])
    # The length itself is held without a clock, by on_its_way() in the group rows: 1.2 to 1.35 s. Here a screen is read through two tmux
    # servers, on a computer that can be several times slower than this one, so the limits are those of standing up below.
    w.record(order in (["desk", "stand", "cheer", "done"], ["stand", "cheer", "done"]) and 0.8 < took < 2.5, f"a Claude that finishes gets up from its desk, cheers and rests, in {took:.2f} s: 1 to 1.5 are meant", str(order))
    w.record(early["two"], "and the word Finished is there from the first picture of that: the movement holds nothing up")
    old = len(text())
    w.inner("select-window", "-t", "alpha:two")
    until(lambda: w.here("two"))
    w.inner("select-window", "-t", "alpha:home")
    time.sleep(2)
    w.same("it does that only once: nothing moves when you look at it later", re.findall("38;2;" + GREEN, text()[old:]), [])
    order, took = movement("three", "needs", PEACH, ["desk", "rise", "needs", "wave"], ["desk", "rise", "wave"])
    want = [pose for pose, before in zip(v.ONCE["stand"], [None] + v.ONCE["stand"]) if pose != before]
    rest = iter(want)                       # a slow computer can miss one of them, but none comes in another place
    # It begins at the beginning: the list starts the clock of a movement with its first picture. Each of the first two frames is on
    # screen for 0.16 s, and a look through two tmux servers can take as long, so one of the two is asked for, not both.
    w.record(all(pose in rest for pose in order) and order[:1] in (["desk"], ["rise"]) and order.count("wave") > 1 and order[-1:] == ["needs"] and 0.8 < took < 2.5,
             f"one that starts to need you stands up and waves, in {took:.1f} s", f"{order}, {want} is meant")
    w.claude("alpha:one.1", "idle")
    until(lambda: "Working" not in w.left())
    time.sleep(1.2)
    old = len(text())
    time.sleep(2.2)
    w.same("and nothing moves when nobody works any more", len(text()) - old, 0)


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
    until(lambda: w.word("5 four") == "Working" and w.focused())
    status("two", "done", said="Seen while here")
    until(lambda: w.word("3 two") == "Finished")
    time.sleep(1.2)                     # one full refresh while you are looking
    w.type("\x1b[O")
    until(lambda: not w.focused())
    status("three", "needs", "Tea; or coffee?")
    w.check("you are notified when a Claude needs you and you are elsewhere", lambda: "Needs you: Task three;Tea, or coffee?" in sent())
    status("four", "done", said="The export works now.")
    w.check("and when one finishes", lambda: "Finished: Task four;The export works now." in sent())
    status("four", "work")
    until(lambda: w.word("5 four") == "Working")
    status("four", "done", "you stopped it")
    until(lambda: w.word("5 four") == "Your turn")
    status("two", "needs", "First")
    status("three", "done", said="Second")
    w.check("two at once both arrive", lambda: {"Needs you: Task two;First", "Finished: Task three;Second"} <= set(sent()))
    w.same("nothing for old answers, ones you watched finish, or ones you stopped", len(sent()), 4)
    side = w.home / "notify-sidebar.log"
    w.frame("pipe-pane", "-t", ":.0", "cat >> " + shlex.quote(str(side)))
    w.type("\x1b[I")
    until(w.focused)
    w.click("Overview")
    until(lambda: w.view() == "Overview")
    time.sleep(1.8)                     # those that finished meanwhile get up now
    w.type("\x1b[O")
    until(lambda: not w.focused())
    v = load_views(w)
    risen = lambda name, wait: until(lambda: pose_of(v, w.left(), name, ("cheer", "stand")), wait)          # whether its figure gets up within this time
    w.claude("alpha:one.1", "done", "Task one", 13 * 3600, said="The answer of yesterday")      # as after a restart, when old statuses are put back
    w.same("an answer of hours ago that turns up again is not announced as new", (risen("one", 2.5), len(sent())), (False, 4))
    status("four", "work")
    until(lambda: w.word("four") == "Working")
    status("four", "done", said="Done while you were away")
    w.check("one that finishes while you are elsewhere is announced", lambda: "Finished: Task four;Done while you were away" in sent())
    w.record(not risen("four", 2.3), "but its figure waits until you are back")
    w.type("\x1b[I")
    w.record(risen("four", 3), "and gets up when you look at the window again")
    w.record("777" not in w.screen(), "no stray text on the screen")


def names(w):
    """What a row is called: the tab you named, or the title of the conversation where nobody named the tab."""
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
    w.claude("notes:2.1", "idle", "Dark mode", 5)
    w.open("webshop:home")
    w.term("pipe-pane", "-t", "term", "cat >> " + shlex.quote(str(log)))
    w.check("a tab name of 25 letters is shown whole in the 34 columns", lambda: " 1 invoice-export-per-client " in w.left() and w.width() == 34)
    w.check("where tmux named the tab after a program, the title of the conversation takes its place",
            lambda: " 5 Show train delays " in w.left() and "sleep" not in w.left() and w.word("5 Show train delays") == "Working")
    w.check("and so it does in a tab that is called after a shell", lambda: " 2 Refund mails arrive twice " in w.left() and "zsh" not in w.left())
    w.check("a Claude that has the name you gave its tab shows that name, and your last message under it", lambda: " 3 brief-notes " in w.left() and "“yes, do that please”" in w.left())
    w.check("an idle Claude is called by its tab, or by its title where the tab has no name", lambda: w.word("1 trips") == w.word("2 Dark mode") == "Idle")
    w.type("\x1b[O")
    until(lambda: not w.focused())
    w.claude("webshop:3.1", "done", "brief-notes", 0, task="yes, do that please", said="All of it is done.")
    w.check("the notification says the name you gave it", lambda: "Finished: brief-notes;All of it is done." in sent())
    w.check("and so does the title of the window", lambda: title() == "Finished: brief-notes")
    w.type("\x1b[I")
    until(w.focused)
    w.claude("webshop:2.1", "needs", "Refund mails arrive twice", 30, "Allow this command?", command="echo $HOME/notes", kind="permission")
    w.check("a dollar sign in a command is shown as it is, without a backslash before it", lambda: "echo $HOME/notes" in w.left() and "\\" not in w.left())
    w.claude("webshop:5.1", "needs", "Show train delays", 30, "Allow this command?", command="printf '\x1b]0;x\x07\x1b[31mred' #{pid} #[fg=red]", kind="permission")
    w.check("signs in a command that a terminal or tmux would act on are drawn as letters or left out, and do nothing", lambda: "#{pid}" in w.flat() and "#[fg=red]" in w.flat() and title() != "x" and "243;139;168" not in w.screen(True))
    w.claude("webshop:1.1", "done", "Two\x85lines\u2028in a title", 60, said="\u26a0\ufe0f mind the \u2764\ufe0f gap")
    w.check("a title with a rare line break in it does not make its tab disappear", lambda: "1 invoice-export" in w.left() and w.word("1 invoice-export-per-client") == "Finished")
    w.inner("rename-window", "-t", "webshop:2", "\U0001f680")
    w.check("a tab that you named with only a picture keeps that name", lambda: " 2 \U0001f680 " in w.left())
    w.inner("rename-session", "-t", "webshop", "shop $b")
    w.check("a session with a dollar sign in its name still says where you are", lambda: "$b" in w.left() and w.here("4 home"))
    w.keyboard()
    w.go_to("1 invoice-export-per-client")
    w.type("v\x1b")
    w.click("Overview")
    w.check("signs without a width of their own are left out, because they leave stray letters behind", lambda: "\ufe0f" not in w.left() and w.view() == "Overview")
    w.keyboard()
    w.go_to("invoice-export")
    w.check("also in an answer", lambda: "\u26a0 mind the \u2764 gap" in w.flat())
    w.back()


def poke(w):
    """The blue "here" follows you at once, because tmux tells the list when you go to another tab."""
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
    w.record(middle < 0.7, f"the blue here follows you to another tab sooner than the list's own look, once a second, could show it: {middle * 1000:.0f} ms, the middle of 7", each)
    most = max(0.25, 13 * unit)         # measured on 27 Dec 2026: 4 to 5 times on a fast Linux computer, 7 in the container with tmux 3.8a, and up to 11 when that got only 0.6 of a processor
    w.record(middle < most, f"and within {most * 1000:.0f} ms: a quarter of a second, or on a slow computer 13 times what it needs to start Python once and ask tmux twice, which took {unit * 1000:.0f} ms", each)
    time.sleep(0.35)
    w.inner("select-window", "-t", "alpha:three")
    for _ in range(3):
        run()
        time.sleep(0.05)
    w.same("looking again that often does not make an answer count as seen before you could read it", w.inner("display", "-p", "-t", "alpha:three.1", "#{@claude_seen}"), "")
    w.check("it does after the usual moment", lambda: w.option("alpha:three", "seen"), 3)
    w.keyboard()
    w.go_to("2 one")
    w.ask_to_close()
    run()
    time.sleep(0.5)
    w.record("Close " in w.left() and w.in_sidebar(), "a poke changes nothing while the sidebar asks you something")
    w.type("n")
    until(lambda: "Close " not in w.left())
    w.back()

    # the list ends by itself, and your own tmux is all that is left in the window
    panes = lambda: (w.frame("list-panes", "-F", "#{pane_width} #{pane_pid}") or "").split("\n")
    w.inner("new-window", "-t", "alpha:", "-n", "keys", "cat -v")
    w.check("(a tab that shows what is typed into it)", lambda: "keys" in w.left() and w.at().startswith("alpha:keys"))
    yours = panes()[1]
    typed = lambda: w.inner("capture-pane", "-p", "-t", "alpha:keys").strip()

    def end_the_list():
        os.kill(int(panes()[0].split()[1]), signal.SIGTERM)
        w.wait_for("a window without a list", lambda: len(panes()) == 1)
    end_the_list()
    run()
    w.inner("select-window", "-t", "alpha:one")
    w.inner("select-window", "-t", "alpha:keys")
    time.sleep(0.4)
    w.same("when the list has ended, going to another tab types nothing into your own", (typed(), len(panes())), ("", 1))
    subprocess.run([w.program, "reload"], env=w.env)
    w.check("claude-sidebar reload opens the list beside your tmux again, and leaves that alone", lambda: len(panes()) == 2 and w.width() == 34 and panes()[1].split()[1] == yours.split()[1] and "3 two" in w.left())
    end_the_list()
    w.type(LEAD + "a")
    w.check("and so does the key that brings the keyboard to it", lambda: len(panes()) == 2 and w.width() == 34 and "3 two" in w.left())
    time.sleep(0.3)
    w.same("without a sign in your tab", typed(), "")
    w.keyboard()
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
    w.check("where the menu is installed, the hint under the list names its key", lambda: "Ctrl-a Space  menu" in w.left() and "keys to this list" not in w.left())
    w.keyboard()
    w.type("r")
    w.check("with a menu from before the box, r asks at the bottom", lambda: "Rename " in w.screen())
    w.type("\x1b")
    until(lambda: "Rename " not in w.screen())
    (other / ".local/bin/claude-menu").write_text((TOOL.parent / "claude-menu/claude-menu").read_text())
    (other / ".local/bin/claude-menu").chmod(0o755)
    w.keyboard()
    w.go_to("1 d ")
    w.type("r")
    w.check("with this menu, r asks in its box, with the name it has", lambda: "Name this tab" in w.screen() and re.search("│ +d +│", w.screen()) and "Enter save" in w.screen())
    w.type("!\r")
    w.check("and renames the tab that was selected", lambda: w.tabs("three") == ["d!"] and "Enter save" not in w.screen())
    w.keyboard()
    w.type("s")
    w.check("s asks for the name of a new session in the same box", lambda: "Name the new session" in w.screen() and "Enter create" in w.screen())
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
    until(lambda: w.view() == "List" and w.client())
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
    w.check("with the list still on the screen", lambda: w.view() == "List" and "webshop" in w.left() and "blog" not in w.left() and "exited" not in w.screen())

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
            "steps": None, "touched": [0, 0], "folder": "/srv/shop", "top": "/srv/shop", "branch": "main", "shares": "", "quiet": 0, "waits": False, "overdue": None, "moved": 0,
            "away": False, "approved": 0, "unanswered": 0, "unseen": False, "was": "", "changed": [], "asks": [], "entry": ""}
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
    return {"now": now, "socket": "", "server": "1", "started": now - 90000, "store": store, "panes": [a["target"] for a in agents], "usage": {}, "client": "/dev/pts/1", "used": now, "prefix": "Ctrl-a", "sessions": sessions, "agents": agents}


def rows_(w):
    """The live list with made-up moments, without tmux: what it draws, what the keyboard is on, scrolling, and what a fault does."""
    m = load_program(w, "claude_sidebar_drawn")
    m.edit_store = lambda *_: True              # nothing is written here
    w.record([m.settings()[key] for key in ("motion", "theme")] == ["lively", "dark"] and m.settings_file().startswith(str(w.home)), "what you have set for your own list does not count in these checks", str((m.settings(), m.settings_file())))

    def sidebar(data, view="list", cursor=None, cols=34, rows=47):
        s = m.Sidebar()
        s.frame.on, s.data, s.view, s.cursor, s.keyboard = True, data, view, cursor, bool(cursor)
        s.frame.right, s.frame.client, s.frame.server = "", "", ["-L", "cst-no-tmux-here"]
        s.output(cols, rows)
        return s
    words = lambda s: s.screen.text()

    five = sidebar(moment(MIXED[:5]))
    w.same("the keyboard can go to every tab, in the order of the List", five.targets, [f"%{n}" for n in range(5)])
    lost = []
    for view, states, rows in (("list", MIXED, 24), ("overview", MIXED, 24), ("overview", MIXED * 2, 30), ("list", MIXED[:5], 47)):
        s = sidebar(moment(states[:20]), view, rows=rows)
        for one in list(s.targets):
            s.cursor = one
            s.picture(34, rows)
            lost += [(view, rows, one)] * (one not in [what for _, _, what in s.screen.spans] or s.cursor != one)
    w.same("whatever the keyboard is on is in sight, in the List and in the Overview, also with 20 Claudes in 30 rows", lost, [])

    # a hook changes the order between the picture and the key
    data = moment(["done", "done", "work"], here=2)
    s = sidebar(data, "overview", "%1")
    was, asked = list(s.targets), []
    data["agents"][0]["since"] -= 99999         # the other one is the oldest now, so its row goes to the top
    m.check_work = lambda _, one, now: asked.append(one) or True
    s.key("x")
    s.output(34, 47)
    w.same("x is about the Claude that was selected in the picture, also when the order has changed since", (was, asked, s.targets), (["%1", "%0", "%2"], ["%1"], ["%0", "%1", "%2"]))
    shown = s.screen
    data["agents"][1]["since"] -= 999999
    s.picture(34, 47)
    line = next(y0 for y0, _, what in shown.spans if what == "%0")
    s.before, s.sent, clicked = (shown, time.monotonic()), s.screen, []
    s.go = lambda one, *_: clicked.append(one)
    s.mouse(0, 12, line, True)
    s.before = shown, time.monotonic() - 1
    s.mouse(0, 12, line, True)
    w.same("a click that brings the keyboard is about what stood there before it came, and a later one about what stands there now", clicked, ["%0", "%1"])
    s = sidebar(moment(["done", "work", "work"], here=2), "overview", "%0")
    s.data["agents"][0].update(state="work", status="work", stored="work")
    m.check_work, away = lambda *_: False, []
    m.put_away = lambda _, one: away.append(one) or ""
    s.key("x")
    w.same("x on finished work that began again in that moment does nothing, instead of putting a working Claude away", (away, s.note), ([], "It changed just now. Try it again."))
    s = sidebar(moment(["work", "idle"]), "overview", "%0")
    s.data["agents"][0].update(state="needs", status="needs", stored="needs", why="stopped: server error")
    s.key("x")
    w.same("nor is one put away that stopped with an error in that moment", (away, s.note), ([], "It changed just now. Try it again."))
    s.picture(34, 47)                       # as between two keys that arrive together: nothing is sent to the terminal
    s.key("x")
    w.same("nor when another key came just before that x, in one read with it", (away, s.note), ([], "It changed just now. Try it again."))
    s.output(34, 47)
    s.key("x")
    w.same("once the terminal shows it, x does put it away", away, ["%0"])
    s = sidebar(moment(MIXED[:5]), "list", "%2")
    del s.data["sessions"][-1], s.data["agents"][-1]
    x = next(x for x in s.data["sessions"] for w_ in x["windows"].values() for a in w_["agents"] if a["target"] == "%2")
    x["windows"] = {key: one for key, one in x["windows"].items() if one["agents"][0]["target"] != "%2"}
    s.picture(34, 47)
    w.record(s.cursor in ("%1", "%3"), "when the selected one is closed, the keyboard is on one beside it", str(s.cursor))

    # scrolling
    stuck, back, sight = [], [], lambda s: [what for _, _, what in s.screen.spans]
    needing = ["needs", "needs", *MIXED[2:]]
    for view, states, rows, on in (("list", MIXED, 24, None), ("overview", MIXED * 2, 24, None), ("list", ["needs", "done"] * 5, 18, None), ("overview", MIXED[:7], 16, None),
                                   ("overview", needing, 30, 0), ("overview", needing, 24, 4), ("list", MIXED, 24, 0), ("list", MIXED, 24, 6), ("list", MIXED[:5], 20, -1)):
        s = sidebar(moment(states[:20]), view, rows=rows)
        if on is not None:                      # with the keyboard in the list too: it is the wheel that moves the list, not the row that the keyboard is on
            s.cursor, s.keyboard = s.targets[on], True
            s.picture(34, rows)
            for _ in range(30):
                s.key("\x1b[<64;8;4M")
        seen, at = [words(s)], s.cursor
        while s.screen.shown < s.screen.most and len(seen) < 99:
            s.key("\x1b[<65;8;4M")
            stuck += [(view, rows, on, len(seen))] * (words(s) == seen[-1])
            seen.append(words(s))
        s.picture(34, rows)                     # the next look, a second later
        stuck += [(view, rows, on, "goes back by itself")] * (words(s) != seen[-1])
        for before in seen[-2::-1]:
            s.key("\x1b[<64;8;4M")
            back += [(view, rows, on)] * (words(s) != before)
        w.record(len(seen) > 1 and s.screen.top == 0 and s.cursor == at, f"{view} in {rows} rows takes {len(seen) - 1} steps of the wheel to its end" + ("" if on is None else f", with the keyboard on row {on} of it"), str((len(seen), s.screen.top, s.cursor)))
    w.same("no step leaves the picture as it was while there is more to see", stuck[:4], [])
    w.same("and the same number of steps back shows the same pictures again", back, [])
    acted = []
    for key in "jkxXdr\r":
        s = sidebar(moment(needing), "overview", "%1", rows=30)
        s.changes = s.done_with = s.ask = s.rename = s.open = lambda *_: acted.append(key)
        for _ in range(30):
            s.key("\x1b[<65;8;4M")
        gone = s.cursor not in sight(s)
        s.key(key)
        s.picture(34, 30)
        acted += [key + " leaves it out of sight"] * (not gone or s.cursor not in sight(s))
        acted += [key + " moved"] * ((s.cursor != "%1") != (key in "jk"))
    w.same("once the wheel took the selected row out of sight, a key about it brings it back and does nothing else, and j and k go on from it", acted, [])
    s, acted = sidebar(moment(["work", "work", *MIXED[2:]]), "list", "%1", rows=24), []
    s.changes, s.new_claude, s.leave = (lambda one: acted.append(("changes", one))), (lambda one: acted.append(("new", one))), lambda: acted.append("the keyboard leaves")
    away = lambda: [s.key("\x1b[<65;8;4M") for _ in range(30)] and s.cursor not in sight(s)
    for label, again in (("a click on d at the foot", lambda: s.mouse(0, *next((x0, y) for y, x0, _, what in s.screen.spots if what == "key-d"), True)), ("c", lambda: s.key("c"))):
        s.output(34, 24)
        gone = away()
        s.output(34, 24)
        again()
        s.output(34, 24)
        w.same(f"{label} brings that row back too, and does nothing else", (gone, acted, s.cursor, "%1" in sight(s)), (True, [], "%1", True))
        again()
        w.same("the second time it does what it says", (acted[0], s.cursor), (("changes" if "click" in label else "new", "%1"), "%1"))
        acted.clear()
    s = sidebar(moment(needing), "overview", "%5", rows=20)
    for _ in range(30):
        s.key("\x1b[<64;8;4M")
    s.output(34, 20)
    gone = "%5" not in sight(s)
    s.key("v")
    s.output(34, 20)
    w.same("and in another view the row that the wheel took out of sight is in sight", (gone, s.view, s.cursor, "%5" in sight(s)), (True, "list", "%5", True))
    s = sidebar(moment(needing), "overview", "%1", rows=30)
    for _ in range(30):
        s.key("\x1b[<65;8;4M")
    s.picture(34, 29)
    w.record("%1" in sight(s), "and it comes back when the window gets another size", "\n".join(words(s)))
    hidden = []
    for states, rows in ((MIXED, 24), (MIXED, 18), (MIXED[:5], 20)):
        s = sidebar(moment(states), "list", rows=rows)
        s.start_keyboard()
        named = {one: x["name"] for x in s.data["sessions"] for one in [next(iter(x["windows"].values()))["agents"][0]["target"]]}           # the first tab of each project
        for step in ["j"] * (len(s.targets) - 1 - s.at) + ["k"] * (len(s.targets) - 1):
            s.key(step)
            s.picture(34, rows)
            hidden += [(rows, s.cursor)] * (step == "k" and s.cursor in named and not any(line.strip(" ─") == named[s.cursor] for line in words(s)))
        w.same(f"in a List of {rows} rows the keys lead back to its top", (s.at, s.screen.shown), (0, 0))
    w.same("and going up to the first tab of a project shows the name of the project too", hidden, [])
    s = sidebar(moment(["idle"] * 12), "overview", "%11", rows=24)
    for _ in s.targets[1:]:
        s.key("j")
        s.picture(34, 24)
    low, s.cursor = s.screen.shown, s.targets[0]
    s.picture(34, 24)
    w.record(low > 0 == s.screen.shown and "Nothing needs you." in " ".join(words(s)), "going up to the first Claude of the Overview shows what stands above it too", "\n".join(words(s)))
    one = moment(MIXED)
    one["sessions"][0]["windows"].update({key: tab for x in one["sessions"][1:] for key, tab in x["windows"].items()})
    del one["sessions"][1:]
    s = sidebar(one, "list", "%0", rows=24)
    for _ in range(30):
        s.key("\x1b[<65;8;4M")
    gone = "%0" not in sight(s)
    s.key("\t")
    s.picture(34, 24)
    w.same("Tab leads back to the first tab also where there is one project and the wheel took that tab out of sight", (gone, s.cursor, "%0" in sight(s)), (True, "%0", True))

    s, desks = sidebar(moment(["idle"] * 18), "overview", cols=100, rows=14), []
    there = lambda: [what for _, _, _, what in s.screen.spots if what.startswith("desk-")]
    while not desks or there() != desks[-1] and len(desks) < 20:
        desks.append(there())
        s.key("\x1b[<65;8;4M")
    w.same("in a wide and low window every desk comes in sight, one row of desks for each step of the wheel", ([one for row in desks for one in row], len(desks)), ([f"desk-%{n}" for n in range(18)], 6))
    up = []
    for _ in desks[1:]:
        s.key("\x1b[<64;8;4M")
        up.append(there())
    w.same("and the same steps lead back", up, desks[-2::-1])
    s = sidebar(moment(["idle"] * 3), "overview", cols=100, rows=14)
    s.key("\x1b[<65;8;4M")
    w.same("but never on to a place without a desk", len(there()), 3)

    # who needs you, one after the other
    data = moment(["work", "needs", "needs", "needs", "needs", "done"])
    for n, (since, more) in enumerate(((100, {"kind": "question"}), (900, {"kind": "", "why": "stopped: server error", "away": True, "state": "idle"}), (300, {"kind": "question"}), (200, {"kind": "permission"})), 1):
        data["agents"][n].update(since=data["now"] - since, **more)
    s, went = sidebar(data, "overview"), []
    s.refresh = lambda: None
    s.go = lambda one: went.append(one) or [a.update(here=a["target"] == one) for a in s.data["agents"]]
    for _ in range(4):
        s.key("n")
    w.same("n goes to the one that has waited longest, then to the one after it, and after the last to the first again; it passes over one that you put away", went, ["%3", "%4", "%1", "%3"])
    data = moment(["work", "needs", "done"])
    data["agents"][1].update(kind="", why="stopped: server error", away=True, state="idle", since=data["now"] - 900)
    s, went = sidebar(data, "overview"), []
    s.refresh, s.go = lambda: None, went.append
    s.key("n")
    w.same("with only one that stopped with an error and that you put away, n says that nothing needs you", (went, s.note), ([], "Nothing needs you."))
    s.note = ""
    s.start_keyboard()
    w.same("and the keyboard starts on finished work", s.cursor, "%2")
    s.leave()
    for view in ("overview", "list", "foryou"):
        s.view = view
        s.picture(60, 47)
        text = " ".join(words(s))
        w.record("needs you" not in text.replace("next who needs you", "").replace("Nothing needs you", "") and "waiting above" not in text and "next who needs you" not in text and "For you 0" not in text,
                 f"nor does the view {view} count it", "\n".join(words(s)))

    # a note that cannot be kept
    for label, fails in (("cannot be written", lambda *_: ""), ("fails", lambda *_: 1 / 0)):
        s, keep = sidebar(moment(["work"]), "overview", "%0"), m.add_note
        m.add_note = fails
        for key in ["t", *"milk", "\r"]:
            s.key(key)
        s.data["now"] = time.time()
        s.picture(34, 47)
        text = " ".join(words(s))
        w.record(s.typing == "milk" and "milk▏" in text and "Could not keep the note." in text, f"when the store {label}, the note stays on its line and the list says so", text)
        s.key("\x1b")
        s.key("t")
        s.picture(34, 47)
        text = " ".join(words(s))
        w.record("Your note:" in text and "Could not keep" not in text, "and the next note begins without that sentence", text)
        s.key("\x1b")
        for key in ["t", *"milk"]:
            s.key(key)
        m.add_note = keep
    m.add_note = lambda *_: "id"
    s.key("\r")
    w.same("and once it can be kept, nothing says otherwise", (s.typing, s.note), (None, ""))
    m.add_note = keep

    # a note that is as long as it can be
    s, room = sidebar(moment(["work"]), "overview", "%0"), []
    s.key("t")
    for n in range(m.LONGEST + 1):
        s.key("a")
        if n + 2 >= m.LONGEST:                  # one before the last, the last, and one that has no place any more
            s.picture(34, 47)
            room.append((len(s.typing), "The note is full" in " ".join(words(s))))
    w.same("a note that has no room for another letter says so", room, [(m.LONGEST - 1, False), (m.LONGEST, True), (m.LONGEST, True)])
    s.key("\x7f")
    s.picture(34, 47)
    w.record("The note is full" not in " ".join(words(s)), "and no longer once you take one away")

    # a note that waits, half typed, while the keys go to Claude
    s = sidebar(moment(["work"]), "overview", "%0")
    for key in ["t", *"milk", m.FOCUS_OUT]:
        s.key(key)
    s.picture(34, 47)
    said, s.sent = words(s), s.screen
    at = next((i for i, line in enumerate(said) if "Your note:" in line), 0)
    w.same("without the keyboard a half typed note has no text cursor and names no key of its own, but how to go on", [line.strip() for line in said[at:]], ["Your note:", "milk", "Ctrl-a a  go on typing"])
    begins = []
    for line in range(at, 47):
        s.keyboard, s.cursor = False, None
        s.mouse(0, 3, line, True)
        begins.append((s.keyboard, s.typing))
    w.same("a click on any of its rows brings the keyboard back to it", begins, [(True, "milk")] * 3)
    s.picture(34, 47)
    s.sent = s.screen
    s.mouse(0, 3, 46, True)
    w.same("and one while you type does not send the keyboard away", (s.keyboard, s.typing, "milk▏" in " ".join(words(s))), (True, "milk", True))

    # a paste whose end never came, because another pane got it
    s = sidebar(moment(["work"]), "overview", "%0")
    s.key(m.PASTE)
    s.key("t")
    during = s.typing
    s.key(m.FOCUS_IN)
    s.key("t")
    w.same("when the keyboard comes back, no key is taken for a part of an old paste", (during, s.typing), (None, ""))

    # what the list knows beside the Claudes
    s = sidebar(moment(["work", "idle"]), "overview", "%0")
    s.data["prefix"] = "Ctrl-a"
    asked = {key for file in MOMENTS.glob("*.json") for key in json.loads(file.read_text())}
    w.same("the list fills every field of a moment that the pictures are drawn from", sorted(asked - set(s.moment())), [])
    s.note, s.note_until, s.typing, s.top, s.asking = "Said", s.data["now"] + 1, "Mine", 3, {"name": "one", "detail": "It is busy", "target": "%0"}
    s.once = {"%0": ("finish", s.data["now"] - 0.8)}
    told = s.moment()
    w.same("with what it says, asks and gets typed, where it is scrolled to, and which figure gets up", [told[key] for key in ("note", "asking", "typing", "top", "keyboard", "prefix", "flourish", "home", "zone")],
           ["Said", {"name": "one", "detail": "It is busy"}, "Mine", 3, True, "Ctrl-a", {"%0": ["finish", 3]}, os.path.expanduser("~"), time.localtime(s.data["now"]).tm_gmtoff])

    # what a small pane shows first
    last = "%5"
    s = sidebar(moment(["needs", "needs", "needs", "work", "work", "work"]), "overview", None)
    s.size, s.here, s.is_here = (24, 20), None, lambda: last
    s.lay_out()
    first = s.top
    s.is_here = lambda: "%3"
    s.lay_out()
    w.record(first == 0 < s.top, "the Overview starts with who needs you, also where you are lower down, and goes to where you are once you go somewhere", str((first, s.top)))

    # a break
    kept_, s = {}, sidebar(moment(["done", "work"]), "overview")
    m.edit_store, m.read_again = lambda _, change, *__, **___: change(kept_) or True, lambda path: (kept_, 0)
    now, seen = int(s.data["now"]), []
    for used, at in ((now - 5000, now - 5000), (now - 4990, now - 4990), (now - 4100, now - 4090), (now, now), (now, now + 30), (now + 20, now + 700)):
        s.data["now"] = at
        s.notice_a_break(used)
        seen.append(s.away)
    w.same("fifteen minutes without a key count as a break, and what happened meanwhile is shown for ten minutes", seen, [None, None, None, [now - 4100, now], [now - 4100, now], None])
    s.away = [now - 4100, now]
    s.key("\x1b")
    w.same("Esc takes it away", (s.away, "While you were away" in " ".join(words((s.picture(34, 47), s)[1]))), (None, False))
    s.away = [now - 4100, now]
    text = " ".join(" ".join(s.drawing.picture(s.moment(), 34, 47).text()).split())
    w.record("While you were away" in text, "it stands over the Overview then", text)
    s.data["client"], m.jump = "", lambda *_: None
    s.go("%0")
    w.same("and it goes once you go to a Claude", s.away, None)
    s = sidebar(moment(["work"]), "")
    kept_.update(seen=now - 1300, view="foryou")
    s.view, s.data["now"] = "", now
    s.notice_a_break(now)
    w.same("a list that starts after a break knows it from the store, and opens the view that was open last", (s.away, s.view), ([now - 1300, now], "foryou"))
    m.edit_store = lambda *_, **__: True

    # only what differs is sent
    s = sidebar(moment(["work", "idle", "idle"], here=1), "overview")
    s.data["agents"][0]["doing"] = "reading report.py"
    whole = s.output(34, 47)
    s.data["agents"][0]["doing"] = "running tests"
    part = s.output(34, 47)
    w.record(len(whole) > 1500 and any("running tests" in line for line in words(s)) and 0 < len(re.sub(r"\x1b\[[?0-9;]*[a-zA-Z]", "", part)) < 20 and s.output(34, 47) == "", "a change of one line sends that line, and no change sends nothing", repr(part))
    fails, s.sent = type("Fails", (type(s.screen),), {"changes": lambda *_: 1 / 0}), None
    real, s.drawing.picture = s.drawing.picture, lambda *args, **more: (lambda c: (setattr(c, "__class__", fails), c)[1])(real(*args, **more))
    plain_ = s.output(34, 47)
    s.drawing.picture = real
    w.record("Update not complete." in plain_ and "Working" in plain_ and s.screen is None and "running tests" in s.output(34, 47), "when that fails, the plain list comes instead, and the next picture is whole again", repr(plain_[:300]))
    w.record("\x1b[2J" not in whole + part and "\x1b[J" not in whole + part, "no picture clears the pane first")

    # how long it sleeps. A list that looked again every tenth of a second would show the same, and cost the computer all day
    class Clock:
        time, monotonic, __getattr__ = staticmethod(lambda: 1000.2), staticmethod(lambda: 50.0), lambda self, name: getattr(time, name)

    def sleeps(states, view="overview", cols=34, motion="lively", once=(), **facts):
        s = sidebar(moment(states), view, cols=cols)
        for a in s.data["agents"]:
            a.update(facts)
        s.chosen, s.due = {**s.chosen, "motion": motion}, 50.9
        s.picture(cols, 47)
        m.time, s.once = Clock(), dict(once)
        try:
            return round(s.pause(), 3)
        finally:
            m.time = time
    w.same("with nobody at work the list sleeps until its next look", [sleeps(["done", "idle", "needs"]), sleeps([])], [0.9, 0.9])
    w.same("with one at work it sleeps until the figure moves: twice a second, and a little more often at a desk", [sleeps(["work", "idle"]), sleeps(["work", "idle"], cols=120)], [0.3, 0.1])
    w.same("until the next look too where no figure moves: with motion still, with a quiet Claude, with one put away, in the List", [sleeps(["work"], motion="still"), sleeps(["work"], quiet=720), sleeps(["work"], away=True), sleeps(["work"], "list")], [0.9] * 4)
    w.same("and until the next pose of a figure that gets up: a frame of a finish is held twice as long as one of standing up to ask",
           [sleeps(["done"], once={"%0": ("finish", 1000.1)}), sleeps(["needs"], once={"%0": ("stand", 1000.1)})], [0.22, 0.06])

    # how long a figure that finishes is on its way: the same six frames everywhere, each held longer than those of one that stands up
    def on_its_way(kind, state, cols, motion):
        """Seconds from the start in which the figure has a pose that only the movement has, seconds until it is over, and the frames in their order."""
        s = sidebar(moment([state]), "overview", cols=cols)
        s.chosen, s.once = {**s.chosen, "motion": motion}, {"%0": (kind, 1000.0)}
        frames = []
        for step in range(0, 400):
            s.data["now"] = 1000.0 + step / 100
            frames.append(s.moment()["flourish"].get("%0", [kind, 0])[1])
        poses = [s.drawing.ONCE[kind][frame - 1] if frame else None for frame in frames]
        return round(sum(pose not in (None, s.drawing.ONCE[kind][-1]) for pose in poses) / 100, 2), round(sum(frame > 0 for frame in frames) / 100, 2), sorted(set(frames))
    ways = {(cols, motion): on_its_way("finish", "done", cols, motion) for cols in (34, 163) for motion in ("calm", "lively")}
    w.record(all(1.2 <= way <= 1.35 and 1.85 <= whole <= 2 and frames == list(range(7)) for way, whole, frames in ways.values()),
             "a figure that finishes is on its way for 1 to 1.5 seconds, in the sidebar and at its desk, calm and lively: its six frames, each held longer", str(ways))
    way, whole, frames = on_its_way("stand", "needs", 34, "lively")
    w.record(0.75 <= way <= 0.85 and 1.55 <= whole <= 1.65 and frames == list(range(11)), "one that stands up to ask takes as long as before", str((way, whole, frames)))
    w.same("with motion still neither of them moves", [on_its_way(kind, state, cols, "still")[2] for kind, state in (("finish", "done"), ("stand", "needs")) for cols in (34, 163)], [[0]] * 4)
    # The clock of a movement starts with its first picture. Between learning of the change and that picture the list asks tmux a few
    # times, and on a slow computer that took longer than the first frames last: the figure was found waving without having got up.
    # A key that waited meanwhile lays the list out as well, and nobody sees that picture.
    for state, kind in (("needs", "stand"), ("done", "finish")):
        s = sidebar(moment([state] * 9), "overview", rows=20)
        s.known, s.later, s.looking = {a["target"]: ("work", 0) if a["target"] == "%0" else (a["state"], a["since"]) for a in s.data["agents"]}, {}, True
        s.data["now"], s.due = s.data["agents"][0]["since"] + 1, time.monotonic() + 0.9
        s.alert()
        learned, before = dict(s.once), (s.beat()[1:], 0 <= s.pause() <= 0.9)
        s.scroll(True)
        s.picture(34, 20)
        s.data["now"] = 2000.0
        s.output(34, 20)
        first = s.moment()["flourish"].get("%0")
        s.data["now"] = 2000.0 + 1.5 * s.held(kind)
        w.same(f"a figure begins with its first frame ({kind}) at the first picture that you see, however long the list took to come to it and whatever key waited meanwhile, and goes on from there; until then the list neither fails nor waits for it",
               (learned, before, first, s.moment()["flourish"].get("%0"), s.once.get("%0")), ({"%0": (kind, None)}, ([0], True), [kind, 1], [kind, 2], (kind, 2000.0)))

    # a fault in the file that draws
    s = sidebar(moment(["work", "needs"]), "overview", "%1")
    good = s.drawing.picture
    s.drawing.picture = lambda *_, **__: 1 / 0
    fault = plain(s.output(34, 20))
    w.record("Update not complete." in fault and "Needs you" in fault and s.targets == [] and s.cursor is None, "when that file fails, the list shows every Claude with its status, and nothing is selected that you cannot see", fault)
    for key in "jkndxXvtrsc\r\t":
        if key not in "sc":
            s.key(key)
    s.typing = None
    s.drawing.picture = good
    w.record("Overview" in plain(s.output(34, 47)) + "\n" + "\n".join(words(s)) and s.screen, "no key ends the list then, and it is itself again when the fault is gone")

    # one table of keys
    told = m.__doc__[m.__doc__.index("In the sidebar:"):m.__doc__.index("With the mouse")]
    named = {"arrows": ("\x1b[A", "\x1b[B"), "Enter": ("\r",), "Esc": ("\x1b",), "Tab": ("\t",), "Shift+Tab": ("\x1b[Z",), "Ctrl+C": ("\x03",)}
    listed = {key for line in told.split("\n")[1:] for word in line[:18].replace(",", " ").split() for key in named.get(word, (word,) if len(word) == 1 else ())}
    said = [text for file in ("claude-sidebar", "claude-sidebar-views.py", "install.py") for text in re.findall(r"Urgent|\bMap\b|[Dd]ismiss\w*|Needs you \d+, ", (HERE.parent / file).read_text())]
    w.same("no word of the old list is left in what the program says", said, [])
    w.same("the help text names every key that the list knows, and no other", sorted(listed), sorted({**m.Sidebar.ALWAYS, **m.Sidebar.ON_A_ROW}))

    busy = sidebar(moment(MIXED), "overview")
    took = []
    for n in range(20):
        busy.data["now"] += 1
        started = time.perf_counter()
        busy.output(34, 47)
        took.append(time.perf_counter() - started)
    w.record(statistics.median(took) < 0.05, f"a picture of 12 Claudes in 47 rows is laid out, drawn and compared in {statistics.median(took) * 1000:.1f} ms", str(took))
    long = sidebar(moment(["needs", "work"], here=1), cursor="%0")          # made once: loading the file that draws is no part of drawing
    for label, sign in (("without a space", "x"), ("of short words", "ab ")):
        took = []
        for n in range(5):                      # another text each time, because one that was drawn before is remembered
            asks = moment(["needs", "work"], here=1)
            asks["agents"][0].update(why="Allow this command?", command=(str(n) + sign * 1500)[:1500])
            long.data = asks
            started = time.perf_counter()
            long.picture(34, 47)
            took.append(time.perf_counter() - started)
        w.record(statistics.median(took) < 0.05, f"a command of 1500 letters {label} is drawn in {statistics.median(took) * 1000:.1f} ms", str(took))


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
    long = "Look at the deploy of the shop and say what changed since the last look. " * 4
    crons = [{"prompt": "Look at the build again"}, {"prompt": "```\nmake check\n```"}, {"prompt": long}, {"prompt": " "}]
    fire("Stop", last_assistant_message="The build is green.", session_crons=crons)
    fire("SessionStart", source="resume")
    w.same("a conversation that comes back after a turn that it planned itself has the answer of that turn, and still no request of yours beside it",
           (task(), w.option(one, "task_old"), w.option(one, "said")), ("Total: 12 Why is this total wrong?", "1", "The build is green."))
    fire("UserPromptSubmit", prompt="Look  at the build\nagain")
    w.same("and what it planned is known again, so the next planned request is still not taken for yours", (task(), w.option(one, "task_old"), w.option(one, "said")),
           ("Total: 12 Why is this total wrong?", "1", "The build is green."))
    fire("Stop", last_assistant_message="Green again.", session_crons=crons)
    fire("UserPromptSubmit", prompt="| file | lines |\n| --- | --- |\n| a.py | 12 |")
    table = (task(), w.option(one, "task_old"), w.option(one, "said"))
    fire("Stop", last_assistant_message="Twelve lines.", session_crons=crons)
    fire("UserPromptSubmit", prompt=long + "Then say why the last one failed.")
    w.same("a request of yours is not taken for a planned one: neither a table, where a planned one is only a block of code, nor one that starts with the 240 signs of a planned one",
           (table, (task()[:18], w.option(one, "task_old"), w.option(one, "said"))), (("", "", ""), ("Look at the deploy", "", "")))
    big = "Go through the open points of the shop,\none after the other, and say what is new. " * 20
    fire("UserPromptSubmit", prompt="Write the report")
    fire("Stop", last_assistant_message="Report written.", session_crons=[*crons, {"prompt": f"{big[:1000]}… [+{len(big) - 1000} chars]"}])
    fire("UserPromptSubmit", prompt=big)
    planned = (task(), w.option(one, "task_old"), w.option(one, "said"))
    fire("UserPromptSubmit", prompt=big[:900] + "Then stop.")
    w.same("of a planned one with more than 1000 signs Claude Code names only the start: it is known again by that, and a request of yours that shares only a part of the start is not",
           (planned, (task()[:18], w.option(one, "task_old"), w.option(one, "said"))), (("Write the report", "1", "Report written."), ("Go through the ope", "", "")))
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
    w.same("just after midnight, a time of a few minutes ago is still that one, not the one of the coming evening",
           json.loads(w.ask_program("json.dumps([m.next_time(text, now) - now for now in [int(time.mktime((2026, 3, 3, 0, 1, 0, 0, 0, -1)))] for text in ('11:58pm', '23:58', 'Mon 11:58pm', '11:50pm', '12:03am')])")), [-180, -180, -180, 85740, 120])
    w.same("times are read as people write them; 0 where there is none, where it is cut off, or when it is a day or more away",
           [t if t > -10 ** 6 else 0 for t in times], [2700, 32400, 9000, -120, 36000] + [0] * 8)

    found = json.loads(w.ask_program("json.dumps([m.waits(['some answer', '  continuing automatically ' + text, '> '], now - 600, now, known)[1] - now for now in [int(time.mktime((2026, 3, 3, 15, 0, 0, 0, 0, -1)))] for text, known in "
                                     "(('at 3:40pm', 0), ('at 15:40', 0), ('in 5 minutes', 0), ('in 2h 10m', 0), ('in 1 hour and 5 minutes · esc to cancel', 0), ('in 5 minutes', now + 280), ('in 5 minutes', now - 300), ('in 5 minutes', now + 9000), "
                                     "('in 5 min…', 0), ('in a while', 0), ('in 3 days', 0), ('when the limit is over', 0), ('at noon', 0), ('at 25:00', 0), ('', 0), "
                                     "('in 2h 10…', 0), ('in 2h 1', 0), ('in 2h …', 0), ('in 1 hour, 5…', 0), ('in 1 hour and 5 min…', 0), ('in 1 hour 5 mi…', 0), ('in 2h 10…', now + 9120))])"))
    w.same("a wait says its end as a time or as how long it takes, and that does not move with every look", found[:8], [2400, 2400, 300, 7800, 3900, 280, -300, 300])
    w.same("said in any other way, or cut off, it is a wait whose end is not known", [t if t > -10 ** 6 else 0 for t in found[8:]], [0] * 14)
    rough = json.loads(w.ask_program("json.dumps([m.waits(['continuing automatically in ' + text], now, now, now + known)[1] - now for now in [1772546400] for text, known in "
                                     "(('2 hours', 9120), ('2h', 7300), ('2h 32m', 9120), ('2h 30m', 9120), ('2 hours', 18000))])"))
    w.same("a time that says less than what is known leaves that as it is, and one that really differs is taken", rough, [9120, 7300, 9120, 9000, 7200])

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
    for shows, end in (("in 2h 10m", 7800), ("some time later", 7200)):
        screen(two, "Some answer", "", "> ", f"  Continuing automatically {shows}")
        until(lambda: shows in w.inner("capture-pane", "-p", "-t", two))
        known_ = w.facts()["two"]
        w.record(known_["status"] == "paused" and known_["waits"] and abs(known_["until"] - time.time() - end) <= 90, f"a wait that Claude shows as '{shows}' is Paused, with the best time that is known", str(known_["until"] - time.time()))
    screen(two, "Some answer", "", "> ", f"  Continuing automatically at {clock(5400)}", "  esc to cancel")
    until(lambda: " at " in w.inner("capture-pane", "-p", "-t", two))
    w.same("one that still shows a time that is over needs you", known["one"]["status"], "needs")
    put("since", hour_ago, two)
    put("until", str(int(time.time()) - 302), two)
    known = w.facts()["two"]
    w.same("one that shows a later time than its error did still waits, for as long as it shows", (known["status"], known["state"], known["why"], known["since"], abs(known["until"] - shown - 5400) <= 61),
           ("paused", "work", "usage limit", int(hour_ago), True))
    w.open("alpha", CLAUDE_SIDEBAR_NOTIFY=str(told))
    w.type("\x1b[O")
    until(lambda: not w.focused())
    w.check("on screen a wait reads Paused", lambda: w.word("3 two") == "Paused")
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
    usual = {"theme": "dark", "motion": "lively", "ends": "auto", "for_you": "off"}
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
    chosen.write_bytes(b"# mine\ntheme = pink\nmotion=CALM   # less busy\nends\n\xff\xfe = no\nfor_you = \n=\nends = square\nshape = round\n")
    w.same("spoiled lines and unknown names are skipped", shown(), dict(usual, motion="calm", ends="square"))
    set_("motion", "still")
    set_("for_you", "on")
    w.same("your remarks and all other lines stay when one is changed", chosen.read_bytes(),
           b"# mine\ntheme = pink\nmotion = still  # less busy\nends\n\xff\xfe = no\nfor_you = on\n=\nends = square\nshape = round\n")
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
    started = time.thread_time()            # the time that this check itself works: the other groups run beside it, and on a busy computer the clock on the wall says more about them
    for text in ("[" * 300000, "`" * 300000, "For you:\n" * 30000, "- " * 150000, "For you:\n- ask:" + " " * 300000 + "x", "For you:\n" + "- ask: x\n" * 30000):
        m.left_for_you(text), m.plain(text, 240)
    took = time.thread_time() - started
    w.record(took < 3, f"answers made of 300,000 odd signs take {took:.2f} seconds of work together")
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

    # A Claude of the version before this one: nothing on its pane names a conversation, and its finish is not in the store
    for tab, seen, last in (("early", False, 600), ("read", True, 500), ("shut", False, 400), ("late", False, 300)):
        panes[tab] = w.inner("new-window", "-d", "-P", "-F", "#{pane_id}", "-t", "alpha:", "-n", tab, "-c", work, SLEEP)
        w.claude(panes[tab], "done", task=f"Work for {tab}", said="Did it", ago=last, seen=seen, sid="")
    before, known = today(), f"{panes['early']}:{os.getpid()}"
    found = w.facts()
    w.same("work that finished before an update is to check too: in For you, on its row and in the counts, and it counts for no day",
           ({tab: (found[tab]["status"], shelf().get(tab)) for tab in ("early", "shut")}, found["early"]["entry"], today(), {key: kept()["work"].get(known, {}).get(key) for key in ("since", "project", "title")}),
           ({"early": ("done", "finished"), "shut": ("done", "finished")}, known, before, {"since": int(options("since", tab="early")[0]), "project": "alpha", "title": "Work for early"}))
    w.same("and one whose answer you had read then stays Your turn", (status("read"), options("checked", tab="read") == options("since", tab="read"), "read" in shelf()), ("turn", True, False))
    w.inner("kill-window", "-t", panes["shut"])
    w.same("when its tab is closed it stays", shelf().get("shut"), "closed")
    fire("UserPromptSubmit", "early", prompt="Go on")
    w.same("the next request gives that work its conversation: it is at work again, and nothing else is kept", (shelf().get("early"), "talk-early" in kept()["work"], known in kept()["work"]), ("working", True, False))
    fire("Stop", "early", last_assistant_message="Did more")
    w.same("and its next finish takes the place of the one before", ([key for key, one in kept()["work"].items() if one["name"] == "early"], status("early")), (["talk-early"], "done"))
    do("m.edit_store(data['socket'], lambda kept: kept['work'].clear(), now)")
    raced = json.loads(w.ask_program(f"json.dumps((lambda data: (m.tmux('set', '-p', '-t', '{panes['late']}', '@claude_sid', 'talk-late', server=m.SERVER), m.facts(data, time.time()), [one['name'] for one in data['store']['work']])[-1])(m.load()))"))
    w.same("what a hook writes between the look and the store counts for more", ("late" in raced, [key for key, one in kept()["work"].items() if one["name"] == "late"]), (False, []))
    # an event that changes no status, such as a conversation that was made shorter, before the list has looked and after it
    for tab, seen, last in (("folded", False, 200), ("unlooked", False, 190), ("unlooked-read", True, 180)):
        panes[tab] = w.inner("new-window", "-d", "-P", "-F", "#{pane_id}", "-t", "alpha:", "-n", tab, "-c", work, SLEEP)
        w.claude(panes[tab], "done", task=f"Work for {tab}", said="Did it", ago=last, seen=seen, sid="")
        if tab == "folded":
            w.facts()
        fire("SessionStart", tab, source="compact")
    found, entries = w.facts(), lambda tab: [(one["id"], one["where"]) for one in w.facts()[""]["store"]["work"] if one["name"] == tab]
    w.same("after /compact such a Claude is there once: its work is still to check, also when the list had not looked yet, and an answer that you had read stays Your turn",
           {tab: (found[tab]["status"], [where for _, where in entries(tab)]) for tab in ("folded", "unlooked", "unlooked-read")},
           {"folded": ("done", ["finished"]), "unlooked": ("done", ["finished"]), "unlooked-read": ("turn", [])})
    finish("folded", "Go on")
    w.same("and so it is after its next finish", entries("folded"), [("talk-folded", "finished")])
    for tab in ("early", "read", "late", "folded", "unlooked", "unlooked-read"):
        w.inner("kill-window", "-t", panes[tab])
    do("m.edit_store(data['socket'], lambda kept: kept['work'].clear(), now)")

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
    race = do(f"m.put_away(data, '{panes['t4']}')", before="data['agents'][[a['window'] for a in data['agents']].index('t4')].update(status='work', stored='work', why='')")
    w.same("but not when it stopped just after the list looked, because then you have not seen that", (race, options("away", tab="t4")), ("It changed just now. Try it again", ("",)))
    since = options("since", tab="t4")[0]
    race = do(f"m.put_away(data, '{panes['t4']}')", before=f"m.tmux('set', '-p', '-t', '{panes['t4']}', '@claude_since', '{int(since) - 7}', server=m.SERVER)")
    w.same("nor when it stopped a second time in that moment", (race, options("away", tab="t4")), ("It changed just now. Try it again", ("",)))
    put("since", since, tab="t4")
    w.same("one that something stopped can be put away: it asks nothing", (away("t4"), w.facts()["t4"]["away"], watched()["t4"]), ("", True, "idle"))
    old = do(f"m.put_away(data, '{panes['t4']}')", before=f"data['agents'][[a['window'] for a in data['agents']].index('t4')].update(pid='99999999', status='idle', stored='idle', since=0), "
             f"m.tmux('set', '-p', '-t', '{panes['t4']}', '@claude_pid', '99999999', server=m.SERVER)")
    w.same("also one of which only an earlier Claude in its tab left something", (old, options("away", tab="t4")), ("", ("99999999",)))
    put("pid", str(os.getpid()), tab="t4")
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
    for label, footer in (("", "  Esc to cancel"), (", also where a narrow pane cuts the last line of the question short", "  Esc to can…"), (", or where it cuts it without a sign", "  Enter to confirm · Esc to c")):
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
    for label, lines in (("that shows something else than Claude's last line", ("Building the site", "step 3 of 9")), ("that is empty", ()),
                         ("whose last line says how to close it", ("Settings", "Esc to close")), ("whose last line says how to clear it", ("Search", "Esc to clear")), ("of a command that waits for a key", ("step 3 of 9", "Press Esc to continue"))):
        screen("t5", *lines)
        until(lambda: w.inner("capture-pane", "-p", "-t", panes["t5"]).split("\n")[:2] == [*lines, ""][:2])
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
    os.utime(mine / f"{panes['t5']}.lock", (long_ago, long_ago))
    fire("PostToolBatch", "t5", tool_calls=[])
    w.record(time.time() - (mine / f"{panes['t5']}.lock").stat().st_mtime < 60, "a lock says when it was last used, so the one of a Claude that is at work is never an old one")
    ask()
    w.open("alpha")
    there = lambda name: sorted(str(path.relative_to(old_ones / name)) for path in (old_ones / name).rglob("*"))
    all_ = ["for-you.json", "panes", "panes/%0.json", "panes/%0.lock"]
    w.check("when a list starts, what Claudes left 14 days ago in another tmux goes, and your notes there stay",
            lambda: [there(name) for name in ("demo-0123abcd", "noted-0123abcd", "young-0123abcd", "no-store-0123abcd", "something-else")] == [[], ["for-you.json"], all_, [], all_]
            and not (old_ones / "demo-0123abcd").exists() and "Old request" not in (old_ones / "noted-0123abcd/for-you.json").read_text() and "Mine" in (old_ones / "noted-0123abcd/for-you.json").read_text())
    own = home / "own-home"                 # a home folder of its own, because the lists of the other groups clean up in the one that all share
    kept_ = [own / f".local/state/claude-sidebar/{name}/panes/{pane}.{end}" for name, pane in (("demo-0123abcd", "%0"), (mine.parent.name, panes["t1"])) for end in ("json", "lock")]
    for path in kept_:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}")
        os.utime(path, (long_ago, long_ago))
    link_tmux_files(own)
    w.start(w.program + " list", HOME=str(own))
    until(lambda: not kept_[0].exists() and w.view(), 9)
    w.same("but nothing goes of the tmux that the list is in: a Claude that has been open for weeks keeps its file and its lock", [path.exists() for path in kept_], [False, False, True, True])
    w.open("alpha")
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
        # Claudes of the version before this one, whose status claude-comeback puts back: see below. The list never saw the last one there.
        moments = {}
        for tab, seen, last in (("api", False, 600), ("twin", False, 600), ("guide", True, 500), ("bills", False, 400)):
            panes[tab] = w.inner("new-window", "-d", "-P", "-F", "#{pane_id}", "-t", "alpha:", "-n", tab, "-c", work, SLEEP)
            w.claude(panes[tab], "done", "The same title", ago=last, seen=seen, sid="")
            moments[tab] = int(w.option(panes[tab], "since"))
            if tab == "guide":
                w.facts()
        w.inner("kill-server")
        until(lambda: w.inner("list-sessions") is None)
        w.session("gamma", "home", "one", folder=work)
        w.facts()
        w.same("a tmux that was just started again gets time to bring conversations back", [kept()["work"][key]["closed"] for key in ("talk-t9", "talk-t11")], [0, 0])
        panes = {"back": w.inner("list-panes", "-t", "gamma:one", "-F", "#{pane_id}")}
        fire("SessionStart", "back", source="resume", session_id="talk-t9")
        fire("Stop", "back", session_id="talk-t9", last_assistant_message="One")          # as another program does that puts the status back
        # The process that each of them had. The one called twin had the same title and finished in the same second, but as another process.
        for tab, pid, apart in (("api", os.getpid(), 1), ("twin", 1, 0), ("guide", os.getpid(), 1), ("bills", os.getpid(), 1)):
            panes[tab] = w.inner("new-window", "-d", "-P", "-F", "#{pane_id}", "-t", "gamma:", "-n", tab, "-c", work, SLEEP)
            fire("SessionStart", tab, source="resume")
            since = moments[tab] + apart
            w.inner("set", "-p", "-t", panes[tab], "@claude_state", "done", ";", "set", "-p", "-t", panes[tab], "@claude_since", since, ";",
                    "set", "-p", "-t", panes[tab], "@claude_seen", since if tab == "guide" else "", ";", "set", "-p", "-t", panes[tab], "@comeback_was", f"{pid} {since}")
        found = w.facts()
        there = lambda *tabs: sorted((one["id"], one["where"]) for one in found[""]["store"]["work"] if one["name"] in tabs)
        w.same("work that finished before an update and comes back after a restart is there once, with its conversation, also when the list had never seen it",
               ([found[tab]["status"] for tab in ("api", "bills")], there("api", "bills"), [found[tab]["entry"] for tab in ("api", "bills")]),
               (["done", "done"], [("talk-api", "finished"), ("talk-bills", "finished")], ["talk-api", "talk-bills"]))
        w.same("an answer that you had read before the update stays Your turn then too", (found["guide"]["status"], options("checked", tab="guide"), "talk-guide" in kept()["work"]), ("turn", options("since", tab="guide"), False))
        w.same("two Claudes are never taken for one: the entry of another process stays by itself", (len([one for one in kept()["work"].values() if not one["sid"]]), found["twin"]["entry"]), (1, "talk-twin"))
        for tab in ("api", "twin", "guide", "bills"):
            w.inner("kill-window", "-t", panes[tab])
        do("m.edit_store(data['socket'], lambda kept: [kept['work'].pop(key) for key, one in list(kept['work'].items()) if key not in ('talk-t9', 'talk-t11')], now)")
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

    # what d shows of it
    socket = w.inner("display", "-p", "#{socket_path}")
    why_not = lambda tab: w.ask_program(f"m.changed_since('{panes[tab]}', '{socket}')[0]").strip()
    check()
    ask()
    git("switch", "-qc", "third")
    w.same("d says so when another branch is open since the request", why_not("one"), "No changes to show: another branch is open there now.")
    git("switch", "-q", "main")
    simple = home / "repositories/simple"
    simple.mkdir()
    fire("SessionStart", "four", source="startup", cwd=simple)
    ask("four", cwd=simple)
    w.same("and when the folder is not under Git", why_not("four"), "No changes to show: this folder is not under git.")
    for name, text in (("-", "in the file called minus"), ("p", "in p"), ("q", "in q")):
        (shop / name).write_text(text + "\n")
    w.start(f"{w.program} changes {panes['one']}", TMUX=w.hook_env(panes["one"])["TMUX"], PATH=held["PATH"], SLOW="0.4", GIT_PAGER="sed -n p")
    w.check("a pager that ends by itself leaves the changes in sight until a key, however long Git takes", lambda: "+in q" in w.screen() and "Press a key to close this." in w.screen(), 25)
    w.record("+in the file called minus" in w.screen(), "and a new file with the name - is shown as every other", w.screen())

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

    def press(col, times):
        row = 2 if col else 1               # inside the frame the bar is the first row
        for _ in range(times):
            w.type(f"\x1b[<0;{col + 8};{row}M\x1b[<0;{col + 8};{row}m")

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
    w.check("the sidebar and your tmux open side by side", lambda: w.view() == "List" and w.coloured("Needs you", PEACH) and "READY" in w.screen())
    w.check("links with a hidden address are passed on to the terminal", lambda: "hyperlinks" in (w.frame("show", "-sv", "terminal-features[90]") or ""))
    framed = (feed("framed"), colour(), copied("two"), select(35, 2), select(35, 3), clicks("framed", 35))
    for label, a, b in zip((f"all {len(keys)} key tests give identical bytes", "exact colours are kept", "copying reaches the clipboard",
                            "double-click selects a word", "triple-click selects a line", "programs receive quick clicks identically"), framed, plain_):
        w.same(label, a, b)
    w.check("the sidebar is 34 columns", lambda: w.width() == 34)
    for cols, rows in ((210, 55), (160, 50)):
        w.term("resize-window", "-t", "term", "-x", cols, "-y", rows)
        w.check(f"still 34 in a window of {cols} columns", lambda: w.frame("display", "-p", "#{window_width}") == str(cols) and w.width() == 34)
    until(lambda: w.view() == "List")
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
    w.check("Ctrl+Shift+S hides the sidebar", lambda: w.hidden() and not w.coloured("Needs you", PEACH))
    w.type(HIDE)
    w.check("and shows it again at 34 columns", lambda: w.coloured("Needs you", PEACH) and w.width() == 34)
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
    settings.write_text("theme = light\nends = perhaps\n# secret-plan\n")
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
    other = folder / "other-disk"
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
        other = folder / "other-disk-locked"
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
    said = run().stdout
    now = contents(folder)
    w.record(all(f"goes, because it is ours: {line}" in said for line in ("bind a run-shell", "initial-command = shell:", "keybind = ctrl+shift+s=")) and "so does the comment above it: # Claude sidebar: Ctrl-a a moves" in said,
             "a line once added by hand is named when it goes", said)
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

    # What of yours only names the sidebar
    theirs = lambda command, **more: {"hooks": [{"type": "command", "command": command, **more}]}
    named_too = {".tmux.conf": "# the claude-sidebar goes left\nset -g mouse on\n# Claude sidebar: my own key\nbind S run-shell \"$HOME/.local/bin/claude-sidebar set theme light\"\nbind -n M-g run-shell \"$HOME/.local/bin/claude-sidebar next\"\n",
                 ".config/ghostty/config.ghostty": "font-size = 14\n# not for the claude sidebar\nkeybind = ctrl+shift+y=text:claude-sidebar\n",
                 ".claude/settings.json": json.dumps({"model": "opus", "hooks": {"Stop": [theirs("~/bin/log-claude-sidebar.sh"), theirs("~/bin/log.sh --after claude-sidebar", timeout=3)], "PostToolUse": [dict(theirs("echo after claude-sidebar"), matcher="Bash")],
                                                                              "SessionEnd": [theirs("~/bin/claude-sidebar-hook hook"), theirs("claude-sidebar watch")]}}, indent=2) + "\n"}
    folder, run = home("named-too", named_too, SETUP_SYSTEM="Linux")
    run()
    first, checked = contents(folder), run("check")
    w.record(all(first[name].startswith(named_too[name]) for name in (".tmux.conf", ".config/ghostty/config.ghostty")) and first[".claude/settings.json"].count("sidebar") == 5 + 11 and not checked.returncode,
             "a line, a comment or a hook of your own that names the sidebar stays when you install, and check has nothing to say about it", first[".tmux.conf"][:600] + checked.stdout)
    said = run("uninstall").stdout
    w.same("also when you uninstall, byte for byte", contents(folder), named_too)
    w.record(all("note     " + text in said for text in ("~/.tmux.conf keeps your own line that names claude-sidebar: bind S run-shell", "~/.config/ghostty/config.ghostty keeps your own line that names claude-sidebar: keybind = ctrl+shift+y",
             "~/.claude/settings.json keeps your own hook for PostToolUse that names claude-sidebar: echo after claude-sidebar")), "which names them, because they may call what is gone", said)
    with_hand = {".claude/settings.json": json.dumps({"hooks": {"Stop": [theirs("$HOME/.local/bin/claude-sidebar hook"), theirs("say done")]}}, indent=2) + "\n"}
    folder, run = home("hook-by-hand", with_hand, SETUP_SYSTEM="Linux")
    run()
    w.same("a hook of ours that was added by hand is replaced, not doubled", contents(folder)[".claude/settings.json"].count("claude-sidebar"), 11)

    # Which Python starts the program: its first line names one
    folder, _ = home("python")
    program, pythons = folder / ".local/bin/claude-sidebar", w.home / "pythons"
    with_ = lambda **more: lambda *args: subprocess.run([sys.executable, str(TOOL / "install.py"), *args], env=dict(ENV, HOME=str(folder), SETUP_SYSTEM="Linux", **more), capture_output=True, text=True)
    first_line = lambda: program.read_text().split("\n", 1)[0]
    for name in ("mine", "other", "env/bin", "with space", "old", "stand-in", "conda/envs/shop/bin", "conda/bin", "gone", "bad-end", "mise"):
        (pythons / name).mkdir(parents=True)
    for name in ("mine", "other", "with space", "env/bin", "conda/envs/shop/bin", "conda/bin"):
        (pythons / name / "python3").symlink_to(os.path.realpath(sys.executable))
    for name in ("conda/envs/shop/conda-meta", "conda/conda-meta", "conda/condabin"):
        (pythons / name).mkdir()
    (pythons / "env/pyvenv.cfg").write_text("home = /usr/bin\n")
    (pythons / "linked").mkdir()
    (pythons / "linked/python3").symlink_to(pythons / "env/bin/python3")
    for name, does in (("old", 'case "$*" in *executable*) echo "$0";; *) echo 3 8;; esac'), ("gone", "echo 'libpython3.11.so.1.0: cannot open shared object file' >&2\nexit 127"), ("bad-end", "echo 3 11\nexit 1"), ("stand-in", f"exec '{pythons}/other/python3' \"$@\"")):
        script = pythons / name / "python3"
        script.write_text(f"#!/bin/sh\n{does}\n")
        script.chmod(0o755)
    named = lambda name: f"#!{pythons}/{name}/python3 -IS"
    path = lambda *names: os.pathsep.join([*(str(pythons / name) for name in names), ENV["PATH"]])
    run = with_(PATH=path("env/bin", "other"), VIRTUAL_ENV=str(pythons / "env"))
    run()
    if os.path.exists("/usr/bin/python3"):
        w.same("the program is started with the system's own Python, whatever is first on the PATH", first_line(), "#!/usr/bin/python3 -IS")
    program.write_text(program.read_text().replace(first_line(), named("mine"), 1))
    said = run("check")
    w.same("a Python that is named there already stays, and check is content with it from inside a virtual environment that is switched on", (said.returncode, "up to date" in said.stdout, run().returncode, first_line()),
           (0, True, 0, named("mine")))
    (pythons / "mine/python3").unlink()
    w.same("when that one is gone, check says so and installing names another", (run("check").returncode, run().returncode, first_line() != named("mine"), run("check").returncode), (1, 0, True, 0))
    program.write_text(program.read_text().replace(first_line(), named("env/bin"), 1))
    w.same("one in a virtual environment does not stay", (run("check").returncode, run().returncode, "/env/" in first_line()), (1, 0, False))
    program.unlink()
    run = with_(PATH=path("env/bin", "linked", "conda/envs/shop/bin", "with space", "old", "gone", "other"), SETUP_PYTHON="/nowhere/python3", VIRTUAL_ENV=str(pythons / "env"))
    w.same("without a good one of the system it takes the first on the PATH that is no part of an environment, also not through a link, has no space in its path, starts, and is new enough",
           (run().returncode, first_line(), run("check").returncode), (0, named("other"), 0))
    w.same("and the program runs with it", subprocess.run([str(program), "set", "theme"], env=dict(ENV, HOME=str(folder)), capture_output=True, text=True).stdout.split(), "theme = dark # dark, light, plain, none".split())
    program.unlink()
    run = with_(PATH=path("stand-in"), SETUP_PYTHON="/nowhere/python3")
    w.same("of a script that starts another Python it names that Python, because a Mac takes no script in that line", (run().returncode, first_line().startswith("#!/") and "stand-in" not in first_line(), run("check").returncode), (0, True, 0))
    program.unlink()
    asked = ("import sys\nsys.dont_write_bytecode = True\nsys.path.insert(0, sys.argv.pop(1))\nimport settings_files\n"
             "print([settings_files.good_python(path + '/python3') for path in sys.argv[1:]])")
    ask = lambda *names: subprocess.run([sys.executable, "-c", asked, str(TOOL.parent), *(str(pythons / name) for name in names)], env=dict(ENV, HOME=str(folder)), capture_output=True, text=True).stdout.strip()
    w.same("one that cannot start is no good one, also when its message has a number like that of a version, nor is one that says a version and then fails, or one in an environment of conda; the base of conda stays",
           ask("gone", "bad-end", "conda/envs/shop/bin", "conda/bin", "other"), "[False, False, False, True, True]")
    if shutil.which("cc"):                  # mise puts links to its own program on the PATH, which then starts the Python that you chose
        source = pythons / "mise/mise.c"
        source.write_text(f'#include <unistd.h>\nint main(int n, char **words) {{ words[0] = "{pythons}/other/python3"; return execv(words[0], words); }}\n')
        built = subprocess.run(["cc", "-o", str(pythons / "mise/mise"), str(source)], capture_output=True, text=True)
        (pythons / "mise/python3").symlink_to("mise")
        run = with_(PATH=path("mise"), SETUP_PYTHON="/nowhere/python3")
        w.same("of a link to a program with another name it names the Python that this one starts", (built.returncode, run().returncode, first_line().startswith("#!/") and "/mise/" not in first_line(), run("check").returncode), (0, 0, True, 0))
        program.unlink()
    paths = [ENV["PATH"], path("mine")]         # those that the installer is started with here
    if not any(os.path.exists(place + "/python3") for place in PLACES):
        (pythons / "env/bin/tmux").symlink_to(TMUX)
        few = os.pathsep.join([str(pythons / "env/bin"), ENV["HOME"] + "/bin", str(folder / ".local/bin")])
        paths.append(few)
        run = with_(PATH=few, SETUP_PYTHON="/nowhere/python3")
        done = run()
        w.same("with no good Python at all it says so and changes nothing, although nothing else is missing", (done.returncode, [line[:40] for line in done.stdout.splitlines() if line.startswith("MISSING")], program.exists()),
               (1, ["MISSING  No Python 3.9 or newer was found"[:40]], False))

    finds = "import sys\nsys.dont_write_bytecode = True\nsys.path.insert(0, sys.argv.pop(1))\nimport settings_files\nprint(settings_files.find('claude'), settings_files.find_ghostty())"
    found = [subprocess.run([sys.executable, "-c", finds, str(TOOL.parent)], env=dict(ENV, HOME=str(folder), PATH=one), capture_output=True, text=True).stdout.split() for one in paths]
    w.same("the installer finds the stand-ins for Claude Code and Ghostty in these checks, and never starts yours", found, [[ENV["HOME"] + "/bin/claude", ENV["HOME"] + "/bin/ghostty"]] * len(paths))
    without = ("import sys\nsys.dont_write_bytecode = True\nsys.path.insert(0, sys.argv.pop(1))\nimport install\ninstall.find_ghostty = lambda: None\n"
               "print(*(message for must, message in install.needs() if not must), sep='\\n')")
    said = subprocess.run([sys.executable, "-c", without, str(TOOL)], env=dict(ENV, HOME=str(folder)), capture_output=True, text=True).stdout
    w.record("Ghostty was not found." in said and "no notifications yet" in said, "without Ghostty it says that the sidebar does not open by itself, and that no notification comes in another terminal", said)
    folder, _ = home("no-ghostty")
    alone = ("import runpy, sys\nsys.dont_write_bytecode = True\nprogram = sys.argv[1]\nsys.argv[:] = sys.argv[1:]\nsys.path.insert(0, sys.argv[0].rsplit('/', 2)[0])\n"
             "import settings_files\nsettings_files.find_ghostty = lambda: None\nrunpy.run_path(program, run_name='__main__')")
    plain = lambda *what: subprocess.run([sys.executable, "-c", alone, str(TOOL / "install.py"), *what], env=dict(ENV, HOME=str(folder), PATH=ENV["PATH"].replace(ENV["HOME"] + "/.local/bin", "/nowhere")), capture_output=True, text=True).stdout
    said = plain(), plain("uninstall")
    w.record("To see it: open a terminal and type claude-sidebar." in said[0] and "Removed" in said[1] and not any("uit Ghostty" in one for one in said), "and its last lines do not tell you to quit a Ghostty that is not there", "\n".join(said))
    folder, run = home("last-lines", SETUP_SYSTEM="Linux")
    program, load_ = folder / ".local/bin/claude-sidebar", "claude-sidebar reload ; tmux source-file ~/.tmux.conf"
    last = lambda: run().stdout.split("\n\n", 1)[-1].splitlines()
    fresh = last()
    program.write_text("#!/usr/bin/python3\n# the version before the file that draws\n")
    (program.parent / "claude-sidebar-views.py").unlink()
    first = last()
    program.write_text(program.read_text() + "# another version\n")
    second = last()
    letters = [any(re.search(r"\bx marks .*X closes.*\bd shows .*\bn goes .*\bs makes ", line) for line in lines) for lines in (fresh, first, second)]
    w.same("after an update its last lines begin with what loads it into the open windows, and a first install begins with opening the terminal",
           [(load_ in lines[0], lines[0].startswith("To see it: "), any(load_ in line for line in lines)) for lines in (fresh, first, second)], [(False, True, True), (True, False, True), (True, False, True)])
    w.same("only an update from the version with other letters says which letters do something else now, and so does the README", (letters, "`x` marks work as checked" in (TOOL / "README.md").read_text(encoding="utf-8")), ([False, True, False], True))
    line = 'export PATH="$HOME/.local/bin:$PATH"'
    w.record(line in said[0] and line in (TOOL / "README.md").read_text(encoding="utf-8"), "where ~/.local/bin is not on the PATH it gives the line that adds it, and so does the README", said[0])

    # The folder of Claude Code's settings that CLAUDE_CONFIG_DIR names
    folder, run = home("claude-elsewhere", SETUP_SYSTEM="Linux", CLAUDE_CONFIG_DIR=str(w.home / "homes/claude-elsewhere/claude work"))
    ours = lambda files: sorted(name for name, text in files.items() if name.endswith("settings.json") and "claude-sidebar" in text)
    w.same("the hooks go into the folder that CLAUDE_CONFIG_DIR names, and ~/.claude is not made", (run().returncode, run("check").returncode, ours(contents(folder)), (folder / ".claude").exists()), (0, 0, ["claude work/settings.json"], False))
    run("uninstall")
    w.same("and uninstalling takes them out there", contents(folder), {})
    folder, run = home("claude-moved", dict(mine, **{"claude work/settings.json": '{\n  "model": "haiku"\n}\n'}), SETUP_SYSTEM="Linux")
    run()
    before = ours(contents(folder))
    run = with_(CLAUDE_CONFIG_DIR=str(folder / "claude work"))
    w.same("installed without the variable and uninstalled with it, no hook of ours is left in either folder, and your own lines are in both",
           (before, run("uninstall").returncode, contents(folder)), ([".claude/settings.json"], 0, dict(mine, **{"claude work/settings.json": '{\n  "model": "haiku"\n}\n'})))
    run()
    with_()()
    both = ours(contents(folder))
    run("uninstall")
    w.same("also when it was installed both ways", (both, ours(contents(folder))), ([".claude/settings.json", "claude work/settings.json"], []))
    folder, run = home("claude-first", {"private/settings.json": '{\n  "model": "haiku"\n}\n'}, SETUP_SYSTEM="Linux")
    for name in ("claude work", "private", "claude work"):
        with_(CLAUDE_CONFIG_DIR=str(folder / name))()
    before = ours(contents(folder))
    w.same("installed with the variable and uninstalled without it, no hook of ours is left in any folder that it named, and no note about them",
           (before, run("uninstall").returncode, contents(folder)), (["claude work/settings.json", "private/settings.json"], 0, {"private/settings.json": '{\n  "model": "haiku"\n}\n'}))
    folder, run = home("claude-shared", {".local/state/claude-sidebar/default-0123abcd/for-you.json": "text"}, SETUP_SYSTEM="Linux", CLAUDE_CONFIG_DIR=str(w.home / "homes/claude-shared/work"))
    for name in ("work", ".claude"):
        (folder / name).mkdir()
    (folder / "work/settings.json").symlink_to(folder / ".claude/settings.json")
    installed, there, done = run(), ours(contents(folder)), run("uninstall")
    w.same("where two folders share their settings through a link, uninstalling comes to its end, with what the sidebar kept, and the link still leads to settings",
           (installed.returncode, there, done.returncode, done.stderr, contents(folder)), (0, [".claude/settings.json", "work/settings.json"], 0, "", {name: "{}\n" for name in (".claude/settings.json", "work/settings.json")}))
    for name, value, why in (("quoted", "~/.claude-work", "it is not a whole path"), ("relative", "work", "it is not a whole path"), ("outside", str(w.home / "nowhere-claude"), "it lies outside this home folder")):
        folder, run = home("claude-unused-" + name, SETUP_SYSTEM="Linux", CLAUDE_CONFIG_DIR=value)
        said = [run(*what).stdout for what in ((), ("check",), ("--dry-run",))]
        there = ours(contents(folder))
        said.append(run("uninstall").stdout)
        w.record(there == [".claude/settings.json"] and all(f"CLAUDE_CONFIG_DIR names {value}, which is not used here, because {why}" in text for text in said) and not contents(folder),
                 f"a folder that the variable names and that is not used is named each time, with the reason: {name}", str((there, said)))
    chosen = w.home / "homes/claude-in-settings/work"
    folder, run = home("claude-in-settings", {".claude/settings.json": json.dumps({"env": {"CLAUDE_CONFIG_DIR": str(chosen)}})}, SETUP_SYSTEM="Linux")
    said, followed = run("check").stdout, with_(CLAUDE_CONFIG_DIR=str(chosen))("check").stdout
    w.record(f"names another folder for Claude Code, {chosen}," in said and "names another folder" not in followed, "and so is one that the settings of Claude Code name, until the variable names it too", said + followed)
    folder, run = home("claude-in-damaged", {".claude/settings.json": "{ not json"}, SETUP_SYSTEM="Linux", CLAUDE_CONFIG_DIR=str(w.home / "homes/claude-in-damaged/work"))
    done = run(), run("check")
    w.same("where the variable names another folder, damaged settings in ~/.claude are no reason to stop", ([(one.returncode, one.stderr) for one in done], contents(folder)[".claude/settings.json"]), ([(0, "")] * 2, "{ not json"))
    (w.home / "account/.claude-work").mkdir(parents=True)
    (w.home / "account-link").symlink_to(w.home / "account")
    who = ("import pwd, sys, types\nsys.dont_write_bytecode = True\npwd.getpwuid = lambda _: types.SimpleNamespace(pw_dir=sys.argv[2])\nsys.path.insert(0, sys.argv[1])\n"
           "import settings_files\nprint(settings_files.CLAUDE)")
    of = lambda home_, account, folder="account/.claude-work": subprocess.run([sys.executable, "-c", who, str(TOOL.parent), str(account)], env=dict(ENV, HOME=str(home_), CLAUDE_CONFIG_DIR=str(w.home / folder)),
                                               capture_output=True, text=True).stdout.strip()
    w.same("a home folder that is reached through a link is not taken for a trial: a folder outside it that the variable names is used, and in a trial it is not",
           [of(w.home / "account-link", w.home / one, "elsewhere-claude") for one in ("account", "homes")], [str(w.home / "elsewhere-claude"), str(w.home / "account-link/.claude")])
    w.same("and a folder that lies in it under its real name counts as inside it, in a trial too", [of(w.home / "account-link", w.home / one) for one in ("account", "homes")], [str(w.home / "account/.claude-work")] * 2)
    real = w.home / "real-claude"
    real.mkdir()
    (real / "settings.json").write_text('{"model": "opus"}\n')
    folder, run = home("claude-outside", SETUP_SYSTEM="Linux", CLAUDE_CONFIG_DIR=str(real))
    run()
    there = ours(contents(folder))
    run("uninstall")
    w.same("in a trial with another home folder, one outside it that an inherited variable names stays as it is", (there, contents(real)), ([".claude/settings.json"], {"settings.json": '{"model": "opus"}\n'}))
    noted = w.home / "real-noted"           # a home folder that was copied for a trial has our notes with it, and they name the real folders
    folder, run = home("notes-copied", SETUP_SYSTEM="Linux")
    run()
    for name in (".claude/settings.json", ".config/ghostty/config.ghostty"):
        (noted / name).parent.mkdir(parents=True)
        shutil.copy(folder / name, noted / name)
    (noted / ".config/tmux").mkdir()
    shutil.copy(folder / ".tmux.conf", noted / ".config/tmux/tmux.conf")
    before = contents(noted)
    (folder / ".local/share/agentic-dev-setup").mkdir(parents=True, exist_ok=True)
    for name, one in (("claude-folders.json", ".claude"), ("config-folders.json", ".config")):
        (folder / ".local/share/agentic-dev-setup" / name).write_text(json.dumps({"claude-sidebar": [str(noted / one)]}))
    done = run("uninstall")
    w.same("nor does uninstalling there touch the folders outside it that our own notes name, as in a copy of your home folder", (done.returncode, done.stderr, contents(folder), contents(noted) == before, len(before)), (0, "", {}, True, 3))
    start = ("import importlib.machinery, importlib.util, os, sys, tempfile\nsys.dont_write_bytecode = True\nloader = importlib.machinery.SourceFileLoader('suite', sys.argv[1])\n"
             "suite = importlib.util.module_from_spec(importlib.util.spec_from_loader('suite', loader))\nloader.exec_module(suite)\nleft = 'CLAUDE_CONFIG_DIR' in os.environ\n"
             "with tempfile.TemporaryDirectory(dir=sys.argv[2]) as folder:\n    suite.installer(os.path.realpath(folder))\nsys.exit(left or not suite.RESULTS or not all(suite.RESULTS))\n")
    told = w.home / "yours"                 # your own Claude Code and Ghostty, which write down that they were started
    told.mkdir()
    for name in ("claude", "ghostty"):
        (told / name).write_text(f"#!/bin/sh\necho {name} >> '{told}/started'\necho 9.9.9\n")
        (told / name).chmod(0o755)
    for name in ("look", "claude-menu", "claude-comeback", "terminal-fixes"):
        yours = w.home / ("claude-of-" + name)
        yours.mkdir()
        done = subprocess.run([sys.executable, "-c", start, str(TOOL.parent / name / "tests/run.py"), str(w.home)],
                              env=dict(ENV, PATH=str(told) + os.pathsep + ENV["PATH"], CLAUDE_CONFIG_DIR=str(yours)), capture_output=True, text=True)
        w.record(not done.returncode and not list(yours.iterdir()), f"the checks of {name} leave out the folder that the variable names, and nothing of theirs is written there", (done.stdout + done.stderr)[-1500:])
    w.record(not (told / "started").exists(), "nor do they start your own Claude Code or Ghostty", (told / "started").exists() and (told / "started").read_text())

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

    # what the files themselves bring along
    unused = {}
    for path in (Path(w.program), Path(w.program).parent / "claude-sidebar-views.py", HERE / "demo.py", Path(__file__).resolve()):
        tree = ast.parse(path.read_text())
        brought = {(one.asname or one.name).split(".")[0] for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom)) for one in node.names}
        unused[path.name] = sorted(brought - {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)})
    w.same("the program, its drawing file, the demo and these checks import no module that they do not use", unused, {name: [] for name in unused})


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
            elif code == 39:                    # the four that tmux sends, and the program never
                fg = ""
            elif code == 49:
                bg = ""
            elif code in (22, 23, 24, 27):
                on = "".join(set(on) - set({22: "bd", 23: "i", 24: "u", 27: "r"}[code]))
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
    """Which of the rules that hold for every picture this one breaks: its size, blue only for "here" (the word, and the bar at the left
    edge of the row that the keyboard is on), no red, a status word only in its own colour, and whatever the keyboard is on in view.
    grid: the picture as cells. Nothing found is an empty list."""
    out = []
    on = next(((y0, y1) for y0, y1, what in spans if what == cursor), (0, 0)) if cursor is not None else (0, 0)
    if len(grid) != rows or any(sum(v.wide(sign) for sign in "".join(cell[0] for cell in row)) != cols for row in grid):
        out.append("size")
    colour = lambda role: v.LOOKS[theme][role] if theme in ("dark", "light") else {"dim": "white", "text": "", "ground": ""}.get(v.PLAIN[role], v.PLAIN[role])
    if theme != "none":
        for y, row in enumerate(grid):
            text, run = "".join(cell[0][:1] or " " for cell in row), ""
            for x, (sign, fg, bg, _) in enumerate(row + [(" ", "", "", "")]):
                if fg == colour("HERE") and (sign.strip() or run):
                    run += sign
                elif run:
                    out += ["blue"] * (run.strip() != "here" and not (run == "▌" and x == 1 and on[0] <= y < on[1]))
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
HEADER = re.compile(r" ?(Overview +List +For you( \d+)?|Over List For( \d+)?|O L F( \d+)?|[OLF])? *((\d+ needs? you|Nothing needs you|\d+ with status not known)( {3}\d+ working)?( {3}\d+ paused)?( {3}\d+ to check)?)? *"
                    r"((Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d+ [A-Z][a-z][a-z])? *(\d\d:\d\d)?")
FOOT = re.compile(r"[ndxvft] (next who needs you|needs you|changes|done with it|done|checked|bring it back|back|next view|view|whole window|window|note|back to the sidebar)"
                  r"|\d+ put away|\S+ (a|Space)|keys to this list|keys to the list|keys here|menu|.*…")


def lost(v, data, view, text, spans, spots, cols, rows, short=()):
    """Which of the rules about words this picture breaks. Nothing found is an empty list.
      header    every part of the first row is whole or not there: nothing is written over something else, nothing is cut; the three
                views are all named, in full, by four letters or by one, and below 7 columns only the open one
      foot      the same for the rows of keys, where a cut ends in "…"
      status    every Claude that is in view whole has its whole status word
      question  one that needs you and is in view shows the start of its question; on a desk all of it, or a sign that it goes on;
                in the short form (short: who is drawn so) the word permission is enough for one that asks for a permission, and
                in a single row its name is enough
      figure    one in the short form has no figure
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
        if a["target"] in short:
            mine = next((one for one in v.Facts(data).shown if one["id"] == a["target"]), None)
            alone = bool(mine) and span[1] - span[0] == v.short_card(v.Dry(v.Screen(cols, rows)), 0, mine, 0)      # the form for a single row: its name
            out += ["figure"] * any(sign in words for sign in "█▛▜▌▐")
            out += ["question"] * (not alone and not ("permission" in words if a["kind"] == "permission" and a["why"].split()[0] not in words else a["why"].split()[0] in words))
        elif state == "needs" and a["why"] and (whole or (rows >= 8 and not said)):
            asked = (a["why"] + " " + a["command"]).split()
            if asked[0] not in words or (desks and not all(word in words for word in asked) and not any(line.endswith("…") for line in lines)):
                out.append("question")
    for y, x0, x1, what in spots if desks and high else ():
        if what.startswith("desk-") or what == "put-away":
            for line in (line.ljust(cols + 2) for line in text[y + 1:y + high - 1]):
                out += ["spill"] * bool(line[x1 - 2:x1 + 2].strip() or line[x0 + 1].strip() or line[x0] not in " ▎")
    return sorted(set(out))


def only_the_end(c):
    """Who needs you and has only the end of a card in view, under the upper edge, without the name. They count as out of sight."""
    return {what for y0, _, what in c.spans if what in c.asks and y0 < 2 and c.shown and c.asks[what][2] - c.shown <= 2}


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
    found, drawn, short = [], 0, 0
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
                broken = faults(v, theme, [cells(line) for line in c.lines()], cols, rows, c.spans, cursor) + lost(v, data, view, c.text(), c.spans, c.spots, cols, rows, c.short) + ["past: " + text for text in cut_[:1]]
                short += bool(c.short)
            except Exception as error:
                broken = ["error: %s: %s" % (type(error).__name__, error)]
            if broken:
                found.append(("%d Claudes, %s, %dx%d, %s, on %s" % (n, view, cols, rows, theme, cursor), broken))
    done()
    return found, drawn, short


def more_pictures(w, v, m, draw, kept, claude, with_, grid_of):
    """What the pictures say in moments that the stored ones do not cover: every check here draws without starting the program."""
    here = lambda data, *options: draw_here(v, data, *options)
    words = lambda data, *options: " ".join(" ".join(here(data, *options, "--text")).split())
    lines_with = lambda text, word: [i for i, line in enumerate(text) if word in line]

    # narrow panes: how much waits for you, and whole names
    lost_ = []
    for total in (1, 11, 120):
        for view in ("overview", "list", "foryou"):
            data = kept("one")
            data["store"]["notes"] = [dict(kept("ordinary")["store"]["notes"][0], id=f"n{n}") for n in range(total)]
            for cols in range(18, 61):
                row = here(data, "--view", view, "--size", f"{cols}x30", "--text")[0]
                lost_ += [(total, view, cols, row)] * (not re.search(rf"(For you|For|F)\W? ?\b{total}\b", row))
    w.same("in a pane of 18 to 60 columns the first row always says how much is for you", lost_[:4], [])
    text = [line.strip() for line in here(kept("limit"), "--size", "24x47", "--text")]
    w.same("without a figure a name that is whole on a row of its own gets that row, also where only 'here' or nothing stands beside it",
           ("checkout-tests" in text, "changelog-script" in text, [line for line in text if re.search(r"\w-?…", line) and "”" not in line and "architec…" not in line]), (True, True, []))
    text = [line.strip() for line in here(kept("limit"), "--size", "24x34", "--text")]
    w.record(any("changelog-s…" in line for line in text), "in a pane without a row to spare it stays beside its status word, cut", "\n".join(text))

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
           {"the Overview": (5, 0, ["↑ N needs you, above"], [True, False]), "the whole window": (1, 0, ["↑↓ N desks out of sight"], [True, False]), "For you": (5, 0, ["↑ N need you, N more abo"], [True, False])})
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
    # the bar on the keyboard's row of the List
    wrong, bars = [], 0
    for name, data, cursors in (("ordinary", kept("ordinary"), ("%1", "%2", "%4", "%5", "$1:@3")), ("busy", kept("busy"), ("%1", "%6", "%8", "%14")), ("one", kept("one"), ("%1",)), ("five", crowd(5), ("%2", "%3"))):
        roomy = len(v.Facts(data).all) <= 6
        for theme in ("dark", "light", "plain", "none"):
            for cursor in cursors:
                on, off = (v.picture(data, 34, 47, "list", theme, "still", 0, one) for one in (cursor, None))
                (y0, y1), (z0, z1) = (next(((a, b) for a, b, what in c.spans if what == cursor), (0, 0)) for c in (on, off))
                needs = "Needs you" in " ".join(on.text()[y0:y1])
                want = ("▌", "NAME") if needs else ("▌", "HERE") if roomy or theme in ("plain", "none") else (" ", "PICKED")
                edge = {(on.cells[y][0][0], on.cells[y][0][1 if on.cells[y][0][0].strip() else 2]) for y in range(y0, y1)}
                moved = [row for row in off.text()[z0:z1] if row[1:] not in [mine[1:] for mine in on.text()[y0:y1]]] or y1 == y0       # the keyboard's row may say more: its request
                others = [y for y in range(1, 44) if not y0 <= y < y1 and on.cells[y][0][0] == "▌"]
                bars += want[0] == "▌"
                wrong += [(name, theme, cursor, sorted(edge), moved, others)] * (edge != {want} or bool(moved) or bool(others))
    w.record(not wrong and bars >= 40, f"in the List the row that the keyboard is on has a bar down its left edge in {bars} of 48 pictures of four looks: in the colour of the word here, and a bright one on a row that needs you; "
             "no text of the row moves by a column for it, and no other row has it. Only in a list without cards, in a look with areas, the band alone marks it, as the approved picture has it",
             "\n".join(map(str, wrong[:8])))
    for cursor, data in (("%2", kept("ordinary")), ("%6", kept("busy"))):
        c = v.picture(data, 34, 47, "list", "dark", "still", 0, cursor)
        y0, y1 = next((y0, y1) for y0, y1, what in c.spans if what == cursor)
        warm = "Needs you" in " ".join(c.text()[y0:y1])
        w.same(f"in the List, a card of one that needs you keeps its tint and gets the bar of the keyboard: {cursor}", (warm, {cells(line)[0][0] for line in c.lines()[y0 + 1:y1 - 1]}), (True, {"▌"}))
    solid = []
    for name, cursor in (("ordinary", "%1"), ("ordinary", "%2"), ("ordinary", "%4"), ("ordinary", "%5"), ("one", "%1")):
        c = v.picture(kept(name), 34, 47, "list", "none", "still", 0, cursor)
        y0, y1 = next((y0, y1) for y0, y1, what in c.spans if what == cursor)
        seen = words_of(grid_of(c.lines()))
        solid += [(name, cursor, seen[y0 - 1], seen[y1])] * bool(set(seen[y0 - 1] + seen[y1]) & set("▄▀") or {row[0] for row in seen[y0:y1]} != {"▌"})
    w.same("without colour the bar alone marks the keyboard's row of the List, on a row that needs you and on any other: no solid half rows above and below it, which read as a broken frame", solid, [])

    # scrolling
    for view, cursor in (("overview", None), ("overview", "%11"), ("list", None), ("list", "%11")):
        for rows in (20, 26, 33, 40):
            data = kept("busy")
            c = v.picture(data, 34, rows, view, "dark", "lively", 0, cursor)
            text, everyone = c.text(), [a for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"] if view == "list" or not a["away"]]
            seen = [what for y0, y1, what in c.spans if what.startswith("%") and y0 >= 1 and y1 <= rows - 2]
            tabs = set(c.order) - {what for _, _, what in c.spans} - {a["target"] for a in everyone} if view == "list" else ()          # without a Claude
            out, edges = [a for a in everyone if a["target"] not in seen], [line for line in text if re.match(" [↑↓]", line)]
            counted, needing = [sum(map(int, re.findall(r"\d+", line))) for line in edges if re.search(r"\d+ (Claudes?|needs? you|finished|more)", line)], sum(int(n) for line in edges for n in re.findall(r"(\d+) needs? you", line))
            w.record(bool(edges) == bool(out) and needing == sum(a["status"] == "needs" for a in out) and len(counted) == len(edges) and sum(counted) == len(out) + len(tabs),
                     f"a scrolled picture says how many need you out of sight, and the numbers in its edge rows are together all Claudes and other tabs that are not in view: {view}, {rows} rows, on {cursor}", f"{len(seen)} of {len(everyone)}\n" + "\n".join(text))
            cut_ = [text[y] for y0, y1, what in c.spans if what.startswith("%") and what not in seen for y in range(max(y0, 1), min(y1, rows - 2)) if text[y].strip() and not re.match(" [↑↓]", text[y])]
            w.same(f"and nothing of a Claude that is not in view whole is drawn: {view}, {rows} rows, on {cursor}", cut_, [])
    # one that needs you whose card the lower edge cuts
    c = v.picture(kept("busy"), 24, 27, "overview", "dark", "still")
    text, span = c.text(), next(((y0, y1) for y0, y1, what in c.spans if what == "%10"), (0, 0))
    w.same("a Claude that needs you whose card does not fit whole is drawn in the short form: status word, time, name, and what it asks, with the command, in the rows that are free there, without a figure",
           (c.short, [" ".join(line.split()) for line in text[span[0]:span[1]]]), ({"%10"}, ["Needs you 1m", "changelog-script", "Allow this command?", "git log", "v2.3.0..v2.4.0"]))
    w.same("the row that says who is out of sight does not count it", [line.strip() for line in text if re.match(" [↑↓]", line)], ["↓ 3 finished, 5 more"])
    w.same("a click on it is about that Claude", {c.under(x, y)[1] for y in range(*span) for x in (0, 5, 23)}, {"%10"})
    c = v.picture(with_("busy", "%10", kind="question", why="Which of the two tags is the last release, v2.3.0 or v2.4.0-rc1, and should the notes name both?", command=""), 34, 18, "overview", "dark", "still")
    span = next(((y0, y1) for y0, y1, what in c.spans if what == "%10"), (0, 0))
    w.same("one that asks a question has it there: on two lines where no more rows are free, the second one cut", [" ".join(line.split()) for line in c.text()[span[0]:span[1]]],
           ["Needs you changelog-script 1m", "Which of the two tags is the", "last release, v2.3.0 or v2.4.…"])
    # a card that is taller than the rows that are there, or the only thing that would be in view: the short form before a card cut in two
    rows_of = lambda c, one: [" ".join(line.split()) for y0, y1, what in c.spans if what == one for line in c.text()[y0:y1]]
    edge_rows = lambda c: [line.strip() for line in c.text() if re.match(" [↑↓]", line)]
    c = v.picture(kept("busy"), 34, 9, "overview", "dark", "still")
    w.same("a card that needs you and is taller than the rows that are there is drawn in the short form too, with its whole question, not cut off in the middle of it: busy at 34x9",
           (c.short, c.part, rows_of(c, "%6"), edge_rows(c)), ({"%6"}, 0, ["Needs you signup-form 14m", "Should a wrong email block the", "form, or only warn?"], ["↓ 1 needs you, 8 more below"]))
    c = v.picture(kept("busy"), 34, 12, "overview", "dark", "still")
    w.same("and the next one that needs you then has the rows for its own short form, and is not counted: busy at 34x12",
           (c.short, c.part, rows_of(c, "%10"), edge_rows(c)), ({"%6", "%10"}, 0, ["Needs you changelog-script 1m", "Allow this command?", "git log v2.3.0..v2.4.0"], ["↓ 3 finished, 5 more below"]))
    c = v.picture(kept("busy"), 34, 11, "overview", "dark", "still")
    w.same("with one row for what it asks, a permission says that word: the start of its question would say no more: busy at 34x11", (c.short, rows_of(c, "%10")), ({"%6", "%10"}, ["Needs you changelog-script 1m", "permission"]))
    asks = dict(kind="question", why="Which of the two tags is the last release, v2.3.0 or v2.4.0-rc1?", command="")
    for cols, rows, facts, want in ((34, 8, {}, ["Needs you retry-webhooks 2m", "permission"]), (34, 9, asks, ["Needs you retry-webhooks 2m", "Which of the two tags is the", "last release, v2.3.0 or v2.4.…"]),
                                    (24, 14, {}, ["Needs you 2m", "retry-webhooks", "Allow the edit to", "config/retry.yml?"]), (24, 12, {}, ["Needs you 2m", "retry-webhooks", "Allow the edit to", "config/retry.yml?"]),
                                    (24, 9, {}, ["Needs you 2m", "retry-webhooks", "permission"]), (24, 12, asks, ["Needs you 2m", "retry-webhooks", "Which of the two", "tags is the last", "release, v2.3.0 or…"]),
                                    (24, 14, asks, ["Needs you 2m", "retry-webhooks", "Which of the two", "tags is the last", "release, v2.3.0 or", "v2.4.0-rc1?"])):
        c = v.picture(with_("ordinary", "%2", **facts), cols, rows, "overview", "dark", "still")
        w.same(f"the first card is no exception: where it does not fit whole, the name and what it asks stand there in the short form, without half a figure: {cols}x{rows}, {'a question' if facts else 'a permission'}",
               (c.short, c.part, rows_of(c, "%2")), ({"%2"}, 0, want))
    c = v.picture(kept("busy"), 34, 9, "overview", "dark", "still", 0, "%6")
    w.same("the card that the keyboard is on stays the card, as far as it goes, and a question that the lower edge cuts says that it goes on", (c.short, c.part, [line.split()[-2:] for line in rows_of(c, "%6")[1:3]]), (set(), 1, [["signup-form", "14m"], ["wrong", "email…"]]))
    c = v.picture(crowd(20), 20, 32, "overview", "dark", "still")
    w.same("three that need you, the second and the third in the short form, each with its own name and what it asks: 20 Claudes at 20x32",
           (sorted(c.short), [rows_of(c, one) for one in ("%8", "%0")], edge_rows(c)), (["%0", "%8"], [["Needs you 59m", "price-alerts", "The export can", "group invoices", "by client or by…"], ["Needs you 3m", "checkout-discou…", "Should the", "discount be tak…"]], ["↓ 3 finished"]))
    # nobody else is out of sight: the row under the short forms does not read as if somebody were
    pair = moment(["needs", "needs"])
    pair["agents"][0].update(kind="question")
    pair["agents"][1].update(kind="permission", why="Allow this command?", command="git log --oneline v2.3.0..v2.4.0")
    pair.update(zone=0, keyboard=True, home="/srv")
    c = v.picture(pair, 34, 18, "overview", "dark", "still")
    w.same("when the short form brings the last Claude into view, the row under it says that the whole card is below, in quiet text, and not that more are",
           (sorted(c.short), edge_rows(c), {cell[1] for cell in c.cells[c.text().index(" ↓ whole card below") if " ↓ whole card below" in c.text() else 0][1:10]}), (["%0"], ["↓ whole card below"], {"QUIET_TEXT"}))
    # rows that are left over under the short forms go to what they ask, from the top down, and then to a name that is cut
    wordy = dict(kind="question", command="", why="Two of the old release notes name a tag that no longer exists. Should the script skip those releases, list them at the end under a heading "
                 "of their own, or stop and ask you for the right tag each time it meets one, which can be twenty times in a row?")
    # how many words of what it asks, from the first one on, stand in the rows of this Claude
    asked_ = lambda c, one, data: (lambda words, mine: next((n for n in range(len(words), -1, -1) if " ".join(words[:n]) in mine), 0))(
        (claude(data, one)["why"] + " " + claude(data, one)["command"]).split(), " ".join(" ".join(rows_of(c, one)).replace("…", " ").split()))
    data = with_("busy", "%10", **wordy)
    c = v.picture(data, 34, 28, "overview", "dark", "still")
    w.same("where rows are free under it, the short form has the whole question, however long, and not two lines of it: 52 words at 34x28", (c.short, asked_(c, "%10", data), rows_of(c, "%10")[-1]), ({"%10"}, 52, "times in a row?"))
    c = v.picture(data, 34, 22, "overview", "dark", "still")
    at = next(y for y, line in enumerate(c.text()) if line.startswith(" ↓"))
    w.same("where they are not enough for all of it, it fills them down to the row that closes the band, and its last line says that it goes on: 34x22",
           (c.short, 20 < asked_(c, "%10", data) < 52, rows_of(c, "%10")[-1][-1], c.text()[at - 1][:3], next(y1 for _, y1, what in c.spans if what == "%10") == at - 1), ({"%10"}, True, "…", "▀▀▀", True))
    both = with_("busy", "%6", **wordy)
    c = v.picture(both, 34, 21, "overview", "dark", "still")
    w.same("the first of two gets the rows first, and the second keeps its own short form: 34x21", (c.short, asked_(c, "%6", both), rows_of(c, "%10")), ({"%6", "%10"}, 52, ["Needs you changelog-script 1m", "Allow this command?", "git log v2.3.0..v2.4.0"]))
    named = with_("busy", "%10", name="Write the change log for the next release")
    c = v.picture(named, 34, 19, "overview", "dark", "still")
    w.same("a name that is cut beside the time gets a second row, as beside a figure, when what it asks is all there and a row is still free: 34x19", (c.short, rows_of(c, "%10")),
           ({"%10"}, ["Needs you Write the change 1m", "log for the next r…", "Allow this command?", "git log v2.3.0..v2.4.0"]))
    c = v.picture(named, 34, 18, "overview", "dark", "still")
    w.same("and what it asks comes before that: 34x18", (c.short, rows_of(c, "%10")), ({"%10"}, ["Needs you Write the change l… 1m", "Allow this command?", "git log v2.3.0..v2.4.0"]))
    c = v.picture(kept("ordinary"), 34, 7, "overview", "dark", "still")
    w.same("in a pane with a single row for the list, the one that needs you is there by its name, not as the first row of its card: ordinary at 34x7",
           (c.short, c.part, [" ".join(line.split()) for line in c.text()[1:4]]), ({"%2"}, 0, ["▄" * 34, "Needs you retry-webhooks 2m", "↓ 1 finished, 3 more below"]))
    less, grew = [], 0
    for name, data in (("busy", kept("busy")), ("a long question second", with_("busy", "%10", **wordy)), ("a long question first", both), ("a long command", with_("busy", "%10", command="git log --oneline --decorate v2.3.0..v2.4.0 -- src/ docs/ tests/ | sort | uniq -c | head -40"))):
        for cols in (24, 30, 34, 41):
            before = {}
            for rows in range(8, 61):
                c = v.picture(data, cols, rows, "overview", "dark", "still")
                now = {one: asked_(c, one, data) for one in c.short}
                less += [(name, cols, rows, one, before[one], now[one]) for one in now if now[one] < before.get(one, 0)]
                grew += sum(now[one] > before.get(one, 99) for one in now)
                before = now
    # As long as it is in the short form. A card that fits whole is the whole card, as the design draws it: it has its question whole, a long
    # command on eight narrower lines, and when the card before it comes to fit whole, the one after it can go out of sight.
    w.same("a taller pane never says less of what a Claude in the short form asks than a lower one, and often more: 24 to 41 columns, 8 to 60 rows, also with a long question and a long command", (less[:6], grew > 40), ([], True))
    wrong, short_, full, apart = [], 0, 0, 0
    long_ = with_("busy", "%6", kind="permission", why="Allow this command?", command="git log --oneline --decorate --graph v2.3.0..v2.4.0 -- src/ docs/ tests/ | sort | uniq -c | head -40")
    for name, data in (("busy", kept("busy")), ("12", crowd(12)), ("20", crowd(20)), ("long", long_)):
        everyone = data.get("agents") or [a for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"]]
        needs, shown = [a["target"] for a in everyone if a["status"] == "needs" and not a["away"]], v.Facts(data).shown
        for cols in (20, 24, 28, 34, 46) if name != "long" else (24, 34):
            for rows in range(8, 48):
                for theme, top in (("dark", 0), ("plain", 0) if rows % 2 else ("dark", 7)):
                    c = v.picture(dict(data, keyboard=True), cols, rows, "overview", theme, "still", 0, None, True, True, top)
                    text, seen = c.text(), {what: (y0, y1) for y0, y1, what in c.spans}
                    edges = [line for line in text if re.match(" [↑↓]", line)]
                    told = sum(int(n) for line in edges for n in re.findall(r"(\d+) needs? you", line))
                    edge, up = next((y for y, line in enumerate(text) if re.match(" ↓", line)), 0), any(re.match(" ↑", line) for line in text)
                    blank = next((n for n in range(edge) if text[edge - 1 - n].strip()), 0)            # the free rows right above the row that says who is below
                    rows_for = lambda one, most=1, two=False: v.short_card(v.Dry(c), 0, next(a for a in shown if a["id"] == one), most, two)
                    least = min((rows_for(one) for one in needs if one not in seen), default=99)
                    halved = [one for one in needs if one in seen and one not in c.short and edge and 1 + up <= seen[one][0] < edge < seen[one][1] and rows_for(one) <= edge - seen[one][0]]
                    short_, full = short_ + bool(c.short), full + bool(set(needs) & set(seen) - c.short)
                    bad = [("counted and drawn", told != len([one for one in needs if one not in seen or one in only_the_end(c)]) and rows >= 8 and bool(edges)), ("not one that needs you", not c.short <= set(needs)), ("without scrolling", bool(c.short) and not c.most),
                           ("rows were free", bool(re.search(r"↓ \d+ needs? you", " ".join(edges))) and blank - 1 >= least), ("a card cut in two", bool(halved)),
                           ("a row was free for more of what it asks, or for its name", blank >= 1 and not up and any(rows_for(one, 99, True) > seen[one][1] - seen[one][0] for one in c.short)),
                           ("a figure", any(sign in " ".join(text[seen[one][0]:seen[one][1]]) for one in c.short for sign in "█▛▜")),
                           ("not tinted", theme == "dark" and any(cell[2] != "WARM" for one in c.short for y in range(*seen[one]) for cell in c.cells[y])),
                           ("no bar", theme == "plain" and any(c.cells[y][0][0] != "▎" for one in c.short for y in range(*seen[one])))]
                    if theme == "dark" and not top and rows >= 12 and name in ("busy", "12") and cols in (24, 34, 46):          # the keyboard is elsewhere: the free row above the last rows makes no card short
                        away_ = v.picture(dict(data, keyboard=False, prefix="Ctrl-b"), cols, rows, "overview", theme, "still")
                        apart += 1
                        bad.append(("short for a free row", away_.short != c.short))
                    wrong += [(name, cols, rows, theme, top, [what for what, is_ in bad if is_])] * any(is_ for _, is_ in bad)
    w.record(not wrong and short_ > 100 and full > 500 and apart > 150, f"in {short_} pictures of 20 to 46 columns a Claude that needs you is in the short form: only where its card is cut, never while its card fits "
             f"(nor for the free row above the last rows while the keyboard is elsewhere: {apart} pictures), never counted as out of sight as well, never cut in two where the short form has room, "
             "on the ground of the others that need you, none is left out while the rows for its short form are free, and none says less than all it asks, or has its name cut, while a row is free under it", f"{short_} short, {full} with a full card\n" + "\n".join(map(str, wrong[:8])))
    w.same("an edge row that names a status says how many more Claudes are on its side, without the last word where the pane is too narrow for it, and only the first number in a narrower one still",
           {cols: [line.strip() for line in here(kept("busy"), "--size", f"{cols}x20", "--text") if re.match(" [↑↓]", line)] for cols in (34, 26, 20)},
           {34: ["↓ 3 finished, 5 more below"], 26: ["↓ 3 finished, 5 more"], 20: ["↓ 3 finished"]})
    below = {}
    for away in (False, True):
        data = with_("busy", "%11", status="needs", stored="needs", kind="", why="stopped: server error", command="", away=away)
        below[away] = [line.strip() for line in here(data, "--view", "list", "--size", "34x16", "--text") if re.match(" [↑↓]", line)]
    w.same("a Claude that stopped with an error and that you put away is counted there, but not as one that needs you", below, {False: ["↓ 3 need you, 8 more below"], True: ["↓ 2 need you, 9 more below"]})
    wrong, drawn = [], 0
    for which in ("ordinary", "busy", "one", "back"):
        for view in ("overview", "list", "foryou"):
            for cols in (34, 50):
                for rows in range(12, 48, 3):
                    for top in (0, 3, 7, 99):
                        data = kept(which)
                        c = v.picture(data, cols, rows, view, "dark", "still", 0, None, True, True, top)
                        claudes = {a["target"]: a["status"] for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"]}
                        out = set(c.order) - {what for _, _, what in c.spans} | only_the_end(c)
                        out = out & set(claudes) if view == "overview" else out          # what else is in the Overview is counted in its own block
                        edges, drawn = [line for line in c.text() if re.match(" [↑↓]", line)], drawn + 1
                        if sum(int(n) for line in edges for n in re.findall(r"\d+", line)) != len(out) or sum(int(n) for line in edges for n in re.findall(r"(\d+) needs? you", line)) != sum(claudes.get(one) == "needs" for one in out) \
                                or any("Claude" in line for line in edges) and not all(one in claudes for one in out) and len(edges) == 1:
                            wrong.append((which, view, cols, rows, top, edges, sorted(out)))
    w.record(not wrong and drawn > 1000, f"and in {drawn} pictures of all three views, scrolled or not, those numbers are together everything of the list that is not in view: also work, notes and tabs without a Claude, and nothing that is still there in part, but for a card that needs you of which only the end is there",
             "\n      ".join(map(str, wrong[:8])))
    # A long command scrolled over the upper edge: whose it is has to be in view, or it is counted as above
    two = with_("busy", "%6", kind="permission", why="Allow this command?", command="git log --oneline --decorate --graph v2.3.0..v2.4.0 -- src/ docs/ tests/ | sort | uniq -c | head -40")
    wrong, drawn, nameless = [], 0, 0
    names = {one["id"]: one["name"] for one in v.Facts(two).all if one["state"] == "needs" and not one["away"]}
    for view in ("list", "overview"):
        for cols in (28, 34, 46, 60):
            for rows in range(11, 27):
                for top in range(1, 40):
                    c = v.picture(two, cols, rows, view, "dark", "still", 0, None, True, True, top)
                    text, drawn = c.text(), drawn + 1
                    up = next((line for line in text[:3] if re.match(" ↑", line)), "")
                    for y0, y1, what in c.spans:
                        if what in names and c.shown and y0 < 2:
                            seen = "".join("".join(text[2:max(y1, 2)]).split())
                            if names[what][:8] not in seen:
                                nameless += 1
                                wrong += [(view, cols, rows, top, up, text[2])] * ("need" not in up)
    w.record(not wrong and nameless > 100, f"in {drawn} pictures of the List and the Overview, scrolled row by row, a question or a command that stands there without the name of its Claude is counted in the row above it ({nameless} times)",
             "\n      ".join(map(str, wrong[:8])))
    text = v.picture(kept("one"), 34, 22, "overview", "dark", "still", 0, None, True, True, 3).text()
    w.record(text[1].strip() == "↑ more above" and "checkout-tests" in " ".join(text), "the only Claude, scrolled three rows, is not counted as another one above", "\n".join(text))
    empty, drawn = [], 0
    for which, widths, facts in (("one", range(20, 61), {}), ("quiet", range(20, 61), {}), ("ordinary", range(20, 61), {}), ("ordinary", (24, 34, 45), {"command": ". /srv/shop/env-setup.sh -f"})):
        data = with_(which, "%2" if facts else None, **facts)
        for cols in widths:
            for rows in range(8, 61):
                c = v.picture(data, cols, rows, "overview", "dark", "still", 0)
                broken, drawn = lost(v, data, "overview", c.text(), c.spans, c.spots, cols, rows, c.short), drawn + 1
                empty += [(which, cols, rows, broken)] * bool(broken)
    w.record(not empty and drawn > 6000, f"{drawn} pictures of one Claude alone, of a quiet moment and of the ordinary one, at 20 to 60 columns and 8 to 60 rows, break no rule about their words: "
             "no pane is empty because its only Claude, or the first, is one row too tall", "\n      ".join(map(str, empty[:8])))
    edge = {}
    for label, data, view, rows, cursor, top in (("two that need you", kept("busy"), "overview", 40, "%11", 0), ("one that needs you", kept("ordinary"), "overview", 20, "%5", 0),
                                                 ("one that finished", kept("busy"), "list", 30, None, 9), ("others", kept("busy"), "overview", 40, None, 0)):
        c = v.picture(data, 34, rows, view, "dark", "lively", 0, cursor, True, True, top)
        edge[label] = [("".join(cell[0] for cell in row).strip(), {(fg, on) for sign, fg, _, on in row if sign.strip()}) for row in grid_of(c.lines()) if re.match(" [↑↓]", "".join(cell[0] for cell in row))
                       and not re.search(r"\d Claudes? above", "".join(cell[0] for cell in row))]
    w.same("the row that says who is out of sight uses the words of the first row and of For you, in the colour of that status, and counts the others: as Claudes where they are nothing else", edge,
           {"two that need you": [("↑ 2 need you, above", {(v.DARK["w_needs"], "b")})], "one that needs you": [("↑ 1 needs you, 2 more above", {(v.DARK["w_needs"], "b")})],
            "one that finished": [("↓ 1 finished, 2 more below", {(v.DARK["w_done"], "b")})], "others": [("↓ 3 Claudes below", {(v.DARK["BODY"], "b")})]})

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
    off, cut_short = [], 0
    for which in ("ordinary", "busy"):
        things = lambda rows: (lambda c: ([what for _, _, what in c.spans if not what.startswith(("%", "put-away"))], re.findall(r"↓ (\d+) more, in For you", " ".join(c.text()))))(v.picture(kept(which), 163, rows, "overview", "dark", "still", 0))
        everything = things(200)[0]
        for rows in range(11, 60):
            shown_, said = things(rows)
            cut_short += bool(said)
            off += [(which, rows, len(shown_), said, len(everything))] * (len(shown_) + sum(map(int, said)) != len(everything) or len(said) > 1)
    w.record(not off and cut_short > 30, f"in windows of 11 to 59 rows the things that its list shows and the number in its last row are together all of the list, which was too long in {cut_short} of them", "\n".join(map(str, off[:8])))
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
    w.same("in a narrow pane the view names first move together, and then every name is cut to four letters: all three are always named, each width in one way, and the count stays",
           forms, {cols: {(names[0], gap, names[1], gap, names[2], counted)} for cols in range(20, 41)
                   for names, gap, counted in [(full, 3, True) if cols >= 29 else (full, 2, True) if cols >= 27 else (full, 1, True) if cols >= 25 else (short, 1, True)]})
    w.same("beside the short names the number on For you is there from 18 columns on, also one of two digits, so that a narrow pane says how much waits",
           {cols: re.sub("[\ue0b6\ue0b4]", " ", here(kept("busy"), "--size", f"{cols}x12", "--view", "list", "--text")[0]).split() for cols in (17, 18, 20, 22, 24, 26)},
           {17: ["Over", "List", "For"], 18: ["Over", "List", "For", "11"], 20: ["Over", "List", "For", "11"], 22: ["Over", "List", "For", "11"], 24: ["Over", "List", "For", "11"], 26: ["Overview", "List", "For", "you", "11"]})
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

    wrong, spaced = [], 0
    for n in range(3000):                           # the same for names of several words
        name = "".join(rng.choice("abcdefgh検é") * rng.randint(1, 12) + rng.choice("   -_./") for _ in range(rng.randint(2, 7)))[:-1]
        first, later = rng.randint(2, 30), rng.randint(2, 30)
        lines, rest = v.split_name(name, first, later), name
        if (len(lines) < 5 and "".join(lines).replace(" ", "") != name.replace(" ", "")) or any(v.width(line) > (later if i else first) or line != line.strip() for i, line in enumerate(lines)):
            wrong.append(("not whole, too wide, or a space at an end of a line", name, first, later, lines))
        for i, line in enumerate(lines[:-1]):
            reach, at_space = min(max(v.fitting(rest, later if i else first), 1), len(rest) - 1), rest[len(line):][:1] == " "
            wrong += [("broken in a word", name, first, later, lines)] * (not at_space and line[-1] not in marks and any(rest[at] == " " or at > 1 and place(rest, at) for at in range(1, reach + 1)))
            rest, spaced = rest[len(line):].lstrip(), spaced + at_space
    w.record(not wrong and spaced > 1500, f"a name of several words is broken at a space or after such a sign, whichever comes last in the row, and the space is left out: 3000 made-up names, {spaced} breaks at a space", str(wrong[:3]))
    w.same("a dot inside a number is no place to break it where there is another", [v.split_name(*one) for one in (("release 2.0 notes", 10), ("release 2.0 notes", 12), ("v2.10", 3))], [["release", "2.0 notes"], ["release 2.0", "notes"], ["v2.", "10"]])
    w.same("a space before a hyphen is only taken where there is no other, so that no line starts with it", v.split_name("run the tests -v twice", 14), ["run the", "tests -v twice"])
    w.same("and an early space is passed over where the end of the name would be cut for it", v.name_lines("abc a abcdefghijkl abc abcdefgh", 17, 24)[1], (2, 0))
    w.same("a break at a space counts as a good one, and a name that is cut is cut at its end", [v.name_lines("fix the login page today", room) for room in (24, 18, 9)],
           [(["fix the login page today"], (0, 0)), (["fix the login page", "today"], (1, 0)), (["fix the", "login pa…"], (3, 7))])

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
            bare_ = lambda text: text.replace(" ", "")
            if bare_("".join(lines)) != bare_(name) and not (lines[-1].endswith("…") and bare_(name).startswith(bare_("".join(lines))[:-1])):
                wrong.append((label, cols, rows, "not the name: something is written over it, or a part is missing", lines))
            for i, line in enumerate(lines[:-1]):           # a place after a sign counts where the rest of the name then fits in the lines that follow
                least = 2 if lines[-1].endswith("…") else max(2, len(rest) - (len(lines) - i - 1) * room)
                at_space = rest[len(line):][:1] == " "
                if line[-1] not in marks and not at_space and any(place(rest, at) or rest[at] == " " for at in range(least, len(line) + 1)):
                    wrong.append((label, cols, rows, "broken in a word", lines))
                rest = rest[len(line):].lstrip()
                wrong += [(label, cols, rows, "a line starts with the sign", lines)] * (rest[:1] in tuple(marks))
            free = len(above) - above.index(word) - len(word) - (a["state"] == "needs") if word in above else 0       # beside the status word, on the row above
            if lines[0][-1] not in marks and name[len(lines[0]):][:1] != " " and "".join(lines) != lines[0] != name and tail and beside.rstrip().endswith(tail) and v.tail_of(a) <= free and not above[above.index(word) + len(word):].strip():
                wrong.append((label, cols, rows, "broken in a word although here and the time fit beside the status word", lines, above, beside))
            if tail and not (beside.rstrip().endswith(tail) or above.rstrip().endswith(tail)):
                wrong.append((label, cols, rows, "here and the time end neither the row of the name nor the row above it", lines, above, beside))
            if edge.strip("▀ "):
                wrong.append((label, cols, rows, "something is written in the lower edge of the desk", edge))
    for which in ("ordinary", "busy", "quiet"):
        for cols in range(20, 200):
            judge(which, kept(which), cols, 200 if cols < 90 else 90)
            data, spoken = kept(which), ["fix the login page today", "release 2.0 notes", "a note", "two-factor login for the portal", "write the guide for new people in the team"]
            for n, a in enumerate(a for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"]):
                a["name"] = spoken[n % 5]
            judge(which + ", names of several words", data, cols, 200 if cols < 90 else 90)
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
    data = with_("ordinary", "%6", name="fix the login page today")
    claude(data, "%1")["name"] = "fix the login page today"
    texts = [here(data, "--view", view, "--size", "34x60", "--text") for view in ("list", "overview")]
    w.same("a tab name of several words is broken between them, in the List and in the Overview", [[line.strip() for line in text[row_of(text, "here 9m"):][:2]] for text in texts],
           [["1 fix the login page     here 9m", "today"], ["▜████▀━██ fix the login  here 9m", "▜▀▀▀▀▀▀▀▛ page today"]])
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
    w.same("in a look without areas, a bar stands at the left of every row under the keyboard: a thin one in the text colour in the Overview and For you, the List's wider one "
           "in the colour of here in the List. The terminal's black behind those rows cannot be seen where black is the terminal's own ground",
           barred, {key: {("▌", "blue" if key[0] == "plain" else "")} if key[1] == "list" else {("▎", "")} for key in barred})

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
    text = here(kept("ordinary"), "--size", "24x8", "--text")
    c = v.picture(kept("ordinary"), 24, 8, "overview", "dark", "still", 0, None, True, True, 3)
    w.same("a card that is taller than a very low pane is scrolled through row by row, not skipped: its question is there under the row that counts it, because its name is above, and says that it goes on below",
           (text[1].strip() != "", [line.split(" ", 1)[0] == "" and line.split("  ")[-1].strip() for line in c.text()[1:4]], c.spans[0][2]), (True, ["↑ 1 needs you, above", "Allow the", "edit to…"], "%2"))
    desk = " ".join(desk_of("ordinary", "%2", 100, 16)[0])
    w.record("“retry failed webhooks" in desk and "permission" not in desk, "on a low desk the request keeps its one row, and permission or question is left out for it", desk)
    parts_ = {}
    for cols, rows in ((118, 40), (118, 31), (122, 31)):
        data = kept("busy")
        needing = [a for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"] if a["status"] == "needs"]
        for a in needing:
            a["name"] = "customer-webhook-retries-page"
        c = v.picture(data, cols, rows, "overview", "dark", "still", 0)
        for a in needing:
            (y0, y1), (x0, x1) = next((y0, y1) for y0, y1, what in c.spans if what == a["target"]), next((x0, x1) for _, x0, x1, what in c.spots if what == "desk-" + a["target"])
            words_ = " ".join(" ".join(line[x0:x1] for line in c.text()[y0:y1]).split())
            parts_[cols, rows, a["target"]] = all(word in words_ for word in (a["why"] + " " + a["command"]).split())
    w.same("the rows that a long name takes count in the height of a desk: with a name of three rows the whole question and command are there", parts_, dict.fromkeys(parts_, True))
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
    lost_ = []
    for which in ("busy", "ordinary"):
        for doing, quiet in product(("reading the test files", "writing every page of the guide again"), (0, 720)):
            data = kept(which)
            for a in (a for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"]):
                a.update(doing=doing if a["status"] == "work" else a["doing"], quiet=quiet if a["status"] == "work" else 0)
            busy_ = sum(a["state"] == "work" and not a["away"] for a in v.Facts(data).all)
            for cols in range(20, 41):
                text, steps = here(data, "--view", "list", "--size", f"{cols}x99", "--text"), which == "busy"
                told = sum(bool(re.search(doing[:9], line)) and (doing in line or line.rstrip().endswith("…")) for line in text)
                lost_ += [(which, doing, quiet, cols, told)] * (told < busy_ and not steps or steps and told + sum(bool(re.search(r"Working · \d+ of \d+", line)) for line in text) < busy_)
    w.same("nor is what a Working one does left out without a sign there: it is whole, or its start with an ellipsis; in a List of many its steps can stand for it", lost_[:4], [])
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

    # the last rows: the same order of keys everywhere, and the two that work everywhere wherever they fit
    disorder, left_out, states, more = [], [], 0, 0
    for name in ("one", "ordinary", "busy", "quiet", "limit", "back"):
        for view in ("overview", "list", "foryou"):
            things = [None] + v.picture(kept(name), 34, 200, view, "dark", "still").order
            for cols in (34, 35, 36, 41, 46, 52, 60):
                for cursor in things:
                    c = v.picture(kept(name), cols, 47, view, "dark", "still", 0, cursor)
                    text, found = c.text(), sorted((y, x0, what[4:]) for y, x0, _, what in c.spots if what.startswith("key-"))
                    keys_, states = [key for _, _, key in found], states + 1
                    disorder += [(name, view, cols, cursor, keys_)] * (keys_ != sorted(keys_, key="ndxtvf".index) or len(set(keys_)) != len(keys_))
                    more += cols > 34 and len(keys_) > 3
                    for key, word in (("v", "next view"), ("f", "whole window")):
                        for y in (45, 46) if key not in keys_ else ():
                            line = re.sub(r" {2,}\d+ put away$", "", text[y].rstrip())
                            end = cols - 1 - (len(text[y].rstrip()) - len(line) if line != text[y].rstrip() else 0)
                            before, after = [k for yy, _, k in found if yy < y], [k for yy, _, k in found if yy > y]
                            fits = len(line) + 2 + 2 + len(word) <= end and all("ndxtvf".index(k) < "ndxtvf".index(key) for k in before) and all("ndxtvf".index(k) > "ndxtvf".index(key) for k in after)
                            left_out += [(name, view, cols, cursor, key, text[45:])] * fits
    w.record(not disorder and states > 500, f"in {states} pictures of every view, with the keyboard on each thing and on none, at 34 to 60 columns, the keys of the last rows stand in the one order n d x t v f", "\n".join(map(str, disorder[:6])))
    w.record(not left_out and more > 50, f"and the keys for the next view and the whole window, which work everywhere, are offered wherever one fits in its place in the long words: {more} wider panes have a key more for it",
             "\n".join(map(str, left_out[:6])))
    w.same("the pane of 34 columns keeps the last rows of the approved pictures: a row that is selected has no room for the fifth key, and beside the count of the ones put away there is none for the next view",
           [[line.strip() for line in v.picture(kept(name), 34, 47, "overview", "dark", "still", 0, cursor).text()[-2:]] for name, cursor in (("ordinary", "%6"), ("busy", None))],
           [["n next who needs you  d changes", "x done with it  f whole window"], ["n next who needs you", "f whole window        2 put away"]])

    # the keyboard is elsewhere: three last rows, and a free row above them while that costs nothing but rows that can be spared
    elsewhere = lambda name: dict(kept(name), keyboard=False)
    seen_ = lambda c: sorted({what for _, _, what in c.spans})
    for name, rows in (("limit", 43), ("back", 43), ("ordinary", 24)):
        away_, with_keys = (v.picture(data, 34, rows, "overview", "dark", "still") for data in (elsewhere(name), kept(name)))
        text = away_.text()
        w.same(f"with the keyboard elsewhere a free row stands above the three last rows, and the list above it gives way no further and shows the same Claudes as with the keyboard in it: {name} at 34x{rows}",
               (text[rows - 4].strip(), text[rows - 3].strip(), bool(text[rows - 5].strip()), away_.level, seen_(away_)), ("", "Ctrl-b a  keys to this list", True, with_keys.level, seen_(with_keys)))
    levels = {rows: (v.picture(elsewhere("back"), 34, rows, "overview", "dark", "still").level, v.picture(kept("back"), 34, rows, "overview", "dark", "still").level,
                     v.picture(elsewhere("back"), 34, rows, "overview", "dark", "still").text()[rows - 4].strip()[:9]) for rows in (43, 44)}
    w.same("that free row is the first thing to go: where the list would have to give way a step further for it, the three rows stand right under the list", levels, {43: (2, 2, ""), 44: (1, 1, "“one page")})
    card = v.picture(elsewhere("busy"), 34, 20, "overview", "dark", "still")
    w.same("it never costs a card: one that needs you and fits whole without the free row stays the whole card, with what it wants to do, and the three rows stand right under the list: busy at 34x20",
           (card.short, "git log v2.3.0..v2.4.0" in " ".join(card.text()), bool(card.text()[16].strip()), card.text()[17].strip()), (set(), True, True, "Ctrl-b a  keys to this list"))
    renamed = kept("ordinary")
    claude(renamed, "%1")["name"], claude(renamed, "%6")["name"] = "checkout-flow-tests", "changelog-script-fix"
    cut_, whole_ = [], 0
    for label, data, widths in (("ordinary", kept("ordinary"), (24, 28, 40)), ("longer names", renamed, (34,))):
        names = [a["name"] for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"]]
        for cols in widths:
            for rows in range(16, 51):
                away_, with_keys = (" ".join(v.picture(dict(data, keyboard=on), cols, rows, "overview", "dark", "still").text()) for on in (False, True))
                whole_ += sum(name in with_keys for name in names)
                cut_ += [(label, cols, rows, name) for name in names if name in with_keys and name not in away_]
    w.record(not cut_ and whole_ > 400, f"nor a name: one that stands whole with the keyboard in the list is whole with the keyboard elsewhere, at 24 to 40 columns and 16 to 50 rows ({whole_} names)", "\n".join(map(str, cut_[:8])))

    # a name that is too long for a row of its own: cut beside its time in a list that is full, as the design draws it, and whole on two rows where a row is left over
    on_two = lambda c: any(a.rstrip().endswith("architecture-       3d") and b.strip() == "overview-page" for a, b in zip(c.text(), c.text()[1:]))
    is_cut = lambda c: any("architecture-overv… 3d" in line for line in c.text())
    for on in (False, True):
        roomy, full = (v.picture(dict(kept("ordinary"), keyboard=on), 34, rows, "overview", "dark", "still") for rows in (43, 30))
        w.same(f"without a figure a name that is cut beside its time stands whole on two rows where the list has a row left over, as a row with a figure breaks it, and stays cut where the list is full: "
               f"ordinary at 34x43 and at 34x30, with the keyboard {'in the list' if on else 'elsewhere'}",
               ((on_two(roomy), is_cut(roomy), roomy.way[2]), (on_two(full), is_cut(full), full.way[2], full.end >= full.low)), ((True, False, 1), (False, True, 0, True)))
    narrow = v.picture(kept("limit"), 24, 47, "overview", "dark", "still")
    w.same("two rows that would still not have all of it are not taken: in a pane of 24 columns that name stays on one row", (narrow.way[2], narrow.longer, [line.strip() for line in narrow.text() if "architec" in line]),
           (0, 0, ["Idle      architec… 3d"]))
    wrong, two_, cut_ = [], 0, 0
    for name in ("one", "ordinary", "busy", "quiet", "limit", "back"):
        for cols in (24, 28, 30, 34, 41, 48, 60):
            for rows in range(10, 61):
                for on in (False, True):
                    c = v.picture(dict(kept(name), keyboard=on), cols, rows, "overview", "dark", "still")
                    if isinstance(c.way, tuple) and len(c.way) == 3:           # the list of Claudes was drawn
                        two_, cut_ = two_ + bool(c.way[2]), cut_ + (c.longer > c.way[2])
                        wrong += [(name, cols, rows, on, c.way, c.longer, c.end, c.low)] * (c.longer > c.way[2] and c.end < c.low)
    w.record(not wrong and two_ > 100 and cut_ > 500, f"in every moment, at 24 to 60 columns and 10 to 60 rows, such a name is cut only where the list reaches down to the last rows: {two_} pictures have it on two rows, "
             f"{cut_} have it cut", "\n".join(map(str, wrong[:8])))
    wrong, free, tight = [], 0, 0
    said_ = lambda c: {(what, y1 - y0) for y0, y1, what in c.spans if what in c.short}         # who is in the short form, and on how many rows
    for name in ("one", "ordinary", "busy", "quiet", "limit", "back"):
        for view in ("overview", "list", "foryou"):
            for cols in (34, 48):
                in_list = {rows: v.picture(kept(name), cols, rows, view, "dark", "still") for rows in range(11, 61)}
                texts = {rows: c.text() for rows, c in in_list.items()}
                for rows in [rows for rows in range(12, 61) if rows != 24]:          # at 24 rows the room for the usage begins: a pane of 23 is not the same list with a row less
                    a, b, c = v.picture(elsewhere(name), cols, rows, view, "dark", "still"), in_list[rows], in_list[rows - 1]
                    text = a.text()
                    roomy = not texts[rows][rows - 4].strip()
                    up, down = (any(line.startswith(" " + arrow) for line in texts[rows - 1]) for arrow in "↑↓")
                    spared = roomy or (b.way == c.way and seen_(b) == seen_(c) and said_(b) == said_(c) and all(y0 >= (1 if view == "overview" else 2) + up and y1 <= rows - 4 - down for y0, y1, _ in c.spans)
                                       and sum(bool(re.match(" [↑↓]", line)) for line in texts[rows]) == up + down
                                       and (texts[rows][rows - 4 - down][:1] != "▀" or texts[rows - 1][rows - 5 - down][:1] == "▀"))
                    like = texts[rows][1:rows - 3] if roomy or not spared else texts[rows - 1][1:rows - 4] + [""]
                    free, tight = free + spared, tight + (not spared)
                    bad = [what for what, is_ in (("the row of the prefix", not text[rows - 3].startswith(" Ctrl-b ")), ("a free row", bool(text[rows - 4].strip()) == spared),
                                                  ("the list", [line.rstrip() for line in text[1:rows - 3]] != [line.rstrip() for line in like])) if is_]
                    wrong += [(name, view, cols, rows, bad)] * bool(bad)
    w.record(not wrong and free > 800 and tight > 100, f"so it is in every view, at 34 and 48 columns and 12 to 60 rows: in {free} pictures the three last rows have a free row above them, over the list as a pane with one row less shows it, "
             f"and in {tight} they have none, because the list would then give way further, show less, say less of what a Claude asks, show a thing in part, or leave its last band open", "\n".join(map(str, wrong[:8])))
    wrong = []
    for name, rows, view, on, header in product(sorted(file.stem for file in MOMENTS.glob("*.json")), (1, 2), ("overview", "list", "foryou"), (False, True), (False, True)):
        try:
            text = v.picture(dict(kept(name), keyboard=on), 34, rows, view, "dark", "still", header=header).text()
            wrong += [(name, rows, view, on, header, len(text))] * (len(text) != rows)
        except Exception as error:
            wrong.append((name, rows, view, on, header, repr(error)))
    w.record(not wrong, "every moment can be drawn in a pane of one row and of two, in every view, with the keyboard in it and elsewhere", f"{len(wrong)}: " + "\n".join(map(str, wrong[:8])))
    lists = {cols: v.picture(elsewhere("ordinary"), cols, 30, "list", "dark", "still").text() for cols in (24, 28, 34)}
    w.same("so the last card of a List that scrolls is closed above the row that says what is below", [line.rstrip() for line in lists[34][25:28]], ["▀" * 34, " ↓ 2 Claudes below", " Ctrl-b a  keys to this list"])
    w.same("and the row that names the key to the list has fewer words in a narrower pane, before one is cut", [lists[cols][27].strip() for cols in (28, 24)], ["Ctrl-b a  keys to the list", "Ctrl-b a  keys here"])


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
    keys = v.picture(kept("ordinary"), 34, 47, "list", "dark", "still", 0, "%4")
    spoiled += [("a blue bar on a row that the keyboard is not on", faults(v, "dark", [cells(line) for line in keys.lines()], 34, 47, keys.spans, "%5"), ["blue"]),
                ("(and the bar on the keyboard's row breaks none)", faults(v, "dark", [cells(line) for line in keys.lines()], 34, 47, keys.spans, "%4"), [])]
    short_ = v.picture(kept("busy"), 34, 17, "overview", "dark", "still")
    held = lambda text, short: lost(v, kept("busy"), "overview", text, short_.spans, short_.spots, 34, 17, short)
    spoiled += [("a short form without what it asks", held([line.replace("Allow this command?", "").replace("permission", "") for line in short_.text()], short_.short), ["question"]),
                ("a figure where the short form is meant", held(short_.text(), {"%6", "%10"}), ["figure"]), ("(and the short form itself breaks none)", held(short_.text(), short_.short), [])]
    for label, got, want in spoiled:
        w.same(f"the rules notice a spoiled picture: {label}", got, want)
    w.same("and a picture that cannot be drawn at all", [broken[0][:5] for _, broken in sweep(Broken, "wide")[0][:1]], ["error"])
    runs = [subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--sweep", str(Path(w.program).parent / "claude-sidebar-views.py"), part], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=dict(ENV))
            for part in ("columns", "wide")]
    try:
        for part, run in zip(("20 to 89 columns, 6 to 60 rows, three views", "the whole window, 90 to 240 columns and 6 to 60 rows"), runs):
            try:
                out, err = run.communicate(timeout=120)
                found, drawn, short = json.loads(out) if not run.returncode else ([["the sweep stopped", err[-2000:]]], 0, 0)
            except subprocess.TimeoutExpired:
                found, drawn, short = [["the sweep took more than two minutes", ""]], 0, 0
            w.record(not found and drawn > 700, f"{drawn} pictures of 0, 1, 5, 12 and 20 Claudes break none of them, nor a rule about their words: {part}", "\n      ".join(f"{what}: {broken}" for what, broken in found[:12]))
            if part.startswith("20 to 89"):
                w.record(short >= 20, f"{short} of them have a Claude that needs you in the short form, so the rules are held to that form too")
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
    # Rows without a figure stand together by status, with a free row between the statuses: the approved picture of the busy moment has
    # it so, and it has no row left over. Rows that are left over go between the rows of one status: between all of them or between none.
    def bare_rows(c, group):
        """The Claudes without a figure that are in view whole, from the top, and the free rows between each two that follow each other:
        (between two of one status, between two of different ones)."""
        text = c.text()
        rows_ = sorted((y0, y1, what) for y0, y1, what in c.spans if what in group and y0 >= 1 and y1 <= c.low and re.match(" (Finished|Working|Paused|Idle|Your turn|not known)", text[y0]))
        pairs = [(one, two) for one, two in zip(rows_, rows_[1:]) if not any(line.strip() for line in text[one[1]:two[0]])]
        return [two[0] - one[1] for one, two in pairs if group[one[2]] == group[two[2]]], [two[0] - one[1] for one, two in pairs if group[one[2]] != group[two[2]]]
    uneven, airy, close = [], 0, 0
    for name, data, sizes in (("busy", kept("busy"), range(30, 61)), ("ordinary", kept("ordinary"), range(20, 41)), ("limit", kept("limit"), range(26, 45)), ("12", crowd(12), range(24, 61)), ("20", crowd(20), range(24, 61))):
        everyone = data.get("agents") or [a for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"]]
        group = {a["target"]: {"done": 0, "work": 1, "paused": 1}.get(a["status"], 2) for a in everyone}
        for cols in (34, 48) if "sessions" in data else (34,):
            for rows in sizes:
                c = v.picture(dict(data, keyboard=True), cols, rows, "overview", "dark", "still")
                same, other = bare_rows(c, group)
                airy, close = airy + (same != [] and set(same) == {1}), close + (set(same) == {0})
                spare = c.low - c.end if not c.most and "Usage ─" not in " ".join(c.text()) else 0         # rows that nothing uses, in a list that does not scroll
                bad = [what for what, is_ in (("not all alike", len(set(same)) > 1), ("none between two statuses", set(other) - {1}), ("not as the picture says", bool(same) and (set(same) == {1}) != c.airy),
                                              ("rows were left over", set(same) == {0} and spare >= len(same))) if is_]
                uneven += [(name, cols, rows, same, other, bad)] * bool(bad)
    w.record(not uneven and airy > 40 and close > 60, f"where Claudes have no figure, a free row stands between Finished, Working and the rest, and between two of one status either everywhere or nowhere: in {airy} pictures "
             f"of 34 and 48 columns everywhere, because rows were left over, and in {close} nowhere, and none of those has the rows for it", "\n".join(map(str, uneven[:8])))
    ordinary = {"%4": 0, "%1": 1, "%6": 1, "%5": 2}
    gaps = {rows: bare_rows(v.picture(kept("ordinary"), 34, rows, "overview", "dark", "still"), ordinary) for rows in (24, 27, 28, 30)}
    w.same("the ordinary moment in a pane of 24 rows, which is a window of 80x25, has a free row between its two Working rows as between the others, also at 28 rows; at 27 the one row that is left over "
           "goes to the name that was cut, and at 30, where the block For you takes the rows, the two stand together", gaps, {24: ([1], [1]), 27: ([0], [1, 1]), 28: ([1], [1, 1]), 30: ([0], [1, 1])})
    text = v.picture(kept("ordinary"), 34, 24, "overview", "dark", "still").text()
    w.same("and the row that says who is below stands right under the last of them", [line.strip()[:8] for line in text[19:21]], ["“try the", "↓ 1 Clau"])
    busy_ = bare_rows(v.picture(kept("busy"), 34, 47, "overview", "dark", "still"), {a["target"]: {"done": 0, "work": 1}.get(a["status"], 2) for x in kept("busy")["sessions"] for tab in x["windows"].values() for a in tab["agents"]})
    w.same("the approved picture of the busy moment has no row left over, and keeps its three Finished and its five Working rows together", busy_, ([0] * 6, [1]))
    away_ = v.picture(dict(kept("ordinary"), keyboard=False), 34, 24, "overview", "dark", "still")
    w.same("with the keyboard elsewhere the free row above the three last rows comes first: in 24 rows the two Working rows stand together under it",
           (bare_rows(away_, ordinary), away_.text()[20].strip(), away_.text()[21].strip()), (([0], [1]), "", "Ctrl-b a  keys to this list"))
    whole_ = lambda c: (sorted({what for _, _, what in c.spans}), sorted(c.short), c.part, c.edges)
    costly = []
    for name, data in (("busy", kept("busy")), ("20", crowd(20))):
        for rows in range(12, 48, 2):
            for cursor in (None, "%11" if name == "busy" else "%9"):
                with_rows = v.picture(dict(data, keyboard=True), 34, rows, "overview", "dark", "still", 0, cursor)
                v.AIRY, kept_ = 99, v.AIRY
                try:
                    without = v.picture(dict(data, keyboard=True), 34, rows, "overview", "dark", "still", 0, cursor)
                finally:
                    v.AIRY = kept_
                costly += [(name, rows, cursor)] * (whole_(with_rows) != whole_(without))
    w.same("in a list that scrolls those free rows cost nothing that is in view: the same Claudes, whole, as without them, at 12 to 46 rows, with the keyboard on a row and on none", costly[:6], [])

    jumps, rows_free = [], set()
    for which in ("ordinary", "busy", "limit", "back"):
        for rows in range(12, 48, 3):
            at = [v.picture(kept(which), 34, rows, "overview", "dark", "still", 0, None, True, True, top).airy for top in (0, 1, 4, 8, 12, 19)]
            rows_free.add(at[0])
            jumps += [(which, rows, at)] * (len(set(at)) > 1)
    w.same("and the wheel never brings or takes them, so no row jumps while you scroll: four moments at 12 to 45 rows, with the wheel at five places", (jumps[:4], rows_free), ([], {False, True}))
    broken = {}
    for name, ago in (("checkout-tests-for-refunds", 3 * 86400), ("customer-portal-frontend", 720)):
        data = with_("ordinary", "%5", name=name, status="work", stored="work", state="work", here=True, since=kept("ordinary")["now"] - ago)
        claude(data, "%1")["here"] = False
        c = v.picture(dict(data, keyboard=True), 34, 28, "overview", "dark", "lively", 0)
        y0, y1 = next((y0, y1) for y0, y1, what in c.spans if what == "%5")
        broken[name] = [line[11:].rstrip() for line in c.text()[y0:y0 + 2]]
    w.same("the second row of a name has the whole width, because here and the time stand on the first: it is broken after a hyphen where the rest fits there",
           broken, {"checkout-tests-for-refunds": ["checkout-      here 3d", "tests-for-refunds"], "customer-portal-frontend": ["customer-     here 12m", "portal-frontend"]})

    # Nobody who needs you is out of sight unsaid, also above the upper edge: a long card of which only the end is in view has its name there
    unsaid = []
    long_ask = dict(status="needs", stored="needs", state="needs", kind="permission", why="Allow this command?", command="git log --oneline --since=yesterday -- config/retry.yml " * 4)
    for cols in (24, 34, 48):
        for rows in range(8, 44, 3):
            for data in (with_("ordinary", "%2", **long_ask), with_("busy", "%2", **long_ask)):
                people = v.Facts(data).shown
                for cursor in [a["id"] for a in people]:
                    c = v.picture(dict(data, keyboard=True), cols, rows, "overview", "dark", "still", 0, cursor)
                    first, told = {what: y0 for y0, _, what in c.spans}, sum(int(n) for n in re.findall(r"[↑↓] (\d+) need", "\n".join(c.text())))
                    named = sum(a["state"] == "needs" and first.get(a["id"], -1) >= 1 for a in people)         # its label is in view, and its name with it or right under it
                    unsaid += [(cols, rows, cursor, named, told)] * (named + told < sum(a["state"] == "needs" for a in people))
    w.same("whoever needs you is in view by name or counted, also when only the end of a long card is in view, with the keyboard on each row, at 24, 34 and 48 columns and 8 to 41 rows", unsaid[:6], [])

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
    w.same("and the foot offers no key that would put it away, but the one for the next view, which works there too", [line.strip() for line in text[-2:]], ["n next who needs you", "v next view  f whole window"])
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
    blue = {theme: sorted({found for row in grid_of(draw(kept("ordinary"), "--view", "list", "--size", "34x47", "--theme", theme, "--cursor", "%4"))
                           for found in re.findall(r"\S+", "".join(sign if fg == colour else " " for sign, fg, _, _ in row))}) for theme, colour in (("dark", "#89b4fa"), ("light", "#1c5ee1"), ("plain", "blue"))}
    w.same("and with the keyboard on a row of the List, the bar at the left edge of that row as well", blue, {"dark": ["here", "▌"], "light": ["here", "▌"], "plain": ["here", "▌"]})
    for theme in ("dark", "light", "plain", "none"):
        rows = [row for row in grid_of(draw(kept("ordinary"), "--size", "34x47", "--theme", theme)) if "“" in "".join(c[0] for c in row) or "”" in "".join(c[0] for c in row)]
        slanted = {("i" in on) for row in rows for sign, _, _, on in row[1:] if sign.strip()}           # not the first cell: a mark beside a card stands there
        w.same(f"what you asked is written in italics, in quotes: {theme}", (len(rows) >= 8, slanted), (True, {True}))
    for theme, want in (("plain", {"bu"}), ("none", {"bu"}), ("dark", {"b"})):
        top = grid_of(draw(kept("ordinary"), "--size", "34x47", "--view", "list", "--theme", theme))[0]
        at = "".join(c[0] for c in top).index("List")
        w.same(f"the open view is {'bold and underlined, the others are not' if 'u' in ''.join(want) else 'a label, not underlined'}: {theme}",
               ({on for _, _, _, on in top[at:at + 4]}, any("u" in on for _, _, _, on in top[:at] + top[at + 4:])), (want, False))

    # the bar as tmux wants it. That a real tmux shows it so is checked in the group bar
    for theme in ("dark", "light", "plain", "none"):
        for view in ("overview", "list", "foryou"):
            form = v.bar_tmux(nasty, 163, view, theme)
            words, _, right = [re.sub(r"#\[[^\]]*\]", "", part) for part in re.split("(#\\[align=right\\])", form)]
            ranges = re.findall(r"#\[range=user\|(\w+)\]((?:(?!#\[range|#\[norange).)*)#\[norange\]", form)
            cells_ = v.bar(nasty, 163, view, theme)
            w.same(f"the bar for tmux has the words of the drawn bar, the signs for the clock in its place but the day in English words, and every view name is a place to click that ends: {theme}, {view}",
                   (words.rstrip(), right, [(name, re.sub(r"#\[[^\]]*\]", "", inside).strip("\ue0b6\ue0b4 ").split(" ")[0]) for name, inside in ranges], form.count("#[range="), form.endswith("#[default]")),
                   (cells_.text()[0][:cells_.text()[0].index("Tue 12 Jan")].rstrip(), "Tue 12 Jan  %H:%M ", [("overview", "Overview"), ("list", "List"), ("foryou", "For")], 3, True))
    form = v.bar_tmux(kept("busy"), 163, "list", "dark") + v.bar_tmux(kept("busy"), 163, "list", "plain") + v.bar_tmux(kept("busy"), 163, "list", "none")
    w.same("its open view is bold in every look and underlined where no label can be drawn, and without colour it names none",
           (re.findall(r"#\[([^\]]*)\]List", form), sorted(set(re.findall(r"(?:fg|bg)=([^,\]]+)", v.bar_tmux(kept("busy"), 163, "list", "none"))))),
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

    # where a click lands on the whole window: every row of a desk is about its Claude, and every thing at the right about itself
    wrong, desks_, things = [], 0, set()
    for which, more in (("ordinary", {}), ("busy", {}), ("ordinary", {"asking": {"name": "signup-form", "detail": "Its work is not checked yet."}}), ("busy", {"typing": "buy milk"})):
        for cols, rows in ((163, 47), (163, 30), (120, 40), (100, 30), (98, 12)):
            for header in (True, False):
                c = v.picture(with_(which, **more), cols, rows - (not header), "overview", "dark", "still", 0, None, header)
                shown, low = [(y, x0, x1, what) for y, x0, x1, what in c.spots if what.startswith("desk-") or what == "put-away"], len(c.text()) - 6
                high = next(y1 - y0 for y0, y1, what in c.spans if what.startswith("%"))
                for y, x0, x1, what in shown:
                    for row in range(y, min(y + high, low)):
                        found = [c.under(x, row) for x in (x0, (x0 + x1) // 2, x1 - 1)]
                        wrong += [(which, cols, rows, what, row, found)] * (found != [("put-away", None) if what == "put-away" else ("desk-" * (row == y) + (what if row == y else "") and what or None, what[5:])] * 3)
                        beside = [c.under(x, row)[0] or c.under(x, row)[1] for x in (0, x1, x1 + 1)]
                        wrong += [(which, cols, rows, "beside " + what, row, beside)] * (beside != [None] * 3)
                    desks_ += 1
                x0, x1 = cols - 41, cols - 2
                for y0, y1, what in c.spans if cols >= 110 else ():
                    if what in c.columns and c.columns[what] == (x0, x1):
                        things.add(what)
                        wrong += [(which, cols, rows, what, row) for row in range(y0, y1) if [c.under(x, row) for x in (x0, x1 - 1, x0 - 1, x1)] != [(None, what)] * 2 + [(None, None)] * 2]
    w.record(not wrong and desks_ > 100 and len(things) > 6, f"on the whole window every cell of a desk is about its Claude, each thing at the right about itself, and what lies between them about nothing: {desks_} desks, {len(things)} things", "\n      ".join(map(str, wrong[:8])))
    asked, moved = {"name": "changelog-script", "detail": "It is still busy"}, []
    for cols, rows in ((163, 47), (163, 60), (200, 50)):
        calm, there = (v.picture(with_("ordinary", **more), cols, rows, "overview", "dark", "still", 0).text() for more in ({}, {"asking": asked}))
        last = max(i for i, line in enumerate(calm) if line[:117].strip(" │") and i < rows - 3)
        moved += [(cols, rows, i) for i in range(1, last + 1) if calm[i][:117].rstrip() != there[i][:117].rstrip()]
    w.same("a question before closing moves no desk while there is room for it under them", moved, [])
    low = [v.picture(with_("ordinary", **more), 163, 45, "overview", "dark", "still", 0) for more in ({}, {"typing": "a long note " * 16, "full": True})]
    bold = [[(x, "".join(sign for sign, _, _, on in line[:117] if "b" in on)) for line in c.cells[2:] for x in [next((x for x, cell in enumerate(line[:117]) if "b" in cell[3]), 0)] if x] for c in low]
    w.record(low[0].text() != low[1].text() and [name for _, name in bold[0]][:2] == [name for _, name in bold[1]][:2] and bold[0][0] == bold[1][0], "where there is not, the desks get lower and keep their form", "\n".join(low[1].text()))
    over, put = [], v.Screen.put

    def watched(self, x, y, text, *style, **more):
        line = self.row(y) if not self.dry else None
        if line and any(0 <= x + i < self.cols and sign.strip() and line[x + i][0].strip() not in ("", sign) and (sign.isalnum() or line[x + i][0].isalnum()) for i, sign in enumerate(text)):
            over.append((self.cols, self.rows, y, text))
        return put(self, x, y, text, *style, **more)
    v.Screen.put, told = watched, []
    try:
        for which in ("busy", "ordinary", "one", "limit"):
            for more in ({}, {"typing": "milk"}, {"typing": "a long note " * 14}, {"asking": asked}, {"note": "It still needs an answer."}):
                for cols in (90, 98, 110, 163):
                    for rows in range(11, 31):
                        text = " ".join(v.picture(with_(which, **more), cols, rows, "overview", "dark", "still", 0).text())
                        told += [(cols, rows)] * (which == "busy" and not more and "out of sight" not in text)
    finally:
        v.Screen.put = put
    w.same("on a low and wide window nothing is written over a desk while a note or a question stands under it, and without them the desks out of sight are told of", (over[:6], told[:6]), ([], []))
    # What a question, a note or a sentence under the desks does to them: lower, never taller, and the same desks as long as each can have six rows
    desks_of = lambda c: {what: y1 - y0 for y0, y1, what in c.spans if what.startswith("%") or what == "put-away"}
    taller, gone, untold, lower = [], [], [], 0
    for which in ("busy", "ordinary", "limit"):
        for cols in (90, 110, 163, 200):
            for rows in range(12, 61):
                calm = v.picture(with_(which), cols, rows, "overview", "dark", "still", 0)
                for more in ({"asking": asked}, {"typing": "a long note " * 14}, {"note": "It still needs an answer."}):
                    data = with_(which, **more)
                    data["agents"] = [a for x in data["sessions"] for tab in x["windows"].values() for a in tab["agents"]]
                    f, there = v.Facts(data, True), v.picture(with_(which, **more), cols, rows, "overview", "dark", "still", 0)
                    was, now, total = desks_of(calm), desks_of(there), len(f.shown) + bool(f.hidden)
                    free = rows - len(v.instead_lines(f, cols))             # the rows above what stands in the keys' place
                    under = 3 if len(was) < total else 2 if f.usage and cols < 110 else 1          # who is out of sight, the usage, a free row
                    floors = len({y0 for y0, _, what in calm.spans if what in was})
                    taller += [(which, list(more)[0], cols, rows)] * any(high > was.get(what, 0) for what, high in now.items())
                    gone += [(which, list(more)[0], cols, rows, len(was), len(now))] * (bool(floors) and (free - under - 2) // floors >= 6 and set(now) != set(was))
                    lower += any(high < was[what] for what, high in now.items() if what in was)
                    untold += [(which, list(more)[0], cols, rows)] * (len(now) < total and (max(y1 for _, y1, what in there.spans if what in now) <= free - 2 or max(now.values()) > 6) and "out of sight" not in " ".join(there.text()))
    w.same(f"what stands under the desks makes none of them taller and takes none out of sight while each can have six rows: they only get lower ({lower} pictures), "
           "and wherever a row is free above it, or a desk has more than six rows to give one, a row still says how many desks are out of sight", (taller[:6], gone[:6], untold[:6], lower > 200), ([], [], [], True))

    spilled = []
    for cols in (100, 110, 120, 142, 163):
        c = v.picture(kept("busy"), cols, 47, "overview", "dark", "lively", 4)
        text = c.text()
        for y, x0, x1, what in c.spots:
            rows = next((range(y0, y1) for y0, y1, desk in c.spans if "desk-" + desk == what), ())
            spilled += [(cols, what, row) for row in rows if text[row][x1:x1 + 2].strip()]
    w.same("nothing of a desk is written beside it, also where desks are only 30 columns wide", spilled, [])
    w.same("a path of which only the question mark does not fit on its line is broken after its last slash, and as before where that costs a line",
           [v.wrap(text, room, whole=True) for text, room in (("Allow the edit to config/retry.yml?", 16), ("Allow the edit to config/retry.yml?", 17), ("a/abcdefghijklmnop?", 16), ("abcdefghijklmnopq", 16), ("src/webhooks/retry_policy", 16))],
           [["Allow the edit", "to", "config/", "retry.yml?"], ["Allow the edit to", "config/retry.yml?"], ["a/abcdefghijklmn", "op?"], ["abcdefghijklmnop", "q"], ["src/webhooks/ret", "ry_policy"]])
    spilled, drawn = [], 0                              # and a name on two rows, whose second one starts after the number of the tab too
    for n in ("2", "12", "104"):
        for name in ("customer-notification-preferences-migration-and-cleanup", "integration-tests-in-the-checkout", "x" * 60):
            data = kept("ordinary")
            for tab in (tab for x in data["sessions"] for tab in x["windows"].values() if tab["agents"]):
                tab["index"], tab["agents"][0]["name"] = n, name
            for cols, rows in ((34, 90), (100, 40), (120, 48), (142, 48), (163, 48), (163, 30)):
                c = v.picture(data, cols, rows, "list", "dark", "still", 0)
                spots = [(x0, x1, y0, y1) for _, x0, x1, what in c.spots for y0, y1, desk in c.spans if "desk-" + desk == what] or [(0, cols, 1, rows - 3)]
                drawn += len(spots)
                spilled += [(n, name, cols, rows, line[x0:x1 + 2]) for x0, x1, y0, y1 in spots for line in c.text()[y0 + 1:y1 - 1] if line.strip("▀▄ ") and line.ljust(cols + 2)[x1 - (2 if cols > 89 else 1):x1 + 2].strip()]
    w.same("nor does the second row of a long name leave the text of its desk, or the List, whatever the number of its tab", (spilled[:6], drawn > 150), ([], True))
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


def play(w, name, home, seen=True):
    """Play a made-up moment on a tmux of its own, with a home folder of its own. From then on w is about that one. seen: attach a terminal to it. The hooks are fired as Claude Code would fire them, so everything that a list shows there came through the program."""
    from demo import Stage
    w.names["inner"], w.names["other"] = f"{w.group}-{name}", w.names["inner"]
    w.env = dict(make_home(str(home)), TMUX_TMPDIR=ENV["TMUX_TMPDIR"], CLAUDE_SIDEBAR_SERVER=w.names["inner"], CLAUDE_SIDEBAR_OUTER=w.names["frame"], CLAUDE_SIDEBAR_VIEW="")
    w.home, w.program = home, str(home / ".local/bin/claude-sidebar")
    stage = Stage(name, w.env, lambda *args: w.inner(*args), home / ".tmux.conf")
    here = stage.play()
    if not seen:
        return stage
    if w.term("list-sessions") is None:
        w.start("sleep 600")
    w.term("new-session", "-d", "-s", name, "-x", 128, "-y", 47, f"env -u TMUX -u TMUX_PANE TERM=xterm-256color {shlex.quote(TMUX)} -L {w.names['inner']} attach -t {here[0]}")
    until(w.client)
    return stage


def theirs(w):
    """What a program in the simulated terminal has to know to be about that tmux and that home folder."""
    return {key: w.env[key] for key in ("HOME", "PATH", "CLAUDE_SIDEBAR_SERVER", "CLAUDE_SIDEBAR_OUTER")}


def on_screen(w):
    """What the terminal shows now, as rows of cells. tmux sends a colour only where it changes, also from one row to the next."""
    rows = [[]]
    for cell in cells(w.term("capture-pane", "-e", "-p", "-N", "-t", "term") or ""):
        if cell[0] == "\n":
            rows.append([])
        else:
            rows[-1].append(cell)
    return rows


def stored(name):
    return [(EXPECTED / (name + ending)).read_text(encoding="utf-8").split("\n")[:-1] for ending in (".txt", ".look")]


def same_picture(w, want, label, wait=9, part=lambda grid: grid):
    """Wait until the terminal, or this part of it, shows this picture, cell by cell. A figure that moves is in the pose of the picture once in four seconds."""
    best = [None]

    def there():
        grid = part(on_screen(w))
        clock = lambda rows: [re.sub(r"\b\d\d:\d\d\b", "00:00", row) for row in rows]          # a time of day is another one each time
        got = list(zip(clock(words_of(grid)), look_of(grid)))
        differ = [f"{i}: {a}\n         {b}" for i, (a, b) in enumerate(zip_longest(got, zip(clock(want[0]), want[1]))) if a != b]
        best[0] = differ if best[0] is None or len(differ) < len(best[0]) else best[0]
        return not differ
    w.record(until(there, wait), label, "\n      ".join(best[0][:8]))


def live(w):
    """From hooks to picture: the live list for the made-up moments, against the pictures that are stored."""
    folder, v = w.home / "live", load_views(w)
    for name in ("ordinary", "busy", "one", "quiet", "limit", "back"):
        play(w, name, folder / name)
        w.start(w.program + " list", **theirs(w))
        w.term("resize-window", "-t", "term", "-x", 34, "-y", 47)
        for view in {"ordinary": ("overview", "list", "foryou"), "busy": ("overview", "list")}.get(name, ("overview",)):
            want = stored(f"side-{view}-{name}")
            if view == "list" or name == "quiet":
                # tmux gives the sessions by name, and the stored pictures have them in another order. In the window beside one that sleeps it is day or night.
                data, now = json.loads((MOMENTS / (name + ".json")).read_text()), time.localtime()
                data["sessions"].sort(key=lambda x: x["name"])
                data["zone"] = now.tm_hour * 3600 + now.tm_min * 60 - data["now"] % 86400
                grid = [cells(line) for line in draw_here(v, data, "--view", view)]
                want = words_of(grid), look_of(grid)
            if view != "overview":
                w.type("v" if view == "list" else "vjj")        # in For you the stored picture has the row after that of who needs you selected
            same_picture(w, want, f"the hooks of the {name} moment lead to the picture of it in the view {view}, cell by cell")
        w.type("q")
        w.inner("kill-server")


def framed(w, name, folder, cols=163, rows=48):
    """A made-up moment in a window with the bar: the live list at the left and a tmux of its own beside it."""
    stage = play(w, name, folder, seen=False)
    w.open("webshop-api", cols=cols, rows=rows, **theirs(w))
    w.inner("select-window", "-t", "webshop-api:checkout-tests")
    w.wait_for("the bar", lambda: w.frame("show", "-v", "@sidebar_bar"))
    return stage


def as_now(name, **more):
    """A stored moment as a list in such a window has it: the hour of this computer, and tmux gives the sessions by name."""
    data, now = json.loads((MOMENTS / (name + ".json")).read_text()), time.localtime()
    data["sessions"].sort(key=lambda x: x["name"])
    data["zone"] = now.tm_hour * 3600 + now.tm_min * 60 - data["now"] % 86400
    return dict(data, prefix="Ctrl-a", keyboard=False, **more)


def as_kept(lines):
    grid = [cells(line) for line in lines]
    return words_of(grid), look_of(grid)


def same_bar(w, v, view, theme, label, cols=163, **more):
    """The first row of the terminal, colours included, against the row that the file which draws makes for this width."""
    data = json.loads((MOMENTS / "ordinary.json").read_text())
    data.update(now=int(time.time()), zone=time.localtime().tm_gmtoff, usage={})
    want = as_kept(v.bar(data, cols, view, theme, **more).lines())
    same_picture(w, want, label, 9, lambda grid: grid[:1])


def bar(w):
    """The bar across the top of the window, which is the status line of the frame's tmux, and the line beside the list."""
    home = w.home / "bar"
    stage = framed(w, "ordinary", home)
    v, pane = load_views(w), {a["name"]: stage.panes[a["sid"]][0] for x in stage.moment["sessions"] for one in x["windows"].values() for a in one["agents"]}
    choose = lambda *what: subprocess.run([w.program, "set", *what], env=w.env, capture_output=True)
    heights = lambda: (w.frame("list-panes", "-F", "#{pane_width}x#{pane_height}") or "").split("\n")
    left = lambda grid: [row[:34] for row in grid[1:]]
    line = lambda: {row[34] for row in on_screen(w)[1:]}
    at = {"overview": 3, "list": 13, "foryou": 22}
    press = lambda view, button=0: w.type(f"\x1b[<{button};{at[view]};1M\x1b[<{button};{at[view]};1m")
    names_ = {"overview": "Overview", "list": "List", "foryou": "For you"}
    want = lambda view, theme="dark", **more: as_kept(draw_here(v, as_now("ordinary", **more), "--view", view, "--theme", theme, "--no-header"))
    same_picture(w, want("overview"), "under the bar the list is the Overview without a row of names of its own, cell by cell", 9, left)
    same_bar(w, v, "overview", "dark", "the first row of the window is the bar, cell by cell, with the date and the clock at its right end")
    w.same("both sides are one row lower for it", heights(), ["34x47", "128x47"])
    w.same("and no line shows between the list and your page: it has the colour of the list", {(fg, bg) for _, fg, bg, _ in line()}, {(v.DARK["PANEL"],) * 2})
    for view in ("list", "foryou"):
        press(view)
        same_picture(w, want(view), f"a click on {names_[view]} in the bar opens it, cell by cell", 9, left)
        same_bar(w, v, view, "dark", f"and the bar marks {names_[view]}")
    w.record(not w.in_sidebar(), "the keyboard stays in your tmux then")
    choose("theme", "plain")
    same_picture(w, want("foryou", "plain"), "in plain too the list under the bar is the drawn one, cell by cell", 9, left)
    press("overview")
    same_picture(w, want("overview", "plain"), "with its figures as well", 9, left)
    choose("theme", "dark")
    until(lambda: w.view() == "Overview")
    time.sleep(0.4)
    press("list")
    until(lambda: w.view() == "List", 0.25)
    first = w.view()
    press("foryou")
    w.record(until(lambda: w.view() == "For you") and first == "List", "a quick second click on another name arrives too", first)
    press("overview")
    w.check("and a third", lambda: w.view() == "Overview")
    time.sleep(0.4)
    before = w.frame("list-windows")
    for button in (64, 65, 2):
        press("list", button)
        time.sleep(0.2)
    time.sleep(0.3)
    w.same("the wheel and the right button do nothing there", (w.view(), w.frame("list-windows"), "Swap" in w.screen()), ("Overview", before, False))
    w.same("only the press of the left button means anything there: every other key that tmux itself has for such a line is gone",
           sorted(set(re.findall(r"\S*Status\S*", w.frame("list-keys", "-T", "root"))) - {"#{mouse_status_range}"}), ["MouseDown1Status", "SecondClick1Status", "TripleClick1Status"])
    w.type(HIDE)
    w.wait_for("a hidden list", w.hidden)
    press("list")
    w.check("while the list is hidden, a click on a name shows it with that view", lambda: w.view() == "List" and not w.hidden() and w.width() == 34)
    press("overview")
    until(lambda: w.view() == "Overview")

    # what it costs, and what is in it
    tool = Path(w.program).parent / "tmux"
    if os.path.lexists(tool):
        tool.unlink()
    log = home / "calls"
    log.touch()
    tool.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> {log}\nexec {shlex.quote(TMUX)} \"$@\"\n")
    tool.chmod(0o755)
    subprocess.run([w.program, "reload"], env=w.env)
    until(lambda: "@sidebar_bar" in log.read_text() and "Needs you" in w.left())
    time.sleep(1.5)
    sent = lambda: [call for call in log.read_text().split("\n") if re.search(r"\bset\b", call)]
    log.write_text("")
    shown = {(time.sleep(0.25), w.screen())[1] for _ in range(10)}
    w.same("while a figure moves nothing is told to tmux: the bar is only written when its words change", (len(shown) > 1, sent()), (True, []))
    # tmux reads the name in this command as a format itself, so the signs are doubled: else it would run the command, not keep it as a name.
    ran, name = home / "the-name-of-a-tab-ran", f"#(touch {home}/the-name-of-a-tab-ran)"
    w.inner("rename-window", "-t", "webshop-api:checkout-tests", "#" + name + "%H")
    w.record(any(one.startswith(name) for one in w.inner("list-windows", "-t", "webshop-api", "-F", "#{window_name}").split("\n")), "(a tab has a command for tmux as its name)")
    stage.fire(next(sid for sid, (there, _) in stage.panes.items() if there == pane["checkout-tests"]), "PermissionRequest", tool_name="AskUserQuestion", tool_input={"questions": [{"question": "#{pid} #[bg=red]?"}]})
    w.check("when one more needs you the bar says so", lambda: re.search(r"^ ?.?Overview.*2 need you   1 working", w.screen().split("\n")[0]))
    w.same("written once", len([call for call in sent() if "@sidebar_bar" in call]), 1)
    words = re.sub(r"#\[(range=user\|(overview|list|foryou)|norange|align=right|default|fg=#[0-9a-f]{6},bg=#[0-9a-f]{6},none(,bold)?)\]", "", w.frame("show", "-v", "@sidebar_bar"))
    w.record(re.fullmatch(r"[\ue0b6 ]Overview[\ue0b4 ]  List   For you \d+ +2 need you   1 working   2 to check(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d+ [A-Z][a-z][a-z]  %H:%M ", words) and not ran.exists(),
             "no word of a Claude or a tab is in it: only names of views, numbers, the day and the signs for the clock", words)
    tool.unlink()
    tool.symlink_to(TMUX)                       # this list was started with a tmux at this place
    stage.fire(next(sid for sid, (there, _) in stage.panes.items() if there == pane["checkout-tests"]), "PostToolBatch", tool_calls=[])
    until(lambda: "1 needs you" in w.screen().split("\n")[0])

    # the other looks, and other widths
    for theme in ("light", "plain", "none"):
        choose("theme", theme)
        same_bar(w, v, "overview", theme, f"in the look {theme} too the bar is the one that is drawn, colours included")
        if theme == "light":
            edge = lambda: {(fg, bg) for _, fg, bg, _ in line()} == {(v.LIGHT["PANEL"],) * 2}
            w.check("there the edge of the list is its colour as well", edge)
            subprocess.run([w.program, "reload"], env=w.env)
            until(lambda: w.frame("show", "-v", "@sidebar_bar") and "Needs you" in w.left())
            same_bar(w, v, "overview", theme, "a list that starts in the light look gives its window the light bar")
            w.check("and the light edge", edge)
        else:
            w.check(f"in the look {theme} a thin line tells the list from your page", lambda: {(sign, bg) for sign, _, bg, _ in line()} == {("│", "")} and len({fg for _, fg, _, _ in line()}) == 1)
    choose("theme", "dark")
    for cols in (120, 80):
        w.term("resize-window", "-t", "term", "-x", cols, "-y", 30)
        same_bar(w, v, "overview", "dark", f"in a window of {cols} columns the bar has what fits whole", cols)
    w.term("resize-window", "-t", "term", "-x", 163, "-y", 48)

    # without the bar
    w.frame("set", "status", "off")
    w.check("when you switch the bar off, the list has the names in its own first row", lambda: heights()[0] == "34x48" and w.view() == "Overview" and "│" in w.screen().split("\n")[0])
    w.click("List")
    w.check("where a click works as well", lambda: w.view() == "List")
    w.click("Overview")
    until(lambda: w.view() == "Overview")
    for key in ("status-format", "status-position", "status-style"):
        w.frame("set", "-u", key)
    for kind in ("MouseDown", "SecondClick", "TripleClick"):
        w.frame("unbind", "-n", kind + "1Status")
    subprocess.run([w.program, "reload"], env=w.env)
    same_bar(w, v, "overview", "dark", "a window that has no bar yet, as an older version opened it, gets it by claude-sidebar reload")
    until(lambda: "Needs you" in w.left())
    press("list")
    w.check("with its clicks", lambda: w.view() == "List")
    press("overview")
    (home / ".config/claude-sidebar/settings").write_text("")            # a theme that you chose would count for more
    subprocess.run([w.program, "reload"], env=dict(w.env, NO_COLOR="1"))
    w.check("reload with NO_COLOR gives a list and a bar without colours", lambda: "Needs you" in w.left() and "Overview" in w.screen().split("\n")[0] and not (lambda grid: [cell for cell in grid[0] + [cell for row in grid[1:] for cell in row[:35]] if cell[1] or cell[2]])(on_screen(w)))
    subprocess.run([w.program, "reload"], env=w.env)
    w.check("and reload without it brings them back", lambda: w.view() == "Overview")

    # an older version, which knows no bar, in the place of the list
    w.frame("respawn-pane", "-k", "-t", ":.0", "cat -v")
    w.check("when another program takes the place of the list, the bar says nothing old", lambda: len(heights()) == 2 and not w.screen().split("\n")[0].strip())
    press("list")
    time.sleep(0.3)
    w.record("^[" not in w.screen(), "and a click there types nothing into it", w.screen())
    w.frame("respawn-pane", "-k", "-e", "CLAUDE_SIDEBAR_FRAME=1", "-e", "CLAUDE_SIDEBAR_SERVER=" + w.names["inner"], "-t", ":.0", w.program + " list")
    w.check("a list there has its bar again", lambda: w.view() == "Overview" and "2 working" in w.screen().split("\n")[0])

    # half an update
    views_ = Path(w.program).parent / "claude-sidebar-views.py"
    whole = views_.read_text()
    views_.write_text("VIEWS = 1\nFRAME, ONCE, WIDE, LOW = {'once': 0.16, 'calm': 0.5, 'lively': 0.35}, {}, 90, 11\ndef picture(*_, **__): raise ValueError('half')\ndef __getattr__(name): raise ValueError('half')\n")
    for how in ("that fails", "that is missing"):
        subprocess.run([w.program, "reload"], env=w.env)
        w.check(f"with a file that draws {how}, the list and the bar's row stay, and the bar says nothing old", lambda: "Update not complete." in w.left() and heights() == ["34x47", "128x47"] and not w.screen().split("\n")[0].strip())
        views_.unlink(missing_ok=True)
    views_.write_text(whole)
    subprocess.run([w.program, "reload"], env=w.env)
    w.check("after the whole update the bar is itself again", lambda: w.view() == "Overview" and "2 working" in w.screen().split("\n")[0])
    os.kill(int(w.frame("list-panes", "-F", "#{pane_pid}").split("\n")[0]), signal.SIGKILL)
    w.check("when the list is gone, the bar does not go on saying what it said last", lambda: len(heights()) == 1 and not w.screen().split("\n")[0].strip())
    choose("theme", "plain")
    w.open(cols=163, rows=48, **theirs(w))
    same_bar(w, v, "overview", "plain", "a window that is opened with a look chosen before has the bar in that look")
    w.check("and the line beside the list", lambda: {(sign, bg) for sign, _, bg, _ in line()} == {("│", "")})
    # The list dresses the bar again when it starts, so the window above shows what the list did. What open itself tells tmux is read here:
    # until the list has started, that is all there is.
    given = {}
    for look in ("dark", "light", "plain", "none"):
        choose("theme", look)
        told = w.ask_program("(setattr(m.subprocess, 'call', lambda args: print(json.dumps(args)) or 0), m.open_frame())").split("\n")[0]
        args = json.loads(told) if told.startswith("[") else []
        given[look] = tuple(next((args[i + 1] for i, word in enumerate(args[:-1]) if word == key and args[i - 1] != "-g"), None) for key in ("status-style", "pane-border-style", "pane-active-border-style"))
    w.same("open itself gives a new window the bar and the line beside the list in the look that is chosen, before any list has started", given,
           {look: (v.bar_style(look), v.border_style(look), v.border_style(look)) for look in given})


def ends(w):
    """Round ends of labels, only in a terminal that is known to draw them. Each terminal is played by one that calls itself what the real one does."""
    framed(w, "ordinary", w.home / "ends")
    choose = lambda *what: subprocess.run([w.program, "set", *what], env=w.env, capture_output=True)
    folder = w.home / "terminfo"
    for name in ("xterm-kitty", "xterm-ghostty"):
        source = w.home / (name + ".src")
        source.write_text(f"{name}|stand-in,\n\tTc,\n\tuse=xterm-256color,\n")
        subprocess.run(["tic", "-x", "-o", str(folder), str(source)], check=True, capture_output=True)
    session, stop, open_ = w.frame("list-sessions", "-F", "#{session_id}"), threading.Event(), []

    def attach(name, answer):
        """A terminal with this name in TERM, that answers this when tmux asks who it is."""
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 48, 163, 0, 0))
        start = "import fcntl, os, sys, termios\nfcntl.ioctl(0, termios.TIOCSCTTY, 0)\nos.execvp(sys.argv[1], sys.argv[1:])"
        env = dict(w.env, TERM=name, **({"TERMINFO": str(folder)} if name != "xterm-256color" else {}))
        run = subprocess.Popen([sys.executable, "-c", start, TMUX, "-u", "-L", w.names["frame"], "attach", "-t", session], stdin=slave, stdout=slave, stderr=slave, env=env, start_new_session=True)
        os.close(slave)

        def play_it():
            while not stop.is_set():
                try:
                    if not select.select([master], [], [], 0.1)[0]:
                        continue
                    part = os.read(master, 65536)
                    if not part:                # so a Mac says that nobody has the other end any more
                        return
                    if answer and re.search(rb"\x1b\[>0?q", part):
                        os.write(master, f"\x1bP>|{answer}\x1b\\".encode())
                except OSError:
                    return
        threading.Thread(target=play_it, daemon=True).start()
        open_.append((run, master))
    round_ = lambda: tuple("\ue0b6" in (text or "") and "\ue0b4" in text if "Needs you" in (text or "") or "Overview" in (text or "") else None
                           for text in (w.frame("capture-pane", "-p", "-t", ":.0"), w.frame("show", "-v", "@sidebar_bar")))
    clients = lambda: (w.frame("list-clients", "-F", "#{client_termname} #{client_termtype}") or "").split("\n")
    try:
        for name, answer, good in (("xterm-ghostty", "ghostty 1.4.0", True), ("xterm-256color", "", False), ("xterm-256color", "VTE(7600)", True), ("xterm-256color", "", False), ("xterm-kitty", "kitty(0.32.2)", True)):
            before = (w.frame("list-clients", "-F", "#{client_name}") or "").split("\n")
            attach(name, answer)
            until(lambda: len(clients()) > len(before))
            for client in before:
                w.frame("detach-client", "-t", client)
            w.wait_for(f"a terminal called {name} {answer}", lambda: clients() == [f"{name} {answer}"])
            w.check(f"{name} that says '{answer}' gets {'round' if good else 'square'} label ends, in the list and in the bar", lambda: round_() == (good, good))
            if not good:
                choose("ends", "round")
                w.check("with ends = round it gets round ones all the same", lambda: round_() == (True, True))
                choose("ends", "auto")
                until(lambda: round_() == (False, False))
        choose("ends", "square")
        w.check("and with ends = square a terminal that could draw them gets square ones", lambda: round_() == (False, False))
        choose("ends", "auto")
        until(lambda: round_() == (True, True))
        attach("xterm-256color", "")
        w.check("with two terminals on one window both have to be known", lambda: len(clients()) == 2 and round_() == (False, False))
        known = [("xterm-ghostty", "ghostty 1.4.0"), ("xterm-kitty", "kitty(0.32.2)"), ("xterm-256color", "VTE(7600)"), ("xterm-256color", "WezTerm 20240203"), ("xterm-256color", "iTerm2 3.5.0"), ("xterm-ghostty", ""), ("xterm-kitty", "")]
        unknown = [("xterm-256color", ""), ("alacritty", ""), ("xterm-256color", "XTerm(390)"), ("tmux-256color", "tmux 3.4"), ("", "")]
        w.same("the terminals that are known to draw them, by what they answer or by their name, and no others", w.ask_program(f"[[m.draws_round(*one) for one in some] for some in ({known}, {unknown})]").strip(), str([[True] * len(known), [False] * len(unknown)]))
        for name, good in (("xterm-256color", False), ("xterm-kitty", True)):
            w.start(w.program + " list", cols=34, rows=47, **{**theirs(w), "TERM": name, "TERMINFO": str(folder) if good else ""})
            w.check(f"a list in a terminal of its own goes by the name in TERM: {name} gives {'round' if good else 'square'} ends", lambda: "Needs you" in w.screen() and ("\ue0b6" in w.screen()) == good)
    finally:
        stop.set()
        for run, master in open_:
            run.terminate()
            run.wait(5)
            os.close(master)


def whole(w):
    """f: the list on the whole window, and every way back."""
    stage = framed(w, "ordinary", w.home / "whole")
    v, pane = load_views(w), {a["name"]: stage.panes[a["sid"]][0] for x in stage.moment["sessions"] for one in x["windows"].values() for a in one["agents"]}
    sid = {name: next(sid for sid, (there, _) in stage.panes.items() if there == where) for name, where in pane.items()}
    wide = lambda cols=163: w.width() == cols and "back to the sidebar" in w.screen()
    narrow = lambda: w.width() == 34 and not w.hidden() and "back to the sidebar" not in w.screen()

    def widen():
        if not w.in_sidebar():
            w.keyboard()
        w.type("f")
        w.wait_for("the whole window", wide)
    w.keyboard()
    w.go_to("signup-form")
    w.type("f")
    # Its figures move eight times in 2.8 seconds, and each of these pictures is one of them
    pictures_ = [as_kept(draw_here(v, dict(as_now("ordinary"), keyboard=True), "--view", "wide", "--size", "163x47", "--no-header", "--frame", str(k))) for k in range(8)]
    moved = set()

    def there():
        grid = on_screen(w)[1:]
        clock = lambda rows: [re.sub(r"\b\d\d:\d\d\b", "00:00", row) for row in rows]
        moved.update(k for k, (words, look) in enumerate(pictures_) if (clock(words_of(grid)), look_of(grid)) == (clock(words), look))
        return len(moved) > 2
    w.record(until(there, 9), "f gives the list the whole window, which shows the desks, cell by cell, and their figures move", f"seen: {moved}\n" + w.screen())
    w.same("the keyboard is still in the list, and your page has no part of the window", (w.in_sidebar(), w.width()), (True, 163))
    w.type("f")
    w.check("f again makes it the sidebar with 34 columns, with the keyboard on the row where it was", lambda: narrow() and w.in_sidebar() and "signup-form" in w.selected())
    # tmux first makes the list wider with the window, and only then 34 columns again: for a moment it is as wide as the desks, which have no rows
    w.type("j")                         # a key for a row: from here on the list no longer has the row in mind that f left
    until(lambda: "signup-form" not in w.selected())
    w.type("k")
    until(lambda: "signup-form" in w.selected())
    w.term("resize-window", "-t", "term", "-x", 40, "-y", 48)
    until(lambda: w.frame("display", "-p", "#{window_width}") == "40")
    time.sleep(0.4)
    w.term("resize-window", "-t", "term", "-x", 163, "-y", 48)
    until(lambda: w.frame("display", "-p", "#{window_width}") == "163" and w.width() == 34)
    time.sleep(0.6)
    w.check("a window that is made narrow and wide again leaves the keyboard on the row where it was", lambda: narrow() and w.in_sidebar() and "signup-form" in w.selected(), 3)
    if "signup-form" not in w.selected():
        w.go_to("signup-form")
    widen()
    w.term("resize-window", "-t", "term", "-x", 210, "-y", 50)
    w.check("it grows with the window", lambda: wide(210))
    w.type("f")
    w.check("and is 34 columns afterwards", narrow)
    w.term("resize-window", "-t", "term", "-x", 163, "-y", 48)
    until(lambda: w.frame("display", "-p", "#{window_width}") == "163" and w.width() == 34)
    widen()
    w.type(HIDE)
    w.check("Ctrl+Shift+S on the whole window ends at the sidebar with 34 columns", narrow)
    w.back()
    env = {k: x for k, x in w.env.items() if k != "TMUX"}
    widen()
    subprocess.run([w.program, "go", pane["changelog-script"]], env=env)
    w.check("claude-sidebar go, as from the top bar, makes room for the Claude that it opens", lambda: narrow() and w.at().startswith("docs-site:changelog-script") and not w.in_sidebar())
    widen()
    subprocess.run([w.program, "next", w.client()], env=env)
    w.check("and so does claude-sidebar next", lambda: narrow() and w.at().startswith("webshop-api:retry-webhooks") and not w.in_sidebar())
    w.type(HIDE)
    until(w.hidden)
    subprocess.run([w.program, "go", pane["changelog-script"]], env=env)
    time.sleep(0.3)
    w.same("where you have hidden the list, go leaves it hidden", (w.hidden(), w.in_sidebar()), (True, False))
    w.type(HIDE)
    until(narrow)

    # the other ways back
    widen()
    w.type("\x1b")
    w.check("Esc leaves the whole window for your page", lambda: narrow() and not w.in_sidebar())
    widen()
    w.type("n")
    w.check("n goes to who needs you", lambda: narrow() and w.at().startswith("webshop-api:retry-webhooks") and not w.in_sidebar())
    widen()
    w.type("n")
    w.check("also when that is the one in the tab behind the whole window", lambda: narrow() and w.at().startswith("webshop-api:retry-webhooks") and not w.in_sidebar())
    # The keyboard can be brought back before the list is drawn as the sidebar again. That is a moment that no key meets for sure, so the list is asked itself.
    asked = w.ask_program("[s := m.Sidebar(), s.refresh(), s.picture(163, 47), s.at_desks, s.start_keyboard(), s.picture(34, 47), s.cursor][3::3]")
    w.same("then it is on the row of who needs you", asked.strip(), str([True, pane["retry-webhooks"]]))
    widen()
    w.type("v")
    w.check("v shows the view after the Overview in the sidebar, with the keyboard in it", lambda: narrow() and w.view() == "List" and w.in_sidebar() and w.selected())
    w.type("f")
    w.check("from the List f shows the desks too, and the bar marks the Overview", lambda: wide() and w.view() == "Overview" and "Left for you" in w.screen())
    shown = {(time.sleep(0.25), str(on_screen(w)[1:]))[1] for _ in range(10)}           # with the colours: some of the eight pictures differ in nothing else
    w.record(len(shown) > 4, "and their figures move also then", str(len(shown)))
    w.type("f")
    w.check("and f goes back to the List", lambda: narrow() and w.view() == "List")
    widen()
    w.type("v")
    w.check("while v goes on from the Overview that you were looking at, so to the List as well", lambda: narrow() and w.view() == "List")
    w.type("v")
    until(lambda: w.view() == "For you")
    w.type("v")
    until(lambda: w.view() == "Overview")
    widen()
    w.type("\x1b[<0;13;1M\x1b[<0;13;1m")
    w.check("a click on List in the bar leaves it for the List", lambda: narrow() and w.view() == "List")
    time.sleep(0.4)
    w.type("\x1b[<0;3;1M\x1b[<0;3;1m")
    until(lambda: w.view() == "Overview")
    widen()
    time.sleep(0.4)
    w.type("\x1b[<0;70;46M\x1b[<0;70;46m")
    time.sleep(0.4)
    w.record(wide(), "a click beside the desks changes nothing", w.screen())
    def click(text, button=0):
        time.sleep(0.4)
        row, line = next((i, line) for i, line in enumerate(w.screen().split("\n"), 1) if text in line)
        w.type(f"\x1b[<{button};{line.index(text) + 3};{row}M\x1b[<{button};{line.index(text) + 3};{row}m")
    for text, name, what in (("2 changelog-script", "docs-site:changelog-script", "a click on a desk"), ("1 checkout-tests", "webshop-api:checkout-tests", "on the third desk of a row"), ("2 signup-form", "customer-portal-frontend:signup-form", "on the second"),
                             ("1 architecture", "docs-site:architecture-overview-page", "on a desk of the second row"), ("Say when it may go live", "customer-portal-frontend:signup-form", "on what a Claude left for you, in the list at the right")):
        click(text)
        w.check(f"{what} opens that Claude", lambda: narrow() and w.at().startswith(name) and not w.in_sidebar())
        widen()
    w.type("tnfx")
    w.check("a note can be typed there, and its letters are letters", lambda: wide() is False and w.width() == 163 and "nfx" in w.screen())
    w.type("\x1b")
    until(wide)
    w.type("xXdr\r")
    time.sleep(0.4)
    w.record(wide() and "Close " not in w.screen(), "no key there is about a row that you cannot see", w.screen())
    w.type("\x1b")
    until(narrow)

    # with the mouse
    w.click("f whole window")
    w.check("a click on f at the foot gives it the whole window, with the keyboard in it", lambda: wide() and w.in_sidebar())
    time.sleep(0.5)
    w.record(wide() and w.in_sidebar(), "and it stays so", w.screen())
    for text, name in (("2 signup-form", "signup-form"), ("1 checkout-tests", "checkout-tests"), ("2 changelog-script", "changelog-script")):
        click(text, 2)
        w.check(f"a right-click on a desk asks before it closes that Claude: {name}", lambda: f"Close {name}?" in w.screen())
        w.type("n")
        until(lambda: "Close " not in w.screen())
    click("Usage", 2)
    time.sleep(0.4)
    w.record("Close " not in w.screen() and wide(), "and one beside the desks asks nothing", w.screen())
    w.check("and n keeps it, still on the whole window", lambda: wide() and w.in_sidebar() and "Close " not in w.screen() and "changelog-script" in w.tabs("docs-site"))
    w.type("\x1b")
    until(narrow)
    time.sleep(0.4)
    w.click("signup-form", button=2)
    w.check("a right-click in the sidebar brings the keyboard for its question", lambda: "Close signup-form?" in w.left() and w.in_sidebar())
    time.sleep(0.4)
    w.type("\x1b[<0;13;1M\x1b[<0;13;1m")
    w.check("a click on the bar drops the question, and the keyboard goes back to your page", lambda: w.view() == "List" and "Close " not in w.left() and not w.in_sidebar())
    def two_clicks():
        for name in ("signup-form", "checkout-tests"):      # you meant another one: the keyboard is in the list by then
            time.sleep(0.6)
            w.click(name, button=2)
            until(lambda: f"Close {name}?" in w.left())
        asked = "Close checkout-tests?" in w.left()
        w.type("n")
        until(lambda: "Close " not in w.left())
        return asked
    asked = two_clicks()                                    # it was the first click that brought it
    w.check("after two right-clicks on two rows, an answer other than y gives the keyboard back to your page as well", lambda: asked and "Close " not in w.left() and not w.in_sidebar(), 4)
    w.keyboard()
    asked = two_clicks()
    time.sleep(0.3)
    w.record(asked and w.in_sidebar() and bool(w.selected()), "and where you had put the keyboard in the list before them, it stays there", w.screen())
    w.back()
    w.keyboard()
    time.sleep(0.4)
    w.click("signup-form", button=2)
    until(lambda: "Close signup-form?" in w.left())
    time.sleep(0.4)
    w.type("\x1b[<0;3;1M\x1b[<0;3;1m")
    until(lambda: w.view() == "Overview" and "Close " not in w.left())
    time.sleep(0.3)
    w.record(w.in_sidebar() and bool(w.selected()), "where the keyboard was in the list before the right-click, that click on the bar leaves it there", w.screen())
    for answer in ("n", "\x1b"):
        w.click("signup-form", button=2)
        until(lambda: "Close signup-form?" in w.left())
        w.type(answer)
        until(lambda: "Close " not in w.left())
        time.sleep(0.3)
    w.record(w.in_sidebar() and bool(w.selected()) and w.has("customer-portal-frontend"), "and so does an answer other than y", w.screen())
    w.back()

    # a list that was made wide with the mouse
    def drag():
        w.frame("resize-pane", "-t", ":.0", "-x", 120)
        w.wait_for("desks in a wide list", lambda: w.width() == 120 and "Left for you" in w.screen())
    drag()
    w.type("\x1b[<0;13;1M\x1b[<0;13;1m")
    w.check("in a list that you dragged so wide that it has desks, a click on List in the bar gives the List in the sidebar", lambda: narrow() and w.view() == "List")
    w.keyboard()
    drag()
    w.type("f")
    w.check("f does what it says there: back to the sidebar", lambda: narrow() and w.view() == "List" and w.in_sidebar())
    drag()
    w.type("vv")
    w.check("and v goes on from the desks that you see, twice if you press it twice", lambda: narrow() and w.view() == "For you")
    w.type("v")
    until(lambda: w.view() == "Overview")
    w.back()

    # an answer that comes while you look at the desks is not read yet
    w.type("\x1b[I")
    until(w.focused)
    w.inner("switch-client", "-c", w.client(), "-t", "docs-site:changelog-script")
    widen()
    stage.fire(sid["changelog-script"], "Stop", last_assistant_message="Done.")
    until(lambda: w.state(pane["changelog-script"]) == "done")
    time.sleep(2.5)
    w.record(not w.option(pane["changelog-script"], "seen") and wide(), "an answer that comes in the tab behind the whole window does not count as seen", w.option(pane["changelog-script"], "seen"))
    w.type("\x1b")
    w.check("and does once you are back at it", lambda: w.option(pane["changelog-script"], "seen"))

    # a window that is too small for desks
    w.term("resize-window", "-t", "term", "-x", 80, "-y", 24)
    until(lambda: w.frame("display", "-p", "#{window_width}") == "80" and w.width() == 34)
    w.keyboard()
    w.type("f")
    w.check("in a window of 80 columns f gives the list all of it, and its last row says how to go back", lambda: w.width() == 80 and "f back to the sidebar" in w.screen())
    w.type("f")
    w.check("and the way back is the same", narrow)
    for now, after in (("Overview", "List"), ("List", "For you"), ("For you", "Overview")):
        until(lambda: narrow() and w.view() == now)
        w.type("f")
        until(lambda: w.width() == 80)
        w.type("v")
        w.check(f"without desks v goes on from the view that is there: from {now} to {after}, in the sidebar", lambda: narrow() and w.view() == after and w.in_sidebar())
    w.back()
    w.term("resize-window", "-t", "term", "-x", 163, "-y", 48)
    until(lambda: w.width() == 34)

    # the list ends while it has the whole window
    panes = lambda: (w.frame("list-panes", "-F", "#{pane_width} #{window_zoomed_flag} #{pane_pid} #{mouse_any_flag} #{cursor_flag}") or "").split("\n")
    w.inner("new-window", "-t", "webshop-api:", "-n", "keys", "cat -v")
    w.inner("switch-client", "-c", w.client(), "-t", "webshop-api:keys")
    for name in ("TERM", "KILL"):
        until(narrow)
        widen()
        os.kill(int(panes()[0].split()[2]), getattr(signal, "SIG" + name))
        w.check(f"when it is stopped there with {name}, the window is all yours: not zoomed, with a cursor and without the list's mouse", lambda: len(panes()) == 1 and panes()[0].split()[:2] == ["163", "0"] and panes()[0].split()[4] == "1")
        w.type("typed-" + name)
        w.check("and what you type arrives in your tab", lambda: "typed-" + name in (w.inner("capture-pane", "-p", "-t", "webshop-api:keys") or ""))
        subprocess.run([w.program, "reload"], env=w.env)
        w.wait_for("a new list", lambda: len(panes()) == 2 and "Needs you" in w.left())
    widen()
    subprocess.run([w.program, "reload"], env=w.env)
    w.check("reload there gives the sidebar", lambda: narrow() and "Needs you" in w.left())
    # The keyboard was in the list on the whole window, and tmux does not tell a new program in a pane that the keyboard is there
    w.check("and the new list knows that the keyboard is in it: it is on a row, and the last rows do not say how to bring it", lambda: w.in_sidebar() and w.selected() and "keys to this list" not in w.left(), 4)
    w.type("a")
    w.check("so the key that leaves the list leaves it", lambda: not w.in_sidebar() and not w.selected() and "keys to this list" in w.left(), 4)
    w.keyboard()
    w.go_to("signup-form")
    subprocess.run([w.program, "reload"], env=w.env)
    until(lambda: "Needs you" not in w.left(), 2)
    w.check("the same after a reload of the sidebar while the keyboard is in it", lambda: narrow() and "Needs you" in w.left() and w.in_sidebar() and w.selected() and "keys to this list" not in w.left(), 6)
    # While you are in another app, or in another window with the sidebar, a new list does not have your keyboard yet
    def new_list(name, late=0):
        """Start the list again with a stand-in for tmux that notes every look, which is two questions about when a terminal was last used, and
        that can leave the first of them without an answer. Then wait until its second look is over: a row that is chosen late would be seen too."""
        place = w.home / "looks" / name
        place.mkdir(parents=True)
        (place / "asked").write_text("")
        (place / "tmux").write_text(f"#!/bin/sh\ncase \"$*\" in *client_activity*) echo look >> {place}/asked; [ $(wc -l < {place}/asked) -gt {late} ] || exec sleep 7;; esac\nexec {shlex.quote(TMUX)} \"$@\"\n")
        (place / "tmux").chmod(0o755)
        subprocess.run([w.program, "reload"], env=dict(w.env, PATH=str(place) + os.pathsep + w.env["PATH"]))         # tmux gives a new pane the PATH of the command that made it
        w.wait_for("two looks of a new list", lambda: (place / "asked").read_text().count("look") >= 5 + late and "Needs you" in w.left(), 25)
        return bool(w.selected()), "keys to this list" in w.left()
    w.type("\x1b[O")
    until(lambda: not w.focused() and not w.selected())
    away = new_list("away")
    w.type("\x1b[I")
    w.check("a list that starts while you are in another app shows no row of the keyboard until you come back", lambda: away == (False, True) and w.selected() and "keys to this list" not in w.left())
    w.same("one whose first look got no answer from tmux finds that the keyboard is in it with a later look", (new_list("late", 1), w.in_sidebar()), ((True, False), True))
    w.type("\x1b[O")
    until(lambda: not w.focused() and not w.selected())
    w.same("and does not take it to be there while you are in another app", new_list("away-late", 1), (False, True))
    w.type("\x1b[I")
    until(w.selected)
    subprocess.run([w.program, "reload"], env=w.env)
    until(lambda: "Needs you" not in w.left(), 2)
    w.wait_for("a list that asks tmux itself again", lambda: "Needs you" in w.left() and w.selected())
    w.back()

    # only the Claude in the tab behind the whole window waits
    for name, where in pane.items():
        if name != "retry-webhooks" and w.state(where) != "work":
            w.inner("set", "-p", "-t", where, "@claude_state", "idle")
    w.inner("switch-client", "-c", w.client(), "-t", pane["retry-webhooks"])
    until(lambda: w.at().startswith("webshop-api:retry-webhooks") and "signup-form" in w.left() and "Finished" not in w.left())
    for how, do in (("u", lambda: w.type("u")), ("claude-sidebar next", lambda: subprocess.run([w.program, "next"], env=env))):
        widen()
        w.same("(next --say names the one behind the whole window)", subprocess.run([w.program, "next", "--say"], env=env, capture_output=True, text=True).stdout.split("\t")[0], "needs")
        do()
        w.check(f"{how} opens the one in the tab behind the whole window, which you do not see", lambda: narrow() and w.at().startswith("webshop-api:retry-webhooks") and not w.in_sidebar())
        time.sleep(0.5)             # a sentence of tmux comes a moment after the room was made
        w.record("waiting for you" not in w.screen(), "and does not say that nobody else waits", w.screen())
    w.inner("set", "-p", "-t", pane["retry-webhooks"], "@claude_state", "idle")
    widen()
    subprocess.run([w.program, "next"], env=env)
    w.check("when nobody waits, claude-sidebar next makes room for the sentence that says so", lambda: narrow() and "Nobody is waiting for you" in w.screen())


def two(w):
    """Two windows with the sidebar on the same tmux, and one without."""
    w.session("alpha", "home", "one", "two")
    w.session("beta", "home", "three")
    for tab in ("alpha:one", "alpha:two", "beta:three"):
        w.claude(tab + ".1", "done", "Task " + tab, 60, seen=True)
    ids = {tab: w.inner("display", "-p", "-t", tab + ".1", "#{pane_id}") for tab in ("alpha:one", "alpha:two", "beta:three")}
    own, env = w.names["term"], {k: x for k, x in w.env.items() if k != "TMUX"}
    run = lambda *what: subprocess.run([w.program, *what], env=env, capture_output=True, text=True)

    def in_(number, do):
        w.names["term"] = f"{own}-{number}"
        try:
            return do()
        finally:
            w.names["term"] = own

    def windows():
        """For each window, in the order in which they were opened: its session, the width of its list, whether that covers the page, and what the page shows."""
        found, at = {}, dict(line.split(" ", 1) for line in w.inner("list-clients", "-F", "#{client_name} #{session_name}:#{window_name}").split("\n"))
        for line in w.frame("list-panes", "-a", "-F", "#{session_id} #{pane_index} #{pane_width} #{window_zoomed_flag}#{pane_active} #{pane_tty}").split("\n"):
            session, index, cols, whole_, tty = line.split(" ")
            found.setdefault(session, []).extend([int(cols), whole_ == "11"] if index == "0" else [at.get(tty), tty])
        return [found[session] for session in sorted(found, key=lambda one: int(one[1:]))]
    wide = lambda number: windows()[number - 1][:2] == [160, True]
    narrow = lambda number: windows()[number - 1][:2] == [34, False]
    page = lambda number: windows()[number - 1][2]

    # NO_COLOR belongs to a window, not to the tmux around them that the first one started
    colours = lambda number: (any(cell[1] or cell[2] for row in in_(number, lambda: on_screen(w)) for cell in row[:34]), "#" in w.frame("show", "-v", "-t", w.frame("list-sessions", "-F", "#{session_id}").split("\n")[number - 1], "status-style"))
    in_(1, lambda: w.open("alpha:one", NO_COLOR="1"))
    w.same("a window that is opened with NO_COLOR has no colours, in the list and in the bar", colours(1), (False, False))
    in_(2, lambda: w.start(w.program + " open"))
    w.wait_for("two windows", lambda: len(windows()) == 2 and all(len(one) == 4 and one[2] for one in windows()) and "Finished" in in_(2, w.left))
    w.same("one that is opened beside it without NO_COLOR has them", (colours(2), colours(1)), ((True, True), (False, False)))
    run("reload")
    w.check("and reload without it gives both windows colours", lambda: (colours(1), colours(2)) == ((True, True), (True, True)))
    until(lambda: all("Finished" in in_(number, w.left) for number in (1, 2)))

    # which window go and next act on
    w.inner("switch-client", "-c", windows()[1][3], "-t", "beta:home")
    until(lambda: page(1) == "alpha:one" and page(2) == "beta:home")
    in_(1, lambda: w.type("\x1b[O"))
    in_(2, lambda: w.type("\x1b[I "))
    time.sleep(1.2)                             # tmux keeps the time of the last use in whole seconds
    in_(2, lambda: w.type("\x1b[O"))
    in_(1, lambda: w.type("\x1b[I"))
    in_(1, lambda: w.click("f whole window"))
    until(lambda: wide(1))
    in_(1, lambda: w.type("\x1b[B"))
    time.sleep(0.2)
    run("go", ids["alpha:two"])
    w.check("go acts on the window that you used last, also when you only used the list in it, and makes room there", lambda: narrow(1) and page(1) == "alpha:two")
    w.same("the other window stays as it is", page(2), "beta:home")
    in_(1, lambda: w.click("f whole window"))
    until(lambda: wide(1))
    run("next")
    w.check("and so does next", lambda: narrow(1) and page(1) != "alpha:two" and page(2) == "beta:home")
    # A terminal that never says that you left it (one on another computer, say) keeps tmux's mark of the window you are in for ever.
    in_(2, lambda: w.type("\x1b[I"))
    time.sleep(1.2)
    in_(1, lambda: w.type("\x1b[I "))
    in_(1, lambda: w.type("\x1b[O"))             # as a click on the bar of the desktop does, right before it starts go
    time.sleep(0.2)
    run("go", ids["alpha:two"])
    w.check("go acts on the window that you used last, also when another one still counts as the one you are in because its terminal never said that you left",
            lambda: page(1) == "alpha:two" and page(2) == "beta:home", 3)
    in_(2, lambda: w.type("\x1b[O"))

    # next --say names what next opens. The two windows differ in that: each stands on one of the two Claudes that wait, and next opens the other
    w.inner("set", "-p", "-t", ids["alpha:one"], "@claude_state", "idle")
    w.inner("switch-client", "-c", windows()[1][3], "-t", "beta:three")
    until(lambda: page(1) == "alpha:two" and page(2) == "beta:three")
    time.sleep(1.2)
    in_(2, lambda: w.type("\x1b[I "))            # your own tmux saw this window last: nothing that you press in a list reaches it
    in_(2, lambda: w.type("\x1b[O"))
    time.sleep(1.2)
    in_(1, lambda: w.type("\x1b[I"))
    in_(1, lambda: w.click("f whole window"))
    until(lambda: wide(1))
    in_(1, lambda: w.type("f"))
    until(lambda: narrow(1))
    in_(1, lambda: w.type("\x1b"))
    time.sleep(0.3)
    w.inner("set", "-g", "@claude_round", "")
    said = run("next", "--say").stdout.rstrip("\n").split("\t")
    run("next")
    w.check("next --say names the Claude that next then opens: the one for the window that you used last, where the two windows differ", lambda: said[1:4:2] == ["beta", "three"] and page(1) == "beta:three", 3)
    w.same("(and the other window stays as it is)", page(2), "beta:three")
    w.inner("set", "-p", "-t", ids["alpha:one"], "@claude_state", "done")
    w.inner("switch-client", "-c", windows()[0][3], "-t", "alpha:two")
    w.inner("switch-client", "-c", windows()[1][3], "-t", "beta:home")
    until(lambda: page(1) == "alpha:two" and page(2) == "beta:home")

    # both of them covered
    for number in (1, 2):
        in_(number, lambda: w.click("f whole window"))
        until(lambda: wide(number))
    run("next", windows()[1][3])
    w.check("next for one window makes room in that one", lambda: narrow(2) and page(2) != "beta:home")
    time.sleep(0.3)
    w.record(wide(1), "and the list of the other one keeps its whole window and the keyboard", str(windows()))

    # a terminal without the sidebar
    time.sleep(1.2)
    in_(3, lambda: w.start(f"{shlex.quote(TMUX)} -L {w.names['inner']} attach -t alpha:home"))
    plain_ = lambda: next(line.split(" ")[1] for line in w.inner("list-clients", "-F", "#{client_name} #{session_name}:#{window_name}").split("\n") if line.split(" ")[0] not in [one[3] for one in windows()])
    until(lambda: plain_() == "alpha:home")
    in_(3, lambda: w.type(" "))
    for one in windows():
        w.inner("switch-client", "-c", one[3], "-t", "beta:home")
    time.sleep(0.2)
    run("go", ids["alpha:two"])
    w.check("a terminal without the sidebar is the one that go acts on when you used that last", lambda: plain_() == "alpha:two")
    w.same("and both windows stay as they are", (wide(1), narrow(2), page(1), page(2)), (True, True, "beta:home", "beta:home"))


def used(w):
    """The live list in use: its keys, notes, the box with the changes, two lists, the settings, a broken update, and how it leaves the terminal."""
    stage = play(w, "ordinary", w.home / "used", seen=False)
    pane = {a["name"]: stage.panes[a["sid"]][0] for x in stage.moment["sessions"] for one in x["windows"].values() for a in one["agents"]}
    sid = {name: next(sid for sid, (there, _) in stage.panes.items() if there == where) for name, where in pane.items()}
    kept = stage.stored
    page = w.home / "page.txt"
    subprocess.run(["git", "config", "--file", str(w.home / ".gitconfig"), "core.pager", f"tee {page} | cat"])
    w.open("webshop-api", **theirs(w))
    w.inner("select-window", "-t", "webshop-api:checkout-tests")

    # d, on a change of one line and a new file whose name holds signs that a terminal acts on
    changed = stage.where[sid["changelog-script"]]
    text = (changed / "part-0.txt").read_text()
    (changed / "part-0.txt").write_text(text.replace("line 7 of part 0\n", "line seven\n"))
    (changed / "a \x1b[31mred;$(touch oops).txt").write_text("the new file\n")
    w.keyboard()
    w.go_to("changelog-script")
    looked = w.inner("capture-pane", "-p", "-t", pane["changelog-script"])
    w.type("d")
    w.check("d shows the changes since the request through your own pager: the changed line and the new file", lambda: "+line seven" in plain(page.read_text()) and "+the new file" in plain(page.read_text()))
    w.check("the box is over your tmux, and says whose changes they are", lambda: "Changes of changelog-script" in w.screen() and not w.in_sidebar())
    w.record("\x1b[31mred" not in page.read_text() and "a [31mred;$(touch oops).txt" in plain(page.read_text()) and not list(w.home.rglob("oops")), "a file name reaches the terminal without its control signs, and never a shell", page.read_text()[:300])
    w.type(" ")
    w.check("any key closes the box when your pager ended at once", lambda: "Changes of" not in w.screen())
    w.same("nothing was typed into the Claude", w.inner("capture-pane", "-p", "-t", pane["changelog-script"]), looked)
    stage.fire(sid["changelog-script"], "Stop", last_assistant_message="Done.")
    w.check("the box counts the same files as the row does when it finishes", lambda: "2 files +2 −1" in w.flat() and plain(page.read_text()).count("diff --git") == 2)
    if shutil.which("less"):
        (w.home / ".gitconfig").write_text("[core]\n\tpager = less\n")
        w.keyboard()
        w.go_to("changelog-script")
        w.type("d")
        until(lambda: "+line seven" in w.screen())
        time.sleep(1.2)
        w.record("+line seven" in w.screen() and "+the new file" in w.screen(), "the real less stays open, also with a change of one screen", w.screen())
        w.type("j")
        time.sleep(0.5)
        w.record("Changes of" in w.screen(), "and it is really less that is there: a key that means nothing to our box moves in it", w.screen())
        w.type("q")
        w.check("and q in it closes the box", lambda: "Changes of" not in w.screen())
    w.keyboard()
    for name, says in (("checkout-tests", "Nothing is different since you last checked its work."), ("architecture-", "they are counted from your request until you check the work.")):
        if not w.in_sidebar():
            w.keyboard()
        w.go_to(name)
        w.type("d")
        w.check(f"where there is nothing to show the box says why: {says}", lambda: says in w.screen())
        w.type(" ")
        until(lambda: "Changes of" not in w.screen())

    (w.home / ".gitconfig").write_text(f"[core]\n\tpager = tee {page} | cat\n")
    page.write_text("")
    w.keyboard()
    w.type("vv")
    until(lambda: w.view() == "For you")
    w.go_to("Dark mode")
    w.type("d")
    w.check("d works for work whose tab is closed", lambda: "+new line" in plain(page.read_text()) and "Changes of dark-mode" in w.screen())
    w.type(" ")
    until(lambda: "Changes of" not in w.screen())
    w.keyboard()
    w.type("v")
    until(lambda: w.view() == "Overview")
    w.back()

    # n, u and x
    stage.fire(sid["checkout-tests"], "Interrupt", source="user", reason="stop")
    w.inner("select-window", "-t", "docs-site:architecture-overview-page")
    w.inner("switch-client", "-c", w.client(), "-t", "docs-site")
    until(lambda: w.at().startswith("docs-site:"))
    w.keyboard()
    w.type("n")
    w.check("n goes to who needs you", lambda: w.at().startswith("webshop-api:retry-webhooks"))
    w.keyboard()
    w.type("n")
    w.check("and says so when it is the only one", lambda: "Only this Claude needs you." in w.left())
    stage.fire(sid["retry-webhooks"], "PostToolBatch", tool_calls=[])
    stage.fire(sid["retry-webhooks"], "Stop", last_assistant_message="Done.")
    until(lambda: w.state(pane["retry-webhooks"]) == "done" and "Needs you" not in w.left())
    w.go_to("signup-form")
    w.type("x")
    w.check("x on Finished says that you checked it", lambda: w.option(pane["signup-form"], "checked") == w.option(pane["signup-form"], "since"))
    w.check("and it is no longer among what is to check", lambda: sid["signup-form"] not in kept()["work"])
    for name in ("retry-webhooks", "changelog-script"):
        w.go_to(name)
        w.type("x")
        until(lambda: w.option(pane[name], "checked"))
    w.go_to("architecture-")
    w.type("x")
    w.check("x on an Idle one puts it away", lambda: w.option(pane["architecture-overview-page"], "away"))
    w.type("n")
    w.check("with one Your turn and one put away, n says that nothing needs you", lambda: "Nothing needs you." in w.left().split("\n", 9)[-1])
    w.back()
    w.check("and the foot counts the one that is put away", lambda: "1 put away" in w.left(), 8)
    w.keyboard()
    w.type("u")
    w.check("and u goes to that one, because what you checked and what you put away does not wait for you", lambda: w.at().startswith("webshop-api:checkout-tests") and not w.in_sidebar())
    w.click("1 put away")
    w.check("a click on that count opens the List, where it still has its row", lambda: w.view() == "List" and "Idle · put away" in w.left())
    w.keyboard()
    w.go_to("architecture-overview-page")
    w.type("x")
    w.check("and x there brings it back", lambda: not w.option(pane["architecture-overview-page"], "away") and "put away" not in w.left())

    # a note
    w.type("t")
    w.check("t opens a line for a note", lambda: "Your note:" in w.left())
    w.type("x n d")
    w.check("in it the letters of the keys are letters", lambda: "x n d" in w.left() and w.has("docs-site"))
    subprocess.run([w.program, "poke"], env=w.env)
    w.type("\x1b[O")
    until(lambda: not w.focused())
    w.type("\x1b[I")
    until(w.focused)
    w.record("x n d" in w.left(), "it survives another tab and another app", w.left())
    if not w.in_sidebar():
        w.keyboard()
    w.frame("select-pane", "-t", ":.1")
    w.check("while your keys go to Claude, the line says how to go on typing", lambda: "a  go on typing" in w.left() and "▏" not in w.left() and "Enter keep" not in w.left())
    w.click("x n d")
    w.check("and a click on it brings the keyboard back to it", lambda: w.in_sidebar() and "x n d▏" in w.left())
    w.type("!?")
    w.type("\x7f")
    w.type("\x1b[200~ call Kim\nabout q\x1b[201~")
    w.type("\r")
    w.check("Enter keeps it, and what you paste in it is one line", lambda: "x n d! call Kim about q" in [one["text"] for one in kept()["notes"]])
    w.click("For you")
    w.check("it stands under Your notes", lambda: "x n d! call Kim about q" in w.flat())
    w.record(w.in_sidebar(), "and a click in the bar leaves the keyboard where it is")
    w.type("t")
    until(lambda: "Your note:" in w.left())
    w.type("gone\x1b")
    w.check("Esc drops a note", lambda: "Your note:" not in w.left())
    w.same("and keeps nothing of it", [one["text"] for one in kept()["notes"] if "gone" in one["text"]], [])
    if not w.in_sidebar():
        w.keyboard()
    w.type("\x1b[200~xXqs\r\x1b[201~")
    time.sleep(0.5)
    w.record(w.in_sidebar() and "Close " not in w.left() and "New session" not in w.screen(), "a text that is pasted on the list presses no keys", w.left())
    w.back()

    # another list, in a terminal of its own
    names = w.names["term"]
    here = w.view()
    w.names["term"] = names + "-2"
    w.start(w.program + " list", cols=34, rows=47, **theirs(w))
    w.check("a new list starts with the view that was open last", lambda: w.view() == here == "For you")
    w.type("v")
    w.check("each list has its own view", lambda: w.view() == "Overview")
    w.type("f")
    w.check("a list in a terminal of its own says after f that the width decides there", lambda: "The width decides here: from 90 columns on the list is the whole window." in w.flat())
    w.term("resize-window", "-t", "term", "-x", 120, "-y", 47)
    until(lambda: "Left for you" in w.screen())
    # The sentence of f goes after 4 seconds, with the list's next look. A fixed wait of 4.2 was too short on a slow computer: that look came later.
    gone = until(lambda: "The width decides here" not in w.screen(), 15)
    w.record(gone, "(it no longer says so)", w.screen())
    w.type("v")
    w.check("so does v where that list is so wide that it has the desks", lambda: "The width decides here: from 90 columns on" in w.screen())
    w.term("resize-window", "-t", "term", "-x", 34, "-y", 47)
    w.check("and its view stays the same", lambda: "width decides" in w.flat() and w.view() == "Overview")
    time.sleep(1.5)
    w.names["term"] = names
    w.same("and a change in one leaves the other", w.view(), "For you")
    w.names["term"] = names + "-2"

    # how a list leaves the terminal
    state = lambda: w.term("display", "-p", "-t", "term", "#{alternate_on} #{cursor_flag} #{mouse_any_flag} #{mouse_sgr_flag}")
    for how, stop in (("ended with q", lambda: w.type("q")), ("stopped from outside", lambda: os.kill(int((w.home / "pid").read_text()), signal.SIGTERM))):
        (w.home / "around.sh").write_text(f"echo BEFORE\nsh -c 'echo $$ > {w.home}/pid; exec {w.program} list'\necho AFTER\nexec sleep 600\n")
        w.start(f"sh {w.home}/around.sh", **theirs(w))
        until(lambda: w.view() and state() == "1 0 1 1")
        during = state()
        stop()
        w.check(f"a list that is {how} leaves the terminal as it was: no other screen, a cursor, no mouse", lambda: (during, state()) == ("1 0 1 1", "0 1 0 0") and re.match(r"BEFORE\s+AFTER", w.screen()))

    # settings, while it runs
    stage.fire(sid["checkout-tests"], "UserPromptSubmit", prompt="go on")
    w.start(w.program + " list", **theirs(w))
    until(lambda: w.view() == "Overview" and "Working" in w.left())
    moving = lambda: len({(time.sleep(0.25), w.screen())[1] for _ in range(9)})
    before = moving()
    choose = lambda *what: subprocess.run([w.program, "set", *what], env=w.env, capture_output=True)
    choose("motion", "still")
    # The clock and the times go on: they can change once a minute meanwhile
    w.record(before > 1 and until(lambda: moving() == 1, 8), "a running list hears of a setting: with motion still, nothing moves", str(before))
    choose("theme", "light")
    w.check("and another theme is there within a moment", lambda: w.coloured("Overview", "188;192;204") or "38;2;205;214;244" not in w.screen(True), 3)
    (w.home / ".config/claude-sidebar/settings").write_text("motion = still\n")          # a theme that you chose would count for more
    w.start(w.program + " list", NO_COLOR="1", **theirs(w))
    w.check("NO_COLOR gives a list without colours", lambda: "Overview" in w.left() and not re.search(r"\x1b\[[0-9;]*(38|48|3[0-7]|4[0-7]|9[0-7])[;m]", w.screen(True)))
    page.write_text("")
    w.type("vv")
    until(lambda: "To check" in w.left())
    for _ in range(40):                 # without colours only the bar at its left says which row it is
        if re.search("[▎▌]Dark mode", w.left()):
            break
        w.type("j")
        time.sleep(0.08)
    w.type("d")
    w.check("nor has the box that d opens from it any, although your tmux was started without NO_COLOR", lambda: "+new line" in page.read_text() and "\x1b[" not in page.read_text())
    w.names["term"] = names             # it is over your own tmux, in the first terminal
    until(lambda: "Changes of" in w.screen())
    w.type(" ")
    until(lambda: "Changes of" not in w.screen())
    w.names["term"] = names + "-2"
    # The other way round: your tmux was started by a window with NO_COLOR, and this list runs without it
    w.inner("set-environment", "-g", "NO_COLOR", "1")
    w.start(w.program + " list", **theirs(w))
    until(lambda: "To check" in w.left() and "\x1b[" in w.screen(True))
    page.write_text("")
    w.go_to("Dark mode")
    w.type("d")
    w.check("and a list with colours has them in that box, although your tmux was started with NO_COLOR", lambda: "+new line" in plain(page.read_text()) and "\x1b[" in page.read_text())
    w.inner("set-environment", "-g", "-u", "NO_COLOR")
    w.names["term"] = names
    until(lambda: "Changes of" in w.screen())
    w.type(" ")
    until(lambda: "Changes of" not in w.screen())
    w.names["term"] = names + "-2"
    w.type("v")                         # the Overview again
    until(lambda: "To check" not in w.left())
    w.term("resize-window", "-t", "term", "-x", 160, "-y", 60)
    w.open(**theirs(w))                 # the tmux of the full view runs already, for a terminal with colours: it has to be told
    w.names["term"] = names
    w.start(w.program + " open", NO_COLOR="1", **theirs(w))
    w.check("also in the full view, whose tmux hears of it", lambda: "Overview" in w.left() and not [codes for row in w.rows() for _, codes in row if codes.strip()])

    # half an update
    w.open(**theirs(w))
    until(lambda: w.view() == "Overview")
    views_ = Path(w.program).parent / "claude-sidebar-views.py"
    whole = views_.read_text()
    views_.unlink()
    views_.write_text("VIEWS = 1\nFRAME, ONCE, WIDE = {'once': 0.16, 'calm': 0.5, 'lively': 0.35}, {}, 90\ndef picture(*_, **__): raise ValueError('half')\n")
    subprocess.run([w.program, "reload"], env=w.env)
    w.check("when the file that draws fails, the list still says every Claude with its status, and what to do", lambda: "Update not complete." in w.left() and re.search("Working +checkout-tests", w.left()))
    w.type(LEAD + "a")
    until(w.in_sidebar)
    for key in "jxXdr\r":
        w.type(key)
    time.sleep(0.6)
    w.record("Update not complete." in w.left() and w.has("docs-site") and w.width() == 34, "and no key ends that list or closes anything", w.left())
    views_.unlink()
    subprocess.run([w.program, "reload"], env=w.env)
    w.check("also when that file is not there at all", lambda: "Update not complete." in w.left() and re.search("Working +checkout-tests", w.left()))
    w.type("\x1b[I")
    until(w.focused)
    stage.fire(sid["checkout-tests"], "Stop", last_assistant_message="Done.")
    w.check("then one that finishes is shown there", lambda: re.search("Finished +checkout-tests", w.left()))
    stage.fire(sid["changelog-script"], "PermissionRequest", tool_name="AskUserQuestion", tool_input={"questions": [{"question": "Tea or coffee?"}]})
    w.check("and one that starts to need you", lambda: re.search("Needs you +changelog-script", w.left()))
    time.sleep(1.5)
    w.record("Update not complete." in w.left() and w.width() == 34, "and neither of them ends the list", w.screen())

    views_.write_text(whole)
    subprocess.run([w.program, "reload"], env=w.env)
    w.check("after the whole update it is itself again", lambda: w.view() == "Overview" and "Update" not in w.left())

    # uninstalled while the list is open
    if not w.in_sidebar():
        w.keyboard()
    state, lists = w.home / ".local/state/claude-sidebar", family(w.frame("list-panes", "-a", "-F", "#{pane_pid}").split())
    there = state.exists()
    done = subprocess.run([sys.executable, str(TOOL / "install.py"), "uninstall"], env=w.env, capture_output=True, text=True)
    w.same("uninstalling deletes what the sidebar kept, also while the list is open", (there, done.returncode, state.exists()), (True, 0, False))
    w.type("vvt")
    until(lambda: "Your note:" in w.left())
    w.type("buy milk\r")
    w.check("a note that you type in that list then is not lost without a word", lambda: "Could not keep the note." in w.flat())
    w.type("\x1b")
    w.frame("kill-server")
    until(lambda: not any(map(alive, lists)), 16)
    w.same("and that list, still used and then closed, does not bring the deleted folder back", state.exists(), False)


def steady(w):
    """What must never end the list or make its keys useless, and what it keeps when it does end. It runs in a terminal of its own here."""
    folder, about = w.home / "steady", dict(cols=34, rows=47, CLAUDE_SIDEBAR_VIEW="overview")
    folder.mkdir()
    file = lambda: next(w.home.glob(f".local/state/claude-sidebar/{w.names['inner']}-*/for-you.json"), None)
    kept = lambda: json.loads(file().read_text())
    (folder / "list.sh").write_text(f"echo $$ > {folder}/pid\nexec {w.program} list\n")
    listed = lambda **env: w.start(f"sh {folder}/list.sh", **about, **env)

    own = w.names["term"]

    def yours(do):
        """Do this in a second terminal, the one that you work in. The list is in the first one."""
        w.names["term"] = own + "-2"
        do()
        w.names["term"] = own

    def work():
        w.session("alpha", "home", "one", "two")
        w.claude("alpha:one.1", "work", "Task one", 60)
        w.claude("alpha:two.1", "idle", "Task two", 60)
        yours(lambda: w.start(f"{shlex.quote(TMUX)} -L {w.names['inner']} attach -t alpha", cols=100, rows=30))

    # tmux goes away and comes back
    listed()
    w.check("without a tmux the list says so", lambda: "tmux is not running." in w.left())
    work()
    w.check("and shows the Claudes once there is one", lambda: w.word("one") == "Working")
    w.type("tbuy milk")
    until(lambda: "buy milk" in w.left())
    w.inner("kill-server")
    w.check("when tmux ends, with a Claude at work, the list stays and says so, and the note is still on its line", lambda: "tmux is not running." in w.left() and "buy milk▏" in w.left())
    w.type("\r")
    w.check("Enter says there that it could not be kept", lambda: "tmux is not running." in w.left() and "Could not keep the note." in w.left() and "buy milk▏" in w.left())
    work()
    w.check("it goes on when tmux is there again, and the note that was typed is still there", lambda: w.word("one") == "Working" and "buy milk▏" in w.left())
    w.type("\r")
    w.check("and can be kept then", lambda: [one["text"] for one in kept()["notes"]] == ["buy milk"])

    # keys that arrive together, or in parts
    until(lambda: "Your note:" not in w.left())
    where = lambda: w.inner("list-clients", "-F", "#{window_name}")
    before = where()
    w.type("tbuy milk and bread")
    for key in ("\x1b\r", "\x1bv", "\x1b ", "\x1bx"):
        w.type(key)
        time.sleep(0.15)
    w.record("milk and bread▏" in w.left() and (w.view(), where()) == ("Overview", before), "a key with Alt loses no note, types nothing in it and is not a key of the list", w.left())
    w.type("\x1b\x7f")
    w.check("but Alt+Backspace takes the last word away", lambda: "buy milk and" in w.left() and "bread" not in w.left())
    w.type("\x1b")
    w.check("and Esc drops the note", lambda: "Your note:" not in w.left())
    w.type("\x1b\r\x1bv")
    time.sleep(0.3)
    w.same("nor is it one on a row", (w.view(), where()), ("Overview", before))
    w.type("X")
    until(lambda: "Close " in w.left())
    w.type("\x1b\r")
    w.check("a question is dropped by it, and nothing is opened or closed", lambda: "Close " not in w.left() and where() == before and len(w.tabs("alpha")) == 3)
    for extra in (1016, 1017, 1018):
        w.type("t")
        until(lambda: "Your note:" in w.left())
        w.type(f"\x1b[200~{'a' * extra}\x1b[201~")
        until(lambda: "aaaa" in w.left())
        time.sleep(0.3)
        w.type("\x1b")
        w.check(f"after a paste of {extra} letters the keys are keys again", lambda: "Your note:" not in w.left(), 3)

    for what, first, then, seen in (("on the list", "", "t", "Your note:"), ("into a note", "t", "\x15short", "short▏")):
        w.type(first)
        until(lambda: not first or "Your note:" in w.left())
        for part in ("\x1b[200~", *["log " * 500] * 6, "\x1b[201~"):          # tmux takes no longer text in one command
            w.type(part)
        w.type(then)
        started = time.monotonic()
        until(lambda: seen in w.left(), 30)
        w.record(time.monotonic() - started < 2, f"after 12,000 letters are pasted {what} the next key is answered at once", f"{time.monotonic() - started:.1f} seconds")
        w.type("\x1b")
        until(lambda: "Your note:" not in w.left())

    # a tmux that does not answer in time
    (folder / "bin").mkdir()
    (folder / "bin/tmux").write_text(f"#!/bin/sh\ncase \"$*\" in *' set -p -t '*' @claude_seen '*) [ -e {folder}/late ] || {{ touch {folder}/late; exec sleep 7; }};; esac\nexec {shlex.quote(TMUX)} \"$@\"\n")
    (folder / "bin/tmux").chmod(0o755)
    listed(PATH=str(folder / "bin") + os.pathsep + w.env["PATH"])
    until(lambda: w.word("one") == "Working")
    w.claude("alpha:home.1", "done", "Task home", 5, said="It works")
    w.wait_for("the moment in which tmux does not answer", (folder / "late").exists)
    w.check("a tmux that does not answer for five seconds does not end the list, which does what it wanted a look later", lambda: w.option("alpha:home.1", "seen") and w.word("home") == "Finished" and w.word("one") == "Working", 12)

    # when you last used the terminal
    used = lambda: int(w.inner("list-clients", "-F", "#{client_activity}") or 0)
    for how, stop in (("you press q", lambda: w.type("q")), ("it is stopped", lambda: os.kill(int((folder / "pid").read_text()), signal.SIGTERM)), ("its window is closed", lambda: w.term("kill-server"))):
        listed()
        until(lambda: w.word("one") == "Working" and kept().get("seen"))
        time.sleep(1.2)
        yours(lambda: w.type(" "))
        until(lambda: used() > kept()["seen"])
        last, before = used(), kept()["seen"]
        time.sleep(1.3)                     # it looks once a second
        stop()
        w.record(before < last and until(lambda: kept()["seen"] == last, 5), f"when {how}, the list still stores when you last used the terminal", str((before, last, kept()["seen"])))
    for name in ("INT", "TERM", "HUP"):
        w.start(f"sh {folder}/list.sh; echo ended $?; exec sleep 600", **about)
        until(lambda: w.word("one") == "Working")
        os.kill(int((folder / "pid").read_text()), getattr(signal, "SIG" + name))
        until(lambda: "ended" in w.left())
        w.same(f"the signal {name} ends it without a word on your screen", w.left().strip(), "ended 0")
    file().write_text(json.dumps(dict(kept(), seen=kept()["seen"] - 1200)))
    listed()
    w.check("a list that starts twenty minutes after that shows what happened meanwhile", lambda: "While you were away · 20m" in w.left())
    w.type("\x1b")
    w.check("until you press Esc", lambda: "While you were away" not in w.left() and w.word("one") == "Working", 5)


class Listed:
    """A program in a terminal that the check owns: everything that it writes can be read, and how it ends can be seen."""

    def __init__(self, command, env, rows=47, cols=34):
        self.master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        self.before, self.got, self.reading = termios.tcgetattr(slave), b"", True
        self.run = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=subprocess.PIPE, env=env, start_new_session=True)
        os.close(slave)
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self):
        while self.reading:
            try:
                if select.select([self.master], [], [], 0.05)[0]:
                    part = os.read(self.master, 65536)
                    if not part:
                        return              # so a Mac says that the program has ended; read on, it would say so again at once, for ever
                    self.got += part
            except OSError:
                return                      # and so does Linux: nothing is left to read

    def seen(self):
        return plain(self.got.decode("utf-8", "replace"))

    def close_terminal(self):
        """As when the terminal goes away without a signal: the program then reads nothing."""
        self.reading = False
        self.reader.join()
        os.close(self.master)
        self.master = None

    def ended(self, wait):
        """How it ended: its exit code, negative for a signal, or None when it still runs after this many seconds; and what it complained about."""
        try:
            self.run.wait(wait)
        except subprocess.TimeoutExpired:
            return None, ""
        self.reader.join(1)
        return self.run.returncode, self.run.stderr.read().decode("utf-8", "replace")

    def remove(self):
        if self.run.poll() is None:
            self.run.kill()                 # a list that hangs hears nothing else
            self.run.wait()
        self.reading = False
        self.reader.join()
        self.run.stderr.close()
        if self.master is not None:
            os.close(self.master)


def alive(pid):
    try:
        os.kill(int(pid), 0)
    except OSError:
        return False
    return True


LISTS = int(os.environ.get("CST_LISTS") or 200)         # how many lists the group ending stops with their tmux


def ending(w):
    """A list ends when it is told to, whatever it is doing at that moment, and nothing of it stays behind."""
    folder, restore = w.home / "ending", "\x1b[?25h\x1b[?1049l"
    (folder / "bin").mkdir(parents=True)
    w.session("alpha", "home", "one")
    w.claude("alpha:one.1", "work", "Task one", 60)
    w.start(f"{shlex.quote(TMUX)} -L {w.names['inner']} attach -t alpha", cols=100, rows=30)            # the terminal that you work in
    w.wait_for("your tmux in a terminal", w.client)
    # A tmux that takes a second and a half once, when it is told to, and says when it began and that it was left to end.
    # The same for a command that only the last steps of the check below give.
    (folder / "bin/tmux").write_text(f"#!/bin/sh\nif [ -e {folder}/slow ] && [ ! -e {folder}/began ]; then echo $$ > {folder}/began; sleep 1.5; echo whole > {folder}/finished; fi\n"
                                     f"case \"$*\" in *a-last-step*) echo $$ > {folder}/last-began; sleep 1; echo whole > {folder}/last-finished;; esac\n"
                                     f"exec {shlex.quote(TMUX)} \"$@\"\n")
    (folder / "bin/tmux").chmod(0o755)
    env = dict(w.env, TERM="xterm-256color", PATH=str(folder / "bin") + os.pathsep + w.env["PATH"], CLAUDE_SIDEBAR_VIEW="overview")
    last = int(w.ask_program("m.END_BY_FORCE"))
    w.record(10 <= last <= 15, "the time after which a list is ended by force is between 10 and 15 seconds", str(last))

    # A last step that never returns. It runs beside the other checks, because it takes that time.
    stuck = ("import importlib.machinery, importlib.util, os, sys, time\nsys.dont_write_bytecode = True\nloader = importlib.machinery.SourceFileLoader('m', sys.argv[1])\n"
             "m = importlib.util.module_from_spec(importlib.util.spec_from_loader('m', loader))\nloader.exec_module(m)\n"
             "m.Frame.narrow = lambda self, dragged=False: os.path.exists(sys.argv[2]) and time.sleep(100000)\nm.Sidebar().run()\n")
    forced = {}

    def force():
        one = Listed([sys.executable, "-c", stuck, w.program, str(folder / "never")], env)
        try:
            forced["up"] = until(lambda: "Working" in one.seen())
            (folder / "never").touch()
            started = time.monotonic()
            os.kill(one.run.pid, signal.SIGTERM)
            time.sleep(1.5)
            forced["still"] = one.run.poll() is None
            for again in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
                os.kill(one.run.pid, again)
            time.sleep(0.5)
            forced["after more"] = one.run.poll() is None
            forced["code"] = one.ended(last + 2 - (time.monotonic() - started))[0]
            forced["seconds"] = round(time.monotonic() - started, 1)
        finally:
            one.remove()
    forcing = threading.Thread(target=force)
    forcing.start()

    # every way to end it, in a terminal that can be read
    ways = [("you press q", lambda one: os.write(one.master, b"q")), ("you press Ctrl+C", lambda one: os.write(one.master, b"\x03"))]
    ways += [(f"it gets the signal {name}", lambda one, name=name: os.kill(one.run.pid, getattr(signal, "SIG" + name))) for name in ("HUP", "INT", "TERM")]
    for how, stop in ways:
        one = Listed([w.program, "list"], env)
        try:
            up = until(lambda: "Working" in one.seen() and termios.tcgetattr(one.master) != one.before)
            stop(one)
            code, said = one.ended(4)
            w.record(up and (code, said) == (0, "") and one.got.decode().endswith(restore) and termios.tcgetattr(one.master) == one.before,
                     f"when {how} the list ends without a word and the terminal is as it was before", f"{up} {code} {said!r} {one.got[-60:]!r}")
        finally:
            one.remove()
    one = Listed([w.program, "list"], env)
    try:
        up = until(lambda: "Working" in one.seen())
        one.close_terminal()
        code = one.ended(4)[0]
        w.record(up and code is not None and code >= 0, "when its terminal is gone and it reads nothing, it ends by itself as well", f"{up} {code}")
    finally:
        one.remove()

    # A terminal that is closed while the list waits for tmux: the hang-up goes to that tmux command as well, which then says nothing.
    state = w.home / ".local/state/claude-sidebar"
    file = lambda: next(state.glob(f"{w.names['inner']}-*/for-you.json"), None)
    kept = lambda: json.loads(file().read_text()) if file() else {}
    used_ = lambda: int(w.inner("list-clients", "-F", "#{client_activity}") or 0)
    server = int(w.inner("display", "-p", "#{pid}"))
    one = Listed([w.program, "list"], env)
    try:
        up = until(lambda: "Working" in one.seen() and kept().get("seen"))
        time.sleep(1.2)                     # tmux keeps the time of the last use in whole seconds
        w.type(" ")
        until(lambda: used_() > kept()["seen"])
        time.sleep(1.3)                     # the list has looked: it knows that time, and stores it once a minute or when it ends
        stores, latest, before = sorted(path.name for path in state.iterdir()), used_(), kept()["seen"]
        os.kill(server, signal.SIGSTOP)
        try:
            time.sleep(1.3)                 # now it waits for a tmux that does not answer
            os.killpg(one.run.pid, signal.SIGHUP)
            time.sleep(0.3)
        finally:
            os.kill(server, signal.SIGCONT)
        code = one.ended(5)[0]
        w.same("a hang-up for the whole group while the list waits for tmux: the list ends, still stores when you last used the terminal, and makes no store for a tmux without a name",
               (up, before < latest, code, until(lambda: kept()["seen"] == latest, 3) or (kept()["seen"], latest), sorted(path.name for path in state.iterdir()) == stores), (True, True, 0, True, True))
    finally:
        one.remove()

    # A signal wakes the list: it does not sleep on until its next look, which can be a second away.
    slept = []
    for n in range(3):
        w.claude("alpha:one.1", "idle", "Task one", 60)
        one = Listed([w.program, "list"], dict(env, CLAUDE_SIDEBAR_VIEW="list"))
        try:
            until(lambda: "Idle" in one.seen())
            w.claude("alpha:one.1", "work", "Task one", 5)
            drawn = until(lambda: "Working" in one.seen())             # it has just looked and drawn, and nothing moves in the List: its longest sleep begins
            started = time.monotonic()
            os.kill(one.run.pid, (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)[n])
            code = one.ended(5)[0]
            slept.append((drawn, code, round(time.monotonic() - started, 2)))
        finally:
            one.remove()
    w.claude("alpha:one.1", "work", "Task one", 60)
    unit = w.pace()
    w.record(all(drawn and code == 0 and took < 0.45 + 2 * unit for drawn, code, took in slept), "a signal that comes while the list sleeps wakes it: it ends at once, not at its next look",
             f"{slept}, limit {0.45 + 2 * unit:.2f} s")

    # a signal while tmux is being asked
    def during(command, name, word):
        for mark in ("slow", "began", "finished"):
            (folder / mark).unlink(missing_ok=True)
        one = Listed(command, env)
        try:
            up = until(lambda: word in one.seen())
            (folder / "slow").touch()
            began = until((folder / "began").exists, 5)
            time.sleep(0.3)
            started = time.monotonic()
            os.kill(one.run.pid, getattr(signal, "SIG" + name))
            code, said = one.ended(5)
            took, whole = time.monotonic() - started, (folder / "finished").exists()
            asked = (folder / "began").read_text().strip() if began else ""
            return (up, began, whole, code, said, took < 3, asked != "" and not alive(asked)), f"{took:.1f} s"
        finally:
            one.remove()
    for name in ("HUP", "TERM", "INT"):
        got, took = during([w.program, "list"], name, "Working")
        w.same(f"the signal {name} while the list asks tmux: that command is left to end, then the list ends in time, and no command of it is left", got, (True, True, True, 0, "", True, True))
    (folder / "slow").unlink(missing_ok=True)
    one = Listed([w.program, "watch"], env)
    try:
        up = until(lambda: '"claudes"' in one.seen())
        (folder / "slow").touch()
        for mark in ("began", "finished"):
            (folder / mark).unlink(missing_ok=True)
        began = until((folder / "began").exists, 5)
        time.sleep(0.3)
        os.kill(one.run.pid, signal.SIGINT)
        w.same("Ctrl+C while claude-sidebar watch asks tmux: that command is left to end, and watch ends without a word", (up, began, *one.ended(5), (folder / "finished").exists()), (True, True, 0, "", True))
    finally:
        one.remove()
        (folder / "slow").unlink(missing_ok=True)
    # Ctrl+C typed in a terminal goes to every program in it, so the tmux command that watch waits for ends with it and answers nothing.
    one = Listed([w.program, "watch"], env)
    try:
        up = until(lambda: '"claudes"' in one.seen())
        (folder / "slow").touch()
        for mark in ("began", "finished"):
            (folder / mark).unlink(missing_ok=True)
        began = until((folder / "began").exists, 5)
        time.sleep(0.3)
        os.killpg(one.run.pid, signal.SIGINT)
        code, said = one.ended(5)
        lines = [line for line in one.got.decode("utf-8", "replace").splitlines() if line.strip()]
        w.same("Ctrl+C for watch and the tmux command that it waits for: watch ends, and its last line is not that tmux is not running",
               (up, began, code, said, (folder / "finished").exists(), len(lines), ['"tmux": false' in line for line in lines]), (True, True, 0, "", False, 1, [False]))
    finally:
        one.remove()
        (folder / "slow").unlink(missing_ok=True)

    # The hang-up of a terminal that is closed goes to every program of its group, and can come when the list is in its last steps already.
    asks = stuck.replace("os.path.exists(sys.argv[2]) and time.sleep(100000)", "m.tmux('display', '-p', 'a-last-step')")
    one = Listed([sys.executable, "-c", asks, w.program, ""], env)
    try:
        up = until(lambda: "Working" in one.seen())
        os.kill(one.run.pid, signal.SIGTERM)
        began = until((folder / "last-began").exists, 5)
        os.killpg(one.run.pid, signal.SIGHUP)
        code = one.ended(5)[0]
        w.same("a hang-up that comes to the whole group while the list does its last steps does not stop the tmux command of such a step", (up, began, code, (folder / "last-finished").exists()), (True, True, 0, True))
    finally:
        one.remove()

    # the signal handlers themselves
    asked = "exec('try:\\n    r = m.tmux(\"-V\")\\nexcept Exception as error:\\n    r = type(error).__name__', globals()) or r"
    w.same("the signal is only noted, nothing is raised, and a second and third one do nothing: the time until the end by force goes on",
           w.ask_program("(m.end(), time.sleep(1.2), m.end(), m.end(), list(m.ending), m.END_BY_FORCE - m.signal.alarm(0) >= 1)[4:]").strip(), str((["asked"], True)))
    w.same("after it the list starts no new tmux command until its last steps", w.ask_program("m.ending.append('asked') or " + asked).strip(), "TimeoutExpired")
    w.same("and in its last steps it does", w.ask_program("m.ending.extend(['asked', 'last']) or " + asked).strip().split()[0], "tmux")

    # a restart from outside
    w.open(at="alpha:one", **theirs(w))
    old = int(w.frame("list-panes", "-F", "#{pane_pid}").split("\n")[0])
    subprocess.run([w.program, "reload"], env=w.env)
    new = lambda: int(w.frame("list-panes", "-F", "#{pane_pid}").split("\n")[0])
    w.check("claude-sidebar reload ends the list that was there, and a new one draws", lambda: not alive(old) and new() != old and "Working" in w.left(), 5)

    # Many lists, each stopped with the tmux that it runs in and asks, at a moment of its own. This is a trial of the whole, not the proof of
    # the rule: the handler that raised left about one list in three thousand behind, so these lists end with the old handler too. What holds
    # the rule are the checks above: a signal while a slowed tmux is asked, the wake-up, the last step that never returns, and the handlers.
    for delay in range(6):
        (folder / f"bin{delay}").mkdir()
        (folder / f"bin{delay}/tmux").write_text(f"#!/bin/sh\nsleep 0.0{delay}\nexec {shlex.quote(TMUX)} \"$@\"\n")
        (folder / f"bin{delay}/tmux").chmod(0o755)

    def stopped(n):
        chance, name, file = random.Random(n), f"{w.group}-{n}", folder / f"pid{n}"
        own = dict(w.env, PATH=str(folder / f"bin{chance.randrange(6)}") + os.pathsep + w.env["PATH"], CLAUDE_SIDEBAR_SERVER=name, CLAUDE_SIDEBAR_VIEW="overview")
        server = lambda *args: subprocess.run([TMUX, "-u", "-L", name, *args], env=own, capture_output=True, text=True, timeout=15)
        server("-f", "/dev/null", "new-session", "-d", "-x", "34", "-y", "30", f"echo $$ > {file}; exec {shlex.quote(w.program)} list")
        try:
            if not until(lambda: file.read_text().strip(), 10):
                return None
            time.sleep(chance.random() * 0.6)           # it has just started, and asks tmux most of that time
        finally:
            server("kill-server")
        return int(file.read_text())
    started = time.monotonic()
    with ThreadPoolExecutor(6) as pool:
        pids = list(pool.map(stopped, range(LISTS)))
    stopping, late = time.monotonic() - started, time.monotonic()
    quick = until(lambda: not any(alive(pid) for pid in pids if pid), 5)
    until(lambda: not any(alive(pid) for pid in pids if pid), last + 2 - (time.monotonic() - late))
    left = [pid for pid in pids if pid and alive(pid)]
    for pid in left:
        os.kill(pid, signal.SIGKILL)
    w.record(None not in pids and not left, f"{LISTS} lists, each stopped with its tmux at a moment of its own, leave no process behind",
             f"left {left}, not started {pids.count(None)}, stopping took {stopping:.1f} s, then {time.monotonic() - late:.1f} s")
    w.record(quick, "and none of them needed to be ended by force", f"{time.monotonic() - late:.1f} s")

    forcing.join()
    w.same("a list whose last step never returns is still alive after a second, more signals change nothing, and it is ended by force in its time",
           forced, dict(forced, up=True, still=True, code=-signal.SIGALRM, **{"after more": True}))
    w.record(last - 1 <= forced.get("seconds", 0) <= last + 2, f"that is {last} seconds after the first signal, two more at most", str(forced.get("seconds")))


def demo(w):
    """tests/demo.py, in a terminal of its own: it shows the live list for a made-up moment, and leaves nothing behind."""
    w.session("mine", "tab")
    socket, where = w.inner("display", "-p", "#{socket_path}"), w.inner("list-panes", "-a", "-F", "#{pane_id}")
    env = dict(ENV, TERM="xterm-256color", TMUX=f"{socket},1,0", TMUX_PANE=where, PATH=ENV["PATH"])           # as when it is started inside another tmux
    mine = lambda: (w.inner("list-panes", "-a", "-F", "#{session_name} #{window_name} #{pane_id}"), w.inner("list-clients"), w.inner("show", "-g"))
    before = mine()

    current = []

    def its_own():
        """The processes that belong to this demo, by its number in their words: its two tmux servers, their clients, and what has its folder in a path."""
        out = subprocess.run(["ps", "-A", "-ww", "-o", "pid=", "-o", "args="], capture_output=True, text=True, timeout=15).stdout
        return {int(line.split(None, 1)[0]): line.split(None, 1)[1] for line in out.split("\n") if re.search(rf"sidebar-demo-{current[0]}(?!\d)", line)}
    still = lambda: list(its_own().values())
    said, looked, remains, began = [], [], [], [time.monotonic()]       # for the report of a check that fails: see shown(), keyboard() and look()

    def shown(*options, act=lambda master, text: None, limit=60):
        """Everything that this terminal gets, each part with its time, the folders that were seen while it ran (a demo that ends at once can be gone
        before anybody looks), those that are left, what still runs, and how it ended. After `limit` seconds nothing is pressed any more, but the
        terminal is read until the demo has ended: a program that writes to a terminal that nobody reads can wait for ever, and on a slow
        computer a demo was still running when its time here was over. One that does not end at all is ended here, and the check says so."""
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 47, 163, 0, 0))
        start = "import fcntl, os, sys, termios\nfcntl.ioctl(0, termios.TIOCSCTTY, 0)\nos.execv(sys.executable, [sys.executable, *sys.argv[1:]])"
        run = subprocess.Popen([sys.executable, "-c", start, str(HERE / "demo.py"), *options], stdin=slave, stdout=slave, stderr=slave, env=env, start_new_session=True)
        os.close(slave)
        current[:] = [run.pid]
        parts, made, acted, end, gone = [], set(), None, time.monotonic() + limit, False
        while time.monotonic() < end + 70:      # 70: a demo that hangs while it ends is ended by its own alarm before that (END_BY_FORCE)
            if acted == "closed" or gone:
                if run.poll() is not None:
                    break
                time.sleep(0.05)
                continue
            if select.select([master], [], [], 0.2)[0]:
                try:
                    part = os.read(master, 65536)
                except OSError:                 # nobody has the other end any more
                    part = b""
                if not part:
                    gone = True
                    continue
                parts.append((time.monotonic(), part.decode("utf-8", "replace")))
            if time.monotonic() >= end:         # only read on
                if run.poll() is not None:
                    break
                continue
            made.update(Path("/tmp").glob(f"sidebar-demo-{run.pid}-*"))         # its own: somebody can look at another demo meanwhile
            acted = acted or act(master, "".join(part for _, part in parts))
        try:
            done = run.wait(20 if gone or acted == "closed" else 5)
        except subprocess.TimeoutExpired:       # ended here with what it started, so that the group goes on and the check can say what it saw
            done, whose = "it did not end", family([run.pid, *its_own()])       # all of them now: what is stopped below no longer says whose it was
            for folder in Path("/tmp").glob(f"sidebar-demo-{run.pid}-*"):
                for socket in folder.glob("tmux-*/*"):
                    try:
                        subprocess.run([TMUX, "-S", str(socket), "kill-server"], env=ENV, capture_output=True, timeout=5)
                    except (subprocess.TimeoutExpired, OSError):
                        pass                    # one that does not answer is ended below: that is what this check is about
            for one in whose:                   # it also ends a program that is stopped
                try:
                    os.kill(one, signal.SIGKILL)
                except OSError:
                    pass
            run.wait(10)
            until(lambda: not still(), 5)
            for folder in Path("/tmp").glob(f"sidebar-demo-{run.pid}-*"):
                made.add(folder)
                shutil.rmtree(folder, ignore_errors=True)
        if acted != "closed":
            os.close(master)
        running = still()
        left = [str(one) for one in Path("/tmp").glob(f"sidebar-demo-{run.pid}-*")]
        if (left or running) and done != "it did not end":      # what a demo that says it removed everything left there, and what of it still runs: for the check that fails
            remains[:] = [str(one.relative_to(folder)) for folder in map(Path, left) for one in sorted(folder.rglob("*"))][:40] + [line[:150] for line in running]
        return parts, made, left, running, done
    words = lambda parts: re.sub(r"\x1b(\[[0-9;?<>=]*[ -/]*[@-~]|[()].|[=>78c]|[\]P][^\x07\x1b]*(\x07|\x1b\\))", " ", "".join(part for _, part in parts))
    listed = lambda text, *names_: all(name in text for name in names_)
    parts, made, left, running, done = shown("--seconds", "3")
    text = words(parts)
    behind = lambda parts: {int(one) for one in re.findall(r"\x1b\[(?:[\d;]*;)?48;5;(\d+)", "".join(part for _, part in parts))}       # this terminal has 256 colours
    dark = behind(parts), "\ue0b6" in text
    w.record(listed(text, "Overview", "Needs you", "retry-webhooks", "checkout-tests", "changelog-script", "Finished", "Idle") and done == 0, "the demo shows the live list for the ordinary moment in the terminal it is started in", text[-1500:])
    first = next((at for at, part in parts if "\x1b[" in part), 0)
    beats = {int(at - first) for at, part in parts if at - first > 1}
    w.record(len(beats) >= 2, "and the list keeps moving there", str(sorted(beats)))
    w.record("Esc, then Ctrl-b and q ends it, or wait 3 seconds" in text and "The demo is over." in text, "its last row says how to end it, and it ends by itself", text[-400:])
    w.same("afterwards no server, no socket and no folder of it is left", (len(made), left, running), (1, [], []))

    def press_q(master, text):
        if "Usage" in text and "Esc, then Ctrl-b and q ends it" in text:
            time.sleep(0.5)
            os.write(master, b"\x02q")
            return "pressed"
    parts, made, left, running, done = shown("one", "--seconds", "0", act=press_q)
    w.same("with --seconds 0 it stays until the key that it names, and leaves nothing either", (len(made), left, running, "or wait" in words(parts), done), (1, [], [], False, 0))

    def servers():
        """The sockets of the demo's two tmux servers: that of the page, and that of the frame around the list and the page."""
        for folder in Path("/tmp").glob(f"sidebar-demo-{current[0]}-*"):
            found = {socket.name: socket for socket in folder.glob("tmux-*/*")}
            return found.get(f"sidebar-demo-{current[0]}"), found.get(f"sidebar-demo-{current[0]}-frame")
        return None, None

    def ask(socket, *args):
        try:
            done = subprocess.run([TMUX, "-u", "-S", str(socket), *args], env=ENV, capture_output=True, text=True, timeout=5)
        except (subprocess.TimeoutExpired, OSError) as error:
            return f"{type(error).__name__}: {args[0]}"
        return (done.stdout + done.stderr).rstrip()

    def keyboard():
        """Where the keyboard is in the demo by now: "list", "page", or "" as long as the demo's own tmux does not say. A fixed wait after
        a key that moves it (Ctrl-b a to the list, Esc back to the page) was too short on a slow computer: the key that followed went to
        the other side. The list is known as the program knows it, by the command it was started with, and by the title it gives itself.
        Every change in the answer is kept with its time, without the titles: that of a page is the computer's name."""
        frame = servers()[1]
        panes = ask(frame, "list-panes", "-a", "-F", "#{pane_active}\t#{pane_title}\t#{pane_start_command}") if frame else "its tmux is not there"
        found = [(active, "list" if title == "Claude sidebar" or started.strip("\"' ").endswith(" list") else "page")
                 for active, title, started in ((line.split("\t") + ["", ""])[:3] for line in panes.split("\n") if "\t" in line)]
        if not said or said[-1][1] != (found or panes):
            said.append((round(time.monotonic() - began[0], 1), found or panes))
        return next((which for active, which in found if active == "1"), "")

    def look():
        """Why Ctrl-b a has not brought the keyboard to the list: asked once of both tmux servers of the demo. Then the command of that key
        is run from here, with the environment that the page's tmux has, so that the rest of the check can still be seen."""
        page, frame = servers()
        if not (page and frame):
            return [("the demo's tmux", f"{page} {frame}")]
        client = ask(page, "list-clients", "-F", "#{client_tty}").split("\n")[0]
        told = [("the panes of the frame", ask(frame, "list-panes", "-a", "-F", "#{pane_id} active=#{pane_active} zoomed=#{window_zoomed_flag} dead=#{pane_dead} #{pane_tty} #{pane_current_command} #{pane_start_command}")),
                ("the clients of the frame", ask(frame, "list-clients", "-F", "#{client_tty} #{client_termname} #{client_flags}")),
                ("the clients of the page", ask(page, "list-clients", "-F", "#{client_tty} #{client_termname} #{client_flags} key table #{client_key_table}")),
                ("its prefix", ask(page, "show", "-gv", "prefix")),
                ("its key a", ask(page, "list-keys", "-T", "prefix", "a")),
                ("its messages", ask(page, "show-messages", "-t", client)[-700:]),
                *((f"pane {pane} of the frame", "\n".join(line for line in ask(frame, "capture-pane", "-p", "-t", pane).split("\n") if line.strip())[-900:])
                  for pane in ask(frame, "list-panes", "-a", "-F", "#{pane_id}").split("\n") if pane.startswith("%"))]
        given = dict(line.split("=", 1) for line in ask(page, "show-environment", "-g").split("\n") if "=" in line)
        try:
            done = subprocess.run([str(Path(given.get("HOME", "/nowhere"), ".local/bin/claude-sidebar")), "focus", client], env=given, capture_output=True, text=True, timeout=20)
            told.append(("the command of that key, run from here", f"{done.returncode} {(done.stdout + done.stderr).strip()[-700:]}"))
        except (subprocess.TimeoutExpired, OSError) as error:
            told.append(("the command of that key, run from here", type(error).__name__))
        return told

    def arrived():
        """Whether the keyboard is in the list after Ctrl-b a. After ten seconds without it the reason is looked for, once."""
        if keyboard() == "list":
            return True
        if time.monotonic() - began[0] > 10 and not looked:
            looked.extend(look())
        return False

    def report():
        return f"its tmux said {said}" + "".join(f"\n      {name}: {text}" for name, text in looked) + (f"\n      left by it: {remains}" if remains else "")

    def from_the_list(master, text):
        if "Usage" in text and "Esc, then Ctrl-b and q ends it" in text and not pressed:
            pressed.append("a")
            time.sleep(1)
            os.write(master, b"\x02a")
            began[:] = [time.monotonic()]
        elif pressed == ["a"] and arrived():
            pressed.append("f")
            os.write(master, b"f")
        elif pressed == ["a", "f"] and "back to the sidebar" in words([(0, text)]):
            pressed.append("Esc")
            time.sleep(1)
            os.write(master, b"\x1b")
        elif pressed == ["a", "f", "Esc"] and keyboard() == "page":         # Ctrl-b q is a key of the page's tmux: the list would not know it
            pressed.append("q")
            os.write(master, b"\x02q")
            return "pressed"
    pressed = []
    started = time.monotonic()
    parts, made, left, running, done = shown("one", "--seconds", "90", act=from_the_list, limit=120)        # 90: its own end is far away, so the keys ended it
    took = time.monotonic() - started
    until(lambda: not still(), 8)           # what an event started in the background can still be at work for a moment: it ends by itself
    w.record("back to the sidebar" in words(parts) and (len(made), left, still(), done) == (1, [], [], 0) and took < 75 and not looked, "those keys end it from the whole window too",
             f"{took:.0f} seconds, {(made, left, still(), done)}, pressed {pressed}, {report()}\n      and the terminal ended with\n{words(parts)[-800:]}")

    def whole_window(master, text):
        if "changelog-script" in text and "Esc, then Ctrl-b and q ends it" in text and not wide:
            wide.append("a")
            time.sleep(1)
            os.write(master, b"\x02a")
            began[:] = [time.monotonic()]
        elif wide == ["a"] and arrived():
            wide.append("f")
            os.write(master, b"f")
        elif wide == ["a", "f"] and "Left for you" in words([(0, text)]):
            wide.append("Esc")                          # it has been seen: no need to wait for the demo's own end
            time.sleep(0.5)
            os.write(master, b"\x1b")
        elif wide == ["a", "f", "Esc"] and keyboard() == "page":
            wide.append("q")
            os.write(master, b"\x02q")
            return "pressed"
    wide = []
    del said[:], looked[:], remains[:]
    started = time.monotonic()
    parts, made, left, running, done = shown("--set", "theme=light", "--set", " motion = calm", "--set", "ends=round", "--seconds", "90", act=whole_window, limit=120)
    took = time.monotonic() - started
    until(lambda: not still(), 8)
    w.record({254, 255} <= behind(parts) and not {254, 255} & dark[0] and ("\ue0b6" in words(parts), dark[1]) == (True, False) and (left, still(), done) == ([], [], 0),
             "--set gives the list a setting before it starts: the light look, and round label ends", f"{behind(parts)}, without it {dark}, {(made, left, still(), done)}, {report()}")
    w.record("back to the sidebar" in words(parts) and "Left for you" in words(parts) and took < 75 and not looked, "and after Ctrl-b, a the key f shows the whole window there",
             f"{took:.0f} seconds, pressed {wide}, {report()}\n      and the terminal ended with\n{words(parts)[-1500:]}")
    parts, made, left, running, done = shown("--set", "theme=pink")
    w.record("theme can be: dark, light, plain, none" in words(parts) and (left, done) == ([], 1), "a setting that there is not is refused before anything is played", f"{(made, left, done)} {words(parts)[-600:]}")

    def close(master, text):
        if "Usage" in text:
            os.close(master)
            return "closed"
    parts, made, left, running, done = shown("one", act=close)
    w.same("nor when its window is closed meanwhile", (len(made), left, running), (1, [], []))

    def told_to_end(master, text):
        if "being made ready" in text:
            time.sleep(0.7)                 # it is asking tmux and sending events by now
            os.kill(current[0], signal.SIGTERM)
            return "told"
    started = time.monotonic()
    parts, made, left, running, done = shown("--seconds", "25", act=told_to_end)
    took = time.monotonic() - started
    until(lambda: not still(), 8)
    w.same("nor when it is told to end while it makes the moment ready: it ends at its next step", (left, still(), done, took < 15), ([], [], 1, True))
    # A list whose last steps take two seconds longer than its tmux lives: it asks that tmux for its old width, and then writes when it was last used.
    # Its tmux also notes each time that it is asked when a terminal was last used, which a list does twice in one look.
    slow = w.home / "late-tmux"
    slow.mkdir()
    (slow / "asked").write_text("")
    (slow / "tmux").write_text(f"#!/bin/sh\ncase \"$*\" in *resize-pane*) sleep 2;; *client_activity*) echo look >> {slow}/asked;; esac\nexec {shlex.quote(TMUX)} \"$@\"\n")
    (slow / "tmux").chmod(0o755)
    quickly = env["PATH"]

    def used_and_ended(master, text):
        """What has to have happened before each step, not a time to wait: too early, and this check passes without having tried anything."""
        frame = servers()[1] if "Usage" in text and "Esc, then Ctrl-b and q ends it" in text else None
        used = ask(frame, "list-clients", "-F", "#{client_activity}") if frame else ""
        far[0] += bool(frame)
        if not used.isdigit():
            return None
        far[1] += 1
        looks = far[2] = (slow / "asked").read_text().count("look")
        if not late and time.time() - int(used) > 1.5:      # later than at its start: only then is there a new time to write
            late.append(int(used))
            os.write(master, b" ")              # typed in the page, because Ctrl-b a is what fails on GitHub's Mac
        elif len(late) == 1 and int(used) > late[0]:
            late.append(looks)
        elif len(late) == 2 and looks >= late[1] + 3:       # a whole look since then is over, so the list knows that time. One that does not writes nothing
            late.append("told")
            os.kill(current[0], signal.SIGTERM)
            return "told"
    late, far = [], [0, 0, 0]
    env["PATH"] = str(slow) + os.pathsep + quickly
    parts, made, left, running, done = shown("one", "--seconds", "90", act=used_and_ended)
    env["PATH"] = quickly
    until(lambda: not still(), 20)              # what wrote after the demo's own end has ended by now
    left = [str(one.relative_to(folder)) for folder in made for one in sorted(folder.rglob("*"))]
    for folder in made:
        shutil.rmtree(folder, ignore_errors=True)
    # Where it does not come to its last step, it says how far it came: which of the three steps is missing, and whether the demo's tmux answered.
    came = "told" if late[2:] == ["told"] else (f"step {len(late)} of 3 was the last ({late}): its tmux was asked {far[0]} times with the page on screen and answered {far[1]} of them; "
                                                 f"the list had looked {far[2]} times by then")
    w.same("nor when its list ends later than its tmux, and only then writes when it was last used: the demo waits for it", (came, len(made), left, running, still(), done), ("told", 1, [], [], [], 1))
    typed = []

    def interrupt(master, text):
        if "being made ready" in text and not typed:
            time.sleep((0.4, 0.8, 1.2)[len(said_)])     # it runs Git, tmux or a hook by now, and Ctrl+C in a terminal goes to that command as well
            os.write(master, b"\x03")
            typed.append(True)
    said_ = []
    for _ in range(3):
        del typed[:]
        parts, made, left, running, done = shown("--seconds", "25", act=interrupt)
        until(lambda: not still(), 8)
        said_.append((left, still(), done, "Traceback" in words(parts), "Error" in words(parts)))
    w.same("Ctrl+C typed while it makes the moment ready, at three moments: it ends without a complaint of Python and leaves nothing", said_, [([], [], 1, False, False)] * 3)
    # Ctrl+C right after the start, while it still loads the file with these checks: it is pressed here at the moment at which it asks for that file
    script = ("import os, signal, sys\nsys.dont_write_bytecode = True\nsys.path.insert(0, sys.argv.pop(1))\nimport demo\n"
              "class Pressed:\n    def find_spec(self, name, *_):\n        name == 'run' and os.kill(os.getpid(), signal.SIGINT)\nsys.meta_path.insert(0, Pressed())\ndemo.main()\n")
    master, slave = pty.openpty()
    early = subprocess.Popen([sys.executable, "-c", script, str(HERE)], stdin=slave, stdout=slave, stderr=subprocess.PIPE, text=True, env=env, start_new_session=True)
    os.close(slave)
    try:
        complaint = early.communicate(timeout=20)[1]
    finally:
        os.close(master)
    w.same("also when it is typed right after the start, before the demo has said anything", (early.returncode, complaint, list(Path("/tmp").glob(f"sidebar-demo-{early.pid}-*"))), (1, "", []))
    script = ("import signal, sys\nsys.dont_write_bytecode = True\nsys.path.insert(0, sys.argv[1])\nimport demo\ndemo.stop(), demo.stop()\nleft = signal.alarm(0)\n"
              "try:\n    demo.ended()\nexcept SystemExit as error:\n    print(demo.stopping, 0 < left <= demo.END_BY_FORCE, error.code)\ndemo.stopping.append('last')\nprint(demo.ended())\n")
    w.same("a signal to the demo is only noted: nothing is raised there, the demo ends where it is safe, and not again while it removes what it made",
           subprocess.run([sys.executable, "-c", script, str(HERE)], capture_output=True, text=True, timeout=20).stdout.split("\n")[:2], ["['asked'] True 1", "None"])
    old = w.home / "old-tmux"
    old.mkdir()
    (old / "tmux").write_text("#!/bin/sh\necho 'tmux 3.0'\n")
    (old / "tmux").chmod(0o755)
    env["PATH"] = str(old) + os.pathsep + env["PATH"]
    parts, made, left, _, done = shown()
    w.record(done == 1 and "installer failed" in words(parts) and not left, "nor when the sidebar cannot be installed with this tmux", f"{(made, left, done)} {words(parts)[-600:]}")
    w.same("and the tmux that it was started in never hears of it", mine(), before)


def documents(w):
    """What the README says that can be compared with the program: a page that still describes an older version misleads more than none."""
    text = (TOOL / "README.md").read_text(encoding="utf-8")
    table = lambda head: text[text.index(head):].split("\n\n", 1)[0].split("\n")[2:]
    m = load_program(w, "claude_sidebar_documented")
    first = [re.findall(r"`([^`]+)`", re.split(r"(?<!\\)\|", row)[1]) or ["arrows"] for row in table("| Key | Overview, List and For you |")]
    named = {"Enter": ["\r"], "Esc": ["\x1b"], "Tab": ["\t"], "Shift+Tab": ["\x1b[Z"], "Ctrl+C": ["\x03"]}
    said = {key for row in first for word in row for key in named.get(word, [word])} | ({"\x1b[A", "\x1b[B"} if "| arrows, " in text else set())
    w.same("its table of keys has every key that the list knows, and no other", sorted(said), sorted({**m.Sidebar.ALWAYS, **m.Sidebar.ON_A_ROW}))
    rows = [re.findall(r"`([^`]+)`", " ".join(row.split("|")[1:3])) for row in table("| Name | Values, the default first")]
    w.same("its table of settings has every setting with its values, the default first", {name: tuple(values) for name, *values in rows}, m.CHOICES)
    commands = re.findall(r"^python3 improvements/claude-sidebar/claude-sidebar (draw .*) < (improvements/claude-sidebar/tests/moments/\w+\.json)$", text, re.M)
    drawn = [subprocess.run([sys.executable, str(TOOL / "claude-sidebar"), *options.split()], stdin=(TOOL.parent.parent / moment).open(), capture_output=True, text=True, env=ENV).stdout for options, moment in commands]
    w.record(len(drawn) == 3 and all(picture.strip() and f"```\n{picture.rstrip()}\n```" in text for picture in drawn), "its pictures are what the program draws with the commands that it names",
             "\n".join([f"{len(drawn)} pictures, 3 expected", *(picture for picture in drawn if f"```\n{picture.rstrip()}\n```" not in text)]))
    w.same("its table of words has every status, as the list writes it", {row.split("**")[1] for row in table("| Word | Colour |")}, {"Paused", *(word for _, word, _ in m.GROUPS)})
    pages = [TOOL.parent.parent / name for name in ("README.md", "CLAUDE.md")] + sorted(TOOL.parent.glob("*/README.md")) + [TOOL.parent / "claude-menu/claude-menu"]
    pages += [TOOL / name for name in ("claude-sidebar", "claude-sidebar-views.py", "install.py", "tmux.conf", "ghostty.conf", "ghostty.mac.conf")]
    w.same("no word of the old list is left in a document, on the keys page or in the program",
           [(page.parent.name, page.name, word) for page in pages for word in re.findall(r"Urgent|\bMap\b|[Dd]ismiss\w*|round_labels", page.read_text(encoding="utf-8"))], [])
    w.same("and no home folder of a person is named in one", [(page.parent.name, found) for page in pages for found in re.findall(r"/(?:home|Users)/\w+", page.read_text(encoding="utf-8"))], [])
    command = re.compile(r" *(\./|(env|python3|tmux|claude|docker|git|brew)\b)")
    typed_in = lambda text: [line for kind, block in re.findall(r"^ *```(\S*)\n(.*?)^ *```$", text, re.M | re.S) for line in block.splitlines() if kind in ("sh", "bash", "zsh") or not kind and command.match(line)]
    typed = [(page.parent.name, line) for page in pages if page.suffix == ".md" for line in typed_in(page.read_text(encoding="utf-8"))]
    sample = "```\n./install check\nOverview\n```\n   ```bash\n   a\n   ```\n```tmux\nset -g x\n```\n```zsh\nb\n```\n"
    w.same("(these checks find commands in blocks for each shell, and in blocks without a name)", typed_in(sample), ["./install check", "   a", "b"])
    w.same("and no command in one has words behind a # on its line: zsh, the shell of a Mac, takes them for a part of the command", (len(typed) > 20, [found for found in typed if re.search(r"(^|\s)#(\s|$)", found[1])]), (True, []))
    repo = TOOL.parent.parent
    scripts = [(page.parent.name, script) for page in pages if page.suffix == ".md" for script in re.findall(r"\bpython3 (?:/repo/)?(\S+\.py)\b|^ *python3 (?:/repo/)?(?!-)([\w./-]+)", page.read_text(encoding="utf-8"), re.M)]
    scripts = [(name, script or program) for name, (script, program) in scripts]        # a program has no .py after its name. /repo: the repo inside the container
    w.same("every script in one is named from the top of the repo, as ./install is", (len(scripts) > 10, [found for found in scripts if not (repo / found[1]).is_file()]), (True, []))
    w.same("a line of tmux.conf that it quotes stands there so", [line for line in re.findall(r"^bind .*", text, re.M) if line not in (TOOL / "tmux.conf").read_text(encoding="utf-8").split("\n")] + ["none"] * (not re.search(r"^bind ", text, re.M)), [])
    w.same("and the tmux prefix is Ctrl-b in all of them, but for terminal-tools, which sets another",
           [(page.parent.name, found) for page in pages if page.suffix == ".md" and page.parent.name != "terminal-tools" for found in re.findall(r"(?i)(?<!with the prefix `)\bctrl[-+]a\b.{0,20}", page.read_text(encoding="utf-8"))], [])
    helped = subprocess.run([sys.executable, str(TOOL / "claude-sidebar"), "draw", "--help"], capture_output=True, text=True, env=dict(ENV, COLUMNS="200")).stdout
    options = re.findall(r"^  (?:-h, )?(--[\w-]+)(.*(?:\n {8,}.*)*)", helped, re.M)
    w.same("every option of claude-sidebar draw has a text in its help", (len(options) > 10, [name for name, rest in options if not re.search(r" {2,}[a-z]|\n +[a-z]", rest)]), (True, []))
    moments = re.search(r"The moments are (.*?); `demo.py list`", text)[1]
    w.same("and it names the moments that the demo has", re.findall(r"`(\w+)`", moments), re.findall(r'"(\w+)"', re.search(r"^MOMENTS = \((.*)\)", (HERE / "demo.py").read_text(), re.M)[1]))


GROUPS = {"hooks": (hooks, "list"), "map": (map_, "list"), "manage": (manage, "list"), "cards": (cards, "list"), "notify": (notify, "list"),
          "turns": (turns, "list"), "next": (next_, "list"), "outside": (outside, "list"), "size": (size_, "list"), "alive": (alive_, "list"),
          "names": (names, "list"), "poke": (poke, "list"), "leave": (leave, "list"), "tabs": (tabs, "list"), "rows": (rows_, "list"), "facts": (facts_, "list"), "limit": (limit_, "list"), "store": (store_, "list"), "change": (change, "list"),
          "frame": (frame, "list"), "ghostty": (ghostty, "list"), "install": (install, "list"), "pictures": (pictures, "list"), "live": (live, ""), "bar": (bar, ""), "ends": (ends, ""), "whole": (whole, ""), "two": (two, "overview"), "used": (used, ""), "steady": (steady, "overview"), "ending": (ending, "overview"), "demo": (demo, ""), "documents": (documents, "")}

# Groups that run alone, after the others. This one starts hundreds of lists at once: beside it, checks of another group that measure
# times failed on a slow computer.
ALONE = ("ending",)


def run_group(name):
    test, view = GROUPS[name]
    w = Window(name, view)
    try:
        test(w)
    except Exception as error:
        where, lines = error.__traceback__, []
        while where:                    # the last line of this file: what fails is often deeper, in one of Python's own
            lines += [where.tb_lineno] * (where.tb_frame.f_code.co_filename == __file__)
            where = where.tb_next
        w.record(False, private(f"the group stopped early in line {lines[-1]}: {type(error).__name__}: {error}"))
    finally:
        w.close()
    with PRINTING:
        print("\n".join([f"--- {name}: {w.passed} passed" + (f", {w.failed} FAILED" if w.failed else "")] + w.lines), flush=True)
    return w.passed, w.failed


def main(names):
    global ENV, TERMINFO
    # In /tmp because the path of a tmux socket has to be short, and a Mac's own temporary folder is not.
    folder = os.path.realpath(tempfile.mkdtemp(prefix="cst-", dir="/tmp"))
    try:
        ENV = make_home(folder + "/home")
        TERMINFO = ghostty_terminfo(folder)
        # Some groups ask the program inside this process: your home, your settings and your NO_COLOR are not theirs either.
        for key in [key for key in os.environ if key == "NO_COLOR" or key.startswith("CLAUDE_")]:
            del os.environ[key]
        os.environ["HOME"] = ENV["HOME"]
        print(f"{subprocess.run([TMUX, '-V'], capture_output=True, text=True).stdout.strip()}, Python {sys.version.split()[0]}, {sys.platform}", flush=True)
        beside = [name for name in names if name not in ALONE]
        with ThreadPoolExecutor(min(max(1, len(beside)), max(2, (os.cpu_count() or 2) // 2))) as pool:
            results = list(pool.map(run_group, beside))
        results += [run_group(name) for name in names if name in ALONE]
    finally:
        for _ in range(30):                 # a hook's child can still be writing: a folder that is not empty must not make a run red in which every check passed
            shutil.rmtree(folder, ignore_errors=True)
            if not os.path.exists(folder):
                break
            time.sleep(0.1)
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
