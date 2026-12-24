#!/usr/bin/env python3
"""`ttt options`, the pick UI, and `ttt dialog --choices`.

    python3 tests/test_options.py [group …]

Hermetic: a fake device, and zenity as a stub on PATH that records its call.
"""
import fcntl
import json
import os
import pty
import select
import subprocess
import sys
import termios
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
import test_output_modes as om  # noqa: E402
from fakedevice import CHAT, CHAT2, EMB, FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402

SHOW = om.SHOW
THREE = [{"label": "Sheet-pan chicken", "detail": "40 min, uses the chicken"},
         {"label": "Lentil soup", "detail": "30 min, nothing to buy"},
         {"label": "Fried rice", "detail": "20 min, uses yesterday's rice"}]
# zenity: an --entry call prints $ZTEXT; a --list call prints $ZPICK; both exit $ZRC.
ZENITY = ("import os\n"
          "print(os.environ.get('ZTEXT' if '--entry' in sys.argv else 'ZPICK', ''))\n"
          "sys.exit(int(os.environ.get('ZRC', '0')))")


def tk_script(h):
    """A `tkinter` on PYTHONPATH with a list that works. mainloop() presses the key
    in TK_KEY; TK_SELECT is the row the person clicked first; TK_TYPED is in the entry."""
    d = os.path.join(h.root, "tk-script", "tkinter")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "__init__.py"), "w").write(
        "import os\n"
        "class _W:\n"
        "    def __init__(self, *a, **k): self.keys = {}\n"
        "    def pack(self, **k): pass\n"
        "    def title(self, t): pass\n"
        "    def bind(self, key, f): self.keys[key] = f\n"
        "    def focus_set(self): pass\n"
        "    def destroy(self): pass\n"
        "class Tk(_W):\n"
        "    def mainloop(self): self.keys[os.environ['TK_KEY']](None)\n"
        "class Label(_W): pass\n"
        "class Entry(_W):\n"
        "    def get(self): return os.environ.get('TK_TYPED', '')\n"
        "class Listbox(_W):\n"
        "    def __init__(self, *a, **k):\n"
        "        _W.__init__(self); self.rows = []; self.sel = ()\n"
        "    def insert(self, where, text): self.rows.append(text)\n"
        "    def selection_set(self, i): self.sel = (i,)\n"
        "    def activate(self, i): pass\n"
        "    def curselection(self):\n"
        "        s = os.environ.get('TK_SELECT')\n"
        "        return (int(s),) if s else self.sel\n")
    return os.path.dirname(d)


def with_tty(argv, env, feed="", stdin="", cwd=None, wait=20):
    """Run argv in a new session whose terminal (/dev/tty) is a pty; stdout and stderr are pipes.

    Returns (rc, stdout, stderr, what the terminal showed)."""
    master, slave = pty.openpty()

    def own_terminal():
        os.setsid()
        fcntl.ioctl(slave, termios.TIOCSCTTY, 0)

    p = subprocess.Popen(argv, env=env, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, preexec_fn=own_terminal, pass_fds=(slave,))
    os.close(slave)
    p.stdin.write(stdin.encode())
    p.stdin.close()
    if feed:
        os.write(master, feed.encode())
    seen, until = b"", time.time() + wait
    while time.time() < until:
        ready, _, _ = select.select([master], [], [], 0.1)
        if ready:
            try:
                seen += os.read(master, 65536)
            except OSError:
                break
        elif p.poll() is not None:
            break
    if p.poll() is None:
        p.kill()
    out, err = p.stdout.read().decode(), p.stderr.read().decode()
    p.wait()
    os.close(master)
    return p.returncode, out, err, seen.decode("utf-8", "replace").replace("\r\n", "\n")


def no_tty(argv, env, stdin="", cwd=None):
    """Run argv in a new session with no terminal at all."""
    p = subprocess.run(argv, env=env, cwd=cwd, input=stdin, capture_output=True, text=True,
                       start_new_session=True, timeout=60)
    return p.returncode, p.stdout, p.stderr


def js(text):
    """`text` as JSON, or None when it is not JSON."""
    try:
        return json.loads(text)
    except ValueError:
        return None


def pick_cmd(*flags):
    return [sys.executable, SHOW, "pick", *flags]


