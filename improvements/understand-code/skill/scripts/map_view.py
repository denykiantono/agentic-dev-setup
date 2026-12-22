"""Draw the map of parts as an SVG. Parts sit on a grid; arrows run straight or through the gaps between rows."""
import html


class Problem(Exception):
    pass


BIG = dict(w=224, h=92, gx=116, lane=30, pad=20, name=14.5, text=12.5)
SMALL = dict(w=230, h=34, gx=64, lane=15, pad=9, name=13, text=0)


def wrap(text, chars):
    rows, row = [], ""
    for word in str(text).split():
        if row and len(row) + len(word) + 1 > chars:
            rows.append(row)
            row = word
        else:
            row = f"{row} {word}".strip()
    return rows + [row] if row else rows


def draw(parts, links, small=False, here=None, came=None):
    z = SMALL if small else BIG
    cell, ids = {}, {p["id"]: p for p in parts}
    for p in parts:
        at = p.get("at")
        if not (isinstance(at, list) and len(at) == 2 and all(isinstance(n, int) for n in at) and 1 <= at[0] <= 4 and 1 <= at[1] <= 3):
            raise Problem(f"part '{p['id']}' needs 'at': [column 1 to 4, row 1 to 3].")
        if tuple(at) in cell:
            raise Problem(f"'{p['id']}' and '{cell[tuple(at)]}' are both at {at}.")
        cell[tuple(at)] = p["id"]
        if len(p["name"]) > 30:
            raise Problem(f"the name '{p['name']}' is too long for its box. Use at most 30 characters.")
    cols, rows = max(c for c, _ in cell), max(r for _, r in cell)
    x = lambda c: 8 + (c - 1) * (z["w"] + z["gx"])
    width = x(cols) + z["w"] + 8

    # Decide the kind of each arrow first, then give every arrow in a gap its own lane.
    lanes = {g: [] for g in range(0, rows + 1)}
    ports, plan = {}, []
    for i, l in enumerate(links):
        (c1, r1), (c2, r2) = ids[l["from"]]["at"], ids[l["to"]]["at"]
        if l["from"] == l["to"]:
            raise Problem(f"the arrow from '{l['from']}' to itself cannot be drawn. Say it in the text.")
        if abs(r1 - r2) > 1:
            raise Problem(f"the arrow from '{l['from']}' to '{l['to']}' skips a row. Put them in the same row or in neighbouring rows.")
        if len(l["label"]) > 34:
            raise Problem(f"the arrow label '{l['label']}' is too long. Use at most 34 characters.")
        between = [c for c in range(min(c1, c2) + 1, max(c1, c2)) if (c, r1) in cell]
        if r1 == r2 and not between:
            plan.append((i, "straight", None))
            continue
        gap = r1 - 1 if r1 == r2 else min(r1, r2)
        for who, other, row in ((l["from"], c2, r1), (l["to"], c1, r2)):
            side = "top" if gap < row else "bottom"
            ports.setdefault((who, side), []).append((other, i))
        plan.append((i, "gap", gap))

    def port(who, i, gap):
        side = "top" if gap < ids[who]["at"][1] else "bottom"
        order = [n for _, n in sorted(ports[who, side])]
        return x(ids[who]["at"][0]) + z["w"] * (order.index(i) + 1) / (len(order) + 1)

    spans = {}
    for i, how, gap in plan:
        if how != "gap":
            continue
        l = links[i]
        a, b = port(l["from"], i, gap), port(l["to"], i, gap)
        text = 0 if small else len(l["label"]) * 6.7 + 14
        lo, hi = min(a, b), max(a, b)
        if hi - lo < text:
            lo, hi = lo - 6, hi + text + 8  # the label stands beside the arrow
            if hi > width - 4:
                lo, hi = lo - (hi - width + 4), width - 4
            if lo < 4:
                lo, hi = 4, hi + 4 - lo
        for n in range(20):
            if n == len(lanes[gap]):
                lanes[gap].append([])
            if all(hi + 10 < p or lo - 10 > q for p, q in lanes[gap][n]):
                lanes[gap][n].append((lo, hi))
                break
        spans[i] = (a, b, gap, n, lo, hi)

    tall = lambda g: (z["pad"] * 2 + len(lanes[g]) * z["lane"]) if lanes[g] else (8 if g in (0, rows) else z["pad"] * 2)
    y, now = {}, tall(0)
    for r in range(1, rows + 1):
        y[r] = now
        now += z["h"] + tall(r)
    height = now
    lane_y = lambda g, n: (0 if g == 0 else y[g] + z["h"]) + z["pad"] + z["lane"] * (n + 0.72)

    lines, boxes, texts = "", "", ""
    walls, placed = {}, []      # vertical pieces of arrows, and labels already set
    for i, (a, b, g, n, _, _) in spans.items():
        yy, r1, r2 = lane_y(g, n), ids[links[i]["from"]]["at"][1], ids[links[i]["to"]]["at"][1]
        walls[i] = [(a, y[r1] if g < r1 else y[r1] + z["h"], yy), (b, y[r2] if g < r2 else y[r2] + z["h"], yy)]

    def free(i, left, wide, base):
        """Is there room for a label here, without the lines of arrows or other labels."""
        top, right = base - 13, left + wide
        if left < 4 or right > width - 4:
            return False
        for k, ends in walls.items():
            if any(left - 5 < at < right + 5 and min(p, q) < base + 3 and max(p, q) > top for at, p, q in ends):
                return False
        return not any(left - 8 < q and p < right + 8 and abs(base - o) < 14 for p, q, o in placed)

    pairs = {}
    for i, how, _ in plan:
        if how == "straight":
            pairs.setdefault(frozenset((links[i]["from"], links[i]["to"])), []).append(i)
    for i, how, gap in plan:
        l = links[i]
        ends = (l["from"], l["to"])
        live = bool(here) and ends == (came, here)
        cls = " live" if live else ""
        if how == "straight":
            (c1, r), (c2, _) = ids[l["from"]]["at"], ids[l["to"]]["at"]
            same = pairs[frozenset((l["from"], l["to"]))]
            shift = 0 if len(same) == 1 else (same.index(i) - (len(same) - 1) / 2) * (12 if small else 40)
            yy = y[r] + z["h"] / 2 + shift
            a, b = (x(c1) + z["w"], x(c2) - 7) if c2 > c1 else (x(c1), x(c2) + z["w"] + 7)
            lines += f'<path class="arrow{cls}" d="M{a:.0f} {yy:.0f}H{b:.0f}" marker-end="url(#tip{"-live" if live else ""})"/>'
            room = abs(b - a) - 14
            rows_ = wrap(l["label"], max(8, int(room / 6.7)))
            if not small and any(len(t) * 6.7 > room + 10 for t in rows_):
                raise Problem(f"a word in the arrow label '{l['label']}' is too long for the gap between boxes. Use shorter words.")
            if not small and len(rows_) * 14 > z["h"] / 2 + 8 and len(same) > 1:
                raise Problem(f"the arrow label '{l['label']}' is too long, because two arrows share this gap. Use at most 2 short lines.")
            texts += label(l, (a + b) / 2, yy - 7, rows_, small)
        else:
            a, b, g, n, lo, hi = spans[i]
            yy = lane_y(g, n)
            r1, r2 = ids[l["from"]]["at"][1], ids[l["to"]]["at"][1]
            start = y[r1] if g < r1 else y[r1] + z["h"]
            end = y[r2] - 7 if g < r2 else y[r2] + z["h"] + 7
            lines += f'<path class="arrow{cls}" d="M{a:.0f} {start:.0f}V{yy:.0f}H{b:.0f}V{end:.0f}" marker-end="url(#tip{"-live" if live else ""})"/>'
            wide = len(l["label"]) * 6.7
            spots = [(lo + hi) / 2 - wide / 2, max(a, b) + 8, min(a, b) - 8 - wide]
            if abs(a - b) <= 30:
                spots = spots[1:] + spots[:1]
            left = next((s for s in spots if small or free(i, s, wide, yy - 6)), None)
            if left is None:
                raise Problem(f"there is no room for the arrow label '{l['label']}'. Shorten it, or move the two parts next to each other.")
            placed.append((left, left + wide, yy - 6))
            texts += label(l, left + wide / 2, yy - 6, [l["label"]], small)

    for p in parts:
        c, r = p["at"]
        state = "outside" if p.get("outside") else p.get("state", "")
        on = p["id"] == here
        cls = f"box {state}{' here' if on else ''}"
        opens = f' data-open="{p["open"]}" tabindex="0" role="button"' if p.get("open") and not small else ""
        boxes += f'<g class="{cls}"{opens}><rect x="{x(c)}" y="{y[r]:.0f}" width="{z["w"]}" height="{z["h"]}" rx="8"/>'
        mid = x(c) + z["w"] / 2
        if small:
            size = min(z["name"], (z["w"] - 12) / (len(p["name"]) * 0.58))
            boxes += f'<text class="name" x="{mid}" y="{y[r] + 22:.0f}" style="font-size:{size:.1f}px">{html.escape(p["name"])}</text>'
        else:
            size = min(z["name"], (z["w"] - 16) / (len(p["name"]) * 0.58))
            boxes += f'<text class="name" x="{mid}" y="{y[r] + 23:.0f}" style="font-size:{size:.1f}px">{html.escape(p["name"])}</text>'
            rows_ = wrap(p["does"], 33)
            if len(rows_) > 3:
                raise Problem(f"'does' of '{p['id']}' is too long for its box. Use fewer or shorter words.")
            for k, t in enumerate(rows_):
                boxes += f'<text class="does" x="{mid}" y="{y[r] + 42 + 15 * k:.0f}">{html.escape(t)}</text>'
            tag = {"new": "new", "changed": "changed", "removed": "removed", "outside": "outside this code"}.get(state)
            if tag:
                boxes += f'<text class="state" x="{mid}" y="{y[r] + z["h"] - 7:.0f}">{tag}</text>'
        boxes += "</g>"
    say = f"Map. You are at {ids[here]['name']}." if here else "Map of the parts and what they pass to each other."
    return (f'<svg class="{"small" if small else "big"}" viewBox="0 0 {width:.0f} {height:.0f}" style="max-width:{width:.0f}px" role="img" aria-label="{html.escape(say)}">'
            f"{lines}{boxes}{texts}</svg>")


def label(link, x, y, rows, small):
    if small:
        return ""
    opens = f' data-open="{link["open"]}" tabindex="0" role="button"' if link.get("open") else ""
    texts = "".join(f'<text x="{x:.0f}" y="{y - 15 * (len(rows) - 1 - k):.0f}">{html.escape(t)}</text>' for k, t in enumerate(rows))
    return f'<g class="pass"{opens}>{texts}</g>'
