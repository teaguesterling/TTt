#!/usr/bin/env python3
"""Shipped templates and template front matter.

    python3 tests/test_templates.py

Hermetic: a copy of bin/tiiny-names.py with its own share/ folder, and a config folder.
"""
import importlib.util
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_device as td  # noqa: E402
from test_device import check  # noqa: E402
from test_shared_flags import Names, put, same  # noqa: E402

REPO = os.path.dirname(HERE)
BIN = os.path.join(REPO, "bin")


def ship(n, rel, text="shipped {{input}}\n"):
    return put(os.path.join(os.path.dirname(n.shipped), "templates", rel), text)


def meta(n, name):
    """template_meta(name) of the copy of the helper, with this config folder."""
    spec = importlib.util.spec_from_file_location("tn_" + str(id(n)), n.script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    old = os.environ.get("XDG_CONFIG_HOME")
    os.environ["XDG_CONFIG_HOME"] = n.cfg
    try:
        return mod.template_meta(name) if name is not None else None, mod
    finally:
        if old is None:
            del os.environ["XDG_CONFIG_HOME"]
        else:
            os.environ["XDG_CONFIG_HOME"] = old


def lookup():
    print("== template lookup: the user folder, then the shipped folder ==")
    from test_shared_flags import Names
    n = Names()
    s = ship(n, "summarize.md")
    r = n.find("templates", "summarize")
    check("the user folder is empty: the shipped template is found", r[0] == 0 and same(r[1], s), r)
    mine = n.config("templates/summarize.md", "mine {{input}}\n")
    r = n.find("templates", "summarize")
    check("the user file wins over the shipped file", r[0] == 0 and same(r[1], mine), r)
    r = n.find("templates", "nothing")
    check("a missing name: exit 2 and the message names both places",
          r[0] == 2 and "share/templates/nothing.md" in r[2] and "ttt/templates/nothing.md" in r[2], r)


def front():
    print("== front matter ==")
    n = Names()
    ship(n, "a.md", "---\nrole: smart\ndescription: Short help.\nmodel: big-one\n---\nDo it: {{input}}\n")
    (m, _) = meta(n, "a")
    check("role, description and body are read; model is ignored",
          m == {"text": "Do it: {{input}}\n", "role": "smart", "description": "Short help."} or
          (m["role"] == "smart" and m["description"] == "Short help." and m["text"] == "Do it: {{input}}\n"
           and "model" not in m), m)
    for label, text in (("no closing line", "---\nrole: smart\nDo it {{input}}\n"),
                        ("a line that is not key: value", "---\nrole smart\n---\nDo it {{input}}\n"),
                        ("a key twice", "---\nrole: a\nrole: b\n---\nDo it {{input}}\n")):
        n.config("templates/b.md", text)
        (m, _) = meta(n, "b")
        check("broken front matter stays text: %s" % label,
              m["text"] == text and m["role"] == "" and m["description"] == "", m)
    n.config("templates/c.md", "plain {{input}}\n")
    (m, _) = meta(n, "c")
    check("no front matter: the text is the file", m["text"] == "plain {{input}}\n" and m["role"] == "", m)
    n.config("templates/d.md", "---\nrole: fast\n---\n---\nbody\n")
    (m, _) = meta(n, "d")
    check("the first closing line ends the block", m["role"] == "fast" and m["text"] == "---\nbody\n", m)
    # the user file wins in template_meta too
    ship(n, "e.md", "---\nrole: smart\n---\nshipped\n")
    n.config("templates/e.md", "mine\n")
    (m, _) = meta(n, "e")
    check("template_meta follows the lookup order", m["text"] == "mine\n" and m["role"] == "", m)


def security():
    print("== a template is data ==")
    n = Names()
    marker = os.path.join(n.cwd, "ran")
    n.config("templates/x.md", "---\ndescription: $(touch %s)\n---\n$(touch %s) `touch %s` {{input}}\n"
             % (marker, marker, marker))
    (m, mod) = meta(n, "x")
    filled = m["text"].replace("{{input}}", "$(touch %s)" % marker)
    check("filling {{input}} runs no code", not os.path.exists(marker) and "touch" in filled, filled)
    (_, mod) = meta(n, None)
    for bad in ("../x", "a/b", "..", "/etc/passwd", ""):
        try:
            meta(n, bad)
            ok = False
        except Exception as e:
            ok = type(e).__name__ == "NotFound"
        check("template_meta refuses %r" % bad, ok)
    n2 = Names()
    n2.config("templates/ctl.md", "---\ndescription: hi\x1b[31m red\x07 there\x00\n---\nbody\n")
    ship(n2, "ship.md", "---\ndescription: From\x1b]0;x\x07 ship.\n---\nbody\n")
    r = n2.run("template-list")
    lines = r[1].split("\n")[:-1]
    check("template-list: no control character in what it prints",
          r[0] == 0 and not any(ord(c) < 32 and c not in "\t" for ln in lines for c in ln) and "\x7f" not in r[1], r)


def listing():
    print("== completion and listing: both folders, once each ==")
    n = Names()
    n.config("templates/both.md", "---\ndescription: Mine.\n---\nx\n")
    n.config("templates/only-user.md", "x\n")
    ship(n, "both.md", "---\ndescription: Shipped.\n---\nx\n")
    ship(n, "only-ship.md", "---\ndescription: Help text.\n---\nx\n")
    r = n.run("template-list")
    rows = [ln.split("\t") for ln in r[1].split("\n")[:-1]]
    got = {a: b for a, b in rows}
    check("template-list: both folders, each name once, the user file's description wins",
          r[0] == 0 and [a for a, _ in rows].count("both") == 1 and sorted(got) == ["both", "only-ship", "only-user"]
          and got["both"] == "Mine." and got["only-ship"] == "Help text." and got["only-user"] == "", (r, rows))
    # completion in the real helper: a throwaway config folder and the shipped folder of this repo
    env = {"PATH": "/usr/bin:/bin", "HOME": n.h.root, "XDG_CONFIG_HOME": n.cfg}
    p = subprocess.run([sys.executable, os.path.join(BIN, "tiiny-help.py"), "--complete", "ask", "-T", ""],
                       env=env, capture_output=True, text=True, timeout=30)
    words = p.stdout.split()
    check("completion of -T lists the user template and the shipped ones, each once",
          "only-user" in words and "summarize" in words and "options" in words
          and len(words) == len(set(words)), (p.stdout, p.stderr))


def shipped():
    print("== the shipped set ==")
    want = ["summarize", "explain", "translate", "proofread", "bullets", "commit-message", "options"]
    d = os.path.join(REPO, "share", "templates")
    for name in want:
        path = os.path.join(d, name + ".md")
        text = open(path).read() if os.path.isfile(path) else ""
        check("share/templates/%s.md exists, has {{input}} and a description, and no model" % name,
              "{{input}}" in text and "\ndescription: " in text and "model:" not in text, text[:80])
    out = subprocess.run(["git", "-C", REPO, "ls-files", "share/templates"], capture_output=True, text=True).stdout
    check("the build list (packaging/build-deb.sh pathspec: bin share ...) carries them: every one is tracked",
          all("share/templates/%s.md" % w in out for w in want), out)


if __name__ == "__main__":
    for g in (lookup, front, security, listing, shipped):
        g()
    print("\n%d cases: %d passed, %d failed, %d skipped" % (td.passed + td.failed, td.passed, td.failed, 0))
    sys.exit(1 if td.failed else 0)
