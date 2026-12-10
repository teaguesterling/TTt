#!/usr/bin/env python3
"""The review findings on PRs #11 and #12.

    python3 tests/test_1112_fix.py [group …]

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout. The `do` cases run the REAL lackpy and are skipped,
with the reason, when there is none.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_cwd_safe as cs  # noqa: E402
import test_device as td  # noqa: E402
import test_do_config as dc  # noqa: E402
import test_scripts_safe as ss  # noqa: E402
from fakedevice import CHAT, FakeDevice  # noqa: E402
from test_device import Home, check, script  # noqa: E402


def checked_python():
    print("== the interpreter that is version-checked is the one that runs ==")
    for cmd in ss.OLD:
        h, dev, env = ss.device_home()
        used = os.path.join(h.root, "used")
        # An old python3: fails the version probe, and ignores PYTHONSAFEPATH.
        script(os.path.join(h.bin, "python3"),
               '#!/bin/sh\ncase "$*" in *version_info*) exit 1;; esac\necho "$*" >> %s\n'
               'unset PYTHONSAFEPATH\nexec %s "$@"\n' % (used, sys.executable))
        env.update(PY=sys.executable)  # a new one, exported by the caller
        r = ss.run(h, *cmd, env=env)
        check("%s with PY exported: refuses (rc 3)" % cmd[0],
              r[0] == 3 and "3.11" in r[2] and not os.path.exists(used), r)
        check("%s with PY exported: the planted json.py does not run" % cmd[0],
              not os.path.exists(h.mark), r)


# Succeeds or fails by the clock, so the two runs of one `do` can differ.
FLAKY = ("import datetime\n"
         "x = [1][datetime.datetime.now().microsecond % 2]\n"
         "result = x")
# Which file it reads depends on the clock; the value names the file.
CLOCKED = ('import datetime\n'
           'from pathlib import Path\n'
           'name = "f%d.txt" % (datetime.datetime.now().microsecond % 500)\n'
           'result = Path(name).read_text()')


def do_second_run_fails():
    print("== do: the second run fails (real lackpy, fake device) ==")
    h = cs.model_home()
    if not h:
        return
    h.a.reply = FLAKY
    noted, silent = [], []
    for _ in range(30):  # run 1 ok and run 2 failing is 1 in 4
        r = cs.do(h, "-C", "unit-a")
        if r[0] != 0:
            continue  # run 1 failed: an ordinary failure
        if "null" in r[1]:
            lines = [ln for ln in r[2].splitlines() if "second run" in ln]
            (noted if len(lines) == 1 else silent).append(r)
            break
    check("a null from a failed second run comes with one line on stderr",
          noted and not silent, (noted, silent, r))


def do_one_run():
    print("== do: output, trace and files read come from one run ==")
    h = cs.model_home()
    if not h:
        return
    for i in range(500):
        h.write("ws/f%d.txt" % i, "f%d.txt" % i)
    h.a.reply = CLOCKED
    lpy = os.path.realpath(os.path.join(h.bin, "lackpy"))
    with open(lpy) as f:
        python = f.readline()[2:].strip()
    env = h.env(TIINY_HOST=None, TIINY_IP=h.a.addr, TIINY_AUTH_KEY=h.a.key)
    p = subprocess.run([python, os.path.join(td.REPO, "bin", "tiiny-do.py"), h.ws, cs.INTENT],
                       capture_output=True, text=True, env=env, cwd=h.root, timeout=90)
    try:
        d = json.loads(p.stdout)
    except ValueError:
        d = {}
    name = d.get("output")
    read = [os.path.basename(x) for x in d.get("files_read") or []]
    traced = [str(e.get("result")) for e in d.get("trace") or []]
    check("files_read names the file the output came from",
          name and read == [name], (name, read, p.stderr[-600:]))
    check("…and so does the trace", name and any(name in t for t in traced), (name, traced))


def routes():
    print("== woollama route names ==")
    h = Home()
    h.write("f.py", "x = 1\n")
    h.write("rubric", "1. x\n")
    dev = FakeDevice(running=[CHAT]).start()
    router = FakeDevice(key="local", reply="via the router").start()
    base = dict(TTT_VIA_WOOLLAMA="1", TTT_WOOLLAMA_URL="http://" + router.addr)
    named = dict(base, TTT_WOOLLAMA_ROUTE="my-smart", TTT_WOOLLAMA_ROUTE_FAST="my-quick")
    for env, smart, fast in ((base, "tiiny-chat", "tiiny-fast"), (named, "my-smart", "my-quick")):
        for argv in (["code", "write x"], ["review", "f.py"], ["judge", "rubric", "f.py"]):
            for extra, want in (([], fast), (["--smart"], smart)):
                router.requests.clear()
                r = h.ttt(*argv, *extra, env=h.legacy(dev, **env))
                sent = [q["body"]["model"] for q in router.requests if q["body"]]
                check("`ttt %s` posts to %s" % (" ".join(argv[:1] + extra), want),
                      sent and sent[-1] == want + "/default", (r, sent))
    with open(os.path.join(td.REPO, "docs", "woollama.md")) as f:
        doc = f.read()
    for name in ("tiiny-chat", "tiiny-fast"):
        check("docs/woollama.md's example defines %s" % name,
              "[inferencers.%s]" % name in doc and "[inferencers.%s.virtual]" % name in doc)


GROUPS = {g.__name__: g for g in (checked_python, do_second_run_fails, do_one_run, routes)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, dc.skipped))
    sys.exit(1 if td.failed else 0)
