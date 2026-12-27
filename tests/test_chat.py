#!/usr/bin/env python3
"""`ttt chat`: threads that continue between calls.

    python3 tests/test_chat.py [group …]

Hermetic: a throwaway run-time directory for each case, a fake device, and a
scope from TTT_CHAT_SCOPE unless the case is about the scope.
"""
import json
import os
import stat
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from test_device import check  # noqa: E402

BIN = os.path.join(os.path.dirname(HERE), "bin")
sys.path.insert(0, BIN)


def mode(path):
    return stat.S_IMODE(os.lstat(path).st_mode)


def raises(call, *args, **kw):
    """The ChatError text of a call, or None when it raised nothing."""
    import tiinythread as th
    try:
        call(*args, **kw)
    except th.ChatError as e:
        return str(e) or "ChatError"
    return None


def fresh():
    """A store in a run-time directory of its own -> its root."""
    import tiinythread as th
    os.environ["XDG_RUNTIME_DIR"] = tempfile.mkdtemp(prefix="ttt-chat-test-")
    os.chmod(os.environ["XDG_RUNTIME_DIR"], 0o700)
    return th.store()


USER = {"role": "user", "content": "one"}
REPLY = {"role": "assistant", "content": "two", "finish": "stop"}


def store():
    import tiinythread as th
    root = fresh()
    check("the store is chat/ in ttt's run-time directory, with threads/ and scopes/",
          root == os.path.join(os.environ["XDG_RUNTIME_DIR"], "ttt", "chat")
          and os.path.isdir(os.path.join(root, "threads")) and os.path.isdir(os.path.join(root, "scopes")), root)
    check("the directories of the store are for the owner only",
          [mode(p) for p in (os.path.dirname(root), root, os.path.join(root, "threads"),
                             os.path.join(root, "scopes"))] == [0o700] * 4)
    t = th.Thread(th.thread_path(root, "work-1"))
    t.create("work-1", "work")
    check("a new thread file is for the owner only", mode(t.path) == 0o600, oct(mode(t.path)))
    head, settings, messages = t.read()
    check("a new thread has a header, no settings and no messages",
          head.get("ttt_chat") == 1 and head.get("name") == "work-1" and head.get("scope") == "work"
          and settings == {} and messages == [], (head, settings, messages))
    check("a thread cannot be made twice", raises(t.create, "work-1", "work") is not None)
    t.append(th.set_line({"agent": "terse"}), USER, REPLY)
    head, settings, messages = t.read()
    check("what was appended is read back: the settings and the messages in order",
          settings == {"agent": "terse"}
          and [(m["role"], m["content"]) for m in messages] == [("user", "one"), ("assistant", "two")],
          (settings, messages))
    check("a message line gets the time it was written", all(m.get("at") for m in messages), messages)
    check("one turn is one user message and its answer", t.turns() == 1, t.turns())
    t.append(th.set_line({"agent": "other", "model": "m2"}, turn=True), dict(USER, content="three"), dict(REPLY, content="four"))
    check("the last set line gives the settings", t.read()[1] == {"agent": "other", "model": "m2"}, t.read()[1])
    removed = t.rewind(1)
    head, settings, messages = t.read()
    check("rewind 1 removes the last turn and the set line that came with it",
          removed == 1 and settings == {"agent": "terse"} and [m["content"] for m in messages] == ["one", "two"],
          (removed, settings, messages))
    check("rewind past the start removes what there is and says how many",
          t.rewind(9) == 1 and t.read()[2] == [] and t.read()[0].get("name") == "work-1", t.read())
    check("a rewind keeps the settings that a call without a message set", t.read()[1] == {"agent": "terse"},
          t.read()[1])
    t.append(th.set_line({"agent": "terse"}), USER, REPLY)
    t.clear()
    check("clear removes the messages and keeps the header and the last settings",
          t.read()[0].get("name") == "work-1" and t.read()[1] == {"agent": "terse"} and t.read()[2] == [], t.read())
    check("a thread file keeps its mode through rewind and clear", mode(t.path) == 0o600, oct(mode(t.path)))
    with t.locked():
        other = th.Thread(t.path)
        said = raises(lambda: other.locked().__enter__())
    check("a second call on a locked thread is refused at once, by the thread's name",
          said is not None and "work-1" in said, said)
    with t.locked():
        pass
    check("the lock is free again after the call", True)
    with open(t.path, "a") as f:
        f.write("this is not json\n")
    said = raises(t.read)
    check("a line that is not JSON is an error that names the file and the line",
          said is not None and t.path in said and "line 3" in said, said)
    bad = th.thread_path(root, "bad-1")
    with open(bad, "w") as f:
        f.write(json.dumps(USER) + "\n")
    said = raises(th.Thread(bad).read)
    check("a file whose first line is no header is not a thread", said is not None and bad in said, said)
    check("a name with a path part gives no file name",
          all(raises(th.thread_path, root, n) is not None for n in ("../x", "a/b", "a..b", "a b", "", "9a", "é")))


