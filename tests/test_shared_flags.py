#!/usr/bin/env python3
"""The shared flags of plan C: lookup by name, `-T` by name, agents.

    python3 tests/test_shared_flags.py [group …]

Hermetic: a throwaway home, a fake device, and a copy of the helper where a
test needs its own `share/` folder beside `bin/`.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from test_device import Home, check  # noqa: E402

BIN = os.path.join(os.path.dirname(HERE), "bin")


def put(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    return path


class Names:
    """A copy of bin/tiiny-names.py with its own share/ folder, a config
    directory, and a work folder to stand in."""

    def __init__(self):
        self.h = Home()
        r = self.h.root
        self.bin, self.cfg, self.cwd = (os.path.join(r, d) for d in ("copy/bin", "xdg", "work"))
        for d in (self.bin, self.cfg, self.cwd):
            os.makedirs(d)
        self.script = os.path.join(self.bin, "tiiny-names.py")
        if os.path.exists(os.path.join(BIN, "tiiny-names.py")):
            shutil.copy(os.path.join(BIN, "tiiny-names.py"), self.script)
        self.shipped = os.path.join(r, "copy/share/agents")

    def config(self, rel, text="x"):
        return put(os.path.join(self.cfg, "ttt", rel), text)

    def here(self, rel, text="x"):
        return put(os.path.join(self.cwd, rel), text)

    def find(self, kind, value):
        env = {"PATH": "/usr/bin:/bin", "HOME": self.h.root, "XDG_CONFIG_HOME": self.cfg}
        p = subprocess.run([sys.executable, "-I", self.script, "find", kind, value], cwd=self.cwd,
                           env=env, capture_output=True, text=True, timeout=30)
        return p.returncode, p.stdout.strip(), p.stderr


def same(a, b):
    return bool(a) and os.path.realpath(a) == os.path.realpath(b)


def refused(r):
    """Exit 2 with a message of ttt's own: not Python's, when the script is missing."""
    return r[0] == 2 and not r[1] and r[2].startswith("ttt: ") and "Traceback" not in r[2]


def find():
    print("== tiiny-names.py find: a path, or a name in the config directory ==")
    n = Names()
    t = n.here("t/pantry.md")
    r = n.find("templates", "./t/pantry.md")
    check("a path with a slash is that file", r[0] == 0 and same(r[1], t), r)
    here = n.here("pantry.md")
    r = n.find("templates", "./pantry.md")
    check("./NAME is the file in the current folder", r[0] == 0 and same(r[1], here), r)
    r = n.find("templates", "pantry.md")
    check("a bare file name is not read from the current folder: exit 2, and the message gives ./pantry.md",
          r[0] == 2 and not r[1] and ".md" in r[2] and "./pantry.md" in r[2] and "Traceback" not in r[2], r)

    n = Names()
    c = n.config("templates/pantry.md")
    r = n.find("templates", "pantry")
    check("a name is KIND/NAME.EXT in the config directory", r[0] == 0 and same(r[1], c), r)
    n.here("pantry")
    r = n.find("templates", "pantry")
    check("a file of that name in the current folder never wins over the config file",
          r[0] == 0 and same(r[1], c), r)

    n = Names()
    shipped = put(os.path.join(n.shipped, "code.md"))
    n.here("code")
    n.here("echo")
    r = n.find("agents", "code")
    check("agents: a file named `code` in the current folder does not hide the shipped agent",
          r[0] == 0 and same(r[1], shipped), r)
    r = n.find("mcp", "echo")
    check("mcp: a file named `echo` in the current folder is not read; the message gives the config path and ./echo",
          r[0] == 2 and not r[1] and os.path.join(n.cfg, "ttt/mcp/echo.json") in r[2] and "./echo" in r[2], r)
    r = n.find("mcp", "nope")
    check("not found: exit 2, and the message names the config path",
          r[0] == 2 and os.path.join(n.cfg, "ttt/mcp/nope.json") in r[2] and "Traceback" not in r[2], r)
    r = n.find("agents", "librarian.md")
    check("a name with its extension: exit 2, and the message says a name has no .md",
          r[0] == 2 and "without" in r[2] and ".md" in r[2], r)
    r = n.find("agents", "nope")
    check("agents, not found: the message names the config place and the shipped place",
          r[0] == 2 and os.path.join(n.cfg, "ttt/agents/nope.md") in r[2] and "share/agents/nope.md" in r[2], r)
    mine = n.config("agents/code.md")
    r = n.find("agents", "code")
    check("agents: the person's own file comes before the shipped one", r[0] == 0 and same(r[1], mine), r)

    n = Names()
    for bad in ("a b", ".hidden", "", "-x y"):
        r = n.find("mcp", bad)
        check("a bad name %r: exit 2, no traceback" % bad,
              refused(r), r)
    os.makedirs(os.path.join(n.cwd, "t"))
    r = n.find("templates", "./t/")
    check("a path that is a folder: exit 2", refused(r), r)
    r = n.find("templates", "./no/such.md")
    check("a path that does not exist: exit 2", refused(r), r)
    r = n.find("skills", "x")
    check("an unknown kind: exit 2, no traceback", refused(r), r)


GROUPS = {g.__name__: g for g in (find,)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, 0))
    sys.exit(1 if td.failed else 0)
