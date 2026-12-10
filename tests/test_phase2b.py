#!/usr/bin/env python3
"""What the 2026-12-09 live test found broken, and models chosen from the device.

    python3 tests/test_phase2b.py [group …]

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout.
"""
import os
import socket
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import ASR, CHAT, CHAT2, EMB, IMG, OCR, TTS, FakeDevice  # noqa: E402
from test_device import Home, check, script  # noqa: E402


def dead_address():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    addr = "127.0.0.1:%d" % s.getsockname()[1]
    s.close()
    return addr


def error_lines(stderr):
    """stderr without progress lines, which end in an ellipsis."""
    return [ln for ln in stderr.splitlines() if ln.strip() and not ln.endswith("…")]


def files(h):
    h.write("pic.png", "x")
    h.write("a.wav", "x")


# --------------------------------------------------------------------------
def a_pending():
    print("== A: a model still in `pending` is not loaded yet ==")
    h = Home()
    dev = FakeDevice(running=[CHAT], pending=4).start()
    r = h.ttt("embed", "x", env=h.legacy(dev))
    check("`ttt embed` waits until the model is in `running`, then succeeds",
          r[0] == 0 and "[0.5, 0.25]" in r[1], r)


def a_ocr_default():
    print("== A: the default OCR model id has the device's spelling ==")
    h = Home()
    files(h)
    dev = FakeDevice(running=[OCR], installed=[OCR]).start()
    r = h.ttt("ocr", "pic.png", env=h.legacy(dev))
    sent = [q["body"]["model"] for q in dev.requests if q["path"] == "/v1/chat/completions"]
    check("`ttt ocr` uses the loaded …-Turbo and loads or stops nothing",
          r[0] == 0 and sent == [OCR] and not dev.paths("/start") and not dev.paths("/stop"),
          (r, sent, dev.paths("/st")))


def a_not_installed():
    print("== A: a model that is not installed fails at once and unloads nothing ==")
    h = Home()
    files(h)
    dev = FakeDevice(running=[CHAT], installed=[CHAT]).start()
    h.unit("unit-a", dev)
    for argv, model in ((["embed", "x"], EMB), (["say", "x"], TTS), (["asr", "a.wav"], ASR),
                        (["image", "a cat"], IMG), (["ocr", "pic.png", "--model", CHAT2], CHAT2),
                        (["load", CHAT2], CHAT2)):
        if os.path.exists(h.tiiny_log):
            os.remove(h.tiiny_log)
        r = h.ttt("-C", "unit-a", *argv, env=h.env(TTT_LOAD_TIMEOUT="20"), timeout=15)
        err = "\n".join(error_lines(r[2]))
        check("`ttt %s` says it is not installed on unit-a and how to get it" % " ".join(argv),
              r[0] not in (0, 124) and "not installed" in err and "unit-a" in err
              and "tiiny download " in err and "Traceback" not in r[2], r)
        check("…and stops, starts and runs nothing",
              dev.running == [CHAT] and not dev.paths("/stop") and not dev.paths("/start")
              and not h.vendor_argv(), (dev.running, dev.paths("/st"), h.vendor_argv()))


def a_api():
    print("== A: `api` and `unload` report failure ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    r = h.ttt("api", "/boom", "--post", "{}", env=h.legacy(dev))
    check("`ttt api` exits non-zero on HTTP 500", r[0] != 0 and "500" in r[2], r)
    r = h.ttt("api", "/nowhere", env=h.legacy(dev))
    check("`ttt api` exits non-zero on HTTP 404", r[0] != 0 and "404" in r[2], r)
    h.unit("unit-a", dev)
    h.write("tiiny.exit", "1")
    r = h.ttt("-C", "unit-a", "unload", "no-such/model")
    check("`ttt unload` gives the vendor's output and exit code, and claims nothing",
          r[0] == 1 and "stub-tiiny" in r[1] and "unloaded:" not in r[1] + r[2], r)
    os.remove(os.path.join(h.root, "tiiny.exit"))
    r = h.ttt("-C", "unit-a", "load", EMB)
    check("`ttt load` passes -y, so the vendor CLI needs no terminal",
          r[0] == 0 and h.vendor_argv()[-3:] == ["load", "-y", EMB], (r, h.vendor_argv()))


def a_host_mgmt():
    print("== A: TIINY_HOST alone takes management to that host, not the bridge ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    r = h.ttt("api", "/models/running", env=h.env(TIINY_HOST=dev.addr, TIINY_MGMT=None,
                                                  TIINY_AUTH_KEY=dev.key))
    check("`ttt api` asks the host named in TIINY_HOST", r[0] == 0 and CHAT in r[1], r)


