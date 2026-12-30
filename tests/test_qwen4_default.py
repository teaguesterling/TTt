#!/usr/bin/env python3
"""The chat role aliases (`fast`, `coder`, `ocr`) follow a per-device setting.

    python3 tests/test_qwen4_default.py

A [[device]] in ttt/devices.toml can say `chat = "Qwen/Qwen4-35B-A3B"`: that unit gets
that model for fast, coder and ocr when it is installed. A unit with no such line
uses the global order, which now gives Qwen4-35B-A3B first. A unit can still pick
Qwen3.6-35B-A3B-Turbo with `chat = "Qwen/Qwen3.6-35B-A3B-Turbo"`.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
CONF = tempfile.mkdtemp(prefix="ttt-qwen4-")
os.makedirs(os.path.join(CONF, "ttt"))
with open(os.path.join(CONF, "ttt", "devices.toml"), "w") as f:
    f.write('[[device]]\nname = "qwen4-unit"\nip = "192.0.2.1"\nchat = "Qwen/Qwen4-35B-A3B"\n\n'
            '[[device]]\nname = "turbo-unit"\nip = "192.0.2.2"\nchat = "Qwen/Qwen3.6-35B-A3B-Turbo"\n\n'
            '[[device]]\nname = "plain-unit"\nip = "192.0.2.4"\n')
os.environ["XDG_CONFIG_HOME"] = CONF
os.environ["TTT_MODELS"] = os.path.join(HERE, "no-such-models-file")  # no user alias lines
os.environ["TIINY_AUTH_KEY"] = "test-key-not-a-secret"
os.environ.pop("TTT_KEY_NO_ENV", None)
import tiinylib as t  # noqa: E402
from test_device import check  # noqa: E402
import test_device  # noqa: E402

Q4 = "Qwen/Qwen4-35B-A3B"
T36 = "Qwen/Qwen3.6-35B-A3B-Turbo"
BOTH = {Q4, T36}

for role in ("fast", "coder", "ocr"):
    pyg = t._named("qwen4-unit").pick(role, BOTH)
    check("qwen4-unit: %s gives Qwen4 when Qwen4 and Turbo are both installed" % role, pyg == Q4, pyg)
    puf = t._named("turbo-unit").pick(role, BOTH)
    check("turbo-unit: %s keeps Turbo when its chat setting names Turbo" % role, puf == T36, puf)
    unk = t.Device("192.0.2.3", "k", "test", "other").pick(role, BOTH)
    check("a device with no setting: %s gives Qwen4 (the global default)" % role, unk == Q4, unk)
    pln = t._named("plain-unit").pick(role, BOTH)
    check("plain-unit: %s gives Qwen4 with no chat line" % role, pln == Q4, pln)
    only_t = t._named("plain-unit").pick(role, {T36})
    check("plain-unit: %s falls back to Turbo when only Turbo is installed" % role, only_t == T36, only_t)
    only = t._named("qwen4-unit").pick(role, {T36})
    check("qwen4-unit: %s falls back to Turbo when Qwen4 is not installed" % role, only == T36, only)
for role in ("smart", "embed"):
    got = t._named("qwen4-unit").pick(role, BOTH | {"Qwen/Qwen3.6-35B-A3B", "Qwen/Qwen3-Embedding-0.6B"})
    want = t.ROLES[role][0]
    check("qwen4-unit: %s is not a chat default and keeps its own order" % role, got == want, got)
check("a device with a chat setting can still send a chat request (Device.chat stays a method)",
      callable(t._named("qwen4-unit").chat), type(t._named("qwen4-unit").chat))
sys.exit(1 if test_device.failed else 0)
