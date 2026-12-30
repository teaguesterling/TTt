#!/usr/bin/env python3
"""The `fast` role: a loaded small model first, then a loaded default, then a small one
that is installed. Reasoning is off. `default` names the loaded default chat model.

    python3 tests/test_fast_role.py

Hermetic like test_device.py, whose harness it borrows.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
import test_device as td  # noqa: E402
import urllib.parse  # noqa: E402
from fakedevice import CHAT, CHAT2, EMB, OCR, TYPES, FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402

GEMMA = "google/gemma-4-26B-A4B-it"  # a default model (_GEMMA) that is not the Turbo
SMALL2 = "Qwen/Qwen3-4B-Instruct-2507"
TYPES[SMALL2] = "Text Generation"


def started(dev, model):
    return any(urllib.parse.quote(model, safe="") in p for p in dev.paths("/start"))


def run(running, installed, *argv, setting=None, models=None):
    """ttt on a fake device -> (result, the device, the model of the last chat request)."""
    h = Home()
    dev = FakeDevice(running=list(running), installed=list(installed)).start()
    extra = {"TTT_CHAT_SCOPE": "t"}
    if models:  # the user's own `alias = model` lines
        extra["TTT_MODELS"] = h.write("models", models)
    env = h.legacy(dev, **extra)
    if setting:
        h.ttt("config", "set", *setting, env=env)
    r = h.ttt(*argv, env=env)
    bodies = [q["body"] for q in dev.requests if q["path"].endswith("/chat/completions")]
    dev.stop()
    return r, dev, (bodies[-1] if bodies else {})


def reasoning(body):
    return (body.get("chat_template_kwargs") or {}).get("enable_thinking") is not False \
        and body.get("enable_thinking") is not False


def loaded_first():
    print("== fast: a loaded small model, then a loaded default, then an installed small one ==")
    # Teague: a model that is already loaded is faster than loading a new one.
    r, dev, b = run([CHAT], [CHAT, OCR, SMALL2], "-m", "fast", "ask", "hi")
    check("step 1: a small model is loaded: fast uses it and loads nothing",
          r[0] == 0 and b.get("model") == CHAT and not dev.paths("/start"), (r, dev.running, b.get("model")))
    r, dev, b = run([SMALL2], [CHAT, OCR, SMALL2], "-m", "fast", "ask", "hi")
    check("step 1: the second small model counts as small too",
          r[0] == 0 and b.get("model") == SMALL2 and not dev.paths("/start"), (r, b.get("model")))
    # Teague: the default is the next fastest; a swap takes minutes.
    r, dev, b = run([GEMMA], [GEMMA, OCR, CHAT], "-m", "fast", "ask", "hi")
    check("step 2: a default model is loaded and no small one: fast uses it",
          r[0] == 0 and b.get("model") == GEMMA and not dev.paths("/start"), (r, dev.running, b.get("model")))
    r, dev, b = run([GEMMA, CHAT], [GEMMA, OCR, CHAT], "-m", "fast", "ask", "hi")
    check("a small model beats a default model when both are loaded",
          r[0] == 0 and b.get("model") == CHAT and not dev.paths("/start"), (r, b.get("model")))
    # Teague: small as the fallback, loaded as today.
    r, dev, b = run([EMB], [EMB, OCR, CHAT, SMALL2], "ask", "hi")
    check("step 3: no chat model loaded: ask loads the first small model that is installed",
          r[0] == 0 and b.get("model") == CHAT and started(dev, CHAT), (r, dev.paths("/start")))
    r, dev, b = run([EMB], [EMB, OCR, SMALL2], "-m", "fast", "ask", "hi")
    check("step 3: the first small model is not installed: the second one is loaded",
          r[0] == 0 and b.get("model") == SMALL2, (r, b.get("model")))
    # Teague: only a general instruct model counts as the default.
    r, dev, b = run([CHAT2], [CHAT2, OCR, CHAT], "-m", "fast", "ask", "hi")
    check("a loaded model that is neither small nor a default is not used: fast falls to step 3",
          r[0] == 0 and b.get("model") == CHAT and started(dev, CHAT), (r, dev.paths("/start")))
    r, dev, b = run([GEMMA], [GEMMA, OCR, CHAT], "ask", "hi")
    check("ask with no -m still uses what is loaded", r[0] == 0 and b.get("model") == GEMMA, (r, b.get("model")))


def reasoning_off():
    print("== fast: reasoning off, unless --think says otherwise ==")
    # Teague: fast runs with reasoning off; the setting chat.think must not turn it on for fast.
    r, dev, b = run([CHAT], [CHAT], "-m", "fast", "ask", "hi", setting=("chat.think", "1"))
    check("-m fast: the request turns reasoning off, even with chat.think=1",
          r[0] == 0 and b and not reasoning(b), (r, b))
    r, dev, b = run([CHAT], [CHAT], "-m", "fast", "ask", "hi")
    check("-m fast alone: the request turns reasoning off", r[0] == 0 and b and not reasoning(b), (r, b))
    # Teague: an explicit --think wins.
    r, dev, b = run([CHAT], [CHAT], "-m", "fast", "ask", "--think", "hi")
    check("-m fast --think: the request lets the model reason", r[0] == 0 and b and reasoning(b), (r, b))
    r, dev, b = run([CHAT], [CHAT], "-m", "fast", "--think", "ask", "hi", setting=("chat.think", "1"))
    check("-m fast --think with chat.think=1: reasoning on", r[0] == 0 and b and reasoning(b), (r, b))
    # Teague: only the fast role changes.
    r, dev, b = run([CHAT], [CHAT], "ask", "hi", setting=("chat.think", "1"))
    check("no -m: chat.think=1 still turns reasoning on", r[0] == 0 and b and reasoning(b), (r, b))


def default_name():
    print("== -m default: the loaded default chat model, or one clear line ==")
    # Teague: the name `default` is the loaded default chat model.
    r, dev, b = run([OCR], [OCR, CHAT], "-m", "default", "ask", "hi")
    check("-m default with a default model loaded uses it and loads nothing",
          r[0] == 0 and b.get("model") == OCR and not dev.paths("/start"), (r, dev.running, b.get("model")))
    # Teague: if none is loaded it fails, it does not load anything.
    r, dev, b = run([CHAT], [CHAT, OCR], "-m", "default", "ask", "hi")
    check("-m default with no default model loaded: exit 1, one line, nothing loaded or stopped",
          r[0] == 1 and "default" in r[2] and "loaded" in r[2] and len(r[2].strip().splitlines()) == 1
          and not dev.paths("/start") and not dev.paths("/stop") and not b, (r, dev.paths("/start")))
    r, dev, b = run([], [OCR, CHAT], "-m", "default", "ask", "hi")
    check("-m default with nothing loaded fails the same way and loads nothing",
          r[0] == 1 and "default" in r[2] and not dev.paths("/start"), (r, dev.paths("/start")))


def unchanged():
    print("== other roles and the user's own names are unchanged ==")
    import tiinylib as t
    os.environ["TTT_MODELS"] = os.path.join(HERE, "no-such-models-file")
    dev = t.Device("192.0.2.9", "k", "test", "plain")
    have = {OCR, CHAT, GEMMA, "Qwen/Qwen3.6-35B-A3B"}
    # Teague: smart, coder and the rest keep their order.
    check("smart picks as before", dev.pick("smart", have) == "Qwen/Qwen3.6-35B-A3B", dev.pick("smart", have))
    check("coder picks as before", dev.pick("coder", have) == OCR, dev.pick("coder", have))
    check("the old role `small` lists the same small models, in one tuple",
          tuple(t.ROLES["small"]) == tuple(getattr(t, "SMALL", ())) and t.ROLES["small"][0] == "Qwen/Qwen3-8B",
          getattr(t, "SMALL", None))
    # Teague: existing aliases keep working.
    r, dev, b = run([CHAT], [CHAT, CHAT2], "-m", "fast", "ask", "hi", models="fast = %s\n" % CHAT2)
    check("a user alias for fast still wins", r[0] == 0 and b.get("model") == CHAT2, (r, b.get("model")))
    r, dev, b = run([CHAT], [CHAT, OCR], "-m", "Qwen/Qwen3-8B", "ask", "hi")
    check("a long model id still works", r[0] == 0 and b.get("model") == CHAT, (r, b.get("model")))


GROUPS = {f.__name__: f for f in (loaded_first, reasoning_off, default_name, unchanged)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped" % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
