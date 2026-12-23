#!/usr/bin/env python3
"""Checks of the page builder. Makes a small made-up repository in a temporary folder and touches nothing else.

  python3 tests/run.py        needs Python 3 and Git, no network, no browser
"""
import copy, io, json, os, re, subprocess, sys, tempfile, tokenize
from pathlib import Path

PAGE = Path(__file__).resolve().parent.parent / "skill/scripts/page.py"
wrong = 0


def ok(good, what, more=""):
    global wrong
    wrong += not good
    print(("ok     " if good else "WRONG  ") + what + ("" if good else f"\n       {more}"))


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.org", "-c", "commit.gpgsign=false", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def page(*args, **env):
    done = subprocess.run([sys.executable, str(PAGE), *map(str, args)], capture_output=True, text=True, env={**os.environ, **env})
    return done.returncode, done.stdout + done.stderr


def write(repo, files):
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)


PAY = '''def pay(order, amount):
    """Take the money for one order."""
    row = find(order)
    if row:
        return "already paid"
    charge(order, amount)
    save(order)
    return "paid"
'''
OLD = '''def pay(order, amount):
    log(order)
    charge(order, amount)
    return "paid"
'''


def old_python(path):
    """Lines that Python before 3.12 cannot read: inside the braces of an f-string, a backslash or the same quotes."""
    if sys.version_info < (3, 12):
        return []
    open_, found = [], []
    for k in tokenize.generate_tokens(io.StringIO(path.read_text()).readline):
        name = tokenize.tok_name[k.type]
        if open_ and name in ("STRING", "FSTRING_START") and (k.string.lstrip("rbfuRBFU")[:1] == open_[-1][0] and len(open_[-1]) == 1 or "\\" in k.string):
            found.append(k.start[0])
        if name == "FSTRING_START":
            open_.append(k.string.lstrip("rbfuRBFU"))
        elif name == "FSTRING_END":
            open_.pop()
    return found


def sample():
    return {
        "title": "An order is paid once",
        "why": {"from": "stated", "text": "Customers were charged twice.", "source": "commit:HEAD", "quote": "customers were charged twice"},
        "what": "`pay` looks for an earlier payment first.", "idea": "Look, then charge, then save.",
        "weak_spot": {"text": "Two clicks at once are both charged.", "risk": 1}, "terms": [],
        "groups": [{"name": "Paying once", "say": "Stops a second payment.", "files": ["shop/pay.py"], "read": "closely", "risk": 1},
                   {"name": "Tests", "say": "One click.", "files": ["tests/*"], "read": "skip"},
                   {"name": "Look", "say": "A new colour <b>here</b>.", "files": ["*.css"], "read": "skip", "note": "Not mentioned in the commit."}],
        "map": {"parts": [{"id": "pay", "name": "pay", "does": "takes the money once", "ref": "shop/pay.py:1-8", "at": [1, 1]},
                          {"id": "find", "name": "find", "does": "looks for a payment", "ref": "shop/bank.py:1-2", "at": [2, 1]},
                          {"id": "bank", "name": "Bank", "does": "moves the money", "outside": True, "at": [3, 1]}],
                "links": [{"from": "pay", "to": "find", "label": "order", "ref": "shop/pay.py:3"},
                          {"from": "find", "to": "bank", "label": "amount", "ref": "shop/pay.py:6"}]},
        "cases": [{"name": "One click", "situation": "Order 7 costs 20.", "evidence": "read", "outcome": "Paid once.",
                   "steps": [{"part": "pay", "title": "The order arrives", "say": "`pay` gets the order.", "show": [{"ref": "shop/pay.py:1-3", "mark": "3"}], "values": {"rows": "0"}},
                             {"part": "find", "title": "Nothing is found", "say": "There is no row yet.", "more": "So it goes on.", "show": [{"ref": "shop/bank.py:1-2"}], "values": {"rows": "0", "charged": "20"}}],
                   "lesson": "The row decides."},
                  {"name": "Two clicks", "splits_at": 2, "shows_risk": 1, "situation": "Both clicks look first.", "evidence": "read", "outcome": "Charged twice.",
                   "steps": [{"part": "find", "title": "Both find nothing", "say": "Neither row exists yet.", "show": [{"ref": "shop/pay.py:3-6", "mark": "6"}], "values": {"rows": "0", "charged": "40"}}]}],
        "risks": [{"title": "Two clicks at once", "status": "not handled", "evidence": "read", "when": "two requests look at the same time", "then": "both charge",
                   "because": "nothing locks the order", "avoid": "Let the database refuse a second row.", "refs": ["shop/pay.py:3-7"]}],
        "choices": [{"title": "Look before charging", "say": "The row is the memory.", "show": [{"ref": "shop/pay.py:3-5"}],
                     "reason": {"from": "stated", "text": "The brief asks for it.", "source": "notes:brief.md", "quote": "never charge twice"}}],
        "also": [], "not_checked": ["The real bank."], "made_up": [], "corrected": ["It said that `lock_order` is called. In fact there is no lock."],
    }


