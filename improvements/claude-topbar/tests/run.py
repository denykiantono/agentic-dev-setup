#!/usr/bin/env python3
"""Checks for Claude in the top bar in a real GNOME Shell. THIS STARTS HIDDEN DESKTOPS.

A hidden desktop uses the graphics hardware, and on a laptop with an NVIDIA chip that can crash the desktop you see.
Save your work first, or run without_desktop.py instead: that is safe everywhere.

  python3 run.py            run everything
  python3 run.py bar list   run only these groups

They need GNOME Shell 46 and tmux, so they only run on Linux. None of your files are touched: it all happens in a
temporary home folder, with made-up Claudes and a stand-in for Ghostty.
"""
import json, os, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
from shell import EXAMPLE, UUID, Desktop, until


class Results(list):
    def record(self, ok, name, more=""):
        try:
            more = "" if ok else more() if callable(more) else more
        except Exception as error:
            more = error
        self.append((bool(ok), name, more))

    def check(self, name, test, more="", wait=5):
        self.record(until(test, wait), name, more)

    def same(self, name, got, wanted):
        self.record(got == wanted, name, f"{got!r} is not {wanted!r}")


def words(r, desk, folder):
    done = subprocess.run(["gjs", "-m", str(HERE / "words.js"), folder], capture_output=True, text=True)
    for line in done.stdout.splitlines():
        name, ok, more = json.loads(line)
        r.record(ok, name, more)
    r.record(not done.returncode and not done.stderr, "it ran to the end", done.stderr)


def install(r, desk, folder):
    on = lambda: UUID in desk.run("gsettings", "get", "org.gnome.shell", "enabled-extensions")
    files = lambda: sorted(str(f.relative_to(desk.home)) for f in (desk.home / ".local/share/gnome-shell/extensions" / UUID).glob("*"))
    desk.run("gsettings", "set", "org.gnome.shell", "enabled-extensions", "['other@example']")
    r.record("Nothing was changed" in desk.install("--dry-run") and not files() and not on(), "--dry-run changes nothing")
    r.record("not completely installed" in desk.install("check", check=False), "check says that it is missing")
    desk.install()
    r.record(len(files()) == 5 and on(), "install puts the files there and switches it on", str(files()))
    r.record("up to date" in desk.install("check"), "check is happy after that")
    r.record("Already up to date" in desk.install(), "installing twice changes nothing")
    (desk.home / ".config/claude-topbar").mkdir(parents=True)
    (desk.home / ".config/claude-topbar/dance").write_text("calm\n")
    desk.install("uninstall")
    r.record(not files() and not (desk.home / ".config/claude-topbar/dance").exists(), "uninstall takes everything out", str(files()))
    r.same("and leaves your other extensions on", desk.run("gsettings", "get", "org.gnome.shell", "enabled-extensions"), "['other@example']")
    (desk.home / ".local/bin/claude-sidebar").write_text("old")
    r.record("too old" in desk.install(check=False) and not files(), "with an old claude-sidebar it stops first")


