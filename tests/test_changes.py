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
    if env["TTT_CHANGES_DIR"]:
        os.mkdir(env["TTT_CHANGES_DIR"])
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
    os.mkdir(h.root + "/log")
    r = h.ttt("-C", "unit-a", "tiiny", "rm", CHAT, env=h.env(TTT_CHANGES_DIR=h.root + "/log"))
    check("a named unit is in the claim, with its address",
          [(c["unit"], c["addr"]) for c in claims(h)] == [("unit-a", a.addr)], (r, claims(h)))


def names():
    print("== one device has one name in every claim ==")
    h = Home()
    a = FakeDevice(running=[CHAT], installed=[CHAT, EMB], npu={CHAT: 95, EMB: 10}).start()
    path = h.vendor("elsewhere/file-a.json", a.addr, a.key)
    h.write(".config/ttt/devices.toml", '[[device]]\nname = "nice"\nip = "%s"\nconfig = "%s"\n' % (a.addr, path))
    os.symlink(path, h.root + "/link.json")
    os.mkdir(h.root + "/log")
    env = h.env(TTT_CHANGES_DIR=h.root + "/log")
    for flags, want in ((["-C", "nice"], "nice"), (["--device", "nice"], "nice"), (["-C", h.root + "/link.json"], "file-a")):
        n = len(claims(h))
        a.running[:] = [CHAT]
        rs = [h.ttt(*flags, *argv, env=env) for argv in (["embed", "x"], ["unload", CHAT], ["tiiny", "rm", CHAT])]
        got = [(c["unit"], c["addr"]) for c in claims(h)[n:]]
        check("%s: the claims of ttt and of the vendor CLI agree" % flags[0], got == [(want, a.addr)] * 3, (got, rs))


def no_terminal():
    print("== ttt load with no terminal ==")
    for broken_log in (False, True):
        h, dev, env = setup(running=())
        h.write("stubs/tiiny", '#!/bin/sh\necho "could not open a new TTY: open /dev/tty"; exit 1\n')
        os.chmod(h.root + "/stubs/tiiny", 0o755)
        if broken_log:
            os.rmdir(h.root + "/log")
        p = subprocess.run([td.TTT, "load", EMB], capture_output=True, text=True, env=env, cwd=h.root,
                           stdin=subprocess.DEVNULL, start_new_session=True, timeout=25)
        r = (p.returncode, p.stdout, p.stderr)
        if broken_log:
            check("the warning is on stderr, once", r[0] == 0 and "could not record" not in r[1]
                  and r[2].count("could not record") == 1, r)
        else:
            check("one load is one claim", r[0] == 0 and did(h) == [("load", EMB)], (r, claims(h)))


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
    h, dev, env = setup()
    r = h.ttt("--why", os.fsdecode(b"caf\xff"), "unload", CHAT, env=env)
    check("bytes that are not UTF-8 do not get into the log", [c["why"] for c in claims(h)] == ["caf?"], (r, claims(h)))


def broken():
    print("== a log that cannot be written never stops the command ==")
    h, dev, env = setup()
    os.rmdir(h.root + "/log")
    r = h.ttt("unload", CHAT, env=env)
    check("a missing folder is not created: it may be a share that is not mounted",
          r[0] == 0 and not os.path.exists(h.root + "/log") and "could not record" in r[2], r)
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
    os.mkdir(h.root + "/log")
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

    # The race behind a lost line: two writers both see no `claims` folder, then both make it.
    # Here the folder is there already, and the first look says it is not.
    h = Home()
    os.makedirs(h.root + "/log/claims")
    code = ("import os, sys; sys.path.insert(0, %r); import tiinychanges as c\n"
            "real = os.path.isdir\n"
            "os.path.isdir = lambda p: False if p.endswith('claims') else real(p)\n"
            "c.claim('load', 'm', 'u', 'a')" % BIN)
    r = subprocess.run([sys.executable, "-c", code], env=h.env(TTT_CHANGES_DIR=h.root + "/log"),
                       capture_output=True, text=True)
    check("a writer that loses the race to make the folder still writes its line",
          len(claims(h)) == 1 and "could not record" not in r.stderr, (r.stderr, claims(h)))


