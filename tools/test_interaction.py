"""伪终端验证新交互：分组折叠 / 只看已选 / 翻页。

注意：必须持续读取 pty 主端，否则子进程写满缓冲区会阻塞，
按键也就处理不了。
"""
import fcntl, os, pty, signal, struct, sys, termios, threading, time
sys.path.insert(0, "/workspace")

from devclean.core.models import Category, Risk, ScanItem


def make_items(n=100):
    return [
        ScanItem(
            Category.DEV_DEPS,
            "node_modules",
            "D:/projects/proj-%03d/node_modules" % i,
            1024 * (i + 1),
            Risk.SAFE,
            True,
        )
        for i in range(n)
    ]


def run(child, steps, columns=110, rows=32):
    pid, fd = pty.fork()
    if pid == 0:
        fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
        os.environ["TERM"] = "xterm-256color"
        child()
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

    for delay, keys in steps:
        time.sleep(delay)
        for key in keys:
            os.write(fd, key)
            time.sleep(0.25)
    time.sleep(1.5)
    try:
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
    except OSError:
        pass
    t.join(timeout=1)
    return b"".join(chunks).decode("utf-8", "replace")


def child():
    from devclean.cli.dashboard import DashboardState
    from devclean.cli.app import DashboardApp

    state = DashboardState(phase="扫描中")
    items = make_items()

    def do_scan(progress):
        progress("开发者依赖", "D:/projects/proj-000/node_modules")
        time.sleep(0.2)
        return items

    app = DashboardApp(state, scan=do_scan, clean=lambda s: (0, 0, 0, []))

    log = []

    def snapshot(tag):
        log.append(
            "%-8s cursor=%-4d expanded=%-12s filter=%-6s visible=%d"
            % (
                tag,
                state.cursor,
                str(sorted(state.expanded)),
                str(state.filter_checked),
                len(app._visible_indices()),
            )
        )

    import threading

    def dump():
        time.sleep(2.0)
        snapshot("扫描后")
        time.sleep(1.2)
        snapshot("jj后")
        time.sleep(1.2)
        snapshot("e后")
        time.sleep(1.2)
        snapshot("f后")
        time.sleep(1.2)
        snapshot("PgDn后")
        with open("/tmp/inter_state.txt", "w") as f:
            f.write("\n".join(log))
    threading.Thread(target=dump, daemon=True).start()

    app.run()


steps = [
    (2.6, [b"j", b"j"]),
    (1.0, [b"e"]),
    (1.0, [b"f"]),
    (1.0, [b"\x1b[6~"]),
]
out = run(child, steps)
print(open("/tmp/inter_state.txt").read())
print("--- 屏幕含折叠提示:", "本组还有" in out)
print("--- 屏幕含 footer:", "只看已选" in out)