def bar(r, desk, folder):
    desk.install()
    desk.claudes()
    desk.start()
    text = lambda: desk.js("bar.accessible_name")
    r.check("it shows who needs you, who works and who finished", lambda: text() == "Claude: Needs you: alerts, 3 working, Finished: Board for all jobs, Your turn: 1", text)
    r.record(desk.js("bar.container.get_parent() === Main.panel._centerBox && bar.container.get_previous_sibling() === Main.panel.statusArea.dateMenu.container"), "right next to the clock")
    crowd = "bar._bar.get_children().map(group => group.get_first_child().get_n_children())"
    r.same("one character for each Claude", desk.js(crowd), [1, 3, 1, 0])
    r.record(desk.js("bar._stage._leaving") > 0 and not desk.js("bar._stage.still"), "it is told when you leave, and you are there now")
    r.same("nobody celebrates what finished before", desk.js("bar._stage._finished.size"), 0)
    desk.set("alpha:export", "done", "Exported.")
    r.check("one that finishes now does", lambda: "2 finished" in text() and desk.js("bar._stage._finished.size") == 1, text)

    beat = lambda: desk.js("[bar._stage.beat, bar._stage.time]")
    def tempo():
        (one, start), _, (two, end) = beat(), time.sleep(1.5), beat()
        return (two - one) / (end - start)
    r.record(1.7 < tempo() < 2.1, "it starts with the lively dance")
    choice = desk.home / ".config/claude-topbar/dance"
    desk.js("bar.tempo.calm.emit('clicked', 1) ?? 0")
    calm = tempo()
    r.record(.9 < calm < 1.2, "a click on Calm slows it down", calm)
    r.record(choice.read_text() == "calm\n" and desk.js("[bar.tempo.calm.checked, bar.tempo.lively.checked]") == [True, False], "and the choice is saved and marked")

    runs = lambda: desk.js("bar._stage._timer") > 0
    animations = lambda on: desk.run("gsettings", "set", "org.gnome.desktop.interface", "enable-animations", on)
    r.check("it moves while somebody works", runs)
    animations("false")
    r.check("with animations switched off in GNOME they stand still", lambda: not runs() and "2 working" in text(), text)
    animations("true")
    r.check("and they move when you switch them on again", runs)
    for tab in ("alpha:export", "beta:claude", "beta:search", "gamma:docs", "alpha:alerts"):
        desk.set(tab, "turn", "Done.", 60)
    r.check("nothing runs when nobody moves", lambda: not runs() and "Your turn" in text(), text)
    desk.set("beta:search", "work")
    r.check("and it dances again after that", lambda: "1 working" in text() and runs(), text)

    desk.js("Main.extensionManager.disableExtension('%s') ?? 0" % UUID)
    r.check("switched off, it is gone and leaves nothing running", lambda: desk.js("bar === undefined || bar === null") and not desk.watching(), lambda: str(desk.watching()))
    desk.js("Main.extensionManager.enableExtension('%s') ?? 0" % UUID)
    r.check("switched on again, it remembers the calm dance", lambda: "1 working" in text() and desk.js("bar._stage.dance") == "calm")
    r.same("without errors", desk.errors(), [])