def shown():
    print("== ttt changes ==")
    recs = [dict(v=1, unit="unit-a", model="q/one", event="loaded", at="2026-01-02T03:04:05-08:00",
                 who="claude@01234567", how="ttt", why="a test", match="claimed", default_after="q/one"),
            dict(v=1, unit="unit-b", model="q/two", event="dropped", at="2026-01-02T03:05:05-08:00",
                 not_before="2026-01-02T03:04:05-08:00", who="", how="", why="", match="none"),
            dict(v=1, unit="unit-a", model="q/three", event="loaded", at="2026-01-02T03:06:05-08:00",
                 who="ua:pi", how="woollama", why="", match="consistent"),
            dict(v=1, unit="unit-a", model="q/four\x1b[31m", event="deleted", at="2026-01-02T03:07:05-08:00",
                 who="", how="", why="", match="no-log")]
    h = Home()
    text = "".join(json.dumps(r) + "\n" for r in recs)
    h.write("log/changes.jsonl", text)
    env = h.env(TTT_CHANGES_DIR=h.root + "/log")
    r = h.ttt("changes", env=env)
    rows = r[1].splitlines()
    check("one line for each change, newest last, under a header",
          r[0] == 0 and len(rows) == 5 and "q/one" in rows[1] and "q/four" in rows[4], r)
    rows += [""] * 5
    check("time, unit, event, model, who and why are there",
          all(w in rows[1] for w in ("2026-01-02 03:04", "unit-a", "loaded", "q/one", "claude@01234567", "a test")),
          rows[1])
    check("no claim is `unexplained`", "unexplained" in rows[2], rows[2])
    check("a weaker match ends in ?", "ua:pi?" in rows[3], rows[3])
    check("no woollama data is `log not available`, not unexplained",
          "log not available" in rows[4] and "unexplained" not in rows[4], rows[4])
    check("an escape sequence is not printed raw", r[0] == 0 and "\x1b" not in r[1], r)
    r = h.ttt("changes", "-n", "2", env=env)
    check("-n 2 shows the last two", r[0] == 0 and "q/two" not in r[1] and "q/three" in r[1], r)
    for flag in ("-C", "--device"):
        r = h.ttt(flag, "unit-b", "changes", env=env)
        check("%s UNIT filters, and needs no device" % flag, r[0] == 0 and "q/two" in r[1] and "q/one" not in r[1], r)
    r = h.ttt("changes", "--json", env=env)
    try:
        got = [json.loads(x) for x in r[1].splitlines()]
    except ValueError as e:
        got = e
    check("--json gives the records as they are", r[0] == 0 and got == recs, r)
    for bad in ("x", "0", "-1"):
        r = h.ttt("changes", "-n", bad, env=env)
        check("-n %s is a usage error" % bad, r[0] == 2 and "-n" in r[2] and "Traceback" not in r[2], r)
    h.write("log/changes.jsonl", text + '{"v": 1, "unit"\n[1]\n{"unit": 5, "model": null}\n')
    r = h.ttt("changes", env=env)
    check("lines that are not records are counted, and the rest is shown",
          r[0] == 0 and "q/one" in r[1] and "2 lines could not be read" in r[2], r)
    odd = [dict(recs[0], why="caf\udcff"), dict(recs[0], model="q/five\u2028x"),
           dict(v=1, unit="unit-a", model="", event="no-answer", at="2026-01-02T03:08:05-08:00")]
    h.write("log/changes.jsonl", json.dumps(odd[0]) + "\n" + json.dumps(odd[1], ensure_ascii=False) + "\n"
            + "[" * 200000 + "\n" + json.dumps(odd[2]) + "\n" + text)
    r = h.ttt("changes", env=env)
    check("a broken character or a deeply nested line does not stop the rest",
          r[0] == 0 and "q/four" in r[1] and "q/five" in r[1] and "1 line could not be read" in r[2], (r[0], r[1], r[2][-300:]))
    check("a device that gave no answer is not an unexplained change",
          not any("no-answer" in x and "unexplained" in x for x in r[1].splitlines()) and "no-answer" in r[1], r[1])
    h.write("log/changes.jsonl", "")
    r = h.ttt("changes", env=env)
    check("an empty log says so", r[0] == 0 and "no changes" in r[1] + r[2], r)
    r = h.ttt("changes", env=h.env())
    check("with no setting it names the setting", r[0] == 2 and "TTT_CHANGES_DIR" in r[2], r)
    r = h.ttt("changes", env=h.env(TTT_CHANGES_DIR=h.root + "/none"))
    check("with no log it says that a watcher writes it", r[0] == 3 and "watcher" in r[2], r)
    r = h.ttt("changes", "--help")
    check("it has a help page", r[0] == 0 and "TTT_CHANGES_DIR" in r[1], r)
    r = h.ttt("--help")
    text = " ".join(r[1].split())
    check("the help of --why says that the text is kept, so no secret belongs in it",
          r[0] == 0 and "--why TEXT reason, for the change log; it is kept, so no secrets" in text, text[-1500:])


GROUPS = {g.__name__: g for g in (own, vendor, names, no_terminal, who, broken, shown)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
