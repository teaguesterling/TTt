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


def posts(dev, verb):
    return [q["path"] for q in dev.requests if q["method"] == "POST" and q["path"].endswith(verb)]


def state():
    print("== ttt state: print, save and load the set of loaded models ==")
    h = Home()
    sdir = os.path.join(h.root, ".local", "state", "ttt")
    dev = FakeDevice(running=[CHAT, TTS]).start()
    r = h.ttt("state", env=h.legacy(dev))
    check("`state` prints the loaded ids, one per line, and writes nothing",
          r[0] == 0 and r[1].split() == [CHAT, TTS] and not os.path.exists(sdir), r)
    check("…each id on a line of its own, with a newline after the last",
          r[1] == CHAT + "\n" + TTS + "\n", r)
    r = h.ttt("state", "save", "--out", "-", env=h.legacy(dev))
    check("`state save --out -` prints the same lines", r[1] == CHAT + "\n" + TTS + "\n", r)
    check("`state save --out -` prints the same", r[0] == 0 and r[1].split() == [CHAT, TTS], r)
    r = h.ttt("state", "frobnicate", env=h.legacy(dev))
    check("an unknown subcommand is bad usage (2)", r[0] == 2 and "Traceback" not in r[2], r)
    r = h.ttt("state", "load", env=h.legacy(dev))
    check("`state load` with nothing saved: exit 3, and it names the file",
          r[0] == 3 and sdir in r[2] and not posts(dev, "/stop"), r)
    dev.stop()

    dev = full(D3)
    r = h.ttt("state", "save", env=h.legacy(dev))
    saved = os.listdir(sdir) if os.path.isdir(sdir) else []
    check("`state save` writes one file under the state directory and says so",
          r[0] == 0 and len(saved) == 1 and saved[0].endswith(".models") and not r[1]
          and "saved 1 model" in r[2], (r, saved))
    h.ttt("classify", "Is it spam?", TEXT, env=h.legacy(dev))
    check("(classify took the chat model's room)", dev.running == [D3], dev.running)
    r = h.ttt("state", "load", env=h.legacy(dev))
    check("`state load` stops the classifier and loads the chat model again",
          r[0] == 0 and dev.running == [CHAT] and D3 in r[2] and CHAT in r[2], (r, dev.running))
    before = len(dev.requests)
    r = h.ttt("state", "load", env=h.legacy(dev))
    check("a second `state load` says nothing to do, and stops and starts nothing",
          r[0] == 0 and "nothing to do" in r[2]
          and not [q for q in dev.requests[before:] if q["method"] == "POST"], r)
    dev.stop()

    dev = FakeDevice(running=[CHAT], installed=[CHAT, TTS, EMB]).start()
    f = h.write("mine.models", "# my set\r\n\r\n%s  \r\n%s\r\n%s\r\n" % (TTS, EMB, TTS))
    r = h.ttt("state", "load", f, env=h.legacy(dev))
    check("a file with CRLF, spaces, a comment and a repeat: each id is started once",
          r[0] == 0 and sorted(dev.running) == sorted([TTS, EMB]) and len(posts(dev, "/start")) == 2
          and len(posts(dev, "/stop")) == 1, (r, dev.running, dev.requests))
    r = h.ttt("state", "load", "-", stdin=CHAT + "\n", env=h.legacy(dev))
    check("`state load -` reads stdin", r[0] == 0 and dev.running == [CHAT], (r, dev.running))
    before = len(dev.requests)
    f = h.write("bad.models", "%s\nnobody/NoSuchModel\n" % TTS)
    r = h.ttt("state", "load", f, env=h.legacy(dev))
    check("a model that is not installed: exit 3, it is named, and nothing is stopped or started",
          r[0] == 3 and "nobody/NoSuchModel" in r[2] and dev.running == [CHAT]
          and not [q for q in dev.requests[before:] if q["method"] == "POST"], (r, dev.running))
    r = h.ttt("state", "save", "--out", os.path.join(h.root, "out.models"), env=h.legacy(dev))
    check("`state save --out FILE` writes that file",
          r[0] == 0 and open(os.path.join(h.root, "out.models")).read() == CHAT + "\n", r)
    dev.stop()

    h = Home()
    sdir = os.path.join(h.root, ".local", "state", "ttt")
    a, b = FakeDevice(running=[CHAT]).start(), FakeDevice(running=[TTS]).start()
    h.unit("unit-a", a)
    h.unit("odd $name", b)
    ra, rb = h.ttt("-C", "unit-a", "state", "save"), h.ttt("-C", "odd $name", "state", "save")
    files = sorted(os.listdir(sdir)) if os.path.isdir(sdir) else []
    check("two units save to two files, with plain names, inside the state directory",
          ra[0] == 0 and rb[0] == 0 and files == ["odd__name.models", "unit-a.models"],
          (ra, rb, files))
    a.stop()
    b.stop()


