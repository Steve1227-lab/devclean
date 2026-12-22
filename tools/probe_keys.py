"""诊断：pty 里按键到底有没有进到 prompt_toolkit。"""
import fcntl, os, pty, signal, struct, sys, termios, threading, time
sys.path.insert(0, "/workspace")


def run(child, steps, columns=110, rows=32):
    pid, fd = pty.fork()
    if pid == 0:
        fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
        os.environ["TERM"] = "xterm-256color"
        child()
        os._exit(0)
    for delay, keys in steps:
        time.sleep(delay)
        for key in keys:
            os.write(fd, key)
            time.sleep(0.3)
    time.sleep(1.5)
    try:
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
    except OSError:
        pass


def child():
    from prompt_toolkit.application import Application
    from prompt_toolkit.formatted_text import ANSI
    from prompt_toolkit.layout import Layout, Window
    from prompt_toolkit.layout.controls import FormattedTextControl
    from prompt_toolkit.key_binding import KeyBindings

    seen = []

    def get_text():
        return ANSI("keys: %s\n" % ",".join(seen[-6:]))

    bindings = KeyBindings()

    @bindings.add("<any>")
    def _any(event):
        seen.append(str(event.key))

    app = Application(
        layout=Layout(Window(content=FormattedTextControl(get_text), wrap_lines=False)),
        key_bindings=bindings,
        full_screen=False,
        mouse_support=True,
    )

    def dump():
        time.sleep(3)
        with open("/tmp/keys.txt", "w") as f:
            f.write(repr(seen))
    threading.Thread(target=dump, daemon=True).start()
    app.run()


run(child, [(1.5, [b"j", b"k", b" "])])
print(open("/tmp/keys.txt").read())
