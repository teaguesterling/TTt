#!/usr/bin/env python3
"""Tools on the chat commands (plan C, stage C2).

    python3 tests/test_tools.py [group …]

Hermetic: a throwaway home and a fake device. Group `mcp` needs fastmcp in the
test Python; without it each case is skipped by name.
"""
import asyncio
import contextlib
import copy
import json
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
import test_options as to  # noqa: E402
import test_shared_flags as sf  # noqa: E402
from fakedevice import CHAT, FakeDevice  # noqa: E402
from test_device import check  # noqa: E402

BIN = os.path.join(os.path.dirname(HERE), "bin")
skipped = 0


def call(name, **args):
    """A scripted reply of the fake device: the model calls one tool."""
    return {"role": "assistant", "content": None,
            "tool_calls": [{"id": "c1", "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)}}]}


def fake():
    print("== the fake device: a reply can be a message with tool calls ==")
    dev = FakeDevice(running=[CHAT], reply=[call("echo", text="hi"), "done"]).start()

    def ask():
        req = urllib.request.Request(
            "http://%s/v1/chat/completions" % dev.addr,
            json.dumps({"model": CHAT, "messages": [{"role": "user", "content": "x"}]}).encode(),
            {"Content-Type": "application/json", "Authorization": "Bearer " + dev.key})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r)["choices"][0]["message"]

    first, second = ask(), ask()
    check("a dict entry of reply comes back as the message", first == call("echo", text="hi"), first)
    check("a str entry after it works as before", second.get("content") == "done", second)
    dev.stop()


class Part:
    def __init__(self, text=None):
        if text is not None:
            self.text = text


class Result:
    def __init__(self, *parts):
        self.content = [p if isinstance(p, Part) else Part(p) for p in parts]


class Session:
    """What the loop needs of an MCP client: call_tool. `tools` maps a name to a
    function of the arguments; it returns a Result, raises, or is a coroutine."""

    def __init__(self, **tools):
        self.tools, self.calls = tools, []

    async def call_tool(self, name, args):
        self.calls.append((name, args))
        got = self.tools[name](args)
        return await got if asyncio.iscoroutine(got) else got


def functions(*names):
    return [{"type": "function", "function": {"name": n, "description": n,
                                              "parameters": {"type": "object", "properties": {}}}}
            for n in names]


def tools_module():
    sys.path.insert(0, BIN)
    try:
        import tiinytools
        return tiinytools
    except ImportError:
        return None


def drive(tt, replies, session, names=("echo",), **kw):
    """Run the loop with scripted model replies. -> (answer, the messages of each chat request)."""
    seen, replies = [], list(replies)

    def chat(messages, funcs):
        seen.append(copy.deepcopy(messages))
        got = replies.pop(0) if len(replies) > 1 else replies[0]
        return {"message": got if isinstance(got, dict) else {"role": "assistant", "content": got}}

    kw.setdefault("max_steps", 12)
    kw.setdefault("limit", 8000)
    try:
        answer = asyncio.run(tt.loop(session, [{"role": "user", "content": "q"}], chat,
                                     functions(*names), **kw))
    except Exception as e:  # a failing case, not a crash of the test run
        return "raised %r" % e, seen
    return answer, seen


def tool_text(seen, n=-1):
    """The content of the tool messages in chat request n."""
    return [m["content"] for m in seen[n] if m.get("role") == "tool"] if seen else []


@contextlib.contextmanager
def environ(**values):
    old = dict(os.environ)
    for k in ("TTT_MAX_STEPS", "TTT_TOOL_CHARS", "TTT_TOOL_TIMEOUT", "TTT_CONFIG_SOURCES", "TTT_CONFIG"):
        os.environ.pop(k, None)
    os.environ.update(values)
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(old)


def loop():
    print("== the tool loop (bin/tiinytools.py) ==")
    tt = tools_module()
    check("bin/tiinytools.py can be imported", tt is not None)
    if tt is None:
        tt = type("Missing", (), {"__getattr__": lambda self, n: (_ for _ in ()).throw(AttributeError(n))})()
    echo = lambda a: Result("echo: " + a.get("text", ""))  # noqa: E731

    s = Session(echo=echo)
    answer, seen = drive(tt, [call("echo", text="hi"), "done"], s)
    check("a tool call, then text: the text is the answer", answer == "done", (answer, seen))
    check("the second request holds the tool message with the echo",
          len(seen) == 2 and tool_text(seen) == ["echo: hi"]
          and seen[1][-1].get("tool_call_id") == "c1", seen)

    s = Session(big=lambda a: Result("x" * 20000))
    answer, seen = drive(tt, [call("big"), "done"], s, names=("big",), limit=8000)
    check("a 20000-character result is cut at the limit, and a last line says how much was cut",
          tool_text(seen) == ["x" * 8000 + "\n[cut: 12000 more characters]"], [t[-60:] for t in tool_text(seen)])

    s = Session(pic=lambda a: Result("before", Part(), "after"))
    answer, seen = drive(tt, [call("pic"), "done"], s, names=("pic",))
    check("a part that is not text becomes the line [image omitted]",
          tool_text(seen) == ["before\n[image omitted]\nafter"], tool_text(seen))

    s = Session(none=lambda a: Result())
    answer, seen = drive(tt, [call("none"), "done"], s, names=("none",))
    check("an empty result is (no results)", tool_text(seen) == ["(no results)"], tool_text(seen))

    bad = call("echo")
    bad["tool_calls"][0]["function"]["arguments"] = "{not json"
    s = Session(echo=echo)
    answer, seen = drive(tt, [bad, "done"], s)
    check("arguments that are not JSON: the call is made with {}", s.calls == [("echo", {})] and answer == "done", s.calls)

    s = Session(echo=echo)
    answer, seen = drive(tt, [call("nope"), "done"], s)
    check("a tool that is not in the list gives the model a tool error, and the loop goes on",
          answer == "done" and s.calls == [] and tool_text(seen)[:1] and tool_text(seen)[0].startswith("tool error:")
          and "nope" in tool_text(seen)[0], (answer, tool_text(seen)))

    def boom(a):
        raise RuntimeError("boom")
    s = Session(echo=boom)
    answer, seen = drive(tt, [call("echo"), "done"], s)
    check("call_tool raises: tool error in the tool message, and the loop goes on",
          answer == "done" and tool_text(seen) == ["tool error: boom"], (answer, tool_text(seen)))

    s = Session(echo=lambda a: asyncio.sleep(5, Result("late")))
    began = time.time()
    answer, seen = drive(tt, [call("echo"), "done"], s, timeout=0.2)
    check("a call that is longer than the time limit: tool error, and the loop goes on at once",
          answer == "done" and time.time() - began < 3 and tool_text(seen)[:1]
          and tool_text(seen)[0].startswith("tool error:"), (answer, tool_text(seen), time.time() - began))

    s = Session(echo=echo)
    answer, seen = drive(tt, [call("echo", text="again")], s, max_steps=3)
    check("a tool call at every step, max_steps=3: 3 chat requests, and the answer is None",
          answer is None and len(seen) == 3, (answer, len(seen)))

    s = Session(echo=echo)
    answer, seen = drive(tt, [call("echo"), "done"], s, refuse=lambda name, args: "not that one")
    check("refuse gives a reason: the tool message is refused: REASON and the tool is not called",
          tool_text(seen) == ["refused: not that one"] and s.calls == [], (tool_text(seen), s.calls))

    s = Session(echo=lambda a: Result("/work/a.py " + "y" * 20))
    answer, seen = drive(tt, [call("echo"), "done"], s, rewrite=lambda text: text.replace("/work/", ""), limit=10)
    check("rewrite changes the text before the cut",
          tool_text(seen) == ["a.py yyyyy\n[cut: 15 more characters]"], tool_text(seen))

    told = []
    s = Session(echo=echo)
    drive(tt, [call("echo"), "done"], s, on_call=lambda name, seconds: told.append((name, seconds)))
    check("on_call gets the tool name and a time for each call",
          len(told) == 1 and told[0][0] == "echo" and isinstance(told[0][1], float), told)

    def said(fn, *args, **env):
        with environ(**env):
            try:
                return fn(*args)
            except Exception as e:
                return "%s: %s" % (type(e).__name__, e)

    src = "TTT_MAX_STEPS\t4\tgeneral\n"
    for what, got, names in (
            ("TTT_MAX_STEPS=x", said(lambda: tt.steps(), TTT_MAX_STEPS="x"), ("TTT_MAX_STEPS",)),
            ("TTT_TOOL_CHARS=0", said(lambda: tt.chars(), TTT_TOOL_CHARS="0"), ("TTT_TOOL_CHARS",)),
            ("TTT_TOOL_TIMEOUT=soon", said(lambda: tt.timeout(), TTT_TOOL_TIMEOUT="soon"), ("TTT_TOOL_TIMEOUT",)),
            ("--max-steps 0", said(lambda: tt.steps("0")), ("--max-steps",)),
            ("max_steps: -1 of an agent", said(lambda: tt.steps(None, "-1")), ("agent",)),
            ("tools.max_steps = x in the config file",
             said(lambda: tt.steps(), TTT_MAX_STEPS="x", TTT_CONFIG_SOURCES=src, TTT_CONFIG="/c/ttt/config"),
             ("tools.max_steps", "/c/ttt/config", "line 4"))):
        check("%s is a DeviceError that names its source" % what,
              isinstance(got, str) and got.startswith("DeviceError") and all(n in got for n in names), got)

    file5 = dict(TTT_MAX_STEPS="5", TTT_CONFIG_SOURCES=src)
    check("the step limit: the flag wins", said(lambda: tt.steps("2", "4"), TTT_MAX_STEPS="3") == 2)
    check("then the variable of the shell", said(lambda: tt.steps(None, "4"), TTT_MAX_STEPS="3") == 3)
    check("then the agent file, over the setting of the config file", said(lambda: tt.steps(None, "4"), **file5) == 4)
    check("then the setting of the config file", said(lambda: tt.steps(), **file5) == 5)
    check("then 12", said(lambda: tt.steps()) == 12)
    check("the cut is 8000 characters and the time limit 120 s with no setting",
          (said(lambda: tt.chars()), said(lambda: tt.timeout())) == (8000, 120))
    check("TTT_TOOL_CHARS and TTT_TOOL_TIMEOUT are read",
          (said(lambda: tt.chars(), TTT_TOOL_CHARS="50"), said(lambda: tt.timeout(), TTT_TOOL_TIMEOUT="7")) == (50, 7))


def settings():
    print("== the tools. settings of the ttt config file ==")
    u = sf.Unit()
    conf = os.path.join(u.h.root, ".config/ttt/config")

    def get(key, body, *front):
        sf.put(conf, body)
        return u.ttt(*front, "config", "get", key)

    body = ("tools.pass = OTHER_SECRET\ntools.pass = MY_*\ntools.deny = BAD_*\n"
            "tools.max_steps = 5\ntools.chars = 900\ntools.timeout = 30\n")
    for key, want in (("tools.pass", "OTHER_SECRET MY_*"), ("tools.deny", "BAD_*"),
                      ("tools.max_steps", "5"), ("tools.chars", "900"), ("tools.timeout", "30")):
        r = get(key, body)
        check("%s is read from the config file, with no warning" % key,
              r[0] == 0 and r[1] == want + "\n" and r[2] == "", r)
    r = get("tools.max_steps", "tools.nope = 1\ntools.max_steps = 4\n")
    check("tools.nope is a warning with the line number, and has no effect",
          r[0] == 0 and r[1] == "4\n" and "line 1" in r[2] and "tools.nope is not a setting" in r[2], r)
    r = get("tools.max_steps", "tools.max_steps = 3\ntools.max_steps = 5\n")
    check("a number key on two lines: the later line wins, with a warning that names both lines",
          r[0] == 0 and r[1] == "5\n" and "line 2" in r[2] and "line 1" in r[2], r)
    r = get("tools.pass", "tools.pass = A\ndevice.kitchen.tools.pass = B\n")
    check("a list key of another device does not count", r[0] == 0 and r[1] == "A\n", r)
    r = u.ttt("config", "keys")
    check("ttt config keys lists the five tools. settings",
          r[0] == 0 and all(("tools." + k) in r[1] for k in ("pass", "deny", "max_steps", "chars", "timeout")), r)


GROUPS = {g.__name__: g for g in (fake, loop, settings)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, skipped))
    sys.exit(1 if td.failed else 0)