def help_():
    print("== help says what stays loaded ==")
    h = Home()
    r = h.ttt("--help", env=h.env(COLUMNS="40"))
    check("`ttt --help` names --restore, TTT_RESTORE and state, in 40 columns",
          r[0] == 0 and "--restore" in r[1] and "TTT_RESTORE" in r[1] and "\n  model state " in r[1]
          and max(map(len, r[1].splitlines())) <= 40, r)
    r = h.ttt("state", "--help", env=h.env(COLUMNS="40"))
    check("`ttt state --help` names save and load, in 40 columns",
          r[0] == 0 and "state save" in r[1] and "state load" in r[1]
          and max(map(len, r[1].splitlines())) <= 40, r)
    for cmd in ("image", "music", "embed", "asr", "say", "rerank", "classify"):
        r = h.ttt(cmd, "--help")
        check("`ttt %s --help` documents --restore and not --keep" % cmd,
              r[0] == 0 and "--restore" in r[1] and "--keep" not in r[1]
              and "loads them again" not in r[1] and "loads back" not in r[1], r)
    for cmd, role in (("ask", "fast"), ("prompt", "fast"), ("dialog", "fast"), ("judge", "fast"),
                      ("decide", "fast"), ("duckeye", "fast"), ("code", "coder"),
                      ("review", "coder")):
        r = h.ttt(cmd, "--help", env=h.env(COLUMNS="200"))
        check("`ttt %s --help` says it loads %s when no chat model is loaded" % (cmd, role),
              r[0] == 0 and "no chat model is loaded" in r[1] and "(%s)" % role in r[1], r)
    with open(os.path.join(td.REPO, "deploy", "ttt.config.example")) as f:
        check("the config example offers TTT_RESTORE", "#TTT_RESTORE=1" in f.read())
    for doc in ("docs/manual.md", "docs/utilities.md"):
        with open(os.path.join(td.REPO, doc)) as f:
            page = f.read()
        check("%s: documents -R and ttt state, and no longer offers --keep" % doc,
              "--restore" in page and "ttt state save" in page and "[--keep]" not in page, doc)


