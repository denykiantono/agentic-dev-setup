# Terminal setup specification for an AI agent

This file is the rebuild specification for the user's terminal workflow. The companion human guide is [GUIDE.md](GUIDE.md). Implement the desired behavior on the target device; adapt package names and binary paths to its OS and architecture. Preserve unrelated existing configuration and make a backup before editing dotfiles.

[tmux.conf](tmux.conf) and [ghostty.conf](ghostty.conf) hold the settings in use on 2026-12-19. They are newer than the excerpts below and add Shift+Enter support, faster scrolling, and sessions that are restored after a restart (the tmux plugins need `git clone https://github.com/tmux-plugins/tpm ~/.tmux/plugins/tpm`, then the prefix and `I`). Merge them into existing files; do not copy over them. The Claude sidebar adds its own lines with `./install`.

## User preferences that determine the design

- Use **Zsh** with the user's existing Oh My Zsh and Powerlevel10k when present. Use **Neovim** as `EDITOR` and `VISUAL`.
- Use **tmux**, with **Ctrl-A** as its prefix. Sessions are named manually for the task. Multiple tmux sessions may work in the same repository. Do **not** recreate the old repo-named `work` function or make Zellij the default.
- Keep Codex and OpenCode available if installed, and provide an `ai` chooser for whichever agents are present. Authentication belongs to the user; do not copy credentials from another machine.
- Make shell changes additive and idempotent. Keep a backup of every dotfile you edit. Do not overwrite existing Git identity or aliases.
- The current machine is Ubuntu 24.04 x86_64 with Ghostty, Zsh, Oh My Zsh, Powerlevel10k, Neovim, Codex, and OpenCode. On another device, detect what is already installed before acting.

## Active tools to install

| Command | Package or upstream project | Purpose | Version on this machine, 2026-09-26 |
| --- | --- | --- | --- |
| `fzf` | `junegunn/fzf` | Fuzzy history, files, directories, menus | 0.74.4 |
| `fd` | `fd-find` / `sharkdp/fd` | Find file and directory names | 9.0.0 |
| `rg` | `ripgrep` / `BurntSushi/ripgrep` | Search file contents | 14.1.0 |
| `bat` | `sharkdp/bat` | Read files with syntax highlighting | 0.26.1 |
| `eza` | `eza-community/eza` | Listings and trees | 0.23.5 |
| `zoxide` | `ajeetdsouza/zoxide` | Learned directory jumps | 0.9.3 |
| `direnv` | `direnv/direnv` | Approved project environments | 2.32.1 |
| `delta` | `git-delta` / `dandavison/delta` | Git diff pager | 0.19.2 |
| `gh` | `cli/cli` | GitHub CLI | 2.45.0 |
| `lazygit` | `jesseduffield/lazygit` | Interactive Git interface | 0.65.1 |
| `tmux` | `tmux/tmux` | Persistent terminal sessions | 3.4 |

These versions record the existing machine; choose supported current releases when rebuilding, while preserving the commands and integrations below. Prefer the OS package manager when it provides the required feature. In particular, the selected `fzf` **must support `fzf --zsh`**. On Ubuntu, `fd-find` may install as `fdfind` and `bat` as `batcat`; expose them as `fd` and `bat` in `~/.local/bin`. Lazygit usually comes from its upstream release. Download binaries only from official project releases, use the correct architecture, and verify published checksums when provided.

If `sudo` is unavailable, install binaries under `~/.local/opt/terminal-kit` and expose commands via `~/.local/bin`. The current tmux is an Ubuntu package extracted with its `libevent-core` and `libutempter0` dependencies into that directory. Its `~/.local/bin/tmux` wrapper invokes the system dynamic loader with `--library-path` for those local libraries, avoiding a global `LD_LIBRARY_PATH`. A normal package-manager tmux install is simpler where permitted. Ensure `~/.local/bin` is on PATH in new terminals.

Install the two Zsh plugins from `zsh-users/zsh-autosuggestions` and `zsh-users/zsh-syntax-highlighting`, for example under `~/.oh-my-zsh/custom/plugins`. Load syntax highlighting **last**, after other line editor widgets.

## Shell behavior to reproduce

Keep the current `.zshrc` and append one guarded source line once:

```zsh
[[ -r "$HOME/.config/terminal-kit/init.zsh" ]] && source "$HOME/.config/terminal-kit/init.zsh"
```

Create `~/.config/terminal-kit/init.zsh` with the following behavior. This is the current configuration; adapt the `ai` menu if only one agent is installed.

