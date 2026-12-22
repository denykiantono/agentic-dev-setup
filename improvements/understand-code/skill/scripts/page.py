#!/usr/bin/env python3
"""Make one offline HTML page that teaches a change or an area of a codebase.

  page.py start --repo PATH --pr N|URL            a pull request
  page.py start --repo PATH --commit SHA          one commit or merge, against its first parent
  page.py start --repo PATH --branch NAME [--base main]
  page.py start --repo PATH --diff BASE..HEAD
  page.py start --repo PATH --area "How login works" --files 'app/Auth/*' routes/web.php [--at REF]
      Creates a work folder (default: ~/code-pages/<repo>/<name>/) with the facts and an empty page.json.
      The repository itself is only read.

  page.py build FOLDER
      Checks page.json, copies the code from Git and writes FOLDER/page.html.
      Prints every problem at once and writes nothing until all are fixed.

Needs Python 3.9 or later and git. Pull requests also need the GitHub CLI (gh), logged in.
"""
from __future__ import annotations

import argparse
import fnmatch
import html
from html.parser import HTMLParser
import json
import math
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import code_view  # noqa: E402
import map_view  # noqa: E402

ASSETS = Path(__file__).resolve().parent.parent / "assets"
WORDS_PER_MINUTE = 200
SECONDS_PER_CODE_LINE = 2
MAX_MINUTES = 15
REF = re.compile(r"^(old:)?([^\s:|\]]+):(\d+)(?:-(\d+))?$")
ABSOLUTE = re.compile(r"(?<!-)\b(always|never|only|every\w*|any\w*|all|none|no one|nobody|nothing|nowhere|each|must|cannot|impossible)\b(?!-)", re.I)
INLINE_REF = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")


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
        elif {"row", "paper", "map-list", "again", "folded"} & set(kinds):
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


