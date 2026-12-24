#!/usr/bin/env python3
"""Checks of the page builder. Makes a small made-up repository in a temporary folder and touches nothing else.

  python3 tests/run.py        needs Python 3 and Git, no network, no browser
"""
import copy, io, json, os, re, subprocess, sys, tempfile, tokenize
from html import unescape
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
        if open_ and name in ("STRING", "FSTRING_START") and (k.string.lstrip("rbfuRBFU")[:1] in [x for x in open_ if len(x) == 1] or "\\" in k.string):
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
        "groups": [{"name": "Paying once", "say": "Stops a second payment.", "files": ["shop/pay.py"], "read": "closely", "risk": 1,
                    "code": [{"title": "Look before charging", "say": "An earlier payment ends the work here.", "show": [{"ref": "shop/pay.py:1-8", "notes": {"3-5": "This is `find`, see risk 1.", "old:2": "The log is gone."}}]}]},
                   {"name": "Tests", "say": "One click.", "files": ["tests/*"], "read": "skip"},
                   {"name": "Look", "say": "A new colour <b>here</b>.", "files": ["*.css", "long.py"], "read": "skip", "note": "Not mentioned in the commit."}],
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
    refused("a note that is on no line", lambda p: p["cases"][0]["steps"][0]["show"][0].update(notes={"2-1": "both"}), "needs a line or a range")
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


def shown(html):
    """The changed lines in the last part of the page: [(sign, number)] by file."""
    part, out = html[html.index('<section id="code">'):html.index('<section id="on">')], {}
    for x in re.split(r'<div class="excerpt"', part)[1:]:
        path = unescape(re.search(r'data-ref="([^"]*)"', x)[1])
        out.setdefault(path, []).extend(re.findall(r'<div class="row (added|gone)[^>]*><span class="no">(\d+)', x))
    return out


def everything(repo, build, refused, html):
    """All changes are on the page, each once, in the group they belong to."""
    pay = [("added", "2"), ("added", "3"), ("added", "4"), ("added", "5"), ("added", "7"), ("gone", "2")]
    got = shown(html)
    ok(sorted(got["shop/pay.py"]) == pay and len(got) == 5, "every changed line is on the page once", got)
    ok(html.index("The log is gone.") < html.index('<span class="no">2</span><span class="sign">\u2212'), "a note stands above the line it explains")
    files = json.loads(re.search(r'<script type="application/json" id="files">(.*?)</script>', html, re.S)[1])
    ok({f["path"] for f in files} >= {"shop/pay.py", "shop/bank.py"} and next(f for f in files if f["path"] == "shop/pay.py")["sign"] == " -++++ + ", "whole files travel with the page, with their changes", files)
    ok(html.count("data-file=") and "without explanations" in html, "code without an explanation says so")
    piece = lambda ref, **more: {"title": "A part", "say": "It is here.", "show": [{"ref": ref, **more}]}
    def split(p):
        p["groups"][0]["code"][0]["show"][0] = {"ref": "shop/pay.py:1-5"}
        p["groups"][2]["code"] = [piece("shop/pay.py:6-8")]
    code, said, html = build(split)
    ok(code == 0 and sorted(shown(html)["shop/pay.py"]) == pay and 'the rest is in <a href="#code-3">group 3</a>' in html, "one file can belong to two groups, and the page says so", said)
    ok("All 100 changed lines are on the page, 6 of them explained" in said, "the build counts them", said)
    refused("a changed line in two groups", lambda p: p["groups"][2].update(code=[piece("shop/pay.py:4-5")]), "that group 1, code 1 already shows")
    refused("a group to read closely with a change that nobody explains", lambda p: p["groups"][0]["code"][0]["show"][0].update(ref="shop/bank.py:1-2", notes={}), "nothing explains these changes: shop/pay.py:2-7.")
    code, said, html = build(lambda p: p["groups"][0]["code"][0].update(say="See choice 1, case 1 step 2, case 2, step 1, group 2 and piece 1.1."))
    ok(code == 0 and all(f'href="#{x}"' in html[html.index('id="code-1-1"'):] for x in ("choice-1", "case-1-step-2", "case-1-step-1", "group-2", "code-1-1")), "names of parts become links", said)
    refused("a part that does not exist", lambda p: p["groups"][0]["code"][0].update(say="See piece 1.2."), "mentions piece 1.2, which does not exist")
    refused("a group without changes of its own", lambda p: p["groups"][1].update(files=["tests/*"]) or p["groups"][0]["code"].append(piece("tests/test_pay.py:1-2")), "group 2: has no changes left")
    refused("a note outside its lines", lambda p: p["groups"][0]["code"][0]["show"][0].update(notes={"old:4-9": "x"}), "the note on old:4-9 is outside")
    refused("too much code in one piece", lambda p: p["groups"][0].update(code=[{"title": "All", "say": "Much.", "show": [{"ref": "long.py:1-81"}]}]), "Show at most 80")
    code, said, html = build(lambda p: p["groups"][0]["code"].append(piece("shop/bank.py:1-2", notes={"1": "It finds a row."})))
    ok(code == 0 and "not changed</span>" in html and "2 files" not in html[html.index('id="group-1"'):html.index('id="group-2"')], "unchanged code can be shown too, and does not count as changed", said)


