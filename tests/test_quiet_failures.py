#!/usr/bin/env python3
"""Failures that `ttt` used to keep quiet about, or blame on something else.

    python3 tests/test_quiet_failures.py [group …]

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout.
"""
import fcntl
import os
import re
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import ASR, CHAT, EMB, IMG, RERANK, TTS, FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402


def doctor():
    print("== doctor: a unit with no chat model does not pass ==")
    h = Home()
    for what, running in (("nothing loaded", []), ("only a speech model loaded", [TTS])):
        dev = FakeDevice(running=running).start()
        r = h.ttt("doctor", env=h.legacy(dev))
        check("%s: exit 1, and it says to load one" % what,
              r[0] == 1 and "ttt load fast" in r[1] and "all checks passed" not in r[1], r)
        dev.stop()
    dev = FakeDevice(running=[CHAT]).start()
    r = h.ttt("doctor", env=h.legacy(dev))
    check("with a chat model it passes, and prints no extra line",
          r[0] == 0 and "all checks passed" in r[1] and "chat model" not in r[1], r)
    dev.stop()
    dev = FakeDevice(running=[CHAT], locked=True).start()
    r = h.ttt("doctor", env=h.legacy(dev))
    check("a locked unit is still told to unlock, not to load a model",
          r[0] == 1 and "ttt unlock" in r[1] and "load fast" not in r[1], r)
    dev.stop()


def slow():
    print("== ask, prompt: a slow or stalled reply is not silent ==")
    h = Home()
    dev = FakeDevice(running=[CHAT], delay=1.5).start()
    for cmd in ("ask", "prompt"):
        r = h.ttt(cmd, "hi", env=h.legacy(dev, TTT_WAIT_NOTICE="0.3"))
        check("%s: says on stderr that it is waiting; stdout is the answer alone" % cmd,
              r[0] == 0 and "no answer from" in r[2] and r[1].strip() == dev.reply, r)
    began = time.time()
    r = h.ttt("ask", "hi", env=h.legacy(dev, TTT_TIMEOUT="0.5"))
    check("TTT_TIMEOUT ends the wait, and the error says stalled, not unreachable",
          r[0] == 1 and time.time() - began < 5 and "within 0.5s" in r[2]
          and "stalled" in r[2] and "cannot reach" not in r[2], r)
    for bad in ("soon", "0", "-3", "nan", "inf"):
        n = len(dev.paths("/chat/completions"))
        r = h.ttt("ask", "hi", env=h.legacy(dev, TTT_TIMEOUT=bad))
        check("TTT_TIMEOUT=%s is refused in one line, and nothing is sent" % bad,
              r[0] == 1 and "TTT_TIMEOUT" in r[2] and "Traceback" not in r[2]
              and len(dev.paths("/chat/completions")) == n, r)
    dev.stop()
    dev = FakeDevice(running=[CHAT]).start()
    r = h.ttt("ask", "hi", env=h.legacy(dev))
    check("a quick reply prints nothing on stderr", r[0] == 0 and r[2] == "", r)
    dev.stop()


def cut():
    print("== ask, prompt: an answer cut off at the limit says so ==")
    h = Home()
    dev = FakeDevice(running=[CHAT], finish="length").start()
    for cmd in ("ask", "prompt"):
        r = h.ttt(cmd, "hi", env=h.legacy(dev))
        check("%s: the text on stdout, the notice on stderr, exit code 4" % cmd,
              r[0] == 4 and r[1].strip() == dev.reply and "stops at the limit of 1200 tokens" in r[2], r)
    dev.stop()


def blocked_on(f, limit=30):
    """Wait until another process sleeps in flock() on the open file `f` (/proc/locks shows it as `->`)."""
    tail = ":%d " % os.fstat(f.fileno()).st_ino
    end = time.time() + limit
    while time.time() < end:
        with open("/proc/locks") as locks:
            if any("->" in line and "FLOCK" in line and tail in line for line in locks):
                return
        time.sleep(0.02)


