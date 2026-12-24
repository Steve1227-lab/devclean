#!/usr/bin/env python3
"""Validate the PowerShell installer without needing PowerShell.

Two layers:

1. A dependency-free brace/quote balance check. It understands comments,
   single and double quoted strings and here-strings, so a brace inside a
   string does not trip it up. This runs everywhere.

2. A real PowerShell parse via tree-sitter, when tree-sitter and
   tree-sitter-powershell are installed. This catches everything the
   balance check cannot see.

Usage:
    python tools/check_ps1.py install.ps1

Exit code 0 means no problems were found.
"""

import sys
from pathlib import Path


def brace_balance(text):
    """Return the number of unclosed brackets in PowerShell source."""
    depth = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "#":
            while i < n and text[i] != chr(10):
                i += 1
            continue
        if text.startswith("@'", i) or text.startswith('@"', i):
            closer = "'@" if text[i + 1] == "'" else '"@'
            end = text.find(closer, i + 2)
            i = n if end == -1 else end + 2
            continue
        if ch == "'":
            i += 1
            while i < n:
                if text[i] == "'":
                    if i + 1 < n and text[i + 1] == "'":
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            continue
        if ch == '"':
            i += 1
            while i < n:
                if text[i] == chr(92):
                    i += 2
                    continue
                if text[i] == '"':
                    if i + 1 < n and text[i + 1] == '"':
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        i += 1
    return depth


def tree_sitter_problems(path):
    """Parse with tree-sitter-powershell. Returns None when unavailable."""
    try:
        from tree_sitter import Language, Parser
        import tree_sitter_powershell
    except Exception:
        return None

    src = Path(path).read_bytes()
    parser = Parser(Language(tree_sitter_powershell.language()))
    tree = parser.parse(src)
    problems = []
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.type == "ERROR" or node.is_missing:
            problems.append((node.start_point[0] + 1, node.type))
        stack.extend(node.children)
    return sorted(problems)


def check(path):
    problems = []
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    balance = brace_balance(text)
    if balance != 0:
        problems.append(("braces", "unclosed brackets: %+d" % balance))

    parsed = tree_sitter_problems(path)
    if parsed is None:
        print("note: tree-sitter is not installed, only the balance check ran")
    else:
        for line, kind in parsed:
            problems.append((line, kind))
    return problems


def main():
    failed = 0
    for path in sys.argv[1:]:
        problems = check(path)
        if not problems:
            print("OK   %s" % path)
            continue
        failed = 1
        print("FAIL %s" % path)
        for line, kind in problems:
            print("  line %s: %s" % (line, kind))
    return failed


if __name__ == "__main__":
    sys.exit(main())
