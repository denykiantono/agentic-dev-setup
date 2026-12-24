# page.json

The script checks all of this. It first lists the fields of the wrong kind, and then all other problems together. It counts 200 words a minute and 2 seconds per line of visible code. The page itself aims at 7 minutes, about 1,400 words with all labels, and stops at 9, or at 9.5 for a page built with `--checked`, because corrections add words. Each further purpose with its own chapter adds 2. The code beside the steps is counted apart: aim 5, limit 8. The last part, with all the code, is not counted either, and neither is code in other folded parts and in pop-ups. When it is too long, cut terms, repeats and steps in which nothing changes. Never cut a written reason or a risk to save length.

Write to these sizes from the start, in words: the top 170, a group 25, a risk 70, a choice 60, a step 35, a case around its steps 60, a fact under `also` 20. The labels of the page add about a third. **Seven minutes hold about 4 groups, 3 choices, 3 risks, 4 facts under `also`, and 7 steps in two cases.** The limits below are higher than this, and all of them together make a page that is too long. With more risks or written reasons than that, shorten the cases first, and go up to 9 minutes rather than leave one out.

## Writing in the fields

- `` `name` `` marks code. A name that does not exist in the repository is reported. List example values and outside names in `made_up`.
- `**bold**`, blank lines between paragraphs, and lines that start with `- ` for lists.
- `[[path:10-20|words]]` links words to real lines. `[[path:10-20]]` uses the file name as the words.
- `risk 2`, `choice 1`, `case 1 step 3`, `group 2` and `piece 1.3` (the third piece of code in group 1) become links.
- No question marks outside code and quotes.

## References to code

- `path:10-20` is the code at the commit the page explains. `old:path:10-20` is the code before the change.
- A path with a colon in it cannot be shown.
- Count lines with `git -C REPO show SHA:path | cat -n`. For `old:`, use the base commit.

Blocks of code (`show`) are lists of `{"ref": "...", "mark": "12,15-16", "notes": {"15": "words"}}`. `mark` makes the lines that matter stand out. A note stands above its line, like a comment. For several lines, write `"15-22"`. Both are optional. At most 30 lines each, 15 in a risk, and 40 lines per step. Fewer is better. The page carries the whole file too, so the reader can always see more.

## Reasons

`{"from": "stated", "text": "The reason in your words.", "source": "commit:1a2b3c4", "quote": "word for word from that source"}`

- `stated` needs `source` and `quote`, and the quote has to support the whole reason. Quote only the part that decides, at most 30 words. A source is a name that `start` printed, such as `pr`, `comment:2`, `issue:12`, `issue:12:comment:3` or `notes:brief.md`, or `commit:abc1234`, or lines in a file such as `docs/setup.md:10-12`.
- `guess` is a reason you infer. `unknown` is for when even a guess has no support: then write only what the choice gains.

## Example

A made-up shop, shortened. A real page has 1 to 6 groups (up to 9 for a whole project), 3 to 7 steps in case 1, 1 to 6 choices and 1 to 6 risks.