def scope():
    import tiinythread as th
    root = fresh()
    check("TTT_CHAT_SCOPE names the scope", th.scope_now({"TTT_CHAT_SCOPE": "abc", "TMUX": "x"})
          == {"name": "abc", "kind": "env", "pid": None, "start": None},
          th.scope_now({"TTT_CHAT_SCOPE": "abc", "TMUX": "x"}))
    check("a TTT_CHAT_SCOPE with a path part is refused",
          all(raises(th.scope_now, {"TTT_CHAT_SCOPE": v}) is not None for v in ("a/b", "../x", "9", "a b")))
    sid = os.getsid(0)
    got = th.scope_now({}, started=lambda pid: "42")
    check("outside tmux the scope is the session leader of the terminal",
          got == {"name": "t%d" % sid, "kind": "leader", "pid": sid, "start": "42"}, got)
    # In a child process, so the parent (this test) is never the session leader itself.
    import subprocess
    out = subprocess.run([sys.executable, "-c", "import json, os, sys; sys.path.insert(0, sys.argv[1]); "
                          "import tiinythread as th; "
                          "print(json.dumps(th.scope_now({}, started=lambda p: None if p == os.getsid(0) else '77')))",
                          BIN], capture_output=True, text=True)
    got = json.loads(out.stdout) if out.returncode == 0 else out.stderr
    check("when the session leader is gone (a batch job, setsid), the scope is the parent process",
          got == {"name": "p%d" % os.getpid(), "kind": "leader", "pid": os.getpid(), "start": "77"}, got)
    said = raises(th.scope_now, {}, started=lambda pid: None)
    check("with no leader and no parent to follow, ttt names TTT_CHAT_SCOPE and makes no scope",
          said is not None and "TTT_CHAT_SCOPE" in said, said)
    here = th.scope_now({})
    check("the scope of this very process is alive, wherever the test runs", th.alive(here), here)
    for name, want in (("work", "work"), ("my.work 2", "my_work_2"), ("3d", "s3d"), ("-x", "s_x")):
        got = th.scope_now({"TMUX": "/tmp/tmux-1/default,1,0"}, tmux=lambda: name)
        check("the tmux session %r gives the scope %s" % (name, want),
              got["name"] == want and got["kind"] == "tmux" and got.get("tmux") == name, got)
    got = th.scope_now({"TMUX": "/tmp/tmux-1/default,1,0"}, tmux=lambda: None)
    check("a tmux that does not answer falls back to the session leader", got["kind"] == "leader", got)
    check("a leader that runs with the same start time is alive", th.alive(here))
    check("the same process ID with another start time is dead (the ID was used again)",
          not th.alive(dict(here, start="1")))
    check("a process ID that does not exist is dead", not th.alive(dict(here, pid=2 ** 22 + 7, start="5")))
    check("an env scope is always alive", th.alive({"name": "abc", "kind": "env", "pid": None, "start": None}))
    check("a tmux scope lives while tmux has the session",
          th.alive({"name": "w", "kind": "tmux", "tmux": "w"}, has_session=lambda n: n == "w")
          and not th.alive({"name": "w", "kind": "tmux", "tmux": "w"}, has_session=lambda n: False))

    def make(scope_record, *names):
        with open(os.path.join(root, "scopes", scope_record["name"] + ".json"), "w") as f:
            json.dump({"scope": scope_record, "current": names[0], "previous": None, "next": 9}, f)
        for n in names:
            th.Thread(th.thread_path(root, n)).create(n, scope_record["name"])

    make(dict(here, name="dead", start="1"), "dead-1", "side")
    make(here, here["name"] + "-1")
    make({"name": "kept", "kind": "env", "pid": None, "start": None}, "kept-1")
    stray = os.path.join(root, "threads", "not a thread.txt")
    open(stray, "w").close()
    mine = os.path.join(os.environ["XDG_RUNTIME_DIR"], "mine.jsonl")
    th.Thread(mine).create("mine", "dead")
    gone = th.wipe(root)
    left = sorted(os.listdir(os.path.join(root, "threads")))
    check("the wipe removes the threads and the scope file of a dead scope, named or numbered",
          sorted(gone) == ["dead-1", "side"] and not os.path.exists(os.path.join(root, "scopes", "dead.json")),
          (gone, os.listdir(os.path.join(root, "scopes"))))
    check("the wipe keeps a live scope, an env scope, a file that is no thread, and a file outside the store",
          left == sorted([here["name"] + "-1.jsonl", "kept-1.jsonl", "not a thread.txt"]) and os.path.exists(mine),
          left)


