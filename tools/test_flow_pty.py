"""伪终端实测交互仪表盘：检查是否跳动、是否报错、流程是否走通。"""

import fcntl
import os
import pty
import re
import signal
import struct
import sys
import termios
import threading
import time

sys.path.insert(0, "/workspace")


def run(argv, keys, delay=4.0, columns=110, rows=32, kill_after=8.0):
    pid, fd = pty.fork()
    if pid == 0:
        fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
        os.environ["TERM"] = "xterm-256color"
        os.environ["LOCALAPPDATA"] = "/tmp/e2e2/Local"
        from devclean.cli.main import app
        app()
        os._exit(0)

    chunks = []

    def drain():
        while True:
            try:
                data = os.read(fd, 65536)
            except OSError:
                return
            if not data:
                return
            chunks.append(data)

    t = threading.Thread(target=drain, daemon=True)
    t.start()

    time.sleep(delay)
    for key in keys:
        os.write(fd, key)
        time.sleep(0.6)

    time.sleep(kill_after)
    try:
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
    except OSError:
        pass
    t.join(timeout=1)
    return b"".join(chunks).decode("utf-8", "replace")


text = run(["clean"], [b" ", b"\r", b"y"])
plain = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", text)

print("=== 是否含报错 ===")
errors = [
    line
    for line in plain.splitlines()
    if any(
        kw in line
        for kw in ("Traceback", "Error", "error:", "Exception", "Warning")
    )
]
print(errors[:10] if errors else "无报错")

print()
print("=== 关键节点是否出现 ===")
for kw in ("正在扫描", "当前", "系统常规垃圾", "开发者依赖", "即将清理", "确认执行", "清理完成", "释放空间", "撤销"):
    print("  %-8s %s" % (kw, "✔" if kw in plain else "✘"))

print()
print("=== 画面行数（判断是否滚屏） ===")
lines = plain.splitlines()
print("总行数:", len(lines))
