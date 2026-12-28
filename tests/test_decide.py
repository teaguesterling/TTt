#!/usr/bin/env python3
"""`tiiny-decide.py` — a script acts on the decision record, so a bad reply must
fail loudly instead of being repaired into a plausible one.

    python3 tests/test_decide.py

Stdlib only, no device: reply cases go through `--response`, which feeds the
model reply in directly; network cases run against a stand-in listener on an
ephemeral 127.0.0.1 port, named as the device with TIINY_IP. Nothing here is
skippable.
"""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HELPER = os.path.join(REPO, "bin", "tiiny-decide.py")
AB = ("--option", "A", "--option", "B")
GOOD = {"choice": "A", "scores": {"A": 8, "B": 3}, "reason": "A is cheaper."}

ROUTE = ("--route", "device-fast/default")
# A ROUTE or a device setting left in the caller's shell must not decide what
# these cases see, and the real $HOME (with real keys) is never read.
HOME = tempfile.TemporaryDirectory()
ENV = {k: v for k, v in os.environ.items()
       if k != "ROUTE" and not k.startswith(("TIINY_", "TTT_", "XDG_"))}
ENV["HOME"] = HOME.name

passed = failed = 0


def run(reply, opts=AB, extra=(), route=ROUTE, env=ENV):
    if not isinstance(reply, str):
        reply = json.dumps(reply)
    r = subprocess.run([sys.executable, HELPER, "Which one?", *opts, *route, "--response", "-", *extra],
                       input=reply, capture_output=True, text=True, timeout=30, env=env)
    return r.returncode, r.stdout, r.stderr


