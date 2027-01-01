#!/usr/bin/env python3
"""Attachments: --attach FILE (-a) and @path on ask, prompt and dialog.

    python3 tests/test_attach.py [group …]

Hermetic like test_device.py, whose harness it borrows.
"""
import importlib.util
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
import fakedevice  # noqa: E402
from fakedevice import CHAT, OCR, FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402

class Work(Home):
    """A Home that runs ttt in a folder of its own: @path is not read when the folder is $HOME."""

    def __init__(self):
        super().__init__()
        self.work = os.path.join(self.root, "work")
        os.makedirs(self.work)

    def ttt(self, *args, env=None, stdin="", timeout=25):
        p = subprocess.run([td.TTT, *args], capture_output=True, text=True, input=stdin,
                           env=env or self.env(), timeout=timeout, cwd=self.work)
        return p.returncode, p.stdout, p.stderr


def ident(path, size=None):
    """What the first read records of a file: size, device, inode, mtime_ns. size: a wrong size on purpose."""
    st = os.stat(path) if os.path.exists(path) else None
    return [size if size is not None else st.st_size] + ([st.st_dev, st.st_ino, st.st_mtime_ns] if st else [0, 0, 0])


def scanner():
    spec = importlib.util.spec_from_file_location("tiiny_attach", os.path.join(os.path.dirname(HERE), "bin", "tiiny-attach.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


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
              r[0] == 2 and "--attach (-a) is for ask, prompt and dialog" in r[2] and "chat" not in r[2] and not posts(dev, n),
              (r, posts(dev, n)))
    for argv in (("decide", "-a", notes, "--option", "a", "--option", "b", "why"), ("decide", "--attach", notes, "why"),
                 ("decide", "--attach=" + notes, "why"), ("classify", "-a", notes, "yes,no", "ok?"),
                 ("classify", "--attach=" + notes, "ok?", "yes,no")):
        n = len(dev.requests)
        r = h.ttt(*argv, env=env)
        check("`ttt %s %s`: exit 2, one line that names ask, prompt and dialog, the device is not asked" % (argv[0], argv[1][:8]),
              r[0] == 2 and r[2].strip() == "ttt %s: --attach (-a) is for ask, prompt and dialog" % argv[0]
              and not posts(dev, n), (r, posts(dev, n)))
    n = len(dev.requests)
    r = h.ttt("decide", "--option", "a", "--option", "b", "--", "-a", env=env)
    check("decide: a -a after -- is part of the question", r[0] != 2 or "--attach" not in r[2], r)
    for cmd in ("ask", "prompt", "dialog"):
        r = h.ttt(cmd, "--help", env=env)
        check("the help of %s names --attach and @path" % cmd, "--attach" in r[1] and "@" in r[1], r)
    dev.stop()


def at():
    print("== @path in the typed words ==")
    h = Work()
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev)
    h.write("work/a.md", "alpha\n")
    h.write("work/sub/b.md", "beta\n")
    both = "\n\n" + block("a.md", "alpha\n") + "\n\n" + block("b.md", "beta\n")

    r, c = sent(h, dev, env, "ask", "compare @./a.md with @./sub/b.md")
    check("@./path words: each becomes the name of its file, and the blocks follow",
          r[0] == 0 and c and c[-1] == "compare a.md with b.md" + both, (r, c))
    for word in ("@~/a.md", "@%s/work/a.md" % h.root, "@../work/a.md"):
        n = len(dev.requests)
        r = h.ttt("ask", "read " + word, env=env)
        check("`%s` is outside the current folder: exit 2, the message points to -a, the device is not asked" % word.replace(h.root, "ROOT"),
              r[0] == 2 and "-a FILE" in r[2] and h.root not in r[2].replace(word, "") and not posts(dev, n), (r, posts(dev, n)))
    r, c = sent(h, dev, env, "ask", "-a", os.path.join(h.work, "sub/b.md"), "read @./a.md")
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


PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256))
VIS = "acme/Vision-1"          # a picture model that is in no role list
fakedevice.TYPES[VIS] = "Image-Text-to-Text"


def raw(h, rel, data):
    path = os.path.join(h.root, rel)
    with open(path, "wb") as f:
        f.write(data)
    return path


def bodies(dev, n):
    return [q["body"] for q in dev.requests[n:] if q["path"].endswith("/chat/completions")]


def url(data, kind="png"):
    import base64
    return "data:image/%s;base64,%s" % (kind, base64.b64encode(data).decode())


def picture():
    print("== --attach with a picture ==")
    h = Work()
    dev = FakeDevice(running=[OCR]).start()
    env = h.legacy(dev)
    png = raw(h, "p.png", PNG)
    jpg = raw(h, "photo.JPG", b"\xff\xd8\xff" + PNG)
    notes = h.write("notes.txt", NOTES)
    raw(h, "work/p.png", PNG)
    h.write("work/notes.txt", NOTES)

    r, c = sent(h, dev, env, "ask", "-a", png, "what is it?")
    check("ask -a p.png: the content is a list: the text, then the picture as a data URL",
          r[0] == 0 and c and c[-1] == [{"type": "text", "text": "what is it?"},
                                        {"type": "image_url", "image_url": {"url": url(PNG)}}], (r, c))
    r, c = sent(h, dev, env, "ask", "-a", jpg, "what is it?")
    check("a .JPG file goes as image/jpeg",
          r[0] == 0 and c and isinstance(c[-1], list) and len(c[-1]) == 2
          and c[-1][1]["image_url"]["url"] == url(b"\xff\xd8\xff" + PNG, "jpeg"), (r, c))
    r, c = sent(h, dev, env, "ask", "-a", notes, "-a", png, "-a", jpg, "compare")
    check("a text file and two pictures: the block is in the text part, the pictures follow in order",
          r[0] == 0 and c and isinstance(c[-1], list) and c[-1][0] == {"type": "text", "text": "compare\n\n" + block("notes.txt", NOTES)}
          and [p["image_url"]["url"] for p in c[-1][1:]] == [url(PNG), url(b"\xff\xd8\xff" + PNG, "jpeg")], (r, c))
    r, c = sent(h, dev, env, "ask", "what is on @./p.png?")
    check("@./p.png in the words: the name in the text, and the picture",
          r[0] == 0 and c and c[-1] == [{"type": "text", "text": "what is on p.png?"},
                                        {"type": "image_url", "image_url": {"url": url(PNG)}}], (r, c))
    for cmd in (("prompt",), ("dialog", "--via", "terminal")):
        r, c = sent(h, dev, env, *cmd, "-a", png, "what is it?")
        check("%s -a p.png sends the picture as ask does" % cmd[0],
              r[0] == 0 and c and isinstance(c[-1], list) and c[-1][1:] == [{"type": "image_url", "image_url": {"url": url(PNG)}}],
              (r, c))
    r, c = sent(h, dev, env, "ask", "-a", notes, "sum up")
    check("a call with only a text file still sends the content as one string", r[0] == 0 and c and isinstance(c[-1], str), (r, c))
    empty = raw(h, "empty.png", b"")
    os.mkfifo(os.path.join(h.root, "pipe.png"))
    for name, why in (("missing.png", "no such file"), ("pipe.png", "is not a regular file"), ("empty.png", "is empty")):
        n = len(dev.requests)
        r = h.ttt("ask", "-a", os.path.join(h.root, name), "hi", env=env)
        check("ask -a %s: exit 2, the reason, and the device is not asked" % name,
              r[0] == 2 and why in r[2] and not posts(dev, n), (r, posts(dev, n)))
    # The helpers of --code and --librarian get the question on their command line,
    # which other users of the machine can read. No file content may go there.
    for argv in (("--code", "-a", png, "hi"), ("--librarian", "-a", notes, "hi"), ("--code", "-a", notes, "hi"),
                 ("--path", h.root, "-a", notes, "hi"), ("--code", "read @./notes.txt"),
                 ("-A", "code", "-a", notes, "hi"), ("-A", "librarian", "read @./notes.txt")):
        n = len(dev.requests)
        r = h.ttt("ask", *argv, env=env)
        check("ask %s with an attachment: exit 2, and the device is not asked" % " ".join(argv[:2]),
              r[0] == 2 and "--attach" in r[2] and "--code" in r[2] and "--librarian" in r[2]
              and not posts(dev, n), (r, posts(dev, n)))
    dev.errors = {"/v1/chat/completions": "/v1/chat/completions"}
    r = h.ttt("ask", "-a", png, "hi", env=env)
    check("the device refuses the request: exit 1, no trace", r[0] == 1 and "Traceback" not in r[2] and r[2].strip(), r)
    dev.stop()


