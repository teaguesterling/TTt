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
        for ln in text.splitlines():
            if ln.rstrip() == "---":
                parts.append(now)
                now = []
            else:
                now.append(ln)
        return [doc for doc in ("\n".join(part).strip("\n") for part in parts + [now])
                if doc.strip()]
    out = []
    for n, ln in enumerate(text.splitlines(), 1):
        if not ln.strip():
            continue
        if form != "jsonl":
            out.append(ln)
            continue
        try:
            row = json.loads(ln)
        except ValueError:
            row = None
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