def whole_changes(tmp):
    """Changes of every kind: all of their lines are on the page, whatever the groups say."""
    repo, out = tmp / "kinds", tmp / "kinds-pages"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    many = [f"\tline {i}" for i in range(1, 200)]
    write(repo, {"a.go": "\n".join(many) + "\n", "gone.py": "x = 1\ny = 2\n", "end.txt": "one\ntwo\nthree", "crlf.txt": "a\r\nb\r\n", "empty.txt": "", "moved.py": "\n".join(many) + "\n"})
    (repo / "dot.png").write_bytes(b"\x89PNG\0one")
    git(repo, "add", "."); git(repo, "commit", "-qm", "Start")
    for i in (5, 6, 7, 60, 150):
        many[i] = many[i].replace("line", "line no. <b>")
    del many[100:110]
    write(repo, {"a.go": "\n".join(many), "end.txt": "one", "crlf.txt": "a\r\nc\r\n", "empty.txt": "now\n", "new \u00e9.py": "z = '</script><!--'\n\x0c\n", "form.py": "a\x0cb\nc\u2028d\n"})
    (repo / "dot.png").write_bytes(b"\x89PNG\0two")
    git(repo, "rm", "-q", "gone.py"); git(repo, "mv", "moved.py", "here.py"); git(repo, "add", "."); git(repo, "commit", "-qm", "All kinds")
    code, said = page("start", "--repo", repo, "--commit", "HEAD", "--out", out)
    folder = next(out.glob("*"))
    p = sample() | {"why": {"from": "unknown", "text": "Nobody said."}, "idea": "Lines.", "what": "Lines.", "corrected": []}
    p["groups"] = [{"name": "Lines", "say": "Some.", "files": ["a.go"], "read": "closely", "code": [{"title": "Early", "say": "They change.", "show": [{"ref": "a.go:5-9"}, {"ref": "a.go:100-101"}, {"ref": "a.go:20-22"}]}]},
                   {"name": "The rest", "say": "All.", "files": ["*"], "read": "quickly"}]
    part = lambda i, ref, x: {"id": i, "name": i, "does": "holds lines", "ref": ref, "at": [x, 1]}
    p["map"] = {"parts": [part("a", "a.go:1-10", 1), part("b", "end.txt:1", 2), part("c", "here.py:1-3", 3)], "links": [{"from": "a", "to": "b", "label": "lines", "ref": "a.go:6"}, {"from": "b", "to": "c", "label": "lines", "ref": "here.py:2"}]}
    step = lambda x, ref: {"part": x, "title": "A step", "say": "It is read.", "show": [{"ref": ref}], "values": {"a": ref}}
    p["cases"] = [{"name": "One", "situation": "Now.", "evidence": "read", "outcome": "Done.", "steps": [step("a", "a.go:1-3"), step("b", "end.txt:1")]}]
    p["risks"][0]["refs"] = ["a.go:6"]
    p["choices"][0] |= {"show": [{"ref": "a.go:6"}], "reason": {"from": "guess", "text": "Simple."}}
    (folder / "page.json").write_text(json.dumps(p))
    code, said = page("build", folder)
    html = (folder / "page.html").read_text() if code == 0 else ""
    ok(code == 0, "new, deleted, renamed, empty and binary files build", said)
    if not html:
        return
    want = {}
    for name in git(repo, "-c", "core.quotePath=false", "diff", "--name-only", "HEAD~1", "HEAD", "--", ":!here.py", ":!moved.py").split("\n"):  # moved without a change
        a = b = 0
        for line in subprocess.run(["git", "-C", str(repo), "diff", "-U0", "HEAD~1", "HEAD", "--", name], capture_output=True).stdout.decode().split("\n"):
            hit = re.match(r"@@ -(\d+)\S* \+(\d+)", line)
            if hit:
                a, b = int(hit[1]), int(hit[2])
            elif a + b and line[:1] == "-":
                want.setdefault(name, []).append(("gone", str(a))); a += 1
            elif a + b and line[:1] == "+":
                want.setdefault(name, []).append(("added", str(b))); b += 1
    ok(html.count("not changed here</span>") == 1, "unchanged lines of a changed file are marked")
    ok("old:a.go" not in said and "never mentions: old:gone.py lines 1-2" in said, "a line that came back with a small change is not reported as lost, a deleted file is", said)
    got = shown(html)
    ok({k: sorted(v) for k, v in got.items() if v} == {k: sorted(v) for k, v in want.items()}, "exactly the lines of git diff are on the page, for every kind of change", (got, want))
    ok(html.count("data:image/png;base64,") == 2 and "Renamed. No line changed." in html, "a picture is shown before and after, and a rename says so")
    ok(html.count("</script>") == 2 and "no. &lt;b&gt;" in html, "code cannot end the data in the page")
    ok("<u>no. &lt;b&gt; </u>" in html, "the words that differ within a line are marked")


