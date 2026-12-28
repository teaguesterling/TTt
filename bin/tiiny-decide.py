#!/usr/bin/env python3
"""tiiny-decide.py — the device picks one option and says why, as a checked record.

    ttt decide "<question>" --option A --option B
               [--criteria "<c>" …] [--smart] [--json] [--response FILE|-]

It asks the device's resident chat model. --route (or $ROUTE) names another
model. With TTT_VIA_WOOLLAMA=1 it goes through the router, which needs a route.

The reply is validated. One form is read as it was shown: an option that the
model copied with its JSON quotes is that option. Nothing else is repaired: a
script can act on the record, so a choice that is not one of the options, or a
missing score, is an error.

Exit: 0 valid record, 1 device error, 2 bad arguments or bad reply.

--response parses the given reply instead, with no device at all.
"""
import argparse
import dataclasses
import json
import os
import re
import reprlib
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import tiinylib  # noqa: E402
from tiinylib import printable  # noqa: E402

REASON_MAX = 600


class DecisionError(ValueError):
    """The options or the model's reply do not make a valid decision."""


class DeviceError(RuntimeError):
    """No complete reply came back."""


@dataclasses.dataclass
class DecisionRecord:
    question: str
    options: list
    criteria: list
    choice: str
    scores: dict
    reason: str
    route: str
    model_raw: str


def check_options(options):
    if not 2 <= len(options) <= 10:
        raise DecisionError(f"need 2-10 options, got {len(options)}")
    if any(not o.strip() for o in options):
        raise DecisionError("an option is empty")
    if len(set(options)) != len(options):
        raise DecisionError(f"options must be unique: {options!r}")


def build_messages(question, options, criteria=()):
    system = (
        "You make one decision. Pick exactly one of the options and score every option. "
        "Reply with ONE JSON object and nothing else, with these keys:\n"
        '  "choice": the chosen option, copied exactly\n'
        '  "scores": an object mapping EVERY option, copied exactly, to an integer from 0 to 10\n'
        f'  "reason": why you chose it, in at most {REASON_MAX} characters'
    )
    user = f"QUESTION:\n{question}\n\nOPTIONS (JSON strings):\n"
    user += "\n".join(json.dumps(o, ensure_ascii=False) for o in options)
    if criteria:
        user += "\n\nCRITERIA:\n" + "\n".join(f"- {c}" for c in criteria)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def unique_keys(pairs):
    # json.loads keeps the last of two equal keys, which would repair the reply silently.
    d = {}
    for key, value in pairs:
        if key in d:
            raise DecisionError(f"the reply has a duplicate key {reprlib.repr(key)}")
        d[key] = value
    return d


def as_option(value, options):
    """The options go to the model as JSON strings, and a model can copy one with
    its quotes. A value that is the JSON form of exactly one option is that
    option. This reads what was shown; it does not guess."""
    if not isinstance(value, str) or value in options:
        return value
    hits = [o for o in options if value in (json.dumps(o, ensure_ascii=False), json.dumps(o))]
    return hits[0] if len(hits) == 1 else value


