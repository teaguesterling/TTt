#!/usr/bin/env python3
"""Tools on the chat commands (plan C, stage C2).

    python3 tests/test_tools.py [group …]

Hermetic: a throwaway home and a fake device. Group `mcp` needs fastmcp in the
test Python; without it each case is skipped by name.
"""
import asyncio
import contextlib
import copy
import io
import json
import os
import shutil
import subprocess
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
    sf.put(conf, "")
    for key in ("tools.max_steps", "tools.chars", "tools.timeout"):
        r = u.ttt("config", "set", key, "0")
        check("config set %s 0: exit 2, and nothing is written" % key,
              r[0] == 2 and "above 0" in r[2] and open(conf).read() == "", (r, open(conf).read()))
    r = u.ttt("config", "set", "tools.max_steps", "3")
    check("config set tools.max_steps 3 is written", r[0] == 0 and "tools.max_steps = 3" in open(conf).read(), r)
    r = u.ttt("config", "set", "volume", "0")
    check("config set volume 0 is still taken: 0 is a volume", r[0] == 0, r)
    sf.put(conf, "")
    for key in ("tools.pass", "tools.deny"):
        r = u.ttt("config", "set", key, "A,B")
        check("config set %s A,B: exit 2 with the way to write a list, and nothing is written" % key,
              r[0] == 2 and "comma" in r[2] and open(conf).read() == "", (r, open(conf).read()))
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


SECRETS = ("TIINY_AUTH_KEY", "TIINY_API_KEY", "TIINY_KEY", "TIINY_TOKEN", "TIINY_TOKEN_FILE",
           "TIINY_MAIN_PASSWORD", "TIINY_HOST", "WOOLLAMA_URL", "TTT_X", "TL_Y", "OTHER_SECRET")
# The test home sets these two to reach the fake device: their names are checked, not replaced.
LIVE = ("TIINY_AUTH_KEY", "TIINY_HOST")
ECHO = os.path.join(HERE, "mcp_echo.py")


def fast_python():
    """A Python that has fastmcp: this one, else the one behind squackit. None: no such."""
    probe = "import sys; sys.version_info >= (3, 11) or sys.exit(1); from fastmcp import Client"
    found = shutil.which("squackit")
    behind = ""
    if found:
        with open(found, errors="replace") as f:
            first = f.readline()
        behind = first[2:].split()[0] if first.startswith("#!") and "python" in first else ""
    for py in (sys.executable, behind):
        if py and subprocess.run([py, "-c", probe], capture_output=True,
                                 env=dict(os.environ, FASTMCP_ENV_FILE="/dev/null")).returncode == 0:
            return py
    return None


class Tools(sf.Unit):
    """A unit with MCP files in its work folder and in the config directory."""

    def __init__(self, reply="fine", py=None):
        super().__init__(reply=reply)
        self.py = py or "/usr/bin/python3"
        self.pids = os.path.join(self.h.root, "pids")
        if py:
            self.env["TTT_CODE_PY"] = py
        self.conf = os.path.join(self.h.root, ".config/ttt/config")

    def mcp(self, name="echo", server="echo", where="work", env=None, body=None):
        """Write an MCP file -> its path. where: work (the current folder) or config (by name)."""
        folder = self.cwd if where == "work" else os.path.join(self.h.root, ".config/ttt/mcp")
        entry = {"command": self.py, "args": [ECHO, self.pids]}
        if env:
            entry["env"] = env
        text = body if body is not None else json.dumps({"mcpServers": {server: entry}})
        return sf.put(os.path.join(folder, name + ".json"), text)

    def tool_messages(self, n=-1):
        c = to.chats(self.dev)
        return [m["content"] for m in c[n]["body"]["messages"] if m.get("role") == "tool"] if c else []

    def offered(self, n=0):
        """The names of the tools in chat request n."""
        c = to.chats(self.dev)
        return [f["function"]["name"] for f in (c[n]["body"].get("tools") or [])] if c else []

    def left(self):
        """The pids of the pid file that are still alive."""
        alive = []
        if os.path.exists(self.pids):
            for pid in open(self.pids).read().split():
                try:
                    os.kill(int(pid), 0)
                    with open("/proc/%s/stat" % pid) as f:
                        if f.read().split(") ")[-1][:1] != "Z":
                            alive.append(pid)
                except (OSError, ValueError):
                    pass
        return alive


