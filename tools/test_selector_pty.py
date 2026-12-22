"""伪终端测试仪表盘版选择器。"""

import os
import pty
import sys
import time

sys.path.insert(0, "/workspace")

from devclean.cli.select import select_items
from devclean.core.models import Category, Risk, ScanItem

GB = 1024 ** 3
MB = 1024 ** 2

ITEMS = [
    ScanItem(Category.SYSTEM, "用户临时文件", r"C:\Users\me\AppData\Local\Temp", 456 * MB, Risk.SAFE, True),
    ScanItem(Category.SYSTEM, "Windows 更新缓存", r"C:\Windows\SoftwareDistribution\Download", 780 * MB, Risk.WARN, False),
    ScanItem(Category.SYSTEM, "崩溃转储", r"C:\Users\me\AppData\Local\CrashDumps", 12 * MB, Risk.SAFE, True),
    ScanItem(Category.DEV_DEPS, "node_modules", r"D:\projects\a\node_modules", int(1.2 * GB), Risk.SAFE, True),
    ScanItem(Category.DEV_DEPS, "node_modules", r"D:\projects\active-b\node_modules", int(2.1 * GB), Risk.ACTIVE, False),
    ScanItem(Category.DEV_DEPS, ".venv", r"D:\projects\c\.venv", 340 * MB, Risk.SAFE, True),
    ScanItem(Category.DEV_DEPS, "target", r"D:\projects\active-d\target", int(3.8 * GB), Risk.ACTIVE, False),
]


def child_main():
    selection = select_items(ITEMS, title="选择要清理的项目")
    sys.stdout.write("\nRESULT count=%d bytes=%d cancelled=%s\n" % (
        selection.count, selection.total_bytes, selection.cancelled))
    for item in selection.items:
        sys.stdout.write("PICKED " + item.label + "\n")
    sys.stdout.flush()


def run(keys, delay=0.8, columns=120, rows=34):
    pid, fd = pty.fork()
    if pid == 0:
        import fcntl
        import struct
        import termios
        fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack('HHHH', rows, columns, 0, 0))
        child_main()
        os._exit(0)
    time.sleep(delay)
    for key in keys:
        os.write(fd, key)
        time.sleep(0.3)
    time.sleep(delay)
    out = b""
    try:
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            out += chunk
    except OSError:
        pass
    os.waitpid(pid, 0)
    return out.decode('utf-8', 'replace')


print('=== 场景A：直接回车 ===')
text = run([b'\r'])
print([l for l in text.splitlines() if l.startswith(('RESULT', 'PICKED'))])

print()
print('=== 场景B：下移 + 空格 + 回车 ===')
text = run([b'\x1b[B', b' ', b'\r'])
print([l for l in text.splitlines() if l.startswith(('RESULT', 'PICKED'))])

print()
print('=== 场景C：a 全选 + 回车 ===')
text = run([b'a', b'\r'])
print([l for l in text.splitlines() if l.startswith(('RESULT', 'PICKED'))])

print()
print('=== 渲染快照（最后一帧，去掉 ANSI） ===')
import re
text = run([b'\x1b'])
plain = re.sub(r'\x1b\[[0-9;?]*[a-zA-Z]', '', text)
lines = [l for l in plain.splitlines() if l.strip()]
print('\n'.join(lines[-26:]))
