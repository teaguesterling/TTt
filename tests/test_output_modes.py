#!/usr/bin/env python3
"""How ttt shows things: the layout of an answer, windows, pictures.

    python3 tests/test_output_modes.py [group …]

Hermetic like test_device.py, whose harness it borrows. Every viewer (duckeye,
zenity, xdg-open, chafa, jp2a, img2sixel) is a stub on PATH that records its call.
"""
import json
import os
import pty
import re
import select
import signal
import stat
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import CHAT, EMB, FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402
from test_phase2b import QIMG, png, vendor_painter  # noqa: E402

SHOW = os.path.join(os.path.dirname(td.TTT), "tiiny-show.py")
MD = "# Plan\n\nUse **two** disks.\n\n- first\n- second\n"
LAID = "\x1b[1m▍ Plan\x1b[0m\n\nUse two disks.\n  • first\n  • second\n"
skipped = 0


def stub(h, name, body):
    """A program on PATH that appends its arguments and stdin to <root>/<name>.calls."""
    log = os.path.join(h.root, name + ".calls")
    td.script(os.path.join(h.bin, name),
              "#!/usr/bin/env python3\nimport json, sys\n"
              "data = '' if sys.stdin.isatty() else sys.stdin.read()\n"
              "open(%r, 'a').write(json.dumps({'argv': sys.argv[1:], 'stdin': data}) + '\\n')\n"
              "%s\n" % (log, body))
    return log


def calls(log, wait=0.0):
    """The recorded calls. `wait`: how long to wait for the first one (a detached program)."""
    until = time.time() + wait
    while True:
        try:
            return [json.loads(line) for line in open(log)]
        except OSError:
            if time.time() >= until:
                return []
            time.sleep(0.05)


def forget(log):
    if os.path.exists(log):
        os.remove(log)


def bare(h, **extra):
    """An environment with the stubs and the system programs, and no real duckeye."""
    env = h.env(**extra)
    env["PATH"] = h.bin + os.pathsep + "/usr/bin:/bin"
    return env


def show(h, env, *argv, text=MD, py=()):
    p = subprocess.run([sys.executable, *py, SHOW, *argv], input=text, capture_output=True,
                       text=True, env=env, cwd=h.root, timeout=60)
    return p.returncode, p.stdout, p.stderr


def layout():
    print("== the layout of an answer: duckeye, else rich, else the text as written ==")
    h = Home()
    log = stub(h, "duckeye", "sys.stdout.write(%r)" % LAID)
    r = show(h, bare(h), "layout")
    plain = LAID.replace("\x1b[1m", "").replace("\x1b[0m", "")
    check("for a window: duckeye's layout, with the colour codes removed",
          r[0] == 0 and r[1] == plain, r)
    c = calls(log)
    check("duckeye was asked for markdown in, ansi out, with the text on stdin",
          len(c) == 1 and c[0]["argv"][:4] == ["-f", "md", "-t", "ansi"] and c[0]["stdin"] == MD, c)
    r = show(h, bare(h), "layout", "--colour")
    check("for a terminal: the colour codes stay", r[0] == 0 and r[1] == LAID, r)

    for what, body in (("fails", "sys.exit(1)"), ("prints nothing", "pass")):
        h = Home()
        stub(h, "duckeye", body)
        r = show(h, bare(h), "layout", py=("-S",))
        check("duckeye %s: the answer is shown as written, with one notice" % what,
              r[0] == 0 and r[1] == MD and len(r[2].strip().split("\n")) == 1 and r[2].strip(), r)
        r = show(h, bare(h, TTT_QUIET="1"), "layout", py=("-S",))
        check("…and -q hides that notice, not the answer", r[0] == 0 and r[1] == MD and r[2] == "", r)

    h = Home()
    have_rich = subprocess.run([sys.executable, "-c", "import rich"], capture_output=True,
                               env=bare(h)).returncode == 0
    r = show(h, bare(h, TTT_VERBOSE="1"), "layout")
    want = "engine=rich" if have_rich else "engine=none"
    check("no duckeye: the rich module lays it out when this Python has it (%s)" % want,
          r[0] == 0 and want in r[2] and "Plan" in r[1] and "\x1b[" not in r[1]
          and (("**" not in r[1]) if have_rich else r[1] == MD), r)
    r = show(h, bare(h, TTT_VERBOSE="1"), "layout", py=("-S",))
    check("no duckeye and no rich: the text as written", r[0] == 0 and r[1] == MD
          and "engine=none" in r[2], r)
    r = show(h, bare(h), "layout", text="")
    check("no text is an error, exit 2", r[0] == 2 and r[2].strip(), r)


def html():
    print("== an answer as one HTML page ==")
    evil = "# T\n\n<script>alert(1)</script> & <b onclick=\"x()\">b</b>\n"
    h = Home()
    r = show(h, bare(h, TTT_VERBOSE="1"), "html", text=evil, py=("-S",))
    path = r[1].strip()
    page = open(path).read() if r[0] == 0 and os.path.isfile(path) else ""
    check("no converter: the page is the text, escaped, in a <pre>",
          "engine=pre" in r[2] and "<pre>" in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page
          and "<script" not in page and "&amp;" in page, (r, page[-400:]))
    mode = stat.S_IMODE(os.stat(path).st_mode) if page else None
    dmode = stat.S_IMODE(os.stat(os.path.dirname(path)).st_mode) if page else None
    check("the page is a file only its owner reads, in ttt's runtime directory",
          mode == 0o600 and dmode == 0o700
          and os.path.dirname(path) == os.path.join(h.root, "ttt"), (path, mode, dmode))
    check("the page is a whole document with a charset and no script",
          page.lstrip().lower().startswith("<!doctype html") and "utf-8" in page.lower()
          and "<script" not in page.lower(), page[:300])

    h = Home()
    stub(h, "duckeye", "sys.stdout.write('<h1>T</h1><p onclick=\"x()\">ok</p>"
                       "<SCRIPT src=x>evil()</SCRIPT><p>after</p>')")
    r = show(h, bare(h, TTT_VERBOSE="1"), "html", text=evil)
    page = open(r[1].strip()).read() if r[0] == 0 else ""
    check("with duckeye: its HTML is the body",
          "engine=duckeye" in r[2] and "<h1>T</h1>" in page and "<p>after</p>" in page, (r, page[-300:]))
    check("…and a script or an on-event attribute in it does not reach the page",
          page and "script" not in page.lower() and "onclick" not in page.lower() and "evil()" not in page,
          page[-300:])
    h = Home()
    stub(h, "duckeye", "sys.exit(1)")
    r = show(h, bare(h, TTT_VERBOSE="1"), "html", text=evil, py=("-S",))
    check("duckeye fails: the page is still made, from the text",
          r[0] == 0 and "engine=pre" in r[2] and os.path.isfile(r[1].strip()), r)
    r1 = show(h, bare(h), "html", py=("-S",))
    r2 = show(h, bare(h), "html", py=("-S",))
    check("two answers are two files", r1[1].strip() != r2[1].strip() and r1[0] == r2[0] == 0, (r1, r2))


