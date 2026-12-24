#!/usr/bin/env python3
"""Lookup by name for `-T`, `-M` and `-A`. No device, no key.

    tiiny-names.py find KIND VALUE      KIND: templates | mcp | agents

A value with a `/` is a path. Any other value is a name: KIND/NAME.EXT in the
ttt config directory, and for an agent also the shipped ones beside bin/. A
file in the current folder is never found by its bare name: an agent or MCP
file can start a program, so the person types `./NAME` for it.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EXT = {"templates": ".md", "mcp": ".json", "agents": ".md"}
NAME = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*\Z")


class NotFound(Exception):
    pass


def config_dir():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "ttt")


def shipped_dir(kind):
    return os.path.join(os.path.dirname(HERE), "share", kind) if kind == "agents" else None


def places(kind, name):
    """Each file that NAME can mean, the person's own first."""
    out = [os.path.join(config_dir(), kind, name + EXT[kind])]
    if shipped_dir(kind):
        out.append(os.path.join(shipped_dir(kind), name + EXT[kind]))
    return out


def find(kind, value, base=None):
    """The absolute path of the file that VALUE means for KIND."""
    if kind not in EXT:
        raise NotFound("no such kind of name: %s (templates, mcp, agents)" % kind)
    if "/" in value:
        path = os.path.expanduser(value)
        if not os.path.isabs(path):
            path = os.path.join(base or os.getcwd(), path)
        if not os.path.isfile(path):
            raise NotFound("no such file: %s" % value)
        return os.path.abspath(path)
    here = "; for the file in this folder, give ./%s" % value if os.path.isfile(value) else ""
    if not NAME.match(value):
        raise NotFound("not a name: %r (letters, digits, dot, dash, underscore)%s" % (value, here))
    if value.endswith(EXT[kind]):
        raise NotFound("a name is given without %s: %s%s" % (EXT[kind], value[:-len(EXT[kind])], here))
    tried = places(kind, value)
    for path in tried:
        if os.path.isfile(path):
            return os.path.abspath(path)
    raise NotFound("nothing is named %s: no %s%s" % (value, " and no ".join(tried), here))


def main(argv):
    if len(argv) != 3 or argv[0] != "find":
        print("ttt: usage: tiiny-names.py find templates|mcp|agents VALUE", file=sys.stderr)
        return 2
    try:
        print(find(argv[1], argv[2]))
    except NotFound as e:
        print("ttt: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
