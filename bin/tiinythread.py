"""The threads of `ttt chat`: one JSON Lines file for each conversation.

The store is `chat/` in ttt's run-time directory:

    threads/NAME.jsonl    a thread: a header line, then `set` lines and messages
    scopes/SCOPE.json     the current and the previous thread of one terminal

A scope is the terminal that a thread belongs to: the tmux session, else the
session leader of the terminal, else TTT_CHAT_SCOPE. Nothing here talks to the
device, and nothing here runs for longer than one call: the threads of a
terminal that is gone are removed by the next call (`wipe`).
"""
import contextlib
import datetime
import fcntl
import json
import os
import re
import subprocess

import tiinylib

KEYS = ("agent", "model", "smart", "mcp", "max_steps", "config", "device")
SCOPE = re.compile(r"[A-Za-z][A-Za-z0-9_]*\Z")
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*(-[0-9]+)?\Z")     # the only names that become file names


class ChatError(Exception):
    """A message for the person. `code` is 2 for a usage error, else 1."""

    def __init__(self, message, code=1):
        super().__init__(message)
        self.code = code


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def store():
    """The root of the store, made for the owner only."""
    try:
        base = tiinylib.runtime_dir(stable=True)
    except tiinylib.DeviceError as e:
        raise ChatError(str(e)) from None
    root = os.path.join(base, "chat")
    for path in (root, os.path.join(root, "threads"), os.path.join(root, "scopes")):
        os.makedirs(path, mode=0o700, exist_ok=True)
        os.chmod(path, 0o700)
    return root


def thread_path(root, name):
    if not NAME.match(name or ""):
        raise ChatError("'%s' is not a thread name: a name starts with a letter and has letters, "
                        "digits and _ only" % tiinylib.printable(name or ""), 2)
    return os.path.join(root, "threads", name + ".jsonl")


def new_header(name, scope):
    return {"ttt_chat": 1, "name": name, "scope": scope, "created": now()}


def set_line(settings, turn=False):
    """The whole set of settings from here on. `turn`: a call with a message wrote
    it, so a rewind of that turn takes it away too."""
    line = {"set": {k: v for k, v in settings.items() if k in KEYS and v not in (None, False, [], "")},
            "at": now()}
    if turn:
        line["turn"] = True
    return line


def _write(path, lines):
    """Replace the file by these lines, in one step, for the owner only."""
    tmp = "%s.%d.tmp" % (path, os.getpid())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        for line in lines:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


class Thread:
    def __init__(self, path, is_file=False):
        self.path, self.is_file = path, is_file
        self.name = os.path.basename(path)[:-len(".jsonl")] if path.endswith(".jsonl") and not is_file else path

    def exists(self):
        return os.path.isfile(self.path)

    def create(self, name, scope):
        try:
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            raise ChatError("the thread %s exists" % self.name, 2) from None
        except OSError as e:
            raise ChatError("cannot make the thread file %s: %s" % (self.path, e.strerror)) from None
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps(new_header(name, scope)) + "\n")

    def lines(self):
        """Every line of the file as an object; the first one is the header."""
        try:
            with open(self.path, encoding="utf-8") as f:
                raw = f.read().split("\n")
        except (OSError, UnicodeDecodeError) as e:
            raise ChatError("cannot read the thread file %s: %s" % (self.path, getattr(e, "strerror", None) or e)) from None
        out = []
        for n, text in enumerate(raw, 1):
            if not text.strip():
                continue
            try:
                line = json.loads(text)
            except ValueError:
                line = None
            ok = isinstance(line, dict) and (
                isinstance(line.get("set"), dict)
                or (line.get("role") in ("user", "assistant") and isinstance(line.get("content"), str))
                or (not out and line.get("ttt_chat") == 1))
            if not ok or (not out and line.get("ttt_chat") != 1):
                what = "is not the header of a ttt chat" if not out else "is not a line of a ttt chat"
                raise ChatError("%s: line %d %s; `ttt chat edit` opens the file" % (self.path, n, what))
            out.append(line)
        if not out:
            raise ChatError("%s: line 1 is not the header of a ttt chat (the file is empty)" % self.path)
        return out

    def read(self):
        """-> (header, settings, messages)."""
        lines = self.lines()
        settings = {}
        for line in lines[1:]:
            if "set" in line:
                settings = dict(line["set"])
        return lines[0], settings, [line for line in lines[1:] if "role" in line]

    def turns(self):
        return sum(1 for m in self.read()[2] if m["role"] == "user")

    def append(self, *lines):
        stamp = now()
        try:
            fd = os.open(self.path, os.O_WRONLY | os.O_APPEND)       # no O_CREAT: a deleted thread stays deleted
        except OSError as e:
            raise ChatError("cannot write the thread file %s: %s" % (self.path, e.strerror)) from None
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write("".join(json.dumps(dict(line) if "at" in line else dict(line, at=stamp), ensure_ascii=False) + "\n"
                            for line in lines))

    def rewind(self, n):
        """Remove the last `n` turns, and the set lines those turns wrote -> turns removed."""
        lines = self.lines()
        users = [i for i, line in enumerate(lines) if line.get("role") == "user"]
        if n < 1 or not users:
            return 0
        cut = users[-n] if n <= len(users) else users[0]
        keep = lines[:cut]
        while len(keep) > 1 and "set" in keep[-1] and keep[-1].get("turn"):
            keep.pop()
        _write(self.path, keep)
        return min(n, len(users))

    def clear(self):
        head, settings, _ = self.read()
        _write(self.path, [head] + ([set_line(settings)] if settings else []))

    @contextlib.contextmanager
    def locked(self):
        """Hold the thread for one call. A second call does not wait."""
        try:
            f = open(self.path, "rb")
        except OSError as e:
            raise ChatError("cannot open the thread file %s: %s" % (self.path, e.strerror)) from None
        try:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise ChatError("the thread %s is in use by another ttt chat call" % self.name) from None
            yield self
        finally:
            f.close()