def unit(h, reply=MD, display=True, **extra):
    """A device that answers `reply`, and an environment with no real viewer in reach."""
    dev = FakeDevice(running=[CHAT], reply=reply).start()
    env = dict(h.legacy(dev, **extra), PATH=h.bin + os.pathsep + "/usr/bin:/bin")
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    if display:
        env["DISPLAY"] = ":0"
    return dev, env


def on_tty(h, argv, env, ttys=("stdout", "stderr"), feed=""):
    """Run ttt with the named streams on a terminal. Returns (rc, terminal text, piped stdout)."""
    master, slave = pty.openpty()
    streams = {n: (slave if n in ttys else subprocess.PIPE) for n in ("stdin", "stdout", "stderr")}
    if "stdin" not in ttys:
        streams["stdin"] = subprocess.DEVNULL
    p = subprocess.Popen([td.TTT, *argv], env=env, cwd=h.root, **streams)
    os.close(slave)
    if feed:
        os.write(master, feed.encode())
    seen = b""
    while True:
        ready, _, _ = select.select([master], [], [], 0.2)
        if ready:
            try:
                piece = os.read(master, 65536)
            except OSError:
                piece = b""
            if not piece and p.poll() is not None:
                break
            seen += piece
        elif p.poll() is not None:
            break
    piped = p.stdout.read().decode() if p.stdout else ""
    p.wait(timeout=30)
    os.close(master)
    return p.returncode, seen.decode("utf-8", "replace").replace("\r\n", "\n"), piped


def chats(dev, since=0):
    return [q for q in dev.requests[since:] if q["path"].endswith("/chat/completions")]


def dialog():
    print("== dialog: --as says how the answer looks, --via says where it is shown ==")
    plain = LAID.replace("\x1b[1m", "").replace("\x1b[0m", "")
    answer = MD.rstrip("\n")
    h = Home()
    zen = stub(h, "zenity", "print('typed question') if '--entry' in sys.argv else None")
    duck = stub(h, "duckeye", "sys.stdout.write(%r if 'ansi' in sys.argv else '<h1>Plan</h1>')" % LAID)
    opened = stub(h, "xdg-open", "pass")
    dev, env = unit(h)

    r = h.ttt("dialog", "hi", env=env)
    c = calls(zen)
    check("no new flag, with a display: as before, the answer as written in zenity's window",
          r == (0, MD, "") and len(c) == 1 and c[0]["stdin"] == answer
          and c[0]["argv"] == ["--text-info", "--title=ttt — " + CHAT, "--width=760", "--height=520"]
          and not calls(duck), (r, c))
    forget(zen)
    r = h.ttt("dialog", "hi", "--as", "rich", env=env)
    c = calls(zen)
    check("--as rich: zenity's window gets the layout, in a monospace font",
          r[0] == 0 and len(c) == 1 and c[0]["stdin"].rstrip("\n") == plain.rstrip("\n")
          and "--font=monospace" in c[0]["argv"] and "--text-info" in c[0]["argv"], (r, c))
    check("…and stdout still has the answer as the model wrote it", r[1] == MD, r)
    forget(zen)
    r = h.ttt("dialog", "hi", "--as=rich", "--via=zenity", env=env)
    check("the = spelling of both flags works", r[0] == 0 and len(calls(zen)) == 1
          and "--font=monospace" in calls(zen)[0]["argv"], (r, calls(zen)))
    forget(zen)

    r = h.ttt("dialog", "hi", "--as", "rich", "--via", "terminal", env=env)
    check("--via terminal, in a pipe: stdout is the raw answer and nothing else; no window",
          r == (0, MD, "") and not calls(zen), (r, calls(zen)))
    rc, term, piped = on_tty(h, ["dialog", "hi", "--as", "rich", "--via", "terminal"], env)
    check("--via terminal, on a terminal: the layout, in colour, once",
          rc == 0 and LAID.strip() in term and "**two**" not in term and term.count("Plan") == 1,
          (rc, term))
    rc, term, piped = on_tty(h, ["dialog", "hi", "--as", "rich", "--via", "terminal"], env,
                             ttys=("stderr",))
    check("stdout in a pipe and stderr on a terminal: the pipe gets the raw answer, the "
          "terminal the layout", rc == 0 and piped == MD and LAID.strip() in term, (rc, term, piped))
    rc, term, piped = on_tty(h, ["dialog", "hi", "--via", "terminal"], env)
    check("--via terminal with --as plain: the answer as written, once",
          rc == 0 and term.count("**two**") == 1 and "\x1b[" not in term, (rc, term))

    r = h.ttt("dialog", "hi", "--via", "browser", "--as", "rich", env=env)
    c = calls(opened, wait=3)
    page = open(c[0]["argv"][-1]).read() if len(c) == 1 and os.path.isfile(c[0]["argv"][-1]) else ""
    check("--via browser: the opener gets one HTML file of ttt's, and stdout the raw answer",
          r[0] == 0 and r[1] == MD and "<h1>Plan</h1>" in page
          and c and c[0]["argv"][-1].startswith(os.path.join(h.root, "ttt") + os.sep)
          and not calls(zen), (r, c, page[-200:]))
    forget(opened)
    r = h.ttt("dialog", "hi", "--via", "browser", env=env)
    c = calls(opened, wait=3)
    page = open(c[0]["argv"][-1]).read() if len(c) == 1 else ""
    check("--via browser with --as plain: the page is the text as written",
          r[0] == 0 and "<pre>" in page and "**two**" in page, (r, page[-300:]))
    forget(opened)
    r = h.ttt("dialog", "hi", "--via", "browser", env=dict(env, TTT_OPENER="my-opener"))
    check("TTT_OPENER names another opener; one that is not there is exit 3, before any request",
          r[0] == 3 and "my-opener" in r[2] and r[1] == "", r)

    n = len(dev.requests)
    have_tk = subprocess.run(["/usr/bin/python3", "-c", "import tkinter"],
                             capture_output=True).returncode == 0
    if have_tk:
        global skipped
        skipped += 1
    else:
        r = h.ttt("dialog", "hi", "--via", "tk", env=env)
        check("--via tk with no tkinter: exit 3, names the package, and asks the device nothing",
              r[0] == 3 and "python3-tk" in r[2] and not chats(dev, n), (r, chats(dev, n)))
    for flag, value, listed in (("--as", "fancy", "plain rich"),
                                ("--via", "window", "zenity terminal browser tk")):
        r = h.ttt("dialog", "hi", flag, value, env=env)
        check("%s %s: exit 2, and the message lists %s" % (flag, value, listed),
              r[0] == 2 and all(w in r[2] for w in listed.split()) and not chats(dev, n), r)
    r = h.ttt("prompt", "hi", "--via", "terminal", env=env)
    check("--via on prompt with no --dialog: exit 2, says it is for dialog",
          r[0] == 2 and "dialog" in r[2] and not chats(dev, n), r)
    r = h.ttt("prompt", "hi", "--as", "rich", env=env)
    check("--as rich on prompt with no --dialog: the answer, as written in a pipe, and no window",
          r[0] == 0 and r[1] == MD and not calls(zen), (r, calls(zen)))
    r = h.ttt("prompt", "hi", "--dialog", "--as", "rich", env=env)
    check("prompt --dialog takes them", r[0] == 0 and len(calls(zen)) == 1, (r, calls(zen)))
    forget(zen)

    # The entry: asked for only when there is no text and stdin is a terminal.
    n = len(dev.requests)
    rc, term, piped = on_tty(h, ["dialog"], env, ttys=("stdin",))
    asked = [q["body"]["messages"][-1]["content"] for q in chats(dev, n)]
    check("no text, via zenity: the question comes from zenity's entry",
          rc == 0 and asked == ["typed question"], (rc, term, asked))
    forget(zen)
    n = len(dev.requests)
    rc, term, piped = on_tty(h, ["dialog", "--via", "terminal"], env, ttys=("stdin", "stderr"),
                             feed="from the keyboard\n")
    asked = [q["body"]["messages"][-1]["content"] for q in chats(dev, n)]
    check("no text, via terminal: the question is read from the terminal, with a prompt",
          rc == 0 and asked == ["from the keyboard"] and "Ask" in term and not calls(zen),
          (rc, term, asked))
    dev.stop()

    h = Home()
    zen = stub(h, "zenity", "pass")
    stub(h, "duckeye", "sys.exit(1)")
    dev, env = unit(h)
    r = h.ttt("dialog", "hi", "--as", "rich", env=env)
    c = calls(zen)
    check("the layout engine fails: the window still shows the answer",
          r[0] == 0 and r[1] == MD and len(c) == 1 and "Plan" in c[0]["stdin"]
          and "second" in c[0]["stdin"], (r, c))
    dev.stop()

    h = Home()
    zen = stub(h, "zenity", "pass")
    dev, env = unit(h, display=False)
    r = h.ttt("dialog", "hi", env=env)
    check("no display, no flag: as before, the notice and the answer",
          r == (0, MD, "ttt dialog: no zenity or no display — using text instead\n"), r)
    r = h.ttt("-q", "dialog", "hi", env=env)
    check("…and -q hides that notice", r == (0, MD, ""), r)
    r = h.ttt("dialog", "hi", "--as", "rich", env=env)
    check("no display, --as rich: the terminal is used and it is not an error",
          r[0] == 0 and r[1] == MD and not calls(zen), r)
    n = len(dev.requests)
    r = h.ttt("-q", "dialog", "hi", "--via", "zenity", env=env)
    check("no display, --via zenity: exit 3 with the cause, also under -q, and no request",
          r[0] == 3 and "display" in r[2] and r[1] == "" and not chats(dev, n), r)
    dev.stop()


