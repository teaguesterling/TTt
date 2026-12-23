#!/usr/bin/env python3
"""Terminal manners: Ctrl-C, -q and -v, doctor, list flags, many inputs, completion.

    python3 tests/test_cli_polish.py [group …]

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout.
"""
import json
import os
import re
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import CHAT, EMB, TTS, FakeDevice  # noqa: E402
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


def tight(model):
    """Like full(), with a device that answers at once."""
    return FakeDevice(running=[CHAT], installed=[CHAT, model], npu={CHAT: 95, model: 10}).start()


def quiet():
    print("== -q hides notices, and only notices ==")
    h = Home()
    dev = tight(D3)
    loud = h.ttt("classify", "Is it?", "x", env=h.legacy(dev))
    check("without -q a notice says what stays loaded", loud[0] == 0 and "stays loaded" in loud[2],
          loud)
    dev.stop()
    conf = h.write("quiet.config", "TTT_QUIET=1\n")
    for label, argv, extra in (
            ("-q first", ["-q", "classify", "Is it?", "x"], {}),
            ("-q last", ["classify", "Is it?", "x", "-q"], {}),
            ("--quiet", ["--quiet", "classify", "Is it?", "x"], {}),
            ("TTT_QUIET=1", ["classify", "Is it?", "x"], {"TTT_QUIET": "1"}),
            ("TTT_QUIET=yes", ["classify", "Is it?", "x"], {"TTT_QUIET": "yes"}),
            ("TTT_QUIET=1 in the config file", ["classify", "Is it?", "x"], {"TTT_CONFIG": conf})):
        dev = tight(D3)
        r = h.ttt(*argv, env=h.legacy(dev, **extra))
        check("%s: stderr is empty and stdout is unchanged" % label,
              r[0] == 0 and r[2] == "" and r[1] == loud[1], r)
        dev.stop()
    dev = tight(D3)
    r = h.ttt("classify", "Is it?", "x", env=h.legacy(dev, TTT_CONFIG=conf, TTT_QUIET="0"))
    check("TTT_QUIET=0 in the environment wins over the config file",
          r[0] == 0 and "stays loaded" in r[2], r)
    r = h.ttt("classify", "Is it?", "x", env=h.legacy(dev, TTT_QUIET="maybe"))
    check("a TTT_QUIET that is neither yes nor no is refused, exit 2",
          r[0] == 2 and "TTT_QUIET must be 1 or 0, not 'maybe'" in r[2], r)
    dev.stop()

    # Errors and warnings are not notices.
    dev = FakeDevice(installed=[TTS]).start()
    plain = h.ttt("prompt", "hi", env=h.legacy(dev))
    r = h.ttt("-q", "prompt", "hi", env=h.legacy(dev))
    check("-q on a failing command: same status, same cause",
          plain[0] != 0 and r[0] == plain[0] and r[2] == plain[2] and r[2].strip(), (plain, r))
    dev.stop()
    dev = FakeDevice(running=[CHAT]).start()
    r = h.ttt("-q", "ask", "why?", "--smart", env=h.legacy(dev))
    check("-q keeps a warning: --smart with no reasoning model loaded",
          r[0] == 0 and "--smart wants reasoning" in r[2], r)
    dev.stop()

    # A payload may begin with the letters of a flag.
    dev = FakeDevice(running=[CHAT, TTS]).start()
    out = os.path.join(h.root, "o.wav")
    r = h.ttt("say", "--out", out, "--", "-v", env=h.legacy(dev))
    said = [q["body"].get("input") for q in dev.requests if q["path"] == "/v1/audio/speech"]
    check("after --, -v is the text to speak", r[0] == 0 and said == ["-v"], (r, said))
    n = len(dev.requests)
    r = h.ttt("say", "-v", "x", "--out", out, env=h.legacy(dev))
    said = [q["body"].get("input") for q in dev.requests[n:] if q["path"] == "/v1/audio/speech"]
    check("without --, -v is the flag", r[0] == 0 and said == ["x"], (r, said))
    dev.stop()
    dev = FakeDevice().start()
    h.unit("unit-a", dev)
    r = h.ttt("-C", "unit-a", "tiiny", "status", "-q", "-v")
    check("arguments after `tiiny` go to the vendor CLI untouched",
          h.vendor_argv()[-3:] == ["status", "-q", "-v"], (r, h.vendor_argv()))
    dev.stop()


