"""Small interactive TTY process for transport tests; no model requests."""
import os
import sys
import termios
import tty

assert all(os.isatty(fd) for fd in (0, 1, 2))
assert os.tcgetpgrp(0) == os.getpgrp()
assert "-p" not in sys.argv and "--output-format" not in sys.argv
assert "--max-turns" not in sys.argv
prompt = sys.argv[sys.argv.index("--") + 1]
assert os.environ.get("CLAUDE_CODE_NO_FLICKER") in {"0", "1"}
if prompt == "mouse-test":
    previous = termios.tcgetattr(0)
    tty.setraw(0)
    try:
        os.write(1, b"\x1b[?1049h\x1b[?1003h\x1b[?1006hMouse test ready\r\n")
        while data := os.read(0, 32768):
            if data == b"Q":
                break
            if data == b"L":
                os.write(1, b"\x1b[?1006lLegacy mouse ready\r\n")
            else:
                os.write(1, b"BYTES:" + data.hex().encode() + b"\r\n")
    finally:
        os.write(1, b"\x1b[?1003l\x1b[?1006l\x1b[?1049l")
        termios.tcsetattr(0, termios.TCSANOW, previous)
    for index in range(100):
        print(f"Scrollback line {index}")
print("\x1b[2J\x1b[H\x1b[34mClaude CLI test\x1b[0m", flush=True)
print("Prompt: " + prompt, flush=True)
if prompt == "overflow":
    print("x" * 2000000, flush=True)
    sys.exit(0)
if prompt == "fail":
    sys.exit(1)
while True:
    print("❯ ", end="", flush=True)
    line = sys.stdin.readline()
    if not line or line.strip() == "/exit":
        print("Session ended", flush=True)
        break
    if line.strip() == "/size":
        rows, cols = termios.tcgetwinsize(0)
        print(f"size={cols}x{rows}", flush=True)
    else:
        print("reply: " + line.strip(), flush=True)