def painter(h):
    """A unit that can paint, a vendor CLI that writes the picture, and every viewer as a stub."""
    dev = FakeDevice(running=[CHAT], installed=[CHAT, QIMG]).start()
    h.unit("unit-a", dev)
    vendor_painter(h)
    logs = {n: stub(h, n, body) for n, body in (
        ("chafa", "print('CHAFA-ART')"), ("jp2a", "print('JP2A-ART')"),
        ("img2sixel", "print('SIXEL-ART')"), ("xdg-open", "pass"))}
    env = dict(h.env(), PATH=h.bin + os.pathsep + "/usr/bin:/bin")
    return dev, env, logs, os.path.join(h.root, "apple.png")


def image():
    print("== image: --via shows the picture, --open opens it, --out - writes it to stdout ==")
    h = Home()
    dev, env, logs, out = painter(h)
    art = ["-C", "unit-a", "image", "a red apple", "--out", out]

    def used(opener=False):
        if opener:
            calls(logs["xdg-open"], wait=3)
        got = {n: [c["argv"] for c in calls(log)] for n, log in logs.items() if calls(log)}
        for log in logs.values():
            forget(log)
        return got

    r = h.ttt(*art, env=env)
    check("no new flag, in a pipe: as before, the path on stdout and no viewer",
          r[0] == 0 and r[1] == out + "\n" and os.path.isfile(out) and used() == {}, r)
    rc, term, piped = on_tty(h, art, env)
    check("no new flag, on a terminal: chafa shows the picture, and the path is printed",
          rc == 0 and "CHAFA-ART" in term and out in term and used() == {"chafa": [[out]]},
          (rc, term))
    rc, term, piped = on_tty(h, art + ["--via", "file"], env)
    check("--via file, on a terminal: the path and no picture",
          rc == 0 and out in term and "CHAFA-ART" not in term and used() == {}, (rc, term))
    for via, want, mark in (("chafa", {"chafa": [[out]]}, "CHAFA-ART"),
                            ("jp2a", {"jp2a": [["--colors", out]]}, "JP2A-ART"),
                            ("sixel", {"chafa": [["-f", "sixels", out]]}, "CHAFA-ART")):
        r = h.ttt(*art, "--via", via, env=env)
        check("--via %s: the viewer draws on stderr; stdout is the path alone" % via,
              r[0] == 0 and r[1] == out + "\n" and mark in r[2] and used() == want, r)
    r = h.ttt(*art, "--via=open", env=env)
    check("--via open: the opener gets the file", r[0] == 0 and r[1] == out + "\n"
          and used(True) == {"xdg-open": [[out]]}, r)
    r = h.ttt(*art, "--open", env=env)
    check("--open, in a pipe: the opener gets the file, and no viewer runs",
          r[0] == 0 and used(True) == {"xdg-open": [[out]]}, r)
    rc, term, piped = on_tty(h, art + ["--open"], env)
    check("--open, on a terminal: the opener shows the picture, so chafa does not draw it too",
          rc == 0 and "CHAFA-ART" not in term and used(True) == {"xdg-open": [[out]]}, (rc, term))
    pics = os.path.join(h.root, "Pictures")
    os.mkdir(pics)
    r = h.ttt("-C", "unit-a", "image", "a red apple", "--out", pics, env=env)
    made = r[1].strip()
    check("--out FOLDER: the picture goes into that folder under a name that ttt gives it",
          r[0] == 0 and os.path.dirname(made) == pics and re.fullmatch(r"ttt-image-\d{6}\.png", os.path.basename(made))
          and os.path.isfile(made) and not [f for f in os.listdir(h.root) if f.startswith("ttt-image-")], r)
    used()
    r = h.ttt("-C", "unit-a", "image", "a red apple", "--tmp", "--via", "open", env=env)
    made = r[1].strip()
    check("--tmp: the picture is a temporary file only, its path is printed, and the folder you are in gets nothing",
          r[0] == 0 and made.startswith(tempfile.gettempdir() + os.sep) and os.path.isfile(made)
          and used(True) == {"xdg-open": [[made]]}
          and not [f for f in os.listdir(h.root) if f.startswith("ttt-image-")], r)
    n = len(dev.requests)
    r = h.ttt("-C", "unit-a", "image", "a red apple", "--tmp", "--out", out, env=env)
    check("--tmp with --out is refused before the device is asked",
          r[0] == 2 and "--tmp" in r[2] and len(dev.requests) == n, r)
    # Small faults from the review of these flags.
    tmp = os.path.join(h.root, "tmp")
    os.mkdir(tmp)
    r = h.ttt("-C", "unit-a", "image", "a red apple", "--tmp", "--via", "bogus", env=dict(env, TMPDIR=tmp))
    check("--tmp and a usage error: no empty temporary file is left", r[0] == 2 and os.listdir(tmp) == [],
          (r, os.listdir(tmp)))
    n = len(dev.requests)
    for where in (os.path.join(h.root, "nodir", "x.png"), os.path.join(h.root, "nodir") + os.sep):
        r = h.ttt("-C", "unit-a", "image", "a red apple", "--out", where, env=env)
        check("--out in a folder that is not there (%s): refused before the device is asked, with the folder named"
              % ("a file" if where.endswith(".png") else "a folder"),
              r[0] == 2 and "nodir" in r[2] and "Traceback" not in r[2] and len(dev.requests) == n, r)
    locked = os.path.join(h.root, "locked")
    os.mkdir(locked, 0o500)
    r = h.ttt("-C", "unit-a", "image", "a red apple", "--out", locked, env=env)
    os.chmod(locked, 0o700)
    check("--out to a folder that you cannot write: refused before the device is asked",
          (r[0] == 2 and "locked" in r[2] and len(dev.requests) == n) or os.getuid() == 0, r)
    clock = os.path.join(h.bin, "date")           # a clock that stands still
    td.script(clock, "#!/bin/sh\necho 121212\n")
    made = [h.ttt("-C", "unit-a", "image", "a red apple", "--out", pics, env=env)[1].strip() for _ in range(2)]
    os.remove(clock)
    check("two pictures in the same second get two names: the first is not overwritten",
          len(set(made)) == 2 and all(os.path.isfile(m) for m in made), made)
    used()
    for flag in ("--size", "--steps", "--sprite", "--px"):
        r = h.ttt("-C", "unit-a", "image", "a red apple", flag, env=env)
        check("%s with no value: a usage error that names the flag" % flag, r[0] == 2 and flag in r[2], r)
    r = h.ttt(*art, "--open", "--via", "chafa", env=env)
    check("--open with --via chafa: both", r[0] == 0
          and used(True) == {"chafa": [[out]], "xdg-open": [[out]]}, r)

    p = subprocess.run([td.TTT, "-C", "unit-a", "image", "a red apple", "--out", "-"], env=env,
                       cwd=h.root, capture_output=True, timeout=60)
    left = [f for f in os.listdir(h.root) if f.startswith("ttt-image")]
    check("--out -: stdout is the PNG and nothing else; no viewer, no file left in the folder",
          p.returncode == 0 and p.stdout == png(64, 64) and used() == {} and not left,
          (p.returncode, p.stdout[:40], p.stderr[-300:], left))

    def untouched(n):
        return not dev.requests[n:] and not os.path.exists(h.tiiny_log)

    if os.path.exists(h.tiiny_log):
        os.remove(h.tiiny_log)
    n = len(dev.requests)
    rc, term, piped = on_tty(h, ["-C", "unit-a", "image", "a red apple", "--out", "-"], env)
    check("--out - with stdout on a terminal: exit 2, and the device is not asked",
          rc == 2 and "PNG" not in term and "terminal" in term and untouched(n), (rc, term))
    r = h.ttt(*art, "--via", "open", env=dict(env, TTT_OPENER="my-opener"))
    check("a named viewer that is not there: exit 3, names it, and the device is not asked",
          r[0] == 3 and "my-opener" in r[2] and untouched(n), r)
    r = h.ttt(*art, "--via", "window", env=env)
    check("--via window: exit 2, and the message lists the five values",
          r[0] == 2 and all(w in r[2] for w in "chafa jp2a sixel open file".split())
          and untouched(n), r)
    r = h.ttt(*art, "--as", "rich", env=env)
    check("--as on image: exit 2, says a picture takes --via", r[0] == 2 and "takes --via" in r[2]
          and untouched(n), r)
    r = h.ttt(*art, "--via", "chafa", "--out", "-", env=env)
    check("--via with --out -: exit 2, the two do not go together",
          r[0] == 2 and "--out -" in r[2] and untouched(n), r)

    stub(h, "chafa", "sys.exit(1)")
    r = h.ttt(*art, "--via", "chafa", env=env)
    check("the viewer fails after the picture is written: exit 0, a warning, and the path",
          r[0] == 0 and r[1] == out + "\n" and "chafa" in r[2] and os.path.isfile(out), r)
    r = h.ttt("-q", *art, "--via", "chafa", env=env)
    check("…and -q keeps that warning", r[0] == 0 and "chafa" in r[2], r)
    dev.stop()


