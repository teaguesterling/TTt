#!/usr/bin/env python3
"""`ttt image` retries once when the device dropped the image model part-way.

    python3 tests/test_image_retry.py

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout. The vendor CLI is a stub that counts its runs. On its
first run it waits for the test to say what the device did meanwhile.
"""
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import CHAT, IMG, FakeDevice  # noqa: E402
from test_device import Home, check, script  # noqa: E402


def setup(first_exit=1, second_exit=0, sleep_first=None):
    """A home whose `tiiny run image` stub counts runs. Run 1 signals and waits for the test."""
    h = Home()
    runs = os.path.join(h.root, "runs")
    go = os.path.join(h.root, "go")
    script(os.path.join(h.bin, "tiiny"),
           '#!/bin/sh\n'
           'case " $* " in *" run image "*) ;; *) exit 0;; esac\n'
           'echo x >> %(runs)s; n=$(wc -l < %(runs)s)\n'
           'out=; prev=; for a in "$@"; do [ "$prev" = -o ] && out="$a"; prev="$a"; done\n'
           'if [ "$n" = 1 ]; then\n'
           '  i=0; while [ ! -f %(go)s ] && [ $i -lt 100 ]; do sleep 0.1; i=$((i+1)); done\n'
           '  %(first)s\n'
           '  [ %(e1)d = 0 ] && printf PNGfake > "$out"; exit %(e1)d\n'
           'fi\n'
           'printf PNGfake2 > "$out"; exit %(e2)d\n'
           % dict(runs=runs, go=go, e1=first_exit, e2=second_exit,
                  first="sleep %s" % sleep_first if sleep_first else ":"))
    # A 300 s timeout would make the test slow: shorten it for the child python only.
    with open(os.path.join(h.guard, "sitecustomize.py"), "a") as f:
        f.write("import subprocess as _s\n_r = _s.run\n"
                "def run(*a, **k):\n"
                "    if k.get('timeout') == 300 and os.environ.get('TEST_SHORT'):\n"
                "        k['timeout'] = float(os.environ['TEST_SHORT'])\n"
                "    return _r(*a, **k)\n"
                "_s.run = run\nimport os\n")
    return h, runs, go


def count(runs):
    return len(open(runs).read().split()) if os.path.exists(runs) else 0


def drive(dev, runs, go, drop):
    """When run 1 starts: (maybe) drop the model on the fake device, then let the stub go on."""
    def work():
        for _ in range(300):   # run 1 has started: the model is loaded by now
            if count(runs):
                break
            time.sleep(0.1)
        if drop:
            dev.running[:] = [m for m in dev.running if m != IMG]
        open(go, "w").close()
    threading.Thread(target=work, daemon=True).start()


def case(first_exit=1, second_exit=0, drop=True, env=None):
    h, runs, go = setup(first_exit, second_exit, sleep_first=(5 if env else None))
    dev = FakeDevice(running=[CHAT, IMG]).start()
    out = os.path.join(h.root, "i.png")
    if not env:
        drive(dev, runs, go, drop)
    else:
        open(go, "w").close()
    r = h.ttt("image", "a cat", "--out", out, env=h.legacy(dev, **(env or {})), timeout=60)
    pic = open(out, "rb").read() if os.path.exists(out) else None
    dev.stop()
    return r, count(runs), pic


def retry():
    print("== ttt image: one retry when the device dropped the model ==")
    r, n, pic = case(1, 0, drop=True)
    check("(a) run 1 fails and the model is gone: one retry, the note once, picture written, exit 0",
          r[0] == 0 and n == 2 and pic == b"PNGfake2" and r[2].count("dropped") == 1, (r, n, pic))
    r, n, pic = case(1, 0, drop=False)
    check("(b) run 1 fails and the model is still loaded: no retry, the error as before",
          r[0] != 0 and n == 1 and pic is None and "exited 1" in r[2] and "dropped" not in r[2], (r, n))
    r, n, pic = case(1, 1, drop=True)
    check("(c) the retry fails too: one error, no third run",
          r[0] != 0 and n == 2 and pic is None and r[2].count("exited 1") == 1, (r, n))
    r, n, pic = case(0, 0, drop=True, env={"TEST_SHORT": "2"})
    check("(d) a timeout is not retried",
          r[0] != 0 and n == 1 and "did not finish" in r[2], (r, n))
    r, n, pic = case(0, 0, drop=False)
    check("(e) a good first run runs the vendor once",
          r[0] == 0 and n == 1 and pic == b"PNGfake", (r, n, pic))


if __name__ == "__main__":
    retry()
    print("\n%d passed, %d failed" % (td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
