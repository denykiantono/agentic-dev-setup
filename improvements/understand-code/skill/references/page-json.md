# page.json

The script checks all of this and lists every problem. Limits exist because the page has to be read in 15 minutes. That counts everything visible, labels and tables included. The script counts 200 words a minute and 2 seconds per line of code: 2,300 words with labels and 100 lines of code are 14.8 minutes. The labels and tables of the page itself take a third or more of the words, so write short from the start.

## Writing in the fields

- `` `name` `` marks code. A name that does not exist in the repository is reported. List example values and outside names in `made_up`.
- `**bold**`, blank lines between paragraphs, and lines that start with `- ` for lists.
- `[[path:10-20|words]]` links words to real lines. `[[path:10-20]]` uses the file name as the words.
- `risk 2` becomes a link to that risk.
- No question marks outside code and quotes.

## References to code

- `path:10-20` is the code at the commit the page explains.
- `old:path:10-20` is the code before the change.
- Count lines with `git -C REPO show SHA:path | cat -n`. For `old:`, use the base commit.

Blocks of code (`show`) are lists of `{"ref": "...", "mark": "12,15-16", "notes": {"15": "words"}}`. `mark` and `notes` are optional. `mark` makes the lines that matter stand out. A note is placed under its line. Use one when a line needs its own explanation.

## Example

A made-up shop, shortened. A real page has 4 to 7 steps in case 1, 2 to 5 choices, 2 to 5 risks and 3 to 5 recap entries.

```json
{
 "title": "How an order is paid exactly once",
 "what": "Up to 50 words. What the code does for the person who uses it. For a change: what is different now.",
 "idea": "Up to 45 words. The one idea that makes the rest easy to follow.",
 "weak_spot": {"text": "Up to 45 words. The most important place to look closely.", "risk": 1},
 "terms": [{"term": "Hold", "meaning": "money that is reserved but not yet taken."}],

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

 "walk": {"cases": [
  {
   "name": "One click on Pay",
   "situation": "The concrete start: who does what, with which values.",
   "evidence": "read",
   "outcome": "Up to 20 words. How this case ends.",
   "steps": [
    {"part": "route", "title": "The form arrives", "say": "What happens here and why it matters.",
     "show": [{"ref": "app/PayController.php:18-26", "mark": "21"}],
     "values": {"order": "1042", "amount": "250.00"}},
    {"part": "once", "title": "The guard writes a row first", "say": "...",
     "show": [{"ref": "app/OnceGuard.php:14-22", "mark": "16"}],
     "values": {"rows for order 1042": "1"}}
   ],
   "lesson": "What the reader should take from this case."
  },
  {
   "name": "Two clicks at the same moment",
   "splits_at": 2,
   "situation": "What is different this time.",
   "evidence": "read",
   "outcome": "The second click gets an error page, and no money is taken twice.",
   "steps": [
    {"part": "once", "from": "route", "title": "The second row is refused", "say": "...",
     "show": [{"ref": "app/OnceGuard.php:14-22", "mark": "18"}],
     "values": {"rows for order 1042": "1, second insert refused"}}
   ],
   "lesson": "..."
  }
 ]},

 "choices": [
  {"title": "The database decides, not the code", "say": "What these pieces achieve together, and the rule that joins them.",
   "show": [{"ref": "app/OnceGuard.php:14-22"}, {"ref": "database/create_payments.php:9-14", "mark": "12"}],
   "reason": {"from": "stated", "text": "The reason in your words.", "source": "commit:1a2b3c4", "quote": "word for word from that source"},
   "instead": {"option": "Look for a row first, then insert.", "cost": "Two requests can both look before either one inserts."}}
 ],

 "risks": [
  {"title": "A lost answer leaves the order unpaid", "status": "not handled", "evidence": "read",
   "when": "the bank takes the money but its answer never arrives",
   "then": "the order stays open, and a new try is refused",
   "because": "the row stays behind and nothing removes it.",
   "refs": ["app/OnceGuard.php:24-30"]}
 ],

 "also": ["A refund is a new payment with a negative amount, [[app/Bank.php:40-44|never a changed row]].", "..."],
 "recap": [{"cue": "The way from a click to taken money", "short": "Up to 60 words."}],

 "not_explained": [{"files": "tests/*", "why": "Tests for one and two clicks. A lost answer from the bank is not tested."}],
 "not_checked": ["The behaviour of the real bank API."],
 "made_up": ["1042"]
}
```

## Fields that need care

- **map.** 3 to 9 parts. `at` is `[column 1 to 4, row 1 to 3]`. Put the main path from left to right. Arrows connect parts in the same row or in neighbouring rows. `does` has at most 9 words. A name has at most 30 characters. An arrow label has at most 34 characters, with short words. Every part has at least one arrow. A part without `outside` needs a `ref`.
- **values.** 1 to 5 facts about the example after this step, as `name: value`: what the step changes or uses. The page shows the old value beside a changed one. Use the same name for the same thing in both cases. Give a starting value early if case 2 changes it.
- **from.** The step lights the arrow from the part before it. If no arrow joins the two parts, name another part in `from`, for example the outside system that starts this step or the caller that hands on a result. When the work only returns to a part, name that part itself. Then no arrow is lit.
- **splits_at.** The first step of case 1 that goes differently. Case 2 starts there and keeps the values from before it. Its steps are only the ones from there on, and they show only the lines that matter for the difference. `start_values` can change values for case 2, for example a different setting.
- **evidence.** `run` if you saw the values in a real run, `read` if you worked them out. A case with `run` needs `command`: how the values can be seen again, with commands in backticks. If they came from a throwaway script, say in one sentence what it did. A single step can have its own `evidence`. Use `run` only for what you saw. Put the part that you did not run, or only simulated, under `not_checked`.
- **also.** 3 to 5 facts of up to 35 words, each with a link: the smaller decisions, rules, defaults and limits that did not fit into the walk, the choices or the risks. Include a reason if somebody wrote it down.
- **show in a choice.** Leave it out when the code is already on the page, and link to it in `say`.
- **reason.from.** `stated` needs `source` and `quote`. The quote has to support the whole reason. Move what it does not say to `say`, or use `guess`. A source is `pr`, `issue:12`, `commit:abc1234`, `comment:1`, `review:1`, or lines in a file such as `docs/setup.md:10-12`. Use `guess` for a reason you infer. Use `unknown` when even a guess has no support, and write only what the choice gains.
- **status.** `not handled`, `partly handled` or `handled`. A risk that the code handles well is worth showing when the handling is the clever part.
- **show in a risk.** Optional. Add it when the lines are not shown anywhere else on the page.
- **not_explained.** Every file must be on the page or here. A file that the page explains only in part must be here too: say what the rest does. The script reports a file when the page shows or links less than 40% of the lines added to it, if there are at least 5. A pattern such as `tests/*` covers the files that are not on the page. Name a partly explained file itself. The `why` says what is in the files, so the reader can decide to look. A file that changes what the program does needs at least one sentence on the page, with a link to its lines.
- **recap.** `false` leaves it out. Cues are parts of the story, not questions.
- **Excerpts.** At most 30 lines each and 40 lines per step. Fewer is better.