def words():
    print("== help and completion know the new flags ==")
    h = Home()
    env = h.env(COLUMNS="200")
    r = h.ttt("dialog", "--help", env=env)
    check("dialog --help: --as and --via with their values, and zenity is no longer needed",
          r[0] == 0 and "--as plain|rich" in r[1] and "--via zenity|terminal|browser|tk" in r[1]
          and "Needs zenity" not in r[1] and "python3-tk" in r[1], r)
    r = h.ttt("prompt", "--help", env=env)
    check("prompt --help: --dialog no longer says it needs zenity",
          r[0] == 0 and "needs zenity" not in r[1] and "ttt dialog" in r[1], r)
    r = h.ttt("image", "--help", env=env)
    check("image --help: --via with its values, --open, and - for --out",
          r[0] == 0 and "--via chafa|jp2a|sixel|open|file" in r[1] and "--open" in r[1]
          and "stdout" in r[1], r)

    def comp(*w):
        return h.ttt("__complete", *w, env=env)[1].split("\n")[:-1]

    check("Tab after dialog --via: its four places",
          comp("dialog", "--via", "") == ["zenity", "terminal", "browser", "tk"], comp("dialog", "--via", ""))
    check("Tab after image --via: its five viewers",
          comp("image", "x", "--via", "") == ["chafa", "jp2a", "sixel", "open", "file"],
          comp("image", "x", "--via", ""))
    check("Tab after --as: plain and rich", comp("dialog", "--as", "") == ["plain", "rich"],
          comp("dialog", "--as", ""))
    check("Tab offers the new flags", {"--as", "--via"} <= set(comp("dialog", "--"))
          and {"--via", "--open"} <= set(comp("image", "--")), (comp("dialog", "--"), comp("image", "--")))
    manual = open(os.path.join(os.path.dirname(os.path.dirname(td.TTT)), "docs", "manual.md")).read()
    check("the manual has a section for each", "### Dialog: how the answer is shown" in manual
          and "### Image: see the picture" in manual and "TTT_OPENER" in manual, "manual")


