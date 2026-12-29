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


def findings():
    print("== the findings of the review of pull request 57 ==")
    import signal
    import subprocess
    import time
    h = Home()
    dev = FakeDevice(running=[CHAT], reply="# Title\n\nSome *text*.").start()
    env = h.legacy(dev, TTT_CHAT_SCOPE="t")

    # F2: the words that `config set` takes for chat.think all mean the same.
    for word, on in (("true", True), ("YES", True), ("on", True), ("1", True),
                     ("false", False), ("no", False), ("off", False), ("0", False)):
        got = sent(h, dev, dict(env, TTT_CHAT_THINK=word), "ask", "why?")[1]
        check("TTT_CHAT_THINK=%s turns reasoning %s" % (word, "on" if on else "off"),
              len(got) == 1 and reasoning(got[0]) is on, got)
    n = len(dev.requests)
    r = h.ttt("ask", "why?", env=dict(env, TTT_CHAT_THINK="abc"))
    check("TTT_CHAT_THINK=abc: exit 2, the name is in the message, the device is not asked",
          r[0] == 2 and "TTT_CHAT_THINK" in r[2] and not chats(dev, n), r)

    # F3: the limit is a plain number in a range.
    for bad in ("99999999999999999999", "1000001", "\u0663", "\uff10\uff10\uff15"):
        n = len(dev.requests)
        r = h.ttt("ask", "--max-tokens", bad, "why?", env=env)
        check("--max-tokens %r: exit 2, the device is not asked" % bad,
              r[0] == 2 and "--max-tokens" in r[2] and not chats(dev, n), r)
    got = sent(h, dev, env, "ask", "--max-tokens", "1000000", "why?")[1]
    check("--max-tokens 1000000 is the largest value", len(got) == 1 and got[0].get("max_tokens") == 1000000, got)
    for bad in ("abc", "0", "1000001"):
        n = len(dev.requests)
        r = h.ttt("ask", "why?", env=dict(env, TTT_CHAT_MAX_TOKENS=bad))
        check("TTT_CHAT_MAX_TOKENS=%s: exit 2, the name is in the message, the device is not asked" % bad,
              r[0] == 2 and "TTT_CHAT_MAX_TOKENS" in r[2] and not chats(dev, n), r)
    r = h.ttt("say", "--help", env=dict(env, TTT_CHAT_MAX_TOKENS="abc"))
    check("a bad chat.max_tokens does not stop the help of another command", r[0] == 0, r)

    # F4: an --out that cannot be written is found before the model is asked.
    os.mkdir(os.path.join(h.root, "adir"))
    h.write("ro.txt", "old\n")
    os.chmod(os.path.join(h.root, "ro.txt"), 0o444)
    os.mkdir(os.path.join(h.root, "rodir"))
    os.chmod(os.path.join(h.root, "rodir"), 0o555)
    for out in ("adir", "ro.txt", "rodir/a.txt"):
        n = len(dev.requests)
        r = h.ttt("dialog", "--via", "terminal", "--out", out, "q", env=env)
        check("dialog --out %s: exit 2 with the name, no raw shell message, the device is not asked" % out,
              r[0] == 2 and out.split("/")[0] in r[2] and "line " not in r[2] and not chats(dev, n), r)
    os.chmod(os.path.join(h.root, "rodir"), 0o755)

    # F1: the second start is this ttt, also when it was started as `bash ttt`.
    other = os.path.join(h.root, "otherbin")
    os.mkdir(other)
    td.script(os.path.join(other, "ttt"), "#!/bin/sh\necho the wrong ttt\nexit 9\n")
    p = subprocess.run(["bash", "ttt", "ask", "--as", "html", "why?"], cwd=os.path.dirname(td.TTT),
                       env=dict(env, PATH=other + os.pathsep + env.get("PATH", "/usr/bin:/bin")),
                       capture_output=True, text=True, timeout=60)
    check("`bash ttt ask --as html` in the folder of ttt lays out with this ttt, not one on PATH",
          p.returncode == 0 and "</html>" in p.stdout and "wrong" not in p.stdout, (p.returncode, p.stdout[-200:], p.stderr))

    # --as html keeps the standard input for the call that it lays out.
    p = subprocess.run([td.TTT, "prompt", "--as", "html"], input="from stdin", cwd=h.root, env=env,
                       capture_output=True, text=True, timeout=60)
    last = chats(dev)[-1]["messages"][-1]["content"]
    check("prompt --as html reads its text from stdin", p.returncode == 0 and "</html>" in p.stdout
          and "from stdin" in str(last), (p.returncode, p.stderr, last))
    dev.stop()

    # F10: SIGTERM to the ttt that lays out also ends the ttt that asks.
    slow = FakeDevice(running=[CHAT], reply="late").start()
    slow.delay = 20
    env = h.legacy(slow, TTT_CHAT_SCOPE="t")
    p = subprocess.Popen([td.TTT, "ask", "--as", "html", "why?"], cwd=h.root, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    until = time.time() + 15
    while not chats(slow) and time.time() < until:
        time.sleep(0.1)
    asked = bool(chats(slow))
    p.send_signal(signal.SIGTERM)
    try:
        rc = p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        rc = None
    time.sleep(1)
    left = subprocess.run(["pgrep", "-g", str(p.pid)], capture_output=True, text=True).stdout.split()
    check("SIGTERM to `ttt ask --as html` while the device works: it ends, and no process of it is left",
          asked and rc not in (None, 0) and left == [], (asked, rc, left))
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except OSError:
        pass
    slow.stop()


def cutoff():
    print("== -x / --cutoff LEVEL: what a cut answer does ==")
    import json
    h = Home()
    dev = FakeDevice(running=[CHAT], finish="length", reply="a cut answer").start()
    env = h.legacy(dev, TTT_CHAT_SCOPE="t")
    calls = nine(h)
    line = "the answer stops at the limit of"
    # level -> (answer on stdout, warning on stderr, exit code)
    want = {"ok": (True, False, 0), "warn": (True, True, 0), "error": (True, True, 4), "fail": (False, True, 4)}
    for name in ("ask", "prompt", "judge", "review", "code", "chat"):
        argv = calls[name][0]
        r = h.ttt(*argv, env=env)
        check("%s with no --cutoff: the answer, the warning, and exit code 4" % name,
              r[0] == 4 and r[1].startswith("a cut answer") and r[2].count(line) == 1, r)
        for level, (answer, warning, code) in want.items():
            r = h.ttt(argv[0], "--cutoff", level, *argv[1:], env=env)
            check("%s --cutoff %s: %s, %s, exit code %d"
                  % (name, level, "the answer" if answer else "no answer", "the warning" if warning else "no warning", code),
                  r[0] == code and ("a cut answer" in r[1]) is answer and (r[1] == "" or answer)
                  and r[2].count(line) == (1 if warning else 0), r)
    r = h.ttt("-x", "ok", "ask", "why?", env=env)
    check("-x before the command is --cutoff", r[0] == 0 and r[2] == "", r)
    r = h.ttt("ask", "why?", "-x", "fail", env=env)
    check("-x behind the command, too", r[0] == 4 and r[1] == "" and line in r[2], r)
    r = h.ttt("ask", "--cutoff=warn", "why?", env=env)
    check("the = spelling works", r[0] == 0 and line in r[2], r)
    for level in ("warn", "error", "fail"):
        r = h.ttt("-q", "ask", "--cutoff", level, "why?", env=env)
        check("-q hides the warning of --cutoff %s and keeps its exit code" % level,
              r[2] == "" and r[0] == want[level][2], r)
    r = h.ttt("ask", "why?", env=dict(env, TTT_CHAT_CUTOFF="warn"))
    check("the setting chat.cutoff gives the level", r[0] == 0 and line in r[2], r)
    r = h.ttt("ask", "--cutoff", "fail", "why?", env=dict(env, TTT_CHAT_CUTOFF="ok"))
    check("the flag wins over the setting", r[0] == 4 and r[1] == "", r)
    r = h.ttt("ask", "why?", env=dict(env, TTT_CUTOFF="ok"))
    check("TTT_CUTOFF from the environment is not a setting: the default stays", r[0] == 4, r)
    for argv, e in ((["ask", "--cutoff", "loud", "why?"], env), (["ask", "--cutoff"], env),
                    (["ask", "--cutoff=", "why?"], env), (["ask", "why?"], dict(env, TTT_CHAT_CUTOFF="loud"))):
        n = len(dev.requests)
        r = h.ttt(*argv, env=e)
        check("`ttt %s`%s: exit 2, the device is not asked" % (" ".join(argv), "" if e is env else " with chat.cutoff=loud"),
              r[0] == 2 and ("ok, warn, error or fail" in r[2] or "needs a value" in r[2]) and not chats(dev, n), r)
    r = h.ttt("say", "--cutoff", "ok", "hi", env=env)
    check("--cutoff on a command that asks no chat model: exit 2", r[0] == 2 and "--cutoff" in r[2], r)
    r = h.ttt("config", "set", "chat.cutoff", "fail", env=env)
    got = h.ttt("config", "get", "chat.cutoff", env=env)
    check("ttt config set chat.cutoff fail stores it", r[0] == 0 and got[1].strip() == "fail", (r, got))
    r = h.ttt("config", "set", "chat.cutoff", "loud", env=env)
    check("ttt config set chat.cutoff loud: refused", r[0] != 0 and "chat.cutoff" in r[2] + r[1], r)
    h.ttt("config", "unset", "chat.cutoff", env=env)

    r = h.ttt("ask", "--as", "html", "why?", env=env)
    check("--as html of a cut answer: the page with the answer, and exit code 4",
          r[0] == 4 and "</html>" in r[1] and "a cut answer" in r[1], r)
    r = h.ttt("ask", "--as", "html", "--cutoff", "fail", "why?", env=env)
    check("--as html --cutoff fail: no page, exit code 4", r[0] == 4 and r[1] == "", r)
    r = h.ttt("ask", "--json", "--text", "a", "--text", "b", env=env)
    rows = [json.loads(x) for x in r[1].splitlines() if x.strip()]
    check("two inputs, both cut: both results are there, the run goes on, exit code 4",
          r[0] == 4 and len(rows) == 2 and all(x.get("result") == "a cut answer" for x in rows), r)
    r = h.ttt("ask", "--text", "a", "--text", "b", "--cutoff", "fail", env=env)
    check("two inputs with --cutoff fail: an ERROR line for each, exit code 4",
          r[0] == 4 and r[1].count("ERROR\t") == 2 and "a cut answer" not in r[1], r)
    dev.stop()

    whole = FakeDevice(running=[CHAT], reply="a whole answer").start()
    env = h.legacy(whole, TTT_CHAT_SCOPE="t")
    for level in ("ok", "warn", "error", "fail"):
        r = h.ttt("ask", "--cutoff", level, "why?", env=env)
        check("an answer that is not cut, with --cutoff %s: the answer, exit code 0, no word on stderr" % level,
              r == (0, "a whole answer\n", ""), r)
    r = h.ttt("code", "--cutoff", "fail", "x", env=env)
    check("code --cutoff fail with a whole answer prints it", r[0] == 0 and "a whole answer" in r[1], r)
    r = h.ttt("ask", "--help", env=env)
    check("the help of ask names --cutoff and its four levels",
          "--cutoff" in r[1] and all(w in r[1] for w in ("ok", "warn", "error", "fail")), r)
    whole.stop()


def fast():
    print("== --fast: the fast model, no reasoning, the normal limit ==")
    import fakedevice
    think_model, coder = "Qwen/Qwen3-30B-A3B-Thinking", "Qwen/Qwen3-Coder-30B-A3B-Instruct"
    fakedevice.TYPES.update({think_model: "Text Generation", coder: "Text Generation"})
    roles = [CHAT, think_model, coder]
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev, TTT_CHAT_SCOPE="f")

    h.ttt("config", "set", "chat.think", "1", env=env)
    r, b = sent(h, dev, env, "ask", "--fast", "why?")
    check("ask --fast turns reasoning off, also with the setting chat.think=1",
          r[0] == 0 and b and not reasoning(b[-1]), (r, b))
    dev.reply = PICK
    r, b = sent(h, dev, env, "decide", "which?", "--option", "a", "--option", "b", "--fast")
    check("decide --fast turns reasoning off, also with the setting chat.think=1",
          r[0] == 0 and b and not reasoning(b[-1]), (r, b))
    r, b = sent(h, dev, env, "decide", "--option", "a", "--option", "b", "--think", "--", "--fast")
    check("decide: the question word --fast after -- is no flag, so --think stays",
          r[0] == 0 and b and reasoning(b[-1]), (r, b))
    dev.reply = "hello from the fake device"
    h.ttt("config", "unset", "chat.think", env=env)
    r, b = sent(h, dev, env, "--fast", "ask", "why?")
    check("--fast before the command is --fast behind it", r[0] == 0 and b and not reasoning(b[-1]), (r, b))
    r, b = sent(h, dev, env, "ask", "--think", "--fast", "why?")
    check("--think then --fast: the last one wins, no reasoning",
          r[0] == 0 and b and not reasoning(b[-1]), (r, b))
    r, b = sent(h, dev, env, "ask", "--fast", "--think", "why?")
    check("--fast then --think: the last one wins, reasoning", r[0] == 0 and b and reasoning(b[-1]), (r, b))
    r, plain = sent(h, dev, env, "code", "sort a list")
    r2, b = sent(h, dev, env, "code", "--think", "--fast", "sort a list")
    check("code --think --fast keeps the normal limit of the command",
          r[0] == 0 and r2[0] == 0 and plain and b and limit(b) == limit(plain), (r2, limit(b), limit(plain)))
    r, b = sent(h, dev, env, "chat", "--think", "one")
    r, b = sent(h, dev, env, "chat", "--fast", "two")
    check("chat --fast turns reasoning off for the call", r[0] == 0 and b and not reasoning(b[-1]), (r, b))
    dev.stop()

    def loaded(*argv, setting=None):
        d = FakeDevice(running=[], installed=roles).start()
        e = h.legacy(d)
        if setting:
            h.ttt("config", "set", "model", setting, env=e)
        r = h.ttt(*argv, env=e)
        if setting:
            h.ttt("config", "unset", "model", env=e)
        d.stop()
        return r, d.running

    r, run = loaded("code", "sort a list")
    check("code with nothing loaded loads the coder model (the base of the next case)",
          r[0] == 0 and run == [coder], (r, run))
    r, run = loaded("code", "--fast", "sort a list")
    check("code --fast with nothing loaded loads the fast model", r[0] == 0 and run == [CHAT], (r, run))
    r, run = loaded("ask", "why?", setting=think_model)
    check("ask with the setting model loads that model (the base of the next case)",
          r[0] == 0 and run == [think_model], (r, run))
    r, run = loaded("ask", "--fast", "why?", setting=think_model)
    check("ask --fast wins over the setting model", r[0] == 0 and run == [CHAT], (r, run))
    r, run = loaded("ask", "--fast", "--model", think_model, "why?")
    check("--model wins over --fast", r[0] == 0 and run == [think_model], (r, run))
    agent = os.path.join(h.root, ".config", "ttt", "agents", "thinker.md")
    os.makedirs(os.path.dirname(agent), exist_ok=True)
    with open(agent, "w") as f:
        f.write("---\nmodel: %s\n---\nYou think.\n" % think_model)
    r, run = loaded("ask", "--agent", "thinker", "why?")
    check("an agent's model: loads that model (the base of the next case)",
          r[0] == 0 and run == [think_model], (r, run))
    r, run = loaded("ask", "--agent", "thinker", "--fast", "why?")
    check("an agent's model wins over --fast", r[0] == 0 and run == [think_model], (r, run))

    dev = FakeDevice(running=[CHAT], installed=roles).start()
    env = h.legacy(dev)
    h.ttt("config", "set", "model", think_model, env=env)
    r = h.ttt("decide", "--model-list", env=env)
    check("decide --model-list: the setting model is first (the base of the next cases)",
          r[0] == 0 and r[1].split()[:1] == [think_model], r)
    for word in ("--fast", "--think"):
        r = h.ttt("decide", "--model-list", "--", word, env=env)
        check("decide --model-list: the question word %s after -- is no flag, the setting model stays first" % word,
              r[0] == 0 and r[1].split()[:1] == [think_model], r)
    dev.stop()

    dev = FakeDevice(running=[think_model], installed=roles).start()
    env = h.legacy(dev)
    r = h.ttt("ask", "--fast", "why?", env=env)
    check("--fast with another chat model loaded: nothing is loaded or stopped, and one line says so",
          r[0] == 0 and dev.running == [think_model] and not dev.paths("/start") and not dev.paths("/stop")
          and "--fast" in r[2] and "ttt load fast" in r[2], (r, dev.running))
    r = h.ttt("ask", "--fast", "-q", "why?", env=env)
    check("-q hides that line", r[0] == 0 and "--fast" not in r[2], r)
    for argv in (("say", "--fast", "x"), ("image", "--fast", "x"), ("embed", "--fast", "x")):
        n = len(dev.requests)
        r = h.ttt(*argv, env=env)
        posts = [q for q in dev.requests[n:] if q["method"] == "POST"]
        check("`ttt %s`: exit 2, the reason, and the device is not asked" % " ".join(argv),
              r[0] == 2 and "--fast is for a command that asks a chat model" in r[2] and not posts, (r, posts))
    r = h.ttt("ask", "--help", env=env)
    check("the help of ask names --fast", "--fast" in r[1], r)
    r = h.ttt("decide", "--help", env=env)
    check("the help of decide names --fast", "--fast" in r[1], r)
    dev.stop()


GROUPS = {f.__name__: f for f in (think, tokens, as_, dialog, findings, cutoff, fast)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped" % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
