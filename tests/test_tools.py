#!/usr/bin/env python3
"""Tools on the chat commands (plan C, stage C2).

    python3 tests/test_tools.py [group …]

Hermetic: a throwaway home and a fake device. Group `mcp` needs fastmcp in the
test Python; without it each case is skipped by name.
"""
import json
import os
import sys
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


GROUPS = {g.__name__: g for g in (fake,)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, skipped))
    sys.exit(1 if td.failed else 0)
