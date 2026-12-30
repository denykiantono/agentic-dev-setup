#!/usr/bin/env python3
"""Checks for the look: the status line, the bar, the colours, the spinner words and the installer. They need Python 3.9, tmux and Git,
and on a Mac also cc, which comes with Apple's developer tools, as Git does.

Nothing of yours is touched: everything happens in temporary home folders and on a tmux server of its own.
One check asks the Ghostty that is installed here whether it accepts our lines (ghostty +validate-config). That opens no window, and it gets
a home folder of its own, so it does not read your settings. Every other check has a stand-in for Ghostty, and all have one for Claude Code.
"""
import importlib.machinery, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

LOOK = Path(__file__).resolve().parent.parent
ALL = LOOK.parent
TMUX = shutil.which("tmux") or shutil.which("tmux", path="/opt/homebrew/bin:/usr/local/bin:/opt/local/bin")
RESULTS = []
os.environ.pop("CLAUDE_CONFIG_DIR", None)        # the folder of your own Claude Code: nothing here is about that one
NOW = int(time.time()) // 60 * 60 + 30              # every time in the checks counts from here, so a minute that ends halfway spoils nothing
PALETTE = {"text": "#cdd6f4", "subtext0": "#a6adc8", "overlay2": "#9399b2", "overlay1": "#7f849c", "surface2": "#585b70", "surface1": "#45475a", "surface0": "#313244", "base": "#1e1e2e",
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


def git_env(folder):
    """Git without the settings of this computer."""
    return {"HOME": folder, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "PATH": os.pathsep.join([os.path.dirname(shutil.which("git")), "/usr/bin", "/bin"])}


def git(folder, where, *args):
    done = subprocess.run(["git", "-C", str(where), "-c", "user.name=Test", "-c", "user.email=test@example.com", *args], env=git_env(folder), capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {done.stderr}")


def new_repo(folder, name, branch, files=0):
    place = Path(folder, name)
    place.mkdir()
    git(folder, place, "init", "-q")
    git(folder, place, "symbolic-ref", "HEAD", "refs/heads/" + branch)
    git(folder, place, "commit", "-q", "--allow-empty", "-m", "start")
    for number in range(files):
        (place / f"file{number}").write_text("new\n")
    return place


def show(data, columns="", colours=False, look=LOOK, **env):
    """What the status line says."""
    env = {"COLUMNS": str(columns), "TZ": "UTC", "PATH": "/usr/bin:/bin", **env}
    done = subprocess.run([str(look / "claude-statusline")], input=data if isinstance(data, str) else json.dumps(data), capture_output=True, text=True, encoding="utf-8", env=env)
    if done.returncode or done.stderr:
        return f"error {done.returncode}: {done.stderr}"
    return done.stdout if colours else plain(done.stdout)


def limits(five=None, five_in=4 * 3600, week=None, week_in=3 * 86400):
    """The limits as Claude Code sends them; the times are from now."""
    return {name: {"used_percentage": used, "resets_at": NOW + away} for name, used, away in (("five_hour", five, five_in), ("seven_day", week, week_in)) if used is not None}


def clock(away, day=False):
    return time.strftime("%a %H:%M" if day else "%H:%M", time.gmtime(NOW + away))


# What the line says in seven cases, at four widths. 12:34 stands for the time.
WIDTHS = {
    "no Git": {
        150: "context ▰▰▰▱▱▱▱▱ 42%   notes   Opus 5.6 xhigh",
        110: "context ▰▰▰▱▱▱▱▱ 42%   notes   Opus 5.6 xhigh",
        80: "context ▰▰▰▱▱▱▱▱ 42%   notes   Opus 5.6 xhigh",
        60: "context ▰▰▰▱▱▱▱▱ 42%   notes   Opus 5.6 xhigh"},
    "three new files": {
        150: "context ▰▰▰▱▱▱▱▱ 42%   webshop on main   3 files not committed   Opus 5.6 xhigh",
        110: "context ▰▰▰▱▱▱▱▱ 42%   webshop on main   3 files not committed   Opus 5.6 xhigh",
        80: "context ▰▰▰▱▱▱▱▱ 42%   webshop on main   3 files not committed   Opus 5.6",
        60: "context 42%   webshop on main   3 files not committed"},
    "a worktree with everything committed": {
        150: "context ▰▰▰▰▰▰▱▱ 71%   webshop-gift on gift-cards   all committed   Opus 5.6 xhigh",
        110: "context ▰▰▰▰▰▰▱▱ 71%   webshop-gift on gift-cards   all committed   Opus 5.6 xhigh",
        80: "context ▰▰▰▰▰▰▱▱ 71%   webshop-gift on gift-cards   all committed   Opus 5.6",
        60: "context 71%   webshop-gift on gift-cards   all committed"},
    "a long branch name": {
        150: "context ▰▰▰▱▱▱▱▱ 42%   webshop-checkout on feature/checkout-discount-codes-and-gift-cards-rework   all committed   Opus 5.6 xhigh",
        110: "context ▰▰▰▱▱▱▱▱ 42%   webshop-checkout on feature/checkout-discount-codes-and-gif…   all committed",
        80: "context 42%   webshop-checkout on feature/checkout-di…   all committed",
        60: "context 42%   webshop-checkout on feature/checkout-di…"},
    "context nearly full": {
        150: "context ▰▰▰▰▰▰▰▰ 96% nearly full   webshop on main   3 files not committed   Opus 5.6 xhigh",
        110: "context ▰▰▰▰▰▰▰▰ 96% nearly full   webshop on main   3 files not committed   Opus 5.6 xhigh",
        80: "context ▰▰▰▰▰▰▰▰ 96% nearly full   webshop on main   3 files not committed",
        60: "context 96%   webshop on main   3 not committed"},
    "a new conversation": {
        150: "webshop on main   3 files not committed   Opus 5.6 xhigh",
        110: "webshop on main   3 files not committed   Opus 5.6 xhigh",
        80: "webshop on main   3 files not committed   Opus 5.6 xhigh",
        60: "webshop on main   3 files not committed   Opus 5.6 xhigh"},
    "outside tmux, with the limits": {
        150: "context ▰▰▰▱▱▱▱▱ 42%   webshop on main   3 files not committed   usage   5 hours 94%, resets 12:34   week 41%   Opus 5.6 xhigh",
        110: "context ▰▰▰▱▱▱▱▱ 42%   webshop on main   3 files not committed   5 hours 94%, resets 12:34   week 41%",
        80: "context 42%   webshop on main   3 not committed   5 hours 94%   week 41%",
        60: "context 42%   webshop on main   5 hours 94%   week 41%"}}


def statusline(folder):
    repo = Path(folder, "shop")                             # only the files of Git that name the branch, so Git itself has no answer here
    (repo / ".git").mkdir(parents=True)
    (repo / ".git/HEAD").write_text("ref: refs/heads/fix/discount\n")
    (repo / "src/pages").mkdir(parents=True)
    tree = Path(folder, "shop-two")
    tree.mkdir()
    (repo / ".git/worktrees/two").mkdir(parents=True)
    (repo / ".git/worktrees/two/HEAD").write_text("0123456789abcdef\n")
    (tree / ".git").write_text(f"gitdir: {repo}/.git/worktrees/two\n")
    bare = Path(folder, "notes")
    bare.mkdir()

    full = {"model": {"id": "claude-opus-5-6", "display_name": "Opus 5.6"}, "effort": {"level": "xhigh"}, "cwd": str(repo),
            "workspace": {"current_dir": str(repo)}, "context_window": {"used_percentage": 42.4}, "rate_limits": limits(23.5, 3600, 91)}
    same("a full example shows everything", show(full),
         f"context ▰▰▰▱▱▱▱▱ 42%   shop on fix/discount   usage   5 hours 24%, resets {clock(3600)}   week 91%, resets {clock(3 * 86400, True)}   Opus 5.6 xhigh\n")
    same("without usage limits, those parts are left out", show({k: v for k, v in full.items() if k != "rate_limits"}),
         "context ▰▰▰▱▱▱▱▱ 42%   shop on fix/discount   Opus 5.6 xhigh\n")
    same("without any data it shows nothing", show({}), "")
    same("one limit alone works too", show({"rate_limits": {"seven_day": {"used_percentage": 5}}}), "usage   week 5%\n")
    same("a limit that has started again since is not shown, because the number is no longer true",
         show({"rate_limits": {"five_hour": {"used_percentage": 95, "resets_at": 1000}, "seven_day": {"used_percentage": 5}}}), "usage   week 5%\n")
    same("the day is named only when it is 20 hours or more away, and the time for the week only from 70%",
         [show({"rate_limits": limits(week=share, week_in=away)}).strip() for share, away in ((69, 90000), (70, 19 * 3600), (70, 21 * 3600))],
         ["usage   week 69%", f"usage   week 70%, resets {clock(19 * 3600)}", f"usage   week 70%, resets {clock(21 * 3600, True)}"])
    same("values that are null or of another kind are left out", show({"model": None, "cwd": 5, "context_window": {"used_percentage": None}, "rate_limits": []}), "")
    same("text that is not JSON is ignored", show("oops"), "")
    same("nor is anything nested far too deep", show("[" * 200000), "")
    same("a new line or a colour code in a folder's name stays out of the line", show({"cwd": "/tmp/two\nlines\x1b[31m"}, colours=True).count("\n"), 1)
    same("and is drawn as a question mark", show({"cwd": "/tmp/two\nlines\x1b[31m"}), "two?lines?[31m\n")
    same("the branch is found from a folder inside", show({"cwd": str(repo / "src/pages")}), "pages on fix/discount\n")
    same("and in a worktree, also without a branch", show({"cwd": str(tree)}), "shop-two on 0123456\n")
    same("a folder without Git shows only its name", show({"cwd": str(bare)}), "notes\n")
    same("the size of the context in a model's name is left out", show({"model": {"display_name": "Opus 5.6 (1M context)"}}), "Opus 5.6\n")
    record("38;2;243;139;168m91%" in show(full, colours=True) and "38;2;205;214;244m42%" in show(full, colours=True), "a limit that is almost used up is red")
    heat = lambda share: re.search(r"38;2;([0-9;]+)m" + str(share) + "%", show({"context_window": {"used_percentage": share}}, colours=True))[1]
    same("below 70 it is calm, from 70 yellow, from 90 red", [heat(n) for n in (69, 70, 89, 90)], ["205;214;244", "249;226;175", "249;226;175", "243;139;168"])
    same("from 90 the context also says so in words", ["nearly full" in show({"context_window": {"used_percentage": n}}) for n in (89, 90)], [False, True])
    calm = set(re.findall(r"38;2;([0-9;]+)m", show(dict(full, rate_limits=limits(5, 3600, 6)), colours=True)))
    same("while nothing fills up there is no colour at all, only shades of the text", calm, {"205;214;244", "147;153;178", "108;112;134"})

    # Git
    shop = new_repo(folder, "webshop", "main", 3)
    git(folder, shop, "worktree", "add", "-q", "-b", "gift-cards", str(Path(folder, "webshop-gift")))
    long = new_repo(folder, "webshop-checkout", "feature/checkout-discount-codes-and-gift-cards-rework")
    env = git_env(folder)
    say = lambda place, **more: show({"cwd": str(place)}, **{**env, **more}).strip()
    same("it counts the files that are not committed", say(shop), "webshop on main   3 files not committed")
    blog = new_repo(folder, "blog", "main", 1)
    same("one file is one file", say(blog), "blog on main   1 file not committed")
    git(folder, blog, "add", "-A")
    git(folder, blog, "commit", "-q", "-m", "one")
    same("everything committed is said too", say(blog), "blog on main   all committed")
    record("\x1b[38;2;147;153;178mall committed" in show({"cwd": str(blog)}, colours=True, **env), "and quietly, in the dim colour")
    git(folder, folder, "clone", "-q", "--bare", str(blog), str(Path(folder, "server")))
    git(folder, blog, "remote", "add", "origin", str(Path(folder, "server")))
    git(folder, blog, "fetch", "-q", "origin")
    git(folder, blog, "branch", "-q", "--set-upstream-to=origin/main")
    pushed = say(blog)
    for number in range(2):
        git(folder, blog, "commit", "-q", "--allow-empty", "-m", "more")
    same("commits that are only on this computer are counted", [pushed, say(blog)], ["blog on main   all committed", "blog on main   all committed, 2 not pushed"])
    (blog / "draft").write_text("x")
    same("files that are not committed come first", say(blog), "blog on main   1 file not committed")
    same("a worktree has a count of its own", say(Path(folder, "webshop-gift")), "webshop-gift on gift-cards   all committed")
    same("outside a Git folder nothing is said about commits", say(bare), "notes")
    slow = Path(folder, "slow")
    slow.mkdir()
    (slow / "git").write_text("#!/bin/sh\nexec sleep 20\n")
    (slow / "git").chmod(0o755)
    start = time.monotonic()
    said = say(shop, PATH=f"{slow}:/usr/bin:/bin")
    took = time.monotonic() - start
    record(said == "webshop on main" and took < 1.5, "when Git is slow the line does not wait for it", f"{said!r} after {took:.2f} s")
    same("and without Git on this computer the branch is still there", say(shop, PATH=str(bare)), "webshop on main")
    before = (shop / ".git/index").stat().st_mtime_ns if (shop / ".git/index").exists() else None
    say(shop)
    same("asking changes nothing in the folder of Git", ((shop / ".git/index").stat().st_mtime_ns if (shop / ".git/index").exists() else None, list(shop.glob(".git/*.lock"))), (before, []))

    # widths
    about = lambda place, share=42, **more: {"model": {"display_name": "Opus 5.6"}, "effort": {"level": "xhigh"}, "cwd": str(place), "context_window": {"used_percentage": share}, **more}
    cases = {"no Git": about(bare), "three new files": about(shop), "a worktree with everything committed": about(Path(folder, "webshop-gift"), 71), "a long branch name": about(long),
             "context nearly full": about(shop, 96), "a new conversation": about(shop, None), "outside tmux, with the limits": about(shop, rate_limits=limits(94, 4500, 41))}
    for name, data in cases.items():
        got = {columns: re.sub(r"\d\d:\d\d", "12:34", show(data, columns, **env).rstrip("\n")) for columns in WIDTHS[name]}
        same(f"at 150, 110, 80 and 60 columns: {name}", got, WIDTHS[name])
    every = {(name, columns): show(data, columns, **env).rstrip("\n") for name, data in cases.items() for columns in range(30, 170, 4)}
    record(all(len(text) <= columns - 4 for (_, columns), text in every.items() if columns >= 50), "it always fits, down to 50 columns", {k: v for k, v in every.items() if len(v) > k[1] - 4})
    record(all(data["context_window"]["used_percentage"] is None or f"context {'▰' if '▰' in every[name, columns] else ''}" in every[name, columns] for name, data in cases.items() for columns in range(30, 170, 4))
           and all("notes" in text or "webshop" in text for text in every.values()), "and always says the context and the folder", every)
    record(not any(re.search(r"\b(ctx|5h|wk)\b", text) for text in every.values()), "in plain words, never in abbreviations", every)


STARTER = """#include <sys/wait.h>
#include <unistd.h>
int main(int count, char **words) {
    int status = 1;
    pid_t child = fork();
    if (child == 0) {
        execv(RUN, words);
        _exit(127);
    }
    if (child > 0)
        waitpid(child, &status, 0);
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
"""


def stand_in(path, run):
    """Build a small program at this path that runs `run` with the words it was given, and stays in front of it under its own name.
    By its source, tmux on a Mac names a program by the file it was loaded from, not by its first word. And by public reports,
    a Mac with Apple's own processor refuses to run a copy of its bash. So the stand-in for Claude is a few lines of C, built with cc.
    None of this could be tried on a Mac when it was written. False when there is no cc or it fails."""
    cc = shutil.which("cc")
    if not cc:
        return False
    source = Path(str(path) + ".c")
    source.write_text(STARTER)
    return subprocess.run([cc, f'-DRUN="{run}"', "-o", str(path), str(source)], capture_output=True).returncode == 0


class Bar:
    """A tmux of its own with our lines in it, on a screen that is itself a tmux, so that the bar can be read as you would see it."""

    def __init__(self, folder, columns=150, base="", session="webshop"):
        self.home = Path(tempfile.mkdtemp(dir=folder))
        (self.home / "bin").mkdir()
        shell, claude = "/bin/bash" if os.path.exists("/bin/bash") else "/bin/sh", self.home / "bin/claude"        # a program that is called claude and does nothing
        if not stand_in(claude, shell):
            shutil.copy(shell, claude)                          # without cc a copy of the shell has to do, which works on Linux
        self.count = self.home / "count"
        (self.home / "conf").write_text(f"set -g status-right '#(echo x >> {self.count}) %a %d %b %H:%M '\nset -g status-interval 1\nset -g base-index 1\n{base}\n" + (LOOK / "tmux.conf").read_text())
        self.env = {**{k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}, "TMUX_TMPDIR": str(self.home), "TZ": "UTC", "TERM": "xterm-256color", "LANG": os.environ.get("LANG") or "en_US.UTF-8"}
        self.session, self.columns = session, columns
        self.said = self("new-session", "-d", "-s", session, "-n", "api", "-x", str(columns), "-y", "12", self.claude())
        self.look = lambda *args: subprocess.run([TMUX, "-u", "-L", "look-screen", "-f", "/dev/null", *args], env=self.env, capture_output=True, text=True, encoding="utf-8").stdout
        self.look("new-session", "-d", "-x", str(columns), "-y", "12", f"env -u TMUX '{TMUX}' -u -L look-bar attach -t {session}")
        self.look("set", "-g", "status", "off", ";", "set", "-as", "terminal-features", ",*:RGB")

    def __call__(self, *args):
        done = subprocess.run([TMUX, "-u", "-L", "look-bar", "-f", str(self.home / "conf"), *args], env=self.env, capture_output=True, text=True, encoding="utf-8")
        return (done.stdout + done.stderr).rstrip("\n")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self("kill-server")
        self.look("kill-server")

    def claude(self, page=""):
        """The command for a stand-in for Claude, with this on its screen."""
        return f"exec '{self.home}/bin/claude' -c 'echo \"{page}\"; while read x; do :; done'"

    def tab(self, name, page="", command=None, **values):
        """A tab behind the others, with what the sidebar would store for its Claude."""
        pane = self("new-window", "-d", "-t", self.session + ":", "-n", name, "-P", "-F", "#{pane_id}", command or self.claude(page))
        self.mark(pane, **values)
        return pane

    def mark(self, pane, **values):
        for name, value in values.items():
            self("set", "-p", "-t", pane, "@claude_" + name, str(value))

    def text(self, colours=False):
        """The bar as it is on the screen now."""
        self("refresh-client", "-S")
        time.sleep(0.25)
        lines = self.look("capture-pane", "-p", *(["-e"] if colours else [])).rstrip("\n").split("\n")
        return lines[-1].strip()

    def shows(self, test, wait=6):
        """Wait until the bar is as it should be, and return it."""
        end = time.monotonic() + wait
        while True:
            text = self.text()
            if test(text) or time.monotonic() > end:
                return text

    def says(self, data, **env):
        """What the status line of the Claude in the first tab says."""
        pane, place = self("display-message", "-p", "-t", self.session + ":1", "#{pane_id} #{socket_path},#{pid},0").split(" ", 1)
        return show(data, **{"PATH": os.pathsep.join([os.path.dirname(TMUX), "/usr/bin", "/bin"]), "HOME": os.environ["HOME"], "TMUX": place, "TMUX_PANE": pane, **env}).strip()


def bar(folder):
    here = {"context_window": {"used_percentage": 42}}
    line = "context ▰▰▰▱▱▱▱▱ 42%"
    told = lambda **more: dict(here, rate_limits=limits(**more))
    date = lambda: time.strftime("%a %d %b", time.gmtime())
    after = lambda text: re.sub(r"\s{2,}", "  ", text.split("api", 1)[1]).strip()       # what is to the right of the only tab
    form = lambda b: b("show-options", "-gv", "status-format[0]")
    PART = "#{T;=/#{status-right-length}:status-right}"

    with Bar(folder) as b:
        same("the bar loads without a complaint", b.said, "")
        text = b.shows(lambda text: date() in text)
        record(re.fullmatch(rf"webshop   1 api {{20,}}{date()} \d\d:\d\d", text), "before any limit is known the bar shows no stray text", text)
        own = form(b)
        record(own.count(PART) == 1, "this tmux has the part for status-right where we look for it", own)
        same("a Claude that knows no limits yet adds nothing you can see", (b.says(here), after(b.text())[:-6]), (line, date()))
        put = form(b)
        same("the limits go into tmux's own line once, in front of status-right, and the rest of it stays as it is", (put.count("@claude_usage_bar"), put.replace("#{T:@claude_usage_bar}", "").replace("#{E:@look_date}", "#{status-right-length}")), (1, own))
        same("the status line leaves the limits to the bar", b.says(told(five=6, week=36)), line)
        want = f"usage  5 hours 6%, resets {clock(4 * 3600)}  week 36%  {date()}"
        text = b.shows(lambda text: "week" in text)
        same("the bar shows them, before your own date and time", after(text)[:-6], want)
        b.says(told(five=94, five_in=600, week=30))
        same("a quiet Claude with the numbers of an earlier period changes nothing", after(b.text())[:-6], want)
        b.says(told(five=3, week=31))
        same("nor does one with a lower number from this period", after(b.text())[:-6], want)
        b.says(told(five=9, five_in=4 * 3600 - 30))
        record("5 hours 9%" in b.text() and "week 36%" in b.text(), "a higher number in the same period is newer", b.text())
        b.says(told(five=1, five_in=5 * 3600))
        record("5 hours 1%, resets " + clock(5 * 3600) in b.text(), "a period that ends later is newer, also with a lower number", b.text())
        everything = lambda: (b("show-options", "-g"), b("show-options", "-gw"), b("show-options", "-s"))
        before = everything()
        for _ in range(2):
            b("source-file", str(b.home / "conf"))
            b.says(told(five=1, five_in=5 * 3600 - 5, week=36))
        strip = lambda found: [re.sub(r"(_until|_time) .*", "", part) for part in found]
        same("loading the lines again, twice, changes nothing more", strip(everything()), strip(before))

        runs = lambda: len(b.count.read_text()) if b.count.exists() else 0
        now = runs()
        record(b.shows(lambda _: runs() > now + 2) and runs() > now + 2, "a command inside status-right keeps running, so your sessions are still saved", runs() - now)
        b.says(told(five=94, five_in=5 * 3600, week=76))
        text = b.shows(lambda text: "94%" in text)
        same("nearly used up: both times are there, and your date makes room but keeps the time", after(text)[:-5], f"5 hours 94%, resets {clock(5 * 3600)}  week 76%, resets {clock(3 * 86400, True)}  ")
        now = runs()
        record(b.shows(lambda _: runs() > now + 2) and runs() > now + 2, "and the command still runs then", runs() - now)
        coloured = b.text(colours=True)
        record(re.search(r"38;2;243;139;168m94%", coloured) and re.search(r"38;2;249;226;175m76%", coloured), "yellow from 70 and red from 90 here too", coloured)
        b("set", "-g", "@claude_usage_5h_until", str(int(time.time()) - 1))
        text = b.shows(lambda text: "5 hours" not in text)
        same("a limit that has started again is not shown until there is a new reading", after(text)[:-5], f"week 76%, resets {clock(3 * 86400, True)}  ")
        b("set", "-g", "@claude_usage_week_until", str(int(time.time()) - 1))
        same("and without any limit the word usage goes too", after(b.shows(lambda text: "week" not in text))[:-6], date())

        b("set", "-g", "@claude_usage_5h_until", "99999999999999999999", ";", "set", "-g", "@claude_usage_week_until", str(NOW + 90 * 86400))
        said = b.says(told(five=6, week=36))
        text = b.shows(lambda text: "week 36%" in text)
        record(said == line and "5 hours 6%" in text and "week 36%" in text, "a stored end that lies impossibly far away does not stick, and breaks nothing", (said, text))
        b("set", "-g", "@claude_usage_5h_until", "1", ";", "set", "-g", "@claude_usage_week_until", "1")

        # when the bar does not show them, the status line does
        kept = f"{line}   usage   5 hours 6%, resets {clock(4 * 3600)}   week 36%"
        same("a limit without a time cannot be shared, so it stays in the status line", b.says(dict(here, rate_limits={"seven_day": {"used_percentage": 5}})), line + "   usage   week 5%")
        b("set", "-g", "status", "off")
        same("with the bar switched off, the status line keeps the limits", b.says(told(five=6, week=36)), kept)
        b("set", "-g", "status", "on", ";", "set", "-gu", "@claude_usage_bar")
        same("and so it does in a tmux without our bar", b.says(told(five=6, week=36)), kept)
        same("or when tmux does not answer", b.says(told(five=6, week=36), TMUX="/nowhere,1,0"), kept)

    # a line for the bar that you made yourself
    mine = "#[align=left] mine #S #{W:#I ,#I }"
    with Bar(folder, base=f"set -g status-format[0] '{mine}'") as b:
        said = b.says(told(five=6, week=36))
        same("a bar that you made yourself is left alone, and the limits stay in the status line", (form(b), said), (mine, kept))
    with Bar(folder, base=f"set -g status-format[0] '#[align=left] mine #S #[align=right]{PART} end'") as b:
        said = [b.says(told(five=6, week=36)) for _ in range(2)]
        text = b.shows(lambda text: "week" in text)
        record(said == [line] * 2 and re.fullmatch(rf"mine webshop +5 hours 6%.*week 36% +{date()}.* end|mine webshop +usage   5 hours 6%.*week 36% +{date()}.* end", text) and form(b).count("@claude_usage_bar") == 1,
               "one with tmux's part for status-right gets the limits in front of it, and keeps the rest", (said, text, form(b)))
    with Bar(folder) as b:
        b("set", "-t", "webshop", "status-format[0]", "only here")
        same("a session with a bar of its own keeps the limits in the status line", (b.says(told(five=6, week=36)), "@claude_usage_bar" in form(b)), (kept, False))


def context(folder):
    """How full the context is, as the status line stores it for the sidebar."""
    loader = importlib.machinery.SourceFileLoader("claude_sidebar", str(ALL / "claude-sidebar/claude-sidebar"))
    sidebar = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    sys.dont_write_bytecode = True
    loader.exec_module(sidebar)
    with Bar(folder) as b:
        kept = lambda: b("display-message", "-p", "-t", "webshop:1", "#{@claude_context}")
        told = lambda share, talk="talk-1": b.says({"session_id": talk, "context_window": {"used_percentage": share}})
        told(80.4)
        same("how full the context is, is kept with the conversation it belongs to", kept(), "talk-1 80")
        b("set", "-g", "status", "off")
        told(81)
        same("also without the bar", kept(), "talk-1 81")
        told(None)
        same("a number that Claude does not know any more is removed", (kept(), "@claude_context" in b("show-options", "-p", "-t", "webshop:1")), ("", False))
        here = os.environ.get("TMUX_TMPDIR")
        try:
            os.environ["TMUX_TMPDIR"], sidebar.SERVER = str(b.home), ["-L", "look-bar"]
            shown = lambda: sidebar.load()["agents"][0]["context"]
            b.mark("webshop:1", state="work", since=100, sid="talk-1", pid=os.getpid())
            told(14)
            same("the sidebar reads it", shown(), 14)
            told(15, "talk-2")
            same("but not the number of another conversation", shown(), None)
        finally:
            os.environ.pop("TMUX_TMPDIR")
            os.environ.update({"TMUX_TMPDIR": here} if here else {})


def waiting(folder):
    ask = "Do you want to proceed?   Esc to cancel"
    cases = {                                                   # what the sidebar stores, and the word in the bar
        "needs": (dict(state="needs", since=100, why="Bash: npm test"), ask, "Needs you"),
        "yes": (dict(state="needs", since=100, why="Bash: npm test"), "Running   esc to interrupt", ""),
        "done": (dict(state="done", since=100), "", "Finished"),
        "again": (dict(state="done", since=200, seen=100, why="1 still running in shell"), "", "Finished"),
        "seen": (dict(state="done", since=100, seen=100), "", ""),
        "stopped": (dict(state="done", since=100, why="you stopped it"), "", ""),
        "busy": (dict(state="work", since=100), "", ""),
        "away": (dict(state="done", since=100, pid=7, away=7), "", ""),
        "awaystopped": (dict(state="needs", since=100, why="stopped: overloaded", pid=7, away=7), "", ""),
        "awayasks": (dict(state="needs", since=100, why="Tea or coffee?", kind="question", pid=7, away=7), ask, "Needs you"),
        "awaybefore": (dict(state="done", since=100, pid=8, away=7), "", "Finished"),
        "idle": (dict(state="idle", since=100), "", "")}
    with Bar(folder, 260) as b:
        for name, (values, page, _) in cases.items():
            b.tab(name, page, **values)
        text = b.shows(lambda text: "Finished" in text)
        got = {name: word.strip() for name, word in re.findall(r"\d ([a-z]+)((?: Needs you| Finished)?)(?=  )", text)}
        same("another tab says Needs you or Finished, in the same cases as the sidebar", got, {"api": "", **{name: word for name, (_, _, word) in cases.items()}})
        coloured = b.text(colours=True)
        record(re.search(r"38;2;250;179;135m ?Needs you", coloured) and re.search(r"38;2;166;227;161m ?Finished", coloured), "in the sidebar's orange and green", coloured)
        blue = re.findall(r"38;2;137;180;250m([^\x1b]*)", coloured)
        same("only the tab you are in is blue", [part.strip() for part in blue], ["1 api"])
        record("48;2;24;24;37" in coloured, "the bar is as dark as the sidebar", coloured)
        b.mark("webshop:1", state="needs", since=100)
        record("1 api   2 needs" in b.text(), "the tab you are in needs no word: you are looking at it", b.text())
    with Bar(folder) as b:
        trap = b.home / "trap"
        b.says({"rate_limits": limits(6, week=36)})
        b("rename-session", "-t", "webshop", f"##(touch {trap})")           # tmux itself makes one # of the two
        text = b.shows(lambda _: trap.exists(), 2)
        record("#(touch" in text and "week 36%" in text and not trap.exists(), "a session whose name looks like a command is only a name: nothing runs", (text, trap.exists()))
    with Bar(folder) as b:
        b.tab("shell", command="exec sleep 600", state="needs", since=100)
        pane = b.tab("split")
        b.mark(b("split-window", "-d", "-t", pane, "-P", "-F", "#{pane_id}", b.claude()), state="needs", since=100)
        text = b.shows(lambda text: "Needs you" in text)
        record("2 shell   3 split Needs you" in text, "a Claude in the other half of a split counts, and one that is gone does not", text)
    source = (ALL / "claude-sidebar/claude-sidebar").read_text()
    record(all(part in source for part in ('STOPPED = "you stopped it"', '"@claude_seen"] == p["@claude_since"]', '"esc to int" in footer and "esc to cancel" not in footer', '("needs", "Needs you", "peach"), ("done", "Finished", "green")')),
           "the sidebar still decides with the same words that the bar looks for")


def tight(folder):
    data = lambda five, week: {"rate_limits": limits(five, week=week)}
    seen = {}
    for columns in (150, 120, 110, 100, 80):
        with Bar(folder, columns, session="webshop-spring-campaign") as b:
            b.tab("checkout-page", state="needs", since=100)
            b.tab("gift-cards")
            for name, (five, week) in (("calm", (6, 36)), ("high", (94, 76))):
                b.says(data(five, week))
                seen[columns, name] = re.sub(r"\d\d:\d\d", "12:34", re.sub(r" {4,}", "    ", b.shows(lambda text: f"{week}%" in text))).replace(time.strftime("%a %d %b", time.gmtime()), "DATE").replace(clock(3 * 86400, True)[:3], "DAY")
            if columns == 80:
                seen[80, "far"] = b("select-window", "-t", "webshop-spring-campaign:3") or b.shows(lambda text: "3 gift-cards" in text)
    same("the bar in a wide and in a tight window: first the date and times go, then the session name is cut, then other tabs keep only their number", {k: v for k, v in seen.items() if k[1] != "far"}, {
        (150, "calm"): "webshop-spring-campaign   1 api   2 checkout-page Needs you   3 gift-cards    usage   5 hours 6%, resets 12:34   week 36%    DATE 12:34",
        (150, "high"): "webshop-spring-campaign   1 api   2 checkout-page Needs you   3 gift-cards    5 hours 94%, resets 12:34   week 76%, resets DAY 12:34   12:34",
        (120, "calm"): "webshop-spring-campaign   1 api   2 checkout-page Needs you   3 gift-cards    5 hours 6%   week 36%   12:34",
        (120, "high"): "webshop-spring…   1 api   2 Needs you   3    5 hours 94%, resets 12:34   week 76%, resets DAY 12:34   12:34",
        (110, "calm"): "webshop-spring…   1 api   2 checkout-page Needs you   3 gift-cards    5 hours 6%   week 36%   12:34",
        (110, "high"): "webshop-spring…   1 api   2 Needs you   3    5 hours 94%, resets 12:34   week 76%   12:34",
        (100, "calm"): "webshop-spring…   1 api   2 Needs you   3    5 hours 6%   week 36%   12:34",
        (100, "high"): "webshop-spring…   1 api   2 Needs you   3    5 hours 94%, resets 12:34   week 76%   12:34",
        (80, "calm"): "webshop-…   1 api   2 Needs you   3    5 hours 6%   week 36%   12:34",
        (80, "high"): "webshop-…   1 api   2 Needs you > 5 hours 94%, resets 12:34   week 76%   12:34"})
    record("3 gift-cards" in seen[80, "far"], "the tab you are in keeps its name, also at 80 columns", seen[80, "far"])
    with Bar(folder, 100, base="set -g status-right '%H:%M on my-computer'") as b:
        b.says(data(94, 76))
        record("on my-computer" in b.shows(lambda text: "76%" in text), "a status-right that does not end with the time is never cut", b.text())


def colours(folder):
    server = ["-L", "look", "-f", "/dev/null"]
    env = dict(os.environ, TMUX_TMPDIR=folder)
    env.pop("TMUX", None)
    run = lambda *args: subprocess.run([TMUX, *server, *args], env=env, capture_output=True, text=True)
    run("new-session", "-d", "sleep 60")
    done = run("source-file", str(LOOK / "tmux.conf"))
    record(not done.returncode and not done.stderr + done.stdout, "tmux accepts every colour setting", done.stderr + done.stdout)
    record(not re.search(r"^\s*set\S*\s+(-\S+\s+)*status-right", (LOOK / "tmux.conf").read_text(), re.M), "the right side of the bar, which may save your sessions, is left alone")
    used = set(re.findall("#[0-9a-f]{6}", (LOOK / "tmux.conf").read_text()))
    record(len(used) > 5 and used <= set(PALETTE.values()), "tmux uses only colours from the palette", used - set(PALETTE.values()))
    bar = run("show", "-gv", "status-style").stdout + run("show", "-gwv", "window-status-current-format").stdout
    record("bg=" + PALETTE["mantle"] in bar and "fg=" + PALETTE["blue"] in bar, "the bar has the background of the sidebar, and blue for where you are", bar)
    run("kill-server")
    lines = [line for line in (LOOK / "ghostty.conf").read_text().splitlines() if line and not line.startswith("#")]
    same("Ghostty gets the theme by its exact name, and the sidebar's colour for the top row of the window", lines, [
        "theme = Catppuccin Mocha", "window-theme = ghostty", "window-titlebar-background = " + PALETTE["mantle"], "window-titlebar-foreground = " + PALETTE["subtext0"], "gtk-toolbar-style = flat",
        "resize-overlay = never", "window-padding-x = 2,12", "window-padding-y = 3", "window-padding-color = extend-always", "app-notifications = no-clipboard-copy,no-config-reload"])
    text = (LOOK / "ghostty.conf").read_text()
    record(re.fullmatch(r"(#[^\n]+\n([a-z-]+ = .+\n)+)+", text) and not re.search(r"= .*#(?![0-9a-f]{6}$)", text, re.M), "with a comment in plain words above them, never behind a value, where Ghostty would read it", text)
    ghostty = shutil.which("ghostty") or shutil.which("ghostty", path="/Applications/Ghostty.app/Contents/MacOS")
    if ghostty:                                             # it only reads the file and says what is wrong; no window
        own = Path(folder, "ghostty-home")
        own.mkdir()
        done = subprocess.run([ghostty, "+validate-config", f"--config-file={LOOK / 'ghostty.conf'}"], env={**os.environ, "HOME": str(own), "XDG_CONFIG_HOME": str(own / ".config")}, capture_output=True, text=True)
        record(not done.returncode and not done.stdout + done.stderr, "and Ghostty itself accepts every line", done.stdout + done.stderr)
    else:
        print("skip  Ghostty is not here to check its lines")
    theme = json.loads((LOOK / "claude-theme.json").read_text())
    colours = theme["overrides"]
    record(all(re.fullmatch("#[0-9a-f]{6}", value) for value in colours.values()), "every colour of the Claude Code theme is written in a form it knows")
    unknown = {name for name in colours if name not in TOKENS and not re.fullmatch("(red|blue|green|yellow|purple|orange|pink|cyan)_FOR_SUBAGENTS_ONLY"
                                                                                   "|rainbow_(red|orange|yellow|green|blue|indigo|violet)(_shimmer)?", name)}
    record(theme["base"] == "dark" and not unknown, "and every name in it is one that Claude Code knows", unknown)
    want = {"claude": "mauve", "text": "text", "permission": "peach", "success": "green", "error": "red", "warning": "yellow", "merged": "mauve", "ide": "blue"}
    same("its main colours mean the same as in the sidebar", {name: colours[name] for name in want}, {name: PALETTE[colour] for name, colour in want.items()})
    light = lambda colour: sum(share * (part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4)
                               for share, part in zip((0.2126, 0.7152, 0.0722), (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))))
    contrast = {name: round((light(colours["text"]) + 0.05) / (light(colours[name]) + 0.05), 1) for name in ("diffAdded", "diffRemoved", "diffAddedWord", "diffRemovedWord")}
    record(all(value >= 4.6 for value in contrast.values()) and contrast["diffAddedWord"] < contrast["diffAdded"] - 1 and contrast["diffRemovedWord"] < contrast["diffRemoved"] - 1,
           "text on a changed word in a diff is easy to read, and the word still stands out from its line", contrast)
    words = (LOOK / "spinner-words.txt").read_text().splitlines()
    record(40 == len(words) == len(set(words)) and all(8 <= len(word) <= 32 and word == word.strip() for word in words), f"{len(words)} different spinner words of a good length", words)


def stand_ins(folder):
    """A folder with stand-ins for Claude Code and Ghostty, first on the PATH of the installers: they ask both for their version, and yours are
    not started for a check."""
    place = Path(folder, "stand-ins")
    place.mkdir(exist_ok=True)
    for name in ("claude", "ghostty", "gh"):
        (place / name).write_text("#!/bin/sh\necho 9.9.9\n")
        (place / name).chmod(0o755)
    return str(place)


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
        env = {**os.environ, "HOME": str(place), "SETUP_SYSTEM": "Linux", "XDG_CONFIG_HOME": "", "PATH": stand_ins(folder) + os.pathsep + os.environ["PATH"]}
        return place, lambda which, *args, **more: subprocess.run([sys.executable, str(ALL / which / "install.py"), *args], env={**env, **more}, capture_output=True, text=True)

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
           and now["statusLine"]["refreshInterval"] == 60 and now["env"] == {"CLAUDE_CODE_TMUX_TRUECOLOR": "1"} and now["model"] == "opus" and now["hooks"]["Stop"][0] == {"hooks": [{"type": "command", "command": "say done"}]}, "your other settings and hooks stay", now)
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
    path.write_text(json.dumps(dict(now, statusLine=dict(now["statusLine"], refreshInterval=10)), indent=2) + "\n")
    code = run("look", "check").returncode
    run("look")
    same("and so does how often you let it refresh", (code, json.loads(path.read_text())["statusLine"]["refreshInterval"]), (0, 10))
    path.write_text(json.dumps(dict(now, statusLine={"type": "command", "command": now["statusLine"]["command"]}), indent=2) + "\n")
    run("look")
    same("an earlier version of ours starts to refresh every minute", json.loads(path.read_text())["statusLine"].get("refreshInterval"), 60)
    run("look", "uninstall")
    same("and uninstalling still puts back the status line you had", json.loads(path.read_text())["statusLine"], {"type": "command", "command": "echo mine"})
    clash = {".config/ghostty/config.ghostty": "window-padding-x = 8\nwindow-theme = ghostty\nfont-size = 14\n", ".tmux.conf": "set -g status-format[0] 'mine'\n"}
    place, run = home("clash", clash)
    notes = [line for line in run("look", "--dry-run").stdout.splitlines() if line.startswith("note")]
    record(any("'window-padding-x = 8'" in line for line in notes) and any("status-format" in line for line in notes) and not any("window-theme" in line for line in notes),
           "a Ghostty setting or a bar of your own that clashes with ours is named first", notes)
    run("look")
    again = [line for line in run("look", "check").stdout.splitlines() if line.startswith("note")]
    same("our own lines are never mistaken for yours", again, notes)
    run("look", "uninstall")
    same("and uninstalling gives those files back as they were", contents(place), clash)
    other = {"claude work/settings.json": '{\n  "theme": "light",\n  "spinnerVerbs": {\n    "mode": "append",\n    "verbs": [\n      "Pondering"\n    ]\n  }\n}\n'}
    place, run = home("elsewhere", {**mine, **other})
    there = {"CLAUDE_CONFIG_DIR": str(place / "claude work")}
    run("look", **there)
    now = contents(place)
    same("with CLAUDE_CONFIG_DIR the theme and the settings go into the folder that it names, and ~/.claude stays as it is",
         (json.loads(now["claude work/settings.json"])["theme"], "claude work/themes/catppuccin-mocha.json" in now, now[".claude/settings.json"], ".claude/themes/catppuccin-mocha.json" in now, run("look", "check", **there).returncode),
         ("custom:catppuccin-mocha", True, mine[".claude/settings.json"], False, 0))
    run("look")
    same("installed both ways, each says that it is up to date", (run("look", "check", **there).returncode, run("look", "check").returncode), (0, 0))
    run("look", "uninstall", **there)
    same("and uninstalling with the variable gives both folders back what they had", contents(place), {**mine, **other})
    (place / "another name").symlink_to(place / ".claude")
    run("look", CLAUDE_CONFIG_DIR=str(place / "another name"))
    run("look", "uninstall")
    same("~/.claude under another name is the same folder: uninstalling without the variable gives back what you had", (place / ".claude/settings.json").read_text(), mine[".claude/settings.json"])
    place, run = home("elsewhere-first", {**mine, **other})
    for name in ("claude work", "claude other"):
        run("look", CLAUDE_CONFIG_DIR=str(place / name))
    said = run("look", "uninstall").stdout
    same("installed with the variable and uninstalled without it, every folder that it named gets back what it had", contents(place), {**mine, **other})
    record("stays there until they close" in said, "and it says what becomes of the note about the context", said)
    place, run = home("shared", mine)
    (place / "claude work").mkdir()
    (place / "claude work/settings.json").symlink_to(place / ".claude/settings.json")
    there = {"CLAUDE_CONFIG_DIR": str(place / "claude work")}
    run("look", **there)
    themes = lambda: [str(f.relative_to(place)) for f in place.rglob("themes/*")]
    before, done = themes(), run("look", "uninstall", **there)
    same("where two folders share their settings through a link, uninstalling puts back what you had, once, and no theme of ours is left",
         (before, done.returncode, (place / ".claude/settings.json").read_text(), themes(), (place / "claude work/settings.json").is_symlink()),
         (["claude work/themes/catppuccin-mocha.json"], 0, mine[".claude/settings.json"], [], True))
    place, run = home("skills", {".claude/skills/mine/SKILL.md": "Mine\n", "claude work/settings.json": "{}\n"})
    skills, before = ("brief", "understand-code", "metrics-review"), contents(place)
    there = {"CLAUDE_CONFIG_DIR": str(place / "claude work")}
    said = [(run(which, what, **there).returncode, contents(place) == before) for which in skills for what in ("--dry-run", "check")]
    same("--dry-run and check of a skill write nothing, also no note of the folder that CLAUDE_CONFIG_DIR names", said, [(0, True), (1, True)] * 3)
    said = [run(which, **there) for which in skills]
    same("the skills go into the folder that CLAUDE_CONFIG_DIR names too, where Claude Code looks for them, and check looks there",
         (sorted(f.parent.name for f in place.glob("claude work/skills/*/SKILL.md")), sorted(f.name for f in (place / ".claude/skills").iterdir()), [run(which, "check", **there).returncode for which in skills], [run(which, "check").returncode for which in skills]),
         (sorted(skills), ["mine"], [0, 0, 0], [1, 1, 1]))
    for which in skills:
        (place / "claude work/skills" / which / "SKILL.md").write_text(f"Changed {which}\n")
    said = [run(which, "uninstall") for which in skills]
    copies = {f.name: f.read_text() for f in place.glob(".local/share/agentic-dev-setup/backups/*/*SKILL.md")}
    same("and uninstalled without the variable they are taken out of that folder, each that you changed with a copy of it",
         (contents(place), [done.returncode for done in said], copies), (before, [0, 0, 0], {f"claude work__skills__{which}__SKILL.md": f"Changed {which}\n" for which in skills}))
    place, run = home("two-names", {"dot/claude/settings.json": other["claude work/settings.json"]})
    (place / "cc").symlink_to(place / "dot/claude")
    run("look", CLAUDE_CONFIG_DIR=str(place / "cc"))
    run("look", "uninstall", CLAUDE_CONFIG_DIR=str(place / "dot/claude"))
    same("a folder that you name in another way when you uninstall is still the same one", contents(place)["dot/claude/settings.json"], other["claude work/settings.json"])
    place, run = home("config-outside", {})
    real = {"tmux/tmux.conf": "set -g mouse on\n", "ghostty/config.ghostty": "font-size = 14\n"}
    for name, text in real.items():
        Path(folder, "real-config", name).parent.mkdir(parents=True)
        Path(folder, "real-config", name).write_text(text)
    run("look", XDG_CONFIG_HOME=folder + "/real-config")
    now = contents(place)
    run("look", "uninstall", XDG_CONFIG_HOME=folder + "/real-config")
    same("in a trial with another home folder, the settings outside it that an inherited variable names stay as they are", (contents(Path(folder, "real-config")), ".tmux.conf" in now, contents(place)), (real, True, {}))
    place, run = home("empty", {})
    run("look")
    run("look", "uninstall")
    same("in an empty home it leaves nothing behind", contents(place), {})
    place, run = home("broken", dict(mine, **{".claude/settings.json": "{ not json"}))
    done = run("look")
    record(done.returncode and "Nothing was changed" in done.stderr and contents(place)[".tmux.conf"] == mine[".tmux.conf"], "with damaged settings it stops before changing anything", done.stderr)


if __name__ == "__main__":
    for test in (statusline, bar, context, waiting, tight, colours, installer):
        with tempfile.TemporaryDirectory(prefix="look-", dir="/tmp") as folder:
            try:
                test(os.path.realpath(folder))
            except Exception as error:          # one group that breaks must not hide the others
                record(False, f"{test.__name__} ran to its end", repr(error))
            finally:                            # every tmux of a group has its socket, the file through which it is reached, in this folder or one below it
                for socket in [*Path(folder).glob("tmux-*/*"), *Path(folder).glob("*/tmux-*/*")]:
                    subprocess.run([TMUX, "-S", str(socket), "kill-server"], capture_output=True)
    print(f"\n{sum(RESULTS)} passed, {len(RESULTS) - sum(RESULTS)} failed")
    sys.exit(0 if all(RESULTS) else 1)