def model():
    print("== the model for a message with a picture ==")
    h = Home()
    png = raw(h, "p.png", PNG)
    notes = h.write("notes.txt", NOTES)

    def run(running, installed, *argv, setting=None):
        dev = FakeDevice(running=running, installed=installed).start()
        env = h.legacy(dev)
        if setting:
            h.ttt("config", "set", *setting, env=env)
        n = len(dev.requests)
        r = h.ttt(*argv, env=env)
        if setting:
            h.ttt("config", "unset", setting[0], env=env)
        dev.stop()
        return r, [b["model"] for b in bodies(dev, n)], dev, n

    r, asked, dev, n = run([CHAT], [CHAT, OCR], "ask", "-a", png, "what is it?")
    check("a text-only model is loaded: the picture model is loaded and asked, and one line names both",
          r[0] == 0 and asked == [OCR] and dev.running == [OCR] and OCR in r[2] and CHAT in r[2]
          and len([x for x in r[2].splitlines() if "picture" in x]) == 1, (r, asked, dev.running))
    r, asked, dev, n = run([CHAT], [CHAT, OCR], "ask", "-q", "-a", png, "what is it?")
    check("-q hides that line", r[0] == 0 and asked == [OCR] and r[2] == "", (r, asked))
    r, asked, dev, n = run([OCR], [CHAT, OCR], "ask", "-a", png, "what is it?")
    check("a picture model is loaded: nothing is started or stopped, and no line",
          r[0] == 0 and asked == [OCR] and not posts_of(dev, n, "/start") and not posts_of(dev, n, "/stop")
          and "picture" not in r[2], (r, asked))
    r, asked, dev, n = run([], [CHAT, VIS], "ask", "-a", png, "what is it?", setting=("ocr.model", VIS))
    check("no chat model loaded: the picture model of the setting ocr.model is loaded, not the fast model",
          r[0] == 0 and asked == [VIS] and dev.running == [VIS], (r, asked, dev.running))
    r, asked, dev, n = run([VIS], [CHAT, VIS], "ask", "-a", png, "what is it?", setting=("ocr.model", VIS))
    check("the model of the setting ocr.model is loaded: it is asked, and nothing is started",
          r[0] == 0 and asked == [VIS] and not posts_of(dev, n, "/start"), (r, asked))
    r, asked, dev, n = run([CHAT], [CHAT, OCR, VIS], "ask", "-m", VIS, "-a", png, "what is it?")
    check("--model names the model for the picture", r[0] == 0 and asked == [VIS], (r, asked))
    r, asked, dev, n = run([CHAT], [CHAT, OCR], "ask", "-a", png, "what is it?", setting=("model", CHAT))
    check("the setting model does not keep a picture on a text-only model", r[0] == 0 and asked == [OCR], (r, asked))
    r, asked, dev, n = run([CHAT], [CHAT, OCR], "ask", "--fast", "-a", png, "what is it?")
    b = bodies(dev, n)
    check("--fast with a picture: the picture model, reasoning off, and no line about the fast model",
          r[0] == 0 and asked == [OCR] and b and b[-1].get("enable_thinking") is False
          and "wants the fast model" not in r[2], (r, asked, b))
    r, asked, dev, n = run([CHAT], [CHAT, OCR], "prompt", "-a", png, "what is it?")
    check("prompt with a picture swaps as ask does", r[0] == 0 and asked == [OCR] and dev.running == [OCR], (r, asked))
    r, asked, dev, n = run([], [CHAT, OCR], "prompt", "-a", png, "what is it?")
    check("prompt with a picture and nothing loaded starts one model only",
          r[0] == 0 and asked == [OCR] and len(posts_of(dev, n, "/start")) == 1, (r, asked, posts_of(dev, n, "/start")))
    r, asked, dev, n = run([CHAT], [CHAT], "ask", "-a", png, "what is it?")
    check("no picture model installed: exit 1, the message names the role ocr, nothing is started or stopped",
          r[0] == 1 and "no ocr model" in r[2] and not posts_of(dev, n, "/start") and not posts_of(dev, n, "/stop")
          and dev.running == [CHAT], (r, dev.running))
    r, asked, dev, n = run([CHAT], [CHAT, OCR], "ask", "-a", notes, "sum up")
    check("a call with only a text file stays on the loaded model",
          r[0] == 0 and asked == [CHAT] and not posts_of(dev, n, "/start"), (r, asked))


def posts_of(dev, n, verb):
    return [q["path"] for q in dev.requests[n:] if q["method"] == "POST" and q["path"].endswith(verb)]


def words():
    print("== Tab completion and the manual ==")
    h = Home()
    env = h.env(COLUMNS="200")

    def comp(*w):
        return h.ttt("__complete", *w, env=env)[1].split("\n")[:-1]

    for cmd in ("ask", "prompt", "dialog"):
        check("Tab offers --attach for " + cmd, {"-a", "--attach"} <= set(comp(cmd, "--")), comp(cmd, "--"))
        for flag in ("-a", "--attach"):
            check("Tab after %s %s: file names" % (cmd, flag), comp(cmd, "q", flag, "") == ["__files__"],
                  comp(cmd, "q", flag, ""))
    manual = open(os.path.join(os.path.dirname(HERE), "docs", "manual.md")).read()
    check("the manual has the section on attachments",
          "## Attachments: `--attach` and `@path`" in manual or "### Attachments: `--attach` and `@path`" in manual,
          "manual")


def refused(h, dev, env, name, why, *argv):
    n = len(dev.requests)
    r = h.ttt(*argv, env=env)
    check(name, r[0] == 2 and why in r[2] and "Traceback" not in r[2] and not posts(dev, n), (r, posts(dev, n)))
    return r


