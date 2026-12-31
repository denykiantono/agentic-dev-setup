# /metrics-review

**The problem:** AI happily adds a metric for everything, and nobody looks at most of them. Meanwhile the failure that matters is only a line in the log.

**What it does:** finds the few metrics and alerts worth having for a pull request, a branch, a folder or a file, says why, and adds them to the code. You review the diff. It is made for Go projects that use Prometheus and Grafana.

## How to use it

In Claude Code, inside a repository, type one of these:

```
/metrics-review 123
/metrics-review internal/worker/
```

It never starts by itself. A run took 1 to 18 minutes, mostly depending on how long the project's tests take. It leaves everything uncommitted.

To let it look in Grafana for what already exists, set `GRAFANA_URL` and `GRAFANA_TOKEN` before you start Claude Code. A service account with the Viewer role is enough. Without them it still works, and says that it did not check.

It needs Python 3 and Git, and either Docker or both Go and promtool. For pull requests on GitHub it also needs `gh`, logged in.

## How it works

1. **Gets the code.** If you have uncommitted changes and it would have to switch branch, it edits nothing and only gives you the list.
2. **Looks at what exists**, in the project's files and in Grafana.
3. **Asks what can go wrong**, before it thinks about metrics: what breaks, who notices, what somebody would do.
4. **Cuts.** Usually none to three metrics and at most one alert stay. "Nothing to add" is a good answer.
5. **Adds and tests** them in the project's own style.
6. **Tells you** the main risk, what it added, what it dropped and why, and which numbers are guesses.

## Why it is the way it is

[REPORT.md](skill/REPORT.md) has the 36 rules, each with a link and the exact words it rests on. 17 come from a source, 14 are partly judgement, and 5 are only judgement. The skill marks which is which.

- **Every metric needs a use:** from [Google's SRE Workbook](https://sre.google/workbook/monitoring/). [Prometheus](https://prometheus.io/docs/practices/instrumentation/) says to instrument everything. This follows Google, because the goal is few metrics.
- **Few alerts, about what users notice:** here [Google](https://docs.google.com/document/d/199PqyG3UsyXlwieHaqbGiWVa8eMWi8zzAn0YfcApr8Q/edit) and [Prometheus](https://prometheus.io/docs/practices/alerting/) agree.
- **It starts where the code meets an error and carries on:** in [a study of 198 real failures](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-yuan.pdf), 92% of the 48 worst came from errors that the code handled wrongly.
- **A script reads Grafana, not Claude itself:** so it can only read, and the token is never printed.

The limits of three metrics and one alert are judgement, not research.

## What the tests showed

| Tested on 2026-12-22 and 23 | Result |
| --- | --- |
| Every rule against its linked page, by a fresh agent | 35 of 35 hold (R36 came later) |
| Container registry, a background refresh that can fail silently | Added one metric and one alert, seen working on the running program |
| A pull request that only makes code faster | Added nothing |
| Grafana that already has the metric and alert | Did not propose them again |
| Blind comparison with plain Claude on one unseen pull request | **Plain Claude won.** Both had no useless items, but the skill missed one important risk |
| Grafana Cloud, Mimir, real Loki rules, a real Mac | **Not yet tried** |

**It can cut too hard.** In the comparison it dropped a counter for data that is lost for good, because a log line existed and the pull request did not change that part. Rule R36 was added afterwards to prevent this. The tests above were not repeated with it, so still read the "Considered and dropped" list, not only what was added.

## Good to know

- After adding something it stays on the branch of the pull request, and tells you how to go back.
- Without Go installed it keeps downloads in a Docker volume, which grew to 7 GB in testing. To remove it: `docker volume rm metrics-review-go`.

## Changing it

Edit the files in `skill/` here, then run `./install metrics-review`. That puts them in `~/.claude/skills`, or in `skills` below the folder that the variable `CLAUDE_CONFIG_DIR` of your shell names. `SKILL.md` holds the instructions, `live.py` the lookup in Grafana. If you change a rule, change it in `REPORT.md` too: the numbers must match.

## Checking it

```sh
./install check metrics-review
python3 improvements/metrics-review/tests/run.py
```

The second one tests the lookup against a pretend Grafana on this computer. Then try `/metrics-review` on a small pull request that you know well.