def parse_response(text, options, question="", criteria=(), route=""):
    check_options(options)
    body = text.strip()
    if not body:
        raise DecisionError("the reply is empty")
    fenced = re.fullmatch(r"```[\w-]*\s*\n(.*?)\n?```", body, re.DOTALL)
    if fenced:
        body = fenced.group(1)
    try:
        d = json.loads(body, object_pairs_hook=unique_keys)
    except DecisionError:
        raise
    except (ValueError, RecursionError) as e:  # bad syntax, a huge integer, deep nesting
        raise DecisionError(f"the reply is not valid JSON ({e}): {text[:200]!r}") from None
    if not isinstance(d, dict):
        raise DecisionError(f"the reply is not a JSON object: {text[:200]!r}")

    choice = as_option(d.get("choice"), options)
    if choice not in options:
        # reprlib, not repr: it bounds the depth and length of whatever the model sent.
        raise DecisionError(f"choice {reprlib.repr(choice)} is not one of the options {options!r}")
    scores = d.get("scores")
    if not isinstance(scores, dict):
        raise DecisionError(
            f"scores must be an object of option -> score, got {reprlib.repr(scores)}")
    named = {}
    for key, score in scores.items():
        option = as_option(key, options)
        if option in named:
            raise DecisionError(f"scores name the option {option!r} twice")
        named[option] = score
    scores = named
    missing = [o for o in options if o not in scores]
    if missing:
        raise DecisionError(f"scores are missing for {missing!r}")
    unknown = [k for k in scores if k not in options]
    if unknown:
        raise DecisionError(f"scores name unknown options {reprlib.repr(unknown)}")
    for option, score in scores.items():
        # type(), not isinstance(): True is an int, and it is not a score.
        if type(score) is not int or not 0 <= score <= 10:
            raise DecisionError(
                f"score for {option!r} must be an integer 0-10, got {reprlib.repr(score)}")
    reason = d.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise DecisionError("reason is missing or empty")
    if len(reason) > REASON_MAX:
        raise DecisionError(f"reason is {len(reason)} characters; the limit is {REASON_MAX}")
    try:
        (text + reason).encode("utf-8")  # both are printed; a lone surrogate cannot be
    except UnicodeEncodeError:
        raise DecisionError("the reply holds a lone surrogate, which is not valid text") from None

    return DecisionRecord(question, list(options), list(criteria), choice,
                          {o: scores[o] for o in options}, reason, route, text)


def ask_device(messages, route, max_tokens, smart=False):
    """-> (reply text, the model or route that answered)."""
    # Same clamp as `ttt judge`: prompt plus completion must fit the 32K context.
    prompt_tokens = sum(len(m["content"]) for m in messages) // 4
    max_tokens = tiinylib.fit_tokens(max_tokens, 1024, prompt_tokens * 4)
    via_router = os.environ.get("TTT_VIA_WOOLLAMA") == "1"
    try:
        device = tiinylib.router() if via_router else tiinylib.resolve()
        model = route or device.require_chat_model("smart" if smart and not via_router else None)
        tiinylib.note(f"deciding on {model}…")
        if tiinylib.tools_on() and not via_router:
            text, finish = tiinylib.tools_answer(messages, max_tokens, None if smart else False), "stop"
        else:
            text, finish = device.stream(messages, model, max_tokens,
                                         think=None if via_router or smart else False)
    except tiinylib.DeviceError as e:
        raise DeviceError(str(e)) from None
    if finish == "length":
        raise DeviceError("the reply stops at the limit of %d tokens, so it is not a whole record. "
                          "Give more with --max-tokens, or ask a shorter question" % max_tokens)
    if not text:
        raise DeviceError("the device sent no text; retry")
    return text, model


def summary(r):
    width = max(len(o) for o in r.options)
    lines = [f"choice: {printable(r.choice)}", ""]
    lines += [f"  {printable(o):<{width}}  {r.scores[o]:>2}/10"
              for o in sorted(r.options, key=lambda o: -r.scores[o])]
    return "\n".join(lines + ["", f"reason: {printable(r.reason)}"])


