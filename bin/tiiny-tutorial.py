#!/usr/bin/env python3
"""`ttt tutorial`: a guided pager over docs/tutorial.md.

    ttt tutorial [next|prev|explain|restart|N|--mock]      ttt tn

It prints one step of the page and saves the step number. It runs no command
and checks nothing the reader did. See docs/superpowers/specs/2026-12-28-ttt-tutorial-design.md.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import tiinythread as th  # noqa: E402

PAGE = os.path.join(HERE, "..", "docs", "tutorial.md")
MOCK = os.path.join(HERE, "..", "examples", "mock-device.py")
MANUAL = os.path.join(HERE, "..", "docs", "manual.md")   # a package does not ship it
WORDS = ("next", "prev", "explain", "restart")
# Bounded and without a nested "[" so that a page of "[a[a[a..." cannot run for minutes.
LINK = re.compile(r"\[([^\[\]\n]{1,200})\]\((?!\w+:)([^)#\s]{1,300}\.md)(?:#([^)\s]{0,100}))?\)")
OPEN = re.compile(r"```(\w*)$")


def fences(text):
    """[(start, end, info, body)]: the closed ``` blocks of the page, found in one pass.
    An unclosed block is prose (nothing after it can close, so one scan is enough)."""
    out, pos, at = [], 0, None
    for ln in text.splitlines(keepends=True):
        line = ln.rstrip("\r\n")
        if at is None:
            m = OPEN.match(line)
            if m:
                at = (pos, m.group(1), pos + len(ln))
        elif line == "```":
            out.append((at[0], pos + 3, at[1], text[at[2]:pos]))
            at = None
        pos += len(ln)
    return out


def die(msg, code):
    print("ttt tutorial: " + msg, file=sys.stderr)
    sys.exit(code)


def steps():
    """[(title, prose-and-blocks)]: the '## N. Title' sections of the page, in order."""
    try:
        with open(PAGE) as f:
            text = f.read()
    except OSError:
        die("the tutorial page is not in this install; it is docs/tutorial.md in the git checkout", 3)
    spans = fences(text)
    found = [m for m in re.finditer(r"^## (\d+)\. (.+)$|^## .*$", text, re.M)
             if not any(a <= m.start() < b for a, b, _, _ in spans)]
    out = []
    for i, m in enumerate(found):
        if not m.group(1):
            continue
        end = found[i + 1].start() if i + 1 < len(found) else len(text)
        out.append((m.group(2).strip(), text[m.end():end].strip("\n")))
    if not out:
        die("docs/tutorial.md has no numbered steps", 3)
    return out


def plain(text):
    """A relative link of the page cannot be followed in a terminal: spell it out.
    With no manual beside the page, keep the words and drop the pointer."""
    if not os.path.exists(MANUAL):
        return LINK.sub(lambda m: m.group(1), text)
    return LINK.sub(lambda m: "%s (docs/%s%s)" % (m.group(1), m.group(2).removeprefix("docs/"),
                                                   ", section " + m.group(3) if m.group(3) else ""), text)


def parts(body):
    """[(kind, text)]: 'prose', or the info string of a fence ('bash', 'text')."""
    out, at = [], 0
    for a, b, info, text in fences(body):
        out.append(("prose", body[at:a]))
        out.append((info or "text", text))
        at = b
    out.append(("prose", body[at:]))
    return [(k, t) for k, t in out if t.strip()]


def squeeze(s):
    return re.sub(r"\n{3,}", "\n\n", s).strip("\n")


def state_file():
    d = th.state_dir()
    if not th.own_dir(d):
        die("%s is not a folder of yours that only you can write" % d, 3)
    return os.path.join(d, "tutorial")


def load(path, S):
    """The saved step number (1-based). A moved step is found again by its title."""
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW)) as f:
            num, title = (f.read().split("\n") + ["", ""])[:2]
        n = int(num)
    except (OSError, ValueError):
        return 1, ""
    if 1 <= n <= len(S) and S[n - 1][0] == title:
        return n, ""
    titles = [t for t, _ in S]
    if title in titles:
        return titles.index(title) + 1, ""
    return min(max(n, 1), len(S)), "The title of this step is not in the page now; the number is kept."