def stop(text):
    """The parts of a risk end with a full stop."""
    text = str(text or "").strip()
    return text if not text or text[-1] in ".:!" else text + "."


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
        plain = ("-c", "color.ui=false", "-c", "core.quotePath=false")
        if args[0] == "diff":
            args = ("diff", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/", *args[1:])
        return run("git", "-C", self.path, *plain, *args, check=check)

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

    def changed_lines(self, base, head, path):
        """Line numbers added (in head) and removed (in base) for one file."""
        added, removed = set(), set()
        for line in self.git("diff", "-U0", "-M", base, head, "--", path).splitlines():
            hit = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
            if hit:
                a, an, b, bn = (int(x) if x is not None else 1 for x in hit.groups())
                removed.update(range(a, a + an))
                added.update(range(b, b + bn))
        return added, removed


# ---------------------------------------------------------------- start


STARTER = {
    "title": "", "what": "", "idea": "",
    "weak_spot": {"text": "", "risk": 1},
    "terms": [],
    "map": {"parts": [], "links": []},
    "walk": {"cases": []},
    "choices": [], "also": [], "risks": [], "recap": [],
    "not_explained": [], "not_checked": [], "made_up": [],
}


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "page"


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
        target.update(kind="change", github=github, name=f"pr-{number}", label=f"PR {number}: {pr['title']}",
                      base=repo.git("merge-base", base_tip, head).strip(), head=head)
        sources["pr"] = f"{pr['title']}\n\n{pr.get('body') or ''}"
        for n in sorted(set(re.findall(r"(?:fix(?:es|ed)?|close[sd]?|resolve[sd]?)\s+#(\d+)", sources["pr"], re.I))):
            issue = json.loads(run("gh", "api", f"repos/{github}/issues/{n}", check=False) or "{}")
            if issue.get("title"):
                sources[f"issue:{n}"] = f"{issue['title']}\n\n{issue.get('body') or ''}"
        for kind, path in (("comment", f"issues/{number}/comments"), ("review", f"pulls/{number}/comments")):
            for i, c in enumerate(json.loads(run("gh", "api", f"repos/{github}/{path}", check=False) or "[]"), 1):
                sources[f"{kind}:{i}"] = f"{c['user']['login']}: {c.get('body') or ''}"
    elif args.area:
        if not args.files:
            sys.exit("--area needs --files: the paths or patterns that make up the area.")
        head = repo.commit(args.at)
        every = repo.git("ls-tree", "-r", "--name-only", head).splitlines()
        chosen = [p for p in every if any(p == f or fnmatch.fnmatch(p, f) for f in args.files)]
        lost = [f for f in args.files if not any(p == f or fnmatch.fnmatch(p, f) for p in every)]
        if lost or not chosen:
            sys.exit(f"No file at {head[:8]} matches: {', '.join(lost or args.files)}")
        target.update(kind="area", name=slug(args.area), label=args.area, base=head, head=head, area=chosen)
    else:
        if args.commit:
            head = repo.commit(args.commit)
            if not repo.git("rev-list", "--parents", "-1", head).split()[1:]:
                sys.exit("This is the first commit, so there is nothing to compare it with. Use --area instead.")
            base, label = repo.commit(f"{head}^1"), repo.git("log", "-1", "--format=%s", head).strip()
            name = f"commit-{head[:8]}"
        elif args.branch:
            head = repo.commit(args.branch)
            base = repo.git("merge-base", args.base, head).strip()
            label, name = f"Branch {args.branch}", slug(args.branch)
        elif args.diff and ".." in args.diff:
            first, last = re.split(r"\.{2,3}", args.diff)
            base, head = repo.commit(first), repo.commit(last or "HEAD")
            label, name = f"{first} to {last or 'HEAD'}", slug(args.diff)
        else:
            sys.exit("Say what to explain: --pr, --commit, --branch, --diff or --area.")
        target.update(kind="change", name=name, label=label, base=base, head=head)

    if target["kind"] == "change":
        target["files"] = repo.changed_files(target["base"], target["head"])
        if not target["files"]:
            sys.exit("This change is empty. Check the base and the head.")
        for sha in repo.git("rev-list", "--reverse", f"{target['base']}..{target['head']}").split():
            sources[f"commit:{sha[:8]}"] = repo.git("log", "-1", "--format=%B", sha).strip()
    else:
        target["files"] = [{"path": p, "old": p, "status": "same", "added": 0, "deleted": 0} for p in target["area"]]

    root = Path(args.out).expanduser() if args.out else Path.home() / "code-pages" / Path(repo.path).name
    folder = (root / target["name"]).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "target.json").write_text(json.dumps(target, indent=1))
    (folder / "sources.json").write_text(json.dumps(sources, indent=1, ensure_ascii=False))
    if not (folder / "page.json").exists():
        (folder / "page.json").write_text(json.dumps(STARTER, indent=1))
    if target["kind"] == "change":
        (folder / "change.diff").write_text(repo.git("diff", "-M", target["base"], target["head"]))
    print(f"Folder:  {folder}\nHead:    {target['head']}")
    if target["kind"] == "change":
        print(f"Base:    {target['base']}")
    print(f"Files:   {len(target['files'])}")
    for f in target["files"]:
        size = f"+{f['added']} -{f['deleted']}" if target["kind"] == "change" else ""
        print(f"  {f['status']:<8} {f['path']}  {size}")
    print("Sources for quotes: " + ", ".join([*sources, "path:lines for a file", "commit:SHA for a commit message"]))


# ---------------------------------------------------------------- build


