#!/usr/bin/env python3
"""Attachments for `--attach FILE` (`-a`) and `@path` words. No device, no key.

    tiiny-attach.py files CMD [--attach=FILE …] -- [WORD …]
        Check each file -> line 1: a JSON list of absolute paths, the --attach files
        and then the files of the @path words; line 2: how many are pictures.
        An error: one line, exit 2.
    tiiny-attach.py words [WORD …]
        The words with each @path replaced by the name of its file, NUL after each.
    tiiny-attach.py blocks      (TTT_ATTACH: the JSON list; the text on stdin)
        The text, then each text file as a fenced block that carries its name.
        A picture is not text: tiinylib sends it beside the text.

An @path is a word that starts with @./, @../, @/ or @~/. Only the words that a
person typed as arguments come here, so text from a pipe, a file or a template
can never name a file to read.
"""
import json
import os
import re
import stat
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import tiinylib  # noqa: E402

AT = re.compile(r"@(?:\./|\.\./|/|~/)\S*\Z")
MARKS = ".,;:!?)]}'\""          # after a path in a sentence; not part of it
MAX_TEXT = 1024 * 1024


class Refused(Exception):
    pass


def shown(path):
    return re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", path)


def text_of(path):
    """The text of a file that can go into a message. Refused: every other file."""
    try:
        st = os.stat(path)
    except OSError:
        raise Refused("no such file: %s" % shown(path)) from None
    if stat.S_ISDIR(st.st_mode):
        raise Refused("%s is a folder" % shown(path))
    if not stat.S_ISREG(st.st_mode):
        raise Refused("%s is not a regular file" % shown(path))
    if st.st_size > MAX_TEXT:
        raise Refused("%s is larger than 1 MiB; a text attachment must be smaller" % shown(path))
    try:
        with open(path, "rb") as f:
            raw = f.read(MAX_TEXT + 1)
    except OSError as e:
        raise Refused("cannot read %s: %s" % (shown(path), e.strerror)) from None
    if len(raw) > MAX_TEXT:
        raise Refused("%s is larger than 1 MiB; a text attachment must be smaller" % shown(path))
    try:
        if b"\0" in raw:
            raise ValueError
        return raw.decode("utf-8")
    except ValueError:
        raise Refused("%s is not text; for a document, try: ttt duckeye FILE | ttt ask …" % shown(path)) from None


def check(path):
    """Can this file go with a message? A picture is only looked at, not read."""
    if not tiinylib.picture_kind(path):
        text_of(path)
        return
    try:
        st = os.stat(path)
    except OSError:
        raise Refused("no such file: %s" % shown(path)) from None
    if not stat.S_ISREG(st.st_mode):
        raise Refused("%s is not a regular file" % shown(path))
    if not st.st_size:
        raise Refused("%s is empty" % shown(path))


def at_file(token):
    """An @path word -> (the path, the marks after it). The longest path that is a file wins."""
    path = os.path.expanduser(token[1:]) if token.startswith("@~/") else token[1:]
    tail = ""
    while not os.path.exists(path) and path and path[-1] in MARKS:
        path, tail = path[:-1], path[-1] + tail
    if not os.path.exists(path):
        raise Refused("no such file: %s" % shown(token[1:]))
    return path, tail


def split(word):
    """A typed word -> its pieces: (text, None) or (the name, the path of an @path)."""
    for piece in re.split(r"(\s+)", word):
        if AT.match(piece):
            path, tail = at_file(piece)
            yield os.path.basename(path) + tail, path
        else:
            yield piece, None


def block(path):
    text = text_of(path)
    ticks = "`" * max(3, 1 + max((len(m) for m in re.findall(r"`+", text)), default=0))
    name = re.sub(r"[`\x00-\x1f\x7f-\x9f]", "_", os.path.basename(path))
    return "%s%s\n%s%s%s" % (ticks, name, text, "" if text.endswith("\n") or not text else "\n", ticks)


def main(argv):
    mode, rest = argv[0], argv[1:]
    if mode == "files":
        who, rest = rest[0], rest[1:]
        cut = rest.index("--")
        paths = [a[len("--attach="):] for a in rest[:cut]]
        try:
            for word in rest[cut + 1:]:
                paths += [path for _, path in split(word) if path]
            for path in paths:
                check(path)
        except Refused as e:
            print("ttt %s: --attach: %s" % (who, e), file=sys.stderr)
            return 2
        print(json.dumps([os.path.abspath(p) for p in paths]))
        print(sum(1 for p in paths if tiinylib.picture_kind(p)))
    elif mode == "words":
        for word in rest:
            sys.stdout.write("".join(text for text, _ in split(word)) + "\0")
    elif mode == "blocks":
        try:
            blocks = [block(p) for p in json.loads(os.environ.get("TTT_ATTACH") or "[]")
                      if not tiinylib.picture_kind(p)]
        except Refused as e:
            print("ttt: --attach: %s" % e, file=sys.stderr)
            return 2
        sys.stdout.write("\n\n".join([sys.stdin.read()] + blocks))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
