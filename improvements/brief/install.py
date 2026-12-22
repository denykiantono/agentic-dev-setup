#!/usr/bin/env python3
"""Install, check or remove the /brief skill for Claude Code, on Linux or macOS.

  install.py             install it, or update it to the version in this repo
  install.py --dry-run   show exactly what would change, and change nothing
  install.py check       say whether it is missing or different
  install.py uninstall   take it out again

It only touches ~/.claude/skills/brief/SKILL.md. A version that differs from the one
here is first copied to ~/.local/share/agentic-dev-setup/backups.
"""
import difflib, shutil, sys, time
from pathlib import Path

HERE, HOME = Path(__file__).resolve().parent, Path.home()
SKILL = HOME / ".claude/skills/brief/SKILL.md"
BACKUPS = HOME / ".local/share/agentic-dev-setup/backups"


def short(path):
    return str(path).replace(str(HOME), "~", 1)


def back_up():
    folder = BACKUPS / time.strftime("%Y%m%d-%H%M%S")
    folder.mkdir(parents=True, exist_ok=True)
    return shutil.copy2(SKILL, folder / str(SKILL.relative_to(HOME)).replace("/", "__"))


def main(args):
    if args not in ([], ["--dry-run"], ["check"], ["uninstall"]):
        sys.exit(__doc__)
    what = args[0] if args else "install"
    new = (HERE / "SKILL.md").read_text(encoding="utf-8")
    now = SKILL.read_text(encoding="utf-8") if SKILL.exists() else None

    if what == "uninstall":
        if now is None:
            print("There is nothing to remove.")
            return 0
        if now != new:
            print("Your version was different. Backup: " + short(back_up()))
        SKILL.unlink()
        if not any(SKILL.parent.iterdir()):
            SKILL.parent.rmdir()
        print("Removed: " + short(SKILL))
        return 0

    if now == new:
        print("The /brief skill is installed and up to date.")
        return 0
    if what == "check":
        print("MISSING  " + short(SKILL) + (" is not there yet" if now is None else " is different from the version in this repo"))
        return 1
    if now is not None:
        print("note     Your version is different. If you changed it yourself, make the same change in this repo to keep it.")
    if what == "--dry-run":
        print(f"\n{short(SKILL)}: " + ("new file" if now is None else "change"))
        for line in list(difflib.unified_diff((now or "").splitlines(), new.splitlines(), lineterm="", n=1))[2:] if now else []:
            print("    " + line)
        print("\nNothing was changed.")
        return 0
    if now is not None:
        print("Backup: " + short(back_up()))
    SKILL.parent.mkdir(parents=True, exist_ok=True)
    SKILL.write_text(new, encoding="utf-8")
    print("Changed: " + short(SKILL) + "\n\nTo use it: open a new Claude Code session and type /brief followed by your idea.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
