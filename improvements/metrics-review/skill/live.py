#!/usr/bin/env python3
"""Look up metrics and alerts in a live Grafana, read-only.

  live.py check                 what is reachable
  live.py find WORD [WORD ...]  metrics and alerts whose name or text contains any word
  live.py query 'PROMQL'        run one query on each Prometheus data source, first 20 results

Reads GRAFANA_URL and GRAFANA_TOKEN from the environment. It sends only GET requests,
follows no redirects, and never prints or stores the token. What it could not read is
printed first, so that a gap is not mistaken for "nothing found".
"""
import json, os, re, sys, urllib.error, urllib.parse, urllib.request

URL, TOKEN = os.environ.get("GRAFANA_URL", "").rstrip("/"), os.environ.get("GRAFANA_TOKEN", "")
SHOWN = 40
gaps, lines = [], []
say = lines.append


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):  # a redirect could send the token to another host
        return None


opener = urllib.request.build_opener(NoRedirect)


def get(path, what):
    """Return the parsed answer, or None after noting why it failed."""
    request = urllib.request.Request(URL + path, headers={"Authorization": "Bearer " + TOKEN})
    try:
        with opener.open(request, timeout=20) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as e:
        gaps.append(f"{what}: HTTP {e.code}")
    except Exception as e:  # the text of other errors can hold the request, so print only the kind
        gaps.append(f"{what}: {type(e).__name__}")
    return None


def proxy(uid, path, what):
    """Ask a data source through Grafana."""
    return data_of(get(f"/api/datasources/proxy/uid/{urllib.parse.quote(uid)}{path}", what), what)


def data_of(answer, what):
    """An answer without data counts as a gap."""
    if answer is None:
        return None
    data = answer.get("data") if isinstance(answer, dict) else None
    if data is None:
        gaps.append(f"{what}: the answer held no data")
    return data


def load_sources():
    """(uid, name) per kind. A Viewer may not list data sources, but may read the front-end settings."""
    settings = get("/api/frontend/settings", "list of data sources")
    found = {"prometheus": set(), "loki": set()}
    for name, d in ((settings or {}).get("datasources") or {}).items():
        for kind in found:
            if kind in d.get("type", "") and d.get("uid"):
                found[kind].add((d["uid"], name))
    if not found["prometheus"]:
        gaps.append("metrics: no Prometheus data source is visible to this token, so NO METRICS WERE CHECKED")
    return {kind: sorted(v) for kind, v in found.items()}


def grafana_conditions():
    """Threshold and math steps of Grafana's own alerts, by uid and by title. The rules list leaves them out."""
    out = {}
    for rule in get("/api/v1/provisioning/alert-rules", "thresholds of Grafana alerts") or []:
        steps = []
        for node in rule.get("data") or []:
            m = node.get("model") or {}
            for c in m.get("conditions") or [] if m.get("type") in ("threshold", "classic_conditions") else []:
                e = c.get("evaluator") or {}
                steps.append(f"{m.get('expression', '')} {e.get('type')} {e.get('params')}")
            if m.get("type") in ("math", "reduce"):
                steps.append(f"{m['type']} {m.get('expression')} {m.get('reducer', '')}".strip())
        for key in {rule.get("uid"), rule.get("title")} - {None, ""}:
            out.setdefault(key, []).append("; ".join(steps))
    return out


def load_rules(sources):
    """Every alert rule: where, name, query, notes, how it is doing, and its uid if it has one."""
    answers = [("Grafana", data_of(get("/api/prometheus/grafana/api/v1/rules", "Grafana alerts"), "Grafana alerts"))]
    for kind, path in (("prometheus", "/api/v1/rules"), ("loki", "/prometheus/api/v1/rules")):
        answers += [(name, proxy(uid, path, f"alerts in {name}")) for uid, name in sources[kind]]
    out = []
    for place, data in answers:
        for group in (data or {}).get("groups") or []:
            for rule in group.get("rules") or []:
                if rule.get("type") != "recording":
                    notes = " ".join(str(v) for v in (rule.get("annotations") or {}).values())
                    doing = f"waits {rule.get('duration', '?')} s, state {rule.get('state', '?')}, health {rule.get('health', '?')}"
                    out.append((place, rule.get("name", ""), str(rule.get("query", "")), notes, doing, rule.get("uid")))
    return out


