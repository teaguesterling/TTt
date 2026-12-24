#!/usr/bin/env python3
"""Global flags and the config system (plan 2026-12-24-config-system).

    python3 tests/test_config_system.py [group …]

Hermetic: a throwaway home and a fake device, as tests/test_shared_flags.py.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
import test_options as to  # noqa: E402
import test_shared_flags as sf  # noqa: E402
from fakedevice import CHAT, CHAT2  # noqa: E402
from test_device import check  # noqa: E402
from test_phase2b import QIMG  # noqa: E402

PICK = sf.PICK
DECIDE = ("decide", "which", "--option", "a", "--option", "b")
GUARD = {"-m": "--model (-m) is for a command that uses a model",
         "-T": "--template (-T) is for a command that takes a text",
         "--smart": "--smart is for a command that asks a chat model"}


def flags():
    print("== -m, -T and --smart work at any place on the line ==")
    for cmd, words, reply in (("prompt", ("prompt", "hi"), "fine"), ("ask", ("ask", "hi"), "fine"),
                              ("code", ("code", "hi"), "fine"), ("decide", DECIDE, PICK)):
        for label, argv in (("-m before the command", ("-m", CHAT2) + words),
                            ("-m behind the command word", words[:1] + ("-m", CHAT2) + words[1:]),
                            ("-m at the end", words + ("-m", CHAT2)),
                            ("--model=ID before the command", ("--model=" + CHAT2,) + words)):
            u = sf.Unit(reply=reply)
            r = u.ttt(*argv)
            check("ttt %s, %s: the request names that model" % (cmd, label),
                  r[0] == 0 and u.chat()[1] == CHAT2, (r[0], r[2][-200:], u.chat()[1]))
    u = sf.Unit()
    r = u.ttt("-T", "pantry", "ask", "rice")
    check("-T before the command: the template is filled", r[0] == 0 and "Use rice now" in to.said(u.dev), (r, to.said(u.dev)))
    u = sf.Unit()
    r, r2 = u.ttt("--smart", "ask", "hi"), u.ttt("ask", "hi", "--smart")
    check("--smart before the command: the same result as --smart behind it",
          r[0] == 0 and r == r2 and "--smart" in r[2], (r, r2))
    u = sf.Unit()
    r = u.ttt("--model-list", "prompt")
    check("--model-list before the command: the chat models, and no chat request",
          r[0] == 0 and r[1].split()[:1] == [CHAT] and not u.asked(), (r, u.asked()))
    u = sf.Unit()
    r = u.ttt("-m", QIMG, "image", "a cat", "--out", os.path.join(u.cwd, "c.png"))
    r2 = u.ttt("image", "a cat", "--model", QIMG, "--out", os.path.join(u.cwd, "d.png"))
    check("ttt -m ID image: the same result as --model ID behind the command", r[0] == r2[0] and (r[0] == 0 or r[2] == r2[2]), (r, r2))

    for before, behind in ((("-m", CHAT2, "logs"), ("logs", "--model", CHAT2)),
                           (("-T", "pantry", "load", CHAT2), ("load", CHAT2, "-T", "pantry")),
                           (("--smart", "say", "hi"), ("say", "hi", "--smart"))):
        u = sf.Unit()
        a, b = u.ttt(*before), u.ttt(*behind)
        check("ttt %s: the same exit code and stderr as the flag behind the command" % " ".join(before[:1] + before[-1:]),
              a[0] == b[0] and a[2] == b[2], (a, b))
    u = sf.Unit()
    for argv in (("-m",), ("-T",), ("-m", CHAT2)):
        r = u.ttt(*argv)
        check("ttt %s with nothing behind it: exit 2 and a message of ttt's own" % " ".join(argv),
              r[0] == 2 and r[2].startswith("ttt") and not u.dev.requests, r)
    r = u.ttt("-m", "x", "tiiny", "status")
    check("a global flag before `tiiny`: exit 2, the vendor CLI is not started",
          r[0] == 2 and "tiiny" in r[2] and not u.h.vendor_argv(), (r, u.h.vendor_argv()))
    for flag, argvs in (("-m", (("-m", "x", "config", "list"), ("-m", "x", "state"), ("-m", "x", "changes"))),
                        ("-T", (("-T", "x", "changes"), ("-T", "x", "classify", "q"))),
                        ("--smart", (("--smart", "config"), ("--smart", "classify", "q")))):
        for argv in argvs:
            u = sf.Unit()
            cmd = [w for w in argv if w in ("config", "state", "changes", "classify")][0]
            r = u.ttt(*argv)
            check("ttt %s: exit 2 with the flag's own message; nothing is asked" % " ".join(argv),
                  r[0] == 2 and r[2].strip() == "ttt %s: %s" % (cmd, GUARD[flag]) and not r[1] and not u.dev.requests,
                  (r, u.dev.requests))
    for argv, want in ((("tiiny", "run", "-m", "x"), ["run", "-m", "x"]),
                       (("status", "-m", "x"), ["status", "-m", "x"]), (("-m", "x", "status"), ["status", "-m", "x"]),
                       (("-m", "x", "top"), ["top", "-m", "x"]), (("models", "-T", "x"), ["-T", "x"]), (("-T", "x", "models"), ["-T", "x"])):
        u = sf.Unit()
        u.ttt(*argv)
        got = u.h.vendor_argv()
        check("ttt %s: the vendor CLI gets `%s`" % (" ".join(argv), " ".join(want)),
              " ".join(want) in " ".join(got), got)
    for argv in (("classify", "is it x", "some text", "--option", "a", "--option", "b", "-m", CHAT2),
                 ("-m", CHAT2, "classify", "is it x", "some text", "--option", "a", "--option", "b")):
        u = sf.Unit(reply="a")
        r = u.ttt(*argv)
        check("ttt %s … classify: the request names that model" % ("-m before" if argv[0] == "-m" else "-m behind"),
              r[0] == 0 and any((q.get("body") or {}).get("model") == CHAT2 for q in u.dev.requests), (r, len(u.dev.requests)))
    u = sf.Unit()
    sf.files(u)
    r = u.ttt("-m", CHAT2, "code", "hi", TTT_VIA_WOOLLAMA="1")
    check("TTT_VIA_WOOLLAMA=1: ttt -m X code is exit 2 and names the variable",
          r[0] == 2 and "TTT_VIA_WOOLLAMA" in r[2] and not u.dev.requests, (r, u.dev.requests))
    u = sf.Unit()
    r = u.ttt("ask", "--", "-m hi")
    check("behind --, -m is text of the question", r[0] == 0 and "-m hi" in to.said(u.dev) and u.chat()[1] == CHAT, (r, to.said(u.dev)))
    r = u.ttt("-m", "prompt", "prompt", "hi")
    check("ttt -m prompt prompt hi: a model named `prompt` is asked for; no traceback",
          r[0] == 1 and "prompt is not installed" in r[2] and "Traceback" not in r[2], r)
    u = sf.Unit()
    r = u.ttt("-T", "--", "ask", "hi")
    check("ttt -T -- ask hi: the template is named `--`: exit 2 from the lookup",
          r[0] == 2 and "--" in r[2] and not u.asked(), (r, u.asked()))
    r = u.ttt("prompt", "--help")
    check("help shows -m with --model", r[0] == 0 and "-m, --model ID" in r[1], r[1][-400:])
    r = u.ttt("help")
    lines = [ln.strip() for ln in r[1].splitlines()]
    check("the index names -m and -T among the flags for every command",
          r[0] == 0 and "-m, --model ID" in lines and "-T, --template NAME" in lines, r[1][-700:])


class Reader:
    """A home whose vendor stub also writes its environment to a file, so a test
    sees what a child of ttt gets from the config file."""

    def __init__(self, text, binary=False):
        self.u = u = sf.Unit()
        self.cfg = os.path.join(u.h.root, ".config/ttt/config")
        os.makedirs(os.path.dirname(self.cfg), exist_ok=True)
        with open(self.cfg, "wb") as f:
            f.write(text if binary else text.encode())
        self.out = os.path.join(u.h.root, "child.env")
        stub = os.path.join(u.h.bin, "tiiny")
        with open(stub) as f:
            lines = f.read().split("\n")
        td.script(stub, "\n".join(lines[:1] + ["env > %s" % self.out] + lines[1:]))
        for name in ("kitchen", "other", "my.unit", "kitchen.image"):
            u.h.unit(name, u.dev)
        self.mark = os.path.join(u.h.root, "MARK")

    def run(self, *flags, **env):
        """(result of `ttt FLAGS tiiny status`, the child's environment)."""
        if os.path.exists(self.out):
            os.unlink(self.out)
        full = {k: v for k, v in dict(self.u.env, **env).items() if v is not None}   # None takes a name out
        r = to.no_tty([td.TTT, *flags, "tiiny", "status"], full, cwd=self.u.cwd)
        got = {}
        if os.path.exists(self.out):
            with open(self.out, errors="replace") as f:
                got = dict(ln.rstrip("\n").split("=", 1) for ln in f if "=" in ln)
        return r, got


def child(text, *flags, binary=False, **env):
    rd = Reader(text, binary)
    r, got = rd.run(*flags, **env)
    return r, got, rd


def reader():
    print("== the config file: plain keys, device keys, and what is not read ==")
    V = "TTT_VOLUME"
    for label, text in (("volume = 40", "volume = 40\n"), ("an old line TTT_VOLUME=40", "TTT_VOLUME=40\n"),
                        ("volume=40 with no spaces", "volume=40\n"), ('volume = "40" in quotes', 'volume = "40"\n'),
                        ("a file with CRLF line ends", "volume = 40\r\nquiet = 0\r\n"),
                        ("a last line with no end-of-line", "quiet = 0\nvolume = 40"),
                        ("spaces before the key", "  volume = 40\n")):
        r, got, _ = child(text)
        check("%s: a child of ttt gets TTT_VOLUME=40, with no warning" % label,
              got.get(V) == "40" and "config" not in r[2], (r[2][:300], got.get(V)))
    r, got, _ = child("volume = 40\n", TTT_VOLUME="70")
    check("the environment wins over the file", got.get(V) == "70", got.get(V))
    text = "volume = 40\ndevice.kitchen.volume = 20\ndevice.other.volume = 30\n"
    for label, flags, env, want in (("-C kitchen", ("-C", "kitchen"), {}, "20"), ("--device kitchen", ("--device", "kitchen"), {}, "20"),
                                    ("TTT_DEVICE=kitchen", (), {"TTT_DEVICE": "kitchen"}, "20"), ("no device", (), {}, "40"),
                                    ("-C kitchen --device other (the order of the code)", ("-C", "kitchen", "--device", "other"), {}, "20")):
        r, got, _ = child(text, *flags, **env)
        check("a device key, %s: %s" % (label, want), got.get(V) == want, (r[2][:300], got.get(V)))
    r, got, _ = child("device = kitchen\n" + text)
    check("a device key, with `device = kitchen` in the file: 20", got.get(V) == "20" and got.get("TTT_DEVICE") == "kitchen", (r[2][:300], got.get(V)))
    rd = Reader(text)
    r, got = rd.run("-C", os.path.join(rd.u.h.root, ".local/tiiny/kitchen.json"), TTT_DEVICE="kitchen")
    check("-C FILE: no device key applies, whatever TTT_DEVICE says", got.get(V) == "40", (r[2][:300], got.get(V)))
    r, got, _ = child("device.my.unit.volume = 20\n", "--device", "my.unit")
    check("a device name with a dot", got.get(V) == "20", (r[2][:300], got.get(V)))
    r, got, _ = child("device.kitchen.image.model = X\n", "-C", "kitchen")
    check("device.kitchen.image.model: the longest key wins, so it is the image model of kitchen",
          got.get("TTT_IMAGE_MODEL") == "X" and "TTT_DEFAULT_MODEL" not in got, (r[2][:300], got.get("TTT_IMAGE_MODEL")))
    r, got, rd = child("device.kitchen.image.model = X\n", "-C", "kitchen.image")
    check("a device named kitchen.image: one warning that device keys cannot be used with this name; no effect",
          "TTT_IMAGE_MODEL" not in got and "TTT_DEFAULT_MODEL" not in got and r[2].count("kitchen.image") == 1
          and "device keys" in r[2], (r[2][:300], got.get("TTT_DEFAULT_MODEL")))
    r, got, _ = child("device.kitchen.device = x\nvolume = 40\n", "-C", "kitchen")
    check("device.NAME.device: a warning with the line number, and no effect",
          "line 1" in r[2] and got.get("TTT_DEVICE") != "x" and got.get(V) == "40", (r[2][:300], got.get("TTT_DEVICE")))
    for flag in ((), ("-q",)):
        r, got, _ = child("volme = 40\nvolume = 30\n", *flag)
        check("an unknown key%s: one warning with the line number, the next line is read, the command runs" % (" with -q" if flag else ""),
              r[0] == 0 and r[2].count("line 1: volme is not a setting") == 1 and got.get(V) == "30" and "TTT_VOLME" not in got, (r[0], r[2][:300]))
    for label, text in (("$(touch MARK)", "volume = $(touch %s)\n"), ("backticks", "volume = `touch %s`\n"), ("a semicolon", "volume = 4; touch %s\n")):
        rd = Reader("")
        with open(rd.cfg, "w") as f:
            f.write(text % rd.mark)
        r, got = rd.run()
        check("a value with %s is text, never run" % label,
              not os.path.exists(rd.mark) and got.get(V) == (text % rd.mark).split("= ", 1)[1].strip(), (os.path.exists(rd.mark), got.get(V)))
    r, got, _ = child("quiet = yes\n")
    check("quiet = yes: quiet", got.get("TTT_QUIET") == "1", got.get("TTT_QUIET"))
    r, got, _ = child("quiet = maybe\n")
    check("quiet = maybe: exit 2 with the message of today", r[0] == 2 and "TTT_QUIET must be 1 or 0" in r[2], r)
    r, got, _ = child("TIINY_SOMETHING=h\nHTTP_PROXY=x\n")
    check("upper-case environment names are exported as today, with no warning",
          got.get("TIINY_SOMETHING") == "h" and got.get("HTTP_PROXY") == "x" and "config" not in r[2], (r[2][:300], got.get("HTTP_PROXY")))
    for order, want in (("device = kitchen\nTTT_DEVICE=other\n", "other"), ("TTT_DEVICE=other\ndevice = kitchen\n", "kitchen")):
        r, got, _ = child(order)
        check("device and TTT_DEVICE are one key: the later line wins (%s), with a warning that names both lines" % want,
              got.get("TTT_DEVICE") == want and "line 2" in r[2] and "line 1" in r[2], (r[2][:300], got.get("TTT_DEVICE")))
    for text in ("volume = 40\nvolume = 50\n", "TTT_VOLUME=40\nTTT_VOLUME=50\n", "TTT_VOLUME=40\nvolume = 50\n"):
        r, got, _ = child(text)
        check("a key on two lines (%s): the later line wins, with one warning that names both lines" % text.split("\n")[0],
              got.get(V) == "50" and r[2].count("is also on line 1") == 1 and "line 2" in r[2], (r[2][:300], got.get(V)))
    for name in ("LD_PRELOAD", "LD_LIBRARY_PATH", "BASH_ENV", "ENV", "PYTHONPATH", "PYTHONSTARTUP"):
        r, got, _ = child("%s=/nowhere/x\nvolume = 40\n" % name, **{name: None})
        check("%s in the file: a warning, a child does not see the value, the next line is read" % name,
              "line 1: %s is not read from the config file" % name in r[2] and got.get(name) != "/nowhere/x" and got.get(V) == "40",
              (r[2][:300], got.get(name)))
    for name in ("PATH", "IFS"):
        r, got, _ = child("%s=/nowhere/x\nvolume = 40\n" % name)
        check("%s in the file: the same warning; the value of the environment stays" % name,
              "line 1: %s is not read from the config file" % name in r[2] and got.get(name) != "/nowhere/x" and got.get(V) == "40",
              (r[2][:300], got.get(name)))
    for name in ("http_proxy", "Http_Proxy", "TTT_volume"):
        r, got, _ = child("%s=x\n" % name)
        check("%s (not all upper-case, no setting): a warning, and a child does not see it" % name,
              "line 1: %s is not a setting" % name in r[2] and name not in got, (r[2][:300], got.get(name)))
    for key in ("x[$(touch${IFS}%s)]", "a[0]", "volume[$(touch${IFS}%s)]", "TTT_X[$(touch${IFS}%s)]", "X[0]"):
        rd = Reader("")
        with open(rd.cfg, "w") as f:
            f.write((key % rd.mark if "%s" in key else key) + "=1\nvolume = 40\n")
        r, got = rd.run()
        check("a key with an index (%s): nothing runs, a warning with the line number, the next line is read" % key.split("[")[0],
              not os.path.exists(rd.mark) and "line 1" in r[2] and got.get(V) == "40", (os.path.exists(rd.mark), r[2][:300], got.get(V)))
    rows = [ln.split("\t") for ln in open(os.path.join(sf.BIN, "config-keys.tsv")).read().splitlines() if ln and not ln.startswith("#")] \
        if os.path.exists(os.path.join(sf.BIN, "config-keys.tsv")) else []
    src = "".join(open(os.path.join(sf.BIN, f)).read() for f in os.listdir(sf.BIN) if os.path.isfile(os.path.join(sf.BIN, f)) and f != "config-keys.tsv")
    check("the key table: five columns in each row, and each environment name is one that the code reads",
          len(rows) >= 20 and all(len(r) == 5 for r in rows) and all(r[1] in src for r in rows if r[0] != "model"),
          [r for r in rows if len(r) != 5 or r[1] not in src][:5])
    r, got, _ = child("model = %s\nocr.engine = rapidocr\nsay.lang = de\nload.timeout = 9\nchanges.dir = /x\n" % CHAT2, TTT_LOAD_TIMEOUT=None)
    check("dotted keys and model reach their environment names",
          (got.get("TTT_DEFAULT_MODEL"), got.get("TTT_OCR_ENGINE"), got.get("TTT_SAY_LANG"), got.get("TTT_LOAD_TIMEOUT"), got.get("TTT_CHANGES_DIR"))
          == (CHAT2, "rapidocr", "de", "9", "/x"), (r[2][:300], {k: v for k, v in got.items() if k.startswith("TTT_")}))


def setting(text, reply="fine"):
    u = sf.Unit(reply=reply)
    sf.put(os.path.join(u.h.root, ".config/ttt/config"), text)
    sf.files(u)
    u.h.unit("kitchen", u.dev)
    return u


RUNS = (("ask", ("ask", "hi"), "fine"), ("prompt", ("prompt", "hi"), "fine"), ("options", ("options", "hi"), to.ANSWER),
        ("code", ("code", "hi"), "fine"), ("review", ("review", "a.py"), "fine"),
        ("judge", ("judge", "rub.txt", "cand.txt"), "fine"), ("decide", DECIDE, PICK))


def model():
    print("== the model setting: below -m, the agent and --smart; above the role ==")
    for cmd, words, reply in RUNS:
        u = setting("model = %s\n" % CHAT2, reply)
        r = u.ttt(*words)
        check("model = X in the file: ttt %s asks X" % cmd, r[0] == 0 and u.chat()[1] == CHAT2, (r[0], r[2][-200:], u.chat()[1]))
    for cmd in ("ask", "prompt", "dialog", "options", "code", "review", "judge", "decide"):
        u = setting("model = %s\n" % CHAT2)
        r = u.ttt(cmd, "--model-list")
        check("ttt %s --model-list puts the setting's model first" % cmd, r[0] == 0 and r[1].split()[:1] == [CHAT2] and not u.asked(), (r, u.asked()))
        r = u.ttt(cmd, "--model-list", "-m", sf.THINK)
        check("ttt %s --model-list -m Y puts Y first" % cmd, r[0] == 0 and r[1].split()[:1] == [sf.THINK], r)
    for cmd, words, reply in (RUNS[0], RUNS[-1]):
        u = setting("model = %s\n" % CHAT2, reply)
        r = u.ttt(*words, "-m", sf.THINK)
        check("%s: -m wins over the setting" % cmd, r[0] == 0 and u.chat()[1] == sf.THINK, (r[0], r[2][-200:], u.chat()[1]))
        u = setting("model = %s\n" % CHAT2, reply)
        u.agent("a", "---\nmodel: %s\n---\nbody\n" % sf.CODER)
        r = u.ttt(*words, "-A", "a")
        check("%s: an agent's model: wins over the setting" % cmd, r[0] == 0 and u.chat()[1] == sf.CODER, (r[0], r[2][-200:], u.chat()[1]))
        u = setting("", reply)
        base = (u.ttt(*words, "--smart")[0], u.chat()[1])
        u = setting("model = %s\n" % CHAT2, reply)
        r = u.ttt(*words, "--smart")
        check("%s: --smart wins over the setting (the same model as with no setting)" % cmd,
              (r[0], u.chat()[1]) == base and u.chat()[1] != CHAT2, (r[0], r[2][-200:], u.chat()[1], base))
        u = setting("model = %s\n" % CHAT2, reply)
        r = u.ttt(*words, TTT_DEFAULT_MODEL=sf.THINK)
        check("%s: TTT_DEFAULT_MODEL in the environment wins over the file" % cmd, r[0] == 0 and u.chat()[1] == sf.THINK, (r[0], r[2][-200:], u.chat()[1]))
        u = setting("model = %s\ndevice.kitchen.model = %s\n" % (CHAT2, sf.THINK), reply)
        r = u.ttt("-C", "kitchen", *words)
        check("%s: the device key wins over the general key" % cmd, r[0] == 0 and u.chat()[1] == sf.THINK, (r[0], r[2][-200:], u.chat()[1]))
    for words in (("say", "hi"), ("embed", "hi")):
        u = setting("")
        a = u.ttt(*words)
        n = len(u.dev.requests)
        u2 = setting("model = %s\n" % CHAT2)
        b = u2.ttt(*words)
        models = lambda unit: [(q.get("body") or {}).get("model") for q in unit.dev.requests]  # noqa: E731
        check("ttt %s: the model setting has no effect" % words[0], a[0] == b[0] == 0 and models(u) == models(u2) and CHAT2 not in models(u2), (a, b, n))
    u = setting("")
    a = u.ttt("code", "hi", TTT_VIA_WOOLLAMA="1")
    u2 = setting("model = %s\n" % CHAT2)
    b = u2.ttt("code", "hi", TTT_VIA_WOOLLAMA="1")
    check("TTT_VIA_WOOLLAMA=1: the setting has no effect on code, and is no error", a[0] == b[0] and a[2] == b[2] and not u2.dev.requests, (a, b))
    for cmd, words, reply in (RUNS[1], RUNS[3], RUNS[-1]):
        u = setting("model = nope/nope\n", reply)
        r = u.ttt(*words)
        check("model = nope/nope, ttt %s: exit 1; the message names the config file and the setting, not --model-list" % cmd,
              r[0] == 1 and "not installed" in r[2] and ".config/ttt/config" in r[2] and "model setting" in r[2]
              and "--model-list" not in r[2] and not u.asked(), (r, u.asked()))


USED = []


def chome(data=None, link=False):
    """(a unit with five named devices, the path of its config file)."""
    u = sf.Unit()
    USED.append(u)
    for name in ("kitchen", "other", "a", "b", "kitchen.image"):
        u.h.unit(name, u.dev)
    path = os.path.join(u.h.root, ".config/ttt/config")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if link:
        real = os.path.join(u.h.root, "dotfiles-config")
        os.symlink(real, path)
    if data is not None:
        with open(path, "wb") as f:
            f.write(data)
    return u, path


def crun(u, *words, **env):
    full = {k: v for k, v in dict(u.env, **env).items() if v is not None}
    return to.no_tty([td.TTT, *words], full, cwd=u.cwd)


def raw(path):
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return f.read()


def commands():
    print("== ttt config list | get | set | unset | keys ==")
    keys = [ln.split("\t") for ln in open(os.path.join(sf.BIN, "config-keys.tsv")).read().splitlines() if ln and not ln.startswith("#")]
    u, path = chome()
    r = crun(u, "config", "keys")
    lines = r[1].splitlines()
    check("config keys: one line for each row of the key table, with the help text",
          r[0] == 0 and len(lines) == len(keys) and all(any(ln.startswith(k[0] + " ") and k[4] in ln for ln in lines) for k in keys), r)

    def edit(label, before, words, after, env=None, code=0, err=()):
        u, path = chome(before)
        r = crun(u, *words, **(env or {}))
        ok = r[0] == code and raw(path) == after and all(e in r[2] for e in err)
        check(label, ok, (r, raw(path)))

    edit("set volume 40 with no file: the file is `volume = 40`", None, ("config", "set", "volume", "40"), b"volume = 40\n")
    edit("set on a file with comments and other lines: every other line is byte-equal", b"# mine\nTTT_VOICE=M1\n\nquiet = 0\n",
         ("config", "set", "volume", "40"), b"# mine\nTTT_VOICE=M1\n\nquiet = 0\nvolume = 40\n")
    edit("set when TTT_VOLUME=30 is in the file: that line is replaced", b"# a\nTTT_VOLUME=30\nquiet = 0\n",
         ("config", "set", "volume", "40"), b"# a\nvolume = 40\nquiet = 0\n")
    edit("set when the key is on two lines, in both forms: one line remains", b"volume = 1\nquiet = 0\nTTT_VOLUME=2\n",
         ("config", "set", "volume", "40"), b"volume = 40\nquiet = 0\n")
    edit("-C kitchen config set model X: the device line", None, ("-C", "kitchen", "config", "set", "model", "X"), b"device.kitchen.model = X\n")
    edit("-C nope config set: exit 2, no file (R3)", None, ("-C", "nope", "config", "set", "model", "X"), None, code=2)
    edit("-C ./f.json config set: exit 2 (R3)", b"quiet = 0\n", ("-C", "./f.json", "config", "set", "model", "X"), b"quiet = 0\n", code=2)
    edit("-C ./f.json config unset: exit 2 (R3)", b"model = X\n", ("-C", "./f.json", "config", "unset", "model"), b"model = X\n", code=2)
    for words in (("volme", "40"), ("volume", "loud"), ("quiet", "maybe"), ("device.kitchen.model", "X"), ("voice", "a\nb"), ("TTT_VOLUME", "40")):
        edit("config set %s %r: exit 2, the file is not changed" % words, b"quiet = 0\n", ("config", "set") + words, b"quiet = 0\n", code=2)
    edit("-C kitchen config set device x: exit 2 (a general key)", b"quiet = 0\n", ("-C", "kitchen", "config", "set", "device", "x"), b"quiet = 0\n", code=2)
    edit("--device kitchen config set model X: the device line (R9)", None, ("--device", "kitchen", "config", "set", "model", "X"), b"device.kitchen.model = X\n")
    edit("TTT_DEVICE=kitchen in the environment, config set model X: the general line (R9)", None, ("config", "set", "model", "X"),
         b"model = X\n", env={"TTT_DEVICE": "kitchen"})
    edit("device = kitchen in the file, config set model X: the general line (R9)", b"device = kitchen\n", ("config", "set", "model", "X"),
         b"device = kitchen\nmodel = X\n")
    edit("-C kitchen.image config set: exit 2, the name cannot have device keys", None, ("-C", "kitchen.image", "config", "set", "model", "X"),
         None, code=2, err=("device keys",))
    edit("-C a --device b config set model X: -C wins", None, ("-C", "a", "--device", "b", "config", "set", "model", "X"), b"device.a.model = X\n")
    edit("config default kitchen on a file with TTT_DEVICE=a and device = b: one line for the key",
         b"TTT_DEVICE=a\ndevice = b\nquiet = 0\n", ("config", "default", "kitchen"), b"TTT_DEVICE=kitchen\nquiet = 0\n")
    u, path = chome(b"TTT_DEVICE=a\ndevice = kitchen\n")
    r = crun(u, "config")
    check("ttt config reads both forms of the device key; the later line is the default", r[0] == 0 and "* kitchen" in r[1], r)
    u, path = chome(b"device = kitchen\n")
    r = crun(u, "config", TTT_DEVICE="other")
    check("device = kitchen in the file, TTT_DEVICE=other in the shell: the shell-wins line, as today",
          r[0] == 0 and "TTT_DEVICE=other in your shell wins" in r[1], r)
    for env in ({"TTT_DEVICE": "kitchen"}, {}):
        r = crun(u, "config", **env)
        check("the same file, %s: no shell-wins line" % (env or "no TTT_DEVICE in the shell"), r[0] == 0 and "in your shell" not in r[1] and "* kitchen" in r[1], r)
    u, path = chome(b"volume = 40\ndevice.kitchen.volume = 20\n")
    r = crun(u, "config", "get", "volume")
    check("get volume: the file value", (r[0], r[1]) == (0, "40\n"), r)
    r = crun(u, "config", "get", "volume", TTT_VOLUME="70")
    check("get volume with TTT_VOLUME=70: the environment value", (r[0], r[1]) == (0, "70\n"), r)
    r = crun(u, "config", "get", "voice")
    check("get of a key with no value: exit 1 and no output", (r[0], r[1]) == (1, ""), r)
    r = crun(u, "config", "get", "volme")
    check("get volme: exit 2", r[0] == 2 and "volme" in r[2], r)
    r, r2 = crun(u, "-C", "kitchen", "config", "get", "volume"), crun(u, "-C", "other", "config", "get", "volume")
    check("-C kitchen config get volume: the device value; -C other: the general value", (r[1], r2[1]) == ("20\n", "40\n"), (r, r2))
    edit("unset volume: the line is gone, the others byte-equal", b"# a\nvolume = 40\nTTT_VOLUME=3\nquiet = 0\n", ("config", "unset", "volume"), b"# a\nquiet = 0\n")
    edit("unset of a key that is not set: exit 0 with a note", b"quiet = 0\n", ("config", "unset", "volume"), b"quiet = 0\n", err=("not set",))
    edit("-C kitchen config unset volume: the device line only", b"volume = 40\ndevice.kitchen.volume = 20\n",
         ("-C", "kitchen", "config", "unset", "volume"), b"volume = 40\n")
    u, path = chome(b"volume = 40\ndevice.kitchen.voice = M1\ndevice.ghost.volume = 3\n")
    r = crun(u, "-C", "kitchen", "config", "list", TTT_SAY_LANG="de")
    row = {ln.split()[0]: ln for ln in r[1].splitlines() if ln.split()}
    check("list: each set key with its value and its source",
          r[0] == 0 and "40" in row.get("volume", "") and "file (line 1)" in row.get("volume", "")
          and "M1" in row.get("voice", "") and "device kitchen (line 2)" in row.get("voice", "")
          and "de" in row.get("say.lang", "") and "environment" in row.get("say.lang", "") and "model" not in row, r)
    check("list: a device line for a device that is not known gives a warning with the line number", "ghost" in r[2] and "line 3" in r[2], r[2])
    edit("set while the environment has the key: exit 0 and a note that the environment wins", None, ("config", "set", "volume", "40"),
         b"volume = 40\n", env={"TTT_VOLUME": "70"}, err=("environment",))
    u, path = chome(link=True)
    with open(os.path.join(u.h.root, "dotfiles-config"), "wb") as f:
        f.write(b"quiet = 0\n")
    r = crun(u, "config", "set", "volume", "40")
    check("the file is a symbolic link: the link stays, and its target has the line",
          r[0] == 0 and os.path.islink(path) and raw(path) == b"quiet = 0\nvolume = 40\n", (r, os.path.islink(path), raw(path)))
    edit("no final end-of-line: the old last line gets one and keeps its text", b"quiet = 0", ("config", "set", "volume", "40"), b"quiet = 0\nvolume = 40\n")
    edit("a CRLF file: a replaced line gets CRLF, the others are byte-equal", b"# a\r\nTTT_VOLUME=30\r\nquiet = 0\r\n",
         ("config", "set", "volume", "40"), b"# a\r\nvolume = 40\r\nquiet = 0\r\n")
    edit("a CRLF file: an added line gets CRLF", b"quiet = 0\r\n", ("config", "set", "volume", "40"), b"quiet = 0\r\nvolume = 40\r\n")
    edit("config default kitchen on a CRLF file: every other line keeps its CR", b"# a\r\nquiet = 0\r\n", ("config", "default", "kitchen"),
         b"# a\r\nquiet = 0\r\nTTT_DEVICE=kitchen\r\n")
    odd = "voice = a\x0cb\nsay.lang = x\u2028y\n".encode()
    edit("a value with a form feed or U+2028: that line stays one line, byte-equal", odd, ("config", "set", "volume", "40"), odd + b"volume = 40\n")
    edit("TTT_DEVICE=kitchen, config set volume 40, and the device has its own value: the general line, and a note (R9)",
         b"device.kitchen.volume = 20\n", ("config", "set", "volume", "40"), b"device.kitchen.volume = 20\nvolume = 40\n",
         env={"TTT_DEVICE": "kitchen"}, err=("20", "ttt -C kitchen config set volume 40"))
    for words, want in ((("config", ""), ("list", "get", "set", "unset", "keys")), (("config", "set", ""), ("volume", "ocr.engine", "model")),
                        (("config", "get", "o"), ("ocr.engine", "opener")), (("config", "unset", ""), ("volume",))):
        r = crun(u, "__complete", *words)
        check("Tab after `ttt %s`: %s" % (" ".join(words).strip(), ", ".join(want)), r[0] == 0 and all(w in r[1].split() for w in want), r)
    r = crun(u, "config", "--help")
    check("config --help has the new usage lines",
          r[0] == 0 and all(x in r[1] for x in ("ttt config list", "ttt config get KEY", "ttt config set KEY VALUE", "ttt config unset KEY", "ttt config keys")), r[1][:600])
    check("no case of this group sent a request to the device", not any(x.dev.requests for x in USED), [len(x.dev.requests) for x in USED])


def review():
    print("== review of pull request 38: parallel writes, one rule for spaces ==")
    import subprocess
    keys = (("volume", "1"), ("timeout", "1"), ("load.timeout", "1"), ("quiet", "1"), ("verbose", "1"), ("restore", "1"),
            ("voice", "1"), ("say.lang", "1"), ("opener", "1"), ("ocr.model", "1"), ("image.model", "1"), ("embed.model", "1"))
    import fcntl
    for words, before, after in ((("config", "set", "volume", "40"), b"quiet = 0\n", b"quiet = 0\nvolume = 40\n"),
                                 (("config", "unset", "quiet"), b"quiet = 0\n", b""),
                                 (("config", "default", "kitchen"), b"quiet = 0\n", b"quiet = 0\nTTT_DEVICE=kitchen\n")):
        u, path = chome(before)
        full = {k: v for k, v in u.env.items() if v is not None}
        fd = os.open(os.path.dirname(path), os.O_RDONLY)
        fcntl.flock(fd, fcntl.LOCK_EX)
        p = subprocess.Popen([td.TTT, *words], env=full, cwd=u.cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            p.wait(timeout=2)
            waited = False
        except subprocess.TimeoutExpired:
            waited = True
        held = raw(path)
        os.close(fd)
        code = p.wait(timeout=20)
        check("while another program holds the lock, ttt %s waits and writes nothing; then it writes" % " ".join(words[:2]),
              waited and held == before and code == 0 and raw(path) == after, (waited, held, code, raw(path)))
    u = sf.Unit()
    USED.append(u)
    folder = os.path.join(u.h.root, "elsewhere")       # TTT_CONFIG names a file in a folder that is not there
    for words in (("config", "unset", "volume"), ("config", "default", "--none")):
        r = crun(u, *words, TTT_CONFIG=os.path.join(folder, "config"))
        check("ttt %s with no config folder: exit 0, and no folder is made" % " ".join(words), r[0] == 0 and not os.path.exists(folder), (r, os.path.exists(folder)))
    if os.geteuid() != 0:
        u, path = chome(b"quiet = 0\n")
        os.chmod(os.path.dirname(path), 0o300)
        r = crun(u, "config", "set", "volume", "40")
        os.chmod(os.path.dirname(path), 0o700)
        check("a config folder that can be written but not read (0300): config set still works", r[0] == 0 and raw(path) == b"quiet = 0\nvolume = 40\n", (r, raw(path)))
    for start in (b"# mine\n", None):
        u, path = chome(start)
        full = {k: v for k, v in u.env.items() if v is not None}
        procs = [subprocess.Popen([td.TTT, "config", "set", k, v], env=full, cwd=u.cwd, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) for k, v in keys]
        codes = [(p.wait(), p.stderr.read()) for p in procs]
        got = (raw(path) or b"").decode().splitlines()
        check("twelve config set at one time, on twelve keys%s: each line is in the file" % ("" if start else ", with no file at the start"),
              all(c == 0 for c, _e in codes) and sorted(ln for ln in got if not ln.startswith("#")) == sorted("%s = %s" % kv for kv in keys)
              and len(got) == len(keys) + (1 if start else 0), (len(got), got, [e for c, e in codes if c]))
    for label, lead in (("U+00A0", "\u00a0"), ("U+2028", "\u2028"), ("U+0085", "\u0085")):
        odd = (lead + "volume=9\nquiet = 0\n").encode()
        r, got, _ = child(odd, binary=True)
        check("%s before a key: ttt does not read the line as volume" % label, got.get("TTT_VOLUME") is None and "line 1" in r[2], (r[2][:200], got.get("TTT_VOLUME")))
        u, path = chome(odd)
        r = crun(u, "config", "set", "volume", "40")
        check("%s before a key: config set volume leaves that line and adds its own" % label, r[0] == 0 and raw(path) == odd + b"volume = 40\n", (r, raw(path)))
        u, path = chome(odd)
        r = crun(u, "config", "unset", "volume")
        check("%s before a key: config unset volume finds no volume line" % label, r[0] == 0 and raw(path) == odd and "not set" in r[2], (r, raw(path)))
        u, path = chome(("voice = M1" + lead + "\n").encode())
        r = crun(u, "config", "get", "voice")
        r2, got, _ = child(("voice = M1" + lead + "\n").encode(), binary=True)
        check("%s at the end of a value: config get prints what ttt uses" % label, r[0] == 0 and r[1] == got.get("TTT_VOICE", "?") + "\n", (r, got.get("TTT_VOICE")))


    u, path = chome()
    r = crun(u, "config", "set", "volume", "40")
    check("config set makes a new file that only its owner can read (0600)", r[0] == 0 and os.stat(path).st_mode & 0o777 == 0o600, oct(os.stat(path).st_mode))
    u, path = chome(b"quiet = 0\n")
    os.chmod(path, 0o644)
    r = crun(u, "config", "set", "volume", "40")
    check("config set keeps the mode of a file that exists", r[0] == 0 and os.stat(path).st_mode & 0o777 == 0o644, oct(os.stat(path).st_mode))


GROUPS = {g.__name__: g for g in (flags, reader, model, commands, review)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, 0))
    sys.exit(1 if td.failed else 0)