def trust():
    print("== what @path and -a may read ==")
    h = Work()
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev)
    out = Work()                                   # a second folder tree: the outside
    outside = out.write("work/out.md", "outside\n")
    h.write("work/a.md", "alpha\n")
    h.write("work/.hid/x.md", "hidden\n")
    h.write("work/sub/.x.md", "hidden\n")
    h.write("work/.env", "fake\n")
    secret = h.write(".ssh/id_x", "fake key\n")
    os.symlink(outside, os.path.join(h.work, "link-out.md"))
    os.symlink(os.path.join(h.work, ".hid", "x.md"), os.path.join(h.work, "link-dot.md"))
    os.symlink(os.path.join(h.work, "a.md"), os.path.join(h.work, "link-in.md"))
    os.symlink(os.path.join(out.root, "work"), os.path.join(h.work, "dir-out"))
    os.symlink(secret, os.path.join(h.work, "link-ssh.md"))

    r, c = sent(h, dev, env, "ask", "read @./a.md")
    check("control: a plain @./a.md is attached", r[0] == 0 and c and c[-1] == "read a.md\n\n" + block("a.md", "alpha\n"), (r, c))
    for word, why in (("@./.env", "starts with a dot"), ("@./.hid/x.md", "starts with a dot"),
                      ("@./sub/.x.md", "starts with a dot"), ("@./link-dot.md", "symbolic link"),
                      ("@./link-out.md", "symbolic link"), ("@./link-in.md", "symbolic link"),
                      ("@./dir-out/out.md", "outside the current folder"), ("@./link-ssh.md", "symbolic link")):
        refused(h, dev, env, "`%s`: exit 2, the rule is named, the device is not asked" % word, why, "ask", "read " + word)
    r, c = sent(h, dev, env, "ask", "-a", outside, "read")
    check("-a still reads a file outside the current folder", r[0] == 0 and c and c[-1] == "read\n\n" + block("out.md", "outside\n"), (r, c))
    r, c = sent(h, dev, env, "ask", "-a", os.path.join(h.work, "link-in.md"), "read")
    check("-a follows a link; the rules of -a are the deny list only",
          r[0] == 0 and c and c[-1] == "read\n\n" + block("link-in.md", "alpha\n"), (r, c))

    # @path is not read when the current folder is $HOME or /.
    n = len(dev.requests)
    r = subprocess.run([td.TTT, "ask", "read @./a.md"], capture_output=True, text=True, env=env, cwd=h.root)
    check("@path in $HOME: exit 2, the message points to -a, the device is not asked",
          r.returncode == 2 and "-a FILE" in r.stderr and not posts(dev, n), (r.returncode, r.stderr))
    r = subprocess.run([td.TTT, "ask", "read @./etc/hostname"], capture_output=True, text=True, env=env, cwd="/")
    check("@path in /: exit 2", r.returncode == 2 and "-a FILE" in r.stderr and not posts(dev, n), (r.returncode, r.stderr))

    # -- stops the scan; --text is scanned like typed text.
    r, c = sent(h, dev, env, "ask", "--", "read @./a.md")
    check("-- keeps an @path word as text", r[0] == 0 and c and c[-1] == "read @./a.md", (r, c))
    r, c = sent(h, dev, env, "ask", "--text", "hello", "@./a.md")
    check("--text hello @./a.md: the word is scanned, as typed text", r[0] == 0 and c and "alpha" in c[-1], (r, c))
    refused(h, dev, env, "--text hello @~/a.md: the same folder rule", "-a FILE", "ask", "--text", "hello", "@~/a.md")

    # The deny list: -a and @path, on the resolved name, with HOME set to a scratch folder.
    for sub in (".ssh", ".config", ".codex", ".pi", ".gnupg", ".claude", ".aws", ".kube", ".docker", ".local/tiiny",
                ".local/share/tiiny-pcsvr"):
        f = h.write("%s/note.md" % sub, "fake\n")
        link = os.path.join(h.work, "l-%s.md" % sub.strip(".").replace("/", "_"))
        os.symlink(f, link)
        refused(h, dev, env, "-a through a link to ~/%s: exit 2, the rule names ~/%s" % (sub, sub), "~/" + sub, "ask", "-a", link, "hi")
        refused(h, dev, env, "-a ~/%s/note.md itself: exit 2" % sub, "~/" + sub, "ask", "-a", f, "hi")
    names = (("a.env", "ends in .env"), ("k.pem", "ends in .pem"), ("k.key", "ends in .key"), ("token.txt", "starts with token"),
             ("secret-1", "starts with secret"), ("id_rsa.pub", "starts with id_rsa"), ("auth.json", "is auth.json"),
             ("models.json", "is models.json"), ("id_ed25519", "starts with id_ed25519"), ("id_ecdsa.pub", "starts with id_ecdsa"),
             ("id_dsa", "starts with id_dsa"), ("c.p12", "ends in .p12"), ("c.pfx", "ends in .pfx"), ("db.kdbx", "ends in .kdbx"))
    for name, why in names:
        f = h.write("data/" + name, "fake\n")
        refused(h, dev, env, "-a %s: exit 2, the rule says: %s" % (name, why), why, "ask", "-a", f, "hi")
        link = os.path.join(h.work, "n-" + name.replace(".", "_") + ".md")
        os.symlink(f, link)
        refused(h, dev, env, "-a through a link to %s: the rule is checked on the target" % name, why, "ask", "-a", link, "hi")
    for name in (".netrc", ".git-credentials", ".npmrc", ".pypirc"):
        f = h.write(name, "fake\n")
        link = os.path.join(h.work, "f-%s.md" % name.strip("."))
        os.symlink(f, link)
        refused(h, dev, env, "-a through a link to ~/%s: exit 2, the rule names the file" % name, "the file ~/" + name, "ask", "-a", link, "hi")
    # A folder or a file that an environment variable names, when it is set.
    for var, sub, why in (("XDG_CONFIG_HOME", "xdgconf", "under $XDG_CONFIG_HOME"), ("TIINY_AUTH_DIR", "authdir", "under $TIINY_AUTH_DIR"),
                          ("TTT_SELECT_CONFIG", "sel/c.json", "the file $TTT_SELECT_CONFIG")):
        f = h.write("data/%s/note.md" % sub, "fake\n") if var != "TTT_SELECT_CONFIG" else h.vendor("data/" + sub, dev.addr, dev.key)
        link = os.path.join(h.work, "v-%s.md" % var)
        os.symlink(f, link)
        target = os.path.join(h.root, "data", sub) if var != "TTT_SELECT_CONFIG" else f
        refused(h, dev, dict(env, **{var: target}), "-a through a link into the place $%s names: exit 2, the rule names it" % var, why,
                "ask", "-a", link, "hi")
    # A deny entry that is itself a link: the files behind it are still denied.
    k = Work()
    kdev = FakeDevice(running=[CHAT]).start()
    kenv = k.legacy(kdev)
    for entry, rel, why in ((".ssh", "dots/ssh/k.md", "~/.ssh"), (".aws", "dots/aws/c.md", "~/.aws"), (".netrc", "dots/netrc", "~/.netrc")):
        f = k.write(rel, "fake\n")
        os.symlink(os.path.dirname(f) if entry != ".netrc" else f, os.path.join(k.root, entry))
        refused(k, kdev, kenv, "~/%s is a link: a file behind it is exit 2, the rule names it" % entry, why, "ask", "-a", f, "hi")
    kdev.stop()
    # ~/.claude.json and its backups; $TIINY_TOKEN_FILE; $TTT_SELECT_CONFIG only when its value is a path.
    for name in (".claude.json", ".claude.json.backup", ".claude.json.bak-1"):
        f = h.write(name, "fake\n")
        link = os.path.join(h.work, "cj-%s.md" % name.strip("."))
        os.symlink(f, link)
        refused(h, dev, env, "-a through a link to ~/%s: exit 2, the rule names ~/.claude.json" % name, "~/.claude.json", "ask", "-a", link, "hi")
    tok = h.write("data/tokfile", "fake\n")
    tlink = os.path.join(h.work, "tok.md")
    os.symlink(tok, tlink)
    refused(h, dev, dict(env, TIINY_TOKEN_FILE=tok), "-a through a link to the file $TIINY_TOKEN_FILE names: exit 2",
            "the file $TIINY_TOKEN_FILE", "ask", "-a", tlink, "hi")
    t0 = scanner()
    deny0 = getattr(t0, "deny_rule", lambda *a: "no deny_rule function")
    saved = os.environ.get("TTT_SELECT_CONFIG")
    os.environ["TTT_SELECT_CONFIG"] = "work"
    try:
        got = deny0(os.path.join(os.getcwd(), "work"), "/home/u")
    except t0.Refused as e:
        got = "refused: %s" % e
    check("TTT_SELECT_CONFIG=work (a name, not a path, unknown) is refused, and the message names the variable",
          str(got).startswith("refused:") and "$TTT_SELECT_CONFIG" in str(got), got)
    os.environ["TTT_SELECT_CONFIG"] = "/srv-scratch/dir/c.json"
    got = deny0("/srv-scratch/dir/c.json", "/home/u")
    check("TTT_SELECT_CONFIG=/path/c.json denies that file", bool(got) and "$TTT_SELECT_CONFIG" in got, got)
    if saved is None:
        del os.environ["TTT_SELECT_CONFIG"]
    else:
        os.environ["TTT_SELECT_CONFIG"] = saved
    ok = h.write("data/notes.json", "fine\n")
    r, c = sent(h, dev, env, "ask", "-a", ok, "read")
    check("a name that no rule matches is attached", r[0] == 0 and c, (r, c))

    # The rules for /root, /etc/borgmatic.d and /etc/shadow are checked by path; those files are not read.
    t = scanner()
    deny_rule = getattr(t, "deny_rule", lambda *a: "no deny_rule function")
    for path, why in (("/home/u/.claude/x", "~/.claude"), ("/home/u/.aws/credentials", "~/.aws"), ("/home/u/.netrc", "~/.netrc"),
                      ("/home/u/.local/tiiny/c.json", "~/.local/tiiny"), ("/root/x.md", "/root"), ("/root", "/root"), ("/etc/borgmatic.d/a.yaml", "/etc/borgmatic.d"),
                      ("/etc/shadow", "/etc/shadow"), ("/home/u/.ssh/k", "~/.ssh"), ("/home/u/.pi/agent/m", "~/.pi")):
        got = deny_rule(path, "/home/u")
        check("deny_rule(%s) names %s" % (path, why), bool(got) and why in got, got)
    for path in ("/rootless/x.md", "/etc/shadow-notes/x", "/etc/hostname", "/home/u/.sshx/k", "/home/u/proj/.git/HEAD", "/etc/ssh/ssh_config", "/home/u/service.json",
                 "/home/u/a.environment", "/home/u/notes.md"):
        got = deny_rule(path, "/home/u")
        check("deny_rule(%s) is None" % path, got is None, got)

    # The size of all text attachments in one message: 1 MiB.
    big = h.write("data/exact.txt", "x" * (1024 * 1024))
    over = h.write("data/over.txt", "x" * (1024 * 1024 + 1))
    r, c = sent(h, dev, env, "ask", "-a", big, "read")
    check("1 MiB of text is attached", r[0] == 0 and c and len(c[-1]) > 1024 * 1024, (r[0], r[2]))
    refused(h, dev, env, "1 MiB + 1 of text: exit 2, one line, the device is not asked", "1 MiB", "ask", "-a", over, "hi")
    half = h.write("data/half.txt", "y" * (600 * 1024))
    half2 = h.write("data/half2.txt", "z" * (600 * 1024))
    r = refused(h, dev, env, "two files of 600 KiB: the total is over, exit 2", "1 MiB", "ask", "-a", half, "-a", half2, "hi")
    check("the over-size message is one line", len(r[2].strip().splitlines()) == 1, r[2])
    dev.stop()