def odd_changes(tmp):
    """What Git allows and nobody expects."""
    repo, out = tmp / "odd", tmp / "odd-pages"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    long = "\n".join(f"old_{i} = {i}" for i in range(120)) + "\n"
    write(repo, {"run": "a = 1\n" * 8, "s.sh": "true\n", "a.py": "x = 1\n", "b.py": "y = 2\n" * 9, "long.py": "first = 0\n" + long + "last = 1\n", "secret.txt": "one\n", ".gitattributes": "secret.txt -diff\n", "file": "f\n"})
    (repo / "big.bin").write_bytes(b"\0\1\n" * 3000)
    git(repo, "add", "."); git(repo, "commit", "-qm", "Start")
    git(repo, "mv", "run", "tmp"); (repo / "run").mkdir(); git(repo, "mv", "tmp", "run/run")
    git(repo, "mv", "a.py", "t"); git(repo, "mv", "b.py", "a.py"); git(repo, "mv", "t", "b.py"); git(repo, "mv", "big.bin", "moved.bin")
    (repo / "s.sh").chmod(0o755); (repo / "file").unlink()
    write(repo, {"run/config": "c = 1\nd = 2\n", "file/inside": "new\n", "long.py": "first = 0\nnew_1 = 1\nnew_2 = 2\nnew_3 = 3\nnew_4 = 4\nlast = 1\n", "secret.txt": "two\n"})
    (repo / os.fsdecode(b"caf\xe9.py")).write_text("e = 1\nf = 2\n")
    git(repo, "add", "-A"); git(repo, "commit", "-qm", "Odd")
    code, said = page("start", "--repo", repo, "--commit", "HEAD", "--out", out)
    ok(code == 0 and "run/run  +0 -0" in said and "file  +0 -1" in said, "a renamed file is not mixed up with a folder of the same name", said)
    folder = next(out.glob("*"))
    p = sample() | {"why": {"from": "unknown", "text": "Nobody said."}, "idea": "Lines.", "what": "Lines.", "corrected": []}
    part = lambda i, ref, x: {"id": i, "name": i, "does": "holds lines", "ref": ref, "at": [x, 1]}
    p["map"] = {"parts": [part("a", "long.py:1-3", 1), part("b", "run/run:1-2", 2), part("c", "run/config:1", 3)], "links": [{"from": "a", "to": "b", "label": "lines", "ref": "long.py:2"}, {"from": "b", "to": "c", "label": "lines", "ref": "run/run:2"}]}
    step = lambda x, ref: {"part": x, "title": "A step", "say": "It is read.", "show": [{"ref": ref}], "values": {"a": ref}}
    p["cases"] = [{"name": "One", "situation": "Now.", "evidence": "read", "outcome": "Done.", "steps": [step("a", "long.py:1-3"), step("b", "run/run:1")]}]
    p["risks"][0]["refs"] = ["long.py:2"]
    p["choices"][0] |= {"show": [{"ref": "long.py:2"}], "reason": {"from": "guess", "text": "Simple."}}
    piece = lambda *refs, **more: {"title": "A part", "say": "It is here.", "show": [{"ref": r, **more} for r in refs]}
    def build(code):
        p["groups"] = [{"name": "Long", "say": "Some.", "files": ["long.py"], "read": "closely", "code": code}, {"name": "The rest", "say": "All.", "files": ["*"], "read": "quickly"}]
        (folder / "page.json").write_text(json.dumps(p))
        code, said = page("build", folder)
        return code, said, (folder / "page.html").read_text() if code == 0 else ""
    code, said, html = build([piece("old:long.py:2-61"), piece("old:long.py:62-121"), piece("long.py:2-5")])
    ok(code == 0 and "are on the page" in said, "many removed lines and the few that replace them can be explained apart", said)
    if html:
        got = shown(html)
        ok(len(got["long.py"]) == 124 and len(set(got["long.py"])) == 124 and got["file"] == [("gone", "1")] and got["file/inside"] == [("added", "1")] and got["caf?.py"] == [("added", "1"), ("added", "2")], "and nothing is lost or doubled, also in a file whose name is not UTF-8", {k: len(v) for k, v in got.items()})
        ok("It can now be run as a program. No line changed." in html and "treat this file as binary" in html, "a file without changed lines says why")
        ok("moved.bin" not in html[html.index('id="files"'):] and len(html) < 400_000, "a file that is not text does not travel as text", len(html))
        ok(len(got["a.py"]) == len(got["b.py"]) == 10 and len(got["run/config"]) == 2, "two files that swap their names are shown as Git shows them", got.keys())
    code, said = page("text", folder)
    ok(code == 0 and "# 1.1 A part" in said and re.search(r"^121 +\u2212 old_119 = 119$", said, re.M), "the page can be read as plain text", said[-600:])
    code, said, _ = build([piece("long.py:1-1")])
    ok(code == 1 and "shows 121 lines" in said, "removed lines count for the size of a piece, also those directly below it", said)
    code, said, _ = build([piece("./long.py:2-5")])
    ok(code == 1 and "as Git does, from the top of the repository: long.py" in said, "a path that Git would write differently is refused", said)
    code, said, _ = build([piece("run:1-2"), piece(".:1"), piece("lo\0ng.py:1", "x\0:2")])
    ok(code == 1 and "Traceback" not in said and "run does not exist after" in said, "a folder is not a file", said)
    code, said, _ = build([piece("old:long.py:2-61"), piece("old:long.py:62-121"), piece("long.py:1-5", notes={"1": "One.", "old:1": "Two."})])
    ok(code == 1 and "two notes on the same line" in said, "a second note on one line is not lost in silence", said)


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
    page_["groups"] = [{"name": "All", "say": "Everything.", "files": ["new_name.py", "app/[id]/*"], "read": "closely"}]  # two small changes need no explanation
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
        write(repo, {"shop/pay.py": PAY, "tests/test_pay.py": "def test_pay():\n    assert True\n", "look.css": "a{color:red}\n", "long.py": "x = 1\n" * 90,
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
        _, said, _ = build(lambda p: p["groups"][0]["code"][0]["show"][0].update(ref="shop/pay.py:3-8", notes={}))
        ok("old:shop/pay.py lines 2" in said, "removed code that the page never explains is reported", said)
        ok(re.search(r"The explained code takes about \d+ minutes: group 1 \d", said) and re.search(r"about \d+ min</span>", html), "each group says how long its explained code takes", said)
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

        ids = re.findall(r' id="([^"]+)"', html)
        ok(len(ids) == len(set(ids)), "every id is used once", [x for x in ids if ids.count(x) > 1])
        nav = html[html.index("<nav"):html.index("</nav>")]
        ok('href="#risk-1"' in nav and "Two clicks at once" in nav, "the contents name every risk")
        code, said, html = build(lambda p: p.update(what={"before": "`pay` charged every time.", "now": "It looks for an earlier payment first."}))
        ok(code == 0 and "<dt>Before</dt>" in html, "a change can say what was before and what is now", said)

        everything(repo, build, refused, html)

        # two purposes with a story each become two chapters
        def two(p):
            second = copy.deepcopy(p["cases"][0]) | {"name": "Another colour", "group": 3}
            p["cases"] = [c | {"group": 1} for c in p["cases"]] + [second]
            p["risks"][0]["group"] = p["choices"][0]["group"] = 1
        code, said, html = build(two)
        ok(code == 0 and html.index('id="purpose-1"') < html.index('id="choice-1"') < html.index('id="risk-1"') < html.index('id="case-1"') < html.index('id="purpose-2"') < html.index('id="case-3"'),
           "a change with two stories has one chapter for each", said)
        ok('id="break"' not in html and "<h2>3. Look</h2>" in html, "and no mixed list of risks. A chapter has the number of its group")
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
        whole_changes(tmp)
        odd_changes(tmp)
        ok(before == git(repo, "status", "--porcelain") + git(repo, "for-each-ref") + git(repo, "rev-parse", "HEAD"), "the repository did not change")
    print(f"\n{wrong} WRONG" if wrong else "\nAll checks passed.")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
