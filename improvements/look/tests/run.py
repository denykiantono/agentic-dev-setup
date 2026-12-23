#!/usr/bin/env python3
"""Checks for the look: the status line, the colours, the spinner words and the installer. They need Python 3.9 and tmux.

Nothing of yours is touched: everything happens in temporary home folders and on a tmux server of its own.
"""
import json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

LOOK = Path(__file__).resolve().parent.parent
ALL = LOOK.parent
TMUX = shutil.which("tmux") or shutil.which("tmux", path="/opt/homebrew/bin:/usr/local/bin:/opt/local/bin")
RESULTS = []
PALETTE = {"text": "#cdd6f4", "subtext0": "#a6adc8", "overlay1": "#7f849c", "surface2": "#585b70", "surface1": "#45475a", "surface0": "#313244", "base": "#1e1e2e",
           "mantle": "#181825", "blue": "#89b4fa", "mauve": "#cba6f7", "yellow": "#f9e2af", "green": "#a6e3a1", "peach": "#fab387", "red": "#f38ba8"}
# From https://code.claude.com/docs/en/terminal-config.md; clawd_body, the small figure at the start, is not in that list but works.
TOKENS = """claude claudeShimmer clawd_body text inverseText inactive inactiveShimmer subtle suggestion permission permissionShimmer remember success error warning
    warningShimmer merged promptBorder promptBorderShimmer planMode autoAccept bashBorder ide fastMode fastModeShimmer effortUltra diffAdded diffRemoved diffAddedDimmed
    diffRemovedDimmed diffAddedWord diffRemovedWord userMessageBackground userMessageBackgroundHover bashMessageBackgroundColor memoryBackgroundColor selectionBg
    composerSidebarBackground rate_limit_fill rate_limit_empty briefLabelYou briefLabelClaude""".split()


def record(good, label, detail=""):
    RESULTS.append(bool(good))
    print(("ok    " if good else "FAIL  ") + label + ("" if good else "\n      " + str(detail)), flush=True)


def same(label, got, want):
    record(got == want, label, f"got  {got!r}\n      want {want!r}")


def plain(text):
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


def statusline(folder):
    repo = Path(folder, "webshop")
    (repo / ".git").mkdir(parents=True)
    (repo / ".git/HEAD").write_text("ref: refs/heads/fix/discount\n")
    (repo / "src/pages").mkdir(parents=True)
    tree = Path(folder, "webshop-two")
    tree.mkdir()
    (repo / ".git/worktrees/two").mkdir(parents=True)
    (repo / ".git/worktrees/two/HEAD").write_text("0123456789abcdef\n")
    (tree / ".git").write_text(f"gitdir: {repo}/.git/worktrees/two\n")
    bare = Path(folder, "notes")
    bare.mkdir()

    def show(data, columns="", colours=False, zone="UTC"):
        done = subprocess.run([str(LOOK / "claude-statusline")], input=data if isinstance(data, str) else json.dumps(data), capture_output=True, text=True,
                              encoding="utf-8", env={"COLUMNS": str(columns), "TZ": zone, "PATH": "/usr/bin:/bin"})
        if done.returncode or done.stderr:
            return f"error {done.returncode}: {done.stderr}"
        return done.stdout if colours else plain(done.stdout)

    # noon tomorrow is always another day; an hour from now may be as well, so build what is expected in the same way
    soon, later = int(time.time()) + 3600, int(time.time()) + 3 * 86400
    clock = lambda stamp: time.strftime("%H:%M" if time.gmtime(stamp)[:3] == time.gmtime()[:3] else "%a %H:%M", time.gmtime(stamp))
    full = {"model": {"id": "claude-opus-5-6", "display_name": "Opus 5.6"}, "effort": {"level": "xhigh"}, "cwd": str(repo),
            "workspace": {"current_dir": str(repo)}, "context_window": {"used_percentage": 42.4},
            "rate_limits": {"five_hour": {"used_percentage": 23.5, "resets_at": soon}, "seven_day": {"used_percentage": 91, "resets_at": later}}}
    same("a full example shows everything", show(full),
         f"Opus 5.6 xhigh   context ▰▰▰▱▱▱▱▱ 42%   5 hours 24% until {clock(soon)}   week 91% until {clock(later)}   webshop on fix/discount\n")
    same("without usage limits, those parts are left out", show({k: v for k, v in full.items() if k != "rate_limits"}),
         "Opus 5.6 xhigh   context ▰▰▰▱▱▱▱▱ 42%   webshop on fix/discount\n")
    same("without any data it shows nothing", show({}), "")
    same("one limit alone works too", show({"rate_limits": {"seven_day": {"used_percentage": 5}}}), "week 5%\n")
    same("a limit that has started again has no old time", show({"rate_limits": {"five_hour": {"used_percentage": 5, "resets_at": 1000}}}), "5 hours 5%\n")
    same("values that are null or of another kind are left out", show({"model": None, "cwd": 5, "context_window": {"used_percentage": None}, "rate_limits": []}), "")
    same("text that is not JSON is ignored", show("oops"), "")
    same("the branch is found from a folder inside", show({"cwd": str(repo / "src/pages")}), "pages on fix/discount\n")
    same("and in a worktree, also without a branch", show({"cwd": str(tree)}), "webshop-two on 0123456\n")
    same("a folder without Git shows only its name", show({"cwd": str(bare)}), "notes\n")
    record("38;2;243;139;168m91%" in show(full, colours=True) and "38;2;205;214;244m42%" in show(full, colours=True), "a limit that is almost used up is red")
    heat = lambda share: re.search(r"38;2;([0-9;]+)m" + str(share) + "%", show({"context_window": {"used_percentage": share}}, colours=True))[1]
    same("below 70 it is calm, from 70 yellow, from 90 red", [heat(n) for n in (69, 70, 89, 90)], ["205;214;244", "249;226;175", "249;226;175", "243;139;168"])
    widths = {columns: show(full, columns).rstrip("\n") for columns in (200, 120, 110, 100, 80, 60, 50)}
    record(all(text and len(text) <= columns - 4 for columns, text in widths.items()), "it gets shorter in a narrow window", widths)
    record(all("Opus 5.6" in text and "42%" in text for text in widths.values()), "but always says the model and the context", widths)


