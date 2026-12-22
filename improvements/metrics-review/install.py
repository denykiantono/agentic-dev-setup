#!/usr/bin/env python3
"""Install, check or remove the /metrics-review skill for Claude Code, on Linux or macOS.

  install.py             install it, or update it to the version in this repo
  install.py --dry-run   show exactly what would change, and change nothing
  install.py check       say whether it is missing or different
  install.py uninstall   take it out again

It only touches the skill's own files in ~/.claude/skills/metrics-review. A file that
differs from the one here is first copied to ~/.local/share/agentic-dev-setup/backups.
"""
import difflib, shutil, subprocess, sys, time
from pathlib import Path

HERE, HOME = Path(__file__).resolve().parent / "skill", Path.home()
SKILL = HOME / ".claude/skills/metrics-review"
BACKUPS = HOME / ".local/share/agentic-dev-setup/backups"


def short(path):
    return str(path).replace(str(HOME), "~", 1)


def back_up(paths):
    folder = BACKUPS / time.strftime("%Y%m%d-%H%M%S")
    folder.mkdir(parents=True, exist_ok=True)
    for path in paths:
        shutil.copy2(path, folder / str(path.relative_to(HOME)).replace("/", "__"))
    print("Backup: " + short(folder))


def tools():
    """The programs the skill needs. gh is only for pull requests on GitHub."""
    for name, why in (("git", "The skill needs it."), ("gh", "Only needed for pull requests on GitHub.")):
        if not shutil.which(name):
            print(f"note     {name} is not installed. {why}")
    if shutil.which("gh") and subprocess.run(["gh", "auth", "status"], capture_output=True).returncode:
        print("note     gh is not logged in. For pull requests on GitHub, run: gh auth login")
    if not shutil.which("docker") and not (shutil.which("go") and shutil.which("promtool")):
        print("note     Install Docker, or both Go and promtool. Without them the skill cannot test what it adds.")


def main(args):
    if args not in ([], ["--dry-run"], ["check"], ["uninstall"]):
        sys.exit(__doc__)
    what = args[0] if args else "install"
    names = sorted(p.relative_to(HERE) for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store")
    missing = [n for n in names if not (SKILL / n).exists()]
    different = [n for n in names if (SKILL / n).exists() and (SKILL / n).read_bytes() != (HERE / n).read_bytes()]

    if what == "uninstall":
        there = [SKILL / n for n in names if n not in missing]
        if not there:
            print("There is nothing to remove.")
            return 0
        if different:
            print("Your version was different.")
            back_up([SKILL / n for n in different])
        for path in there:
            path.unlink()
        shutil.rmtree(SKILL / "__pycache__", ignore_errors=True)  # made by Python, not by you
        for folder in sorted({p for f in there for p in f.parents if p == SKILL or SKILL in p.parents}, reverse=True):
            if not any(folder.iterdir()):
                folder.rmdir()
        print("Removed: " + short(SKILL) + (", except files that are not from this repo" if SKILL.exists() else ""))
        return 0

    if what != "--dry-run":
        tools()
    if not missing and not different:
        print("The /metrics-review skill is installed and up to date.")
        return 0
    if what == "check":
        for n in missing:
            print("MISSING  " + short(SKILL / n) + " is not there yet")
        for n in different:
            print("MISSING  " + short(SKILL / n) + " is different from the version in this repo")
        return 1
    if different:
        print("note     Your version is different. If you changed it yourself, make the same change in this repo to keep it.")
    if what == "--dry-run":
        for n in missing:
            print(f"\n{short(SKILL / n)}: new file")
        for n in different:
            print(f"\n{short(SKILL / n)}: change")
            now, new = ((folder / n).read_text(encoding="utf-8").splitlines() for folder in (SKILL, HERE))
            for line in list(difflib.unified_diff(now, new, lineterm="", n=1))[2:]:
                print("    " + line)
        print("\nNothing was changed.")
        return 0
    if different:
        back_up([SKILL / n for n in different])
    for n in missing + different:
        (SKILL / n).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HERE / n, SKILL / n)
    print("Changed: " + short(SKILL) + "\n\nTo use it: open a new Claude Code session in a repository and type /metrics-review 123.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
