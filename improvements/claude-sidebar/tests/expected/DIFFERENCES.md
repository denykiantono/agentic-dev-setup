# Where the stored pictures differ from the design's pictures

The pictures in this folder were written only after each was compared with the design's picture of the same name,
cell by cell: sign, text colour, background, bold, italic and underline. This file names every row that differs,
and why. Rows are counted from 0. A picture whose name starts with `own-` is not in the design.

The comparison was made twice. First with the design's own sentences put into the moments, to prove places and
colours: then every cell is equal, apart from the one cell named under `side-overview-selected`. Then with the
moments as they are stored here, which hold only what the program can know: those are the rows below.

## Equal in every cell

`side-overview-ordinary`, `side-overview-busy`, `side-overview-back`, `side-list-ordinary`,
`side-list-busy`, `side-overview-light`, `full-overview-busy`,
`extra-side-overview-busy-light`, and every frame of `side-overview-ordinary-anim` and `full-overview-busy-anim`.

`side-overview-plain`: equal, once the design's colour values are read as the names of the terminal's 16 colours
(the design draws this look with the values of one theme). `extra-side-overview-limit-plain` is read the same way.

`window-ordinary-bar`: equal to row 0 of the design's whole window.
`window-ordinary-sidebar`: equal to rows 1 to 46 of it, columns 0 to 33. In a real window the sidebar is one row
taller, because the bottom bar stands only under Claude's page.
Column 34 is tmux's own line between the two panes. It has the panel's colour, so a dark strip one column wide stands
between a tinted card and Claude's page, which starts one column later than in the design. On the plan's list of
differences of 29 and 30 Dec 2026, not yet seen by the person.

`extra-needs-you-stands-up` 1 to 10 and `extra-finished-flourish` 1 to 6: the rows of the card or the row are equal
to the design's frames of the same number. The design draws them as a strip of their own, here they stand in a
whole sidebar. Its frame 0, the picture before anything happens, is not stored: that is the ordinary picture.

## Different, and why

| Picture | Rows | What differs | Why |
| --- | --- | --- | --- |
| `side-overview-one` | 18 to 33 | `It did` is the step it has done and `Open` the step it is at, one row shorter together, so the rows below stand one higher | the design's sentences are invented; only stored facts are shown |
| `side-overview-quiet` | 22 to 35 | `It did` is its last answer as it is stored, and there is no `Open`, so the rows below stand three higher. The row `5 hours 0%` is there, as in the design: a usage window whose end has passed counts as 0% | this Claude kept its answer and no steps |
| `side-overview-selected` | 36 to 42 | `It did` is the two newest steps it has done, the newest last, and `Open` the step it is at, one row shorter together | as in `side-overview-one` |
| `side-overview-selected` | 31, column 6 | one half cell of the hand has the colour of the band it stands on | on the plan's list of differences added on 29 Dec 2026, not yet seen by the person. The design's picture leaves the panel's colour in that cell, a dark dot on the lighter band |
| `side-overview-limit`, `extra-side-overview-limit-light`, `extra-side-overview-limit-plain` | 36 to 43 | the name of the Idle row stands whole on two rows, `architecture-` beside its time and `overview-page` under it, where the design cuts it beside its time (`architecture-overv… 3d`); the rows below stand one lower, into the row that the design leaves free under the usage | on the plan's list of differences of 29 and 30 Dec 2026, not yet seen by the person. A name that two rows have whole is broken over two, as a row with a figure breaks it, wherever the list has a row left over; in a list that is full it is cut as the design cuts it (`side-overview-back`) |
| `side-overview-selected` | 41 to 43 | the same name on two rows, into one of the two rows that the design leaves free under the list | the same |
| `side-foryou-ordinary` | 26 | `ended, kept here` where the design has `tab closed, kept here` | the program knows that a conversation ended, not that its tab was closed; the whole `conversation ended, kept here` does not fit beside the label, so it is said shorter, and still says that the thing is kept. The short form is on the plan's list of differences added on 29 Dec 2026, not yet seen by the person |
| `full-overview-ordinary`, and its 8 frames in `full-overview-ordinary-anim` | 20 | `conversation ended, kept here` where the design has `tab closed, kept here` | the same |

## Not compared, because the design does not draw it

Every `own-` picture: the keyboard on a card of one that needs you (in the Overview, the List and For you) and on
one Claude alone, the foot without the keyboard, a note, the question before closing (also with a name that is
longer than the sidebar is wide), the line for typing (also while the keyboard is in Claude), both messages about
tmux, the whole window at 100, 120, 141 and 142 columns, in a window of 30 rows and in the light look, the Overview at 60 and 80 columns, work to check
whose Claude works again, the look without colour (also a limit and everyone asleep), scrolling, a long question
and command, many steps, a status that is not known (of one, of one alone and of all), the only Claude put away,
the kind of work `think`, a Claude that needs you in the short form of a row, where the lower edge cuts its card
(`own-short-needs`, also in light, in plain and at 24 columns): the design draws no pane that is too low for its cards. The first
card gets that form as well where it does not fit whole, and so does a card that is taller than the pane has rows for it
(`own-short-first`, also in light); and when nobody else is out of sight, the row under it says `↓ whole card below` in quiet text
(`own-short-alone`). Rows that are left over under the short forms go to what they ask, from the top down: the whole question,
and for a permission the question and its command, until the rows end (`own-short-grown`, also in light: the last line says with `…`
that it goes on; `own-short-whole`, also in plain: all of it; `own-short-two`: the first of two first), and then to a name that is cut
beside its time (`own-short-name-rows`). The word `permission` alone stands only where one row is all there is for it, and in a
single row the name alone (`own-short-name-only`). Only the card that the keyboard is on is still shown as far as it goes, and a
question that the lower edge cuts there ends in `…` (`own-card-cut`). And the
keyboard on a row of the List that does not need you (`own-list-keys`, in light, without colour, on a tab without a Claude, and
`own-list-plain` and `own-list-keys-busy-plain` in the terminal's own colours): a bar down the left edge of that row, in the colour
of the word `here`. The design's one List with the keyboard in it, `side-list-busy`, is a list without cards in the dark look: there
the band stands on the panel's own ground, and it stays as the design has it, without the bar. And the last rows: with the keyboard
elsewhere, a free row above the three of them where the list can spare one (`own-no-keyboard-free-row`, `-low`) and none where it
cannot (`own-no-keyboard-no-free-row`); the keys for the next view and the whole window wherever one fits in its place
(`own-keys-wider`, `own-overview-80-busy`, `own-needs-cursor`). The design's panes of 34 columns keep their last rows. And the
free rows between Claudes without a figure: the design's busy picture has them together by status, with a free row between the
statuses, and it has no row left over. Where rows are left over, each two of one status get a free row between them as well, all
of them or none (`own-even-rows`, also in light, and `own-even-rows-no-keyboard`; `own-keys-wider` has it too). And the name of a
Claude without a figure that is too long for its row: whole on two rows where the list has a row left over (`own-name-two-rows`,
also in light), which comes before the free rows between two of one status (`own-name-before-even-rows`), and cut beside its time
where the list is full (`own-name-cut-full`). All of these
are on the plan's list of differences of 29 and 30 Dec 2026, not yet seen by the person.
