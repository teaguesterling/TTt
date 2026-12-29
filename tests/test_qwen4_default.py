#!/usr/bin/env python3
"""The chat role aliases (`fast`, `coder`, `ocr`) mean Qwen/Qwen4-35B-A3B when it is installed.

    python3 tests/test_qwen4_default.py

Aliases are first-installed-wins and are not per device, so every unit that has Qwen4
installed follows. A unit without it still gets Qwen3.6-35B-A3B-Turbo.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
os.environ["TTT_MODELS"] = os.path.join(HERE, "no-such-models-file")  # no user alias lines
import tiinylib as t  # noqa: E402
from test_device import check  # noqa: E402
import test_device  # noqa: E402

Q4 = "Qwen/Qwen4-35B-A3B"
T36 = "Qwen/Qwen3.6-35B-A3B-Turbo"


def pick(role, installed):
    return next((m for m in t.ROLES[role] if m in installed), "")


for role in ("fast", "coder", "ocr"):
    check("%s gives Qwen4 when Qwen4 and Turbo are both installed" % role,
          pick(role, {Q4, T36}) == Q4, pick(role, {Q4, T36}))
    check("%s still gives Turbo on a unit without Qwen4" % role,
          pick(role, {T36}) == T36, pick(role, {T36}))
check("`smart` is not a chat default and keeps Qwen3.6-35B-A3B first",
      t.ROLES["smart"][0] == "Qwen/Qwen3.6-35B-A3B", t.ROLES["smart"][0])
sys.exit(1 if test_device.failed else 0)