def check(intent, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print(f"  ok    {intent}")
    else:
        failed += 1
        print(f"  FAIL  {intent}\n        {detail!r}")


def refused(intent, reply, says, opts=AB):
    """Exit 2, the reason named on stderr, and nothing on stdout to act on."""
    code, out, err = run(reply, opts, ("--json",))
    check(intent, code == 2 and says in err and not out and "Traceback" not in err,
          (code, out, err))


def with_(**kw):
    return {**GOOD, **kw}


print("== a valid reply becomes a record ==")
code, out, err = run(GOOD, extra=("--json",))
rec = json.loads(out) if code == 0 else {}
check("a valid reply parses, so a script can act on the choice",
      code == 0 and rec.get("choice") == "A" and rec.get("scores") == {"A": 8, "B": 3}, (code, err))
check("the raw reply is kept, so the decision can be audited",
      rec.get("model_raw") == json.dumps(GOOD), rec)
check("the record names its question, options and route",
      rec.get("question") == "Which one?" and rec.get("options") == ["A", "B"]
      and rec.get("route") == "device-fast/default", rec)

print("== an option that the model copied with its quotes ==")
# The options go to the model as JSON strings, and a small model can copy the quotes too.
quoted = with_(choice='"A"')
code, out, err = run(quoted, extra=("--json",))
rec = json.loads(out) if code == 0 else {}
check("a choice that is the JSON form of one option is that option, and the raw reply is kept",
      code == 0 and rec.get("choice") == "A" and rec.get("model_raw") == json.dumps(quoted), (code, out, err))
code, out, err = run(with_(choice='"A"', scores={'"A"': 8, '"B"': 3}), extra=("--json",))
rec = json.loads(out) if code == 0 else {}
check("score keys in that form are the options too",
      code == 0 and rec.get("choice") == "A" and rec.get("scores") == {"A": 8, "B": 3}, (code, out, err))
code, out, err = run(with_(choice='"A"', scores={"A": 8, '"A"': 3}), ("--option", "A", "--option", '"A"'), ("--json",))
rec = json.loads(out) if code == 0 else {}
check("an option that has quotes of its own wins over the JSON form of another option",
      code == 0 and rec.get("choice") == '"A"' and rec.get("scores") == {"A": 8, '"A"': 3}, (code, out, err))
refused("a quoted choice that is no option is still refused", with_(choice='"C"'), "is not one of the options")
refused("a score for an option in both forms is refused, not merged",
        with_(scores={"A": 8, '"A"': 5, "B": 3}), "scores name")

code, out, err = run(GOOD)
check("the default output is a human summary with the choice, scores and reason",
      code == 0 and "A is cheaper." in out and "8" in out and not out.lstrip().startswith("{"),
      (code, out, err))

code, out, err = run("```json\n" + json.dumps(GOOD) + "\n```", extra=("--json",))
check("a fenced reply parses, because small models fence JSON when told not to",
      code == 0 and json.loads(out)["choice"] == "A", (code, err))

code, out, err = run(GOOD, extra=("--json", "--smart", "--criteria", "cost", "--criteria", "speed"))
rec = json.loads(out) if code == 0 else {}
check("--criteria are recorded, and --smart does not swap the route the caller named",
      rec.get("route") == "device-fast/default" and rec.get("criteria") == ["cost", "speed"],
      (code, err, rec))

print("== the caller names the route; bin/ttt owns the real ones ==")
code, out, err = run(GOOD, extra=("--json",), route=(), env={**ENV, "ROUTE": "from-env/default"})
check("without --route the route comes from $ROUTE, which is how bin/ttt passes it",
      code == 0 and json.loads(out)["route"] == "from-env/default", (code, err))
code, out, err = run(GOOD, extra=("--json",), env={**ENV, "ROUTE": "from-env/default"})
check("--route wins over $ROUTE",
      code == 0 and json.loads(out)["route"] == "device-fast/default", (code, err))
code, out, err = run(GOOD, extra=("--json",), route=())
check("no route is needed: the device's own chat model is used",
      code == 0 and json.loads(out)["route"] == "", (code, out, err))
r = subprocess.run([sys.executable, HELPER, "q", *AB], capture_output=True, text=True,
                   timeout=30, env={**ENV, "TTT_VIA_WOOLLAMA": "1"})
check("through the router there is no guessed route: it exits 2 and says what to pass",
      r.returncode == 2 and not r.stdout and "--route" in r.stderr, (r.returncode, r.stderr))

print("== --json round-trips ==")
_, first, _ = run(GOOD, extra=("--json",))
code, second, err = run(json.loads(first)["model_raw"] if first else "", extra=("--json",))
check("re-parsing a record's raw reply gives the same record",
      code == 0 and first and json.loads(first) == json.loads(second), (first, second, err))

print("== a bad reply is refused, never repaired ==")
refused("non-JSON fails with exit 2", "I would pick A.", "not valid JSON")
refused("an empty reply is not a decision", "", "empty")
refused("prose around the JSON is not silently cut away",
        "Sure! " + json.dumps(GOOD), "not valid JSON")
refused("a JSON array is not a record", "[1, 2]", "JSON object")
refused("a choice outside the options fails", with_(choice="C"), "choice")
refused("a near-miss choice is not matched to an option", with_(choice="a"), "choice")
refused("a missing choice fails", {k: v for k, v in GOOD.items() if k != "choice"}, "choice")
refused("a missing score fails", with_(scores={"A": 8}), "missing")
refused("a score for an unknown option fails", with_(scores={"A": 8, "B": 3, "C": 1}), "unknown")
refused("missing scores fail", {k: v for k, v in GOOD.items() if k != "scores"}, "scores")
refused("a score above 10 fails", with_(scores={"A": 11, "B": 3}), "0-10")
refused("a score below 0 fails", with_(scores={"A": 8, "B": -1}), "0-10")
refused("a fractional score is not rounded", with_(scores={"A": 7.5, "B": 3}), "0-10")
refused("a score as a string is not converted", with_(scores={"A": "8", "B": 3}), "0-10")
refused("true is not the score 1", with_(scores={"A": True, "B": 3}), "0-10")
refused("an empty reason fails", with_(reason="  "), "reason")
refused("a reason over 600 characters is not truncated", with_(reason="x" * 601), "600")

code, _, err = run(with_(reason="x" * 600))
check("a reason of exactly 600 characters is allowed", code == 0, (code, err))

print("== bad options are refused before anything is asked ==")
refused("duplicate options are rejected", GOOD, "unique",
        ("--option", "A", "--option", "A"))
refused("fewer than 2 options are rejected", GOOD, "2-10", ("--option", "A"))
refused("no options are rejected", GOOD, "2-10", ())
refused("more than 10 options are rejected", GOOD, "2-10",
        tuple(x for i in range(11) for x in ("--option", f"o{i}")))
refused("an empty option is rejected", GOOD, "empty", ("--option", "A", "--option", " "))

ten = [f"o{i}" for i in range(10)]
code, _, err = run({"choice": "o0", "scores": {o: 5 for o in ten}, "reason": "tie"},
                   tuple(x for o in ten for x in ("--option", o)))
check("exactly 10 options are allowed", code == 0, (code, err))

print("== a missing reply file is a message, not a traceback ==")
r = subprocess.run([sys.executable, HELPER, "q", *AB, *ROUTE, "--response", "/nonexistent/reply"],
                   capture_output=True, text=True, timeout=30, env=ENV)
check("an unreadable --response file exits 2 and says so",
      r.returncode == 2 and "cannot read" in r.stderr and "Traceback" not in r.stderr,
      (r.returncode, r.stderr))

print("== the prompt asks for what the parser accepts ==")
# Import only here, so every case above reports on its own even if import fails.
try:
    import importlib.util
    spec = importlib.util.spec_from_file_location("decide", HELPER)
    d = importlib.util.module_from_spec(spec)
    sys.modules["decide"] = d
    spec.loader.exec_module(d)
    msgs = d.build_messages("Which db?", ["sqlite", "postgres"], ["ops cost"])
    text = "\n".join(m["content"] for m in msgs)
    check("the model is shown the question, every option and every criterion",
          all(s in text for s in ("Which db?", "sqlite", "postgres", "ops cost")), text)
    check("the model is told the keys the record needs",
          all(s in text for s in ("choice", "scores", "reason", "JSON", "600")), text)
except Exception as e:
    check("build_messages is importable and works", False, e)

def run_bytes(data, extra=("--json",), response="-"):
    r = subprocess.run([sys.executable, HELPER, "Which one?", *AB, *ROUTE, "--response", response, *extra],
                       input=data, capture_output=True, timeout=30, env=ENV)
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")


def one_line_refusal(intent, result, says):
    """Exit 2 with ONE line on stderr: exit 1 would tell a script to retry the device."""
    code, out, err = result
    check(intent, code == 2 and not out and says in err and len(err.splitlines()) == 1
          and "Traceback" not in err, (code, out[:200], err[-300:]))


print("== every bad reply exits 2 with one line, never a traceback ==")
surrogate = json.dumps(with_(reason="\ud800")).encode()
one_line_refusal("a lone surrogate in the reason is a bad reply (--json)",
                 run_bytes(surrogate), "surrogate")
one_line_refusal("a lone surrogate in the reason is a bad reply (summary)",
                 run_bytes(surrogate, extra=()), "surrogate")
one_line_refusal("non-UTF-8 bytes on --response - are a bad reply",
                 run_bytes(b"\xff"), "UTF-8")
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "reply")
    with open(path, "wb") as f:
        f.write(json.dumps(GOOD).encode().replace(b"cheaper", b"cheap\xff"))
    one_line_refusal("non-UTF-8 bytes in a --response file are refused, not replaced",
                     run_bytes(b"", response=path), "UTF-8")