def picture_checks():
    print("== a picture is read and its first bytes are checked (F5, L1, L3) ==")
    h = Work()
    dev = FakeDevice(running=[CHAT], installed=[CHAT, OCR]).start()
    env = h.legacy(dev)
    # F5: a picture that cannot be read is exit 2 before the device is asked, also with -M and a text-only model loaded.
    locked = raw(h, "locked.png", PNG)
    os.chmod(locked, 0)
    mcp = h.write("tools.json", '{"mcpServers": {"x": {"command": "/usr/bin/true"}}}')
    for argv in (("ask", "-a", locked, "hi"), ("ask", "-M", mcp, "-a", locked, "hi"), ("prompt", "-a", locked, "hi")):
        n = len(dev.requests)
        r = h.ttt(*argv, env=env)
        if "-M" in argv and r[0] == 3 and "fastmcp" in r[2]:
            print("  skip  `ask -M` case: no python on this host has fastmcp (run test_attach on a host that has it)")
            continue
        check("`%s` with a picture that cannot be read: exit 2, no device call, no model swap" % " ".join(argv[:2]),
              r[0] == 2 and "cannot read" in r[2] and "locked.png" in r[2] and not posts(dev, n) and dev.running == [CHAT],
              (r, posts(dev, n), dev.running))
    # L1: the first bytes must match the type of the name.
    sigs = {"png": PNG, "jpg": b"\xff\xd8\xff\xe0" + PNG, "jpeg": b"\xff\xd8\xff" + PNG, "gif": b"GIF89a" + PNG,
            "webp": b"RIFF\x10\0\0\0WEBPVP8 " + PNG, "bmp": b"BM" + PNG}
    for kind, data in sigs.items():
        f = raw(h, "ok." + kind, data)
        r, c = sent(h, dev, env, "ask", "-a", f, "what?")
        check("a real .%s is attached" % kind, r[0] == 0 and c and isinstance(c[-1], list), (r, c))
        name = "jpeg" if kind == "jpg" else kind
        bad = raw(h, "bad." + kind, b"this is text, not a picture\n")
        n = len(dev.requests)
        r = h.ttt("ask", "-a", bad, "what?", env=env)
        check("text in a file named .%s: exit 2, the message says the file is not a %s, no device call" % (kind, name),
              r[0] == 2 and "not a %s picture" % name in r[2].lower() and not posts(dev, n), (r, posts(dev, n)))
    other = raw(h, "swapped.png", b"\xff\xd8\xff" + PNG)
    r = h.ttt("ask", "-a", other, "what?", env=env)
    check("a JPEG named .png: exit 2", r[0] == 2 and "not a png picture" in r[2].lower(), r)
    # L3: the second read opens without blocking and finds a regular file of the same size.
    import json
    t = os.path.join(os.path.dirname(HERE), "bin", "tiiny-attach.py")
    fifo = os.path.join(h.root, "swap.txt")
    os.mkfifo(fifo)
    same = h.write("same.txt", "abc\n")
    for name, path, size in (("a FIFO that took the place of the file", fifo, 4), ("a file that grew", same, 2)):
        try:
            p = subprocess.run([sys.executable, "-I", t, "blocks"], capture_output=True, text=True, input="hi", timeout=8,
                               env=dict(env, TTT_ATTACH=json.dumps([path]), TTT_ATTACH_SIZES=json.dumps([ident(path, size)])))
            got = (p.returncode, p.stderr)
        except subprocess.TimeoutExpired:
            got = ("hang", "")
        check("second read, %s: exit 2, no hang" % name, got[0] == 2 and "changed" in got[1], got)
    p = subprocess.run([sys.executable, "-I", t, "blocks"], capture_output=True, text=True, input="hi", timeout=8,
                       env=dict(env, TTT_ATTACH=json.dumps([same]), TTT_ATTACH_SIZES=json.dumps([ident(same)])))
    check("second read of the same file: the block", p.returncode == 0 and p.stdout == "hi\n\n" + block("same.txt", "abc\n"), p)
    # The send-time read of a picture is guarded the same way as the second read of a text file.
    bin_dir = os.path.join(os.path.dirname(HERE), "bin")
    code = "import sys; sys.path.insert(0, %r); import tiinylib as t; sys.stdout.write(str(len(t.with_pictures('x'))))" % bin_dir
    pfifo = os.path.join(h.root, "swap.png")
    os.mkfifo(pfifo)
    good = raw(h, "again.png", PNG)
    for name, path, size in (("a FIFO that took the place of the picture", pfifo, len(PNG)), ("a picture that grew", good, 3)):
        try:
            p = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=8,
                               env=dict(env, TTT_PICTURES="1", TTT_ATTACH=json.dumps([path]), TTT_ATTACH_SIZES=json.dumps([ident(path, size)])))
            got = (p.returncode, p.stderr)
        except subprocess.TimeoutExpired:
            got = ("hang", "")
        check("send-time read of %s: exit 2, no hang" % name, got[0] == 2 and "changed" in got[1], got)
    p = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=8,
                       env=dict(env, TTT_PICTURES="1", TTT_ATTACH=json.dumps([good]), TTT_ATTACH_SIZES=json.dumps([ident(good)])))
    check("send-time read of the same picture: two parts", p.returncode == 0 and p.stdout == "2", p)
    # Identity: a swap to another regular file of the same size, or a touched file, is refused.
    twin = h.write("twin.txt", "xyz\n")
    first = ident(same)
    ptwin = raw(h, "twin.png", PNG)
    pfirst = ident(good)
    def again(mode, path, rec, label):
        args = ["blocks"] if mode == "text" else ["-c", code]
        env2 = dict(env, TTT_ATTACH=json.dumps([path]), TTT_ATTACH_SIZES=json.dumps([rec]))
        if mode == "picture":
            env2["TTT_PICTURES"] = "1"
        try:
            p = subprocess.run([sys.executable, "-I"] + ([t, "blocks"] if mode == "text" else args), capture_output=True,
                               text=True, input="hi", timeout=8, env=env2)
            got = (p.returncode, p.stderr)
        except subprocess.TimeoutExpired:
            got = ("hang", "")
        check("%s read, %s: exit 2, the message says it changed" % (mode, label), got[0] == 2 and "changed" in got[1], got)
    again("text", twin, first, "a different file of the same size took its place")
    again("picture", ptwin, pfirst, "a different file of the same size took its place")
    os.utime(same, ns=(first[3] + 10**9, first[3] + 10**9))
    again("text", same, first, "the same file with a new mtime")
    os.utime(good, ns=(pfirst[3] + 10**9, pfirst[3] + 10**9))
    again("picture", good, pfirst, "the same picture with a new mtime")
    os.chmod(locked, 0o600)
    dev.stop()


