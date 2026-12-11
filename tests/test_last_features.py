#!/usr/bin/env python3
"""`ask --code` finds an interpreter with fastmcp; `load`/`unload` take short names.

    python3 tests/test_last_features.py [group …]

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import CHAT, MUSIC, FakeDevice  # noqa: E402
from test_device import Home, check, script  # noqa: E402
from test_phase2b import FASTMCP_PY  # noqa: E402

SHORT = MUSIC.split("/")[1]


def interpreter(h, name):
    """A "python" that has fastmcp, and records that it was the one used."""
    lib = os.path.join(h.root, name, "lib")
    h.write(os.path.join(name, "lib", "fastmcp.py"), FASTMCP_PY)
    path = os.path.join(h.root, name, "python3")
    script(path, '#!/bin/sh\n[ "$1" = -c ] || echo %s >> %s/used\n'
                 'PYTHONPATH=%s:$PYTHONPATH exec %s "$@"\n'
                 % (name, h.root, lib, sys.executable))
    return path


def used(h):
    path = os.path.join(h.root, "used")
    if not os.path.exists(path):
        return []
    with open(path) as f:
        found = f.read().split()
    os.remove(path)
    return found


def code():
    print("== `ask --code` runs on an interpreter that has fastmcp ==")
    h = Home()
    dev = FakeDevice(running=[CHAT], reply="it is in main").start()
    # No interpreter has fastmcp unless a case hands it one.
    h.write("guard/fastmcp.py", "raise ImportError('not installed')\n")
    behind = interpreter(h, "behind-squackit")
    script(os.path.join(h.bin, "squackit"), "#!%s\n" % behind)
    ask = ("ask", "--code", h.root, "where is main")

    r = h.ttt(*ask, env=h.legacy(dev))
    check("it uses the interpreter behind `squackit` on PATH",
          r[0] == 0 and "it is in main" in r[1] and "behind-squackit" in used(h), r)

    mine = interpreter(h, "mine")
    r = h.ttt(*ask, env=h.legacy(dev, TTT_CODE_PY=mine))
    got = used(h)
    check("TTT_CODE_PY wins over it", r[0] == 0 and got == ["mine"], (r, got))

    n = len(dev.requests)
    r = h.ttt(*ask, env=h.legacy(dev, TTT_CODE_PY="/nonexistent/python"))
    check("a TTT_CODE_PY that cannot do it is refused, not swapped for another",
          r[0] == 3 and "TTT_CODE_PY=/nonexistent/python" in r[2] and not used(h)
          and len(dev.requests) == n, r)

    script(os.path.join(h.bin, "squackit"), "#!/bin/sh\n")
    r = h.ttt(*ask, env=h.legacy(dev))
    check("with none that has fastmcp it exits 3, naming fastmcp and TTT_CODE_PY",
          r[0] == 3 and "fastmcp" in r[2] and "TTT_CODE_PY" in r[2]
          and "Traceback" not in r[2], r)


# Records how squackit would have been started.
SPY_PY = FASTMCP_PY.replace("def __init__(self, cfg): pass", """def __init__(self, cfg):
        import json, os
        with open(os.environ["HOME"] + "/mcp.json", "w") as f:
            json.dump(cfg, f)""")


def code_modules():
    print("== `ask --code` does not make squackit load your chat history ==")
    h = Home()
    dev = FakeDevice(running=[CHAT], reply="it is in main").start()
    h.write("guard/fastmcp.py", SPY_PY)
    r = h.ttt("ask", "--code", h.root, "where is main", env=h.legacy(dev, SQUACKIT="/bin/true"))
    args = []
    if os.path.exists(os.path.join(h.root, "mcp.json")):
        with open(os.path.join(h.root, "mcp.json")) as f:
            args = json.load(f)["mcpServers"]["squackit"]["args"]
    mods = [args[i + 1] for i, a in enumerate(args[:-1]) if a == "-m"]
    check("it names the modules, with code and source and without conversations",
          r[0] == 0 and {"code", "source"} <= set(mods) and "conversations" not in mods,
          (r, args))


def unit(installed, running=()):
    h = Home()
    dev = FakeDevice(installed=installed, running=list(running)).start()
    h.unit("unit-a", dev)
    return h, dev


def short_names():
    print("== `load` and `unload` take the part of a model id after the `/` ==")
    for verb in ("unload", "load"):
        h, dev = unit([CHAT, MUSIC], running=[CHAT])
        r = h.ttt("-C", "unit-a", verb, SHORT)
        argv = h.vendor_argv()
        check("`%s %s` hands the vendor CLI the full id" % (verb, SHORT),
              r[0] == 0 and verb in argv and MUSIC in argv and SHORT not in argv, (r, argv))

    h, dev = unit(["org-a/same", "org-b/same"])
    for verb in ("unload", "load"):
        r = h.ttt("-C", "unit-a", verb, "same")
        check("`%s` of an ambiguous name lists the matches, exits 2, changes nothing" % verb,
              r[0] == 2 and "org-a/same" in r[2] and "org-b/same" in r[2]
              and not h.vendor_argv(), (r, h.vendor_argv()))

    h, dev = unit([CHAT, MUSIC])
    r = h.ttt("-C", "unit-a", "unload", "no-such-model")
    check("a name that matches nothing reaches the vendor CLI as typed",
          "no-such-model" in h.vendor_argv(), (r, h.vendor_argv()))
    n = len(dev.requests)
    r = h.ttt("-C", "unit-a", "unload", MUSIC)
    check("a full id is passed on without asking the device",
          r[0] == 0 and MUSIC in h.vendor_argv() and len(dev.requests) == n, (r, dev.paths()))


GROUPS = {g.__name__: g for g in (code, code_modules, short_names)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
