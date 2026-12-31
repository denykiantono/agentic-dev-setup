#!/usr/bin/env python3
"""Checks for Claude comeback: the hook, the restart, the installer. They need Python 3.9 and tmux.

Nothing of yours is touched: everything happens in temporary home folders, on tmux servers of their own,
and with a stand-in for Claude Code. One group uses tmux-resurrect when it is installed: a copy of it,
saving into the temporary home.

With CLAUDE_COMEBACK_PS=1 in front of the command, everything runs as on a system without /proc, the folder
where Linux shows its running programs. A Mac has none.
"""
import importlib.machinery, importlib.util, json, os, re, shlex, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMEBACK = HERE.parent
ALL = COMEBACK.parent
TMUX = shutil.which("tmux") or shutil.which("tmux", path="/opt/homebrew/bin:/usr/local/bin:/opt/local/bin")
PLUGIN = next((p for p in (Path.home() / ".tmux/plugins/tmux-resurrect", Path.home() / ".config/tmux/plugins/tmux-resurrect") if (p / "scripts/save.sh").exists()), None)
NO_PROC = not os.path.isdir("/proc/self") or bool(os.environ.get("CLAUDE_COMEBACK_PS"))         # the program decides in the same way. What it cannot do then is in the README
RESULTS = []
os.environ.pop("CLAUDE_CONFIG_DIR", None)        # the folder of your own Claude Code: nothing here is about that one
CUT_OFF = "Cut off by the restart. Say: continue"

STUB = r'''#!/usr/bin/python3 -IS
"""Stands in for Claude Code: it fires the hooks that the real one fires, when the checks tell it to."""
import json, os, re, signal, subprocess, sys, time, uuid
home, pane, args, me = os.environ["HOME"], os.environ.get("TMUX_PANE", ""), sys.argv[1:], os.getpid()
sid = args[args.index("--resume") + 1] if "--resume" in args else str(uuid.uuid4())
folder = os.getcwd()
project = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or home + "/.claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", folder))
path = lambda: os.path.join(project, sid + ".jsonl")
if "--resume" in args and not os.path.exists(path()):
    sys.exit("No conversation found with session ID: " + sid)
with open(os.path.join(home, "starts.log"), "a") as f:
    f.write(json.dumps({"pane": pane, "args": args, "cwd": folder, "id": sid, "pid": me}) + "\n")


def fire(event, **more):
    ev = dict({"hook_event_name": event, "session_id": sid, "transcript_path": path(), "cwd": folder}, **more)
    if event == "UserPromptSubmit":
        os.makedirs(project, exist_ok=True)
        open(path(), "a").write("{}\n")
    env = dict(os.environ)
    if os.path.exists(home + "/stopping"):
        env["CLAUDE_COMEBACK_STOPPING"] = open(home + "/stopping").read().strip()
    subprocess.run([home + "/.local/bin/claude-comeback", "hook"], input=json.dumps(ev), text=True, env=env)


def bye(*_):
    fire("SessionEnd", reason="other")
    os._exit(0)


signal.signal(signal.SIGHUP, bye)
signal.signal(signal.SIGTERM, bye)
os.makedirs(home + "/.claude/sessions", exist_ok=True)
json.dump({"pid": me, "sessionId": sid, "cwd": folder, "kind": "interactive", "tmux": "x:@0." + pane, "status": "idle"}, open(f"{home}/.claude/sessions/{me}.json", "w"))
if "--unseen" not in args:          # --unseen: as if it was opened before the hooks were installed
    fire("SessionStart", source="resume" if "--resume" in args else "startup")
    # what the sidebar's own hook writes at this moment
    subprocess.run(["tmux", "set", "-p", "-t", pane, "@claude_state", "idle", ";", "set", "-p", "-t", pane, "@claude_pid", str(me), ";",
                    "set", "-p", "-t", pane, "@claude_since", str(int(time.time())),
                    *([";", "set", "-p", "-t", pane, "@claude_said", open(f"{home}/kept-{sid}").read()] if os.path.exists(f"{home}/kept-{sid}") else [])])
print("stub claude ready", flush=True)
order = os.path.join(home, "ctl", pane.lstrip("%"))
while True:
    if os.path.exists(order):
        todo = json.load(open(order))
        if todo.get("new_id"):
            fire("SessionEnd", reason="clear")
            sid = str(uuid.uuid4())
            fire("SessionStart", source="clear")
        elif todo.get("exit"):
            fire("SessionEnd", reason=todo["exit"])
            os.remove(order)
            sys.exit(0)
        else:
            fire(todo.pop("event"), **todo)
        os.remove(order)
    time.sleep(0.03)
'''


def record(good, label, detail=""):
    RESULTS.append(bool(good))
    print(("ok    " if good else "FAIL  ") + label + ("" if good else "\n      " + str(detail)[:1500]), flush=True)


def same(label, got, want):
    record(got == want, label, f"got  {got!r}\n      want {want!r}")


def until(ready, wait=10):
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


def program(which="claude-comeback"):
    """The program as a module, for the parts that need no tmux."""
    loader = importlib.machinery.SourceFileLoader(which.replace("-", "_"), str(ALL / which / which))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    sys.dont_write_bytecode = True
    loader.exec_module(module)
    return module


class World:
    """A temporary home, a tmux server of its own, and stand-in Claudes."""

    folders = []        # where one was made: a check that breaks off leaves its tmux running, and the clean-up at the end of this file ends it there

    def __init__(self, folder):
        World.folders.append(str(folder))
        self.folder, self.home = Path(folder), new_home(Path(folder, "home"))
        for path in ("bin", ".local/bin", "ctl"):
            (self.home / path).mkdir(parents=True, exist_ok=True)
        (self.home / "bin/claude").write_text(STUB)
        (self.home / "bin/claude").chmod(0o755)
        # New tabs start a login shell, which may set a PATH of its own: Debian's does, and a Mac's puts its own folders first. The stand-in must stay in front.
        (self.home / ".profile").write_text(f'PATH="$HOME/bin:{os.path.dirname(TMUX)}:$PATH"\n')
        shutil.copy(COMEBACK / "claude-comeback", self.home / ".local/bin/claude-comeback")
        self.sock = Path(folder, f"tmux-{os.getuid()}", "cb")
        self.env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE", "XDG_STATE_HOME", "XDG_DATA_HOME") and (k == "CLAUDE_COMEBACK_PS" or not k.startswith("CLAUDE"))}
        self.env.update(HOME=str(self.home), TMUX_TMPDIR=str(folder), SHELL="/bin/sh", PATH=f"{self.home}/bin:{os.path.dirname(TMUX)}:{os.environ['PATH']}",
                        CLAUDE_COMEBACK_WAIT="0", CLAUDE_COMEBACK_PATIENCE="1", CLAUDE_COMEBACK_STOPPING="0")
        if not NO_PROC:             # with /proc the program has an id for the start of the computer: a fixed one here. Without /proc it has none, as on a Mac, and none is given
            self.env["CLAUDE_COMEBACK_BOOT"] = "boot-1"

    def tmux(self, *args):
        r = subprocess.run([TMUX, "-L", "cb", *args], env=self.env, capture_output=True, text=True)
        return r.stdout.rstrip("\n") if r.returncode == 0 else None

    def start(self, conf=""):
        (self.home / "tmux.conf").write_text("set -g default-shell /bin/sh\nset -g base-index 1\nset -g renumber-windows on\n" + conf)
        self.tmux("-f", str(self.home / "tmux.conf"), "new-session", "-d", "-s", "main", "-n", "first", "-c", str(self.home), "-x", "120", "-y", "30")

    def comeback(self, *args, **env):
        pid = self.tmux("display", "-p", "#{pid}")
        return subprocess.run([str(self.home / ".local/bin/claude-comeback"), *args], capture_output=True, text=True,
                              env=dict(self.env, **env, **({"TMUX": f"{self.sock},{pid},0"} if pid else {})))

    def tab(self, session, name, folder, *command):
        work = self.folder / folder
        work.mkdir(exist_ok=True)
        named, there = (["-n", name.replace("#", "##")] if name else []), str(work).replace("#", "##")       # tmux reads these as formats
        if self.tmux("has-session", "-t", "=" + session) is None:
            return self.tmux("new-session", "-d", "-P", "-F", "#{pane_id}", "-s", session, "-c", there, *named, *command)
        return self.tmux("new-window", "-d", "-P", "-F", "#{pane_id}", "-t", f"={session}:", "-c", there, *named, *command)

    def starts(self):
        log = self.home / "starts.log"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def claude(self, pane, *args):
        n = len(self.starts())
        self.tmux("send-keys", "-t", pane, "-l", "claude " + " ".join(map(shlex.quote, args)))
        self.tmux("send-keys", "-t", pane, "Enter")
        until(lambda: len(self.starts()) > n and "stub claude ready" in (self.tmux("capture-pane", "-p", "-t", pane) or ""))
        return self.starts()[-1]

    def order(self, pane, **todo):
        path = self.home / "ctl" / pane.lstrip("%")
        Path(str(path) + ".new").write_text(json.dumps(todo))
        os.replace(str(path) + ".new", path)
        return path

    def do(self, pane, **todo):
        path = self.order(pane, **todo)
        until(lambda: not path.exists())

    def state(self):
        try:
            return json.loads((self.home / ".local/state/claude-comeback/cb.json").read_text())
        except (OSError, ValueError):
            return {"records": {}, "before": {}, "life": {}}

    def resumed(self, since=0):
        return [s for s in self.starts()[since:] if "--resume" in s["args"]]

    def where(self, pane):
        return self.tmux("display", "-p", "-t", pane, "#{session_name}|#{window_index}|#{window_name}|#{pane_current_path}") or ""

    def option(self, pane, name):
        return self.tmux("display", "-p", "-t", pane, "#{%s}" % name) or ""

    def watch(self):
        """Somebody is there: a second tmux plays the terminal, so that messages can be read. Returns the screen as text."""
        outer = lambda *args: subprocess.run([TMUX, "-L", "cb-out", *args], env=self.env, capture_output=True, text=True).stdout
        outer("-f", "/dev/null", "new-session", "-d", "-x", "120", "-y", "30", f"env -u TMUX {TMUX} -L cb attach", ";", "set", "-g", "status", "off")
        until(lambda: self.tmux("list-clients"))
        return lambda: outer("capture-pane", "-p")

    def kill(self):
        """What a crash or a shutdown does: everything dies at once."""
        self.tmux("kill-server")
        alive = lambda pid: not subprocess.run(["kill", "-0", str(pid)], capture_output=True).returncode
        until(lambda: self.tmux("list-sessions") is None and not any(alive(s["pid"]) for s in self.starts()))
        time.sleep(0.2)


