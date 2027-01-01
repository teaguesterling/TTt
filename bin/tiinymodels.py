"""Find models: the matcher for `mod list`, `load`, `unload` and `fits`, and the filters.

Library only. Every function takes the models as a plain list of dicts, so a test
needs no device. A model dict has these keys (missing ones count as empty):

    id, name, roles (list), loaded, installed, repo (bool), source, size (text)

The pattern rule (canonical rules 6.1): a pattern with `*`, `?` or `[` is a glob;
any other pattern is a case-insensitive substring. It is matched against the full
id and the part after the last `/`. A pattern is never a regex.

This is a new file, not more lines in tiinylib.py: that file is 1800 lines and
another change edits it.
"""
import fnmatch
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tiinylib as lib  # noqa: E402

MAX_PATTERN = 256  # longest pattern accepted: fnmatch.translate is quadratic on a long `[a-` run
SCOPES = ("loaded", "installed", "repo", "missing", "all")

# The role each verb uses, as bin/ttt sets it: TTT_CHAT_ROLE (code, review: coder;
# judge, decide and the chat verbs: fast) and the --model-list cases (the verb
# is the role). A verb that is not here uses no model.
VERB_ROLES = {
    "ask": "fast", "prompt": "fast", "dialog": "fast", "options": "fast", "chat": "fast",
    "duckeye": "fast", "rerank": "rerank", "judge": "fast", "decide": "fast",
    "code": "coder", "review": "coder", "say": "tts", "image": "image", "embed": "embed",
    "ocr": "ocr", "asr": "asr", "music": "music", "classify": "classify",
}
NO_MODEL_VERBS = ("status", "top", "models", "load", "unload", "fits", "disk", "usage", "apps",
                  "config", "changes", "state", "list", "ls")


class UsageError(Exception):
    exit_code = 2


class Resolved:
    exit_code = 0

    def __init__(self, id, how=""):
        self.id, self.how = id, how

    def __repr__(self):
        return "Resolved(%r, %r)" % (self.id, self.how)


class Ambiguous:
    exit_code = 2

    def __init__(self, pattern, matches):
        self.pattern, self.matches = pattern, matches
        self.message = ("%s matches more than one model; use the full id:\n  %s"
                        % (display(pattern), "\n  ".join(display(m) for m in matches)))

    def __repr__(self):
        return "Ambiguous(%r, %r)" % (self.pattern, self.matches)


class NotFound:
    exit_code = 1

    def __init__(self, pattern, why=""):
        self.pattern = pattern
        self.message = why or "no model matches '%s'" % display(pattern)
        self.hint = "to see the models: ttt mod list --all; verbs: load, unload, fits"

    def __repr__(self):
        return "NotFound(%r)" % (self.pattern,)


# --- text for display ---------------------------------------------------------

_ESCAPES = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]"          # CSI
                      r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?"  # OSC
                      r"|\x1b[@-Z\\-_]")                    # other two-byte escapes
