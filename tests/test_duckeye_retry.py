#!/usr/bin/env python3
"""`ttt duckeye --answer` gets a second command when the first one misses.

    python3 tests/test_duckeye_retry.py

Measured 2026-12-31 on a Tiiny Pocket: asked "Who created SQLite?", the device
searched for the word "created", matched nothing, and replied that the extract
did not answer -- naming `-s 'D. Richard Hipp'` as the better search. Nothing
ran it, so the question scored 0 of 3. These cases pin the retry: a miss earns
ONE more plan, the new plan passes the same guards as the first, and an answer
on the first try costs no extra request.

Hermetic: a throwaway home and a fake device. Needs `duckeye` on PATH, and
SKIPS loudly without it, as test_duckeye_guards.py does.
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from fakedevice import CHAT, FakeDevice  # noqa: E402
import test_device as td  # noqa: E402
from test_device import Home, check  # noqa: E402

HELPER = os.path.join(os.path.dirname(HERE), "bin", "tiiny-duckeye.py")

if shutil.which("duckeye") is None and not os.environ.get("DUCKEYE"):
    print("SKIPPED: duckeye is not on PATH, so the retry was not exercised.")
    raise SystemExit(0)


def plan(*args):
    return json.dumps({"file": "notes.md", "args": list(args), "why": "test"})


def run(replies, question="Who created SQLite?"):
    h = Home()
    h.write("work/notes.md", "# History\n\nD. Richard Hipp wrote SQLite in 2000.\n")
    # duckeye loads its DuckDB extensions from ~/.duckdb; the throwaway home
    # has none, so lend it the real one (read-only use).
    real = os.path.expanduser("~/.duckdb")
    if os.path.isdir(real):
        os.symlink(real, os.path.join(h.root, ".duckdb"))
    dev = FakeDevice(running=[CHAT], reply=list(replies)).start()
    p = subprocess.run([sys.executable, HELPER, question, "--path",
                        os.path.join(h.root, "work"), "--answer", "--quiet"],
                       capture_output=True, text=True, env=h.legacy(dev), timeout=60)
    sent = [q["body"]["messages"][-1]["content"] for q in dev.requests
            if q["path"].endswith("/chat/completions")]
    return p.returncode, p.stdout + p.stderr, sent


print("== a miss gets one more command, and its answer is printed ==")
rc, out, sent = run([plan("-s", "created"),
                     "NOT FOUND\nTry -s 'Hipp'.",
                     plan("-s", "Hipp"),
                     "D. Richard Hipp created SQLite."])
check("exit 0", rc == 0, out)
check("the second answer is printed", "D. Richard Hipp created SQLite." in out, out)
check("four requests: plan, answer, plan, answer", len(sent) == 4, len(sent))
check("the second plan request names the command that missed",
      len(sent) > 2 and "'-s' 'created'" in sent[2], sent[2:3])
check("the second answer request carries the second extract",
      len(sent) > 3 and "Hipp wrote SQLite" in sent[3], sent[3:4])

print("\n== an answer on the first try costs no extra request ==")
rc, out, sent = run([plan("-s", "Hipp"), "D. Richard Hipp."])
check("exit 0", rc == 0, out)
check("two requests only", len(sent) == 2, len(sent))

print("\n== one retry, not a loop ==")
rc, out, sent = run([plan("-s", "created"), "NOT FOUND\nfirst miss",
                     plan("-s", "authored"), "NOT FOUND\nsecond miss",
                     plan("-s", "never")])
check("four requests, then it stops", len(sent) == 4, len(sent))
check("the last reply is printed", "second miss" in out, out)

print("\n== the retry plan passes the same guards ==")
rc, out, sent = run([plan("-s", "created"), "NOT FOUND\nlook elsewhere",
                     json.dumps({"file": "../../etc/passwd", "args": ["-T"]})])
check("a retry plan outside --path is refused", rc != 0 and "outside --path" in out, (rc, out))

print("\n%d passed, %d failed" % (td.passed, td.failed))
sys.exit(1 if td.failed else 0)
