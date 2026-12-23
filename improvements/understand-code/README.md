# /understand-code

**The problem:** AI makes writing code fast, so understanding it has become the slow part. A big pull request is hard to follow file by file.

**What it does:** explains how a pull request, a branch, an area of a codebase or a whole project works. A small change is explained in the chat. For anything larger it makes one HTML page that works offline, takes about 7 to 10 minutes to read, and has the real code beside the steps.

## How to use it

In Claude Code, inside a repository, type one of these:

```
/understand-code PR 123
/understand-code how login works
/understand-code this project
```

It never starts by itself. Making and checking a page takes about 15 minutes. The page goes to `~/code-pages/`.

| You want | Use |
| --- | --- |
| To understand a pull request, an area or a whole project | `/understand-code` |
| The gist in five minutes | Ask Claude to explain it. That was as good in our test |
| To find bugs | A code review. This is not one |
| A page sooner, with more mistakes | Add "quick page, no check" |

It needs Python 3.9 or later and Git. For pull requests on GitHub it also needs `gh`, logged in.

## What is on a page

1. **Overview:** why the code exists, what it does, the main idea and the most important weak spot.
2. **Groups:** the files sorted by purpose, and which ones to read closely or skip.
3. **How the parts connect:** a map, with what passes between the parts.
4. **Why it is built this way:** each reason is marked as written down or guessed.
5. **What could break:** the most serious risk first, with the lines that cause it.
6. **Step by step:** one real example, and often a second one that goes wrong. The code of the chosen step stands beside it.

A change with two purposes gets one chapter for each. The contents stay in view at the side, or at the top in a narrow window.

## Why it is the way it is

[PRINCIPLES.md](PRINCIPLES.md) has the studies behind each choice, and their limits. No study tested a page like this with experienced developers.

- **A page, not an app:** a page opens anywhere, needs no server and nothing to update. We found no evidence that an app teaches better.
- **No tabs:** we built four layouts and did the same 12 tasks in each. Tabs by kind of content needed the most clicks and scrolling. Tabs by purpose needed as few as one page, but hid the overview of the risks.
- **Reasons and risks before the steps:** readers who stop early miss what comes last, and the steps are the longest part.

- **Reasons are marked as written down or guessed:** the reason behind code was the [most common kind of hard question](https://people.cs.gmu.edu/~tlatoza/papers/plateau2010.pdf) for 179 developers.
- **One example with real values:** people who [saw what a program did when it ran](https://azaidman.github.io/publications/cornelissenTSE2010.pdf) answered 43% more correctly.
- **A script copies the code from Git:** so the code shown is always the real code. The script also refuses to build when a line, a quote or a changed file does not add up.
- **A second agent tries to prove the page wrong:** every first version had wrong sentences that its writer had missed.
- **No quizzes:** a preference. Studies of memory support testing yourself.

## What the tests showed

On 2026-12-24, agents read an explanation and answered 18 questions about it. The questions came from the code alone, and the graders did not see which text an answer came from. The subjects were one pull request and one whole project.

| Correct answers | First version | This version | Plain explanation by Claude |
| --- | --- | --- | --- |
| Read to the end: about 15 minutes with the code, 5 for the plain one | 79% | **88%** | 68% |
| Stopped after 5 minutes, steps before reasons and risks | 58% | 60% | **69%** |
| Stopped after 5 minutes, order as it is now, new questions | 51% | 63% | 64% |

- **The first try failed.** It had to beat the first version by 10 points after five minutes, and got 3. So the order was changed, and tested again with new questions. Then it was 12 points better. The first line of the table is from before that change.
- **After five minutes it is no better than a plain explanation.** It pays off when you read on. The plain explanation ends there.
- **It is uneven.** In the last test it was best on the whole project (73%) and worst on the pull request (54%). With so few questions, these differences can be chance.
- **Wrong or misleading statements:** 4 of 305 on these pages, 7 of 324 in the first version, 4 of 167 in the plain explanation. Open the linked code before you rely on a sentence.
- **The check by a second agent is worth it:** on one new page it found 9 wrong or misleading sentences out of about 128.
- **Not tried:** whether a person learns from a page, Firefox, Safari, a real Mac, and paper.

## Changing it

Edit the files in `skill/` here, then run `./install understand-code`. `skill/SKILL.md` holds the instructions, `skill/scripts/page.py` the checks and the limits for the reading time.

## Checking it

```sh
./install check understand-code
```

Then type `/understand-code` with a pull request of a few hundred lines. You should get the path of a page, its most important weak spot, and whether a second agent checked it. For a small one, the explanation comes in the chat.
