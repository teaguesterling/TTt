#!/usr/bin/env python3
"""The commands for routes firmware 0.1.60 serves: classify, fits, disk, usage, apps.

    python3 tests/test_new_routes.py

Stdlib only, against tests/fakedevice.py; no real device, no real key.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_device as td  # noqa: E402
from fakedevice import CHAT, CHAT2, D3, D3_BIG, EMB, FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402


EVIL = "x\x1b[2J\x1b]0;pwned\x07"


def raw(text):
    """True if `text` holds a control character other than a newline."""
    return any(c != "\n" and (c < " " or "\x7f" <= c <= "\x9f") for c in text)


def sent(dev):
    """The body of the last /v1/systemone request."""
    got = [r["body"] for r in dev.requests if r["path"] == "/v1/systemone"]
    return got[-1] if got else {"model": None, "state": None, "questions": {"": {}}}


def classify():
    print("== classify: a decision model answers, with probabilities ==")
    h = Home()
    dev = FakeDevice(running=[CHAT], installed=[CHAT, D3, D3_BIG]).start()
    env = h.legacy(dev)
    text = "I was charged twice."

    r = h.ttt("classify", "Is this a refund request?", text, env=env)
    check("a yes/no question prints the answer first, so a script can read line 1",
          r[0] == 0 and r[1].splitlines()[0] == "yes" and "90%" in r[1], r)
    body = sent(dev)
    q = list(body["questions"].values())[0]
    check("the question goes in `instructions`: the device silently ignores `question`",
          q == {"type": "noul", "instructions": "Is this a refund request?"}
          and body["state"] == text, body)
    check("it loads the smallest decision model beside the chat model",
          body["model"] == D3 and dev.running == [CHAT, D3], (body, dev.running))

    r = h.ttt("classify", "Is it praise?", text, env=env)
    check("under 50% is `no`, with the probability of no",
          r[0] == 0 and r[1].splitlines()[0] == "no" and "80%" in r[1], r)

    r = h.ttt("classify", "Which team?", text, "--option", "tech=bugs",
              "--option", "billing", env=env)
    check("--option picks one, listed best first",
          r[0] == 0 and r[1].splitlines()[0] == "billing"
          and r[1].index("90%") < r[1].index("10%"), r)
    q = list(sent(dev)["questions"].values())[0]
    check("LABEL=MEANING is split; a bare label is its own meaning",
          q.get("criteria") == {"tech": "bugs", "billing": "billing"}, q)

    r = h.ttt("classify", "How urgent?", "--level", "can wait", "--level", "now",
              env=env, stdin=text)
    check("--level scores on a scale, and the text can come from a pipe",
          r[0] == 0 and r[1].splitlines()[0].startswith("1.25") and "can wait" in r[1]
          and sent(dev)["state"] == text, r)

    r = h.ttt("classify", "Is it?", text, "--json", env=env)
    check("--json prints the device's reply",
          r[0] == 0 and json.loads(r[1] or "{}").get("model") == D3, r)

    n = len(dev.requests)
    for why, args in (("one --option", ["--option", "a"]),
                      ("one --level", ["--level", "a"]),
                      ("both kinds", ["--option", "a", "--option", "b",
                                      "--level", "c", "--level", "d"])):
        r = h.ttt("classify", "Q?", text, *args, env=env)
        check("%s is bad usage (2), and nothing is sent" % why,
              r[0] == 2 and len(dev.requests) == n, r)
    r = h.ttt("classify", "Q?", env=env, stdin="")
    check("no text is bad usage (2)", r[0] == 2 and len(dev.requests) == n, r)

    dev.running[:] = [CHAT, D3_BIG]
    r = h.ttt("classify", "Is it?", text, env=env)
    check("a decision model already loaded is used, not a second one loaded",
          r[0] == 0 and sent(dev)["model"] == D3_BIG and D3 not in dev.running, r)
    dev.stop()

    dev = FakeDevice(running=[CHAT], installed=[CHAT]).start()
    r = h.ttt("classify", "Is it?", text, env=h.legacy(dev))
    check("with no decision model installed it names one to get",
          r[0] == 1 and D3 in r[2] and "Traceback" not in r[2], r)
    dev.stop()

    # F4: input the device cannot use is refused before anything loads.
    dev = FakeDevice(running=[CHAT], installed=[CHAT, D3]).start()
    env = h.legacy(dev)
    for why, args in (("an empty question", ["", text]),
                      ("a blank question", ["  ", text]),
                      ("the same --option twice", ["Q?", text, "--option", "a", "--option", "a"]),
                      ("the same label with another meaning",
                       ["Q?", text, "--option", "a=x", "--option", "a=y"]),
                      ("an empty label", ["Q?", text, "--option", "=x", "--option", "b"]),
                      ("a blank label", ["Q?", text, "--option", " ", "--option", "b"]),
                      ("labels that differ only by case",
                       ["Q?", text, "--option", "Yes", "--option", "yes"]),
                      ("labels that differ only by spaces at the ends",
                       ["Q?", text, "--option", "a", "--option", " a "]),
                      ("the same --level twice", ["Q?", text, "--level", "a", "--level", "a"]),
                      ("a blank --level", ["Q?", text, "--level", "a", "--level", " "]),
                      ("--level twice, by case", ["Q?", text, "--level", "Low", "--level", "low"])):
        r = h.ttt("classify", *args, env=env)
        check("%s is bad usage (2) in one line, and nothing is sent or loaded" % why,
              r[0] == 2 and len(r[2].strip().splitlines()) == 1 and not dev.requests
              and dev.running == [CHAT], (why, r, dev.running))
    dev.stop()

    # F1: text from the device cannot drive the terminal.
    evil = {"type": "choice", "choice": EVIL, "probabilities": {EVIL: 0.9, "b": 0.1}}
    dev = FakeDevice(running=[CHAT], installed=[CHAT, D3],
                     replies={"/v1/systemone": {"answers": {"q": evil}}}).start()
    r = h.ttt("classify", "Q?", text, "--option", "a", "--option", "b", env=h.legacy(dev))
    check("a choice and its label from the device print without control characters",
          r[0] == 0 and "x" in r[1] and not raw(r[1]), r)
    dev.stop()
    score = {"type": "score", "score": 1.0, "legend": {"0": EVIL, "1\x0b": "hi"},
             "probabilities": {"0": 0.5, "1\x0b": 0.5}}
    dev = FakeDevice(running=[CHAT], installed=[CHAT, D3],
                     replies={"/v1/systemone": {"answers": {"q": score}}}).start()
    r = h.ttt("classify", "Q?", text, "--level", "a", "--level", "b", env=h.legacy(dev))
    check("a score legend, text and keys, prints without control characters",
          r[0] == 0 and "hi" in r[1] and not raw(r[1]), r)
    dev.stop()

    # F6: the notice of what the device will unload, in stderr.
    full = {"unload_required": True, "npu_required": EVIL, "candidate": {"model_id": EVIL},
            "target_model": {"model_id": D3, "npu_usage": EVIL}}
    dev = FakeDevice(running=[CHAT], installed=[CHAT, D3], npu={CHAT: 95, D3: 10},
                     replies={"/unload_candidate": full}).start()
    r = h.ttt("classify", "Is it?", text, env=h.legacy(dev))
    check("the no-room notice prints the device's model name and figures without control "
          "characters", "no room" in r[2] and not raw(r[2]), r)
    dev.stop()

    # F3: when the NPU is full, the device evicts the chat model, and classify -R gives the room back.
    dev = FakeDevice(running=[CHAT], installed=[CHAT, D3], npu={CHAT: 95, D3: 10}).start()
    r = h.ttt("classify", "Is it?", text, "-R", env=h.legacy(dev))
    check("with a full NPU the answer comes, d3-lite is unloaded after, and the chat model is "
          "back", r[0] == 0 and sent(dev)["model"] == D3 and dev.running == [CHAT]
          and "unloaded %s; loading %s again" % (D3, CHAT) in r[2], (r, dev.running))
    dev.stop()

    # F7: the model names the device returns cannot drive the terminal, in the two lines
    # that did not filter them: the restore failure, and the load notice.
    dev = FakeDevice(running=[EVIL], installed=[EVIL, D3], npu={EVIL: 95, D3: 10},
                     refuse=[EVIL]).start()
    r = h.ttt("classify", "Is it?", text, "-R", env=h.legacy(dev))
    check("the restore failure prints the evicted model's name without control characters",
          "could not restore" in r[2] and not raw(r[2]), r)
    dev.stop()
    dev = FakeDevice(running=[CHAT], installed=[CHAT, EVIL]).start()
    r = h.ttt("classify", "Is it?", text, "--model", EVIL, env=h.legacy(dev))
    check("the load notice prints the model's name without control characters",
          "loading" in r[2] and not raw(r[2]), r)
    dev.stop()

    # N1: a label is stripped before it is sent, as it is before it is checked.
    dev = FakeDevice(running=[CHAT], installed=[CHAT, D3]).start()
    env = h.legacy(dev)
    h.ttt("classify", "Which team?", text, "--option", " a=x", "--option", "b", env=env)
    check("--option ' a=x' sends the label `a`, not ` a`",
          list(list(sent(dev)["questions"].values())[0]["criteria"]) == ["a", "b"],
          sent(dev))
    h.ttt("classify", "How bad?", text, "--level", " x", "--level", "y ", env=env)
    check("--level ' x' sends `x`, not ` x`",
          list(sent(dev)["questions"].values())[0]["criteria"] == ["x", "y"], sent(dev))
    dev.stop()

    # N2: the `ttt load` hint for a model that vanished prints its name without control characters.
    td_types = __import__("fakedevice").TYPES
    td_types[EVIL] = "Text Generation"
    dev = FakeDevice(running=[EVIL], installed=[EVIL], gone=True).start()
    r = h.ttt("ask", "hi", env=h.legacy(dev))
    check("the `run ttt load` hint prints the model's name without control characters",
          "ttt load" in r[2] and not raw(r[2]), r)
    dev.stop()


def fits():
    print("== fits: would this model load without unloading another? ==")
    h = Home()
    dev = FakeDevice(running=[CHAT], installed=[CHAT, CHAT2, EMB],
                     npu={CHAT: 60, CHAT2: 55, EMB: 2}).start()
    env = h.legacy(dev)

    r = h.ttt("fits", EMB, env=env)
    check("it fits: exit 0, with what it needs and what is free",
          r[0] == 0 and "fits" in r[1] and "2%" in r[1] and "40%" in r[1], r)
    r = h.ttt("fits", CHAT2, env=env)
    check("it does not fit: exit 1, naming what would be unloaded",
          r[0] == 1 and "does not fit" in r[1] and CHAT in r[1], r)
    r = h.ttt("fits", CHAT, env=env)
    check("a loaded model says so", r[0] == 0 and "already loaded" in r[1], r)
    r = h.ttt("fits", "Qwen3-30B-A3B-Instruct", env=env)
    check("the part after the / is enough, as with `load`",
          r[0] == 1 and CHAT2 in r[1], r)
    check("asking changes nothing on the device",
          not [x for x in dev.requests if x["method"] != "GET"] and dev.running == [CHAT],
          dev.requests)
    r = h.ttt("fits", "no/such-model", env=env)
    check("an unknown model fails with the device's reason",
          r[0] == 1 and "not found" in r[2] and "Traceback" not in r[2], r)
    r = h.ttt("fits", env=env)
    check("no model is bad usage (2)", r[0] == 2, r)
    dev.stop()

    # F2: `model_id` is a list or a string; both name what would go, whole.
    for why, reply in (("a list", {"model_id": ["vllm-sr/d3", "other/m"]}),
                       ("a string", {"model_id": "vllm-sr/d3"}),
                       ("a candidate", {"candidate": {"model_id": "vllm-sr/d3"}})):
        gone = dict(reply, unload_required=True, npu_required=60, npu_available=40)
        d2 = FakeDevice(running=[CHAT], installed=[CHAT, EMB],
                        replies={"/unload_candidate": gone}).start()
        r = h.ttt("fits", EMB, env=h.legacy(d2))
        lines = [x.strip() for x in r[1].splitlines()]
        check("`model_id` as %s is listed by name, one line a model" % why,
              r[0] == 1 and "vllm-sr/d3" in lines and not any(len(x) == 1 for x in lines),
              (r, lines))
        d2.stop()

    # F1: text from the device cannot drive the terminal.
    evil = dict(model_id=[EVIL], unload_required=True, npu_required=EVIL, npu_available=EVIL)
    odd = "Odd/m\x1b[2J"
    d2 = FakeDevice(running=[CHAT], installed=[CHAT, odd],
                    replies={"/unload_candidate": evil}).start()
    for why, args in (("the figures and the victim", [EMB]), ("the model name", [odd])):
        r = h.ttt("fits", *args, env=h.legacy(d2))
        check("%s print without control characters" % why,
              "does not fit" in r[1] and not raw(r[1]), r)
    d2.stop()


def disk():
    print("== disk: what the models take ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev)
    r = h.ttt("disk", env=env)
    check("it shows free space and each model's size, largest first",
          r[0] == 0 and "500.0 GiB free" in r[1] and "2.0 GiB" in r[1]
          and r[1].index(CHAT) < r[1].index(EMB), r)
    r = h.ttt("disk", "--json", env=env)
    check("--json gives both replies", r[0] == 0
          and set(json.loads(r[1] or "{}")) == {"disk", "models"}, r)
    dev.stop()

    bad = {"data": {"total_size_bytes": 1, "model_count": 1,
                    "models": [{"model_id": EVIL, "size_bytes": 1}]}}
    dev = FakeDevice(replies={"/models/storage": bad}).start()
    r = h.ttt("disk", env=h.legacy(dev))
    check("a model name from the device prints without control characters",
          r[0] == 0 and "x" in r[1] and not raw(r[1]), r)
    dev.stop()


def usage():
    print("== usage: tokens per model over 7 days ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev)
    r = h.ttt("usage", env=env)
    lines = r[1].splitlines()
    at = next((i for i, x in enumerate(lines) if x == CHAT), -9)
    check("the days are summed per model, busiest first",
          r[0] == 0 and at >= 0 and "4 requests" in lines[at + 1]
          and "2.0k in" in lines[at + 1] and "40 out" in lines[at + 1]
          and r[1].index(CHAT) < r[1].index(EMB), r)
    r = h.ttt("usage", "--json", env=env)
    check("--json gives the device's days", r[0] == 0 and "2026-01-01" in json.loads(r[1] or "{}"), r)
    dev.stop()

    one = {"request_count": 1, "prompt_tokens": 1, "completion_tokens": 1}
    dev = FakeDevice(replies={"/week_usage": {"2026-01-01": {EVIL: one}}}).start()
    r = h.ttt("usage", env=h.legacy(dev))
    check("a model name from the device prints without control characters",
          r[0] == 0 and "x" in r[1] and not raw(r[1]), r)
    dev.stop()


def apps():
    print("== apps: the apps on the device ==")
    h = Home()
    dev = FakeDevice().start()
    r = h.ttt("apps", env=h.legacy(dev))
    check("name, state and port of each",
          r[0] == 0 and "openwebui" in r[1] and "stopped" in r[1] and "9891" in r[1], r)
    check("the compose file is not printed, and device text cannot drive the terminal",
          "SECRET-COMPOSE" not in r[1] and "\x1b" not in r[1], r)
    dev.stop()


def helps():
    print("== help for the new commands fits a phone ==")
    h = Home()
    index = h.ttt("help")[1]
    for cmd in ("classify", "fits", "disk", "usage", "apps"):
        r = h.ttt(cmd, "--help", env=h.env(COLUMNS="40"))
        check("%s: in the index, and its help fits 40 columns" % cmd,
              r[0] == 0 and ("\n  " + ("model " if cmd == "fits" else "") + cmd) in index and cmd in r[1]
              and max(map(len, r[1].splitlines())) <= 40, r)


GROUPS = {g.__name__: g for g in (classify, fits, disk, usage, apps, helps)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
