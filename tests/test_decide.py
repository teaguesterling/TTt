#!/usr/bin/env python3
"""`tiiny-decide.py` — a script acts on the decision record, so a bad reply must
fail loudly instead of being repaired into a plausible one.

    python3 tests/test_decide.py

Stdlib only, no device: every case goes through `--response`, which feeds the
model reply in directly. Nothing here is skippable.
"""
import json
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HELPER = os.path.join(REPO, "bin", "tiiny-decide.py")
AB = ("--option", "A", "--option", "B")
GOOD = {"choice": "A", "scores": {"A": 8, "B": 3}, "reason": "A is cheaper."}

ROUTE = ("--route", "device-fast/default")
# A ROUTE left in the caller's shell must not decide what these cases see.
ENV = {k: v for k, v in os.environ.items() if k != "ROUTE"}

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
code, out, err = run(GOOD, route=())
check("with no --route and no $ROUTE it exits 2 and says what to pass, not a guessed route",
      code == 2 and not out
      and "pass --route <name> (bin/ttt sets it once ttt decide is wired after Jan 9)" in err,
      (code, out, err))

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

print(f"\n{passed + failed} cases: {passed} passed, {failed} failed, 0 skipped")
sys.exit(1 if failed else 0)
