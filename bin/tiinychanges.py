"""Who changed a model on the device, and why.

ttt appends one JSON line (a claim) before it changes a model. It says who asked and why; it does
not say that the change happened. A watcher outside ttt sees the change and matches the two.
Off unless TTT_CHANGES_DIR names a folder.
"""
import getpass
import json
import os
import sys
import time
import uuid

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
            "v": 1, "id": uuid.uuid4().hex, "t": time.time(), "unit": unit, "addr": addr,
            "action": action, "model": model, "who": _who(session)[:128],
            "why": (os.environ.get("TTT_WHY") or "")[:200], "session": session,
            "job": os.environ.get("SLURM_JOB_ID") or "", "host": host, "tool": "ttt"}) + "\n"
        # One file for each host: appends from two hosts to one NFS file can overwrite each other.
        where = os.path.join(where, "claims")
        os.makedirs(where, mode=0o750, exist_ok=True)
        fd = os.open(os.path.join(where, host + ".jsonl"),
                     os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o640)
        try:
            os.write(fd, line.encode())  # one write, so lines from two commands stay whole
        finally:
            os.close(fd)
    except (OSError, ValueError) as e:
        print("ttt: could not record this change (%s)" % (getattr(e, "strerror", None) or e), file=sys.stderr)
