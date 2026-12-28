#!/usr/bin/env python3
"""What the 2026-12-09 live test found broken, and models chosen from the device.

    python3 tests/test_phase2b.py [group …]

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout.
"""
import os
import socket
import struct
import subprocess
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import ASR, CHAT, CHAT2, EMB, IMG, OCR, RERANK, TTS, FakeDevice  # noqa: E402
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


def a_load_no_tty():
    print("== A: `load` works with no terminal, where the vendor CLI cannot ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    h.unit("unit-a", dev)
    os.rename(os.path.join(h.bin, "tiiny"), os.path.join(h.bin, "tiiny.base"))
    # The vendor CLI as measured: `load -y` still opens /dev/tty.
    script(os.path.join(h.bin, "tiiny"), '''#!/bin/sh
case " $* " in *" load "*)
  echo "could not open a new TTY: open /dev/tty: no such device or address"; exit 1;; esac
exec %s "$@"
''' % os.path.join(h.bin, "tiiny.base"))
    p = subprocess.run(["setsid", "-w", td.TTT, "-C", "unit-a", "load", EMB], env=h.env(),
                       capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=25,
                       cwd=h.root)
    r = (p.returncode, p.stdout, p.stderr)
    check("it loads the model through the device API, beside the chat model",
          r[0] == 0 and "loaded: " + EMB in r[1] and dev.running == [CHAT, EMB]
          and not dev.paths("/stop"), (r, dev.running))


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


def png(w, h):
    """A solid green PNG, by hand: the stub vendor CLI's picture."""
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data)))
    rows = (b"\x00" + b"\x14\xc8\x14" * w) * h
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def vendor_painter(h, mode="ok"):
    """A `tiiny` whose `run image` writes a picture to -o, or fails to."""
    src = os.path.join(h.root, "painted.png")
    with open(src, "wb") as f:
        f.write(png(64, 64))
    os.rename(os.path.join(h.bin, "tiiny"), os.path.join(h.bin, "tiiny.base"))
    body = {"ok": 'cp %s "$out"' % src, "fail": 'echo "HTTP 500 from the device" >&2; exit 1',
            "silent": "exit 0"}[mode]
    script(os.path.join(h.bin, "tiiny"), '''#!/bin/sh
case " $* " in *" run image "*)
  printf "%%s\\n" "$@" > %s
  out=; prev=; for a in "$@"; do [ "$prev" = -o ] && out="$a"; prev="$a"; done
  %s; exit 0;; esac
exec %s "$@"
''' % (h.tiiny_log, body, os.path.join(h.bin, "tiiny.base")))


