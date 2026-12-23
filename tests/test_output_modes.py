#!/usr/bin/env python3
"""How ttt shows things: the layout of an answer, windows, pictures.

    python3 tests/test_output_modes.py [group …]

Hermetic like test_device.py, whose harness it borrows. Every viewer (duckeye,
zenity, xdg-open, chafa, jp2a, img2sixel) is a stub on PATH that records its call.
"""
import json
import os
import stat
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from test_device import Home, check  # noqa: E402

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


def calls(log):
    try:
        return [json.loads(line) for line in open(log)]
    except OSError:
        return []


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
          "script" not in page.lower() and "onclick" not in page.lower() and "evil()" not in page,
          page[-300:])
    h = Home()
    stub(h, "duckeye", "sys.exit(1)")
    r = show(h, bare(h, TTT_VERBOSE="1"), "html", text=evil, py=("-S",))
    check("duckeye fails: the page is still made, from the text",
          r[0] == 0 and "engine=pre" in r[2] and os.path.isfile(r[1].strip()), r)
    r1 = show(h, bare(h), "html", py=("-S",))
    r2 = show(h, bare(h), "html", py=("-S",))
    check("two answers are two files", r1[1].strip() != r2[1].strip() and r1[0] == r2[0] == 0, (r1, r2))


GROUPS = {g.__name__: g for g in (layout, html)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, skipped))
    sys.exit(1 if td.failed else 0)
