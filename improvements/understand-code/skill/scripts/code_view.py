"""Turn lines of a real file into an HTML code block with line numbers, colours and notes."""
import functools
import html
import os
import re

WORDS = {
    "python": "and as assert async await break case class continue def del elif else except finally for from global if import in is lambda match nonlocal not or pass raise return try while with yield None True False self",
    "php": "abstract and array as break case catch class clone const continue declare default do echo else elseif enum extends final finally fn for foreach function global if implements instanceof interface match namespace new null private protected public readonly require require_once return self static string switch this throw trait true false try use var void while yield int bool float",
    "js": "as async await break case catch class const continue default delete do else enum export extends false finally for from function if implements import in instanceof interface let new null of private protected public readonly return static super switch this throw true try type typeof undefined var void while yield",
    "go": "break case chan const continue default defer else fallthrough for func go goto if import interface map package range return select struct switch type var nil true false",
    "rust": "as async await break const continue crate else enum extern false fn for if impl in let loop match mod move mut pub ref return self Self static struct super trait true type unsafe use where while",
    "java": "abstract assert boolean break byte case catch char class const continue default do double else enum extends final finally float for if implements import instanceof int interface long native new null package private protected public return short static super switch synchronized this throw throws true false try var void volatile while val fun when object override data sealed",
    "c": "auto bool break case char class const constexpr continue default delete do double else enum extern false float for goto if inline int long namespace new nullptr operator private protected public return short signed sizeof static struct switch template this throw true try typedef typename union unsigned using virtual void volatile while",
    "ruby": "alias and begin break case class def defined do else elsif end ensure false for if in module next nil not or redo rescue retry return self super then true undef unless until when while yield",
    "shell": "case do done elif else esac exit export fi for function if in local return set then until while",
    "sql": "select from where and or not null insert into values update set delete create table alter drop index primary key foreign references join left right inner outer on group by order having limit as distinct union all case when then else end",
    "plain": "true false null yes no",
}
KIND = {
    "py": "python", "pyi": "python", "php": "php", "js": "js", "mjs": "js", "cjs": "js", "jsx": "js", "ts": "js", "tsx": "js", "vue": "js", "svelte": "js",
    "go": "go", "rs": "rust", "java": "java", "kt": "java", "cs": "java", "scala": "java", "swift": "java", "dart": "java",
    "c": "c", "h": "c", "cc": "c", "cpp": "c", "hpp": "c", "rb": "ruby", "sh": "shell", "bash": "shell", "zsh": "shell", "sql": "sql",
}
HASH = {"python", "ruby", "shell"}
SLASH = {"php", "js", "go", "rust", "java", "c"}
MARKUP = ("html", "xml", "svg", "md", "txt", "css", "scss", "json", "lock", "blade.php")


def kind_of(path):
    name = path.rsplit("/", 1)[-1].lower()
    if name.endswith(MARKUP):
        return "markup"
    return KIND.get(name.rsplit(".", 1)[-1], "plain")


@functools.lru_cache(maxsize=None)
def colour(path, text):
    """The file as a list of HTML lines. Works on the whole file, so long strings and comments stay correct. Do not change the list."""
    kind = kind_of(path)
    if kind == "markup":
        return [html.escape(row) for row in text.split("\n")]
    comment = []
    if kind in HASH or kind in ("php", "plain"):
        comment.append(r"(?<![\w$&\[{])\#(?!\[)[^\n]*")
    if kind in SLASH:
        comment += [r"//[^\n]*", r"/\*.*?\*/"]
    if kind == "sql":
        comment += [r"--[^\n]*", r"/\*.*?\*/"]
    strings = [r'"""(?:\\.|[^\\])*?"""', r"'''(?:\\.|[^\\])*?'''"] if kind == "python" else []
    strings += [r'"(?:\\.|[^"\\\n])*"']
    if kind != "rust":
        strings.append(r"'(?:\\.|[^'\\\n])*'")
    if kind in ("js", "go"):
        strings.append(r"`(?:\\.|[^`\\])*`")
    words = "|".join(sorted(WORDS.get(kind, "").split(), key=len, reverse=True))
    token = re.compile(
        f"(?P<s>{'|'.join(strings)})|(?P<c>{'|'.join(comment) or '(?!)'})"
        rf"|(?P<k>(?<![\w$.>-])(?:{words})(?![\w-]))|(?P<n>(?<![\w.])\d[\d_.]*\b)", re.S | (re.I if kind == "sql" else 0))
    out, at = [], 0
    for m in token.finditer(text):
        out.append(html.escape(text[at:m.start()]))
        # A token over several lines is closed and opened again on each line.
        out.append("\n".join(f'<i class="{m.lastgroup}">{html.escape(row)}</i>' if row else "" for row in m[0].split("\n")))
        at = m.end()
    out.append(html.escape(text[at:]))
    return "".join(out).split("\n")