def colours(folder):
    server = ["-L", "look", "-f", "/dev/null"]
    env = dict(os.environ, TMUX_TMPDIR=folder)
    env.pop("TMUX", None)
    run = lambda *args: subprocess.run([TMUX, *server, *args], env=env, capture_output=True, text=True)
    run("new-session", "-d", "sleep 60")
    done = run("source-file", str(LOOK / "tmux.conf"))
    record(not done.returncode and not done.stderr + done.stdout, "tmux accepts every colour setting", done.stderr + done.stdout)
    record(not re.search(r"^\s*set.*status-right", (LOOK / "tmux.conf").read_text(), re.M), "the right side of the bar, which may save your sessions, is left alone")
    used = set(re.findall("#[0-9a-f]{6}", (LOOK / "tmux.conf").read_text()))
    record(len(used) > 5 and used <= set(PALETTE.values()), "tmux uses only colours from the palette", used - set(PALETTE.values()))
    bar = run("show", "-gv", "status-style").stdout + run("show", "-gwv", "window-status-current-format").stdout
    record("bg=" + PALETTE["base"] in bar and "fg=" + PALETTE["blue"] in bar, "the bar has the background of Ghostty, and blue for where you are", bar)
    run("kill-server")
    lines = [line for line in (LOOK / "ghostty.conf").read_text().splitlines() if line and not line.startswith("#")]
    same("Ghostty gets the theme by its exact name", lines, ["theme = Catppuccin Mocha"])
    theme = json.loads((LOOK / "claude-theme.json").read_text())
    colours = theme["overrides"]
    record(all(re.fullmatch("#[0-9a-f]{6}", value) for value in colours.values()), "every colour of the Claude Code theme is written in a form it knows")
    unknown = {name for name in colours if name not in TOKENS and not re.fullmatch("(red|blue|green|yellow|purple|orange|pink|cyan)_FOR_SUBAGENTS_ONLY"
                                                                                   "|rainbow_(red|orange|yellow|green|blue|indigo|violet)(_shimmer)?", name)}
    record(theme["base"] == "dark" and not unknown, "and every name in it is one that Claude Code knows", unknown)
    want = {"claude": "mauve", "text": "text", "permission": "peach", "success": "green", "error": "red", "warning": "yellow", "merged": "mauve", "ide": "blue"}
    same("its main colours mean the same as in the sidebar", {name: colours[name] for name in want}, {name: PALETTE[colour] for name, colour in want.items()})
    words = (LOOK / "spinner-words.txt").read_text().splitlines()
    record(35 <= len(words) == len(set(words)) <= 45 and all(8 <= len(word) <= 32 and word == word.strip() for word in words), f"{len(words)} different spinner words of a good length", words)