def options(folder):
    """Which start options are passed again. Needs no tmux."""
    c = program()
    table = [("claude", []),
             ("claude 'do the whole task now'", []),
             ("claude --settings x.json --permission-mode acceptEdits -n name 'do the thing'", ["--settings", "x.json", "--permission-mode", "acceptEdits"]),
             ("claude --add-dir a b -- task", ["--add-dir", "a", "b"]),
             ("claude --allowedTools 'Bash(git:*)' Edit", ["--allowedTools", "Bash(git:*)", "Edit"]),
             ("claude --model opus --effort high", []),
             ("claude --resume 12345678-aaaa --settings=x.json --dangerously-skip-permissions -p 'print this'", ["--settings=x.json", "--dangerously-skip-permissions"]),
             ("claude --continue --mcp-config one.json two.json --strict-mcp-config --unknown value task", ["--mcp-config", "one.json", "two.json", "--strict-mcp-config"])]
    for line, want in table:
        same(f"kept from: {line}", c.kept_options(shlex.split(line)), want)
    Path(folder, "here.json").write_text("{}")
    same("an option whose file is gone is left out, and named",
         c.still_there(["--settings", "gone.json", "--mcp-config", "here.json", "lost.json", "--permission-mode", "plan", "--settings={\"a\": 1}"], folder),
         (["--mcp-config", "here.json", "--permission-mode", "plan", "--settings={\"a\": 1}"], ["gone.json", "lost.json"]))
    same("names are handed to tmux so that it cannot read them as commands", [c.literal("#(touch x)"), c.literal("a;"), c.literal("plain name")], ["##(touch x)", "a\\;", "plain name"])
    os.environ.pop("CLAUDE_COMEBACK_BOOT", None)        # the variable through which the other groups give the program a fixed id: here its own answer is asked
    twice = (c.boot(), c.boot())
    c.PROC = False
    same("the id of this start of the computer is the same each time it is asked, and without /proc there is none",
         (twice[0] == twice[1], bool(twice[0]), c.boot()), (True, not NO_PROC and os.path.exists("/proc/sys/kernel/random/boot_id"), ""))
    same("without /proc, where the words of a command line run together, no start option is kept", c.kept_options(c.started_with(os.getpid())), [])
    same("an option too long to type, or with a line break, is left out and named",
         c.still_there(["--append-system-prompt", "x" * 3000, "--settings=a\nb", "--permission-mode", "plan"], folder),
         (["--permission-mode", "plan"], ["--append-system-prompt, too long or not plain text", "--settings, too long or not plain text"]))
    rec = {"ended": 100, "id": "12345678-aaaa"}
    same("ended long before everything ended: stays closed. In the last moments: comes back",
         [c.worth(rec, 1000), c.worth(rec, 150), c.worth(dict(rec, closed=True), 150), c.worth(dict(rec, ended_by_user=True), 150), c.worth({"id": "x; rm"}, 0)],
         [False, True, False, False, False])

    def turned(noted, start):
        """What becomes of an open conversation when the notes hold this key, and tmux has process id 77 and start time 400."""
        c.boot = lambda: start
        data = {"life": {"key": noted, "last_seen": 500}, "records": {"%1": {"id": "12345678-aaaa"}}, "before": {}}
        c.turn_life(data, [{"pid": "77", "start_time": "400"}], 600)
        return "open" if data["records"] else "before", data["life"]["key"]
    same("without an id for the start of the computer, the same tmux is the same start, whatever an earlier version noted in front of it",
         [turned(" 77 400", ""), turned("{ sec = 1, usec = 2 } Sat Dec 26 10:00:00 2026 77 400", ""), turned(" 78 400", ""), turned(" 77 401", ""), turned("", "")],
         [("open", " 77 400"), ("open", " 77 400"), ("before", " 77 400"), ("before", " 77 400"), ("before", " 77 400")])
    same("with such an id, another start of the computer is another start, and so is another tmux",
         [turned("boot-1 77 400", "boot-1"), turned("boot-2 77 400", "boot-1"), turned("boot-1 78 400", "boot-1")],
         [("open", "boot-1 77 400"), ("before", "boot-1 77 400"), ("before", "boot-1 77 400")])

    clock, heard = [0], []
    c.time = type("Clock", (), {"time": staticmethod(lambda: 1000 + clock[0]), "sleep": staticmethod(lambda _: None)})
    c.tmux = lambda *args: "%9\n" if args[0] in ("new-window", "new-session") else c.SEP.join(["sh", "0", "1"])
    c.wait_for_shell = lambda pane: clock.__setitem__(0, clock[0] + 3)
    c.announce = lambda sentence, ms: heard.append((clock[0], sentence))
    c.bring([{"id": f"12345678-{i}", "resume_as": f"12345678-{i}", "cwd": folder} for i in range(5)], [], False)
    same("five conversations at three seconds each: it says so before the first one, and again while you wait",
         heard, [(at, "Bringing back 5 conversations. Give it a moment before you type.") for at in (0, 6, 12)])