TAB = 4  # as wide as in page.css


def lead(code):
    """(opening tag, white space, the rest) of one coloured line."""
    hit = re.match(r'(<i class="\w">)?([ \t]*)', code)
    return hit[1] or "", hit[2], code[hit.end():]


def shared_indent(rows):
    """The white space that all lines start with. It can be left out of an excerpt."""
    spaces = [r[:len(r) - len(r.lstrip(" \t"))] for r in rows if r.strip()]
    return len(os.path.commonprefix(spaces)) if spaces else 0


def emphasise(code, first, last):
    """Mark the letters first..last (counted without the tags) of one coloured line."""
    out, at, on = [], 0, False
    for piece in re.findall(r"<[^>]+>|&#?\w+;|.", code, re.S):
        tag = piece[0] == "<"
        want = not tag and first <= at < last
        if on and not want:
            out.append("</u>")
        if want and not on:
            out.append("<u>")
        on = want
        out.append(piece)
        at += not tag
    return "".join(out) + ("</u>" if on else "")


def difference(a, b):
    """Where two versions of one line differ: ((from, to) in a, (from, to) in b), or None if little is the same."""
    n = min(len(a), len(b))
    left = next((i for i in range(n) if a[i] != b[i]), n)
    right = next((i for i in range(n - left) if a[-1 - i] != b[-1 - i]), n - left)
    while left and left < max(len(a), len(b)) and re.match(r"\w\w", (a[left - 1:left + 1] if left < len(a) else b[left - 1:left + 1])):
        left -= 1  # whole words
    while right and re.match(r"\w\w", a[len(a) - right - 1:len(a) - right + 1] or b[len(b) - right - 1:len(b) - right + 1]):
        right -= 1
    same = len((a[:left] + a[len(a) - right:]).strip())
    if a == b or same < 0.4 * max(len(a.strip()), len(b.strip())):
        return None
    return (left, len(a) - right), (left, len(b) - right)


def row(no, sign, code, cut=0, kinds=(), mark=False):
    """One line of code."""
    tag, space, rest = lead(code)
    space = space[cut:]
    width = sum(TAB if c == "\t" else 1 for c in space)
    kinds = [*({"+": ["added"], "\u2212": ["gone"]}.get(sign, [])), *kinds, *(["mark"] if mark else [])]
    return (f'<div class="row{"".join(" " + k for k in kinds)}" style="--in:{width}ch"><span class="no">{"<span class=aid>marked </span>" if mark else ""}{no}</span>'
            f'<span class="sign">{sign}</span><code>{tag + space + rest or " "}</code></div>')


def note(text, first, last):
    """An explanation. It stands above the lines it is about, like a comment."""
    lines = f"line {first}" if first == last else f"lines {first} to {last}"
    return f'<div class="note"><span class="aid">Note on {lines}: </span>{text}</div>'


def block(path, text, first, last, mark, notes, changed, old, tools):
    """One excerpt of one version of a file. mark: line numbers to point at. notes: {(from, to): html}. changed: lines added (or removed, when old)."""
    rows, lines = "", colour(path, text)
    cut = shared_indent(text.split("\n")[first - 1:last])
    told = {n for a, b in notes for n in range(a, b + 1)}
    for n in range(first, last + 1):
        rows += "".join(note(html_, a, b) for (a, b), html_ in sorted(notes.items()) if a == n)
        rows += row(n, ("\u2212" if old else "+") if n in changed else "", lines[n - 1], cut, ["told"] if n in told else [], n in mark)
    lines_text = f"line {first}" if first == last else f"lines {first} to {last}"
    when = ' <span class="tag not">before the change</span>' if old else ""
    head = f'<p class="where"><strong>{html.escape(path)}</strong> {lines_text}{when}{tools}</p>'
    return f'<div class="excerpt{" old" if old else ""}" data-ref="{"old:" if old else ""}{html.escape(path)}:{first}-{last}">{head}<div class="rows">{rows}</div></div>'
