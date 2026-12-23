---
name: metrics-review
description: Finds the few metrics and alerts worth having for a PR, branch or folder, says why, and adds them to the code. Cuts hard, and checks what already exists in files and in live Grafana.
argument-hint: <PR number or URL, branch, folder or file>
disable-model-invocation: true
---

Find the few metrics and alerts that matter for this code, and add them:

$ARGUMENTS

If that is empty, use the current branch compared with the default branch. On the default branch itself, use the uncommitted changes, or say that you need a target and stop.

Finding the right ones matters most. A list of one good metric beats a list of six reasonable ones, and "nothing to add" is a good result (R7\*, R8 J). Do not ask me anything: choose, add, and I review the diff.

Numbers like (R2) point to the rule and its source in `${CLAUDE_SKILL_DIR}/REPORT.md`. A star (R7\*) means partly judgement, (R8 J) means only judgement. Open the report only if a rule is unclear or I ask why.

## 1. Get the code

- **PR or branch:** read the title, description and diff. If the current checkout already contains its commits, or the merge commit of a merged PR (`gh pr view <number> --json state,mergeCommit`), stay there: its own branch may be old. If not, and `git status --porcelain` is empty, check it out with `gh pr checkout <number>`, or, if its branch was deleted after merging, `git fetch <URL of the PR's own repository> pull/<number>/head:pr-<number>` and `git switch pr-<number>`. If the tree has changes, do not switch and do not edit: do steps 2 to 5 from the diff, give me the list, and say why nothing was edited.
- **Folder or file:** work where you are.
- **My uncommitted changes:** note `git status` before you edit. Undo your own edits by hand. Never run `git stash`, `git clean` or `git reset --hard`, and never `git checkout` or `git restore` on a folder or on a file that already had changes. Name the files that now hold both my changes and yours.
- If the PR belongs to another repository than this one, say so and stop.

Read the changed code and the code that calls it, up to the place where its errors end up. The diff alone does not show whether a failure is noticed.

## 2. See what exists

- **Metrics and alerts in files:** how this project defines, names and registers metrics, which ones exist, and any alert rules (`alert:`, `PrometheusRule`, Grafana provisioning files, Helm charts, jsonnet). If you are on an older branch, search the default branch too (`git grep <word> origin/HEAD`).
- **Live:** run `python3 ${CLAUDE_SKILL_DIR}/live.py check`, then `live.py find <words>` with several words for the thing at risk: its name, what it does, the other system. A metric can exist under a name you would not choose, so read the descriptions too. Read all of its output, without `head`: what it could not read is not "nothing found". A match counts only if it is about this service: look at its `job`, and at its values with `live.py query '<PromQL>'`. If it is, treat it as existing even when this checkout does not define it: say so, and do not add a second one (R9\*). For an alert, check its threshold, waiting time and health too (R32\*). This only reads. Never print the token, and never call Grafana another way.
- If live was not checked, or part of it was refused, carry on and say so in the result.

## 3. Find the risks

Before you think about metrics, write down what can go wrong in production because of this code. For each risk: what breaks, who notices and how, and what somebody would do about it (R35 J).

Look in these places first:

- Where the code meets an error and carries on: logged and dropped, retried, skipped, old data kept, a fallback used (R4\*). These are the failures nobody sees.
- Behaviour special to this service, health and speed, limits, dependencies, certificates and credentials that expire (R33\*).
- What users notice: does it work, is it fast, is the data fresh and complete (R2).

What to look at depends on the kind of code (R3\*): for requests somebody waits for, the number, errors and time taken; for queues and workers, items in and out and when one was last processed; for scheduled jobs, the last success. This is a list of questions, not a list of metrics to add.

If there is no new way to fail and nothing somebody would act on, stop here and say so. Speed-ups, refactors, validation and display changes usually end here, and so do caches that cannot serve old data (R8 J).

## 4. Cut

Keep a candidate only if it passes all of these:

1. **It has a use.** You can write down the question somebody will ask or the action it leads to (R1). "Good to know" is not one.
2. **Nothing shows it already**, in files or live, under any name. If a fitting metric exists and only the alert is missing, add only the alert (R32\*). If the failure always comes out as a failed request that is already counted, drop it, unless somebody would act differently on knowing it was this part (R9\*). One exception: a rarely used path can hide inside a busy one (R21). Go runtime and process metrics come with the client's default registry (R10).
3. **It has to be a metric.** Use a metric for how often and how many, or when somebody must be told. If the question is "which one" or "why", the existing log line is enough: give me the log query instead (R11\*). Something lost for good is different: see below.
4. **A shared place would not be better.** For outside calls, one metric in the shared client or caller, with a label for which one, beats one metric per call (R5).
5. **For how full something is:** only where this code can fill it up (R6\*).

**Lost for good:** if something can be thrown away that no retry or later fix brings back, such as a message deleted after the last try or a broken record that is skipped, keep a metric for it (R36\*). These are not reasons to drop it:

- "There is already a log line." Nobody reads it in time.
- "This PR does not change that part." It counts if the loss is on the path this PR touches. Do not go looking for losses in the rest of the project.

