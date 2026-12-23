#!/usr/bin/env python3
"""`music` and `logs` use the unit's main port; `music` puts the NPU back.

    python3 tests/test_music_port.py [group …]

Binds ports 80 and 8800 on loopback, so run it in its own network namespace:
    unshare -rn sh -c "ip link set lo up && exec python3 -I tests/test_music_port.py"

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import CHAT, MUSIC, FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402

HAVE = [CHAT, MUSIC]
TIGHT = {CHAT: 90, MUSIC: 20}  # the two do not fit together


def music(h, *extra):
    out = os.path.join(h.root, "tune.wav")
    r = h.ttt("-C", "unit-a", "music", "a tune", "--seconds", "5", "--out", out, *extra)
    got = open(out, "rb").read() if os.path.exists(out) else b""
    return r, got


def unit(**knobs):
    h = Home()
    dev = FakeDevice(installed=HAVE, **knobs).start()
    h.unit("unit-a", dev)
    return h, dev


def main_port():
    print("== `music` uses the unit's main port; nothing listens on 8800 ==")
    h, dev = unit(running=[CHAT])
    r, got = music(h)
    check("it loads the model and writes the audio",
          r[0] == 0 and got == b"RIFFmusic" and MUSIC in dev.running
          and "/v1/music/generate/preview" in dev.paths(), (r, dev.paths()))
    r, got = music(h, "--full")
    check("--full resumes on the same port",
          r[0] == 0 and "/v1/music/generate/resume" in dev.paths(), (r, dev.paths()))


def fallback():
    print("== a main port that answers 404 sends `music` to 8800 ==")
    h, dev = unit(running=[MUSIC], music=False)
    old = FakeDevice(running=[MUSIC], port=8800).start()
    r, got = music(h, "--full")
    check("it asks the main port first, then renders and resumes on 8800",
          r[0] == 0 and got == b"RIFFmusic" and len(dev.paths("/v1/music/")) == 1
          and len(old.paths("/v1/music/")) == 2, (r, dev.paths(), old.paths()))
    old.stop()


def displaced():
    print("== `music -R` puts back what the device unloaded for it ==")
    # The unit itself on 8800, so only the load handling differs between versions.
    for label, knobs, ok in (("a render", {}, True), ("a failed render", {"music": "fail"}, False)):
        h, dev = unit(running=[CHAT], npu=TIGHT, port=8800, **knobs)
        r, got = music(h, "-R")
        check("after %s the chat model is back and the music model is out" % label,
              (r[0] == 0) is ok and dev.running == [CHAT] and "no room" in r[2]
              and "loaded %s again" % CHAT in r[2], (r, dev.running))
        dev.stop()
    h, dev = unit(running=[CHAT], npu=TIGHT, port=8800)
    r, got = music(h, "--keep")
    check("--keep leaves the music model loaded and says how to get the rest back",
          r[0] == 0 and dev.running == [MUSIC] and "stays loaded" in r[2]
          and "load %s" % CHAT in r[2], (r, dev.running))
    dev.stop()


def logs():
    print("== `logs` asks the main port, and 8800 only after a 404 ==")
    h, dev = unit(logs=True)
    old = FakeDevice(logs=True, port=8800).start()
    r = h.ttt("-C", "unit-a", "logs")
    check("a unit that serves logs on its main port is not asked on 8800",
          r[0] == 0 and "a log line" in r[1] and not old.requests, (r, old.paths()))
    h2, dev2 = unit()
    r = h2.ttt("-C", "unit-a", "logs")
    check("after a 404 it reads them from 8800",
          r[0] == 0 and "a log line" in r[1] and dev2.paths("model-logs") and old.requests,
          (r, dev2.paths(), old.paths()))
    old.stop()


def import_host():
    print("== `tiiny-import-model.sh --host` uses the main port, 8800 only after a 404 ==")
    for label, mgmt in (("port 80", True), ("8800, after a 404 on port 80", False)):
        h = Home()
        dev = FakeDevice(port=80, mgmt=mgmt).start()
        old = FakeDevice(port=8800).start()
        subprocess.run([os.path.join(td.REPO, "bin/tiiny-import-model.sh"),
                        "https://example.invalid/org/model", "--inspect-only",
                        "--host", "127.0.0.1"], env=h.env(TIINY_AUTH_KEY=dev.key), cwd=h.root,
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=40)
        used, unused = (dev, old) if mgmt else (old, dev)
        check("it inspects on %s" % label,
              used.paths("import/inspect") and not unused.paths("import/inspect")
              and dev.requests, (dev.paths(), old.paths()))
        dev.stop()
        old.stop()


GROUPS = {g.__name__: g for g in (main_port, fallback, displaced, logs, import_host)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
