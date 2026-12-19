# A stand-in for a Mac when there is none: Python 3.9, and the newest tmux in Homebrew's folder, not on PATH.
# From the top of this repo:
#   docker build -t sidebar-maclike - < improvements/claude-sidebar/tests/mac-like.Dockerfile
#   docker run --rm --init -v "$PWD:/repo:ro" sidebar-maclike python3 /repo/improvements/claude-sidebar/tests/run.py
FROM python:3.9-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends build-essential libevent-dev libncurses-dev libutf8proc-dev bison pkg-config curl ca-certificates procps zsh git ncurses-bin
RUN mkdir /src && curl -fsSL https://github.com/tmux/tmux/releases/download/3.8a/tmux-3.8a.tar.gz | tar xz -C /src --strip-components=1 \
 && cd /src && ./configure --prefix=/opt/homebrew --enable-utf8proc >/dev/null && make -j4 >/dev/null && make install >/dev/null && /opt/homebrew/bin/tmux -V
RUN ln -sf /usr/local/bin/python3 /usr/bin/python3 && mkdir -p /Users && useradd -m -d /Users/test -s /bin/zsh test
USER test
WORKDIR /Users/test
