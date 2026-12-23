#!/usr/bin/env python3
"""Terminal manners: Ctrl-C, -q and -v, doctor, list flags, many inputs, completion.

    python3 tests/test_cli_polish.py [group …]

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout.
"""
import os
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import CHAT, EMB, FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402
from test_new_routes import D3  # noqa: E402

PICK = '{"choice": "a", "scores": {"a": 8, "b": 3}, "reason": "cheaper"}'


def full(model):
    """A unit where `model` only fits once the chat model is unloaded."""
    return FakeDevice(running=[CHAT], installed=[CHAT, model], npu={CHAT: 95, model: 10},
                      slow=("/v1/systemone", 3)).start()


def interrupted(h, dev, argv, env, part):
    """Run ttt, press Ctrl-C once a request whose path holds `part` is with the device."""
    p = subprocess.Popen([td.TTT, *argv], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         stdin=subprocess.DEVNULL, text=True, env=env, cwd=h.root,
                         start_new_session=True)
    end = time.time() + 15
    while time.time() < end and not dev.paths(part) and p.poll() is None:
        time.sleep(0.05)
    time.sleep(0.3)  # the request is sent; the client now waits for the answer
    if p.poll() is None:
        os.killpg(p.pid, signal.SIGINT)
    try:
        out, err = p.communicate(timeout=20)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        out, err = p.communicate()
        return 124, out, "TIMEOUT " + err
    return p.returncode, out, err


def interrupt():
    print("== Ctrl-C and a closed pipe end a command without a trace ==")
    h = Home()
    for label, running, slow, argv in (
            ("prompt", [CHAT], "/v1/chat/completions", ["prompt", "hi"]),
            ("classify", [CHAT, D3], "/v1/systemone", ["classify", "Is it?", "x"]),
            ("decide", [CHAT], "/v1/chat/completions", ["decide", "q", "--option", "a",
                                                        "--option", "b"]),
            ("embed", [CHAT, EMB], "/v1/embeddings", ["embed", "x"])):
        dev = FakeDevice(running=running, reply=PICK, slow=(slow, 3)).start()
        r = interrupted(h, dev, argv, h.legacy(dev), slow)
        check("%s: Ctrl-C ends it as an interrupt (status 130, or death by SIGINT)" % label,
              r[0] in (130, -signal.SIGINT), r)
        check("%s: …and prints no trace" % label,
              "Traceback" not in r[2] and "KeyboardInterrupt" not in r[2], r)
        dev.stop()

    dev = full(D3)
    r = interrupted(h, dev, ["-R", "classify", "Is it?", "x"], h.legacy(dev), "/v1/systemone")
    check("-R classify: Ctrl-C still gives the chat model back",
          r[0] in (130, -signal.SIGINT) and dev.running == [CHAT] and "Traceback" not in r[2],
          (r, dev.running))
    dev.stop()

    dev = FakeDevice(running=[CHAT]).start()
    p = subprocess.run(["sh", "-c", '"$0" models --aliases | head -1', td.TTT],
                       capture_output=True, text=True, env=h.legacy(dev), cwd=h.root, timeout=25)
    check("a reader that closes the pipe early gets no trace",
          p.stdout.strip() and "Traceback" not in p.stderr and "BrokenPipe" not in p.stderr,
          (p.returncode, p.stdout, p.stderr))
    dev.stop()


GROUPS = {g.__name__: g for g in (interrupt,)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