def list_(r, desk, folder):
    desk.install()
    desk.claudes()
    desk.start()
    r.check("the list is there", lambda: "3 working" in desk.js("bar.accessible_name"))
    names = lambda: desk.js("bar._cards.get_children().map(card => card.accessible_name)")
    desk.js("bar.menu.open() ?? 0")
    r.same("the open list has everybody, most urgent first", names(), ["Needs you: Alerts for slow requests", "Finished: Board for all jobs", "Your turn: Login page",
           "Working: Export to CSV", "Working: Faster search", "Working: Write the guide", "Idle: Tidy the notes"])
    # Whether the last line of each card ends above the bottom of its card.
    inside = "bar._cards.get_children().filter(card => card.style_class.includes('card')).map(card => { const foot = card.get_last_child().get_last_child(); " \
             "return foot.get_transformed_position()[1] + foot.height <= card.get_transformed_position()[1] + card.height; })"
    desk.set("beta:search", "done", "A long answer that needs a few lines in the list. " * 5)
    r.check("the last line of every card is inside its card", lambda: any("Finished: Faster search" in name for name in names()) and all(desk.js(inside)), lambda: str(desk.js(inside)))
    desk.set("beta:search", "work")
    desk.set("alpha:alerts", "work")
    r.check("it follows changes while it is open", lambda: "Working: Alerts for slow requests" in names(), lambda: str(names()))

    desk.js("bar.menu.close() ?? 0")            # an open list holds the keyboard
    desk.window("com.mitchellh.ghostty")
    desk.window("org.example.Browser")
    front = lambda: desk.js("global.display.focus_window?.get_wm_class() ?? ''")
    r.check("another app is in front", lambda: front() == "org.example.Browser", front)
    desk.run("tmux", "-L", "terminal", "-f", "/dev/null", "new-session", "-d", "env -u TMUX -u TMUX_PANE tmux attach -t gamma")
    at = lambda: desk.tmux("list-clients", "-F", "#{session_name}:#{window_name}")
    until(lambda: at().startswith("gamma"))
    desk.js("bar.menu.open() ?? 0")
    desk.js("bar._cards.get_children().find(card => card.accessible_name.includes('Login page')).activate(null) ?? 0")
    r.check("a click goes to that Claude", lambda: at() == "beta:login", at)
    r.check("and brings Ghostty to the front", lambda: front() == "com.mitchellh.ghostty", front)
    r.record(desk.js("bar.menu.isOpen") is False, "and closes the list")
    desk.js("bar._open('%999') ?? 0")
    r.check("a Claude that is gone is said in a notification", lambda: "That Claude could not be opened" in desk.js("Main.messageTray.getSources().flatMap(source => source.notifications).map(it => it.title)"))
    desk.js("bar.menu.open() ?? 0")
    r.check("where you are says here", lambda: desk.js("bar._claudes.filter(c => c.here).map(c => c.window)") == ["login"])

    desk.claudes([("work", "delta", f"tab{i}", f"Task number {i}", 60, "") for i in range(20)])
    r.check("a long list stays on the screen", lambda: len(names()) == 27 and desk.js("bar.menu.actor.height") < 1080 - 32, lambda: str(desk.js("bar.menu.actor.height")))
    r.same("and the bar shows five of them at most", desk.js("bar._bar.get_children().map(group => group.get_first_child().get_n_children())"), [5, 1, 0])

    before = desk.watching()
    os.utime(desk.home / ".local/bin/claude-sidebar")
    r.check("after an update of claude-sidebar it starts the new one", lambda: desk.watching() and desk.watching() != before)
    desk.tmux("kill-server")
    r.check("without tmux it says so", lambda: desk.js("bar.accessible_name") == "Claude: No Claude open")
    r.same("all that without errors", desk.errors(), [])
    (desk.home / ".local/bin/claude-sidebar").write_text("#!/bin/sh\necho 'claude-sidebar: how to use it'\n")
    r.check("with a claude-sidebar that is too old it says that", lambda: "too old" in desk.js("bar.accessible_name"), wait=35)
    (desk.home / ".local/bin/claude-sidebar").unlink()
    r.check("and without claude-sidebar too", lambda: "not installed" in desk.js("bar.accessible_name"), wait=35)


GROUPS = {"words": words, "install": install, "bar": bar, "list": list_}


def run_group(name):
    r = Results()
    with tempfile.TemporaryDirectory(prefix="ctb-", dir="/tmp", ignore_cleanup_errors=True) as folder:
        desk = Desktop(folder)
        try:
            GROUPS[name](r, desk, folder)
        except Exception as error:
            r.record(False, f"the group stopped early: {type(error).__name__}: {error}", "\n".join(desk.errors()) if desk.log.exists() else "")
        finally:
            desk.close()
    failed = [x for x in r if not x[0]]
    print("\n".join([f"--- {name}: {len(r) - len(failed)} passed" + (f", {len(failed)} FAILED" if failed else "")] +
                    [f"  {'ok  ' if ok else 'FAIL'} {what}" + ("" if ok else f"\n         {more}") for ok, what, more in r]), flush=True)
    return len(r) - len(failed), len(failed)


if __name__ == "__main__":
    asked = sys.argv[1:] or list(GROUPS)
    if [name for name in asked if name not in GROUPS]:
        sys.exit(f"{__doc__}\nGroups: {', '.join(GROUPS)}")
    os.environ.pop("TMUX", None)
    with ThreadPoolExecutor(len(asked)) as pool:
        passed, failed = map(sum, zip(*pool.map(run_group, asked)))
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