```json
{
 "title": "How an order is paid exactly once",
 "why": {"from": "stated", "text": "Up to 45 words. The problem that this code solves, or what was wrong before.", "source": "issue:12", "quote": "customers were charged twice"},
 "what": {"before": "For a change. What happened before.", "now": "What happens now. Together up to 60 words."},
 "idea": "Up to 45 words. The one idea that makes the rest easy to follow.",
 "weak_spot": {"text": "Up to 45 words. The most important place to look closely.", "risk": 1},
 "terms": [{"term": "Hold", "meaning": "money that is reserved but not yet taken."}],

 "groups": [
  {"name": "Paying once", "say": "Up to 35 words. What these files achieve together.", "files": ["app/PayController.php", "app/OnceGuard.php", "database/*"], "read": "closely", "risk": 1,
   "code": [
    {"title": "Reserve the order first", "say": "Up to 50 words. What this piece does for the group, and what to look at.",
     "show": [{"ref": "app/OnceGuard.php:8-30", "notes": {"14-16": "Up to 45 words, above these lines.", "old:12": "This check is gone. The database does it now."}}]},
    {"title": "Then call the bank", "say": "...", "show": [{"ref": "app/PayController.php:12-40"}, {"ref": "old:app/PayController.php:20-31"}]}
   ]},
  {"name": "A new look for receipts", "say": "Has nothing to do with paying.", "files": ["views/receipt.php"], "read": "quickly", "note": "The pull request does not mention it."},
  {"name": "Tests", "say": "One click and two clicks. A lost answer from the bank is not tested.", "files": ["tests/*"], "read": "skip"}
 ],

 "map": {
  "parts": [
   {"id": "route", "name": "PayController", "does": "receives the payment form", "ref": "app/PayController.php:12-40", "at": [1, 1]},
   {"id": "once", "name": "OnceGuard", "does": "stops a second payment", "ref": "app/OnceGuard.php:8-30", "at": [2, 1]},
   {"id": "bank", "name": "Bank API", "does": "takes the money", "outside": true, "at": [3, 1]}
  ],
  "links": [
   {"from": "route", "to": "once", "label": "order number", "ref": "app/PayController.php:21"},
   {"from": "once", "to": "bank", "label": "amount and key", "ref": "app/OnceGuard.php:24-27"}
  ]
 },

 "cases": [
  {
   "name": "One click on Pay",
   "situation": "The concrete start: who does what, with which values.",
   "evidence": "read",
   "outcome": "Up to 25 words. How this case ends.",
   "steps": [
    {"part": "route", "title": "The form arrives", "say": "One or two sentences that make sense without the code.",
     "more": "Up to 70 words, shown under the code of this step.",
     "show": [{"ref": "app/PayController.php:18-26", "mark": "21"}],
     "values": {"order": "1042", "amount": "250.00"}},
    {"part": "once", "title": "The guard writes a row first", "say": "...",
     "show": [{"ref": "app/OnceGuard.php:14-22", "mark": "16"}],
     "values": {"rows for order 1042": "1"}}
   ],
   "lesson": "What the reader should take from this case."
  },
  {
   "name": "The answer of the bank is lost",
   "splits_at": 2,
   "shows_risk": 1,
   "situation": "What is different this time.",
   "evidence": "read",
   "outcome": "The money is taken, and the order stays open.",
   "steps": [
    {"part": "once", "from": "bank", "title": "No answer comes back", "say": "...",
     "show": [{"ref": "app/OnceGuard.php:14-22", "mark": "18"}],
     "values": {"rows for order 1042": "1, never finished"}}
   ],
   "lesson": "..."
  }
 ],

 "risks": [
  {"title": "A lost answer leaves the order unpaid", "status": "not handled", "evidence": "read",
   "when": "the bank takes the money but its answer never arrives",
   "then": "the order stays open, and a new try is refused",
   "because": "the row stays behind and nothing removes it.",
   "avoid": "Look for rows without an answer once an hour.",
   "refs": ["app/OnceGuard.php:24-30"]}
 ],

 "choices": [
  {"title": "The database decides, not the code", "say": "Up to 55 words. What these pieces achieve together, and the rule that joins them.",
   "show": [{"ref": "database/create_payments.php:9-14", "mark": "12"}],
   "reason": {"from": "guess", "text": "Two requests at the same moment cannot both insert."},
   "instead": {"option": "Looking for a row first and then inserting.", "cost": "Two requests could both look before either one inserts."}}
 ],

 "also": ["A refund is a new payment with a negative amount, [[app/Bank.php:40-44|never a changed row]]."],
 "not_checked": ["The behaviour of the real bank API."],
 "made_up": ["1042"],
 "corrected": []
}
```

## Fields that need care

