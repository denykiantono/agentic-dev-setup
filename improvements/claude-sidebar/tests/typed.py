"""Stands in for a program in your tmux: writes every byte it receives to a file."""
import os, sys, tty

tty.setraw(0)
os.write(1, b"\x1b[?2004h\x1b[38;2;1;2;3mCOLOUR\x1b[0m READY\r\n" + (b"\x1b[?1000h\x1b[?1006h" if len(sys.argv) > 2 else b""))
with open(sys.argv[1], "ab", 0) as f:
    while True:
        data = os.read(0, 4096)
        if not data:
            break
        f.write(data)