def review():
    print("== findings of the whole-branch review ==")
    h = Home()
    # 1: woollama carries code, review, judge and decide only; the rest still load a model.
    for argv in (["ask", "hi"], ["prompt", "hi"]):
        dev = FakeDevice(running=[], installed=ROLES).start()
        r = h.ttt(*argv, env=h.legacy(dev, TTT_VIA_WOOLLAMA="1"))
        check("TTT_VIA_WOOLLAMA=1 %s with nothing loaded still loads a chat model" % argv[0],
              r[0] == 0 and dev.running == [CHAT], (r, dev.running))
        dev.stop()
    dev = FakeDevice(running=[], installed=ROLES).start()
    r = h.ttt("doctor", env=h.legacy(dev, TTT_VIA_WOOLLAMA="1", TTT_CHAT_ROLE="smart"))
    check("a TTT_CHAT_ROLE of your own never makes doctor load a model",
          dev.running == [] and not posts(dev, "/start"), (r, dev.running))
    dev.stop()

    # 2: a load that fails half-way says what it stopped and how to finish.
    dev = FakeDevice(running=[CHAT], installed=[CHAT, TTS, EMB], refuse=(TTS,)).start()
    f = h.write("two.models", "%s\n%s\n" % (TTS, EMB))
    r = h.ttt("state", "load", f, env=h.legacy(dev))
    check("state load that fails half-way: exit 1, names what it stopped and what is missing, "
          "and the commands to finish",
          r[0] == 1 and "unloaded %s" % CHAT in r[2] and "ttt load %s" % TTS in r[2]
          and "ttt load %s" % EMB in r[2] and "Traceback" not in r[2], (r, dev.running))
    dev.stop()

    # 3: a set that does not fit is not reported as loaded.
    dev = FakeDevice(running=[D3], installed=[CHAT, D3], npu={CHAT: 95, D3: 10}).start()
    f = h.write("big.models", "%s\n%s\n" % (D3, CHAT))
    r = h.ttt("state", "load", f, env=h.legacy(dev))
    check("state load of a set that does not fit: exit 1, and it names the model that is out",
          r[0] == 1 and "no room" in r[2] and D3 in r[2].split("no room", 1)[1]
          and "does not fit" in r[2], (r, dev.running))
    dev.stop()

    # 5: an empty stdin is a failed pipe, not a request to unload everything.
    dev = FakeDevice(running=[CHAT, TTS]).start()
    r = h.ttt("state", "load", "-", stdin="", env=h.legacy(dev))
    check("state load - with nothing on stdin: bad usage (2), and nothing is stopped",
          r[0] == 2 and dev.running == [CHAT, TTS] and not posts(dev, "/stop"), (r, dev.running))
    f = h.write("none.models", "# nothing loaded\n")
    r = h.ttt("state", "load", f, env=h.legacy(dev))
    check("an empty saved FILE is still a set: it unloads every model",
          r[0] == 0 and dev.running == [], (r, dev.running))
    dev.stop()


def minors():
    print("== the smaller findings of the review ==")
    h = Home()
    # A state file that is not text.
    dev = FakeDevice(running=[CHAT]).start()
    path = os.path.join(h.root, "bin.models")
    with open(path, "wb") as f:
        f.write(b"\xff\xfe\x00junk\n")
    r = h.ttt("state", "load", path, env=h.legacy(dev))
    check("state load of a file that is not UTF-8 text: exit 3, one line, nothing stopped",
          r[0] == 3 and "Traceback" not in r[2] and len(r[2].strip().splitlines()) == 1
          and dev.running == [CHAT], (r, dev.running))
    dev.stop()

    # --keep wins over TTT_RESTORE=1, for one run.
    dev = full(D3)
    r = h.ttt("classify", "Is it?", TEXT, "--keep", env=h.legacy(dev, TTT_RESTORE="1"))
    check("--keep with TTT_RESTORE=1: the classifier stays loaded",
          r[0] == 0 and dev.running == [D3], (r, dev.running))
    dev.stop()

    # TTT_RESTORE takes the usual words, and refuses the rest before it loads anything.
    for word, back in (("true", True), ("YES", True), ("on", True), ("0", False),
                       ("false", False), ("no", False), ("off", False), ("", False)):
        dev = full(D3)
        r = h.ttt("classify", "Is it?", TEXT, env=h.legacy(dev, TTT_RESTORE=word))
        check("TTT_RESTORE=%r: %s" % (word, "restores" if back else "keeps"),
              r[0] == 0 and dev.running == ([CHAT] if back else [D3]), (r, dev.running))
        dev.stop()
    dev = full(D3)
    r = h.ttt("classify", "Is it?", TEXT, env=h.legacy(dev, TTT_RESTORE="maybe"))
    check("TTT_RESTORE=maybe: an error that names it, and nothing is loaded",
          r[0] == 1 and "TTT_RESTORE" in r[2] and "Traceback" not in r[2]
          and dev.running == [CHAT] and not posts(dev, "/start"), (r, dev.running))
    dev.stop()

    # The device made room, and then the model never came up.
    dev = FakeDevice(running=[CHAT], installed=[CHAT, D3], npu={CHAT: 95, D3: 10},
                     pending=10 ** 6).start()
    r = h.ttt("classify", "Is it?", TEXT, env=h.legacy(dev))
    check("a model that never loads after the device made room: it does not claim it stays "
          "loaded, and it gives the command that brings the chat model back",
          r[0] == 1 and "stays loaded" not in r[2] and "the device unloaded %s" % CHAT in r[2]
          and "ttt load %s" % CHAT in r[2], (r, dev.running))
    dev.stop()

    # Help.
    r = h.ttt("ocr", "--help", env=h.env(COLUMNS="200"))
    check("`ttt ocr --help` says -R does not apply", r[0] == 0 and "-R does not" in r[1], r)
    r = h.ttt("ask", "--help", env=h.env(COLUMNS="200"))
    check("`--smart` help says it loads a reasoning model when no chat model is loaded",
          r[0] == 0 and "(smart)" in r[1], r)
    r = h.ttt("rerank", "--help", env=h.env(COLUMNS="200"))
    check("`ttt rerank --help` says its prompt fallback loads a chat model",
          r[0] == 0 and "(fast)" in r[1], r)
    with open(os.path.join(td.REPO, "docs", "manual.md")) as f:
        page = f.read()
    check("the manual says --keep overrides TTT_RESTORE=1, not that it does nothing",
          "It does nothing" not in page and "`--keep`" in page and "one run" in page)