def ocr_same():
    print("== ttt ocr and --attach do not drift (L2) ==")
    h = Work()
    png = raw(h, "p.png", PNG)
    src = open(os.path.join(os.path.dirname(HERE), "bin", "ttt")).read()
    ocr = src[src.index("# OCR is a feeding step"):]
    ocr = ocr[:ocr.index("PYEOF", ocr.index("PYEOF") + 1)]
    check("ttt ocr has no picture type table of its own: it uses tiinylib.picture_kind and data_url",
          "mime=" not in ocr and "picture_kind" in ocr and "data_url" in ocr, ocr[-900:])

    def run(running, installed, *argv, setting=None):
        dev = FakeDevice(running=running, installed=installed).start()
        env = h.legacy(dev)
        if setting:
            h.ttt("config", "set", *setting, env=env)
        n = len(dev.requests)
        r = h.ttt(*argv, env=env)
        got = [(b["model"], b["messages"][-1]["content"]) for b in bodies(dev, n)]
        loaded = list(dev.running)
        dev.stop()
        return r, got, loaded

    r, got, _ = run([OCR], [CHAT, OCR], "ocr", png)
    a, b, _ = run([OCR], [CHAT, OCR], "ask", "-a", png, "x")
    img = lambda g: [p for g_ in g for p in (g_[1] if isinstance(g_[1], list) else []) if p.get("type") == "image_url"]
    check("the same picture: the same data URL in both", r[0] == 0 and img(got) and img(got) == img(b), (r, got, b))
    for running, installed, name in (([CHAT], [CHAT, OCR], "a text-only model is loaded"), ([], [CHAT, OCR], "nothing is loaded"),
                                      ([OCR], [CHAT, OCR], "a picture model is loaded")):
        r, got, loaded = run(running, installed, "ocr", png)
        r2, got2, loaded2 = run(running, installed, "ask", "-a", png, "x")
        check("%s: ocr and ask -a use the same model and leave the same one loaded" % name,
              r[0] == 0 and r2[0] == 0 and [m for m, _ in got] == [m for m, _ in got2] and loaded == loaded2,
              (r, r2, got, got2, loaded, loaded2))
    # Plan D7, on purpose: a second picture model is loaded. `ocr` swaps to its own model;
    # `ask -a` keeps the loaded picture model, as it keeps it for any other question.
    other = "Qwen/Qwen3.6-35B-A3B"
    fakedevice.TYPES[other] = "Image-Text-to-Text"
    r, got, loaded = run([other], [CHAT, OCR, other], "ocr", png)
    r2, got2, loaded2 = run([other], [CHAT, OCR, other], "ask", "-a", png, "x")
    check("a second picture model is loaded: ocr swaps to %s, ask -a keeps %s (plan D7)" % (OCR, other),
          r[0] == 0 and r2[0] == 0 and loaded == [OCR] and loaded2 == [other]
          and [m for m, _ in got] == [OCR] and [m for m, _ in got2] == [other], (r, r2, got, got2, loaded, loaded2))
    r, got, loaded = run([CHAT], [CHAT], "ocr", png)
    r2, got2, loaded2 = run([CHAT], [CHAT], "ask", "-a", png, "x")
    check("no picture model installed: both are exit 1 and neither changes the loaded model",
          r[0] == 1 and r2[0] == 1 and loaded == loaded2 == [CHAT], (r, r2, loaded, loaded2))


def big():
    print("== a long message: the text goes to the device whole ==")
    h = Work()
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev)
    f96 = h.write("f96.txt", "x" * (96 * 1024))
    typed = "y" * 40000
    r, c = sent(h, dev, env, "ask", "-a", f96, typed)
    check("a 96 KiB file and 40 KB of typed text reach the device",
          r[0] == 0 and c and c[-1] == typed + "\n\n" + block("f96.txt", "x" * (96 * 1024)), (r[0], r[2][-200:], [len(x) for x in c]))
    r, c = sent(h, dev, env, "prompt", "-a", f96, stdin=typed)
    check("a 96 KiB file and 40 KB on stdin reach the device",
          r[0] == 0 and c and c[-1] == typed + "\n\n" + block("f96.txt", "x" * (96 * 1024)), (r[0], r[2][-200:], [len(x) for x in c]))
    r, c = sent(h, dev, env, "prompt", stdin="z" * 300000)
    check("300 KB on stdin with no attachment reaches the device",
          r[0] == 0 and c and c[-1] == "z" * 300000, (r[0], r[2][-200:], [len(x) for x in c]))
    f1m = h.write("f1m.txt", "w" * (1024 * 1024))
    r, c = sent(h, dev, env, "ask", "-a", f1m, "go")
    check("1 MiB of text in all is the limit, and it is sent",
          r[0] == 0 and c and c[-1] == "go\n\n" + block("f1m.txt", "w" * (1024 * 1024)), (r[0], r[2][-200:], [len(x) for x in c]))
    dev.stop()


def deny4():
    print("== the deny list: links at ~/.claude.json*, TTT_SELECT_CONFIG paths, more names, the vendor configs ==")
    h = Work()
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev)
    # F2 (a): a home entry that matches the prefix and is a link.
    for name in (".claude.json", ".claude.json.bak"):
        target = h.write("elsewhere/cj-" + name.strip("."), "fake\n")
        os.symlink(target, os.path.join(h.root, name))
        refused(h, dev, env, "~/%s is a link: -a on the link is exit 2" % name, "~/.claude.json", "ask", "-a", os.path.join(h.root, name), "hi")
        refused(h, dev, env, "~/%s is a link: -a on its target is exit 2" % name, "~/.claude.json", "ask", "-a", target, "hi")
    # F2 (b): one rule for "is a path", in tiinylib, and the deny list uses it.
    is_path = getattr(tiinylib_mod(), "is_config_path", None)
    check("tiinylib.is_config_path: a/b, /x and c.json are paths; a bare name is not",
          is_path is not None and [is_path(v) for v in ("a/b", "/x", "c.json", "work")] == [True, True, True, False],
          is_path)
    t = scanner()
    scratch = os.path.join(h.root, "sel")
    os.makedirs(scratch)
    cfg = h.write("sel/c.json", "fake\n")
    saved, cwd = os.environ.get("TTT_SELECT_CONFIG"), os.getcwd()
    os.environ["TTT_SELECT_CONFIG"] = "c.json"
    os.chdir(scratch)
    try:
        got = t.deny_rule(os.path.realpath(cfg), "/home/u")
    finally:
        os.chdir(cwd)
        if saved is None:
            del os.environ["TTT_SELECT_CONFIG"]
        else:
            os.environ["TTT_SELECT_CONFIG"] = saved
    check("TTT_SELECT_CONFIG=c.json (ends in .json) denies that file in the current folder", bool(got), got)
    # F3: more names.
    names = (".env.local", ".env.production", ".envrc", "credentials", "credentials.json", "service-account.json",
             "service-account-prod.json", "kubeconfig", ".pgpass", ".my.cnf", ".htpasswd", "oauth.json",
             "terraform.tfvars", "a.jks", "a.keystore", "a.ppk")
    for name in names:
        got = t.deny_rule("/home/u/work/" + name, "/home/u")
        check("deny_rule(%s) names a rule" % name, bool(got), got)
    for name in ("environment.md", "credentials-notes.md", "service-notes.json", "notes.md"):
        got = t.deny_rule("/home/u/work/" + name, "/home/u")
        check("deny_rule(%s) is None" % name, got is None, got)
    for name in ("credentials.json", "kubeconfig", "oauth.json", "service-account.json"):
        h.write("work/" + name, "fake\n")
        refused(h, dev, env, "@./%s: exit 2" % name, "deny list", "ask", "read @./" + name)
    # F3: a vendor config that devices.toml names, outside ~/.local/tiiny.
    out = h.write("data/unit-key.json", '{"authKey": "fake-key"}\n')
    other = h.write("data/other.json", '{"authKey": "fake-two"}\n')
    h.write(".config/ttt/devices.toml", '[[device]]\nname = "u1"\nip = "192.0.2.9"\nconfig = "%s"\n'
            '[[device]]\nname = "u2"\nconfig = "%s"\n' % (out, other))
    refused(h, dev, env, "-a on the config= file of a devices.toml entry: exit 2", "vendor config", "ask", "-a", out, "hi")
    refused(h, dev, env, "-a on the config= file of a second entry: exit 2", "vendor config", "ask", "-a", other, "hi")
    link = os.path.join(h.work, "cfg-link.md")
    os.symlink(out, link)
    refused(h, dev, env, "-a through a link to that file: exit 2", "vendor config", "ask", "-a", link, "hi")
    r, c = sent(h, dev, env, "ask", "-a", h.write("data/fine.md", "ok\n"), "read")
    check("control: another file is attached with the registry in place", r[0] == 0 and c, (r, c))
    dev.stop()