def a_dialog():
    print("== A: `dialog` sends the answer to stdout too ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    shown = os.path.join(h.root, "zenity.in")
    script(os.path.join(h.bin, "zenity"), "#!/bin/sh\ncat > %s\n" % shown)
    r = h.ttt("dialog", "hi", env=h.legacy(dev, DISPLAY=":0"))
    got = open(shown).read() if os.path.exists(shown) else ""
    check("the window shows the answer and stdout has it too",
          r[0] == 0 and dev.reply in got and dev.reply in r[1], (r, got))


def a_unreachable():
    print("== A: an unreachable device is one error line ==")
    h = Home()
    files(h)
    dead = dead_address()
    env = h.env(TIINY_HOST=dead, TIINY_AUTH_HOST=dead, TIINY_MGMT="http://%s/api/v1" % dead,
                TIINY_AUTH_KEY="k")
    for argv in (["embed", "x"], ["image", "a cat"], ["say", "x"], ["asr", "a.wav"],
                 ["load", "embed"], ["load", EMB], ["api", "/models/running"], ["logs"],
                 ["ocr", "pic.png"], ["rerank", "q", "x", "y"]):
        r = h.ttt(*argv, env=env)
        err = error_lines(r[2])
        check("`ttt %s`: one line naming the cause" % " ".join(argv),
              r[0] not in (0, 7, 124) and len(err) == 1 and "Traceback" not in r[2]
              and ("cannot reach" in err[0] or "no route" in err[0]), r)


T36 = "Qwen/Qwen3.6-35B-A3B-Turbo"
GEMMA = "google/gemma-4-26B-A4B-it"
QIMG = "abenzerps/Qwen-Image-2.1-Uncensored-Quantized"
ROLES = ("fast", "smart", "coder", "embed", "rerank", "ocr", "image", "tts", "asr", "music")


def table(text):
    return {ln.split()[0]: ln.split(None, 1)[1].strip() for ln in text.splitlines()
            if len(ln.split()) > 1}


def b_aliases():
    print("== B: roles resolve against what this device has installed ==")
    h = Home()
    dev = FakeDevice(running=[], installed=[CHAT2, T36, GEMMA, QIMG, "Qwen/Qwen3-Embedding-4b"]
                     ).start()
    env = h.legacy(dev)
    r = h.ttt("models", "--aliases", env=env)
    t = table(r[1])
    check("`ttt models --aliases` lists every role", r[0] == 0 and set(ROLES) <= set(t), r)
    check("the first installed preference wins, and the 30B family does not lead",
          t.get("fast") == T36 and t.get("smart") == T36 and t.get("coder") == T36, t)
    check("a role takes what is there when its first choice is not",
          t.get("embed") == "Qwen/Qwen3-Embedding-4b" and t.get("image") == QIMG, t)
    check("a role with nothing installed says so",
          all(t.get(x) == "not installed" for x in ("tts", "asr", "rerank", "music")), t)

    dev.installed[:] = [CHAT2]
    t = table(h.ttt("models", "--aliases", env=env)[1])
    check("with only a 30B installed, `fast` uses it", t.get("fast") == CHAT2, t)


def b_load():
    print("== B: `load` takes a role name ==")
    h = Home()
    dev = FakeDevice(running=[], installed=[CHAT2, T36]).start()
    h.unit("unit-a", dev)
    path = os.path.join(h.root, ".local/tiiny/unit-a.json")
    r = h.ttt("-C", "unit-a", "load", "fast")
    check("`ttt load fast` loads the first installed preference",
          r[0] == 0 and h.vendor_argv() == ["--config", path, "load", "-y", T36],
          (r, h.vendor_argv()))
    os.remove(h.tiiny_log)
    r = h.ttt("-C", "unit-a", "load", "tts", timeout=15)
    check("a role with nothing installed fails, saying what to download",
          r[0] not in (0, 124) and "no tts model" in r[2] and "unit-a" in r[2]
          and "tiiny download Supertone/supertonic-3" in r[2] and not h.vendor_argv(), r)
    h.write(".config/ttt/models", "fast = %s   # mine\n" % CHAT2)
    r = h.ttt("-C", "unit-a", "load", "fast")
    check("a line in ttt/models still wins over the built-in list",
          r[0] == 0 and h.vendor_argv()[-1] == CHAT2, (r, h.vendor_argv()))


GROUPS = {f.__name__: f for f in (a_pending, a_ocr_default, a_not_installed, a_api, a_host_mgmt,
                                  a_dialog,
                                  a_unreachable, b_aliases, b_load)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        for g in [g for g in GROUPS if g == name or g.startswith(name + "_")]:
            GROUPS[g]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
