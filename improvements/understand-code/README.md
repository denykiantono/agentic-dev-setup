# /understand-code

**The problem:** AI makes writing code fast, so understanding it has become the slow part. A big pull request is hard to follow file by file.

**What it does:** makes one HTML page that teaches how a pull request, a branch, a merge or an area of a codebase works. It takes at most 15 minutes to read and works offline.

## How to use it

In Claude Code, inside a repository, type one of these:

```
/understand-code PR 123
/understand-code how login works
```

It never starts by itself. Making and checking a page takes about 15 minutes. The page goes to `~/code-pages/`.

| You want | Use |
| --- | --- |
| A quick grasp of a small change | Ask Claude to explain it. That is faster |
| To understand many connected parts, with the real code beside the explanation | `/understand-code` |
| To find bugs | A code review. This is not one |
| A page sooner, with more mistakes | Add "quick page, no check" |

It needs Python 3 and Git. For pull requests on GitHub it also needs `gh`, logged in.

## What is on a page

1. What the code does, the main idea and the most important weak spot.
2. A map of the parts, with what passes between them.
3. One real example, step by step, and a second case that goes wrong.
4. The reasons for the design, each marked as written down or guessed.
5. What could break, with the lines that cause it, and what was not explained.

## Why it is the way it is

[PRINCIPLES.md](PRINCIPLES.md) has the studies behind each choice, and their limits. No study tested a page like this with experienced developers.

- **Reasons are marked as written down or guessed:** the reason behind code was the [most common kind of hard question](https://people.cs.gmu.edu/~tlatoza/papers/plateau2010.pdf) for 179 developers.
- **One example with real values:** people who [saw what a program did when it ran](https://azaidman.github.io/publications/cornelissenTSE2010.pdf) answered 43% more correctly.
- **A script copies the code from Git:** so the code shown is always the real code. The script also refuses to build when a line, a quote or a changed file does not add up.
- **A second agent tries to prove the page wrong:** every first version had wrong sentences that its writer had missed.
- **No quizzes:** a preference. Studies of memory support testing yourself.

## What the tests showed

| Tested on 2026-12-22 | Result |
| --- | --- |
| Code shown against Git, five pages | All identical |
| 155 statements in the final check | 2 were wrong, and were corrected afterwards |
| Agents answering questions, page against a plain explanation | **The plain explanation won**, 45 to 43 of 48 points |
| The check by a second agent, started by the skill itself | **Not yet tried** |
| Whether a person learns from a page, Firefox, Safari, a real Mac | **Not yet tried** |

So open the linked code before you rely on a sentence.

## Changing it

Edit the files in `skill/` here, then run `./install understand-code`. `skill/SKILL.md` holds the instructions, `skill/scripts/page.py` the checks and the 15 minute limit.

## Checking it

```sh
./install check understand-code
```

Then type `/understand-code` with a small pull request. You should get the path of a page, its most important weak spot, and whether a second agent checked it.