def deny5():
    print("== the deny list fails closed: an unreadable devices.toml, a selected config that cannot be read, unnamed entries ==")
    h = Work()
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev)
    fine = h.write("data/fine.md", "ok\n")
    r, c = sent(h, dev, env, "ask", "-a", fine, "read")
    check("control: no devices.toml is not an error", r[0] == 0 and c, (r, c))
    h.write(".config/ttt/devices.toml", "[[device\nname = \n")
    n = len(dev.requests)
    r = h.ttt("ask", "-a", fine, "hi", env=env)
    check("devices.toml that does not parse: -a is exit 2, one line that names devices.toml, the device is not asked",
          r[0] == 2 and "devices.toml" in r[2] and len(r[2].strip().splitlines()) == 1 and not posts(dev, n), (r, posts(dev, n)))
    h.write("work/a.md", "alpha\n")
    r = h.ttt("ask", "read @./a.md", env=env)
    check("devices.toml that does not parse: @path is exit 2 and names devices.toml", r[0] == 2 and "devices.toml" in r[2], r)
    os.chmod(os.path.join(h.root, ".config/ttt/devices.toml"), 0)
    r = h.ttt("ask", "-a", fine, "hi", env=env)
    check("devices.toml that cannot be read: -a is exit 2 and names devices.toml",
          os.geteuid() == 0 or (r[0] == 2 and "devices.toml" in r[2]), r)
    os.chmod(os.path.join(h.root, ".config/ttt/devices.toml"), 0o600)
    # Entries with no name, and two with one name: every config= counts.
    one = h.write("data/one.json", '{"authKey": "fake-1"}\n')
    two = h.write("data/two.json", '{"authKey": "fake-2"}\n')
    three = h.write("data/three.json", '{"authKey": "fake-3"}\n')
    h.write(".config/ttt/devices.toml", '[[device]]\nconfig = "%s"\n[[device]]\nname = "d"\nconfig = "%s"\n'
            '[[device]]\nname = "d"\nconfig = "%s"\n' % (one, two, three))
    for f, what in ((one, "an entry with no name"), (two, "the first of two entries with one name"), (three, "the second of two")):
        refused(h, dev, env, "-a on the config= file of %s: exit 2" % what, "vendor config", "ask", "-a", f, "hi")
    # The selected config cannot be read: exit 2 with the cause, and the registry files are still denied by name.
    ghost = dict(env, TTT_DEVICE="ghost")
    refused(h, dev, ghost, "TTT_DEVICE names an unknown unit: -a on another file is exit 2 and the message names TTT_DEVICE", "$TTT_DEVICE", "ask", "-a", fine, "hi")
    refused(h, dev, dict(env, TTT_SELECT_CONFIG="nosuch"), "TTT_SELECT_CONFIG names an unknown unit: exit 2 and the message names TTT_SELECT_CONFIG",
            "$TTT_SELECT_CONFIG", "ask", "-a", fine, "hi")
    refused(h, dev, ghost, "the same, and a registry config is still denied by its rule", "vendor config", "ask", "-a", one, "hi")
    dev.stop()


def deny6():
    print("== the registry: shapes that are not [[device]] tables, and a device with no vendor config ==")
    h = Work()
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev)
    fine = h.write("data/fine.md", "ok\n")
    toml = os.path.join(h.root, ".config/ttt/devices.toml")
    for body, why in (('[device]\nname = "x"\nconfig = "/x.json"\n', "a single [device] table"), ('device = "x"\n', 'device = "x"'),
                      ('device = [1, "x"]\n', 'device = [1, "x"]'), ("device = 5\n", "device = 5")):
        h.write(".config/ttt/devices.toml", body)
        n = len(dev.requests)
        r = h.ttt("ask", "-a", fine, "hi", env=env)
        check("devices.toml with %s: -a is exit 2, no traceback, the cause is [[device]] tables" % why,
              r[0] == 2 and "[[device]] tables" in r[2] and "devices.toml" in r[2] and "Traceback" not in r[2] and not posts(dev, n), (r, posts(dev, n)))
    h.write(".config/ttt/devices.toml", '[[device]]\nname = "x"\nconfig = 5\n')
    r = h.ttt("ask", "-a", fine, "hi", env=env)
    check("config = 5: -a is exit 2, no traceback, the message names config",
          r[0] == 2 and "config" in r[2] and "devices.toml" in r[2] and "Traceback" not in r[2], r)
    # A device with an address and no vendor config: -a works as ask does.
    h.write(".config/ttt/devices.toml", '[[device]]\nname = "lab"\nip = "%s"\n' % dev.addr)
    lab = dict(env, TTT_DEVICE="lab")
    r, c = sent(h, dev, lab, "ask", "hi")
    check("control: a registry device with ip and no vendor config works for ask", r[0] == 0 and c, (r, c))
    r, c = sent(h, dev, lab, "ask", "-a", fine, "read")
    check("the same device works for -a: a config file that does not exist holds no secret",
          r[0] == 0 and c and c[-1] == "read\n\n" + block("fine.md", "ok\n"), (r, c))
    # A registry config= that names a file that is not there: skipped. One that is there is denied.
    h.write(".config/ttt/devices.toml", '[[device]]\nname = "lab"\nip = "%s"\nconfig = "%s/nowhere.json"\n' % (dev.addr, h.root))
    r, c = sent(h, dev, lab, "ask", "-a", fine, "read")
    check("config= names a file that does not exist: -a still works", r[0] == 0 and c, (r, c))
    dev.stop()