def librarian():
    print("== ask --librarian on a full unit: the chat model comes after the embedding ==")
    import test_phase2b as p2
    for flags, after in (((), [EMB, CHAT]), (("-R",), [CHAT])):
        h = Home()
        # The chat model and the embedder do not fit together, and an unloaded model is a 404.
        dev = FakeDevice(running=[CHAT], installed=[CHAT, EMB], npu={CHAT: 95, EMB: 10},
                         reply="Boil it [1].", strict_chat=True).start()
        h.write("tiib/corpus.py", p2.CORPUS_PY)
        py = os.path.join(h.root, "py-with-duckdb")
        td.script(py, '#!/bin/sh\n[ "$2" = "import duckdb" ] && exit 0\nexec %s "$@"\n' % sys.executable)
        extra = dict(TIIBRARIAN_PY=py, TIIBRARIAN_HOME=os.path.join(h.root, "tiib"),
                     TIIBRARIAN_VORTEX_SHARDS="/x.vortex", TIIBRARIAN_SL_DB="/x.duckdb")
        r = h.ttt(*flags, "ask", "--librarian", "water", env=h.legacy(dev, **extra))
        check("%s: the answer comes, though the embedder displaced the chat model"
              % (" ".join(flags) or "default"), r[0] == 0 and "Boil it" in r[1], r)
        check("…and a chat model is loaded at the end", CHAT in dev.running, dev.running)
        n = len(dev.requests)
        r = h.ttt(*flags, "ask", "--librarian", "--raw", "water", env=h.legacy(dev, **extra))
        chats = [q for q in dev.requests[n:] if q["path"].endswith("/chat/completions")]
        check("--raw sends no chat request", r[0] == 0 and not chats, (r, chats))
        dev.stop()
    h = Home()
    dev = FakeDevice(running=[], installed=[EMB], npu={EMB: 10}, strict_chat=True).start()
    h.write("tiib/corpus.py", p2.CORPUS_PY)
    py = os.path.join(h.root, "py-with-duckdb")
    td.script(py, '#!/bin/sh\n[ "$2" = "import duckdb" ] && exit 0\nexec %s "$@"\n' % sys.executable)
    extra = dict(TIIBRARIAN_PY=py, TIIBRARIAN_HOME=os.path.join(h.root, "tiib"),
                 TIIBRARIAN_VORTEX_SHARDS="/x.vortex", TIIBRARIAN_SL_DB="/x.duckdb")
    r = h.ttt("ask", "--librarian", "--raw", "water", env=h.legacy(dev, **extra))
    check("--raw needs no chat model: it works with none installed", r[0] == 0 and r[1].strip(), r)
    r = h.ttt("ask", "--librarian", "water", env=h.legacy(dev, **extra))
    check("with no chat model installed, the summary is an error with a cause, not a trace",
          r[0] == 1 and "Traceback" not in r[2] and "not installed" in r[2], r)
    dev.stop()


GROUPS = {g.__name__: g for g in (keeps, autoload, state, help_, review, minors, librarian)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
