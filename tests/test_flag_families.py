#!/usr/bin/env python3
"""The flag table (bin/flags.tsv) and the family parser of bin/ttt.

    python3 tests/test_flag_families.py

Part 1 checks the table: no letter twice in a family, one long name for each anchor
letter, and the table and the two flag loops of bin/ttt name the same flags.
Part 2 runs ttt: a task flag before a word of a group exits 2, the flags that may
move behind a vendor word still do, and help and completion read the table.
Hermetic: a throwaway home and a stub vendor CLI (tests/test_device.py Home).
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from test_device import Home, check  # noqa: E402

BIN = os.path.join(os.path.dirname(HERE), "bin")
ANCHORS = "-C -q -v -h -m -J -F -o -D -i -I -x -X".split()
EARLY = {"-h", "--help", "--version"}      # read before the loops, in bin/ttt
FAMILIES = {"global", "task", "dev", "mod", "config", "api", "self"}


def table():
    rows, words = [], []
    with open(os.path.join(BIN, "flags.tsv")) as f:
        for line in f:
            if not line.strip() or line.startswith("#") or line.startswith("family\t"):
                continue
            fields = line.rstrip("\n").split("\t")
            assert len(fields) == 6, fields
            fam, letter, long_, value, verbs, text = fields
            if letter == "=":
                words.append((fam, long_, verbs))
            else:
                rows.append(dict(family=fam, letter=letter, long=long_.split("|"), value=value, verbs=verbs.split(",")))
    return rows, words


def parser_names():
    """The flags in the case labels of the two loops (between #flags:begin and #flags:end)."""
    text = open(os.path.join(BIN, "ttt")).read()
    names = set()
    for m in re.finditer(r"#flags:begin (\w+)\n(.*?)#flags:end \1\n", text, re.S):
        for line in m.group(2).splitlines():
            head = re.match(r"\s*((?:chat:)?-[^\s)]*(?:\|(?:chat:)?-?[^\s)|]*)*)\)", line)
            if not head:
                continue
            for tok in head.group(1).split("|"):
                tok = tok.replace("chat:", "")
                tok = re.sub(r"=\*$", "", tok)
                if re.fullmatch(r"--?[A-Za-z][A-Za-z0-9-]*", tok):
                    names.add(tok)
    return names


def tables():
    print("== the table ==")
    rows, words = table()
    check("every row has a known family", all(r["family"] in FAMILIES for r in rows) and all(w[0] in FAMILIES for w in words),
          [r for r in rows if r["family"] not in FAMILIES])
    for fam in sorted({r["family"] for r in rows}):
        letters = [r["letter"] for r in rows if r["family"] == fam and r["letter"] != "-"]
        dup = sorted({x for x in letters if letters.count(x) > 1})
        check("family %s: no letter twice" % fam, not dup, dup)
        longs = [n for r in rows if r["family"] == fam for n in r["long"] if r["letter"] == "-" or True]
    for a in ANCHORS:
        longs = {r["long"][0] for r in rows if r["letter"] == a}
        check("anchor %s has at most one long name across families" % a, len(longs) <= 1, longs)
    seen = [w[1] for w in words]
    check("no word is in two families", len(seen) == len(set(seen)), seen)
    in_table = {n for r in rows if r["family"] in ("global", "task", "dev", "mod") for n in r["long"] + [r["letter"]]} - {"-"}
    in_parser = parser_names() | EARLY
    check("every flag in the table is read by the parser", not (in_table - in_parser), sorted(in_table - in_parser))
    check("every flag the parser reads is in the table", not (in_parser - in_table), sorted(in_parser - in_table))
    check("the parser regions were found", len(parser_names()) > 40, len(parser_names()))
    return rows


def runs(rows):
    print("== ttt reads the table ==")
    h = Home()
    env = h.env()
    # A flag before the word, in both spellings of a value: the value is not the word.
    for r in rows:
        if r["family"] not in ("global", "task") or r["value"] == "-" or "+front" not in r["verbs"]:
            continue
        for name in r["long"] + ([r["letter"]] if r["letter"] != "-" else []):
            for words in ([name, "v"], [name + "=v"] if name.startswith("--") else None):
                if words is None:
                    continue
                x = h.ttt(*words, "nosuchcmd", env=env)
                check("ttt %s nosuchcmd: the value is not the command" % " ".join(words),
                      x[0] == 2 and "nosuchcmd" in x[2] and "command: v" not in x[2], x)
    x = h.ttt("-qv", "status", env=env)
    check("-qv is not bundled yet: exit 2", x[0] == 2, x)

    # A task flag before a word of a group is an error, and nothing reaches the vendor CLI.
    for argv, flag, long_ in ((("-a", "x", "models"), "-a", "--attach"), (("-M", "x.json", "status"), "-M", "--mcp"),
                              (("--max-tokens", "5", "top"), "--max-tokens", "--max-tokens"),
                              (("-A", "x", "logs"), "-A", "--agent"), (("--attach=x", "disk"), "--attach=x", "--attach"),
                              (("-a", "x", "config", "list"), "-a", "--attach")):
        h2 = Home()
        x = h2.ttt(*argv, env=h2.env())
        word = [w for w in argv if w in ("models", "status", "top", "logs", "disk", "config")][0]
        fam = {"models": "mod", "status": "dev", "top": "dev", "logs": "dev", "disk": "dev", "config": "config"}[word]
        check("ttt %s: exit 2, a message that names the family and the flag, the vendor CLI not run" % " ".join(argv),
              x[0] == 2 and ("ttt %s: %s before %s is %s" % (fam, flag, word, long_)) in x[2]
              and "put %s flags after the verb" % fam in x[2] and not h2.vendor_argv(), (x, h2.vendor_argv()))
    x = h.ttt("-a", "x", "models", env=env)
    check("the message is one line of ttt's own",
          x[2].strip() == "ttt mod: -a before models is --attach (a task flag); put mod flags after the verb", x[2])

    # The flags that may move behind a vendor word still do; the value is theirs.
    for argv, want in ((("-m", "fast", "status"), ["status", "-m", "fast"]), (("-m", "fast", "top"), ["top", "-m", "fast"]),
                       (("-m", "fast", "models"), ["-m", "fast"]), (("--model=fast", "models"), ["--model=fast"]),
                       (("-T", "x", "models"), ["-T", "x"])):
        h2 = Home()
        x = h2.ttt(*argv, env=h2.env())
        got = h2.vendor_argv()
        check("ttt %s: exit 0, `fast` is not the command, the vendor CLI gets %s" % (" ".join(argv), " ".join(want)),
              x[0] == 0 and " ".join(want) in " ".join(got), (x, got))
    # Vendor passthrough: after the word, everything but the global set is the vendor's.
    for argv, want in ((["status", "--verbose"], ["status", "--verbose"]), (["models", "--sort", "size"], ["ls", "-l", "--sort", "size"]),
                       (["top", "-T", "5"], ["top", "-T", "5"])):
        h2 = Home()
        x = h2.ttt(*argv, env=h2.env())
        check("ttt %s: the vendor CLI gets %s" % (" ".join(argv), " ".join(want)),
              h2.vendor_argv()[-len(want):] == want, (x, h2.vendor_argv()))
    # An empty key never reaches an array: after a vendor word, "" and a bare "=" go to the vendor, as on main.
    for argv in (("status", ""), ("models", ""), ("status", "="), ("top", "="), ("top", "", "=x")):
        h2 = Home()
        x = h2.ttt(*argv, env=h2.env())
        got = h2.vendor_argv()
        check("ttt %s: no shell error, the vendor CLI gets %s" % (" ".join(repr(w) for w in argv), argv[0]),
              "bad array subscript" not in x[2] and {"models": "ls"}.get(argv[0], argv[0]) in got, (x, got))
    # --batch-format after a vendor word is the vendor's, as on main (+vendor in the table).
    for argv in (("status", "--batch-format", "jsonl"), ("top", "--batch-format=jsonl"), ("models", "--batch-format", "yaml")):
        h2 = Home()
        x = h2.ttt(*argv, env=h2.env())
        got = h2.vendor_argv()
        check("ttt %s: the vendor CLI gets the flag, ttt does not read it" % " ".join(argv),
              x[0] == 0 and argv[1] in got and "--batch-format needs" not in x[2], (x, got))
    # flags.tsv is found through a link (`ttt install` links into PATH), and the package list has it.
    lnk = os.path.join(h.root, "linkdir")
    os.makedirs(lnk)
    os.symlink(td.TTT, os.path.join(lnk, "ttt"))
    x = subprocess.run([os.path.join(lnk, "ttt"), "-a", "x", "models"], capture_output=True, text=True, env=env, cwd=h.root)
    check("a link to bin/ttt finds flags.tsv beside the real file", x.returncode == 2 and "ttt mod: -a before models" in x.stderr, x)
    deb = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "packaging", "build-deb.sh")).read()
    check("the deb builder ships all of bin/ and does not leave flags.tsv out",
          "pathspec=(bin " in deb and "flags.tsv" not in deb.split("EXCLUDE=(")[1].split(")")[0])
    # An empty word is an unknown command, as on main: exit 2, no shell error.
    for argv in ((""), ("-m", "fast", ""), ("-q", "")):
        argv = (argv,) if isinstance(argv, str) else argv
        x = h.ttt(*argv, env=env)
        check("ttt %s: exit 2, unknown command, no shell error" % " ".join(repr(w) for w in argv),
              x[0] == 2 and "unknown command:" in x[2] and "bad array subscript" not in x[2], x)
    x = h.ttt("--", "nosuchcmd", env=env)
    check("`--` before the word still ends the flags: the word is the command", x[0] == 2 and "unknown command: nosuchcmd" in x[2], x)


def help_and_completion():
    print("== help and completion ==")
    h = Home()
    env = h.env()
    x = h.ttt("models", "--help", env=env)
    check("ttt models --help lists the letters of the mod family and not the task letters",
          x[0] == 0 and "Short flags (mod family)" in x[1] and "-R, --restore" in x[1] and "--attach" not in x[1], x)
    x = h.ttt("ask", "--help", env=env)
    check("ttt ask --help lists the letters of the task family",
          x[0] == 0 and "Short flags (task family)" in x[1] and "-a, --attach" in x[1] and "-t, --thread" not in x[1], x[1][-400:])
    for words, want in ((["-m", "fast", "models", "--"], "--aliases"), (["-m", "fast", "chat", "--"], "--thread"),
                        (["-C", "unit", "-m", "fast", "models", "--"], "--all")):
        x = h.ttt("__complete", *words, env=env)
        check("completion of %s: the command is found past the value of -m" % " ".join(words),
              x[0] == 0 and want in x[1].split(), x)


def main():
    rows = tables()
    runs(rows)
    help_and_completion()
    print("\n%d cases: %d passed, %d failed, 0 skipped" % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)


main()
