#!/usr/bin/env python3
"""The input set of a command: --text, --file, --batch, the argument, stdin.

    tiiny-items.py [--who CMD] [--text T]… [--file F]… [--batch F]
                   [--batch-format lines|jsonl|yaml] [--join] [--files] [--dir D] [WORD…]

prints the items as a JSON list of {"label", "text"} (and "file" for a --file),
in the order --text, --file, --batch, the argument, then stdin when nothing else
is given. `--join` gives one item: the texts with a blank line between them.
`--files`: each WORD is a file, as with --file. `--dir D` writes N.text, N.label
and N.file into D and prints the count, for bash.

`ttt classify` (tiiny-routes.py) imports `gather`, `batch_items` and `read`.
Stdlib only, and no tiinylib: this starts for a second input, before the device.
"""
import argparse
import json
import os
import re
import sys


def read(p, path):
    if path == "-":
        return sys.stdin.read()
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError as e:
        p.error("cannot read %s: %s" % (path, e.strerror))


def batch_items(p, text, form):
    """The items of a --batch, by its format."""
    if form == "yaml":
        # A stream of documents: a line that is `---` parts them. The text of each
        # is the item; ttt does not parse it.
        parts, now = [], []
        for ln in text.split("\n"):     # not splitlines(): U+2028 and a form feed are text
            if ln.rstrip() == "---":
                parts.append(now)
                now = []
            else:
                now.append(ln)
        docs = [doc for doc in ("\n".join(part).strip("\n") for part in parts + [now])
                if doc.strip()]
        return [item for item in map(from_record, docs) if item is not None]
    out = []
    for n, ln in enumerate(text.split("\n"), 1):
        if not ln.strip():
            continue
        if form != "jsonl":
            out.append(ln)
            continue
        try:
            row = json.loads(ln)
        except ValueError:
            row = None
        if isinstance(row, dict) and ("result" in row or "error" in row):
            # A record that --json wrote: the item is its result.
            item = of_record(row)
            if item is not None:
                out.append(item)
            continue
        item = row.get("text") if isinstance(row, dict) else row
        if not isinstance(item, str):
            p.error('--batch line %d: not a JSON string, nor an object with a "text" string' % n)
        out.append(item)
    return out


def gather(p, a):
    """The items, as (label, text, file): --text, --file, --batch, then the arguments."""
    items = [(text, text, None) for text in a.text]
    for path in a.file:
        items.append((path, read(p, path), None if path == "-" else path))
    if a.batch:
        items += [(text, text, None)
                  for text in batch_items(p, read(p, a.batch), a.batch_format)]
    for text in a.input:
        text = sys.stdin.read() if text == "-" else text
        items.append((text, text, None))
    if not items and not sys.stdin.isatty():
        text = sys.stdin.read()
        items.append((text, text, None))
    return items


# --- records: what --json and --yaml print, and what a --batch reads back ------

KEYS = ("n", "label", "text", "result", "error")


def of_record(row):
    """The item of a record: its result. One with an error and no result is left
    out, with one warning."""
    if "result" not in row:
        print("ttt: --batch: record %s has an error and no result; it is left out"
              % json.dumps(row.get("n")), file=sys.stderr)
        return None
    r = row["result"]
    return r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)


def from_record(doc):
    """A yaml document: the result of a record that --yaml wrote, or the document
    itself. This reads our own writer, not YAML at large."""
    lines = doc.split("\n")
    if not lines[0].startswith("n: "):
        return doc
    row, i = {}, 0
    while i < len(lines):
        key, sep, rest = lines[i].partition(": ")
        i += 1
        if not sep or key not in KEYS:
            return doc
        if rest == "|2-":
            block = []
            while i < len(lines) and (not lines[i] or lines[i].startswith("  ")):
                block.append(lines[i][2:])
                i += 1
            while block and not block[-1]:
                block.pop()
            row[key] = "\n".join(block)
        else:
            try:
                row[key] = json.loads(rest)
            except ValueError:
                return doc
    if "result" not in row and "error" not in row:
        return doc
    return of_record(row)


def hidden():
    """The characters that a record escapes: C1 (and DEL) and the marks of tiinylib.MARKS."""
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import tiinylib
    return re.compile("[\x7f-\x9f]|" + tiinylib.MARKS.pattern)


