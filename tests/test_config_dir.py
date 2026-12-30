#!/usr/bin/env python3
"""`ttt config dir`: show where ttt keeps its files.

    python3 tests/test_config_dir.py

Hermetic: a throwaway home. The command prints paths; it makes no folder
and contacts no device. ttt reads an existing config file on every
command, as before, so this one reads it too.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from test_device import check  # noqa: E402


def tree(root):
    """Every path under root, to see that a run made none."""
    # not guard/: the test's own socket guard leaves a .pyc there
    return sorted(os.path.join(d, n) for d, ds, fs in os.walk(root) for n in ds + fs
                  if not os.path.join(d, n).startswith(os.path.join(root, "guard")))


def run(h, *args, **env):
    return h.ttt("config", *args, env=h.env(**env))


def default_path():
    print("== ttt config dir: the folder of the config file ==")
    h = td.Home()
    home = h.root
    r = run(h, "dir", XDG_CONFIG_HOME=None)
    check("no XDG_CONFIG_HOME: $HOME/.config/ttt, one line, exit 0",
          r[0] == 0 and r[1] == home + "/.config/ttt\n" and r[2] == "", r)
    r = run(h, "dir", XDG_CONFIG_HOME=home + "/xdg")
    check("XDG_CONFIG_HOME set: its ttt folder", r[0] == 0 and r[1] == home + "/xdg/ttt\n", r)
    r = run(h, "dir", XDG_CONFIG_HOME="")
    check("XDG_CONFIG_HOME empty counts as unset", r[0] == 0 and r[1] == home + "/.config/ttt\n", r)
    r = run(h, "dir", TTT_CONFIG="/x/y/cfg")
    check("TTT_CONFIG=/x/y/cfg: the folder /x/y", r[0] == 0 and r[1] == "/x/y\n", r)


def relative_and_empty():
    print("== a relative TTT_CONFIG, and an empty XDG_CONFIG_HOME ==")
    h = td.Home()
    r = run(h, "dir", TTT_CONFIG="cfg")
    check("TTT_CONFIG=cfg (no folder part): prints . and not an empty line", r[0] == 0 and r[1] == ".\n", r)
    r = run(h, "dir", TTT_CONFIG="rel/x/cfg")
    check("TTT_CONFIG=rel/x/cfg: the folder as given, rel/x", r[0] == 0 and r[1] == "rel/x\n", r)
    r = run(h, "dir", "--all", XDG_CONFIG_HOME="", TTT_CONFIG=None)
    rows = dict(l.split(None, 1) for l in r[1].splitlines())
    check("empty XDG_CONFIG_HOME, TTT_CONFIG unset: devices and models use $HOME/.config",
          r[0] == 0 and rows.get("devices") == h.root + "/.config/ttt/devices.toml"
          and rows.get("models") == h.root + "/.config/ttt/models", r)


def reads_config_file():
    print("== ttt reads an existing config file on every command ==")
    h = td.Home()
    path = h.write(".config/ttt/config", "garbage\n")
    r = run(h, "dir")
    check("a bad line warns on stderr; stdout is still the one path line",
          r[0] == 0 and r[1] == h.root + "/.config/ttt\n" and "line 1" in r[2], r)
    check("the file is left as it was", open(path).read() == "garbage\n")


def no_effects():
    print("== it creates no folder and asks no device ==")
    h = td.Home()
    before = tree(h.root)
    r = run(h, "dir", XDG_CONFIG_HOME=h.root + "/nope")
    r2 = run(h, "dir", "--all", XDG_CONFIG_HOME=h.root + "/nope")
    check("the folder is absent: the path prints, and no folder is made",
          r[0] == 0 and r[1] == h.root + "/nope/ttt\n" and r2[0] == 0 and tree(h.root) == before,
          (r, r2, set(tree(h.root)) - set(before)))
    locked = os.path.join(h.root, "locked")
    os.makedirs(locked, mode=0o000)
    try:
        r = run(h, "dir", TTT_CONFIG=locked + "/ttt/config")
        check("the config path is unreadable: the folder still prints",
              r[0] == 0 and r[1] == locked + "/ttt\n", r)
    finally:
        os.chmod(locked, 0o700)
    check("no vendor CLI call, so no device was asked", h.vendor_argv() == [], h.vendor_argv())


def every_place():
    print("== ttt config dir --all ==")
    h = td.Home()
    x = h.root + "/xdg"
    r = run(h, "dir", "--all", XDG_CONFIG_HOME=x, XDG_STATE_HOME=h.root + "/st")
    rows = dict(l.split(None, 1) for l in r[1].splitlines())
    check("--all: labelled lines config, devices, models, state, in that order",
          r[0] == 0 and list(rows) == ["config", "devices", "models", "state"], r)
    check("--all: the paths",
          rows.get("config") == x + "/ttt" and rows.get("devices") == x + "/ttt/devices.toml"
          and rows.get("models") == x + "/ttt/models" and rows.get("state") == h.root + "/st/ttt", rows)
    r = run(h, "dir", "--all", XDG_CONFIG_HOME=None, XDG_STATE_HOME=None)
    rows = dict(l.split(None, 1) for l in r[1].splitlines())
    check("--all, no XDG variables: the defaults under $HOME",
          rows.get("config") == h.root + "/.config/ttt" and rows.get("state") == h.root + "/.local/state/ttt", rows)
    r = run(h, "dir", "--all", XDG_CONFIG_HOME=x, TTT_CONFIG="/c/cfg", TTT_MODELS="/m/mine")
    rows = dict(l.split(None, 1) for l in r[1].splitlines())
    check("--all follows TTT_CONFIG and TTT_MODELS",
          rows.get("config") == "/c" and rows.get("models") == "/m/mine", rows)


def bad_arguments():
    print("== a bad argument is exit 2 ==")
    h = td.Home()
    for args in (("dir", "foo"), ("dir", "--bogus"), ("dir", "--all", "foo")):
        r = run(h, *args)
        check("ttt config %s: exit 2, nothing on stdout" % " ".join(args),
              r[0] == 2 and r[1] == "" and "ttt config" in r[2], r)


GROUPS = {g.__name__: g for g in (default_path, relative_and_empty, reads_config_file, no_effects, every_place, bad_arguments)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, 0))
    sys.exit(1 if td.failed else 0)
