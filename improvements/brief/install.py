#!/usr/bin/env python3
"""Install, check or remove the /brief skill for Claude Code, on Linux or macOS.

  install.py             install it, or update it to the version in this repo
  install.py --dry-run   show exactly what would change, and change nothing
  install.py check       say whether it is missing or different
  install.py uninstall   take it out again

It only touches ~/.claude/skills/brief/SKILL.md. A version that differs from the one
here is first copied to ~/.local/share/agentic-dev-setup/backups.
When CLAUDE_CONFIG_DIR names another folder than ~/.claude, the skill goes there, because Claude Code
looks for it there. A small file beside those backups says so, for uninstall.
"""
import difflib, shutil, sys, time
from pathlib import Path

HERE, HOME = Path(__file__).resolve().parent, Path.home()
BACKUPS = HOME / ".local/share/agentic-dev-setup/backups"
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from settings_files import start_skill


def backup_name(path):
    return str(path.relative_to(HOME) if HOME in path.parents else path).strip("/").replace("/", "__")


def short(path):
    return str(path).replace(str(HOME), "~", 1)


def back_up(skill):
    folder = BACKUPS / time.strftime("%Y%m%d-%H%M%S")
    folder.mkdir(parents=True, exist_ok=True)
    return shutil.copy2(skill, folder / backup_name(skill))


def main(args, claude):
    skill = claude / "skills/brief/SKILL.md"
    if args not in ([], ["--dry-run"], ["check"], ["uninstall"]):
        sys.exit(__doc__)
    what = args[0] if args else "install"
    new = (HERE / "SKILL.md").read_text(encoding="utf-8")
    now = skill.read_text(encoding="utf-8") if skill.exists() else None

    if what == "uninstall":
        if now is None:
            print("There is nothing to remove in " + short(claude / "skills") + ".")
            return 0
        if now != new:
            print("Your version was different. Backup: " + short(back_up(skill)))
        skill.unlink()
        if not any(skill.parent.iterdir()):
            skill.parent.rmdir()
        print("Removed: " + short(skill))
        return 0

    if now == new:
        print("The /brief skill is installed and up to date.")
        return 0
    if what == "check":
        print("MISSING  " + short(skill) + (" is not there yet" if now is None else " is different from the version in this repo"))
        return 1
    if now is not None:
        print("note     Your version is different. If you changed it yourself, make the same change in this repo to keep it.")
    if what == "--dry-run":
        print(f"\n{short(skill)}: " + ("new file" if now is None else "change"))
        for line in list(difflib.unified_diff((now or "").splitlines(), new.splitlines(), lineterm="", n=1))[2:] if now else []:
            print("    " + line)
        print("\nNothing was changed.")
        return 0
    if now is not None:
        print("Backup: " + short(back_up(skill)))
    skill.parent.mkdir(parents=True, exist_ok=True)
    skill.write_text(new, encoding="utf-8")
    print("Changed: " + short(skill) + "\n\nTo use it: open a new Claude Code session and type /brief followed by your idea.")
    return 0


if __name__ == "__main__":
    start_skill("brief", main)
