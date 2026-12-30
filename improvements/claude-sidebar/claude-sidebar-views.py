#!/usr/bin/python3 -IS
"""Everything of claude-sidebar that draws. The program loads this file only for its list and for "draw": a hook never pays for it.

A moment (what the program knows, with the time it is in it as "now") goes in, a grid of cells comes out, and the grid becomes text for
the terminal. A cell names what it is (PANEL, NAME, w_needs: a role), never a colour: each look has one table that gives the codes.

  picture(moment, cols, rows, view, ...)   one whole screen: Overview, List or For you, and from 90 columns the desks of the whole window
  bar(moment, cols, view, ...)             the row of view names, as cells;  bar_tmux(...)  the same as text for a tmux status line,
                                           bar_style(theme)  what tmux's status-style has to be with it,
                                           border_style(theme)  and the style of the line beside the list

Nothing here reads a file, tmux or the clock. It is installed beside the program; started by itself it does nothing.
"""
import functools, time, unicodedata

VIEWS = 1                   # the program carries the same number. With another one here, half an update is on this computer
NAMES = (("overview", "Overview"), ("list", "List"), ("foryou", "For you"))
WORDS = {"needs": "Needs you", "done": "Finished", "paused": "Paused", "work": "Working", "turn": "Your turn", "idle": "Idle"}
ORDER = {state: i for i, state in enumerate(list(WORDS) + ["unknown"])}          # the order of need
NOT_KNOWN = "status not known"
CAP_L, CAP_R = "\ue0b6", "\ue0b4"
TX = 11                     # the text column beside a figure
BARE = 24                   # in a pane under this many columns a card of one that needs you has no figure: too little is left beside it
WIDE = 90                   # from this many columns on it draws the desks of the whole window,
LOW = 11                    # where the window has this many rows: a desk needs them
LEVELS = 6
AIRY = 1                                # from this level on, rows of one status get a free row between them where rows are left over
COMMAND = 8                 # the most lines of a card for the command that you decide on
SOURCE = {"working": "working again", "away": "put away", "needs": "asking you", "open": "open", "closed": "tab closed", "ended": "conversation ended"}
DAYS, MONTHS = "Mon Tue Wed Thu Fri Sat Sun".split(), "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

# ---- the looks: every role and its colour ------------------------------------------------------------
STATES = ("needs", "done", "paused", "work", "turn", "idle")
ROLES = ("PANEL PAGE RAISED PICKED BAR NAME BODY ASKED QUIET_TEXT FAINT LINE WARM ON_WARM ASKED_WARM INK VIEW VIEW_INK FIGURE_GREY WARN HERE DESK GLASS "
         "KEYBOARD LIT PAPER HOUR SAND WALL FLOOR PANE AWAY").split() + ["c_" + s for s in STATES] + ["w_" + s for s in STATES]
# c_ is the colour of a figure, w_ that of its word: on a light ground the word is darker, so that it can be read.
DARK = dict(zip(ROLES, ("#181825 #1e1e2e #313244 #3a3b4e #11111b #cdd6f4 #a6adc8 #a6adc8 #7f849c #6c7086 #45475a #433e4a #9399b2 #a6adc8 #11111b #45475a #cdd6f4 "
                        "#7f849c #f9e2af #89b4fa #585b70 #45475a #7f849c #cdd6f4 #cdd6f4 #6c7086 #bac2de #232433 #38394a #323445 #222231 "
                        "#fab387 #a6e3a1 #f9e2af #cba6f7 #94e2d5 #7f849c #fab387 #a6e3a1 #f9e2af #cba6f7 #94e2d5 #7f849c").split()))
LIGHT = dict(zip(ROLES, ("#e6e9ef #eff1f5 #eff1f5 #fbfcfd #dce0e8 #4c4f69 #4c4f69 #6c6f85 #6c6f85 #6c6f85 #bcc0cc #f1dfd7 #6c6f85 #6c6f85 #1b1c25 #bcc0cc #4c4f69 "
                         "#9ca0b0 #8f5b13 #1c5ee1 #9ca0b0 #5c5f77 #6c6f85 #eff1f5 #9ca0b0 #9ca0b0 #6c6f85 #eaedf2 #c9ccd6 #d5d9e1 #eaecf1 "
                         "#fe640b #40a02b #df8e1d #8839ef #179299 #9ca0b0 #b24608 #2f7620 #8f5b13 #8538ea #127277 #6c6f85").split()))
# The terminal's own 16 colours. "ground" and "text" are its own background and text; "dim" is white with the dim switch: bright black is too
# dark to read. Solid yellow is Needs you and nothing else; Paused is white, and its hourglass tells it from the rest.
PLAIN = dict(zip(ROLES, ("ground ground ground black ground text text white dim dim bright ground dim white black white black "
                         "bright yellow blue bright black white text text bright white ground bright black ground "
                         "yellow green white magenta cyan bright yellow green white magenta cyan white").split()))
CODES = {"black": 30, "red": 31, "green": 32, "yellow": 33, "blue": 34, "magenta": 35, "cyan": 36, "white": 37, "dim": 37, "bright": 90}
TMUX_NAMES = {"dim": "white", "bright": "brightblack", "text": "default", "ground": "default"}
# Without colour a ground is the terminal's own or solid. Glass that is only darker than its frame is the terminal's own there: as a
# solid cell it would be one more piece of frame.
NONE = dict(PLAIN, PANE="ground")
LOOKS = {"dark": DARK, "light": LIGHT, "plain": PLAIN, "none": NONE}
# The bar on the row of the List that the keyboard is on has the colour of the word "here": both say where you are. Blue means nothing else.
KEYS_HERE = "HERE"


def rgb(colour):
    return "%d;%d;%d" % tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def codes(look, fg, bg, style):
    """How the terminal is told to draw a cell of these two roles: (the numbers, whether nothing of the sign can be seen).

    With the terminal's own colours a sign in the colour of the background has no number of its own, so the two are exchanged with "reverse".
    """
    out = [n for flag, n in (("b", "1"), ("i", "3"), ("u", "4")) if flag in style]
    if look in ("dark", "light"):
        table = LOOKS[look]
        return ["38;2;" + rgb(table[fg]), "48;2;" + rgb(table[bg])] + out, False
    ink, ground = LOOKS[look][fg], LOOKS[look][bg]
    if look == "none":
        if ink == ground:
            return ["7"] * (ground != "ground"), True
        return out + ["7"] * (ground != "ground" and (ink == "ground" or (ink == "black" and ground != "black") or bg == "GLASS")), False      # text on a figure's screen: dark on a solid screen
    if ink == ground:
        return ([] if ground == "ground" else ["7"] if ground == "text" else [str(CODES[ground] + 10)]), True
    if ground == "ground":
        return ([str(CODES[ink])] if ink != "text" else []) + ["2"] * (ink == "dim") + out, False
    if ink == "ground":
        return ["7"] + ([str(CODES[ground])] if ground != "text" else []) + out, False
    if ground == "text":
        return ["7", str(CODES[ink] + 10)] + out, False
    return ([str(CODES[ink])] if ink != "text" else []) + [str(CODES[ground] + 10)] + ["2"] * (ink == "dim") + out, False


# ---- text --------------------------------------------------------------------------------------------
def wide(sign):
    """The columns that one sign takes: none for one that sits on the sign before it, two for a wide one.
    A limit that is known: tmux 3.4 and 3.8a do not agree on vowel signs that take room of their own (category Mc, in Bengali, Tamil or
    Devanagari). 3.4 counts them as this does; 3.8a puts them on the letter before, so there a row with such a text ends short of
    the edge and its time stands some columns to the left. No fixed width is right for both."""
    if sign < "\u0300":
        return 1
    return 0 if unicodedata.category(sign) in ("Mn", "Me") else 2 if unicodedata.east_asian_width(sign) in "WF" else 1


def width(text):
    return len(text) if text.isascii() else wider(text)


@functools.lru_cache(maxsize=4096)
def wider(text):
    return sum(wide(sign) for sign in text)


def said(value, most=2000):
    """A text from outside as it can be drawn: no sign that the terminal would act on, and not longer than anything here shows.
    Whatever is not a text is no text: a field of another shape costs only that fact."""
    if not isinstance(value, str):
        return ""
    value = value[:most]
    if value.isascii() and value.isprintable():
        return value
    if not value.isascii():                 # one sign for a letter with its accent. tmux and the terminal do not agree on how wide a sign is
        value = unicodedata.normalize("NFC", value)             # that is followed by one which changes its looks, so those are left out
    value = "".join(" " if sign in "\n\t\r" else sign for sign in value if sign in "\n\t\r" or
                    (unicodedata.category(sign) not in ("Cc", "Cf", "Cs", "Zl", "Zp") and not "\ufe00" <= sign <= "\ufe0f" and not "\U0001f3fb" <= sign <= "\U0001f3ff"))
    return flags_apart(value) if any(FLAG[0] <= sign <= FLAG[1] for sign in value) else value


FLAG = ("\U0001f1e6", "\U0001f1ff")      # the letters that a flag is made of, two for each


def flags_apart(text):
    """A flag takes two columns, but tmux 3.4 puts one that touches a wide sign or another flag into the cells of that sign, where it
    takes none: so a space goes between the two. Half a flag is left out; tmux counts it as two columns and it is no sign anyone reads."""
    out, at = [], 0
    while at < len(text):
        pair = text[at:at + 2]
        if not FLAG[0] <= pair[0] <= FLAG[1]:
            out.append(pair[0])
        elif len(pair) == 2 and FLAG[0] <= pair[1] <= FLAG[1]:
            last = out[-1][-1] if out else " "
            out.append((" " if wide(last) != 1 or FLAG[0] <= last <= FLAG[1] else "") + pair)
            at += 1
        at += 1
    return "".join(out)


def number(value):
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value and abs(value) < 1e15 else 0


def one_of(value, known, other=""):
    """A word that must be one of a few: anything else, also a thing of another shape, is `other`."""
    return value if isinstance(value, str) and value in known else other


def fitting(text, room):
    """How many signs from the start of this text fit in this many columns."""
    if text.isascii():
        return min(len(text), max(room, 0))
    used = 0
    for at, sign in enumerate(text):
        used += wide(sign)
        if used > room:
            return at
    return len(text)


def cut(text, room):
    return text if width(text) <= room else text[:fitting(text, max(room - 1, 0))].rstrip() + "…"


def first_words(text, room):
    """The first whole words of a text that fit, then an ellipsis."""
    if width(text) <= room:
        return text
    out = ""
    for word in text.split():
        if width(out) + width(word) + 2 > room:
            break
        out = (out + " " + word).strip()
    return out.rstrip(",.:;") + "…"


def pieces(word, room):
    """A word that is wider than a line, in parts that fit: broken, not cut, so that all of it can be read."""
    parts = []
    while word:
        at = max(fitting(word, room), 1)
        parts.append(word[:at])
        word = word[at:]
    return parts


def wrap(text, room, most=None, whole=False, first=None):
    """Whole words per line. A last line of one or two signs takes a word from the line above, where the two fit on one line. A word
    that is longer than a line is cut with an ellipsis, or with whole=True broken over lines. most: the last line allowed takes the
    rest, cut. first: the room of the first line, where something stands beside it. One pass over the text."""
    return list(wrapped(text, max(room, 1), most, whole, max(room if first is None else first, 1)))


@functools.lru_cache(maxsize=4096)
def wrapped(text, room, most, whole, first):
    lines, line, used = [], "", 0
    for word in text.split():
        while word:
            limit, size = room if lines else first, width(word)
            if line and used + 1 + size <= limit:
                line, used, word = line + " " + word, used + 1 + size, ""
            elif line:                                       # the next line
                lines.append(line)
                line, used = "", 0
            elif size <= limit or not whole:
                line, used, word = word, size, ""
            else:                                            # longer than a line: as much as fits, and on with the rest
                at = max(fitting(word, limit), 1)
                slash = word.rfind("/", 0, at) + 1           # a lone "?" would stand on the next line: the end of the path goes with it
                at = slash if slash and not any(map(str.isalnum, word[at:])) and width(word[slash:]) <= room else at
                lines.append(word[:at])
                word = word[at:]
    if line:
        lines.append(line)
    if len(lines) > 1 and width(lines[-1]) <= 2 and " " in lines[-2]:
        head, tail = lines[-2].rsplit(" ", 1)
        if width(tail) + 1 + width(lines[-1]) <= room:
            lines[-2:] = [head, tail + " " + lines[-1]]
    if most and len(lines) > most:
        lines = lines[:most - 1] + [cut(" ".join(lines[most - 1:]), room if most > 1 else first)]
    return tuple(cut(one, room if at else first) for at, one in enumerate(lines))


BREAKS = "-_./"              # a name may be broken after one of these signs, and at a space, which is then left out


def name_break(name, room, least=1):
    """Where a name that is wider than this room is broken: (after how many signs, whether that is after a hyphen, underscore, dot or
    slash, or before a space). The last such place in reach; one inside a number (2.0), or that lets the next line start with such a sign,
    only where there is no other. Where none is in reach it is broken at the edge, and then up to three signs earlier where the next
    line would start with one of them. least: not before this many signs, where the edge allows it. One pass over what fits."""
    edge = max(fitting(name, room), 1)
    if edge >= len(name):
        return edge, False
    least, second = least if 1 <= least <= edge else 1, 0
    for at in range(edge, 0, -1):
        before, after = name[at - 1], name[at]
        if after == " " and at + 1 >= least and name[:at].strip():
            good = name[at:].lstrip()[:1] not in tuple(BREAKS)
        elif before in BREAKS and after not in BREAKS and at >= max(least, 2):
            good = not (before == "." and name[at - 2].isdigit() and after.isdigit())
        else:
            continue
        if good:
            return at, True
        second = second or at
    if second:
        return second, True
    for at in range(edge, max(edge - 4, least - 1, 0), -1):
        if name[at] not in BREAKS and wide(name[at]):
            return at, False
    return edge, False


def split_name(name, first, later=None, most=None):
    """A long name on as many lines as it needs, broken as name_break() says: wrapped, not cut. most: the lines it may take. A break
    after a sign that would leave more than those lines hold gives way to a later one, so that an early sign does not cost the end
    of a name that fits."""
    lines, room, rest = [], max(first, 1), max(later or first, 1)
    while width(name) > room and len(lines) < 4:
        least = len(name) - fitting(name[::-1], (most - len(lines) - 1) * rest) if most else 1
        at = name_break(name, room, least)[0]
        lines.append(name[:at].rstrip(" "))
        name, room = name[at:].lstrip(" "), rest
    return lines + [cut(name, room)]


def name_lines(name, first, later=None, most=2):
    """The lines of a name whose first line has this room, at most `most`, and how it stands there, the smaller the better: (0 whole
    on one line, 1 whole and broken only after a sign of BREAKS or at a space, 2 whole and broken in a word, 3 cut; the signs that a
    cut hides)."""
    first, rest = max(first, 1), max(later or first, 1)
    lines, left, well = split_name(name, first, later, most) if most > 1 else [name], name, True
    for line in lines[:most - 1] if len(lines) > most else lines[:-1]:          # left: the name after these lines
        left = left[len(line):]
        well, left = well and (line[-1:] in tuple(BREAKS) or left[:1] == " "), left.lstrip(" ")
    if len(lines) > most:
        lines = lines[:most - 1] + [left]
    lines = [cut(line, rest if i else first) for i, line in enumerate(lines)]
    signs, shown = name.replace(" ", ""), "".join(lines).replace(" ", "")
    if shown != signs:
        return lines, (3, len(signs) - len(shown) + 1)
    return lines, (0 if len(lines) == 1 else 1 if well else 2, 0)


def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def size_text(changed, gap="  "):
    """The size of a change: files, lines added, lines removed. No colour: it is a size, not a verdict."""
    return "%s%s+%d −%d" % (plural(changed[0], "file"), gap, changed[1], changed[2])


@functools.lru_cache(maxsize=1024)
def asked_lines(asked, room, most=1):
    """What the person asked for, in their words, in quotation marks, on at most this many lines: all of it when it fits, else its first
    whole words. Only as many words of a long request are tried as these lines can hold."""
    if not asked or most < 1:
        return ()
    room = max(room, 4)
    lines = wrap("“" + asked + "”", room) if width(asked) <= (most + 1) * room else None
    if lines and len(lines) <= most:
        return tuple(lines)
    words, count, used = asked.split(), 0, 0
    while count < len(words) - 1 and used <= most * room:
        used += width(words[count]) + 1
        count += 1
    for count in range(count, -1, -1):
        lines = wrap("“" + " ".join(words[:count]).rstrip(",.:;") + "…”", room)
        if len(lines) <= most or not count:
            return tuple(lines[:most])