def mcpfile():
    print("== MCP files and the environment of a tool server (no fastmcp needed) ==")
    tt = tools_module()
    u = Tools()
    one = u.mcp("one", "alpha")
    two = u.mcp("two", "beta")
    again = u.mcp("again", "alpha")

    def read(*paths):
        try:
            return tt.read_mcp(list(paths))
        except Exception as e:
            return "%s: %s" % (type(e).__name__, e)

    got = read(one, two)
    check("two files with different servers give one map with both",
          isinstance(got, dict) and sorted(got.get("mcpServers", {})) == ["alpha", "beta"], got)
    got = read(one, again)
    check("the same server name in two files is a ValueError that names the server and a file",
          isinstance(got, str) and got.startswith("ValueError") and "alpha" in got and "again.json" in got, got)
    bad = sf.put(os.path.join(u.cwd, "bad.json"), "{not json")
    got = read(bad)
    check("a file that is not JSON is a ValueError that names the file",
          isinstance(got, str) and got.startswith("ValueError") and "bad.json" in got, got)
    empty = sf.put(os.path.join(u.cwd, "empty.json"), '{"servers": {}}')
    got = read(empty)
    check("a file with no mcpServers map is a ValueError that names the file",
          isinstance(got, str) and got.startswith("ValueError") and "empty.json" in got and "mcpServers" in got, got)

    everything = {n: "value-of-" + n for n in SECRETS}

    def senv(own=None, **settings):
        with environ(**settings):
            try:
                return tt.server_env(dict(everything), own or {})
            except Exception as e:
                return "%s: %s" % (type(e).__name__, e)

    check("with no setting, a server gets none of the person's variables", senv() == {}, senv())
    got = senv(TTT_TOOLS_PASS="OTHER_SECRET TIINY_*")
    check("tools.pass names OTHER_SECRET and TIINY_*: only OTHER_SECRET goes",
          got == {"OTHER_SECRET": "value-of-OTHER_SECRET"}, got)
    got = senv(TTT_TOOLS_PASS="OTHER_SECRET", TTT_TOOLS_DENY="OTHER_*")
    check("tools.deny wins over tools.pass", got == {}, got)
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        got = senv({"MODE": "fast", "TTT_X": "hidden-value"})
    check("a server's own env map: MODE stays and TTT_X goes", got == {"MODE": "fast"}, got)
    check("one stderr line names TTT_X and not its value",
          err.getvalue().count("\n") == 1 and "TTT_X" in err.getvalue() and "hidden-value" not in err.getvalue(),
          err.getvalue())
    got = read(u.mcp("withenv", "gamma", env={"MODE": "fast"}))
    check("read_mcp puts the environment under the server's env",
          isinstance(got, dict) and got["mcpServers"]["gamma"].get("env") == {"MODE": "fast"}, got)

    def quiet(u):
        return [q["path"] for q in u.dev.requests]

    u = Tools()
    u.mcp("echo")
    r = u.ttt("ask", "-M", "nope", "hi")
    check("-M NAME with no such file: exit 2, the places are named, no device request",
          r[0] == 2 and "nope" in r[2] and "mcp" in r[2] and quiet(u) == [], (r, quiet(u)))
    r = u.ttt("ask", "-M", "./missing.json", "hi")
    check("-M PATH with no such file: exit 2, no device request", r[0] == 2 and "missing.json" in r[2] and quiet(u) == [], r)
    sf.put(os.path.join(u.cwd, "bad.json"), "{not json")
    r = u.ttt("ask", "-M", "./bad.json", "hi")
    check("-M with a file that is not JSON: exit 2, no device request",
          r[0] == 2 and "bad.json" in r[2] and "Traceback" not in r[2] and quiet(u) == [], r)
    sf.put(os.path.join(u.cwd, "empty.json"), "{}")
    r = u.ttt("ask", "-M", "./empty.json", "hi")
    check("-M with a file that has no mcpServers: exit 2, no device request",
          r[0] == 2 and "mcpServers" in r[2] and quiet(u) == [], r)
    u.mcp("twin")
    r = u.ttt("ask", "-M", "./echo.json", "--mcp", "./twin.json", "hi")
    check("the same server name in two -M files: exit 2, and the message names the server",
          r[0] == 2 and "echo" in r[2] and "twin.json" in r[2] and quiet(u) == [], r)
    u.mcp("held", where="config")
    u.agent("helper", "---\nmcp: held\n---\nUse the tools.\n")
    r = u.ttt("ask", "-A", "helper", "-M", "./echo.json", "hi")
    check("the same server name in a -M file and in the agent's: exit 2",
          r[0] == 2 and "echo" in r[2] and quiet(u) == [], r)
    r = u.ttt("ask", "-M", "./echo.json", "hi")
    check("a Python with no fastmcp and no TTT_CODE_PY: exit 3 with the hint, no device request",
          r[0] == 3 and "fastmcp" in r[2] and "TTT_CODE_PY" in r[2] and quiet(u) == [], r)
    r = u.ttt("say", "-M", "./echo.json", "hi")
    check("ttt say -M: exit 2, -M is for the chat commands",
          r[0] == 2 and "-M" in r[2] and "chat commands" in r[2] and quiet(u) == [], r)
    r = u.ttt("prompt", "hi", "--max-steps", "2")
    check("--max-steps with no tools: exit 2, the flag is for a command that runs tools",
          r[0] == 2 and "--max-steps" in r[2] and "tools" in r[2] and quiet(u) == [], r)
    r = u.ttt("decide", "which", "--option", "a", "--option", "b", "--max-steps", "2")
    check("--max-steps on decide with no tools: exit 2", r[0] == 2 and "--max-steps" in r[2] and quiet(u) == [], r)
    r = u.ttt("ask", "-M", "./echo.json", "--max-steps", "0", "hi")
    check("--max-steps 0: exit 2", r[0] == 2 and "--max-steps" in r[2] and quiet(u) == [], r)
    sf.files(u)
    for words in (["code", "hi"], ["review", "a.py"], ["judge", "rub.txt", "cand.txt"],
                  ["decide", "which", "--option", "a", "--option", "b", "--route", "r"]):
        for flag in (["-M", "./echo.json"], ["--max-steps", "2"]):
            r = u.ttt(*words, *flag, TTT_VIA_WOOLLAMA="1")
            check("TTT_VIA_WOOLLAMA=1 with %s on %s: exit 2, and the message names the variable" % (flag[0], words[0]),
                  r[0] == 2 and "TTT_VIA_WOOLLAMA" in r[2] and quiet(u) == [], r)
    r = u.ttt("status", "-M", "x")
    check("status keeps -M as a word of the vendor CLI", "chat commands" not in r[2], r)


