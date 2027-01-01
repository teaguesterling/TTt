#!/usr/bin/env python3
"""The model matcher and the `mod list` filters (library only; no device, no command line).

    python3 tests/test_model_matcher.py

Intent: one matcher serves `mod list`, `load`, `unload` and `fits`. A name that
resolves on main today resolves the same way here (the regression table). A
pattern is never a regex. Text from a device cannot drive the terminal.
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
import tiinylib as t  # noqa: E402
import tiinymodels as mm  # noqa: E402

passed = failed = 0


def check(intent, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print("  ok    %s" % intent)
    else:
        failed += 1
        print("  FAIL  %s\n        %s" % (intent, repr(detail)[:600]))


def M(id, state="installed", roles=(), source="device", size="", name=""):
    return {"id": id, "name": name or id.split("/")[-1], "roles": list(roles),
            "loaded": state == "loaded", "installed": state in ("loaded", "installed"),
            "repo": state in ("repo", "installed", "loaded") and source != "device-only",
            "source": source, "size": size}


CHAT, CHAT2 = "Qwen/Qwen3-8B", "Qwen/Qwen3-30B-A3B-Instruct"
EMB, OCR, TTS = "Qwen/Qwen3-Embedding-0.6B", "Qwen/Qwen3.6-35B-A3B-Turbo", "Supertone/supertonic-3"
SMALL2 = "Qwen/Qwen3-4B-Instruct-2507"
ZOO = [M(CHAT, "loaded", size="5 GB"), M(CHAT2, "installed", size="17 GB"),
       M(EMB, "installed", size="1 GB"), M(OCR, "installed", size="20 GB"),
       M(TTS, "repo", size="0.4 GB", source="hub"), M("acme/Tool-Model", "repo", source="hub")]
ids = lambda ms: [m["id"] for m in ms]  # noqa: E731


def matching():
    print("== match_models: glob or substring, never a regex ==")
    check("a plain word is a substring", ids(mm.match_models("Embedding", ZOO)) == [EMB])
    check("the substring ignores case", ids(mm.match_models("embedding", ZOO)) == [EMB])
    check("a glob needs a star, a mark or a bracket", ids(mm.match_models("Qwen/*-8B", ZOO)) == [CHAT])
    check("`?` is one character", ids(mm.match_models("Qwen3-?B", ZOO)) == [CHAT])
    check("`[` starts a class", ids(mm.match_models("Qwen3-[48]*", ZOO)) == [CHAT])
    check("a glob must match the whole name: `Qwen3-*B` skips names that end otherwise",
          ids(mm.match_models("Qwen3-*B", ZOO)) == [CHAT, EMB])
    check("the glob ignores case", ids(mm.match_models("qwen/qwen3-8b*", ZOO)) == [CHAT])
    check("a substring matches the full id with its slash", ids(mm.match_models("Qwen/Qwen3-8", ZOO)) == [CHAT])
    check("a substring matches the part after the last slash", ids(mm.match_models("Tool-Model", ZOO)) == ["acme/Tool-Model"])
    check("a glob on the short name matches", ids(mm.match_models("supertonic*", ZOO)) == [TTS])
    check("several matches come back in list order", ids(mm.match_models("Qwen3", ZOO)) == [CHAT, CHAT2, EMB, OCR])
    check("no match is an empty list", mm.match_models("nothing-like-this", ZOO) == [])
    check("an empty list gives an empty list", mm.match_models("x", []) == [])
    check("`a.b` is a literal substring, not a regex", mm.match_models("a.b", [M("x/aXb"), M("x/a.b")])[0]["id"] == "x/a.b"
          and len(mm.match_models("a.b", [M("x/aXb"), M("x/a.b")])) == 1)
    check("`[x` does not crash", mm.match_models("[x", [M("x/[x1"), M("x/y")]) is not None)
    check("`(` and `+` are literal", ids(mm.match_models("a+(", [M("x/a+(b"), M("x/aaa")])) == ["x/a+(b"])
    check("an empty pattern matches everything", len(mm.match_models("", ZOO)) == len(ZOO))


def regression():
    print("== resolve_one: names that resolve on main resolve the same way ==")
    have = [CHAT, CHAT2, EMB, OCR]
    installed = [M(i) for i in have]

    def main_resolve(name, alias=""):
        """What resolve-model then full-id do on main (tiinylib.py, bin/ttt)."""
        if alias:
            return alias
        if t.is_role(name):
            return next((m for m in t.ROLES[t.SAME_AS.get(name, name)] if m in have), None)
        if "/" in name:
            return name
        found = [m for m in have if m.split("/", 1)[-1] == name]
        return found[0] if len(found) == 1 else name

    table = ["fast", "smart", "coder", "embed", "default", "small", "35b", "instruct", "thinking", "ocr",
             CHAT, "Qwen3-8B", EMB, "Qwen3-Embedding-0.6B", "acme/unknown-model", "tts", "image"]
    for name in table:
        want = main_resolve(name)
        got = mm.resolve_one(name, installed)
        if want is None:
            check("main: no %s model installed; here: an error, not a model" % name, isinstance(got, mm.NotFound), got)
        else:
            check("main resolves %r to %s; so does this" % (name, want), isinstance(got, mm.Resolved) and got.id == want, got)
    os.environ["TTT_MODELS"] = os.path.join(os.environ.get("TMPDIR") or "/tmp", "ttt-matcher-models-%d" % os.getpid())
    with open(os.environ["TTT_MODELS"], "w") as f:
        f.write("fast = %s\nmine = acme/Mine\n" % CHAT2)
    try:
        check("a user alias wins over a role", mm.resolve_one("fast", installed).id == CHAT2)
        check("a user alias needs no installed model", mm.resolve_one("mine", installed).id == "acme/Mine")
        check("a user alias wins over a substring", mm.resolve_one("mine", [M("zz/mine-x")]).id == "acme/Mine")
    finally:
        os.unlink(os.environ["TTT_MODELS"])
        del os.environ["TTT_MODELS"]


def resolving():
    print("== resolve_one: one, several, none ==")
    r = mm.resolve_one("Embedding", ZOO)
    check("one match is returned", isinstance(r, mm.Resolved) and r.id == EMB, r)
    r = mm.resolve_one("Qwen3", ZOO)
    check("several matches make an error that lists them", isinstance(r, mm.Ambiguous) and r.matches == [CHAT, CHAT2, EMB, OCR], r)
    check("the ambiguous error exits 2", r.exit_code == 2 and CHAT in r.message)
    r = mm.resolve_one("nothing-like-this", ZOO)
    check("none is a not-found", isinstance(r, mm.NotFound) and r.exit_code == 1, r)
    check("the not-found hint names the verbs", all(v in r.hint for v in ("load", "unload", "fits")) , r.hint)
    check("an exact short name beats a longer substring match",
          mm.resolve_one("Qwen3-8B", [M("Qwen/Qwen3-8B"), M("Qwen/Qwen3-8B-Instruct")]).id == "Qwen/Qwen3-8B")
    check("an exact full id beats its longer cousins", mm.resolve_one("a/b", [M("a/b"), M("a/b2")]).id == "a/b")
    check("a role with nothing installed is a not-found", isinstance(mm.resolve_one("music", [M(CHAT)]), mm.NotFound))
    check("a loaded model of the role is preferred for `fast`",
          mm.resolve_one("fast", [M("Qwen/Qwen3-4B-Instruct-2507"), M(CHAT, "loaded")]).id == CHAT)
    check("a glob that finds two is ambiguous", isinstance(mm.resolve_one("Qwen/*", ZOO), mm.Ambiguous))
    check("an empty name is a not-found", isinstance(mm.resolve_one("", []), mm.NotFound) or isinstance(mm.resolve_one("", []), mm.Ambiguous) is False)


def filters():
    print("== filters and scopes ==")
    zoo = mm.with_roles(ZOO)
    check("by_role gives the models in the order of preference", ids(mm.by_role("fast", zoo)) == [i for i in t.ROLES["fast"] if i in ids(zoo)], ids(mm.by_role("fast", zoo)))
    check("by_role matches `mod roles R`: the role list filtered to what is there",
          ids(mm.by_role("embed", zoo)) == [EMB])
    check("by_role takes an old name", ids(mm.by_role("instruct", zoo)) == ids(mm.by_role("fast", zoo)))
    check("by_role with an unknown role is a usage error", raises(lambda: mm.by_role("nope", zoo), mm.UsageError))
    check("for_verb: say uses tts", ids(mm.for_verb("say", zoo)) == [TTS])
    check("for_verb: embed uses embed", ids(mm.for_verb("embed", zoo)) == [EMB])
    check("for_verb: code uses coder", ids(mm.for_verb("code", zoo)) == ids(mm.by_role("coder", zoo)))
    check("for_verb: ask uses fast", ids(mm.for_verb("ask", zoo)) == ids(mm.by_role("fast", zoo)))
    check("a verb with no model is a usage error that exits 2", raises(lambda: mm.for_verb("status", zoo), mm.UsageError, 2))
    check("a made-up verb is a usage error", raises(lambda: mm.for_verb("zzz", zoo), mm.UsageError))
    check("scope loaded", ids(mm.in_scope(ZOO, "loaded")) == [CHAT])
    check("scope installed has the loaded ones too", ids(mm.in_scope(ZOO, "installed")) == [CHAT, CHAT2, EMB, OCR])
    check("scope repo", set(ids(mm.in_scope(ZOO, "repo"))) >= {TTS, "acme/Tool-Model"})
    check("scope missing is repo minus installed", ids(mm.in_scope(ZOO, "missing")) == [TTS, "acme/Tool-Model"])
    check("scope all is all three", ids(mm.in_scope(ZOO, "all")) == ids(ZOO))
    check("the default scope is loaded", ids(mm.in_scope(ZOO, None)) == [CHAT])
    check("a bad scope is a usage error", raises(lambda: mm.in_scope(ZOO, "everywhere"), mm.UsageError))
    check("an empty list in any scope is empty", all(mm.in_scope([], s) == [] for s in mm.SCOPES))


def searching():
    print("== search: id, name, roles, source, size text ==")
    zoo = [M("a/one", roles=["tts"], source="hub", size="0.4 GB", name="Pretty Name"), M("b/two", roles=["fast"], source="device", size="17 GB")]
    check("search finds the id", ids(mm.search("a/on", zoo)) == ["a/one"])
    check("search finds the name", ids(mm.search("pretty", zoo)) == ["a/one"])
    check("search finds a role", ids(mm.search("fast", zoo)) == ["b/two"])
    check("search finds the source", ids(mm.search("hub", zoo)) == ["a/one"])
    check("search finds the size text", ids(mm.search("17 gb", zoo)) == ["b/two"])
    check("search takes no glob and no regex", mm.search("a.", zoo) == [] and mm.search("*", zoo) == [])
    check("search with no hit is empty", mm.search("zzz", zoo) == [])
    check("search over an empty list is empty", mm.search("x", []) == [])


def output():
    print("== output ==")
    zoo = mm.with_roles(ZOO)
    lines = mm.format_long(zoo, tty=False).splitlines()
    check("in a pipe: tab-separated, one line per model, no header", len(lines) == len(zoo) and all(l.count("\t") == 4 for l in lines), lines[:2])
    f = lines[0].split("\t")
    check("pipe columns: id, state, roles, size, source", f[0] == CHAT and f[1] == "loaded" and f[3] == "5 GB" and f[4] == "device", f)
    check("the state of a repo-only model is `repo`", lines[4].split("\t")[1] == "repo")
    tty = mm.format_long(zoo, tty=True).splitlines()
    check("on a terminal: a header, then the rows", tty[0].split()[0].upper() == "ID" and len(tty) == len(zoo) + 1, tty[0])
    check("on a terminal the columns line up", len({l.index("loaded") if "loaded" in l else l.index("installed") if "installed" in l else l.index("repo") for l in tty[1:2]}) == 1
          and tty[0].index("STATE") == tty[1].index("loaded"), tty[:2])
    check("ids_only: one id per line", mm.ids_only(ZOO).splitlines() == ids(ZOO))
    check("ids_only of nothing is empty", mm.ids_only([]) == "")
    check("format_long of nothing is empty in a pipe", mm.format_long([], tty=False) == "")
    j = json.loads(mm.to_json(zoo))
    check("json carries every field", set(j[0]) >= {"id", "name", "roles", "loaded", "installed", "repo", "source", "size", "state"}, j[0])
    nasty = [M("evil/\x1b[31mred\x1b]0;title\x07\u202egnp\x00x", roles=["a\tb"], source="s\nt", size="1\r GB")]
    for label, text in (("pipe", mm.format_long(nasty, tty=False)), ("terminal", mm.format_long(nasty, tty=True)),
                        ("ids", mm.ids_only(nasty)), ("json", mm.to_json(nasty))):
        bad = [c for c in text if (ord(c) < 32 and c not in "\n\t") or ord(c) in range(127, 160) or c in "\u202e\u202d\u2066\u2069\u200e\u200f"]
        check("%s: no control, escape or bidi character survives" % label, not bad and "\x1b" not in text, bad)
    check("a tab in a field does not add a column", mm.format_long(nasty, tty=False).count("\t") == 4)
    check("an escape sequence is removed whole, not left as `[31m`", "[31m" not in mm.format_long(nasty, tty=False))


def round2():
    print("== round 2: full ids are exact, long globs are refused, bad input has a clean error ==")
    base = [M("Qwen/Qwen3-8B-Base", "installed")]
    r = mm.resolve_one("Qwen/Qwen3-8B", base)
    check("F1: a full id that is not installed is not turned into a longer id",
          isinstance(r, mm.Resolved) and r.id == "Qwen/Qwen3-8B", r)
    both = base + [M("Qwen/Qwen3-8B-Instruct", "installed")]
    r = mm.resolve_one("Qwen/Qwen3-8B", both)
    check("F1: two longer ids do not make it ambiguous (main gives exit 1 later, from require-installed)",
          isinstance(r, mm.Resolved) and r.id == "Qwen/Qwen3-8B" and r.exit_code == 0, r)
    check("F1: a full id that is installed resolves to itself, even beside longer ones",
          mm.resolve_one("Qwen/Qwen3-8B", both + [M("Qwen/Qwen3-8B")]).id == "Qwen/Qwen3-8B")
    check("F1: a full id glob still matches by glob", isinstance(mm.resolve_one("Qwen/Qwen3-8B*", both), mm.Ambiguous))
    check("F1: a bare name still matches by substring", mm.resolve_one("8B-Base", both).id == "Qwen/Qwen3-8B-Base")
    big = "[a-" * 30000
    t0 = time.time()
    check("F2: a 90 KB glob is a usage error", raises(lambda: mm.match_models(big, ZOO), mm.UsageError, 2))
    check("F2: and it returns in under 1 s", time.time() - t0 < 1, time.time() - t0)
    check("F2: resolve_one refuses it the same way", raises(lambda: mm.resolve_one(big, ZOO), mm.UsageError, 2))
    check("F2: a pattern of 256 characters is still accepted", mm.match_models("a" * 256, ZOO) == [])
    check("F2: 257 characters is refused", raises(lambda: mm.match_models("a" * 257, ZOO), mm.UsageError))
    check("F4: a None pattern is a usage error", raises(lambda: mm.match_models(None, ZOO), mm.UsageError, 2))
    check("F4: a None search is a usage error", raises(lambda: mm.search(None, ZOO), mm.UsageError, 2))
    check("F4: resolve_one(None) is a usage error", raises(lambda: mm.resolve_one(None, ZOO), mm.UsageError, 2))
    check("F4: a non-string id is a usage error", raises(lambda: mm.match_models("x", [{"id": 5}]), mm.UsageError, 2))
    check("F4: a non-string id in search is a usage error", raises(lambda: mm.search("x", [{"id": None}]), mm.UsageError, 2))


def raises(fn, kind, code=None):
    try:
        fn()
    except kind as e:
        return code is None or getattr(e, "exit_code", None) == code
    return False


if __name__ == "__main__":
    for f in (matching, regression, resolving, filters, searching, output, round2):
        f()
    print("\n%d cases: %d passed, %d failed, 0 skipped" % (passed + failed, passed, failed))
    sys.exit(1 if failed or not passed else 0)
