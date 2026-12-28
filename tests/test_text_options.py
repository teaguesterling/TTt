#!/usr/bin/env python3
"""The options that every text command shares: --think, --max-tokens, --as, and a
dialog that writes once.

    python3 tests/test_text_options.py [group …]

Hermetic like test_device.py, whose harness it borrows.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import CHAT, FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402

OPTIONS = '[{"label": "a", "why": "x"}, {"label": "b", "why": "y"}]'
PICK = '{"choice": "a", "scores": {"a": 8, "b": 3}, "reason": "cheaper"}'


def chats(dev, since=0):
    """The bodies of the chat requests that the device got from `since` on."""
    return [q["body"] for q in dev.requests[since:] if q["path"].endswith("/chat/completions")]


def reasoning(body):
    """True: the request lets the model reason. False: the request turns it off."""
    return (body.get("chat_template_kwargs") or {}).get("enable_thinking") is not False \
        and body.get("enable_thinking") is not False


def sent(h, dev, env, *argv, stdin=""):
    """Run ttt -> (result, the chat bodies of this run)."""
    n = len(dev.requests)
    r = h.ttt(*argv, env=env, stdin=stdin)
    return r, chats(dev, n)


def think():
    print("== --think turns reasoning on, --no-think turns it off ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev, TTT_CHAT_SCOPE="t")

    r, b = sent(h, dev, env, "ask", "why?")
    check("ask with no flag: the request turns reasoning off", r[0] == 0 and b and not reasoning(b[-1]), (r, b))
    for flag in ("--think", "--smart"):
        r, b = sent(h, dev, env, "ask", flag, "why?")
        check("ask %s: the request lets the model reason" % flag,
              r[0] == 0 and b and reasoning(b[-1]), (r, b))
    r, b = sent(h, dev, env, "--think", "ask", "why?")
    check("--think before the command is --think behind it", r[0] == 0 and b and reasoning(b[-1]), (r, b))
    r, b = sent(h, dev, env, "ask", "--think", "--no-think", "why?")
    check("--think then --no-think: the last one wins", r[0] == 0 and b and not reasoning(b[-1]), (r, b))
    r, b = sent(h, dev, env, "prompt", "--think", "why?")
    check("prompt --think lets the model reason", r[0] == 0 and b and reasoning(b[-1]), (r, b))

    dev.reply = OPTIONS
    r, b = sent(h, dev, env, "options", "--think", "dinner?")
    check("options --think lets the model reason", r[0] == 0 and b and reasoning(b[-1]), (r, b))
    r, b = sent(h, dev, env, "options", "--no-think", "dinner?")
    check("options --no-think turns reasoning off", r[0] == 0 and b and not reasoning(b[-1]), (r, b))
    dev.reply = PICK
    r, b = sent(h, dev, env, "decide", "which?", "--option", "a", "--option", "b", "--think")
    check("decide --think lets the model reason", r[0] == 0 and b and reasoning(b[-1]), (r, b))
    dev.reply = "hello from the fake device"

    r = h.ttt("config", "set", "chat.think", "1", env=env)
    r, b = sent(h, dev, env, "ask", "why?")
    check("the setting chat.think=1 turns reasoning on with no flag", r[0] == 0 and b and reasoning(b[-1]), (r, b))
    r, b = sent(h, dev, env, "ask", "--no-think", "why?")
    check("--no-think wins over the setting chat.think=1", r[0] == 0 and b and not reasoning(b[-1]), (r, b))
    h.ttt("config", "unset", "chat.think", env=env)

    r, b = sent(h, dev, env, "chat", "--think", "one")
    check("chat --think lets the model reason", r[0] == 0 and b and reasoning(b[-1]), (r, b))
    r, b = sent(h, dev, env, "chat", "two")
    check("the thread keeps --think for the next call", r[0] == 0 and b and reasoning(b[-1]), (r, b))
    r, b = sent(h, dev, env, "chat", "--no-think", "three")
    check("chat --no-think turns reasoning off for the call", r[0] == 0 and b and not reasoning(b[-1]), (r, b))
    r = h.ttt("chat", "unset", "think", env=env)
    r2, b = sent(h, dev, env, "chat", "four")
    check("chat unset think clears the setting of the thread",
          r[0] == 0 and r2[0] == 0 and b and not reasoning(b[-1]), (r, r2, b))

    for argv in (("say", "--think", "x"), ("image", "--no-think", "x"), ("say", "--smart", "x"),
                 ("embed", "--think", "x")):
        n = len(dev.requests)
        r = h.ttt(*argv, env=env)
        posts = [q for q in dev.requests[n:] if q["method"] == "POST"]
        check("`ttt %s`: exit 2, the reason, and the device is not asked" % " ".join(argv),
              r[0] == 2 and "is for a command that asks a chat model" in r[2] and argv[1] in r[2] and not posts,
              (r, posts))

    r = h.ttt("ask", "--help", env=env)
    check("the help of ask names --think and --no-think", "--think" in r[1] and "--no-think" in r[1], r)
    r = h.ttt("config", "keys", env=env)
    check("config keys lists chat.think", "chat.think" in r[1], r)
    dev.stop()


GROUPS = {f.__name__: f for f in (think,)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped" % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