def answers(folder):
    """The words that are kept of an answer: the sidebar's rule for its lines "For you:" is written a second time here. Needs no tmux."""
    ours, theirs = program().without_for_you, program("claude-sidebar").left_for_you
    asks = "For you:\n- ask: Say when\n- note: Read it"
    table = [("no such lines", "All done.\nThis is for you: a cake.", None),
             ("only those lines", asks, ""),
             ("at the start", asks + "\nThat is all.", "That is all."),
             ("in the middle, with empty lines", "Done.\n\nFor you:\n\n- ask: Say when\n\nThat is all.", "Done.\n\n\nThat is all."),
             ("twice: only the last counts", "One.\n" + asks + "\nTwo.\n" + asks, "One.\n" + asks + "\nTwo."),
             ("the last one without an ask", "One.\n" + asks + "\nTwo.\nFor you:\nnothing", None),
             ("in a block of code", "Write this:\n```\n" + asks + "\n```\nDone.", None),
             ("in a block with ~~~", "Write this:\n~~~ text\n" + asks + "\n~~~\nDone.", None),
             ("in a block with a shorter fence in it", "````\n```\n" + asks + "\n````\nDone.", None),
             ("in a block with an opening fence in it", "```\n```text\n" + asks + "\n```\nDone.", None),
             ("before a block of code", asks + "\n```\n" + asks + "\n```", "```\n" + asks + "\n```"),
             ("after code on one line", "```make```\n" + asks, "```make```"),
             ("after a block that never ends", "```\nmake\n" + asks, None),
             ("bold", "Done.\n**For you:**\n- **ask:** Say when", "Done."),
             ("bold before the colon", "Done.\n**For you**:\n- *note*: Read it", "Done."),
             ("a heading", "Done.\n## For you:\n* ask: Say when", "Done."),
             ("a heading without a colon", "Done.\n## For you\n- ask: Say when", None),
             ("other words", "Done.\nFor you:\n- Say when", None)]
    for label, answer, want in table:
        want = answer if want is None else want
        same(f"an answer loses the same lines here and in the sidebar: {label}", (ours(answer), theirs(answer)[0]), (want, want))
    kept = [program().plain, lambda text: program("claude-sidebar").plain(text, 240)]
    long = "https://example.com/" + "a" * 2100
    for label, answer in (("a link of 2100 signs", f"See [the page]({long}) for more."), ("a longer text after one", f"[the page]({long}) and\nthen the rest"), ("a semicolon at the end", "make; make install;"),
                          ("a price with a backslash", "It costs \\$5, escaped"), ("many lines", "One line of it.\n" * 40), ("code and a table", "Done:\n```\nmake\n```\n|a|b|\n- **one**")):
        same(f"both keep the same words of an answer with {label}", kept[0](answer), kept[1](answer))
    started = time.monotonic()
    kept[0]("[" * 40000)
    record(time.monotonic() - started < 1, "and a line of forty thousand brackets does not hold up Claude", f"{time.monotonic() - started:.1f} seconds")


def basics(folder):
    """The hook, and a restart without tmux-resurrect."""
    w = World(folder)
    w.start()
    a, b, c, d = w.tab("work", "api", "webshop"), w.tab("work", "", "docs"), w.tab("work", "left", "webshop"), w.tab("work", "closed", "docs")
    (w.folder / "webshop/mine.json").write_text("{}")
    A, B, C, D = w.claude(a, "--settings", "mine.json", "-n", "login", "do the whole task"), w.claude(b), w.claude(c), w.claude(d)
    w.do(a, event="UserPromptSubmit", prompt="Fix the login page")
    w.do(a, event="Stop", last_assistant_message="**Done.** The login page works again.")
    for pane, prompt in ((b, "Write the guide"), (c, "x"), (d, "y")):
        w.do(pane, event="UserPromptSubmit", prompt=prompt)
    s = w.state()["records"]
    same("it notes the conversation, its tab and the name you gave the tab", [(s[p]["id"], s[p]["session"], s[p]["window_name"]) for p in (a, b)],
         [(A["id"], "work", "api"), (B["id"], "work", "")])
    kept = [] if NO_PROC else ["--settings", "mine.json"]           # without /proc no start option is kept
    same("without /proc it keeps no start options, and never the task: a known gap" if NO_PROC else "it keeps the start options worth keeping, never the task", s[a]["options"], kept)
    same("it knows who finished and who is in the middle of an answer", [(s[p]["turn_open"], s[p]["said"]) for p in (a, b)],
         [(False, "Done. The login page works again."), (True, "")])
    w.do(b, new_id=True)
    w.do(b, event="UserPromptSubmit", prompt="Write the guide again")
    new = w.state()["records"][b]["id"]
    record(new != B["id"] and len(new) == 36, "after /clear it follows the new conversation in the same tab", new)
    w.do(c, exit="prompt_input_exit")
    record(until(lambda: w.state()["records"][c].get("ended_by_user")), "a conversation you left yourself is marked as left")
    w.tmux("kill-pane", "-t", d)
    record(until(lambda: w.state()["records"][d].get("closed")), "a tab you closed is marked as closed", w.state()["records"][d])
    listed = w.comeback("list").stdout
    record("Open now" in listed and "work, tab 1 (api)" in listed and "Fix the login page" in listed and "left" not in listed, "the list shows what is open now", listed)
    w.kill()
    s = w.state()["records"]
    same("when everything dies at once, nobody is marked as closed", [bool(s[p].get("ended")) for p in (a, b)], [False, False])

    w.start()
    same("after the restart it counts the two that were open", w.comeback("count").stdout.strip(), "2")
    listed = w.comeback("list").stdout
    record("Open before the restart, not back yet" in listed and "work, tab 1 (api)" in listed and "Write the guide again" in listed, "and lists them", listed)
    n = len(w.starts())
    said = w.comeback("back", "--dry-run").stdout
    record(said.count("would reopen in a new tab") == 2 and len(w.starts()) == n, "--dry-run says what it would do and types nothing", said)
    w.comeback("back", "--auto", "--at-start", CLAUDE_COMEBACK_YOUNG="-1")
    same("when tmux did not just start, nothing happens by itself", len(w.starts()), n)
    w.comeback("back", "--auto", "--at-start")
    back = until(lambda: len(w.resumed(n)) == 2 and w.resumed(n))
    same("when tmux starts, both conversations are resumed, each once", sorted(s["id"] for s in back), sorted([A["id"], new]))
    mine = next(s for s in back if s["id"] == A["id"])
    same("without the options it had, the same known gap without /proc, and never the task" if NO_PROC else "with the options it had, and never the task", mine["args"], ["--resume", A["id"], *kept])
    record(w.where(mine["pane"]).startswith("work|") and "|api|" in w.where(mine["pane"]) and w.where(mine["pane"]).endswith("/webshop"),
           "in a session and a tab with the old names, in the old folder", w.where(mine["pane"]))
    other = next(s for s in back if s["id"] == new)
    record(until(lambda: w.option(mine["pane"], "@claude_state") == "done") and w.option(mine["pane"], "@claude_said") == "Done. The login page works again."
           and w.option(mine["pane"], "@claude_task") == "Fix the login page", "the sidebar shows the finished one as Finished again, with what Claude said",
           [w.option(mine["pane"], o) for o in ("@claude_state", "@claude_said", "@claude_task")])
    same("and it notes on that tab which process finished then, and when: by that the sidebar knows work again that has no conversation there",
         w.option(mine["pane"], "@comeback_was"), f"{A['pid']} {w.option(mine['pane'], '@claude_since')}")
    record(until(lambda: w.option(other["pane"], "@claude_state") == "needs") and w.option(other["pane"], "@claude_why") == CUT_OFF,
           "and the one that was cut off under Needs you, saying so", [w.option(other["pane"], o) for o in ("@claude_state", "@claude_why")])
    same("the mark it used for that is gone again", [w.option(s["pane"], "@comeback_id") for s in back], ["", ""])
    same("it tells you in one line", until(lambda: w.tmux("show", "-sv", "@comeback_note")), "Welcome back. 2 conversations are open again.")
    w.comeback("back", "--auto", "--at-start")
    w.comeback("back", "--auto", "--after-restore")
    time.sleep(0.5)
    same("asking again in the same start of tmux types nothing more", len(w.starts()), n + 2)
    same("and nothing is left to bring back", (w.comeback("back").stdout.strip(), w.comeback("count").stdout.strip(), w.state()["before"]), ("Nothing to bring back.", "0", {}))
    w.kill()