Still drop it if the loss is already counted (test 2). Leaving something out on purpose, such as by a filter the user set, is not a loss.

Usually none to three metrics and at most one alert remain (R7\*). Going over needs a reason in the result. Then look at your main risk once more: does what remains show it? If not, you cut the wrong thing (R35 J).

## 5. Shape

**Metric**

- Only goes up: counter. Can go down: gauge (R12). How long requests take: histogram, of the kind the project uses; how long one run of a scheduled job took: a gauge is fine (R15\*).
- Count attempts as well as failures, for example one counter with a `result` label (R14).
- Record the time something happened, not the time since (R13).
- Labels only from a small fixed set, and none if you are unsure. Aim for fewer than 10 combinations of label values per metric; going over needs a reason in the result. Never an ID, address, URL or error text (R16\*). Set the known values to zero at start (R18).
- Name: the project's prefix, base units, unit last, `_total` on counters (R17). Define and register it the way the project does, even where that differs from these rules (R19 J).
- A program that runs and exits may be gone before it is scraped: use what the project already has for that (R19 J), or say what is needed: a Pushgateway, or the node exporter's textfile collector if the job belongs to one machine (R34).

**Alert**, only if somebody would do something when it fires (R20)

- Alert on what users feel, as high up as possible. Go lower for a serious failure that users do not see, a limit that gives no sign until it is too late, or a known cause that gets lost in the noise higher up (R21).
- Failures: a share of attempts, not a count, unless the event is rare and serious every time. With little traffic use a longer window or a minimum number of events, low enough that a total failure still fires; say below how much traffic it stays silent. If the code retries, alert on work that never got through, not on the share of tries, so that a try that later succeeds keeps it quiet. Without retries keep the share, because "no success at all" hides a partial failure (R22\*). If the service has an SLO, use its burn rate (R23).
- Scheduled job: too long since the last success, with room for at least two full runs, not one failed run (R24). A time kept in memory is zero after a restart, so make sure the rule is quiet then and still fires if the job never succeeds (R25 J).
- Queue or worker: how long work waits or how old the oldest item is. For a fixed-size queue that drops or blocks: the drops, or how full it is (R30\*).
- Wait before firing, usually 5 minutes or more, except in burn-rate alerts (R26).
- Say in it what is wrong and what to do first. Severity follows how fast somebody must act: waking somebody up needs an urgent problem (R20, R27).
- Mark every threshold that does not come from an SLO, a setting in the code or live numbers as a guess, in the rule file and in the result (R28 J).
- New service or worker: check that something alerts when it is down, because its own metrics vanish with it (R31\*).

## 6. Add and test

- Change only what the metrics and alerts need. Leave everything uncommitted. Never push, comment, or create anything in live Grafana.
- Put alert rules in the format and place the project already uses. If it has none, write one Prometheus rule file and tell me where it has to go to take effect (R19 J).
- Where a log line is enough, write no rule file unless the project already has Loki rules (R11\*).
- Show that each metric changes when its code runs, on success and on failure (R29). Use one short test in the project's own style, and keep it only if the project tests code like this. I have to review every line you add: if the test is longer than the change, cut it down.
- Run the project's build and tests the way its Makefile or CI does. Check each rule file with `promtool check rules`, and with a small `promtool test rules` file show that the alert fires when it should and stays quiet when it should not (R29). The cases to show are a total failure at low traffic, all well, and a restart (R22\*, R25 J). If the code retries, also show that it stays quiet when several failures are followed by a success; if not, that it fires on a partial failure above your share (R22\*). Keep that file only if the project has such tests.
- If Go or promtool is not installed, use Docker and install nothing:
  - `docker run --rm -e GOTOOLCHAIN=auto -v metrics-review-go:/go -e GOCACHE=/go/cache -v "$PWD":/src -w /src golang:1 go test ./...`
  - `docker run --rm --entrypoint promtool -v <folder>:/r prom/prometheus:latest check rules /r/<file>`
- When you run the project's own code outside Docker, start the command with `env -u GRAFANA_URL -u GRAFANA_TOKEN`, so it cannot read the token.
- Put temporary files in one folder: run `mktemp -d` once, note the path it prints, and at the end remove that exact path. Never delete by pattern or by "newest".
- If something cannot be tested here, say which part and why.
- If you switched branch and added nothing, switch back.

## 7. Tell me

Short and plain, at most about 40 lines, in this order. Leave out a part that is empty, except the last two.

- **Main risk:** one or two sentences on what can go wrong with this code and who would notice today.
- **Added:** for each metric its name, type, labels and `file:line`; the question it answers; what somebody would do about it; why a log line is not enough. For each alert its name, when it fires and when it cannot, what to do first, how urgent it is, and which numbers are guesses.
- **A log line is enough:** the question and the log query.
- **Considered and dropped:** one line each, with the reason.
- **Checked:** which files you looked in for existing metrics and alerts, whether live Grafana was checked, and what build, tests and rule checks said. If you switched branch, name the branch I am on now and the command to go back.
