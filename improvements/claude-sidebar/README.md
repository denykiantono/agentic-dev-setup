# Claude sidebar

**The problem:** you run several Claude Code sessions at once, spread over the tabs of tmux. (tmux is a program that keeps terminal tabs running, also when you close the window.) You cannot see which Claude waits for an answer, which one is done and which one still works, so one waits for you unseen while you look through the others.

**What it does:** it puts a list at the left of your terminal that is always there. For every Claude it says what it is doing, what it needs from you, and since when. It also keeps what a Claude left for you after its tab is closed, and notifies you when you are in another app.

All commands on this page that name a file of this repo are for its top folder.

To look at it first, with made-up Claudes (see [Trying it without installing](#trying-it-without-installing)):

```sh
python3 improvements/claude-sidebar/tests/demo.py
```

To install it, or to update it:

```sh
./install claude-sidebar
```

After an update, do what the last lines of the installer say. After installing it for the first time, quit Ghostty completely and open it again: the sidebar opens by itself in its first window. In another Ghostty window, and in any other terminal, type `claude-sidebar` when you want it.

To take it out again:

```sh
./install claude-sidebar uninstall
```

This deletes your notes, the work to check and your settings of the sidebar for good. Then quit Ghostty completely and open it again. Your tabs keep running. tmux forgets the sidebar's keys when it is restarted.

A few words that this page uses:

- **Session, tab, pane:** tmux calls a group of tabs a *session* and a tab a *window*. A *pane* is one part of a tab that you split. The list shows a session as a project, with its tabs under it.
- **Prefix:** the key that you press before a tmux key. It is `Ctrl-b`, unless you chose another. This page writes `Ctrl-b`; the last rows of the list name yours. `Ctrl-b a` means: press Ctrl-b, let go, press a.
- **Your page:** the part of the window at the right of the list, where your tabs and Claudes are.
- **Hook:** a command that Claude Code runs by itself when something happens, for example when it finishes. This is how the list knows.

## What you see

**The bar across the top** of the window has the names of the three views, how many things wait in For you, how many Claudes need you and how many work, how much is to check, and, where there is room, the date and the time. Click a name to open that view.

**Overview** sorts by who needs you:

```
Overview  List   For you 8
▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄
  █       Needs you permission
  █▐▛███▜▌ retry-webhooks      2m
  ▀▜█████▛ Allow the edit to
    ▌▌ ▐▐  config/retry.yml?
 “retry failed webhooks three
 times, then give up”
 webshop-api
▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀
 For you ────────────────────────
 ask   Say when it may go live
       signup-form
 check Dark mode for the portal
       dark-mode · tab closed
 1 more to check below · 2 notes
 2 of your own · 1 waiting above

 ▗▀▀▀▀▀▖   Finished · not checked
 ▟▙███▟▙██ signup-form         4m
 ▝▛▛▀▜▜▘▀▀ 4 files  +120 −31
 “check the email before the form
 is sent”

 ▐█▜█▜ ━━█ Working · 2 of 5 done
 ▜████▀━██ checkout-tests here 9m
 ▜▀▀▀▀▀▀▀▛ reading the test files
 “add tests for refunds and
 partial captures”

 ▐█▜█▜ ━━━ Working · 4 of 6 done
 ▜████▀━██ changelog-script   31m
 ▜▀▀▀▀▀▀▀▛ running tests
 “try the script on the last
 three releases”

      z z  Idle
  ▗▀▀▀▀▀▖  architecture-       3d
 ▝▜▆███▆▛▘ overview-page
 “one page that explains the
 services”

 n next who needs you
 v next view  f whole window
```

From the top down: who needs you, then what is in For you, then what is finished and not checked, then who is paused or works, and then the rest. A row names the tab, says how long the status has lasted, and has your last request in quotes. The small figure beside it shows the status too: it raises an arm when it needs you, holds out a sheet when it is finished, sits at a laptop while it works, sits beside an hourglass while it is paused, and sleeps when it is idle.

| Word | Colour | Meaning |
| --- | --- | --- |
| **Needs you** | orange | It waits for a permission or an answer, or it stopped on an error. You read the whole question, or up to eight lines of the command, except where the window is too low. You answer in its own tab, not in the list: `Ctrl-b u` takes you to the one that waits longest, and a click to the one you click. |
| **Finished** | green | It is done and you have not checked its work. It stays Finished until you say that you have: press `Ctrl-b a`, go to its row with the arrows and press `x`. Looking at the answer is not enough. |
| **Working** | purple | It is busy. The list says what it is doing, such as `running tests`. |
| **Paused** | yellow | It reached a usage limit and goes on by itself. The list says when, or `end not known`. |
| **Your turn** | teal | You checked its work, or you stopped it yourself. 12 hours after it finished or was stopped it becomes Idle. |
| **Idle** | grey | Nothing is asked of it. |

`status not known` stands with a Claude that was already open when you installed the sidebar. It gets a status with its next message.

**Blue only ever means "you are here"**: the word `here` stands at the tab that is in front of you, and in the List a blue bar at the left marks the row that the keyboard is on. A row that needs you has a bright bar there instead. With more than six Claudes, the looks dark and light mark that row with a lighter band only.

These are the colours of the looks dark and light. In the look `plain`, Needs you is a yellow label and Paused is white: see [Settings](#settings).

Yellow words under a Claude are a warning: `quiet for 12m` when a busy Claude has shown no sign of life for ten minutes or more, and `same folder as …` when two Claudes are in the same Git checkout, or in the same folder outside Git. That counts Claudes that work, are paused or need you, whether or not they change files there.

**List** has every session with its tabs, always in the same order, also the tabs without a Claude. Each Claude has its tab number, its name, its status and since when. Up to six Claudes get a card with more about them.

**For you** has what waits for you, also from tabs that you have closed. See [below](#for-you).

**The whole window:** press `f` in the list, and every Claude gets a desk. `f` again makes it the sidebar. The desks need a window of 90 columns and 11 rows or more. From 110 columns on, For you stands at the right:

```
Overview  List   For you 8        1 needs you   2 working   2 to check                    Tue 12 Jan  09:44

  ▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄  ▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄  │  To check ──────────────────────────── 2
     █             webshop-api        customer-portal-frontend    │  Dark mode for the portal             1h
     █▐▛███▜▌ Needs you           ▗▀▀▀▀▀▖    Finished     4m    │  not checked · 11 files +340 −85
     ▀▜█████▛  2 retry-     2m      ▟▙███▟▙██  2 signup-form      │  dark-mode · tab closed, kept here
       ▌▌ ▐▐     webhooks           ▝▛▛▀▜▜▘▀▀  not checked        │
    Allow the edit to               4 files  +120 −31             │  1 on its desk, at the left
    config/retry.yml?               “check the email before       │
    “retry failed webhooks…”        the form is sent”             │  Left for you ──────────────────────── 3
  ▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀  ▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀  │  ask   Say when it may go live        4m
  ▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄  ▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄  │        signup-form
                   webshop-api                       docs-site    │
    ▐█▜█▜ ━━━  Working here 9m      ▐█▜█▜ ▄▄█  Working     31m    │  note  The error messages are only in 4m
    ▜████▀━██  1 checkout-          ▜████▀███  2 changelog-       │        English
    ▜▀▀▀▀▀▀▀▛    tests              ▜▀▀▀▀▀▀▀▛    script           │        signup-form
    2 of 5 done                     4 of 6 done                   │
    reading the test files          running tests                 │  note  Try the new retry settings on  1h
    “add tests for refunds…”        “try the script on the…”      │        staging
  ▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀  ▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀  │        retry-settings
  ▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄                                  │        conversation ended, kept here
       docs-site · branch main                                    │
         z z   Idle         3d                                    │  Your notes ────────────────────────── 2
     ▗▀▀▀▀▀▖   1 architecture-                                    │  Ask Sam about the staging         today
    ▝▜▆███▆▛▘    overview-page                                    │  database
    “one page that explains                                       │  ↓ 1 more, in For you
    the services”                                                 │
                                                                  │
  ▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀                                  │  Usage ─────────────────────────────────
                                                                  │  5 hours  ━━━━━━━━━━━━━━━━━━━━━━━━   15%
                                                                  │           starts again at 13:50
                                                                  │  week     ━━━━━━━━━━━━━━━━━━━━━━━━   33%

  f back to the sidebar   n next who needs you   t note   v next view
```

**When all of them are idle**, the Overview says `Nothing needs you.` and what happened yesterday: how many finished, how many you checked, and how long they waited for you.

With [the look](../look/README.md) installed, the Overview also shows your usage limits: when 90% of the five hours is used, or when there is room to spare.

## When there is little room

A small window makes the list say less, in this order:

1. Idle and Your turn lose their figure. Then a name that stands on two rows beside its time is cut to one row, then the second lines of requests go, and then the row that a long name has for itself.
2. What is in For you is counted instead of written out.
3. Finished loses its figure.
4. Working and Paused lose theirs.
5. The part For you goes. Its number stays at the top.
6. The list scrolls. `↑ 2 need you, above` and `↓ 3 Claudes below` say who is out of sight.

**A Claude that needs you never vanishes.** It keeps its card, with the figure and the whole question. Where the lower edge would cut that card, you get a short form without the figure: its name, the time, and as much of the question as fits. Where that does not fit either, it is counted: `↓ 1 needs you, 8 more below`. A card of which only the end is left at the top is counted there: `↑ 1 needs you, above`.

The List first shortens the requests to one line, then leaves out the free rows between projects, and then scrolls.

## Keys and mouse

These keys work anywhere in your tmux:

| Key | What it does |
| --- | --- |
| `Ctrl-b a` | Brings the keyboard to the list: to the Claude that has needed you longest, else to the one that finished first, else to where you are. In the list, `a` or `Esc` brings it back. |
| `Ctrl-b u` | Goes to who is **up next**, also while the list is hidden: first who needs you, then finished work whose answer you have not seen, and then finished work that you saw but did not check, together with Claudes that you stopped. In each, the longest wait comes first. Work that you checked and Claudes that you put away are passed over. Press it again for the next one. |

In Ghostty you also get these:

| Key | What it does |
| --- | --- |
| `Ctrl+Shift+S` | Hides or shows the list |
| `Ctrl+Shift+T` | New tab, in the folder you are in |
| `Ctrl+Tab`, `Ctrl+Shift+Tab` | Next tab, previous tab |
| `Alt+1` to `Alt+9` | The tab with that number. Not on a Mac, where Option and a number type a sign on many keyboards. |

If you already use one of these keys for something else, `./install claude-sidebar --dry-run` says so before anything changes. The line that comes last in the settings file wins, and yours is back when you uninstall.

These work while the keyboard is in the list. Then one row is marked and opened, and the last rows name the keys that fit it. While the keyboard is somewhere else, those rows are grey, and the row above them says how to get to the list: `Ctrl-b a  keys to this list`. With the [Claude menu](../claude-menu/README.md) installed it says `Ctrl-b Space  menu`.

| Key | Overview, List and For you | The whole window |
| --- | --- | --- |
| arrows, `j`, `k` | To another row | Scrolls the desks |
| `Tab`, `Shift+Tab` | To the next project, or the one before. Only in the List. | Nothing |
| `Enter` | Opens the tab of this row. For something from a tab that is gone it says so. | Nothing; click a desk |
| `n` | Goes to the next Claude that needs you, the longest wait first | The same |
| `u` | Goes to who is up next, as `Ctrl-b u` does | The same |
| `d` | Shows what is different in the files, counted from the same moment as [the size in the row](#what-it-knows-and-what-it-cannot-know), in a box over your page. `q` usually closes it: the box is the program with which your Git shows long texts. | Nothing |
| `x` | Done with it. See below. | Nothing |
| `X` | Closes that Claude: its tab, or only its pane when the tab is split. On a tab without a Claude it closes the whole tab, also when that is split. It asks first, and only `y` closes. The last tab of your only session is not closed. | Nothing |
| `c` | Starts a Claude in a new tab of that session, in the folder of the tab that is open there | The same, for the session you are in |
| `s` | Makes a new session, in the folder you are in, and asks for its name | The same |
| `r` | Renames the tab | Nothing |
| `t` | Starts a note of your own. `Enter` keeps it, `Esc` drops it. | The same |
| `v` | Next view: Overview, List, For you | The sidebar again, on the List |
| `f` | The whole window | The sidebar again |
| `Esc`, `a`, `q`, `Ctrl+C` | Back to your page | The sidebar again, and back to your page |

What `x` does depends on the row:

- **Finished work** is now checked, and its Claude becomes Your turn, or Idle when it finished more than 12 hours ago.
- **Something a Claude left for you, or a note of yours,** is closed.
- **Any other Claude** is put away: it leaves the Overview and comes back by itself when it needs you. One that waits for a permission or an answer cannot be put away. One that stopped on an error can. While no Claude is marked, so for example after `Esc`, `2 put away` in the last row of the Overview counts them. Click it to open the List, where they keep their place. `x` on one there brings it back.

While you type a note, `Backspace` works as usual, `Alt+Backspace` removes a word and `Ctrl+U` clears the line. A note has room for 200 letters.

**With the mouse:** a click on a Claude, a tab or a desk opens it, and the keyboard goes to your page. A right-click closes, and asks first. The wheel scrolls. You can also click the names of the views, the keys in the last rows, and `y close it` or `n keep it` under a question.

**In a terminal of its own**, `claude-sidebar list` shows only the list. It sends no notifications; only the sidebar does. There `q` or `Ctrl+C` ends it, and `f` only tells you that the width decides: from 90 columns on you get the desks.

## For you

This view keeps what waits for you, so that you can close a tab without losing it:

- **who needs you now**, at the top;
- **To check:** work that finished and that you have not checked, with how much changed. When you close its tab it stays here: `tab closed, kept here`;
- **Left for you:** what a Claude wants you to do (`ask`) or to read (`note`). This is off until you switch it on, see below;
- **Your notes:** type one with `t`. If its last word is `today` or `tomorrow`, that becomes the day it is for.

`x` closes the row that you are on. The number at `For you` counts all four together. Where there is room, the last row counts what you checked and closed today: `3 done today`.

**What a Claude leaves for you.** With `claude-sidebar set for_you on`, each Claude is told, when its session starts, to end an answer that leaves something for you with the line `For you:` and then lines with `- ask:` or `- note:`. The list collects those lines. Claude is told again after a conversation was shortened, because it forgets it then. This adds a few sentences to every conversation, and so it is off by default. A conversation that is already open does not know it yet.

**How long it is kept:** what came from a Claude goes after 14 days, and so do the counts per day (finished, checked, closed, and how long Claudes waited for you). Your own notes stay until you close them.

## Leaving and coming back

Closing the window does not stop anything. Your tabs and Claudes run on, and are there when you open the terminal again. Leaving tmux (`Ctrl-b d`) says what keeps running, and that `claude-sidebar` brings you back. Closing the last tab of a session shows another session.

After a break of 15 minutes or more the Overview starts with `While you were away`, how long that was, and who changed in the meantime. Those that are Your turn or Idle and did not change stand under `No change`. The heading goes when you open a Claude from the list, press `Esc` in it, or after ten minutes.

The row that the keyboard is on is opened, so that you can go on without reading the whole conversation:

```
Overview  List   For you 9

 While you were away · 1h 10m ───
▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄
  █       Needs you question
  █▐▛███▜▌ retry-webhooks     50m
  ▀▜█████▛ Which queue for the
    ▌▌ ▐▐  retries?
 “retry failed webhooks three…”
 webshop-api
▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀
▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄
 ▗▀▀▀▀▀▖   Finished · not checked
 ▟▙███▟▙██ signup-form         1h
 ▝▛▛▀▜▜▘▀▀ 4 files  +120 −31

 You asked check the email before
           the form is sent
 It did    Done. The form now
           checks the email befo…
 Open      Say when it may go
           live
▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀
 Finished  changelog-script   22m
   not checked  1 file +18 −4
   “try the script on the last…”

 Working   checkout-tests here 1h
   running tests · 4 of 5
   “add tests for refunds and…”


 ↓ 1 Claude below

 n next who needs you  d changes
 x checked  f whole window
```

`You asked` is your last request, `It did` is the start of its answer, and `Open` is what it asked you to do (its lines with `ask`, not those with `note`) and the step of its own task list that it is at.

## Notifications and the window title

You get a notification when a Claude needs you or finishes **while you are in another app**. It has the title of the conversation, and the question or the start of the answer. What happened more than 30 seconds ago is not announced, for example after a restart.

**Notifications arrive in Ghostty.** The sidebar sends them with a code that Ghostty turns into a notification, so do not count on them in another terminal. On a Mac, allow Ghostty to notify you in System Settings. On Ubuntu with Ghostty from the snap, the installer adds one small file, because GNOME otherwise drops them: it looks up Ghostty under a name that the snap does not use.

The title of the window tells it too: `Needs you: …`, `3 Claudes need you`, `Finished: …`, `2 Claudes finished`, or else the name of your session. There Finished goes away once you have looked at the answer. In the list it stays until `x`.

## Settings

This shows them all, each with what it can be:

```sh
claude-sidebar set
```

This changes one. An open list follows at once:

```sh
claude-sidebar set theme light
```

They are in `~/.config/claude-sidebar/settings`, one `name = value` on a line, which you can also edit yourself. A value that is not in this table counts as no choice.

| Name | Values, the default first | What it does |
| --- | --- | --- |
| `theme` | `dark`, `light`, `plain`, `none` | The colours. `plain` uses the 16 colours of your own terminal. Needs you is yellow there and Paused is white, and the only filled areas are that label and, in the List and For you, the row that the keyboard is on. `none` uses no colour at all. With the variable `NO_COLOR` set you also get `none`, unless you chose a theme here. |
| `motion` | `lively`, `calm`, `still` | How much the figures move. `still` stops all of it. |
| `ends` | `auto`, `round`, `square` | The ends of the coloured labels, such as Needs you. See below. |
| `for_you` | `off`, `on` | Whether each Claude is told to leave you a list. See [For you](#for-you). |

**Round ends.** Round ends are two special signs that not every terminal can draw. `auto` uses them in Ghostty, kitty, WezTerm, iTerm2 and the terminal of GNOME, and square ends everywhere else. With `claude-sidebar list` in a terminal of its own it knows only Ghostty and kitty. If you see two wrong letters at the ends of a label, set `ends = square`. An iTerm2 older than 3.5.0 needs that.

**Light.** `light` changes only the sidebar. The bar at the bottom from the look, and the Claude menu, stay dark, so together they make a mixed screen.

## What it knows and what it cannot know

Everything in the list comes from Claude Code, tmux or Git. No model writes a summary, so some things are less than you may expect:

- **`It did` and `Open` are not summaries.** They are the start of the answer, and the lines with `ask` that a Claude left for you or the step of its task list that it is at. While it works, `It did` has its finished steps, or something like `edited 3 files, ran 2 commands`.
- **Steps such as `2 of 5`** are there only when that Claude keeps a task list. Many conversations have none.
- **The size, such as `4 files +120 −31`, is the change of the whole folder.** It counts from your first request after you last checked its work. When you send more requests without pressing `x`, it covers them all. Your own edits count too, and so do those of another Claude in the same folder. Then the row says `same folder as` and names it. There is no size outside Git, after a change of branch, with more than 200 files that Git does not know, or when Git takes longer than ten seconds.
- **Paused** is shown only while Claude Code itself says at the bottom of its screen that it waits for the limit and goes on. Any other stop at a limit is Needs you, so that nobody waits unseen.
- **The request in quotes is sometimes not yours.** A message from another session, or a report of a helper, can stand there, because Claude Code does not say who wrote it. A turn that a Claude planned for itself is kept apart, so that it does not look like something you asked. The other way round, a request of yours of more than 1000 signs that begins with the same 1000 signs as one that this Claude has planned is taken for the planned one, and is not shown.
- **A plan that Claude Code shows in its own sidebar** is not seen as Needs you.
- **`Context`** and the usage limits come from the status line of [the look](../look/README.md). Without it they are not shown. `Context` is there only when you have a single Claude.

## How it works

- **The hook:** Claude Code runs `claude-sidebar hook` when something happens. That stores the status on the pane of that Claude, as tmux options that start with `@claude_`, and what it is doing in a small file. When the pane is gone, so is its status. Claude does not wait for the hook that runs before each tool; for the others it does.
- **The list:** `claude-sidebar list` looks at tmux once a second and draws. When you switch tabs, tmux tells it to look at once.
- **Two files:** `claude-sidebar` is the program. `claude-sidebar-views.py` next to it draws everything. They need the same version, and the installer puts both in `~/.local/bin`. When they do not fit together the list says `Update not complete. Run the installer again.`
- **What is kept:** `~/.local/state/claude-sidebar`, with a folder for each tmux server and in it `for-you.json`. Only you can read it. It has short texts of your requests and of the answers. Uninstalling deletes it, and your settings, for good.
- **The frame:** the sidebar is a second tmux around yours, with your page at the right. Closing the window only closes the view. Between the list and your page one column is left: tmux needs it for the line between two panes.
- **The changes:** at your request the program notes what the files are like, through a copy of Git's index. What you had staged stays as it is. The noted files are kept in the repository's own store, which Git cleans by itself.
- **`Ctrl+Shift+T`, `Ctrl+Tab` and `Ctrl+Shift+Tab`** work in two steps: Ghostty sends a code for the key, and tmux acts on it. So that `Ctrl+Shift+T` and `Ctrl+Shift+Tab` also arrive with a newer tmux, the installer switches on `extended-keys`, a tmux setting, where it is off.
- **What the installer changes:** it adds lines to your settings of tmux and Ghostty, and hooks to the settings of Claude Code: in `~/.claude`, or in the folder that the variable `CLAUDE_CONFIG_DIR` of your shell names. It says so when that variable names a folder that it cannot use, or when the settings of Claude Code name another one. Uninstalling takes the hooks out of every folder that it put them in. A line, key or hook of your own that only names the sidebar stays, and uninstalling says which those are. Every file is copied to the backups first. Two of the lines for Ghostty change something outside the sidebar too: Ghostty no longer asks before it closes a window (`confirm-close-surface = false`), and on a Mac it quits when its last window is closed (`quit-after-last-window-closed = true`).
- **After an update:** `claude-sidebar reload` starts the open lists again, and `tmux source-file ~/.tmux.conf` loads the keys. Only if something still looks wrong after that, close the window (on a Mac, quit Ghostty) and open it again. If you had the version that had no `For you` yet, some letters in the list do something else now: `x` marks work as checked (`X` closes), `d` shows the changes, `n` goes to the next who needs you, and `s` makes a session. Work that finished before the update is kept as work to check, but for answers that you had already looked at: those stay Your turn.

For scripts, and for the other parts of this kit:

| Command | What it does |
| --- | --- |
| `claude-sidebar watch` | Prints the list as a line of JSON whenever it changes. The [top bar](../claude-topbar/README.md) uses it. |
| `claude-sidebar go ID` | Shows the Claude with this id from that list |
| `claude-sidebar next --say [CLIENT]` | Prints who is up next, and opens nothing: status, session, tab number, tab name and title, with a tab character between them. The status is `needs`, `done` (finished, and you have not looked at the answer) or `turn` (you looked but did not check, or you stopped it) |
| `claude-sidebar tab N [CLIENT]` | Opens tab N of the session you are in |
| `claude-sidebar draw` | Draws the list once from a moment, which is JSON on stdin. It reads nothing else and changes nothing. |

`CLIENT` is what tmux calls `#{client_tty}`; without it they take the window that you used last. `next --say` and `tab` always end well and print no error, because the menu and the keys rely on that.

`claude-sidebar draw --help` lists its options: the view, the size, the look, the movement, the row that the keyboard is on, and only words without colours. The pictures on this page were made with it:

```sh
python3 improvements/claude-sidebar/claude-sidebar draw --view overview --size 34x44 --text < improvements/claude-sidebar/tests/moments/ordinary.json
python3 improvements/claude-sidebar/claude-sidebar draw --view wide --size 110x34 --text < improvements/claude-sidebar/tests/moments/ordinary.json
python3 improvements/claude-sidebar/claude-sidebar draw --view overview --size 34x36 --cursor %4 --text < improvements/claude-sidebar/tests/moments/back.json
```

## Why it is the way it is

- **A fixed list, not a popup:** a popup is easily forgotten.
- **Words with every colour and figure:** you do not have to learn what an icon means.
- **Finished until you check it, not until you see it:** an answer that you only glanced at is easily lost.
- **Closing asks in the list itself:** the question stays beside the row it is about.
- **`u` and not `g` for up next:** tmux 3.8 uses `g` itself.
- **No hook names the tool `ExitPlanMode`:** that would switch off Claude's own screen for plans.
- **Ghostty's own keys for a new tab and a split are taken over on Linux:** such a tab would open without the sidebar, and what runs in it would end with the window.

## Trying it without installing

An ordinary moment, for 30 seconds; twelve Claudes, until you end it; and the ordinary moment again with other settings:

```sh
python3 improvements/claude-sidebar/tests/demo.py
python3 improvements/claude-sidebar/tests/demo.py busy --seconds 0
python3 improvements/claude-sidebar/tests/demo.py --set theme=light --set motion=calm
```

This shows the real list at work, in the terminal you are in, with small stand-ins in place of Claudes. No Claude is started. The moments are `ordinary`, `busy`, `one`, `quiet`, `limit` and `back`; `demo.py list` prints them. `--seconds N` says how long it stays, and 0 means until you end it. `--set NAME=VALUE` gives it a setting from the table above.

It makes a home folder of its own below `/tmp` and starts a tmux of its own there, so nothing of yours is touched. In it, `Ctrl-b a` brings the keyboard to the list. To end it, press `Esc`, then `Ctrl-b` and `q`. If you start it inside a tmux that also has the prefix `Ctrl-b`, as in a Ghostty window with this kit installed, press `Ctrl-b` twice each time, because the first one goes to your own tmux. At the end it removes everything it made and says so. Should a folder `/tmp/sidebar-demo-…` stay behind, for example because the demo was ended by force, you can delete it. It needs Python 3.9, tmux and Git.

## Known limits

- A row can move by one column or one row when `9m` becomes `10m`, because the longer time needs the room.
- A name that is too long for its row is cut, as in `architecture-overv…`, wherever the list has no row left over, and in a list that scrolls. Other things get a free row first, so a taller window can cut a name that a lower one shows whole. In a low window a long name can stay cut although there is one free row above the keys at the bottom.
- Some vowel signs of Indian scripts are measured one column wrong. Two versions of tmux do not agree on their width, so in such a row the time can stand a little to the left.
- A list whose window was closed ends by itself, after 13 seconds at the latest.
- Two tmux servers have two lists, and a note in one is not in the other.
- Nobody has tried it in a real window on a Mac, or with another agent than Claude Code.

## Requirements

- **tmux 3.4 or newer.**
- **Python 3.9 or newer.** The installer writes the path of one into the first line of the program: the one that is already named there, else `/usr/bin/python3`, else the first `python3` that is not in an environment of Python or conda and has no space in its path.
- **Claude Code 2.1.353 or newer.** With an older one the installer stops and says so. Without Claude Code the list stays empty.
- **Ghostty 1.3 or newer**, if you use Ghostty. Without it the sidebar does not open by itself, and there are no notifications yet.
- **Git**, for the size of a change and for `d`. Everything else works without it, and `./install check` does not look for it.
- **`~/.local/bin` on your PATH**, the list of folders in which your terminal looks for a program, so that you can type `claude-sidebar`. If it is not there, put this line at the end of `~/.zshrc` (for zsh, as on a Mac) or `~/.bashrc` (for bash), and open a new terminal:

  ```sh
  export PATH="$HOME/.local/bin:$PATH"
  ```

`./install check` tests all of these but Git, and says how to mend what is missing.

## Tested on

| Where | The sidebar's checks | When |
| --- | --- | --- |
| A laptop with Ubuntu 24.04, tmux 3.4, Python 3.12 | 1683 pass | 31 Dec 2026 |
| The container `tests/mac-like.Dockerfile`: tmux 3.8a, Python 3.9 | 1678 pass. The others cannot be done there, because something that they need is missing or in another place. | 31 Dec 2026 |
| GitHub's Ubuntu 24.04, tmux 3.4, Python 3.12 | 1682 pass (commit a124f0d) | 31 Dec 2026 |
| GitHub's container with the newer tmux | 1678 pass (commit a124f0d) | 31 Dec 2026 |
| GitHub's Mac: macOS 26 on Apple's own chip, tmux 3.8a, Python 3.9.6 | 1676 pass, **3 fail** (commit a124f0d), all of the group `demo`: `those keys end it from the whole window too`, `and after Ctrl-b, a the key f shows the whole window there` and `nor when its list ends later than its tmux, and only then writes when it was last used: the demo waits for it`. See the next section. | 31 Dec 2026 |

GitHub's computers have no real terminal window and no real Claude Code. So these runs say nothing about how a real window looks, or how a real Claude Code behaves there. The numbers on GitHub are lower because those runs are older than the last checks, and because a few checks are left out where something that they need is missing.

## Open on a Mac

This part is for the Claude that mends this on a real Mac, with the person beside it.

**What fails.** Checks of the sidebar's suite, all in the group `demo` of `tests/run.py`, on GitHub's Mac:

1. `those keys end it from the whole window too`
2. `--set gives the list a setting before it starts: the light look, and round label ends`
3. `and after Ctrl-b, a the key f shows the whole window there`
4. `nor when its list ends later than its tmux, and only then writes when it was last used: the demo waits for it`

The first and the third failed in the last five runs, the second only at 683c9ba, and the fourth in the last two: step 4 below is about it. The first three run `tests/demo.py` in a terminal that the check makes itself, a pseudo-terminal without a window. They press `Ctrl-b` and then `a`, and wait until the demo's own tmux says that the list has the keyboard. On GitHub's Mac it never said so. The third check shares its demo with the second. Once that demo left its folder `/tmp/sidebar-demo-…` behind, and this is what the second one failed on. That happened on Linux too, and is mended since: step 4 below says how. Everything else passes there. Nobody has run the kit on a real Mac yet, so it is not known whether a person there would meet this.

**What each run on GitHub's Mac showed** (the last two on 31 Dec 2026, the others on 30 Dec):

| Run | What happened |
| --- | --- |
| e8612ef, 09:17 | Two checks pressed `f` a fixed second after `Ctrl-b a`. The whole window never came. |
| 059b352, 16:15 | The checks waited for the demo's tmux to say that the list had the keyboard. It never did, so `f` was never pressed, and the demo ran to its own end. |
| 683c9ba, 17:16 | The same. A demo that ended by itself after `Ctrl-b a` left its folder in `/tmp`, although it printed that everything was removed. The last rows of the list still said `Ctrl-b a  keys to this list`, which the list shows while the keyboard is elsewhere. |
| bb972d9, 18:56 | The checks printed a report. It says why the keyboard does not arrive: see below. No folder was left this time. |
| 1fc9af2, 23:44 | The same hang and the same report, but the command of the key now ends with status 0. |
| 70257a0, 02:54 | The same two checks failed, and the fourth one, which that commit had made stricter. |
| a124f0d, 04:38 | The same three checks failed. The fourth now said how far it came: the frame's tmux stopped answering there too. Step 4 below has its words. |

The report is in the log of the run at 1fc9af2: number 52782730941 of the workflow `check` (`.github/workflows/check.yml`), in the Mac's job, step `Sidebar`. The workflow can also be started by hand, under Actions on GitHub.

**What that report says.** It was the same at bb972d9 and at 1fc9af2, but for the last point. The demo has two tmux servers: the one of the page, and the one around the list and the page. This page calls that second one the frame; its socket is called `sidebar-demo-<number>-frame`. In both demos:

- The frame's server answered just after `Ctrl-b a`, and then stopped. Every command to it (`list-panes`, `list-clients`) timed out after 5 seconds. In the first demo it answered once more, about 50 seconds later: the page still had the keyboard. Then it stopped answering again. At the end of the demo it did obey `kill-server`.
- The page's server kept answering. It had one client, with the prefix `C-b` and the key bound as it should be.
- The command of the key, run by the check itself ten seconds later, ended at bb972d9 with a Python traceback: `subprocess.TimeoutExpired`, because the frame's server did not answer `list-panes`. That small fault is mended, and at 1fc9af2 the command ended with status 0 there: when that server does not answer, the key now ends after five seconds and shows `The sidebar did not answer. Press the keys again.` in your tmux. `claude-sidebar`, `reload` and `go` end with one sentence too, or go on without it. It was not the reason why the server hangs.

So the key is delivered. The keyboard does not arrive because the frame's tmux does not answer the command that would move it. **Why that server stops answering is not known.**

**What is ruled out:**

- *The prefix.* The check `with --seconds 0 it stays until the key that it names` presses `Ctrl-b` and `q` in the same way, and it passes there.
- *The key itself.* It is bound as it should be. In the group `manage`, the check `prefix, a moves the keyboard in, on whoever needs you` passes on the same Mac. That group runs the list in a terminal made of tmux, with the prefix `Ctrl-a`. The demo runs in a bare pseudo-terminal, with the prefix `Ctrl-b`.
- *The load of one other group.* The group `ending`, which starts hundreds of lists, has run alone since 683c9ba, and the checks still fail.

**What is not ruled out:**

- It is the pseudo-terminal of the check, and it would not happen in a real window. That terminal answers none of the questions that tmux puts to a terminal. A terminal made of tmux does, and so does Ghostty. The hang was seen only in the demo, so a real window may well be fine, but nobody has seen that.
- What the two panes of the frame showed, and whether the first run of the key's command got as far as moving the keyboard, is not known: those questions timed out too.

**How the key works.** `tmux.conf` in this folder binds it:

```
bind -N "Claude sidebar: keyboard to the list, and back" a run-shell -b "$HOME/.local/bin/claude-sidebar focus #{client_tty}"
```

`focus()` in `claude-sidebar` asks the tmux around the sidebar (the frame) for its panes. It takes the window in which your page has the terminal that it was given: `pane_tty` has to equal `client_tty`. There it runs `select-pane` on the pane of the list, and sends the list the sign that the keyboard came. When it finds no such window it shows `The sidebar is not open here. Run: claude-sidebar`.

**What to try first:**

1. Run the demo in a real window without tmux, such as one of Terminal.app: `echo $TMUX` prints an empty line there. Inside a tmux with the prefix `Ctrl-b`, that tmux takes the key, and the demo looks broken in exactly this way although nothing is. The command is `python3 improvements/claude-sidebar/tests/demo.py`. Press `Ctrl-b` and then `a`. When the keyboard is in the list, the row `Ctrl-b a  keys to this list` goes away and one row is marked. `f` then shows the whole window. End the demo with `Esc`, then `Ctrl-b` and `q`. After that, `ls -d /tmp/sidebar-demo-*` should find nothing. If all this works, the fault is in the check's own terminal, and the checks are what to mend. With the kit installed, also try the prefix and then `a` in Ghostty itself: that is the same key in a real window.
2. Run the group alone: `python3 improvements/claude-sidebar/tests/run.py demo`. A check that fails prints a report: what the demo's tmux said about the keyboard over time, the panes and clients of both its tmux servers, the prefix and the key as they are bound, what the list and the page showed, what the command of the key printed when the check ran it itself, and what the demo left in its folder.
3. If the key does not work in the real window, find out whether the frame's server answers. Start the demo with `--seconds 0`, again in a window without tmux, and use a second terminal. The sockets, the files through which a tmux is reached, are in `/tmp/sidebar-demo-*/tmux-*/`. The one whose name ends in `-frame` is the tmux around the sidebar; the other is the page's:

   ```sh
   tmux -S PAGE_SOCKET list-clients -F '#{client_tty}'
   tmux -S FRAME_SOCKET list-panes -a -F '#{pane_tty} #{pane_active} #{pane_start_command}'
   ```

   When both answer, the terminal in the first answer has to be the `pane_tty` of the pane that is not the list. When the second one does not answer, look at its process. This prints a line for each process that has to do with it:

   ```sh
   ps -A -ww -o pid,ppid,stat,%cpu,command | grep '[s]idebar-demo-.*-frame'
   ```

   There are at least two: the server, and the program that shows it in your window, with the same command. While the server does not answer there is also a command of the list that waits for it, with a new id every few seconds. The server is the one with 1 under `PPID`, the second number, because it cut itself loose from the program that started it.

   The fourth, `%CPU`, says whether it spins or waits. `sample`, which comes with macOS, says where it is stuck:

   ```sh
   sample SERVER_ID 5
   ```

4. The folder that stayed behind is a fault of its own. A list that was used writes the time of its last use when it ends (`keep_used()`). When its tmux answers late, that came after the demo had removed its folder, and made the folder again, with only `for-you.json` in it. The demo now waits for its programs to end before it removes the folder, for 15 seconds at most. A check, the fourth in the list above, slows a tmux down to show this. It passed on GitHub's Mac at 1fc9af2. 70257a0 made it stricter, and in that form it passes on Linux and failed there: it did not come to its last step within 90 seconds, so the demo ended by itself, and nothing was left behind. At every step it asks the frame's tmux. Since a124f0d the check says how far it came when it fails: which of its three steps was the last, how often it asked the frame's tmux and how often that answered, and how often the list had looked. On GitHub's Mac it said: `step 2 of 3 was the last ([…, 11]): its tmux was asked 14 times with the page on screen and answered 3 of them; the list had looked 11 times by then`. On Linux the same check asks some 280 times in that time and gets an answer each time. A question without an answer waits 5 seconds, which fits 11 of them in a demo of 90 seconds. So the frame's tmux stops answering in this check too, and here nobody presses `Ctrl-b a`: a space is typed in the page, nothing else. The hang does not need that key. If a folder still stays behind, `ls -R /tmp/sidebar-demo-*` shows what was written.

The checks stay in the suite, and they stay red on GitHub's Mac until this is mended.

### The first real window on a Mac

Nobody has seen these on a Mac yet. After `./install`, quit Ghostty completely, open it again, and look at each with the person:

- **The looks:** `claude-sidebar set theme light`, then `plain`, then `dark`. The open list follows at once.
- **The round ends of the labels:** `Needs you` on orange has a round end at both sides, and no wrong letters.
- **The figures and their movement:** send a message to a Claude. Its figure in the Overview works at a laptop, and gets up when it finishes.
- **The keys:** the prefix and then `a`, and then every key in the table under [Keys and mouse](#keys-and-mouse).
- **The mouse:** a click on a Claude opens it, a right-click asks before it closes, the wheel scrolls.
- **Notifications:** allow Ghostty to notify in System Settings. Then switch to another app, once while a Claude works until it finishes, and once until it asks for a permission.
- **The bar across the top:** the three views, the counts, the date and the time. A click on a name opens that view.
- **The whole window:** `f` in the list, and `f` again.
- **Leaving and coming back:** close the window and open Ghostty again. The tabs and Claudes are still there.

## Checking it

From the top of this repo, everything:

```sh
python3 improvements/claude-sidebar/tests/run.py
```

Or only some groups. A wrong name lists them all:

```sh
python3 improvements/claude-sidebar/tests/run.py install store
```

It takes about three minutes on a laptop, four to five in the container, and longer on a slow computer. Everything happens in temporary home folders, on tmux servers of its own and with a stand-in for Claude Code, so nothing of yours is touched. One group, `ending`, runs alone at the end, because it starts hundreds of lists at once.

The other parts of this kit have checks of their own, at `improvements/NAME/tests/run.py`. Run them one after the other:

| NAME | Takes about |
| --- | --- |
| `look` | half a minute |
| `claude-comeback` | one minute |
| `claude-menu` | a minute and three quarters |
| `terminal-fixes` | fifteen seconds |

**Never start `run.py` of `claude-topbar`:** it starts a hidden desktop, which can crash the one you work in. Run `improvements/claude-topbar/tests/without_desktop.py` instead. It takes a second or two.

The checks play Claude and Ghostty, so try both for real once as well (only one check of `look` starts the Ghostty that you have, without a window, to ask whether it accepts our lines): see step 6 in [CLAUDE.md](../../CLAUDE.md).

After a change to the keys, also run the checks in the container. It is Linux set up like a Mac, with a newer tmux and the oldest Python:

```sh
docker build -t sidebar-maclike - < improvements/claude-sidebar/tests/mac-like.Dockerfile
docker run --rm --init -v "$PWD:/repo:ro" sidebar-maclike python3 /repo/improvements/claude-sidebar/tests/run.py
```