def crowd(folder):
    """Seven at once, a damaged file, a shutdown, and tabs that are busy."""
    w = World(folder)
    w.start()
    panes = [w.tab("seven", f"tab{i}", "shop") for i in range(7)]
    ids = [w.claude(p)["id"] for p in panes]
    paths = [w.order(p, event="UserPromptSubmit", prompt=f"job {i}") for i, p in enumerate(panes)]
    until(lambda: not any(p.exists() for p in paths))
    same("seven hooks at the same moment leave seven records", sorted(r["id"] for r in w.state()["records"].values()), sorted(ids))
    state = w.home / ".local/state/claude-comeback/cb.json"
    record(oct(state.stat().st_mode)[-3:] == "600" and oct(state.parent.stat().st_mode)[-3:] == "700", "only you can read what it remembers")
    state.write_text('{"records": {"%1": {"id": ')
    w.do(panes[0], event="Stop", last_assistant_message="ok")
    record(len(w.state()["records"]) == 1 and Path(str(state) + ".broken").exists(), "a damaged file does not stop the hook; a copy is kept", w.state())
    paths = [w.order(p, event="Stop", last_assistant_message="ok") for p in panes[1:]]
    until(lambda: not any(p.exists() for p in paths))
    same("and everybody is remembered again after their next event", len(w.state()["records"]), 7)
    w.comeback("saved")
    same("when tmux-resurrect saves, each one's place is noted", sorted(r["at_save"]["window"] for r in w.state()["records"].values()), [1, 2, 3, 4, 5, 6, 7])
    (w.home / "stopping").write_text("x")               # we cannot tell whether the computer is shutting down
    for pane in panes[:3]:
        w.tmux("kill-pane", "-t", pane)
    # Wait until all three are noted as ended. When everything dies before that, they are simply still open, and the rule of the last 90 seconds is not tried
    ended = until(lambda: sum(bool(r.get("ended")) for r in w.state()["records"].values()) == 3)
    w.kill()
    w.start()
    same("three that vanished in the last moment before everything died still count as open", (ended, w.comeback("count").stdout.strip()), (True, "7"))
    busy, typing = w.tab("seven", "tab0", "shop", "sleep 100"), w.tab("seven", "tab1", "shop")     # both sit where a conversation was
    w.tmux("send-keys", "-t", typing, "sleep 100", "Enter")
    until(lambda: w.tmux("display", "-p", "-t", typing, "#{pane_current_command}") == "sleep")
    spare = w.tab("other", "tab1", "shop")
    n = len(w.starts())
    w.tmux("set", "-g", "@claude-comeback", "off")
    w.comeback("back", "--auto", "--at-start")
    same("switched off, nothing happens by itself", (len(w.starts()), w.state()["life"].get("auto")), (n, None))
    w.tmux("set", "-g", "@claude-comeback", "ask")
    w.comeback("back", "--auto", "--at-start")
    record(len(w.starts()) == n and "7 conversations from before the restart can come back" in (w.tmux("show", "-sv", "@comeback_note") or ""),
           "set to ask, it only tells you", w.tmux("show", "-sv", "@comeback_note"))
    said = w.comeback("back").stdout
    back = until(lambda: len(w.resumed(n)) == 7 and w.resumed(n)) or w.resumed(n)
    same("by hand, all seven are resumed, each once", sorted(s["id"] for s in back), sorted(ids))
    record(not any("claude" in (w.tmux("capture-pane", "-p", "-t", pane) or "") for pane in (busy, typing, spare)), "nothing is typed into a tab that runs a program, or into a tab of another session", said)
    record("Welcome back. 7 conversations are open again." in said, "and it says so", said)
    until(lambda: not w.state()["before"])              # each Claude reports a moment after it starts, and only then counts as open again
    w.kill()
    w.start()
    same("forget empties the list", (w.comeback("count").stdout.strip(), "Forgot 7" in w.comeback("forget").stdout, w.comeback("count").stdout.strip()), ("7", True, "0"))
    w.kill()


def said(folder):
    """What you read while it works, and whether the key it names is really there."""
    w = World(folder)
    menu = "bind b run-shell \"'$HOME/.local/bin/claude-menu' back\"\n"
    ask = "set -g @claude-comeback ask\nset -g prefix C-a\n"
    w.start()
    ids = [w.claude(w.tab("work", f"tab{i}", folder))["id"] for i, folder in enumerate(("shop", "shop", "gone"))]
    for record_ in list(w.state()["records"]):
        w.do(record_, event="UserPromptSubmit", prompt="work")
    w.kill()
    shutil.rmtree(w.folder / "gone")
    w.start()
    before = (w.home / ".local/state/claude-comeback/cb.json").read_bytes()
    same("count only looks: it writes nothing", (w.comeback("count").stdout.strip(), (w.home / ".local/state/claude-comeback/cb.json").read_bytes() == before), ("3", True))
    screen, n = w.watch(), len(w.starts())
    run = subprocess.Popen([str(w.home / ".local/bin/claude-comeback"), "back", "--auto", "--at-start"], env=dict(w.env, TMUX=f"{w.sock},{w.tmux('display', '-p', '#{pid}')},0"))
    sentence = "Bringing back 2 conversations. Give it a moment before you type."
    record(until(lambda: sentence in screen()) and len(w.starts()) - n < 2, "before they are back it says how many are coming, without the one whose folder is gone", (len(w.starts()) - n, screen()))
    record(until(lambda: "Welcome back. 2 conversations are open again." in screen()) and sentence not in screen(), "then it says that they are back", screen())
    run.wait(20)
    w.kill()

    w = World(Path(folder, "one"))
    w.start()
    pane = w.tab("work", "api", "shop")
    w.claude(pane)
    w.do(pane, event="UserPromptSubmit", prompt="work")
    w.kill()
    program_, asks = w.home / ".local/bin/claude-menu", "1 conversation from before the restart can come back. "
    for conf, there, want, label in ((menu, True, "Press Ctrl-a b to bring them back", "set to ask, it names the menu's key, with your own prefix"),
                                     (menu, False, "Run: claude-comeback back", "without the menu it names the command"),
                                     ("", True, "Run: claude-comeback back", "and also when that key does something else")):
        program_.write_text("#!/bin/sh\n") if there else program_.unlink(missing_ok=True)
        w.start(ask + conf)
        screen = w.watch()
        w.comeback("back", "--auto", "--at-start")
        record(until(lambda: asks + want in screen()), label, screen())
        w.kill()
    w.start()
    screen, n = w.watch(), len(w.starts())
    run = subprocess.Popen([str(w.home / ".local/bin/claude-comeback"), "back"], env=dict(w.env, TMUX=f"{w.sock},{w.tmux('display', '-p', '#{pid}')},0"), stdout=subprocess.DEVNULL)
    record(until(lambda: "Bringing back 1 conversation. Give it a moment before you type." in screen()), "by hand it says so as well, and one is not called conversations", screen())
    record(until(lambda: "Welcome back. 1 conversation is open again." in screen()), "and says when it is done", screen())
    run.wait(20)
    w.kill()


def edges(folder):
    """Claudes opened before the install, and a conversation that went on under a new id."""
    w = World(folder)
    w.start()
    a, b = w.tab("work", "old", "shop"), w.tab("work", "bg", "shop")
    A, B = w.claude(a, "--unseen"), w.claude(b)
    same("a Claude opened before the install is not known yet", list(w.state()["records"]), [b])
    said = w.comeback("adopt").stdout
    record(w.state()["records"].get(a, {}).get("id") == A["id"] and "1 conversation that was already open" in said, "adopt remembers it", said)
    w.do(a, event="UserPromptSubmit", prompt="hello")
    record(w.state()["records"][a]["turn_open"] and w.state()["records"][a]["task"] == "hello", "and its next message is followed as usual")
    w.do(b, event="UserPromptSubmit", prompt="long job")
    project = next((w.home / ".claude/projects").iterdir())
    newer = "0f0f0f0f-1111-2222-3333-444444444444"
    with open(project / f"{B['id']}.jsonl", "a") as f:
        f.write(json.dumps({"type": "continued-in", "sessionId": B["id"], "continuedInSessionId": newer}) + "\n")
    (project / f"{newer}.jsonl").write_text("{}\n")
    w.kill()
    w.start()
    n = len(w.starts())
    w.comeback("back", "--auto", "--at-start")
    back = until(lambda: len(w.resumed(n)) == 2 and w.resumed(n))
    same("a conversation that went on under a new id is resumed under the new one", sorted(s["id"] for s in back), sorted([A["id"], newer]))
    moved = next(s for s in back if s["id"] == newer)
    record(until(lambda: w.option(moved["pane"], "@claude_state") == "needs") and until(lambda: not w.state()["before"]),
           "and it is still recognised when it starts", (w.option(moved["pane"], "@claude_state"), w.state()["before"]))
    w.kill()
    shutil.rmtree(w.folder / "shop")
    w.start()
    said = w.comeback("back").stdout
    record(said.count("its folder is gone") == 2 and "2 could not be reopened" in said, "a conversation whose folder is gone is reported, not reopened", said)
    w.kill()


