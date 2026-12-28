#!/usr/bin/env python3
"""Usage errors and help examples.

    python3 tests/test_usage_errors.py

An unknown command is bad usage, which the help says is exit 2: it prints one
line and a pointer, not the whole index. The index and `ttt ask --help` carry
short examples, and the index stays inside 40 columns for a phone.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from test_device import Home, check  # noqa: E402


def main():
    print("== an unknown command ==")
    h = Home()
    env = h.env(COLUMNS="40")
    r = h.ttt("nosuchcmd", env=env)
    check("an unknown command exits 2, the code the help gives for bad usage", r[0] == 2, r)
    check("it prints nothing on stdout (the index is not an error message)", r[1] == "", r[1][:120])
    check("stderr is one line that names the command, then one that points to --help",
          r[2].splitlines() == ["unknown command: nosuchcmd", "try: ttt --help"], r[2])
    r = h.ttt()
    check("no arguments still prints the index and exits 1", r[0] == 1 and "ttt - task commands" in r[1], r[:2])

    print("== help examples ==")
    top = h.ttt("--help", env=env)
    lines = top[1].splitlines()
    check("`ttt --help` fits 40 columns", top[0] == 0 and max(map(len, lines)) <= 40,
          [ln for ln in lines if len(ln) > 40])
    ex = lines[lines.index("Examples") + 1:] if "Examples" in lines else []
    ex = ex[:ex.index("")] if "" in ex else ex
    check("`ttt --help` has an Examples section of two to four ttt commands",
          2 <= len(ex) <= 4 and all(ln.startswith("  ttt ") for ln in ex), lines[-12:])
    r = h.ttt("ask", "--help", env=env)
    lines = r[1].splitlines()
    ex = lines[lines.index("Examples") + 1:] if "Examples" in lines else []
    ex = [ln for ln in ex if ln.strip()][:4]
    check("`ttt ask --help` has two or three examples, in 40 columns",
          r[0] == 0 and "Examples" in lines and len(ex) >= 2 and max(map(len, lines)) <= 40
          and any("ttt ask" in ln for ln in ex), r[1][-300:])

    print("== --volume is checked before a list flag ==")
    r = h.ttt("say", "--voice-list", "--volume", "x", env=env)
    check("`say --voice-list --volume x` is bad usage, not a voice list", r[0] == 2 and r[1] == "", r)
    r = h.ttt("say", "--voice-list", env=env)
    check("`say --voice-list` still lists", r[0] == 0 and r[1].strip() != "", r)
    bad = dict(env, TTT_VOLUME="abc")
    r = h.ttt("say", "--voice-list", "--play", env=bad)
    check("a bad TTT_VOLUME in the environment does not stop a list flag",
          r[0] == 0 and r[1].strip() != "", r)
    r = h.ttt("say", "--voice-list", "--play", "--volume", "500", env=bad)
    check("a bad --volume value with a list flag still exits 2", r[0] == 2 and r[1] == "", r)
    r = h.ttt("say", "--voice-list", "--volume", "50", env=bad)
    check("--volume without --play with a list flag is still bad usage", r[0] == 2 and r[1] == "", r)

    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)


main()
