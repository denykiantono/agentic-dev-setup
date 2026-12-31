#!/usr/bin/env python3
"""Show the live sidebar for a made-up moment, in this terminal. No Claude is started: small stand-ins play them.

  python3 demo.py                    the ordinary moment, for 30 seconds
  python3 demo.py busy --seconds 0   another moment, until you press Esc, then Ctrl-b and q, or detach with Ctrl-b and d
  python3 demo.py --set theme=light --set motion=calm --set ends=square
                                     with these settings of the sidebar, as many as you want
  python3 demo.py list               which moments there are

In it: Ctrl-b and then a brings the keyboard to the list, and then f gives the list the whole window. f again goes back.
The keys that end it are for your tabs, so Esc comes first: it takes the keyboard back from the list, or from the whole window.

It needs Python 3.9, tmux and Git, and nothing of yours is touched: it makes a home folder of its own below /tmp, puts the sidebar there with
the real installer, and starts a tmux of its own in it. The events that Claude Code would send are sent by hand, so what you see
is the real list at work. At the end all of that is removed. It can be started inside a tmux too, and never talks to that one.
"""
import argparse, json, os, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOMENTS = ("ordinary", "busy", "one", "quiet", "limit", "back")
# The program itself, but with another clock and another parent: what it is told happened some time ago, to the stand-in in that tab.
AGO = ("import os, runpy, sys, time\nago, pid, program = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]\nreal = time.time\n"
       "time.time, os.getppid = lambda: real() - ago, lambda: pid\nsys.argv = [program, 'hook']\nsys.dont_write_bytecode = True\nrunpy.run_path(program, run_name='__main__')")
PROGRAM = ("import importlib.machinery, importlib.util, json, sys, time\nsys.dont_write_bytecode = True\nloader = importlib.machinery.SourceFileLoader('m', sys.argv[1])\n"
           "m = importlib.util.module_from_spec(importlib.util.spec_from_loader('m', loader))\nloader.exec_module(m)\ntold = json.load(sys.stdin)\n")
# What only a list or a person does: x on what is checked and put away, notes of yours, and the numbers of today and yesterday.
FINISH = PROGRAM + """now = time.time()
for pane in told["check"]:
    data = m.load()
    m.facts(data, now)
    m.check_work(data, pane, now)
data = m.load()
m.facts(data, now)
for pane in told["away"]:
    m.put_away(data, pane)
for text in told["notes"]:
    m.add_note(data, text, now)
def change(kept):
    kept["days"] = {m.day_of(now, back): day for back, day in enumerate(told["days"]) if day}
    if told["seen"]:
        kept["seen"] = int(now) - told["seen"]
m.edit_store(data["socket"], change, now)
"""


# Seconds after which a demo that was told to end is ended by force. They are counted again from the moment at which it begins to remove
# what it made, and that takes 57 at most by its own limits: twice 15 for a tmux server, 5 for the window, 20 for what still runs, 2 for the folder.
END_BY_FORCE = 60
stopping = []               # "asked" once it has to end, and "last" as well once it removes what it made


def stop(*_):
    """What a signal does to the demo: it is only noted. An exception raised here could come while Python waits for a tmux command, and
    that can leave the demo waiting for ever (see end() in the program)."""
    if not stopping:
        stopping.append("asked")
        signal.alarm(END_BY_FORCE)


def ended():
    """Called where the demo can end safely: before a command is started, and between two looks while it waits."""
    if stopping == ["asked"]:
        sys.exit(1)


def until(test, wait=15):
    end = time.monotonic() + wait
    while not test():
        ended()
        if time.monotonic() > end:
            return False
        time.sleep(0.05)
    return True


