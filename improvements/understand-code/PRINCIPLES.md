# Principles for a page that teaches code

The reader is an experienced developer who does not know this code. After about 15 minutes they should be able to explain it without looking.

**No study we found tests exactly that.** The studies measure students, defects found, or time taken. Applying them to this page is our inference. Each principle says who was studied.

How to read the strength labels:

- **Strong:** many studies agree.
- **Moderate:** a good study or two, or many studies from another field.
- **Weak:** small, old or indirect.

"Abstract" means only the abstract was read.

---

## 1. Give the reason, and say where it came from

- **Evidence.** In a survey of 179 professional developers at Microsoft, rationale was the largest of 21 categories of hard-to-answer questions, with 42 of 371 questions ([LaToza and Myers, 2010a](https://people.cs.gmu.edu/~tlatoza/papers/plateau2010.pdf)). Missing rationale was also the most common reason for confusion in code review ([Ebert et al., 2019](https://felipeebert.github.io/publication/ebert-saner-2019/ebert-saner-2019.pdf)).
- **Limits.** Both studies show that developers miss the reason. Neither tests whether being given it improves understanding.
- **Strength:** moderate. Studied on professionals and code.
- **For the page.** Each design choice gets its reason, the obvious alternative and what that alternative would cost. The reason is marked "stated", with its source, or "our guess".
- **Broken if** a main design choice has no reason, or a guess is not marked as a guess.

## 2. Bring scattered code together, grouped by purpose

- **Evidence.** Letovsky and Soloway argue that readers are less likely to recognise a plan when its lines are spread out, because they draw plausible conclusions from one place. Their evidence is six people thinking aloud ([1986](https://www.cs.kent.edu/~jmaletic/cs69995-PC/papers/letovsky-1986-software.pdf)). From interviews, a survey and review logs, Baum et al. conclude that the best reading order is "mainly an optimal grouping of the change parts by relatedness" ([2017](https://tobiasbaum.github.io/rp/optimalordering.pdf)).
- **Against.** Splitting a change into separate parts did not improve understanding of its reason in an experiment with 28 people ([di Biase et al., 2019](https://arxiv.org/pdf/1805.10978)). Both groups already answered well, so it may have had little room to help. We do not expect grouping alone to teach why. In a later experiment by Baum et al. with 50 people, mostly professionals, there was "a tendency" that the order of the changes influences how efficient a review is, but they "cannot conclude this reliably" ([2018](https://zenodo.org/records/2001923/files/article.pdf), abstract).
- **Our own test.** Agents who read a page with grouped and explained code named the purposes of two pull requests hardly better than agents with the plain diff (92% against 88%). They knew more about what could break (100% against 71%). That is not a test with people.
- **Strength:** weak to moderate. Studied on code, but as a small observation and as preferences. The experiments found no reliable gain.
- **For the page.** Pieces that only make sense together are shown together, with the rule that joins them. Sections are named after a purpose, never after a file. The changed lines are grouped, not the files, so one file can be split over several groups. A script checks that each changed line is in exactly one of them.
- **Broken if** sections follow files or folders, two pieces that depend on each other are never linked, or a changed line is missing and the page does not say so.

## 3. Follow one real example, with its actual values

- **Evidence.** People with a tool that showed what a program did when it ran were 43% more correct and 22% faster ([Cornelissen et al., 2011](https://azaidman.github.io/publications/cornelissenTSE2010.pdf)). Worked examples also help in mathematics, with a medium effect of g = 0.48 ([Barbieri et al., 2023](https://eric.ed.gov/?id=EJ1364058), abstract).
- **Against.** How a trace is shown matters. The same tool gave clearly worse answers than a newer one in two student experiments ([Fittkau et al., 2015](http://web.archive.org/web/2022id_/https://oceanrep.geomar.de/id/eprint/28324/1/Comparing_Trace_Visualizations_ICPC2015_preprint.pdf)). In both studies the authors tested their own tool.
- **Strength:** moderate. The first study had 34 people, six of them from industry, and they could use the tool while answering.
- **For the page.** One concrete input travels through the code. Every step shows the value before and after, and whether it was seen in a run or worked out by reading.
- **Broken if** the steps talk about "the data" or "the request" without a concrete value.

## 4. Show two cases side by side

- **Evidence.** Comparing cases beats studying them one at a time, d = 0.37, and more so when the lesson is stated after the comparison ([Alfieri et al., 2013](https://eric.ed.gov/?id=EJ1000186), abstract, and full text for the number). Students who compared two algorithms side by side improved in procedural knowledge and flexibility ([Patitsas et al., 2013](https://cs.mcgill.ca/~patitsas/publications/compare_contrast.pdf)). In 24 experiments on algorithm pictures, how students used the picture mattered more than what it showed ([Hundhausen et al., 2002](https://faculty.cc.gatech.edu/~stasko/papers/jvlc02.pdf)).
- **Against.** Patitsas found no difference in conceptual knowledge. In mathematics, correct examples alone worked better than correct and incorrect ones together (Barbieri et al., above). Alfieri found that looking only for similarities taught more than looking for similarities and differences. And "use" in Hundhausen meant real work, such as making your own input. Switching between two cases is a weak form of it.
- **Strength:** moderate for comparing cases in general, weak for this use. We keep a case that goes wrong because the goal includes explaining what could break, not because the studies favour it.
- **For the page.** The main case is told completely first. Then a second case shows the old behaviour or a failure, from the step where the two part ways. Both outcomes are shown together, and the lesson follows.
- **Broken if** the reader sees only the case where everything works, or the second case starts before the first is complete.

## 5. Let the reader tell it back, then compare

- **Evidence.** Being prompted to explain material to yourself helps, g = 0.55 over 69 effects. The gain is smaller, g = 0.35, when learners are also given an explanation, as they are here ([Bisra et al., 2018](https://gwern.net/doc/psychology/spaced-repetition/2018-bisra.pdf)). Recalling without the text beats rereading, and works better when the original is shown again afterwards ([Rowland, 2014](https://courseware.epfl.ch/assets/courseware/v1/fdde2f0aa590bf3b1324077a6bf1540c/asset-v1%3AEPFL%2BDEMO%2B2020%2Btype%40asset%2Bblock/Rowland2014-meta-analysis.pdf)).
- **Against.** Recall without seeing the original again gave no reliable gain when people remembered half or less (same source). Adding explanation prompts to worked examples "may not be a fruitful design modification" (Barbieri et al., above).
- **Strength:** strong for students and memory. Weak for this use.
- **For the page.** The page ends with an invitation to tell Claude in your own words how it works. Claude compares it with the code and names the one most important thing that is missing. No questions, no choices, no score.
- **A preference, not a finding.** The owner of this project does not want quizzes. The research does not speak against them: the recall studies are mostly studies of tests.
- **Broken if** there is a question with a right answer, or if a prompt interrupts every step.

## 6. Start with a short overview, then small steps the reader controls

- **Evidence.** Ten experienced reviewers usually built context first and inspected code second ([Gonçalves et al., 2025](https://arxiv.org/pdf/2503.21455)). Splitting material into self-paced segments has small to medium effects, and people who already know more remember more from it ([Rey et al., 2019](https://eric.ed.gov/?id=EJ1217373), abstract).
- **Against.** Segments also take longer (Rey et al.). The review study describes what reviewers do, not what helps them.
- **Strength:** moderate.
- **For the page.** The first screen says what the code does, the main idea and how long the page takes. The code beside the steps moves one step at a time, forwards and backwards.
- **Broken if** the first screen does not state the main idea, or the reading time is far above 15 minutes.

## 7. Put words next to the code they describe

- **Evidence.** Placing words beside the thing they explain gave g = 0.63 over 58 comparisons ([Schroeder and Cenkci, 2018](https://eric.ed.gov/?id=EJ1186641), abstract).
- **Strength:** strong for lessons with text and pictures. Not tested on code pages.
- **For the page.** The explanation and the real lines are on screen together. The lines in question are marked. In the part with all the code, a note stands directly above its lines, and the whole file opens on the same page.
- **Broken if** the reader has to scroll or open something else to see the lines being explained, or needs an editor beside the page.

## 8. Draw only what is in the code

- **Evidence.** Design diagrams that show the implementation improved understanding of source code. Diagrams that only show the problem area could reduce it and take longer ([Scanniello et al., 2018](https://link.springer.com/article/10.1007/s10664-017-9591-4), abstract, 12 experiments). Adding graphics to a text helps readers in general, g = 0.39, or 0.28 after correcting for publication bias ([Guo et al., 2020](https://files.eric.ed.gov/fulltext/EJ1248499.pdf)).
- **Not a reason.** We do not rely on "visual learners". A review found no adequate evidence for matching teaching to a learning style ([Pashler et al., 2008](https://pubmed.ncbi.nlm.nih.gov/26162104/), abstract).
- **Limits.** The code in the diagram experiments had its comments removed, which may make diagrams look more useful than they are.
- **Strength:** moderate. Students and professionals, on code.
- **For the page.** One map. Every box is a named piece of code and every arrow says what passes along it.
- **Broken if** a box or arrow cannot be matched to code, or a picture is only decoration.

## 9. Say early, and exactly, what could break

- **Evidence.** More than 60% of 460 surveyed Microsoft developers found "What are the implications of this change?" at least somewhat hard to answer ([LaToza and Myers, 2010b](https://memphis-cs.github.io/comp-7085-8085-2012-fall/papers/LaToza2010ICSE.pdf)). For one of two defects tested, reviewers had 64% lower odds of finding it when its file came last ([Fregnan et al., 2022](https://arxiv.org/pdf/2208.04259)).
- **Against.** The other defect showed no such effect (same source). Reviewers given an AI review looked mainly where it pointed ([Tufano et al., 2024](https://arxiv.org/pdf/2411.11401)), so a list of risks can also narrow attention.
- **Limits.** This survey and the one in principle 1 come from one research project at one company, so they are not independent.
- **Strength:** moderate. Professionals and code, but it measured finding defects, not understanding.
- **For the page.** The first screen names the most important weak spot. Each risk says what triggers it, what then happens, and which lines cause it. The page also says what was not checked.
- **Broken if** a risk is generic ("may cause errors"), or the most serious one appears only near the end.

## 10. Make every claim easy to check, and skip what the reader knows

- **Evidence.** When programmers judged whether AI-written checks were correct, AI explanations gave no overall benefit, and vague ones raised their confidence ([Kaufman et al., 2026](https://arxiv.org/pdf/2607.08885)). People overrate how well they understand how things work, most of all when they can see the parts ([Rozenblit and Keil, 2002](https://pubmed.ncbi.nlm.nih.gov/21442007/), abstract). People who already know the subject learn less when they get extra help, d = -0.43. Beginners learn more, d = 0.51 ([Tetzlaff et al., 2025](https://d-nb.info/1398457086/34)).
- **Strength:** strong for prior knowledge, though mostly on students. Moderate for overconfidence and for AI explanations.
- **For the page.** Claims carry a file and line, and the code shown is copied from the repository by a script, never typed. General programming terms are not explained. Terms from this project are.
- **Broken if** a claim has no lines behind it, or the page explains what a loop or a middleware is.

## 11. One page without tabs, with the contents always in view

- **Evidence.** We found no experiment that compares tabs with one page for explaining code. GOV.UK says not to use tabs when people [read everything in order or compare parts](https://design-system.service.gov.uk/components/tabs/). Long technical texts with a permanent overview beside them led to better essays than plain scrolling ([a study with 20 people, 2002](https://di.ku.dk/forskning/Publikationer/tekniske_rapporter/tekniske-rapporter-2002/02-05.pdf)). When study information was partly hidden behind links, people recalled less about one of four topics two months later ([a trial with 2,437 people](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC10759501/fullTextXML)).
- **Against.** Scrolling a long text gave worse understanding than one screen per section, mainly for readers with low working memory ([two experiments with 40 and 37 students](https://quartz-digitalbrain.pages.dev/To-scroll-or-not-to-scroll.pdf)). So every step, risk and choice is short and complete in itself. In the study with the overview, looking up single facts took about 20% longer.
- **Our own comparison.** Four layouts of the same page, measured on 12 tasks such as "find what risk 2 says". Tabs by kind of content needed the most clicks and scrolling. Tabs by purpose were as good as one page, but gave no overview of the risks. Three agents who judged pictures without knowing which layout was ours all chose the one we use. That is not a test with people.
- **Strength:** weak to moderate. Mostly other kinds of text.
- **For the page.** The contents stand at the side, name every risk and mark where the reader is. A change with two purposes gets a chapter for each. Only code and file lists are folded or out of view, and the browser's page search still finds the code.
- **Broken if** a risk or a reason is hidden behind a click, or the reader cannot see where they are.
