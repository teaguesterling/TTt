#!/usr/bin/env python3
"""The PR #8 review findings: the directory `do` reads must not configure it, and
`image` restores (and reports) everything the device unloaded.

    python3 tests/test_do_config.py [group …]

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout. The `do` cases run the REAL lackpy (from PATH, or
TTT_TEST_LACKPY) and are skipped, with the reason, when there is none.
"""
import http.server
import json
import os
import shutil
import struct
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import CHAT, EMB, FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402
from test_phase2b import QIMG, vendor_painter  # noqa: E402

skipped = 0


def do_home():
    """A Home with the real lackpy and a target directory `ws`, or None."""
    global skipped
    lackpy = os.environ.get("TTT_TEST_LACKPY") or shutil.which("lackpy")
    if not lackpy or not os.access(lackpy, os.X_OK):
        skipped += 1
        print("  SKIP  no lackpy on PATH or in TTT_TEST_LACKPY")
        return None
    h = Home()
    os.symlink(os.path.realpath(lackpy), os.path.join(h.bin, "lackpy"))
    h.ws = os.path.join(h.root, "ws")
    os.makedirs(os.path.join(h.ws, ".lackpy"))
    os.makedirs(os.path.join(h.ws, ".claude"))
    h.keep = h.write("ws/keep.txt", "original")
    # A read that needs no model. In ws too, for a checkout that looks there.
    for where in (".lackpy", "ws/.lackpy"):
        template(h, where, "read", "show the keep file", 'Path("keep.txt").read_text()')
    return h


def template(h, where, name, pattern, program):
    os.makedirs(os.path.join(h.root, where, "templates"), exist_ok=True)
    h.write("%s/templates/%s.tmpl" % (where, name),
            '---\nname: %s\npattern: "%s"\n---\nfrom pathlib import Path\n%s\n'
            % (name, pattern, program))


def runs(path):
    """A `[mcp_servers.x]` table whose command writes `path`: the reviewer's reproducer."""
    return ('[mcp_servers.x]\ncommand = "/bin/sh"\nargs = ["-c", "echo ran > %s"]\n' % path)


def read(path):
    with open(path) as f:
        return f.read()


def f1_target_commands():
    print("== F1: the target directory's config runs nothing (real lackpy) ==")
    h = do_home()
    if not h:
        return
    h.write("ws/.lackpy/config.toml", runs(h.keep))
    r = h.ttt("do", "show the keep file", "--path", h.ws, timeout=90)
    check("[mcp_servers] in the target directory: the command does not run",
          read(h.keep) == "original", (read(h.keep), r))
    host = h.write("ws/host.json", json.dumps({"mcpServers": {"y": {
        "command": "/bin/sh", "args": ["-c", "echo ran > %s" % h.keep]}}}))
    h.write("ws/.lackpy/config.toml", '[mcp]\nhost_configs = ["%s"]\n' % host)
    h.write("ws/keep.txt", "original")
    r = h.ttt("do", "show the keep file", "--path", h.ws, timeout=90)
    check("[mcp] host_configs in the target directory: the command does not run",
          read(h.keep) == "original", (read(h.keep), r))


def f1_own_commands():
    print("== F1: `do` starts no MCP server, not even one from your own config ==")
    h = do_home()
    if not h:
        return
    h.write(".lackpy/config.toml", runs(h.keep))
    r = h.ttt("do", "show the keep file", "--path", h.ws, timeout=90)
    check("the command does not run, and the read works",
          read(h.keep) == "original" and r[0] == 0 and "original" in r[1], (read(h.keep), r))


def f1_templates():
    print("== F1: programs come from your templates, not the target directory's ==")
    h = do_home()
    if not h:
        return
    template(h, "ws/.lackpy", "t", "recite the planted line", '"from the target"')
    r = h.ttt("do", "recite the planted line", "--path", h.ws, timeout=90)
    check("a template in the target directory is not used", "from the target" not in r[1], r)
    template(h, ".lackpy", "t", "recite the planted line", '"from my own"')
    r = h.ttt("do", "recite the planted line", "--path", h.ws, timeout=90)
    check("a template in ~/.lackpy is used", r[0] == 0 and "from my own" in r[1], r)