def slips(repo, out, folder, build, refused):
    """What a writer gets wrong is reported in words, never as a crash."""
    refused("a list where an object belongs", lambda p: p["cases"][0]["steps"][0].update(values=["rows"]), "steps 1, values: should be an object")
    refused("a mark that is no line", lambda p: p["cases"][0]["steps"][0]["show"][0].update(mark="line 3"), "should be lines such as")
    refused("a note on two lines", lambda p: p["cases"][0]["steps"][0]["show"][0].update(notes={"1-2": "both"}), "needs the number of one line")
    refused("an empty status", lambda p: p["risks"][0].update(status=""), "'status' must be")
    refused("a link that is not complete", lambda p: p.update(idea="See [[shop/pay.py|here]]."), "link that is not complete")
    refused("a quote with the wrong lines", lambda p: p["choices"][0]["reason"].update(source="shop/pay.py:1", quote="already paid"), "It is in lines 5-5")
    refused("a file named by two groups", lambda p: p["groups"][1]["files"].append("shop/pay.py"), "an earlier group already has")
    refused("a list in a risk", lambda p: p["risks"][0].update(avoid=["Lock it."]), "risks 1, avoid: should be a text, not a list")
    refused("yes where a number belongs", lambda p: p["weak_spot"].update(risk=True), "should be a whole number, not true or false")
    code, said, _ = build(lambda p: p["cases"][0]["steps"][0].update(values=None, more=None))
    ok("Traceback" not in said, "an empty field counts as missing", said)
    refused("a long quote", lambda p: (p["why"].update(source="notes:long.md", quote="so " * 40)), "why quote: has 40 words")
    code, said, _ = build(lambda p: (p["map"]["parts"][0].update(name="a name that is much too long for a box"), p["map"]["links"][0].update(label="a label that is much too long for any arrow")))
    ok(code == 1 and "is too long for its box" in said and "the arrow label" in said, "two faults in the map are reported together", said)
    code, said, html = build(lambda p: p["cases"][0].update(evidence="run", command="Run `pay`.") or p["cases"][0]["steps"][1].update(evidence="read"))
    ok(code == 0 and "This step: worked out by reading, not run." in html, "a step that was only read says so", said)
    code, said, html = build(lambda p: p.update(made_up=["Stripe.Charge"], idea="Like `Stripe.Charge`, see `look.css`."))
    ok(code == 0, "an outside name with a dot, and a file of the repository, are accepted", said)
    for f in sorted(PAGE.parent.glob("*.py")):
        ok(not old_python(f), f"{f.name} also runs on Python before 3.12", old_python(f))


