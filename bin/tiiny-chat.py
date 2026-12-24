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
import os
import sys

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

NONE = object()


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
    try:
        async with Client(config) as session:
            functions = tiinytools.as_functions(await session.list_tools())
            t.trace("tools: %s" % " ".join(f["function"]["name"] for f in functions))
            answer = await tiinytools.loop(
                session, messages, chat, functions, max_steps=steps, limit=limit, timeout=seconds,
                on_call=lambda name, took: t.trace("tool %s %.1f s" % (t.printable(name), took)))
    except t.DeviceError:
        raise
    except Exception as e:
        if answer is NONE:      # with an answer in hand, a server that fails to close costs nothing
            raise t.DeviceError("a tool server failed: %s" % (str(e) or type(e).__name__), "tools") from None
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
    messages = json.load(sys.stdin)
    t.run(a.who, lambda: print(asyncio.run(converse(a, messages))))


if __name__ == "__main__":
    main()