HOSTILE = (
    '<h2 id="x" class="c">Title</h2><p>keep <strong>this</strong> and <code class="language-sh">ls</code></p>'
    '<a href="javascript:alert(1)">js</a> <a href="https://example.invalid/a?b=1&amp;c=2">ok</a>'
    '<a href=" JaVaScRiPt:alert(2)">js2</a> <a href="data:text/html,x">data</a>'
    '<iframe src="https://evil.invalid/"></iframe><object data="x"></object><embed src="x">'
    '<meta http-equiv="refresh" content="0;url=https://evil.invalid/"><base href="https://evil.invalid/">'
    '<form action="https://evil.invalid/"><input name="q"><button>go</button></form>'
    '<svg onload="alert(3)"><script>alert(4)</script></svg><img src="https://evil.invalid/p.png" onerror="alert(5)">'
    '<style>body{background:url(https://evil.invalid/s)}</style><link rel="stylesheet" href="https://evil.invalid/c">'
    '<p style="background:url(https://evil.invalid/t)">styled</p><scr<script>ipt>alert(6)</script>'
    '<table><tr><td colspan="2">cell</td></tr></table><ul><li>item</li></ul><pre><code>a &lt; b</code></pre>'
    '</body></html><script>alert(7)</script><p>tail</p>')


def hostile():
    print("== a converter's HTML reaches the page through an allowlist ==")
    h = Home()
    stub(h, "duckeye", "sys.stdout.write(%r)" % HOSTILE)
    r = show(h, bare(h), "html", text="x")
    page = open(r[1].strip()).read() if r[0] == 0 else ""
    body = page.split("<body>", 1)[-1].lower()
    for what, bad in (("a script, in any spelling",      # alert(6) is the text of a broken tag: shown, escaped
                       ("<script", "alert(1", "alert(2", "alert(3", "alert(4", "alert(5", "alert(7")),
                      ("a javascript: or data: link", ("javascript:", "data:text")),
                      ("a frame, object or embed", ("<iframe", "<object", "<embed")),
                      ("a meta, base or link tag", ("<meta", "<base", "<link")),
                      ("a form or its fields", ("<form", "<input", "<button")),
                      ("svg, or a picture from another host", ("<svg", "<img", "evil.invalid/p")),
                      ("a style tag or a style attribute", ("<style", "style=", "url(")),
                      ("an on-event attribute", ("onload", "onerror", "onclick"))):
        check("the page body has no %s" % what, page and not any(b in body for b in bad),
              [b for b in bad if b in body])
    check("the text of a broken tag is shown as text", "ipt&gt;alert(6)" in body, body[-500:])
    check("no address of the other host is left anywhere in the body", page and "evil.invalid" not in body,
          body[-400:])
    check("what a document needs stays: headings, emphasis, code, lists, tables, a web link",
          all(k in body for k in ("<h2", "<strong>this</strong>", "<code", "<li>item</li>",
                                  "<td", "cell", "a &lt; b", "tail",
                                  'href="https://example.invalid/a?b=1&amp;c=2"')), body[-600:])
    check("the body closes once, after the answer: a stray </body> in it does not end the page",
          page.lower().count("</body>") == 1 and page.lower().rstrip().endswith("</body></html>")
          and body.index("tail") < body.index("</body>"), page[-200:])
    head = page.split("<body>", 1)[0]
    check("the page's policy also forbids form targets and a base address",
          "form-action 'none'" in head and "base-uri 'none'" in head and "default-src 'none'" in head,
          head[:400])


def fake_rich(h, how):
    """A `rich` on PYTHONPATH that breaks: "print" raises in Console.print, "import" exits."""
    d = os.path.join(h.root, "fake-" + how, "rich")
    os.makedirs(d)
    open(os.path.join(d, "__init__.py"), "w").write("raise SystemExit(7)\n" if how == "import" else "")
    open(os.path.join(d, "markdown.py"), "w").write("class Markdown:\n    def __init__(self, t): pass\n")
    open(os.path.join(d, "console.py"), "w").write(
        "class Console:\n    def __init__(self, **k): pass\n"
        "    def print(self, *a): raise RuntimeError('rich is broken')\n")
    return os.path.dirname(d)