def save(path, n, S):
    """Never follow a link at the state file. A place that cannot be saved is said, not fatal."""
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write("%d\n%s\n" % (n, S[n - 1][0]))
    except OSError as e:
        print("ttt tutorial: your place was not saved (%s)" % e.strerror, file=sys.stderr)


def show(n, S, note=""):
    title, body = S[n - 1]
    shown = [(k, t) for k, t in parts(body) if k != "text"]
    print("Step %d of %d: %s\n" % (n, len(S), title))
    print(plain(squeeze("\n\n".join(t.strip("\n") if k == "prose" else "```bash\n%s```" % t for k, t in shown
                                    ))))
    if note:
        print("\n" + note)
    print("""
This does not check what you ran. Run
the commands in your shell, then:
  ttt tn                next step
  ttt tutorial prev     back
  ttt tutorial explain  what this does
  ttt tutorial restart  start again""")


def explain(n, S):
    title, body = S[n - 1]
    ps = parts(body)
    cmds = [t for k, t in ps if k == "bash"]
    if not cmds:
        print("Step %d of %d: %s\n" % (n, len(S), title))
        print(plain(squeeze(body)))
        return
    first = next(i for i, (k, _) in enumerate(ps) if k == "bash")
    print("Step %d of %d: %s\n" % (n, len(S), title))
    print(plain(squeeze("\n\n".join(t.strip("\n") for k, t in ps[first + 1:] if k == "prose"))) or
          "The prose above says what the commands do.")
    outs = [t for k, t in ps if k == "text"]
    if outs:
        print("\nSample output (from the mock device;\nyours differs on a unit):\n")
        print("\n".join("```text\n%s```" % t for t in outs))
    word = next((m.group(1) for c in cmds for m in [re.match(r"^ttt (\w[\w-]*)", ln) for ln in c.splitlines()]
                 if m), None)
    if word:
        print("\nMore: ttt %s --help" % word)


def mock():
    if not os.path.exists(MOCK):
        die("the mock device is in the git checkout only", 3)
    os.execvp(sys.executable, [sys.executable, MOCK, "bash", "-c", "ttt tutorial; exec bash"])


def main(argv):
    if argv[:1] in (["-h"], ["--help"], ["help"]):
        os.execvp(sys.executable, [sys.executable, os.path.join(HERE, "tiiny-help.py"), "tutorial"])
    if argv == ["--mock"]:
        mock()
    if len(argv) > 1:
        die("one word at a time: next, prev, explain, restart or a step number", 2)
    S = steps()
    path = state_file()
    fresh = not os.path.exists(path)
    n, note = load(path, S)
    word = argv[0] if argv else ""
    if word.isdigit():
        if not 1 <= int(word) <= len(S):
            die("there is no step %s; the steps are 1 to %d" % (word, len(S)), 2)
        n, note = int(word), ""
    elif word:
        hit = [w for w in WORDS if w.startswith(word)]
        if len(hit) != 1:
            die("unknown word: %s (next, prev, explain, restart, or a step number)" % word, 2)
        word = hit[0]
        if word == "next":
            if n == len(S):
                print("This is the last step (%d). `ttt tutorial restart` starts again.%s"
                      % (n, "\nMore: docs/manual.md." if os.path.exists(MANUAL) else ""))
                note = ""
            else:
                n, note = n + 1, ""
        elif word == "prev":
            if n == 1:
                print("This is the first step.\n")
            else:
                n, note = n - 1, ""
        elif word == "restart":
            n, note = 1, ""
        elif word == "explain":
            explain(n, S)
            return 0
    try:
        if fresh and not argv:
            print("A walk through docs/tutorial.md, one step at a time.\n"
                  "It keeps your place. It does not check what you do.\n")
        show(n, S, note)
        sys.stdout.flush()
    except OSError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())   # the exit flush must not trace
        return 1
    save(path, n, S)                    # only after the step was written
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
