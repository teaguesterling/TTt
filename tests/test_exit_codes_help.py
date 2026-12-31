#!/usr/bin/env python3
"""The help and the manual name every exit code of ttt: 0 ok, 1 failed, 2 bad usage,
3 missing, 4 answer cut by the limit, 5 `update --check` is behind.

    python3 tests/test_exit_codes_help.py
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from test_device import Home, check  # noqa: E402


def codes():
    h = Home()
    top = h.ttt("--help")[1]
    block = top.split("Exit codes", 1)[-1].split("Examples", 1)[0]
    check("ttt --help: the exit code block names 4 and 5, with 0 to 3",
          all(re.search(r"(^|\s)%d " % n, block) for n in range(6)) and "cut" in block, block)
    foot = " ".join(h.ttt("ask", "--help")[1].split())
    check("the footer of a command help names 4 and 5, with 0 to 3",
          re.search(r"Exit codes: 0 .*1 .*2 .*3 .*4 .*cut.*5 ", foot) is not None, foot[-300:])
    with open(os.path.join(td.REPO, "docs", "manual.md")) as f:
        manual = f.read()
    table = manual.split("| Exit code | Meaning |", 1)[1].split("\n\n", 1)[0]
    check("the manual table lists the codes 0 to 5",
          [m for m in re.findall(r"^\| (\d) \|", table, re.M)] == list("012345"), table)


GROUPS = {g.__name__: g for g in (codes,)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed" % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