def pick():
    print("== the pick UI: one option from a list, by zenity, on the terminal, or in tkinter ==")
    h = Home()
    zen = om.stub(h, "zenity", ZENITY)
    env = om.bare(h, DISPLAY=":0")
    data = json.dumps(THREE)
    r = no_tty(pick_cmd("--via", "zenity", "--title", "Dinner?"), dict(env, ZPICK="2"), data)
    c = om.calls(zen)
    argv = c[0]["argv"] if c else []
    got = json.loads(r[1]) if r[0] == 0 and r[1].strip() else {}
    check("zenity: a list window; the picked row comes back with its index",
          got == dict(THREE[1], index=1) and "--list" in argv and any("Dinner?" in a for a in argv),
          (r, argv))
    rows = argv[argv.index("--") + 1:] if "--" in argv else []
    check("zenity: each label and detail is one argument, after `--`, so a label cannot be a flag",
          all(o["label"] in rows and o["detail"] in rows for o in THREE), argv)
    r = no_tty(pick_cmd("--via", "zenity"), dict(env, ZRC="1"), data)
    check("zenity closed or cancelled: exit 1, nothing on stdout", r[0] == 1 and r[1] == "", r)
    om.forget(zen)
    r = no_tty(pick_cmd("--via", "zenity", "--other"), dict(env, ZPICK="0", ZTEXT="Order pizza"), data)
    c = om.calls(zen)
    check("zenity --other: one more row; picked, an entry follows and its text comes back",
          r[0] == 0 and js(r[1]) == {"label": "Order pizza", "detail": "", "other": True}
          and len(c) == 2 and "--entry" in c[1]["argv"], (r, c))
    r = no_tty(pick_cmd("--via", "zenity", "--other"), dict(env, ZPICK="0", ZTEXT=""), data)
    check("zenity --other with an empty entry: exit 1", r[0] == 1 and r[1] == "", r)

    term = pick_cmd("--via", "terminal", "--title", "Dinner?")
    rc, out, err, screen = with_tty(term, env, "2\n", data)
    check("terminal: the list is on the terminal with numbers, labels and details",
          all(o["label"] in screen and o["detail"] in screen for o in THREE)
          and "Dinner?" in screen and "1" in screen and "3" in screen, screen)
    check("terminal: `2` picks the second; stdout holds only the JSON object",
          rc == 0 and js(out) == dict(THREE[1], index=1), (rc, out, err))
    rc, out, err, screen = with_tty(term, env, "fried rice\n", data)
    check("terminal: a label typed in full (case ignored) picks it",
          rc == 0 and (js(out) or {}).get("index") == 2, (rc, out))
    for name, feed in (("an empty line", "\n"), ("q", "q\n"), ("end of input", "\x04")):
        rc, out, err, screen = with_tty(term, env, feed, data)
        check("terminal: %s cancels: exit 1, nothing on stdout" % name, rc == 1 and out == "", (rc, out, err))
    rc, out, err, screen = with_tty(term, env, "9\npizza\n1\n", data)
    check("terminal: a number or text that is no option asks again", rc == 0
          and (js(out) or {}).get("index") == 0, (rc, out, screen[-200:]))
    rc, out, err, screen = with_tty(term, env, "9\n9\n9\n9\n", data)
    check("terminal: three wrong answers end it: exit 1", rc == 1 and out == "", (rc, out))
    rc, out, err, screen = with_tty(term + ["--other"], env, "Order pizza\n", data)
    check("terminal --other: other text comes back marked as other",
          rc == 0 and js(out) == {"label": "Order pizza", "detail": "", "other": True},
          (rc, out))
    r = no_tty(term, env, data)
    check("terminal with no terminal: exit 3, and it says so", r[0] == 3 and "terminal" in r[2], r)

    nasty = [{"label": "a\tb\x1b[31mred", "detail": "x\x1b]0;title\x07y\nz"}, THREE[0]]
    rc, out, err, screen = with_tty(term, env, "1\n", json.dumps(nasty))
    check("an escape code or control character in an option does not reach the terminal",
          "\x1b" not in screen and "\x07" not in screen and "\t" not in screen and "red" in screen, repr(screen))
    check("…and the object that comes back holds the label as it was given",
          rc == 0 and (js(out) or {}).get("label") == nasty[0]["label"], (rc, out))

    tkenv = dict(env, PYTHONPATH=tk_script(h) + os.pathsep + env["PYTHONPATH"])
    r = no_tty(pick_cmd("--via", "tk"), dict(tkenv, TK_KEY="<Return>"), data)
    check("tk: Enter with no other action picks the first row (the list has the focus and a selection)",
          r[0] == 0 and r[2] == "" and (js(r[1]) or {}).get("index") == 0, r)
    r = no_tty(pick_cmd("--via", "tk"), dict(tkenv, TK_KEY="<Return>", TK_SELECT="2"), data)
    check("tk: the selected row comes back", r[0] == 0 and (js(r[1]) or {}).get("label") == THREE[2]["label"], r)
    r = no_tty(pick_cmd("--via", "tk"), dict(tkenv, TK_KEY="<Escape>"), data)
    check("tk: Escape is a cancel: exit 1, nothing on stdout", r[0] == 1 and r[1] == "" and r[2] == "", r)
    r = no_tty(pick_cmd("--via", "tk", "--other"), dict(tkenv, TK_KEY="<Return>", TK_TYPED="Pizza"), data)
    check("tk --other: a typed answer comes back marked",
          r[0] == 0 and js(r[1]) == {"label": "Pizza", "detail": "", "other": True}, r)
    broken = om.no_tk(h, "class TclError(Exception): pass\ndef Tk(*a, **k): raise TclError('no display')")
    r = no_tty(pick_cmd("--via", "tk"), dict(env, PYTHONPATH=broken + os.pathsep + env["PYTHONPATH"]), data)
    check("tk that cannot open a window: exit 3, not the exit 1 of a cancel", r[0] == 3 and r[1] == "", r)
    r = no_tty(pick_cmd("--via", "tk"), env, data)
    check("tk with no tkinter: exit 3", r[0] == 3 and "python3-tk" in r[2], r)
    for bad in ("[]", "{}", "not json", json.dumps([{"detail": "no label"}])):
        r = no_tty(pick_cmd("--via", "zenity"), env, bad)
        check("input %s: exit 2" % bad[:24], r[0] == 2 and "Traceback" not in r[2], r)
    r = no_tty(pick_cmd("--via", "window"), env, data)
    check("an unknown --via: exit 2", r[0] == 2, r)


