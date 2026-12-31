#!/usr/bin/env python3
"""`ttt tutorial`: a guided pager over docs/tutorial.md.

    python3 tests/test_tutorial.py

Hermetic: each case gets a decoy $HOME and its own XDG_STATE_HOME. No device, no key.
"""
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from test_device import check  # noqa: E402

REPO = td.REPO
PAGE = os.path.join(REPO, "docs", "tutorial.md")
MOCK = os.path.join(REPO, "examples", "mock-device.py")


class Reader:
    """A reader's computer: a decoy home and a state folder of its own."""

    def __init__(self, repo=REPO):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.home = os.path.join(self.root, "home")
        self.state = os.path.join(self.root, "state")
        os.makedirs(self.home)
        self.ttt = os.path.join(repo, "bin", "ttt")
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("TIINY_", "TTT_", "XDG_", "TMUX"))}
        self.env.update(HOME=self.home, XDG_STATE_HOME=self.state, TMPDIR=self.root)

    def run(self, *argv, stdin=""):
        p = subprocess.run([self.ttt, *argv], env=self.env, input=stdin, cwd=self.root,
                           capture_output=True, text=True, timeout=60)
        return p.returncode, p.stdout, p.stderr

    def pos(self):
        with open(os.path.join(self.state, "ttt", "tutorial")) as f:
            return f.read()


def steps():
    with open(PAGE) as f:
        return re.findall(r"^## (\d+)\. (.+)$", f.read(), re.M)


def blocks(kind):
    with open(PAGE) as f:
        return re.findall(r"^```%s\n(.*?)^```$" % kind, f.read(), re.M | re.S)


def head(out, n):
    return re.search(r"^Step %d of %d: " % (n, len(steps())), out, re.M) is not None


def moves():
    r, N = Reader(), len(steps())
    out = r.run("tutorial")
    check("start: step 1 on screen, exit 0", out[0] == 0 and head(out[1], 1), out)
    check("start: says once that nothing is checked", "does not check" in out[1], out[1])
    out = r.run("tutorial", "next")
    check("next: shows step 2", out[0] == 0 and head(out[1], 2), out)
    out = r.run("tutorial")
    check("the place is kept between two runs", head(out[1], 2), out)
    check("a step shows what is run and that nothing is checked",
          "does not check" in out[1] and "ttt tutorial prev" in out[1], out[1])
    out = r.run("tutorial", "prev")
    check("prev: back to step 1", head(out[1], 1), out)
    out = r.run("tutorial", "prev")
    check("prev at step 1 says so and stays", out[0] == 0 and "first step" in out[1] and head(out[1], 1), out)
    out = r.run("tutorial", str(N))
    check("N jump: the last step", out[0] == 0 and head(out[1], N), out)
    out = r.run("tutorial", "next")
    check("next at the last step says so and stays",
          out[0] == 0 and "last step" in out[1] and "restart" in out[1] and head(out[1], N), out)
    out = r.run("tutorial", "7")
    out = r.run("tutorial", "restart")
    check("restart: step 1 again", out[0] == 0 and head(out[1], 1), out)
    r.run("tutorial", "9")
    out = r.run("tutorial", "99")
    check("a step number out of range exits 2 and keeps the place",
          out[0] == 2 and out[2].strip() and head(r.run("tutorial")[1], 9), out)
    out = r.run("tutorial", "bogus")
    check("an unknown word exits 2 with one line on stderr", out[0] == 2 and len(out[2].strip().splitlines()) == 1, out)
    r.run("tutorial", "restart")
    a = r.run("tn")
    b = r.run("tutorial", "n")
    check("tn is next, and tutorial n is next", a[0] == 0 and head(a[1], 2) and head(b[1], 3), (a, b))