def as_block(text):
    """Can a YAML block scalar hold `text` and give it back the same?"""
    if not text or text != text.strip("\n"):
        return False
    if hidden().search(text):       # a block would print it raw; JSON text escapes it
        return False
    for ln in text.split("\n"):
        if ln != ln.rstrip(" \t"):
            return False
        if any((ord(c) < 32 and c != "\t") or ord(c) in (0x7F, 0x85, 0x2028, 0x2029, 0xFEFF)
               or 0xD800 <= ord(c) <= 0xDFFF for c in ln):
            return False
    return True


def yaml_value(value):
    if isinstance(value, str) and as_block(value):
        return "|2-\n" + "\n".join("  " + ln if ln else "" for ln in value.split("\n"))
    return json.dumps(value)   # a JSON value is YAML too


def record_text(form, row):
    if form == "json":
        # The record keeps the answer whole, but a line of it must not drive a terminal:
        # the characters of hidden() go out as \\uXXXX, which JSON reads back.
        return hidden().sub(lambda m: "\\u%04x" % ord(m.group()), json.dumps(row, ensure_ascii=False))
    return "\n".join("%s: %s" % (k, row[k] if k == "n" else json.dumps(row[k]) if k == "label"
                                 else yaml_value(row[k])) for k in KEYS if k in row)


def one_line(text, limit=40):
    """A label: one line, no control characters, `limit` characters at most."""
    return "".join(c for c in " ".join(text.split()) if c.isprintable())[:limit]


class Say:
    """What argparse's parser gives `read`, with ttt's own message and exit 2."""

    def __init__(self, who):
        self.who = who

    def error(self, why):
        print("ttt %s: %s" % (self.who, why), file=sys.stderr)
        sys.exit(2)


def record(argv):
    p = argparse.ArgumentParser(prog="tiiny-items.py record")
    p.add_argument("--format", choices=("json", "yaml"), required=True)
    p.add_argument("--n", type=int, required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--text-file", required=True)
    p.add_argument("--result-file")
    p.add_argument("--list", action="store_true", help="the result is JSON, such as the list of `options`")
    p.add_argument("--error")
    a = p.parse_args(argv)
    with open(a.text_file, encoding="utf-8", errors="replace") as f:
        row = {"n": a.n, "label": a.label, "text": f.read()}
    if a.error is not None:
        row["error"] = a.error
    else:
        with open(a.result_file, encoding="utf-8", errors="replace") as f:
            result = f.read()
        result = result[:-1] if result.endswith("\n") else result
        if a.list:
            try:
                result = json.loads(result)
            except ValueError:
                pass
        row["result"] = result
    print(record_text(a.format, row))


def main(argv):
    if argv[:1] == ["record"]:
        return record(argv[1:])
    p = argparse.ArgumentParser(prog="tiiny-items.py")
    p.add_argument("input", nargs="*")
    p.add_argument("--who", default="")
    p.add_argument("--text", action="append", default=[])
    p.add_argument("--file", action="append", default=[])
    p.add_argument("--batch")
    p.add_argument("--batch-format", choices=("lines", "jsonl", "yaml"))
    p.add_argument("--join", action="store_true")
    p.add_argument("--files", action="store_true")
    p.add_argument("--dir")
    a = p.parse_args(argv)
    say = Say(a.who.strip() or "items")
    if a.batch_format and not a.batch:
        say.error("--batch-format needs --batch")
    if a.files:
        a.file, a.input = a.file + a.input, []
    if (a.file + [a.batch] + a.input).count("-") > 1:
        say.error("stdin (-) can be named once")
    items = gather(say, a)
    if not items:
        say.error("no input: give a text, --text, --file or --batch")
    if not all(text.strip() for _, text, _ in items):
        say.error("an input is empty")
    if a.join:
        items = [(items[0][0], "\n\n".join(text.strip("\n") for _, text, _ in items), None)]
    rows = [{"label": one_line(label), "text": text, **({"file": path} if path else {})}
            for label, text, path in items]
    if not a.dir:
        print(json.dumps(rows, ensure_ascii=False))
        return
    for n, row in enumerate(rows, 1):
        for key, value in row.items():
            with open(os.path.join(a.dir, "%d.%s" % (n, key)), "w", encoding="utf-8") as f:
                f.write(value)
    print(len(rows))


if __name__ == "__main__":
    main(sys.argv[1:])
