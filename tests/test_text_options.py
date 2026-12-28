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


def nine(h):
    """One call of each of the nine chat commands -> {name: (argv, reply)}; `%s` takes the flags."""
    h.write("rubric.md", "- is short\n")
    h.write("cand.md", "A short text.\n")
    h.write("code.py", "print(1)\n")
    plain = "hello from the fake device"
    return {
        "ask": (["ask", "why?"], plain),
        "prompt": (["prompt", "why?"], plain),
        "dialog": (["dialog", "--via", "terminal", "why?"], plain),
        "options": (["options", "dinner?"], OPTIONS),
        "judge": (["judge", "rubric.md", "cand.md"], plain),
        "decide": (["decide", "which?", "--option", "a", "--option", "b"], PICK),
        "code": (["code", "write hello"], plain),
        "review": (["review", "code.py"], plain),
        "chat": (["chat", "why?"], plain),
    }


def limit(bodies):
    return bodies[-1].get("max_tokens") if bodies else None


def tokens():
    print("== --max-tokens sets the limit of the answer ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev, TTT_CHAT_SCOPE="t")
    calls = nine(h)

    for name, (argv, reply) in calls.items():
        dev.reply = reply
        r, b = sent(h, dev, env, argv[0], "--max-tokens", "321", *argv[1:])
        check("%s --max-tokens 321 asks for 321 tokens" % name, r[0] == 0 and limit(b) == 321, (r, limit(b)))
    dev.reply = "hello from the fake device"
    r, b = sent(h, dev, env, "--max-tokens", "321", "ask", "why?")
    check("--max-tokens before the command is --max-tokens behind it", r[0] == 0 and limit(b) == 321, (r, limit(b)))
    r, b = sent(h, dev, env, "ask", "--max-tokens=321", "why?")
    check("--max-tokens=N is the same flag", r[0] == 0 and limit(b) == 321, (r, limit(b)))

    r, b = sent(h, dev, env, "ask", "why?")
    check("ask with no limit given asks for 1200 tokens, as before", r[0] == 0 and limit(b) == 1200, (r, limit(b)))
    r, b = sent(h, dev, env, "ask", "--think", "why?")
    check("ask --think with no limit given asks for 16384 tokens", r[0] == 0 and limit(b) == 16384, (r, limit(b)))

    h.ttt("config", "set", "chat.max_tokens", "222", env=env)
    r, b = sent(h, dev, env, "ask", "why?")
    check("the setting chat.max_tokens is the limit when no flag gives one", r[0] == 0 and limit(b) == 222, (r, limit(b)))
    r, b = sent(h, dev, env, "ask", "--max-tokens", "321", "why?")
    check("--max-tokens wins over the setting", r[0] == 0 and limit(b) == 321, (r, limit(b)))
    dev.reply = PICK
    r, b = sent(h, dev, env, "decide", "which?", "--option", "a", "--option", "b")
    check("decide reads the setting chat.max_tokens too", r[0] == 0 and limit(b) == 222, (r, limit(b)))
    dev.reply = "hello from the fake device"
    h.ttt("config", "unset", "chat.max_tokens", env=env)
    r = h.ttt("config", "keys", env=env)
    check("config keys lists chat.max_tokens", "chat.max_tokens" in r[1], r)

    for bad in (["--max-tokens"], ["--max-tokens", "0"], ["--max-tokens", "-5"], ["--max-tokens", "many"],
                ["--max-tokens=1.5"]):
        n = len(dev.requests)
        r = h.ttt("ask", "why?", *bad, env=env)
        posts = [q for q in dev.requests[n:] if q["method"] == "POST"]
        check("`ttt ask why? %s`: exit 2, the flag is named, the device is not asked" % " ".join(bad),
              r[0] == 2 and "--max-tokens" in r[2] and not posts, (r, posts))
    n = len(dev.requests)
    r = h.ttt("say", "--max-tokens", "9", "x", env=env)
    check("say --max-tokens: exit 2, for a command that asks a chat model",
          r[0] == 2 and "--max-tokens is for a command that asks a chat model" in r[2]
          and not [q for q in dev.requests[n:] if q["method"] == "POST"], r)
    r = h.ttt("ask", "--help", env=env)
    check("the help of ask names --max-tokens", "--max-tokens" in r[1], r)
    dev.stop()

    print("== an answer that the limit cut gives one warning ==")
    h = Home()
    dev = FakeDevice(running=[CHAT], finish="length", reply="a cut answer").start()
    env = h.legacy(dev, TTT_CHAT_SCOPE="t")
    calls = nine(h)
    for name in ("ask", "prompt", "judge", "review", "code", "chat"):
        argv = calls[name][0]
        r = h.ttt(argv[0], "--max-tokens", "321", *argv[1:], env=env)
        line = "ttt %s: the answer stops at the limit of 321 tokens. Give more with --max-tokens." % name
        check("%s: a cut answer gives the one warning line on stderr, and stdout has the answer and no mark" % name,
              r[2].count(line) == 1 and r[2].count("--max-tokens") == 1
              and r[1].startswith("a cut answer") and "[ttt" not in r[1], r)
    dev.stop()


GROUPS = {f.__name__: f for f in (think, tokens)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped" % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