```zsh
export EDITOR=nvim
export VISUAL=nvim

export FZF_DEFAULT_COMMAND='fd --type f --hidden --exclude .git'
export FZF_CTRL_T_COMMAND="$FZF_DEFAULT_COMMAND"
export FZF_ALT_C_COMMAND='fd --type d --hidden --exclude .git'
export FZF_DEFAULT_OPTS='--height=40% --layout=reverse --border'
source <(fzf --zsh)

eval "$(zoxide init zsh)"
eval "$(direnv hook zsh)"

alias ll='eza -lah --group-directories-first --git'
alias lt='eza --tree --level=2 --group-directories-first'
alias b='bat --paging=never'
alias lg='lazygit'

croot() {
  local root
  root=$(git rev-parse --show-toplevel 2>/dev/null) || return 1
  cd "$root"
}

pj() {
  local target
  target=$(fd --type d --max-depth 1 --absolute-path . "$HOME/Documents/dev" | fzf --prompt='Project> ' --preview='eza -la --group-directories-first {}') || return
  cd "$target"
}

ai() {
  local agent
  if [[ "$1" == codex || "$1" == opencode ]]; then
    agent=$1
    shift
  else
    agent=$(printf 'codex\nopencode\n' | fzf --prompt='AI> ' --height=10) || return
  fi
  command "$agent" "$@"
}

source "$HOME/.oh-my-zsh/custom/plugins/zsh-autosuggestions/zsh-autosuggestions.zsh"
source "$HOME/.oh-my-zsh/custom/plugins/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh"
```

The fzf bindings should provide **Ctrl-R** history search, **Ctrl-T** file insertion, and **Alt-C** directory changing. `z` and `zi` come from zoxide. `pj` assumes projects live directly under `~/Documents/dev`; adapt that path if the user moved the workspace. No `work` function is desired.

## tmux configuration

Create or carefully merge into `~/.tmux.conf`. Preserve other user settings. The essential prefix lines are:

```tmux
unbind C-b
set -g prefix C-a
bind C-a send-prefix
```

The third line makes **Ctrl-A twice** pass Ctrl-A to the program inside tmux, where it can still mean “beginning of line.” The desired native theme and usability settings are:

```tmux
set -g mouse on
set -g history-limit 50000
set -g base-index 1
setw -g pane-base-index 1
set -g renumber-windows on
set -g default-terminal "tmux-256color"
set -as terminal-features ",xterm-ghostty:RGB"

set -g status-style "bg=#1e1e2e,fg=#cdd6f4"
set -g status-left-length 30
set -g status-right-length 40
set -g status-left ' #[fg=#89b4fa,bold]#S #[default]'
set -g status-right ' #[fg=#a6adc8]%a %d %b %H:%M '
setw -g window-status-format ' #[fg=#a6adc8]#I:#W '
setw -g window-status-current-format '#[fg=#1e1e2e,bg=#89b4fa,bold] #I:#W #[default]'
set -g pane-border-style 'fg=#45475a'
set -g pane-active-border-style 'fg=#89b4fa'
```

Keep the Ghostty RGB line only if the target terminal uses `xterm-ghostty`; otherwise adapt it to the actual terminal. Ensure `tmux-256color` terminfo is available. Do not add a repo-based session launcher. The user starts sessions explicitly, for example `tmux new -s fix-login`.

## Git settings

Apply these settings without replacing unrelated `~/.gitconfig` contents:

```sh
git config --global core.pager delta
git config --global interactive.diffFilter 'delta --color-only'
git config --global delta.navigate true
git config --global delta.line-numbers true
git config --global merge.conflictStyle zdiff3
```

The Git identity and preexisting Git aliases belong to the user; preserve them.

## Finish and verify

1. Confirm a fresh Zsh session finds the active commands and functions, including `ai`, `pj`, and `croot`, and has the fzf key bindings. `work` should be absent.
2. Confirm tmux loads its config, uses `C-a` as prefix, has mouse enabled, and can create and reattach to a manually named session. Clean up any temporary session used for verification.
3. Confirm `git config --global --get core.pager` returns `delta`.
4. Show the user where to sign in to `gh`, Codex, and OpenCode if necessary; do not perform authentication on their behalf.
5. Keep a recovery note with the paths of backups and any user-local binaries that need manual updates.

The prior Zellij setup is retired. On the source machine, an exited `dev` session existed, so its binary was retained outside PATH solely for recovery. A new device does not need Zellij for this workflow.