def at_work(folder):
    """Whether a program of this demo still runs: each has the demo's folder in its command."""
    try:
        return folder in subprocess.run(["ps", "-A", "-ww", "-o", "args="], capture_output=True, text=True, errors="replace", timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False


class Stage:
    """A made-up moment, played on a tmux server: a tab for each Claude in it, and the hooks that lead to what it says."""

    def __init__(self, name, env, tmux, conf=None):
        """tmux: a function that runs tmux on that server and gives what it prints."""
        self.moment = json.loads((HERE / f"moments/{name}.json").read_text())
        self.env, self.tmux, self.conf, self.home = env, tmux, conf, Path(env["HOME"])
        self.program, self.now = str(self.home / ".local/bin/claude-sidebar"), self.moment["now"]
        self.panes, self.folders = {}, {}               # by session id: the pane of each, and its folder

    def ago(self, when):
        return self.now - when

    def choose(self, name, value):
        """A setting of the sidebar, as a person would choose it. Gives what the program has against it, or nothing."""
        done = subprocess.run([sys.executable, self.program, "set", name, value], env=self.env, capture_output=True, text=True)
        return done.stderr.strip() if done.returncode else ""

    def git(self, folder, *args):
        env = dict(self.env, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="Sam", GIT_AUTHOR_EMAIL="sam@example.com", GIT_COMMITTER_NAME="Sam", GIT_COMMITTER_EMAIL="sam@example.com")
        subprocess.run(["git", "-C", str(folder), *args], env=env, check=True, capture_output=True)

    def folder(self, top, branch):
        """A checkout on this branch. Two Claudes on one branch share it; another branch of the same project has a folder of its own."""
        if (top, branch) not in self.folders:
            name = self.home / "code" / os.path.basename(top)
            path = name if name not in self.folders.values() else name.with_name(name.name + "-" + branch)
            path.mkdir(parents=True)
            self.git(path, "init", "-q")
            self.git(path, "symbolic-ref", "HEAD", "refs/heads/" + branch)
            for n in range(12):
                (path / f"part-{n}.txt").write_text("".join(f"line {i} of part {n}\n" for i in range(100)))
            self.git(path, "add", ".")
            self.git(path, "commit", "-qm", "Start")
            self.folders[top, branch] = path
        return self.folders[top, branch]

    def fire(self, sid, name, ago=0, **event):
        """Tell the sidebar's hook what Claude Code would tell it, as if it had happened that many seconds ago."""
        pane, pid = self.panes[sid]
        event.update(hook_event_name=name, session_id=sid, cwd=str(self.where[sid]))
        inside = self.tmux("display-message", "-p", "#{socket_path},#{pid},0").strip()
        subprocess.run([sys.executable, "-c", AGO, str(ago), pid, self.program], input=json.dumps(event), text=True, env=dict(self.env, TMUX=inside, TMUX_PANE=pane), check=True, capture_output=True)

    def tab(self, session, name, folder):
        """A new tab with a stand-in for a Claude, or for a shell: a program that only waits."""
        there = session in (self.tmux("list-sessions", "-F", "#{session_name}") or "").split("\n")
        first = ["-f", str(self.conf)] if self.conf and self.tmux("list-sessions") is None else []
        say = "\\n  This is a stand-in, for the demo of the list at the left.\\n\\n"
        make = ["new-window", "-d", "-t", session + ":"] if there else [*first, "new-session", "-d", "-s", session, "-x", "130", "-y", "47"]
        found = self.tmux(*make, "-n", name, "-c", str(folder), "-P", "-F", "#{pane_id} #{pane_pid} #{window_id}", f"printf '{say}'; exec sleep 36000")
        return found.split()

    def live(self, sid):
        return next(self.home.glob(f".local/state/claude-sidebar/*/panes/{self.panes[sid][0]}.json"))

    def has_base(self, sid):
        """Whether it is noted what the files were like at its request: what changes before that does not count."""
        try:
            return json.loads(self.live(sid).read_text()).get("base", {}).get("at")
        except (OSError, ValueError, StopIteration):
            return False

    def work_on(self, folder, files, added, removed):
        """Change this many files, with this many lines added and removed: the last ones are new, as far as none of their lines are taken away."""
        for n in range(files):
            last = n == files - 1
            plus, minus = (added - (files - 1) if last else 1), (removed - (files - 1) if last else 1) if removed else 0
            if removed:
                path = folder / f"part-{n}.txt"
                path.write_text("".join(f"new line {i}\n" for i in range(plus)) + "".join(path.read_text().splitlines(True)[minus:]))
            else:
                (folder / f"new-{n}.txt").write_text("".join(f"new line {i}\n" for i in range(plus)))

    def finish(self, sid, ago, said):
        """It finishes, and leaves for the person what the moment says."""
        for other, (pane, _) in self.panes.items():             # whoever worked in the same folder did that before this one's request
            if other != sid and self.where[other] == self.where[sid]:
                os.utime(self.live(other), (time.time() - 3600,) * 2)
        left = [f"- {one['kind']}: {one['text']}" for one in self.moment["store"]["left"] if one["sid"] == sid]
        self.fire(sid, "Stop", ago, last_assistant_message="\n".join([said, *(["", "For you:"] + left if left else [])]))
        if sid in {one["sid"] for one in self.moment["store"]["work"]}:                # its size is counted a moment later, and until then the others keep still
            until(lambda: self.stored()["work"].get(sid, {}).get("size"))

    def play(self):
        """Do all of it. What the list has to find out itself, such as a tab that was closed, it finds out when it looks."""
        store, usage = self.moment["store"], self.moment["usage"]
        self.choose("for_you", "on")
        (self.home / ".local/bin/claude-statusline").touch()           # what keeps how full a conversation is
        people = [(x, w, a) for x in self.moment["sessions"] for w in x["windows"].values() for a in w["agents"] or [None]]
        here, self.where = None, {}
        for x, w, a in people:
            pane, pid, window = self.tab(x["name"], w["name"], self.folder(a["top"], a["branch"]) if a else self.home)
            if a:
                self.panes[a["sid"]], self.where[a["sid"]] = (pane, pid), self.folder(a["top"], a["branch"])
                self.tmux("select-pane", "-t", pane, "-T", "✳ " + a["title"])
            here = (x["name"], window) if w["here"] else here
            if w["here"]:
                self.tmux("select-window", "-t", window)
        people = [a for _, _, a in people if a]
        gone = {one["sid"]: one for one in store["work"] + store["left"] if one["sid"] not in self.panes}        # their tabs are closed
        for sid, one in gone.items():
            folder = self.folder("/" + one["name"], one["name"])
            pane, pid, _ = self.tab(self.moment["sessions"][0]["name"], one["name"], folder)
            self.panes[sid], self.where[sid] = (pane, pid), folder
            self.tmux("select-pane", "-t", pane, "-T", "✳ " + one.get("title", one["name"]))
            since = self.ago(one.get("since") or one["time"])
            self.fire(sid, "SessionStart", since + 90, source="startup")
            self.fire(sid, "UserPromptSubmit", since + 60, prompt="work on " + one["name"])
        for a in people:
            ago = self.ago(a["since"]) + (0 if a["status"] == "work" else 60)
            self.fire(a["sid"], "SessionStart", ago + 30, source="startup")
            self.fire(a["sid"], "UserPromptSubmit", ago, prompt=a["task"])
        if not until(lambda: all(self.has_base(sid) for sid in self.panes)):
            raise TimeoutError("Git did not say in time what the files were like")
        for one in [one for one in store["work"] if one["sid"] in gone or one["sid"] in self.panes]:
            self.work_on(self.where[one["sid"]], *one["size"])
        for a in people:
            sid, ago, did = a["sid"], self.ago(a["since"]), a["did"]
            if a["steps"]:
                steps = [[text, "completed"] for text in did] + [[a["step"], "in_progress"]]
                steps += [[f"Step {n + 1}", "pending"] for n in range(len(steps), a["steps"][1])]
                self.fire(sid, "PostToolBatch", ago, tool_calls=[{"tool_name": "TodoWrite", "tool_use_id": "steps", "tool_input": {"todos": [{"content": text, "status": state} for text, state in steps]}}])
            tool = {"running tests": ("Bash", {"command": "pytest"}), "editing files": ("Edit", {"file_path": "a-file-with-a-very-long-name.py"}), "reading files": ("Read", {"file_path": "a-file-with-a-very-long-name.py"})}
            if a["doing"]:
                name, given = tool.get(a["doing"]) or ("Bash", {"command": "cat tests/test_refunds.py" if a["work"] == "read" else "python3 make_tests.py", "description": a["doing"]})
                self.fire(sid, "PreToolUse", tool_name=name, tool_input=given, tool_use_id="now")
            if a["status"] == "needs":
                file = a["why"][len("Allow the edit to "):-1]
                name, given = ("AskUserQuestion", {"questions": [{"question": a["why"]}]}) if a["kind"] == "question" else ("Bash", {"command": a["command"]}) if a["command"] else ("Edit", {"file_path": str(self.where[sid] / file)})
                self.fire(sid, "PermissionRequest", ago, tool_name=name, tool_input=given)
            elif a["status"] == "paused":
                goes_on = time.strftime("%I:%M%p", time.localtime(time.time() + a["until"] - self.now)).lstrip("0").lower()
                self.fire(sid, "StopFailure", ago, error="rate_limit", last_assistant_message=f"You've hit your session limit · resets {goes_on}")
                self.tmux("send-keys", "-t", self.panes[sid][0], "-l", f"Continuing automatically at {goes_on}")         # as Claude shows it
            elif a["stored"] in ("done", "idle"):
                self.finish(sid, ago, a["said"] or "Done.")
            if a["context"] is not None:
                self.tmux("set", "-p", "-t", self.panes[sid][0], "@claude_context", f"{sid} {a['context']}")
        for sid, one in gone.items():
            self.finish(sid, self.ago(one.get("since") or one["time"]), "Done.")
        sized = {one["sid"] for one in store["work"]}
        told = {"check": [self.panes[a["sid"]][0] for a in people if a["status"] in ("idle", "turn")] + [self.panes[sid][0] for sid in gone if sid not in sized],
                "away": [self.panes[a["sid"]][0] for a in people if a["away"]], "notes": [one["text"] + (" today" if one["due"] else "") for one in store["notes"]],
                "days": [store["today"], store["yesterday"]], "seen": self.now - self.moment["away"][0] if self.moment.get("away") else 0}
        subprocess.run([sys.executable, "-c", FINISH, self.program], input=json.dumps(told), text=True, env=self.env, check=True, capture_output=True)
        for sid in gone:
            self.tmux("kill-pane", "-t", self.panes[sid][0])
        for name, (used, ends) in usage.items():
            self.tmux("set", "-g", f"@claude_usage_{name}", str(used))
            self.tmux("set", "-g", f"@claude_usage_{name}_until", str(int(time.time()) + (ends - self.now if ends > self.now else -60)))
        self.keep_going()
        return here

    def stored(self):
        """The work, notes and numbers that are kept. There is no file before the first of them."""
        file = next(self.home.glob(".local/state/claude-sidebar/*/for-you.json"), None)
        return json.loads(file.read_text()) if file else {"work": {}}

    def keep_going(self):
        """The stand-ins do nothing, and after ten minutes without a sign the list would say so. This is that sign."""
        for x in self.moment["sessions"]:
            for a in [a for w in x["windows"].values() for a in w["agents"] if a["status"] == "work"]:
                os.utime(self.live(a["sid"]), (time.time() - a["quiet"],) * 2)


def main():
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("moment", nargs="?", default="ordinary", choices=[*MOMENTS, "list"], help=argparse.SUPPRESS)
    ask.add_argument("--seconds", type=float, default=30, metavar="N", help="how long it stays; 0: until you end it")
    ask.add_argument("--set", action="append", default=[], metavar="NAME=VALUE", help="a setting of the sidebar, such as theme=light. As often as you want")
    given = ask.parse_args()
    if given.moment == "list":
        return print("\n".join(MOMENTS))
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit("The demo needs a terminal to show the list in.")
    sys.dont_write_bytecode = True
    for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(s, stop)                          # before the next line, which takes most of the time until the first word is printed
    from run import TMUX, make_home
    ended()
    missing = [name for name, there in (("tmux", TMUX), ("git", shutil.which("git"))) if not there]
    if missing:
        sys.exit("The demo needs " + " and ".join(missing) + ".")
    name = f"sidebar-demo-{os.getpid()}"
    folder = os.path.realpath(tempfile.mkdtemp(prefix=name + "-", dir="/tmp"))         # in /tmp, because the path of a socket has to be short. Its name says which demo it is of
    servers, shown, env = (name, name + "-frame"), None, None

    def tmux(*args, server=servers[0]):
        ended()
        done = subprocess.run([TMUX, "-u", "-L", server, *args], env=env, capture_output=True, text=True, timeout=15)
        return done.stdout if done.returncode == 0 else None
    try:
        env = dict(make_home(folder + "/home"), CLAUDE_SIDEBAR_SERVER=servers[0], CLAUDE_SIDEBAR_OUTER=servers[1], CLAUDE_SIDEBAR_NOTIFY=folder + "/notifications")
        print(f"The {given.moment} moment is being made ready…", flush=True)
        conf = Path(env["HOME"], ".tmux.conf")
        ends = "Esc, then Ctrl-b and q ends it" + (f", or wait {given.seconds:g} seconds" if given.seconds else "")
        with conf.open("a") as f:
            f.write("unbind C-a\nset -g prefix C-b\nbind C-b send-prefix\nbind q kill-server\nset -g status-right ''\nset -g window-status-format ''\nset -g window-status-current-format ''\n"
                    f"set -g status-style bg=#11111b,fg=#a6adc8\nset -g status-left-length 100\nset -g status-left ' A demo with invented work. {ends}'\n")
        stage = Stage(given.moment, env, tmux, conf)

        def settle():
            for one in given.set:
                name, _, value = one.partition("=")
                wrong = stage.choose(name.strip(), value.strip())
                if wrong:
                    sys.exit(wrong)
        settle()                                        # a wrong one is said before anything is played
        here = stage.play()
        settle()                                        # to play the moment, for_you has to be on for a while
        # The terminal that this was started in keeps its own name and colours; the tmux around it, if any, is left out.
        own = {key: os.environ[key] for key in ("TERM", "TERMINFO", "TERMINFO_DIRS", "COLORTERM", "TERM_PROGRAM", "NO_COLOR") if os.environ.get(key)}
        shown = subprocess.Popen([stage.program, "open"], env={**env, **own})
        started, beat = time.monotonic(), time.monotonic()
        client = lambda: (tmux("list-clients", "-F", "#{client_name}") or "").strip()
        if until(lambda: client() or shown.poll() is not None) and here and client():
            tmux("switch-client", "-c", client(), "-t", here[0])
        while shown.poll() is None and not (given.seconds and time.monotonic() - started > given.seconds):
            time.sleep(0.1)
            ended()
            if time.monotonic() - beat > 60:
                stage.keep_going()
                beat = time.monotonic()
    except (Exception, SystemExit):
        if stopping:                                    # Ctrl+C in a terminal goes to the command that was running as well: Git, a hook, the
            sys.exit(1)                                 # installer. That it failed then is no news, and nothing to print
        raise
    finally:
        stop()
        signal.alarm(END_BY_FORCE)                      # a signal that came long ago must not cut short what follows
        stopping.append("last")
        for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            signal.signal(s, signal.SIG_IGN)            # what follows has to be done whole, and the commands that it starts as well
        for server in servers if env else ():           # without it nothing was started yet
            try:
                tmux("kill-server", server=server)
            except subprocess.TimeoutExpired:
                pass
        if shown:
            try:
                shown.wait(5)
            except subprocess.TimeoutExpired:
                shown.kill()
        # A list can end later than its tmux, after 13 seconds at the latest, and the last thing it does is to write when it was last used.
        # Written after the removal, that would make the folder again.
        end = time.monotonic() + 15
        while at_work(folder) and time.monotonic() < end:
            time.sleep(0.1)
        for _ in range(20):                             # a hook's child can still be writing
            shutil.rmtree(folder, ignore_errors=True)
            if not os.path.exists(folder):
                break
            time.sleep(0.1)
    print("The demo is over. Everything that it made is removed.")


if __name__ == "__main__":
    main()
