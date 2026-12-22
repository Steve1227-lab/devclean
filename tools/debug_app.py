"""伪终端调试：把子进程 stderr 单独落盘。"""

import fcntl
import os
import pty
import signal
import struct
import sys
import termios
import time

sys.path.insert(0, "/workspace")

err_path = "/tmp/app_stderr.log"
pid, fd = pty.fork()
if pid == 0:
    fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 32, 110, 0, 0))
    os.environ["TERM"] = "xterm-256color"
    os.environ["LOCALAPPDATA"] = "/tmp/e2e2/Local"
    err = os.open(err_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
    os.dup2(err, 2)
    from devclean.cli.main import app
    app()
    os._exit(0)

time.sleep(4)
try:
    os.kill(pid, signal.SIGKILL)
except OSError:
    pass
try:
    os.waitpid(pid, 0)
except OSError:
    pass

print("=== stderr ===")
try:
    print(open(err_path, encoding="utf-8", errors="replace").read()[:3000])
except OSError as exc:
    print("读不到:", exc)
