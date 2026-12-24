"""One file before and after a change, as a single list of rows, and the pieces that are cut from it."""
import html

import code_view

AROUND = 3  # unchanged lines shown above and below a piece


def lines_of(text):
    return text.removesuffix("\n").split("\n") if text else []


class Sheet:
    """All lines of a file: unchanged ones, removed ones and added ones, in the order of a diff.

    sign[i] is " ", "-" or "+". old[i] and new[i] are the line numbers before and after, or 0.
    """

    def __init__(self, path, old_path, before, after, removed=(), added=()):
        self.path, self.old_path = path, old_path
        self.sign, self.old, self.new, self.html, raw = [], [], [], [], []
        was, now = lines_of(before), lines_of(after)
        was_html, now_html = code_view.colour(old_path, before or ""), code_view.colour(path, after or "")
        i = j = 1
        while i <= len(was) or j <= len(now):
            if i in removed and i <= len(was):
                put, i = ("-", i, 0, was_html[i - 1], was[i - 1]), i + 1
            elif j in added and j <= len(now):
                put, j = ("+", 0, j, now_html[j - 1], now[j - 1]), j + 1
            elif i <= len(was) and j <= len(now):
                put, i, j = (" ", i, j, now_html[j - 1], now[j - 1]), i + 1, j + 1
            else:
                raise ValueError(f"the two versions of {path} do not fit together at lines {i} and {j}")
            for column, x in zip((self.sign, self.old, self.new, self.html, raw), put):
                column.append(x)
        self.at = {(True, n): k for k, n in enumerate(self.old) if n} | {(False, n): k for k, n in enumerate(self.new) if n}
        self.changed = {k for k, s in enumerate(self.sign) if s != " "}
        self.point_out(raw)

    def __len__(self):
        return len(self.sign)

    def point_out(self, raw):
        """Where as many lines came as went, mark the words that differ."""
        k = 0
        while k < len(self):
            gone = k
            while k < len(self) and self.sign[k] == "-":
                k += 1
            came = k
            while k < len(self) and self.sign[k] == "+":
                k += 1
            if came - gone == k - came:
                for a, b in zip(range(gone, came), range(came, k)):
                    differs = code_view.difference(raw[a], raw[b])
                    for row, part in zip((a, b), differs or ()):
                        self.html[row] = code_view.emphasise(self.html[row], *part)
            if k == gone:
                k += 1

    def rows(self, old, first, last):
        """The rows from line first to line last, with the lines that were removed directly before or, at the end of the file, after them."""
        a, b = self.at[old, first], self.at[old, last] + 1
        if not old:
            while a and self.sign[a - 1] == "-":
                a -= 1
            if all(s == "-" for s in self.sign[b:]):
                b = len(self)
        return a, b

    def pieces(self, rows, near=2 * AROUND):
        """The given rows as ranges. Rows that are close together share one, unless a change that is shown elsewhere lies between them."""
        out = []
        for k in sorted(rows):
            if out and k - out[-1][1] <= near and all(self.sign[x] == " " for x in range(out[-1][1], k)):
                out[-1][1] = k + 1
            else:
                out.append([k, k + 1])
        return [tuple(x) for x in out]

    def around(self, a, b, more=AROUND):
        """The same range with unchanged lines above and below."""
        first, last = a, b
        while a and first - a < more and self.sign[a - 1] == " ":
            a -= 1
        while b < len(self) and b - last < more and self.sign[b] == " ":
            b += 1
        return a, b

    def where(self, a, b):
        """The rows in words: 'lines 10 to 24', or the old numbers if nothing is left of them."""
        for old, numbers in ((False, self.new[a:b]), (True, self.old[a:b])):
            n = [x for x in numbers if x]
            if n:
                return (f"line {n[0]}" if n[0] == n[-1] else f"lines {n[0]} to {n[-1]}") + (" before the change" if old and self.new[a:b].count(0) and any(self.new) else "")
        return ""

    def block(self, a, b, notes, head):
        """The rows a..b as HTML. notes: {(from row, to row): (html, first line, last line)}."""
        told = {k for x, y in notes for k in range(x, y + 1)}
        out = ""
        for k in range(a, b):
            out += "".join(code_view.note(*n) for (x, _), n in sorted(notes.items()) if x == k)
            out += code_view.row(self.new[k] or self.old[k], {"-": "\u2212", "+": "+"}.get(self.sign[k], ""), self.html[k], 0, ["told"] if k in told else [])
        return f'<div class="excerpt" data-from="{a}" data-to="{b}" data-ref="{html.escape(self.path)}">{head}<div class="rows">{out}</div></div>'

    def whole(self, notes):
        """The file for the script of the page, which draws it when the reader asks for it."""
        data = {"path": self.path, "sign": "".join(self.sign), "rows": self.html}
        if self.old_path != self.path:
            data["was"] = self.old_path
        if notes:
            data["notes"] = [[x, y, text] for (x, y), (text, *_) in sorted(notes.items())]
        return data
