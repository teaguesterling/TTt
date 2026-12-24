#!/usr/bin/env python3
"""Global flags and the config system (plan 2026-12-24-config-system).

    python3 tests/test_config_system.py [group …]

Hermetic: a throwaway home and a fake device, as tests/test_shared_flags.py.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
import test_options as to  # noqa: E402
import test_shared_flags as sf  # noqa: E402
from fakedevice import CHAT, CHAT2  # noqa: E402
from test_device import check  # noqa: E402
from test_phase2b import QIMG  # noqa: E402

PICK = sf.PICK
DECIDE = ("decide", "which", "--option", "a", "--option", "b")
GUARD = {"-m": "--model (-m) is for a command that uses a model",
         "-T": "--template (-T) is for a command that takes a text",
         "--smart": "--smart is for a command that asks a chat model"}


def flags():
    print("== -m, -T and --smart work at any place on the line ==")
    for cmd, words, reply in (("prompt", ("prompt", "hi"), "fine"), ("ask", ("ask", "hi"), "fine"),
                              ("code", ("code", "hi"), "fine"), ("decide", DECIDE, PICK)):
        for label, argv in (("-m before the command", ("-m", CHAT2) + words),
                            ("-m behind the command word", words[:1] + ("-m", CHAT2) + words[1:]),
                            ("-m at the end", words + ("-m", CHAT2)),
                            ("--model=ID before the command", ("--model=" + CHAT2,) + words)):
            u = sf.Unit(reply=reply)
            r = u.ttt(*argv)
            check("ttt %s, %s: the request names that model" % (cmd, label),
                  r[0] == 0 and u.chat()[1] == CHAT2, (r[0], r[2][-200:], u.chat()[1]))
    u = sf.Unit()
    r = u.ttt("-T", "pantry", "ask", "rice")
    check("-T before the command: the template is filled", r[0] == 0 and "Use rice now" in to.said(u.dev), (r, to.said(u.dev)))
    u = sf.Unit()
    r, r2 = u.ttt("--smart", "ask", "hi"), u.ttt("ask", "hi", "--smart")
    check("--smart before the command: the same result as --smart behind it",
          r[0] == 0 and r == r2 and "--smart" in r[2], (r, r2))
    u = sf.Unit()
    r = u.ttt("--model-list", "prompt")
    check("--model-list before the command: the chat models, and no chat request",
          r[0] == 0 and r[1].split()[:1] == [CHAT] and not u.asked(), (r, u.asked()))
    u = sf.Unit()
    r = u.ttt("-m", QIMG, "image", "a cat", "--out", os.path.join(u.cwd, "c.png"))
    r2 = u.ttt("image", "a cat", "--model", QIMG, "--out", os.path.join(u.cwd, "d.png"))
    check("ttt -m ID image: the same result as --model ID behind the command", r[0] == r2[0] and (r[0] == 0 or r[2] == r2[2]), (r, r2))

    for before, behind in ((("-m", CHAT2, "logs"), ("logs", "--model", CHAT2)),
                           (("-T", "pantry", "load", CHAT2), ("load", CHAT2, "-T", "pantry")),
                           (("--smart", "say", "hi"), ("say", "hi", "--smart"))):
        u = sf.Unit()
        a, b = u.ttt(*before), u.ttt(*behind)
        check("ttt %s: the same exit code and stderr as the flag behind the command" % " ".join(before[:1] + before[-1:]),
              a[0] == b[0] and a[2] == b[2], (a, b))
    u = sf.Unit()
    for argv in (("-m",), ("-T",), ("-m", CHAT2)):
        r = u.ttt(*argv)
        check("ttt %s with nothing behind it: exit 2 and a message of ttt's own" % " ".join(argv),
              r[0] == 2 and r[2].startswith("ttt") and not u.dev.requests, r)
    r = u.ttt("-m", "x", "tiiny", "status")
    check("a global flag before `tiiny`: exit 2, the vendor CLI is not started",
          r[0] == 2 and "tiiny" in r[2] and not u.h.vendor_argv(), (r, u.h.vendor_argv()))
    for flag, argvs in (("-m", (("-m", "x", "config", "list"), ("-m", "x", "state"), ("-m", "x", "changes"))),
                        ("-T", (("-T", "x", "changes"), ("-T", "x", "classify", "q"))),
                        ("--smart", (("--smart", "config"), ("--smart", "classify", "q")))):
        for argv in argvs:
            u = sf.Unit()
            cmd = [w for w in argv if w in ("config", "state", "changes", "classify")][0]
            r = u.ttt(*argv)
            check("ttt %s: exit 2 with the flag's own message; nothing is asked" % " ".join(argv),
                  r[0] == 2 and r[2].strip() == "ttt %s: %s" % (cmd, GUARD[flag]) and not r[1] and not u.dev.requests,
                  (r, u.dev.requests))
    for argv, want in ((("tiiny", "run", "-m", "x"), ["run", "-m", "x"]),
                       (("status", "-m", "x"), ["status", "-m", "x"]), (("-m", "x", "status"), ["status", "-m", "x"]),
                       (("-m", "x", "top"), ["top", "-m", "x"]), (("models", "-T", "x"), ["-T", "x"]), (("-T", "x", "models"), ["-T", "x"])):
        u = sf.Unit()
        u.ttt(*argv)
        got = u.h.vendor_argv()
        check("ttt %s: the vendor CLI gets `%s`" % (" ".join(argv), " ".join(want)),
              " ".join(want) in " ".join(got), got)
    for argv in (("classify", "is it x", "some text", "--option", "a", "--option", "b", "-m", CHAT2),
                 ("-m", CHAT2, "classify", "is it x", "some text", "--option", "a", "--option", "b")):
        u = sf.Unit(reply="a")
        r = u.ttt(*argv)
        check("ttt %s … classify: the request names that model" % ("-m before" if argv[0] == "-m" else "-m behind"),
              r[0] == 0 and any((q.get("body") or {}).get("model") == CHAT2 for q in u.dev.requests), (r, len(u.dev.requests)))
    u = sf.Unit()
    sf.files(u)
    r = u.ttt("-m", CHAT2, "code", "hi", TTT_VIA_WOOLLAMA="1")
    check("TTT_VIA_WOOLLAMA=1: ttt -m X code is exit 2 and names the variable",
          r[0] == 2 and "TTT_VIA_WOOLLAMA" in r[2] and not u.dev.requests, (r, u.dev.requests))
    u = sf.Unit()
    r = u.ttt("ask", "--", "-m hi")
    check("behind --, -m is text of the question", r[0] == 0 and "-m hi" in to.said(u.dev) and u.chat()[1] == CHAT, (r, to.said(u.dev)))
    r = u.ttt("-m", "prompt", "prompt", "hi")
    check("ttt -m prompt prompt hi: a model named `prompt` is asked for; no traceback",
          r[0] == 1 and "prompt is not installed" in r[2] and "Traceback" not in r[2], r)
    u = sf.Unit()
    r = u.ttt("-T", "--", "ask", "hi")
    check("ttt -T -- ask hi: the template is named `--`: exit 2 from the lookup",
          r[0] == 2 and "--" in r[2] and not u.asked(), (r, u.asked()))
    r = u.ttt("prompt", "--help")
    check("help shows -m with --model", r[0] == 0 and "-m, --model ID" in r[1], r[1][-400:])
    r = u.ttt("help")
    lines = [ln.strip() for ln in r[1].splitlines()]
    check("the index names -m and -T among the flags for every command",
          r[0] == 0 and "-m, --model ID" in lines and "-T, --template NAME" in lines, r[1][-700:])


GROUPS = {g.__name__: g for g in (flags,)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, 0))
    sys.exit(1 if td.failed else 0)
