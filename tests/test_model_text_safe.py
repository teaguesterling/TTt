#!/usr/bin/env python3
"""Model text and names that ttt shows or stores carry no terminal-driving bytes.

    python3 tests/test_model_text_safe.py

Rule 9.1: ttt strips escape sequences, control characters and bidi marks from
model text it shows. One case for each route (`ttt chat`, `ttt ask`, the thread
file), for an escape sequence that arrives in two pieces of a stream, for a
thread name or file path (`ttt chat delete`, the new-thread note, the status,
`list`, `list --all`), and for text that must come through whole.
Hermetic: the fake device of test_chat.py.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
import test_device as td  # noqa: E402
from test_device import check  # noqa: E402

# OSC title + BEL, a colour, a right-to-left override, an isolate, NUL, a C1 CSI.
DIRTY = "A\x1b]0;t\x07B\x1b[31mC\u202eD\u2066E\x00F\x9bG"
CLEAN = "ABCDEFG"
BAD = "\x1b\x07\x00\x9b\u202e\u2066\u200b\ufeff"


def bad_in(text):
    return sorted(set(c for c in text if c in BAD), key=ord)


def helper():
    import tiinylib as t
    check("printable(lines=True) strips sequences, controls and bidi marks and keeps the letters",
          t.printable(DIRTY, lines=True) == CLEAN, t.printable(DIRTY, lines=True))
    keep = "line one\n\tindented caf\u00e9 \u65e5\u672c\u8a9e \U0001f600 ok\nlast"
    check("newline, tab, UTF-8 letters and emoji come through whole",
          t.printable(keep, lines=True) == keep, t.printable(keep, lines=True))
    family = "\U0001f468\u200d\U0001f469\u200d\U0001f467"
    persian = "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645"
    check("ZWJ (U+200D) and ZWNJ (U+200C) stay: emoji sequences and Persian words need them",
          t.printable(family + " " + persian, lines=True) == family + " " + persian)
    check("zero-width space, direction marks, BOM and line separators go",
          t.printable("a\u200bb\u200ec\u200fd\ufeffe\u2028f\u2029g\u061ch", lines=True) == "abcdefgh")
    check("a name in one line: bidi marks go (D4), controls are still a space",
          t.printable("a\u202eb\x1bc") == "ab c", t.printable("a\u202eb\x1bc"))
    bad = []
    for i in range(len(DIRTY) + 1):
        c = t.Clean()
        got = c.feed(DIRTY[:i]) + c.feed(DIRTY[i:]) + c.flush()
        if got != CLEAN:
            bad.append((i, got))
    check("a sequence split at any point between two pieces is still stripped", not bad, bad[:3])
    c = t.Clean()
    got = "".join(c.feed(ch) for ch in DIRTY) + c.flush()
    check("one character at a time gives the same text", got == CLEAN, got)
    c = t.Clean()
    got = c.feed("ok\x1b]0;never ended") + c.flush()
    check("a sequence that never ends is dropped at the end of the stream", got == "ok", got)
    c = t.Clean()
    got = c.feed("x\x1b]" + "a" * 5000) + c.flush()
    check("an unended sequence does not hold text back without limit",
          len(got) > 4000 and "\x1b" not in got, len(got))


def chat_route():
    import test_chat as tc
    c = tc.Chat(reply=DIRTY)
    r = c.ttt("chat", "hi")
    check("ttt chat prints the reply without the bytes that drive a terminal (D3)",
          r[0] == 0 and r[1] == CLEAN + "\n", (r[0], r[1], bad_in(r[1])))
    raw = open(c.file()).read()
    stored = [x["content"] for x in c.lines() if x.get("role") == "assistant"]
    check("the thread file stores the same clean text, and holds none of those bytes",
          stored == [CLEAN] and not bad_in(raw.replace("\\u", "")) and "\\u202e" not in raw.lower()
          and "\\u001b" not in raw.lower() and "\\u0000" not in raw.lower(), (stored, raw[-200:]))
    r = c.ttt("chat", "again")
    sent = c.sent()[-1]
    check("the next call sends the clean text back to the model", ("assistant", CLEAN) in sent, sent)
    split = "ab\x1b[31mcd"            # the fake device splits in the middle: "ab\x1b[" and "31mcd"
    e = tc.Chat(reply=split)
    r = e.ttt("chat", "hi")
    check("a sequence cut in two by the stream (ESC [ | 31m) is stripped on the terminal",
          r[0] == 0 and r[1] == "abcd\n", r)
    osc = "xy\x1b]0;title\x07zz"      # half = 7: the cut is inside the title
    e = tc.Chat(reply=osc)
    r = e.ttt("chat", "hi")
    check("a title sequence cut in two by the stream is stripped",
          r[0] == 0 and r[1] == "xyzz\n", r)
    held = tc.Chat(reply=DIRTY)
    r = held.ttt("chat", "--cutoff", "fail", "hi")
    check("with --cutoff fail (nothing shown before the end) the reply is clean too",
          r[0] == 0 and r[1] == CLEAN + "\n", r)


def ask_route():
    import test_chat as tc
    c = tc.Chat(reply=DIRTY)
    r = c.ttt("ask", "hi")
    check("ttt ask prints the reply without those bytes (D3)",
          r[0] == 0 and r[1] == CLEAN + "\n", (r[0], r[1], bad_in(r[1])))


def names():
    import test_chat as tc
    c = tc.Chat()
    r = c.ttt("chat", "delete", "a\u202eb")
    check("ttt chat delete of a name with a bidi mark does not echo the mark (D4)",
          r[0] != 0 and "\u202e" not in r[1] + r[2] and "ab" in r[2], r)
    path = os.path.join(c.cwd, "a\x1b[31mb\u202ec.jsonl")
    r = c.ttt("chat", "-t", path, "hi")
    check("the new-thread note of a file with ESC and a bidi mark in its name is clean (D5)",
          r[0] == 0 and not bad_in(r[1] + r[2]), (r[0], bad_in(r[1] + r[2]), r[2]))
    r = c.ttt("chat")
    check("the status shows the thread and file lines clean (D5)",
          r[0] == 0 and "thread:" in r[1] and not bad_in(r[1] + r[2]), r)
    r = c.ttt("chat", "list")
    check("the list row of that file is clean (D5)", r[0] == 0 and not bad_in(r[1] + r[2]), r)
    head = {"ttt_chat": 1, "name": "sc-1", "scope": "s\x1b[31mX\u202eY", "created": "x"}
    os.makedirs(os.path.join(c.root, "threads"), mode=0o700, exist_ok=True)
    with open(os.path.join(c.root, "threads", "sc-1.jsonl"), "w") as f:
        f.write(json.dumps(head) + "\n")
    r = c.ttt("chat", "list", "--all")
    check("the thread with that scope is still listed", r[0] == 0 and "sc-1" in r[1], r)
    check("list --all prints none of those bytes", not bad_in(r[1] + r[2]), (bad_in(r[1] + r[2]), r[1]))


def batch_route():
    import test_chat as tc
    c = tc.Chat(reply=[DIRTY, DIRTY])
    r = c.ttt("ask", "--text", "a", "--text", "b")
    check("a plain batch of ttt ask prints each reply without those bytes",
          r[0] == 0 and not bad_in(r[1]) and r[1].count(CLEAN) == 2, (r[0], bad_in(r[1]), r[1]))


def records():
    import test_chat as tc
    raw = DIRTY + "\u2028H"
    c = tc.Chat(reply=[raw, raw])
    r = c.ttt("ask", "--text", "a", "--text", "b", "--json")
    rows = [json.loads(x) for x in r[1].split("\n") if x]
    check("a --json record shows no C1 character, bidi or line-separator mark (F1)",
          r[0] == 0 and not [ch for ch in r[1] if ch in BAD + "\u2028"], (r[0], bad_in(r[1]), r[1][:200]))
    check("and it reads back as the same text", [x.get("result") for x in rows] == [raw, raw], rows)
    for text in ("a\x9bb", "a\u202eb", "a\u200bb", "a\u2066b", "a\ufeffb"):
        y = tc.Chat(reply=[text, "B"])
        r = y.ttt("ask", "--text", "a", "--text", "b", "--yaml")
        back = tc.Chat(reply=["X", "Y"])
        r2 = back.ttt("ask", "--batch", "-", "--batch-format", "yaml", stdin=r[1])
        check("a --yaml record of %s shows no such character and reads back the same" % ascii(text),
              r[0] == 0 and not [ch for ch in r[1] if ch in BAD + "\u2028"] and r2[0] == 0
              and [m["content"] for q in back.sent()[:1] for m in [{"content": x[1]} for x in q]] == [text],
              (r, r2, back.sent()))


def errors():
    import test_chat as tc
    c = tc.Chat()
    dirty = "a\x1b[31mb\u202ec"
    bad = os.path.join(c.cwd, dirty + ".jsonl")
    with open(bad, "w") as f:
        f.write("not json\n")
    r = c.ttt("chat", "-t", bad, "hi")
    check("a thread file with a bad header: the error shows the path clean (F2)",
          r[0] != 0 and "not" in r[2] and not bad_in(r[1] + r[2]), r)
    r = c.ttt("chat", "-t", os.path.join(c.cwd, dirty, "x.jsonl"), "hi")
    check("a file in a missing folder: the error shows the path clean (F2)",
          r[0] != 0 and r[2] and not bad_in(r[1] + r[2]), r)
    c.ttt("chat", "-t", "+one", "hi")
    r = c.ttt("chat", "rename", dirty)
    r2 = c.ttt("chat", "rename", "one", dirty)
    check("rename with a name that is not a name: the error shows it clean (F2)",
          not bad_in(r[1] + r[2] + r2[1] + r2[2]), (r, r2))


GROUPS = {g.__name__: g for g in (helper, chat_route, ask_route, batch_route, names, records, errors)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed" % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
