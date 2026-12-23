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
from fakedevice import CHAT, FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402

SHOW = om.SHOW
THREE = [{"label": "Sheet-pan chicken", "detail": "40 min, uses the chicken"},
         {"label": "Lentil soup", "detail": "30 min, nothing to buy"},
         {"label": "Fried rice", "detail": "20 min, uses yesterday's rice"}]
# zenity: an --entry call prints $ZTEXT; a --list call prints $ZPICK; both exit $ZRC.
ZENITY = ("import os\n"
          "print(os.environ.get('ZTEXT' if '--entry' in sys.argv else 'ZPICK', ''))\n"
          "sys.exit(int(os.environ.get('ZRC', '0')))")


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

    tkpath, tklog = om.fake_tk(h)
    r = no_tty(pick_cmd("--via", "tk"), dict(env, PYTHONPATH=tkpath + os.pathsep + env["PYTHONPATH"]), data)
    check("tk: the window is built without an error (the fake picks nothing: exit 1)",
          r[0] == 1 and "Traceback" not in r[2], r)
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
    check("none of this asked the device anything", not dev.requests[n:], dev.requests[n:])
    dev.stop()


GROUPS = {g.__name__: g for g in (pick, choices)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, 0))
    sys.exit(1 if td.failed else 0)
