# /understand-code

**The problem:** AI makes writing code fast, so understanding it has become the slow part. A big pull request is hard to follow file by file.

**What it does:** explains how a pull request, a branch, an area of a codebase or a whole project works. A small change is explained in the chat. For anything larger it makes one HTML page that works offline. The text takes about 7 to 10 minutes. After it comes all the changed code, sorted by purpose and explained, so you need no editor beside it.

## How to use it

In Claude Code, inside a repository, type one of these:

```
/understand-code PR 123
/understand-code how login works
/understand-code this project
```

It never starts by itself. You get a draft after 10 to 15 minutes, and the checked page after about 30. The page goes to `~/code-pages/`.

| You want | Use |
| --- | --- |
| To understand a pull request, an area or a whole project | `/understand-code` |
| The gist in five minutes | Ask Claude to explain it. That was as good in our test |
| To find bugs | A code review. This is not one |
| A page sooner, with more mistakes | Add "quick page, no check" |

It needs Python 3.9 or later and Git. For pull requests on GitHub it also needs `gh`, logged in.

## What is on a page

1. **Overview:** why the code exists, what it does, the main idea and the most important weak spot.
2. **Groups:** the changes sorted by purpose, which ones to read closely or skip, and how long the code of each takes.
3. **How the parts connect:** a map, with what passes between the parts.
4. **Why it is built this way:** each reason is marked as written down or guessed.
5. **What could break:** the most serious risk first, with the lines that cause it.
6. **Step by step:** one real example, and often a second one that goes wrong. The code of the chosen step stands beside it.
7. **All changes, group by group:** open a group and read its code in a sensible order. Explanations stand above the lines they belong to. "Show more lines" and "Whole file" give you the rest, without leaving the page.

A change with two purposes gets one chapter for each. The contents stay in view at the side, or at the top in a narrow window.

### The code on the page

- **One file can be in several groups.** A pull request often changes one central file for two reasons. Then each group shows only its own lines.
- **Nothing gets lost.** Every changed line is on the page once. What nobody explained stands under "Also changed, without explanations". If a file is too long, the page says how many lines it left out.
- **The page holds your code.** Changed files, and files it mentions, are in it as a whole. Share a page only with people who may see the repository.

## Why it is the way it is

[PRINCIPLES.md](PRINCIPLES.md) has the studies behind each choice, and their limits. No study tested a page like this with experienced developers.

- **A page, not an app:** a page opens anywhere, needs no server and nothing to update. We found no evidence that an app teaches better.
- **No tabs:** we built four layouts and did the same 12 tasks in each. Tabs by kind of content needed the most clicks and scrolling. Tabs by purpose needed as few as one page, but hid the overview of the risks.
- **Reasons and risks before the steps:** readers who stop early miss what comes last, and the steps are the longest part.

- **Reasons are marked as written down or guessed:** the reason behind code was the [most common kind of hard question](https://people.cs.gmu.edu/~tlatoza/papers/plateau2010.pdf) for 179 developers.
- **Changes are grouped, not files:** developers prefer to read [what belongs together](https://tobiasbaum.github.io/rp/optimalordering.pdf). No study we found shows that they also understand more that way.
- **One example with real values:** people who [saw what a program did when it ran](https://azaidman.github.io/publications/cornelissenTSE2010.pdf) answered 43% more correctly.
- **A script copies the code from Git:** so the code shown is always the real code. The script also refuses to build when a line, a quote or a changed file does not add up.
- **A second agent tries to prove the page wrong:** every first version had wrong sentences that its writer had missed.
- **No quizzes:** a preference. Studies of memory support testing yourself.

## What the tests showed

All tests were done on 2026-12-24 with agents as readers, not people. The questions came from the code alone, and the graders did not see which text an answer came from.

### Is the explained code worth it?

Nine agents read about two pull requests that were not used to build this: one in Go with 683 changed lines, one in TypeScript with 808. Each had 12 questions. "Diff" is what GitHub gives a reviewer: what people wrote, and the plain changes.

| Correct answers | Page without the code part | Page with it | Diff |
| --- | --- | --- | --- |
| Questions that need the code (16) | 60% | **96%** | 90% |
| Purposes, reasons, what could break (8) | 91% | **98%** | 81% |
| All | 70% | **97%** | 87% |

- **It met the marks that were set before the test:** at least 20 points above the page without code, and at least 5 above the diff.
- **The clearest gain over the diff is in what could break:** 100% against 71%.
- **Naming the purposes was hardly better than with the diff:** 92% against 88%, with one question for each pull request.
- **The gain came from the smaller model:** 95% against 81%. The larger one had 99% against 98%, so the plain diff was enough for it.
- **It is much more to read:** 12,000 and 18,000 words with the code, against 4,500 and 7,300 for the diff. The time was not limited.
- **Wrong or misleading statements:** 5 of 407 beside the code and 2 of 320 elsewhere, after a second agent had checked the pages and found 7.
- **Nothing gets lost:** in more than 200 real commits, the changed lines on the page were exactly those of `git diff`. Where a file is too long, the page says how many lines are missing.

### The page before it had the code part

Agents answered 18 questions on one pull request and 18 on one whole project.

| Correct answers | First version | Second version | Plain explanation by Claude |
| --- | --- | --- | --- |
| Read to the end: about 15 minutes with the code beside the steps, 5 for the plain one | 79% | **88%** | 68% |
| Stopped after 5 minutes, steps before reasons and risks | 58% | 60% | **69%** |
| Stopped after 5 minutes, order as it is now, new questions | 51% | 63% | 64% |

- **After five minutes it is no better than a plain explanation.** It pays off when you read on.
- **The order was changed because the first try failed:** it was only 3 points better than the first version after five minutes, and had to be 10. With the new order it was 12.
- **On the pull request alone it was not better than the first version:** 88% against 89% when read to the end. The gain was on the whole project.

### Not tried

Whether a person learns from a page, Firefox, Safari, a real Mac, and paper. With so few pull requests, differences of a few points can be chance.

## Changing it

Edit the files in `skill/` here, then run `./install understand-code`. That puts them in `~/.claude/skills`, or in `skills` below the folder that the variable `CLAUDE_CONFIG_DIR` of your shell names. `skill/SKILL.md` holds the instructions, `skill/scripts/page.py` the checks and the limits for the reading time.

## Checking it

```sh
./install check understand-code
```

Then type `/understand-code` with a pull request of a few hundred lines. You should get the path of a page, its most important weak spot, and whether a second agent checked it. For a small one, the explanation comes in the chat.
