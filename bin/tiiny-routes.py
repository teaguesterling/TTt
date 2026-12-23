#!/usr/bin/env python3
"""`ttt classify`, `fits`, `disk`, `usage` and `apps`. Run through ttt.

All but `classify` only read.
"""
import argparse
import datetime
import json
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import tiinylib as t  # noqa: E402
from tiinylib import printable  # noqa: E402


def gib(n):
    return "%.1f GiB" % (n / 2 ** 30)


def short(n):
    for size, unit in ((10 ** 6, "M"), (10 ** 3, "k")):
        if n >= size:
            return "%.1f%s" % (n / size, unit)
    return str(n)


def percent(p):
    return "%3.0f%%" % (100 * p)


# --- classify: /v1/systemone ---------------------------------------------------

def refuse(why):
    print("ttt classify: %s" % why, file=sys.stderr)
    sys.exit(2)


def classify_args(argv):
    p = argparse.ArgumentParser(prog="ttt classify")
    p.add_argument("question")
    p.add_argument("input", nargs="*")
    p.add_argument("--option", action="append", default=[])
    p.add_argument("--level", action="append", default=[])
    p.add_argument("--text", action="append", default=[])
    p.add_argument("--file", action="append", default=[])
    p.add_argument("--batch")
    p.add_argument("--batch-format", choices=("lines", "jsonl", "yaml"))
    p.add_argument("--model")
    p.add_argument("--json", action="store_true")
    a = p.parse_intermixed_args(argv)
    if a.option and a.level:
        p.error("use --option or --level, not both")
    if not a.question.strip():
        refuse("the question is empty")
    labels = [o.partition("=")[0] for o in a.option]
    if len(set(labels)) < len(labels):
        refuse("each --option needs its own label")
    if len(a.option) == 1:
        p.error("give --option at least twice")
    if a.level and not 2 <= len(a.level) <= 10:
        p.error("give --level 2 to 10 times, lowest first")
    if a.batch_format and not a.batch:
        p.error("--batch-format needs --batch")
    if (a.file + [a.batch] + a.input).count("-") > 1:
        p.error("stdin (-) can be named once")
    a.items = gather(p, a)
    if not a.items or not all(text.strip() for _, text, _ in a.items):
        p.error("no text to classify")
    # One item, and not a batch: the output is what it always was.
    a.single = len(a.items) == 1 and not a.batch
    return a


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


def question(a):
    # The text of the question goes in `instructions`. The device accepts a
    # `question` field and ignores it.
    q = {"type": "noul", "instructions": a.question}
    if a.option:
        q["type"] = "choice"
        q["criteria"] = {}
        for o in a.option:
            label, _, meaning = o.partition("=")
            q["criteria"][label] = meaning or label
    elif a.level:
        q["type"] = "score"
        q["criteria"] = a.level
    return q


def decision_model(d, asked):
    """--model, else the user's alias, else one already loaded, else the smallest."""
    if asked:
        return d.resolve_model(asked)
    if not t.user_alias("classify"):
        running = d.running()
        for m in t.ROLES["classify"]:
            if m in running:
                return m
    return d.resolve_model("classify")


def show_answer(ans):
    if ans["type"] == "noul":
        yes = ans["noul"]
        word = "yes" if yes >= 0.5 else "no"
        print("%s\n%s  %s" % (word, percent(max(yes, 1 - yes)), word))
        return
    if ans["type"] == "choice":
        print(printable(ans["choice"]))
        for label, p in sorted(ans["probabilities"].items(), key=lambda x: -x[1]):
            print("%s  %s" % (percent(p), printable(label)))
        return
    levels = ans["legend"]
    print("%.2f  (0 to %d)" % (ans["score"], len(levels) - 1))
    for i in sorted(levels, key=int):
        print("%s  %s %s" % (percent(ans["probabilities"][i]), printable(i),
                             printable(levels[i])))


def answer_word(ans):
    """The answer as one word: the first line of show_answer()."""
    if ans["type"] == "noul":
        return "yes" if ans["noul"] >= 0.5 else "no"
    if ans["type"] == "choice":
        return printable(ans["choice"])
    return "%.2f" % ans["score"]