def guards(folder):
    """Names that tmux would run as commands, and tabs that are in use."""
    w = World(folder)
    w.start()
    odd = w.tab("odd", "#(touch pwned-tab)", "#(touch pwned-folder)")
    draft, script, scroll = w.tab("use", "draft", "shop"), w.tab("use", "script", "shop"), w.tab("use", "scroll", "shop")
    ids = {name: w.claude(pane)["id"] for name, pane in (("odd", odd), ("draft", draft), ("script", script), ("scroll", scroll))}
    for pane in (odd, draft, script, scroll):
        w.do(pane, event="UserPromptSubmit", prompt="work")
    w.comeback("saved")
    w.kill()
    w.start()
    draft, script, scroll = w.tab("use", "draft", "shop"), w.tab("use", "script", "shop"), w.tab("use", "scroll", "shop")       # the tabs are rebuilt, and then used
    w.tmux("send-keys", "-t", draft, "-l", "touch HALF-TYPED")
    w.tmux("send-keys", "-t", script, "sh -c 'read answer; echo \"$answer\" > answer.txt'", "Enter")
    until(lambda: w.tmux("display", "-p", "-t", script, "#{pane_current_command}") == "sh" and "read answer" in (w.tmux("capture-pane", "-p", "-t", script) or ""))
    time.sleep(0.3)
    w.tmux("copy-mode", "-t", scroll)
    n = len(w.starts())
    said = w.comeback("back").stdout
    back = until(lambda: len(w.resumed(n)) == 4 and w.resumed(n)) or w.resumed(n)
    same("all four are resumed, each once", sorted(s["id"] for s in back), sorted(ids.values()))
    pane = {name: next((s["pane"] for s in back if s["id"] == sid), None) for name, sid in ids.items()}
    stray = [str(f) for place in (w.folder, Path.cwd()) for f in place.glob("**/pwned*")] if len(list(Path.cwd().iterdir())) < 200 else [str(f) for f in w.folder.glob("**/pwned*")]
    record(not stray and pane["odd"] and w.where(pane["odd"]) == f"odd|1|#(touch pwned-tab)|{w.folder}/#(touch pwned-folder)",
           "a folder and a tab named like a tmux command are rebuilt by name; nothing is run", (stray, pane["odd"] and w.where(pane["odd"]), said))
    record(pane["draft"] == draft and not list(w.folder.glob("**/HALF-TYPED*")), "a line you had begun in the tab is cleared first, not run", (pane["draft"], draft, w.tmux("capture-pane", "-p", "-t", draft)))
    record(pane["script"] not in (script, None) and not (w.folder / "shop/answer.txt").exists() and "claude" not in (w.tmux("capture-pane", "-p", "-t", script) or ""),
           "a script that waits for an answer in the tab is left alone", w.tmux("capture-pane", "-p", "-t", script))
    record(pane["scroll"] not in (scroll, None) and w.tmux("display", "-p", "-t", scroll, "#{pane_in_mode}") == "1", "a tab that is scrolled back is left alone", pane["scroll"])
    w.kill()


def places(folder):
    """Who gets which tab, and whose events count."""
    w = World(folder)
    w.start()
    b = w.tab("two", "api", "shop")
    B = w.claude(b)
    w.do(b, event="UserPromptSubmit", prompt="saved here")
    w.comeback("saved")
    a = w.tmux("split-window", "-hb", "-d", "-P", "-F", "#{pane_id}", "-t", b, "-c", str(w.folder / "shop"))        # opened after the save, left of it
    A = w.claude(a)
    w.do(a, event="UserPromptSubmit", prompt="came later")
    job = w.tab("two", "job", "shop")
    w.claude(job, "-p", "do a big job")
    record((job in w.state()["records"]) == NO_PROC, "a job started with -p is taken for a conversation: a known gap without /proc" if NO_PROC else
           "a job started with -p is not taken for a conversation", w.state()["records"].get(job))
    other = w.tab("two", "elsewhere", "shop")
    n = len(w.starts())
    w.tmux("send-keys", "-t", other, f"TMUX_PANE={b} claude", "Enter")        # as a Claude in an editor that was started from that tab would report
    until(lambda: len(w.starts()) > n and "stub claude ready" in (w.tmux("capture-pane", "-p", "-t", other) or ""))
    same("a Claude that only inherited the tab's name does not replace the one that lives there", w.state()["records"].get(b, {}).get("id"), B["id"])
    w.kill()
    w.start()
    said = w.comeback("forget").stdout
    record(f"Forgot {3 if NO_PROC else 2} conversations" in said and w.comeback("count").stdout.strip() == "0",
           "forget works as the first thing after a restart" + (", and counts that job too: the same known gap without /proc" if NO_PROC else ""), said)
    w.kill()

    w = World(Path(folder, "again"))
    w.start()
    b = w.tab("two", "api", "shop")
    B = w.claude(b)
    w.do(b, event="UserPromptSubmit", prompt="saved here")
    w.comeback("saved")
    a = w.tmux("split-window", "-hb", "-d", "-P", "-F", "#{pane_id}", "-t", b, "-c", str(w.folder / "shop"))
    A = w.claude(a)
    w.do(a, event="UserPromptSubmit", prompt="came later")
    w.kill()
    w.start()
    only = w.tab("two", "api", "shop")                      # the restore rebuilds what was saved: one tab, one split
    n = len(w.starts())
    w.comeback("back")
    back = until(lambda: len(w.resumed(n)) == 2 and w.resumed(n)) or w.resumed(n)
    at = {s["id"]: s["pane"] for s in back}
    record(at.get(B["id"]) == only and at.get(A["id"]) not in (only, None), "the conversation whose place was saved gets it; the one opened later gets a new tab", (at, only))
    record(until(lambda: w.state()["records"].get(only, {}).get("at_save")), "and it still knows its saved place, for a second restart before the next save",
           w.state()["records"].get(only))
    w.kill()

    w = World(Path(folder, "work"))                         # a conversation of a Claude that was started with a folder of its own, as an alias does it
    w.start()
    own, usual, odd = w.tab("two", "own", "shop"), w.tab("two", "usual", "guide"), w.tab("two", "odd", "lab")
    kept, ids = w.home / "claude work", {}
    for name, pane, there in (("own", own, kept), ("odd", odd, w.home / "claude\u00a0odd")):       # a no-break space, which the program types nowhere
        n = len(w.starts())
        w.tmux("send-keys", "-t", pane, "-l", f"CLAUDE_CONFIG_DIR={shlex.quote(str(there))} claude")
        w.tmux("send-keys", "-t", pane, "Enter")
        until(lambda: len(w.starts()) > n and "stub claude ready" in (w.tmux("capture-pane", "-p", "-t", pane) or ""))
        ids[name] = w.starts()[-1]["id"]
    ids["usual"] = w.claude(usual)["id"]
    for pane in (own, usual, odd):
        w.do(pane, event="UserPromptSubmit", prompt="work in a folder of its own")
    w.comeback("saved")
    w.kill()
    w.start()
    own, usual, odd = w.tab("two", "own", "shop"), w.tab("two", "usual", "guide"), w.tab("two", "odd", "lab")
    n = len(w.starts())
    said = w.comeback("back").stdout
    until(lambda: len(w.resumed(n)) == 2)
    typed = {name: " ".join((w.tmux("capture-pane", "-p", "-J", "-t", pane) or "").split()) for name, pane in (("own", own), ("usual", usual))}
    record({s["id"]: s["pane"] for s in w.resumed(n)} == {ids["own"]: own, ids["usual"]: usual} and f"CLAUDE_CONFIG_DIR='{kept}' claude --resume {ids['own']}" in typed["own"] and "CLAUDE_CONFIG_DIR" not in typed["usual"],
           "a conversation that is in another folder of Claude Code comes back too: that folder is typed in front of the command, and only there", (w.resumed(n), typed))
    record("not reopened, the name of its folder of Claude Code cannot be typed: two, tab 3 (odd)" in said and "claude\\xa0odd" in said and "--resume" not in (w.tmux("capture-pane", "-p", "-t", odd) or "") and ids["odd"] in w.state()["before"],
           "where the name of that folder cannot be typed nothing is typed: it says so, and the conversation stays remembered", (said, w.tmux("capture-pane", "-p", "-t", odd)))
    w.kill()

    w = World(Path(folder, "older"))                        # notes of a version before this one, which did not keep the answer without its lines "For you:"
    w.start()
    old = w.tab("two", "old", "shop")
    w.claude(old)
    w.do(old, event="UserPromptSubmit", prompt="make the search faster")
    w.do(old, event="Stop", last_assistant_message="It is twice as fast.")
    w.kill()
    path = w.home / ".local/state/claude-comeback/cb.json"
    notes = w.state()
    for one in [*notes["records"].values(), *notes["before"].values()]:
        for key in ("said_bare", "planned", "planned_turn"):
            one.pop(key, None)
    path.write_text(json.dumps(notes))
    w.start()
    old = w.tab("two", "old", "shop")
    w.comeback("back")
    record(until(lambda: w.option(old, "@claude_said") == "It is twice as fast."), "after an update the answers that the version before it noted come back too", (w.option(old, "@claude_said"), w.option(old, "@claude_state"), w.state()))
    w.kill()

    for place, session in (("named", "v2.0: next"), ("slashed", "x\\y")):
        w = World(Path(folder, place))
        w.start()
        first = w.tab(session, "api", "shop")               # tmux 3.4 writes the dot and the colon as _, tmux 3.8a keeps them. Both write the backslash as two
        second = w.tmux("new-window", "-d", "-P", "-F", "#{pane_id}", "-t", w.option(first, "session_id") + ":", "-n", "web", "-c", str(w.folder / "shop"))
        for pane in (first, second):
            w.claude(pane)
            w.do(pane, event="UserPromptSubmit", prompt="work in a session with signs in its name")
        name = w.where(first).split("|")[0]
        w.kill()
        w.start()
        n = len(w.starts())
        said = w.comeback("back").stdout
        back = until(lambda: len(w.resumed(n)) == 2 and w.resumed(n)) or w.resumed(n)
        names = [w.where(s["pane"]).split("|")[0] for s in back]
        if place == "named":
            same("two conversations of a session with a dot and a colon in its name both come back to it: with the colon, the name cannot stand in a target", names, [name, name])
        else:
            record(len(names) == 2 and names[0] == names[1], "and with a backslash in its name both come back to one session, although tmux writes that name back differently", (names, said))
        w.kill()


