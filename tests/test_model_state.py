#!/usr/bin/env python3
"""Which models stay loaded: keep by default, `-R` to restore, `ttt state`.

    python3 tests/test_model_state.py [group …]

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
import test_music_port as mp  # noqa: E402
import fakedevice  # noqa: E402
from fakedevice import ASR, CHAT, EMB, MUSIC, RERANK, TTS, FakeDevice  # noqa: E402
from test_2b_fix import TIGHT, image_run  # noqa: E402
from test_device import Home, check  # noqa: E402
from test_new_routes import D3  # noqa: E402
from test_phase2b import QIMG  # noqa: E402

TEXT = "win a prize now"
# One model per chat role, so a case can tell which role was loaded.
THINK = "Qwen/Qwen3-30B-A3B-Thinking"          # only in `smart`
CODER = "Qwen/Qwen3-Coder-30B-A3B-Instruct"    # only in `coder`
fakedevice.TYPES.update({THINK: "Text Generation", CODER: "Text Generation"})
ROLES = [CHAT, THINK, CODER, TTS]
PICK = '{"choice": "a", "scores": {"a": 8, "b": 3}, "reason": "cheaper"}'
JOBS = (("embed", EMB, ["embed", "x"]),
        ("asr", ASR, ["asr", "a.wav"]),
        ("say", TTS, ["say", "x", "--out", "out.wav"]),
        ("rerank", RERANK, ["rerank", "q", "one", "two"]))


def full(model):
    """A unit where `model` only fits once the chat model is unloaded."""
    return FakeDevice(running=[CHAT], installed=[CHAT, model], npu={CHAT: 95, model: 10}).start()


def keeps():
    print("== a model that a command loads stays loaded; -R puts the rest back ==")
    h = Home()
    dev = full(D3)
    r = h.ttt("classify", "Is it spam?", TEXT, env=h.legacy(dev))
    check("classify: the answer comes and the classifier stays loaded",
          r[0] == 0 and dev.running == [D3], (r, dev.running))
    check("…and it says what the device unloaded and how to get it back",
          "the device unloaded %s" % CHAT in r[2] and "ttt load %s" % CHAT in r[2]
          and "-R" in r[2], r)
    starts = len(dev.paths("/start"))
    r = h.ttt("classify", "Is it spam?", TEXT, env=h.legacy(dev))
    check("classify again: nothing is loaded or stopped",
          r[0] == 0 and len(dev.paths("/start")) == starts and dev.running == [D3],
          (r, dev.paths("/start")))
    dev.stop()

    for label, argv, extra in (
            ("classify -R", ["classify", "Is it?", TEXT, "-R"], {}),
            ("-R classify", ["-R", "classify", "Is it?", TEXT], {}),
            ("classify --restore", ["classify", "Is it?", TEXT, "--restore"], {}),
            ("TTT_RESTORE=1 classify", ["classify", "Is it?", TEXT], {"TTT_RESTORE": "1"})):
        dev = full(D3)
        r = h.ttt(*argv, env=h.legacy(dev, **extra))
        check("%s: the classifier is unloaded and the chat model is back" % label,
              r[0] == 0 and dev.running == [CHAT] and "loaded %s again" % CHAT in r[2],
              (r, dev.running))
        dev.stop()

    dev = full(D3)
    conf = h.write("restore.config", "# always put models back\nTTT_RESTORE=1\n")
    r = h.ttt("classify", "Is it?", TEXT, env=h.legacy(dev, TTT_CONFIG=conf))
    check("TTT_RESTORE=1 in the config file does the same",
          r[0] == 0 and dev.running == [CHAT], (r, dev.running))
    dev.stop()

    for name, model, argv in JOBS:
        h = Home()
        h.write("a.wav", "x")
        dev = full(model)
        r = h.ttt(*argv, env=h.legacy(dev))
        check("%s: its model stays loaded" % name,
              r[0] == 0 and dev.running == [model], (r, dev.running))
        dev.stop()
        dev = full(model)
        r = h.ttt(*argv, "-R", env=h.legacy(dev))
        check("%s -R: the chat model is back" % name,
              r[0] == 0 and dev.running == [CHAT], (r, dev.running))
        dev.stop()

    for flags in ((), ("--keep",)):
        dev, r, made = image_run(TIGHT, *flags)
        check("image %s: the image model stays, and no line mentions --keep" % " ".join(flags),
              r[0] == 0 and made and dev.running == [QIMG] and "--keep" not in r[2],
              (r, dev.running))
        dev.stop()
        h, dev = mp.unit(running=[CHAT], npu=mp.TIGHT, port=8800)
        r, got = mp.music(h, *flags)
        check("music %s: the music model stays, and no line mentions --keep" % " ".join(flags),
              r[0] == 0 and dev.running == [MUSIC] and "--keep" not in r[2], (r, dev.running))
        dev.stop()
    dev, r, made = image_run(TIGHT, "-R")
    check("image -R: the chat model is back",
          r[0] == 0 and made and dev.running == [CHAT], (r, dev.running))
    dev.stop()
    h, dev = mp.unit(running=[CHAT], npu=mp.TIGHT, port=8800)
    r, got = mp.music(h, "-R")
    check("music -R: the chat model is back", r[0] == 0 and dev.running == [CHAT],
          (r, dev.running))
    dev.stop()

    dev, r, made = image_run(TIGHT, mode="fail")
    check("a failed render: its exit code, the image model stays, and it says what was unloaded",
          r[0] != 0 and not made and dev.running == [QIMG]
          and "the device unloaded %s" % CHAT in r[2] and "Traceback" not in r[2],
          (r, dev.running))
    dev.stop()

    h = Home()
    r = h.ttt("tiiny", "models", "-R")
    check("after `tiiny`, -R goes to the vendor CLI", "-R" in h.vendor_argv(), (r, h.vendor_argv()))


def autoload():
    print("== a chat command loads its role when no chat model is loaded ==")
    h = Home()
    h.write("f.py", "x = 1\n")
    h.write("rubric", "is it short?\n")
    for argv, want in ((["ask", "hi"], CHAT), (["prompt", "hi"], CHAT),
                       (["judge", "rubric", "f.py"], CHAT), (["decide", "which?", "--option", "a", "--option", "b"], CHAT),
                       (["code", "write x"], CODER), (["review", "f.py"], CODER),
                       (["ask", "--smart", "hi"], THINK), (["code", "--smart", "x"], THINK)):
        for running in ([], [TTS]):
            dev = FakeDevice(running=running, installed=ROLES,
                             reply=PICK if argv[0] == "decide" else "hello").start()
            r = h.ttt(*argv, env=h.legacy(dev))
            check("%s with %s loaded: it loads %s, says so, and answers"
                  % (" ".join(argv), running or "nothing", want),
                  r[0] == 0 and dev.running == running + [want] and "loading %s" % want in r[2]
                  and r[1].strip(), (r, dev.running))
            dev.stop()
    dev = FakeDevice(running=[CHAT], installed=ROLES).start()
    r = h.ttt("ask", "--smart", "hi", env=h.legacy(dev))
    check("--smart with an Instruct model loaded: nothing is loaded, and the note still prints",
          r[0] == 0 and dev.running == [CHAT] and not dev.paths("/start")
          and "--smart wants reasoning" in r[2], (r, dev.running))
    dev.stop()
    dev = FakeDevice(running=[], installed=[TTS]).start()
    r = h.ttt("ask", "hi", env=h.legacy(dev))
    check("no fast model installed: exit 1, it names the role, and nothing is started",
          r[0] == 1 and "no fast model on" in r[2] and not dev.paths("/start")
          and "Traceback" not in r[2], r)
    dev.stop()
    dev = FakeDevice(running=[], installed=ROLES).start()
    r = h.ttt("doctor", env=h.legacy(dev))
    check("doctor loads nothing and still says to load a chat model",
          r[0] == 1 and "ttt load fast" in r[1] and dev.running == [], (r, dev.running))
    dev.stop()
    h = Home()
    dev = full(D3)
    r = h.ttt("classify", "Is it spam?", TEXT, env=h.legacy(dev))
    r = h.ttt("ask", "hi", env=h.legacy(dev))
    check("after classify took the chat model's room, ask loads one and answers",
          r[0] == 0 and r[1].strip() and CHAT in dev.running, (r, dev.running))
    dev.stop()


GROUPS = {g.__name__: g for g in (keeps, autoload)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