def survive():
    print("== a person always gets the answer: a layout engine that breaks costs the layout only ==")
    h = Home()
    env = bare(h)
    env["PYTHONPATH"] = fake_rich(h, "print") + os.pathsep + env["PYTHONPATH"]
    r = show(h, env, "layout")
    check("the rich module raises: the text as written, one notice, exit 0",
          r[0] == 0 and r[1] == MD and "Traceback" not in r[2]
          and len(r[2].strip().split("\n")) == 1 and r[2].strip(), r)

    for how in ("print", "import"):
        h = Home()
        zen = stub(h, "zenity", "pass")
        dev, env = unit(h)
        env["PYTHONPATH"] = fake_rich(h, how) + os.pathsep + env["PYTHONPATH"]
        r = h.ttt("dialog", "hi", "--as", "rich", env=env)
        c = calls(zen)
        check("rich breaks (%s), zenity: the window shows the answer as written, exit 0" % how,
              r[0] == 0 and r[1] == MD and len(c) == 1 and c[0]["stdin"].strip() == MD.strip()
              and "Traceback" not in r[2], (r, c))
        r = h.ttt("dialog", "hi", "--as", "rich", "--via", "terminal", env=env)
        check("rich breaks (%s), terminal in a pipe: the answer, exit 0" % how,
              r[0] == 0 and r[1] == MD and "Traceback" not in r[2], r)
        rc, term, piped = on_tty(h, ["dialog", "hi", "--as", "rich", "--via", "terminal"], env)
        check("rich breaks (%s), on a terminal: the answer is on the screen, exit 0" % how,
              rc == 0 and "**two**" in term and "Traceback" not in term, (rc, term))
        dev.stop()

    h = Home()
    prose = ("Put metadata in the <head> element, and a <title> in it.\n\nSecond paragraph, "
             "with a <select> and an <svg> named.\n\n![a chart](https://example.invalid/c.png)\n\nLast line.\n")
    r = show(h, bare(h, TTT_VERBOSE="1"), "html", text=prose)
    page = open(r[1].strip()).read() if r[0] == 0 else ""
    body = page.split("<body>", 1)[-1]
    check("an answer that names HTML tags in prose is shown to its last line",
          "Second paragraph" in body and "Last line." in body and "Put metadata" in body, (r, body[-400:]))
    check("…and a picture leaves its description behind", "a chart" in body and "<img" not in body,
          body[-400:])
    stub(h, "duckeye", "sys.stdout.write('<p>before</p><script>never closed <p>the rest of the answer</p>')")
    r = show(h, bare(h, TTT_VERBOSE="1"), "html", text="the whole answer, as written\n")
    page = open(r[1].strip()).read() if r[0] == 0 else ""
    check("a script tag that never closes: the page falls back to the text as written",
          "engine=pre" in r[2] and "the whole answer, as written" in page and "<script" not in page,
          (r, page[-300:]))

    h = Home()
    slow = stub(h, "xdg-open", "import time; time.sleep(6)")
    dev, env = unit(h)
    began = time.time()
    r = h.ttt("dialog", "hi", "--via", "browser", env=env)
    took = time.time() - began
    check("--via browser does not wait for the opener to end",
          r[0] == 0 and took < 4 and len(calls(slow, wait=3)) == 1, (r, took))
    dev.stop()
    h = Home()
    dev, env, logs, out = painter(h)
    slow = stub(h, "xdg-open", "import time; time.sleep(6)")
    began = time.time()
    r = h.ttt("-C", "unit-a", "image", "a red apple", "--out", out, "--open", env=env)
    took = time.time() - began
    check("image --open does not wait for the opener to end, and does not stop it",
          r[0] == 0 and took < 4 and calls(slow, wait=3) and "could not" not in r[2], (r, took))
    dev.stop()


def without(h, *names):
    """A PATH with the stubs and every system program but `names` (a folder of links)."""
    d = os.path.join(h.root, "sysbin")
    os.makedirs(d)
    for name in os.listdir("/usr/bin"):
        if name not in names:
            os.symlink(os.path.join("/usr/bin", name), os.path.join(d, name))
    return h.bin + os.pathsep + d


def fake_tk(h):
    """A `tkinter` on PYTHONPATH that records each window's text and returns at once."""
    d = os.path.join(h.root, "fake-tk", "tkinter")
    os.makedirs(d)
    log = os.path.join(h.root, "tk.calls")
    open(os.path.join(d, "__init__.py"), "w").write(
        "import unittest.mock as _m\n"
        "Tk = _m.MagicMock()\nLabel = _m.MagicMock()\nEntry = _m.MagicMock()\n")
    open(os.path.join(d, "scrolledtext.py"), "w").write(
        "import unittest.mock as _m\n"
        "class ScrolledText:\n"
        "    def __init__(self, *a, **k): pass\n"
        "    def configure(self, **k): pass\n"
        "    def pack(self, **k): pass\n"
        "    def insert(self, where, text):\n"
        "        open(%r, 'a').write(text)\n" % log)
    return os.path.dirname(d), log


def no_tk(h, how="raise ImportError('no tkinter here')"):
    """A `tkinter` on PYTHONPATH that is absent (the default) or breaks as `how` says."""
    d = os.path.join(h.root, "tk-%d" % len(how), "tkinter")
    os.makedirs(d)
    open(os.path.join(d, "__init__.py"), "w").write(how + "\n")
    return os.path.dirname(d)


def chain():
    print("== with no --via, the dialog takes the first place that works: zenity, tkinter, terminal ==")
    h = Home()
    dev, env = unit(h)
    env["PATH"] = without(h, "zenity")
    tkpath, tklog = fake_tk(h)
    env["PYTHONPATH"] = no_tk(h) + os.pathsep + env["PYTHONPATH"]
    r = h.ttt("dialog", "hi", env=env)
    check("a display, no zenity, no tkinter: the terminal, exit 0, one notice",
          r[0] == 0 and r[1] == MD and "using text" in r[2], r)
    env["PYTHONPATH"] = tkpath + os.pathsep + env["PYTHONPATH"]
    r = h.ttt("dialog", "hi", env=env)
    shown = open(tklog).read() if os.path.exists(tklog) else ""
    check("a display, no zenity, tkinter: a tkinter window shows the answer, and no notice",
          r[0] == 0 and r[1] == MD and shown.strip() == MD.strip() and "using text" not in r[2], (r, shown))
    env.pop("DISPLAY")
    forget(tklog)
    r = h.ttt("dialog", "hi", env=env)
    check("no display: the terminal, also with tkinter installed",
          r[0] == 0 and r[1] == MD and not os.path.exists(tklog) and "using text" in r[2], r)
    dev.stop()
    h = Home()
    zen = stub(h, "zenity", "pass")
    dev, env = unit(h)
    tkpath, tklog = fake_tk(h)
    env["PYTHONPATH"] = tkpath + os.pathsep + env["PYTHONPATH"]
    r = h.ttt("dialog", "hi", env=env)
    check("zenity and tkinter both here: zenity", r[0] == 0 and len(calls(zen)) == 1
          and not os.path.exists(tklog), r)
    dev.stop()


