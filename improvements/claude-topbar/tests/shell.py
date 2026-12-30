"""A real GNOME Shell without a window, in a temporary home folder, with made-up Claudes in a tmux of its own.

  python3 shell.py FOLDER    start it, take pictures of it in FOLDER, and stop

run.py uses it for its checks.
"""
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(TOOL.parent / "claude-sidebar/tests"))
from run import TMUX, link_tmux_files, until

UUID = json.loads((TOOL / "extension/metadata.json").read_text())["uuid"]
# Only in this shell: lets the checks look inside it and take pictures.
HELPER = """import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
export default class extends Extension { enable() { global.context.unsafe_mode = true; } disable() {} }"""
EXAMPLE = [("work", "alpha", "export", "Export to CSV", 120, ""), ("needs", "alpha", "alerts", "Alerts for slow requests", 240, "Which folder should the alerts go in?"),
           ("work", "beta", "search", "Faster search", 360, ""), ("done", "beta", "claude", "Board for all jobs", 180, "The board now shows every job with its status."),
           ("turn", "beta", "login", "Login page", 900, "The login page works with a passkey now."), ("work", "gamma", "docs", "Write the guide", 660, ""),
           ("idle", "gamma", "notes", "Tidy the notes", 3600, "")]


class Desktop:
    def __init__(self, folder, size="1920x1080"):
        self.home, self.log = Path(folder, "home"), Path(folder, "shell.log")
        runtime = Path(folder, "run")
        runtime.mkdir(mode=0o700)
        (self.home / ".local/bin").mkdir(parents=True)
        link_tmux_files(self.home)
        (self.home / ".local/bin/tmux").symlink_to(TMUX)
        shutil.copy2(TOOL.parent / "claude-sidebar/claude-sidebar", self.home / ".local/bin/claude-sidebar")
        helper = self.home / ".local/share/gnome-shell/extensions/helper@checks"
        helper.mkdir(parents=True)
        (helper / "extension.js").write_text(HELPER)
        (helper / "metadata.json").write_text(json.dumps({"uuid": "helper@checks", "name": "helper", "description": "for the checks", "shell-version": ["46"]}))
        (self.home / "Desktop").mkdir()
        self.size = size
        self.env = {"HOME": str(self.home), "XDG_RUNTIME_DIR": str(runtime), "TMUX_TMPDIR": folder, "USER": os.environ.get("USER", "test"), "SHELL": "/bin/sh",
                    "LANG": "en_US.UTF-8", "XDG_CURRENT_DESKTOP": "ubuntu:GNOME", "XDG_SESSION_TYPE": "wayland", "SETUP_DESKTOP": "one of its own", "XDG_DATA_DIRS": "/usr/local/share:/usr/share",
                    "GNOME_SHELL_SESSION_MODE": "ubuntu", "PATH": f"{self.home}/.local/bin:/usr/bin:/bin"}
        self.bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.env["DBUS_SESSION_BUS_ADDRESS"] = self.bus.stdout.readline().strip()
        self.shell, self.windows = None, []

    def run(self, *command, check=True):
        done = subprocess.run([str(part) for part in command], env=self.env, capture_output=True, text=True, timeout=60)
        if check and done.returncode:
            raise RuntimeError(f"{command[0]} failed: {done.stdout}{done.stderr}")
        return done.stdout.strip()

    def install(self, *what, check=True):
        return self.run(sys.executable, TOOL / "install.py", *what, check=check)

    def start(self):
        self.run("gsettings", "set", "org.gnome.shell", "enabled-extensions", str(["helper@checks"] + [UUID] * (UUID in self.run("gsettings", "get", "org.gnome.shell", "enabled-extensions"))))
        self.run("gsettings", "set", "org.gnome.shell", "welcome-dialog-last-shown-version", "99")
        self.run("gsettings", "set", "org.gnome.shell", "disabled-extensions", "['ding@rastersoft.com']")      # desktop icons are slow to start
        self.shell = subprocess.Popen(["gnome-shell", "--headless", "--wayland", "--no-x11", "--virtual-monitor", self.size, "--force-animations"],
                                      env=self.env, stdout=self.log.open("w"), stderr=subprocess.STDOUT)
        if not until(lambda: self.js("Main.layoutManager._startingUp") is False, 15):
            raise RuntimeError("GNOME Shell did not start:\n" + self.log.read_text()[-3000:])
        self.js("Main.overview.hide()")
        until(lambda: self.js("Main.overview.visible") is False)

    def js(self, code):
        """Run this inside the shell and give back what it says. The top bar's own object is called bar."""
        code = f"(() => {{ const bar = Main.panel.statusArea['{UUID}']; return {code}; }})()"
        out = self.run("gdbus", "call", "--session", "--dest", "org.gnome.Shell", "--object-path", "/org/gnome/Shell", "--method", "org.gnome.Shell.Eval", code, check=False)
        if not out.startswith("(true, "):
            raise RuntimeError(out or "the shell does not answer")
        text = out[len("(true, "):-1]
        text = text[1:-1].replace("\\" + text[0], text[0]).replace("\\\\", "\\")
        return json.loads(text) if text else None

    def picture(self, path, x, y, width, height):
        self.run("gdbus", "call", "--session", "--dest", "org.gnome.Shell.Screenshot", "--object-path", "/org/gnome/Shell/Screenshot",
                 "--method", "org.gnome.Shell.Screenshot.ScreenshotArea", x, y, width, height, "false", path)

    def window(self, name):
        """Open an empty window with this name, in front of the others."""
        display = next(f.name for f in Path(self.env["XDG_RUNTIME_DIR"]).glob("wayland-*") if f.suffix != ".lock")
        self.windows.append(subprocess.Popen(["/usr/bin/python3", str(HERE / "window.py"), name], env=dict(self.env, WAYLAND_DISPLAY=display, GDK_BACKEND="wayland"),
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        found = f"global.get_window_actors().map(actor => actor.meta_window).find(w => w.get_wm_class() === '{name}')"
        until(lambda: self.js(f"{found} !== undefined"))
        self.js(f"Main.activateWindow({found}) ?? 0")

    def watching(self):
        """The processes that read the list for the bar."""
        found = subprocess.run(["pgrep", "-f", f"{self.home}/.local/bin/claude-sidebar watch"], capture_output=True, text=True)
        return found.stdout.split()

    def errors(self):
        """What the shell complained about, as far as it is about us."""
        lines = self.log.read_text(errors="replace").splitlines()
        return [line for i, line in enumerate(lines) if "claude" in "".join(lines[i:i + 6]).lower() and ("JS ERROR" in line or "CRITICAL" in line or "claude-topbar:" in line)
                and "No such file" not in line]

    # ---- made-up Claudes

    def tmux(self, *args):
        return self.run("tmux", "-u", *args)

    def claudes(self, example=EXAMPLE):
        for state, session, tab, title, ago, say in example:
            new = ["new-window", "-d", "-t", session + ":"] if session in self.sessions() else ["-f", "/dev/null", "new-session", "-d", "-x", "120", "-y", "40", "-s", session]
            pane = self.tmux(*new, "-n", tab, "-P", "-F", "#{pane_id}", "exec sleep 600")
            self.tmux("select-pane", "-t", pane, "-T", "✳ " + title)
            self.set(f"{session}:{tab}", state, say, ago)

    def sessions(self):
        return self.run("tmux", "list-sessions", "-F", "#{session_name}", check=False).split()

    def set(self, tab, state, say="", ago=0):
        since = int(time.time()) - ago
        values = {"why": say if state == "needs" else "", "said": say if state in ("done", "turn") else "", "pid": os.getpid(), "since": since,
                  "seen": since if state == "turn" else "", "state": "done" if state == "turn" else state}
        args = [part for key, value in values.items() for part in ("set", "-p", "-t", tab, "@claude_" + key, str(value), ";")]
        self.tmux(*args[:-1])

    def close(self):
        self.run("tmux", "kill-server", check=False)
        self.run("tmux", "-L", "terminal", "kill-server", check=False)
        for program in (*self.windows, self.shell, self.bus):
            if program:
                program.terminate()
                try:
                    program.wait(10)
                except subprocess.TimeoutExpired:
                    program.kill()


def main(pictures):
    pictures = Path(pictures).resolve()
    pictures.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ctb-", dir="/tmp", ignore_cleanup_errors=True) as folder:
        desk = Desktop(folder)
        try:
            desk.install()
            desk.claudes()
            desk.start()
            until(lambda: "3 working" in desk.js("bar.accessible_name"))
            time.sleep(1)
            desk.picture(pictures / "bar.png", 460, 0, 1000, 40)
            desk.js("bar.menu.open() ?? 0")
            time.sleep(1)
            desk.picture(pictures / "list.png", 460, 0, 1000, 900)
            print(desk.log.read_text()[-3000:])
        finally:
            desk.close()


if __name__ == "__main__":
    main(sys.argv[1])