def _start_time(pid):
    """When the process started, as the kernel counts it; None when it is gone."""
    try:
        with open("/proc/%d/stat" % pid) as f:
            return f.read().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return None


def _tmux_name():
    try:
        r = subprocess.run(["tmux", "display-message", "-p", "#{session_name}"],
                           capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def _tmux_has(name):
    try:
        return subprocess.run(["tmux", "has-session", "-t", "=" + name],
                              capture_output=True, timeout=3).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return True         # no answer is no proof that the session is gone


def scope_now(env, tmux=_tmux_name):
    """The scope of this call: TTT_CHAT_SCOPE, else the tmux session, else the
    session leader of the terminal."""
    given = env.get("TTT_CHAT_SCOPE")
    if given:
        if not SCOPE.match(given):
            raise ChatError("TTT_CHAT_SCOPE is '%s': a scope starts with a letter and has letters, "
                            "digits and _ only" % tiinylib.printable(given), 2)
        return {"name": given, "kind": "env", "pid": None, "start": None}
    if env.get("TMUX"):
        session = tmux()
        if session:
            name = re.sub(r"[^A-Za-z0-9_]", "_", session)
            if not name[0].isalpha() or not name[0].isascii():
                name = "s" + name
            return {"name": name, "kind": "tmux", "tmux": session, "pid": None, "start": None}
    pid = os.getsid(0)
    return {"name": "t%d" % pid, "kind": "leader", "pid": pid, "start": _start_time(pid)}


def alive(record, has_session=_tmux_has):
    kind = record.get("kind")
    if kind == "tmux":
        return bool(has_session(record.get("tmux") or record.get("name")))
    if kind == "leader":
        start = _start_time(record["pid"]) if isinstance(record.get("pid"), int) else None
        return start is not None and start == record.get("start")
    return True


def scope_path(root, name):
    if not SCOPE.match(name or ""):
        raise ChatError("'%s' is not a scope name" % tiinylib.printable(name or ""), 2)
    return os.path.join(root, "scopes", name + ".json")


def _threads_of(root, scope):
    """The names of the threads in the store whose header names this scope."""
    out = []
    folder = os.path.join(root, "threads")
    for entry in sorted(os.listdir(folder)):
        if not entry.endswith(".jsonl") or not NAME.match(entry[:-len(".jsonl")]):
            continue
        try:
            with open(os.path.join(folder, entry), encoding="utf-8") as f:
                head = json.loads(f.readline())
        except (OSError, ValueError):
            continue
        if isinstance(head, dict) and head.get("ttt_chat") == 1 and head.get("scope") == scope:
            out.append(entry[:-len(".jsonl")])
    return out


def wipe(root, alive=alive):
    """Remove the threads and the scope file of every scope whose terminal is
    gone -> the names of the threads removed."""
    gone = []
    folder = os.path.join(root, "scopes")
    for entry in sorted(os.listdir(folder)):
        name = entry[:-len(".json")]
        if not entry.endswith(".json") or not SCOPE.match(name):
            continue
        path = os.path.join(folder, entry)
        try:
            with open(path) as f:
                record = json.load(f).get("scope")
        except (OSError, ValueError, AttributeError):
            continue
        if not isinstance(record, dict) or record.get("name") != name or alive(record):
            continue
        for thread in _threads_of(root, name):
            with contextlib.suppress(OSError):
                os.unlink(thread_path(root, thread))
                gone.append(thread)
        with contextlib.suppress(OSError):
            os.unlink(path)
    return gone