def installer(folder):
    def home(name, files):
        place = Path(folder, name)
        place.mkdir()
        if (Path.home() / ".local/opt").is_dir():               # a tmux unpacked there looks for its files through $HOME
            (place / ".local").mkdir()
            (place / ".local/opt").symlink_to(Path.home() / ".local/opt")
        for path, text in files.items():
            (place / path).parent.mkdir(parents=True, exist_ok=True)
            (place / path).write_text(text)
        env = {**os.environ, "HOME": str(place), "SETUP_SYSTEM": "Linux", "XDG_CONFIG_HOME": ""}
        return place, lambda which, *args: subprocess.run([sys.executable, str(ALL / which / "install.py"), *args], env=env, capture_output=True, text=True)

    def contents(place):
        return {str(f.relative_to(place)): f.read_text(errors="replace") for f in place.rglob("*") if f.is_file() and "backups" not in f.parts and "Caches" not in f.parts}

    mine = {".tmux.conf": "set -g mouse on\nset -g pane-active-border-style \"fg=#89b4fa\"\n\n# Plugins\nset -g @plugin 'tmux-plugins/tpm'\nrun '~/.tmux/plugins/tpm/tpm'\n",
            ".config/ghostty/config.ghostty": "font-size = 14\n",
            ".claude/settings.json": json.dumps({"model": "opus", "theme": "dark", "statusLine": {"type": "command", "command": "echo mine"},
                                                 "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "say done"}]}]}, "voiceEnabled": True}, indent=2) + "\n"}
    place, run = home("both", mine)
    said = run("look", "--dry-run").stdout
    record(contents(place) == mine and "Your own status line" in said and "echo mine" in said, "--dry-run changes nothing, and says what of yours is replaced", said)
    for which in ("claude-sidebar", "look"):
        done = run(which)
        record(done.returncode == 0, f"{which} installs", done.stdout + done.stderr)
    first = contents(place)
    same("next to the sidebar, both say they are up to date", [run(which, "check").returncode for which in ("claude-sidebar", "look", "claude-sidebar")], [0, 0, 0])
    for which in ("claude-sidebar", "look"):
        run(which)
    same("and installing again moves nothing around", contents(place), first)
    now = json.loads(first[".claude/settings.json"])
    same("the theme that the settings name is there", first[".claude/themes/catppuccin-mocha.json"], (LOOK / "claude-theme.json").read_text())
    kept = {f.read_text() for f in place.glob(".local/share/agentic-dev-setup/backups/*/*")}
    record(set(mine.values()) <= kept, "your files are backed up first", kept)
    record(now["spinnerVerbs"]["mode"] == "replace" and now["theme"] == "custom:catppuccin-mocha" and len(now["spinnerVerbs"]["verbs"]) == 40 and now["statusLine"]["command"].endswith("claude-statusline")
           and now["env"] == {"CLAUDE_CODE_TMUX_TRUECOLOR": "1"} and now["model"] == "opus" and now["hooks"]["Stop"][0] == {"hooks": [{"type": "command", "command": "say done"}]}, "your other settings and hooks stay", now)
    record(first[".tmux.conf"].index("<<< look") < first[".tmux.conf"].index("run '~/.tmux"), "the tmux plugin line stays last")
    path = place / ".claude/settings.json"
    old = dict(now, spinnerVerbs={"mode": "replace", "verbs": ["Old"]})
    state = place / ".local/share/agentic-dev-setup/look-replaced.json"
    kept = json.loads(state.read_text())
    state.write_text(json.dumps(dict(kept, ours=dict(kept["ours"], spinnerVerbs=old["spinnerVerbs"]))))
    path.write_text(json.dumps(old, indent=2) + "\n")
    run("look")
    run("look", "uninstall")
    run("claude-sidebar", "uninstall")
    same("after an update and then uninstalling both, your files are exactly as before", contents(place), mine)

    place, run = home("changed", mine)
    run("look")
    path = place / ".claude/settings.json"
    now = json.loads(path.read_text())
    path.write_text(json.dumps(dict(now, theme="light", model="haiku", env=dict(now["env"], MINE="yes")), indent=2) + "\n")
    run("look", "uninstall")
    now = json.loads(path.read_text())
    same("what you changed since then stays when you uninstall", (now["theme"], now["model"], now["env"], now["statusLine"]["command"], "spinnerVerbs" in now),
         ("light", "haiku", {"MINE": "yes"}, "echo mine", False))
    place, run = home("padding", mine)
    run("look")
    path = place / ".claude/settings.json"
    now = json.loads(path.read_text())
    path.write_text(json.dumps(dict(now, statusLine=dict(now["statusLine"], padding=2)), indent=2) + "\n")
    code = run("look", "check").returncode
    run("look")
    same("a padding that you add to the status line stays", (code, json.loads(path.read_text())["statusLine"]["padding"]), (0, 2))
    run("look", "uninstall")
    same("and uninstalling still puts back the status line you had", json.loads(path.read_text())["statusLine"], {"type": "command", "command": "echo mine"})
    place, run = home("empty", {})
    run("look")
    run("look", "uninstall")
    same("in an empty home it leaves nothing behind", contents(place), {})
    place, run = home("broken", dict(mine, **{".claude/settings.json": "{ not json"}))
    done = run("look")
    record(done.returncode and "Nothing was changed" in done.stderr and contents(place)[".tmux.conf"] == mine[".tmux.conf"], "with damaged settings it stops before changing anything", done.stderr)


if __name__ == "__main__":
    for test in (statusline, colours, installer):
        with tempfile.TemporaryDirectory(prefix="look-", dir="/tmp") as folder:
            test(os.path.realpath(folder))
    print(f"\n{sum(RESULTS)} passed, {len(RESULTS) - sum(RESULTS)} failed")
    sys.exit(0 if all(RESULTS) else 1)
