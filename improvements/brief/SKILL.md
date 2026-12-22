---
name: brief
description: Turns a rough idea into a clear, approved brief by looking things up first and asking a few questions. For work you will sit with or leave unattended.
argument-hint: <rough idea>
disable-model-invocation: true
---

Turn this rough idea into a brief I approve before any work starts:

$ARGUMENTS

If that is empty, use what we have been discussing. Do not build anything until I approve.

## 1. Look first

Check the files, notes, past decisions and existing tools that matter here. Never ask me something you can find out yourself. If something already does the job, tell me before writing a brief.

## 2. Ask once

Ask up to 4 questions together, each with 2 to 4 options and your recommended one first. Use the question dialog if you have it. Ask only when the answer would change the result and only I can know it.

These are the ones I most often leave out:

- Will I be there while it runs, or leave it alone?
- What do I want to have in my hands at the end, and where should it live?
- What should it not do or include?

Ask a second round only if an answer opens a new choice. If nothing important is missing, say so and skip the questions.

## 3. Write the brief

Keep it as short as the task allows. Leave out anything the builder would find by reading the files, and do not prescribe how to do the work unless I care which way it is done.

- **Goal:** what I will be able to do afterwards and why I want it, close to my own words.
- **Context:** my answers, what you found, with file paths, and any example it should look like.
- **Assumed:** what you filled in yourself and have not checked.
- **Limits:** what it must not touch, send, publish or install.
- **Done when:** a few checks that someone other than the builder can run, each with the evidence that proves it, such as a command and its output or a screenshot.

Use plain wording: no expert roles, capitals for emphasis or "be thorough". Say which points are requirements and which are only ideas. Do not slip in features, tools or services I did not ask for. List those as suggestions, each with a reason, and leave them out until I say yes.

## 4. Show me and wait

Show a summary of at most 10 lines, with your assumptions and suggestions easy to spot. Then ask me to approve or change it, and whether to:

- **Stay:** work on it here with me, or
- **Leave:** run it alone in a new session.

Skip that last question if I already told you.

## 5. After I approve

**Stay.** Start here. Stop and show me something at the points where my opinion could change the direction, and name those points at the start. If this conversation is already long, save the brief and give me a command for a fresh session instead.

**Leave.** Save the brief to `~/Documents/dev/briefs/<short-name>.md` and add the points below, sized to the task. A change that takes minutes needs one stage, one review and a brief that fits on one page.

- Never wait for me. Choose the option that is easiest to undo, record why, and skip what is blocked. If nothing useful is left to try, stop and report what was tried, what is blocking it and what would unblock it.
- Where to work, and a progress file so it can resume.
- Stages, if the task is big enough to need them. After each one, a fresh reviewer gets the goal and the work, but not the builder's reasoning, and reports only gaps against the brief that affect the result, not style. At most 2 rounds of fixes.
- "Done when" is fixed before building and never lowered.
- A limit on agents and on turns, and what I should see at the end.

Then make sure it cannot stall:

1. Run every command, login and tool it depends on, the way the unattended session will run them. Fix what fails.
2. Ask a fresh agent to read only the brief and say where it would get stuck or have to guess. Fix those parts.
3. Tell me which limits are only written down and need a setting or a check to be reliable.

Finish with anything I must do before leaving and the exact start command. Start it with `/goal`, so a separate model checks after each turn whether it is done: `claude --permission-mode auto -n <short-name> "/goal Do what <brief path> says. Done when <the checks>, with the evidence shown in the conversation, or stop after <n> turns."`
