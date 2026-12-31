#!/usr/bin/env python3
"""`ttt model WORD` is the old top-level word, kept for ever as an alias.

    python3 tests/test_model_tree.py

Intent: a person who learns `ttt model load` gets exactly what `ttt load` gave, and a
script that says `ttt load` does not break. Each pair runs on its own fresh fake unit and
home, so a change that one run made cannot reach the other. Hermetic like test_device.py.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import CHAT, EMB, FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402

WORDS = ["list", "aliases", "load", "unload", "fits", "state", "disk", "changes"]


def run(argv, **extra):
    """(exit, stdout, stderr, vendor argv, requests of the device) on a fresh unit."""
    h = Home()
    dev = FakeDevice(running=[CHAT], installed=[CHAT, EMB], npu={CHAT: 95, EMB: 10}).start()
    r = h.ttt(*argv, env=h.legacy(dev, **extra))
    norm = lambda s: s.replace(h.root, "<HOME>").replace(dev.addr, "<ADDR>")  # noqa: E731
    sent = [(q["method"], q.get("path")) for q in dev.requests]
    return r[0], norm(r[1]), norm(r[2]), [norm(a) for a in h.vendor_argv()], sent, dev


def same():
    print("== each new form gives what the old word gave ==")
    for old, new in (
            (["models"], ["model", "list"]),
            (["models", "--all"], ["model", "list", "--all"]),
            (["models", "--json"], ["model", "list", "--json"]),
            (["models", "--aliases"], ["model", "aliases"]),
            (["load", "embed"], ["model", "load", "embed"]),
            (["load"], ["model", "load"]),
            (["unload", EMB], ["model", "unload", EMB]),
            (["unload", "--all"], ["model", "unload", "--all"]),
            (["unload"], ["model", "unload"]),
            (["fits", "embed"], ["model", "fits", "embed"]),
            (["fits"], ["model", "fits"]),
            (["state"], ["model", "state"]),
            (["state", "save", "--out", "-"], ["model", "state", "save", "--out", "-"]),
            (["disk"], ["model", "disk"]),
            (["disk", "--json"], ["model", "disk", "--json"]),
            (["changes"], ["model", "changes"]),
            (["load", "--help"], ["model", "load", "--help"]),
            (["changes", "--help"], ["model", "changes", "--help"])):
        a, b = run(old), run(new)
        check("`ttt %s` = `ttt %s` (exit, output, vendor call, requests)"
              % (" ".join(old), " ".join(new)),
              a[:5] == b[:5] and a[1] + a[2] != "", (a[:5], b[:5]))
    a, b = run(["load", "embed"]), run(["model", "load", "embed"])
    check("the vendor CLI got the load in both, so the pair was not two no-ops",
          a[3][-3:] == b[3][-3:] == ["load", "-y", EMB], (a[3], b[3]))
    a, b = run(["changes"], TTT_CHANGES_DIR=None), run(["model", "changes"], TTT_CHANGES_DIR=None)
    check("`model changes` with no log setting gives the same exit code as `changes`",
          a[0] == b[0] and a[0] != 0 and "TTT_CHANGES_DIR" in b[2], (a[:3], b[:3]))


def bare():
    print("== `ttt model` alone, and a word that is not one ==")
    for argv in (["model"], ["model", "--help"], ["model", "-h"]):
        r = run(argv)
        check("`ttt %s` exits 0 and names every subcommand, and asks no device" % " ".join(argv),
              r[0] == 0 and all(("ttt model " + w) in r[1] for w in WORDS) and not r[4],
              r[:3] + (r[4],))
    check("it does not list tags, which are not built yet", "tags" not in run(["model"])[1])
    r = run(["model", "bogus"])
    check("an unknown subcommand exits 2 and says which words exist",
          r[0] == 2 and "bogus" in r[2] and all(w in r[2] for w in WORDS), r[:3])
    check("it asks no device", not r[4], r[4])
    r = run(["model", "load\x1b[31m"])
    check("a hostile word never reaches the terminal as an escape",
          "bogus" in run(["model", "bogus\x1b[31m"])[2] and "\x1b" not in run(["model", "bogus\x1b[31m"])[2], r[:3])


def shown():
    print("== help, the older names, and completion ==")
    r = run(["--help"])
    text = " ".join(r[1].split())
    check("`ttt --help` lists `model` in the device group", r[0] == 0 and "\n  model " in r[1], r[1][-300:])
    check("it has one line of older names",
          "Older names (they still work) models, load, unload, fits, state, disk, changes: same as model WORD" in text, text[-800:])
    r = run(["__complete", ""])
    check("the first word completes to `model`", "model" in r[1].split(), r[:3])
    r = run(["__complete", "model", ""])
    check("`ttt model <Tab>` offers every subcommand",
          r[0] == 0 and sorted(r[1].split()) == sorted(WORDS), r[:3])
    r = run(["__complete", "models", ""])
    check("the old word still completes as before (nothing new for it)", r[0] == 0, r[:3])


def other_words():
    print("== words that stay where they are ==")
    for argv in (["status"], ["top"], ["usage"], ["apps"]):
        r = run(argv)
        check("`ttt %s` still runs" % argv[0], r[0] == 0, r[:3])
    r = run(["model", "usage"])
    check("`ttt model usage` is not a word (usage counts a device, not a model)",
          r[0] == 2, r[:3])


if __name__ == "__main__":
    for g in (same, bare, shown, other_words):
        g()
    print("\n%d cases: %d passed, %d failed, 0 skipped" % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