def names(tmp):
    """A second repository, with a renamed file and awkward names."""
    repo, out = tmp / "other/shop", tmp / "pages"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    body = [f"line_{i} = {i}" for i in range(1, 31)]
    write(repo, {"old_name.py": "\n".join(body) + "\n", "app/[id]/my page.tsx": "export const a = 1\n", "Makefile": "all:\n\ttrue\n"})
    git(repo, "add", "."); git(repo, "commit", "-qm", "Start")
    git(repo, "checkout", "-qb", "feature")
    body[19] = "line_20 = 0"
    git(repo, "mv", "old_name.py", "new_name.py")
    write(repo, {"new_name.py": "\n".join(body) + "\n", "app/[id]/my page.tsx": "export const a = 2\n"})
    git(repo, "add", "."); git(repo, "commit", "-qm", "Rename")
    git(repo, "checkout", "-q", "main")
    write(repo, {"later.py": "x = 1\n"}); git(repo, "add", "."); git(repo, "commit", "-qm", "Later on main")
    for d in ("a", "b"):
        write(tmp, {f"{d}/PROGRESS.md": f"notes of {d}\n"})
    code, said = page("start", "--repo", repo, "--diff", "main...feature", "--out", out, "--notes", tmp / "a/PROGRESS.md", tmp / "b/PROGRESS.md")
    ok(code == 0 and "later.py" not in said, "three dots compare with the point where the two went apart", said)
    ok("notes:a/PROGRESS.md" in said and "notes:b/PROGRESS.md" in said, "two notes with the same name are both kept", said)
    folder = next(out.glob("*"))
    page_ = sample() | {"why": {"from": "unknown", "text": "Nobody said."}, "idea": "See [[app/[id]/my page.tsx:1|the page]].", "what": "A new name."}
    page_["groups"] = [{"name": "All", "say": "Everything.", "files": ["new_name.py", "app/[id]/*"], "read": "closely"}]
    part = lambda i, ref, x: {"id": i, "name": i, "does": "holds lines", "ref": ref, "at": [x, 1]}
    page_["map"] = {"parts": [part("new", "new_name.py:1-10", 1), part("mid", "new_name.py:18-22", 2), part("old", "old:old_name.py:1-10", 3)],
                    "links": [{"from": "new", "to": "mid", "label": "lines", "ref": "new_name.py:1"}, {"from": "mid", "to": "old", "label": "lines", "ref": "new_name.py:20"}]}
    step = lambda part, ref: {"part": part, "title": "A step", "say": "It is read.", "show": [{"ref": ref}], "values": {"a": ref}}
    page_["cases"] = [{"name": "One", "situation": "Now.", "evidence": "read", "outcome": "Done.", "steps": [step("new", "new_name.py:1-3"), step("mid", "new_name.py:19-21")]}]
    page_["risks"][0]["refs"] = page_["choices"][0]["show"] = ["new_name.py:20"]
    page_["choices"][0] |= {"show": [{"ref": "app/[id]/my page.tsx:1"}], "reason": {"from": "guess", "text": "Simple."}}
    page_["corrected"] = []
    (folder / "page.json").write_text(json.dumps(page_))
    code, said = page("build", folder)
    html = (folder / "page.html").read_text() if code == 0 else ""
    ok(code == 0 and "the page</button>" in html, "a path with brackets and spaces can be shown and linked", said)
    ok(html.count('class="row added"') and 'line_1 = 1' not in "".join(re.findall(r'<div class="row added".*?</div>', html)), "in a renamed file only the changed line is marked as added")
    ok("old:old_name.py lines 20" in said, "and its removed line is reported", said)
    boxes = re.findall(r'<g class="box ([^"]*)"', html)
    ok(boxes == ["", "changed", "before the change"], "the map says what is changed and what is old code", boxes)
    home = tmp / "home"
    for r in (tmp / "shop", repo):
        page("start", "--repo", r, "--project", HOME=str(home))
    ok(len(list((home / "code-pages").iterdir())) == 2, "two repositories with the same name get two folders")
    again = lambda: page("start", "--repo", repo, "--project", "--at", "HEAD~1", HOME=str(home))[1]
    ok("was written for" not in again(), "an empty page.json is not called old")
    for f in (home / "code-pages").glob("*/project/page.json"):
        f.write_text(json.dumps(page_))
    page("start", "--repo", repo, "--project", HOME=str(home))
    ok("was written for" in page("start", "--repo", repo, "--project", HOME=str(home))[1], "a page.json for another commit is pointed out, every time")
    write(tmp, {"x/docs/N.md": "x", "y/docs/N.md": "y"})
    code, said = page("start", "--repo", repo, "--diff", "main..feature", "--out", out, "--notes", tmp / "x/docs/N.md", tmp / "y/docs/N.md")
    ok("notes:x/docs/N.md" in said and "notes:y/docs/N.md" in said and len(list(out.iterdir())) == 2, "also from folders with the same name, and two dots get their own folder", said)
    code, said = page("start", "--repo", repo, "--diff", "main..feature..x", "--out", out)
    ok(code == 1 and "Give two points" in said, "a third point is refused in words", said)
    sys.path.insert(0, str(PAGE.parent))
    import page as script
    ok(script.linked_issues("Fixes https://github.com/acme/tracker/issues/12, closes #5", "me/shop") == [("acme/tracker", "12"), ("me/shop", "5")], "an issue of another repository is read there")
    script.Path.home = classmethod(lambda c: home)
    whose = lambda path, github, **more: {"repo": str(path), "github": github, "name": "pr-5", "base": "1", "head": "2", **more}
    write(home, {"code-pages/fork/project/target.json": json.dumps(whose("/x/fork", "me/tracker")), "code-pages/fork/broken/target.json": ""})
    ok(script.pages_of(whose("/x/fork", "acme/tracker")).name == "fork" and script.pages_of(whose("/x/fork", None)).name == "fork", "a pull request to the original of a fork joins the other pages of the clone")
    ok(script.pages_of(whose("/x/fork", "acme/other", foreign=True)).name == "other" and script.pages_of(whose("/y/fork", "you/fork")).name.startswith("fork-"), "an unrelated repository gets its own folder")
    kinds = {n: script.sort_of(n) for n in ("Makefile", "init.lua", "main.tf", "install", "README", ".gitignore", "a.yml", "LICENSE", "authors.py", "Notice.tsx", "README.md")}
    ok([n for n, k in kinds.items() if k == "program"] == ["Makefile", "init.lua", "main.tf", "install", "authors.py", "Notice.tsx"], "scripts without a known ending count as code", kinds)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        repo, out = tmp / "shop", tmp / "out"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        write(repo, {"shop/pay.py": OLD, "shop/bank.py": "def find(order):\n    return None\n"})
        git(repo, "add", "."); git(repo, "commit", "-qm", "Start")
        write(repo, {"shop/pay.py": PAY, "tests/test_pay.py": "def test_pay():\n    assert True\n", "look.css": "a{color:red}\n",
                     "shop/<img src=x onerror=alert(1)>.css": "b{}\n"})
        git(repo, "add", "."); git(repo, "commit", "-qm", "Pay once\n\nSome customers were charged twice.")
        (tmp / "brief.md").write_text("The shop must never charge twice.\n")
        before = git(repo, "status", "--porcelain") + git(repo, "for-each-ref") + git(repo, "rev-parse", "HEAD")

        # start
        code, said = page("start", "--repo", repo, "--commit", "HEAD", "--out", out, "--notes", tmp / "brief.md", CLAUDE_CODE_SESSION_ID="abc-123")
        folder = next(out.glob("commit-*"))
        ok(code == 0 and "notes:brief.md" in said, "start accepts notes from outside the repository", said)
        ok("small change" in said, "start says that a small change needs no page", said)
        code, said = page("start", "--repo", repo, "--commit", "HEAD~1", "--out", out)
        ok(code != 0 and "--project" in said, "the first commit points to --project", said)
        code, said = page("start", "--repo", repo, "--project", "--out", out)
        ok(code == 0 and "small change" not in said and (out / "project/target.json").exists(), "start takes a whole project", said)

        # build
        base = sample()
        base["why"]["source"] = "commit:" + git(repo, "rev-parse", "--short=8", "HEAD")

        def build(change=None, *flags):
            new = copy.deepcopy(base)
            if change:
                change(new)
            (folder / "page.json").write_text(json.dumps(new))
            (folder / "page.html").unlink(missing_ok=True)
            code, said = page("build", folder, *flags)
            return code, said, (folder / "page.html").read_text() if (folder / "page.html").exists() else ""

        code, said, html = build(None, "--draft")
        ok(code == 0 and html, "a good page builds", said)
        core = re.sub(r'<details class="look">.*?</details></li>', "</li>", html[html.index("<main>"):html.index("</main>")], flags=re.S) if html else ""
        ok("Draft." in core and "corrected since" not in core, "a draft says so, and shows no corrections")
        ok(all(core.find(a) < core.find(b) for a, b in (("Why it exists", 'id="groups"'), ('id="groups"', 'id="how"'), ('id="how"', 'id="why"'), ('id="why"', 'id="break"'), ('id="break"', 'id="steps"'))),
           "the order is reason, groups, map, choices, risks, step by step")
        ok("your notes (brief.md), not in Git" in core, "a reason from the notes is marked as such")
        ok("claude --resume abc-123" in core, "the page can open its session again")
        ok("old:shop/pay.py" in said and "2" in said, "removed code that the page never mentions is reported", said)
        ok("So it goes on." not in core and "So it goes on." in html, "'more' stands beside the code, not in the text")
        ok(html and "<b>here</b>" not in html and "&lt;b&gt;here" in html, "HTML in the text is shown as text")
        ok(html and "&lt;img" in html and "<img" not in html, "HTML in a file name is shown as text")
        ok(html and not re.search(r'(?:src|href)="(?:https?:)?//(?!github\.com)', html), "the page loads nothing from the internet")
        _, _, html = build(None, "--checked")
        ok("A second agent checked" in html and "1 statement corrected since the draft" in html, "a checked page lists its corrections")
        _, _, html = build()
        ok("Not checked. Only its writer" in html, "a page without a check says so")

        def refused(what, change, words):
            code, said, html = build(change)
            ok(code == 1 and words in said and not html, "refused: " + what, said)

        refused("a file in no group", lambda p: p["groups"].pop(1), "tests/test_pay.py is in no group")
        refused("a pattern that matches nothing", lambda p: p["groups"][1]["files"].append("nope/*"), "'nope/*' matches no file")
        refused("a group to read closely without its code", lambda p: p["groups"][1].update(read="closely"), "shows none of its code")
        refused("a quote that is not in its source", lambda p: p["why"].update(quote="customers were happy"), "the quote is not in")
        refused("lines that do not exist", lambda p: p["risks"][0].update(refs=["shop/pay.py:3-70"]), "has 8 lines")
        refused("a name that does not exist", lambda p: p.update(idea="See `lock_order`."), "`lock_order` does not appear")
        refused("a question to the reader", lambda p: p.update(idea="What happens next?"), "contains a question")
        refused("a missing reason for existing", lambda p: p.pop("why"), "'why' is missing")
        refused("a second case without a difference", lambda p: p["cases"][1]["steps"][0].update(values={"rows": "0", "charged": "20"}), "same values")
        refused("a page that is far too long", lambda p: p.update(not_checked=["word " * 1700]), "minutes")

        code, said, _ = build(lambda p: p["cases"][1].pop("shows_risk"))
        ok(code == 0 and "shows_risk" in said, "a second case that shows another risk is only a remark", said)
        code, said, _ = build(lambda p: p.update(cases=p["cases"][:1]))
        ok(code == 0, "one case is enough", said)
        code, said, html = build(lambda p: (p["cases"][1].pop("splits_at"), p["cases"][1]["steps"].append(copy.deepcopy(p["cases"][0]["steps"][0]) | {"from": "find"})))
        ok(code == 0 and "From here it differs" not in html, "a case can stand alone", said)

        nav = html[html.index("<nav"):html.index("</nav>")]
        ok('href="#risk-1"' in nav and "Two clicks at once" in nav, "the contents name every risk")
        code, said, html = build(lambda p: p.update(what={"before": "`pay` charged every time.", "now": "It looks for an earlier payment first."}))
        ok(code == 0 and "<dt>Before</dt>" in html, "a change can say what was before and what is now", said)

        # two purposes with a story each become two chapters
        def two(p):
            second = copy.deepcopy(p["cases"][0]) | {"name": "Another colour", "group": 3}
            p["cases"] = [c | {"group": 1} for c in p["cases"]] + [second]
            p["risks"][0]["group"] = p["choices"][0]["group"] = 1
        code, said, html = build(two)
        ok(code == 0 and html.index('id="purpose-1"') < html.index('id="choice-1"') < html.index('id="risk-1"') < html.index('id="case-1"') < html.index('id="purpose-2"') < html.index('id="case-3"'),
           "a change with two stories has one chapter for each", said)
        ok('id="break"' not in html and "2. Look" in html, "and no mixed list of risks")
        refused("a case without its purpose", lambda p: (two(p), p["cases"][0].pop("group")), "case 1: needs 'group'")
        refused("a purpose that does not exist", lambda p: p["risks"][0].update(group=9), "'group' 9 does not exist")

        # a project page links to the page of an area
        project = copy.deepcopy(base)
        project["why"] = {"from": "unknown", "text": "It sells things."}
        project["groups"] = [{"name": "Paying", "say": "Takes the money.", "files": ["shop/*.py"], "read": "closely"}, {"name": "The rest", "say": "Tests and look.", "files": ["*"], "read": "skip"}]
        project["choices"][0]["reason"] = {"from": "guess", "text": "Simple."}
        (out / "project/page.json").write_text(json.dumps(project))
        code, said = page("build", out / "project", "--checked")
        ok(code == 0 and "Its own page" not in (out / "project/page.html").read_text(), "a project page builds", said)
        page("start", "--repo", repo, "--area", "Paying", "--files", "shop/*.py", "--out", out)
        area = copy.deepcopy(project)
        area["groups"] = [{"name": "All", "say": "Paying.", "files": ["shop/*.py"], "read": "closely"}]
        (out / "paying/page.json").write_text(json.dumps(area))
        code, said = page("build", out / "paying")
        whole = (out / "project/page.html").read_text()
        ok(code == 0 and 'href="../paying/page.html"' in whole, "the project page links to the new page of an area", said)
        ok("A second agent checked" in whole, "and is still marked as checked")
        ok("Part of the whole project" in (out / "paying/page.html").read_text(), "the page of an area links back")

        slips(repo, out, folder, build, refused)
        names(tmp)
        ok(before == git(repo, "status", "--porcelain") + git(repo, "for-each-ref") + git(repo, "rev-parse", "HEAD"), "the repository did not change")
    print(f"\n{wrong} WRONG" if wrong else "\nAll checks passed.")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