def files():
    r = Reader()
    r.run("tutorial", "5")
    p = os.path.join(r.state, "ttt")
    f = os.path.join(p, "tutorial")
    check("the place is a file in the state folder, mode 0600, folder 0700",
          os.path.isfile(f) and stat.S_IMODE(os.stat(f).st_mode) == 0o600
          and stat.S_IMODE(os.stat(p).st_mode) == 0o700, os.listdir(r.state) if os.path.isdir(r.state) else None)
    lines = r.pos().splitlines() if os.path.isfile(f) else None
    check("the file holds the step number and its title, nothing else",
          lines == ["5", dict(steps())["5"]], lines)
    check("the decoy home is untouched", os.listdir(r.home) == [], os.listdir(r.home))
    # a revised page: the step moved, so the title finds it again
    t = tempfile.TemporaryDirectory()
    shutil.copytree(os.path.join(REPO, "bin"), os.path.join(t.name, "bin"), symlinks=True)
    os.makedirs(os.path.join(t.name, "docs"))
    with open(PAGE) as f:
        text = f.read()
    r2 = Reader(t.name)
    shutil.copy(PAGE, os.path.join(t.name, "docs", "tutorial.md"))
    r2.run("tutorial", "6")
    title = dict(steps())["6"]
    # insert a new step 1 so every later step moves down by one
    moved = re.sub(r"^## (\d+)\. ", lambda m: "## %d. " % (int(m.group(1)) + 1), text, flags=re.M)
    moved = moved.replace("## 2. Check the path to the unit", "## 1. A new first step\n\nNew.\n\n## 2. Check the path to the unit", 1)
    with open(os.path.join(t.name, "docs", "tutorial.md"), "w") as f:
        f.write(moved)
    out = r2.run("tutorial")
    check("a step that moved is found again by its title",
          out[0] == 0 and "Step 7 of 16: " + title in out[1], out)
    with open(os.path.join(t.name, "docs", "tutorial.md"), "w") as f:
        f.write(text)
    r2.run("tutorial", "6")
    with open(os.path.join(t.name, "docs", "tutorial.md"), "w") as f:
        f.write(text.replace(title, "A title that was renamed"))
    out = r2.run("tutorial")
    check("a title that is gone: keeps the number and says so",
          out[0] == 0 and head(out[1], 6) and "title" in (out[1] + out[2]).lower(), out)
    os.remove(os.path.join(t.name, "docs", "tutorial.md"))
    out = Reader(t.name).run("tutorial")
    check("no page (a deb without it): one line on stderr, exit 3, nothing on stdout",
          out[0] == 3 and out[1] == "" and len(out[2].strip().splitlines()) == 1 and "tutorial" in out[2], out)


def page():
    r, S = Reader(), steps()
    check("the step count equals the '## N.' headings of the real page (15 today)",
          len(S) == 15 and [n for n, _ in S] == [str(i) for i in range(1, 16)], S)
    shown, explained = "", ""
    for n in range(1, len(S) + 1):
        shown += r.run("tutorial", str(n))[1]
        explained += r.run("tutorial", "explain")[1]
    with open(PAGE) as f:
        inside = f.read().split("\n## 1. ", 1)[1]
    lost = [b for b in re.findall(r"^```bash\n(.*?)^```$", inside, re.M | re.S) if b not in shown]
    check("every command block of the 15 steps is shown whole by some step", not lost, lost[:1])
    check("no sample-output block is on a step screen",
          not any(b in shown for b in blocks("text") if b not in "".join(blocks("bash")) and len(b) > 80), None)
    out = r.run("tutorial", "3")
    ex = r.run("tutorial", "explain")
    check("explain: the sample output, and not the command block again",
          ex[0] == 0 and "Sample output" in ex[1] and "```bash" not in ex[1], ex)
    check("explain ends with a pointer to the command's own help", "ttt ask --help" in ex[1], ex[1][-200:])
    out = r.run("tutorial", "8")
    ex = r.run("tutorial", "explain")
    check("explain on step 8 shows its sample output, with the line of the tool", "The tool said: " in ex[1], ex)
    # Step 8 had no command before the example MCP server: the same page without its command is that case
    t8 = tempfile.TemporaryDirectory()
    shutil.copytree(os.path.join(REPO, "bin"), os.path.join(t8.name, "bin"), symlinks=True)
    os.makedirs(os.path.join(t8.name, "docs"))
    with open(PAGE) as f:
        page = f.read()
    head, _, rest = page.partition("## 8. Give the model tools")
    body, _, tail = rest.partition("## 9. ")
    body = re.sub(r"```bash\n.*?```\n\n```text\n.*?```\n\n", "", body, flags=re.S)
    with open(os.path.join(t8.name, "docs", "tutorial.md"), "w") as f:
        f.write(head + "## 8. Give the model tools" + body + "## 9. " + tail)
    r8 = Reader(t8.name)
    r8.run("tutorial", "8")
    ex8 = r8.run("tutorial", "explain")
    check("explain on a step with no command block shows the whole step", "fastmcp" in ex8[1] and "```" not in ex8[1], ex8)
    out = r.run("tutorial", "8")
    check("a relative link is spelled out, not left as markdown",
          "](" not in out[1] and "docs/manual.md, section " in out[1], out[1][:600])
    r2 = Reader()
    out = r2.run("tutorial", "7")
    check("a step is lines of plain text: no colour code on a pipe", "\x1b" not in out[1], out)


def mock():
    if not os.path.exists(MOCK):
        return
    r = Reader()
    r.env.update(SHELL="/bin/bash")
    out = r.run("tutorial", "--mock", stdin="")
    check("--mock: step 1 prints in the mock shell, then the shell ends at EOF",
          out[0] == 0 and "Step 1 of " in out[1], out)
    check("--mock: the place is in the throwaway state folder, not in the reader's",
          not os.path.exists(r.state) and os.listdir(r.home) == [], (os.listdir(r.root)))
    check("--mock leaves nothing in TMPDIR", [x for x in os.listdir(r.root) if x not in ("home",)] == [],
          os.listdir(r.root))