def ttt(h, *argv):
    return [td.TTT, *argv]


def choices():
    print("== ttt dialog --choices: the pick with no model ==")
    h = Home()
    zen = om.stub(h, "zenity", ZENITY)
    dev, env = om.unit(h)
    n = len(dev.requests)
    ask = ("dialog", "--choices", "Tea", "--choices", "Coffee", "Which?")
    r = no_tty(ttt(h, *ask), dict(env, ZPICK="2"), cwd=h.root)
    c = om.calls(zen)
    check("the picked label is the output, and zenity got the question",
          r[0] == 0 and r[1] == "Coffee\n" and c and any("Which?" in a for a in c[0]["argv"]), (r, c))
    r = no_tty(ttt(h, "dialog", "--choices=Tea", "--choices=Coffee", "Which?"), dict(env, ZPICK="1"), cwd=h.root)
    check("--choices=VALUE works too", r[0] == 0 and r[1] == "Tea\n", r)
    r = no_tty(ttt(h, *ask), dict(env, ZRC="1"), cwd=h.root)
    check("cancel: exit 1, nothing on stdout", r[0] == 1 and r[1] == "", r)
    r = no_tty(ttt(h, *ask, "--json"), dict(env, ZPICK="2"), cwd=h.root)
    check("--json: the picked option as an object", r[0] == 0
          and js(r[1]) == {"label": "Coffee", "detail": ""}, r)
    r = no_tty(ttt(h, *ask, "--other"), dict(env, ZPICK="0", ZTEXT="Water"), cwd=h.root)
    check("--other: a typed answer is the output", r[0] == 0 and r[1] == "Water\n", r)
    r = no_tty(ttt(h, *ask, "--other", "--json"), dict(env, ZPICK="0", ZTEXT="Water"), cwd=h.root)
    check("--other --json: the typed answer is marked", r[0] == 0
          and js(r[1]) == {"label": "Water", "detail": "", "other": True}, r)
    for name, argv, word in (
            ("one choice only", ("dialog", "--choices", "Tea", "Which?"), "two"),
            ("on prompt", ("prompt", "hi", "--choices", "A", "--choices", "B"), "dialog"),
            ("on say", ("say", "hi", "--choices", "A", "--choices", "B"), "dialog"),
            ("with --as", (*ask, "--as", "rich"), "--as"),
            ("with --via browser", (*ask, "--via", "browser"), "browser"),
            ("--other with no --choices", ("dialog", "hi", "--other"), "--other"),
            ("--choices with no value", ("dialog", "Which?", "--choices"), "value")):
        r = no_tty(ttt(h, *argv), env, cwd=h.root)
        check("%s: exit 2" % name, r[0] == 2 and word in r[2], r)
    bare_env = {k: v for k, v in env.items() if k != "DISPLAY"}
    r = no_tty(ttt(h, *ask), bare_env, cwd=h.root)
    check("no display and no terminal: exit 2, and it says so", r[0] == 2 and "terminal" in r[2], r)
    r = no_tty(ttt(h, *ask, "--via", "zenity"), bare_env, cwd=h.root)
    check("--via zenity with no display: exit 3", r[0] == 3 and "display" in r[2], r)
    rc, out, err, screen = with_tty(ttt(h, *ask), bare_env, "1\n", cwd=h.root)
    check("no display, a terminal: the list is on the terminal, and stdout holds the label only",
          rc == 0 and out == "Tea\n" and "Coffee" in screen and "Which?" in screen, (rc, out, err, screen))
    os.remove(os.path.join(h.bin, "zenity"))     # the stub too: this machine has no zenity now
    broken = dict(env, PATH=om.without(h, "zenity"))
    broken["PYTHONPATH"] = om.no_tk(h, "class TclError(Exception): pass\ndef Tk(*a, **k): raise TclError('no')") \
        + os.pathsep + env["PYTHONPATH"]
    rc, out, err, screen = with_tty(ttt(h, *ask), broken, "2\n", cwd=h.root)
    check("a display, no zenity, a tkinter that cannot open a window: the terminal",
          rc == 0 and out == "Coffee\n" and "Tea" in screen, (rc, out, err, screen))
    r = no_tty(ttt(h, *ask, "--via", "tk"), broken, cwd=h.root)
    check("--via tk with that tkinter: exit 3", r[0] == 3 and r[1] == "", r)
    check("none of this asked the device anything", not dev.requests[n:], dev.requests[n:])
    dev.stop()