ENV = {"name": "work", "kind": "env", "pid": None, "start": None}


def _plus(root):
    import tiinythread as th
    return th.select(root, ENV, "+")[0].name


def select():
    import multiprocessing
    import tiinythread as th
    root = fresh()

    def state():
        with open(os.path.join(root, "scopes", "work.json")) as f:
            return json.load(f)

    t, made = th.select(root, ENV, None)
    check("with no -t, a scope without a thread gets thread 1", (t.name, made, t.exists()) == ("work-1", True, True),
          (t.name, made))
    check("the thread that a call uses is the current one", state()["current"] == "work-1" and not state()["previous"],
          state())
    check("the scope file is for the owner only and holds the scope record",
          mode(os.path.join(root, "scopes", "work.json")) == 0o600 and state()["scope"] == ENV, state())
    t, made = th.select(root, ENV, None)
    check("with no -t, the current thread continues", (t.name, made) == ("work-1", False), (t.name, made))
    t, made = th.select(root, ENV, "3")
    check("-t 3 makes thread 3 of this scope, and 1 is the previous thread",
          (t.name, made) == ("work-3", True) and state()["current"] == "work-3" and state()["previous"] == "work-1",
          (t.name, made, state()))
    t, made = th.select(root, ENV, "+")
    check("-t + makes the thread with the next number, which is above every number in use",
          (t.name, made) == ("work-4", True), (t.name, made))
    os.unlink(th.thread_path(root, "work-3"))
    t, made = th.select(root, ENV, "+")
    check("a number is not used twice: after a delete of 3, + is 5", t.name == "work-5", t.name)
    t, made = th.select(root, ENV, "1")
    check("-t 1 continues thread 1", (t.name, made) == ("work-1", False), (t.name, made))
    t, made = th.select(root, ENV, "-")
    check("-t - is the previous thread, and the two change places",
          t.name == "work-5" and state()["current"] == "work-5" and state()["previous"] == "work-1", (t.name, state()))
    t, made = th.select(root, ENV, "+side")
    check("-t +side makes a thread with that name", (t.name, made) == ("side", True) and t.read()[0]["scope"] == "work",
          (t.name, made))
    said = raises(th.select, root, ENV, "+side")
    check("-t +side for a name that exists is an error", said is not None and "side" in said, said)
    check("a new name that looks like a numbered thread, or has a path part, is refused",
          all(raises(th.select, root, ENV, v) is not None for v in ("+a-1", "+a/b", "+9x", "+a b", "+..")))
    t, made = th.select(root, ENV, "side")
    check("-t side is the thread with that full name", (t.name, made) == ("side", False), (t.name, made))
    t, made = th.select(root, {"name": "other", "kind": "env", "pid": None, "start": None}, "work-1")
    check("a full name works from another scope", (t.name, made) == ("work-1", False), (t.name, made))
    said = raises(th.select, root, ENV, "nosuch")
    check("a name that does not exist is an error that names -t +NAME",
          said is not None and "-t +nosuch" in said, said)
    check("a value that is no number, name or path is refused, and makes nothing",
          all(raises(th.select, root, ENV, v) is not None for v in ("a..b", "a b", "é", "", "+ x"))
          and sorted(os.listdir(os.path.join(root, "threads"))) == ["side.jsonl", "work-1.jsonl", "work-4.jsonl",
                                                                   "work-5.jsonl"],
          os.listdir(os.path.join(root, "threads")))
    home = os.path.dirname(os.path.dirname(root))
    os.makedirs(os.path.join(home, "a"))
    back = os.getcwd()
    os.chdir(home)
    try:
        t, made = th.select(root, ENV, "./x.jsonl")
        t2, _ = th.select(root, ENV, "a/../y.jsonl")
    finally:
        os.chdir(back)
    check("a value with a / is a transcript file at that path, made there, with a header",
          made and t.is_file and t.path == os.path.join(home, "x.jsonl") and t.read()[0]["ttt_chat"] == 1
          and mode(t.path) == 0o600 and os.path.exists(os.path.join(home, "y.jsonl")), (t.path, made))
    check("a transcript file is not in the store, and it can be the current thread",
          len(os.listdir(os.path.join(root, "threads"))) == 4 and state()["current"] == os.path.join(home, "y.jsonl")
          and th.select(root, ENV, None)[0].path == os.path.join(home, "y.jsonl"), state())
    said = raises(th.select, root, ENV, os.path.join(home, "nodir", "z.jsonl"))
    check("a transcript path in a folder that does not exist is an error, not a traceback", said is not None, said)
    before = state()
    t, made = th.select(root, ENV, "1", use=False)
    check("a sub-verb looks at a thread and does not make it current", t.name == "work-1" and state() == before,
          state())
    said = raises(th.select, root, ENV, "77", use=False, create=False)
    check("with create off, a thread that does not exist is an error that names it",
          said is not None and "77" in said and not os.path.exists(th.thread_path(root, "work-77")), said)
    os.unlink(os.path.join(home, "y.jsonl"))
    t, made = th.select(root, ENV, None)
    check("when the current thread is gone, the next call makes a new numbered one",
          made and t.name == "work-6", (t.name, made))
    said = raises(th.select, root, {"name": "empty", "kind": "env", "pid": None, "start": None}, "-")
    check("-t - with no previous thread is an error", said is not None, said)
    rows = th.listing(root, ENV)
    check("the listing has the threads of this scope with their turns, the current one marked",
          sorted(r["name"] for r in rows) == ["side", "work-1", "work-4", "work-5", "work-6"]
          and [r["name"] for r in rows if r["current"]] == ["work-6"] and all(r["turns"] == 0 for r in rows), rows)
    th.select(root, {"name": "other", "kind": "env", "pid": None, "start": None}, "+")
    check("the listing of every scope has the other scope's thread too",
          "other-1" in [r["name"] for r in th.listing(root, ENV, every=True)]
          and "other-1" not in [r["name"] for r in th.listing(root, ENV)])
    root = fresh()
    with multiprocessing.get_context("fork").Pool(20) as pool:
        names = pool.map(_plus, [root] * 20)
    check("twenty -t + at the same time get twenty different numbers",
          sorted(names, key=lambda n: int(n.split("-")[1])) == ["work-%d" % n for n in range(1, 21)], sorted(names))


