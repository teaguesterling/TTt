#!/usr/bin/env python3
"""tiiny-decide.py — the device picks one option and says why, as a checked record.

    tiiny-decide.py "<question>" --option A --option B --route <name>
                    [--criteria "<c>" …] [--smart] [--json] [--response FILE|-]

The route comes from --route, else $ROUTE. There is no built-in default.

The reply is validated, never repaired: a script can act on the record, so a
choice that is not one of the options, or a missing score, is an error.

Exit: 0 valid record, 1 device error, 2 bad arguments or bad reply.

Needs a local woollama router on 127.0.0.1:47600, like `ttt judge`.
--response skips it and parses the given reply instead.
"""
import argparse
import dataclasses
import json
import os
import re
import reprlib
import sys
import urllib.request

URL = "http://127.0.0.1:47600/v1/chat/completions"
REASON_MAX = 600


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # urllib then raises HTTPError for the 3xx


# No proxy and no redirect: the question and the header go to URL and nowhere else.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)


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


def printable(text):
    """Replace control characters, so model or device text cannot drive the terminal."""
    return re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", text)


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

    choice = d.get("choice")
    if choice not in options:
        # reprlib, not repr: it bounds the depth and length of whatever the model sent.
        raise DecisionError(f"choice {reprlib.repr(choice)} is not one of the options {options!r}")
    scores = d.get("scores")
    if not isinstance(scores, dict):
        raise DecisionError(
            f"scores must be an object of option -> score, got {reprlib.repr(scores)}")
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


def ask_device(messages, route, max_tokens):
    # Same clamp as `ttt judge`: prompt plus completion must fit the 32K context.
    prompt_tokens = sum(len(m["content"]) for m in messages) // 4
    body = {"model": route, "messages": messages,
            "max_tokens": max(1024, min(max_tokens, 31000 - prompt_tokens)),
            "stream": True}  # stream: beat the device's 120s idle timeout
    req = urllib.request.Request(
        URL, method="POST", data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer local", "Content-Type": "application/json"})
    parts, finish, done, error, event = [], None, False, None, ""
    try:
        with OPENER.open(req, timeout=600) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    event = ""  # a blank line ends an SSE event
                if line.startswith("event:"):
                    event = line[6:].strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    done = True
                    break
                try:
                    payload = json.loads(data)
                except (ValueError, RecursionError):
                    payload = None
                reported = payload.get("error") if isinstance(payload, dict) else None
                if reported or event == "error":
                    if isinstance(reported, dict):
                        reported = reported.get("message") or reported
                    error = str(reported or data)
                    break
                try:
                    chunk = payload["choices"][0]
                except Exception:
                    continue
                piece = (chunk.get("delta") or {}).get("content")
                if piece:
                    parts.append(piece)
                finish = chunk.get("finish_reason") or finish
    except Exception as e:
        raise DeviceError(f"{type(e).__name__}: {e}; retry "
                          "(first call after a model swap can 500)") from None
    if error is not None:
        raise DeviceError(f"the device reported: {printable(error)}")
    if finish == "length":
        raise DeviceError("the reply was cut off at the token limit; try --smart "
                          "(a larger limit) or a shorter question")
    if not (finish or done):
        raise DeviceError("the stream ended early (no finish_reason, no [DONE]); retry")
    if not parts:
        raise DeviceError("the device sent no text; retry")
    return "".join(parts)


def summary(r):
    width = max(len(o) for o in r.options)
    lines = [f"choice: {printable(r.choice)}", ""]
    lines += [f"  {printable(o):<{width}}  {r.scores[o]:>2}/10"
              for o in sorted(r.options, key=lambda o: -r.scores[o])]
    return "\n".join(lines + ["", f"reason: {printable(r.reason)}"])


def main(argv=None):
    ap = argparse.ArgumentParser(description="Ask the device to pick one option, with scores and a reason.")
    ap.add_argument("question")
    ap.add_argument("--option", action="append", default=[], help="repeat; 2-10, unique")
    ap.add_argument("--criteria", action="append", default=[], help="repeat; optional")
    ap.add_argument("--route", help="model route to ask; default $ROUTE")
    ap.add_argument("--smart", action="store_true",
                    help="allow a longer reply, for a thinking route")
    ap.add_argument("--json", action="store_true", help="print the record as JSON")
    ap.add_argument("--response", metavar="FILE|-", help="parse this reply; do not call the device")
    a = ap.parse_args(argv)

    # No default route here: bin/ttt owns the route names.
    route = a.route or os.environ.get("ROUTE")
    max_tokens = 16384 if a.smart else 2048
    try:
        if not route:
            raise DecisionError(
                "pass --route <name> (bin/ttt sets it once ttt decide is wired after Jan 9)")
        if not a.question.strip():
            raise DecisionError("the question is empty")
        check_options(a.option)  # before the device call, not after it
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
            print(f"deciding on {route}…", file=sys.stderr)
            reply = ask_device(build_messages(a.question, a.option, a.criteria), route, max_tokens)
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
