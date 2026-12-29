#!/usr/bin/env python3
"""ttt options: ask the chat model to lay out the choices for a question.

    tiiny-options.py QUESTION [-n N] [--template FILE] [--json]

Prints one line for each option: number, label, one line on what it costs or
gives. Tab-separated in a pipe, in columns on a terminal, a list with --json.
The model is asked for JSON, and its answer is checked: one bad answer is asked
for again, once.
"""
import argparse
import json
import os
import re
import sys
import unicodedata

import tiinylib

ROUTE = os.environ.get("TIINY_ROUTE") or ""   # empty: the loaded chat model
CONTROL = re.compile(r"\x1b\][^\x07\x1b]*(\x07|\x1b\\)?|\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b.?|[\x00-\x1f\x7f-\x9f]")
BIDI = re.compile("[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")    # marks that turn the text direction
LISTS = ("options", "choices", "items", "answers", "list")    # the key of the list in an object
MOST, LABEL, DETAIL = 5, 60, 160


class OptionsError(ValueError):
    """The model's answer is not a usable list of options."""


def clean(text, limit):
    """`text` on one line: no escape sequence, no control character, at most `limit` long."""
    text = " ".join(CONTROL.sub(" ", BIDI.sub("", str(text))).split())
    if not any(unicodedata.category(c)[0] not in "CZ" for c in text):
        return ""                   # nothing a person can see, such as zero-width characters
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def build_messages(question, n, extra):
    """The chat messages. `extra` is the template's text, or ""."""
    count = "exactly %d" % n if n else "between 2 and %d" % MOST
    system = ("You lay out the choices for a question. Reply with a JSON list only, with no text "
              "around it. Give %s options. Each item is an object with \"label\" (at most 6 words) "
              "and \"detail\" (one short line: what the option costs or gives)." % count)
    if extra:
        user = extra.replace("{{input}}", question)
        if user == extra:           # no placeholder: the question follows the template
            user = extra + "\n\n" + question
    else:
        user = question
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def find_json(text):
    """The first JSON value in `text` that parses: all of it, or what a fence or prose wraps."""
    for a, b in (("", ""), ("[", "]"), ("{", "}")):
        piece = text
        if a:
            i, j = text.find(a), text.rfind(b)
            if i < 0 or j <= i:
                continue
            piece = text[i:j + 1]
        try:
            return json.loads(piece)
        except (ValueError, RecursionError):    # RecursionError: nested too deep to read
            continue
    raise OptionsError("it is not JSON")


def first(item, names):
    return next((item[k] for k in names if words(item.get(k))), "")


def words(value):
    """Is `value` text or a number? true, false and null are not."""
    return isinstance(value, (str, int, float)) and not isinstance(value, bool)


def parse_options(text, n):
    """[{"label", "detail"}] from the model's answer; `n` is the count asked for, or None."""
    data = find_json(text)
    if isinstance(data, dict):
        lists = [data[k] for k in LISTS if isinstance(data.get(k), list)]
        data = next(iter(lists + [v for v in data.values() if isinstance(v, list)]), None)
    if not isinstance(data, list):
        raise OptionsError("it holds no list")
    out, seen = [], set()
    for item in data:
        if isinstance(item, dict):
            label = clean(first(item, ("label", "title", "name", "option")), LABEL)
            detail = clean(first(item, ("detail", "description", "why", "reason")), DETAIL)
        else:
            label, detail = (clean(item, LABEL) if words(item) else ""), ""
        if label and label.lower() not in seen:
            seen.add(label.lower())
            out.append({"label": label, "detail": detail})
    need = n or 2
    if len(out) < need:
        raise OptionsError("it holds %d option%s, and %d are needed"
                           % (len(out), "" if len(out) == 1 else "s", need))
    return out[:n or MOST]


def ask(device, model, question, n, extra, smart=False):
    """The options for `question`. One bad answer is asked for again; a second is OptionsError."""
    messages = build_messages(question, n, extra)
    why = raw = ""
    for attempt in (1, 2):
        if tiinylib.tools_on():
            raw = tiinylib.tools_answer(messages, tiinylib.max_tokens(600), smart).strip()
        else:
            choice = device.chat(messages, model, tiinylib.max_tokens(600), think=smart)
            raw = ((choice.get("message") or {}).get("content") or "").strip()
        try:
            return parse_options(raw, n)
        except OptionsError as e:
            why = str(e)
            tiinylib.trace("answer %d was not usable: %s" % (attempt, why))
            messages = messages[:2] + [{"role": "assistant", "content": raw or "(nothing)"},
                                       {"role": "user", "content": "Reply again with the JSON list only."}]
    raise OptionsError("the model did not return a list of options (%s). It said: %s"
                       % (why, clean(raw, 300) or "(nothing)"))


def render(options, as_json, columns):
    if as_json:
        return json.dumps(options, ensure_ascii=False, indent=2) + "\n"
    if not columns:
        return "".join("%d\t%s\t%s\n" % (i, o["label"], o["detail"]) for i, o in enumerate(options, 1))
    wide = max(len(o["label"]) for o in options)
    return "".join(("%d  %-*s  %s" % (i, wide, o["label"], o["detail"])).rstrip() + "\n"
                   for i, o in enumerate(options, 1))


def main(argv):
    ap = argparse.ArgumentParser(prog="ttt options")
    ap.add_argument("question", nargs="?", default="")
    ap.add_argument("--stdin", action="store_true")     # the question is on stdin: any length, any first character
    ap.add_argument("-n", type=int, default=None)
    ap.add_argument("--template", default="")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    question = sys.stdin.read() if a.stdin else a.question
    extra = ""
    if a.template:
        with open(a.template) as f:
            extra = f.read()

    def go():
        d = tiinylib.resolve()
        model = ROUTE or d.require_chat_model()
        try:
            return ask(d, model, question, a.n, extra, os.environ.get("TTT_CHAT_ROLE") == "smart")
        except OptionsError as e:
            raise tiinylib.DeviceError(str(e)) from None

    sys.stdout.write(render(tiinylib.run("options", go), a.json, sys.stdout.isatty()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
