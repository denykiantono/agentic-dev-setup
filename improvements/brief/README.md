# /brief

**The problem:** a rough idea leaves out decisions, and the AI fills them in without saying so. You find out after the work is done.

**What it does:** turns the idea into a short brief that you approve before any work starts. It looks up what it can, asks up to four questions, and shows what it assumed.

## How to use it

In Claude Code, type:

```
/brief <your rough idea>
```

It never starts by itself. After you approve the brief, choose:

| Choice | What happens |
| --- | --- |
| **Stay** | Claude starts working with you, and stops where your opinion could change the direction |
| **Leave** | Claude saves the brief in `~/Documents/dev/briefs/`, tests what could stall the run, and gives you the command that starts it alone |

Use **Stay** for small jobs. **Leave** wrote a brief of about 700 words for a one-line feature.

Before you leave a run in a new folder, wait for the question about trusting that folder and accept it. Otherwise the run waits there.

## Why it is the way it is

- **You start it yourself:** models are [bad at noticing that a request is vague](https://arxiv.org/abs/2502.13069), and checking every prompt would get in the way.
- **A few questions, only ones you can answer:** [one study](https://arxiv.org/abs/2604.14624) got equal results with 41% fewer questions that way.
- **Goal, context, limits, done when:** the parts that [OpenAI's Codex guide](https://developers.openai.com/codex/learn/best-practices) recommends. [Claude's guide](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices) adds the reason behind a request.
- **Every "done when" needs proof:** [Claude Code's guide](https://code.claude.com/docs/en/best-practices) stresses this most. In [265 pull requests](https://arxiv.org/abs/2606.19644) it was also the best predictor of code being used, which shows a link, not a cause.
- **Short, without filler:** [accuracy drops](https://arxiv.org/abs/2505.13360) when many requirements are given together.
- **It says which limits are only words:** a prompt cannot guarantee that a rule is followed. A setting or a hook can.
- **Extras are only suggestions:** an earlier prompt slipped in things nobody had asked for.

The limit of four questions, the Stay or Leave choice and the two rounds of fixes are judgement, not research.

## Changing it

Edit `SKILL.md` here, then run `./install brief`. That puts it in `~/.claude/skills`, or in `skills` below the folder that the variable `CLAUDE_CONFIG_DIR` of your shell names. Step 2 matters most: it lists what you usually forget to mention.

## Checking it

```sh
./install check brief
```

Then try it in an empty folder with a vague idea and with a clear one. The vague one should get questions, the clear one a short brief straight away, and neither should change a file before you approve.

| Tested on 2026-12-22 | Result |
| --- | --- |
| Ubuntu 24.04, Claude Code 2.1.355, a tiny notes app | Questions, **Stay**, **Leave** and the `/goal` start all work |
| The question dialog, a large task, a real Mac | **Not yet tried** |