def minors():
    print("== small faults from the review: a flag with no value, a flag on the wrong command, leftovers ==")
    h = Home()
    stub(h, "zenity", "pass")
    dev, env = unit(h)
    n = len(dev.requests)
    for argv in (["dialog", "hi", "--via"], ["dialog", "hi", "--as"], ["dialog", "hi", "--via", ""],
                 ["dialog", "hi", "--via="], ["image", "x", "--via"]):
        r = h.ttt(*argv, env=env)
        flag = argv[2].rstrip("=")
        check("%s: a flag with no value is exit 2 and names the flag" % " ".join(argv),
              r[0] == 2 and flag in r[2] and "value" in r[2], r)
    for argv, word in ((["dialog", "hi", "--open"], "--open"), (["say", "hi", "--open"], "--open"),
                       (["ask", "x", "--via", "tk"], "--via"), (["say", "x", "--as", "rich"], "--as")):
        r = h.ttt(*argv, env=env)
        check("%s: the flag is for another command, exit 2" % " ".join(argv),
              r[0] == 2 and word in r[2] and ("ttt image" in r[2] or "ttt dialog" in r[2] or "prints text" in r[2]), r)
    check("none of these asked the device anything", not dev.requests[n:], dev.requests[n:])
    dev.stop()

    h = Home()
    dev = FakeDevice(running=[CHAT], installed=[CHAT, QIMG]).start()
    h.unit("unit-a", dev)
    vendor_painter(h, "fail")
    env = dict(h.env(), PATH=h.bin + os.pathsep + "/usr/bin:/bin")
    tmp = os.path.join(h.root, "tmp")
    os.makedirs(tmp)
    p = subprocess.run([td.TTT, "-C", "unit-a", "image", "a red apple", "--out", "-"],
                       env=dict(env, TMPDIR=tmp), capture_output=True)
    check("--out - when the device fails: no file is left behind",
          p.returncode != 0 and os.listdir(tmp) == [] and p.stdout == b""
          and b"HTTP 500" in p.stderr, (p.returncode, os.listdir(tmp), p.stderr[-200:]))
    p = subprocess.run([td.TTT, "-C", "unit-a", "image", "a red apple", "--tmp"],
                       env=dict(env, TMPDIR=tmp), capture_output=True)
    check("--tmp when the device fails: no empty temporary file is left behind",
          p.returncode != 0 and os.listdir(tmp) == [] and b"HTTP 500" in p.stderr,
          (p.returncode, os.listdir(tmp), p.stderr[-200:]))
    dev.stop()

    for flags, after in (((), [CHAT, QIMG]), (("-R",), [CHAT])):
        h = Home()
        dev, env, logs, out = painter(h)
        r = h.ttt(*flags, "-C", "unit-a", "image", "a red apple", "--out", out, "--via", "file", env=env)
        check("image %s, nothing unloaded to fit the model: afterwards %s is loaded"
              % (" ".join(flags) or "(no -R)", " and ".join(m.split("/")[-1] for m in after)),
              r[0] == 0 and sorted(dev.running) == sorted(after), (dev.running, r))
        if flags:
            check("…and -R says that it unloaded the model", "unloaded " + QIMG in r[2], r)
        dev.stop()
    h = Home()
    dev = FakeDevice(running=[], installed=[CHAT, QIMG]).start()
    h.unit("unit-a", dev)
    vendor_painter(h)
    env = dict(h.env(), PATH=h.bin + os.pathsep + "/usr/bin:/bin")
    r = h.ttt("-R", "-C", "unit-a", "image", "x", "--out", os.path.join(h.root, "a.png"),
              "--via", "file", env=env)
    check("image -R on a unit with nothing loaded: nothing is loaded afterwards",
          r[0] == 0 and dev.running == [], (dev.running, r))
    dev.stop()


ENV_STUB = ("import os\n"
            "open(%r, 'w').write(json.dumps(dict(os.environ)))")


def lead():
    print("== from the lead review of PR 31: the key, a finished picture, exit codes ==")
    h = Home()
    dev, env, logs, out = painter(h)
    seen = {}
    for name in ("chafa", "xdg-open"):
        seen[name] = os.path.join(h.root, name + ".env")
        stub(h, name, ENV_STUB % seen[name])
    r = h.ttt("-C", "unit-a", "image", "x", "--out", out, "--via", "chafa", "--open", env=env)
    for name, path in seen.items():
        until = time.time() + 3
        while not os.path.exists(path) and time.time() < until:
            time.sleep(0.05)
        got = json.load(open(path)) if os.path.exists(path) else None
        check("%s does not get the device key or where it came from" % name,
              r[0] == 0 and got is not None and "TIINY_AUTH_KEY" not in got and "TTT_KEY_SOURCE" not in got
              and dev.key not in json.dumps(got), (r[0], sorted(k for k in (got or {}) if "TIINY" in k or "TTT" in k)))
    dev.stop()

    for name, flags, errors in (("-R and the unload fails", ("-R",), {"/stop": ""}),
                                ("the device cannot list its models afterwards", (), {"/models/running": "/stop"})):
        h = Home()
        dev = FakeDevice(running=[CHAT], installed=[CHAT, QIMG], errors=errors).start()
        h.unit("unit-a", dev)
        vendor_painter(h)
        tmp = os.path.join(h.root, "tmp")
        os.makedirs(tmp)
        env = dict(h.env(), PATH=h.bin + os.pathsep + "/usr/bin:/bin", TMPDIR=tmp)
        p = subprocess.run([td.TTT, *flags, "-C", "unit-a", "image", "x", "--out", "-"], env=env,
                           capture_output=True)
        if flags:
            check("image --out -, %s: the picture still reaches stdout, and no file is left" % name,
                  p.stdout == png(64, 64) and os.listdir(tmp) == [] and p.returncode == 0
                  and b"ttt -C unit-a unload " in p.stderr and b"Traceback" not in p.stderr, (p.returncode, len(p.stdout), os.listdir(tmp), p.stderr[-300:]))
            check("…and the message names no file that is gone", b"ttt-image-" not in p.stderr, p.stderr[-300:])
        dev.stop()

    h = Home()
    dev = FakeDevice(running=[], errors={"/models/running": "/v1/embeddings"}).start()
    r = h.ttt("embed", "hi", env=h.legacy(dev))
    check("no -R, nothing loaded before, the model list fails after a good job: exit 0, as before",
          r[0] == 0 and r[1].strip(), (r[0], r[1][:60], r[2][-300:]))
    dev.stop()

    h = Home()
    r = h.ttt("status", "--open", env=h.env())
    check("ttt status --open: the vendor CLI still gets the flag", "--open" in h.vendor_argv(), (r, h.vendor_argv()))
    r = h.ttt("models", "--via", "x", env=h.env())
    check("ttt models --via x: the vendor CLI still gets both words",
          {"--via", "x"} <= set(h.vendor_argv()), (r, h.vendor_argv()))
    r = h.ttt("top", "--as", "x", env=h.env())
    check("ttt top --as x: the vendor CLI still gets both words", {"--as", "x"} <= set(h.vendor_argv()), (r, h.vendor_argv()))