def age(since, now):
    if not since:
        return ""
    s = max(0, int(now) - since)
    return "now" if s < 60 else "%dm" % (s // 60) if s < 3600 else "%dh" % (s // 3600) if s < 86400 else "%dd" % (s // 86400)


def length(seconds):
    """How long something took: 12m, 1h, 1h 10m."""
    hours, minutes = seconds // 3600, seconds % 3600 // 60
    return ("%dh %dm" % (hours, minutes) if minutes else "%dh" % hours) if hours else "%dm" % minutes


# ---- the grid ----------------------------------------------------------------------------------------
class Screen:
    """A grid of cells: (sign, role of the text, role of the background, style), where style holds b, i and u. Rows are added as they are
    written to, so a list that is longer than the window can be drawn whole and then shown in part. Writing beside the grid is dropped."""
    dry, MOST = False, 3000

    def __init__(self, cols, rows, look="dark", motion="lively", round_ends=True, bg="PANEL"):
        self.cols, self.rows, self.bg, self.look, self.motion = max(cols, 1), max(rows, 1), bg, look, motion
        self.round = round_ends and look in ("dark", "light")
        self.tinted = look in ("dark", "light")          # areas have a colour of their own. Without it a thin bar marks them
        self.cells = [self.blank() for _ in range(self.rows)]
        self.spans, self.spots = [], []                  # rows and what they are about: (first, after, id); places to click: (row, first, after, what)
        self.columns = {}                                # which columns a thing has, where that is not the whole width: (first, after)
        self.heads = []                                  # the rows of the headings
        self.short = set()                               # who needs you and is drawn without its figure, because its card is not in view whole
        self.asks = {}                                   # the rows of what a card asks, so that a cut through them can say so: (first, after, the one after its name)
        self.at_right = {}                               # in the row of view names: the columns where date and clock begin, as far as they are there
        self.order = []                                  # every thing of the list from top to bottom, also what is out of sight
        self.follow = None                               # the thing that has to be in sight although the keyboard is not on it
        self.hold = True                                 # what the keyboard is on has to be in sight too
        self.level = self.end = self.top = self.shown = self.most = self.low = 0
        self.edges = self.part = 0                       # the rows that say what is out of sight, and the things that are shown in part
        self.way = None                                  # how the view gave way to fit: two pictures with the same value differ only in rows that can be spared
        self.airy = False                                # the Overview has a free row between rows of one status that have no figure
        self.step = 3                                    # how many rows one step of the wheel moves

    def blank(self):
        return [(" ", "NAME", self.bg, "")] * self.cols

    def row(self, y):
        while y >= len(self.cells) and len(self.cells) < self.MOST:
            self.cells.append(self.blank())
        return self.cells[y] if 0 <= y < len(self.cells) else None

    def put(self, x, y, text, fg=None, bg=None, bold=False, italic=False, under=False):
        """Write text at column x, row y. Without bg the background that is there stays. Returns the column after it."""
        line = self.row(y)
        if line is None:
            return x + width(text)
        style, cols, fg = ("b" if bold else "") + ("i" if italic else "") + ("u" if under else ""), self.cols, fg or "NAME"
        for sign in text:
            size = wide(sign)
            if not size:                                 # it sits on the sign before it
                at = x - 1 if x < 1 or x > cols or line[x - 1][0] else x - 2           # the second cell of a wide sign holds nothing
                if 0 <= at < cols and line[at][0].strip():
                    line[at] = (line[at][0] + sign,) + line[at][1:]
                continue
            if 0 <= x and x + size <= cols:
                line[x] = (sign, fg, bg or line[x][2], style)
                if size == 2:
                    line[x + 1] = ("", fg, bg or line[x + 1][2], style)
            x += size
        return x

    def right(self, x_end, y, text, **style):
        """Write text so that it ends just before column x_end."""
        return self.put(x_end - width(text), y, text, **style)

    def fill(self, x, y, w, h, bg):
        for yy in range(y, y + h):
            line = self.row(yy)
            for xx in range(max(x, 0), min(x + w, self.cols)) if line is not None else ():
                line[xx] = (" ", "NAME", bg, "")

    def at(self, x, y):
        """The background that is at a cell now."""
        return self.cells[y][x][2] if 0 <= y < len(self.cells) and 0 <= x < self.cols else self.bg

    def sprite(self, x, y, pixels, colours):
        """A small picture, two pixels per cell in height. A sign that is not in colours lets the background show."""
        rows = list(pixels) + ([""] if len(pixels) % 2 else [])
        for r in range(0, len(rows), 2):
            top, bottom, line = rows[r], rows[r + 1], self.row(y + r // 2)
            for i in range(max(len(top), len(bottom))) if line is not None else ():
                t, b = colours.get(top[i]) if i < len(top) else None, colours.get(bottom[i]) if i < len(bottom) else None
                if 0 <= x + i < self.cols and (t or b):
                    line[x + i] = ("▀", t, b, "") if t and b else ("▀", t, line[x + i][2], "") if t else ("▄", b, line[x + i][2], "")

    def tint(self, y0, y1, colour, x=0, w=None):
        """Give the rows y0 .. y1-1, drawn already, another background wherever the panel still shows."""
        for yy in range(y0, y1):
            line = self.row(yy)
            for xx in range(max(x, 0), min(x + (self.cols if w is None else w), self.cols)) if line is not None else ():
                if line[xx][2] == self.bg:
                    line[xx] = line[xx][:2] + (colour,) + line[xx][3:]
                if line[xx][1] == self.bg and line[xx][0] == "▀" and line[xx][2] != colour:
                    line[xx] = (line[xx][0], colour) + line[xx][2:]         # half a cell of a figure, drawn with the two colours exchanged

    def mark(self, y0, y1, what, x=0, w=None):
        self.spans.append((y0, y1, what))
        if w is not None:
            self.columns[what] = (x, x + w)

    def under(self, x, y):
        """What a click on this cell is about: the place to click there, or nothing, and the thing that stands there, or nothing."""
        what = next((what for row, x0, x1, what in self.spots if row == y and x0 <= x < x1), None)
        if what and not what.startswith("desk-"):
            return what, None
        for y0, y1, one in self.spans:
            x0, x1 = self.columns.get(one, (0, self.cols))
            if y0 <= y < y1 and x0 <= x < x1:
                return (one, None) if one == "put-away" else (what, one)
        return what, None

    def window(self, rows):
        """Exactly this many rows, from the top."""
        self.cells = [self.row(y) or self.blank() for y in range(rows)]
        self.rows = rows
        return self

    # ---- output
    def lines(self):
        """Every row as text for the terminal, with the codes of this look."""
        out, known, look = [], {}, self.look
        for line in self.cells[:self.rows]:
            parts, last = [], None
            for sign, fg, bg, style in line:
                key = (fg, bg, style)
                if key not in known:
                    known[key] = codes(look, fg, bg, style)
                if key != last:
                    parts.append("\x1b[" + ";".join(["0"] + known[key][0]) + "m")
                    last = key
                parts.append(" " * bool(sign) if known[key][1] else sign)
            out.append("".join(parts) + "\x1b[0m")
        return out

    def changes(self, before=None):
        """What the terminal has to be told so that it shows this picture instead of the one before: only the cells that differ, each run of
        them at its own place, so that nothing flickers. Without one before, or with one of another size or look: every cell. A row with a
        sign that is not one cell wide is sent whole, because terminals do not agree on where the rest of such a row is."""
        if before is not None and (before.cols, before.rows, before.look) != (self.cols, self.rows, self.look):
            before = None
        out, known = [], {}

        def send(y, x, cells):
            last = None
            out.append("\x1b[%d;%dH" % (y + 1, x + 1))
            for sign, fg, bg, style in cells:
                key = (fg, bg, style)
                if key not in known:
                    known[key] = codes(self.look, fg, bg, style)
                if key != last:
                    out.append("\x1b[" + ";".join(["0"] + known[key][0]) + "m")
                    last = key
                out.append(" " * bool(sign) if known[key][1] else sign)
        for y, line in enumerate(self.cells[:self.rows]):
            old = before.cells[y] if before is not None else None
            if line == old:
                continue
            if old is None or any(len(sign) != 1 or wide(sign) != 1 for cells in (old, line) for sign, *_ in cells):
                send(y, 0, line)
                continue
            x = 0
            while x < self.cols:
                first = x
                while x < self.cols and line[x] != old[x]:
                    x += 1
                if x > first:
                    send(y, first, line[first:x])
                x += 1
        return "".join(out) + "\x1b[0m" if out else ""

    def text(self):
        """Every row as words only. A sign in the colour of its own background is not seen on screen, so it is not written here either."""
        table = LOOKS[self.look]
        return ["".join(sign if table[fg] != table[bg] else " " * bool(sign) for sign, fg, bg, _ in line).rstrip() for line in self.cells[:self.rows]]


class Dry(Screen):
    """A screen that keeps nothing: the same code that draws a list also measures how many rows it takes."""
    dry = True

    def __init__(self, like):
        self.cols, self.rows, self.bg, self.look, self.motion, self.round, self.tinted = like.cols, like.rows, like.bg, like.look, like.motion, like.round, like.tinted
        self.cells, self.spans, self.spots, self.heads, self.follow, self.asks = [], [], [], [], None, {}

    def put(self, x, y, text, fg=None, bg=None, bold=False, italic=False, under=False):
        return x + width(text)

    def fill(self, *args, **more): pass
    def sprite(self, *args, **more): pass
    def tint(self, *args, **more): pass
    def mark(self, *args, **more): pass
    def at(self, x, y): return self.bg


# ---- CREATURE ----------------------------------------------------------------------------------------
# The one place that knows what the figure looks like: its poses for each status at both sizes, how it moves, and which part has which
# role. Another character replaces this block, up to the line that ends it. No other code names a pixel.
#
# Claude Code's own creature, drawn in quarter cells (two "pixels" a cell each way) in one flat colour.
# X = the creature, g = the desk, k = the keys on it, s = the screen, p = the sheet a finished one holds out, h = the glass of the
# hourglass, n = the sand in it, . = nothing. Every pose is 9 cells wide.
QUARTERS = " ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█"
POSES = {
    "needs": ["..XX..............",          # on its feet, taller than everyone, one arm straight up; holds still. 4 rows.
              "..XX..............",
              "..XX.XXXXXXXXXXXX.",
              "..XX.XX.XXXXXX.XX.",
              "..XXXXXXXXXXXXXXXX",
              ".....XXXXXXXXXXXX.",
              "......X.X....X.X..",
              "......X.X....X.X.."],
    "wave": ["..................",           # only while it waves: the whole arm out to the side, the hand up
             "..................",
             ".....XXXXXXXXXXXX.",
             "XX...XX.XXXXXX.XX.",
             "XXXXXXXXXXXXXXXXXX",
             ".....XXXXXXXXXXXX.",
             "......X.X....X.X..",
             "......X.X....X.X.."],
    "done": ["..................",           # on its feet, arms down, holds out a sheet: its work, not checked yet
             ".XXXXXXXXXXXX.....",
             ".XX.XXXXXX.XX.pppp",
             "XXXXXXXXXXXXXXpppp",
             ".XXXXXXXXXXXX.pppp",
             "..X.X....X.X......"],
    "cheer": ["XX..............XX",          # only when it finishes, for two frames: both arms up
              "XX.XXXXXXXXXXXX.XX",
              "XX.XX.XXXXXX.XX.XX",
              ".XXXXXXXXXXXXXXXX.",
              "...XXXXXXXXXXXX...",
              "....X.X....X.X...."],
    "turn": ["..................",           # sits on the floor (no legs), looks over to your side
             "..................",
             "...XXXXXXXXXXXX...",
             "...XXXX.XXXXX.X...",
             ".XXXXXXXXXXXXXXXX.",
             "...XXXXXXXXXXXX..."],
    "idle": ["..................",           # asleep: sunk half a row lower, eyes shut (two short dark lines)
             "..................",
             "..................",
             "...XXXXXXXXXXXX...",
             ".XXXXXXXXXXXXXXXX.",
             "...XXXXXXXXXXXX..."],
    "paused": ["..................",         # sits on the floor beside a small hourglass, one empty cell between them:
               "..................",         # it waits for the usage limit. The sand at the foot of the glass has a second tone.
               ".XXXXXXXXX..hhhhhh",
               ".XXX.XXX.X...hhhh.",
               "XXXXXXXXXX....nn..",
               ".XXXXXXXXX..nnnnnn"],
    "stand": ["..................",          # only when it finishes: on its feet, arms down
              "...XXXXXXXXXXXX...",
              "...XX.XXXXXX.XX...",
              ".XXXXXXXXXXXXXXXX.",
              "...XXXXXXXXXXXX...",
              "....X.X....X.X...."],
    "rise": ["..................",           # only when it starts to need you: on its feet, arm still down. 4 rows.
             "..................",
             ".....XXXXXXXXXXXX.",
             ".....XX.XXXXXX.XX.",
             "...XXXXXXXXXXXXXXX",
             ".....XXXXXXXXXXXX.",
             "......X.X....X.X..",
             "......X.X....X.X.."],
}
SHUT_EYES = (2, 6)                                         # the cells (from the left) that hold a shut eye
PARTS = {"g": "DESK", "k": "KEYBOARD", "s": "GLASS", "l": "LIT", "p": "PAPER", "h": "HOUR", "n": "SAND"}     # which part has which role
# The calm loop: only the text on the small screen changes, one cell at a time, on every second frame (frames are 500 ms, so about once
# a second). (cells on line 1, on line 2) and, at double size, three lines.
CALM_SMALL = [(2, 1), (3, 1), (3, 2), (2, 2)]
CALM_BIG = [(3, 2, 0), (4, 2, 0), (4, 3, 0), (3, 3, 0)]
# The lively loops of the whole window, 8 frames of 350 ms; the kind of work shows.
TYPE_HAND = ["up", "down", "up", "up", "down", "up", "down", "up"]            # typing: an uneven rhythm
TYPE_SMALL = [(0, 0), (1, 0), (2, 0), (3, 0), (3, 1), (3, 2), (3, 3), (3, 3)]
TYPE_BIG = [(0, 0, 0), (2, 0, 0), (4, 0, 0), (4, 1, 0), (4, 3, 0), (4, 3, 2), (4, 3, 4), (4, 3, 4)]
READ_SMALL, READ_BIG = [3, 1, 2, 3], [4, 2, 3, 1]                             # reading: the page scrolls, the eyes go along
TEST_SMALL, TEST_BIG = [0, 1, 1, 2, 2, 3, 3, 3], [0, 1, 1, 2, 3, 3, 4, 4]     # running tests: one thick bar fills
# What it does once: it stands up when it starts to need you, and gets up when it finishes. One pose for each frame after the first.
ONCE = {"stand": ["desk", "rise", "needs", "wave", "needs", "wave", "needs", "wave", "needs", "needs"],
        "finish": ["desk", "stand", "cheer", "cheer", "done", "done"]}
# Seconds that one frame of each movement lasts. Getting up at a finish is held twice as long as standing up to ask: it has four frames
# that differ from the rest, and with 0.16 s each it was over in 0.6 s, too short to notice from the side of the eye. Now it lasts 1.3 s.
FRAME = {"calm": 0.5, "lively": 0.35, "once": 0.16, "finish": 0.32}


def work_state(t=0, kind="edit", mode="calm", phase=0, still=False):
    """What a Working figure shows at frame t: where its hand is, whether its eyes moved, and the cells of text on its screen (small: two
    lines of up to 3; double size: three lines of up to 4). phase keeps two figures out of step. still: it does not move."""
    if mode == "calm":
        s = 0 if still else ((t + phase) // 2 + phase) % 4
        return {"hand": "down", "eyes": 0, "small": CALM_SMALL[s], "big": CALM_BIG[s], "bar": False}
    f = 0 if still else (t + 3 * phase) % 8
    if kind == "read":
        k = f // 2
        return {"hand": "down", "eyes": f % 2, "small": (READ_SMALL[k % 4], READ_SMALL[(k + 1) % 4]), "big": tuple(READ_BIG[(k + i) % 4] for i in range(3)), "bar": False}
    if kind == "test":
        return {"hand": "up" if f == 0 else "down", "eyes": 0, "small": (TEST_SMALL[f], 0), "big": (0, TEST_BIG[f], 0), "bar": True}
    if kind == "think":
        return {"hand": "down", "eyes": (f // 2) % 2, "small": (f // 4 % 2, 0), "big": (f // 4 % 2, 0, 0), "bar": False}
    return {"hand": TYPE_HAND[f], "eyes": 0, "small": TYPE_SMALL[f], "big": TYPE_BIG[f], "bar": False}


def work_pixels(hand="down", eyes=0):
    """A Working creature at a very small desk: a screen three cells wide stands on the desk, the keys lie before it, both eyes look at
    the screen and one hand is on the keys (down) or above them (up)."""
    up = hand == "up"
    h = lambda on: "XX" if on else ".."
    return [".XXXXXXXXX.." + "ssssss",
            (".XX.XXX.XX.." if eyes else ".XXX.XXX.X..") + "ssssss",
            "XXXXXXXXXX" + h(up) + "ssssss",
            ".XXXXXXXXX" + h(not up) + "ssssss",
            "ggggggggkkkkgggggg",
            ".g..............g."]


def quarters(c, x, y, rows, colours, bg=None):
    """Draw quarter-cell pixels. A cell may hold one colour on the background, or two colours and no gap."""
    rows = list(rows) + ([""] if len(rows) % 2 else [])
    span = max(len(r) for r in rows)
    rows = [r.ljust(span + span % 2, ".") for r in rows]
    for cy in range(len(rows) // 2):
        for cx in range(len(rows[0]) // 2):
            px = [rows[2 * cy][2 * cx], rows[2 * cy][2 * cx + 1], rows[2 * cy + 1][2 * cx], rows[2 * cy + 1][2 * cx + 1]]
            kinds = [k for k in dict.fromkeys(px) if k in colours]
            if not kinds or len(kinds) > 2:
                continue
            mask = sum(1 << i for i, k in enumerate(px) if k == kinds[0])
            under = colours[kinds[1]] if len(kinds) == 2 else bg
            if mask == 12:                                   # a lower half: drawn as an upper half with the colours exchanged, which
                under = under or c.at(x + cx, y + cy)        # ends on the same pixel as the quarter blocks beside it
                c.put(x + cx, y + cy, "▀", fg=under, bg=colours[kinds[0]])
            else:
                c.put(x + cx, y + cy, QUARTERS[mask], fg=colours[kinds[0]], bg=under)


def figure(c, x, y, state, t=0, bg=None, size="side", colour=None, screen=True, kind="edit", mode="calm", phase=0, still=False):
    """Draw the creature in the flat colour of its status. state may also be a pose that it has only while it moves. size: 'side' (Needs
    you 4 rows, the others 3) or 'big' (double size). mode: 'calm' or 'lively'. screen=False: the screen of a Working one is off.
    One whose status is not known is the grey figure of Idle without the z's: nobody knows that it sleeps. Returns the rows it takes."""
    asleep = state == "idle"
    if state not in POSES and state != "work":
        state = "idle"
    colour = colour or ("FIGURE_GREY" if state == "idle" else "c_" + state)
    still, mode = still or c.motion == "still", "calm" if c.motion == "calm" else mode
    st = work_state(t, kind, mode, phase, still) if state == "work" else None
    rows = work_pixels(st["hand"], st["eyes"]) if st else POSES[state]
    if c.dry:
        return len(rows) if size == "big" else (len(rows) + 1) // 2
    under = bg or c.at(x, y)
    palette = dict(PARTS, X=colour, e=under)
    if size == "big":
        return big_figure(c, x, y, state, rows, palette, st if screen else None, asleep)
    quarters(c, x, y, rows, palette, bg=bg)
    if st and screen:
        if st["bar"]:                                        # a thick bar: tests run
            c.put(x + 6, y, "▄" * st["small"][0], fg="LIT", bg="GLASS")
        else:                                                # thin light lines: text
            for line, cells in enumerate(st["small"]):
                c.put(x + 6, y + line, "━" * cells, fg="LIT", bg="GLASS")
    if state == "idle":
        for cell in SHUT_EYES:                               # a shut eye: a short dark line across one cell
            c.put(x + cell, y + 2, "▆", fg=colour, bg=under)
    if asleep:
        c.put(x + 5, y, "z", fg="QUIET_TEXT", bg=bg)
        c.put(x + 7, y, "z", fg="FAINT", bg=bg)
    return (len(rows) + 1) // 2


def big_figure(c, x, y, state, rows, palette, st=None, asleep=False):
    """The same creature at double size: every quarter-cell pixel becomes a whole cell (18 cells wide, 6 rows; Needs you 8). Half blocks
    give the screen three lines of text and the sleeper its shut eyes."""
    px = [list(r.ljust(18, ".")) for r in rows for _ in (0, 1)]
    if st:
        for line, cells in enumerate(st["big"]):
            for k in range(cells):
                px[1 + 2 * line][13 + k] = "l"
                if st["bar"]:
                    px[2 + 2 * line][13 + k] = "l"
    if state == "idle":
        for cell in SHUT_EYES:
            px[8][2 * cell] = px[8][2 * cell + 1] = "e"
    c.sprite(x, y, ["".join(r) for r in px], palette)
    if state == "done":                                      # the sheet it holds out: two lines of writing on it
        c.put(x + 15, y + 2, "━━", fg=palette["s"], bg=palette["p"])
        c.put(x + 15, y + 3, "━", fg=palette["s"], bg=palette["p"])
    if asleep:
        c.put(x + 10, y + 2, "z", fg="QUIET_TEXT")
        c.put(x + 13, y + 1, "z", fg="FAINT")
    return len(rows)


def scene(c, y, night):
    """Nobody is working: a small still scene in greys only (a status colour here would say that something needs the person). The
    creature sleeps at its desk, eyes shut, the screen off; the window is dark with a pale moon at night and pale without one by day.
    Nothing moves. y is its upper half row. Returns the row after the floor."""
    cols = c.cols
    c.put(0, y, "▄" * cols, fg="WALL", bg="PANEL")
    c.fill(0, y + 1, cols, 5, bg="WALL")
    c.put(0, y + 6, "▀" * cols, fg="FLOOR", bg="PANEL")
    if c.dry:
        return y + 7
    sleeper = ["........................",
               "..XXXXXXXXXXXX....ssssss",
               "..XXXXXXXXXXXX....ssssss",
               "XXXXXXXXXXXXXXXXX.ssssss",
               "gggggggggggggggggggggggg",
               ".g....................g."]
    quarters(c, 3, y + 3, sleeper, {"X": "FIGURE_GREY", "g": "DESK", "s": "GLASS"}, bg="WALL")
    for cell in (2, 5):                                      # shut eyes: two short dark lines
        c.put(3 + cell, y + 4, "▆", fg="FIGURE_GREY", bg="WALL")
    c.put(8, y + 2, "z", fg="QUIET_TEXT", bg="WALL")
    c.put(10, y + 1, "z", fg="FAINT", bg="WALL")
    panes = [list(row) for row in ("FFFFFFFFF", "FkkkFkkkF", "FkkkFkkkF", "FFFFFFFFF", "FkkkFkkkF", "FkkkFkkkF", "FkkkFkkkF", "SSSSSSSSS")]
    if night:
        panes[1][6] = "m"                                    # the moon, high
    c.sprite(21, y + 1, ["".join(row) for row in panes], {"F": "LINE", "k": "BAR" if night else "PANE", "S": "DESK", "m": "SAND"})
    return y + 7
# ---- end of CREATURE ---------------------------------------------------------------------------------


# ---- the moment, as the views use it -------------------------------------------------------------------
class Facts:
    """A moment in the words of the views. Every text in it is safe to draw, and a field of another shape than expected is left out. A
    Claude or a thing in "For you" that cannot be read at all costs only itself."""
    LAST = 32503680000                      # the year 3000: a time after it is not a time

    def __init__(self, m, still=False):
        m = m if isinstance(m, dict) else {}
        self.now, self.still = min(max(number(m.get("now")), 0), self.LAST), still
        zone = m.get("zone")
        self.zone = max(-86400, min(number(zone), 86400)) if zone is not None else time.localtime(self.now).tm_gmtoff
        self.keyboard, self.prefix, self.menu, self.client = bool(m.get("keyboard")), said(m.get("prefix"), 20), bool(m.get("menu")), m.get("client")
        home = said(m.get("home"), 400).rstrip("/")
        self.whole = bool(m.get("whole"))                    # the list has the whole window, whatever is drawn in it
        self.sessions, self.all = [], []
        sessions = m.get("sessions") if isinstance(m.get("sessions"), list) else []
        for x in sessions:
            windows = x.get("windows") if isinstance(x, dict) else None
            tabs, project = [], said(x.get("name"), 200) if isinstance(x, dict) else ""
            for w in (windows.values() if isinstance(windows, dict) else []):
                if not isinstance(w, dict):
                    continue
                n, found = said(str(w.get("index", "")), 6), [a for a in w.get("agents") or [] if isinstance(a, dict)] if isinstance(w.get("agents"), list) else []
                for a in found:
                    try:
                        one = self.person(a, project, n, home)
                    except Exception:
                        continue
                    tabs.append({"n": n, "name": one["name"], "here": one["here"], "id": one["id"], "claude": one})
                    self.all.append(one)
                if not found:
                    tabs.append({"n": n, "name": said(w.get("name"), 200), "here": bool(w.get("here")), "id": said(w.get("target"), 80), "claude": None})
            self.sessions.append({"name": project, "tabs": tabs})
        self.shown = sorted((a for a in self.all if not a["away"]), key=self.need)
        self.hidden = sorted((a for a in self.all if a["away"]), key=self.need)
        self.unknown = sum(a["state"] == "unknown" for a in self.all)
        working = [a["id"] for a in self.shown if a["state"] == "work"]
        for a in self.all:
            a["phase"] = working.index(a["id"]) if a["id"] in working else 0
        usage = m.get("usage") if isinstance(m.get("usage"), dict) else {}
        pair = lambda key: usage[key] if isinstance(usage.get(key), list) and len(usage[key]) == 2 else None
        self.usage = [(label, min(max(number(pair(key)[0]), 0), 100), self.clock(number(pair(key)[1])) if first else "")
                      for label, key, first in (("5 hours", "5h", True), ("week", "week", False)) if pair(key)]
        self.near_limit = any(label == "5 hours" and used >= 90 for label, used, _ in self.usage)
        away = m.get("away") if isinstance(m.get("away"), list) and len(m["away"]) == 2 else None
        self.left_at, self.away = (number(away[0]), max(0, number(away[1]) - number(away[0]))) if away else (0, 0)
        once = m.get("flourish") if isinstance(m.get("flourish"), dict) else {}
        self.once = {pane: (kind, number(frame)) for pane, found in once.items() if isinstance(found, list) and len(found) == 2 for kind, frame in [found] if one_of(kind, ONCE)}
        self.note, self.typing, self.full = said(m.get("note"), 400), said(m["typing"], 400) if isinstance(m.get("typing"), str) else None, bool(m.get("full"))
        asking = m.get("asking") if isinstance(m.get("asking"), dict) else None
        self.asking = {"name": said(asking.get("name"), 200), "detail": said(asking.get("detail"), 400)} if asking else None
        self.keep(m.get("store") if isinstance(m.get("store"), dict) else {})

    def person(self, a, project, n, home):
        state = one_of(a.get("status"), ORDER) or one_of(a.get("state"), ORDER, "idle")
        steps, changed, since = a.get("steps"), a.get("changed"), number(a.get("since"))
        pair = lambda found, size: [number(v) for v in found] if isinstance(found, list) and len(found) == size else None
        folder = said(a.get("folder"), 400)
        if home and (folder == home or folder.startswith(home + "/")):
            folder = "~" + folder[len(home):]
        command = said(" ⏎ ".join(part.strip() for part in a["command"].strip().split("\n")), 1600) if isinstance(a.get("command"), str) else ""
        return {"id": said(a.get("target"), 40), "state": state, "name": said(a.get("name"), 200) or "?", "n": n, "session": project, "here": bool(a.get("here")),
                "for": "" if state == "paused" else age(since, self.now), "since": since, "title": said(a.get("title"), 300),
                "asked": said(a.get("task"), 600), "doing": said(a.get("doing"), 60), "kind": one_of(a.get("work"), ("read", "edit", "test", "think"), "edit"),
                "steps": pair(steps, 2) if pair(steps, 2) and pair(steps, 2)[1] > 0 else None, "why": said(a.get("why"), 600), "command": command,
                "word": one_of(a.get("kind"), ("permission", "question")),
                "until": "goes on at " + self.clock(number(a.get("until"))) if number(a.get("until")) else "end not known",
                "changed": pair(changed, 3), "said": said(a.get("said"), 600), "asks": [said(text, 300) for text in a.get("asks") or [] if said(text)] if isinstance(a.get("asks"), list) else [],
                "folder": folder, "branch": said(a.get("branch"), 200), "shares": said(a.get("shares"), 200), "quiet": length(number(a.get("quiet"))) if number(a.get("quiet")) else "",
                "context": number(a.get("context")) if a.get("context") is not None else None,
                "did": [said(text, 300) for text in a.get("did") or [] if said(text)] if isinstance(a.get("did"), list) else [], "step": said(a.get("step"), 300),
                "touched": pair(a.get("touched"), 2) or [0, 0], "away": bool(a.get("away")) and not (state == "needs" and a.get("kind")), "sid": said(a.get("sid"), 80), "pid": said(str(a.get("pid", "")), 20)}

    @staticmethod
    def need(a):
        """Order of need. Needs you and Finished: the longest wait first. Working: the ones with a warning first. By seconds and then by
        the number of the pane, never by a name or a text: a project that gets another name must not move its rows."""
        state, pane = a["state"], int(a["id"][1:]) if a["id"][1:].isascii() and a["id"][1:].isdigit() else 0
        if state in ("needs", "done"):
            return (ORDER[state], a["since"] or 1e12, pane)
        if state == "work":
            return (ORDER[state], 0 if a["quiet"] else 1 if a["shares"] else 2, pane)
        return (ORDER[state], 0, pane)

    def keep(self, store):
        """The "For you" list: what is to check, what Claudes left (asks before notes) and the person's own notes."""
        rows = lambda key: [one for one in store.get(key) or [] if isinstance(one, dict)] if isinstance(store.get(key), list) else []
        living = {a["sid"]: a for a in self.all if a["sid"]}
        self.work, self.left, self.own, gone = [], [], [], {}
        today = self.date(self.now)
        due = lambda day: "" if not day else "today" if day == today else "tomorrow" if day == self.date(self.now + 86400) else self.short_date(day)

        def work(e):
            size, shares, where = e.get("size"), e.get("shares"), one_of(e.get("where"), list(SOURCE) + ["finished"], "ended")
            name = said(e.get("name"), 200) or "?"
            self.work.append({"id": said(e.get("id"), 120), "what": said(e.get("title"), 300) or name, "from": name, "age": age(number(e.get("since")), self.now), "where": where,
                              "changed": [number(v) for v in size] if isinstance(size, list) and len(size) == 3 else None, "pane": said(e.get("pane"), 40),
                              "shares": said(shares[0], 200) if isinstance(shares, list) and shares else ""})
            gone[self.work[-1]["id"]] = where

        def left(e):
            sid, kind = said(e.get("sid"), 120), "ask" if e.get("kind") == "ask" else "note"
            where = "" if sid in living else one_of(e.get("where"), ("closed", "ended")) or one_of(gone.get(sid), ("closed", "ended"), "ended")
            self.left.append({"id": said(e.get("id"), 80), "kind": kind, "text": said(e.get("text"), 300), "from": living[sid]["name"] if sid in living else said(e.get("name"), 200) or "?",
                              "age": age(number(e.get("time")), self.now), "where": where})

        def own(e):
            self.own.append({"id": said(e.get("id"), 80), "text": said(e.get("text"), 300), "due": due(said(e.get("due"), 10))})
        for key, read in (("work", work), ("left", left), ("notes", own)):
            for e in rows(key):
                try:
                    read(e)
                except Exception:           # a thing that cannot be read costs only itself
                    pass
        self.left.sort(key=lambda it: it["kind"] != "ask")
        count = lambda day, key: number(day.get(key)) if isinstance(day, dict) else 0
        self.done_today = count(store.get("today"), "checked") + count(store.get("today"), "closed")
        past = store.get("yesterday")
        self.yesterday = (count(past, "finished"), count(past, "checked"), count(past, "waited") // 60) if isinstance(past, dict) and any(count(past, key) for key in ("finished", "checked", "waited")) else None
        self.waiting = sum(a["state"] == "needs" for a in self.shown)            # one that stopped with an error can be put away: it asks nothing
        self.count = len(self.work) + len(self.left) + len(self.own) + self.waiting         # the number on the tab

    def local(self, when):
        return time.gmtime(min(max(0, when + self.zone), self.LAST))

    def clock(self, when):
        return time.strftime("%H:%M", self.local(when)) if when else ""

    def date(self, when):
        return time.strftime("%Y-%m-%d", self.local(when))

    def day(self):
        t = self.local(self.now)
        return "%s %d %s" % (DAYS[t.tm_wday], t.tm_mday, MONTHS[t.tm_mon - 1])

    @staticmethod
    def short_date(day):
        parts = day.split("-")
        return "%d %s" % (int(parts[2]), MONTHS[int(parts[1]) - 1]) if len(parts) == 3 and all(p.isascii() and p.isdigit() for p in parts) and 1 <= int(parts[1]) <= 12 else ""

    def answer(self):
        """The one-line answer to 'does anything need me', as (words, role, bold) pieces. "to check" is plain bright text: green there
        would read as "correct"."""
        count = lambda state: sum(a["state"] == state for a in self.all)
        n = self.waiting
        parts = [("%d need%s you" % (n, "s" if n == 1 else ""), "w_needs", True)] if n else [(self.nothing().rstrip("."), "BODY", False)]
        parts += [("%d %s" % (count(state), word), "w_" + state, False) for state, word in (("work", "working"), ("paused", "paused")) if count(state)]
        return parts + [("%d to check" % len(self.work), "NAME", False)] * bool(self.work)

    def nothing(self):
        """The answer when nobody is known to need you. With a Claude whose status is not known, that cannot be said."""
        return "%d with status not known." % self.unknown if self.unknown else "Nothing needs you."

    def pose(self, a):
        """The pose of a figure that does something once, or nothing. With the movement switched off there is nothing between two poses."""
        kind, frame = ("", 0) if self.still else self.once.get(a["id"], ("", 0))
        return ONCE[kind][frame - 1] if kind and 1 <= frame <= len(ONCE[kind]) and (kind == "stand") == (a["state"] == "needs") and a["state"] in ("needs", "done") else None


# ---- small parts -------------------------------------------------------------------------------------
def pill(c, x, y, text, colour, under, ink="INK", bold=False):
    """A label on a solid colour, with round ends (or square ones). The orange one is the only solid fill of a status colour. Returns the
    column after it."""
    if not c.round:
        return c.put(x, y, " " + text + " ", fg=ink, bg=colour, bold=bold)
    c.put(x, y, CAP_L, fg=colour, bg=under)
    x = c.put(x + 1, y, text, fg=ink, bg=colour, bold=bold)
    return c.put(x, y, CAP_R, fg=colour, bg=under)


def surface(c, x, y, w, h, colour, under="PANEL"):
    """A raised block with half a row of padding above and below. h counts the two half rows."""
    c.put(x, y, "▄" * w, fg=colour, bg=under)
    c.fill(x, y + 1, w, h - 2, bg=colour)
    c.put(x, y + h - 1, "▀" * w, fg=colour, bg=under)


def lift(c, x, y0, y1, w, colour="RAISED", edge=None, halves=True):
    """Put a raised band behind rows y0 .. y1-1 that are drawn already; half rows above and below. In a look without areas a thin bar
    down its left edge marks it: also where the terminal's black is the band, which cannot be seen in a terminal whose own ground is
    black. halves=False: without the two half rows, for a band whose rows are marked in another way."""
    c.tint(y0, y1, colour, x, w)
    if halves:
        c.put(x, y0 - 1, "▄" * w, fg=colour, bg="PANEL")
        c.put(x, y1, "▀" * w, fg=colour, bg="PANEL")
    if edge and not c.tinted:
        for yy in range(y0, y1):
            c.put(x, yy, "▎", fg=edge)


def rule(c, x, y, w, label, count=None, fg="BODY"):
    """A section heading: the words, then a thin line to the right edge, then an optional count."""
    c.heads.append(y)
    end = c.put(x, y, cut(label, w), fg=fg)
    tail = (" %s" % count) if count is not None else ""
    c.put(end + 1, y, "─" * (w - (end - x) - 1 - len(tail)), fg="LINE")
    if tail:
        c.right(x + w, y, tail, fg="QUIET_TEXT")


def steps_line(c, x, y, done, total, colour, room):
    """Steps as one thin line, the done part in colour, and their number after it: two cells a step, one from 8 steps on, and only the
    number from 17 on or where the line would not fit. Returns the column after it."""
    words = "%d of %d" % (done, total)
    each = next((n for n in ((2, 1) if total < 8 else (1,)) if total < 17 and n * total + 1 + len(words) <= room), 0)
    if each:
        c.put(x, y, "━" * (each * min(done, total)), fg=colour)
        x = c.put(x + each * min(done, total), y, rest_sign(c) * (each * (total - min(done, total))), fg="LINE") + 1
    return c.put(x, y, words, fg="QUIET_TEXT")


def rest_sign(c):
    """The sign for the part of a thin line that is not done or used yet. Colour tells the two parts apart; without colour a thinner
    line does."""
    return "─" if c.look == "none" else "━"


# A key, its word, and a shorter word for a pane that is too narrow for the first.
KEY = {k: (k, word, short) for k, word, short in (("n", "next who needs you", "needs you"), ("d", "changes", "changes"), ("x", "done with it", "done"), ("v", "next view", "view"),
                                                  ("f", "whole window", "window"), ("t", "note", "note"))}
NARROW = ("f", "back to the sidebar", "sidebar")
KEY_ORDER = "ndxtvf"                    # the keys of the last rows stand in this order, in every view and every state
CHECKED, BACK, CLOSE = ("x", "checked", "checked"), ("x", "bring it back", "back"), ("x", "done with it", "done")


def keys(c, y, pairs, x=1, gap=2, bright=True, end=None):
    """A quiet line of keys: the key a little brighter than its word. Each is a place to click. Where the line is too narrow, the words
    are the short ones, and a key that still does not fit whole is left out: no word is cut. end: the column after the last free one."""
    end, found = c.cols - 1 if end is None else end, [KEY[k] if isinstance(k, str) else k for k in pairs]
    short = x + sum(len(one[0]) + 1 + len(one[1]) for one in found) + gap * (len(found) - 1) > end
    for one in found:
        key, word, first = one[0], one[-1] if short else one[1], x
        if x + len(key) + 1 + len(word) > end:
            continue
        x = c.put(x, y, key, fg="BODY" if bright else "QUIET_TEXT")
        x = c.put(x + 1, y, word, fg="QUIET_TEXT")
        c.spots.append((y, first, x, "key-" + key))
        x += gap
    return x


def foot(c, f, first, second=(), right=""):
    """The foot of the sidebar: at most two lines of keys. right: a quiet count at the right end of the last line; the keys keep clear
    of it. While the keyboard is somewhere else a bare key would be typed into Claude, so then the keys are quiet and the row above
    them names the key to this list."""
    last, end = c.rows - 1, c.cols - 1
    if not f.keyboard and f.prefix:
        key, words = ("Space", ("menu",)) if f.menu else ("a", ("keys to this list", "keys to the list", "keys here"))         # fewer words before one is cut
        forms = ["%s %s  %s" % (f.prefix, key, one) for one in words]
        c.put(1, last - 2, next((one for one in forms if width(one) <= c.cols - 2), cut(forms[-1], c.cols - 2)), fg="QUIET_TEXT")
        c.spots.append((last - 2, 0, c.cols, "keyboard"))
    if right and len(right) + 2 <= c.cols:
        c.right(c.cols - 1, last, right, fg="QUIET_TEXT")
        c.spots.append((last, c.cols - 1 - len(right), c.cols - 1, "put-away"))
        end -= len(right) + 2
    lines = [[NARROW if one == "f" and f.whole else KEY[one] if isinstance(one, str) else one for one in line] for line in (first, second) if line]     # a window too small for desks
    ends = [c.cols - 1] * (len(lines) - 1) + [end]
    full = lambda line: 1 + sum(len(one[0]) + 1 + len(one[1]) for one in line) + 2 * (len(line) - 1)
    for key in "vf":                                         # the two keys that work everywhere are offered wherever one fits in its place
        if any(one[0] == key for line in lines for one in line):                # with the long words: a later line first
            continue
        for i in reversed(range(len(lines))):
            before = [one for one in lines[i] if KEY_ORDER.index(one[0]) < KEY_ORDER.index(key)]
            longer = before + [NARROW if key == "f" and f.whole else KEY[key]] + lines[i][len(before):]
            if all(KEY_ORDER.index(one[0]) < KEY_ORDER.index(key) for line in lines[:i] for one in line) \
                    and all(KEY_ORDER.index(one[0]) > KEY_ORDER.index(key) for line in lines[i + 1:] for one in line) and full(longer) <= ends[i]:
                lines[i] = longer
                break
    for i, line in enumerate(lines):
        keys(c, last - (len(lines) - 1 - i), line, bright=f.keyboard, end=ends[i])


def instead_lines(f, cols):
    """What stands in the foot's place, in bright text: a short note, the question before closing (with the whole name of what would
    be closed), or the line for typing a note. As lines of (text, role, bold, what a click on it means); none when the foot stays.
    While the keyboard is somewhere else, the line for typing is quiet and has no text cursor: what is typed then goes to Claude."""
    if f.asking:
        return ([(line, "NAME", True, "") for line in wrap("Close %s?" % f.asking["name"], cols - 2, 3, whole=True)] + [(line, "BODY", False, "") for line in wrap(f.asking["detail"], cols - 2, 2)]
                + [("y close it", "NAME", False, "yes"), ("n keep it", "NAME", False, "no")])
    if f.typing is not None:
        here, room = f.keyboard, cols - 2
        text = wrap(f.typing + "▏" * here, room, whole=True)[-6:] or [""]
        said = [line for one in ("The note is full." if f.full else "", f.note) for line in wrap(one, room, 4, whole=True)]          # f.note: that it could not be kept
        keys_ = "Enter keep   Esc drop" if here else f.prefix + " a  go on typing" if f.prefix else "A click goes on typing"
        lines = [("Your note:", "QUIET_TEXT", False)] + [(line, "NAME" if here else "QUIET_TEXT", False) for line in text] + [(line, "NAME", True) for line in said] + [(cut(keys_, room), "QUIET_TEXT" if here else "BODY", False)]
        return [(*line, "keyboard") for line in lines]       # a click on it brings the keyboard, or leaves it here
    return [(line, "NAME", False, "") for line in wrap(f.note, cols - 2, 4, whole=True)]


def instead(c, f, lines=None):
    """Draw those lines over the last rows, growing upwards, under one blank row. The views leave these rows free: they lay out what
    is above with that many rows less. True when anything stands there."""
    cols, last, lines = c.cols, c.rows - 1, instead_lines(f, c.cols) if lines is None else lines
    if not lines:
        return False
    first = last - len(lines) + 1
    c.fill(0, first - 1, cols, len(lines) + 1, bg="PANEL")
    for i, (text, fg, bold, what) in enumerate(lines):
        c.put(1, first + i, text, fg=fg, bold=bold)
        if what:
            c.spots.append((first + i, 0, cols, what))
    return True


def put_parts(c, x, y, parts, room, sep=" · "):
    """Short facts on one line, joined by a middle dot (or by sep). A fact that does not fit is left out, so the most important comes
    first. True if any was drawn."""
    used = 0
    for text, fg in parts:
        need = width(text) + (len(sep) if used else 0)
        if not text or used + need > room:
            continue
        if used:
            c.put(x + used, y, sep, fg="QUIET_TEXT")
        c.put(x + used + (len(sep) if used else 0), y, text, fg=fg)
        used += need
    return bool(used)


def top_bar(c, f, view):
    """The row of view names with a grey label around the open one (bold and underlined in a look without areas), "For you" with its
    count, and where there is room the one-line answer in the status colours, then date and clock. The words do not move when another
    view is opened. In a narrow pane the names first move together, until one cell is between two; then every name is cut to its first
    four letters ("Over List For 11"), and then to its first. From 18 columns on, a count that is not 0 is always there: at that
    width nothing else may say how much waits. Under that it goes before the names do. All three are named in the same way, and the open
    one is marked, down to 7 columns. Nothing in this row is written over something else: what does not fit whole is left out, the
    least important first."""
    c.fill(0, 0, c.cols, 1, bg="BAR")
    cols, total = c.cols, f.count if f else 0
    named = lambda letters=None, counted=False: [(key, (name[:letters].rstrip() if letters else name) + (" %d" % total if counted and key == "foryou" and total else ""),
                                                  total if counted and key == "foryou" else 0) for key, name in NAMES]
    for shown, sep in ((named(counted=True), 1), (named(counted=True), 0), (named(counted=True), -1), (named(4, counted=True), -1), *[(named(1, counted=True), -1)] * (cols >= 18), (named(4), -1), (named(1), -1), ([one for one in named(1) if one[0] == view], 0), ([], 0)):
        if sum(len(label) + 2 for _, label, _ in shown) + sep * (len(shown) - 1) <= cols:        # sep -1: two names share the cell between them
            break
    x = 0
    for key, label, count in shown:
        c.spots.append((0, x, x + len(label) + (2 if sep >= 0 or key == shown[-1][0] else 1), "view-" + key))
        if key == view and c.tinted:
            x = pill(c, x, 0, label, "VIEW", "BAR", ink="VIEW_INK", bold=True)
        elif key == view:
            c.put(x + 1, 0, label, fg="NAME", bg="BAR", bold=True, under=True)
            x += len(label) + 2
        else:
            end = c.put(x + 1, 0, label[:len(label) - len(str(count)) - 1] if count else label, fg="BODY", bg="BAR")
            if count:
                c.put(end + 1, 0, str(count), fg="QUIET_TEXT", bg="BAR")
            x += len(label) + 2
        x += sep
    if cols <= 40 or not f:
        return
    names, x, edge, clock, day = x, max(36, x + 1), cols - 1, f.clock(f.now), f.day()
    if x + len(clock) <= edge:                               # the clock first, at the right end
        c.right(cols - 1, 0, clock, fg="NAME", bg="BAR")
        c.at_right["%H:%M"] = edge - len(clock)              # for tmux: it writes the clock itself. The day it would write in the language of the system
        edge = cols - 8
    first = f.answer()[0][0] if f.answer() else ""
    if x + len(first) > edge and names + 3 + len(first) <= edge:         # the answer starts at one column wherever it fits there, and else closer to the names
        x = names + 3
    drawn = x - 2
    for words, colour, bold in f.answer():                   # then the answer, as far as whole parts of it fit
        if x + len(words) > edge:
            break
        drawn = c.put(x, 0, words, fg=colour, bg="BAR", bold=bold)
        x = drawn + 3
    if edge == cols - 8 and drawn + 2 <= cols - 8 - len(day):               # and the day, where two columns stay free before it
        c.right(cols - 8, 0, day, fg="QUIET_TEXT", bg="BAR")
        c.at_right[day] = cols - 8 - len(day)


def time_and_here(c, right, y, a, fg, bg=None):
    """The time a Claude has been in its status, at the right end of this row, and before it the one blue word."""
    when = a["for"]
    c.right(right, y, when, fg=fg, bg=bg)
    if a["here"]:
        c.right(right - (len(when) + 1 if when else 0), y, "here", fg="HERE", bg=bg)


def tail_of(a):
    return (len(a["for"]) + 1 if a["for"] else 0) + (5 if a["here"] else 0)


def name_and_time(c, x, y, a, room, fg, bg=None, later=None, number=False, most=2, bold=True, free=0, rows=99, own=False):
    """The name in bold from row y on, in `room` columns from x, with "here" and the time. number=True puts the tab number before the
    name: only where the project is in view, because numbers start again in every project. A long name is broken as name_break() says,
    on at most `most` lines; what still does not fit is cut. Where "here" and the time stand, one rule for every row, card and desk:
      beside the name   at the right end of its first line, wherever the name does not stand better without them: also where it is
                        whole on two lines, broken after a hyphen, which is how the design draws it
      a row higher      at the right end of the row of the status word, which has `free` columns left for them, where the name stands
                        better without them: whole, not broken in a word, or with more of it to read
      a row of their own, above the name, where they do not fit a row higher and leave the name fewer than 6 columns; and with
                        own=True, where the name is broken in a word or cut beside them and is whole without them. Only where
                        that row and the name fit in `rows` rows.
    later: the room of the second line, counted from x as well: the number of the tab stands before both. Returns the rows used, and
    the columns that the two take on the row above."""
    tail, lead, name = tail_of(a), a["n"] + " " if number and a["n"] else "", a["name"]
    later = later - len(lead) if later else None
    alone, where = room - len(lead), "beside"
    lines, stands = name_lines(name, alone - tail, later, most)
    if tail:
        tight = room - tail < min(len(lead) + width(name), 6)
        apart, better = name_lines(name, alone, later, most)
        if tight or better < stands:
            if tail <= free:
                where, lines = "up", apart
            elif (tight or (own and stands[0] > 1 and better[0] < 2)) and 1 + len(apart) <= rows:
                where, lines = "own", apart
    down = 1 if where == "own" else 0
    if lead:
        c.put(x, y + down, lead, fg="BODY", bg=bg)
    for i, line in enumerate(lines):
        c.put(x + len(lead), y + down + i, line, fg="NAME" if bold else "BODY", bg=bg, bold=bold)
    time_and_here(c, x + room, y - 1 if where == "up" else y, a, fg, bg)
    return len(lines) + down, tail if where == "up" else 0


def put_asked(c, x, y, a, room, bg=None, fg="ASKED", most=1):
    """Write the request in italic. Returns the rows used."""
    lines = asked_lines(a["asked"], room, most)
    for i, line in enumerate(lines):
        c.put(x, y + i, line, fg=fg, bg=bg, italic=True)
    return len(lines)


def word_of(c, x, y, a, bg=None, room=99):
    """The status word in its colour. One whose status is not known says so in quiet text, in fewer words where the room is short."""
    if a["state"] in WORDS:
        return c.put(x, y, WORDS[a["state"]], fg="w_" + a["state"], bg=bg)
    return c.put(x, y, NOT_KNOWN if len(NOT_KNOWN) <= room else "not known", fg="QUIET_TEXT", bg=bg)


def facts(a):
    """What a rich row says besides name and request: the short fact that stands after the status word, its role, the main fact (what it
    does now, or the size of what it left), and the warnings (yellow)."""
    state = a["state"]
    warn = (["quiet for %s" % a["quiet"]] if a["quiet"] else []) + (["same folder as %s" % a["shares"]] if a["shares"] else [])
    if state == "work":
        return ("%d of %d done" % tuple(a["steps"]) if a["steps"] else ""), "BODY", a["doing"], warn
    if state == "done":
        return "not checked", "NAME", (size_text(a["changed"]) if a["changed"] else ""), warn
    if state == "paused":
        return "usage limit", "BODY", a["until"], warn
    return "", "BODY", "", warn


def caption_parts(a):
    """The same facts on one line, for a row without a figure: the most important first."""
    state = a["state"]
    if state == "work":
        return [("quiet for %s" % a["quiet"] if a["quiet"] else "", "WARN"), (a["doing"], "BODY"), ("%d of %d" % tuple(a["steps"]) if a["steps"] else "", "BODY")]
    if state == "done":
        return [("not checked", "NAME"), (size_text(a["changed"], " ") if a["changed"] else "", "BODY")]
    if state == "paused":
        return [("usage limit", "BODY"), (a["until"], "BODY")]
    return []


def stand_lines(c, y, a, bg=None, air=False, context=False, asked=True, quiet="QUIET_TEXT"):
    """Where a Claude stands, read before going there: "You asked", "It did", "Open" (two short lines each), then its branch when that
    is not the tab's name. Only what is stored: a label without a text is left out. Returns the row after it."""
    room = c.cols - TX - 1
    if a["state"] in ("needs", "work", "paused"):            # only what belongs to this request: the newest step it has done, and the one
        files, commands = a["touched"]                       # before it where both take a line, so that what is read is what happened last
        did = wrap(a["did"][-1], room, 2) if a["did"] else wrap(", ".join(part for part in ("edited " + plural(files, "file") if files else "", "ran " + plural(commands, "command") if commands else "") if part), room, 2)
        did = [cut(a["did"][-2], room)] + did if len(a["did"]) > 1 and len(did) == 1 else did
    else:
        did = wrap(a["said"], room, 2)
    still = [line for text in a["asks"] + [a["step"]] if text for line in wrap(text, room)][:2]
    branch = a["branch"] if a["branch"] != a["name"] else ""
    pairs = [("You asked", wrap(a["asked"], room, 2) if asked else [], "NAME"), ("It did", did, "BODY"), ("Open", still, "BODY"), ("Branch", [cut(branch, room)], "BODY")]
    if context and a["context"] is not None:
        pairs.append(("Context", ["%d%% used" % a["context"]], "BODY"))
    first = True
    for label, lines, fg in pairs:
        if not any(lines):
            continue
        if air and not first:
            y += 1
        first = False
        c.put(1, y, label, fg=quiet, bg=bg)
        for line in lines:
            c.put(TX, y, line, fg=fg, bg=bg)
            y += 1
    return y


def usage_rows(f):
    return 1 + sum(2 if reset else 1 for _, _, reset in f.usage) if f.usage else 0


def usage_block(c, x, y, w, f):
    """The usage limits as thin lines. When the 5 hours start again stands right under the 5 hours, under the line where there is room,
    else from the left edge, and in fewer words before the time would be cut. Yellow from 90%. Returns the rows used."""
    rule(c, x, y, w, "Usage")
    row = y + 1
    for label, used, reset in f.usage:
        hot, line = used >= 90, max(w - 15, 1)
        c.put(x, row, label, fg="BODY")
        c.put(x + 9, row, rest_sign(c) * line, fg="LINE")
        c.put(x + 9, row, "━" * round(line * used / 100), fg="WARN" if hot else "BODY")
        c.right(x + w, row, "%d%%" % used, fg="WARN" if hot else "NAME")
        row += 1
        if reset:
            words, at = next(((words, at) for words, at in (("starts again at " + reset, 9), ("starts again at " + reset, 0), ("again at " + reset, 0)) if at + len(words) <= w), (reset, 0))
            c.put(x + at, row, words, fg="QUIET_TEXT")
            row += 1
    return row - y


def usage_line(c, x, y, f):
    """The same on one row, for a window with no room for the block."""
    for label, used, reset in f.usage:
        x = c.put(x, y, label + " ", fg="QUIET_TEXT")
        x = c.put(x, y, "%d%%" % used, fg="WARN" if used >= 90 else "BODY")
        x = (c.put(x, y, ", starts again at %s" % reset, fg="QUIET_TEXT") if reset else x) + 3


# ---- view 1: Overview, in the sidebar ----------------------------------------------------------------
def tray_card(c, y, a, f, asked=1, pose=None, bg=None, opened=False):
    """A Claude that needs you: it stands (4 rows); beside it the orange label with "permission" or "question", the name with the wait,
    and the whole question (a command on lines of its own). Under the figure, at the left edge: the request, then the project, always
    on the last line. opened: the keyboard is on it, so it also says where it stands. In a pane under BARE columns the figure is left
    out and label, name and question start at the left edge: beside a figure a name would be broken in a word there, and the label's
    end would be outside the pane. Returns the rows used."""
    cols = c.cols
    bare = cols < BARE
    tx = 1 if bare else TX
    room = cols - tx - 1
    if pose == "desk" and not bare:                          # still in its seat, the screen off
        figure(c, 1, y + 1, "work", bg=bg, colour="c_needs", screen=False)
    elif not bare:
        figure(c, 1, y, pose or "needs", bg=bg, colour="c_needs")
    end = pill(c, 1 if bare else TX - 1, y, WORDS["needs"], "c_needs", bg or "PANEL")
    word = a["word"] if end + 1 + len(a["word"]) < cols else ""           # "permission" or "question", where the whole word fits.
    c.put(end + 1, y, word, fg="ON_WARM", bg=bg)             # The time does not take its place: it says what kind of thing waits
    used, _ = name_and_time(c, tx, y + 1, a, room, "ON_WARM", bg, later=room, free=cols - 1 - end - (len(word) + 1 if word else 0), own=True)
    row = first = y + 1 + used
    for text, fg, most in ((a["why"], "NAME", None), (a["command"], "BODY", COMMAND)):
        for line in wrap(text, room, most, whole=True):
            c.put(tx, row, line, fg=fg, bg=bg)
            row += 1
    c.asks[a["id"]] = (first, row, first)
    row = row if bare else max(row, y + 4)
    if asked:
        row += put_asked(c, 1, row, a, cols - 2, bg, fg="ASKED_WARM", most=asked)
    if opened:
        row = stand_lines(c, row, a, bg=bg, asked=False, quiet="ON_WARM")
    c.put(1, row, cut(a["session"], cols - 2), fg="ON_WARM", bg=bg)
    return row + 1 - y


def tray(c, y, f, needs, asked, cursor=None):
    """The warm tray with everyone who needs you, the longest wait first. y is its upper half row. In a look without tinted areas a thin
    bar in the colour of the label runs down the left edge. asked: the lines each card may give to the request. The card that the
    keyboard is on has a bright bar at its left. Returns the row after its lower half row."""
    dry = Dry(c)
    height = sum(tray_card(dry, 0, a, f, n, opened=a["id"] == cursor) for a, n in zip(needs, asked)) + len(needs) - 1
    if c.tinted:
        surface(c, 0, y, c.cols, height + 2, "WARM")
    else:
        for yy in range(y + 1, y + 1 + height):
            c.put(0, yy, "▎", fg="c_needs")
    y += 1
    for a, n in zip(needs, asked):
        used = tray_card(c, y, a, f, n, pose=f.pose(a), bg="WARM" if c.tinted else None, opened=a["id"] == cursor)
        if a["id"] == cursor:
            for yy in range(y, y + used):
                c.put(0, yy, "▌", fg="NAME")
        c.mark(y, y + used, a["id"])
        y += used + 1
    return y


def rich_row(c, y, a, f, t=0, bg=None, asked=1, event=False):
    """One Claude with its figure. Beside the figure, three lines: the status word and its short fact / the name, "here" and the time /
    what it does now, or the size of what it left. Under the figure, at the left edge and so 32 columns wide: a warning in yellow,
    (after a break: what it said), and the request on `asked` lines (0: none, the row is opened). Returns the rows used."""
    cols, state, pose = c.cols, a["state"], f.pose(a)
    room = cols - TX - 1
    if pose == "desk":
        figure(c, 1, y, "work", bg=bg, colour="c_" + state, screen=False)
    elif pose:
        figure(c, 1, y, pose, bg=bg, colour="c_" + state)
    else:
        figure(c, 1, y, state, t, bg=bg, kind=a["kind"], phase=a["phase"], still=bool(a["quiet"]))
    head, head_fg, main, warn = facts(a)
    x = word_of(c, TX, y, a, bg, room)
    used, taken = name_and_time(c, TX, y + 1, a, room, "QUIET_TEXT", bg, later=room, free=cols - 1 - x, own=True)
    if head and x - TX + 3 + width(head) + taken <= room:
        c.put(x, y, " · ", fg="QUIET_TEXT", bg=bg)
        c.put(x + 3, y, head, fg=head_fg, bg=bg)
        head = ""
    row = y + 1 + used
    under = []                                               # what found no room beside the figure
    for text in (head, main):
        if text and row < y + 3 and width(text) <= room:
            c.put(TX, row, text, fg="BODY", bg=bg)
            row += 1
        elif text:
            under.append((text, "BODY"))
    row = max(row, y + 3)
    told = wrap(a["said"], cols - 2, 2) if event and state == "done" else []
    if state == "turn" and a["said"]:
        told = [first_words(a["said"], cols - 2)]
    for text, fg in under + [(w, "WARN") for w in warn] + [(line, "BODY") for line in told]:
        c.put(1, row, cut(text, cols - 2), fg=fg, bg=bg)
        row += 1
    if asked:
        row += put_asked(c, 1, row, a, cols - 2, bg, most=asked)
    return row - y


def word_and_name(c, y, a, apart=True, quiet="QUIET_TEXT", two=False, whole=False, later=None):
    """The first line of a Claude without a figure, as compact_row() describes it: the status word, the name, "here" and the time, and
    the row that a long name gets for itself. two: a name that is cut beside the time and has more to read on two rows is broken over
    two, as a row with a figure breaks it; whole: only where the two rows have all of it; later: the room of the second one, when
    that is not the same. Returns the rows used, whether the name would be whole with a row for it, and whether it is one that two
    rows are for."""
    cols, state = c.cols, a["state"]
    if state in WORDS:
        c.put(1, y, WORDS[state], fg="w_" + state)
    else:
        c.put(1, y, "not known", fg="QUIET_TEXT")
    name, beside, tail = a["name"], cols - TX - 1, tail_of(a)
    at = 3 if cols < BARE or width(name) > beside and (width(name) < 34 - TX or not a["for"]) else TX       # where a name starts that has a row for itself
    tight = bool(tail) and beside - tail < min(width(name), 6)
    wants = not tight and beside - tail < width(name) <= cols - 1 - at
    if tight or (wants and apart):
        time_and_here(c, cols - 1, y, a, quiet)
        c.put(at, y + 1, cut(name, cols - 1 - at), fg="NAME", bold=True)
        return 2, wants, False
    one, both = (name_lines(name, beside - tail, later, most)[1] for most in (1, 2))
    more = both < one and (both[0] < 3 or not whole)
    return name_and_time(c, TX, y, a, beside, quiet, later=later, most=2 if two and more else 1)[0], wants, more


def short_asks(a, room, most):
    """What one that needs you asks, for its short form, on at most `most` lines of this room: (line, role). The question, and after
    it the command that it wants to run, on as many lines as its card gives it. A last line that is not the end says so with "…".
    One line for a permission that needs more is the word "permission": the start of "Allow this command?" says no more than that."""
    if most < 1:
        return []
    why, command = wrap(a["why"], room), wrap(a["command"], room, COMMAND, whole=True)
    if a["word"] == "permission" and most == 1 and len(why) + len(command) > 1:
        return [(a["word"], "ON_WARM")]
    if len(why) > most or not command:
        return [(line, "NAME") for line in wrap(a["why"], room, most)]
    if len(why) == most:                                     # the command has no row: the question says that something follows
        return [(line, "NAME") for line in why[:-1]] + [(why[-1][:fitting(why[-1], room - 1)].rstrip() + "…", "NAME")]
    return [(line, "NAME") for line in why] + [(line, "BODY") for line in wrap(a["command"], room, min(most - len(why), COMMAND), whole=True)]


def short_card(c, y, a, most=2, two=False):
    """A Claude that needs you without its figure, for the place where its card is not in view whole: the first line of a row without
    a figure, and under it, set in by two columns, what it asks on at most `most` lines, as short_asks() says: two where rows are
    short, and as many as its question and its command have where rows are free. With no line at all it is its name alone, for a
    place with a single row. two: a name that is cut beside the time stands on two rows. The rows have the ground of the tray, or
    its thin bar in a look without tinted areas. Returns the rows used."""
    used = word_and_name(c, y, a, quiet="ON_WARM", two=two)[0]
    for line, fg in short_asks(a, c.cols - 4, most):
        c.put(3, y + used, line, fg=fg)
        used += 1
    if c.tinted:
        c.tint(y, y + used, "WARM")
    else:
        for yy in range(y, y + used):
            c.put(0, yy, "▎", fg="c_needs")
    return used


def compact_row(c, y, a, f, apart=True, two=False):
    """One Claude without a figure, for when there are many. Line 1: the status word where the figure stood, the name in bold, "here"
    and the time. A name that does not fit beside those two but fits without them stands whole on the next row, where the pane has a
    row for it (apart). Where the two leave it fewer than 6 columns it always has that row. That row starts at the column of the
    names, and at that of the lines below in a pane under BARE columns, which is too narrow for a column of names, and where only that
    makes the name whole: wherever no time stands beside it, and else for a name that a pane of 34 columns has whole in its column. A
    name too long for its row is cut beside the time, as the design draws it where rows are short; where the list has a row left over
    (two) and the two rows have all of it, it is broken over two rows instead, as a row with a figure breaks it. The lines under it are set in by two columns: what it does now (or what it left), a warning,
    and the request on one line. Idle and Your turn: name line and request. Returns the rows used, whether the name would be
    whole with a row for it, and whether it is one that two rows show more of."""
    cols, state = c.cols, a["state"]
    used, wants, more = word_and_name(c, y, a, apart, two=two, whole=True, later=cols - TX - 1)
    row, x, room = y + used, 3, cols - 4
    if put_parts(c, x, row, caption_parts(a), room, sep="  " if state == "done" else " · "):
        row += 1
    if a["shares"]:
        c.put(x, row, cut("same folder as %s" % a["shares"], room), fg="WARN")
        row += 1
    row += put_asked(c, x, row, a, room)
    return row - y, wants, more


def opened_row(c, y, a, f, t=0):
    """The row under the cursor: its figure and facts, a blank row, then where it stands ("You asked", "It did", "Open"), all on a
    raised band. y is the band's upper half row. Returns the row after its lower half row."""
    y0 = y + 1
    row = y0 + rich_row(c, y0, a, f, t, asked=0)
    row = stand_lines(c, row + 1, a)
    lift(c, 0, y0, row, c.cols, edge="NAME")
    c.mark(y0, row, a["id"])
    return row + 1


def source_line(c, x, y, w, it, short=False):
    """Where a thing in "For you" came from: the name of its tab, and what became of it when it has no row of its own to say so. Returns
    the row after it."""
    words = SOURCE.get(it["where"], "")
    if not words:
        c.put(x, y, cut(it["from"], w), fg="QUIET_TEXT")
        return y + 1
    kept = words + ", kept here" if it["where"] in ("closed", "ended") and not short else words
    if width(it["from"]) + 3 + len(kept) <= w:
        c.put(x, y, it["from"] + " · " + kept, fg="QUIET_TEXT")
        return y + 1
    c.put(x, y, cut(it["from"], w), fg="QUIET_TEXT")
    if len(kept) > w and kept != words:                      # too narrow: that it is kept matters more than what ended
        kept = words.split()[-1] + ", kept here"
    c.put(x, y + 1, cut(kept, w), fg="QUIET_TEXT")
    return y + 2


def say(c, x, y, text, room, **style):
    """A sentence of our own, on as many lines as it needs. Returns the row after it."""
    for line in wrap(text, room, whole=True):
        c.put(x, y, line, **style)
        y += 1
    return y


def for_you_block(c, y, f, full=True):
    """The short "For you" block of the overview. Asks (what only the person can do or decide) are written out while there is room, and
    so is work to check that has no Finished row below, because nothing else shows it. The rest is counted, and the counts add up to
    the number on the tab: also what is to check in the rows below and who waits in the tray above. Returns the row after it."""
    cols = c.cols
    rule(c, 1, y, cols - 2, "For you", fg="NAME")
    y += 1
    if not f.count:
        y = say(c, 1, y, f.nothing(), cols - 2, fg="NAME")
        return say(c, 1, y, "Nothing to check, no notes.", cols - 2, fg="QUIET_TEXT")
    asks = [it for it in f.left if it["kind"] == "ask"]
    apart = [it for it in f.work if it["where"] != "finished"]
    closed = [it for it in apart if it["where"] == "closed"]
    below, counts = len(f.work) - len(apart), []
    if not f.waiting and (f.unknown or sum(a["state"] in ("work", "paused") for a in f.shown) > 1):         # the tray is not there to say it
        y = say(c, 1, y, f.nothing(), cols - 2, fg="NAME")
    if full:
        for it in asks:
            first = y
            c.put(1, y, "ask", fg="NAME", bold=True)
            for line in wrap(it["text"], cols - 8, whole=True) or [""]:
                c.put(7, y, line, fg="NAME")
                y += 1
            y = source_line(c, 7, y, cols - 8, it)
            c.mark(first, y, it["id"])
        for it in apart:
            c.put(1, y, "check", fg="NAME", bold=True)
            c.put(7, y, cut(it["what"], cols - 8), fg="NAME")
            c.mark(y, y + 1, it["id"])
            y = source_line(c, 7, y + 1, cols - 8, it, short=True)
    else:
        counts += ([plural(len(asks), "ask")] if asks else []) + ([plural(len(closed), "closed tab") + " to check"] if closed else [])
        counts += ["%d more to check" % (len(apart) - len(closed))] if len(apart) > len(closed) else []
    if below:
        counts.append("%d %sto check below" % (below, "more " if apart else ""))
    if len(f.left) > len(asks):
        counts.append(plural(len(f.left) - len(asks), "note"))
    if f.own:
        counts.append("%d of your own" % len(f.own))
    if f.waiting:
        counts.append("%d waiting above" % f.waiting)
    line = ""
    for part in counts + [None]:                             # whole counts per line, joined by a middle dot
        if part is None or (line and len(line) + 3 + len(part) > cols - 2):
            y = say(c, 1, y, line, cols - 2, fg="BODY") if line else y          # one count that is wider than the pane goes on in the next row
            line = part or ""
        else:
            line = (line + " · " + part) if line else part
    return y


def hero_card(c, y, a, f, t=0):
    """One Claude alone gets the desk of the whole window: the figure at double size with its status beside it, its name with the time,
    its folder, what it does now, and where it stands. In a pane too narrow for the status beside the figure, it stands under it. y is
    the band's upper half row. Returns the row after its lower half row."""
    cols, state = c.cols, a["state"]
    y0 = y + 1
    fig_rows = 8 if state == "needs" else 6
    pose = f.pose(a) if f.pose(a) in POSES else None
    figure(c, 1, y0 + 1, pose or state, t, size="big", colour="c_" + state if pose else None, kind=a["kind"], still=bool(a["quiet"]))
    head, head_fg, main, warn = facts(a)
    word, word_fg = (WORDS[state], "w_" + state) if state in WORDS else ("status", "QUIET_TEXT")
    head, head_fg = (head, head_fg) if state in WORDS else ("not known", "QUIET_TEXT")
    row = y0 + fig_rows + 2
    if 21 + max(width(word), width(head)) <= cols - 1:
        wy = y0 + 1 + fig_rows - 6
        c.put(21, wy, word, fg=word_fg)
        c.put(21, wy + 1, head, fg=head_fg)
    else:
        for text, fg in ((word, word_fg), (head, head_fg)):
            row = say(c, 1, row, text, cols - 2, fg=fg) if text else row
    row += name_and_time(c, 1, row, a, cols - 2, "QUIET_TEXT", later=cols - 2)[0]
    c.put(1, row, cut(a["folder"], cols - 2), fg="QUIET_TEXT")
    row += 2
    for text, fg in [(main, "BODY")] + [(w, "WARN") for w in warn]:
        if text:
            c.put(1, row, cut(text, cols - 2), fg=fg)
            row += 1
    row = stand_lines(c, row + 1, a, air=True, context=True)
    lift(c, 0, y0, row, cols)
    c.mark(y0, row, a["id"])
    return row + 1


def lone_row(c, y, a, f):
    """The only Claude of a quiet moment. The scene above is its figure, so this is text: status and time, name, folder, and where it
    stands. Returns the row after it."""
    cols = c.cols
    end = word_of(c, 1, y, a, room=cols - 2)
    used, _ = name_and_time(c, 1, y + 1, a, cols - 2, "QUIET_TEXT", later=cols - 2, free=cols - 1 - end, own=True)
    c.put(1, y + 1 + used, cut(a["folder"], cols - 2), fg="QUIET_TEXT")
    end = stand_lines(c, y + used + 3, a, air=True)
    c.mark(y, end, a["id"])
    return end


def compose(c, f, level, second=99, t=0, cursor=None, names=99, airy=False, twos=0):
    """Fill the sidebar overview in the order of need and return the row after the last one used.
    How rows give way when rows run out (overview() takes the first that fits):
      0  every row rich: figure, three lines beside it, the request whole under it; asks written out
      1  Idle and Your turn without a figure: name line and request
         then second lines of requests go, one row at a time from the bottom (`second` rows keep theirs),
         and then the rows that rows without a figure give to a name too long to stand beside its time (`names` rows keep
         theirs, from the top; c.wanted says how many would like one).
         A name that is too long for a row of its own as well is cut beside its time. Where two rows have all of it, it is
         broken over two where the list has rows left over (`twos` of them, from the top; c.longer says how many would like one)
      2  asks are counted, not written out        3  Finished without a figure: three lines
      4  Working and Paused without a figure      5  the "For you" block is only the count on its tab
    A Needs you card keeps its figure (from BARE columns on), its whole question and its request at every level. The row under the
    cursor is always opened. A band (tray, opened row, the one desk, the scene) brings its own half rows and nothing more: the next
    thing starts right after it. Everything else is one blank row apart."""
    cols, ag, c.wanted, c.close, c.longer = c.cols, f.shown, 0, 0, 0
    of = lambda *states: [a for a in ag if a["state"] in states]
    needs, done, busy, rest = of("needs"), of("done"), of("paused", "work"), of("turn", "idle", "unknown")
    asleep = not f.unknown and all(a["state"] == "idle" for a in ag or f.hidden)       # everyone in view is Idle. One whose status is not known may be awake, also one that is put away
    if len(ag) == 1 and not needs and not asleep:            # one Claude: its desk, then what waits for the person
        return for_you_block(c, hero_card(c, 1, ag[0], f, t), f)
    y, blank, left = 1, True, [second, names, twos]

    def gap():                                               # a blank row, unless a band or a heading came last
        nonlocal y, blank
        y += 1 if blank else 0
        blank = True

    def request(a):                                          # the lines the request of this row may take
        if left[0] > 0 and len(asked_lines(a["asked"], cols - 2, 2)) > 1:
            left[0] -= 1
            return 2
        return 1

    if asleep:                                               # nobody is awake: the still scene, then the answer
        y = scene(c, 1, not 6 <= f.local(f.now).tm_hour < 19)
        end, count = c.put(1, y, "Nothing needs you.", fg="NAME", bold=True), "%d to check" % len(f.work)
        if f.work:                                           # beside it, or under it in a narrow pane
            y += 0 if end + 2 + len(count) <= cols - 1 else 1
            c.put(end + 2 if end + 2 + len(count) <= cols - 1 else 1, y, count, fg="NAME")
        y += 1
    if f.away:                                               # after a break: the heading over the normal rows
        gap()
        rule(c, 1, y, cols - 2, "While you were away · %s" % length(f.away), fg="NAME")
        y, blank = y + 1, False
    if needs:                                                # (a) who needs you, with the whole question
        y, blank = tray(c, y, f, needs, [request(a) for a in needs], cursor), False
    if level < 5:                                            # (b) what waits for the person
        gap()
        y = for_you_block(c, y, f, full=level < 2)
    if asleep and len(ag) == 1:                              # the only Claude: where it stands
        gap()
        y = lone_row(c, y, ag[0], f)
        rest = []
    if not ag:                                               # nobody in view: say why
        gap()
        y = say(c, 1, y, put_away_words(f) if f.hidden else "No Claude is running.", cols - 2, fg="QUIET_TEXT")
    news = [a for a in rest if f.away and a["since"] >= f.left_at]           # after a break: these changed while you were away
    same = [a for a in rest if a not in news]
    for group, small, heading in ((done, level >= 3, ""), (busy, level >= 4, ""), (news, level >= 1 or asleep, ""), (same, level >= 1 or asleep, "No change" if f.away else "")):   # (c) (d) (e)
        if group and heading:
            gap()
            rule(c, 1, y, cols - 2, heading)
            y, blank = y + 1, False
        for i, a in enumerate(group):
            if a["id"] == cursor:
                y, blank = opened_row(c, y, a, f, t), False
            elif small:
                c.close += bool(i and blank)                 # it follows one of its own status without a free row between them
                if i == 0 or not blank or airy:
                    gap()
                used, wants, more = compact_row(c, y, a, f, left[1] > 0, left[2] > 0)
                c.wanted, left[1] = c.wanted + wants, left[1] - wants
                c.longer, left[2] = c.longer + more, left[2] - more
                c.mark(y, y + used, a["id"])
                y += used
            else:
                gap()
                used = rich_row(c, y, a, f, t, asked=request(a), event=bool(f.away))
                c.mark(y, y + used, a["id"])
                y += used
    if asleep and f.yesterday:                               # yesterday, quietly, below everything
        gap()
        y = say(c, 1, y, "Yesterday %d finished, %d checked, and they waited %d min for you." % f.yesterday, cols - 2, fg="QUIET_TEXT")
    return y


def put_away_words(f):
    """What the Claudes do that the person put away, when no other is there to show: "1 put away, still working"."""
    count = lambda *states: sum(a["state"] in states for a in f.hidden)
    parts = [words % n for n, words in ((count("work"), "%d working"), (count("paused"), "%d paused"), (count("done"), "%d finished")) if n]
    if len(f.hidden) == 1:
        return "1 put away" + (", " + ("still working" if count("work") else parts[0][2:]) if parts else "") + "."
    return "%d put away%s." % (len(f.hidden), ": " + ", ".join(parts) if parts else "")


def overview_keys(f, cursor=None):
    """The keys that fit the moment, at most two lines. "changes" and "done with it" act on one row, so they show only while a row is
    under the cursor; on finished work the second one reads "checked", and a question cannot be put away. "next who needs you" is
    offered only while someone does, also with Claudes put away: else the keys are those of a moment without them."""
    under = next((a for a in f.shown if a["id"] == cursor), None)
    if under:
        return (["n"], ["v", "f"], "") if under["state"] == "needs" else (["n", "d"], [CHECKED if under["state"] == "done" else "x", "f"], "")
    needs = any(a["state"] == "needs" for a in f.shown)
    if f.hidden:                                             # the count of put-away rows stands at the end of the last line
        return (["n"], ["f"], "%d put away" % len(f.hidden)) if needs else (["t", "v"], ["f"], "%d put away" % len(f.hidden))
    return (["n"], ["v", "f"], "") if needs else (["t", "v"], ["f"], "")


def overview(c, f, t=0, cursor=None, top=0, less=0):
    """The first view, in the order of need: (after a break: a heading), who needs you, the short "For you" block, finished and not
    checked, working, the rest. The first way of giving way that fits is used; when none does, the rows scroll. Usage is drawn when
    the limit is near or reached, or when a quarter of the column would stay empty; it follows the content after one blank row.
    less: so many rows fewer for all of that, above the foot."""
    rows, said = c.rows, instead_lines(f, c.cols)
    low = rows - 1 - max(2, len(said)) - less                # the row after the last one of the list: a blank row, then the foot or what stands in its place
    reserve = 1 + usage_rows(f) if f.near_limit and rows >= 24 else 0
    limit = max(low - reserve, 2)
    n, dry = len(f.shown), Dry(c)
    lv, second, names = 0, n, n
    if compose(dry, f, 0, n, t, cursor, n) > limit:          # each level is measured twice, however many Claudes there are: with every second
        for lv in range(1, LEVELS):                          # line of a request and every row for a long name, and with none. Each of
            bare, wanted = compose(dry, f, lv, 0, t, cursor, 0), dry.wanted         # those is one row, so the difference says how many can stay:
            if bare <= limit:                                # names first, requests with what is left
                if compose(dry, f, lv, n, t, cursor, n) > limit:
                    names = min(wanted, limit - bare)
                    second = limit - bare - names
                break
        else:
            second = 0                                       # it scrolls: a row more for a whole name costs nothing then
    c.level = lv

    def short(page, id, y, room, more=0, two=False):
        """A Claude that needs you whose card the lower edge cuts, and those after it: the short form, where it fits in the rows that
        are left. First with two lines for what it asks, then with one, and in a single row its name alone. more, two: so many lines
        more for what it asks, and a second row for a name that is cut: for rows that are left over when each has its short form.
        After the last of them (no id) the lower half row of the tray, where a row is left for it."""
        if id is None:
            return page.put(0, y, "▀" * page.cols, fg="WARM", bg="PANEL") if page.tinted and room > 0 else 0
        a = next((a for a in f.shown if a["id"] == id and a["state"] == "needs"), None)
        return next((short_card(page, y, a, most + more, two) for most in (2, 1, 0) if a and short_card(dry, 0, a, most) <= room), 0)
    # A name that is cut beside its time is broken over two rows, as a row with a figure breaks it, where those two have all of it and
    # the list has rows left over: after every second line of a request, and before the free rows between Claudes of one status. In a
    # list that is full it stays cut, as the design draws it.
    plain = compose(dry, f, lv, second, t, cursor, names)
    twos = min(dry.longer, limit - plain) if plain < limit else 0
    draw = lambda airy: lambda page: compose(page, f, lv, second, t, cursor, names, airy, twos)
    usage = lambda end: bool(f.usage and (reserve or low - end >= 12) and end + 1 + usage_rows(f) <= low)
    # Rows without a figure stand together by status, with a free row between the statuses, as the design draws them where rows are
    # short. Rows that are left over go between the rows of one status, so that the free rows stand evenly: between all of them or
    # between none. That may cost nothing else: not the usage, and in a list that scrolls not a thing that is in view at its top.
    # They are the last rows to be given out, after the second lines of requests, and the first to go: also for the free row above
    # the last rows while the keyboard is elsewhere (picture()).
    close, airy, tried = dry.close if lv >= AIRY else 0, False, None
    if close and draw(False)(dry) <= limit:
        airy = draw(True)(dry) <= limit and usage(draw(True)(dry)) == usage(draw(False)(dry))
    elif close:                                              # it scrolls: both are drawn as the list is before the wheel moved it, so
        tried = [Screen(c.cols, c.rows, c.look, c.motion, c.round) for _ in range(2)]      # that the wheel never changes which it is
        for page, how in zip(tried, (False, True)):
            page.follow, page.hold = c.follow, c.hold
            page.end = scrolled(page, f, draw(how), 1, limit, cursor, 0, whole=False, short=short)
        in_view = lambda page: ({(what, y1 - y0 if what in page.short else 0) for y0, y1, what in page.spans}, page.part, page.edges)
        airy = in_view(tried[1]) == in_view(tried[0])
    if tried and not top:                                    # the picture is there already
        end = tried[airy].end
        vars(c).update(vars(tried[airy]))
    else:
        end = scrolled(c, f, draw(airy), 1, limit, cursor, top, whole=False, short=short)
    c.way, c.airy = (lv, min(names, c.wanted), twos), airy   # how far it gave way, how many long names have a row for themselves, and how many a second row
    if usage(end):
        end += 1 + usage_block(c, 1, end + 1, c.cols - 2, f)
    c.end, c.low = end, low
    if not instead(c, f, said):
        foot(c, f, *overview_keys(f, cursor))


def scrolled(c, f, draw, first, limit, cursor=None, top=0, whole=True, short=None):
    """Draw rows that may be more than fit between the rows `first` and `limit`. Then only a part is shown, and its first or last row
    says how much is out of sight on that side: who needs you there, else who finished, and how many more ("1 finished, 3 more below";
    in a narrow pane without the last word, which the arrow says too), or how many Claudes, or how many where other things are among
    them. whole=False: only Claudes are counted, because the other things in the list are counted elsewhere in it. The part ends at the
    edge of a thing: one that is not in view whole is left out and counted, so that no line stands there without the name it belongs
    to. Only a thing that is taller than the room, and whatever the keyboard is on, is shown in part; the rows of what the keyboard is
    on stay in view. short(page, thing, row, rows that are free) may draw a thing that the lower edge cuts in a shorter form into the
    rows that it would have had, and returns the rows used: then it is in view, whole, and not counted. The things after it are
    offered the rows that are left, one after the other, and at the end short() is called without a thing, for what closes them. Where nothing at all would be in view, the thing that starts there is shown as far as it goes, or the end of the
    last one, so that the pane is not empty.
    A thing that the upper edge cuts leaves no hole there: the part starts with what comes after it, and so shows more at its end. A
    band that loses a neighbour keeps its half row on that side, and a heading with nothing left under it goes with what it named.
    Without the keyboard the same holds once for c.follow, which is where the person just went. With c.hold off the keyboard's row may
    go out of sight like any other: the person scrolled away from it with the wheel.
    Going up, the heading right above that row comes into view with it, and with the first row all that stands above it.
    c.top is the row the person scrolled to and c.shown the one the part starts at: scrolling on goes from c.shown, back from c.top.
    Returns the row after the last."""
    end, room = draw(c), limit - first
    c.order, cursor = list(dict.fromkeys(what for _, _, what in c.spans)), (cursor if c.hold else None) or c.follow
    if end <= limit:
        return end
    most, said = end - limit, room >= 3                      # said: there are rows to say what is out of sight; too little room has none
    span = next(((y0, y1) for y0, y1, what in c.spans if cursor and what == cursor), None)
    if span:                                                 # as little as brings it into view, under the row that says what is above
        edge = 1 if said else 0
        start = first if cursor == c.order[0] else next((y for y in c.heads if 0 < span[0] - y <= 2), span[0])
        high = span[1] - first - room + edge
        low = max(start - first - edge, 0)
        low = low if low >= high else max(span[0] - first - edge, 0)         # no room for both
        top = low if top > low else min(high, low) if top < high else top
    top = at = max(0, min(top, most))
    page, spans = c.cells, c.spans
    if top > 0:                                              # the upper edge cuts a thing: on to what comes after it. And past the end of
        high, low = first + (1 if said else 0), limit - (1 if said and top < most else 0)       # a band and a gap, which would be empty rows there
        y = start = next((y1 for y0, y1, what in spans if y0 < top + high < y1 and what != cursor and y1 - y0 <= low - high), top + high)
        while y < min(end, len(page)) and all(cell[0] in " ▀▎" for cell in page[y]) and not any(y0 <= y < y1 for y0, y1, _ in spans):
            y += 1
        if y < min(end, len(page)):                          # a gap inside a band stays: it becomes the half row above the next thing
            y -= 1 if y > start and band_gap(c, page[y - 1]) else 0
            at = y - high
    c.cells = page[:first] + page[first + at:first + at + room]
    c.cells += [c.blank() for _ in range(c.rows - len(c.cells))]
    c.top, c.shown, c.most, c.spans = top, at, most, []
    high, low = first + (1 if said and at > 0 else 0), limit - (1 if said and at < most else 0)          # the rows that show the list itself
    above, below, partly = [], [], []                        # what is shown in part is in none of them: a row says "more above" then
    measure = Dry(c)
    shorter = lambda y0, what: bool(short) and y0 >= high and short(measure, what, y0, low - y0) > 0        # the lower edge cuts it, and its shorter form fits there
    for y0, y1, what in ((y0 - at, y1 - at, what) for y0, y1, what in spans):
        if y1 <= high or y0 >= low:
            (above if y1 <= high else below).append(what)
        elif (y0 >= high and y1 <= low) or what == cursor or (y1 - y0 > low - high and not shorter(y0, what)):
            c.spans.append((y0, y1, what))
        else:
            partly.append((y0, y1, what))
    if not c.spans and partly:                               # nothing is in view whole: the one that starts in view is shown as far as it
        one = partly[-1] if partly[-1][0] >= high else partly[0]            # goes, and at the end of the list the end of the last one.
        if not shorter(one[0], one[2]):                      # But in a shorter form it is whole, and that comes first
            partly.remove(one)
            c.spans.append(one)
    c.part = sum(y0 < high or y1 > low for y0, y1, _ in c.spans)
    for y0, y1, what in c.spans:                             # what a card asks, cut by the lower edge: its last line in view says that
        asks = [y - at for y in c.asks.get(what, (0, 0, 0))] # it goes on
        if y1 > low and asks[0] <= low - 1 < asks[1] - 1:
            line = c.cells[low - 1]
            x = max(x for x, cell in enumerate(line) if cell[0].strip())
            line[min(x + 1, c.cols - 2)] = ("…",) + line[x][1:]
    for y0, y1, what in partly:
        c.cells[max(y0, high):min(y1, low)] = [c.blank() for _ in range(max(y0, high), min(y1, low))]
        above.append(what) if y0 < high else below.insert(0, what)           # the lower edge cuts one thing at most, and that one comes before all below
        y, fitted = y0, []                                   # [who, the rows of its short form, lines more, a second row for its name]
        while short and y0 >= high and below:                # in a shorter form it is whole, and so are those after it while rows are left
            used = short(measure, below[0], y, low - y)
            if not used:
                break
            fitted.append([below.pop(0), used, 0, False])
            y += used
        # Rows that are left over then, but for the one that closes the band: first to what they ask, from the top down, until each
        # says all of it, and then to a name that is cut. So a taller pane never says less than a lower one.
        spare = low - y - (1 if fitted and short(measure, None, y, low - y) else 0)
        for one in fitted:
            while spare > 0 and short(measure, one[0], 0, one[1], one[2] + 1) > one[1] + one[2]:
                one[2], spare = one[2] + 1, spare - 1
        for one in fitted:
            if spare > 0 and short(measure, one[0], 0, one[1], one[2], True) > one[1] + one[2]:
                one[3], spare = True, spare - 1
        y = y0
        for what, least, more, two in fitted:
            used = short(c, what, y, least, more, two)
            c.spans.append((y, y + used, what))
            c.short.add(what)
            y += used
        if fitted:
            short(c, None, y, low - y)
    kept, heads = {y for y0, y1, _ in c.spans for y in range(y0, y1)}, {y - at for y in c.heads}
    for y, step, signs, half in ((high, 1, " ▀▎", "▄"),) * (at > 0) + ((low - 1, -1, " ▄▎", "▀"),) * (at < most):
        gap = None                                           # what is left of a band that went: its edge, a gap. At the end of the part also
        while high <= y < low and y not in kept and (all(cell[0] in signs for cell in c.cells[y]) or (step < 0 and y in heads)):    # a heading
            gap, c.cells[y] = c.cells[y], c.blank()
            y += step
        if gap and high <= y < low and band_gap(c, gap):     # the band goes on: the gap is its half row now
            c.cells[y - step] = [(half, cell[2], c.bg, "") if cell[2] != c.bg else cell for cell in gap]
    claudes = {a["id"]: "" if a["state"] == "needs" and a["away"] else a["state"] for a in f.all}
    # Of a card that needs you only the end can be in view, from right after its name on: nothing there says who it is
    above = [what for y0, _, what in c.spans if y0 < high and what in c.asks and c.asks[what][2] - at <= high] + above
    for edge, arrow, where, out in ([(first, "↑", "above", above)] * (at > 0) + [(limit - 1, "↓", "below", below)] * (at < most)) * said:
        c.edges += 1
        if where == "below" and c.short and not out:         # nothing is out of sight but the rest of the cards that stand here in the short
            words = "↓ whole card%s" % ("s" if len(c.short) > 1 else "")                # form: quietly, so that it does not read as if
            c.cells[edge] = c.blank()                        # somebody else were waiting further down
            c.put(1, edge, next((form for form in (words + " below", words) if len(form) <= c.cols - 2), "↓ more"), fg="QUIET_TEXT")
            continue
        out = [what for what in dict.fromkeys(out) if whole or what in claudes]
        states = [claudes[what] for what in out if what in claudes]
        word = next((state for state in ("needs", "done") if state in states), None)
        c.cells[edge] = c.blank()
        if word:                                             # in the words of the first row and of For you: "2 need you", "1 finished";
            n = states.count(word)                           # then how many others are on that side, so that the two numbers are all of it
            lead, more = "%s %s" % (arrow, "%d need%s you" % (n, "s" if n == 1 else "") if word == "needs" else "%d finished" % n), len(out) - n
            forms = ["%s, %d more %s" % (lead, more, where), "%s, %d more" % (lead, more)] * bool(more) + ["%s, %s" % (lead, where), lead]
        else:
            lead = "%s %s" % (arrow, "more" if not out else plural(len(out), "Claude") if len(states) == len(out) else "%d more" % len(out))
            forms = ["%s %s" % (lead, where), lead]
        c.put(1, edge, next((form for form in forms if len(form) <= c.cols - 2), cut(lead, c.cols - 2)), fg="w_" + word if word else "BODY", bold=True)
    return limit


def band_gap(c, row):
    """Whether this row of cells is an empty row inside a band: nothing written on it, on a ground that is not the panel's."""
    return all(cell[0] == " " for cell in row) and any(cell[2] != c.bg for cell in row)


# ---- view 2: List ------------------------------------------------------------------------------------
def list_entry(c, y, a, f, roomy, picked=False, asked=1):
    """One Claude in the list, in its fixed place. Line 1: tab number, name, here, time. Line 2, always at the left: its status word
    and the short fact after it, which stands whole on the next line where the pane is too narrow for both; then the whole question,
    or what it does now. With room, and on the row under the cursor, also what was asked, on `asked` lines. One that was put away:
    one quiet line of status."""
    cols, state = c.cols, a["state"]
    y0, room = y, cols - 4
    y += name_and_time(c, 1, y, a, cols - 2, "QUIET_TEXT", later=cols - 2, number=True, bold=not a["away"])[0]
    if a["away"]:
        end = word_of(c, 3, y, a, room=cols - 4)
        c.put(end, y, " · put away" if end + 11 <= cols - 1 else "", fg="QUIET_TEXT")          # its dimmed name says it too
        return y + 1 - y0
    if state == "needs":
        end = pill(c, 2, y, WORDS[state], "c_needs", "PANEL")
        if end + 1 + len(a["word"]) < c.cols:
            c.put(end + 1, y, a["word"], fg="ON_WARM")
        y += 1
        first = y
        for text, fg, most in ((a["why"], "NAME", None), (a["command"], "BODY", COMMAND)):
            for line in wrap(text, room, most, whole=True):
                c.put(3, y, line, fg=fg)
                y += 1
        c.asks[a["id"]] = (first, y, first - 1)
    else:
        x = word_of(c, 3, y, a, room=cols - 4)
        parts = caption_parts(a)
        if state == "work" and a["steps"] and roomy and not a["quiet"]:
            steps_line(c, x + 2, y, a["steps"][0], a["steps"][1], "w_work", cols - 1 - x - 2)
            parts = parts[:2]
        elif parts and parts[0][0]:                          # "quiet for 12m" or "not checked" beside the word,
            if x + 3 + width(parts[0][0]) <= cols - 1:
                c.put(x, y, " · ", fg="QUIET_TEXT")
                c.put(x + 3, y, parts[0][0], fg=parts[0][1])
            else:                                            # or whole on a row of its own, in a pane too narrow for the two
                y += 1
                c.put(3, y, cut(parts[0][0], room), fg=parts[0][1])
            parts = parts[1:]
        elif not roomy and parts:                            # two lines: the first fact that fits beside the word, so the steps where
            rest = [part for part in parts if part[0]]       # nothing is said about what it does, or where that is too long
            beside = next((part for part in rest if width(part[0]) <= room - (x - 3) - 3), None)
            if beside:                                       # the dot only with a fact after it
                c.put(x, y, " · ", fg="QUIET_TEXT")
                c.put(x + 3, y, beside[0], fg=beside[1])
            parts = [] if beside or not rest else [(cut(rest[0][0], room), rest[0][1])]      # only a longer fact: on the next row
        y += 1
        parts = [part for part in parts if part[0]]
        if state == "work" and parts and width(parts[0][0]) > room:         # what it does is longer than the row: its start, and a sign that it goes on
            parts = [(cut(parts[0][0], room), parts[0][1])]
        if put_parts(c, 3, y, parts, room):
            y += 1
    if roomy or picked:
        y += put_asked(c, 3, y, a, room, fg="ASKED_WARM" if state == "needs" else "ASKED", most=2 if picked else asked)
    if a["shares"]:                                          # its neighbour in the list
        c.put(3, y, cut("same folder as %s" % a["shares"], room), fg="WARN")
        y += 1
    return y - y0


def list_rows(c, f, air=1, cursor=None, asked=2):
    """Every tab in its fixed place, under its project. With few Claudes the tabs of a project share a grey card and one that needs you
    is a warm card of its own; with many, the cards go, a thin line follows each project name, and only the warm band and the band of
    the row under the cursor stay. Returns the row after the last one."""
    cols, roomy, y = c.cols, len(f.all) <= 6, 2
    if not f.all:
        y = say(c, 1, y, "No Claude is running.", cols - 2, fg="NAME") + 1
    for s in f.sessions:
        if roomy:
            c.put(1, y, cut(s["name"], cols - 2), fg="BODY")
            c.heads.append(y)
        else:
            rule(c, 1, y, cols - 2, s["name"])
        y += 2 if roomy else 1
        cards = []                                           # [first row, row after, colour]
        for i, tab in enumerate(s["tabs"]):
            a = tab["claude"]
            warm, picked = bool(a) and a["state"] == "needs" and not a["away"], bool(cursor) and tab["id"] == cursor
            apart = bool(cards) and (warm or picked or cards[-1][2] != "RAISED")
            if i and roomy:
                y += 2 if apart else 1                       # a card ends and one begins, or the gap between two tabs
            first = y
            if a:
                y += list_entry(c, y, a, f, roomy, picked, asked)
            else:
                x = c.put(1, y, tab["n"] + " ", fg="BODY") if tab["n"] else 3
                c.put(x, y, cut(tab["name"], cols - 1 - x - (5 if tab["here"] else 0)), fg="BODY")
                if tab["here"]:
                    c.right(cols - 1, y, "here", fg="HERE")
                y += 1
            c.mark(first, y, tab["id"])
            if cards and not apart:
                cards[-1][1] = y
            else:
                # the keyboard's row has a bar down its left edge: a bright one on a row that needs you, whose tint stays, and one in the
                # colour of "here" elsewhere: among grey cards its band alone is hard to find, and a look without areas has none. Only
                # the band on the panel's own ground, in a list without cards, is enough by itself.
                bar = "" if not picked else "NAME" if warm else KEYS_HERE if roomy or not c.tinted else ""
                cards.append([first, y, "WARM" if warm else "PICKED" if picked else "RAISED", bar])
        for first, after, colour, bar in cards:
            edge = {"WARM": "c_needs", "PICKED": "NAME"}.get(colour)
            if roomy:                                        # Without colour a band cannot be seen, and the half rows of the keyboard's row
                lift(c, 0, first, after, cols, colour, edge=edge, halves=not (bar and c.look == "none"))        # would be two solid
                                                             # lines in the colour of the text: with the bar, a frame that is open at the right
            elif colour != "RAISED":                         # no room for half rows: the band is the rows themselves
                c.tint(first, after, colour)
                if not c.tinted:
                    for yy in range(first, after):
                        c.put(0, yy, "▎", fg=edge)
            for yy in range(first, after) if bar else ():
                c.put(0, yy, "▌", fg=bar)
        y += 2 if roomy else air
    return (y - 1 if roomy else y - air) if f.sessions else y - 1         # a card brings its lower half row


def list_view(c, f, cursor=None, top=0, less=0):
    """The List. When it is too long, requests go to one line, then the blank rows between the projects go, and then it scrolls.
    less: so many rows fewer for it, above the foot."""
    said, dry = instead_lines(f, c.cols), Dry(c)
    limit = max(c.rows - 1 - max(2, len(said)) - less, 3)
    for air, asked in ((1, 2), (1, 1), (0, 1)):
        if list_rows(dry, f, air, cursor, asked) <= limit:
            break
    c.end, c.low, c.way = scrolled(c, f, lambda page: list_rows(page, f, air, cursor, asked), 2, limit, cursor, top), limit, (air, asked)
    if instead(c, f, said):
        return
    under = next((a for a in f.all if a["id"] == cursor), None)
    needs = bool(f.waiting)
    if under:
        foot(c, f, *((["n"], ["v", "f"]) if under["state"] == "needs" and not under["away"] else (["n", "d"], [BACK if under["away"] else CHECKED if under["state"] == "done" else "x", "v"])))
    else:
        foot(c, f, ["n"] if needs else ["t", "v"], ["v", "f"] if needs else ["f"])


# ---- view 3: For you ---------------------------------------------------------------------------------
def for_you_sections(c, x, y, w, f, gap=1, waiting=True, desks=False, cursor=None, today=True):
    """The whole "For you" list in one column of width w: first who waits right now (they are counted here; each with its name and its
    wait after the count, or under it where a name does not fit there), then To check, the longest wait first, Left for you (asks and
    notes, marked in words, with the tab they came from), Your notes, and how many were done today.
    desks: beside the desks of the whole window only work without a Finished desk is written out; the rest is on its desk and is
    counted. cursor: the thing under the cursor, on a raised band. today=False: without the last line, which says how many were done
    today. Returns the row after it."""
    needs = [a for a in f.shown if a["state"] == "needs"] if waiting else []         # in the order of need already
    lead = "%d need%s you" % (len(needs), "s" if len(needs) == 1 else "")
    apart = any(width(a["name"]) > w - len(lead) - 4 - len(a["for"]) for a in needs)        # a name does not fit after the count: the count
    if apart:                                                # gets a row of its own, and every name the whole width under it
        c.put(x, y, lead, fg="w_needs", bold=True)
        y += 1
    for i, a in enumerate(needs):
        if apart:
            c.put(x, y, cut(a["name"], w - (len(a["for"]) + 1 if a["for"] else 0)), fg="NAME")
        else:
            if i == 0:
                c.put(x, y, lead, fg="w_needs", bold=True)
            c.put(x + len(lead), y, " · ", fg="QUIET_TEXT")
            c.put(x + len(lead) + 3, y, a["name"], fg="NAME")
        c.right(x + w, y, a["for"], fg="QUIET_TEXT")
        if cursor and a["id"] == cursor:                     # the keyboard is on it: the same bright bar as on its card
            c.put(x - 1, y, "▌", fg="NAME")
        c.mark(y, y + 1, a["id"])
        y += 1
    y += gap if needs else 0
    band = False

    def item(i, id, draw, air=True):
        """One thing of a section: a blank row before it, or the half rows of the band when the cursor is on it."""
        nonlocal y, band
        picked = bool(cursor) and id == cursor
        y += 1 if picked or (air and i and not band) else 0
        first = y
        y = draw(y)
        c.mark(first, y, id, *((x, w) if desks else ()))      # beside the desks only its own column
        if picked:
            lift(c, 0, first, y, c.cols, "PICKED", edge="NAME")
            y += 1
        band = picked

    shown = [it for it in f.work if it["where"] != "finished" or not desks]
    rule(c, x, y, w, "To check", len(f.work), fg="NAME")
    y += 1

    def check(it):
        def draw(row):
            c.put(x, row, cut(it["what"], w - len(it["age"]) - 1), fg="NAME")
            c.right(x + w, row, it["age"], fg="QUIET_TEXT")
            c.put(x, row + 1, "not checked", fg="BODY")
            if it["changed"] and 14 + len(size_text(it["changed"], " ")) <= w:      # the size, where all of it fits
                c.put(x + 11, row + 1, " · ", fg="QUIET_TEXT")
                c.put(x + 14, row + 1, size_text(it["changed"], " "), fg="BODY")
            row += 2
            if it["shares"]:
                c.put(x, row, cut("same folder as %s" % it["shares"], w), fg="WARN")
                row += 1
            return source_line(c, x, row, w, it)
        return draw
    for i, it in enumerate(shown):
        item(i, it["id"], check(it))
    on_desks = len(f.work) - len(shown)
    if on_desks:
        y += 1 if shown and not band else 0
        c.put(x, y, "%d on %s, at the left" % (on_desks, "its desk" if on_desks == 1 else "their desks"), fg="BODY")
        y += 1
    y += gap
    band = False
    rule(c, x, y, w, "Left for you", len(f.left), fg="NAME")
    y += 1

    def left(it):
        def draw(row):
            ask = it["kind"] == "ask"
            c.put(x, row, it["kind"], fg="NAME" if ask else "QUIET_TEXT", bold=ask)
            c.right(x + w, row, it["age"], fg="QUIET_TEXT")
            for line in wrap(it["text"], w - 6, whole=True, first=w - 6 - len(it["age"]) - 1) or [""]:           # the time takes room on line one only
                c.put(x + 6, row, line, fg="NAME")
                row += 1
            return source_line(c, x + 6, row, w - 6, it)
        return draw
    for i, it in enumerate(f.left):
        item(i, it["id"], left(it))
    y += gap
    band = False
    rule(c, x, y, w, "Your notes", len(f.own), fg="NAME")
    y += 1

    def own(it):
        def draw(row):
            c.right(x + w, row, it["due"], fg="BODY")
            for line in wrap(it["text"], w, whole=True, first=w - (len(it["due"]) + 1 if it["due"] else 0)) or [""]:
                c.put(x, row, line, fg="NAME")
                row += 1
            return row
        return draw
    for i, it in enumerate(f.own):
        item(i, it["id"], own(it), air=False)                # notes follow each other
    if not today:
        return y
    c.put(x, y + gap, "%d done today" % f.done_today, fg="QUIET_TEXT")
    return y + gap + 1


def foryou_view(c, f, cursor=None, top=0, less=0):
    """One list over all Claudes that outlives their tabs. The keys say what they act on. The last line, which says how many were done
    today, is there where the whole list fits: in a list that scrolls, a row would say "more below" for that line alone.
    less: so many rows fewer for it, above the foot."""
    said = instead_lines(f, c.cols)
    limit = max(c.rows - 1 - max(2, len(said)) - less, 3)
    today = for_you_sections(Dry(c), 1, 2, c.cols - 2, f, cursor=cursor) <= limit
    c.end, c.low, c.way = scrolled(c, f, lambda page: for_you_sections(page, 1, 2, c.cols - 2, f, cursor=cursor, today=today), 2, limit, cursor, top), limit, today
    if instead(c, f, said):
        return
    if cursor and any(it["id"] == cursor for it in f.work):
        foot(c, f, ["d", CHECKED], ["t", "v"])
    elif cursor and any(it["id"] == cursor for it in f.left + f.own):
        foot(c, f, [CLOSE], ["t", "v"])
    else:
        foot(c, f, ["n"] if f.waiting else ["t", "v"], ["v", "f"] if f.waiting else ["f"])


# ---- the overview on the whole window ----------------------------------------------------------------
def place_text(a):
    """Where a Claude works: its project, and its branch when that is not the tab's name."""
    return a["session"] + (" · branch " + a["branch"] if a["branch"] and a["branch"] != a["name"] else "")


def tile(c, x, y, w, h, a, f, t=0, big=False):
    """One Claude as a desk; every desk has the same size. The figure stands on one floor line (so the one that needs you is visibly
    taller) with its status word and short fact beside it; tab number and name, with "here" and the time at the right end of that line
    on every desk; then the question or what it does now, a warning in yellow, and the request in the rows that are left. At the top
    right, always: the project, and the branch when it is not the tab's name. big: the figure at double size, on a tall and wide desk.
    On a desk too narrow for "permission" or "question" beside the label, the word stands under the name, where the desk has a row
    for it. Figures move in the lively way. Returns how many lines want a row under the figure, the request not counted."""
    state, needs, pose = a["state"], a["state"] == "needs", f.pose(a)
    bg = "WARM" if needs else "RAISED"
    quiet = "ON_WARM" if needs else "QUIET_TEXT"
    surface(c, x, y, w, h, bg)
    if needs and not c.tinted:
        for yy in range(y + 1, y + h - 1):
            c.put(x, yy, "▎", fg="c_needs")
    c.mark(y, y + h, a["id"], x, w)
    c.spots.append((y, x, x + w, "desk-" + a["id"]))
    fx, right, inner = x + 2, x + w - 2, w - 4
    look = dict(bg=bg, kind=a["kind"], mode="lively", phase=a["phase"], still=bool(a["quiet"]))
    if pose:
        look.update(colour="c_" + state, screen=False)
    drawn = "work" if pose == "desk" else pose or state
    tall = 4 if drawn in ("needs", "rise", "wave") else 3
    head, head_fg, main, warn = facts(a)
    asks = [(line, "NAME", False) for line in wrap(a["why"], inner, whole=True)] + [(line, "BODY", False) for line in wrap(a["command"], inner, COMMAND, whole=True)] if needs else []
    under, kind = [], ""                                     # (text, role, italic) under the figure; "permission" or "question" where it found no room yet
    if big:
        floor, tx = y + 10, fx + 20
        figure(c, fx, floor - 2 * tall, drawn, t, size="big", **look)
        if needs:
            pill(c, tx - 1, floor - 6, WORDS[state], "c_needs", bg)
            head, head_fg = (a["word"] if tx + len(a["word"]) <= right else ""), quiet
        elif state in WORDS:
            c.put(tx, floor - 6, WORDS[state], fg="w_" + state, bg=bg)
        else:
            c.put(tx, floor - 6, "status", fg="QUIET_TEXT", bg=bg)
            head, head_fg = "not known", "QUIET_TEXT"
        if tx + width(head) <= right:
            c.put(tx, floor - 5, head, fg=head_fg, bg=bg)
        else:                                                # a longer fact, such as "10 of 12 done": whole, under the figure
            under.append((head, "BODY", False))
        name_y = floor + 1
        yy = name_y + name_and_time(c, fx, name_y, a, inner, quiet, bg, later=inner, number=True)[0] + 1
        under += [(main, "BODY", False)] if main else []
    else:
        floor, tx = y + 5, fx + 11
        span, low = right - tx, needs and y + h - 1 <= floor             # low: no row under the figure
        figure(c, fx, floor - tall, drawn, t, **look)
        end = pill(c, tx - 1, y + 2, WORDS[state], "c_needs", bg) if needs else word_of(c, tx, y + 2, a, bg, span)
        name_y = y + 3
        word = a["word"] if needs and end + 1 + len(a["word"]) <= right else ""          # "permission" or "question", where the whole word fits on
        c.put(end + 1, y + 2, word, fg=quiet, bg=bg)                                       # the desk: the time does not take its place
        used, taken = name_and_time(c, tx, name_y, a, span, quiet, bg, later=span, number=True, most=1 if low else 2, free=right - end - (len(word) + 1 if word else 0),
                                    rows=y + h - 2 - name_y, own=True)           # a desk has a fixed height: one row stays for what stands under the name
        row = name_y + used
        if needs:                                            # on a desk too narrow for the word beside the label, it stands under the name
            head, kind = "", "" if word or low else a["word"]            # where a row beside the figure is free, else over the question
            if kind and row < floor:
                c.put(tx, row, kind, fg=quiet, bg=bg)
                row, kind = row + 1, ""
        elif head and end - tx + 3 + width(head) + taken <= span:
            c.put(end, y + 2, " · ", fg=quiet, bg=bg)
            c.put(end + 3, y + 2, head, fg=head_fg, bg=bg)
            head = ""
        if low and asks:                                     # the row beside the figure is all there is: the start of the question, and a sign that it goes on
            lines = wrap(a["why"] or a["command"], span, whole=True)
            c.put(tx, row, lines[0] if len(lines) == 1 and len(asks) == 1 else lines[0][:fitting(lines[0], span - 1)].rstrip() + "…", fg="NAME", bg=bg)
            asks = []
        for text in (head, main):
            if text and row < floor and width(text) <= span:
                c.put(tx, row, text, fg="BODY", bg=bg)
                row += 1
            elif text:
                under.append((text, "BODY", False))
        yy = max(floor, row)                                 # a name of three rows ends under the figure: the text starts under the name
    under += asks
    if state == "turn" and a["said"]:
        under.append((first_words(a["said"], inner), "BODY", False))
    under += [(line, "WARN", False) for text in warn for line in wrap(text, inner, 2, whole=True)]
    want = len(under) + (0 if big else yy - floor)
    last = y + h - 1                                         # the row after the last one for text
    room = last - yy - len(under)
    if kind and room >= (2 if a["asked"] else 1):            # only in a row that the desk has free: after the whole question, a warning and
        under.insert(0, (kind, quiet, False))                # one line of the request
        room -= 1
    asked = asked_lines(a["asked"], inner, max(room, 0)) if room > 0 else []
    if big and under and room > len(asked):
        under.append(("", None, False))
    under += [(line, "ASKED_WARM" if needs else "ASKED", True) for line in asked]
    shown = under[:max(last - yy, 0)]
    for i, (text, fg, italic) in enumerate(shown):
        if i == len(shown) - 1 and len(shown) < len(under):  # a desk has a fixed height: say that the question or command goes on
            text = text[:fitting(text, inner - 1)].rstrip() + "…"
        if text:
            c.put(fx, yy, cut(text, inner), fg=fg, bg=bg, italic=italic)
        yy += 1
    c.right(right, y + 1, cut(place_text(a), inner - 3 if needs else inner), fg=quiet, bg=bg)   # not over a raised arm
    return want


def away_tile(c, x, y, w, h, f):
    """The rows the person put away, on one quieter desk with the same outer edges as the others: nothing is deleted, each has its
    status word. When the desk is too low for all of them, its last row says how many more the List has."""
    bg = "AWAY"
    surface(c, x, y, w, h, bg)
    c.put(x + 2, y + 2, "%d put away" % len(f.hidden), fg="BODY", bg=bg)
    c.mark(y, y + h, "put-away", x, w)
    c.spots.append((y, x, x + w, "put-away"))
    told = wrap("Back by itself when it asks.", w - 4, 2)
    rows = max(h - 6 - len(told), 0)
    shown = f.hidden if len(f.hidden) <= rows else f.hidden[:max(rows - 1, 0)]
    for i, a in enumerate(shown):
        yy = y + 4 + i
        word = WORDS.get(a["state"], "not known")
        nx = max(c.put(x + 2, yy, a["n"] + " ", fg="BODY", bg=bg), x + 4)
        c.put(nx, yy, cut(a["name"], x + w - 4 - len(word + a["for"]) - nx), fg="BODY", bg=bg)
        c.right(x + w - 2, yy, a["for"], fg="QUIET_TEXT", bg=bg)
        c.right(x + w - 3 - len(a["for"]), yy, word, fg="w_" + a["state"] if a["state"] in WORDS else "QUIET_TEXT", bg=bg)
    if len(shown) < len(f.hidden) and rows:
        c.put(x + 2, y + 4 + len(shown), cut("%d more, in the List" % (len(f.hidden) - len(shown)) if shown else "They are in the List.", w - 4), fg="QUIET_TEXT", bg=bg)
    for i, line in enumerate(told):
        c.put(x + 2, y + h - 1 - len(told) + i, line, fg="QUIET_TEXT", bg=bg)


def desks_in_a_row(cols):
    """How many desks stand beside each other, how wide each is, and whether the list at the right is there."""
    listed = cols >= 110
    room = cols - 48 if listed else cols - 4
    per_row = max(1, min(3, (room + 2) // 32))
    return per_row, (room - 2 * (per_row - 1)) // per_row, listed


def whole_window(c, f, t=0, top=0):
    """The overview on the whole window: a grid of equal desks in the order of need, and where there is room one column at the right
    with the "For you" list and usage. What is on a desk is not written out again in the list. A place without a desk stays empty.
    A desk is as tall as the tallest question, command or warning of the moment needs, as far as the window allows; desks that do not
    fit then are out of sight, which a row says, and so is what the list at the right has no rows for."""
    cols, said = c.cols, instead_lines(f, c.cols)
    rows = c.rows - len(said)                                # what stands in the keys' place takes the last rows: all else is laid out above it
    per_row, tile_w, listed = desks_in_a_row(cols)
    gap, x0, side_w, y = 2, 2, 39, 2
    left_w = tile_w * per_row + gap * (per_row - 1)
    cells = len(f.shown) + (1 if f.hidden else 0)
    n_rows = max(2, -(-cells // per_row))
    dry = Dry(c)
    small, large = (max([least] + [tile(dry, 0, 0, tile_w, 99, a, f, big=form) for a in f.shown]) for form, least in ((False, 2), (True, 0)))

    def laid(rows, tall=19):
        """The form of the desks, their height, and how many rows of them fit."""
        room = rows - 5 - y
        even = min(21, room // n_rows)                       # two rows of desks: tall desks, figures at double size
        big = even >= tall and tile_w >= 35 and large <= even - 14
        h = max(6, min(even if big else max(even, min(21, 6 + small)), rows - 5))
        fit = max(1, room // h)
        return big, h if big else max(h, min(21, room // fit)), fit
    big, h, fit = laid(c.rows)
    drawn = lambda: y + min(fit, max(-(-cells // per_row), 1)) * h         # the row after the last desk
    under = 3 if cells > per_row * fit else 2 if f.usage and not listed else 1      # rows under the desks: who is out of sight, the usage, a free one
    if said and drawn() > rows - under:
        # A question or a note changes nothing above it while there is room, and else only the height: the same rows of desks, each
        # lower. Only where a desk would have fewer than six rows then, a row of desks goes out of sight, and none gets taller for it.
        lower = (rows - under - y) // min(fit, max(-(-cells // per_row), 1))
        if lower >= 6:
            big, h = big and lower >= 14 and large <= lower - 14, min(h, lower)
        else:
            was = h
            big, h, fit = laid(rows, 14 if big else 99)
            h = min(h, was)
            fit = max(fit, (rows - 5 - y) // h)
    most = max(0, -(-cells // per_row) - fit)                # never on to a row without a desk
    top = max(0, min(top, most))
    c.top, c.shown, c.most, c.step = top, top, most, 1
    place = lambda i: (x0 + (i % per_row) * (tile_w + gap), y + (i // per_row - top) * h)
    seen = lambda i: top <= i // per_row < top + fit
    for i, a in enumerate(f.shown):
        if seen(i):
            tile(c, *place(i), tile_w, h, a, f, t=t, big=big)
    if f.hidden and seen(len(f.shown)):
        away_tile(c, *place(len(f.shown)), tile_w, h, f)
    if not cells:
        c.put(x0, y + 1, "No Claude is running.", fg="QUIET_TEXT")
    out = sum(not seen(i) for i in range(cells))
    at = next((row for row in (rows - 3, rows - 2) if row >= drawn()), 0)       # in a low window a desk can need these rows, while a note or a question stands under it
    if out and at:
        c.put(x0, at, "%s %s out of sight" % ("↑↓" if 0 < top < c.most else "↑" if top else "↓", plural(out, "desk")), fg="BODY", bold=True)
    if listed:
        sx = cols - side_w - 2
        for yy in range(2, rows - 2):                        # a line between the desks and the list. Only the dark look has a colour of a
            c.put((x0 + left_w + sx - 1) // 2, yy, "│", fg="RAISED" if c.look == "dark" else "LINE")         # raised area that shows on the panel
        heads, mine, free = c.heads, len(c.spans), rows - 8 if f.usage else rows - 2
        end = for_you_sections(c, sx, 2, side_w, f, waiting=False, desks=True)
        if end > free:                                       # longer than the window: its last row says how much is not shown
            things, last = c.spans[mine:], free - 1
            c.fill(sx, last, side_w, len(c.cells) - last, bg="PANEL")
            starts = {y0 for y0, y1, _ in things if y1 <= last}
            for row in range(last - 1, 1, -1):               # a heading that lost everything under it goes too
                if row in starts or (row not in heads and any(cell[0].strip() for cell in c.cells[row][sx:sx + side_w])):
                    break
                c.fill(sx, row, side_w, 1, bg="PANEL")
            c.spans = c.spans[:mine] + [span for span in things if span[1] <= last]
            more = sum(y1 > last for _, y1, _ in things)
            if more:
                c.put(sx, last, "↓ %d more, in For you" % more, fg="BODY", bold=True)
                c.spots.append((last, sx, sx + side_w, "view-foryou"))
        c.window(c.rows)
        if f.usage:
            usage_block(c, sx, rows - 6, side_w, f)
    elif f.usage and rows - 2 >= drawn() + (out > 0 and at == rows - 2):
        usage_line(c, x0, rows - 2, f)                       # on the row above the keys
    c.window(c.rows)
    c.fill(0, rows - 1, cols, 1, bg="PANEL")
    if not instead(c, f, said):
        keys(c, rows - 1, [NARROW] + [KEY[k] for k in "ntv"], x=x0, gap=3, bright=f.keyboard)


# ---- one screen --------------------------------------------------------------------------------------
def stopped(moment):
    """Whether this moment says that tmux is not running."""
    return moment is None or isinstance(moment, dict) and moment.get("tmux") is False


def picture(moment, cols, rows, view="overview", theme="dark", motion="lively", frame=0, cursor=None, header=True, round_ends=True, top=0, follow=None, hold=True):
    """One whole screen as a Screen: its lines() are the text for the terminal. moment: what the program knows, or None when tmux is
    not running ("tmux": False in it says the same, for a list in which you type a note). follow: what has to be in sight although the
    keyboard is not on it. hold=False: what the keyboard is on need not be in sight. header=False: the row of view names stands in a bar above, so the first row here is the one after it. From 90
    columns on, the desks of the whole window are drawn, whatever the view is; a window too low for a desk shows the rows of the view."""
    theme = theme if theme in LOOKS else "dark"
    c = Screen(cols, rows + (0 if header else 1), theme, motion if motion in ("lively", "calm", "still") else "lively", round_ends)
    c.follow, c.hold, f = follow, hold, Facts(moment, c.motion == "still")
    whole = c.cols >= WIDE and c.rows >= LOW
    view = "overview" if whole or view not in dict(NAMES) else view
    words = ["tmux is not running."] if stopped(moment) else ["tmux is not open in any window.", "Run: claude-sidebar"] if f.client == "" else []
    if words:
        for i, line in enumerate(words):
            c.put(1, 2 + i, cut(line, c.cols - 2), fg="NAME")
        instead(c, f)
    elif whole:
        whole_window(c, f, frame, top)
    else:
        draw = {"list": lambda page, less: list_view(page, f, cursor, top, less), "foryou": lambda page, less: foryou_view(page, f, cursor, top, less)}.get(
            view, lambda page, less: overview(page, f, frame, cursor, top, less))
        draw(c, 0)
        if not f.keyboard and f.prefix and not instead_lines(f, c.cols) and c.end >= c.low:
            # The keyboard is elsewhere: the foot has a third row, which stands where the free row above the keys was, and the list
            # reaches down to it. A free row above the three is wanted, but it is the first thing to go when rows are short: the
            # list gets one row less only where it then gives way no further, gives every long name the row it had, shows the same
            # things, each whole and none in a shorter form than before, closes the last band, and still says what is out of sight.
            freer = Screen(c.cols, c.rows, c.look, c.motion, c.round)
            freer.follow, freer.hold = c.follow, c.hold
            draw(freer, 1)
            in_view = lambda page: {(what, y1 - y0 if what in page.short else 0) for y0, y1, what in page.spans}       # a short form says as much as before
            above = lambda page: page.low - 1 - (page.shown < page.most)
            closed = lambda page: above(page) >= 0 and page.cells[above(page)][0][0] == "▀"         # the last band has its lower half row. A pane of one row or two has no such row
            if (freer.way, freer.edges, freer.part) == (c.way, c.edges, 0) and in_view(freer) == in_view(c) and closed(freer) >= closed(c):
                c = freer
    c.window(c.rows)
    top_bar(c, None if stopped(moment) else f, view)
    if not header:
        c.cells, c.rows = c.cells[1:], c.rows - 1
        c.spans = [(y0 - 1, y1 - 1, what) for y0, y1, what in c.spans]
        c.spots = [(y - 1, x0, x1, what) for y, x0, x1, what in c.spots if y > 0]
    return c


def bar(moment, cols, view="overview", theme="dark", round_ends=True):
    """The bar across the top of the window, as one row of cells: the same row that the list draws when no bar is above it."""
    c = Screen(cols, 1, theme if theme in LOOKS else "dark", round_ends=round_ends)
    top_bar(c, None if stopped(moment) else Facts(moment), view)
    return c


def bar_style(theme="dark"):
    """What tmux's `status-style` has to be beside that row: tmux paints the rest of its line, and what it writes there itself, in that
    style. The bar's own colours in a look with colours; "default" in a look without, where the terminal's own colours are used."""
    look = theme if theme in LOOKS else "dark"
    return "default" if look in ("plain", "none") else "fg=%s,bg=%s" % (LOOKS[look]["NAME"], LOOKS[look]["BAR"])


def border_style(theme="dark"):
    """The style of the line that tmux draws between the list and the page beside it. In a look with areas it has the colour of the list,
    so nothing of it is seen and the edge of the list is the edge. In a look without them it stays: a thin line, or nothing would tell the two apart."""
    look = theme if theme in LOOKS else "dark"
    if look in ("plain", "none"):
        return "fg=%s,bg=default" % ("default" if look == "none" else TMUX_NAMES.get(PLAIN["LINE"], PLAIN["LINE"]))
    return "fg=%s,bg=%s" % (LOOKS[look]["PANEL"], LOOKS[look]["PANEL"])


def bar_tmux(moment, cols, view="overview", theme="dark", round_ends=True):
    """The same row as text for a tmux status line of this many columns. Each view name is a place to click. It holds only fixed words and
    numbers, never a text from a Claude. The clock is there as the signs that tmux replaces itself (%H:%M), at its right end, so this
    text changes only once a day with the time. tmux has to be asked to replace them: #{T:@option}.

    The rest of the line is tmux's own, so `status-style` has to be set to bar_style(theme) with it: in the looks plain and none that
    is "default", and with another style there the row would stand on a colour that the look does not have."""
    c = bar(moment, cols, view, theme, round_ends)
    row, tail = c.cells[0], min(c.at_right.values(), default=cols)
    used = max((x + 1 for x, cell in enumerate(row[:tail]) if cell[0].strip()), default=0)
    used = max([used] + [x1 for _, _, x1, _ in c.spots])
    starts, ends = {x0: what[5:] for _, x0, _, what in c.spots}, {x1 for _, _, x1, _ in c.spots}
    out = []

    def styled(cell):
        _, fg, bg, style = cell
        if c.look in ("dark", "light"):
            colours = "fg=%s,bg=%s" % (LOOKS[c.look][fg], LOOKS[c.look][bg])
        else:
            name = lambda role: TMUX_NAMES.get(PLAIN[role], PLAIN[role])
            colours = "fg=default,bg=default" if c.look == "none" else "fg=%s,bg=%s" % (name(fg), name(bg))
            style += "d" if PLAIN[fg] == "dim" and c.look == "plain" else ""
        return "#[%s,none%s]" % (colours, "".join("," + word for flag, word in (("b", "bold"), ("d", "dim"), ("u", "underscore")) if flag in style))
    last = None
    for x, cell in enumerate(row[:used]):
        if x in ends:
            out.append("#[norange]")
        if x in starts:
            out.append("#[range=user|%s]" % starts[x])
        if cell[1:] != last:
            last = cell[1:]
            out.append(styled(cell))
        out.append(cell[0].replace("#", "##").replace("%", "%%"))
    out.append("#[norange]")
    if c.at_right:
        out.append("#[align=right]" + "".join(styled(row[x]) + words + ("  " if words != "%H:%M" else " ") for words, x in sorted(c.at_right.items(), key=lambda one: one[1])))
    return "".join(out) + "#[default]"
