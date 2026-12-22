"""验证：扫描阶段「当前文件」是否真的逐条动态刷新（持续读取 pty，避免缓冲区堵死）。"""
import fcntl, os, pty, re, signal, struct, sys, termios, threading, time
sys.path.insert(0, "/workspace")


def run(child, wait=6.0, columns=110, rows=32):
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
    time.sleep(wait)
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

    def do_scan(progress):
        for i in range(40):
            progress("系统垃圾", "C:\\Users\\test\\AppData\\Local\\Temp\\file-%02d.tmp" % i)
            time.sleep(0.05)
        return []

    app = DashboardApp(state, scan=do_scan, clean=lambda s: (0, 0, 0, []))
    app.run()


out = run(child)
print("raw len:", len(out))
found = sorted(set(re.findall(r"file-\d+", out)))
print("上屏的不同路径数:", len(found))
print(found)