def wrapped(folder):
    """Set-ups where tmux starts every tab with a command of its own: the tmux setting default-command. tmux then names it as the start command of every tab."""
    def saved_and_gone(place, conf=""):
        """A conversation in the tab two:api, noted there by a save. Then everything dies."""
        w = World(Path(folder, place))
        (w.home / "x.sh").write_text("#!/bin/sh\n")
        (w.home / "x.sh").chmod(0o755)
        w.start(conf)
        tab = w.tab("two", "api", "shop")
        made = w.claude(tab)
        w.do(tab, event="UserPromptSubmit", prompt="saved here")
        w.comeback("saved")
        w.kill()
        return w, made["id"]

    def back(w):
        n = len(w.starts())
        w.comeback("back")
        return until(lambda: w.resumed(n)) or []

    shows = lambda w, pane: w.tmux("capture-pane", "-p", "-t", pane) or ""
    # tmux writes a \ in front of a $, and of a ~ at the start, when it names the start command of a tab. 3.4 does that for the setting too, 3.8a does not
    for place, command in (("plain", "exec /bin/sh -l"), ("variable", "exec $SHELL -l"), ("home", "~/x.sh; exec /bin/sh -l")):
        conf = f"set -g default-command '{command}'\n"
        w, _ = saved_and_gone(place, conf)
        w.start(conf)
        busy = w.tab("two", "api", "shop", "exec sh")       # opened with a program of its own. It stands where the conversation was, so the search meets it first
        only = w.tab("two", "api", "shop")                  # what a restore rebuilds
        until(lambda: shows(w, busy).strip() and shows(w, only).strip())
        same(f"where tmux starts every tab with the command {command}, a conversation still gets its old tab", [s["pane"] for s in back(w)], [only])
        record("claude" not in shows(w, busy), "and nothing is typed into a tab with a program of its own that stands at its place", shows(w, busy))
        w.kill()

    w, _ = saved_and_gone("asks")
    (w.home / "ask.sh").write_text('echo "Which project?"\nread answer\necho "$answer" > "$HOME/answer-$TMUX_PANE"\nexec /bin/sh -l\n')
    w.start(f"set -g default-command 'exec /bin/sh {w.home}/ask.sh'\n")
    asks = w.tab("two", "api", "shop")
    until(lambda: "Which project?" in shows(w, asks))
    said = w.comeback("back").stdout
    until(lambda: list(w.home.glob("answer-*")))            # the new tab asks the same question, and gets the line as its answer: the README names that limit
    record("reopened: two" in said and "claude" not in shows(w, asks) and not (w.home / f"answer-{asks}").exists(),
           "where that command first asks you something, nothing is typed into a tab that still waits for your answer", (said, shows(w, asks)))
    w.kill()

    lines = 'set -g default-command "FOO=1\\nexec /bin/sh -l"\n'
    w, sid = saved_and_gone("lines", lines)
    w.start(lines)
    same("with a line break in that command, a conversation is still remembered and comes back", (w.comeback("count").stdout.strip(), [s["id"] for s in back(w)]), ("1", [sid]))
    w.kill()