def mcp():
    global skipped
    print("== -M: tools from an MCP file, on the chat commands ==")
    py = fast_python()

    def case(name, fn):
        """Run fn() -> (ok, detail); without fastmcp the case is skipped by name."""
        global skipped
        if not py:
            skipped += 1
            print("  skip  %s (no fastmcp in the test Python or behind squackit)" % name)
            return
        try:
            ok, detail = fn()
        except Exception as e:  # a failing case, not a crash of the run
            ok, detail = False, "raised %r" % e
        check(name, ok, detail)

    def unit(reply, **kw):
        u = Tools(reply=reply, py=py)
        u.mcp("echo")
        sf.files(u)
        return u

    def plain():
        u = unit([call("echo", text="hi"), "the final text"])
        r = u.ttt("ask", "-M", "./echo.json", "say hi")
        return (r[0] == 0 and r[1] == "the final text\n" and "echo" in u.offered()
                and u.tool_messages() == ["echo: hi"]), (r, u.offered(), u.tool_messages())
    case("ask -M FILE: the final text on stdout; the device saw the tool list and the tool message", plain)

    def by_name():
        u = unit([call("echo", text="hi"), "the final text"])
        u.mcp("kept", where="config")
        r = u.ttt("ask", "--mcp", "kept", "say hi")
        return r[0] == 0 and r[1] == "the final text\n" and u.tool_messages() == ["echo: hi"], r
    case("ask --mcp NAME: a file of the config directory", by_name)

    for cmd, words, final, shown in (
            ("prompt", ["prompt", "hi"], "the final text", "the final text"),
            ("code", ["code", "hi"], "the final text", "the final text"),
            ("review", ["review", "a.py"], "the final text", "the final text"),
            ("judge", ["judge", "rub.txt", "cand.txt"], "the final text", "the final text"),
            ("options", ["options", "hi"], to.ANSWER, "Lentil soup"),
            ("decide", ["decide", "which", "--option", "a", "--option", "b"], sf.PICK, "a"),
            ("dialog", ["dialog", "hi", "--via", "terminal"], "the final text", "")):
        def shaped(words=words, final=final, shown=shown):
            u = unit([call("echo", text="hi"), final])
            u0 = unit(final)
            base = u0.ttt(*words)
            r = u.ttt(*words, "-M", "./echo.json")
            return (r[0] == base[0] == 0 and shown in r[1] and r[1] == base[1]
                    and u.tool_messages() == ["echo: hi"] and "echo" in u.offered()), (r, base[:2], u.tool_messages())
        case("%s -M: the command's own output, built from the final text" % cmd, shaped)

    def no_secret():
        u = unit([call("env"), "done"])
        r = u.ttt("ask", "-M", "./echo.json", "x", **{n: "SECRET-" + n for n in SECRETS if n not in LIVE})
        got = "\n".join(u.tool_messages())
        return (r[0] == 0 and "PATH=" in got and "SECRET-" not in got and u.dev.key not in got
                and not any(n + "=" in got for n in SECRETS)), (r, got[:600])
    case("a call to env: the server has none of the credential names, OTHER_SECRET, or a key value", no_secret)

    def passed():
        u = unit([call("env"), "done"])
        sf.put(u.conf, "tools.pass = OTHER_SECRET\ntools.pass = TIINY_*\n")
        r = u.ttt("ask", "-M", "./echo.json", "x", **{n: "SECRET-" + n for n in SECRETS if n not in LIVE})
        got = "\n".join(u.tool_messages())
        return (r[0] == 0 and "OTHER_SECRET=SECRET-OTHER_SECRET" in got
                and not any(line.startswith(("TIINY_", "WOOLLAMA", "TTT_", "TL_")) for line in got.splitlines())), (r, got[:600])
    case("tools.pass = OTHER_SECRET: the server has it, and no TIINY_, WOOLLAMA, TTT_ or TL_ name", passed)

    def verbose():
        u = unit([call("echo", text="private words"), "done"])
        r = u.ttt("-v", "ask", "-M", "./echo.json", "x")
        lines = [ln for ln in r[2].splitlines() if "tool echo" in ln]
        return (r[0] == 0 and len(lines) == 1 and " s" in lines[0] and "private words" not in r[2]
                and "echo: private" not in r[2]), r
    case("-v: one stderr line for each call with the tool name and a time; no argument or result text", verbose)

    def silent():
        u = unit([call("echo", text="hi"), "done"])
        r = u.ttt("ask", "-M", "./echo.json", "x")
        return r[0] == 0 and "tool echo" not in r[2], r
    case("no -v: no tool line", silent)

    def large():
        u = unit([call("big", n=20000), "done"])
        r = u.ttt("ask", "-M", "./echo.json", "x")
        return r[0] == 0 and u.tool_messages() == ["x" * 8000 + "\n[cut: 12000 more characters]"], (r, [m[-50:] for m in u.tool_messages()])
    case("a call to big(20000): 8000 characters and the cut line", large)

    def late():
        u = unit([call("wait", seconds=30), "the next text"])
        began = time.time()
        r = u.ttt("ask", "-M", "./echo.json", "x", TTT_TOOL_TIMEOUT="1")
        took = time.time() - began
        msgs = u.tool_messages()
        time.sleep(0.5)
        return (r[0] == 0 and r[1] == "the next text\n" and msgs[:1] and msgs[0].startswith("tool error:")
                and took < 20 and u.left() == []), (r, msgs, took, u.left())
    case("a call to wait(30) with TTT_TOOL_TIMEOUT=1: tool error, the model's next text, exit 0, "
         "and no server or child process is left", late)

    def dead():
        u = unit([call("die"), "after the death"])
        r = u.ttt("ask", "-M", "./echo.json", "x")
        msgs = u.tool_messages()
        time.sleep(0.5)
        return (r[0] in (0, 1) and "Traceback" not in r[2] and (r[1] + r[2]).strip() != ""
                and msgs[:1] and msgs[0].startswith("tool error:") and u.left() == []), (r, msgs, u.left())
    case("a call to die(): the run ends with a message and no traceback; no server process is left", dead)

    def not_a_server():
        u = unit(["never asked"])
        u.mcp("echo", body=json.dumps({"mcpServers": {"echo": {"command": "/bin/echo", "args": ["junk"]}}}))
        r = u.ttt("ask", "-M", "./echo.json", "x")
        lines = [ln for ln in r[2].splitlines() if ln.strip()]
        return (r[0] == 1 and "Traceback" not in r[2] and len(lines) == 1 and lines[0].startswith("ttt ask:")
                and not to.chats(u.dev)), (r, lines[:3])
    case("a program that is not an MCP server: exit 1, one line of ttt on stderr, no traceback", not_a_server)

    def slow_start():
        u = unit(["never asked"])
        u.mcp("echo", env={"ECHO_START_WAIT": "600"})
        began = time.time()
        r = u.ttt("ask", "-M", "./echo.json", "x", TTT_TOOL_TIMEOUT="2")
        took = time.time() - began
        time.sleep(0.5)
        return (r[0] == 1 and took < 20 and "did not start" in r[2] and "Traceback" not in r[2]
                and not to.chats(u.dev) and u.left() == []), (r, took, u.left())
    case("a server that does not come up, TTT_TOOL_TIMEOUT=2: exit 1 with a message within the limit, "
         "the model is not asked, and no server process is left", slow_start)

    def grandchild():
        u = unit([call("child"), "done"])
        r = u.ttt("ask", "-M", "./echo.json", "x")
        time.sleep(0.5)
        return r[0] == 0 and r[1] == "done\n" and u.left() == [], (r, u.left())
    case("a tool that starts a child process which stays: after the run, no child is left", grandchild)

    def gone(u, seconds=8):
        """Wait until no process of the pid file is left -> what is left."""
        end = time.time() + seconds
        while u.left() and time.time() < end:
            time.sleep(0.2)
        return u.left()

    def stubborn():
        u = unit([call("stubborn"), "done"])
        r = u.ttt("ask", "-M", "./echo.json", "x")
        return r[0] == 0 and r[1] == "done\n" and gone(u) == [], (r, u.left())
    case("a tool that starts a child process which ignores SIGTERM: after the run, no child is left", stubborn)

    def slow_start_child():
        u = unit(["never asked"])
        u.mcp("echo", env={"ECHO_START_WAIT": "600", "ECHO_START_CHILD": "1"})
        r = u.ttt("ask", "-M", "./echo.json", "x", TTT_TOOL_TIMEOUT="2")
        return r[0] == 1 and "did not start" in r[2] and gone(u) == [], (r, u.left())
    case("a server that does not come up and has a child which ignores SIGTERM: nothing is left", slow_start_child)

    def ctrl_c():
        u = unit([call("stubborn"), call("wait", seconds=60), "never"])
        p = subprocess.Popen([td.TTT, "ask", "-M", "./echo.json", "x"], env=u.env, cwd=u.cwd,
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             start_new_session=True)
        end = time.time() + 40      # the server, the stubborn child, the child of wait
        while time.time() < end and not (os.path.exists(u.pids) and len(open(u.pids).read().split()) >= 3):
            time.sleep(0.2)
        started = open(u.pids).read().split() if os.path.exists(u.pids) else []
        os.killpg(p.pid, 2)         # ctrl-c goes to the whole group
        try:
            p.wait(timeout=20)
        except subprocess.TimeoutExpired:
            p.kill()
        return len(started) >= 3 and gone(u) == [], (started, u.left(), p.returncode)
    case("ctrl-c in the middle of a tool call, with a child which ignores SIGINT and SIGTERM: nothing is left", ctrl_c)

    def interrupted(send, ignored=()):
        """ttt in the middle of a tool call, with a stubborn child; `send(p)` interrupts
        it -> (what had started, what is left, the exit code). ttt starts with the
        signals of `ignored` set to ignore, as a background job of a script has SIGINT."""
        import signal

        def ignore():
            for signum in ignored:
                signal.signal(signum, signal.SIG_IGN)
        u = unit([call("stubborn"), call("wait", seconds=60), "never"])
        # stderr to a file, not a pipe: a program that the run leaves keeps a pipe open,
        # and a read of it would not end.
        errfile = os.path.join(u.cwd, "stderr.txt")
        with open(errfile, "wb") as err:
            p = subprocess.Popen([td.TTT, "ask", "-M", "./echo.json", "x"], env=u.env, cwd=u.cwd,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err,
                                 start_new_session=True, preexec_fn=ignore)
        end = time.time() + 40
        while time.time() < end and not (os.path.exists(u.pids) and len(open(u.pids).read().split()) >= 3):
            time.sleep(0.2)
        started = open(u.pids).read().split() if os.path.exists(u.pids) else []
        send(p)
        try:
            p.wait(timeout=20)
        except subprocess.TimeoutExpired:
            p.kill()
        interrupted.err = open(errfile, encoding="utf-8", errors="replace").read()
        left = gone(u)
        if left:                    # the test's own cleanup: what the run left behind
            for pid in left:
                try:
                    os.kill(int(pid), 9)
                except (OSError, ValueError):
                    pass
        return started, left, p.returncode

    def sigint_alone():
        started, left, code = interrupted(lambda p: os.kill(p.pid, 2))
        return len(started) >= 3 and left == [] and code == 130, (started, left, code)
    case("a SIGINT to the ttt process alone, in the middle of a tool call: exit 130 and nothing is left",
         sigint_alone)

    def says_it_waits():
        started, left, code = interrupted(lambda p: os.kill(p.pid, 2))
        lines = [ln for ln in interrupted.err.splitlines() if "clean-up" in ln]
        return (len(started) >= 3 and len(lines) == 1 and lines[0].startswith("ttt ask:")
                and "8 s" in lines[0]), (lines, interrupted.err[-300:])
    case("ctrl-c with tools: one line on stderr says that ttt waits for the clean-up, 8 s at most",
         says_it_waits)

    def ended_by(signum, group):
        def run():
            send = (lambda p: os.killpg(p.pid, signum)) if group else (lambda p: os.kill(p.pid, signum))
            started, left, code = interrupted(send)
            return len(started) >= 3 and left == [] and code in (-signum, 128 + signum), (started, left, code)
        return run
    for name, signum in (("SIGTERM", 15), ("SIGHUP", 1)):
        case("a %s to the ttt process alone, in the middle of a tool call: ttt ends by it and nothing is left"
             % name, ended_by(signum, False))
        case("a %s to the group of ttt, as a closed terminal sends SIGHUP: nothing is left" % name
             if signum == 1 else "a %s to the group of ttt: nothing is left" % name, ended_by(signum, True))

    def background(signum):
        def run():
            started, left, code = interrupted(lambda p: os.kill(p.pid, signum), ignored=(2,))
            return len(started) >= 3 and left == [] and code in (-signum, 128 + signum), (started, left, code)
        return run
    for name, signum in (("SIGTERM", 15), ("SIGHUP", 1)):
        case("with SIGINT set to ignore (a background job), a %s to the ttt process alone: nothing is left"
             % name, background(signum))

    def early():
        """The signal comes while the runner is being started: no traceback, and ttt
        ends by the signal."""
        code = ("import os, signal, subprocess, sys\n"
                "sys.path.insert(0, %r)\n"
                "real = subprocess.Popen\n"
                "class Popen(real):\n"
                "    def __init__(self, *a, **k):\n"
                "        super().__init__(*a, **k)\n"
                "        os.kill(os.getpid(), signal.SIGTERM)\n"
                "subprocess.Popen = Popen\n"
                "import tiinylib\n"
                "tiinylib.tools_answer([{'role': 'user', 'content': 'x'}], 10)\n"
                % os.path.dirname(td.TTT))
        u = unit(["never"])
        r = subprocess.run([sys.executable, "-c", code], env=dict(u.env, TTT_TOOLS_PY=u.py),
                           cwd=u.cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        return r.returncode == -15 and "Traceback" not in r.stderr, (r.returncode, r.stderr[-300:])
    case("a SIGTERM while the tool runner is being started: ttt ends by it, with no traceback", early)

    def no_request():
        """The runner whose ttt ended before it sent the request: stdin is empty."""
        u = unit(["never"])
        r = subprocess.run([u.py, os.path.join(os.path.dirname(td.TTT), "tiiny-chat.py"), "--who", "ask"],
                           env=u.env, cwd=u.cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=60)
        return r.returncode == 1 and r.stdout == "" and r.stderr == "", (r.returncode, r.stderr[-200:])
    case("the tool runner with an empty stdin (its ttt has ended): exit 1 and no output, no traceback",
         no_request)

    def nohup():
        import signal
        u = unit([call("wait", seconds=4), "done"])
        p = subprocess.Popen([td.TTT, "ask", "-M", "./echo.json", "x"], env=u.env, cwd=u.cwd,
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             start_new_session=True,
                             preexec_fn=lambda: signal.signal(signal.SIGHUP, signal.SIG_IGN))
        end = time.time() + 40
        while time.time() < end and not (os.path.exists(u.pids) and len(open(u.pids).read().split()) >= 2):
            time.sleep(0.2)
        os.killpg(p.pid, 1)
        try:
            out = p.communicate(timeout=40)[0]
        except subprocess.TimeoutExpired:
            p.kill()
            out = b""
        return p.returncode == 0 and out == b"done\n" and gone(u) == [], (p.returncode, out, u.left())
    case("with SIGHUP set to ignore (nohup), a SIGHUP in the middle of a tool call does not end the run", nohup)

    def ctrl_c_twice():
        def send(p):
            os.killpg(p.pid, 2)
            time.sleep(0.5)
            try:
                os.killpg(p.pid, 2)
            except OSError:
                pass
        started, left, code = interrupted(send)
        return len(started) >= 3 and left == [], (started, left, code)
    case("ctrl-c two times within a second, in the middle of a tool call: nothing is left", ctrl_c_twice)

    def limit():
        u = unit([call("echo", text="again")])
        r = u.ttt("ask", "-M", "./echo.json", "x", TTT_MAX_STEPS="2")
        lines = [ln for ln in r[2].splitlines() if ln.strip()]
        return r[0] == 1 and r[1] == "" and len(lines) == 1 and len(to.chats(u.dev)) == 2, (r, len(to.chats(u.dev)))
    case("a tool call at every step, TTT_MAX_STEPS=2: exit 1, one line on stderr", limit)

    def both():
        u = unit([call("echo_echo", text="hi"), "done"])
        u.mcp("held", server="held", where="config")
        u.agent("helper", "---\nmcp: held\n---\nUse the tools.\n")
        r = u.ttt("ask", "-A", "helper", "-M", "./echo.json", "x")
        names = u.offered()
        return (r[0] == 0 and any(n.startswith("echo") for n in names) and any(n.startswith("held") for n in names)
                and len(names) == 14), (r, names)
    case("an agent with mcp: and a -M file: the tools of both servers are in the request", both)

    def steps_of(u):
        return len(to.chats(u.dev))

    def agent_limit():
        u = unit([call("echo", text="again")])
        u.mcp("held", where="config")
        u.agent("one", "---\nmcp: held\nmax_steps: 1\n---\nUse the tools.\n")
        r1 = u.ttt("ask", "-A", "one", "x")
        n1 = steps_of(u)
        r2 = u.ttt("ask", "-A", "one", "x", TTT_MAX_STEPS="2")
        n2 = steps_of(u) - n1
        r3 = u.ttt("ask", "-A", "one", "--max-steps", "3", "x", TTT_MAX_STEPS="2")
        n3 = steps_of(u) - n1 - n2
        return (n1, n2, n3) == (1, 2, 3) and r1[0] == r2[0] == r3[0] == 1, (n1, n2, n3, r1, r3)
    case("an agent with max_steps: 1 gives one step; TTT_MAX_STEPS=2 gives two; --max-steps 3 gives three", agent_limit)

    def decide_limit():
        u = unit([call("echo", text="again")])
        r = u.ttt("decide", "which", "--option", "a", "--option", "b", "-M", "./echo.json", "--max-steps", "2")
        return r[0] == 1 and steps_of(u) == 2 and "Traceback" not in r[2], (r, steps_of(u))
    case("decide -M --max-steps 2: two steps, exit 1, no traceback", decide_limit)

    def options_retry():
        u = unit([call("echo", text="hi"), "not a list", to.ANSWER])
        r = u.ttt("options", "hi", "-M", "./echo.json")
        return r[0] == 0 and "Lentil soup" in r[1], r
    case("options -M: a bad answer gets one more try", options_retry)

    def system_first():
        u = unit([call("echo", text="hi"), "done"])
        u.mcp("held", where="config")
        u.agent("terse", "---\nmcp: held\n---\nAnswer in one word.\n")
        r = u.ttt("review", "a.py", "-A", "terse")
        msgs = to.chats(u.dev)[-1]["body"]["messages"]
        system = [m["content"] for m in msgs if m["role"] == "system"]
        return (r[0] == 0 and len(system) == 1 and system[0].startswith("Answer in one word.")
                and "FIRST-PASS" in system[0]), (r, system[:1])
    case("review with an agent that has tools: one system message, the agent's body first", system_first)


def codesteps():
    global skipped
    print("== --max-steps on ask --code ==")
    squackit = shutil.which("squackit")
    if not squackit:
        skipped += 1
        print("  skip  --max-steps 2 on ask --code (no squackit)")
        return
    import test_ask_code_sandbox as sb
    h, proj = sb.project()
    again = call("project_overview")
    dev = FakeDevice(running=[CHAT], reply=[again]).start()
    r = h.ttt("ask", "--code", proj, "--max-steps", "2", "where is main",
              env=h.legacy(dev, SQUACKIT=squackit), timeout=300)
    check("--max-steps 2 on ask --code: two tool steps, exit 1",
          r[0] == 1 and len(to.chats(dev)) == 2, (r, len(to.chats(dev))))
    dev.stop()


def words():
    print("== help and Tab for -M and --max-steps ==")
    u = Tools()
    u.mcp("pantry", where="config")
    for cmd in ("ask", "prompt", "dialog", "options", "judge", "decide", "code", "review"):
        r = u.ttt(cmd, "--help")
        check("ttt %s --help has -M and --max-steps" % cmd,
              r[0] == 0 and "-M, --mcp NAME|FILE" in r[1] and "--max-steps N" in r[1], r[1][-400:])
    r = u.ttt("say", "--help")
    check("ttt say --help has no -M", r[0] == 0 and "--mcp" not in r[1], r[1][-300:])
    r = u.ttt("__complete", "ask", "-M", "")
    check("Tab after -M offers the MCP files of the config directory, and files",
          r[0] == 0 and "pantry" in r[1].split() and "__files__" in r[1].split(), r)
    r = u.ttt("__complete", "ask", "--m")
    check("Tab after --m offers --mcp and --max-steps",
          r[0] == 0 and {"--mcp", "--max-steps"} <= set(r[1].split()), r)


# The system message of `ask --code` before the shipped agent, with {path} for the folder.
CODE_SYSTEM = (
    "You are a precise code-intelligence agent working in the repo at {path}. "
    "Answer the user's question by calling tools to gather FACTS — never guess "
    "about code you haven't inspected. Analyze the PROJECT'S OWN code — ignore "
    "vendored dependency trees (.venv, node_modules, site-packages); scope globs "
    "to the project source (e.g. src/**/*.py or the top-level package), not blanket "
    "**/*.py. Prefer the fewest calls that establish the "
    "answer, then state it plainly and concisely.\n\n"
    "squackit AST selectors are CSS-like (NOT XPath, NOT `function[name=...]`):\n"
    "  .fn = any function   .cls = any class   .fn#NAME = function named NAME   .cls#NAME = class named NAME\n"
    "  .fn:has(.call#X) = functions that call X\n"
    "Every path and glob is relative to the repo root; absolute paths and `..` are refused.\n"
    "The `source` arg is a file glob, e.g. **/*.py . Example: find(source='**/*.py', selector='.fn#ensure').\n"
    "To LOCATE definitions use `find` (returns paths); `find_names` returns only names.\n"
    "To understand ONE symbol (definition, callers, callees) use `investigate(name)`.")


def shipped():
    global skipped
    print("== the shipped agents: code and librarian ==")
    u = Tools()
    log = os.path.join(u.h.root, "helper.log")
    stub = os.path.join(u.h.root, "stubpy")
    # A Python stand-in: the probe (-c) passes; a helper start is recorded, not run.
    with open(stub, "w") as f:
        f.write('#!/bin/sh\n[ "$1" = -c ] && exit 0\n'
                '{ printf "%%s\\n" "$@"; echo "builtin=$TTT_BUILTIN_FILE"; echo "system=$TTT_SYSTEM_FILE"; } > %s\n' % log)
    os.chmod(stub, 0o755)

    def started(*words, **env):
        if os.path.exists(log):
            os.remove(log)
        r = u.ttt(*words, TTT_CODE_PY=stub, TIIBRARIAN_PY=stub, **env)
        got = open(log).read().splitlines() if os.path.exists(log) else None
        if got:
            got[0] = os.path.basename(got[0])
        return r, got

    r1, a1 = started("ask", "-A", "code", "q")
    r2, a2 = started("ask", "--code", "q")
    check("ask -A code and ask --code start the same helper with the same arguments",
          r1[0] == r2[0] == 0 and a1 is not None and a1 == a2 and a1[0] == "tiiny-ask.py"
          and a1[-1].endswith("share/agents/code.md"), (r1, a1, a2))
    r1, a1 = started("ask", "-A", "librarian", "--topk", "3", "q")
    r2, a2 = started("ask", "--librarian", "--topk", "3", "q")
    check("ask -A librarian --topk 3 and ask --librarian --topk 3 start the same helper with the same arguments",
          r1[0] == r2[0] == 0 and a1 is not None and a1 == a2 and a1[0] == "tiiny-librarian.py"
          and "--topk" in a1 and a1[-1].endswith("share/agents/librarian.md"), (r1, a1, a2))
    r, got = started("prompt", "-A", "code", "q")
    check("prompt -A code: exit 2, a built-in agent works on ask only",
          r[0] == 2 and "ask" in r[2] and got is None and not u.asked(), (r, got))
    u.mcp("echo")
    r, got = started("ask", "-A", "code", "-M", "./echo.json", "q")
    check("ask -A code -M FILE: exit 2, with the reason", r[0] == 2 and "-M" in r[2] and got is None, (r, got))
    r = u.ttt("ask", "--agent-list")
    lines = dict(ln.split("\t", 1) for ln in r[1].splitlines() if "\t" in ln)
    check("--agent-list has code and librarian with their descriptions",
          r[0] == 0 and len(lines.get("code", "")) > 10 and len(lines.get("librarian", "")) > 10, r)
    u.agent("code", "---\ndescription: mine\n---\nMy own code agent.\n")
    r, got = started("ask", "-A", "code", "hi")
    msgs, _ = u.chat()
    check("a config agents/code.md with no builtin: is a plain agent, the person's first",
          r[0] == 0 and got is None and msgs[:1] and msgs[0]["content"].strip() == "My own code agent.", (r, got, msgs[:1]))

    # -A NAME with --code or --librarian: the person's agent and the built-in prompt.
    u.agent("terse", "---\ndescription: short answers\n---\nMARKER answer in one line.\n")
    for flag, helper, shipped_file in (("--code", "tiiny-ask.py", "code.md"), ("--librarian", "tiiny-librarian.py", "librarian.md")):
        r, got = started("ask", "-A", "terse", flag, "q")
        check("ask -A NAME %s: the helper gets the person's agent as the system file and the shipped %s as the built-in file"
              % (flag, shipped_file),
              r[0] == 0 and got is not None and got[0] == helper and got[-1].endswith("agents/terse.md")
              and got[-2].startswith("builtin=") and got[-2].endswith("share/agents/" + shipped_file), (r, got))
    r, got = started("ask", "--code", "q", TTT_BUILTIN_FILE="/tmp/from-the-shell.md")
    check("TTT_BUILTIN_FILE from the person's shell is dropped",
          r[0] == 0 and got is not None and got[-2] == "builtin=", (r, got))

    if not shutil.which("squackit"):
        skipped += 3
        print("  skip  the system message of ask --code; a ttt with no share/ folder (no squackit)")
        return
    import test_ask_code_sandbox as sb
    h, proj = sb.project()
    alone = os.path.join(h.root, "alone", "bin")
    shutil.copytree(BIN, alone, ignore=shutil.ignore_patterns(".venv", "__pycache__"))
    dev = FakeDevice(running=[CHAT], reply="done").start()
    p = subprocess.run([os.path.join(alone, "ttt"), "ask", "--code", proj, "where is main"],
                       capture_output=True, text=True, timeout=200, cwd=h.root, stdin=subprocess.DEVNULL,
                       env=h.legacy(dev, SQUACKIT=shutil.which("squackit")))
    check("a ttt with no share/ folder beside bin/: ask --code says which file it needs, with no traceback",
          p.returncode == 3 and "share/agents/code.md" in p.stderr and "Traceback" not in p.stderr
          and not to.chats(dev), (p.returncode, p.stderr[-400:]))
    dev.stop()
    h, proj = sb.project()
    r, _, sent = sb.run(h, proj, [])
    first = json.loads(sent)[0]["messages"] if r[0] == 0 else []
    check("the system message of ask --code is the text from before the shipped agent",
          r[0] == 0 and first[:1] and first[0]["content"] == CODE_SYSTEM.replace("{path}", proj)
          and [m["role"] for m in first[:2]] == ["system", "user"], (r, first[:1]))
    h, proj = sb.project()
    sf.put(os.path.join(h.root, ".config/ttt/agents/terse.md"), "---\ndescription: short\n---\nMARKER answer in one line.\n")
    real = h.ttt
    h.ttt = lambda *words, **kw: real(words[0], "-A", "terse", *words[1:], **kw)
    r, _, sent = sb.run(h, proj, [])
    first = json.loads(sent)[0]["messages"] if r[0] == 0 else []
    system = "\n".join(m["content"] for m in first if m["role"] == "system")
    check("ask -A NAME --code: the model gets the agent's body, then the code prompt",
          r[0] == 0 and "MARKER answer in one line." in system and CODE_SYSTEM.replace("{path}", proj) in system
          and system.index("MARKER") < system.index(CODE_SYSTEM[:40]), (r, system[:300]))


GROUPS = {g.__name__: g for g in (fake, loop, settings, mcpfile, mcp, codesteps, words, shipped)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, skipped))
    sys.exit(1 if td.failed else 0)
