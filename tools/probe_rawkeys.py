"""最小测试：pty 里子进程能不能读到父进程写入的字节。"""
import fcntl, os, pty, signal, struct, sys, termios, time

pid, fd = pty.fork()
if pid == 0:
    fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 32, 110, 0, 0))
    data = os.read(0, 16)
    with open("/tmp/raw_keys.txt", "w") as f:
        f.write(repr(data))
    os._exit(0)

time.sleep(1.0)
os.write(fd, b"jky")
time.sleep(1.0)
try:
    os.kill(pid, signal.SIGKILL)
    os.waitpid(pid, 0)
except OSError:
    pass
print(open("/tmp/raw_keys.txt").read())
