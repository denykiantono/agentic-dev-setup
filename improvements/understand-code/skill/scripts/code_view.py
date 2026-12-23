"""Turn lines of a real file into an HTML code block with line numbers, colours and notes."""
import html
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


def colour(path, text):
    """The file as a list of HTML lines. Works on the whole file, so long strings and comments stay correct."""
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


def block(path, text, first, last, mark, notes, changed, old, link):
    """One excerpt. mark: line numbers to point at. changed: lines added (or removed, when old)."""
    rows, lines = "", colour(path, text)
    raw = text.split("\n")[first - 1:last]
    indent = min((len(r) - len(r.lstrip(" ")) for r in raw if r.strip()), default=0)
    for n in range(first, last + 1):
        code = lines[n - 1]
        plain = re.match(r"(<i class=\"\w\">)?( *)", code)
        spaces = len(plain[2])
        cut = min(indent, spaces)
        code = (plain[1] or "") + code[len(plain[1] or "") + cut:]
        cls, sign = [], ""
        if n in changed:
            cls.append("gone" if old else "added")
            sign = "\u2212" if old else "+"
        if n in mark:
            cls.append("mark")
        rows += (f'<div class="row {" ".join(cls)}" style="--in:{spaces - cut}ch"><span class="no">{"<span class=aid>marked </span>" if n in mark else ""}{n}</span>'
                 f'<span class="sign">{sign}</span><code>{code or " "}</code></div>')
        if n in notes:
            rows += f'<div class="note"><strong>Note.</strong> {notes[n]}</div>'
    lines_text = f"line {first}" if first == last else f"lines {first} to {last}"
    when = ' <span class="tag not">before the change</span>' if old else ""
    gh = f' <a href="{html.escape(link)}" target="_blank" rel="noopener">GitHub</a>' if link else ""
    head = f'<p class="where"><strong>{html.escape(path)}</strong> {lines_text}{when}{gh}</p>'
    return f'<div class="excerpt{" old" if old else ""}" data-ref="{"old:" if old else ""}{html.escape(path)}:{first}-{last}">{head}<div class="rows">{rows}</div></div>'
