#!/usr/bin/env python3
"""One chat request with tools, for a chat command of ttt that has -M or an agent
with `mcp:`. It runs under a Python that has fastmcp; bin/ttt finds one.

    tiiny-chat.py --who CMD --mcp FILE [--mcp FILE]… [--max-steps N] [--agent-steps N]
                  [--max-tokens N] [--think on|off|default]

The messages are a JSON list on stdin; the answer goes to stdout. The model is the
one that the command would ask without tools (TTT_CHAT_MODEL, TTT_CHAT_ROLE), and
the agent's body joins the system message as on every chat request. With tools no
answer is streamed: it is printed when the model stops calling tools.
"""
import argparse
import asyncio
import json
import logging
import os
import signal
import sys
import time

# fastmcp reads `.env` in the current directory.
os.environ["FASTMCP_ENV_FILE"] = "/dev/null"

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import tiinylib as t  # noqa: E402
import tiinytools  # noqa: E402

try:
    from fastmcp import Client
except ImportError:
    print("tiiny-chat: needs fastmcp; run it through ttt, which finds a python that has it",
          file=sys.stderr)
    sys.exit(3)

# The MCP client logs each line of a server that is not JSON-RPC, with a traceback.
# ttt gives its own one line for a server that fails.
logging.getLogger("mcp").setLevel(logging.CRITICAL)

NONE = object()
START_FLOOR = 10   # seconds


def _stat(pid):
    """(parent pid, start time) of a live process from /proc, or None."""
    try:
        with open("/proc/%s/stat" % pid) as f:
            rest = f.read().rpartition(") ")[2].split()
    except OSError:
        return None
    return None if rest[0] == "Z" else (int(rest[1]), rest[19])


def adopt_orphans():
    """On Linux, a process below this one whose parent ends becomes a child of this
    one, not of init. So descendants() also finds the children of a tool server
    that is closed, and a program that made itself a daemon."""
    try:
        import ctypes
        ctypes.CDLL(None).prctl(36, 1, 0, 0, 0)     # PR_SET_CHILD_SUBREAPER
    except (OSError, AttributeError):
        pass


def descendants():
    """{pid: start time} of every process below this one: the tool servers and what
    they started. Empty where there is no /proc."""
    try:
        stats = {int(p): _stat(p) for p in os.listdir("/proc") if p.isdigit()}
    except OSError:
        return {}
    found, level = {}, {os.getpid()}
    while level:
        level = {p for p, st in stats.items() if st and st[0] in level and p not in found}
        found.update((p, stats[p][1]) for p in level)
    return found


def reap(procs):
    """End what is still alive of `procs`: a server's client closes the server, not
    the programs that the server started."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        alive = [p for p, start in procs.items() if (_stat(p) or (0, None))[1] == start]
        if not alive:
            return
        for p in alive:
            try:
                os.kill(p, sig)
            except OSError:
                pass
        end = time.time() + 2
        while time.time() < end and any((_stat(p) or (0, None))[1] == procs[p] for p in alive):
            time.sleep(0.05)


def clean_up():
    """End what the servers left. One more ctrl-c must not stop this in the middle,
    so from here SIGINT is ignored: the run is at its end anyway."""
    for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGUSR1):
        signal.signal(s, signal.SIG_IGN)
    reap(descendants())


async def converse(a, messages):
    try:
        config = tiinytools.read_mcp(a.mcp)
    except ValueError as e:
        raise t.DeviceError(str(e), "config") from None
    steps = tiinytools.steps(a.max_steps, a.agent_steps)
    limit, seconds = tiinytools.chars(), tiinytools.timeout()
    device = t.resolve()
    model = device.require_chat_model()
    think = {"on": True, "off": False, "default": None}[a.think]

    def chat(msgs, functions):
        return device.chat(msgs, model, a.max_tokens, think=think, timeout=400,
                           tools=functions, tool_choice="auto")

    answer = NONE
    session = Client(config)
    try:
        try:
            # A server that does not come up must not hold ttt. The start and the list
            # of tools get the time limit of a tool call, and START_FLOOR at least: a
            # Python server needs some seconds to import.
            start = max(seconds, START_FLOOR)
            async with asyncio.timeout(start):
                await session.__aenter__()
                tools = await session.list_tools()
        except TimeoutError:
            raise t.DeviceError("a tool server did not start in %g s (the tools.timeout setting, "
                                "or TTT_TOOL_TIMEOUT; %d s at least)" % (start, START_FLOOR), "tools") from None
        try:
            functions = tiinytools.as_functions(tools)
            t.trace("tools: %s" % " ".join(f["function"]["name"] for f in functions))
            answer = await tiinytools.loop(
                session, messages, chat, functions, max_steps=steps, limit=limit, timeout=seconds,
                on_call=lambda name, took: t.trace("tool %s %.1f s" % (t.printable(name), took)))
        finally:
            await session.__aexit__(None, None, None)
    except t.DeviceError:
        raise
    except Exception as e:
        if answer is NONE:      # with an answer in hand, a server that fails to close costs nothing
            raise t.DeviceError("a tool server failed: %s" % (str(e) or type(e).__name__), "tools") from None
    finally:
        # Also after a time limit or ctrl-c: what is still below this process now is
        # what the servers left (see adopt_orphans).
        clean_up()
    if answer is None:
        raise t.DeviceError("no answer in %d steps with tools; --max-steps N gives the model more"
                            % steps, "tools")
    if not answer:
        raise t.DeviceError("the model gave no text after its tool calls; retry", "empty")
    return answer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--who", default="chat")
    ap.add_argument("--mcp", action="append", default=[])
    ap.add_argument("--max-steps")
    ap.add_argument("--agent-steps")
    ap.add_argument("--max-tokens", type=int, default=1200)
    ap.add_argument("--think", choices=("on", "off", "default"), default="off")
    a = ap.parse_args()
    request = sys.stdin.read()
    if not request.strip():     # ttt ended before it sent the request: there is nobody to answer
        sys.exit(1)
    messages = json.loads(request)
    adopt_orphans()

    def stop(signum, frame):        # SIGTERM and SIGHUP end the run as ctrl-c does
        for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGUSR1):
            signal.signal(s, signal.SIG_IGN)    # one stop is enough: the clean-up must run to its end
        raise KeyboardInterrupt
    for s in (signal.SIGTERM, signal.SIGHUP):
        if signal.getsignal(s) == signal.SIG_DFL:   # not one that nohup set to ignore
            signal.signal(s, stop)
    signal.signal(signal.SIGUSR1, stop)     # how ttt stops this runner, whatever is ignored

    def answer():
        try:
            return asyncio.run(converse(a, messages))
        finally:
            clean_up()      # again: a ctrl-c can end converse() before its own clean-up is done
    t.run(a.who, lambda: print(answer()))


if __name__ == "__main__":
    main()