def family(metric, meta):
    """A histogram's description is stored without the _bucket, _sum and _count endings."""
    base = re.sub(r"_(bucket|sum|count)$", "", metric)
    return base if base in meta and metric not in meta else metric


def find(args):
    words = sorted({w for a in args for w in re.split(r"[\s_\-]+", a.lower()) if w})
    score = lambda *texts: sum(w in " ".join(texts).lower() for w in words)
    sources = load_sources()
    for uid, name in sources["prometheus"]:
        names = proxy(uid, "/api/v1/label/__name__/values", f"metrics in {name}")
        if not names:
            if names is not None:
                gaps.append(f"metrics in {name}: the data source holds no metrics at all, so nothing could match")
            continue
        meta = proxy(uid, "/api/v1/metadata", f"metric descriptions in {name}") or {}
        members = {}
        for metric in names:
            members.setdefault(family(metric, meta), []).append(metric)
        info = lambda f: (meta.get(f) or meta.get(re.sub(r"_total$", "", f)) or [{}])[0]
        hits = sorted(((score(f, info(f).get("help", "")), f) for f in members), key=lambda h: (-h[0], h[1]))
        hits = [f for points, f in hits if points]
        shown = hits[:SHOWN]
        jobs, data = {}, None
        if shown:
            wanted = "|".join(re.escape(members[f][0]) for f in shown).replace("\\", "\\\\")
            data = proxy(uid, "/api/v1/query?" + urllib.parse.urlencode(
                {"query": f'count by (__name__, job) ({{__name__=~"{wanted}"}})'}), f"jobs of the metrics in {name}")
            for row in (data or {}).get("result") or []:
                jobs.setdefault(row["metric"].get("__name__"), set()).add(row["metric"].get("job", "none"))
        say(f"{len(hits)} of {len(members)} metrics match in {name}, best match first"
            + (f"; ONLY THE FIRST {SHOWN} ARE SHOWN, use fewer or rarer words" if len(hits) > SHOWN else ""))
        for f in shown:
            job = ", ".join(sorted(jobs.get(members[f][0], []))) or ("unknown" if data is None else "no current data")
            say(f"  metric {f}  {info(f).get('type', '')}  job: {job}  {info(f).get('help', '')}")
    every = load_rules(sources)
    matching = sorted((r for r in every if score(*r[1:4])), key=lambda r: -score(*r[1:4]))
    limits = grafana_conditions() if any(r[0] == "Grafana" for r in matching) else {}
    say(f"{len(matching)} of {len(every)} alerts match, best match first"
        + (f"; ONLY THE FIRST {SHOWN} ARE SHOWN, use fewer or rarer words" if len(matching) > SHOWN else ""))
    for place, name, query, notes, doing, uid in matching[:SHOWN]:
        steps = (limits.get(uid) or limits.get(name) or []) if place == "Grafana" else []
        limit = "  then: " + " OR, IN ANOTHER ALERT WITH THIS NAME: ".join(steps) if any(steps) else ""
        say(f"  alert {name}  [{place}]  {doing}\n    {query[:400]}{limit}\n    {notes[:300]}")


def query(text):
    for uid, name in load_sources()["prometheus"]:
        data = proxy(uid, "/api/v1/query?" + urllib.parse.urlencode({"query": text}), f"query in {name}")
        if data is None:
            continue
        rows = data.get("result") or []
        if data.get("resultType") in ("scalar", "string"):
            rows = [{"metric": {}, "value": rows}]
        say(f"{len(rows)} results in {name}")
        for row in rows[:20]:
            say(f"  {json.dumps(row.get('metric', {}))} {(row.get('value') or ['', 'histogram or range'])[1]}")


def main():
    args = sys.argv[1:]
    if not URL or not TOKEN:
        print("NOT CHECKED LIVE: GRAFANA_URL and GRAFANA_TOKEN are not both set.")
        return
    if args[:1] == ["check"]:
        sources = load_sources()
        for kind, found in sources.items():
            for _, name in found:
                say(f"{kind} data source: {name}")
        say(f"alerts readable: {len(load_rules(sources))}")
    elif args[:1] == ["find"] and len(args) > 1:
        find(args[1:])
    elif args[:1] == ["query"] and len(args) == 2:
        query(args[1])
    else:
        sys.exit(__doc__)
    for gap in dict.fromkeys(gaps):
        print("COULD NOT READ " + gap)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
