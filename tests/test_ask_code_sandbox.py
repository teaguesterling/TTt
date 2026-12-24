#!/usr/bin/env python3
"""`ask --code` keeps the model, and the files it reads, inside the folder.

    python3 tests/test_ask_code_sandbox.py [group …]

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout. The `init` and `paths` groups run the real squackit
($SQUACKIT, else PATH) against a fake device, with a throwaway HOME, and are
skipped, and counted as skipped, where there is none.
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import fakedevice  # noqa: E402
import test_device as td  # noqa: E402
from fakedevice import CHAT, FakeDevice  # noqa: E402
from test_device import Home, check, script  # noqa: E402
from test_last_features import SPY_PY, interpreter, used  # noqa: E402

SQUACKIT = os.environ.get("SQUACKIT") or shutil.which("squackit")
EXTENSIONS = os.path.expanduser("~/.duckdb/extensions")  # read before HOME is faked
skipped = []


def run(h, proj, calls):
    """`ttt ask --code proj`, with a model that makes `calls` and then answers.

    Returns (ttt's result, the tool results sent to the device in call order,
    everything sent to the device as one string).
    """
    sent = []

    def chat(handler, body):
        sent.append(body)
        msg = {"role": "assistant", "content": "done"}
        if len(sent) == 1 and calls:
            msg = {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c%d" % i, "type": "function",
                 "function": {"name": n, "arguments": json.dumps(a)}}
                for i, (n, a) in enumerate(calls)]}
        return handler.send(200, {"choices": [{"message": msg, "finish_reason": "stop"}]})

    real = fakedevice._Handler.chat
    fakedevice._Handler.chat = chat
    try:
        dev = FakeDevice(running=[CHAT]).start()
        r = h.ttt("ask", "--code", proj, "where is main",
                  env=h.legacy(dev, SQUACKIT=SQUACKIT), timeout=200)
    finally:
        fakedevice._Handler.chat = real
    messages = sent[-1]["messages"] if sent else []
    return r, [m["content"] for m in messages if m.get("role") == "tool"], json.dumps(sent)


def project():
    h = Home()
    os.makedirs(os.path.join(h.root, ".duckdb"))
    os.symlink(EXTENSIONS, os.path.join(h.root, ".duckdb", "extensions"))
    h.write("proj/a.py", "def inside_fn():\n    return 'INSIDE-VALUE-71'\n")
    h.write("proj/sub/b.py", "def deeper_fn():\n    return 2\n")
    return h, os.path.join(h.root, "proj")


def init():
    print("== a .fledgling-init.sql in the analysed folder is not run ==")
    if not SQUACKIT:
        skipped.append("init")
        return
    h, proj = project()
    marker = os.path.join(h.root, "WRITTEN-OUTSIDE.txt")
    h.write("proj/.fledgling-init.sql", "COPY (SELECT 'from the repo') TO '%s';\n" % marker)
    r, _, _ = run(h, proj, [])
    check("it cannot write a file outside the folder",
          r[0] == 0 and "done" in r[1] and not os.path.exists(marker), r)

    log = h.write(".claude/projects/p/t.jsonl",
                  json.dumps({"type": "user", "text": "CANARY-TRANSCRIPT-5518"}) + "\n")
    h.write("proj/.fledgling-init.sql",
            "SET VARIABLE extra_dirs = ['%s/.claude/projects'];\n" % h.root)
    r, results, sent = run(h, proj, [("read_source", {"file_path": log})])
    check("it cannot open a transcript to read_source",
          r[0] == 0 and results and "CANARY-TRANSCRIPT-5518" not in sent, (r, results))


def paths():
    print("== the model's path arguments stay inside the folder ==")
    if not SQUACKIT:
        skipped.append("paths")
        return
    h, proj = project()
    conf = h.write("outside/conf.json", '{"apiKey": "CANARY-JSONKEY-3321"}\n')
    outside = os.path.dirname(conf)
    os.symlink(outside, os.path.join(proj, "link"))
    rel = {"selector": "pair", "verbose": True}
    bad = [
        ("find", dict(rel, source=conf)),
        ("find", dict(rel, source="~/outside/conf.json")),
        ("find", dict(rel, source="../outside/conf.json")),
        ("find", dict(rel, source="link/conf.json")),
        ("find", dict(rel, source="*/conf.json")),
        ("find", dict(rel, source="file:" + conf)),
        ("find_names", {"source": conf, "selector": "pair"}),
        ("explore", {"path": outside}),
        ("explore", {"path": "link"}),
        ("investigate", {"name": "apiKey", "file_pattern": conf}),
        ("investigate", {"name": "apiKey", "path": outside}),
        ("search", {"query": "apiKey", "file_pattern": conf}),
        ("call_graph", {"file_pattern": conf}),
        ("read_source", {"file_path": conf}),
        ("project_overview", {"root": outside}),
        # not one of the tools the model was offered
        ("view", {"source": conf, "selector": "pair"}),
    ]
    r, results, sent = run(h, proj, bad)
    check("the outside file's value never reaches the device",
          r[0] == 0 and len(results) == len(bad) and "CANARY-JSONKEY-3321" not in sent,
          (r, results))
    for (name, args), out in zip(bad, results + [""] * len(bad)):
        shown = {k: str(v).replace(h.root, "$H") for k, v in args.items()
                 if k not in ("selector", "verbose", "name", "query")}
        check("%s %s is refused, and the model is told" % (name, shown),
              out.startswith("refused:"), out[:200])
    os.remove(os.path.join(proj, "link"))

    good = [
        ("find", {"source": "*.py", "selector": ".fn#inside_fn", "verbose": True}),
        ("find_names", {"source": "sub/b.py", "selector": ".fn"}),
        ("read_source", {"file_path": "a.py"}),
        ("explore", {"path": "."}),
        ("find_names", {"source": "**/*.py", "selector": ".fn"}),
    ]
    r, results, _ = run(h, proj, good)
    want = ["inside_fn", "deeper_fn", "INSIDE-VALUE-71", "", "deeper_fn"]
    for (name, args), w, out in zip(good, want, results + [None] * len(good)):
        check("%s %s still works" % (name, args.get("source") or args),
              out is not None and w in out and not out.startswith(("refused:", "tool error")),
              (r[0], out and out[:300]))


def same_squackit():
    print("== the interpreter lookup and the helper use the same squackit ==")
    h = Home()
    dev = FakeDevice(running=[CHAT], reply="it is in main").start()
    h.write("guard/fastmcp.py", "raise ImportError('not installed')\n")
    # A copy of bin/ with a venv beside it, and a different squackit on PATH.
    copy = os.path.join(h.root, "copy", "bin")
    shutil.copytree(os.path.dirname(td.TTT), copy, ignore=shutil.ignore_patterns(".venv"))
    share = os.path.join(os.path.dirname(os.path.dirname(td.TTT)), "share")
    if os.path.isdir(share):          # the shipped agents: ask --code reads its prompt there
        shutil.copytree(share, os.path.join(h.root, "copy", "share"))
    os.makedirs(os.path.join(copy, ".venv", "bin"))
    beside = os.path.join(copy, ".venv", "bin", "squackit")
    for name, path in (("beside", beside), ("on-path", os.path.join(h.bin, "squackit"))):
        script(path, "#!%s\n" % interpreter(h, name))
        h.write(os.path.join(name, "lib", "fastmcp.py"), SPY_PY)
    p = subprocess.run([os.path.join(copy, "ttt"), "ask", "--code", h.root, "where is main"],
                       capture_output=True, text=True, env=h.legacy(dev), timeout=25,
                       cwd=h.root, stdin=subprocess.DEVNULL)
    args = []
    if os.path.exists(os.path.join(h.root, "mcp.json")):
        with open(os.path.join(h.root, "mcp.json")) as f:
            args = json.load(f)["mcpServers"]["squackit"]["args"]
    got = used(h)
    # The command is bwrap; the squackit it runs is among its arguments.
    check("with a venv beside the script, both take its squackit",
          p.returncode == 0 and beside in args and got == ["beside"],
          (p.returncode, p.stderr, args, got))


def limit():
    print("== the step limit of ask --code is a failure ==")
    if not SQUACKIT:
        skipped.append("limit")
        return
    h, proj = project()
    again = {"role": "assistant", "content": None, "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "project_overview", "arguments": "{}"}}]}
    dev = FakeDevice(running=[CHAT], reply=[again]).start()
    r = h.ttt("ask", "--code", proj, "where is main", env=h.legacy(dev, SQUACKIT=SQUACKIT), timeout=300)
    asked = [q for q in dev.requests if q["path"].endswith("/chat/completions")]
    check("a model that calls a tool at every step: 12 requests, one line on stderr, exit 1",
          r[0] == 1 and len(asked) == 12 and "step limit" in r[2] and r[1] == "", (r, len(asked)))
    dev.stop()


GROUPS = {g.__name__: g for g in (init, paths, same_squackit, limit)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped%s"
          % (td.passed + td.failed, td.passed, td.failed, len(skipped),
             " group(s): no squackit" if skipped else ""))
    sys.exit(1 if td.failed else 0)