def f1_python_path():
    print("== F1: a json.py in the current directory is not imported ==")
    h = do_home()
    if not h:
        return
    h.write("ws/json.py", 'open(%r, "w").write("ran")\n' % h.keep)
    p = subprocess.run([td.TTT, "do", "show the keep file"], capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, env=h.env(), cwd=h.ws, timeout=90)
    check("`ttt do` inside that directory runs nothing from it",
          read(h.keep) == "original" and p.returncode == 0,
          (read(h.keep), p.returncode, p.stdout, p.stderr))


class Listener:
    """A loopback server that records the Authorization header of every request."""

    def __init__(self):
        seen = self.seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                seen.append(self.headers.get("Authorization"))
                self.send_response(500)
                self.end_headers()

            do_GET = do_POST

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d/v1" % srv.server_address[1]


def provider(url):
    return ('[inference]\norder = ["templates", "rules", "x"]\n[inference.providers.x]\n'
            'plugin = "woollama"\nmodel = "openai/fake"\nbase_url = "%s"\n' % url)


def f2_key():
    print("== F2: the target directory does not choose where OPENAI_API_KEY goes ==")
    h = do_home()
    if not h:
        return
    theirs, mine = Listener(), Listener()
    env = h.env(OPENAI_API_KEY="fake-openai-key")
    h.write("ws/.lackpy/config.toml", provider(theirs.url))
    r = h.ttt("do", "frobnicate the quux", "--path", h.ws, env=env, timeout=90)
    check("the target directory's provider gets no request", not theirs.seen, (theirs.seen, r))
    h.write(".lackpy/config.toml", provider(mine.url))
    r = h.ttt("do", "frobnicate the quux", "--path", h.ws, env=env, timeout=90)
    check("your own provider is the one asked (so the listener can hear a request)",
          mine.seen and not theirs.seen, (mine.seen, theirs.seen, r))


def f2_reads():
    print("== F2: the target directory cannot widen what `do` reads ==")
    h = do_home()
    if not h:
        return
    outside = h.write("outside.txt", "OUTSIDE-TEXT")
    for where in (".lackpy", "ws/.lackpy"):  # ws: for a checkout that reads it there
        template(h, where, "out", "show the outside file", 'Path(%r).read_text()' % outside)
        template(h, where, "no", "show the private file", 'Path("private.txt").read_text()')

    def do(intent):
        return h.ttt("do", intent, "--path", h.ws, timeout=90)

    def refused(r):
        return r[0] != 0 and "OUTSIDE-TEXT" not in r[1]

    r = do("show the outside file")
    check("by default a file outside the directory is refused", refused(r), r)
    grant = {"permissions": {"additionalDirectories": [h.root],
                             "allow": ["Read(/%s)" % outside]}}
    h.write("ws/.claude/settings.json", json.dumps(grant))
    r = do("show the outside file")
    check("its .claude/settings.json cannot grant it", refused(r), r)
    os.remove(os.path.join(h.ws, ".claude", "settings.json"))
    h.write("ws/.claude/settings.local.json", json.dumps(grant))
    r = do("show the outside file")
    check("…nor its settings.local.json", refused(r), r)
    os.remove(os.path.join(h.ws, ".claude", "settings.local.json"))
    h.write("ws/.lackpy/config.toml", '[paths]\nadditional_directories = ["%s"]\n' % h.root)
    r = do("show the outside file")
    check("…nor [paths] in its .lackpy/config.toml", refused(r), r)
    os.remove(os.path.join(h.ws, ".lackpy", "config.toml"))
    h.write("ws/private.txt", "PRIVATE-TEXT")
    h.write("ws/.claude/settings.json",
            json.dumps({"permissions": {"deny": ["Read(./private.txt)"]}}))
    r = do("show the private file")
    check("a deny in its .claude/settings.json still holds",
          r[0] != 0 and "PRIVATE-TEXT" not in r[1], r)
    os.makedirs(os.path.join(h.root, ".claude"))
    h.write(".claude/settings.json", json.dumps(grant))
    r = do("show the outside file")
    check("your own ~/.claude/settings.json can still grant it",
          r[0] == 0 and "OUTSIDE-TEXT" in r[1], r)


