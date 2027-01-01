"""Who changed a model on the device, and why.

ttt appends one JSON line (a claim) before it changes a model. It says who asked and why; it does
not say that the change happened. A watcher outside ttt sees the change and matches the two.
Off unless TTT_CHANGES_DIR names a folder.
"""
import argparse
import getpass
import json
import os
import sys
import time
import uuid

import tiinylib

VENDOR = {"load": "load", "unload": "unload", "download": "download", "update": "update", "rm": "delete"}
TAKES_VALUE = ("--config", "--device-address")  # the vendor CLI's global flags with a separate value


def folder():
    path = os.environ.get("TTT_CHANGES_DIR") or ""
    return os.path.expanduser(path) if path else ""


def vendor_change(args):
    """(action, model) for a vendor command line that changes a model, else None."""
    words, skip = [], False
    for a in args:
        if skip:
            skip = False
        elif a in TAKES_VALUE:
            skip = True
        elif a in ("-h", "--help"):
            return None
        elif not a.startswith("-"):
            words.append(a)
    action = VENDOR.get(words[0]) if words else None
    if action == "unload" and "--all" in args:
        return action, "*"
    return (action, words[1]) if action and len(words) > 1 else None


def _text(value):
    """Valid UTF-8: a byte that was not becomes `?`, so one odd name cannot stop a reader of the log."""
    return str(value).encode("utf-8", "replace").decode()


def _who(session):
    if os.environ.get("TTT_CALLER"):
        return os.environ["TTT_CALLER"]
    if session:
        return "claude@" + session[:8]
    try:
        return getpass.getuser()
    except (KeyError, OSError):  # a user id with no name
        return str(os.getuid())


def claim(action, model, unit, addr):
    """Never raises: a log that cannot be written must not stop the command."""
    where = folder()
    if not where:
        return
    try:
        session = os.environ.get("CLAUDE_CODE_SESSION_ID") or ""
        host = os.uname().nodename.split(".")[0]
        line = json.dumps({
            "v": 1, "id": uuid.uuid4().hex, "t": time.time(), "unit": "" if unit == "config" else unit, "addr": addr,
            "action": action, "model": _text(model), "who": _text(_who(session))[:128],
            "why": _text(os.environ.get("TTT_WHY") or "")[:200], "session": session,
            "job": os.environ.get("SLURM_JOB_ID") or "", "host": host, "tool": "ttt"}) + "\n"
        # One file for each host: appends from two hosts to one NFS file can overwrite each other.
        # TTT_CHANGES_DIR itself must exist: a missing one may be a share that is not mounted.
        where = os.path.join(where, "claims")
        try:
            os.mkdir(where, 0o750)
        except FileExistsError:  # another writer made it first
            pass
        fd = os.open(os.path.join(where, host + ".jsonl"),
                     os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o640)
        try:
            os.write(fd, line.encode())  # one write, so lines from two commands stay whole
        finally:
            os.close(fd)
    except (OSError, ValueError) as e:
        print("ttt: could not record this change in %s (%s)" % (where, getattr(e, "strerror", None) or e),
              file=sys.stderr)


def _count(text):
    n = int(text)
    if n < 1:
        raise ValueError
    return n


def _row(r):
    def field(key):
        return tiinylib.printable(_text(r.get(key) or ""))

    match, who = r.get("match"), field("who")
    if match == "no-log":
        who = "log not available"
    elif match == "none" or match and not who:
        who = "unexplained"
    elif match in ("consistent", "weak"):  # fits the time, but nobody claimed it
        who += "?"
    return [field("at")[:16].replace("T", " "), field("unit"), field("event"), field("model"), who, field("why")]


def show(argv):
    """`ttt changes`: the last records of the watcher's log."""
    p = argparse.ArgumentParser(prog="ttt changes")
    p.add_argument("-n", type=_count, default=20, metavar="N")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    where = folder()
    if not where:
        print("ttt changes: set TTT_CHANGES_DIR to the folder of the change log", file=sys.stderr)
        return 2
    path = os.path.join(where, "changes.jsonl")
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = [x for x in f.read().split("\n") if x]
    except OSError as e:
        print("ttt changes: cannot read %s (%s). A watcher outside ttt writes it." % (path, e.strerror),
              file=sys.stderr)
        return 3
    unit = os.environ.get("TTT_SELECT_CONFIG") or os.environ.get("TTT_DEVICE") or ""
    if unit.endswith(".json"):
        unit = os.path.basename(unit)[:-len(".json")]
    records, bad = [], 0
    for line in lines:
        try:
            r = json.loads(line)
        except (ValueError, RecursionError):
            r = None
        if not isinstance(r, dict):
            bad += 1
        elif not unit or r.get("unit") == unit:
            records.append(r)
    if bad:
        print("ttt changes: %d line%s could not be read" % (bad, "" if bad == 1 else "s"), file=sys.stderr)
    records = records[-a.n:]
    if a.json:
        for r in records:
            print(json.dumps(r))
    elif not records:
        print("no changes%s in the log" % (" for " + unit if unit else ""), file=sys.stderr)
    else:
        rows = [["time", "unit", "event", "model", "who", "why"]] + [_row(r) for r in records]
        widths = [max(map(len, column)) for column in zip(*rows)]
        for row in rows:
            print("  ".join(c.ljust(w) for c, w in zip(row, widths)).rstrip())
    return 0


if __name__ == "__main__":
    sys.exit(show(sys.argv[1:]))
