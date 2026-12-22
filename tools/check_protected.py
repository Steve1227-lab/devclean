"""模拟 Windows 路径（用正斜杠以便在 POSIX 上模拟 Windows 语义）。"""
import os, sys, pathlib
sys.path.insert(0, "/workspace")
os.environ["USERPROFILE"] = "C:/Users/steve"

pathlib.Path.exists = lambda self: True
pathlib.Path.is_symlink = lambda self: False
os.path.islink = lambda p: False

from devclean.core.safety import SafetyValidator

v = SafetyValidator()
paths = [
    "C:/Users/steve/projects/a/node_modules",
    "C:/Users/steve/AppData/Local/Temp",
    "C:/Users/steve/AppData/Local/CrashDumps",
    "C:/Users/steve/AppData/Local/pip/cache",
    "C:/Users/steve/AppData/Local/npm-cache",
    "C:/Users/steve/projects/a/.venv",
    "C:/Users/steve/projects/a/__pycache__",
    "C:/Users/steve/.gradle/caches",
    "C:/Users/steve/Documents/notes",
    "C:/Windows/Temp",
    "C:/Windows/SoftwareDistribution/Download",
    "C:/ProgramData/Microsoft/Windows/WER",
    "D:/projects/a/node_modules",
    "C:/Program Files/nodejs/node_modules",
]
for p in paths:
    d = v.check(p)
    print("%-52s %-3s %s" % (p, "OK" if d.allowed else "X", d.reason))
