#!/usr/bin/env python3
"""Checks for Claude in the top bar that need no desktop. They start no GNOME Shell and open no window, so they are safe
on every computer and while you work.

  python3 without_desktop.py                run everything, a few seconds
  python3 without_desktop.py words install  run only some groups: syntax, words, logic, install

They need gjs, which comes with GNOME. The logic runs the real extension with stand-ins for GNOME, so it says nothing
about how GNOME itself behaves: run.py does, but that one starts a hidden desktop. Read the README before you run it.
"""
import json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent
UUID = json.loads((TOOL / "extension/metadata.json").read_text(encoding="utf-8"))["uuid"]
# A program without a way to the screen, in case a mistake makes it try.
QUIET = {key: value for key, value in os.environ.items() if key not in ("DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "XAUTHORITY", "TMUX", "TMUX_PANE")}


def script(r, *command):
    """Run a file that prints one line of JSON for each check."""
    done = subprocess.run(list(map(str, command)), capture_output=True, text=True, timeout=120, env=QUIET)
    for line in done.stdout.splitlines():
        r.append(tuple(json.loads(line)))
    r.append(("it ran to the end", not done.returncode and not done.stderr, done.stderr))


def syntax(r, folder):
    node = shutil.which("node")
    for source in sorted([*TOOL.glob("extension/*.js"), *TOOL.glob("tests/*.js")]) if node else []:
        copy = folder / (source.stem + ".mjs")
        shutil.copy(source, copy)
        done = subprocess.run([node, "--check", str(copy)], capture_output=True, text=True, env=QUIET)
        r.append((f"{source.parent.name}/{source.name} can be read", not done.returncode, done.stderr))
    if not node:
        print("note: without node the syntax is only checked by running the files")
    style = (TOOL / "extension/stylesheet.css").read_text(encoding="utf-8")
    code = "".join((TOOL / "extension" / name).read_text(encoding="utf-8") for name in ("extension.js", "words.js"))
    states = ("needs", "done", "turn", "work", "idle")
    used = {name for found in re.findall(r"claude-topbar-[\w${}-]+", code)
            for name in ([found.replace("${state}", state) for state in states] if "${state}" in found else [found])}
    known = set(re.findall(r"\.(claude-topbar-[\w-]+)", style))
    plain = {"claude-topbar-status-idle", "claude-topbar-card-idle"} | {f"claude-topbar-say-{state}" for state in states}      # these look like the text around them
    r.append(("every style that is used exists", used - known <= plain | {"claude-topbar-card"}, str(used - known - plain)))
    r.append(("and every style that exists is used", known <= used, str(known - used)))
    rules = {selector.strip(): dict(re.findall(r"([\w-]+): ([^;]+);", rule)) for selector, rule in re.findall(r"([^{}/*]+)\{([^}]*)\}", style)}
    blue = [selector for selector, rule in rules.items() if "#89b4fa" in rule.values()]
    r.append(("blue is only for where you are", blue == [".claude-topbar-here"], str(blue)))

    def light(colour):
        parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        return sum(k * (c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4) for k, c in zip((.2126, .7152, .0722), parts))
    chosen, statuses = rules[".claude-topbar-tempo:checked"], [rules[f".claude-topbar-status-{state}"]["color"] for state in states if state != "idle"]
    contrast = (light(chosen["color"]) + .05) / (light(chosen["background-color"]) + .05)
    r.append(("the chosen dance is calmer than every status", light(chosen["background-color"]) < min(map(light, statuses)) / 3, str(chosen)))
    r.append(("and easy to read", contrast >= 4.5, f"{contrast:.1f}"))


def words(r, folder):
    script(r, "gjs", "-m", HERE / "words.js", folder)


def logic(r, folder):
    for source in (TOOL / "extension/extension.js", TOOL / "extension/words.js", TOOL / "extension/dancer.js", HERE / "logic.js", HERE / "stand_ins.js"):
        text = source.read_text(encoding="utf-8")
        def stand_in(found):        # import X, {X} or * as X from GNOME becomes import {X} from the stand-ins
            return "import {%s} from './stand_ins.js';" % re.sub(r"\* as |[{}]", "", found[1])
        text = re.sub(r"import (.+?) from '(?:gi://|resource://|cairo)[^']*';", stand_in, text)
        if source.name == "extension.js":
            text = "import {console} from './stand_ins.js';\n" + text
        (folder / source.name).write_text(text, encoding="utf-8")
    left = [f.name for f in folder.glob("*.js") if re.search(r"from '(gi|resource|cairo)", f.read_text(encoding="utf-8"))]
    r.append(("nothing of the real GNOME is used", not left, str(left)))
    if not left:
        script(r, "gjs", "-m", folder / "logic.js")


def install(r, folder):
    """The installer, in a temporary home folder, with stand-ins for gnome-shell and gsettings."""
    home, fake = folder / "home", folder / "bin"
    (home / ".local/bin").mkdir(parents=True)
    fake.mkdir()
    (home / ".local/bin/claude-sidebar").write_text("claude-sidebar watch\n")
    (fake / "gnome-shell").write_text("#!/bin/sh\necho 'GNOME Shell 46.0'\n")
    (fake / "gsettings").write_text(f"""#!{sys.executable}
import sys
from pathlib import Path
with open({str(folder / "asked")!r}, "a") as asked:
    asked.write(sys.argv[1] + " ")
file = Path({str(folder)!r}, sys.argv[3])
if sys.argv[1] == "get":
    print(file.read_text() if file.exists() else "@as []")
else:
    file.write_text(sys.argv[4])
""")
    for program in fake.iterdir():
        program.chmod(0o755)
    env = {"HOME": str(home), "PATH": f"{fake}:/usr/bin:/bin", "SETUP_SYSTEM": "Linux", "SETUP_DESKTOP": "a stand-in", "LANG": "en_US.UTF-8"}
    (folder / "enabled-extensions").write_text("['other@example']")
    on = lambda: (folder / "enabled-extensions").read_text()
    files = lambda: sorted(f.name for f in (home / ".local/share/gnome-shell/extensions" / UUID).glob("*"))

    def run(*what, session="x11"):
        done = subprocess.run([sys.executable, str(TOOL / "install.py"), *what], env=dict(env, XDG_SESSION_TYPE=session), capture_output=True, text=True, timeout=60)
        return done.stdout + done.stderr
    r.append(("--dry-run changes nothing", "Nothing was changed" in run("--dry-run") and not files() and UUID not in on(), ""))
    said = run()
    r.append(("install puts the files there and switches it on", len(files()) == 5 and UUID in on(), said))
    r.append(("it says to log out and in", "To see it: save your work, then log out and in again." in said and "Alt+F2" not in said, said))
    r.append(("check is happy after that", "up to date" in run("check"), ""))
    r.append(("installing twice changes nothing", "Already up to date" in run(), ""))
    env.update(XDG_DATA_HOME=str(folder / "real-data"), XDG_CONFIG_HOME=str(folder / "real-config"))
    outside = [folder / "real-config/claude-topbar/dance", folder / "real-data/gnome-shell/extensions" / UUID / "metadata.json"]
    for path in outside:
        path.parent.mkdir(parents=True)
        path.write_text("yours")
    said = run("check")
    run("uninstall")
    r.append(("in a trial with another home folder, folders outside it that inherited variables name are left alone", "up to date" in said and all(path.exists() and path.read_text() == "yours" for path in outside), said))
    r.append(("uninstall takes everything out", not files() and on() == "['other@example']", str(files()) + on()))
    (folder / "asked").unlink()
    stand_in = env.pop("SETUP_DESKTOP")
    said = [run(*what) for what in ([], ["check"], ["--dry-run"], ["uninstall"])]
    r.append(("in a trial with another home folder it leaves the desktop of your account alone, and says so", not (folder / "asked").exists() and not files() and all("another home folder" in one for one in said), "\n".join(said)))
    env["SETUP_DESKTOP"] = stand_in
    said = run(session="wayland")
    r.append(("with Wayland it says the same", "To see it: save your work, then log out and in again." in said, said))
    told = " ".join((TOOL / name).read_text(encoding="utf-8") for name in ("README.md", "install.py"))
    r.append(("nothing tells you to restart GNOME while you work", "Alt+F2, r" not in told and "type `r`" not in told and "type r" not in told, ""))


GROUPS = {"syntax": syntax, "words": words, "logic": logic, "install": install}

if __name__ == "__main__":
    asked = sys.argv[1:] or list(GROUPS)
    if [name for name in asked if name not in GROUPS]:
        sys.exit(f"{__doc__}\nGroups: {', '.join(GROUPS)}")
    if not shutil.which("gjs"):
        sys.exit("These checks need gjs, which comes with GNOME.")
    total = failed = 0
    for name in asked:
        r = []
        with tempfile.TemporaryDirectory(prefix="ctb-") as folder:
            try:
                GROUPS[name](r, Path(folder))
            except Exception as error:
                r.append((f"the group stopped early: {type(error).__name__}: {error}", False, ""))
        bad = [x for x in r if not x[1]]
        total, failed = total + len(r), failed + len(bad)
        print(f"--- {name}: {len(r) - len(bad)} passed" + (f", {len(bad)} FAILED" if bad else ""))
        print("\n".join(f"  {'ok  ' if ok else 'FAIL'} {what}" + ("" if ok else f"\n         {more}") for what, ok, more in r), flush=True)
    print(f"\n{total - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