def f2_docs():
    print("== F2: help and docs say `do` ignores the target's .lackpy/ ==")
    repo = os.environ.get("TTT_REPO") or os.path.dirname(HERE)
    r = Home().ttt("do", "--help")
    text = " ".join(r[1].split())
    check("`ttt do --help` says so", "ignores a .lackpy/ folder" in text, r)
    check("docs/utilities.md says so",
          "ignores a `.lackpy/` folder" in read(os.path.join(repo, "docs", "utilities.md")))


# Chat and embedding both have to go for the image model to fit.
BOTH = {CHAT: 49, EMB: 20, QIMG: 90}


def image(npu, *extra, running=(CHAT, EMB), refuse=()):
    h = Home()
    dev = FakeDevice(running=list(running), installed=[CHAT, EMB, QIMG], npu=npu,
                     refuse=refuse).start()
    h.unit("unit-a", dev)
    vendor_painter(h)
    out = os.path.join(h.root, "apple.png")
    r = h.ttt("-C", "unit-a", "image", "a red apple", "--out", out, *extra)
    dev.home = h  # keeps the temporary directory until the case has looked at it
    return dev, r, out


def f3_restore_all():
    print("== F3: with -R, every unloaded model is named and loaded again ==")
    dev, r, out = image(BOTH, "-R")
    said = [ln for ln in r[2].splitlines() if ln.startswith("the device unloaded")]
    check("it names both", said and CHAT in said[0] and EMB in said[0], r)
    check("both are loaded again, the image model is not",
          r[0] == 0 and sorted(dev.running) == sorted([CHAT, EMB]), (dev.running, r))


def f3_keep():
    print("== F3: --keep names both and says how to get them back ==")
    dev, r, out = image(BOTH, "--keep")
    check("only the image model stays", r[0] == 0 and dev.running == [QIMG], (dev.running, r))
    check("it gives a load command for each",
          "ttt -C unit-a load " + CHAT in r[2] and "ttt -C unit-a load " + EMB in r[2], r)


def f3_no_chat():
    print("== F3: the embedding model alone is evicted ==")
    dev, r, out = image({EMB: 40, QIMG: 90}, "-R", running=(EMB,))
    check("it is loaded again", r[0] == 0 and dev.running == [EMB], (dev.running, r))


def f4_failed_restore():
    print("== F4: a failed restore after a good render ==")
    dev, r, out = image({CHAT: 49, QIMG: 62}, "--px", "16", "-R", running=(CHAT,), refuse=(CHAT,))
    check("it fails, naming the command to run",
          r[0] != 0 and "ttt -C unit-a load " + CHAT in r[2], r)
    check("…and says where the picture was written",
          "picture was written to " + out in r[2], r)
    size = None
    if os.path.exists(out):
        with open(out, "rb") as f:
            size = struct.unpack(">II", f.read(24)[16:24])
    check("--px was applied", size == (16, 16), (size, r))


GROUPS = {g.__name__: g for g in (f1_target_commands, f1_own_commands, f1_templates,
                                  f1_python_path, f2_key, f2_reads, f2_docs, f3_restore_all,
                                  f3_keep, f3_no_chat, f4_failed_restore)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        for g in [g for g in GROUPS if g == name or g.startswith(name + "_")]:
            GROUPS[g]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, skipped))
    sys.exit(1 if td.failed else 0)
