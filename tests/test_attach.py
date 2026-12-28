#!/usr/bin/env python3
"""Attachments: --attach FILE (-a) and @path on ask, prompt and dialog.

    python3 tests/test_attach.py [group …]

Hermetic like test_device.py, whose harness it borrows.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import CHAT, FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402

NOTES = "milk\neggs\n"
PLAN = "# plan\nbuy bread\n"


def sent(h, dev, env, *argv, stdin=""):
    """Run ttt -> (result, the content of each chat request of this run)."""
    n = len(dev.requests)
    r = h.ttt(*argv, env=env, stdin=stdin)
    return r, [q["body"]["messages"][-1]["content"] for q in dev.requests[n:]
               if q["path"].endswith("/chat/completions")]


def posts(dev, n):
    return [q["path"] for q in dev.requests[n:] if q["method"] == "POST"]


def block(name, text, ticks=3):
    """The fenced block of a text attachment, as the message holds it."""
    return "%s%s\n%s%s%s" % ("`" * ticks, name, text, "" if text.endswith("\n") else "\n", "`" * ticks)


def text():
    print("== --attach with a text file ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev)
    notes = h.write("notes.txt", NOTES)
    plan = h.write("plan.md", PLAN)

    r, c = sent(h, dev, env, "ask", "-a", notes, "sum up")
    check("ask -a FILE: the message is the typed text, then the file in a fence with its name",
          r[0] == 0 and c and c[-1] == "sum up\n\n" + block("notes.txt", NOTES), (r, c))
    r, c = sent(h, dev, env, "ask", "--attach=" + notes, "sum up")
    check("--attach=FILE is -a FILE", r[0] == 0 and c and c[-1] == "sum up\n\n" + block("notes.txt", NOTES), (r, c))
    r, c = sent(h, dev, env, "ask", "--attach", notes, "-a", plan, "compare")
    check("two attachments: both blocks, in the order given",
          r[0] == 0 and c and c[-1] == "compare\n\n" + block("notes.txt", NOTES) + "\n\n" + block("plan.md", PLAN),
          (r, c))
    r, c = sent(h, dev, env, "-a", notes, "ask", "sum up")
    check("-a before the command is -a behind it",
          r[0] == 0 and c and c[-1] == "sum up\n\n" + block("notes.txt", NOTES), (r, c))
    ticks = h.write("ticks.md", "a\n````\nb\n")
    r, c = sent(h, dev, env, "ask", "-a", ticks, "read")
    check("a file with a run of four backticks gets a fence of five",
          r[0] == 0 and c and c[-1] == "read\n\n" + block("ticks.md", "a\n````\nb\n", 5), (r, c))
    bare = h.write("bare.txt", "no line end")
    r, c = sent(h, dev, env, "ask", "-a", bare, "read")
    check("a file with no line end: the fence closes on its own line",
          r[0] == 0 and c and c[-1] == "read\n\n```bare.txt\nno line end\n```", (r, c))
    odd = h.write("odd`name\n.txt", "x\n")
    r, c = sent(h, dev, env, "ask", "-a", odd, "read")
    got = c[-1].split("\n") if c else []
    check("a file name with a backtick and a newline: neither is in the fence line",
          r[0] == 0 and c and len(got) == 5 and got[2].startswith("```") and "`" not in got[2][3:]
          and got[3:] == ["x", "```"], (r, c))
    r, c = sent(h, dev, env, "ask", "-a", notes, stdin="from a pipe")
    check("the text from stdin with -a: the block follows it",
          r[0] == 0 and c and c[-1] == "from a pipe\n\n" + block("notes.txt", NOTES), (r, c))
    for cmd in (("prompt",), ("dialog", "--via", "terminal")):
        r, c = sent(h, dev, env, *cmd, "-a", notes, "sum up")
        check("%s -a FILE sends the same message as ask" % cmd[0],
              r[0] == 0 and c and c[-1] == "sum up\n\n" + block("notes.txt", NOTES), (r, c))
    lines = h.write("two.lines", "first\nsecond\n")
    r, c = sent(h, dev, env, "ask", "--batch", lines, "-a", notes)
    check("--batch with two lines and one -a: each request holds the block",
          r[0] == 0 and c == ["first\n\n" + block("notes.txt", NOTES), "second\n\n" + block("notes.txt", NOTES)], (r, c))

    os.mkfifo(os.path.join(h.root, "pipe.txt"))
    h.write("big.txt", "x" * (1024 * 1024 + 1))
    with open(os.path.join(h.root, "nul.bin"), "wb") as f:
        f.write(b"a\0b")
    with open(os.path.join(h.root, "latin.txt"), "wb") as f:
        f.write(b"caf\xe9\n")
    for name, why in (("missing.txt", "no such file"), (".", "is a folder"), ("pipe.txt", "is not a regular file"),
                      ("nul.bin", "is not text"), ("latin.txt", "is not text"), ("big.txt", "1 MiB")):
        n = len(dev.requests)
        r = h.ttt("ask", "-a", os.path.join(h.root, name), "hi", env=env)      # a read of the FIFO would time out
        check("ask -a %s: exit 2, the reason, and the device is not asked" % name,
              r[0] == 2 and why in r[2] and "Traceback" not in r[2] and not posts(dev, n), (r, posts(dev, n)))
    r = h.ttt("ask", "-a", os.path.join(h.root, "nul.bin"), "hi", env=env)
    check("a file that is not text: the message names ttt duckeye for documents", "ttt duckeye" in r[2], r)
    r = h.ttt("ask", "-a", env=env)
    check("-a with no value: exit 2", r[0] == 2 and "needs a value" in r[2], r)
    for argv in (("say", "-a", notes, "hi"), ("image", "--attach", notes, "cat"), ("options", "-a", notes, "q"),
                 ("code", "-a", notes, "q"), ("embed", "-a", notes, "q")):
        n = len(dev.requests)
        r = h.ttt(*argv, env=env)
        check("`ttt %s -a`: exit 2, the reason, and the device is not asked" % argv[0],
              r[0] == 2 and "--attach (-a) is for ask, prompt, dialog and chat" in r[2] and not posts(dev, n),
              (r, posts(dev, n)))
    for cmd in ("ask", "prompt", "dialog"):
        r = h.ttt(cmd, "--help", env=env)
        check("the help of %s names --attach and @path" % cmd, "--attach" in r[1] and "@" in r[1], r)
    dev.stop()


def at():
    print("== @path in the typed words ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev)
    h.write("a.md", "alpha\n")
    h.write("sub/b.md", "beta\n")
    both = "\n\n" + block("a.md", "alpha\n") + "\n\n" + block("b.md", "beta\n")

    r, c = sent(h, dev, env, "ask", "compare @./a.md with @./sub/b.md")
    check("@./path words: each becomes the name of its file, and the blocks follow",
          r[0] == 0 and c and c[-1] == "compare a.md with b.md" + both, (r, c))
    r, c = sent(h, dev, env, "ask", "read @~/a.md")
    check("@~/path reads from the home folder",
          r[0] == 0 and c and c[-1] == "read a.md\n\n" + block("a.md", "alpha\n"), (r, c))
    r, c = sent(h, dev, env, "ask", "read @%s/a.md" % h.root)
    check("@/path reads an absolute path", r[0] == 0 and c and c[-1] == "read a.md\n\n" + block("a.md", "alpha\n"), (r, c))
    r, c = sent(h, dev, env, "ask", "read @../%s/a.md" % os.path.basename(h.root))
    check("@../path reads from the folder above",
          r[0] == 0 and c and c[-1] == "read a.md\n\n" + block("a.md", "alpha\n"), (r, c))
    r, c = sent(h, dev, env, "ask", "-a", os.path.join(h.root, "sub/b.md"), "read @./a.md")
    check("-a and @path in one call: the -a files first, then the @ files",
          r[0] == 0 and c and c[-1] == "read a.md\n\n" + block("b.md", "beta\n") + "\n\n" + block("a.md", "alpha\n"),
          (r, c))
    for words in ("mail me@example.com or @sam", "a.md@./a.md", "@a.md", "@ ./a.md", "@.a.md"):
        r, c = sent(h, dev, env, "ask", words)
        check("`%s` stays text: no file is attached" % words, r[0] == 0 and c and c[-1] == words, (r, c))
    r, c = sent(h, dev, env, "ask", "what is in @./a.md? (see @./sub/b.md).")
    check("a mark after the path is not part of it, and stays in the text",
          r[0] == 0 and c and c[-1] == "what is in a.md? (see b.md)." + both, (r, c))
    r, c = sent(h, dev, env, "ask", "-", stdin="see @./a.md")
    check("@path in text from stdin is never read", r[0] == 0 and c and c[-1] == "see @./a.md", (r, c))
    r, c = sent(h, dev, env, "ask", "--text", "see @./a.md")
    check("@path in --text is never read", r[0] == 0 and c and c[-1] == "see @./a.md", (r, c))
    f = h.write("q.txt", "see @./a.md")
    r, c = sent(h, dev, env, "ask", "--file", f)
    check("@path in the text of --file is never read", r[0] == 0 and c and c[-1] == "see @./a.md", (r, c))
    lines = h.write("b.lines", "see @./a.md\n")
    r, c = sent(h, dev, env, "ask", "--batch", lines)
    check("@path in a line of --batch is never read", r[0] == 0 and c == ["see @./a.md"], (r, c))
    h.write(os.path.join(".config", "ttt", "templates", "t.md"), "Answer short. @./a.md\n\n{{input}}")
    r, c = sent(h, dev, env, "ask", "-T", "t", "why?")
    check("@path in a template is never read", r[0] == 0 and c and "alpha" not in c[-1] and "@./a.md" in c[-1], (r, c))
    r, c = sent(h, dev, env, "ask", "-T", "t", "read @./sub/b.md")
    check("@path in typed words is read also with a template; the block comes last",
          r[0] == 0 and c and c[-1].endswith("\n\n" + block("b.md", "beta\n")) and "read b.md" in c[-1]
          and "alpha" not in c[-1], (r, c))
    n = len(dev.requests)
    r = h.ttt("ask", "read @./missing.md", env=env)
    check("@./missing.md: exit 2, the name, and the device is not asked",
          r[0] == 2 and "missing.md" in r[2] and "no such file" in r[2] and not posts(dev, n), (r, posts(dev, n)))
    r, c = sent(h, dev, env, "prompt", "read @./a.md")
    check("prompt reads @path as ask does", r[0] == 0 and c and c[-1] == "read a.md\n\n" + block("a.md", "alpha\n"), (r, c))
    r, c = sent(h, dev, env, "options", "read @./a.md")
    check("a command with no attachments leaves @path as text",
          c and all("alpha" not in x for x in c) and any("@./a.md" in x for x in c), (r, c))
    dev.stop()


GROUPS = {f.__name__: f for f in (text, at)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped" % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