_BIDI = re.compile("[\u061c\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def display(text):
    """Text for a screen or a file: no escape sequence, control character or bidi mark."""
    text = _BIDI.sub("", _ESCAPES.sub("", str(text if text is not None else "")))
    return re.sub(r"\s+", " ", lib.printable(text)).strip()


# --- the matcher --------------------------------------------------------------

def _names(model):
    mid = model.get("id", "")
    if not isinstance(mid, str):
        raise UsageError("a model id must be text, not %s" % type(mid).__name__)
    return mid, mid.rsplit("/", 1)[-1]


def _text(value, what="pattern"):
    """`value` if it is text, else the library's usage error."""
    if not isinstance(value, str):
        raise UsageError("the %s must be text, not %s" % (what, type(value).__name__))
    return value


def _pattern(value):
    """A pattern that is text and not longer than MAX_PATTERN."""
    if len(_text(value)) > MAX_PATTERN:
        raise UsageError("the pattern is longer than %d characters" % MAX_PATTERN)
    return value


def match_models(pattern, models):
    """Every model whose id, or whose part after the last `/`, matches. List order."""
    pat = _pattern(pattern).lower()
    glob = any(c in pattern for c in "*?[")
    out = []
    for m in models:
        names = [n.lower() for n in _names(m)]
        if (any(fnmatch.fnmatchcase(n, pat) for n in names) if glob
                else any(pat in n for n in names)):
            out.append(m)
    return out


def _role_name(name):
    return lib.SAME_AS.get(name, name)


def _from_role(role, models):
    """The model a role means among `models`: a loaded one for fast and default, then
    the first installed one in the order of preference. "" when there is none."""
    have = [m for m in models if m.get("installed") or m.get("loaded")]
    ids = [m["id"] for m in have]
    if role in ("fast", "default"):
        loaded = [m["id"] for m in have if m.get("loaded")]
        pool = lib.SMALL if role == "fast" else ()
        pick = next((i for i in loaded if i in pool), "") or next((i for i in loaded if i in lib.DEFAULTS), "")
        if pick:
            return pick
    return next((i for i in lib.ROLES[role] if i in ids), "")


def resolve_one(pattern, models):
    """For load, unload and fits. Order, as on main: a user alias; a role; then the matcher.

    One match: Resolved. Several: Ambiguous (the caller exits 2). None: NotFound (exit 1).
    Two cases keep main's behaviour: an exact short name wins over a longer substring match;
    a full id (a name with `/` and no glob character) is exact and never another model: it
    passes through, so the command gives the real "not installed" answer.
    """
    _pattern(pattern)
    alias = lib.user_alias(pattern) if pattern else ""
    if alias:
        return Resolved(alias, "alias")
    if pattern and lib.is_role(pattern):
        model = _from_role(_role_name(pattern), models)
        if model:
            return Resolved(model, "role %s" % pattern)
        return NotFound(pattern, "no %s model is installed" % pattern)
    if not pattern:
        return NotFound(pattern, "no model name given")
    if "/" in pattern and not any(c in pattern for c in "*?["):
        # A full id is exact, as on main: it is never another model. Not installed is the
        # caller's answer (require-installed), not a substring match on a longer id.
        return Resolved(pattern, "id")
    exact = [m for m in models if pattern in _names(m)]
    if len(exact) == 1:
        return Resolved(exact[0]["id"], "exact")
    found = exact or match_models(pattern, models)
    if len(found) == 1:
        return Resolved(found[0]["id"], "match")
    if found:
        return Ambiguous(pattern, [m["id"] for m in found])
    return NotFound(pattern)


# --- filters ------------------------------------------------------------------

def with_roles(models):
    """A copy where each model without a `roles` list gets the roles that name it."""
    out = []
    for m in models:
        m = dict(m)
        if not m.get("roles"):
            m["roles"] = [r for r in lib.LISTED_ROLES if m.get("id") in lib.ROLES[r]]
        out.append(m)
    return out


def by_role(role, models):
    """The models that fill `role`, in order of preference (the list of `mod roles R`)."""
    role = _role_name(role)
    if role not in lib.ROLES:
        raise UsageError("no role named '%s'; the roles are: %s" % (display(role), " ".join(lib.LISTED_ROLES)))
    alias = lib.user_alias(role)
    order = ([alias] if alias else []) + list(lib.ROLES[role])
    byid = {m["id"]: m for m in models}
    return [byid[i] for i in dict.fromkeys(order) if i in byid]


def for_verb(verb, models):
    """The models the role of `verb` would pick. A verb that uses no model is a usage error."""
    role = VERB_ROLES.get(verb)
    if not role:
        why = "uses no model" if verb in NO_MODEL_VERBS else "is not a verb that uses a model"
        raise UsageError("ttt %s %s; --for takes: %s" % (display(verb), why, " ".join(sorted(VERB_ROLES))))
    return by_role(role, models)


def search(text, models):
    """The models where `text` occurs, ignoring case, in the id, name, roles, source or size."""
    needle = _text(text, "search text").lower()
    return [m for m in models
            if needle in " \n".join([_names(m)[0], m.get("name") or "", " ".join(m.get("roles") or []),
                                     m.get("source") or "", m.get("size") or ""]).lower()]


def in_scope(models, scope=None):
    """loaded (the default), installed, repo, missing (repo minus installed), all."""
    scope = scope or "loaded"
    if scope not in SCOPES:
        raise UsageError("no scope '%s'; the scopes are: %s" % (display(scope), " ".join(SCOPES)))
    keep = {
        "loaded": lambda m: m.get("loaded"),
        "installed": lambda m: m.get("installed") or m.get("loaded"),
        "repo": lambda m: m.get("repo"),
        "missing": lambda m: m.get("repo") and not (m.get("installed") or m.get("loaded")),
        "all": lambda m: True,
    }[scope]
    return [m for m in models if keep(m)]


# --- output -------------------------------------------------------------------

def state(model):
    return "loaded" if model.get("loaded") else "installed" if model.get("installed") else "repo"


def _row(m):
    return [display(m.get("id")), state(m), display(",".join(m.get("roles") or [])),
            display(m.get("size")), display(m.get("source"))]


def format_long(models, tty):
    """On a terminal: aligned columns with a header. In a pipe: id, state, roles, size, source,
    tab-separated, no header."""
    rows = [_row(m) for m in models]
    if not rows:
        return ""
    if not tty:
        return "\n".join("\t".join(r) for r in rows)
    rows.insert(0, ["ID", "STATE", "ROLES", "SIZE", "SOURCE"])
    widths = [max(len(r[i]) for r in rows) for i in range(5)]
    return "\n".join("  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip() for r in rows)


def ids_only(models):
    return "\n".join(display(m.get("id")) for m in models)


def to_json(models):
    out = []
    for m in models:
        d = {k: (display(v) if isinstance(v, str) else [display(x) for x in v] if isinstance(v, list) else v)
             for k, v in m.items()}
        d["state"] = state(m)
        out.append(d)
    return json.dumps(out, indent=2, ensure_ascii=False)
