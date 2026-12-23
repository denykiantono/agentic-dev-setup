#!/usr/bin/env python3
"""Make one offline HTML page that teaches a change, an area of a codebase or a whole project.

  page.py start --repo PATH --pr N|URL            a pull request
  page.py start --repo PATH --commit SHA          one commit or merge, against its first parent
  page.py start --repo PATH --branch NAME [--base main]
  page.py start --repo PATH --diff HEAD~10..HEAD  the last 10 commits, or any two points
  page.py start --repo PATH --area "How login works" --files 'app/Auth/*' routes/web.php [--at REF]
  page.py start --repo PATH --project [--at REF]  the whole codebase
      Creates a work folder (default: ~/code-pages/<repo>/<name>/) with the facts and an empty page.json.
      Prints the size, and whether a page is worth it. The repository itself is only read.
      --notes FILE ... adds files from outside the repository, such as a brief, as sources for reasons.

  page.py build FOLDER [--draft | --checked]
      Checks page.json, copies the code from Git and writes FOLDER/page.html.
      Prints every problem at once and writes nothing until all are fixed.
      --draft: a second agent is still checking it. --checked: it has. The page says which.

Needs Python 3.9 or later and git. Pull requests also need the GitHub CLI (gh), logged in.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import html
from html.parser import HTMLParser
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote as url_quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import code_view  # noqa: E402
import map_view  # noqa: E402

ASSETS = Path(__file__).resolve().parent.parent / "assets"
WORDS_PER_MINUTE = 200
SECONDS_PER_CODE_LINE = 2
CORE_MINUTES = 7, 9   # the page itself: the aim, and the limit
MORE_MINUTES = 2      # added for each further purpose that has its own chapter
CODE_MINUTES = 5, 8   # the code beside the steps, which is optional
SMALL, LARGE = 100, 800  # changed lines of program code: below, answer in the chat; above, sort into parts first
EMPTY = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # Git's empty tree
REF = re.compile(r"^(old:)?([^:|\n]+):(\d+)(?:-(\d+))?$")  # a path may hold spaces and brackets, such as app/[id]/page.tsx
ABSOLUTE = re.compile(r"(?<!-)\b(always|never|only|every\w*|any\w*|all|none|no one|nobody|nothing|nowhere|each|must|cannot|impossible)\b(?!-)", re.I)
INLINE_REF = re.compile(r"\[\[([^:|`\n]+(?:(?<=old):[^:|`\n]+)?:\d+(?:-\d+)?)(?:\|(.+?))?\]\](?!\])")


# ---------------------------------------------------------------- git and gh


def run(*args, cwd=None, check=True):
    done = subprocess.run(args, cwd=cwd, capture_output=True)
    if check and done.returncode:
        sys.exit(f"{' '.join(a for a in args if a != '-c' and '=' not in a)[:120]} failed: {done.stderr.decode(errors='replace').strip()[:500]}")
    return done.stdout.decode("utf-8", errors="replace") if done.returncode == 0 else ""


class Measure(HTMLParser):
    """Counts what a reader sees: words, and lines of code. Pop-ups and folded lists of files are optional."""

    def __init__(self, page):
        super().__init__()
        self.words = self.lines = self.hidden = 0
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        kinds = (dict(attrs).get("class") or "").split()
        if tag in ("br", "input", "path", "rect"):
            return
        if self.hidden:
            self.hidden += 1
        elif {"row", "map-list", "folded", "look"} & set(kinds):
            self.lines += "row" in kinds
            self.hidden = 1

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        if self.hidden and tag not in ("br", "input", "path", "rect"):
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.words += len(data.split())


def sort_of(path):
    """program, tests, generated or other. A rough guess from the name, only used to judge the size."""
    name = path.rsplit("/", 1)[-1].lower()
    if re.search(r"(^|/)(vendor|node_modules|dist)/|\.min\.|\.lock$|-lock\.|\.snap$|\.pb\.go$|_generated\.|^go\.sum$", path.lower()) or name in ("go.sum", "pnpm-lock.yaml"):
        return "generated"
    if re.search(r"(^|/)(tests?|specs?|__tests__|testdata|fixtures)/|[._-](test|spec)\.|(^|/)test_|Tests?\.\w+$", path):
        return "tests"
    if name.startswith(".") or name in ("license", "licence", "readme", "changelog", "notice", "authors", "copying") or re.search(
            r"\.(md|mdx|txt|rst|adoc|json|jsonl|ya?ml|toml|ini|conf|cfg|properties|example|sample|env|log|ipynb|map|csv|tsv|xml|lock|svg|png|jpe?g|gif|webp|ico|pdf|mp4|webm|woff2?|ttf|zip|gz|po|pot)$", name):
        return "other"
    return "program"


def stop(text):
    """The parts of a risk end with a full stop."""
    text = str(text or "").strip()
    return text if not text or text[-1] in ".:!" else text + "."


def matches(path, pattern):
    """fnmatch, but [ ] are ordinary letters: many frameworks use them in the names of files."""
    return path == pattern or fnmatch.fnmatchcase(path, pattern.replace("[", "[[]"))


def rows_of(text):
    return text.removesuffix("\n").split("\n")


class Repo:
    """Reads files, diffs and messages at fixed commits. Never touches the working tree."""

    def __init__(self, path):
        self.path = str(path)
        self._files = {}
        self.path = self.git("rev-parse", "--show-toplevel", check=False).strip() or self.path

    def git(self, *args, check=True):
        # The user's own Git settings must not change what is read.
        plain = [x for s in ("color.ui=false", "core.quotePath=false", "color.grep=false", "grep.lineNumber=false", "grep.column=false") for x in ("-c", s)]
        if args[0] == "diff":
            args = ("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--inter-hunk-context=0", "--src-prefix=a/", "--dst-prefix=b/", *args[1:])
        return run("git", "-C", self.path, "--literal-pathspecs", *plain, *args, check=check)

    def commit(self, ref):
        return self.git("rev-parse", "--verify", f"{ref}^{{commit}}").strip()

    def text(self, sha, path):
        if (sha, path) not in self._files:
            found = self.git("ls-tree", "--name-only", sha, "--", path, check=False).strip()
            self._files[sha, path] = self.git("show", f"{sha}:{path}").replace("\r\n", "\n") if found else None
        return self._files[sha, path]

    def github(self):
        url = self.git("remote", "get-url", "origin", check=False).strip()
        hit = re.search(r"github\.com[:/]+([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
        return hit.group(1) if hit else None

    def changed_files(self, base, head):
        """[{path, old, added, deleted, status}] with exact paths, renames followed."""
        names = self.git("diff", "--name-status", "-M", "-z", base, head).split("\0")
        files, i = [], 0
        while i < len(names) - 1:
            status = names[i][0]
            if status in "RC":
                files.append({"old": names[i + 1], "path": names[i + 2], "status": "renamed"})
                i += 3
            else:
                word = {"A": "new", "D": "deleted"}.get(status, "changed")
                files.append({"old": names[i + 1], "path": names[i + 1], "status": word})
                i += 2
        for f in files:
            paths = sorted({f["old"], f["path"]})
            stat = self.git("diff", "--numstat", "-M", base, head, "--", *paths).split("\t")
            f["added"], f["deleted"] = (int(n) if n.strip().isdigit() else 0 for n in (stat + ["0", "0"])[:2])
        return files

    def names(self, sha):
        return [n for n in self.git("ls-tree", "-r", "-z", "--name-only", sha).split("\0") if n]

    def sizes(self, sha):
        """Lines of text per file at one commit, in one call."""
        rows = (r.split("\t", 2) for r in self.git("diff", "--numstat", "-z", "--no-renames", EMPTY, sha).split("\0"))
        return {r[2]: int(r[0]) if r[0].isdigit() else 0 for r in rows if len(r) == 3}

    def changed_lines(self, base, head, *paths):
        """Line numbers added (in head) and removed (in base) for one file. Give both names of a renamed file."""
        added, removed = set(), set()
        for line in self.git("diff", "-U0", "-M", base, head, "--", *paths).splitlines():
            hit = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
            if hit:
                a, an, b, bn = (int(x) if x is not None else 1 for x in hit.groups())
                removed.update(range(a, a + an))
                added.update(range(b, b + bn))
        return added, removed


# ---------------------------------------------------------------- start


STARTER = {
    "title": "", "why": {"text": "", "from": "stated", "source": "", "quote": ""}, "what": "", "idea": "",
    "weak_spot": {"text": "", "risk": 1},
    "groups": [], "terms": [],
    "map": {"parts": [], "links": []},
    "cases": [], "risks": [], "choices": [], "also": [], "not_checked": [], "made_up": [], "corrected": [],
}


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "page"


def repo_name(target):
    """The name on the page: that of the local folder, unless the pull request belongs to an unrelated repository."""
    return target["github"].split("/")[-1] if target.get("foreign") else Path(target["repo"]).name


def saved(file):
    """A target.json, or None if there is none that can be read."""
    try:
        t = json.loads(file.read_text())
        return t if t["repo"] and t["base"] and t["head"] else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def pages_of(target):
    """The folder for the pages of one repository. Another repository with the same name gets its own."""
    who = lambda x: {x.get("github"), None if x.get("foreign") else x["repo"]} - {None, ""}
    root = Path.home() / "code-pages" / repo_name(target)
    others = [who(t) for t in map(saved, root.glob("*/target.json")) if t]
    own = target["github"] if target.get("foreign") else target["repo"]
    return root if not others or any(who(target) & x for x in others) else root.with_name(f"{root.name}-{hashlib.sha1(own.encode()).hexdigest()[:6]}")


def linked_issues(text, github):
    """[(repository, number)] of the issues that a pull request names. Those it closes come first."""
    closes, one = r"(?:fix(?:es|ed)?|close[sd]?|resolve[sd]?):?\s+", r"(?:https://github\.com/([\w.-]+/[\w.-]+)/issues/|([\w.-]+/[\w.-]+)?#)(\d+)\b"
    found = re.findall(closes + one, text, re.I) + re.findall(r"(?:^|[\s(])" + one, text)
    return list(dict.fromkeys((a or b or github, n) for a, b, n in found))


def start(args):
    repo = Repo(Path(args.repo).expanduser().resolve())
    repo.git("rev-parse", "--git-dir")
    target = {"repo": repo.path, "github": repo.github()}
    sources = {}
    if args.pr:
        hit = re.search(r"github\.com/([^/]+/[^/]+)/pull/(\d+)", args.pr)
        github, number = hit.groups() if hit else (target["github"], args.pr.lstrip("#"))
        if not github or not number.isdigit():
            sys.exit("Give a PR number inside a clone of a GitHub repository, or a full PR URL.")
        pr = json.loads(run("gh", "api", f"repos/{github}/pulls/{number}"))
        head, base_tip = pr["head"]["sha"], pr["base"]["sha"]
        url = f"https://github.com/{github}"
        # Fetch the objects only. No branch, tag or FETCH_HEAD is written.
        repo.git("fetch", "-q", "--no-write-fetch-head", "--no-tags", url, f"refs/pull/{number}/head", base_tip)
        if github != target["github"] and not repo.git("merge-base", head, "HEAD", check=False).strip():
            target["foreign"] = True
            print(f"Careful: {repo.path} is not a clone of {github}. The pull request is read all the same, and the page carries the name {github}.")
        target.update(kind="change", github=github, name=f"pr-{number}", label=f"PR {number}: {pr['title']}",
                      base=repo.git("merge-base", base_tip, head).strip(), head=head)
        sources["pr"] = f"{pr['title']}\n\n{pr.get('body') or ''}"

        def said(kind, path, where=github):
            """What people wrote, from every page of results. Robots are left out."""
            text, found, at = run("gh", "api", "--paginate", f"repos/{where}/{path}", check=False).strip(), [], 0
            while at < len(text):  # one list per page of results, one after the other
                page, at = json.JSONDecoder().raw_decode(text, at)
                found += page
                at += len(text[at:]) - len(text[at:].lstrip())
            people = [c for c in found if c.get("body") and (c.get("user") or {}).get("type") != "Bot"]
            for i, c in enumerate(people, 1):
                sources[f"{kind}:{i}"] = f"{(c.get('user') or {}).get('login', 'unknown')}: {c['body']}"

        said("comment", f"issues/{number}/comments")
        said("review", f"pulls/{number}/reviews")
        said("line-comment", f"pulls/{number}/comments")
        # The reason for a change is often in the discussion of the issue, not in the pull request.
        for where, n in linked_issues(sources["pr"], github)[:6]:
            if (where, n) == (github, number):
                continue
            issue = json.loads(run("gh", "api", f"repos/{where}/issues/{n}", check=False) or "{}")
            if issue.get("title"):
                key = f"issue:{n}" if where == github else f"issue:{where}#{n}"
                sources[key] = f"{issue['title']}\n\n{issue.get('body') or ''}"
                said(f"{key}:comment", f"issues/{n}/comments", where)
    elif args.project:
        head = repo.commit(args.at)
        target.update(kind="project", name="project", label="The whole project", base=head, head=head,
                      area=repo.names(head))
    elif args.area:
        if not args.files:
            sys.exit("--area needs --files: the paths or patterns that make up the area.")
        head = repo.commit(args.at)
        every = repo.names(head)
        chosen = [p for p in every if any(matches(p, f) for f in args.files)]
        lost = [f for f in args.files if not any(matches(p, f) for p in every)]
        if lost or not chosen:
            sys.exit(f"No file at {head[:8]} matches: {', '.join(lost or args.files)}")
        target.update(kind="area", name=slug(args.area), label=args.area, base=head, head=head, area=chosen)
    else:
        if args.commit:
            head = repo.commit(args.commit)
            if not repo.git("rev-list", "--parents", "-1", head).split()[1:]:
                sys.exit(f"This is the first commit, so there is nothing to compare it with. Use --project --at {head[:8]} instead.")
            base, label = repo.commit(f"{head}^1"), repo.git("log", "-1", "--format=%s", head).strip()
            name = f"commit-{head[:8]}"
        elif args.branch:
            head = repo.commit(args.branch)
            base = repo.git("merge-base", args.base, head).strip()
            label, name = f"Branch {args.branch}", slug(args.branch)
        elif args.diff and ".." in args.diff:
            first, dots, last = re.fullmatch(r"(.*?)(\.{2,3})(.*)", args.diff).groups()
            if ".." in last:
                sys.exit("Give two points: --diff FROM..TO, or --diff FROM...TO for what TO has added since the two went apart.")
            base, head = repo.commit(first or "HEAD"), repo.commit(last or "HEAD")
            first, last = first or "HEAD", last or "HEAD"
            label = f"{first} to {last}"
            if dots == "...":  # as Git and GitHub mean it: since the two went apart
                base, label = repo.git("merge-base", base, head).strip(), f"{last} since it left {first}"
            name = slug(label)
        else:
            sys.exit("Say what to explain: --pr, --commit, --branch, --diff, --area or --project.")
        target.update(kind="change", name=name, label=label, base=base, head=head)

    if target["kind"] == "change":
        target["files"] = repo.changed_files(target["base"], target["head"])
        if not target["files"]:
            sys.exit("This change is empty. Check the base and the head.")
        for sha in repo.git("rev-list", "--reverse", f"{target['base']}..{target['head']}").split():
            sources[f"commit:{sha[:8]}"] = repo.git("log", "-1", "--format=%B", sha).strip()
    else:
        lines = repo.sizes(target["head"])
        target["files"] = [{"path": p, "old": p, "status": "same", "added": 0, "deleted": 0, "lines": lines.get(p, 0)} for p in target.pop("area")]
    notes = list(dict.fromkeys(Path(n).expanduser().resolve() for n in args.notes or []))
    for file in notes:
        if not file.is_file():
            sys.exit(f"There is no file {file}.")
        # As much of the path as it takes to tell two notes with the same name apart.
        tail = next(n for n in range(1, len(file.parts) + 1) if sum(x.parts[-n:] == file.parts[-n:] for x in notes) == 1)
        sources["notes:" + "/".join(file.parts[-tail:])] = file.read_text(errors="replace")
    if os.environ.get("CLAUDE_CODE_SESSION_ID"):
        target["session"] = os.environ["CLAUDE_CODE_SESSION_ID"]

    root = Path(args.out).expanduser() if args.out else pages_of(target)
    folder = (root / target["name"]).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    was, now, page = saved(folder / "target.json") or target, [target["base"], target["head"]], folder / "page.json"
    fresh = not page.exists() or page.read_text() == json.dumps(STARTER, indent=1)
    target["written_for"] = now if fresh else was.get("written_for") or [was["base"], was["head"]]
    (folder / "target.json").write_text(json.dumps(target, indent=1))
    (folder / "sources.json").write_text(json.dumps(sources, indent=1, ensure_ascii=False))
    if fresh:
        page.write_text(json.dumps(STARTER, indent=1))
    if target["kind"] == "change":
        (folder / "change.diff").write_text(repo.git("diff", "-M", target["base"], target["head"]))
    print(f"Folder:  {folder}\nHead:    {target['head']}")
    if target["written_for"] != now:
        print(f"Careful: the page.json in this folder was written for {' to '.join(x[:8] for x in target['written_for'])}. Check every statement again, or start with an empty one.")
    if target["kind"] == "change":
        print(f"Base:    {target['base']}")
    size = {"program": 0, "tests": 0, "generated": 0, "other": 0}
    for f in target["files"]:
        size[sort_of(f["path"])] += f["added"] + f["deleted"] if target["kind"] == "change" else f["lines"]
    print(f"Files:   {len(target['files'])}")
    for f in target["files"] if len(target["files"]) <= 60 else []:
        print(f"  {f['status']:<8} {f['path']}  " + (f"+{f['added']} -{f['deleted']}" if target["kind"] == "change" else f"{f['lines']} lines"))
    if len(target["files"]) > 60:
        folders = {}
        for f in target["files"]:
            key = "/".join(f["path"].split("/")[:-1][:3]) or "(top)"
            n, k = folders.get(key, (0, 0))
            folders[key] = (n + 1, k + (f["added"] + f["deleted"] if target["kind"] == "change" else f["lines"]))
        for key, (n, k) in sorted(folders.items(), key=lambda x: -x[1][1]):
            print(f"  {key}  {n} files, {k} lines")
    print("Lines" + (" changed" if target["kind"] == "change" else "") + ":   " + ", ".join(f"{n} {k}" for k, n in size.items() if n))
    if target["kind"] == "change" and size["program"] < SMALL:
        print("Advice:  this is a small change. Explain it in the chat (section 3). Make a page only if the user asked for one by name.")
    elif target["kind"] == "change" and size["program"] > LARGE:
        print("Advice:  this is a large change. Sort it by purpose first (section 4, groups). Explain the most important purpose in depth and the others in short.")
    print("Sources for quotes: " + ", ".join([*sources, "path:lines for a file", "commit:SHA for a commit message"]))


# ---------------------------------------------------------------- build


def fields(names, **more):
    """The form of one object in page.json: these names hold text, the others what is given."""
    return {**dict.fromkeys(names.split(), str), **more}


class Builder:
    def __init__(self, folder):
        self.folder = Path(folder).expanduser().resolve()
        self.target = json.loads((self.folder / "target.json").read_text())
        self.sources = json.loads((self.folder / "sources.json").read_text())
        try:
            # An empty field (null) counts as missing.
            self.page = json.loads((self.folder / "page.json").read_text(), object_hook=lambda d: {k: v for k, v in d.items() if v is not None})
        except json.JSONDecodeError as e:
            sys.exit(f"page.json is not valid JSON: {e}")
        self.repo = Repo(self.target["repo"])
        self.problems = []
        self.used = {}      # path -> set of line numbers shown or linked, new side
        self.boxed = set()  # files that a box on the map names
        self.dialogs = {}   # ref -> id of the pop-up that shows it
        self.names = {}     # identifier in the prose -> where it was written
        self._changed = {}
        self.absolute = []  # sentences that one exception would make wrong
        self.notes = []     # things to look at that do not stop the build

    def bad(self, where, what):
        self.problems.append(f"{where}: {what}")

    REASON = fields("from text source quote")
    CODE = [fields("ref", notes={})]
    STEP = fields("part from title say more evidence", values={}, show=CODE)
    SHAPE = fields("title idea", why=REASON, weak_spot=fields("text", risk=int), terms=[fields("term meaning")],
        groups=[fields("name say read note", files=[str], risk=int)],
        map={"parts": [fields("id name does ref", at=[int], outside=bool)], "links": [fields("from to label ref")]},
        cases=[fields("name situation evidence outcome lesson command", start_values={}, steps=[STEP], splits_at=int, shows_risk=int, group=int)],
        risks=[fields("title status evidence when then because avoid", refs=[str], show=CODE, group=int)],
        choices=[fields("title say", reason=REASON, instead=fields("option cost"), show=CODE, group=int)],
        also=[str], not_checked=[str], made_up=[str], corrected=[str])

    def shape(self, thing, form, where):
        """Is this a text, a list or an object, as page-json.md says. What is missing is reported later."""
        want, words = form if isinstance(form, type) else type(form), {str: "a text", int: "a whole number", bool: "true or false", list: "a list [...]", dict: "an object {...}"}
        if type(thing) is not want:
            self.bad(where, f"should be {words[want]}, not {words.get(type(thing), 'this')}.")
        elif want is list:
            for i, x in enumerate(thing, 1):
                self.shape(x, form[0], f"{where} {i}")
        elif want is dict:
            for k, f in form.items():
                if thing.get(k) is not None:
                    self.shape(thing[k], f, f"{where}, {k}" if where != "page.json" else k)

    # ---- references

    def ref(self, ref, where):
        """'path:10-20' or 'old:path:10-20' -> (old?, path, first, last) or None after reporting."""
        hit = REF.match(str(ref or "").strip())
        if not hit:
            self.bad(where, f"'{ref}' is not a reference. Write path:10-20, or old:path:10-20 for the code before the change.")
            return None
        old, path, first, last = bool(hit[1]), hit[2], int(hit[3]), int(hit[4] or hit[3])
        text = self.repo.text(self.target["base" if old else "head"], path)
        if text is None:
            self.bad(where, f"{path} does not exist {'before' if old else 'after'} the change." if self.target["kind"] == "change"
                     else f"{path} does not exist at this commit.")
            return None
        count = len(rows_of(text))
        if not 1 <= first <= last <= count:
            self.bad(where, f"{path} has {count} lines, so {first}-{last} does not exist.")
            return None
        self.used.setdefault((old, path), set()).update(range(first, last + 1))
        return old, path, first, last

    def marks(self, old, path):
        if self.target["kind"] != "change":
            return set()
        if path not in self._changed:
            names = next(([f["old"], f["path"]] for f in self.target["files"] if path in (f["old"], f["path"])), None)
            self._changed[path] = self.repo.changed_lines(self.target["base"], self.target["head"], *dict.fromkeys(names)) if names else (set(), set())
        return self._changed[path][1 if old else 0]

    def excerpt(self, item, where, limit=30):
        """One block of real code. item: {ref, mark, notes}."""
        got = self.ref(item.get("ref"), where)
        if not got:
            return ""
        old, path, first, last = got
        if last - first + 1 > limit:
            self.bad(where, f"{item['ref']} shows {last - first + 1} lines. Show at most {limit}: pick the lines that matter.")
        mark = set()
        for piece in filter(None, re.split(r"[,\s]+", str(item.get("mark", "")))):
            if not re.fullmatch(r"\d+(-\d+)?", piece):
                self.bad(where, f"mark '{item['mark']}' should be lines such as 12 or 12-14, 20.")
                continue
            a, _, b = piece.partition("-")
            mark.update(range(int(a), int(b or a) + 1))
        if mark - set(range(first, last + 1)):
            self.bad(where, f"mark {item['mark']} is outside {item['ref']}.")
        notes = {}
        for line, note in (item.get("notes") or {}).items():
            if not str(line).isdigit():
                self.bad(where, f"the note on '{line}' needs the number of one line.")
                continue
            if not first <= int(line) <= last:
                self.bad(where, f"the note on line {line} is outside {item['ref']}.")
            notes[int(line)] = self.prose(note, f"{where}, note on line {line}", block=False)
        text = self.repo.text(self.target["base" if old else "head"], path)
        link = ""
        if self.target.get("github"):
            sha = self.target["base" if old else "head"]
            plain = "?plain=1" if path.endswith(".md") else ""
            link = f"https://github.com/{self.target['github']}/blob/{sha}/{url_quote(path)}{plain}#L{first}-L{last}"
        return code_view.block(path, text, first, last, mark, notes, self.marks(old, path), old, link)

    # ---- prose

    def prose(self, text, where, block=True):
        """Small Markdown: `code`, **bold**, lists, paragraphs and [[path:1-2|links to code]]."""
        if not isinstance(text, str) or not text.strip():
            self.bad(where, "is empty.")
            return ""
        bare = re.sub(r"`[^`]*`|\"[^\"]*\"", " ", INLINE_REF.sub(r" \2 ", text))
        for sentence in re.split(r"(?<=[.!])\s+", text):
            if ABSOLUTE.search(re.sub(r"`[^`]*`|\"[^\"]*\"", " ", sentence)):
                self.absolute.append((where, sentence.strip()))
        if "?" in bare:
            self.bad(where, "contains a question. The page never asks the reader anything: write a statement.")

        def inline(s):
            keep = []

            def stash(h):
                keep.append(h)
                return f"\0{len(keep) - 1}\0"

            def code(m):
                self.name(m[1], where)
                short = " class=short" if len(m[1]) <= 26 else ""
                return stash(f"<code{short}>{html.escape(m[1])}</code>")

            def link(m):
                got = self.ref(m[1], where)
                label = m[2] or (f"{Path(got[1]).name}:{got[2]}" + (f"-{got[3]}" if got[3] > got[2] else "") if got else m[1])
                label = re.sub(r"`([^`]*)`", r"\1", label)
                return stash(self.opener(m[1].strip(), html.escape(label), where) if got else html.escape(label))

            s = INLINE_REF.sub(link, s)
            s = re.sub(r"`([^`]+)`", code, s)
            if "[[" in s:
                self.bad(where, "has a link that is not complete. Write [[path:10-20|words]].")
            s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", html.escape(s, quote=False))
            s = re.sub(r"\b([Rr]isk) (\d)\b", lambda m: f'<a href="#risk-{m[2]}">{m[0]}</a>', s)
            for n in re.findall(r"\b[Rr]isk (\d)\b", s):
                if int(n) > len(self.page.get("risks") or []):
                    self.bad(where, f"mentions risk {n}, which does not exist.")
            return re.sub(r"\0(\d+)\0", lambda m: keep[int(m[1])], s)

        if not block:
            return inline(text.strip())
        out = []
        for para in re.split(r"\n\s*\n", text.strip()):
            rows = para.splitlines()
            if all(r.lstrip().startswith("- ") for r in rows):
                out.append("<ul>" + "".join(f"<li>{inline(r.lstrip()[2:])}</li>" for r in rows) + "</ul>")
            else:
                out.append(f"<p>{inline(' '.join(rows))}</p>")
        return "".join(out)

    NAME_PARTS = re.compile(r"\.|::|->|\\|/|\(\)")

    def name(self, code, where):
        """Remember names written as `code`, to confirm later that they exist in the repository."""
        if re.fullmatch(r"[A-Za-z_$@][\w$]*(?:(?:\.|::|->|\\|/)[\w$]+)*(?:\(\))?", code):
            for part in self.NAME_PARTS.split(code):
                if len(part) > 2:
                    self.names.setdefault(part.lstrip("$@"), where)

    def check_names(self):
        known = {part.lstrip("$@") for x in self.page.get("made_up") or [] for part in [x, *self.NAME_PARTS.split(x)]}
        names = {n: w for n, w in self.names.items() if n not in known}
        if not names:
            return
        found = set()
        for sha in {self.target["head"], self.target["base"]}:
            flags = [x for n in names for x in ("-e", n)]
            found |= set(self.repo.git("grep", "-ohFw", *flags, sha, check=False).split("\n"))
        paths = "\n".join(self.repo.git("ls-tree", "-r", "--name-only", sha) for sha in {self.target["head"], self.target["base"]})
        for n, where in names.items():
            if n not in found and not re.search(rf"\b{re.escape(n)}\b", paths):
                self.bad(where, f"`{n}` does not appear anywhere in the repository. Correct it, or list it in made_up if it is an example value or an outside name.")

    def opener(self, ref, label, where, whole=False):
        """A button that opens the real lines in a pop-up. whole: the box of a part, where no line stands out."""
        key = (ref, whole)
        if key not in self.dialogs:
            old, path, first, last = self.ref(ref, where)
            end = len(rows_of(self.repo.text(self.target["base" if old else "head"], path)))
            a, b = max(1, first - 3), min(end, last + 3)
            mark = f"{first}-{last}"
            if last - first > 80:
                self.bad(where, f"{ref} links to {last - first + 1} lines. Link to the lines that show the claim.")
            shown = {"ref": f"{'old:' if old else ''}{path}:{a}-{b}", "mark": "" if whole else mark}
            used = {k: set(v) for k, v in self.used.items()}
            block = self.excerpt(shown, where, limit=200)
            self.used = used
            self.dialogs[key] = (f"code-{len(self.dialogs) + 1}", block)
        at = "" if re.search(r"\d$", label) or not label else f' data-at="{html.escape(ref)}"'  # on paper, and without the script
        return f'<button type="button" class="ref" data-open="{self.dialogs[key][0]}"{at}>{label}</button>'

    def ref_label(self, ref):
        hit = REF.match(ref)
        short = hit[2].split("/")[-1]
        if sum(f["path"].endswith("/" + short) for f in self.target["files"]) > 1 or len(short) < 9:
            short = "/".join(hit[2].split("/")[-2:])
        tail = f"{hit[3]}-{hit[4]}" if hit[4] and hit[4] != hit[3] else hit[3]
        return html.escape(f"{short}, line{'s' if '-' in tail else ''} {tail}" + (" before the change" if hit[1] else ""))

    def get(self, thing, key, where, kind=str):
        value = thing.get(key) if isinstance(thing, dict) else None
        if value in (None, "", [], {}):
            self.bad(where, f"'{key}' is missing.")
            return kind()
        if not isinstance(value, kind):
            self.bad(where, f"'{key}' should be a {kind.__name__}.")
            return kind()
        return value

    def cap(self, text, words, where):
        n = len(str(text).split())
        if n > words:
            self.bad(where, f"has {n} words. Use at most {words}.")

    # ---- sections

    def origin(self, reason, where):
        """Where a reason comes from: written down, guessed or unknown."""
        kind = reason.get("from")
        if kind == "stated":
            return self.quoted(reason, where)
        if kind == "guess":
            return '<span class="tag guess">Our guess</span> Nobody wrote this down where we looked.'
        if kind == "unknown":
            return '<span class="tag guess">Reason unknown</span> Nobody wrote it down where we looked, and the code does not show it.'
        self.bad(where, "reason 'from' must be 'stated', 'guess' or 'unknown'.")
        return ""

    def overview(self):
        p = self.page
        what = p.get("what")
        if isinstance(what, dict):
            if self.target["kind"] != "change":
                self.bad("what", "'before' and 'now' are for a change. Write one text here.")
            before, now = self.get(what, "before", "what"), self.get(what, "now", "what")
            self.cap(f"{before} {now}", 60, "what")
            what = (f'<dl class="turn"><dt>Before</dt><dd>{self.prose(before, "what", block=False)}</dd>'
                    f'<dt>Now</dt><dd>{self.prose(now, "what", block=False)}</dd></dl>')
        else:
            self.cap(what, 50, "what")
            what = self.prose(what, "what")
        self.cap(p.get("idea"), 45, "idea")
        why = self.get(p, "why", "why", dict)
        self.cap(why.get("text"), 45, "why")
        spot = p.get("weak_spot") or {}
        self.cap(spot.get("text"), 45, "weak_spot")
        n = spot.get("risk")
        if not isinstance(n, int) or not 1 <= n <= len(p.get("risks") or []):
            self.bad("weak_spot", "'risk' must be the number of a risk in the list, starting at 1.")
        terms = p.get("terms") or []
        if len(terms) > 6:
            self.bad("terms", "has more than 6 entries. Keep the ones the reader cannot do without.")
        cards = [
            ("Why it exists", self.prose(why.get("text"), "why") + f'<p class="origin">{self.origin(why, "why")}</p>', ""),
            ("What changes" if "turn" in what else "What it does", what, ""),
            ("The main idea", self.prose(p.get("idea"), "idea"), ""),
            ("Look closely here", self.prose(spot.get("text"), "weak_spot")
             + f'<p><a href="#risk-{n}">See risk {n}</a></p>', "warn"),
        ]
        out = '<div class="cards">' + "".join(
            f'<div class="card {c}"><h2>{t}</h2>{b}</div>' for t, b, c in cards) + "</div>"
        extra = ""
        if terms:
            rows = "".join(f"<dt>{self.prose(self.get(t, 'term', 'terms'), 'terms', block=False)}</dt>"
                           f"<dd>{self.prose(self.get(t, 'meaning', 'terms'), 'terms', block=False)}</dd>" for t in terms)
            extra = f'<div class="terms"><h3>Words this project uses</h3><dl>{rows}</dl></div>'
        return out, extra

    READ = {"closely": "Read closely", "quickly": "Quick look", "skip": "Can be skipped"}

    def groups(self):
        """The files sorted by purpose. Every file belongs to exactly one group. Call this last: it counts what the page shows."""
        items, t = self.page.get("groups") or [], self.target
        most = 9 if t["kind"] == "project" else 6
        if not 1 <= len(items) <= most:
            self.bad("groups", f"has {len(items)} entries. Use 1 to {most}, most important first.")
        exact = {}
        for i, g in enumerate(items):
            for f in g.get("files") or []:
                exact.setdefault(f, i)
        mine = [[] for _ in items]
        lost, hit = [], set()
        for f in t["files"]:
            i = exact.get(f["path"])
            pattern = f["path"]
            if i is None:
                i, pattern = next(((i, p) for i, g in enumerate(items) for p in g.get("files") or [] if matches(f["path"], p)), (None, None))
            if i is None:
                lost.append(f["path"])
            else:
                mine[i].append(f)
                hit.add((i, pattern))
        for path in lost[:20]:
            self.bad("groups", f"{path} is in no group.")
        if len(lost) > 20:
            self.bad("groups", f"and {len(lost) - 20} more files are in no group.")
        for i, g in enumerate(items):
            for p in g.get("files") or []:
                if (i, p) not in hit:
                    self.bad(f"group {g.get('name')}", f"'{p}' matches no file, or only files that an earlier group already has.")
        out = ""
        for i, (g, files) in enumerate(zip(items, mine), 1):
            where = f"group {i}"
            name = self.get(g, "name", where)
            self.cap(name, 8, where + " name")
            self.cap(g.get("say"), 35, where)
            read = g.get("read")
            if read not in self.READ:
                self.bad(where, "'read' must be 'closely', 'quickly' or 'skip'.")
                read = "quickly"
            shown = [f for f in files if {(False, f["path"]), (True, f["old"])} & (self.used.keys() | self.boxed)]
            if read == "closely" and files and not shown:
                self.bad(where, "is marked 'closely', but the page shows none of its code. Explain it, or say 'quickly'.")
            count = f"{len(files)} file{'s' if len(files) != 1 else ''}"
            if t["kind"] == "change":
                size = f"{count}, +{sum(f['added'] for f in files)} \u2212{sum(f['deleted'] for f in files)}"
            else:
                size = f"{count}, {sum(f['lines'] for f in files):,} lines"
            extra = ""
            if g.get("note"):
                self.cap(g["note"], 25, where + " note")
                extra += f'<p class="aside">{self.prose(g["note"], where + " note", block=False)}</p>'
            n = g.get("risk")
            if n is not None and (not isinstance(n, int) or not 1 <= n <= len(self.page.get("risks") or [])):
                self.bad(where, f"'risk' {n} does not exist.")
            links = f'<a href="#risk-{n}">Risk {n}</a>' if n else ""
            own = self.folder.parent / slug(name) / "page.html"
            if own.exists() and own.parent != self.folder:
                links += f' <a href="../{slug(name)}/page.html">Its own page</a>'
            rows = "".join(self.file_row(f) for f in files)
            out += (f'<li class="group" id="group-{i}"><div class="about"><h3>{html.escape(name)}</h3><p>{self.prose(self.get(g, "say", where), where, block=False)} {links}</p>{extra}</div>'
                    f'<p class="size">{size}</p><p class="how-to"><span class="tag {read}">{self.READ[read]}</span></p>'
                    f'<details><summary>Files</summary><ul class="files folded">{rows}</ul></details></li>')
        return f'<ol class="groups">{out}</ol>'

    def purpose(self, thing, where):
        """The number of the group that a case, risk or choice belongs to, or None."""
        n = thing.get("group")
        if n is not None and (not isinstance(n, int) or not 1 <= n <= len(self.page.get("groups") or [])):
            self.bad(where, f"'group' {n} does not exist.")
            return None
        return n

    @staticmethod
    def plain(text):
        """A title without its marks, for the contents."""
        return html.escape(re.sub(r"`|\*\*", "", INLINE_REF.sub(lambda m: m[2] or m[1], str(text or ""))))

    def file_row(self, f):
        if self.target["kind"] != "change":
            return f"<li><code>{html.escape(f['path'])}</code> <span>{f['lines']:,} lines</span></li>"
        text = f"+{f['added']} \u2212{f['deleted']}" if f["added"] or f["deleted"] else "no text lines"
        if f["status"] in ("new", "deleted", "renamed"):
            text = f"{f['status']}, {text}"
        added, removed = self.marks(False, f["path"]), self.marks(True, f["old"])
        seen = len(added & self.used.get((False, f["path"]), set())) + len(removed & self.used.get((True, f["old"]), set()))
        if seen:
            text += f", {seen} of {len(added) + len(removed)} changed lines shown or linked here"
        return f"<li><code>{html.escape(f['path'])}</code> <span>{text}</span></li>"

    def removed_code(self):
        """Removed program lines that nothing on the page mentions. Lost behaviour hides there."""
        for f in self.target["files"] if self.target["kind"] == "change" else []:
            left = sorted(self.marks(True, f["old"]) - self.used.get((True, f["old"]), set())) if sort_of(f["path"]) == "program" else []
            if left:
                spans, a = [], left[0]
                for x, y in zip(left, left[1:] + [None]):
                    if y != x + 1:
                        spans.append(f"{a}-{x}" if x > a else f"{a}")
                        a = y
                self.notes.append(f"old:{f['old']} lines {', '.join(spans[:8])}{' and more' if len(spans) > 8 else ''}")

    def map(self):
        m = self.page.get("map") or {}
        parts, links = m.get("parts") or [], m.get("links") or []
        if not 3 <= len(parts) <= 9:
            self.bad("map", f"has {len(parts)} parts. Use 3 to 9.")
        ids = {}
        for i, part in enumerate(parts, 1):
            where = f"map part {part.get('name') or i}"
            ids[self.get(part, "id", where)] = part
            self.get(part, "name", where)
            self.cap(self.get(part, "does", where), 9, where)
            if not part.get("outside"):
                # A box on the map names a file but does not explain its lines.
                ref, used = self.get(part, "ref", where), {k: set(v) for k, v in self.used.items()}
                got = self.ref(ref, where) if ref else None
                if got:
                    self.boxed.add((got[0], got[1]))
                    self.opener(ref, "", where, whole=True)
                    part["open"] = self.dialogs[ref, True][0]
                    part["state"] = self.state(ref)
                self.used = used
        for link in links:
            where = f"map link {link.get('from')} to {link.get('to')}"
            for end in ("from", "to"):
                if link.get(end) not in ids:
                    self.bad(where, f"'{link.get(end)}' is not a part.")
            self.get(link, "label", where)
            ref = self.get(link, "ref", where)
            if ref and self.ref(ref, where):
                self.opener(ref, "", where)
                link["open"] = self.dialogs[ref, False][0]
        joined = {l.get("from") for l in links} | {l.get("to") for l in links}
        for i in ids:
            if i not in joined:
                self.bad("map", f"part '{i}' has no arrow. Connect it or leave it out.")
        self.parts, self.links = ids, links
        if any(w.startswith(("map part", "map link", "map:")) for w in self.problems):
            return ""
        try:
            big = map_view.draw(parts, links)
        except map_view.Problem as e:
            for x in e.args[0] if isinstance(e.args[0], list) else e.args:
                self.bad("map", x)
            return ""
        rows = []
        for i, part in ids.items():
            button = lambda thing, words: f'<button type="button" class="ref" data-open="{thing["open"]}">{html.escape(words)}</button>' if thing.get("open") else html.escape(words)
            sends = "".join(f"<li>to {html.escape(ids[l['to']]['name'])}: {button(l, l['label'])}</li>" for l in links if l["from"] == i)
            state = "outside this code" if part.get("outside") else part.get("state")
            rows.append(f"<li><strong>{button(part, part['name'])}</strong>{f' ({state})' if state else ''}: {html.escape(part['does'])}"
                        + (f"<ul>{sends}</ul>" if sends else "") + "</li>")
        return (f'<figure class="map">{big}<ul class="map-list">{"".join(rows)}</ul></figure>'
                '<p class="legend"><span class="keys">Boxes and arrow labels open their code.</span></p>')

    def state(self, ref):
        """Was the code behind this part added or changed by this change."""
        if self.target["kind"] != "change":
            return ""
        old, path, first, last = self.ref(ref, "map")
        touched = self.marks(old, path) & set(range(first, last + 1))
        code = {n for n, row in enumerate(rows_of(self.repo.text(self.target["base" if old else "head"], path)), 1) if first <= n <= last and row.strip()}
        if code and code <= touched:
            return "removed" if old else "new"
        return "before the change" if old else "changed" if touched else ""

    def example(self):
        """Returns the cases as (group, id, title for the contents, html).

        Every step has its code in a folded part below it. The page's script shows that part beside the steps when there is room.
        Case 1 is the main one. A later case either starts like case 1 and parts from it at 'splits_at',
        or stands alone, for example for another purpose of the same change.
        """
        cases = self.page.get("cases") or []
        if not 1 <= len(cases) <= 3:
            self.bad("cases", f"has {len(cases)} entries. Use 1 to 3: the main one first.")
            return []
        out, first = [], []
        for c, case in enumerate(cases):
            where = f"case {c + 1}"
            name = self.get(case, "name", where)
            self.cap(name, 8, f"{where} name")
            self.get(case, "outcome", where)
            self.cap(case.get("outcome"), 25, f"{where} outcome")
            self.cap(case.get("situation"), 45, f"{where} situation")
            self.cap(case.get("lesson"), 35, f"{where} lesson")
            steps = self.get(case, "steps", where, list)
            split = case.get("splits_at") if c else None
            if split is not None and (not isinstance(split, int) or not 1 <= split <= len(first)):
                self.bad(where, f"'splits_at' must be the step of case 1 where the two part ways, 1 to {len(first)}. Leave it out if this case stands alone.")
                split = None
            if len(steps) > 7 or len(steps) < (1 if split else 2):
                self.bad(where, f"has {len(steps)} steps. Use 2 to 7, and at least 1 for a case that parts from case 1.")
            if case.get("evidence") not in ("run", "read"):
                self.bad(where, "'evidence' must be 'run' (values seen in a real run) or 'read' (worked out from the code).")
            if case.get("evidence") == "run":
                self.get(case, "command", where)
            now = dict(first[split - 2]) if split and split > 1 else {}
            changed_start = {k: str(v) for k, v in (case.get("start_values") or {}).items()}
            now.update(changed_start)
            total = (split or 1) - 1 + len(steps)
            before = cases[0]["steps"][split - 2].get("part") if split and split > 1 else None
            rows = ""
            for s, step in enumerate(steps, split or 1):
                spot = f"{where} step {s}"
                part, came = self.get(step, "part", spot), step.get("from", before)
                for x in (part, step.get("from")):
                    if x and x not in self.parts:
                        self.bad(spot, f"'{x}' is not a part of the map.")
                if came and part != came and not any({l.get("from"), l.get("to")} == {came, part} for l in self.links):
                    self.bad(spot, f"no arrow connects '{came}' and '{part}'. Add the arrow, or name the part this step comes from with 'from'. When the work only returns to this part, name the part itself.")
                shows = self.get(step, "show", spot, list)
                values = {k: str(v) for k, v in (step.get("values") or {}).items()}
                if len(values) > 5:
                    self.bad(spot, f"has {len(values)} values. Show at most 5: what this step changes or uses.")
                was, parts_here = dict(now), split and s == split
                now.update(values)
                kind = step.get("evidence") or case.get("evidence")
                if kind not in ("run", "read"):
                    self.bad(spot, "'evidence' must be 'run' or 'read'.")
                other = f'<p class="how">This step: {self.CAPTION.get(kind, "")}.</p>' if kind != case.get("evidence") else ""
                title = self.prose(self.get(step, "title", spot), spot + " title", block=False)
                self.cap(step.get("title"), 10, spot + " title")
                self.cap(step.get("say"), 40, spot + " say")
                self.cap(step.get("more"), 70, spot + " more")
                say = self.prose(step.get("say"), spot, block=False)
                fresh = {k: v for k, v in values.items() if was.get(k) != v}
                chips = "".join(f"<li>{html.escape(k)}: <code>{html.escape(v)}</code></li>" for k, v in fresh.items())
                mark = '<span class="tag partly">From here it differs</span> ' if parts_here else ""
                more = self.prose(step["more"], spot + " more") if step.get("more") else ""
                if parts_here:
                    keys = [*cases[0]["steps"][split - 1].get("values", {}), *changed_start, *values]
                    more = self.versus(first[split - 1], now, keys, [cases[0], case], c + 1, kind, spot) + more
                code = "".join(self.excerpt(x, spot) for x in shows)
                lines = sum(int(r[4] or r[3]) - int(r[3]) + 1 for r in (REF.match(x.get("ref", "")) for x in shows) if r)
                if lines > 40:
                    self.bad(spot, f"shows {lines} lines of code. Use at most 40 so it fits beside the text.")
                name_of = lambda x: f'<code>{html.escape(self.parts.get(x, {}).get("name", ""))}</code>'
                place = f"{name_of(came)} \u2192 <strong>{name_of(part)}</strong>" if came and came != part else f"in <strong>{name_of(part)}</strong>"
                self.frames += (frame := f'<div class="frame"><p class="count"><strong>Step {s} of {total}</strong> <span>{place}</span></p>{code}{more}</div>')
                rows += (f'<li value="{s}" class="step" id="case-{c + 1}-step-{s}"><p class="title"><strong>{title}</strong></p>'
                         f'<p>{mark}{say}</p>{f"<ul class=chips>{chips}</ul>" if chips else ""}{other}'
                         f'<details class="look"><summary>Code<span class="aid"> of step {s}</span></summary>{frame}</details></li>')
                if c == 0:
                    first.append(dict(now))
                before = part
            same = f'<p class="same">Steps 1 to {split - 1} are the same as in case 1.</p>' if split and split > 2 else '<p class="same">Step 1 is the same as in case 1.</p>' if split == 2 else ""
            evidence = {"run": "Values seen in a real run.", "read": "Values worked out by reading the code, not run."}.get(case.get("evidence"), "")
            how = f'<p class="how">{evidence}</p>'
            if case.get("evidence") == "run" and case.get("command"):
                how = f'<details class="run"><summary>{evidence}</summary><div class="folded">{self.prose(stop(case["command"]), where + " command", block=False)}</div></details>'
            lesson = f'<p class="lesson"><strong>What this shows.</strong> {self.prose(case["lesson"], where, block=False)}</p>' if case.get("lesson") else ""
            out.append((self.purpose(case, where), f"case-{c + 1}", f"Case {c + 1}. {self.plain(name)}", "",
                        f'<article class="case{" goes-wrong" if split else ""}" id="case-{c + 1}"><h3>Case {c + 1}. {html.escape(name)}</h3>'
                        f'<p class="situation">{self.prose(case.get("situation"), where, block=False)}</p>'
                        f'<div class="beside"><div class="story">{same}<ol class="steps" start="{split or 1}">{rows}</ol>'
                        f'<p class="outcome"><strong>How it ends.</strong> {self.prose(case.get("outcome"), where, block=False)}</p>{lesson}{how}</div></div></article>'))
        spot = (self.page.get("weak_spot") or {}).get("risk")
        if len(cases) > 1 and not any(case.get("shows_risk") == spot for case in cases[1:]):
            self.notes.append(f"no case has \"shows_risk\": {spot}. A second case teaches most when it shows the most important risk.")
        return out

    CAPTION = {"run": "seen in a real run", "read": "worked out by reading, not run"}

    def versus(self, first, second, keys, cases, number, kind, where):
        """Both cases together: what differs right after this step, and how each one ends."""
        keys = [k for k in dict.fromkeys(keys) if first.get(k) != second.get(k)]
        if not keys:
            self.bad(where, "both cases have the same values here. Show a value that differs.")
        for k in keys:
            if (k in first) != (k in second):
                self.bad(where, f"the value '{k}' is known in one case only. Give it in both, or show its starting value in an earlier step.")
        heads = "".join(f'<th scope="col">Case {i}: {html.escape(c.get("name", ""))}</th>' for i, c in zip((1, number), cases))
        rows = "".join(f'<tr><th scope="row">{html.escape(k)}</th><td>{html.escape(first.get(k, ""))}</td>'
                       f'<td>{html.escape(second.get(k, ""))}</td></tr>' for k in keys)
        ends = "".join(f'<td class="end">{self.prose(c.get("outcome"), f"case {i} outcome", block=False)}</td>' for i, c in zip((1, number), cases))
        return (f'<table class="versus"><caption>Both cases, {self.CAPTION.get(kind, "")}</caption><tr><td></td>{heads}</tr>{rows}'
                f'<tr><th scope="row">How it ends</th>{ends}</tr></table>')

    def choices(self):
        items = self.page.get("choices") or []
        if not 1 <= len(items) <= 6:
            self.bad("choices", f"has {len(items)} entries. Use 1 to 6.")
        out = []
        for i, item in enumerate(items, 1):
            where = f"choice {i}"
            title = self.prose(self.get(item, "title", where), where + " title", block=False)
            self.cap(item.get("say"), 55, where)
            reason = self.get(item, "reason", where, dict)
            why = self.prose(reason.get("text"), where + " reason", block=False)
            other = item.get("instead") or {}
            rest = ""
            if other:
                option = self.prose(self.get(other, "option", where), where + " option", block=False)
                rest = f"<dt>Instead of</dt><dd>{option} {self.prose(self.get(other, 'cost', where), where + ' cost', block=False)}</dd>"
            shows = item.get("show") or []
            if not shows and "[[" not in str(item.get("say")):
                self.bad(where, "needs 'show', or a [[path:1-2|link]] in 'say' to the code.")
            code = "".join(self.excerpt(x, where) for x in shows)
            code = f'<details><summary>Show the code of choice {i}</summary><div class="folded">{code}</div></details>' if code else ""
            out.append((self.purpose(item, where), f"choice-{i}", f"Choice {i}. {self.plain(item.get('title'))}", "",
                    f'<article class="choice" id="choice-{i}"><h3>Choice {i}. {title}</h3>{self.prose(item.get("say"), where)}'
                    f'<dl class="why"><dt>Why</dt><dd>{why} <span class="origin">{self.origin(reason, where)}</span></dd>{rest}</dl>{code}</article>'))
        return out

    def also(self):
        """Smaller decisions, rules and limits, one line each."""
        items = self.page.get("also") or []
        if not isinstance(items, list) or len(items) > 8:
            self.bad("also", "needs a list of at most 8 facts.")
            return ""
        rows = ""
        for i, text in enumerate(items, 1):
            if "[[" not in str(text):
                self.bad(f"also {i}", "needs a [[path:1-2|link]] to the lines that show it. If something is missing in the code, link to the place where it would be.")
            self.cap(text, 35, f"also {i}")
            rows += f"<li>{self.prose(text, f'also {i}', block=False)}</li>"
        return f'<article class="choice" id="also"><h3>Also worth knowing</h3><ul>{rows}</ul></article>' if rows else ""

    def whereabouts(self, quote, source, flat):
        """Helps with a quote that has the wrong source."""
        hit = REF.match(source)
        if hit and source not in self.sources:
            rows = rows_of(self.repo.text(self.target["base" if hit[1] else "head"], hit[2]) or "")
            for size in range(1, 9):
                for a in range(len(rows) - size + 1):
                    if quote in flat("\n".join(rows[a:a + size])):
                        return f"It is in lines {a + 1}-{a + size}."
        other = next((k for k, v in self.sources.items() if quote in flat(v)), None)
        return f"It is in {other}." if other else "Copy it word for word."

    def quoted(self, reason, where):
        source, quote = self.get(reason, "source", where), self.get(reason, "quote", where)
        flat = lambda s: re.sub(r"[\s*#/`>\"']+", " ", s).strip().lower()
        label, text = source, self.sources.get(source)
        if text is None and REF.match(source) and not source.startswith("commit:"):
            got = self.ref(source, where)
            if not got:
                return ""
            old, path, a, b = got
            text = "\n".join(rows_of(self.repo.text(self.target["base" if old else "head"], path))[a - 1:b])
            label = self.opener(source, self.ref_label(source), where)
        elif text is None and source.startswith("commit:"):
            text = self.repo.git("log", "-1", "--format=%B", source[7:], check=False)
            label = html.escape(source)
        else:
            label = {"pr": "the pull request"}.get(source, html.escape(re.sub(r"^notes (.*)$", r"your notes (\1), not in Git", source.replace(":", " "))))
        if not text:
            self.bad(where, f"source '{source}' was not found. Known: {', '.join(self.sources) or 'none'}, commit:<sha>, or path:10-20.")
        elif flat(quote) not in flat(text):
            self.bad(where, f"the quote is not in {source}. {self.whereabouts(flat(quote), source, flat)}")
        self.cap(quote, 30, f"{where} quote")
        return f'<span class="tag stated">Stated</span> in {label}: <q>{html.escape(quote)}</q>'

    def risks(self):
        items = self.page.get("risks") or []
        if not 1 <= len(items) <= 6:
            self.bad("risks", f"has {len(items)} entries. Use 1 to 6, most serious first.")
        out = []
        for i, r in enumerate(items, 1):
            where = f"risk {i}"
            status = r.get("status")
            if status not in ("not handled", "partly handled", "handled"):
                self.bad(where, "'status' must be 'not handled', 'partly handled' or 'handled'.")
            if r.get("evidence") not in ("run", "read"):
                self.bad(where, "'evidence' must be 'run' or 'read'.")
            kind = (str(status).split() or [""])[0]
            self.cap(r.get("avoid"), 30, where + " avoid")
            avoid = f'<dt>What to do</dt><dd>{self.prose(stop(r["avoid"]), where + " avoid", block=False)}</dd>' if r.get("avoid") else ""
            seen = "Seen in a real run." if r.get("evidence") == "run" else "Worked out by reading the code."
            refs = " ".join(self.opener(x, self.ref_label(x), where) for x in self.get(r, "refs", where, list) if self.ref(x, where))
            code = "".join(self.excerpt(x, where, limit=15) for x in r.get("show") or [])
            code = f'<details><summary>Show the code of risk {i}</summary><div class="folded">{code}</div></details>' if code else ""
            shown = next((n for n, c in enumerate(self.page.get("cases") or [], 1) if c.get("shows_risk") == i), None)
            seen += f' <a href="#case-{shown}">Case {shown} shows it happen.</a>' if shown else ""
            out.append((self.purpose(r, where), f"risk-{i}", f"Risk {i}. {self.plain(r.get('title'))}", status if status == "not handled" else "",
                    f'<article class="risk {kind}" id="risk-{i}"><h3>Risk {i}. {self.prose(self.get(r, "title", where), where + " title", block=False)}'
                    f' <span class="tag {kind}">{html.escape(str(status)).capitalize()}</span></h3>'
                    f'<dl><dt>When</dt><dd>{self.prose(stop(r.get("when")), where + " when", block=False)}</dd>'
                    f'<dt>Then</dt><dd>{self.prose(stop(r.get("then")), where + " then", block=False)}</dd>'
                    f'<dt>Because</dt><dd>{self.prose(stop(r.get("because")), where + " because", block=False)} <span class="refs">{refs}</span></dd>{avoid}</dl>'
                    f'<p class="how">{seen}</p>{code}</article>'))
        return out

    def go_on(self):
        """How to continue with Claude after reading."""
        t, home = self.target, str(Path.home())
        short = lambda path: str(path).replace(home, "~", 1) if str(path).startswith(home) else str(path)
        text = ("<p>Ask in the Claude session that made this page, and name the part: <code>explain case 1, step 3</code>, <code>risk 1 in the code</code>, <code>choice 2 in simpler words</code>. "
                "Or say in your own words how it works, and Claude tells you what is missing.</p>")
        later = f"<p>Start Claude in the repository and say: <code>read {html.escape(short(self.folder / 'page.json'))} and explain case 1, step 3</code>.</p>"
        if t.get("session"):
            command = html.escape(f"cd {short(t['repo'])} && claude --resume {t['session']}")
            later = (f'<p>This opens it again: <code class="command">{command}</code> <button type="button" class="copy" data-copy="{command}">Copy</button></p>'
                     f"<p>Claude Code deletes old sessions, after 30 days by default. Then:</p>{later}")
        text += f'<details><summary>That session is closed</summary><div class="folded">{later}</div></details>'
        return text

    BANNER = {
        "draft": ("draft", "Draft. A second agent is still checking the statements. Expect about 1 in 20 to be wrong until then."),
        "checked": ("ok", "A second agent checked the statements against the code."),
        None: ("draft", "Not checked. Only its writer has compared this page with the code."),
    }

    def banner(self, state):
        kind, text = self.BANNER[state]
        known, doubts = dict(self.names), list(self.absolute)
        fixed = [self.prose(x, "corrected", block=False) for x in self.page.get("corrected") or []]
        self.names, self.absolute = known, doubts  # a correction may name what turned out not to exist
        if state != "checked":
            fixed = []
        more = (f"<details><summary>{len(fixed)} statement{'s' if len(fixed) != 1 else ''} corrected since the draft</summary><ul class='folded'>"
                + "".join(f"<li>{x}</li>" for x in fixed) + "</ul></details>") if fixed else ""
        return f'<div class="banner {kind}"><p>{text}</p>{more}</div>'

    # ---- whole page

    def build(self, state=None, quiet=False):
        p, t = self.page, self.target
        self.shape(p, self.SHAPE, "page.json")
        if isinstance(p, dict) and "what" in p:
            self.shape(p["what"], fields("before now") if isinstance(p["what"], dict) else str, "what")
        if self.problems:
            print(f"NOT BUILT. {len(self.problems)} part(s) of page.json have the wrong form. Correct them first:")
            for x in self.problems:
                print(f"  - {x}")
            return 1
        title = self.get(p, "title", "title")
        self.cap(title, 14, "title")
        cards, terms = self.overview()
        big = self.map()
        self.frames = ""
        cases = self.example() if hasattr(self, "parts") else []
        choices, risks, also = self.choices(), self.risks(), self.also()
        unchecked = self.get(p, "not_checked", "not_checked", list)
        checks = "<ul>" + "".join(f"<li>{self.prose(x, 'not_checked', block=False)}</li>" for x in unchecked) + "</ul>"
        banner = self.banner(state)
        self.check_names()
        self.removed_code()
        groups = self.groups()  # last: it counts what the rest of the page shows

        legend = ('<p class="legend">Choose a step to see its code' + (", where <strong>+</strong> marks added and <strong>\u2212</strong> marks removed lines" if t["kind"] == "change" else "")
                  + ".<span class='keys'> The left and right arrow keys work too.</span></p>")
        what = {"change": t["label"], "area": "an area of the code", "project": "the whole project"}[t["kind"]]
        commit = f"{t['base'][:8]} to {t['head'][:8]}" if t["kind"] == "change" else t["head"][:8]
        whole = self.folder.parent / "project" / "page.html"
        up = '<a href="../project/page.html">Part of the whole project</a>' if t["kind"] != "project" and whole.exists() else ""

        # The sections: (id, title, html, what the contents list below it).
        text = lambda items: "".join(x[4] for x in items)
        lines = lambda items: [x[1:4] for x in items]
        sections = [("groups", {"change": "What is in this change", "area": "The files", "project": "The areas, in reading order"}[t["kind"]], groups, [])]
        purposes = sorted({x[0] for x in cases if x[0]})
        more = [("also", "Also worth knowing", "")] if also else []
        # Parts, reasons, risks and then the case: who stops after five minutes knows what matters most.
        if len(purposes) > 1:
            # Several purposes with a story of their own: one chapter each, so that nobody has to mix them.
            for g, key, *_ in cases:
                if not g:
                    self.bad(key.replace("-", " "), "needs 'group', because the cases belong to different groups.")
            sections.append(("how", "How the parts connect", big + terms, []))
            for n, g in enumerate(purposes, 1):
                mine = [[x for x in items if x[0] == g] for items in (choices, risks, cases)]
                titles = "Why it is built this way", "What could break", "Step by step"
                sections.append((f"purpose-{n}", f"{n}. {self.plain(p['groups'][g - 1].get('name'))}",
                                 "".join(f'<h3 class="part">{h}</h3>{legend if h == titles[2] and n == 1 else ""}{text(items)}' for h, items in zip(titles, mine) if items), [y for items in mine for y in lines(items)]))
            rest = [x for x in risks + choices if x[0] not in purposes]
            if rest or also:
                sections.append(("why", "For the whole change" if t["kind"] == "change" else "For all of it", text(rest) + also, lines(rest) + more))
        else:
            sections += [("how", "How the parts connect", big + terms, []), ("why", "Why it is built this way", text(choices) + also, lines(choices) + more),
                         ("break", "What could break", text(risks), lines(risks)), ("steps", "Step by step", legend + text(cases), lines(cases))]
        sections.append(("on", "Go on with Claude", f"{self.go_on()}<h3>Not checked</h3>{checks}", []))
        body = "".join(f'<section id="{key}"><h2>{name}</h2>{inner}</section>' for key, name, inner, _ in sections)
        fill = {"TITLE": html.escape(title), "SOURCE": html.escape(f"{repo_name(t)}, {what}"), "COMMIT": commit, "UP": up, "BANNER": banner, "CARDS": cards, "SECTIONS": body}

        # Count what the finished page shows, section by section. The code beside the steps is counted apart, because it is optional.
        page = (ASSETS / "page.html").read_text()
        body = re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: fill.get(m[1], m[0]), page[page.index("<main>"):page.index("</main>")])
        minutes = lambda seen: seen.words / WORDS_PER_MINUTE + seen.lines * SECONDS_PER_CODE_LINE / 60
        names = {"start": ("Overview", [])} | {key: (name, below) for key, name, _, below in sections}
        at = [(body.index(f'id="{key}"'), key) for key in names] + [(len(body), "")]
        open_risk = lambda label: re.sub(r"^(Risk .*?[.])", r"<b>\1</b>", label)
        nav, core, words, each, beside = "", 0, 0, [], minutes(Measure(self.frames))
        for (a, key), (b, _) in zip(at, at[1:]):
            seen = Measure("<div " + body[a:b])
            words, core = words + seen.words, core + minutes(seen)
            name, below = names[key]
            each.append(f"{html.unescape(name)} {minutes(seen):.1f}")
            long = f" <span>{round(minutes(seen))} min</span>" if minutes(seen) >= 0.75 else ""  # shorter parts carry no time
            nav += f'<a href="#{key}">{name}{long}</a>'
            nav += "".join(f'<a class="sub" href="#{i}">{open_risk(label) if status else label}</a>' for i, label, status in below)
        extra = MORE_MINUTES * max(0, len(purposes) - 1)
        aims = CORE_MINUTES[0] + extra, CORE_MINUTES[1] + extra + 0.5 * (state == "checked")  # corrections add words
        for name, took, (aim, limit), tip in (("page", core, aims, f"Now: {', '.join(each)}. Cut terms, repeated facts and steps in which nothing changes. Never cut a written reason or a risk to save length."),
                                              ("code beside the steps", beside, CODE_MINUTES, "Shorten 'more', or show fewer lines of code.")):
            text = f"the {name} takes {took:.1f} minutes. Aim for {aim}: that is about {math.ceil((took - aim) * WORDS_PER_MINUTE)} words less. {tip}"
            if took > limit:
                self.bad("length", text)
            elif took > aim + 0.2:
                self.notes.append(text)
        if self.problems:
            if not quiet:
                print(f"NOT BUILT. {len(self.problems)} problem(s):")
                for x in dict.fromkeys(self.problems):
                    print(f"  - {x}")
                if all(x.startswith("length") for x in self.problems):
                    self.doubts()
            return 1

        dialogs = "".join(f'<dialog id="{i}" aria-label="Code"><form method="dialog"><button>Close</button></form>{b}</dialog>'
                          for i, b in self.dialogs.values())
        fill |= {"MINUTES": str(max(1, round(core))), "CODE_MINUTES": str(max(1, round(beside))), "NAV": nav, "DIALOGS": dialogs,
                 "CSS": (ASSETS / "page.css").read_text(), "JS": (ASSETS / "page.js").read_text()}
        out = re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: fill[m[1]], (ASSETS / "page.html").read_text())
        (self.folder / "page.html").write_text(out)
        self.target.update(state=state, written_for=[t["base"], t["head"]])
        (self.folder / "target.json").write_text(json.dumps(self.target, indent=1))
        if quiet:
            return 0
        print(f"BUILT {self.folder / 'page.html'}")
        print(f"The page takes about {core:.1f} minutes ({words} words with all labels), the code beside the steps {beside:.1f} more. {len(t['files'])} files in {len(p['groups'])} groups.")
        if self.notes:
            print("Look at these once. They do not stop the build:")
            for x in self.notes:
                print(f"  - {x if not x.startswith('old:') else 'removed code that the page never mentions: ' + x}")
        self.doubts()
        # The page of the whole project links to the pages of its areas, so draw it again.
        if t["kind"] != "project" and whole.exists():
            other = Builder(whole.parent)
            other.build(other.target.get("state"), quiet=True)
        return 0

    def doubts(self):
        if self.absolute:
            print("One exception makes each of these sentences wrong. Try to find it:")
            for where, sentence in dict.fromkeys(self.absolute):
                print(f"  {where}: {sentence}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="do", required=True)
    s = sub.add_parser("start")
    s.add_argument("--repo", default=".")
    for flag in ("--pr", "--commit", "--branch", "--diff", "--area", "--out"):
        s.add_argument(flag)
    s.add_argument("--base", default="main")
    s.add_argument("--at", default="HEAD")
    s.add_argument("--files", nargs="+")
    s.add_argument("--notes", nargs="+")
    s.add_argument("--project", action="store_true")
    b = sub.add_parser("build")
    b.add_argument("folder")
    state = b.add_mutually_exclusive_group()
    state.add_argument("--draft", action="store_const", const="draft", dest="state")
    state.add_argument("--checked", action="store_const", const="checked", dest="state")
    args = ap.parse_args()
    if args.do == "start":
        start(args)
    else:
        sys.exit(Builder(args.folder).build(args.state))


if __name__ == "__main__":
    main()
