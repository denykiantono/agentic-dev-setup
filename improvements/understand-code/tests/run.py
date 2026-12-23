#!/usr/bin/env python3
"""Checks of the page builder. Makes a small made-up repository in a temporary folder and touches nothing else.

  python3 tests/run.py        needs Python 3 and Git, no network, no browser
"""
import copy, json, os, re, subprocess, sys, tempfile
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
        ok(all(core.find(a) < core.find(b) for a, b in (("Why it exists", 'id="groups"'), ('id="groups"', 'id="how"'), ('id="how"', 'id="break"'), ('id="break"', 'id="why"'))),
           "the order is reason, groups, how it works, risks, choices")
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
        ok(code == 0 and html.index('id="purpose-1"') < html.index('id="risk-1"') < html.index('id="choice-1"') < html.index('id="purpose-2"') < html.index('id="case-3"'),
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

        ok(before == git(repo, "status", "--porcelain") + git(repo, "for-each-ref") + git(repo, "rev-parse", "HEAD"), "the repository did not change")
    print(f"\n{wrong} WRONG" if wrong else "\nAll checks passed.")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
