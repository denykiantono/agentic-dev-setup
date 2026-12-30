#!/usr/bin/env python3
"""Install, check or remove Claude in the top bar. It is for GNOME, so on a Mac or another desktop it does nothing.

  install.py             install it, or update it to the version in this repo
  install.py --dry-run   show exactly what would change, and change nothing
  install.py check       say what is missing or out of date
  install.py uninstall   take it out again

It puts its files in ~/.local/share/gnome-shell/extensions and switches the extension on.
Every file it replaces is first copied to ~/.local/share/agentic-dev-setup/backups.
"""
import ast, json, os, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
from settings_files import BIN, HOME, MAC, Problem, config_folder, folder_named, read, run, trial, version

UUID = json.loads(read(HERE / "extension/metadata.json"))["uuid"]
TESTED = json.loads(read(HERE / "extension/metadata.json"))["shell-version"]
FOLDER = folder_named("XDG_DATA_HOME", HOME / ".local/share") / "gnome-shell/extensions" / UUID
CHOICE = config_folder() / "claude-topbar/dance"
FILES = ("metadata.json", "extension.js", "dancer.js", "words.js", "stylesheet.css")
RESTART = "To see it: save your work, then log out and in again."


def needs():
    sidebar = BIN / "claude-sidebar"
    if "claude-sidebar watch" not in (read(sidebar) or ""):
        yield True, "claude-sidebar is missing or too old. Run: ./install claude-sidebar"
    gnome = version("gnome-shell", "--version")
    if gnome and str(gnome[0]) not in TESTED:
        yield True, f"GNOME {gnome[0]} has not been tested, and GNOME only loads extensions made for its version. Try it, then add it to metadata.json."


def plan(install):
    # What you chose in the list is only removed, never written.
    return [(FOLDER / name, read(HERE / "extension" / name) if install else None) for name in FILES] + ([] if install else [(CHOICE, None)])


def setting(key, value=None):
    """Read or write one of GNOME's lists of extensions."""
    command = ["gsettings", "get" if value is None else "set", "org.gnome.shell", key] + ([] if value is None else [str(value)])
    done = subprocess.run(command, capture_output=True, text=True, timeout=20)
    if done.returncode:
        raise Problem("GNOME's settings could not be reached: " + done.stderr.strip())
    return ast.literal_eval(done.stdout.strip().replace("@as ", "")) if value is None else None


def is_on():
    return UUID in setting("enabled-extensions") and UUID not in setting("disabled-extensions")


def switch(on):
    """Switch it on or off, and leave your other extensions as they are."""
    for key, wanted in (("enabled-extensions", on), ("disabled-extensions", False)):
        now = setting(key)
        after = [name for name in now if name != UUID] + [UUID] * wanted
        if after != now and (UUID in now) != wanted:
            setting(key, after)


def main(args):
    if MAC or not shutil.which("gnome-shell"):
        print("This one is only for GNOME, so there is nothing to do on this computer.")
        return 0
    if trial() and not os.environ.get("SETUP_DESKTOP"):         # SETUP_DESKTOP is for the tests, which bring a desktop of their own
        print("HOME names another home folder than the one of your account. GNOME keeps one list of extensions for the account, so a trial would change your real desktop. Nothing is done here.")
        return 0
    what, before = args[0] if args else "install", is_on()
    if what == "uninstall":
        switch(False)
    done = run(args, __doc__, "The top bar", plan, needs, lambda: [], [], RESTART, "Removed. Its place in the bar is empty right away.")
    if what == "uninstall" and FOLDER.is_dir() and not any(FOLDER.iterdir()):
        FOLDER.rmdir()
    if what == "check" and not before:
        print("MISSING  the extension is not switched on")
        return 1
    if what == "--dry-run" and not before:
        print("The extension would also be switched on.")
    if what == "install" and not done and not before:
        switch(True)
        print("The extension is switched on.")
    return done


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as problem:
        sys.exit(f"{problem}\nNothing was changed.")
