# What makes a metric or alert worth having

Research for the `/metrics-review` skill, 22 Dec 2026. Each rule has a number that the skill refers to, a link, and the exact words it rests on.

**How to read the labels**

- **[source]**: the linked page says this.
- **[source + judgement]**: the page says the quoted part; the step after "Judgement:" is mine.
- **[judgement]**: no source says it; it is my own choice.

No rule rests on a paid book. What was read, and how much, is listed at the end.

## Short version

1. The sources agree strongly on alerts: few, about what users feel, each with something to do.
2. They disagree on metrics. The Prometheus project says to instrument everything and ask questions later. Google's SRE books say each metric needs a purpose, and that one used by no dashboard or alert is a candidate for removal. You asked for few metrics, so the skill follows that. (Google is not simply "few": the same chapter wants response codes and latency for every dependency.) The cost: some day you will want a number you did not record.
3. Both mistakes have been measured. At Microsoft, the largest single cause of incidents noticed late (about 40%) was a missing alert on data that was already being collected. In the same study a few services had more than half of their monitors raising alarms that people mostly ignored. So the skill has to look hard for the real risk first, and cut second.
4. I found no independent study of how many metrics go unused. The best number is from a vendor.

## A. Finding what matters

**R1. Every metric needs a stated use: a question somebody will ask, or an action it leads to.** [source]
- SRE Workbook, [Monitoring](https://sre.google/workbook/monitoring/): "Each exposed metric should serve a purpose. Resist the temptation of exporting a handful of metrics just because they are easy to generate."
- SRE Book, [Monitoring Distributed Systems](https://sre.google/sre-book/monitoring-distributed-systems/): "Signals that are collected, but not exposed in any prebaked dashboard nor used by any alert, are candidates for removal."

**R2. Start from what users notice: does it work, is it fast, is the data fresh and complete, does the feature work.** [source]
- Rob Ewaschuk, [My Philosophy on Alerting](https://docs.google.com/document/d/199PqyG3UsyXlwieHaqbGiWVa8eMWi8zzAn0YfcApr8Q/edit): "Users, in general, care about a small number of things"; he lists availability and correctness, latency, completeness/freshness/durability, and features.

**R3. The kind of code decides which signals count.** [source + judgement]
- Requests somebody waits for: Prometheus, [Instrumentation](https://prometheus.io/docs/practices/instrumentation/): "The key metrics in such a system are the number of performed queries, errors, and latency."
- Queues and background workers: [Instrumentation](https://prometheus.io/docs/practices/instrumentation/): "For each stage, track the items coming in, how many are in progress, the last time you processed something, and how many items were sent out."
- Scheduled jobs: [Instrumentation](https://prometheus.io/docs/practices/instrumentation/): "The key metric of a batch job is the last time it succeeded."
- For data pipelines the matching user-facing measure is freshness: SRE Workbook, [Data Processing Pipelines](https://sre.google/workbook/data-processing/): "The pipeline job has completed successfully within Y [seconds, days, minutes]."
- Judgement: these pages list the signals as metrics to have, and Prometheus says "instrument everything". I use them as questions to ask of the code, because the goal is few metrics (see the table of disagreements).

**R4. Look first at the places where the code meets an error and carries on: logged and dropped, retried, skipped, replaced by a fallback.** [source + judgement]
- Yuan and others, [Simple Testing Can Prevent Most Critical Failures](https://www.usenix.org/system/files/conference/osdi14/osdi14-paper-yuan.pdf) (OSDI 2014, 198 failures in five systems, of which 48 were catastrophic; the shares below are of those 48): "Almost all catastrophic failures (92%) are the result of incorrect handling of non-fatal errors explicitly signaled in software." and "25% of the catastrophic failures were caused by ignoring explicit errors (an error handler that only logs the error is also considered as ignoring the error)."
- SRE Book, [Monitoring Distributed Systems](https://sre.google/sre-book/monitoring-distributed-systems/): "White-box monitoring therefore allows detection of imminent problems, failures masked by retries, and so forth."
- Judgement: the study is about testing, not metrics. I use it to decide where to look, because an error that is swallowed never reaches the request error rate.

**R5. Dependencies deserve a look: record how an outside call responds, once, in the shared client.** [source]
- SRE Workbook, [Monitoring](https://sre.google/workbook/monitoring/): "you should also monitor responses coming from direct dependencies" and "Ideally, you can instrument the lower-level RPC client library to export these metrics once, instead of asking each RPC client library to export them."

**R6. Measure how full something is only where it can fill up: a queue, a pool, a quota, a disk.** [source + judgement]
- SRE Workbook, [Monitoring](https://sre.google/workbook/monitoring/): "you might also need to set up alerting that fires when you approach exhaustion for specific resources", such as "When the resource has a hard limit".
- Brendan Gregg, [The USE Method](https://www.brendangregg.com/usemethod.html): "For every resource, check utilization, saturation, and errors."
- Judgement: the Workbook would track every resource. I limit it to limits that this code creates or gets close to.

**R32. First ask whether the metric is already there and only the alert is missing.** [source + judgement]
- Microsoft, [Detection Is Better Than Cure](https://jonathanmace.github.io/papers/ganatra2023detection.pdf): the largest class of missed detections, 40.41%, was "Required metrics/telemetry were available, but there were no monitors/alerts for the incident’s scope". A missing or wrong signal was a separate class, 18.13%.
- Judgement: so the skill looks for an unused existing metric before adding a new one. A match in a shared Grafana can belong to another service, and an alert can be broken, so it checks both before it relies on them.

**R33. When looking for risks, go through this list: behaviour special to this service, health and speed, limits, dependencies, and certificates or credentials that expire.** [source + judgement]
- Same study, [Detection Is Better Than Cure](https://jonathanmace.github.io/papers/ganatra2023detection.pdf), on which monitors had to be added after an incident: "Add scenario check (45.22%)", "Add a new health check (28.7%)", "Add capacity check (11.3%)", "Add integration check (7.83%)", "Add authentication check (6.96%)".
- Judgement: using what one large company had missed as a list of where to look.

## B. Cutting the list

**R7. Keep the list small.** [source + judgement]
- SRE Workbook, [Implementing SLOs](https://sre.google/workbook/implementing-slos/): "We recommend choosing a small number (five or fewer) of SLI types that represent the most critical functionality to your customers."
- Prometheus, [Alerting](https://prometheus.io/docs/practices/alerting/): "Aim to have as few alerts as possible, by alerting on symptoms that are associated with end-user pain rather than trying to catch every possible way that pain could be caused."
- Judgement: these are about a whole service. For one PR I use this limit: usually none to three metrics and at most one alert, with a reason needed to go over.

**R8. Finding nothing to add is a good answer.** [judgement]
- It follows from R1 and is what you asked for. No source gives a test for it.
- Which changes usually end in "nothing" (speed-ups, refactors, validation, display, and caches that cannot serve old data) is also my choice. Prometheus, [Instrumentation](https://prometheus.io/docs/practices/instrumentation/), does name "key metrics for a cache".

**R35. Start from what can go wrong, not from metrics, and at the end check that what is left still shows the main risk.** [judgement]
- My own order of work. For each risk it asks what breaks, who notices and how, and what somebody would do. It keeps the list from filling up with what is easy to measure, and it catches the case where the cut removed the one metric that mattered.

**R9. Do not add what something else already shows.** [source for alerts, judgement for metrics]
- For alerts, Rob Ewaschuk, [My Philosophy on Alerting](https://docs.google.com/document/d/199PqyG3UsyXlwieHaqbGiWVa8eMWi8zzAn0YfcApr8Q/edit): "Once you catch the symptom and the cause, you have redundant alerts".
- For metrics this is my judgement, and it goes against the Prometheus advice. [Instrumentation](https://prometheus.io/docs/practices/instrumentation/) says "Every time there is a failure, a counter should be incremented", even though the error "may also bubble up to a more general error counter".
- Judgement, for an outside call (R5 against R9): if its failure shows nowhere else, add the metric. If it already comes out as a counted failed request, add one only when somebody would act differently on knowing it was this dependency, and no shared client metric tells them.

**R10. The Go client's default registry already gives runtime and process metrics.** [source]
- [client_golang docs](https://pkg.go.dev/github.com/prometheus/client_golang/prometheus): "Also note that the DefaultRegisterer comes registered with a Collector for Go runtime metrics (via NewGoCollector) and a Collector for process metrics (via NewProcessCollector). With a custom registry, you are in control and decide yourself about the Collectors to register."

**R11. Use a metric for "how often" and "how many", and a log line for "which one" and "why".** [source + judgement]
- SRE Workbook, [Monitoring](https://sre.google/workbook/monitoring/): "Our alerts and dashboards typically use metrics." and "We tend to use logs to find the root cause of an issue, as the information we need is often not available as a metric."
- Brian Brazil, [Existential issues with metrics](https://www.robustperception.io/existential-issues-with-metrics/): "In general a metrics-based monitoring system is not suitable for anything that cares about individual increments, you would want an event-logging system like the ELK stack for that."
- Alerting from log lines is possible. [Loki alerting](https://grafana.com/docs/loki/latest/alert/) suggests it for code you do not control, for single events ("Sometimes you want to know whether any instance of something has occurred.") and for values with too many labels.
- Judgement: if you can change the code and somebody must be told, use a metric, as the Workbook does. If the line only helps to explain, the log is enough. The skill writes a rule on log lines only where the project already has such rules, because otherwise nothing is set up to run them.

**R36. If something can be lost for good, keep a metric for it, even if a log line exists and even if the PR did not change that part.** [source + judgement]
- Prometheus, [Instrumentation](https://prometheus.io/docs/practices/instrumentation/): "Every time there is a failure, a counter should be incremented".
- Prometheus, [Alerting](https://prometheus.io/docs/practices/alerting/): "if some failures are not user-visible, but are otherwise severe enough to require human involvement (for example, you are losing a lot of money), add pages to be sent on those."
- Judgement: R11 and R1 would drop most failure counters. This is the exception, because a loss cannot be repaired once somebody finds the log line. Limiting it to the path the PR touches, and not counting what is left out on purpose, is my choice too.
- Added on 23 Dec 2026, after the blind comparison: the skill had dropped a counter for plays that a music server throws away, because a log line existed and the PR did not change that part. The reviewer called it an important miss.

## C. Shaping a metric

**R12. Type: something that only goes up is a counter; something that can go down is a gauge.** [source]
- Prometheus, [Instrumentation](https://prometheus.io/docs/practices/instrumentation/): "if the value can go down, it is a gauge."

**R13. Export the time something happened, not the time since.** [source]
- Prometheus, [Instrumentation](https://prometheus.io/docs/practices/instrumentation/): "export the Unix timestamp at which it happened - not the time since it happened."

**R14. Count attempts as well as failures, so a ratio can be made.** [source]
- Prometheus, [Instrumentation](https://prometheus.io/docs/practices/instrumentation/): "When reporting failures, you should generally have some other metric representing the total number of attempts."
- One counter with a result label does both. Prometheus, [Instrumentation](https://prometheus.io/docs/practices/instrumentation/): "rather than http_responses_500_total and http_responses_403_total, create a single metric called http_responses_total with a code label". Brian Brazil, [Existential issues with metrics](https://www.robustperception.io/existential-issues-with-metrics/), prefers two metrics: "it's recommended to have a failure and total metric instead". The skill follows the project's own style where it has one.

**R15. How long requests take goes in a histogram, not an average. How long one run of a scheduled job took can be a gauge. Use the histogram kind the project already uses.** [source + judgement]
- SRE Book, [Monitoring Distributed Systems](https://sre.google/sre-book/monitoring-distributed-systems/): "The simplest way to differentiate between a slow average and a very slow \"tail\" of requests is to collect request counts bucketed by latencies".
- Prometheus, [Instrumentation](https://prometheus.io/docs/practices/instrumentation/), on when "it is okay to export a duration as a gauge": it names metric collectors and "batch job durations".
- Prometheus, [Histograms and summaries](https://prometheus.io/docs/practices/histograms/): "If you can, use native histograms and prefer them over both classic histograms and summaries."
- Judgement: native histograms need server settings I cannot see, so matching the project comes first.

**R16. Labels come from a small fixed set. Start with none. Never an ID, address, URL or error text.** [source + judgement]
- Prometheus, [Instrumentation](https://prometheus.io/docs/practices/instrumentation/): "try to keep the cardinality of your metrics below 10, and for metrics that exceed that, aim to limit them to a handful across your whole system." and "If you are unsure, start with no labels and add more labels over time as concrete use cases arise."
- Prometheus, [Naming](https://prometheus.io/docs/practices/naming/): "Do not use labels to store dimensions with high cardinality (many different label values), such as user IDs, email addresses, or other unbounded sets of values."
- Cardinality means all combinations of label values together, not the values of one label. Prometheus, [Naming](https://prometheus.io/docs/practices/naming/): "every unique combination of key-value label pairs represents a new time series".
- Judgement: raw URLs and error text are my examples of "unbounded", and asking for a reason when a metric goes over is how the skill applies the exception.

**R17. Name: the project's prefix, base units, unit at the end, `_total` for counters.** [source]
- Prometheus, [Naming](https://prometheus.io/docs/practices/naming/): "SHOULD have a (single-word) application prefix relevant to the domain the metric belongs to", "an accumulating count has total as a suffix, in addition to the unit if applicable", "SHOULD use base units (e.g. seconds, bytes, meters - not milliseconds, megabytes, kilometers)" and "SHOULD have a suffix describing the unit, in plural form."

**R18. Set known label values to zero at start.** [source]
- Prometheus, [Instrumentation](https://prometheus.io/docs/practices/instrumentation/): "export a default value such as 0 for any time series you know may exist in advance."
- Why it matters, from [Existential issues with metrics](https://www.robustperception.io/existential-issues-with-metrics/): "So a 100% failure ratio would cause an alert on a high level of failures to never fire!"

**R19. Follow the project's own way of defining and registering metrics, its place and format for alert rules, and its way of getting out the numbers of programs that exit.** [judgement]
- Prometheus advises defining a metric in the file that uses it ([Instrumentation](https://prometheus.io/docs/practices/instrumentation/)). Where a project does it another way, the project wins: a reviewer should see one style.

**R34. A program that runs and exits may be gone before it is scraped, so its final result has to be pushed to a Pushgateway, or written for the node exporter's textfile collector if the job belongs to one machine.** [source]
- Prometheus, [Instrumentation](https://prometheus.io/docs/practices/instrumentation/): "Batch jobs are distinguished by the fact that they do not run continuously, which makes scraping them difficult."
- Prometheus, [When to use the Pushgateway](https://prometheus.io/docs/practices/pushing/): "Usually, the only valid use case for the Pushgateway is for capturing the outcome of a service-level batch job." and "For batch jobs that are related to a machine (such as automatic security update cronjobs or configuration management client runs), expose the resulting metrics using the Node Exporter's textfile collector instead of the Pushgateway."

## D. Deciding on an alert

**R20. Every alert needs something a person would do. Waking somebody up also needs it to be urgent. If nobody would do anything, there is no alert.** [source]
- Rob Ewaschuk, [My Philosophy on Alerting](https://docs.google.com/document/d/199PqyG3UsyXlwieHaqbGiWVa8eMWi8zzAn0YfcApr8Q/edit): "Pages should be urgent, important, actionable, and real." The same text has a place for less urgent ones, "alerts that need attention soon, but not right now".
- [The Zen of Prometheus](https://prometheus.io/docs/practices/the_zen/): "Not every alert needs to page someone."

**R21. Alert on what goes wrong for users, as high up as possible. Reasons to alert lower down: a serious failure that users do not see, a limit that gives no sign until it is too late, or a known cause that gets lost in the noise higher up.** [source]
- Prometheus, [Alerting](https://prometheus.io/docs/practices/alerting/): "If there are errors further down the stack that will cause such a failure, there is no need to page on them separately. However, if some failures are not user-visible, but are otherwise severe enough to require human involvement (for example, you are losing a lot of money), add pages to be sent on those."
- A rarely used path can hide inside a busy one. Prometheus, [Alerting](https://prometheus.io/docs/practices/alerting/): "You may need alerts for different types of request if they have different characteristics, or problems in a low-traffic type of request would be drowned out by high-traffic requests."
- Rob Ewaschuk, [My Philosophy on Alerting](https://docs.google.com/document/d/199PqyG3UsyXlwieHaqbGiWVa8eMWi8zzAn0YfcApr8Q/edit): "There's (often) no symptoms to \"almost\" running out of quota or memory or disk I/O, etc., so you want rules to know you're walking towards a cliff." and "You have a known cause that actually sits below the noise in your symptoms."

**R22. Alert on a share of failures, not a count. With little traffic one failure can look like a disaster, so use a longer window or ask for a minimum number of events. The exception is a rare event that is serious every time: there a count is right.** [source + judgement]
- SRE Workbook, [Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/): "if a system receives 10 requests per hour, then a single failed request results in an hourly error rate of 10%." Its remedies include "increasing the time window".
- For the exception, SRE Workbook, [Monitoring](https://sre.google/workbook/monitoring/): "you can increment a counter metric when a particular event happens, and configure an alert based on that metric’s value".
- Judgement: the minimum number of events is my addition, and it must be low enough that a total failure still fires.
- Judgement: where the code retries, count work that never got through, not tries. A test run showed why: after two failed tries and a success, an alert on the share of failed tries kept firing although the message had arrived. Without retries the share stays, because an alert on no success at all hides a partial failure. The skill has to say below how much traffic the alert stays silent, and to test these cases.

**R23. If the service has an SLO, alert on how fast its error budget is used up.** [source]
- SRE Workbook, [Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/): "In most cases, we believe that the multiwindow, multi-burn-rate alerting technique is the most appropriate approach to defending your application’s SLOs."

**R24. For a scheduled job, alert when it has not succeeded for too long, not on one failed run. Allow at least two full runs.** [source]
- Prometheus, [Alerting](https://prometheus.io/docs/practices/alerting/): "This should generally be at least enough time for 2 full runs of the batch job." and "a single failure should not require human intervention."

**R25. A "last success" time kept in the program's memory starts at zero after a restart, so the rule must not fire then, and must still notice a job that never succeeds.** [judgement]
- A trap that follows from R13 and R24. None of the pages I read spells it out.
- One way out: count from the start of the process until the first success. If the program restarts more often than the job runs, that never fires, so take the time from stored data instead.

**R26. Wait a little before firing, usually at least 5 minutes, except in burn-rate alerts, where the window does that work.** [source]
- [The Zen of Prometheus](https://prometheus.io/docs/practices/the_zen/): "As a rule of thumb, use at least 5 minutes unless you have a specific reason to do otherwise."
- SRE Workbook, [Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/): "we do not recommend using durations as part of your SLO-based alerting criteria."

**R27. Say in the alert what is wrong and what to do first, and set the severity by how fast somebody must act.** [source]
- SRE Workbook, [Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/): "adjust the alert to give appropriate priority based on how quickly you have to respond".
- Yang and others, [Anti-patterns of Alerts](https://arxiv.org/pdf/2204.09670) (Huawei Cloud, 4 million alerts, 18 engineers surveyed) name "Unclear Name or Description" and "Misleading Severity" as anti-patterns; all 18 agreed that the first one hurts.
- SRE Workbook, [Data Processing Pipelines](https://sre.google/workbook/data-processing/): "Each alert condition in your system should have a corresponding playbook entry that describes the steps to recovery."

**R28. Mark a threshold as a guess when it was not worked out from real traffic or an SLO.** [judgement]
- You asked for this. Related: in the Microsoft study, 18.57% of the repairs to alert logic changed a threshold ([Detection Is Better Than Cure](https://jonathanmace.github.io/papers/ganatra2023detection.pdf)).

**R29. Test it: the metric changes when its code path runs, and the alert fires when it should and stays quiet when it should not.** [source]
- SRE Workbook, [Monitoring](https://sre.google/workbook/monitoring/): "Check that the exported metric variables change in value under certain conditions as expected." and "Make sure that rule evaluation produces expected results, and that specific conditions produce the expected alerts."
- With Prometheus this means `promtool check rules` for the syntax and `promtool test rules` for the behaviour ([promtool](https://prometheus.io/docs/prometheus/latest/command-line/promtool/)).

**R30. For a queue or background worker, alert on how long work waits or how old the oldest item is, not on how long the queue is. The exception is a queue with a fixed size that drops or blocks when full: there, watch the drops or how full it is (R6).** [source + judgement]
- Prometheus, [Alerting](https://prometheus.io/docs/practices/alerting/): "For offline processing systems, the key metric is how long data takes to get through the system, so page if that gets high enough to cause user impact."
- SRE Workbook, [Data Processing Pipelines](https://sre.google/workbook/data-processing/): "The oldest data is no older than Y [seconds, days, minutes]."
- Judgement: preferring age over length, and the exception. A length says little without the speed at which the queue empties.

**R31. If the process is gone, its metrics are gone too, and a rule on them stays silent. For a new service or worker, check that something already alerts on it being down.** [source + judgement]
- Prometheus, [When to use the Pushgateway](https://prometheus.io/docs/practices/pushing/): "when an instance disappears (intentional or not), its metrics will automatically disappear along with it."
- [The Zen of Prometheus](https://prometheus.io/docs/practices/the_zen/): "Always have an alert, at least, on presence and healthiness of your targets."
- Judgement: that the rule then stays silent, and when to check for it.

## Where the sources disagree, and what I chose

| Question | One side | Other side | Choice |
|---|---|---|---|
| How many metrics? | [The Zen of Prometheus](https://prometheus.io/docs/practices/the_zen/): "Instrument first, ask questions later" | [SRE Workbook](https://sre.google/workbook/monitoring/): "Each exposed metric should serve a purpose." | The Workbook, because of your goal (R1). |
| A counter for every log line? | [Prometheus](https://prometheus.io/docs/practices/instrumentation/): "for every line of logging code you should also have a counter that is incremented" | R1 and R11 | No. Only where the rate would change what somebody does, or where something is lost for good (R36). |
| Rate, errors and duration on everything? | [RED method](https://grafana.com/blog/the-red-method-how-to-instrument-your-services/): "You model this for every single service in your architecture" | R9: do not repeat what is already shown | RED is the list of questions, not a list to add. Often the server's own middleware already has it. |
| Metrics for each dependency? | [SRE Workbook](https://sre.google/workbook/monitoring/): "you should also monitor responses coming from direct dependencies" | R9: do not repeat what is already shown | Yes if its failure shows nowhere else. Otherwise only if it changes what somebody does. My judgement. |
| A rare single event | [SRE Workbook](https://sre.google/workbook/monitoring/): "you can increment a counter metric when a particular event happens, and configure an alert based on that metric’s value" | [Brazil](https://www.robustperception.io/existential-issues-with-metrics/): metrics do not suit "anything that cares about individual increments" | A counter if somebody must be told; the log line if it only helps to explain. |
| Waiting (`for:`) before an alert | [Zen](https://prometheus.io/docs/practices/the_zen/): at least 5 minutes | [SRE Workbook](https://sre.google/workbook/alerting-on-slos/): not in SLO alerts | Both, for different alerts (R26). |

## What has been measured

- **Missing monitors.** Microsoft, [Detection Is Better Than Cure](https://jonathanmace.github.io/papers/ganatra2023detection.pdf) (ESEC/FSE 2023, 579 repair items studied): 40.41% of the causes of missed detection were a missing monitor or alert on data that already existed; 18.13% were a missing or wrong signal. "A significant 27.25% of incidents associated with miss detection led to outages."
- **Ignored monitors.** Same study: monitors from more than 60% of services gave useful alerts, but "there exists a few services for which more than half of their monitors need to be modified or depreciated."
- **What teams monitor.** Microsoft, [Intelligent Monitoring Framework](https://arxiv.org/pdf/2403.07927) (monitors of 791 services): success rate is "the most commonly used measurement type across monitors."
- **Unused metrics.** Grafana Labs, [Adaptive Metrics](https://grafana.com/blog/adaptive-metrics-grafana-cloud-announcement/): tests "in more than 150 customer environments" show users "can reduce time series volume by 20%-50% by aggregating unused and partially used metrics". This is a vendor selling that feature, and it counts time series, not metrics.
- **Limits.** The studies come from very large companies. Yours may differ.

## What I read

- **In full (the downloaded text itself):** Ewaschuk; Prometheus pages on instrumentation, naming, alerting and recording rules, The Zen of Prometheus and When to use the Pushgateway; SRE Workbook, Alerting on SLOs; both Robust Perception posts; the RED post; the Huawei paper (without its reference list); the `observability-and-instrumentation` skill by Addy Osmani (MIT).
- **In part:** SRE Book, Monitoring Distributed Systems (all but the last lines) and Practical Alerting; SRE Workbook, Monitoring (all but the end), Data Processing Pipelines and Implementing SLOs; Prometheus histograms and metric types; USE method; Loki alerting; client_golang docs; both Microsoft papers; the OSDI paper; both Grafana Labs posts.
- **Only from a summary or not opened (paid books), and used for no rule:** Observability Engineering; Prometheus: Up & Running; Practical Monitoring (I read an [interview with its author](https://www.infoq.com/articles/practical-monitoring-mike-julian) in part); Implementing Service Level Objectives. The publisher's pages refused to load here.
- **Not read:** the skills in github.com/grafana/skills, beyond their file names.

## What I took from the existing skill

From `observability-and-instrumentation`: begin with the questions somebody on call will ask, and trigger the failure to see the metric move. Not taken: rate, errors and duration on every endpoint and dependency as a fixed checklist, and everything about traces, log format and runbook files.
