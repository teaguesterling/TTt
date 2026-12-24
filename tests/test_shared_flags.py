#!/usr/bin/env python3
"""The shared flags of plan C: lookup by name, `-T` by name, agents.

    python3 tests/test_shared_flags.py [group …]

Hermetic: a throwaway home, a fake device, and a copy of the helper where a
test needs its own `share/` folder beside `bin/`.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
import test_options as to  # noqa: E402
from fakedevice import CHAT, CHAT2, EMB, MUSIC, RERANK, TTS, FakeDevice  # noqa: E402
from test_model_state import CODER, THINK  # noqa: E402  (it adds both to the fake device's types)
from test_device import Home, check  # noqa: E402
from test_phase2b import QIMG  # noqa: E402

BIN = os.path.join(os.path.dirname(HERE), "bin")


def put(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    return path


class Names:
    """A copy of bin/tiiny-names.py with its own share/ folder, a config
    directory, and a work folder to stand in."""

    def __init__(self):
        self.h = Home()
        r = self.h.root
        self.bin, self.cfg, self.cwd = (os.path.join(r, d) for d in ("copy/bin", "xdg", "work"))
        for d in (self.bin, self.cfg, self.cwd):
            os.makedirs(d)
        self.script = os.path.join(self.bin, "tiiny-names.py")
        if os.path.exists(os.path.join(BIN, "tiiny-names.py")):
            shutil.copy(os.path.join(BIN, "tiiny-names.py"), self.script)
        self.shipped = os.path.join(r, "copy/share/agents")

    def config(self, rel, text="x"):
        return put(os.path.join(self.cfg, "ttt", rel), text)

    def here(self, rel, text="x"):
        return put(os.path.join(self.cwd, rel), text)

    def run(self, *words):
        env = {"PATH": "/usr/bin:/bin", "HOME": self.h.root, "XDG_CONFIG_HOME": self.cfg}
        p = subprocess.run([sys.executable, "-I", self.script, *words], cwd=self.cwd,
                           env=env, capture_output=True, text=True, timeout=30)
        return p.returncode, p.stdout, p.stderr

    def find(self, kind, value):
        r = self.run("find", kind, value)
        return r[0], r[1].strip(), r[2]

    def agent(self, value):
        """(rc, the output lines, stderr) of `agent VALUE`."""
        r = self.run("agent", value)
        return r[0], r[1].split("\n")[:-1] if r[1] else [], r[2]


def same(a, b):
    return bool(a) and os.path.realpath(a) == os.path.realpath(b)


def refused(r):
    """Exit 2 with a message of ttt's own: not Python's, when the script is missing."""
    return r[0] == 2 and not r[1] and r[2].startswith("ttt: ") and "Traceback" not in r[2]


def find():
    print("== tiiny-names.py find: a path, or a name in the config directory ==")
    n = Names()
    t = n.here("t/pantry.md")
    r = n.find("templates", "./t/pantry.md")
    check("a path with a slash is that file", r[0] == 0 and same(r[1], t), r)
    here = n.here("pantry.md")
    r = n.find("templates", "./pantry.md")
    check("./NAME is the file in the current folder", r[0] == 0 and same(r[1], here), r)
    r = n.find("templates", "pantry.md")
    check("a bare file name is not read from the current folder: exit 2, and the message gives ./pantry.md",
          r[0] == 2 and not r[1] and ".md" in r[2] and "./pantry.md" in r[2] and "Traceback" not in r[2], r)

    n = Names()
    c = n.config("templates/pantry.md")
    r = n.find("templates", "pantry")
    check("a name is KIND/NAME.EXT in the config directory", r[0] == 0 and same(r[1], c), r)
    n.here("pantry")
    r = n.find("templates", "pantry")
    check("a file of that name in the current folder never wins over the config file",
          r[0] == 0 and same(r[1], c), r)

    n = Names()
    shipped = put(os.path.join(n.shipped, "code.md"))
    n.here("code")
    n.here("echo")
    r = n.find("agents", "code")
    check("agents: a file named `code` in the current folder does not hide the shipped agent",
          r[0] == 0 and same(r[1], shipped), r)
    r = n.find("mcp", "echo")
    check("mcp: a file named `echo` in the current folder is not read; the message gives the config path and ./echo",
          r[0] == 2 and not r[1] and os.path.join(n.cfg, "ttt/mcp/echo.json") in r[2] and "./echo" in r[2], r)
    r = n.find("mcp", "nope")
    check("not found: exit 2, and the message names the config path",
          r[0] == 2 and os.path.join(n.cfg, "ttt/mcp/nope.json") in r[2] and "Traceback" not in r[2], r)
    r = n.find("agents", "librarian.md")
    check("a name with its extension: exit 2, and the message says a name has no .md",
          r[0] == 2 and "without" in r[2] and ".md" in r[2], r)
    r = n.find("agents", "nope")
    check("agents, not found: the message names the config place and the shipped place",
          r[0] == 2 and os.path.join(n.cfg, "ttt/agents/nope.md") in r[2] and "share/agents/nope.md" in r[2], r)
    mine = n.config("agents/code.md")
    r = n.find("agents", "code")
    check("agents: the person's own file comes before the shipped one", r[0] == 0 and same(r[1], mine), r)

    n = Names()
    for bad in ("a b", ".hidden", "", "-x y"):
        r = n.find("mcp", bad)
        check("a bad name %r: exit 2, no traceback" % bad,
              refused(r), r)
    os.makedirs(os.path.join(n.cwd, "t"))
    r = n.find("templates", "./t/")
    check("a path that is a folder: exit 2", refused(r), r)
    r = n.find("templates", "./no/such.md")
    check("a path that does not exist: exit 2", refused(r), r)
    r = n.find("skills", "x")
    check("an unknown kind: exit 2, no traceback", refused(r), r)


LIBRARIAN = """---
name: librarian
description: Answers from the tiibrarian corpus, with citations.
model: fast            # a role, an alias or a model id; optional
mcp: librarian         # a name or a path, or a list of them; optional
template: cite         # a name or a path; optional
max_steps: 6           # optional
---
You answer only from the passages that the tools return. Cite each claim as [n].
"""


def agentfile():
    print("== tiiny-names.py agent: one markdown file, read without PyYAML ==")
    n = Names()
    a = n.config("agents/librarian.md", LIBRARIAN)
    mcp = n.config("mcp/librarian.json", "{}")
    cite = n.config("templates/cite.md")
    r = n.agent("librarian")
    check("the example of the design: path, model, template, max_steps, builtin, then the MCP file",
          r[0] == 0 and len(r[1]) == 6 and same(r[1][0], a) and r[1][1] == "fast" and same(r[1][2], cite)
          and r[1][3] == "6" and r[1][4] == "" and same(r[1][5], mcp) and not r[2], r)
    r2 = n.run("agent-body", a)
    check("agent-body prints the system prompt, without the frontmatter",
          r2[0] == 0 and r2[1].strip() == "You answer only from the passages that the tools return. Cite each claim as [n].", r2)

    for label, lines in (("[a, ./b.json]", "mcp: [a, ./b.json]"), ("- item lines", "mcp:\n  - a\n  - ./b.json")):
        n = Names()
        d = os.path.join(n.h.root, "elsewhere")
        a = put(os.path.join(d, "x.md"), "---\n%s\n---\nbody\n" % lines)
        ca, b = n.config("mcp/a.json", "{}"), put(os.path.join(d, "b.json"), "{}")
        r = n.agent(a)
        check("mcp as %s: two files; a path starts at the agent file's folder" % label,
              r[0] == 0 and len(r[1]) == 7 and same(r[1][5], ca) and same(r[1][6], b), r)

    n = Names()
    n.config("agents/p.md", "---\nmcp: pantry\ntemplate: pantry\n---\nbody\n")
    cm, ct = n.config("mcp/pantry.json", "{}"), n.config("templates/pantry.md")
    n.here("pantry", "{}")
    r = n.agent("p")
    check("inside an agent file a name never means a file in the current folder",
          r[0] == 0 and same(r[1][2], ct) and same(r[1][5], cm), r)
    n.config("agents/q.md", "---\nmcp: nope\n---\nbody\n")
    r = n.agent("q")
    check("an agent that names an MCP file that is not there: exit 2, the place is named",
          r[0] == 2 and "mcp/nope.json" in r[2] and "Traceback" not in r[2], r)

    n = Names()
    n.config("agents/cc.md", "---\nname: cc\ncolor: red\ntools: Read, Grep\n---\nbody\n")
    r = n.agent("cc")
    check("an unknown key and a Claude Code tools: line: exit 0, one warning for each",
          r[0] == 0 and r[2].count("color") == 1 and r[2].count("tools") == 1 and len(r[2].strip().split("\n")) == 2, r)
    n.config("agents/plain.md", "Just a prompt.\n")
    r = n.agent("plain")
    r2 = n.run("agent-body", r[1][0]) if r[1] else (1, "", "")
    check("no frontmatter: the whole file is the body",
          r[0] == 0 and r[1][1:5] == ["", "", "", ""] and r2[1].strip() == "Just a prompt.", (r, r2))
    n.config("agents/quoted.md", '---\nmodel: "smart"\nbuiltin: \'code\'\n---\nbody\n')
    r = n.agent("quoted")
    check("quotes around a value are removed", r[0] == 0 and r[1][1] == "smart" and r[1][4] == "code", r)

    for label, front in (("max_steps: many", "max_steps: many"), ("max_steps: 0", "max_steps: 0"),
                         ("a carriage return in a value", "model: a\rb"), ("a NUL in a value", "model: a\x00b"),
                         ("a model that starts with a dash", "model: -x"),
                         ("a line with no colon", "nonsense")):
        n = Names()
        n.config("agents/bad.md", "---\n%s\n---\nbody\n" % front)
        r = n.agent("bad")
        check("%s: exit 2, a message of ttt's own, no output" % label,
              r[0] == 2 and not r[1] and r[2].startswith("ttt: ") and "bad.md" in r[2] and "Traceback" not in r[2], r)
    n = Names()
    n.config("agents/open.md", "---\nmodel: fast\nbody with no end line\n")
    r = n.agent("open")
    check("no closing --- line: exit 2, and the message names the file",
          r[0] == 2 and not r[1] and r[2].startswith("ttt: ") and "open.md" in r[2], r)
    big = "word " * 210000
    a = n.config("agents/big.md", "---\nmodel: fast\n---\n" + big)
    r = n.agent("big")
    r2 = n.run("agent-body", a)
    check("a 1 MB body: read, and agent-body prints all of it",
          r[0] == 0 and r2[0] == 0 and r2[1].strip() == big.strip(), (r[0], r[2][:200], len(r2[1])))

    # Review of PR 36, F1 and F2: the reader must not read a file wrongly in silence.
    n = Names()
    a = n.config("agents/huge.md", "---\nmodel: fast\n---\n" + "word " * 900000)   # 4.5 MB
    r, r2 = n.agent("huge"), n.run("agent-body", a)
    check("a file above 4 MiB is refused before it is read: exit 2, the message gives the limit",
          r[0] == 2 and r2[0] == 2 and not r[1] and not r2[1] and "huge.md" in r[2] and "4 MiB" in r[2], (r[0], r[2][:200], r2[0]))
    n.config("agents/twice.md", "---\nmodel: m1\nmodel: m2\n---\nbody\n")
    r = n.agent("twice")
    check("a key given twice: exit 2, the message names the key",
          r[0] == 2 and not r[1] and "twice.md" in r[2] and "model" in r[2] and "twice" in r[2].split("twice.md")[-1], r)
    n.config("agents/hash.md", '---\ndescription: "use # here"  # a note\nmodel: \'a #b\'\n---\nbody\n')
    r, r2 = n.agent("hash"), n.run("agent-list")
    check("a # inside quotes is part of the value; a # after the quotes is a comment",
          r[0] == 0 and r[1][1] == "a #b" and "hash\tuse # here" in r2[1], (r, r2))
    with open(os.path.join(n.cfg, "ttt/agents/bytes.md"), "wb") as f:
        f.write(b"---\nmodel: caf\xe9\n---\nbody\n")
    r = n.agent("bytes")
    check("a byte that is not UTF-8: exit 2, no changed character goes on as the model",
          r[0] == 2 and not r[1] and "bytes.md" in r[2] and "UTF-8" in r[2] and "Traceback" not in r[2], r)
    a = n.config("agents/bom.md", "\ufeff---\nmodel: smart\n---\nbody\n")
    r, r2 = n.agent("bom"), n.run("agent-body", a)
    check("a byte order mark before the first --- line is skipped: the frontmatter is read",
          r[0] == 0 and r[1][1] == "smart" and r2[1].strip() == "body", (r, r2))
    os.symlink(a, os.path.join(n.cfg, "ttt/agents/link.md"))
    r = n.agent("link")
    check("a symbolic link to an agent file is followed (a ruling: dotfiles are links)", r[0] == 0 and r[1][1] == "smart", r)

    # Delta review of PR 36, D1 and D2.
    grow = ("import importlib.util as u, os, sys\n"
            "s = u.spec_from_file_location('names', sys.argv[1]); m = u.module_from_spec(s); s.loader.exec_module(m)\n"
            "os.path.getsize = lambda p: 0      # the file grew after its size was read\n"
            "try:\n    m.split_agent(sys.argv[2]); print('READ')\n"
            "except m.BadAgent as e:\n    print('REFUSED', e)\n")
    r = subprocess.run([sys.executable, "-c", grow, n.script, os.path.join(n.cfg, "ttt/agents/huge.md")],
                       capture_output=True, text=True, timeout=60)
    check("a file that grows past the limit after its size was read is refused, not cut",
          r.stdout.startswith("REFUSED") and "4 MiB" in r.stdout, (r.stdout[:200], r.stderr[-200:]))
    fifo = os.path.join(n.cfg, "ttt/agents/pipe.md")
    os.mkfifo(fifo)
    for path in (fifo, "/dev/zero", n.cfg):
        try:
            r = subprocess.run([sys.executable, n.script, "agent-body", path], capture_output=True, text=True, timeout=10)
            got = (r.returncode, r.stdout[:40], r.stderr[:200])
        except subprocess.TimeoutExpired:
            got = ("hang", "", "")
        check("agent-body on %s: exit 2 at once, it is not a regular file" % ("a FIFO" if path == fifo else path if path == "/dev/zero" else "a folder"),
              got[0] == 2 and not got[1] and got[2].startswith("ttt: ") and "Traceback" not in got[2], got)

    n = Names()
    n.config("agents/mine.md", "---\ndescription: My own.\n---\nbody\n")
    n.config("agents/code.md", "---\ndescription: Mine, in place of the shipped one.\n---\nbody\n")
    put(os.path.join(n.shipped, "code.md"), "---\ndescription: Shipped code.\n---\nbody\n")
    put(os.path.join(n.shipped, "librarian.md"), "---\ndescription: Shipped\tlibrarian.\n---\nbody\n")
    r = n.run("agent-list")
    check("agent-list: NAME, a tab, DESCRIPTION; the person's first, and a shipped one that the person replaced is left out",
          r[0] == 0 and r[1].split("\n")[:-1] == ["code\tMine, in place of the shipped one.", "mine\tMy own.",
                                                   "librarian\tShipped librarian."], r)


class Unit:
    """A home with a config template, a device with every service model, and
    a work folder to stand in."""

    def __init__(self, reply="fine", **templates):
        self.h = Home()
        self.cwd = os.path.join(self.h.root, "work")
        os.makedirs(self.cwd)
        have = [CHAT, CHAT2, THINK, CODER, EMB, TTS, RERANK, MUSIC, QIMG]
        self.dev = FakeDevice(running=[CHAT, EMB, TTS, RERANK], installed=have, reply=reply).start()
        self.env = dict(self.h.legacy(self.dev), PATH=self.h.bin + os.pathsep + "/usr/bin:/bin")
        for name, text in (templates or {"pantry": "Use {{input}} now"}).items():
            put(os.path.join(self.h.root, ".config/ttt/templates", name + ".md"), text + "\n")

    def ttt(self, *argv, stdin="", **env):
        return to.no_tty([td.TTT, *argv], dict(self.env, **env), stdin=stdin, cwd=self.cwd)

    def agent(self, name, text):
        return put(os.path.join(self.h.root, ".config/ttt/agents", name + ".md"), text)

    def chat(self):
        """The messages and the model of the last chat request."""
        c = to.chats(self.dev)
        return (c[-1]["body"]["messages"], c[-1]["body"].get("model")) if c else ([], None)

    def bodies(self, suffix):
        return [q.get("body") for q in self.dev.requests if q["path"].endswith(suffix)]

    def asked(self):
        """Every request that makes the device work."""
        return [q["path"] for q in self.dev.requests
                if q["path"].endswith(("/chat/completions", "/embeddings", "/rerank", "/audio/speech"))]


def template():
    print("== -T: a template by name, on every command that takes a text ==")
    u = Unit()
    r = u.ttt("prompt", "-T", "pantry", "hello")
    check("prompt -T NAME: the config template is filled", r[0] == 0 and "Use hello now" in to.said(u.dev), (r, to.said(u.dev)))
    for cmd in ("ask", "code", "options"):
        u = Unit(reply=to.ANSWER if cmd == "options" else "fine")
        r = u.ttt(cmd, "-T", "pantry", "hello")
        check("%s -T NAME: the filled text reaches the device" % cmd,
              r[0] == 0 and "Use hello now" in to.said(u.dev), (r[0], r[2][-300:], to.said(u.dev)[:200]))
    u = Unit(pantry="Look for races. {{input}}")
    put(os.path.join(u.cwd, "a.py"), "x = 1\n")
    r = u.ttt("review", "a.py", "-T", "pantry")
    said = to.said(u.dev)
    check("review -T NAME: the template fills the user message, and the file text is the input",
          r[0] == 0 and "Look for races. Review this file: a.py" in said and "x = 1" in said, (r[0], r[2][-300:], said[-300:]))
    u = Unit(pantry="Grade in French.")
    put(os.path.join(u.cwd, "rub.txt"), "1. x\n")
    put(os.path.join(u.cwd, "cand.txt"), "it is x\n")
    r = u.ttt("judge", "rub.txt", "cand.txt", "-T", "pantry")
    said = to.said(u.dev)
    check("judge -T NAME: the template text comes before the rubric block",
          r[0] == 0 and "Grade in French.\n\nRUBRIC" in said, (r[0], r[2][-300:], said[-300:]))
    u = Unit(reply='{"choice": "a", "scores": {"a": 8, "b": 3}, "reason": "cheaper"}')
    r = u.ttt("decide", "which", "--option", "a", "--option", "b", "-T", "pantry")
    check("decide -T NAME: the question is filled",
          r[0] == 0 and "Use which now" in to.said(u.dev), (r[0], r[2][-300:], to.said(u.dev)[:300]))

    u = Unit()
    r = u.ttt("prompt", "-T", "nope", "hello")
    check("-T with a name that is not there: exit 2, the config path is named, and the device is asked nothing",
          r[0] == 2 and ".config/ttt/templates/nope.md" in r[2] and not u.asked(), (r, u.asked()))
    put(os.path.join(u.cwd, "card.md"), "Card: {{input}}\n")
    r = u.ttt("prompt", "--template", "card.md", "hello")
    check("--template with a bare file name in this folder: exit 2, and the message gives ./card.md",
          r[0] == 2 and "./card.md" in r[2] and not u.asked(), (r, u.asked()))
    r = u.ttt("prompt", "--template", "./card.md", "hello")
    check("--template ./FILE is the file in this folder", r[0] == 0 and "Card: hello" in to.said(u.dev), r)
    r = u.ttt("prompt", "--template", "./card.md", "salt & pepper \\1")
    check("the text is put in as it is: an & in it is not the placeholder again (bash 5.2 does that)",
          r[0] == 0 and "Card: salt & pepper \\1" in to.said(u.dev), (r, to.said(u.dev)[-80:]))
    r = u.ttt("prompt", "-T", "./no/such.md", "hello")
    check("-T with a path that is not there: exit 1 and `no such template`, as before",
          r[0] == 1 and "no such template" in r[2], r)

    u = Unit(time="The time is {{input}}.")
    r = u.ttt("say", "-T", "time", "12:05", "--out", "o.wav")
    got = u.bodies("/audio/speech")
    check("say -T NAME: the speech request has the filled text",
          r[0] == 0 and len(got) == 1 and "The time is 12:05." in str(got[0]), (r[0], r[2][-300:], got))
    u = Unit(pantry="A wet street at night. {{input}}")
    r = u.ttt("image", "-T", "pantry", "a fox", "--out", "o.png")
    argv = open(u.h.tiiny_log).read() if os.path.exists(u.h.tiiny_log) else ""
    check("image -T NAME: the picture request has the filled text",
          r[0] == 0 and "A wet street at night. a fox" in argv, (r[0], r[2][-300:], argv[-300:]))
    u = Unit(pantry="Slow jazz. {{input}}")
    r = u.ttt("music", "-T", "pantry", "rain", "--seconds", "5", "--out", "o.wav")
    got = [q for q in u.dev.requests if "/music/generate" in q["path"]]
    check("music -T NAME: the music request has the filled text",
          bool(got) and "Slow jazz. rain" in str(got[0].get("body")), (r[0], r[2][-300:], [q["path"] for q in got]))
    u = Unit(passage="passage: {{input}}")
    r = u.ttt("embed", "-T", "passage", "a", "b")
    got = u.bodies("/embeddings")
    check("embed -T NAME: each item is filled",
          r[0] == 0 and len(got) == 1 and got[0]["input"] == ["passage: a", "passage: b"], (r[0], r[2][-300:], got))
    u = Unit(passage="passage: {{input}}")
    r = u.ttt("embed", "-T", "passage", "a")
    got = u.bodies("/embeddings")
    check("embed -T NAME with one text: it is filled, and stays one text",
          r[0] == 0 and len(got) == 1 and got[0]["input"] == "passage: a", (r[0], r[2][-300:], got))
    u = Unit(passage="passage: {{input}}")
    r = u.ttt("rerank", "q", "-T", "passage", "a", "b")
    got = u.bodies("/rerank")
    check("rerank -T NAME: each candidate is filled, and the query is not",
          r[0] == 0 and len(got) == 1 and got[0]["documents"] == ["passage: a", "passage: b"] and got[0]["query"] == "q",
          (r[0], r[2][-300:], got))

    u = Unit()
    for words in (("load", CHAT), ("logs",), ("duckeye", "find x"), ("ocr", "a.png"), ("fits", CHAT)):
        r = u.ttt(*words, "-T", "pantry")
        check("ttt %s -T: exit 2, the message says what the flag is for, and the device is asked nothing" % words[0],
              r[0] == 2 and "--template (-T) is for a command that takes a text" in r[2] and not u.asked(), (r, u.asked()))

    u = Unit(pantry="x", noir="y")
    for words in (("prompt", "-T", ""), ("say", "--template", ""), ("embed", "-T", "")):
        r = u.ttt("__complete", *words)
        got = r[1].split()
        check("Tab after %s %s offers the template names" % words[:2],
              r[0] == 0 and "noir" in got and "pantry" in got and "NAME" not in got, r)
    r = u.ttt("say", "--help")
    check("say --help has -T, with what a name is", r[0] == 0 and "-T, --template NAME|FILE" in r[1], r[1][:300])

    u = Unit()
    # bin/ttt runs the python3 on PATH: a wrapper there counts the lookup helper.
    count = os.path.join(u.h.root, "names.count")
    td.script(os.path.join(u.h.bin, "python3"),
              '#!/bin/sh\ncase " $* " in *tiiny-names.py*) echo x >> %s;; esac\nexec %s "$@"\n'
              % (count, shutil.which("python3")))
    put(os.path.join(u.cwd, "pantry.md"), "Here: {{input}}\n")
    r = u.ttt("prompt", "-T", "./pantry.md", "hi")
    n1 = len(open(count).read().split()) if os.path.exists(count) else 0
    r2 = u.ttt("prompt", "-T", "pantry", "hi")
    n2 = len(open(count).read().split()) if os.path.exists(count) else 0
    check("a path starts no lookup helper; a name starts it once",
          r[0] == 0 and r2[0] == 0 and (n1, n2) == (0, 1), (r[0], r2[0], r2[2][-200:], n1, n2))


PICK = '{"choice": "a", "scores": {"a": 8, "b": 3}, "reason": "cheaper"}'
TERSE = "---\ndescription: Short answers.\n---\nAnswer in one word.\n"
WOOLLAMA = ("code", ["code", "hi"]), ("review", ["review", "a.py"]), ("judge", ["judge", "rub.txt", "cand.txt"]), \
           ("decide", ["decide", "which", "--option", "a", "--option", "b"])


def files(u):
    put(os.path.join(u.cwd, "a.py"), "x = 1\n")
    put(os.path.join(u.cwd, "rub.txt"), "1. x\n")
    put(os.path.join(u.cwd, "cand.txt"), "it is x\n")


def agent():
    print("== -A: an agent file gives the system prompt, a template and a model ==")
    u = Unit()
    u.agent("terse", TERSE)
    r = u.ttt("ask", "-A", "terse", "hi")
    msgs, _ = u.chat()
    check("ask -A NAME: the body is the system message, and the user message follows",
          r[0] == 0 and [m["role"] for m in msgs] == ["system", "user"]
          and msgs[0]["content"].strip() == "Answer in one word." and msgs[1]["content"] == "hi", (r, msgs))
    for cmd, words, reply in (("prompt", ["prompt", "hi"], "fine"), ("code", ["code", "hi"], "fine"),
                              ("options", ["options", "hi"], to.ANSWER), ("review", ["review", "a.py"], "fine"),
                              ("judge", ["judge", "rub.txt", "cand.txt"], "fine"),
                              ("decide", ["decide", "which", "--option", "a", "--option", "b"], PICK)):
        u = Unit(reply=reply)
        u.agent("terse", TERSE)
        files(u)
        r0 = u.ttt(*words)
        own = [m["content"] for m in u.chat()[0] if m["role"] == "system"]
        r = u.ttt(*words, "--agent", "terse")
        msgs, _ = u.chat()
        system = [m["content"] for m in msgs if m["role"] == "system"]
        check("%s --agent NAME: one system message, the agent's body first, then the command's own text" % cmd,
              r0[0] == 0 and r[0] == 0 and len(system) == 1 and system[0].startswith("Answer in one word.")
              and (not own or system[0].rstrip().endswith(own[0].rstrip())) and msgs[0]["role"] == "system",
              (r0[0], r[0], r[2][-300:], system[:1], own[:1]))

    u = Unit()
    files(u)
    u.ttt("review", "a.py")
    own = [m["content"] for m in u.chat()[0] if m["role"] == "system"][0]
    start = own[:40]
    u.agent("same", "---\ndescription: x\n---\n%s\n" % start)
    r = u.ttt("review", "a.py", "-A", "same")
    system = [m["content"] for m in u.chat()[0] if m["role"] == "system"]
    check("an agent body equal to the start of the command's own prompt is still sent",
          r[0] == 0 and len(system) == 1 and system[0].count(start) == 2, (r[0], system[0][:120]))

    u = Unit(pantry="Use {{input}} now", other="Other {{input}}")
    u.agent("cook", "---\ntemplate: pantry\n---\nYou cook.\n")
    r = u.ttt("ask", "-A", "cook", "rice")
    check("an agent's template: is applied", r[0] == 0 and "Use rice now" in to.said(u.dev), (r, to.said(u.dev)))
    r = u.ttt("ask", "-A", "cook", "-T", "other", "rice")
    check("-T on the command line wins over the agent's template:",
          r[0] == 0 and "Other rice" in to.said(u.dev) and "Use rice now" not in to.said(u.dev), (r, to.said(u.dev)))
    u = Unit(reply=PICK)
    u.agent("cook", "---\ntemplate: pantry\n---\nYou cook.\n")
    r = u.ttt("decide", "which", "--option", "a", "--option", "b", "-A", "cook")
    check("decide takes the agent's template too", r[0] == 0 and "Use which now" in to.said(u.dev), (r[0], r[2][-300:]))

    u = Unit()
    r = u.ttt("ask", "-A", "nope", "hi")
    check("-A with a name that is not there: exit 2, both places are named, the device is asked nothing",
          r[0] == 2 and ".config/ttt/agents/nope.md" in r[2] and "share/agents/nope.md" in r[2] and not u.asked(), (r, u.asked()))
    for front in ("mcp: echo", "builtin: code"):
        u = Unit()
        put(os.path.join(u.h.root, ".config/ttt/mcp/echo.json"), "{}")
        u.agent("tooled", "---\n%s\n---\nbody\n" % front)
        r = u.ttt("ask", "-A", "tooled", "hi")
        check("stage C1: an agent with `%s` is refused, because this ttt has no tools yet" % front,
              r[0] == 2 and "tools" in r[2] and not u.asked(), (r, u.asked()))
    u = Unit()
    u.agent("terse", TERSE)
    for words in (("say", "hi"), ("embed", "hi"), ("load", CHAT)):
        r = u.ttt(*words, "-A", "terse")
        check("ttt %s -A: exit 2, -A is for the chat commands" % words[0],
              r[0] == 2 and "--agent (-A) is for the chat commands" in r[2] and not u.asked(), (r, u.asked()))
    r = u.ttt("ask", "--agent-list")
    check("--agent-list prints the names and descriptions, and asks the device nothing",
          r[0] == 0 and "terse\tShort answers." in r[1] and not u.asked(), (r, u.asked()))
    for words in (("ask", "-A", ""), ("review", "--agent", "")):
        r = u.ttt("__complete", *words)
        check("Tab after %s %s offers the agent names" % words[:2], r[0] == 0 and "terse" in r[1].split(), r)
    r = u.ttt("__complete", "code", "--")
    check("Tab offers --agent, --agent-list, --model and --model-list on a chat command",
          {"--agent", "--agent-list", "--model", "--model-list", "--template"} <= set(r[1].split()), r)
    r = u.ttt("code", "--help")
    check("code --help has --model, -A and -T", r[0] == 0 and all(w in r[1] for w in ("--model ID", "-A, --agent", "-T, --template")), r[1][:200])
    r = u.ttt("say", "--agent-list")
    check("--agent-list on a command with no agents: exit 2", r[0] == 2 and "--agent" in r[2], r)

    for cmd, words in WOOLLAMA:
        for flag in (("-A", "terse"), ("--model", CHAT2), ("--model-list",)):
            u = Unit(reply=PICK)
            u.agent("terse", TERSE)
            files(u)
            r = u.ttt(*words, *flag, TTT_VIA_WOOLLAMA="1")
            check("TTT_VIA_WOOLLAMA=1: ttt %s %s is exit 2, and the message names the variable" % (cmd, flag[0]),
                  r[0] == 2 and "TTT_VIA_WOOLLAMA" in r[2] and flag[0] in r[2] and not u.dev.requests, (r, u.dev.requests))


def model():
    print("== the chat model: --model, then the agent's model:, then --smart, then the role ==")

    def used(*words, front="", reply="fine", **env):
        u = Unit(reply=reply)
        files(u)
        if front:
            u.agent("a", "---\n%s\n---\nbody\n" % front)
        r = u.ttt(*words, **env)
        return r, u.chat()[1], u

    r, got, _ = used("ask", "-A", "a", "hi", front="model: smart")
    check("an agent's model: smart (a role): the request uses the model that the role means", r[0] == 0 and got == THINK, (r, got))
    r, got, _ = used("ask", "-A", "a", "hi", front="model: " + CHAT2)
    check("an agent's model: with a model id: that model", r[0] == 0 and got == CHAT2, (r, got))
    r, got, u = used("ask", "-A", "a", "hi", "--model", CHAT2, front="model: " + THINK)
    check("--model wins over the agent's model:, and the agent's body is still used",
          r[0] == 0 and got == CHAT2 and "body" in to.said(u.dev) and to.said(u.dev).rstrip().endswith("hi"), (r, got))
    r, got, _ = used("ask", "-A", "a", "hi", "--smart", front="model: coder")
    check("the agent's model: wins over --smart", r[0] == 0 and got == CODER, (r, got))
    r, got, _ = used("ask", "hi")
    check("with no flag and no agent, the loaded chat model answers, as before", r[0] == 0 and got == CHAT, (r, got))
    for cmd, words in WOOLLAMA:
        r, got, _ = used(*words, "--model", CHAT2, reply=PICK if cmd == "decide" else "fine")
        check("ttt %s --model X: the request names X" % cmd, r[0] == 0 and got == CHAT2, (r[0], r[2][-300:], got))
    r, got, u = used("decide", "which", "--option", "a", "--option", "b", "--model", CHAT2, "--route", "y", reply=PICK)
    check("decide with --model and --route: exit 2, the device is asked nothing",
          r[0] == 2 and "--route" in r[2] and "--model" in r[2] and "unrecognized" not in r[2] and not u.asked(),
          (r, u.asked()))
    for cmd in ("ask", "prompt", "dialog", "options", "code", "review", "judge", "decide"):
        r, got, u = used(cmd, "--model-list")
        ids = r[1].split()
        check("ttt %s --model-list: the chat models, the one this command uses first; no model is asked" % cmd,
              r[0] == 0 and ids[:1] == [CHAT] and set(ids) == {CHAT, CHAT2, THINK, CODER} and not u.asked(), (r, u.asked()))
    r, got, u = used("ask", "-A", "a", "--model-list", front="model: smart")
    check("--model-list with an agent: the agent's model is first", r[0] == 0 and r[1].split()[:1] == [THINK], r)
    r, got, u = used("ask", "--model", CHAT2, "--model-list")
    check("--model-list with --model: that model is first", r[0] == 0 and r[1].split()[:1] == [CHAT2], r)
    for cmd, words in (("prompt", ["prompt", "hi"]), ("code", ["code", "hi"])):
        r, got, u = used(*words, "--model", "nope/nope")
        check("ttt %s --model with a model that is not installed: the message names --model-list" % cmd,
              r[0] != 0 and "--model-list" in r[2] and not u.asked(), (r, u.asked()))


def do():
    print("== ttt do still works, says that it will move, and leaves the lists ==")
    u = Unit()
    # A lackpy whose interpreter answers at once: bin/ttt runs the shebang's program.
    fake = os.path.join(u.h.root, "fakepython")   # bin/ttt wants "python" in the shebang
    td.script(fake, '#!/bin/sh\necho \'{"success": true, "output": 4}\'\n')
    td.script(os.path.join(u.h.bin, "lackpy"), "#!%s\n" % fake)
    r = u.ttt("do", "count the files")
    lines = [ln for ln in r[2].splitlines() if "plugin" in ln]
    check("ttt do prints its result, and one stderr line says that it will move to a plugin",
          r[0] == 0 and "4" in r[1] and len(lines) == 1 and lines[0].startswith("ttt do:"), r)
    r = u.ttt("-q", "do", "count the files")
    check("-q hides that line", r[0] == 0 and "4" in r[1] and "plugin" not in r[2], r)
    r = u.ttt("help")
    names = [ln.split()[0] for ln in r[1].splitlines() if ln.startswith("  ") and ln.split()]
    check("ttt help does not list do", r[0] == 0 and "ask" in names and "do" not in names, names)
    r = u.ttt("do", "--help")
    check("ttt do --help still works, and says where it goes", r[0] == 0 and "ttt do TEXT" in r[1] and "plugin" in r[1], r)
    r = u.ttt("__complete", "")
    got = r[1].split()
    check("Tab does not offer do", r[0] == 0 and "ask" in got and "do" not in got, got)
    r = u.ttt("__complete", "d")
    check("Tab after d does not offer do", "do" not in r[1].split(), r)


GROUPS = {g.__name__: g for g in (find, template, agentfile, agent, model, do)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, 0))
    sys.exit(1 if td.failed else 0)