def turns():
    print("== a chat model that another ttt has out for a moment is waited for ==")
    h = Home()
    folder = os.path.join(h.root, ".cache", "ttt")
    os.makedirs(folder)
    for argv in (["ask", "hi"], ["prompt", "hi"], ["code", "hi"],
                 ["decide", "which?", "--option", "a", "--option", "b"]):
        dev = FakeDevice(running=[], reply='{"choice": "a", "scores": {"a": 9, "b": 1}, '
                                           '"reason": "because"}').start()
        # What `ttt image` does: hold the lock while the chat model is unloaded.
        with open(os.path.join(folder, re.sub(r"[^\w.-]", "_", dev.addr) + ".lock"), "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)

            def give_back():
                blocked_on(f)  # not on a timer: under load `ttt` can start later than any fixed wait
                dev.running.append(CHAT)
                fcntl.flock(f, fcntl.LOCK_UN)

            timer = threading.Thread(target=give_back)
            timer.start()
            r = h.ttt(*argv, env=h.legacy(dev))
            timer.join()
        check("%s waits its turn, then answers" % argv[0],
              r[0] == 0 and "waiting for another request" in r[2]
              and "no chat model" not in r[2], r)
        dev.stop()
    dev = FakeDevice(running=[], installed=[TTS]).start()  # and none to load
    began = time.time()
    r = h.ttt("ask", "hi", env=h.legacy(dev))
    check("with nobody ahead, no chat model and none to load is still an error at once",
          r[0] == 1 and "no fast model on" in r[2] and time.time() - began < 5, r)
    dev.stop()


JOBS = (("embed", EMB, ["embed", "x"], "[0.5, 0.25]"),
        ("asr", ASR, ["asr", "a.wav"], "spoken words"),
        ("say", TTS, ["say", "x", "--out", "out.wav"], None),
        ("rerank", RERANK, ["rerank", "q", "one", "two"], "1. "))


def gives_back():
    print("== embed, asr, say, rerank: with -R, what the device unloaded is loaded again ==")
    for name, model, argv, _ in JOBS:
        h = Home()
        h.write("a.wav", "x")
        # The job's model needs more than what is free, so the chat model goes.
        dev = FakeDevice(running=[CHAT, IMG], installed=[CHAT, IMG, model],
                         npu={CHAT: 49, IMG: 32, model: 24}).start()
        r = h.ttt(*argv, "-R", env=h.legacy(dev))
        check("%s: works, and the chat model is back" % name,
              r[0] == 0 and sorted(dev.running) == sorted([CHAT, IMG]), (r, dev.running))
        r = h.ttt("ask", "hi", env=h.legacy(dev))
        check("%s: …so the next question is answered" % name, r[0] == 0, r)
        dev.stop()

        dev = FakeDevice(running=[CHAT], installed=[CHAT, model], npu={CHAT: 49, model: 24}).start()
        r = h.ttt(*argv, env=h.legacy(dev))
        check("%s: with room, nothing is stopped and the model stays loaded" % name,
              r[0] == 0 and dev.running == [CHAT, model] and not dev.paths("/stop"),
              (r, dev.running))
        dev.stop()


def keeps_the_result():
    print("== a failed restore does not lose the result ==")
    for name, model, argv, out in JOBS:
        h = Home()
        h.write("a.wav", "x")
        dev = FakeDevice(running=[CHAT], installed=[CHAT, model], refuse=(CHAT,),
                         npu={CHAT: 90, model: 24}).start()
        r = h.ttt(*argv, "-R", env=h.legacy(dev))
        saved = os.path.exists(os.path.join(h.root, "out.wav"))
        check("%s: the result is there, exit 1, and it names the command to run" % name,
              r[0] == 1 and "ttt load" in r[2] and CHAT in r[2] and "Traceback" not in r[2]
              and (saved if out is None else out in r[1]), r)
        if name == "say":
            dev.running = [CHAT]
            r = h.ttt("say", "x", "-R", env=h.legacy(dev))
            check("say: without --out, the error says where the audio is",
                  r[0] == 1 and "the audio was written to " in r[2], r)
        dev.stop()


GROUPS = {g.__name__: g for g in (doctor, slow, cut, turns, gives_back, keeps_the_result)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