def load_options():
    import importlib.util
    sys.path.insert(0, os.path.dirname(td.TTT))
    spec = importlib.util.spec_from_file_location("tiiny_options",
                                                  os.path.join(os.path.dirname(td.TTT), "tiiny-options.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ANSWER = json.dumps(THREE)


def chats(dev, since=0):
    return [q for q in dev.requests[since:] if q["path"].endswith("/chat/completions")]


def said(dev, since=0):
    """All the text of the messages of the last chat request."""
    c = chats(dev, since)
    return " ".join(str(m.get("content")) for m in c[-1]["body"]["messages"]) if c else ""


def options():
    print("== ttt options: the model lays out the choices ==")
    try:
        mod = load_options()
    except Exception as e:  # noqa: BLE001 - before the helper exists
        mod = None
        check("the helper loads", False, e)

    def parsed(text, n=None):
        try:
            return [o["label"] for o in mod.parse_options(text, n)]
        except mod.OptionsError as e:
            return "error: %s" % e

    if mod:
        labels = [o["label"] for o in THREE]
        check("a bare JSON list", parsed(ANSWER) == labels, parsed(ANSWER))
        check("a list in a code fence", parsed("```json\n%s\n```" % ANSWER) == labels, "")
        check("a list after a sentence of prose", parsed("Here you go:\n%s\nEnjoy!" % ANSWER) == labels, "")
        check("an object with the list inside", parsed(json.dumps({"options": THREE})) == labels, "")
        check("items as strings: the label, with an empty detail",
              mod.parse_options('["Tea", "Coffee"]', None) == [{"label": "Tea", "detail": ""},
                                                             {"label": "Coffee", "detail": ""}], "")
        seven = json.dumps([{"label": "o%d" % i, "detail": ""} for i in range(7)])
        check("7 options with no -n: cut to 5", len(parsed(seven)) == 5, parsed(seven))
        check("7 options with -n 3: cut to 3", len(parsed(seven, 3)) == 3, parsed(seven, 3))
        check("2 options with -n 3: an error", str(parsed('["a", "b"]', 3)).startswith("error"), parsed('["a", "b"]', 3))
        check("1 option: an error", str(parsed('["a"]')).startswith("error"), parsed('["a"]'))
        check("not JSON: an error", str(parsed("I would pick tea.")).startswith("error"), "")
        check("the same label twice (case ignored): once", parsed('["Tea", "tea", "Coffee"]') == ["Tea", "Coffee"],
              parsed('["Tea", "tea", "Coffee"]'))
        check("a tab or newline in a label becomes a space; an escape sequence goes",
              parsed(json.dumps(["a\tb\nc\x1b[31m", "d"])) == ["a b c", "d"], parsed(json.dumps(["a\tb\nc\x1b[31m", "d"])))
        long = parsed(json.dumps(["x" * 200, "y"]))
        check("a label over 60 characters is cut", isinstance(long, list) and len(long[0]) <= 60, long)

    h = Home()
    dev, env = om.unit(h, reply=ANSWER)
    r = h.ttt("options", "what should we make for dinner", env=env)
    lines = r[1].split("\n")[:-1]
    check("in a pipe: one line for each option, number TAB label TAB detail",
          r[0] == 0 and lines == ["%d\t%s\t%s" % (i, o["label"], o["detail"]) for i, o in enumerate(THREE, 1)], r)
    check("the question reaches the model, and the request asks for JSON",
          "what should we make for dinner" in said(dev) and "JSON" in said(dev), said(dev))
    rc, screen, piped = om.on_tty(h, ["options", "dinner?"], env)
    rows = [ln for ln in screen.split("\n") if "Lentil" in ln or "Fried rice" in ln]
    check("on a terminal: aligned columns, no tab",
          rc == 0 and "\t" not in screen and len(rows) == 2
          and rows[0].index("30 min") == rows[1].index("20 min"), (rc, screen))
    r = h.ttt("options", "dinner?", "--json", env=env)
    check("--json: a list of objects with label and detail", r[0] == 0 and js(r[1]) == THREE, r)
    n = len(dev.requests)
    r = h.ttt("options", "dinner?", "-n", "3", env=env)
    check("-n 3: the request names the number", r[0] == 0 and "3" in said(dev, n), said(dev, n))
    n = len(dev.requests)
    for bad in ("1", "12", "x"):
        r = h.ttt("options", "dinner?", "-n", bad, env=env)
        check("-n %s: exit 2" % bad, r[0] == 2 and "-n" in r[2], r)
    r = h.ttt("options", env=env, stdin="")
    check("no question: exit 2", r[0] in (1, 2) and r[1] == "", r)
    r = h.ttt("options", "dinner?", "-T", os.path.join(h.root, "none.md"), env=env)
    check("-T with a file that is not there: exit 1, as prompt says it", r[0] == 1 and "no such template" in r[2], r)
    check("none of these asked the model", not chats(dev, n), chats(dev, n))
    h.write("pantry.md", "We have lentils and one chicken that expires tomorrow.")
    for flag in ("-T", "--template"):
        n = len(dev.requests)
        r = h.ttt("options", "dinner?", flag, os.path.join(h.root, "pantry.md"), env=env)
        check("%s FILE: the file's text is in the request" % flag,
              r[0] == 0 and "expires tomorrow" in said(dev, n) and "dinner?" in said(dev, n), (r, said(dev, n)))
    for flags in (("--smart",), ("--model", CHAT)):
        n = len(dev.requests)
        h.ttt("prompt", "hi", *flags, env=env)
        want = [c["body"].get("model") for c in chats(dev, n)]
        n = len(dev.requests)
        r = h.ttt("options", "dinner?", *flags, env=env)
        got = [c["body"].get("model") for c in chats(dev, n)]
        check("%s: the same model as ttt prompt uses with it" % flags[0], got and got == want, (r, got, want))
    dev.stop()

    h = Home()
    dev, env = om.unit(h, reply="[" * 100000 + "]" * 100000)
    r = h.ttt("options", "dinner?", env=env)
    check("an answer nested 100000 deep: an error with no traceback, after one more try",
          r[0] == 1 and r[1] == "" and "Traceback" not in r[2] and len(chats(dev, 0)) == 2,
          (r[0], r[1][:80], r[2][-300:], len(chats(dev, 0))))
    dev.stop()

    h = Home()
    dev, env = om.unit(h, reply=["I would pick tea.", ANSWER])
    r = h.ttt("options", "dinner?", env=env)
    check("a bad first answer, a good second: exit 0 after two requests",
          r[0] == 0 and len(chats(dev)) == 2 and len(r[1].split("\n")) == 4, (r, len(chats(dev))))
    dev.stop()
    h = Home()
    dev, env = om.unit(h, reply="I would pick tea, honestly.")
    r = h.ttt("options", "dinner?", env=env)
    check("two bad answers: exit 1, two requests, and it shows what came back",
          r[0] == 1 and r[1] == "" and len(chats(dev)) == 2 and "I would pick tea" in r[2]
          and "Traceback" not in r[2], (r, len(chats(dev))))
    dev.stop()
    h = Home()
    dev, env = om.unit(h, reply=json.dumps([{"label": "a\x1b[2Jb", "detail": "x\x07y"}, "c"]))
    rc, screen, piped = om.on_tty(h, ["options", "q"], env)
    check("an escape code in the model's answer does not reach the terminal",
          rc == 0 and "\x1b[2J" not in screen and "\x07" not in screen, repr(screen))
    dev.stop()
    h = Home()
    dev = FakeDevice(running=[], installed=[CHAT], reply=ANSWER).start()
    env = dict(h.legacy(dev), PATH=h.bin + os.pathsep + "/usr/bin:/bin")
    r = h.ttt("options", "dinner?", env=env)
    check("no chat model loaded: it loads one, as prompt does", r[0] == 0 and CHAT in dev.running, (r, dev.running))
    dev.stop()


def pickflow():
    print("== ttt options --pick: the model lays out the choices and a person picks one ==")
    h = Home()
    zen = om.stub(h, "zenity", ZENITY)
    dev, env = om.unit(h, reply=ANSWER)
    ask = ("options", "dinner?", "--pick")
    r = no_tty(ttt(h, *ask), dict(env, ZPICK="2"), cwd=h.root)
    c = om.calls(zen)
    check("--pick: stdout is the picked label only, and zenity got the question and the options",
          r[0] == 0 and r[1] == "Lentil soup\n" and c and any("dinner?" in a for a in c[0]["argv"])
          and "Fried rice" in c[0]["argv"], (r, c))
    r = no_tty(ttt(h, *ask, "--json"), dict(env, ZPICK="3"), cwd=h.root)
    check("--pick --json: the picked option, with label and detail", r[0] == 0 and js(r[1]) == THREE[2], r)
    r = no_tty(ttt(h, *ask, "--other"), dict(env, ZPICK="0", ZTEXT="Order pizza"), cwd=h.root)
    check("--pick --other: a typed answer is the output", r[0] == 0 and r[1] == "Order pizza\n", r)
    r = no_tty(ttt(h, *ask, "--other", "--json"), dict(env, ZPICK="0", ZTEXT="Order pizza"), cwd=h.root)
    check("--pick --other --json: the typed answer is marked",
          r[0] == 0 and js(r[1]) == {"label": "Order pizza", "detail": "", "other": True}, r)
    r = no_tty(ttt(h, *ask), dict(env, ZRC="1"), cwd=h.root)
    check("cancel: exit 1, nothing on stdout", r[0] == 1 and r[1] == "", r)
    bare_env = {k: v for k, v in env.items() if k != "DISPLAY"}
    rc, out, err, screen = with_tty(ttt(h, *ask, "--via", "terminal"), env, "1\n", cwd=h.root)
    check("--via terminal in a pipe: the list is on the terminal, and the pipe gets the label only",
          rc == 0 and out == "Sheet-pan chicken\n" and "Lentil soup" in screen, (rc, out, err, screen))
    n = len(dev.requests)
    r = no_tty(ttt(h, *ask), bare_env, cwd=h.root)
    check("no display and no terminal: exit 2, and the device is not asked",
          r[0] == 2 and "terminal" in r[2] and not dev.requests[n:], (r, dev.requests[n:]))
    r = no_tty(ttt(h, *ask, "--via", "browser"), env, cwd=h.root)
    check("--pick --via browser: exit 2, and the device is not asked",
          r[0] == 2 and "browser" in r[2] and not dev.requests[n:], r)
    for argv, word in ((("options", "dinner?", "--other"), "--pick"),
                       (("options", "dinner?", "--via", "zenity"), "--pick"),
                       (("prompt", "hi", "--pick"), "options")):
        r = no_tty(ttt(h, *argv), env, cwd=h.root)
        check("%s: exit 2" % " ".join(argv), r[0] == 2 and word in r[2] and not dev.requests[n:], r)
    dev.stop()


def words():
    print("== help, completion and the manual know options and the pick ==")
    h = Home()
    env = h.env(COLUMNS="200")
    r = h.ttt("options", "--help", env=env)
    check("options --help lists its flags",
          r[0] == 0 and all(w in r[1] for w in ("-n N", "-T", "--pick", "--other", "--json",
                                                "--via zenity|terminal|tk")), r)
    r = h.ttt("dialog", "--help", env=env)
    check("dialog --help lists --choices and --other", r[0] == 0 and "--choices" in r[1] and "--other" in r[1], r)
    r = h.ttt("help", env=env)
    check("ttt help lists options", "options" in r[1] + r[2], r)

    def comp(*w):
        return h.ttt("__complete", *w, env=env)[1].split("\n")[:-1]

    check("Tab offers the command", "options" in comp("opt"), comp("opt"))
    check("Tab offers its flags", {"--pick", "--other", "--json", "--via"} <= set(comp("options", "--")),
          comp("options", "--"))
    check("Tab after options --via: the three places a pick can be",
          comp("options", "q", "--via", "") == ["zenity", "terminal", "tk"], comp("options", "q", "--via", ""))
    check("Tab offers --choices for dialog", "--choices" in comp("dialog", "--"), comp("dialog", "--"))
    manual = open(os.path.join(os.path.dirname(os.path.dirname(td.TTT)), "docs", "manual.md")).read()
    check("the manual has the section, with the pick in a pipe and --choices",
          "### Options: let the model lay out the choices" in manual and "--pick |" in manual
          and "--choices" in manual, "manual")


def minors():
    print("== the minors of the whole-branch review ==")
    h = Home()
    dev, env = om.unit(h, reply=ANSWER)
    env["PATH"] = om.without(h, "zenity")
    r = h.ttt("options", "--", "-n is the flag I ask about", env=env)
    check("a question that starts with - (after --) is the question, not a flag",
          r[0] == 0 and "-n is the flag I ask about" in said(dev) and "usage:" not in r[2], (r[0], r[2][-200:]))
    big = "What shall we cook? " + "x" * 200000
    n = len(dev.requests)
    r = no_tty(ttt(h, "options", "-"), env, big, cwd=h.root)
    check("a question of 200 KB on stdin: exit 0, and all of it is asked",
          r[0] == 0 and "x" * 200000 in said(dev, n), (r[0], r[2][-200:]))
    rc, out, err, screen = with_tty(ttt(h, "options", "-", "--pick"), env, "2\n", big, cwd=h.root)
    check("…and with --pick: the pick works, and the title on the terminal is short",
          rc == 0 and out == THREE[1]["label"] + "\n" and len(screen) < 2000, (rc, out, err[-200:], len(screen)))

    two = ("dialog", "--choices", "Tea", "--choices", "Coffee")
    rc, out, err, screen = with_tty(ttt(h, *two, "--", "--other"), env, "1\n", cwd=h.root)
    check("a question that is the word --other (after --) is the title, and adds no free-text row",
          rc == 0 and out == "Tea\n" and "--other" in screen and "type your own" not in screen, (rc, out, err, screen))
    rc, out, err, screen = with_tty(ttt(h, *two, "--text", "Which drink?"), env, "1\n", cwd=h.root)
    check("--text gives the question of the pick", rc == 0 and "Which drink?" in screen, (rc, err, screen))
    rc, out, err, screen = with_tty(ttt(h, "dialog", "--choices", "a\nb\tc", "--choices", "d", "Q?"), env, "1\n",
                                    cwd=h.root)
    check("a choice with a newline or a tab comes back as one line", rc == 0 and out == "a b c\n", (rc, out, err))
    r = no_tty(ttt(h, "dialog", "--choices", "  ", "--choices", "B", "Q?"), env, cwd=h.root)
    check("a choice that is only spaces: exit 2, in the words of the command line",
          r[0] == 2 and "--choices" in r[2] and "JSON" not in r[2], r)
    rc, out, err, screen = with_tty(ttt(h, "dialog", "--choices", "\u202eevil", "--choices", "d", "Q?"), env, "1\n",
                                    cwd=h.root)
    check("a character that turns the text direction does not reach the terminal",
          rc == 0 and "\u202e" not in screen and "evil" in screen, (rc, err, repr(screen)))
    dev.stop()

    h = Home()
    zen = om.stub(h, "zenity", ZENITY)
    dev, env = om.unit(h)
    r = no_tty(ttt(h, "dialog", "--choices", "Tea", "--choices", "Coffee", "a <b>& c"), dict(env, ZPICK="1"),
               cwd=h.root)
    c = om.calls(zen)
    check("zenity reads the list's text as markup: the question is escaped for it",
          r[0] == 0 and c and "--text=a &lt;b&gt;&amp; c" in c[0]["argv"], (r, c))
    dev.stop()

    for what, reply, want in (
            ("an object with notes and options: the options are the list",
             json.dumps({"notes": ["x", "y"], "options": THREE}), [o["label"] for o in THREE]),
            ("true, false and null in the list are no options",
             json.dumps([True, False, None, "Tea", "Coffee"]), ["Tea", "Coffee"]),
            ("a label of invisible characters only is no option, and a direction mark is taken out",
             json.dumps(["\u200b\u200d", "\u202eTea", "Coffee"]), ["Tea", "Coffee"])):
        h = Home()
        dev, env = om.unit(h, reply=reply)
        r = h.ttt("options", "q?", "--json", env=env)
        got = [o.get("label") for o in js(r[1]) or []]
        check(what, r[0] == 0 and got == want, (r[0], got, r[2][-200:]))
        dev.stop()


def model():
    print("== --model on a chat command: that model answers ==")
    h = Home()
    dev = FakeDevice(running=[CHAT, CHAT2], reply=ANSWER).start()
    env = dict(h.legacy(dev), PATH=h.bin + os.pathsep + "/usr/bin:/bin")
    for words in (("prompt", "hi"), ("options", "dinner?"), ("ask", "hi"), ("dialog", "hi", "--via", "terminal")):
        n = len(dev.requests)
        r = no_tty(ttt(h, *words, "--model", CHAT2), env, cwd=h.root)
        got = [c["body"].get("model") for c in chats(dev, n)]
        check("ttt %s --model, two chat models loaded: the named one is asked" % words[0],
              r[0] == 0 and got and set(got) == {CHAT2}, (r[0], got, r[2][-200:]))
    n = len(dev.requests)
    r = no_tty(ttt(h, "prompt", "hi"), env, cwd=h.root)
    got = [c["body"].get("model") for c in chats(dev, n)]
    check("no --model: the loaded chat model, as before", r[0] == 0 and got == [CHAT], (r[0], got))
    dev.stop()

    h = Home()
    dev = FakeDevice(running=[CHAT], reply=ANSWER).start()
    env = dict(h.legacy(dev), PATH=h.bin + os.pathsep + "/usr/bin:/bin")
    r = no_tty(ttt(h, "options", "dinner?", "--model", CHAT2), env, cwd=h.root)
    got = [c["body"].get("model") for c in chats(dev)]
    started = [q["path"] for q in dev.requests if q["path"].endswith("/start")]
    check("--model names a chat model that is installed and not loaded: ttt loads it, says so, and asks it",
          r[0] == 0 and got == [CHAT2] and len(started) == 1 and "loading" in r[2], (r[0], got, started, r[2][-200:]))
    n = len(dev.requests)
    r = no_tty(ttt(h, "prompt", "hi", "--model", "nobody/none"), env, cwd=h.root)
    check("--model names a model that is not installed: exit 1, it says so, and nothing is asked or started",
          r[0] == 1 and "not installed" in r[2] and "--model-list" not in r[2] and not chats(dev, n)
          and not [q for q in dev.requests[n:] if q["path"].endswith("/start")], (r, dev.requests[n:]))
    n = len(dev.requests)
    r = no_tty(ttt(h, "prompt", "hi", "--model", EMB), env, cwd=h.root)
    check("--model names an embedding model: exit 1, \"not a chat model\", and nothing is started",
          r[0] == 1 and "not a chat model" in r[2] and "--model-list" not in r[2]
          and not [q for q in dev.requests[n:] if q["path"].endswith("/start")], (r, dev.requests[n:]))
    dev.stop()


def vendor():
    print("== status, top and models are the vendor CLI's: the new flags are its words there ==")
    for words in (("status", "-T", "5"), ("status", "--template", "x"), ("top", "--pick"), ("models", "--other"),
                  ("status", "--choices", "x")):
        h = Home()
        r = h.ttt(*words, env=h.env())
        check("ttt %s: the vendor CLI gets %s" % (" ".join(words), " ".join(words[1:])),
              h.vendor_argv()[-len(words) + 1:] == list(words[1:]), (r, h.vendor_argv()))


def lead():
    print("== the findings of the lead review at 2f5af1e ==")
    h = Home()
    zen = om.stub(h, "zenity", ZENITY)
    env = om.bare(h, DISPLAY=":0")
    dash = [{"label": "-5", "detail": "-5 min"}, {"label": "--force", "detail": ""}, {"label": "A", "detail": "x-y"}]
    r = no_tty(pick_cmd("--via", "zenity", "--title", "Q"), dict(env, ZPICK="2"), json.dumps(dash))
    c = om.calls(zen)
    argv = c[0]["argv"] if c else []
    cells = argv[argv.index("--") + 1:] if "--" in argv else []
    # zenity 4.0.1 (measured by the reviewer): a cell that starts with - shifts every cell.
    check("zenity: no cell of the list starts with -, so zenity 4 does not shift the cells",
          len(cells) == 9 and not [x for x in cells if x.startswith("-")], cells)
    got = js(r[1]) or {}
    check("…and the picked label comes back as it was given",
          r[0] == 0 and got.get("label") == "--force", r)
    for answer in ("--", "-5 min", "9"):
        r = no_tty(pick_cmd("--via", "zenity", "--title", "Q"), dict(env, ZPICK=answer), json.dumps(dash))
        check("zenity ends with exit 0 and prints %r, which is no row: a fault (exit 3), not a cancel" % answer,
              r[0] == 3 and r[1] == "" and "zenity" in r[2], r)
    r = no_tty(pick_cmd("--via", "zenity", "--title", "Q"), dict(env, ZPICK="", ZRC="1"), json.dumps(dash))
    check("zenity cancelled: still exit 1", r[0] == 1 and r[1] == "", r)

    tenv = om.bare(h)
    r = with_tty(pick_cmd("--via", "terminal", "--title", "Q"), tenv, feed="\u00b2\n2\n", stdin=json.dumps(THREE))
    check("terminal: an answer of \u00b2 is not a number; the prompt asks again and 2 then picks row 2",
          r[0] == 0 and (js(r[1]) or {}).get("label") == THREE[1]["label"] and "not one of them" in r[3], r)
    r = with_tty(pick_cmd("--via", "terminal", "--title", "Q", "--other"), tenv, feed="\n", stdin=json.dumps(THREE))
    check("terminal --other: the prompt says that an answer of digits only is a row number",
          "digits" in r[3], r[3])

    h = Home()
    dev = FakeDevice(running=[CHAT], installed=[CHAT, CHAT2], npu={CHAT: 95, CHAT2: 60}, reply=ANSWER).start()
    env = dict(h.legacy(dev), PATH=h.bin + os.pathsep + "/usr/bin:/bin")
    r = no_tty(ttt(h, "-R", "prompt", "hi", "--model", CHAT2), env, cwd=h.root)
    check("-R with a --model load that made the device unload a model: one line gives `ttt load` for it",
          r[0] == 0 and r[2].count("ttt load %s" % CHAT) == 1, (r[0], r[2][-400:]))
    dev.stop()
    h = Home()
    dev = FakeDevice(running=[CHAT], installed=[CHAT, CHAT2], npu={CHAT: 95, CHAT2: 60}, reply=ANSWER).start()
    env = dict(h.legacy(dev), PATH=h.bin + os.pathsep + "/usr/bin:/bin")
    r = no_tty(ttt(h, "prompt", "hi", "--model", CHAT2), env, cwd=h.root)
    check("without -R the notice before the load is enough: no `ttt load` line",
          r[0] == 0 and "ttt load" not in r[2] and "will unload" in r[2], (r[0], r[2][-400:]))
    dev.stop()

    # The running list is only for the -R word. A device that cannot give it must
    # not stop the load, the answer, or the command (lead review at 502d559).
    for flags, errors, what in (
            ((), {"/models/running": ""}, "without -R, the running list cannot be read"),
            (("-R",), {"/models/running": ""}, "with -R, the running list cannot be read"),
            (("-R",), {"/models/running": "/start"}, "with -R, the running list cannot be read after the load")):
        h = Home()
        dev = FakeDevice(running=[CHAT], installed=[CHAT, CHAT2], npu={CHAT: 95, CHAT2: 60}, reply=ANSWER,
                         errors=errors).start()
        env = dict(h.legacy(dev), PATH=h.bin + os.pathsep + "/usr/bin:/bin")
        r = no_tty(ttt(h, *flags, "prompt", "hi", "--model", CHAT2), env, cwd=h.root)
        got = [c["body"].get("model") for c in chats(dev)]
        check("--model, %s: ttt loads the model and gives the answer" % what,
              r[0] == 0 and got == [CHAT2], (r[0], got, r[2][-400:]))
        if flags:
            check("--model, %s: one line says that ttt cannot tell which models went" % what,
                  r[2].count("-R cannot tell") == 1 and "Traceback" not in r[2], r[2][-400:])
            check("--model, %s: ttt names no model as unloaded, because it does not know" % what,
                  "ttt load" not in r[2], r[2][-400:])
        dev.stop()

    h = Home()
    dev, env = om.unit(h, reply=ANSWER)
    rub = os.path.join(h.root, "r.txt"); open(rub, "w").write("1. x\n")
    # Plan C gives -T to every command that takes a text, so the refusal is pinned
    # on commands that take none.
    for words in (("load", CHAT, "-T", "x"), ("fits", CHAT, "-T", "x"), ("ocr", rub, "-T", "x"),
                  ("logs", "--template", "x"), ("duckeye", "find x", "-T", "x")):
        n = len(dev.requests)
        r = no_tty(ttt(h, *words), env, cwd=h.root)
        check("ttt %s %s: exit 2, it says whose flag it is, and the device is asked nothing" % (words[0], words[-2]),
              r[0] == 2 and "--template" in r[2] and not chats(dev, n)
              and not [q for q in dev.requests[n:] if "embed" in q["path"] or "rerank" in q["path"]], (r, dev.requests[n:]))
    dev.stop()


GROUPS = {g.__name__: g for g in (pick, choices, options, pickflow, words, vendor, minors, model, lead)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, 0))
    sys.exit(1 if td.failed else 0)
