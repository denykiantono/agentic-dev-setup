# My terminal workflow

This guide describes the terminal setup on this Ubuntu machine and how to use it in day-to-day engineering work. Open a new terminal after configuration changes.

## A good starting routine

1. Run `pj` to pick a project under `~/Documents/dev`, or `cd` to any other project.
2. Start a tmux session named for the **work**, such as `tmux new -s fix-login`. You can have several sessions in the same repository.
3. Keep an editor in one pane, `ai` in another, and a server or logs in a third.
4. Use `rg`, `fd`, and `bat` to explore. Review changes with `git diff` or `lg`.
5. Detach with **Ctrl-A, then D**. Return later with `tmux attach -t fix-login`.

The `ai` command lets you choose between the already installed Codex and OpenCode. `ai codex` and `ai opencode` skip the menu. They start in your current directory, so enter the intended project first.

## What was installed, and why

| Tool | What it gives you | Try this |
| --- | --- | --- |
| **fzf** | Fuzzy search in command history, file paths, directories, and custom menus | **Ctrl-R**, **Ctrl-T**, **Alt-C** |
| **fd** | Fast file and directory name search that respects ignore files | `fd config` |
| **ripgrep (`rg`)** | Fast search inside files, also respecting ignore files | `rg 'TODO'` |
| **bat** | Syntax highlighting, line numbers, and Git change markers while reading files | `bat src/app.py`; `b src/app.py` disables paging |
| **eza** | Clear file listings, Git status, and tree views | `ll`; `lt` |
| **zoxide** | Learns directories you visit and jumps back by a fragment of their names | `z project`; `zi` for a picker |
| **direnv** | Loads project-specific environment variables when you enter an approved directory | `direnv allow` after creating `.envrc` |
| **Delta** | Easier-to-read `git diff`, with syntax highlighting, line numbers, and section navigation | `git diff`; use `n`/`N` in its pager |
| **GitHub CLI (`gh`)** | Pull requests, issues, and repository tasks from the terminal | `gh auth login`, then `gh pr status` |
| **Lazygit** | Interactive Git review and staging | `lg` |
| **tmux** | Named, persistent terminal sessions with windows and panes | `tmux new -s feature-name` |

Zsh also has **autosuggestions** from your command history and **syntax highlighting** while you type. Press the right arrow to accept a suggestion. Your existing Oh My Zsh, Powerlevel10k prompt, Neovim, Codex, and OpenCode remain part of the workflow.

## Fast navigation and search

- **Ctrl-R** searches command history. Type a few letters, choose a result, and press Enter.
- **Ctrl-T** inserts a selected file path into the command you are typing.
- **Alt-C** changes to a selected directory.
- `z fragment` jumps to a directory you have visited before. `zi` opens an interactive list of learned directories.
- `pj` chooses one of the top-level project folders under `~/Documents/dev`.
- `croot` changes to the root of the current Git repository.
- `fd name` finds filenames; `rg text` finds text within files. Both skip ignored files by default. Add `--hidden` or the relevant unrestricted option when you deliberately need ignored content.

Example: from a repository, run `rg 'payment_status'`, open a result with `nvim path/to/file`, then use `git diff` to review your edit.

## tmux, with Ctrl-A as the prefix

The tmux prefix is **Ctrl-A**. Press it, release it, then press the command key:

| Action | Keys or command |
| --- | --- |
| Start a session with your own name | `tmux new -s fix-login` |
| List sessions | `tmux ls` |
| Reattach | `tmux attach -t fix-login` |
| Detach and leave programs running | **Ctrl-A**, then **D** |
| New window | **Ctrl-A**, then **C** |
| Split into left and right panes | **Ctrl-A**, then **%** |
| Split into top and bottom panes | **Ctrl-A**, then **"** |
| Move between panes | **Ctrl-A**, then an arrow key |
| Zoom or unzoom the current pane | **Ctrl-A**, then **Z** |
| Rename the current session | **Ctrl-A**, then **$** |

The status bar shows the session name, active window, and time. Window and pane numbers start at **1**, and window numbers close gaps when a window is removed. Mouse support is on, scrollback holds 50,000 lines, and Ghostty gets true color. tmux uses its own session names; there is no repo-based `work` shortcut.

**Ctrl-A normally moves to the beginning of a shell command.** Inside tmux, press **Ctrl-A twice** to send that key to the shell or an app. Outside tmux, Ctrl-A behaves normally.

## Git and AI review loop

For an AI-assisted change, start the agent from the right project with `ai`, keep it in a tmux pane, and use another pane for your own review. `git diff` uses Delta; `lg` gives you an interactive Git view. `gh` helps when you are ready to inspect a pull request. Git's `zdiff3` conflict style includes the shared base in merge conflicts, making the conflicting changes easier to compare.

Useful aliases: `ll` is a detailed file listing with Git status, `lt` is a two-level tree, `b` is `bat` without a pager, and `lg` opens Lazygit. Existing Git aliases such as `git st` and `git sw` remain available.

## Project environments and setup notes

`direnv` reads `.envrc` only after you approve that file with `direnv allow`. This is useful for a project's PATH, SDK selection, or local environment variables. Review a project's `.envrc` before allowing it.

The added shell configuration lives in `~/.config/terminal-kit/init.zsh`; `~/.zshrc` sources it. tmux settings live in `~/.tmux.conf`. Git's Delta settings live in `~/.gitconfig`. The installed command files are under `~/.local/opt/terminal-kit`, exposed through `~/.local/bin`. The original Zsh and Git configs were backed up under the directory pointed to by `~/.local/share/terminal-kit/latest-backup`.

These user-local installs are outside APT's installed package database, so they need manual updates. GitHub CLI needs `gh auth login` on each new machine. AI tools likewise need their own sign-in. A retired Zellij binary is kept outside PATH solely to recover an older exited `dev` session.

For rebuilding this setup on another device, give the AI agent [README.md](README.md).