class Builder:
    def __init__(self, folder):
        self.folder = Path(folder).expanduser().resolve()
        self.target = json.loads((self.folder / "target.json").read_text())
        self.sources = json.loads((self.folder / "sources.json").read_text())
        try:
            self.page = json.loads((self.folder / "page.json").read_text())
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

    def bad(self, where, what):
        self.problems.append(f"{where}: {what}")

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
            self._changed[path] = self.repo.changed_lines(self.target["base"], self.target["head"], names[1]) if names else (set(), set())
            if names and names[0] != names[1]:
                self._changed[path] = (self._changed[path][0], set())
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
            a, _, b = piece.partition("-")
            mark.update(range(int(a), int(b or a) + 1))
        if mark - set(range(first, last + 1)):
            self.bad(where, f"mark {item['mark']} is outside {item['ref']}.")
        notes = {}
        for line, note in (item.get("notes") or {}).items():
            if not first <= int(line) <= last:
                self.bad(where, f"the note on line {line} is outside {item['ref']}.")
            notes[int(line)] = self.prose(note, f"{where}, note on line {line}", block=False)
        text = self.repo.text(self.target["base" if old else "head"], path)
        link = ""
        if self.target.get("github"):
            sha = self.target["base" if old else "head"]
            plain = "?plain=1" if path.endswith(".md") else ""
            link = f"https://github.com/{self.target['github']}/blob/{sha}/{path}{plain}#L{first}-L{last}"
        return code_view.block(path, text, first, last, mark, notes, self.marks(old, path), old, link)

    # ---- prose

    def prose(self, text, where, block=True):
        """Small Markdown: `code`, **bold**, lists, paragraphs and [[path:1-2|links to code]]."""
        if not isinstance(text, str) or not text.strip():
            self.bad(where, "is empty.")
            return ""
        bare = re.sub(r"`[^`]*`|\"[^\"]*\"|\[\[[^\]|]*(\|)?", " ", text)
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

    def name(self, code, where):
        """Remember names written as `code`, to confirm later that they exist in the repository."""
        if re.fullmatch(r"[A-Za-z_$@][\w$]*(?:(?:\.|::|->|\\|/)[\w$]+)*(?:\(\))?", code):
            for part in re.split(r"\.|::|->|\\|/|\(\)", code):
                if len(part) > 2:
                    self.names.setdefault(part.lstrip("$@"), where)

    def check_names(self):
        names = {n: w for n, w in self.names.items() if n not in set(self.page.get("made_up") or [])}
        if not names:
            return
        found = set()
        for sha in {self.target["head"], self.target["base"]}:
            flags = [x for n in names for x in ("-e", n)]
            found |= set(self.repo.git("grep", "-ohFw", *flags, sha, check=False).split("\n"))
        paths = " ".join(f["path"] + " " + f["old"] for f in self.target["files"])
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
        return f'<button type="button" class="ref" data-open="{self.dialogs[key][0]}">{label}</button>'

    def ref_label(self, ref):
        hit = REF.match(ref)
        path = hit[2]
        short = "/".join(path.split("/")[-2:])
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

    def overview(self):
        p = self.page
        self.cap(p.get("what"), 50, "what")
        self.cap(p.get("idea"), 45, "idea")
        spot = p.get("weak_spot") or {}
        self.cap(spot.get("text"), 45, "weak_spot")
        n = spot.get("risk")
        if not isinstance(n, int) or not 1 <= n <= len(p.get("risks") or []):
            self.bad("weak_spot", "'risk' must be the number of a risk in the list, starting at 1.")
        terms = p.get("terms") or []
        if len(terms) > 5:
            self.bad("terms", "has more than 5 entries. Keep the ones the reader cannot do without.")
        cards = [
            ("What it does", self.prose(p.get("what"), "what"), ""),
            ("The main idea", self.prose(p.get("idea"), "idea"), ""),
            ("Look closely here", self.prose(spot.get("text"), "weak_spot")
             + f'<p><a href="#risk-{n}">See the details</a></p>', "warn"),
        ]
        out = '<div class="cards">' + "".join(
            f'<div class="card {c}"><h2>{t}</h2>{b}</div>' for t, b, c in cards) + "</div>"
        extra = ""
        if terms:
            rows = "".join(f"<dt>{self.prose(self.get(t, 'term', 'terms'), 'terms', block=False)}</dt>"
                           f"<dd>{self.prose(self.get(t, 'meaning', 'terms'), 'terms', block=False)}</dd>" for t in terms)
            extra = f'<div class="terms"><h3>Words this project uses</h3><dl>{rows}</dl></div>'
        return out, extra

    def map(self):
        m = self.page.get("map") or {}
        parts, links = m.get("parts") or [], m.get("links") or []
        if not 3 <= len(parts) <= 9:
            self.bad("map", f"has {len(parts)} parts. Use 3 to 9.")
        ids = {}
        for i, part in enumerate(parts, 1):
            where = f"map part {part.get('name') or i}"
            ids[self.get(part, "id", where)] = part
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
            map_view.draw(parts, links, small=True)
        except map_view.Problem as e:
            self.bad("map", str(e))
            return ""
        self.map_small = lambda here, came: map_view.draw(parts, links, small=True, here=here, came=came)
        rows = []
        for i, part in ids.items():
            button = lambda thing, words: f'<button type="button" class="ref" data-open="{thing["open"]}">{html.escape(words)}</button>' if thing.get("open") else html.escape(words)
            sends = "".join(f"<li>to {html.escape(ids[l['to']]['name'])}: {button(l, l['label'])}</li>" for l in links if l["from"] == i)
            state = "outside this code" if part.get("outside") else part.get("state")
            rows.append(f"<li><strong>{button(part, part['name'])}</strong>{f' ({state})' if state else ''}: {html.escape(part['does'])}"
                        + (f"<ul>{sends}</ul>" if sends else "") + "</li>")
        return (f'<figure class="map">{big}<ul class="map-list">{"".join(rows)}</ul></figure>'
                '<p class="legend">Boxes and arrow labels open their code. Links to code are optional.</p>')

    def state(self, ref):
        """Was the code behind this part added or changed by this change."""
        if self.target["kind"] != "change":
            return ""
        old, path, first, last = self.ref(ref, "map")
        if old:
            return "removed"
        added = self.marks(False, path) & set(range(first, last + 1))
        code = [n for n, row in enumerate(rows_of(self.repo.text(self.target["head"], path)), 1)
                if first <= n <= last and row.strip()]
        if code and len(added & set(code)) == len(code):
            return "new"
        return "changed" if added else ""

    def walk(self):
        cases = (self.page.get("walk") or {}).get("cases") or []
        if len(cases) != 2:
            self.bad("walk", f"has {len(cases)} cases. It needs exactly 2: the main one, and one that differs or goes wrong.")
            return "", ""
        frames, states, total = [], [], [0, 0]
        for c, case in enumerate(cases):
            where = f"case {c + 1}"
            self.get(case, "name", where)
            self.cap(case.get("name"), 8, f"{where} name")
            self.get(case, "outcome", where)
            self.cap(case.get("outcome"), 20, f"{where} outcome")
            if c and case.get("outcome") == cases[0].get("outcome"):
                self.bad(where, "ends like case 1. Pick a case with a different outcome.")
            steps = self.get(case, "steps", where, list)
            split = case.get("splits_at", 1) if c else 1
            if c and (not isinstance(split, int) or not 1 <= split <= len(states)):
                self.bad(where, f"'splits_at' must be the step of case 1 where the two part ways, 1 to {len(states)}.")
                split = 1
            if c == 0 and not 4 <= len(steps) <= 9:
                self.bad(where, f"has {len(steps)} steps. Use 4 to 9.")
            if case.get("evidence") not in ("run", "read"):
                self.bad(where, "'evidence' must be 'run' (values seen in a real run) or 'read' (worked out from the code).")
            if case.get("evidence") == "run":
                self.get(case, "command", where)
            now = dict(states[split - 2]) if c and split > 1 else {}
            changed_start = {k: str(v) for k, v in (case.get("start_values") or {}).items()}
            now.update(changed_start)
            total[c] = split - 1 + len(steps)
            before = cases[0]["steps"][split - 2].get("part") if c and split > 1 else None
            for s, step in enumerate(steps, split):
                spot = f"{where} step {s}"
                part, came = self.get(step, "part", spot), step.get("from", before)
                for x in (part, step.get("from")):
                    if x and x not in self.parts:
                        self.bad(spot, f"'{x}' is not a part of the map.")
                if came and part != came and not any({l.get("from"), l.get("to")} == {came, part} for l in self.links):
                    self.bad(spot, f"no arrow connects '{came}' and '{part}'. Add the arrow, or name the part this step comes from with 'from'. When the work only returns to this part, name the part itself.")
                shows = self.get(step, "show", spot, list)
                values = {k: str(v) for k, v in (step.get("values") or {}).items()}
                if not 1 <= len(values) <= 5:
                    self.bad(spot, f"has {len(values)} values. Show 1 to 5: what this step changes or uses.")
                was = dict(now)
                now.update(values)
                kind = step.get("evidence") or case.get("evidence")
                body = ""
                if s == split:
                    body += f'<p class="situation"><strong>The example.</strong> {self.prose(case.get("situation"), where, block=False)}</p>'
                body += self.prose(step.get("say"), spot)
                if c and s == split:
                    keys = [*cases[0]["steps"][split - 1].get("values", {}), *changed_start, *values]
                    body += self.versus(states[split - 1], now, keys, cases, kind, spot)
                else:
                    body += self.values_table(values, was if s > 1 else None, kind)
                if s == split + len(steps) - 1:
                    lesson = self.get(case, "lesson", where)
                    body += f'<p class="outcome"><strong>How it ends.</strong> {self.prose(case.get("outcome"), where, block=False)}</p>'
                    body += f'<p class="lesson"><strong>What this shows.</strong> {self.prose(lesson, where, block=False)}</p>'
                    if kind == "run" and case.get("command"):
                        body += f'<p class="how">How it was run: {self.prose(stop(case["command"]), where + " command", block=False)}</p>'
                code = "".join(self.excerpt(x, spot) for x in shows)
                small = self.map_small(part, came) if hasattr(self, "map_small") and part in self.parts else ""
                total_lines = sum((lambda r: int(r[4] or r[3]) - int(r[3]) + 1)(REF.match(x.get("ref", ""))) for x in shows if REF.match(x.get("ref", "")))
                if total_lines > 40:
                    self.bad(spot, f"shows {total_lines} lines of code. Use at most 40 so it fits beside the text.")
                place = html.escape(self.parts.get(part, {}).get("name", ""))
                mark = '<p class="split">From here the two cases differ.</p>' if c and s == split else ""
                frames.append(
                    f'<article class="frame" data-case="{c + 1}" data-step="{s}" id="case-{c + 1}-step-{s}">'
                    f'<p class="count"><strong class="paper">Case {c + 1}: {html.escape(case.get("name", ""))}</strong> <strong>Step {s} of {{total{c}}}</strong> <span>in <code>{place}</code></span></p>'
                    f'<div class="small-map">{small}</div>'
                    f'<div class="beside"><div class="say">{mark}<h3 tabindex="-1">{self.prose(self.get(step, "title", spot), spot + " title", block=False)}</h3>{body}</div>'
                    f'<div class="code">{code}</div></div><p class="again"><button type="button" class="button">Next step</button></p></article>')
                states.append(dict(now)) if c == 0 else None
                before = part
        text = "".join(frames)
        for c in (0, 1):
            text = text.replace(f"{{total{c}}}", str(total[c]))
        split = cases[1].get("splits_at", 1)
        tabs = "".join(
            f'<button type="button" class="case" data-go="case-{c + 1}-step-{1 if c == 0 else split}">Case {c + 1}: {html.escape(case.get("name", ""))}</button>'
            for c, case in enumerate(cases))
        return tabs, text

    CAPTION = {"run": "seen in a real run", "read": "worked out by reading, not run"}

    def values_table(self, values, was, kind):
        rows = ""
        for k, v in values.items():
            old = (was or {}).get(k)
            note = "" if old is None else " <em>as before</em>" if old == v else f" <em>was {html.escape(old)}</em>"
            rows += (f'<tr{" class=fresh" if old not in (None, v) else ""}><th scope="row">{html.escape(k)}</th>'
                     f"<td>{html.escape(v)}{note}</td></tr>")
        return f'<table class="values"><caption>The example now, {self.CAPTION.get(kind, "")}</caption>{rows}</table>'

    def versus(self, first, second, keys, cases, kind, where):
        """Both cases together: what differs right after this step, and how each one ends."""
        keys = [k for k in dict.fromkeys(keys) if first.get(k) != second.get(k)]
        if not keys:
            self.bad(where, "both cases have the same values here. Show a value that differs.")
        for k in keys:
            if (k in first) != (k in second):
                self.bad(where, f"the value '{k}' is known in one case only. Give it in both, or show its starting value in an earlier step.")
        heads = "".join(f'<th scope="col">Case {i}: {html.escape(c.get("name", ""))}</th>' for i, c in enumerate(cases, 1))
        rows = "".join(f'<tr><th scope="row">{html.escape(k)}</th><td>{html.escape(first.get(k, ""))}</td>'
                       f'<td>{html.escape(second.get(k, ""))}</td></tr>' for k in keys)
        ends = "".join(f'<td class="end">{self.prose(c.get("outcome"), f"case {i} outcome", block=False)}</td>' for i, c in enumerate(cases, 1))
        return (f'<table class="versus"><caption>Both cases, {self.CAPTION.get(kind, "")}</caption><tr><td></td>{heads}</tr>{rows}'
                f'<tr><th scope="row">How it ends</th>{ends}</tr></table>')

    def choices(self):
        items = self.page.get("choices") or []
        if not 2 <= len(items) <= 5:
            self.bad("choices", f"has {len(items)} entries. Use 2 to 5.")
        out = ""
        for i, item in enumerate(items, 1):
            where = f"choice {i}"
            title = self.prose(self.get(item, "title", where), where + " title", block=False)
            reason = self.get(item, "reason", where, dict)
            why = self.prose(reason.get("text"), where + " reason", block=False)
            if reason.get("from") == "stated":
                origin = self.quoted(reason, where)
            elif reason.get("from") == "guess":
                origin = '<span class="tag guess">Our guess</span> Nobody wrote this reason down. We read it from the code.'
            elif reason.get("from") == "unknown":
                origin = '<span class="tag guess">Reason unknown</span> Nobody wrote it down, and the code does not show it. This is only what the choice gains.'
            else:
                origin = ""
                self.bad(where, "reason 'from' must be 'stated', 'guess' or 'unknown'.")
            other = self.get(item, "instead", where, dict)
            option = self.prose(self.get(other, "option", where), where + " option", block=False)
            cost = self.prose(self.get(other, "cost", where), where + " cost", block=False)
            shows = item.get("show") or []
            if not shows and "[[" not in str(item.get("say")):
                self.bad(where, "needs 'show', or a [[path:1-2|link]] in 'say' to code that the page already shows.")
            code = "".join(self.excerpt(x, where) for x in shows)
            out += (f'<article class="choice" id="choice-{i}"><h3>{title}</h3><div class="{"beside" if shows else "alone"}"><div class="say">'
                    f'{self.prose(item.get("say"), where)}'
                    f'<dl class="why"><dt>Why this way</dt><dd>{why}<p class="origin">{origin}</p></dd>'
                    f"<dt>What else could be done</dt><dd>{option}</dd><dt>What that would cost</dt><dd>{cost}</dd></dl></div>"
                    f'<div class="code">{code}</div></div></article>')
        return out + self.also()

    def also(self):
        """Smaller decisions, rules and limits, one line each."""
        items = self.page.get("also", False)
        if items is False:
            return ""
        if not isinstance(items, list) or not 3 <= len(items) <= 5:
            self.bad("also", "needs 3 to 5 facts, or the value false to leave it out.")
            return ""
        rows = ""
        for i, text in enumerate(items, 1):
            if "[[" not in str(text):
                self.bad(f"also {i}", "needs a [[path:1-2|link]] to the lines that show it.")
            self.cap(text, 35, f"also {i}")
            rows += f"<li>{self.prose(text, f'also {i}', block=False)}</li>"
        return f'<article class="choice" id="also"><h3>Also worth knowing</h3><ul>{rows}</ul></article>'

    def quoted(self, reason, where):
        source, quote = self.get(reason, "source", where), self.get(reason, "quote", where)
        flat = lambda s: re.sub(r"[\s*#/`>\"']+", " ", s).strip().lower()
        label, text = source, self.sources.get(source)
        if REF.match(source):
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
            label = {"pr": "the pull request"}.get(source, html.escape(source.replace(":", " ")))
        if not text:
            self.bad(where, f"source '{source}' was not found. Known: {', '.join(self.sources) or 'none'}, commit:<sha>, or path:10-20.")
        elif flat(quote) not in flat(text):
            self.bad(where, f"the quote is not in {source}. Copy it word for word.")
        return f'<span class="tag stated">Stated</span> in {label}: <q>{html.escape(quote)}</q>'

    def risks(self):
        items = self.page.get("risks") or []
        if not 2 <= len(items) <= 5:
            self.bad("risks", f"has {len(items)} entries. Use 2 to 5, most serious first.")
        out = ""
        for i, r in enumerate(items, 1):
            where = f"risk {i}"
            status = r.get("status")
            if status not in ("not handled", "partly handled", "handled"):
                self.bad(where, "'status' must be 'not handled', 'partly handled' or 'handled'.")
            if r.get("evidence") not in ("run", "read"):
                self.bad(where, "'evidence' must be 'run' or 'read'.")
            seen = "Seen in a real run." if r.get("evidence") == "run" else "Worked out by reading the code."
            refs = " ".join(self.opener(x, self.ref_label(x), where) for x in self.get(r, "refs", where, list) if self.ref(x, where))
            code = "".join(self.excerpt(x, where, limit=15) for x in r.get("show") or [])
            out += (f'<article class="risk {str(status).split()[0]}" id="risk-{i}"><h3>Risk {i}. {self.prose(self.get(r, "title", where), where + " title", block=False)}'
                    f' <span class="tag {str(status).split()[0]}">{html.escape(str(status)).capitalize()}</span></h3>'
                    f'<dl><dt>When</dt><dd>{self.prose(stop(r.get("when")), where + " when", block=False)}</dd>'
                    f'<dt>Then</dt><dd>{self.prose(stop(r.get("then")), where + " then", block=False)}</dd>'
                    f'<dt>Because</dt><dd>{self.prose(stop(r.get("because")), where + " because", block=False)} <span class="refs">{refs}</span></dd></dl>'
                    f'<p class="how">{seen}</p>{code}</article>')
        return out

    def recap(self):
        items = self.page.get("recap")
        if items is False:
            return ""
        if not isinstance(items, list) or not 3 <= len(items) <= 5:
            self.bad("recap", "needs 3 to 5 entries, or the value false to leave it out.")
            return ""
        out = ""
        for i, item in enumerate(items, 1):
            cue, short = self.get(item, "cue", f"recap {i}"), self.get(item, "short", f"recap {i}")
            if re.match(r"why\b", str(cue).strip(), re.I):
                self.bad(f"recap {i}", "starts with 'Why'. Reasons belong to the choices, where they are marked as stated or guessed. Name what happens instead.")
            self.cap(short, 60, f"recap {i}")
            out += (f"<details><summary>{self.prose(cue, f'recap {i}', block=False)}</summary>"
                    f"{self.prose(short, f'recap {i}')}</details>")
        return out

    def files(self):
        skipped = self.page.get("not_explained") or []
        rows, partly, left, full = "", {}, {}, 0
        for f in self.target["files"]:
            sides = {(False, f["path"]), (True, f["old"])}
            shown = bool(sides & (self.used.keys() | self.boxed))
            # A pattern is for files that are not on the page. A file that is on it has to be named itself.
            why = next((s.get("why") for s in skipped if f["path"] == s.get("files", "") or not shown and fnmatch.fnmatch(f["path"], s.get("files", ""))), None)
            share = 0 if shown and not sides & self.used.keys() else self.share(f) if shown else None
            if share is not None and share < 40 and not why:
                self.bad("coverage", f"{f['path']}: the page explains only {share}% of it. Say in not_explained what the rest does, or explain it.")
            if not shown and not why:
                self.bad("coverage", f"{f['path']} is not on the page. Explain it, or add it to not_explained with a reason.")
            if self.target["kind"] == "change":
                size = f"+{f['added']} \u2212{f['deleted']}" if f["added"] or f["deleted"] else "no text lines"
                if f["status"] in ("new", "deleted", "renamed"):
                    size = f"{f['status']}, {size}"
            else:
                size = ""
            row = f"<li><code>{html.escape(f['path'])}</code> <span>{size}</span></li>"
            if shown and not why:
                rows += row
                full += 1
            else:
                (partly if shown else left).setdefault(why or "", []).append(row)
        for s in skipped:
            if not any(fnmatch.fnmatch(f["path"], s.get("files", "")) for f in self.target["files"]):
                self.bad("not_explained", f"'{s.get('files')}' matches no file.")
        def groups(title, some):
            return f"<h3>{title}</h3>" + "".join(
                f"<div class='group'><ul class='files'>{''.join(r)}</ul><p>{self.prose(why, 'not_explained', block=False) if why else ''}</p></div>" for why, r in some.items()) if some else ""
        done = f"<details><summary>Files explained on this page: {full}</summary><ul class='files folded'>{rows}</ul></details>" if rows else ""
        return groups("Only partly explained", partly) + groups("Not explained", left) + done

    def share(self, f):
        """How much of the changed code the page points at, in percent. None when there is little to point at."""
        added = self.marks(False, f["path"])
        return round(100 * len(added & self.used.get((False, f["path"]), set())) / len(added)) if len(added) >= 5 else None

    # ---- whole page

    def build(self):
        p, t = self.page, self.target
        title = self.get(p, "title", "title")
        self.cap(title, 14, "title")
        cards, terms = self.overview()
        big = self.map()
        tabs, frames = self.walk() if hasattr(self, "parts") else ("", "")
        choices, risks, recap = self.choices(), self.risks(), self.recap()
        unchecked = self.get(p, "not_checked", "not_checked", list)
        checks = "<ul>" + "".join(f"<li>{self.prose(x, 'not_checked', block=False)}</li>" for x in unchecked) + "</ul>"
        files = self.files()
        self.check_names()

        legend = ("In the code, <strong>+</strong> marks added and <strong>\u2212</strong> marks removed lines. " if t["kind"] == "change" else "") + \
            "Bold lines with a bar matter most. The arrow keys also change the step."
        recap = f'<section id="recap"><h2>Tell it back</h2><p>Say each part in your own words, then open it to compare. Nothing is scored.</p>{recap}</section>' if recap else ""
        what = f"{t['label']}" if t["kind"] == "change" else "An area of the code"
        commit = f"{t['base'][:8]} to {t['head'][:8]}" if t["kind"] == "change" else t["head"][:8]
        fill = {
            "TITLE": html.escape(title), "SOURCE": html.escape(f"{Path(t['repo']).name}, {what}"), "COMMIT": commit,
            "CARDS": cards, "MAP": big, "TERMS": terms, "LEGEND": legend, "TABS": tabs, "FRAMES": frames,
            "CHOICES": choices, "RISKS": risks, "FILES": files, "UNCHECKED": checks, "RECAP": recap,
        }
        # Count what the finished page shows, section by section.
        body = (ASSETS / "page.html").read_text()
        body = re.sub(r"\{\{([A-Z]+)\}\}", lambda m: fill.get(m[1], m[0]), body[body.index("<main>"):body.index("</main>")])
        names = {"start": "Overview", "walk": "Follow one example", "why": "Why it is built this way", "break": "What could break",
                 "recap": "Tell it back", "files": "Files and limits"}
        at = [(body.index(f'id="{key}"'), key) for key in names if f'id="{key}"' in body] + [(len(body), "")]
        nav, words, lines, total = "", 0, 0, 0
        for (a, key), (b, _) in zip(at, at[1:]):
            seen = Measure("<div " + body[a:b])
            minutes = seen.words / WORDS_PER_MINUTE + seen.lines * SECONDS_PER_CODE_LINE / 60
            words, lines, total = words + seen.words, lines + seen.lines, total + minutes
            nav += f'<a href="#{key}">{names[key]} <span>{max(1, round(minutes))} min</span></a>'
        total += 20 / WORDS_PER_MINUTE  # the section bar
        if total > MAX_MINUTES:
            self.bad("length", f"takes {total:.2f} minutes ({words} words with all labels, {lines} code lines). The limit is {MAX_MINUTES}. Cut at least {math.ceil((total - MAX_MINUTES) * WORDS_PER_MINUTE)} words, or one code line for each 7 words. Start with the least useful part.")
        if self.problems:
            print(f"NOT BUILT. {len(self.problems)} problem(s):")
            for x in dict.fromkeys(self.problems):
                print(f"  - {x}")
            if all(x.startswith("length") for x in self.problems):
                self.doubts()
            return 1

        dialogs = "".join(f'<dialog id="{i}" aria-label="Code"><form method="dialog"><button>Close</button></form>{b}</dialog>'
                          for i, b in self.dialogs.values())
        fill |= {"MINUTES": str(max(1, round(total))), "NAV": nav, "DIALOGS": dialogs,
                 "CSS": (ASSETS / "page.css").read_text(), "JS": (ASSETS / "page.js").read_text()}
        out = re.sub(r"\{\{([A-Z]+)\}\}", lambda m: fill[m[1]], (ASSETS / "page.html").read_text())
        (self.folder / "page.html").write_text(out)
        print(f"BUILT {self.folder / 'page.html'}")
        print(f"About {total:.1f} minutes: {words} words with all labels, {lines} code lines. "
              f"{len(t['files'])} files accounted for, {len(self.dialogs)} code links.")
        self.doubts()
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
    b = sub.add_parser("build")
    b.add_argument("folder")
    args = ap.parse_args()
    if args.do == "start":
        start(args)
    else:
        sys.exit(Builder(args.folder).build())


if __name__ == "__main__":
    main()