one_line_refusal("200000 nested brackets are a bad reply",
                 run_bytes(b"[" * 200000), "not valid JSON")
deep = "[" * 5000 + "]" * 5000
one_line_refusal("a deeply nested choice is a bad reply, even while it is being named",
                 run_bytes(('{"choice":%s}' % deep).encode()), "tiiny-decide:")
one_line_refusal("a 5000-digit score is a bad reply",
                 run_bytes(('{"choice":"A","scores":{"A":%s,"B":3},"reason":"r"}' % ("9" * 5000)).encode()),
                 "not valid JSON")

print("== duplicate keys are refused: last-one-wins is a silent repair ==")
one_line_refusal("a second choice does not overwrite the first",
                 run_bytes(b'{"choice":"B","choice":"A","scores":{"A":8,"B":3},"reason":"r"}'),
                 "duplicate key")
one_line_refusal("a second score cannot hide an out-of-range one",
                 run_bytes(b'{"choice":"A","scores":{"A":99,"A":8,"B":3},"reason":"r"}'),
                 "duplicate key")
one_line_refusal("a duplicate key deep in an ignored field is refused too",
                 run_bytes(b'{"choice":"A","scores":{"A":8,"B":3},"reason":"r","x":[{"k":1,"k":2}]}'),
                 "duplicate key")

print("== the summary cannot drive the terminal ==")
hostile = with_(reason="\u001b[2Jwiped\u009b31m\u007f\rover")
code, out, err = run(hostile)
check("control characters in model text are replaced in the human summary",
      code == 0 and "wiped" in out and not any(c in out for c in "\x1b\x9b\x7f\r"), (code, out, err))
code, out, err = run(hostile, extra=("--json",))
check("--json keeps the model text exact",
      code == 0 and json.loads(out)["reason"] == hostile["reason"], (code, out, err))


