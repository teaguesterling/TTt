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
    here = th.scope_now({})
    check("outside tmux the scope is the session leader of the terminal",
          here["name"] == "t%d" % os.getsid(0) and here["kind"] == "leader" and here["pid"] == os.getsid(0)
          and here["start"], here)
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


GROUPS = {g.__name__: g for g in (store, scope, select)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, 0))
    sys.exit(1 if td.failed else 0)