def help_():
    r = Reader()
    r.env["COLUMNS"] = "40"
    out = r.run("tutorial", "--help")
    check("tutorial --help works and its lines are 40 columns or less",
          out[0] == 0 and "ttt tutorial" in out[1] and max(map(len, out[1].splitlines())) <= 40, out)
    out = r.run("--help")
    lines = [ln for ln in out[1].splitlines() if "tutorial" in ln]
    check("the index lists the command in 40 columns",
          lines and all(len(ln) <= 40 for ln in out[1].splitlines()), lines)
    out = r.run("__complete", "tutorial", "")
    check("Tab completes the words", set(out[1].split()) >= {"next", "prev", "explain", "restart"}, out)


def lows():
    """Low findings of the #60 review: state file safety, linear regexes, fence-aware steps, save after show."""
    r = Reader()
    r.run("tutorial")                                  # makes the state folder
    sf = os.path.join(r.state, "ttt", "tutorial")
    os.unlink(sf)
    victim = os.path.join(r.root, "victim")
    os.symlink(victim, sf)
    out = r.run("tutorial", "next")
    check("a symlink at the state file is not followed", not os.path.exists(victim) and "Traceback" not in out[2], out)
    os.unlink(sf)
    os.mkdir(sf)
    out = r.run("tutorial", "next")
    check("a folder in place of the state file: step shown, no trace",
          out[0] == 0 and "Step " in out[1] and "Traceback" not in out[2], out)
    os.rmdir(sf)
    open(sf, "w").close()
    os.chmod(sf, 0)
    out = r.run("tutorial", "next")
    os.chmod(sf, 0o600)
    check("a mode-000 state file: step shown, no trace",
          os.getuid() == 0 or (out[0] == 0 and "Step " in out[1] and "Traceback" not in out[2]), out)

    def page_run(text, *argv, timeout=15, manual=False):
        with tempfile.TemporaryDirectory() as d:
            shutil.copytree(os.path.join(REPO, "bin"), os.path.join(d, "bin"))
            os.makedirs(os.path.join(d, "docs"))
            with open(os.path.join(d, "docs", "tutorial.md"), "w") as f:
                f.write(text)
            if manual:
                open(os.path.join(d, "docs", "manual.md"), "w").close()
            env = dict(r.env, XDG_STATE_HOME=os.path.join(d, "state"))
            try:
                p = subprocess.run([sys.executable, os.path.join(d, "bin", "tiiny-tutorial.py"), *argv], env=env,
                                   capture_output=True, text=True, timeout=timeout)
            except subprocess.TimeoutExpired:
                return None
            return p.returncode, p.stdout, p.stderr
    out = page_run("## 1. A\n\n" + "[a" * 200000 + "\n")
    check("200000 open brackets in a page: done in 15 s", out is not None and out[0] == 0, out)
    out = page_run("## 1. A\n\n" + "```bash\n" * 30000)
    check("30000 unclosed fences in a page: done in 15 s", out is not None and out[0] == 0, out)
    out = page_run("## 1. A\n\n```text\n## 2. Fake\n```\n\nDone.\n")
    check("a numbered heading inside a code block is not a step",
          out is not None and "Step 1 of 1:" in out[1], out)
    out = page_run("## 1. A\n\nx\n\n## 2. B\n\ny\n", "2")
    check("control: two steps, the second shown", out is not None and "Step 2 of 2: B" in out[1], out)
    link = "## 1. A\n\nSee [the manual](manual.md#x).\n\n## 2. B\n\ny\n"
    out = page_run(link)
    check("an install without docs/manual.md prints no pointer to it",
          out is not None and "the manual" in out[1] and "manual.md" not in out[1], out)
    out = page_run(link, manual=True)
    check("a checkout with docs/manual.md keeps the pointer",
          out is not None and "docs/manual.md, section x" in out[1], out)
    out = page_run("## 1. A\n\ny\n", "next")
    check("at the last step the install is not sent to the manual",
          out is not None and "last step" in out[1] and "manual.md" not in out[1], out)
    out = page_run("## 1. A\n\ny\n", "next", manual=True)
    check("at the last step a checkout is sent to the manual",
          out is not None and "last step" in out[1] and "docs/manual.md" in out[1], out)
    r2 = Reader()
    r2.run("tutorial")
    before = r2.pos()
    with open("/dev/full", "w") as full:
        p = subprocess.run([r2.ttt, "tutorial", "next"], env=r2.env, cwd=r2.root, stdout=full,
                           stderr=subprocess.PIPE, text=True, timeout=60)
    check("the place moves only after the step was written", r2.pos() == before and p.returncode != 0,
          (before, r2.pos(), p.returncode))


GROUPS = {g.__name__: g for g in (moves, files, page, mock, help_, lows)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed" % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