def verbose():
    print("== -v shows the unit, the model and each request, never the key ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    plain = h.ttt("prompt", "hi", env=h.legacy(dev))
    r = h.ttt("-v", "prompt", "hi", env=h.legacy(dev))
    check("-v: stdout is unchanged", r[0] == 0 and r[1] == plain[1], (plain, r))
    check("-v names the unit and where the key came from",
          re.search(r"^ttt: device .* at %s, key from \S" % re.escape(dev.addr), r[2], re.M), r)
    check("-v shows the chat request with its status and time",
          re.search(r"^ttt: POST /v1/chat/completions 200 \d+ ms$", r[2], re.M), r)
    check("-v names the model", re.search(r"^ttt: model %s " % re.escape(CHAT), r[2], re.M), r)
    check("-v never shows the key", dev.key not in r[2] and dev.key not in r[1], r)
    dev.stop()
    dev = tight(D3)
    r = h.ttt("-q", "-v", "classify", "Is it?", "x", env=h.legacy(dev))
    check("-q -v: the -v lines are there and the notices are not",
          r[0] == 0 and "ttt: POST /v1/systemone 200" in r[2] and "stays loaded" not in r[2], r)
    r = h.ttt("--verbose", "classify", "Is it?", "x", env=h.legacy(dev, TTT_VERBOSE="0"))
    check("--verbose is the long spelling, and the flag wins over the environment",
          r[0] == 0 and "ttt: POST /v1/systemone 200" in r[2], r)
    dev.stop()


def doctor():
    print("== doctor names the account, the unit and the hardware ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    h.unit("unit-a", dev)
    r = h.ttt("-C", "unit-a", "doctor")
    labels = [ln.split()[0] for ln in r[1].splitlines() if ln.strip()]
    check("the first lines are user, device, hardware and key, before the name check",
          labels[:5] == ["user", "device", "hardware", "key", "name"], (labels[:6], r))
    check("user is the account name from the vendor CLI, without the e-mail address",
          re.search(r"^user\s+tester$", r[1], re.M) and "example.invalid" not in r[1], r)
    check("device is the unit, and says -C picked it",
          re.search(r"^device\s+unit-a \(picked by -C\)$", r[1], re.M), r)
    check("hardware is the model, its version and the serial number",
          re.search(r"^hardware\s+Pocket 1.0, serial SN123$", r[1], re.M), r)
    check("key says where the key came from, and the key is not shown",
          re.search(r"^key\s+from \S", r[1], re.M) and dev.key not in r[1] + r[2], r)
    healthy = r[0]
    r = h.ttt("--device", "unit-a", "doctor")
    check("--device is named as the way the unit was picked", "(picked by --device)" in r[1], r)
    r = h.ttt("doctor", env=h.env(TTT_DEVICE="unit-a"))
    check("TTT_DEVICE is named as the way the unit was picked", "(picked by TTT_DEVICE)" in r[1], r)
    r = h.ttt("doctor")
    check("with one unit known, doctor says it is the only one",
          "(picked by the only one known)" in r[1], r)
    h.write("tiiny.exit", "1")
    r = h.ttt("-C", "unit-a", "doctor")
    check("a vendor CLI that fails: user is unreadable, and the status does not change",
          re.search(r"^user\s+unreadable", r[1], re.M) and r[0] == healthy, (healthy, r))
    os.remove(os.path.join(h.root, "tiiny.exit"))
    dev.stop()

    dev = FakeDevice(running=[CHAT], info=False).start()
    h.unit("unit-a", dev)
    r = h.ttt("-C", "unit-a", "doctor")
    check("a device with no hardware route: unreadable, and the status does not change",
          re.search(r"^hardware\s+unreadable", r[1], re.M) and r[0] == healthy, (healthy, r))
    r = h.ttt("doctor", env=h.legacy(dev))
    check("with only TIINY_HOST and a key, user is unreadable and the unit is the address",
          re.search(r"^user\s+unreadable", r[1], re.M)
          and re.search(r"^device\s+%s \(picked by TIINY_HOST\)$" % re.escape(dev.addr), r[1], re.M),
          r)
    dev.stop()


VOICES = ["F1", "F2", "F3", "F4", "F5", "M1", "M2", "M3", "M4", "M5"]


def lists():
    print("== a list flag beside every flag that takes one of a set ==")
    h = Home()
    r = h.ttt("say", "--voice-list")
    check("say --voice-list prints the voices and needs no device",
          r[0] == 0 and r[1].split() == VOICES, r)
    r = h.ttt("ocr", "--engine-list")
    check("ocr --engine-list prints the engines and needs no device",
          r[0] == 0 and r[1].split() == ["tiiny", "rapidocr"], r)
    r = h.ttt("embed", "--voice-list")
    check("a command with no voices refuses --voice-list, exit 2",
          r[0] == 2 and "ttt embed: no --voice here" in r[2], r)
    r = h.ttt("say", "--engine-list")
    check("…and one with no engines refuses --engine-list", r[0] == 2 and "no --engine here" in r[2], r)

    dev = FakeDevice(running=[CHAT, TTS], installed=[CHAT, TTS, EMB, D3]).start()
    for cmd, model in (("say", TTS), ("embed", EMB), ("classify", D3)):
        r = h.ttt(cmd, "--model-list", env=h.legacy(dev))
        check("%s --model-list: the installed models for it, and nothing is loaded" % cmd,
              r[0] == 0 and r[1].split() == [model] and dev.paths("/start") == [],
              (r, dev.paths("/start")))
    loud = h.ttt("say", "--model-list", env=h.legacy(dev))
    r = h.ttt("-q", "say", "--model-list", env=h.legacy(dev))
    check("the hint about other model ids is a notice: -q hides it",
          "also accepted" in loud[2] and r[0] == 0 and r[2] == "" and r[1] == loud[1], (loud, r))
    r = h.ttt("prompt", "--model-list", env=h.legacy(dev))
    check("a command with no --model refuses --model-list", r[0] == 2 and "no --model here" in r[2], r)
    r = h.ttt("embed", "x", "--model", "no/such-model", env=h.legacy(dev))
    check("a --model that is not installed names --model-list",
          r[0] != 0 and "--model-list" in r[2], r)
    r = h.ttt("load", "no/such-model", env=h.legacy(dev))
    check("…but `ttt load`, which has no such flag, does not", "--model-list" not in r[2], r)
    out = os.path.join(h.root, "o.wav")
    r = h.ttt("say", "x", "--voice", "Z9", "--out", out, env=h.legacy(dev))
    check("a voice that the device refuses names --voice-list",
          r[0] == 1 and "--voice-list" in r[2], r)
    r = h.ttt("ocr", h.write("x.png", "PNGfake"), "--engine", "nosuch", env=h.legacy(dev))
    check("an unknown engine names --engine-list", r[0] == 2 and "--engine-list" in r[2], r)
    dev.stop()
    for cmd in ("say", "embed", "ocr", "classify", "image", "asr", "music", "rerank"):
        r = h.ttt(cmd, "--help", env=h.env(COLUMNS="200"))
        check("`ttt %s --help` names --model-list" % cmd, r[0] == 0 and "--model-list" in r[1], r)
    r = h.ttt("say", "--help", env=h.env(COLUMNS="200"))
    check("`ttt say --help` names --voice-list", "--voice-list" in r[1], r)
    r = h.ttt("ocr", "--help", env=h.env(COLUMNS="200"))
    check("`ttt ocr --help` names --engine-list", "--engine-list" in r[1], r)


YES = "yes\n 90%  yes\n"   # one item, as `classify` printed it before it took many
YES_JSON = '{"model": "vllm-sr/d3-lite", "answers": {"q": {"type": "noul", "noul": 0.9}}}\n'


def states(dev, since=0):
    return [q["body"]["state"] for q in dev.requests[since:] if q["path"] == "/v1/systemone"]


def many():
    print("== classify takes many inputs; one input prints as it always did ==")
    h = Home()
    dev = FakeDevice(running=[CHAT, D3]).start()
    e = h.legacy(dev)
    f = h.write("f.txt", "line one\nline two\n\nline four\n")
    g = h.write("g.txt", "second file\n")
    whole = "line one\nline two\n\nline four\n"
    for label, argv, stdin, want, state in (
            ("an argument", ["x"], "", YES, "x"),
            ("an argument, --json", ["x", "--json"], "", YES_JSON, "x"),
            ("--text", ["--text", "x"], "", YES, "x"),
            ("--file", ["--file", f], "", YES, whole),
            ("- for stdin", ["-"], "a\nb\n", YES, "a\nb\n"),
            ("a bare pipe", [], "a\nb\n", YES, "a\nb\n"),
            ("--option", ["x", "--option", "a", "--option", "b"], "", "b\n 90%  b\n 10%  a\n", "x"),
            ("--level", ["x", "--level", "low", "--level", "high"], "",
             "1.25  (0 to 1)\n 50%  0 low\n 50%  1 high\n", "x")):
        n = len(dev.requests)
        r = h.ttt("classify", "Is it?", *argv, env=e, stdin=stdin)
        check("one item as %s: the output is unchanged, and the item goes whole" % label,
              r[0] == 0 and r[1] == want and states(dev, n) == [state], (r, states(dev, n)))
    dev.stop()

    dev = tight(D3)
    r = h.ttt("classify", "Is it?", "one", "two", "three", env=h.legacy(dev))
    check("three arguments: three lines, answer then tab then the item, in order",
          r[0] == 0 and r[1] == "yes\tone\nyes\ttwo\nyes\tthree\n", r)
    check("…with one model load for all of them", len(dev.paths("/start")) == 1, dev.paths("/start"))
    dev.stop()

    dev = FakeDevice(running=[CHAT, D3], bad_states=("poison",)).start()
    e = h.legacy(dev)
    r = h.ttt("classify", "Is it?", "--text", "a", "--text", "b", env=e)
    check("--text twice: two lines", r[0] == 0 and r[1] == "yes\ta\nyes\tb\n", r)
    n = len(dev.requests)
    r = h.ttt("classify", "Is it?", "--file", f, "--file", g, env=e)
    check("--file twice: two lines, each labelled with its path, each file sent whole",
          r[0] == 0 and r[1] == "yes\t%s\nyes\t%s\n" % (f, g)
          and states(dev, n) == [whole, "second file\n"], (r, states(dev, n)))
    n = len(dev.requests)
    r = h.ttt("classify", "Is it?", "--batch", f, env=e)
    check("--batch: one item for each line that is not empty",
          r[0] == 0 and r[1] == "yes\tline one\nyes\tline two\nyes\tline four\n"
          and states(dev, n) == ["line one", "line two", "line four"], (r, states(dev, n)))
    r = h.ttt("classify", "Is it?", "--batch", g, env=e)
    check("--batch of one line still gives the list form", r[0] == 0 and r[1] == "yes\tsecond file\n", r)
    r = h.ttt("classify", "Is it?", "--batch", "-", env=e, stdin="p\nq\n")
    check("--batch - reads the lines from stdin", r[0] == 0 and r[1] == "yes\tp\nyes\tq\n", r)
    jl = h.write("b.jsonl", '"a string"\n\n{"text": "an object", "id": 7}\n')
    r = h.ttt("classify", "Is it?", "--batch", jl, "--batch-format", "jsonl", env=e)
    check("jsonl: a string line and an object with `text` are one item each",
          r[0] == 0 and r[1] == "yes\ta string\nyes\tan object\n", r)
    n = len(dev.requests)
    r = h.ttt("classify", "Is it?", "--batch", h.write("bad.jsonl", '"ok"\n[1]\n'),
              "--batch-format", "jsonl", env=e)
    check("jsonl: a line that is neither is refused with its number, before any request",
          r[0] == 2 and "line 2" in r[2] and states(dev, n) == [], (r, states(dev, n)))
    n = len(dev.requests)
    y = h.write("b.yaml", "---\none\nstill one\n---\n\n---\ntwo\n")
    r = h.ttt("classify", "Is it?", "--batch", y, "--batch-format", "yaml", env=e)
    check("yaml: a --- line parts the items, an item keeps its line breaks, empty ones go",
          r[0] == 0 and states(dev, n) == ["one\nstill one", "two"]
          and r[1] == "yes\tone still one\nyes\ttwo\n", (r, states(dev, n)))
    r = h.ttt("classify", "Is it?", "x", "--batch-format", "jsonl", env=e)
    check("--batch-format with no --batch is refused", r[0] == 2, r)
    r = h.ttt("classify", "Is it?", "--file", "-", "--batch", "-", env=e, stdin="a\n")
    check("stdin named twice is refused", r[0] == 2 and "stdin" in r[2], r)
    n = len(dev.requests)
    r = h.ttt("classify", "Is it?", "z", "--batch", g, "--file", g, "--text", "t", env=e)
    check("the order is --text, --file, --batch, then the arguments",
          r[0] == 0 and states(dev, n) == ["t", "second file\n", "second file", "z"],
          (r, states(dev, n)))
    r = h.ttt("classify", "Pick", "x", "y", "--option", "a", "--option", "b", env=e)
    check("--option with two items: the label, then the item", r[0] == 0 and r[1] == "b\tx\nb\ty\n", r)
    r = h.ttt("classify", "How", "x", "y", "--level", "low", "--level", "high", env=e)
    check("--level with two items: the score, then the item",
          r[0] == 0 and r[1] == "1.25\tx\n1.25\ty\n", r)
    r = h.ttt("classify", "Is it?", "txt", "--file", g, "--json", env=e)
    rows = [json.loads(ln) for ln in r[1].splitlines()] if r[0] == 0 else []
    check("--json with two items: one object per line, with the input, and the path for a file",
          len(rows) == 2 and rows[0]["input"] == "second file\n" and rows[0]["file"] == g
          and rows[1]["input"] == "txt" and "file" not in rows[1]
          and rows[1]["answers"]["q"]["type"] == "noul", r)
    for flags in ([], ["-q"]):
        r = h.ttt(*flags, "classify", "Is it?", "good", "poison pill", "fine", env=e)
        check("one item refused%s: ERROR for it, the rest answered, exit 1, the cause on stderr"
              % (" under -q" if flags else ""),
              r[0] == 1 and r[1] == "yes\tgood\nERROR\tpoison pill\nyes\tfine\n"
              and "poison pill" in r[2], r)
    r = h.ttt("classify", "Is it?", "a", "b", env=h.legacy(dev, key="not-the-key"))
    check("a refused key stops the run at once: exit 1 and no ERROR lines",
          r[0] == 1 and "ERROR" not in r[1] and r[2].strip(), r)
    dev.stop()
    r = h.ttt("classify", "--help", env=h.env(COLUMNS="200"))
    check("the help names --batch and its formats",
          "--batch FILE" in r[1] and "jsonl" in r[1] and "yaml" in r[1] and "TEXT..." in r[1], r)


GROUPS = {g.__name__: g for g in (interrupt, quiet, verbose, doctor, lists, many)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
