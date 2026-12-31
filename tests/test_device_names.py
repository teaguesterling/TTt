#!/usr/bin/env python3
"""Model names that the device sends cannot drive the terminal.

    python3 tests/test_device_names.py

A name with an escape sequence and bidi marks goes through the commands that print
device names. Hermetic like test_device.py, whose harness it borrows.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402

BIDI = "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
EVIL = "Qwen/Evil\x1b[31mred\u200fmid\u202ex\u2066y"


def clean(*texts):
    return all(not any(c in t for c in "\x1b\x9b\x07" + BIDI) for t in texts)


def names():
    h = Home()
    dev = FakeDevice(running=[EVIL], installed=[EVIL]).start()
    r = h.ttt("state", env=h.legacy(dev))
    check("ttt state: the name has no escape or bidi character, and the text stays",
          r[0] == 0 and clean(r[1], r[2]) and "Qwen/Evil" in r[1] and "mid" in r[1], r)
    dev.stop()
    dev = FakeDevice(installed=[EVIL], npu={EVIL: 10}, pending=50).start()
    r = h.ttt("ask", "--model", EVIL, "hi",
              env=h.legacy(dev, TTT_LOAD_TIMEOUT="1", TTT_LOAD_POLL="0.2"))
    check("ttt ask: a load that does not finish names the model with no escape or bidi character",
          r[0] == 1 and "did not report loaded" in r[2] and clean(r[1], r[2]), r)
    dev.stop()


GROUPS = {g.__name__: g for g in (names,)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed" % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