def with_template(value, question):
    """The question as the -T template shapes it. A name is looked up by tiiny-names.py."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "tiiny_names", os.path.join(os.path.dirname(os.path.abspath(__file__)), "tiiny-names.py"))
    names = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(names)
    try:
        os.environ["TTT_TEMPLATE_FILE"] = names.find("templates", value)
    except names.NotFound as e:
        raise DecisionError(str(e)) from None
    return tiinylib.fill_template(question)


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="ttt decide", description="Ask the device to pick one option, with scores and a reason.",
        epilog="exit codes: 0 valid record, 1 device error, 2 bad arguments or bad reply")
    ap.add_argument("question")
    ap.add_argument("--option", action="append", default=[], help="repeat; 2-10, unique")
    ap.add_argument("--criteria", action="append", default=[], help="repeat; optional")
    ap.add_argument("--route", help="model or route to ask; default the resident chat model")
    ap.add_argument("--think", "--smart", dest="smart", action="store_const", const=True,
                    help="let the model reason, with a longer reply (--smart is the older name)")
    ap.add_argument("--no-think", dest="smart", action="store_const", const=False,
                    help="no reasoning, also when the setting chat.think is on")
    ap.add_argument("--fast", action="store_true",
                    help="the fast model and no reasoning, also over the settings model and chat.think")
    ap.add_argument("--json", action="store_true", help="print the record as JSON")
    ap.add_argument("--response", metavar="FILE|-", help="parse this reply; do not call the device")
    ap.add_argument("--model", metavar="ID",
                    help="ask this chat model: an id, an alias or a role (not with --route)")
    ap.add_argument("-T", "--template", metavar="NAME|FILE",
                    help="put the question where the template says {{input}}")
    a = ap.parse_args(argv)
    four = [w for w in (sys.argv[1:] if argv is None else argv)
            if w in ("--fast", "--think", "--smart", "--no-think")]
    a.fast = bool(four) and four[-1] == "--fast"  # the last of the four wins
    if a.fast:
        a.smart = False
    if a.smart is None:  # no flag: the setting chat.think
        a.smart = os.environ.get("TTT_CHAT_THINK") == "1"

    route = a.route or os.environ.get("ROUTE") or ""
    max_tokens = 16384 if a.smart else 2048
    try:
        if os.environ.get("TTT_VIA_WOOLLAMA") == "1" and not (route or a.response):
            raise DecisionError("TTT_VIA_WOOLLAMA=1: pass --route <name>")
        if a.model and a.route:
            raise DecisionError("give --route or --model, not both")
        if a.model:
            os.environ["TTT_CHAT_MODEL"], os.environ["TTT_MODEL_FLAG"] = a.model, "1"
        elif (os.environ.get("TTT_DEFAULT_MODEL") and not os.environ.get("TTT_CHAT_MODEL")
              and not a.smart and not a.fast and os.environ.get("TTT_VIA_WOOLLAMA") != "1"):
            # The model setting: below --model, the agent's model:, --smart and --fast.
            os.environ["TTT_CHAT_MODEL"] = os.environ["TTT_DEFAULT_MODEL"]
            os.environ["TTT_MODEL_SOURCE"] = os.environ.get("TTT_DEFAULT_MODEL_SOURCE", "")
        if not a.question.strip():
            raise DecisionError("the question is empty")
        check_options(a.option)  # before the device call, not after it
        os.environ.pop("TTT_TEMPLATE_FILE", None)
        asked = with_template(a.template, a.question) if a.template else a.question
        if a.response:
            try:
                if a.response == "-":
                    # Strict: some locales would smuggle bad bytes through as surrogates.
                    sys.stdin.reconfigure(encoding="utf-8", errors="strict")
                    reply = sys.stdin.read()
                else:
                    with open(a.response, encoding="utf-8") as f:
                        reply = f.read()
            except OSError as e:
                raise DecisionError(f"cannot read --response file: {e}") from None
            except UnicodeDecodeError as e:
                raise DecisionError(f"the --response reply is not valid UTF-8: {e}") from None
        else:
            reply, route = ask_device(build_messages(asked, a.option, a.criteria),
                                      route, max_tokens, a.smart)
        record = parse_response(reply, a.option, a.question, a.criteria, route)
    except DecisionError as e:
        print(f"tiiny-decide: {e}", file=sys.stderr)
        return 2
    except DeviceError as e:
        print(f"tiiny-decide: device error: {e}", file=sys.stderr)
        return 1
    print(json.dumps(dataclasses.asdict(record), indent=2, ensure_ascii=False)
          if a.json else summary(record))
    return 0


if __name__ == "__main__":
    sys.exit(main())