def classify(d, a):
    model = decision_model(d, a.model)
    ask = question(a)
    if a.single:
        body = {"model": model, "state": a.items[0][1], "questions": {"q": ask}}
        with d.lock(), d.borrowed(model):
            reply = d.fetch_json("/v1/systemone", body, timeout=300)
        if a.json:
            print(json.dumps(reply))
        else:
            show_answer(reply["answers"]["q"])
        return
    # Many items: one model load, one request each, one line each as it comes.
    failed = False
    with d.lock(), d.borrowed(model):
        for label, text, path in a.items:
            label = printable(" ".join(label.split()))
            try:
                reply = d.fetch_json("/v1/systemone",
                                     {"model": model, "state": text, "questions": {"q": ask}},
                                     timeout=300)
                word = answer_word(reply["answers"]["q"])
            except t.DeviceError as e:
                # The device answered and refused this one item: say so and go on.
                # Any other failure is the device's, and the next item would meet it.
                if e.status not in (400, 413, 422):
                    raise
                failed = True
                print("ERROR\t" + label, flush=True)
                t.warn("ttt classify: %s: %s" % (label, e))
                continue
            if a.json:
                reply["input"] = text
                if path:
                    reply["file"] = path
                print(json.dumps(reply), flush=True)
            else:
                print("%s\t%s" % (word, label), flush=True)
    if failed:
        sys.exit(1)


# --- read-only -----------------------------------------------------------------

def fits(d, a):
    fit = d.api("/models/%s/unload_candidate" % urllib.parse.quote(a.model, safe=""))
    loaded = a.model in d.running()
    if a.json:
        print(json.dumps(fit))
    else:
        print(printable(a.model))
        if loaded:
            print("already loaded")
        else:
            print("needs %s%% of the NPU, %s%% free"
                  % (printable(str(fit["npu_required"])), printable(str(fit["npu_available"]))))
            if not fit["unload_required"]:
                print("fits")
            else:
                gone = fit.get("model_id") or [(fit.get("candidate") or {}).get("model_id")]
                if isinstance(gone, str):
                    gone = [gone]
                print("does not fit: loading it unloads")
                for m in gone:
                    print("  " + printable(str(m or "another model")))
    if fit["unload_required"] and not loaded:
        sys.exit(1)


def disk(d, a):
    models = d.api("/models/storage", timeout=60)["data"]
    # The whole disk is the gateway's route, not the model service's.
    try:
        whole = d.fetch_json("/api/v1/sys/storage", timeout=60)["data"]
    except t.DeviceError as e:
        if e.status != 404:
            raise
        whole = None
    if a.json:
        print(json.dumps({"disk": whole, "models": models}))
        return
    if whole:
        print("disk    %s used of %s" % (gib(whole["used_bytes"]), gib(whole["total_bytes"])))
        print("        %s free" % gib(whole["remaining_bytes"]))
    print("models  %s in %d\n" % (gib(models["total_size_bytes"]), models["model_count"]))
    for m in sorted(models["models"], key=lambda m: -m["size_bytes"]):
        print("%10s  %s" % (gib(m["size_bytes"]), printable(m["model_id"])))


def usage(d, a):
    start = datetime.date.today() - datetime.timedelta(days=6)
    days = d.api("/statistics/week_usage?start_date=%s" % start.isoformat(), timeout=60)
    if a.json:
        print(json.dumps(days))
        return
    total = {}
    for models in days.values():
        for name, n in models.items():
            row = total.setdefault(name, [0, 0, 0])
            row[0] += n["request_count"]
            row[1] += n["prompt_tokens"]
            row[2] += n["completion_tokens"]
    if not total:
        print("no requests in the last 7 days")
        return
    print("last 7 days, tokens per model")
    for name, (req, tin, tout) in sorted(total.items(), key=lambda x: -(x[1][1] + x[1][2])):
        print(printable(name))
        print("  %d request%s, %s in, %s out" % (req, "" if req == 1 else "s", short(tin), short(tout)))


def apps(d, a):
    found = d.fetch_json("/api/services", timeout=30)
    if a.json:
        # The reply also holds each app's compose file: names and state only.
        print(json.dumps([{k: x.get(k) for k in ("id", "name", "status", "ports")}
                          for x in found]))
        return
    if not found:
        print("no apps")
    for x in found:
        ports = ",".join(str(p.get("host_port")) for p in x.get("ports") or [])
        print("%-8s %s%s" % (printable(x["status"]), printable(x["name"]),
                             "  :" + printable(ports) if ports else ""))


def main(argv):
    cmd, rest = argv[0], argv[1:]
    if cmd == "classify":
        a = classify_args(rest)
    else:
        p = argparse.ArgumentParser(prog="ttt " + cmd)
        if cmd == "fits":
            p.add_argument("model")
        p.add_argument("--json", action="store_true")
        a = p.parse_args(rest)

    def go():
        try:
            {"classify": classify, "fits": fits, "disk": disk,
             "usage": usage, "apps": apps}[cmd](t.resolve(), a)
        except (KeyError, TypeError, AttributeError, ValueError):
            raise t.DeviceError("unexpected reply from the device (try --json)",
                                "reply") from None

    t.run(cmd, go)


if __name__ == "__main__":
    main(sys.argv[1:])
