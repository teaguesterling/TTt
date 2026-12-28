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


def lays_out():
    """True when this computer has an engine for --as rich (duckeye, or the rich module)."""
    import shutil
    if shutil.which("duckeye"):
        return True
    try:
        import rich  # noqa: F401
    except ImportError:
        return False
    return True


def as_():
    print("== --as FORM lays out the text of any text command ==")
    import json
    from test_output_modes import on_tty
    h = Home()
    dev = FakeDevice(running=[CHAT], reply="# Title\n\nSome *text*.").start()
    env = h.legacy(dev, TTT_CHAT_SCOPE="t")
    plain = h.ttt("ask", "why?", env=env)

    r = h.ttt("ask", "--as", "plain", "why?", env=env)
    check("--as plain is the output with no flag", r == plain and r[0] == 0, (r, plain))
    r = h.ttt("ask", "--as", "json", "why?", env=env)
    check("ask --as json is ask --json: one record on a line, with the answer in result",
          r[0] == 0 and r[1] == h.ttt("ask", "--json", "why?", env=env)[1]
          and json.loads(r[1])["result"] == plain[1].rstrip("\n"), r)
    r = h.ttt("ask", "--as=json", "--text", "a", "--text", "b", env=env)
    check("ask --as json with two inputs is ask --json with two inputs",
          r[0] == 0 and r[1] == h.ttt("ask", "--json", "--text", "a", "--text", "b", env=env)[1]
          and r[1].count("\n") == 2, r)
    for argv in (["chat", "why?"], ["judge", "r.md", "c.md"]):
        h.write("r.md", "- short\n")
        h.write("c.md", "A text.\n")
        r = h.ttt(argv[0], "--as", "json", *argv[1:], env=env)
        try:
            got = json.loads(r[1])
        except ValueError:
            got = None
        check("%s --as json: one JSON object on a line, with the answer in result" % argv[0],
              r[0] == 0 and r[1].count("\n") == 1 and isinstance(got, dict)
              and got.get("result", "").startswith("# Title"), r)

    r = h.ttt("ask", "--as", "html", "why?", env=env)
    check("ask --as html prints a whole page with the answer",
          r[0] == 0 and r[1].lstrip().lower().startswith("<!doctype html") and "Title" in r[1]
          and "</html>" in r[1], r)
    r = h.ttt("--as", "html", "ask", "why?", env=env)
    check("--as before the command is not taken: it belongs behind the command", r[0] == 2, r)
    r = h.ttt("-q", "ask", "--as", "html", "why?", env=env)
    check("a flag before the command stays with the run that --as lays out",
          r[0] == 0 and "</html>" in r[1], r)
    r = h.ttt("ask", "--as", "rich", "why?", env=env)
    check("--as rich into a pipe is the plain answer: no escape character", r == plain, (r, plain))
    rc, seen, _ = on_tty(h, ["ask", "--as", "rich", "why?"], env)
    check("--as rich on a terminal lays the answer out (or shows it as written with no engine)",
          rc == 0 and "Title" in seen and (("\x1b[" in seen) == lays_out()), (rc, seen))
    rc, seen, _ = on_tty(h, ["ask", "why?"], env)
    check("with no --as, a terminal gets no escape character", rc == 0 and "\x1b[" not in seen, (rc, seen))

    dev.reply = "before <script>alert(1)</script> after"
    r = h.ttt("ask", "--as", "html", "why?", env=env)
    check("a script in the answer is not a script in the page",
          r[0] == 0 and "<script" not in r[1].lower() and "before" in r[1] and "after" in r[1], r)
    dev.reply = "# Title\n\nSome *text*."

    for argv in (["ask", "--as", "pdf", "why?"], ["chat", "--as=", "why?"], ["ask", "why?", "--as"]):
        n = len(dev.requests)
        r = h.ttt(*argv, env=env)
        check("`ttt %s`: exit 2, the forms are named, the device is not asked" % " ".join(argv),
              r[0] == 2 and "--as" in r[2] and ("plain, rich, html or json" in r[2] or "needs a value" in r[2])
              and not chats(dev, n), r)
    r = h.ttt("ask", "--as", "html", "--text", "a", "--text", "b", env=env)
    check("--as html with two inputs: exit 2, one page is one input",
          r[0] == 2 and "--as html" in r[2] and r[1] == "", r)
    r = h.ttt("ask", "--text", "--as", "--", "--as", "html", env=env)
    check("behind --, the word --as is text", r[0] == 0 and "</html>" not in r[1], r)

    dev.reply = OPTIONS
    r = h.ttt("options", "--as", "json", "dinner?", env=env)
    check("options --as json is options --json",
          r[0] == 0 and r[1] == h.ttt("options", "--json", "dinner?", env=env)[1], r)
    r = h.ttt("options", "--as", "html", "dinner?", env=env)
    check("options --as html prints a page", r[0] == 0 and "</html>" in r[1], r)
    n = len(dev.requests)
    r = h.ttt("options", "--pick", "--as", "html", "dinner?", env=env)
    check("options --pick --as html: exit 2, a pick is for a person", r[0] == 2 and "--pick" in r[2] and not chats(dev, n), r)
    dev.reply = PICK
    r = h.ttt("decide", "which?", "--option", "a", "--option", "b", "--as", "json", env=env)
    check("decide --as json is decide --json",
          r[0] == 0 and r[1] == h.ttt("decide", "which?", "--option", "a", "--option", "b", "--json", env=env)[1], r)
    r = h.ttt("decide", "which?", "--option", "a", "--option", "b", "--as", "html", env=env)
    check("decide --as html prints a page", r[0] == 0 and "</html>" in r[1], r)
    dev.reply = "# Title\n\nSome *text*."

    h.write("talk.wav", "RIFF")
    for name in ("asr", "ocr"):
        base = h.ttt(name, "talk.wav", env=env)
        r = h.ttt(name, "talk.wav", "--as", "json", env=env)
        try:
            got = json.loads(r[1])
        except ValueError:
            got = None
        check("%s --as json: one JSON object with the text in result" % name,
              base[0] == 0 and r[0] == 0 and isinstance(got, dict)
              and got.get("result") == base[1].rstrip("\n"), (base, r))
        r = h.ttt(name, "talk.wav", "--as", "html", env=env)
        check("%s --as html prints a page" % name, r[0] == 0 and "</html>" in r[1], r)

    r = h.ttt("dialog", "--as", "html", "--via", "terminal", "why?", env=env)
    check("dialog --as html: exit 2, and the message names ttt prompt --as",
          r[0] == 2 and "ttt prompt --as" in r[2], r)
    r = h.ttt("image", "--as", "html", "x", env=env)
    check("image --as: exit 2, a picture takes --via", r[0] == 2 and "a picture takes --via" in r[2], r)
    r = h.ttt("say", "--as", "html", "x", env=env)
    check("say --as: exit 2", r[0] == 2 and "--as" in r[2], r)
    r = h.ttt("ask", "--help", env=env)
    check("the help of ask names --as and its four forms",
          "--as" in r[1] and all(w in r[1] for w in ("plain", "rich", "html", "json")), r)
    dev.stop()

    bad = FakeDevice(running=[CHAT], errors={"/chat/completions": ""}).start()
    env = h.legacy(bad)
    base = h.ttt("ask", "why?", env=env)
    r = h.ttt("ask", "--as", "html", "why?", env=env)
    check("a command that fails with --as html: the same exit code, and no half page",
          base[0] != 0 and r[0] == base[0] and r[1] == "", (base, r))
    bad.stop()


