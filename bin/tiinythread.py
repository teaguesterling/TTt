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
        super().__init__(tiinylib.printable(str(message), lines=True))   # it may carry a path or a name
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


def set_line(settings, turn=False, sig=False):
    """The whole set of settings from here on. `turn`: a call with a message wrote
    it, so a rewind of that turn takes it away too. `sig`: the path of the thread
    file to sign the line for, so ttt knows later that it wrote these settings for
    this person and for that file."""
    line = {"set": {k: v for k, v in settings.items() if k in KEYS and v not in (None, False, [], "")},
            "at": now()}
    if turn:
        line["turn"] = True
    if sig:
        mark = signature(line["set"], sig)
        if mark:
            line["sig"] = mark
        else:
            tiinylib.warn("ttt chat: cannot sign these settings: %s must hold a key file that only you can read, "
                          "in a folder that only you can write. The next call asks again." % state_dir())
    return line


def state_dir():
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state"),
                        "ttt")


def own_dir(path):
    """Make the folder if it is not there -> it is ours and nobody else can write it."""
    if not os.path.isdir(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with contextlib.suppress(FileExistsError):
            os.mkdir(path, 0o700)
            os.chmod(path, 0o700)       # the umask does not decide this one
    st = os.stat(path)
    return st.st_uid == os.getuid() and not st.st_mode & 0o022


def chats_dir():
    """Where `ttt chat save` puts a thread when no file is named."""
    return os.path.join(state_dir(), "chats")


def trusted_place(path):
    """Is the file in ttt's own folder of saved chats? Only ttt and its owner write there."""
    folder = os.path.dirname(os.path.realpath(path))
    try:
        st = os.stat(folder)
    except OSError:
        return False
    return (folder == os.path.realpath(chats_dir()) and st.st_uid == os.getuid() and not st.st_mode & 0o022)


def _trust_key(make):
    """The key that signs settings lines: random, made once, for the owner only."""
    path = os.path.join(state_dir(), "chat-trust.key")
    for _ in range(2):
        try:
            with open(path, "rb") as f:
                key = f.read().strip()
            st = os.stat(path)
            if len(key) >= 32 and st.st_uid == os.getuid() and not st.st_mode & 0o077:
                return key
            return None
        except OSError:
            if not make:
                return None
        import secrets
        if not own_dir(state_dir()):
            return None
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except OSError:
            continue
        with os.fdopen(fd, "wb") as f:
            f.write(secrets.token_hex(32).encode())
    return None


def signature(settings, path, make=True):
    """The mark of these settings in the thread file `path`. It holds the settings
    and the place of the file. It does not hold the turns, or the content of a file
    that a setting names."""
    import hashlib
    import hmac
    key = _trust_key(make)
    if key is None:
        return ""
    text = json.dumps([settings, os.path.realpath(path)], sort_keys=True)
    return hmac.new(key, text.encode("utf-8"), hashlib.sha256).hexdigest()


def signed(line, path):
    """Did ttt write this set line for this person and this file, and is it as ttt wrote it?"""
    import hmac
    want = signature(line.get("set") or {}, path, make=False)
    got = line.get("sig")
    return bool(want) and isinstance(got, str) and hmac.compare_digest(want, got)


def sweep_edits(root, age=86400):
    """Remove the copies that `ttt chat edit` left more than a day ago."""
    import time
    folder = os.path.join(root, "edits")
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        path = os.path.join(folder, name)
        with contextlib.suppress(OSError):
            if time.time() - os.lstat(path).st_mtime > age:
                os.unlink(path)


def _set_ok(settings):
    """A set line of a file that somebody else wrote: each value has its type."""
    for key, value in settings.items():
        if key == "mcp":
            if not (isinstance(value, list) and all(isinstance(m, str) for m in value)):
                return False
        elif key == "smart":
            if not isinstance(value, bool):
                return False
        elif key in KEYS and not isinstance(value, str):
            return False
    return True


MAX_BYTES = 64 * 1024 * 1024       # a thread file above this is not read


def replace_file(path, fill):
    """Replace the file in one step, for the owner only. `fill(f)` writes the
    new text to a binary file. The temporary file has a random name and is new,
    so a link that somebody put in the folder is not followed."""
    import tempfile
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", prefix=os.path.basename(path) + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            fill(f)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _write(path, lines):
    """Replace the file by these lines."""
    replace_file(path, lambda f: f.write("".join(
        json.dumps(line, ensure_ascii=False) + "\n" for line in lines).encode("utf-8")))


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
                if MAX_BYTES and os.fstat(f.fileno()).st_size > MAX_BYTES:
                    raise ChatError("the thread file %s is too large (more than %d bytes)" % (self.path, MAX_BYTES))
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
                if out and n == len(raw):
                    break       # a write that stopped left part of a line; the next write removes it
                line = None
            ok = isinstance(line, dict) and (
                (isinstance(line.get("set"), dict) and _set_ok(line["set"]))
                or (line.get("role") in ("user", "assistant") and isinstance(line.get("content"), str))
                or (not out and line.get("ttt_chat") == 1))
            if not ok or (not out and line.get("ttt_chat") != 1):
                what = "is not the header of a ttt chat" if not out else "is not a line of a ttt chat"
                raise ChatError("%s: line %d %s; `ttt chat edit` opens the file" % (self.path, n, what))
            out.append(line)
        if not out:
            raise ChatError("%s: line 1 is not the header of a ttt chat (the file is empty)" % self.path)
        return out

    def last_set(self):
        """The set line that holds now, or None."""
        found = None
        for line in self.lines()[1:]:
            if "set" in line:
                found = line
        return found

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
        text = "".join(json.dumps(dict(line) if "at" in line else dict(line, at=stamp), ensure_ascii=False) + "\n"
                       for line in lines).encode("utf-8")
        try:
            fd = os.open(self.path, os.O_RDWR)       # no O_CREAT: a deleted thread stays deleted
        except OSError as e:
            raise ChatError("cannot write the thread file %s: %s" % (self.path, e.strerror)) from None
        with os.fdopen(fd, "rb+") as f:
            size = f.seek(0, 2)
            back = min(size, 1 << 20)
            f.seek(size - back)
            tail = f.read(back)
            if tail and not tail.endswith(b"\n"):      # the last write stopped, or a person left no line end
                last = tail[tail.rfind(b"\n") + 1:]
                try:
                    json.loads(last.decode("utf-8"))
                    text = b"\n" + text
                except ValueError:
                    f.truncate(size - len(last))
            f.seek(0, 2)
            f.write(text)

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
        last = self.last_set()
        ours = last is not None and signed(last, self.path)       # a signed line stays signed
        _write(self.path, [head] + ([set_line(settings, sig=ours and self.path)] if settings else []))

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


def _tmux_has(name, socket=None):
    """Does the tmux server have the session? `socket`: the server that made the
    scope, which can be another one than the server of this call."""
    if socket and not os.path.exists(socket):
        return False        # that server is gone, and its sessions with it
    try:
        return subprocess.run(["tmux"] + (["-S", socket] if socket else []) + ["has-session", "-t", "=" + name],
                              capture_output=True, timeout=3).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return True         # no answer is no proof that the session is gone


def scope_now(env, tmux=_tmux_name, started=_start_time):
    """The scope of this call: TTT_CHAT_SCOPE, else the tmux session, else the
    session leader of the terminal. A session can outlive its leader (a batch
    job, setsid): then the scope is the parent process."""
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
            socket = env["TMUX"].split(",")[0]
            usual = os.path.join(env.get("TMUX_TMPDIR") or "/tmp", "tmux-%d" % os.getuid(), "default")
            if socket != usual:         # another tmux server can have the same session name
                import hashlib
                name += "_" + hashlib.sha1(socket.encode("utf-8", "replace")).hexdigest()[:6]
            return {"name": name, "kind": "tmux", "tmux": session, "socket": socket, "pid": None, "start": None}
    for letter, pid in (("t", os.getsid(0)), ("p", os.getppid())):
        start = started(pid) if pid > 1 else None
        if start is not None:
            return {"name": "%s%d" % (letter, pid), "kind": "leader", "pid": pid, "start": start}
    raise ChatError("this process has no terminal session and no parent to name its threads by; "
                    "set TTT_CHAT_SCOPE to a name")


def alive(record, has_session=_tmux_has):
    kind = record.get("kind")
    if kind == "tmux":
        name, socket = record.get("tmux") or record.get("name"), record.get("socket")
        return bool(has_session(name, socket) if socket and isinstance(socket, str) else has_session(name))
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


@contextlib.contextmanager
def _scopes_locked(root):
    """One writer at a time for the scope files: a short hold, so this one waits."""
    fd = os.open(os.path.join(root, "scopes"), os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _state(root, scope):
    try:
        with open(scope_path(root, scope["name"])) as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    if not isinstance(state, dict):
        state = {}
    nxt = state.get("next")
    return {"scope": scope, "current": state.get("current") or None, "previous": state.get("previous") or None,
            "next": nxt if isinstance(nxt, int) and nxt > 0 else 1}


def _save_state(root, state):
    replace_file(scope_path(root, state["scope"]["name"]), lambda f: f.write(json.dumps(state).encode("utf-8")))


def _thread(root, ref):
    """The thread that a scope file names: a path, or a name in the store. None
    when the reference is not usable or the file is gone."""
    if not isinstance(ref, str) or not ref:
        return None
    if "/" in ref:
        t = Thread(ref, is_file=True)
    elif NAME.match(ref):
        t = Thread(thread_path(root, ref))
    else:
        return None
    return t if t.exists() else None


def _ref(thread):
    return thread.path if thread.is_file else thread.name


def select(root, scope, value, use=True, create=True):
    """The thread that `-t VALUE` names for this scope -> (Thread, made).

    None: the current thread, or a new numbered one. Digits: that number of this
    scope. `+` or `+NAME`: a new thread. `-`: the previous one. A value with a
    `/`: a transcript file. Any other value: the full name of a thread.
    `use`: the thread becomes the current one. `create`: off for a caller that
    only looks."""
    name = scope["name"]
    with _scopes_locked(root):
        state = _state(root, scope)
        made = False

        def numbered(n):
            state["next"] = max(state["next"], n + 1)
            return Thread(thread_path(root, "%s-%d" % (name, n)))

        def make(thread, title):
            nonlocal made
            if not create:
                raise ChatError("there is no thread %s" % title, 2)
            thread.create(title, name)
            made = True

        if value is None:
            thread = _thread(root, state["current"])
            if thread is None:
                thread = numbered(state["next"])
                while thread.exists():
                    thread = numbered(state["next"])
                make(thread, thread.name)
        elif value == "-":
            thread = _thread(root, state["previous"])
            if thread is None:
                raise ChatError("-t -: this terminal has no previous thread", 2)
        elif value.startswith("+"):
            if not create:
                raise ChatError("+ makes a thread; name one that exists", 2)
            if value == "+":
                thread = numbered(state["next"])
                while thread.exists():
                    thread = numbered(state["next"])
            else:
                if not SCOPE.match(value[1:]):
                    raise ChatError("'%s' is not a name for a new thread: a name starts with a letter and has "
                                    "letters, digits and _ only" % tiinylib.printable(value[1:]), 2)
                thread = Thread(thread_path(root, value[1:]))
                if thread.exists():
                    raise ChatError("the thread %s exists; -t %s continues it" % (value[1:], value[1:]), 2)
            make(thread, thread.name)
        elif "/" in value:
            thread = Thread(os.path.abspath(value), is_file=True)
            if not thread.exists():
                make(thread, os.path.splitext(os.path.basename(thread.path))[0])
        elif value.isascii() and value.isdigit():
            thread = numbered(int(value))
            if not thread.exists():
                make(thread, thread.name)
        elif NAME.match(value):
            thread = Thread(thread_path(root, value))
            if not thread.exists():
                raise ChatError("there is no thread %s%s" % (value, "; -t +%s makes one" % value if create else ""), 2)
        else:
            raise ChatError("-t takes a number, +, +NAME, -, a thread name or a path with a /, not '%s'"
                            % tiinylib.printable(value), 2)
        ref = _ref(thread)
        if use and state["current"] != ref:
            state["previous"], state["current"] = state["current"], ref
        if use or made:
            _save_state(root, state)
    return thread, made


def listing(root, scope, every=False):
    """The threads in the store, of this scope or of every scope, and the
    current transcript file of this scope if it has one."""
    state = _state(root, scope)
    rows = []
    folder = os.path.join(root, "threads")
    for entry in sorted(os.listdir(folder)):
        if not entry.endswith(".jsonl") or not NAME.match(entry[:-len(".jsonl")]):
            continue
        thread = Thread(os.path.join(folder, entry))
        try:
            head, _, messages = thread.read()
        except ChatError:
            continue
        if every or head.get("scope") == scope["name"]:
            rows.append({"name": thread.name, "scope": head.get("scope"), "path": thread.path,
                         "turns": sum(1 for m in messages if m["role"] == "user"),
                         "current": head.get("scope") == scope["name"] and state["current"] == thread.name})
    current = _thread(root, state["current"])
    if current is not None and current.is_file:
        with contextlib.suppress(ChatError):
            rows.append({"name": current.path, "scope": scope["name"], "path": current.path,
                         "turns": current.turns(), "current": True})
    return rows


def current(root, scope):
    """The current thread of the scope, or None."""
    return _thread(root, _state(root, scope)["current"])


def forget(root, scope, thread):
    """After a delete: the scope no longer names the thread. The previous thread
    becomes the current one."""
    with _scopes_locked(root):
        state = _state(root, scope)
        ref = _ref(thread)
        if state["current"] == ref:
            state["current"], state["previous"] = state["previous"], None
        elif state["previous"] == ref:
            state["previous"] = None
        else:
            return
        _save_state(root, state)


def rename(root, scope, thread, new):
    """Give a thread of the store a new name -> the thread under that name."""
    if thread.is_file:
        raise ChatError("%s is a file of yours; mv renames it" % thread.path, 2)
    if not SCOPE.match(new or ""):
        raise ChatError("'%s' is not a name for a thread: a name starts with a letter and has letters, "
                        "digits and _ only" % tiinylib.printable(new or ""), 2)
    target = Thread(thread_path(root, new))
    with _scopes_locked(root):
        if target.exists():
            raise ChatError("the thread %s exists" % new, 2)
        with thread.locked():
            lines = thread.lines()
            lines[0] = dict(lines[0], name=new)
            _write(target.path, lines)
            os.unlink(thread.path)
        state = _state(root, scope)
        changed = False
        for key in ("current", "previous"):
            if state[key] == thread.name:
                state[key], changed = new, True
        if changed:
            _save_state(root, state)
    return target


def peek():
    """The root of the store if there is one. Makes nothing: for a Tab press."""
    import tempfile
    base = os.environ.get("XDG_RUNTIME_DIR")
    places = [os.path.join(base, "ttt")] if base and os.path.isdir(base) else []
    places.append(os.path.join(tempfile.gettempdir(), "ttt-%d" % os.getuid()))
    for path in places:
        root = os.path.join(path, "chat")
        if os.path.isdir(os.path.join(root, "threads")) and os.path.isdir(os.path.join(root, "scopes")):
            return root
    return None