def c_image():
    print("== C: `image` runs the vendor CLI with the image model this unit has ==")
    h = Home()
    dev = FakeDevice(running=[CHAT], installed=[CHAT, QIMG]).start()
    h.unit("unit-a", dev)
    vendor_painter(h)
    out = os.path.join(h.root, "apple.png")
    r = h.ttt("-C", "unit-a", "image", "a red apple", "--out", out)
    argv = h.vendor_argv()
    check("it writes the picture and prints its path",
          r[0] == 0 and r[1].strip() == out and os.path.exists(out)
          and open(out, "rb").read()[:4] == b"\x89PNG", r)
    path = os.path.join(h.root, ".local/tiiny/unit-a.json")
    check("…through `tiiny --config <unit> run image -m <installed model>`",
          argv[:5] == ["--config", path, "run", "image", "-m"] and QIMG in argv, argv)
    check("…after loading the model beside the chat model",
          dev.running == [CHAT, QIMG] and not dev.paths("/stop"), dev.running)

    r = h.ttt("-C", "unit-a", "image", "a red apple", "--px", "16", "--out", out)
    size = struct.unpack(">II", open(out, "rb").read()[16:24]) if r[0] == 0 else None
    check("--px still makes the sprite, and says that its name is now --sprite",
          size == (16, 16) and "--sprite" in r[2], (r, size))
    r = h.ttt("-C", "unit-a", "image", "a red apple", "--sprite", "16", "--out", out)
    size = struct.unpack(">II", open(out, "rb").read()[16:24]) if r[0] == 0 else None
    check("--sprite N makes an N pixel sprite from the vendor's picture, with no notice",
          size == (16, 16) and "--sprite" not in r[2], (r, size))

    def after(flag):
        argv = h.vendor_argv()
        return argv[argv.index(flag) + 1] if flag in argv else None
    r = h.ttt("-C", "unit-a", "image", "a red apple", "--out", out)
    check("with no --size and no --steps, the vendor CLI gets neither and uses its own defaults",
          r[0] == 0 and after("--size") is None and after("--steps") is None, (r, h.vendor_argv()))
    r = h.ttt("-C", "unit-a", "image", "a red apple", "--size", "1024", "--steps", "20", "--out", out)
    check("--size N asks the device for an N by N picture, --steps N for N sampling steps, and ttt says the size",
          r[0] == 0 and after("--size") == "1024:1024" and after("--steps") == "20" and "1024x1024" in r[2],
          (r, h.vendor_argv()))
    r = h.ttt("-C", "unit-a", "image", "a red apple", "--size", "768x512", "--out", out)
    check("--size WxH asks for that width and height", r[0] == 0 and after("--size") == "768:512", (r, h.vendor_argv()))
    r = h.ttt("-C", "unit-a", "image", "a red apple", "--out", out, env=dict(h.env(), TTT_IMAGE_SIZE="1024", TTT_IMAGE_STEPS="12"))
    by_setting = (after("--size"), after("--steps"))
    r2 = h.ttt("-C", "unit-a", "image", "a red apple", "--size", "256", "--out", out, env=dict(h.env(), TTT_IMAGE_SIZE="1024"))
    check("the image.size and image.steps settings give the defaults, and a flag wins",
          r[0] == 0 and r2[0] == 0 and by_setting == ("1024:1024", "12") and after("--size") == "256:256",
          (r, r2, by_setting, h.vendor_argv()))
    n = len(dev.requests)
    bad = [h.ttt("-C", "unit-a", "image", "a red apple", *words, "--out", out)
           for words in (("--size", "big"), ("--size", "0"), ("--size", "512x"), ("--steps", "0"), ("--steps", "many"),
                         ("--sprite", "x"))]
    check("a size, a step count or a sprite size that is no number above 0 stops the call before the device is asked",
          [b[0] for b in bad] == [2] * 6 and len(dev.requests) == n and all("Traceback" not in b[2] for b in bad), bad)
    r = h.ttt("-C", "unit-a", "image", "a red apple", "--transparent", "--out", out)
    kind = open(out, "rb").read()[25] if r[0] == 0 else None
    check("--transparent still gives an RGBA picture", kind == 6, (r, kind))

    for mode, what in (("fail", "the vendor fails"), ("silent", "the vendor writes no file")):
        h2 = Home()
        h2.unit("unit-a", dev)
        vendor_painter(h2, mode)
        old = h2.write("old.png", "an earlier picture")
        r = h2.ttt("-C", "unit-a", "image", "a red apple", "--out", old)
        check("when %s, ttt exits non-zero and leaves the old file alone" % what,
              r[0] not in (0, 124) and open(old).read() == "an earlier picture"
              and "Traceback" not in r[2], r)


CORPUS_PY = '''# tiibrarian's corpus module as it is now: no CORPUS, no shortlist.
import json, os, urllib.request
SHARDS = [p for p in os.environ.get("TIIBRARIAN_VORTEX_SHARDS", "").split(":") if p]
SL_DB = os.environ.get("TIIBRARIAN_SL_DB", "")

def embed_query(text, timeout=60):
    req = urllib.request.Request(os.environ["TIINY_EMBED_URL"], method="POST",
        data=json.dumps({"model": "Qwen/Qwen3-Embedding-0.6B", "input": text}).encode(),
        headers={"Authorization": "Bearer " + os.environ["TIINY_AUTH_KEY"]})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())["data"][0]["embedding"]

class Con:
    def close(self): pass

def connect():
    return Con()

def retrieve(qvec, topk=8, con=None, shards=None, sources=None):
    return [{"n": 1, "book": "water.pdf", "page": 3, "text": "Boil the water.", "score": 0.9}]

def locator_str(hit):
    return "%s#p.%d" % (hit["book"], hit["page"])
'''


def d_librarian():
    print("== D: `ask --librarian` speaks tiibrarian's current API ==")
    h = Home()
    dev = FakeDevice(running=[CHAT], reply="Boil it [1].").start()
    h.write("tiib/corpus.py", CORPUS_PY)
    fake_py = os.path.join(h.root, "py-with-duckdb")
    script(fake_py, '#!/bin/sh\n[ "$2" = "import duckdb" ] && exit 0\nexec %s "$@"\n' % sys.executable)
    extra = dict(TIIBRARIAN_PY=fake_py, TIIBRARIAN_HOME=os.path.join(h.root, "tiib"),
                 TIIBRARIAN_VORTEX_SHARDS="/x.vortex", TIIBRARIAN_SL_DB="/x.duckdb")
    r = h.ttt("ask", "--librarian", "how to purify water", env=h.legacy(dev, **extra))
    check("it answers from the passages and lists the sources",
          r[0] == 0 and "Boil it" in r[1] and "water.pdf#p.3" in r[1], r)
    check("…embedding on the selected device, beside the chat model",
          "/v1/embeddings" in dev.paths() and EMB in dev.running and CHAT in dev.running,
          (dev.paths(), dev.running))
    r = h.ttt("ask", "--librarian", "--raw", "--topk", "3", "water", env=h.legacy(dev, **extra))
    check("--raw --topk prints the passages", r[0] == 0 and "Boil the water." in r[1], r)
    extra["TIIBRARIAN_SL_DB"] = ""
    r = h.ttt("ask", "--librarian", "water", env=h.legacy(dev, **extra))
    check("an unconfigured corpus exits 3, naming the setting, with no traceback",
          r[0] == 3 and "TIIBRARIAN_SL_DB" in r[2] and "Traceback" not in r[2], r)