def dialog():
    print("== dialog writes the answer once ==")
    import test_output_modes as om
    h = Home()
    zen = om.stub(h, "zenity", "print('typed question') if '--entry' in sys.argv else None")
    dev, env = om.unit(h)
    answer = om.MD.rstrip("\n")

    rc, term, _ = om.on_tty(h, ["dialog", "q"], env)
    c = om.calls(zen)
    check("a window and stdout on a terminal: the window has the answer, the terminal has none",
          rc == 0 and len(c) == 1 and c[0]["stdin"] == answer and "Plan" not in term, (rc, term, c))
    om.forget(zen)
    r = h.ttt("dialog", "q", env=env)
    c = om.calls(zen)
    check("a window and stdout in a pipe: the window has the answer, and the pipe has it one time",
          r == (0, om.MD, "") and len(c) == 1 and c[0]["stdin"] == answer, (r, c))
    om.forget(zen)
    rc, term, _ = om.on_tty(h, ["dialog", "q", "--out", "a.txt"], env)
    c = om.calls(zen)
    got = open(os.path.join(h.root, "a.txt")).read() if os.path.isfile(os.path.join(h.root, "a.txt")) else None
    check("--out FILE on a terminal: the file has the answer, the window too, the terminal none",
          rc == 0 and got == om.MD and len(c) == 1 and "Plan" not in term, (rc, term, got, c))
    om.forget(zen)
    r = h.ttt("dialog", "q", "--out", "b.txt", env=env)
    got = open(os.path.join(h.root, "b.txt")).read() if os.path.isfile(os.path.join(h.root, "b.txt")) else None
    check("--out FILE in a pipe: the file has the answer, and stdout has none",
          r[0] == 0 and got == om.MD and r[1] == "", (r, got))
    om.forget(zen)
    r = h.ttt("prompt", "--dialog", "q", "--out", "c.txt", env=env)
    got = open(os.path.join(h.root, "c.txt")).read() if os.path.isfile(os.path.join(h.root, "c.txt")) else None
    check("prompt --dialog --out FILE does the same", r[0] == 0 and got == om.MD and r[1] == "", (r, got))
    om.forget(zen)
    n = len(dev.requests)
    r = h.ttt("dialog", "q", "--out", "no-such-dir/a.txt", env=env)
    check("--out in a folder that is not there: an error before the device is asked",
          r[0] != 0 and "no-such-dir" in r[2] and not chats(dev, n) and not om.calls(zen), r)
    rc, term, _ = om.on_tty(h, ["dialog", "q", "--via", "terminal"], env)
    check("--via terminal on a terminal: the answer one time, and no window",
          rc == 0 and term.count("# Plan") == 1 and not om.calls(zen), (rc, term))
    r = h.ttt("dialog", "--help", env=env)
    check("the help of dialog says where the answer goes, and names --out",
          "--out" in r[1] and "terminal" in r[1], r)
    dev.stop()


GROUPS = {f.__name__: f for f in (think, tokens, as_, dialog)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped" % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