def lead2():
    print("== the minors from the lead review of PR 31 ==")
    h = Home()
    dev = FakeDevice(running=[], errors={"/stop": ""}).start()
    r = h.ttt("-R", "embed", "hi", env=h.legacy(dev))
    check("-R and the unload fails after a good job: exit 0, the result, and the command to unload",
          r[0] == 0 and r[1].strip() and "ttt unload " + EMB in r[2] and "Traceback" not in r[2],
          (r[0], r[1][:40], r[2][-300:]))
    dev.stop()

    h = Home()
    opened = stub(h, "xdg-open", "pass")
    dev, env = unit(h)
    run = os.path.join(h.root, "run")
    os.makedirs(run)
    open(os.path.join(run, "ttt"), "w").write("in the way")
    env = dict(env, XDG_RUNTIME_DIR=run, TMPDIR=h.root)
    r = h.ttt("dialog", "hi", "--via", "browser", env=env)
    c = calls(opened, wait=3)
    check("the page's folder cannot be made: another folder is used, and the page opens",
          r[0] == 0 and r[1] == MD and "Traceback" not in r[2] and len(c) == 1
          and os.path.isfile(c[0]["argv"][0]), (r, c))
    forget(opened)
    stub(h, "duckeye", "sys.stdout.buffer.write(b'\\xff\\xfe<p>x</p>')")
    r = h.ttt("dialog", "hi", "--via", "browser", "--as", "rich", env=dict(env, XDG_RUNTIME_DIR=h.root))
    c = calls(opened, wait=3)
    check("duckeye prints bytes that are not text: no traceback, and a page still opens",
          r[0] == 0 and "Traceback" not in r[2] and len(c) == 1 and os.path.isfile(c[0]["argv"][0]), (r, c))
    dev.stop()

    h = Home()
    dev, env = unit(h)
    env["PATH"] = without(h, "zenity")
    broken = no_tk(h, "class TclError(Exception): pass\ndef Tk(*a, **k): raise TclError('no display')")
    env["PYTHONPATH"] = broken + os.pathsep + env["PYTHONPATH"]
    r = h.ttt("dialog", "hi", env=env)
    check("no --via, and tkinter is installed but cannot open a window: the terminal, exit 0",
          r[0] == 0 and r[1] == MD and "using text" in r[2] and "tkinter could not" not in r[2], r)
    r = h.ttt("dialog", "hi", "--via", "tk", env=env)
    check("--via tk with a tkinter that cannot open a window: exit 3", r[0] == 3 and "tk" in r[2], r)
    dev.stop()

    h = Home()
    dev, env, logs, out = painter(h)
    p = subprocess.run([td.TTT, "-C", "unit-a", "image", "x", "--out", "-x.png", "--via", "chafa", "--open"],
                       env=env, cwd=h.root, capture_output=True, text=True)
    seen = [c["argv"][-1] for n in ("chafa", "xdg-open") for c in calls(logs[n], wait=3)]
    check("--out -x.png: the viewer and the opener get a name that is no option",
          p.returncode == 0 and len(seen) == 2 and not any(a.startswith("-") for a in seen), (p, seen))
    dev.stop()

    h = Home()
    run = os.path.join(h.root, "run")
    os.makedirs(os.path.join(run, "ttt"))
    old = os.path.join(run, "ttt", "answer-old.html")
    keep = os.path.join(run, "ttt", "notes.txt")
    for path in (old, keep):
        open(path, "w").write("x")
        os.utime(path, (time.time() - 3 * 86400,) * 2)
    r = show(h, bare(h, XDG_RUNTIME_DIR=run), "html")
    check("a page from days ago is removed when a new one is made; other files stay",
          r[0] == 0 and os.path.isfile(r[1].strip()) and not os.path.exists(old) and os.path.exists(keep),
          (r, os.listdir(os.path.join(run, "ttt"))))
    tmp = os.path.join(h.root, "tmp")
    os.makedirs(tmp)
    env = {k: v for k, v in bare(h, TMPDIR=tmp).items() if k != "XDG_RUNTIME_DIR"}
    pages = [show(h, env, "html")[1].strip() for _ in (1, 2)]
    check("with no XDG_RUNTIME_DIR: one folder for every page, only its owner can read it",
          all(pages) and os.path.dirname(pages[0]) == os.path.dirname(pages[1]) and len(os.listdir(tmp)) == 1
          and stat.S_IMODE(os.stat(os.path.dirname(pages[0])).st_mode) == 0o700, (pages, os.listdir(tmp)))

    h = Home()
    dev, env, logs, out = painter(h)
    vendor = os.path.join(h.bin, "tiiny")
    text = open(vendor).read()
    open(vendor, "w").write(text.replace("cp ", "sleep 8; cp ", 1))
    tmp = os.path.join(h.root, "tmp")
    os.makedirs(tmp)
    p = subprocess.Popen([td.TTT, "-C", "unit-a", "image", "x", "--out", "-"], env=dict(env, TMPDIR=tmp),
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    until = time.time() + 10
    while not os.path.exists(h.tiiny_log) and time.time() < until:
        time.sleep(0.1)
    def ours():
        return [f for f in os.listdir(tmp) if f.startswith("ttt-image")]

    made = ours()
    os.killpg(p.pid, signal.SIGTERM)
    p.communicate(timeout=20)
    check("image --out - stopped by SIGTERM during the render: its file is removed",
          made and ours() == [] and p.returncode != 0, (made, ours(), p.returncode))
    for flag in ("--tmp", "--out -"):
        os.remove(h.tiiny_log)
        p = subprocess.Popen([td.TTT, "-C", "unit-a", "image", "x", *flag.split()], env=dict(env, TMPDIR=tmp),
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        until = time.time() + 10
        while not os.path.exists(h.tiiny_log) and time.time() < until:
            time.sleep(0.1)
        made = ours()
        os.killpg(p.pid, signal.SIGHUP)
        p.communicate(timeout=20)
        check("image %s stopped by SIGHUP during the render: no file is left" % flag,
              made and ours() == [] and p.returncode != 0, (made, ours(), p.returncode))
    dev.stop()

    h = Home()
    dev, env = unit(h)
    env["PATH"] = without(h, "zenity")
    hangs = no_tk(h, "import time\ndef Tk(*a, **k): time.sleep(60)")
    env["PYTHONPATH"] = hangs + os.pathsep + env["PYTHONPATH"]
    began = time.time()
    r = h.ttt("dialog", "hi", env=env)
    took = time.time() - began
    check("no --via, and the display hangs when tkinter opens a window: the terminal, within 30 s",
          r[0] == 0 and r[1] == MD and "using text" in r[2] and took < 30, (r, took))
    check("…and the shell adds no line of its own about the stopped check", "Alarm clock" not in r[2], r[2])
    began = time.time()
    r = h.ttt("dialog", "hi", "--via", "tk", env=env)
    took = time.time() - began
    check("--via tk with a display that hangs: exit 3, within 30 s, and no line from the shell",
          r[0] == 3 and took < 30 and "Alarm clock" not in r[2], (r, took))
    dev.stop()

    h = Home()
    got = h.ttt("__complete", "prompt", "--dialog", "--via", "", env=h.env())[1].split("\n")[:-1]
    check("Tab after prompt --dialog --via: the four places", got == ["zenity", "terminal", "browser", "tk"], got)


GROUPS = {g.__name__: g for g in (layout, html, hostile, dialog, image, words, survive, chain, minors, lead, lead2)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, skipped))
    sys.exit(1 if td.failed else 0)