# --- the network call, against a stand-in listener ----------------------------

def listener(status=200, body=b"", headers=()):
    """A one-reply HTTP server on an ephemeral loopback port. Returns (url, hits, server)."""
    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def reply(self):
            hits.append((self.command, self.path))
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(status)
            for k, v in headers:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)  # HTTP/1.0: closing the connection ends the body

        do_GET = do_POST = reply

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}/v1/chat/completions", hits, srv


NO_PROXY_VARS = {k: v for k, v in ENV.items() if not k.lower().endswith("_proxy")}


def ask(url, env=NO_PROXY_VARS):
    env = {**env, "TIINY_IP": url.split("/")[2], "TIINY_AUTH_KEY": "fake-key"}
    r = subprocess.run([sys.executable, HELPER, "Which one?", *AB, *ROUTE, "--json"],
                       capture_output=True, text=True, timeout=30, env=env)
    return r.returncode, r.stdout, r.stderr


def event(obj):
    return b"data: " + json.dumps(obj).encode() + b"\n\n"


def piece(text, finish=None):
    return event({"choices": [{"delta": {"content": text}, "finish_reason": finish}]})


def served(**kw):
    url, hits, srv = listener(**kw)
    try:
        return ask(url), hits
    finally:
        srv.shutdown()
        srv.server_close()


def device_error(intent, result, says):
    code, out, err = result
    check(intent, code == 1 and not out and "device error" in err and says in err
          and "Traceback" not in err, (code, out, err))


print("== the device call ==")
text = json.dumps(GOOD)
DONE = b"data: [DONE]\n\n"
(code, out, err), hits = served(body=piece(text[:10]) + piece(text[10:], "stop") + DONE)
check("a normal stream is joined into one record",
      code == 0 and json.loads(out)["model_raw"] == text and len(hits) == 1, (code, out, err))
(code, out, err), _ = served(body=piece(text, "stop"))
check("a finish_reason is enough to call the stream complete", code == 0, (code, err))
(code, out, err), _ = served(body=piece(text) + DONE)
check("[DONE] is enough to call the stream complete", code == 0, (code, err))
result, _ = served(body=piece(text[:10]))
device_error("a truncated stream is a device error, not a bad reply", result, "ended early")
result, _ = served(body=piece(text))
device_error("a truncated stream is refused even when the text so far parses", result, "ended early")
oops = event({"error": {"message": "NPU fell over"}})
result, _ = served(body=piece(text[:10]) + oops + DONE)
device_error("an error event after partial text is a device error with the device's message",
             result, "NPU fell over")
result, _ = served(body=oops)
device_error("an error event alone keeps the device's message", result, "NPU fell over")
result, _ = served(body=b'event: error\ndata: model not loaded\n\n')
device_error("a named SSE error event keeps its plain-text message", result, "model not loaded")
result, _ = served(body=piece(text[:10], "length") + DONE)
device_error("a reply cut off at the token limit is a device error", result, "--max-tokens")
result, _ = served(status=500)
device_error("HTTP 500 is a device error", result, "500")
(code, out, err), _ = served(
    body=piece('{"choice":"A","scores":{"A":8,"B":3},"reason":"\ud800"}', "stop"))
check("a literal lone surrogate streamed by the device is a bad reply",
      code == 2 and not out and "surrogate" in err and "Traceback" not in err, (code, out, err[-300:]))

target, target_hits, target_srv = listener(body=piece(text, "stop") + DONE)
result, hits = served(status=302, headers=(("Location", target.replace("127.0.0.1", "localhost")),))
device_error("a redirect is refused", result, "302")
check("the redirect target never sees the request or its Authorization header",
      len(hits) == 1 and not target_hits, (hits, target_hits))
target_srv.shutdown()
target_srv.server_close()

proxy, proxy_hits, proxy_srv = listener(status=502)
url, hits, srv = listener(body=piece(text, "stop") + DONE)
code, out, err = ask(url, {**NO_PROXY_VARS, "http_proxy": proxy.split("/v1")[0]})
check("http_proxy is ignored, so the question does not leave the machine",
      code == 0 and len(hits) == 1 and not proxy_hits, (code, err, hits, proxy_hits))
for s in (proxy_srv, srv):
    s.shutdown()
    s.server_close()

print(f"\n{passed + failed} cases: {passed} passed, {failed} failed, 0 skipped")
sys.exit(1 if failed else 0)
