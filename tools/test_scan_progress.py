"""伪终端验证扫描阶段的盘符 / 当前文件显示。"""

import fcntl
import os
import pty
import re
import signal
import struct
import sys
import termios
import time

sys.path.insert(0, "/workspace")


def run(wait=6.0, columns=110, rows=32):
    pid, fd = pty.fork()
    if pid == 0:
        fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
        os.environ["TERM"] = "xterm-256color"
        os.environ["LOCALAPPDATA"] = "/tmp/e2e2/Local"
        from devclean.cli.main import app
        app()
        os._exit(0)

    time.sleep(wait)
    out = b""
    deadline = time.time() + 2.0
    while time.time() < deadline:
        try:
            chunk = os.read(fd, 65536)
        except OSError:
            break
        if not chunk:
            break
        out += chunk
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass
    try:
        os.waitpid(pid, 0)
    except OSError:
        pass
    return out.decode("utf-8", "replace")


text = run()
plain = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", text)
lines = [l.rstrip() for l in plain.splitlines() if l.strip()]
drives = [l for l in lines if "正在扫描" in l]
currents = [l for l in lines if "当前" in l]
print("盘符帧数:", len(drives), "去重:", len(set(drives)))
for d in list(dict.fromkeys(drives))[:8]:
    print("  ", d)
print("当前文件帧数:", len(currents), "去重:", len(set(currents)))
for c in list(dict.fromkeys(currents))[:10]:
    print("  ", c)
print("最后一条当前:", currents[-1] if currents else "无")
