#!/usr/bin/env python3
"""Who changed a model, and why: the claim ttt writes before a change.

    python3 tests/test_changes.py [group …]

Hermetic like test_device.py, whose harness it borrows.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import CHAT, EMB, FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402

BIN = os.path.join(td.REPO if hasattr(td, "REPO") else os.path.dirname(HERE), "bin")
KEYS = ["v", "id", "t", "unit", "addr", "action", "model", "who", "why", "session", "job", "host", "tool"]


def claims(h):
    folder = os.path.join(h.root, "log", "claims")
    if not os.path.isdir(folder):
        return []
    out = []
    for name in sorted(os.listdir(folder)):
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            out += [json.loads(line) for line in f.read().splitlines()]
    return out


def did(h):
    return [(c["action"], c["model"]) for c in claims(h)]


def setup(running=(CHAT,), **extra):
    h = Home()
    dev = FakeDevice(running=list(running), installed=[CHAT, EMB], npu={CHAT: 95, EMB: 10}).start()
    env = dict(TTT_CHANGES_DIR=os.path.join(h.root, "log"), CLAUDE_CODE_SESSION_ID=None,
               SLURM_JOB_ID=None, CLAUDECODE=None)
    env.update(extra)
    return h, dev, h.legacy(dev, **env)


def own():
    print("== ttt's own starts and stops ==")
    h, dev, env = setup(TTT_CHANGES_DIR=None)
    r = h.ttt("embed", "x", env=env)
    check("with no TTT_CHANGES_DIR nothing is written", r[0] == 0 and not os.path.exists(h.root + "/log"), r)

    h, dev, env = setup()
    r = h.ttt("embed", "x", env=env)
    check("a model that ttt loads is one claim", r[0] == 0 and did(h) == [("load", EMB)], (r, claims(h)))
    c = (claims(h) or [{}])[0]
    check("a claim has the agreed keys, in order", list(c) == KEYS, c)
    check("it names the device's address and the tool", c.get("addr") == dev.addr and c.get("tool") == "ttt", c)
    path = os.path.join(h.root, "log", "claims")
    modes = [oct(os.stat(p).st_mode & 0o777) for p in
             ([path] + [os.path.join(path, n) for n in os.listdir(path)] if os.path.isdir(path) else [])]
    check("other users cannot read it", modes == ["0o750", "0o640"], modes)
    r = h.ttt("embed", "x", env=env)
    check("a model that is already loaded is no claim", r[0] == 0 and len(claims(h)) == 1, (r, claims(h)))

    h, dev, env = setup()
    r = h.ttt("-R", "embed", "x", env=env)
    check("-R claims each step of the restore",
          r[0] == 0 and did(h) == [("load", EMB), ("unload", EMB), ("load", CHAT)], (r, did(h)))


def vendor():
    print("== changes that go through the vendor CLI ==")
    for argv, want in ((["tiiny", "rm", "-y", CHAT], [("delete", CHAT)]),
                       (["tiiny", "download", CHAT, "-y"], [("download", CHAT)]),
                       (["tiiny", "--json", "update", CHAT], [("update", CHAT)]),
                       (["tiiny", "--device-address", "192.0.2.7", "load", CHAT], [("load", CHAT)]),
                       (["tiiny", "unload", "--all"], [("unload", "*")]),
                       (["unload", CHAT], [("unload", CHAT)]),
                       (["unload", "--all"], [("unload", "*")]),
                       (["tiiny", "ls"], []), (["tiiny", "rm"], []), (["status"], []),
                       (["tiiny", "rm", CHAT, "--help"], []), (["tiiny", "download", "-h"], [])):
        h, dev, env = setup()
        r = h.ttt(*argv, env=env)
        check("`ttt %s` claims %s" % (" ".join(argv), want or "nothing"), r[0] == 0 and did(h) == want, (r, claims(h)))

    h, dev, env = setup()
    r = h.ttt("--why", "clean-up", "tiiny", "rm", CHAT, env=env)
    check("--why before `tiiny` is the reason, and the vendor does not see it",
          r[0] == 0 and [c["why"] for c in claims(h)] == ["clean-up"] and "--why" not in h.vendor_argv(),
          (r, claims(h), h.vendor_argv()))
    h, dev, env = setup()
    r = h.ttt("tiiny", "rm", CHAT, "--why", "x", env=env)
    check("--why after `tiiny` belongs to the vendor",
          [(c["model"], c["why"]) for c in claims(h)] == [(CHAT, "")] and h.vendor_argv()[-2:] == ["--why", "x"],
          (r, claims(h), h.vendor_argv()))
    h, dev, env = setup()
    r = h.ttt("unload", CHAT, "--why=done", env=env)
    check("--why=TEXT works after ttt's own command", [c["why"] for c in claims(h)] == ["done"], (r, claims(h)))
    r = h.ttt("--why", env=env)
    check("--why with no text is a usage error", r[0] == 2 and "--why needs a value" in r[2], r)

    h = Home()
    a = FakeDevice(running=[CHAT]).start()
    h.unit("unit-a", a)
    r = h.ttt("-C", "unit-a", "tiiny", "rm", CHAT, env=h.env(TTT_CHANGES_DIR=h.root + "/log"))
    check("a named unit is in the claim, with its address",
          [(c["unit"], c["addr"]) for c in claims(h)] == [("unit-a", a.addr)], (r, claims(h)))


def who():
    print("== who, and hostile text ==")
    sid = "0123456789abcdef"
    for extra, want in (({"CLAUDE_CODE_SESSION_ID": sid}, ("claude@01234567", sid, "")),
                        ({"CLAUDE_CODE_SESSION_ID": sid, "TTT_CALLER": "night-job", "SLURM_JOB_ID": "42"},
                         ("night-job", sid, "42")),
                        ({"LOGNAME": "tester", "USER": "tester"}, ("tester", "", ""))):
        h, dev, env = setup(**extra)
        r = h.ttt("unload", CHAT, env=env)
        check("who is %s" % want[0], [(c["who"], c["session"], c["job"]) for c in claims(h)] == [want], (r, claims(h)))
    h, dev, env = setup()
    r = h.ttt("--why", 'a\nb"\x1b[31m' + "x" * 10000, "unload", CHAT, env=env)
    got = claims(h)
    check("a long reason with a newline is one line, cut at 200",
          len(got) == 1 and len(got[0]["why"]) == 200 and got[0]["why"].startswith('a\nb"'), (r[0], len(got)))


def broken():
    print("== a log that cannot be written never stops the command ==")
    h, dev, env = setup()
    h.write("log", "a file, not a folder")
    for argv in (["unload", CHAT], ["embed", "x"]):
        r = h.ttt(*argv, env=env)
        lines = [ln for ln in r[2].splitlines() if ln.startswith("ttt: could not record this change")]
        check("`ttt %s` still works, with one warning" % argv[0],
              r[0] == 0 and len(lines) == 1 and "Traceback" not in r[2], r)
    h.write("tiiny.exit", "7")
    r = h.ttt("tiiny", "rm", CHAT, env=env)
    check("the vendor's exit code is kept", r[0] == 7, r)

    h, dev, env = setup()
    target = h.write("elsewhere", "")
    os.makedirs(h.root + "/log/claims")
    host = os.uname().nodename.split(".")[0]
    os.symlink(target, h.root + "/log/claims/%s.jsonl" % host)
    r = h.ttt("unload", CHAT, env=env)
    check("a symlink in place of the file is not followed",
          r[0] == 0 and os.path.getsize(target) == 0 and "could not record" in r[2], r)

    h = Home()
    code = ("import sys; sys.path.insert(0, %r); import tiinychanges as c; c.claim('load', 'm' * 3000, 'u', 'a')" % BIN)
    env = h.env(TTT_CHANGES_DIR=h.root + "/log")
    procs = [subprocess.Popen([sys.executable, "-c", code], env=env) for _ in range(20)]
    for p in procs:
        p.wait()
    try:
        n = len(claims(h))
    except ValueError as e:
        n = e
    check("20 writers at once give 20 whole lines", n == 20, n)


GROUPS = {g.__name__: g for g in (own, vendor, who, broken)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