- **what.** For an area or a project, write one text of up to 50 words instead of `before` and `now`: what the code does for the person who uses it.
- **terms.** At most 6. They stand below the map, after the top and the groups. If the top or a group uses such a word, explain it in that sentence.
- **groups.** Every file belongs to exactly one group: name it, or use a pattern. A full name beats a pattern, and an earlier group beats a later one. Most important first. `read` is `closely`, `quickly` or `skip`. In a change, a file can still have lines in several groups: see `code`. `note` is for what would surprise the reader: not announced, not used yet, moved to an older version. `risk` links the group to its risk.
- **code,** in a group: the last part of the page, where the reader reads the code itself without an editor. A list of pieces in the order that makes them easy to follow: what the others build on first, then who uses it. A piece has a `title` (10 words), a `say` (50 words) and `show`: one or more places that only make sense together, at most 80 lines in all, removed lines included.
  - For a change, `path:10-40` also shows the lines that were removed there. For lines that were only removed, use `old:path:10-40`. Unchanged code may be shown too, such as the caller that makes a change matter. The page marks it as not changed.
  - Each changed line belongs to one group. A piece takes its lines out of the group that has the file, so one file can be split over several groups. What no piece shows stays with the group of its file, under "Also changed, without explanations". Nothing gets lost.
  - In a group to read `closely`, every change to program code of more than three lines needs a piece, apart from imports. The script lists the ones that are missing. In the other groups, `code` is for what would surprise a reader.
  - **Notes** say what the code does not say by itself: why the line is there, what it relies on elsewhere, which value it has in case 1, what happens when it fails, what the removed lines did. Refer to `risk 1` where the risk sits. No note for a line that explains itself. Two to four notes in a piece of 40 lines is normal, none is fine.
  - The script adds up to three unchanged lines above and below each place, and the reader can unfold more. So name only the lines that matter.
  - A test that shows best what a piece promises can stand beside that piece. The other tests keep a group of their own.
  - For an area or a project it is optional: the few places that a reader has to see. The other files can be opened from the list of files.
- **group,** in a case, risk or choice: the number of the group it belongs to. Use it when a change has two or more purposes and each has its own case. The page then has one chapter per purpose, with its cases, risks and choices together. Every case needs it then. Risks and choices without it come under "For the whole change". Leave it out everywhere if there is one story.
- **Short fields.** `title` has at most 14 words, the name of a group or case 8, the `note` of a group 25, `avoid` 30.
- **map.** 3 to 9 parts. `at` is `[column 1 to 4, row 1 to 3]`. Put the main path from left to right. Arrows connect parts in the same row or in neighbouring rows. `does` has at most 9 words. A name has at most 30 characters, an arrow label at most 34, with short words. Between two rows there is less room for a label. Every part has at least one arrow. A part without `outside` needs a `ref`, and so does every arrow, also one from or to an outside part. A `ref` on the map or in the text covers at most 80 lines: the ones that show the claim.
- **cases.** At most 3. `situation` has at most 45 words, `lesson` 35, a step title 10, `say` 40. A case has 2 to 7 steps, or 1 to 7 if it has `splits_at`.
- **say and more.** `say` is always visible, so it has to make sense without the code. `more` stands under the code: what the marked lines do, and what is easy to miss. Do not repeat `say` there.
- **shows_risk.** The number of the risk that this case shows happening. The risk then links to the case.
- **lesson.** One sentence that the reader could repeat to a colleague. Give it to the last case of each story, and leave it out where it repeats the outcome.
- **values.** Up to 5 facts about the example after this step, as `name: value`. The page shows those that changed. Use the same name for the same thing in all cases. A step that changes nothing and decides nothing can go.
- **from.** The page says from which part the work comes to this step: the part of the step before. If no arrow joins the two parts, name another part in `from`, for example the outside system that starts this step. When the work only returns to a part, name that part itself.
- **splits_at.** The first step of case 1 that goes differently. It can be step 1. The case starts there and keeps the values from before it. Its first step has to show a value that differs and that is known in both cases. `start_values` can change values, for example a different setting. Leave `splits_at` out for a case that stands alone.
- **evidence.** `run` if you saw the values in a real run, `read` if you worked them out. A case with `run` needs `command`: how the values can be seen again, with commands in backticks. If you used scratch code that the reader does not have, say what you ran and measured. A single step can have its own `evidence`, and the page then says so at that step. If a part of the run was a stand-in, say so in `command`, and name what nobody ran under `not_checked`.
- **status.** `not handled`, `partly handled` or `handled`. A risk that the code handles well is worth showing when the handling is the clever part.
- **show** in a choice or a risk is folded, so it costs no reading time. A choice needs either `show` or a `[[path:10-20|link]]` in its `say`.
- **also.** At most 8 facts of up to 35 words, each with a link. For something that is missing, link to the place where it would be, such as the list of routes or the test file.
- **not_checked.** At least one entry. Nobody checks everything.
- **corrected.** What the second agent found, as "It said X. In fact Y." Only shown on a page built with `--checked`.