def deny7():
    print("== $TTT_CONFIG is a place the deny list knows; a read error is a refusal, not a traceback ==")
    h = Work()
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev)
    cfg = h.write("elsewhere/ttt.cfg", "TIINY_AUTH_KEY = MARK_FAKEKEY\n")
    refused(h, dev, dict(env, TTT_CONFIG=cfg), "-a on the file $TTT_CONFIG names (outside ~/.config): exit 2, the rule names it",
            "the file $TTT_CONFIG", "ask", "-a", cfg, "hi")
    wcfg = h.write("work/ttt.cfg", "TIINY_AUTH_KEY = MARK_FAKEKEY\n")
    refused(h, dev, dict(env, TTT_CONFIG=wcfg), "@./ttt.cfg when $TTT_CONFIG names it: exit 2, the rule names it",
            "the file $TTT_CONFIG", "ask", "read @./ttt.cfg")
    pc = h.write("elsewhere/pcsvr/etc/pcsvr-api.yaml", "fake: 1\n")
    refused(h, dev, dict(env, PCSVR_DIR=os.path.join(h.root, "elsewhere/pcsvr")), "-a on a file under the folder $PCSVR_DIR names: exit 2, the rule names it",
            "under $PCSVR_DIR", "ask", "-a", pc, "hi")
    other = h.write("elsewhere/notes.md", "fine\n")
    r, c = sent(h, dev, dict(env, TTT_CONFIG=cfg), "ask", "-a", other, "read")
    check("control: another file is attached when $TTT_CONFIG is set", r[0] == 0 and c, (r, c))
    n = len(dev.requests)
    r = h.ttt("ask", "-a", "/proc/self/mem", "hi", env=env)
    check("-a /proc/self/mem: exit 2, one line, no traceback, the device is not asked (the deny list names /proc)",
          r[0] == 2 and "deny list" in r[2] and "Traceback" not in r[2] and not posts(dev, n), (r, posts(dev, n)))
    # A read error of a file that is not denied is a refusal that says "cannot read", not a traceback.
    t = scanner()
    plain = h.write("data/plain.txt", "ok\n")

    class Broken:
        def read(self, n):
            raise OSError(5, "Input/output error")

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def close(self):
            pass

    real_opened = t.opened
    t.opened = lambda path, ident=None: (Broken(), os.stat(path))
    try:
        t.text_of(plain)
        got = "no Refused"
    except t.Refused as e:
        got = str(e)
    finally:
        t.opened = real_opened
    check("a read error of an attached file is Refused with \"cannot read\"", got.startswith("cannot read") and "Input/output error" in got, got)
    dev.stop()


def swap8():
    print("== a swap between the check and the identity record; /proc and /sys; help ==")
    import contextlib
    import io
    h = Work()
    t = scanner()
    secret = h.write(".ssh/id_x", "FAKE-SECRET-TEXT\n")
    fine = h.write("data/fine.md", "harmless\n")
    link = os.path.join(h.work, "l.md")
    os.symlink(fine, link)
    saved_home, saved_env = os.environ.get("HOME"), {k: os.environ.pop(k, None) for k in ("TTT_ATTACH", "TTT_ATTACH_SIZES")}
    os.environ["HOME"] = h.root
    real_total = t.total_text

    def swapping(paths):                 # runs after every check and before the identity record
        os.unlink(link)
        os.symlink(secret, link)
        return real_total(paths)

    t.total_text = swapping
    out, err = io.StringIO(), io.StringIO()
    old_stdin = sys.stdin
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = t.main(["files", "ask", "--attach=" + link, "--"])
        lines = out.getvalue().splitlines()
        sent_text, blocks_rc, blocks_err = "", None, ""
        if rc == 0 and len(lines) >= 3:
            os.environ["TTT_ATTACH"], os.environ["TTT_ATTACH_SIZES"] = lines[0], lines[2]
            sys.stdin = io.StringIO("hi")
            o2, e2 = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(o2), contextlib.redirect_stderr(e2):
                blocks_rc = t.main(["blocks"])
            sent_text, blocks_err = o2.getvalue(), e2.getvalue()
    finally:
        sys.stdin = old_stdin
        t.total_text = real_total
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        if saved_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = saved_home
    check("a link swapped to a denied file after the checks: the secret text is never in the message",
          "FAKE-SECRET-TEXT" not in sent_text and (rc == 2 or blocks_rc == 2), (rc, out.getvalue(), err.getvalue(), blocks_rc, sent_text, blocks_err))

    h2 = Work()
    dev = FakeDevice(running=[CHAT]).start()
    env = h2.legacy(dev)
    for path in ("/proc/self/environ", "/proc/self/status", "/sys/kernel/hostname"):
        r = h2.ttt("ask", "-a", path, "hi", env=env)
        check("-a %s is refused by the deny list, not by what the file holds" % path,
              r[0] == 2 and "deny list" in r[2] and ("under /proc" in r[2] or "under /sys" in r[2]), r)

    # An environment place is compared by its real path: a variable set through a link still denies.
    t = scanner()
    real_dir = os.path.join(h.root, "real-auth")
    os.makedirs(real_dir)
    inner = h.write("real-auth/k.json", "fake\n")
    os.symlink(real_dir, os.path.join(h.root, "auth-link"))
    cfgfile = h.write("real-cfg/ttt.cfg", "fake\n")
    os.symlink(cfgfile, os.path.join(h.root, "cfg-link"))
    keep = {k: os.environ.get(k) for k in ("TIINY_AUTH_DIR", "TTT_CONFIG")}
    try:
        os.environ["TIINY_AUTH_DIR"] = os.path.join(h.root, "auth-link")
        got = t.deny_rule(os.path.realpath(inner), "/home/u")
        check("TIINY_AUTH_DIR set through a link: a file under the real folder is denied", bool(got) and "$TIINY_AUTH_DIR" in got, got)
        os.environ["TTT_CONFIG"] = os.path.join(h.root, "cfg-link")
        got = t.deny_rule(os.path.realpath(cfgfile), "/home/u")
        check("TTT_CONFIG set through a link: the real file is denied", bool(got) and "$TTT_CONFIG" in got, got)
    finally:
        for k, v in keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    # A picture does not count toward the 1 MiB of text (the manual says so); text alone is limited.
    big_png = raw(h, "big.png", PNG + b"\0" * (2 * 1024 * 1024))
    small = h.write("data/small.txt", "x\n")
    try:
        t.total_text([big_png, small])
        ok = True
    except t.Refused as e:
        ok = str(e)
    check("a 2 MiB picture and a small text file: the total is not over", ok is True, ok)
    over = h.write("data/over.txt", "x" * (1024 * 1024 + 1))
    try:
        t.total_text([big_png, over])
        ok = "no Refused"
    except t.Refused:
        ok = True
    check("a picture and text over 1 MiB: the text alone is over", ok is True, ok)
    r = h2.ttt("ask", "--help", env=env)
    check("the help of ask lists jpeg with the picture types", "jpeg" in r[1], r[1][-300:])
    dev.stop()