def resurrect(folder):
    """A restart with the real tmux-resurrect: its own save and restore scripts, in the temporary home."""
    if not PLUGIN:
        print("skip  tmux-resurrect is not installed here, so the checks with it are left out", flush=True)
        return
    w = World(folder)
    shutil.copytree(PLUGIN, w.home / "plugin", ignore=shutil.ignore_patterns(".git"))
    conf = (f"set -g @resurrect-dir '{w.home}/resurrect'\nrun-shell '{w.home}/plugin/resurrect.tmux'\n" + (COMEBACK / "tmux.conf").read_text())
    w.start(conf)
    same("(tmux-resurrect saves into the temporary home)", until(lambda: w.tmux("show", "-gv", "@resurrect-dir")), f"{w.home}/resurrect")
    w.tab("alpha", "notes", "shop")
    api, web = w.tab("alpha", "api", "shop"), w.tab("alpha", "web", "shop")          # two Claudes in the same folder
    docs = w.tab("beta", "docs", "guide")
    w.tab("beta", "plain", "guide")
    solo, extra = w.tab("gamma", "solo", "lab"), w.tab("gamma", "", "lab")
    short, block = w.tab("delta", "short", "lab"), w.tab("delta", "block", "lab")
    loop, price = w.tab("delta", "loop", "lab"), w.tab("delta", "price", "lab")
    plan, midway = w.tab("delta", "plan", "lab"), w.tab("delta", "midway", "lab")
    halt, yours = w.tab("delta", "halt", "lab"), w.tab("delta", "yours", "lab")
    tabs = {"api": api, "web": web, "docs": docs, "solo": solo, "extra": extra, "short": short, "block": block, "loop": loop, "price": price, "plan": plan, "midway": midway, "halt": halt, "yours": yours}
    claudes = {name: w.claude(pane) for name, pane in tabs.items()}
    for name, pane in tabs.items():
        w.do(pane, event="UserPromptSubmit", prompt=f"work on {name}")
    w.do(api, event="Stop", last_assistant_message="All tests pass.")
    w.do(api, event="UserPromptSubmit", prompt='<pasted_content name="log">\nTotal: 12\n</pasted_content>\nand now the rest')
    marks = lambda pane: tuple(w.state()["records"][pane].get(key) for key in ("seen", "stopped"))       # read at once: the next event of any tab looks again who was seen
    w.do(api, event="StopFailure", error="server_error")
    failed = marks(api)
    w.do(api, event="Interrupt", source="system")           # stopped by a hook or the system, not by you
    same("a turn that failed and one that something else stopped are both kept as not seen, and not as stopped by you", (failed, marks(api)), ((False, False), (False, False)))
    (w.home / f"kept-{claudes['api']['id']}").write_text("All tests pass.")                    # the sidebar gives back the last answer it knows
    w.do(solo, event="Stop", last_assistant_message="Set $HOME first.\n\nFor you:\n- ask: Say when\n\nThat is all.")
    (w.home / f"kept-{claudes['solo']['id']}").write_text("Set $HOME first. That is all.")       # what the sidebar kept of it, and gives back itself: without the lines it lists apart
    same_start = "I made the change that you asked for, and all tests pass. "
    (w.home / f"kept-{claudes['web']['id']}").write_text(same_start + "The form is blue.")      # and what it kept of an earlier finish, which starts like the last one
    w.do(extra, event="Stop", last_assistant_message="A first answer.\n\nFor you:\n- note: Read it")
    (w.home / f"kept-{claudes['extra']['id']}").write_text("A first answer.")
    w.do(extra, event="UserPromptSubmit", prompt="and now more")
    w.do(extra, event="Interrupt", source="user")
    same("one that you stopped is kept as stopped by you, so you have seen it", marks(extra), (True, True))
    w.do(short, event="Stop", last_assistant_message="Done. The report is ready.")
    (w.home / f"kept-{claudes['short']['id']}").write_text("Done.")                            # of an earlier finish, and the start of the last one
    w.do(block, event="Stop", last_assistant_message="For you:\n- ask: Say when")
    (w.home / f"kept-{claudes['block']['id']}").write_text("")                                  # nothing is left of it without the lines it lists apart
    w.do(loop, event="Stop", last_assistant_message="All servers are up.", session_crons=[{"id": "1", "prompt": "check the **deploy**"}, "damaged"])
    w.do(loop, event="UserPromptSubmit", prompt="check the **deploy**")
    w.do(loop, event="StopFailure", error="server_error")
    (w.home / f"kept-{claudes['loop']['id']}").write_text("All servers are up.")
    # what it plans for itself: one that is only a block of code, and a long one
    long = "Look at the deploy of the shop and say what changed since the last look. " * 4
    crons = [{"id": "1", "prompt": "```\nmake check\n```"}, {"id": "2", "prompt": long}, {"id": "3", "prompt": "check the deploy"}]
    record_of = lambda pane: tuple(str(w.state()["records"][pane].get(key))[:18] for key in ("task", "said"))
    w.do(plan, event="Stop", last_assistant_message="A first answer.", session_crons=crons)
    w.do(plan, event="UserPromptSubmit", prompt="| file | lines |\n| --- | --- |\n| a.py | 12 |")
    table = record_of(plan)
    w.do(plan, event="Stop", last_assistant_message="A second answer.", session_crons=crons)
    w.do(plan, event="UserPromptSubmit", prompt=long + "Then say why the last one failed.")
    same("a request of yours is not taken for one that Claude planned: neither a table, where a planned one is only a block of code, nor one that starts with the 240 signs of a planned one",
         (table, record_of(plan)), (("", ""), ("Look at the deploy", "")))
    w.do(plan, event="Stop", last_assistant_message="A third answer.", session_crons=crons)
    w.do(plan, event="UserPromptSubmit", prompt="write the report")
    w.do(plan, event="Stop", last_assistant_message="The report is written.", session_crons=crons)
    # Claude Code gives a planned one of more than 1000 signs only by its start, with a note of how many are missing
    big = "Go through the open points of the shop,\none after the other, and say what is new. " * 20
    crons.append({"id": "4", "prompt": f"{big[:1000]}… [+{len(big) - 1000} chars]"})
    w.do(plan, event="Stop", last_assistant_message="The report is written.", session_crons=crons)
    w.do(plan, event="UserPromptSubmit", prompt=big)
    same("a long one that Claude planned, of which Claude Code names only the start, is known again too", record_of(plan), ("write the report", "The report is writ"))
    w.do(plan, event="Stop", last_assistant_message="Nothing is new.", session_crons=crons)
    w.do(plan, event="UserPromptSubmit", prompt=big[:900] + "Then stop.")
    same("and a request of yours that shares only a part of that start is yours", record_of(plan), ("Go through the ope", ""))
    w.do(plan, event="UserPromptSubmit", prompt="write the report")
    w.do(plan, event="Stop", last_assistant_message="The report is written.", session_crons=crons)
    w.do(plan, event="UserPromptSubmit", prompt="check the deploy")
    w.do(plan, event="Stop", last_assistant_message="Deploy: no change.", session_crons=crons)
    (w.home / f"kept-{claudes['plan']['id']}").write_text("Deploy: no change.")
    w.do(midway, event="Stop", last_assistant_message="The page is written.", session_crons=crons)
    w.do(midway, event="UserPromptSubmit", prompt="check the deploy")          # and the restart comes while it does that
    (w.home / f"kept-{claudes['midway']['id']}").write_text("The page is written.")
    w.do(halt, event="Stop", last_assistant_message="All is green.", session_crons=crons)
    w.do(halt, event="UserPromptSubmit", prompt="check the deploy")
    w.do(halt, event="Interrupt", source="user")                                # you stopped what it had planned, not your own request
    (w.home / f"kept-{claudes['halt']['id']}").write_text("All is green.")
    w.do(yours, event="Stop", last_assistant_message="The page is up.", session_crons=crons)
    w.do(yours, event="UserPromptSubmit", prompt="check the deploy")
    w.do(yours, event="Stop", last_assistant_message="Deploy: no change.", session_crons=crons)
    w.do(yours, event="UserPromptSubmit", prompt="make the button blue")
    w.do(yours, event="Stop", last_assistant_message="It is blue.", session_crons=crons)
    (w.home / f"kept-{claudes['yours']['id']}").write_text("It is blue.")
    w.do(price, event="Stop", last_assistant_message="It costs \\$5 in $HOME.\n\nFor you:\n- ask: Pay it")
    (w.home / f"kept-{claudes['price']['id']}").write_text("It costs \\$5 in $HOME.")
    w.tmux("run-shell", f"{w.home}/plugin/scripts/save.sh")
    record(until(lambda: (w.home / "resurrect/last").exists() and all(r.get("at_save") for r in w.state()["records"].values())),
           "tmux-resurrect saves, and tells us", list(w.state()["records"].values())[:1])
    want = {name: w.where(pane).rsplit("|", 1)[0] for name, pane in tabs.items()}
    w.tmux("kill-window", "-t", "=alpha:1")             # after the save a tab is closed, so the others are renumbered
    w.do(web, event="Stop", last_assistant_message=same_start + "The report is ready.")
    record(w.state()["records"][web]["window"] == 2 and w.state()["records"][web]["at_save"]["window"] == 3, "(the tabs were renumbered after the save)", w.state()["records"][web])
    w.kill()

    w.start(conf)
    n = len(w.starts())
    until(lambda: w.tmux("show", "-gv", "@resurrect-restore-script-path"))
    time.sleep(0.5)
    same("with tmux-resurrect and no automatic restore, it waits for your restore", len(w.starts()), n)
    w.tmux("run-shell", f"{w.home}/plugin/scripts/restore.sh")
    back = until(lambda: len(w.resumed(n)) == len(tabs) and w.resumed(n), wait=30)
    same("after the restore, all thirteen conversations are resumed, each once", sorted(s["id"] for s in back or []), sorted(c["id"] for c in claudes.values()))
    got = {name: next((w.where(s["pane"]).rsplit("|", 1)[0] for s in back or [] if s["id"] == c["id"]), None) for name, c in claudes.items()}
    same("each in the tab it was in when tmux-resurrect saved, also the two in the same folder", got, want)
    pane = lambda name: next(s["pane"] for s in back if s["id"] == claudes[name]["id"])
    states = lambda: {x: w.option(pane(x), "@claude_state") for x in tabs}
    record(until(lambda: states() == {**dict.fromkeys(tabs, "done"), "docs": "needs", "midway": "needs"}), "and the sidebar shows each one's status again", states())
    answer = lambda x: re.sub(r"\\\$(?=[A-Za-z_{])", "$", w.option(pane(x), "@claude_said"))                    # tmux writes \$ for a $ that begins a name
    same("an answer that the sidebar has put back itself stays as it is, without the lines it lists apart: also where those stood in the middle of the answer, and with the name of a variable in it", answer("solo"), "Set $HOME first. That is all.")
    same("also where nothing is left of it without those lines", answer("block"), "")
    same("but one that it put back from an earlier finish gives way to the last one, also where the two start with the same sixty signs", answer("web"), same_start + "The report is ready.")
    same("or where all of it is the start of the last one", answer("short"), "Done. The report is ready.")
    same("also with a price that has a backslash in it", answer("price"), "It costs \\$5 in $HOME.")
    same("a request that Claude gave itself, as it had planned, takes the place neither of yours nor of the answer to it, also when it failed", (w.option(pane("loop"), "@claude_task"), answer("loop")), ("work on loop", "All servers are up."))
    same("one that you stopped comes back as stopped by you, which is what the sidebar reads: it does not ask you to check it. The answer to an earlier request is gone, as before the restart",
         (w.option(pane("extra"), "@claude_why"), w.option(pane("extra"), "@claude_task"), answer("extra")), ("you stopped it", "and now more", ""))
    same("one that something else stopped does not: it comes back as finished and not seen, so that you are asked to look, and without an answer that was about an earlier request",
         (w.option(pane("api"), "@claude_why"), w.option(pane("api"), "@claude_seen"), w.option(pane("api"), "@claude_task"), answer("api")), ("", "", "Total: 12 and now the rest", ""))
    old = lambda x: w.option(pane(x), "@claude_task_old")
    same("a turn that Claude planned itself and that ended with an answer comes back with that answer and without your request beside it, which it does not answer: the sidebar quotes none, as before the restart",
         (answer("plan"), old("plan"), w.option(pane("plan"), "@claude_task")), ("Deploy: no change.", "1", "write the report"))
    same("one that the restart cut off is not shown as your request cut off, which was finished long before",
         (w.option(pane("midway"), "@claude_why"), old("midway")), ("Cut off by the restart. Say: continue", "1"))
    same("nor is one that you stopped shown as your request stopped: that one was finished", (w.option(pane("halt"), "@claude_why"), old("halt"), answer("halt")), ("you stopped it", "1", "All is green."))
    same("a request of yours that came after a turn which Claude planned is quoted", (w.option(pane("yours"), "@claude_task"), old("yours"), answer("yours")), ("make the button blue", "", "It is blue."))
    same("a request of yours is quoted as before, also beside a planned turn that failed without an answer", (old("extra"), old("api"), old("docs"), old("loop")), ("", "", "", ""))
    w.do(pane("loop"), event="UserPromptSubmit", prompt="check the **deploy**")
    same("what it planned is still known after the restart, so the next planned request there takes the place neither of yours nor of its answer, and a second restart brings both back",
         tuple(w.state()["records"][pane("loop")].get(key) for key in ("task", "said")), ("work on loop", "All servers are up."))
    w.kill()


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

    mine = {".tmux.conf": "set -g mouse on\n\n# Plugins\nset -g @plugin 'tmux-plugins/tpm'\nrun '~/.tmux/plugins/tpm/tpm'\n",
            ".claude/settings.json": json.dumps({"model": "opus", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "say done"}]}]}}, indent=2) + "\n"}
    place, run = home("usual", mine)
    said = run("claude-comeback", "--dry-run").stdout
    record(contents(place) == mine and "back --auto --at-start" in said and "tmux-resurrect was not found" in said, "--dry-run changes nothing, and shows what would change", said)
    done = run("claude-comeback")
    record(done.returncode == 0 and "claude-comeback adopt" in done.stdout, "it installs, and says what to do next", done.stdout + done.stderr)
    first = contents(place)
    same("then it says it is up to date", run("claude-comeback", "check").returncode, 0)
    run("claude-comeback")
    same("installing again moves nothing around", contents(place), first)
    same("the program is in place", first[".local/bin/claude-comeback"], (COMEBACK / "claude-comeback").read_text())
    now = json.loads(first[".claude/settings.json"])["hooks"]
    record(sorted(now) == ["Interrupt", "SessionEnd", "SessionStart", "Stop", "StopFailure", "UserPromptSubmit"] and now["Stop"][0] == {"hooks": [{"type": "command", "command": "say done"}]}
           and now["Stop"][1]["hooks"][0]["args"] == ["hook"], "its six hooks are added, and your own hook keeps its place", now)
    record(first[".tmux.conf"].index("<<< claude-comeback") < first[".tmux.conf"].index("run '~/.tmux"), "the tmux plugin line stays last")
    for which in ("claude-sidebar", "look"):
        run(which)
    same("next to the sidebar and the look, all three say they are up to date", [run(which, "check").returncode for which in ("claude-sidebar", "look", "claude-comeback")], [0, 0, 0])
    both = json.loads(contents(place)[".claude/settings.json"])["hooks"]["Stop"]
    same("the sidebar's hook and ours stand side by side", [h["hooks"][0]["command"].rsplit("/", 1)[-1] for h in both], ["say done", "claude-comeback", "claude-sidebar"])
    for which in ("claude-comeback", "claude-sidebar", "claude-comeback"):
        run(which)
    same("and installing them again in any order moves no hook", json.loads(contents(place)[".claude/settings.json"])["hooks"]["Stop"], both)
    for which in ("look", "claude-sidebar", "claude-comeback"):
        run(which, "uninstall")
    same("after uninstalling, your files are exactly as before", contents(place), mine)
    place, run = home("own-hook", dict(mine, **{".tmux.conf": "set -g @resurrect-hook-post-save-all 'echo saved'\n" + mine[".tmux.conf"]}))
    said = run("claude-comeback", "--dry-run").stdout
    record("tmux keeps only one such line" in said, "a restore or save hook of your own is pointed out", said)
    named_too = {".tmux.conf": "bind B run-shell \"$HOME/.local/bin/claude-comeback save\"\n",
                 ".claude/settings.json": json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "~/bin/log.sh --after claude-comeback"}]}]}}, indent=2) + "\n"}
    place, run = home("named-too", named_too)
    run("claude-comeback")
    now, code = contents(place)[".claude/settings.json"].count("claude-comeback"), run("claude-comeback", "check").returncode
    said = run("claude-comeback", "uninstall").stdout
    same("a hook and a key of your own that only name comeback stay, and uninstalling names them", (now, code, contents(place), said.count("keeps your own")), (7, 0, named_too, 2))
    two = {**mine, "claude work/settings.json": '{\n  "model": "haiku"\n}\n'}
    place, run = home("elsewhere", two)
    there_in = lambda place: {"CLAUDE_CONFIG_DIR": str(place / "claude work")}
    there = there_in(place)
    run("claude-comeback", **there)
    now = contents(place)
    same("with CLAUDE_CONFIG_DIR the hooks go into the folder that it names, and ~/.claude stays as it is", (now["claude work/settings.json"].count("claude-comeback"), now[".claude/settings.json"]), (6, mine[".claude/settings.json"]))
    run("claude-comeback")
    run("claude-comeback", "uninstall", **there)
    same("and after installing both ways, uninstalling with the variable takes them out of both", contents(place), two)
    place, run = home("elsewhere-first", two)
    run("claude-comeback", **there_in(place))
    said = run("claude-comeback", "uninstall").stdout
    same("installed with the variable and uninstalled without it, they are taken out of the folder that it named", (contents(place), "~/claude work/settings.json" in said), (two, True))
    place, run = home("config-outside", {})
    real = {"tmux/tmux.conf": "set -g mouse on\n", "ghostty/config.ghostty": "font-size = 14\n"}
    for name, text in real.items():
        Path(folder, "real-config", name).parent.mkdir(parents=True)
        Path(folder, "real-config", name).write_text(text)
    run("claude-comeback", XDG_CONFIG_HOME=folder + "/real-config")
    now = contents(place)
    run("claude-comeback", "uninstall", XDG_CONFIG_HOME=folder + "/real-config")
    same("in a trial with another home folder, the settings outside it that an inherited variable names stay as they are", (contents(Path(folder, "real-config")), ".tmux.conf" in now, contents(place)), (real, True, {}))
    place, run = home("empty", {})
    run("claude-comeback")
    run("claude-comeback", "uninstall")
    same("in an empty home it leaves nothing behind", contents(place), {})


if __name__ == "__main__":
    groups = {test.__name__: test for test in (options, answers, basics, crowd, said, edges, guards, places, wrapped, resurrect, installer)}
    chosen = sys.argv[1:] or list(groups)
    if [name for name in chosen if name not in groups]:         # a name with a typing mistake would check nothing and look like a success
        print(f"There is no such group. The groups are: {', '.join(groups)}", file=sys.stderr)
        sys.exit(2)
    for test in groups.values():
        if test.__name__ not in chosen:
            continue
        with tempfile.TemporaryDirectory(prefix="comeback-", dir="/tmp") as folder:
            print(f"--- {test.__name__}", flush=True)
            try:
                test(os.path.realpath(folder))
            except Exception as error:          # one group that breaks must not hide the others
                record(False, f"{test.__name__} ran to its end", repr(error))
            finally:
                for place in World.folders:
                    for server in ("cb", "cb-out"):
                        subprocess.run([TMUX, "-L", server, "kill-server"], env={**os.environ, "TMUX_TMPDIR": place}, capture_output=True)
                World.folders.clear()
    print(f"\n{sum(RESULTS)} passed, {len(RESULTS) - sum(RESULTS)} failed")
    sys.exit(0 if all(RESULTS) else 1)