FASTMCP_PY = '''class Client:
    def __init__(self, cfg): pass
    async def __aenter__(self): return self
    async def __aexit__(self, *a): return False
    async def list_tools(self): return []
'''


def d_code():
    print("== D: `ask --code` names a model the device has (C10) ==")
    h = Home()
    dev = FakeDevice(running=[CHAT], reply="it is in main").start()
    with open(os.path.join(h.guard, "fastmcp.py"), "w") as f:
        f.write(FASTMCP_PY)
    for extra, think in (([], False), (["--smart"], True)):
        n = len(dev.requests)
        r = h.ttt("ask", "--code", "where is main", *extra,
                  env=h.legacy(dev, SQUACKIT="/bin/true"))
        sent = [q["body"] for q in dev.requests[n:] if q["path"] == "/v1/chat/completions"]
        check("`ttt ask --code %s` sends the loaded model's id, thinking %s"
              % (" ".join(extra), "on" if think else "off"),
              r[0] == 0 and sent and sent[0]["model"] == CHAT
              and sent[0]["chat_template_kwargs"]["enable_thinking"] is think, (r, sent))


def bodies(dev, path):
    return [q["body"] for q in dev.requests if q["path"] == path]


def e_media():
    print("== E: media commands use the model this unit has ==")
    h = Home()
    files(h)
    emb, asr, tts = "Qwen/Qwen3-Embedding-4b", "nvidia/Parakeet-TDT-0.6B-V3", "hexgrad/Kokoro-82M"
    dev = FakeDevice(running=[CHAT], installed=[CHAT, emb, asr, tts]).start()
    env = h.legacy(dev)
    r = h.ttt("embed", "x", env=env)
    check("`embed` uses the installed embedding model",
          r[0] == 0 and [b["model"] for b in bodies(dev, "/v1/embeddings")] == [emb], r)
    r = h.ttt("asr", "a.wav", env=env)
    check("`asr` loads the installed speech model beside the chat model",
          r[0] == 0 and "spoken words" in r[1] and asr in dev.running and CHAT in dev.running,
          (r, dev.running))
    r = h.ttt("say", "x", "--out", os.path.join(h.root, "s.wav"), env=env)
    check("`say` uses the installed voice model",
          r[0] == 0 and [b["model"] for b in bodies(dev, "/v1/audio/speech")] == [tts], r)
    dev = FakeDevice(running=[GEMMA], installed=[GEMMA]).start()
    r = h.ttt("ocr", "pic.png", env=h.legacy(dev))
    check("`ocr` uses the installed vision model",
          r[0] == 0 and [b["model"] for b in bodies(dev, "/v1/chat/completions")] == [GEMMA], r)


def e_rerank():
    print("== E: rerank uses a reranker when the unit has one, and says which ==")
    h = Home()
    dev = FakeDevice(running=[CHAT], installed=[CHAT, RERANK], reply="2,1").start()
    r = h.ttt("rerank", "q", "short", "a much longer candidate", env=h.legacy(dev))
    sent = bodies(dev, "/v1/rerank")
    check("with a reranker installed it calls the rerank endpoint and orders by score",
          r[0] == 0 and r[1].startswith("1. a much longer candidate")
          and sent and sent[0]["model"] == RERANK and sent[0]["query"] == "q"
          and not bodies(dev, "/v1/chat/completions"), (r, sent))
    check("…loading it beside the chat model, and saying so",
          CHAT in dev.running and RERANK in dev.running and RERANK in r[2], (r, dev.running))
    dev = FakeDevice(running=[CHAT], installed=[CHAT], reply="2,1").start()
    r = h.ttt("rerank", "q", "x", "y", env=h.legacy(dev))
    check("without one it prompts the chat model, and says so",
          r[0] == 0 and r[1].startswith("1. y") and "no reranker" in r[2]
          and CHAT in r[2] and not bodies(dev, "/v1/rerank"), r)


GROUPS = {f.__name__: f for f in (a_pending, a_ocr_default, a_not_installed, a_api, a_load_no_tty, a_host_mgmt,
                                  a_dialog,
                                  a_unreachable, b_aliases, b_load, c_image,
                                  d_librarian, d_code,
                                  e_media, e_rerank)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        for g in [g for g in GROUPS if g == name or g.startswith(name + "_")]:
            GROUPS[g]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