def pin8():
    """Each layer of the round-8 fix is the only guard in one case, so removing any one of them fails a case."""
    print("== the swap window: each guard alone ==")
    import contextlib
    import io
    import json
    h = Work()
    t = scanner()
    secret = h.write(".ssh/id_x", "FAKE-SECRET-TEXT\n")
    here = os.path.join(os.path.dirname(HERE), "bin", "tiiny-attach.py")

    def blocks(path, ident, pictures="0"):
        """`tiiny-attach.py blocks` as a process: path and identity as bin/ttt hands them over."""
        e = dict(h.env(), HOME=h.root, TTT_ATTACH=json.dumps([path]), TTT_ATTACH_SIZES=json.dumps([ident]), TTT_PICTURES=pictures)
        return subprocess.run([sys.executable, "-I", here, "blocks"], capture_output=True, text=True, input="hi", env=e, cwd=h.work)

    # 1. A link to a denied file, and the identity of that denied file itself: only the deny list can refuse it.
    link = os.path.join(h.work, "l.md")
    os.symlink(secret, link)
    r = blocks(link, ident(secret))
    check("blocks: a link to ~/.ssh/id_x with the identity of that file is exit 2, under ~/.ssh, no secret in the output",
          r.returncode == 2 and "under ~/.ssh" in r.stderr and "FAKE-SECRET-TEXT" not in r.stdout, (r.returncode, r.stdout, r.stderr))
    # 2. The same for a picture name: `blocks` never opens a picture, so the deny list at the send is the only guard.
    plink = os.path.join(h.work, "p.png")
    os.symlink(secret, plink)
    r = blocks(plink, ident(secret), "1")
    check("blocks: a picture link to ~/.ssh/id_x is exit 2, under ~/.ssh (the deny list at the send)",
          r.returncode == 2 and "under ~/.ssh" in r.stderr, (r.returncode, r.stdout, r.stderr))
    # 3. The deny list on the open file: the name is harmless, the file that opens is denied.
    fine = h.write("data/fine.md", "harmless\n")
    real_open, home = t.open_regular, os.environ.get("HOME")
    t.open_regular = lambda path, ident=None: real_open(secret, None)
    os.environ["HOME"] = h.root
    try:
        t.text_of(fine)
        got = "no Refused"
    except t.Refused as e:
        got = str(e)
    finally:
        t.open_regular = real_open
        if home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = home
    check("text_of: a harmless name that opens ~/.ssh/id_x is refused by the deny list on the open file (not by the name)",
          "under ~/.ssh" in got or "deny list" in got, got)
    # 4. The identity of a text attachment is the one of the file that was checked: a swap to another harmless file is seen.
    a = h.write("data/a.md", "alpha\n")
    b = h.write("data/b.md", "bravo, a longer file\n")
    lk = os.path.join(h.work, "s.md")
    os.symlink(a, lk)
    real_total = t.total_text

    def swap_to_b(paths):
        os.unlink(lk)
        os.symlink(b, lk)
        return real_total(paths)

    def files(link_path):
        out = io.StringIO()
        saved = os.environ.get("HOME")
        os.environ["HOME"] = h.root
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                rc = t.main(["files", "ask", "--attach=" + link_path, "--"])
        finally:
            if saved is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = saved
        return rc, out.getvalue().splitlines()

    t.total_text = swap_to_b
    try:
        rc, lines = files(lk)
    finally:
        t.total_text = real_total
    r = blocks(lk, json.loads(lines[2])[0]) if rc == 0 and len(lines) >= 3 else None
    check("a text link swapped to another harmless file between the check and the identity record: the send refuses it",
          r is not None and r.returncode == 2 and "changed since" in r.stderr and "bravo" not in r.stdout, (rc, lines, r and (r.returncode, r.stdout, r.stderr)))
    # 5. The same for a picture: the identity is the one of the picture that was checked.
    pa = raw(h, "data/pa.png", PNG)
    pb = raw(h, "data/pb.png", PNG + b"more bytes")
    pl = os.path.join(h.work, "q.png")
    os.symlink(pa, pl)

    def swap_pic(paths):
        os.unlink(pl)
        os.symlink(pb, pl)
        return real_total(paths)

    t.total_text = swap_pic
    try:
        rc, lines = files(pl)
    finally:
        t.total_text = real_total
    lib = tiinylib_mod()
    try:
        lib.data_url(pl, "png", json.loads(lines[2])[0] if rc == 0 and len(lines) >= 3 else None)
        got = "no Changed"
    except lib.Changed as e:
        got = "Changed: %s" % e
    check("a picture link swapped to another picture between the check and the identity record: the send sees a changed file",
          got.startswith("Changed"), (rc, lines, got))


def round9():
    print("== more names, a cap for a picture, and `words` that refuses ==")
    h = Work()
    dev = FakeDevice(running=[CHAT], installed=[CHAT, OCR]).start()
    env = h.legacy(dev)
    t = scanner()
    for group, paths in (
            ("token, secret or service[-_]account anywhere in the name, any case",
             ("/home/u/mytoken.txt", "/home/u/work/api_token", "/home/u/work/service_account.json", "/home/u/work/My-Secret.TXT",
              "/home/u/work/Service-Account-prod.json")),
            ("a folder of the home folder", ("/home/u/.azure/x", "/home/u/.password-store/a.gpg")),
            ("a file of the home folder", ("/home/u/.vault-token", "/home/u/.dockercfg", "/home/u/.s3cfg", "/home/u/.boto",
                                           "/home/u/.terraform.d/credentials.tfrc.json")),
            ("a file of /etc", ("/etc/shadow-", "/etc/gshadow", "/etc/ssh/ssh_host_rsa_key", "/etc/ssh/ssh_host_ed25519_key")),
            ("the config of a git checkout", ("/home/u/proj/.git/config", "/srv/x/y/.git/config"))):
        got = {path: t.deny_rule(path, "/home/u") for path in paths}
        check("deny list: %s" % group, all(got.values()), got)
    # A picture has a cap of 32 MiB, checked from the size before the file is read.
    cap = 32 * 1024 * 1024
    for size, ok in ((cap, True), (cap + 1, False)):
        path = os.path.join(h.root, "cap%d.png" % size)
        with open(path, "wb") as f:
            f.write(PNG)
            f.truncate(size)
        try:
            t.check(path)
            got = True
        except t.Refused as e:
            got = str(e)
        check("a picture of %s: %s" % ("32 MiB" if ok else "32 MiB + 1", "accepted" if ok else "exit 2 with the cap named"),
              got is True if ok else (got is not True and "32 MiB" in got), got)
    n = len(dev.requests)
    r = h.ttt("ask", "-a", os.path.join(h.root, "cap%d.png" % (cap + 1)), "hi", env=env)
    check("ask -a of a picture over 32 MiB: exit 2, the cap named, the device is not asked",
          r[0] == 2 and "32 MiB" in r[2] and not posts(dev, n), (r[0], r[2], posts(dev, n)))
    # `words` is a mode like the others: a refusal is exit 2 and one line, not a traceback.
    here = os.path.join(os.path.dirname(HERE), "bin", "tiiny-attach.py")
    p = subprocess.run([sys.executable, "-I", here, "words", "read @./nosuch"], capture_output=True, text=True, cwd=h.work,
                       env=dict(h.env(), HOME=h.root))
    check("words on an @path with no file: exit 2, one line, no traceback",
          p.returncode == 2 and "Traceback" not in p.stderr and len(p.stderr.strip().splitlines()) == 1, (p.returncode, p.stderr))
    # bin/ttt reads the status of `words`: when it fails, the typed words are not cut and sent.
    import shutil
    copy = os.path.join(h.root, "bin-copy")
    shutil.copytree(os.path.join(os.path.dirname(HERE), "bin"), copy, ignore=shutil.ignore_patterns("__pycache__"))
    helper = os.path.join(copy, "tiiny-attach.py")
    src = open(helper).read()
    assert 'elif mode == "words":\n' in src
    open(helper, "w").write(src.replace('elif mode == "words":\n', 'elif mode == "words":\n        print("ttt: --attach: simulated", file=sys.stderr)\n        return 2\n', 1))
    h.write("work/a.md", "alpha\n")
    n = len(dev.requests)
    r = subprocess.run([os.path.join(copy, "ttt"), "ask", "read @./a.md"], capture_output=True, text=True, env=env, cwd=h.work)
    check("ttt ask: when `words` fails the status is read: exit 2, the device is not asked",
          r.returncode == 2 and "simulated" in r.stderr and not posts(dev, n), (r.returncode, r.stderr, posts(dev, n)))
    dev.stop()


def git9b():
    print("== the config of a git repository, in every layout ==")
    t = scanner()
    for layout, paths in (
            ("a checkout", ("/home/u/proj/.git/config",)),
            ("a bare repository", ("/srv/x/y/repo.git/config", "/srv/x/y/.git/config")),
            ("a worktree", ("/home/u/proj/.git/worktrees/w1/config.worktree", "/home/u/proj/.git/config.worktree")),
            ("a submodule", ("/home/u/proj/.git/modules/sub/config", "/home/u/proj/.git/modules/sub/modules/inner/config"))):
        got = {path: t.deny_rule(path, "/home/u") for path in paths}
        check("deny list: the config of %s" % layout, all(got.values()), got)
    got = {path: t.deny_rule(path, "/home/u") for path in ("/home/u/proj/config", "/home/u/proj/.github/config",
                                                           "/home/u/proj/.git/HEAD", "/home/u/x.gitignore/config", "/home/u/proj/config.worktree")}
    check("deny list: a file named config with no .git in its path, and other files of .git, are not denied by this rule",
          not any(got.values()), got)


def tiinylib_mod():
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
    import tiinylib
    return tiinylib


GROUPS = {f.__name__: f for f in (big, deny4, deny5, deny6, deny7, swap8, pin8, round9, git9b, text, at, picture, model, words, trust, picture_checks, ocr_same)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped" % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