class Chat:
    """A test device, a home, and a run-time directory of its own for the threads."""

    def __init__(self, reply="fine", scope="test", **templates):
        from test_shared_flags import Unit
        self.u = Unit(reply=reply, **templates)
        self.dev, self.cwd = self.u.dev, self.u.cwd
        self.run = os.path.join(self.u.h.root, "run")
        os.mkdir(self.run, 0o700)
        self.u.env.pop("TMUX", None)
        self.u.env.update(XDG_RUNTIME_DIR=self.run, TTT_CHAT_SCOPE=scope,
                          XDG_STATE_HOME=os.path.join(self.u.h.root, "state"))
        self.root = os.path.join(self.run, "ttt", "chat")

    def ttt(self, *argv, stdin="", **env):
        return self.u.ttt(*argv, stdin=stdin, **env)

    def file(self, name="test-1"):
        return os.path.join(self.root, "threads", name + ".jsonl")

    def lines(self, name="test-1"):
        with open(self.file(name)) as f:
            return [json.loads(x) for x in f.read().split("\n") if x]

    def sent(self):
        """The messages of every chat request, without a system message's text."""
        import test_options as to
        return [[(m["role"], m["content"]) for m in c["body"]["messages"]] for c in to.chats(self.dev)]


def thread():
    import fcntl
    import signal
    import subprocess
    import time
    c = Chat()
    r1 = c.ttt("chat", "what is a list?")
    r2 = c.ttt("chat", "and a tuple?")
    check("the answer of a chat call is on stdout", (r1[0], r1[1]) == (0, "fine\n") and r2[0] == 0, (r1, r2))
    sent = c.sent()
    check("the second call sends the first turn again, then the new message",
          len(sent) == 2 and sent[0] == [("user", "what is a list?")]
          and sent[1] == [("user", "what is a list?"), ("assistant", "fine"), ("user", "and a tuple?")], sent)
    lines = c.lines()
    check("the thread file holds the header and the two turns",
          lines[0].get("ttt_chat") == 1 and lines[0].get("scope") == "test"
          and [(x["role"], x["content"]) for x in lines if "role" in x]
          == [("user", "what is a list?"), ("assistant", "fine"), ("user", "and a tuple?"), ("assistant", "fine")]
          and all(x.get("finish") == "stop" for x in lines if x.get("role") == "assistant"), lines)
    check("the thread file and the store are for the owner only",
          mode(c.file()) == 0o600 and mode(c.root) == 0o700, (oct(mode(c.file())), oct(mode(c.root))))
    check("the first call says on stderr which thread it made", "test-1" in r1[2] and "test-1" not in r2[2], (r1[2], r2[2]))
    r = c.ttt("chat", "one", "two", "three")
    check("all the words of the command line are the message", r[0] == 0 and c.sent()[-1][-1] == ("user", "one two three"),
          (r, c.sent()[-1][-1:]))
    r = c.ttt("chat", "--", "clear", "the", "cache")
    check("after --, the words are the message, whatever they are",
          r[0] == 0 and c.sent()[-1][-1] == ("user", "clear the cache"), (r, c.sent()[-1][-1:]))
    r = c.ttt("chat", stdin="from a pipe\n")
    check("a message can come from stdin", r[0] == 0 and c.sent()[-1][-1][1].strip() == "from a pipe", (r, c.sent()[-1][-1:]))
    with open(os.path.join(c.cwd, "a.txt"), "w") as f:
        f.write("first file")
    with open(os.path.join(c.cwd, "b.txt"), "w") as f:
        f.write("second file")
    n = len(c.sent())
    r = c.ttt("chat", "--file", "a.txt", "--file", "b.txt")
    check("two --file values make one message, not two turns",
          r[0] == 0 and len(c.sent()) == n + 1 and "first file" in c.sent()[-1][-1][1]
          and "second file" in c.sent()[-1][-1][1], (r, c.sent()[-1][-1:]))
    r = c.ttt("-q", "chat", "--text", "quiet one")
    check("a flag before the command, and --text, work as on the other commands",
          r[0] == 0 and c.sent()[-1][-1] == ("user", "quiet one"), r)
    r = c.ttt("chat", "-t", "+side", "a new topic")
    check("-t +side starts a thread: one message sent, and both thread names on stderr",
          r[0] == 0 and c.sent()[-1] == [("user", "a new topic")] and "side" in r[2] and "test-1" in r[2], r)
    r = c.ttt("chat", "-q", "-t+", "x")
    check("-q hides the line about a new thread; -t+ needs no space",
          r[0] == 0 and r[2] == "" and os.path.exists(c.file("test-2")), r)
    r = c.ttt("chat", "-t", "-", "back")
    check("-t - goes back to the thread before", r[0] == 0 and c.sent()[-1] == [("user", "a new topic"), ("assistant", "fine"),
                                                                             ("user", "back")], (r, c.sent()[-1]))
    r = c.ttt("chat", "--thread", "1", "again")
    check("--thread is the long form of -t", r[0] == 0 and c.sent()[-1][0] == ("user", "what is a list?"), r)
    n = len(c.dev.requests)
    r = c.ttt("chat", "-t", "nosuch", "x")
    check("a thread name that does not exist stops the call before the device is asked anything",
          r[0] == 2 and "-t +nosuch" in r[2] and len(c.dev.requests) == n and "Traceback" not in r[2], r)
    r = c.ttt("chat", "-t")
    check("-t with no value is a usage error", r[0] == 2 and "Traceback" not in r[2], r)

    c = Chat()
    c.ttt("chat", "one")
    before = open(c.file()).read()
    c.dev.errors = {"/chat/completions": ""}
    r = c.ttt("chat", "two")
    check("a call that the device fails leaves the thread as it was, and says so",
          r[0] != 0 and open(c.file()).read() == before and "unchanged" in r[2] and "Traceback" not in r[2], r)
    c.dev.errors = {}
    n = len(c.sent())
    with open(c.file(), "rb") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        r = c.ttt("chat", "three")
    check("a call on a thread that another call holds stops at once and sends nothing",
          r[0] == 1 and "in use" in r[2] and len(c.sent()) == n and open(c.file()).read() == before, r)
    with open(c.file(), "a") as f:
        f.write("garbage\n")
    r = c.ttt("chat", "four")
    check("a thread file with a broken line: one line on stderr, nothing sent, no traceback",
          r[0] == 1 and len(c.sent()) == n and "line 4" in r[2] and "Traceback" not in r[2]
          and len(r[2].strip().split("\n")) == 1, r)

    c = Chat()
    r = [c.ttt("prompt", "x"), c.ttt("prompt", "y")]
    check("ttt prompt has no memory, as before", [len(m) for m in c.sent()] == [1, 1] and not os.path.exists(c.root),
          (r, c.sent()))

    c = Chat()
    c.ttt("chat", "one")
    before = open(c.file()).read()
    c.dev.slow = ("chat/completions", 30)
    n = len(c.sent())
    with open(os.path.join(c.cwd, "stderr.txt"), "wb") as err:
        p = subprocess.Popen([td.TTT, "chat", "slow one"], env=c.u.env, cwd=c.cwd, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=err, start_new_session=True)
    end = time.time() + 30
    while time.time() < end and len(c.sent()) == n:
        time.sleep(0.1)
    arrived = len(c.sent()) == n + 1
    os.killpg(p.pid, signal.SIGINT)
    try:
        rc = p.wait(timeout=20)
    except subprocess.TimeoutExpired:
        p.kill()
        rc = "did not end"
    c.dev.slow = None
    check("ctrl-c during an answer: exit code 130, and the thread is as it was",
          arrived and rc == 130 and open(c.file()).read() == before, (arrived, rc))
    r = c.ttt("chat", "after the stop")
    check("after a ctrl-c the thread is free for the next call",
          r[0] == 0 and c.sent()[-1] == [("user", "one"), ("assistant", "fine"), ("user", "after the stop")], r)

    c = Chat()
    c.ttt("chat", "one")
    c.dev.slow = ("chat/completions", 3)
    n = len(c.sent())
    p = subprocess.Popen([td.TTT, "chat", "two"], env=c.u.env, cwd=c.cwd, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    end = time.time() + 30
    while time.time() < end and len(c.sent()) == n:
        time.sleep(0.1)
    os.unlink(c.file())
    rc = p.wait(timeout=30)
    check("a thread that is deleted during a call is not made again by the answer",
          not os.path.exists(c.file()), rc)


GROUPS = {g.__name__: g for g in (store, scope, select, thread)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, 0))
    sys.exit(1 if td.failed else 0)
