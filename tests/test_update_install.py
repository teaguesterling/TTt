#!/usr/bin/env python3
"""`ttt update`, `ttt install` and `ttt --version`.

    python3 tests/test_update_install.py

Hermetic: a decoy $HOME, a throwaway bare repository as `origin` in a temporary folder,
a fake `dpkg-query` and a logging `git` on PATH. No device, no key, no network, and never
the checkout the tests run from.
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
REAL_GIT = shutil.which("git")
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
GUARDS = ["core.hooksPath=/dev/null", "core.fsmonitor=false", "submodule.recurse=false",
          "protocol.ext.allow=never"]


def git(cwd, *argv):
    p = subprocess.run([REAL_GIT, *argv], cwd=cwd, env={**os.environ, **GIT_ENV, "GIT_CONFIG_GLOBAL": os.devnull,
                       "GIT_CONFIG_NOSYSTEM": "1"}, capture_output=True, text=True)
    assert p.returncode == 0, (argv, p.stderr)
    return p.stdout.strip()


def short(cwd, ref="HEAD"):
    return git(cwd, "rev-parse", "--short=7", ref)


def commit(cwd, name, text="x\n", msg=None):
    with open(os.path.join(cwd, name), "w") as f:
        f.write(text)
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", msg or "change " + name)


def copy_bin(dest):
    shutil.copytree(os.path.join(REPO, "bin"), os.path.join(dest, "bin"), symlinks=True,
                    ignore=shutil.ignore_patterns("__pycache__", ".venv"))


class World:
    """A bare origin, a checkout that runs ttt, and a pusher that adds commits to origin."""

    def __init__(self, with_origin=True):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = self.tmp.name
        self.home = os.path.join(r, "home")
        self.fake = os.path.join(r, "fakebin")
        self.gitlog = os.path.join(r, "git.log")
        os.makedirs(self.home)
        os.makedirs(self.fake)
        seed = os.path.join(r, "seed")
        os.makedirs(seed)
        git(seed, "init", "-q", "-b", "main")
        copy_bin(seed)
        with open(os.path.join(seed, "VERSION"), "w") as f:
            f.write("1.2.3\n")
        git(seed, "add", "-A")
        git(seed, "commit", "-q", "-m", "first")
        self.origin = os.path.join(r, "origin.git")
        git(r, "clone", "-q", "--bare", seed, self.origin)
        self.co = os.path.join(r, "checkout")
        git(r, "clone", "-q", self.origin, self.co)
        self.pusher = os.path.join(r, "pusher")
        git(r, "clone", "-q", self.origin, self.pusher)
        if not with_origin:
            git(self.co, "remote", "remove", "origin")
        self.ttt = os.path.join(self.co, "bin", "ttt")
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("TIINY_", "TTT_", "XDG_", "TMUX", "GIT_"))}
        self.gitconfig = os.path.join(r, "gitconfig")
        open(self.gitconfig, "w").close()
        self.env.update(HOME=self.home, TMPDIR=r, XDG_STATE_HOME=os.path.join(r, "state"),
                        GIT_CONFIG_GLOBAL=self.gitconfig, GIT_CONFIG_NOSYSTEM="1",
                        TIINY_AUTH_KEY="SENTINEL-KEY-0001", TIINY_IP="192.0.2.1")
        self.env.update(GIT_ENV)

    def push_commits(self, n):
        for i in range(n):
            self.seq = getattr(self, "seq", 0) + 1
            commit(self.pusher, "new%d.txt" % self.seq, msg="subject %d" % i)
        git(self.pusher, "push", "-q", "origin", "main")

    def fake_dpkg(self, version=None):
        """A dpkg-query that knows `ttt` at VERSION, or knows nothing."""
        p = os.path.join(self.fake, "dpkg-query")
        with open(p, "w") as f:
            if version:
                f.write('#!/bin/sh\ncase "$*" in *Version*) printf "%%s" "%s";; *) echo "ttt\t%s";; esac\nexit 0\n' % (version, version))
            else:
                f.write("#!/bin/sh\nexit 1\n")
        os.chmod(p, 0o755)

    def log_git(self):
        """A `git` on PATH that records its arguments, then runs the real one."""
        p = os.path.join(self.fake, "git")
        with open(p, "w") as f:
            f.write('#!/bin/sh\nprintf "%%s\\n" "$*" >> "%s"\nexec "%s" "$@"\n' % (self.gitlog, REAL_GIT))
        os.chmod(p, 0o755)

    def calls(self):
        if not os.path.exists(self.gitlog):
            return []
        with open(self.gitlog) as f:
            return f.read().splitlines()

    def run(self, *argv, ttt=None, path_extra=""):
        env = dict(self.env)
        env["PATH"] = self.fake + os.pathsep + env["PATH"] + path_extra
        p = subprocess.run([ttt or self.ttt, *argv], env=env, cwd=self.root, input="",
                           capture_output=True, text=True, timeout=120)
        return p.returncode, p.stdout, p.stderr

    def head(self):
        return git(self.co, "rev-parse", "HEAD")


def rm(p):
    if os.path.lexists(p):
        os.unlink(p)


def one_line(s):
    return len(s.strip().splitlines()) == 1


def update_paths():
    w = World()
    w.fake_dpkg(None)
    h0 = short(w.co)
    out = w.run("update")
    check("update, already current: says so with the short sha, exit 0",
          out[0] == 0 and "already current (%s)" % h0 in out[1], out)
    w.push_commits(3)
    h1 = short(w.pusher)
    # an untracked file must not block nor change
    with open(os.path.join(w.co, "mine.txt"), "w") as f:
        f.write("keep\n")
    out = w.run("update")
    check("update, behind: moves HEAD to origin/main, exit 0", out[0] == 0 and short(w.co) == h1, out)
    check("update prints old -> new short sha", "%s -> %s" % (h0, h1) in out[1], out[1])
    subs = [ln for ln in out[1].splitlines() if re.search(r"subject \d", ln)]
    check("update prints the 3 new subjects, oldest first",
          [re.search(r"subject (\d)", s).group(1) for s in subs] == ["0", "1", "2"], out[1])
    check("an untracked file is not touched and does not block",
          out[0] == 0 and open(os.path.join(w.co, "mine.txt")).read() == "keep\n", out)
    w.push_commits(0)
    w2 = World()
    w2.fake_dpkg(None)
    w2.push_commits(25)
    out = w2.run("update")
    subs = [ln for ln in out[1].splitlines() if "subject" in ln]
    check("25 new commits: 20 subject lines, then '... and 5 more'",
          out[0] == 0 and len(subs) == 20 and "... and 5 more" in out[1], out[1])


def refusals():
    # tracked file changed
    w = World()
    w.fake_dpkg(None)
    w.push_commits(1)
    with open(os.path.join(w.co, "VERSION"), "w") as f:
        f.write("changed\n")
    before = w.head()
    out = w.run("update")
    check("tracked change: exit 1, one line, nothing moved, file kept",
          out[0] == 1 and "tracked files have changes" in out[2] and one_line(out[2]) and w.head() == before
          and open(os.path.join(w.co, "VERSION")).read() == "changed\n", out)
    # a staged change counts
    git(w.co, "add", "VERSION")
    out = w.run("update")
    check("a staged change also blocks", out[0] == 1 and w.head() == before, out)
    # diverged
    w = World()
    w.fake_dpkg(None)
    commit(w.co, "local.txt")
    w.push_commits(1)
    before = w.head()
    out = w.run("update")
    check("diverged: exit 1, 'commits that main lacks', nothing moves",
          out[0] == 1 and "commits that main lacks" in out[2] and one_line(out[2]) and w.head() == before, out)
    # ahead only
    w = World()
    w.fake_dpkg(None)
    commit(w.co, "local.txt")
    out = w.run("update")
    check("ahead of main only: exit 1 too (the branch has commits main lacks)",
          out[0] == 1 and "commits that main lacks" in out[2], out)
    # no origin
    w = World(with_origin=False)
    w.fake_dpkg(None)
    out = w.run("update")
    check("no origin: exit 1, one line", out[0] == 1 and "no remote named origin" in out[2] and one_line(out[2]), out)
    # detached
    w = World()
    w.fake_dpkg(None)
    git(w.co, "checkout", "-q", "--detach")
    out = w.run("update")
    check("detached HEAD: exit 1, one line", out[0] == 1 and "not on a branch" in out[2] and one_line(out[2]), out)
    # fetch failure, and the URL is not printed
    w = World()
    w.fake_dpkg(None)
    git(w.co, "remote", "set-url", "origin", "file:///nonexistent/SECRETTOKEN-9/o.git")
    out = w.run("update")
    check("fetch failure: exit 1, one line, 'fetch failed'",
          out[0] == 1 and "fetch failed" in out[2] and one_line(out[2]), out)
    check("fetch failure: no part of the remote URL on either stream",
          out[0] == 1 and "fetch failed" in out[2] and "SECRETTOKEN" not in out[1] + out[2]
          and "nonexistent" not in out[1] + out[2], out)
    # usage
    w = World()
    w.fake_dpkg(None)
    for argv in (("update", "--bogus"), ("update", "extra"), ("install", "--dir")):
        out = w.run(*argv)
        check("usage error exits 2: ttt %s" % " ".join(argv), out[0] == 2 and out[2].strip() and "unknown command" not in out[2], out)


def check_flag():
    w = World()
    w.fake_dpkg(None)
    out = w.run("update", "--check")
    check("--check, current: 'current (sha)', exit 0", out[0] == 0 and "current (%s)" % short(w.co) in out[1], out)
    w.push_commits(2)
    before = w.head()
    snap = sorted(os.listdir(w.co))
    out = w.run("update", "--check")
    check("--check, behind: exit 5 and '2 commits behind origin/main'",
          out[0] == 5 and "2 commits behind origin/main" in out[1], out)
    check("--check lists the new subjects", "subject 0" in out[1] and "subject 1" in out[1], out[1])
    check("--check changes nothing: same HEAD, same files, clean tree",
          out[0] == 5 and w.head() == before and sorted(os.listdir(w.co)) == snap
          and git(w.co, "status", "--porcelain") == "", w.head())
    with open(os.path.join(w.co, "VERSION"), "w") as f:
        f.write("x\n")
    out = w.run("update", "--check")
    check("--check on a dirty tree: the refusal (exit 1), not 5", out[0] == 1, out)


def installs():
    w = World()
    w.fake_dpkg(None)
    bin_ = os.path.join(w.root, "mybin")
    os.makedirs(bin_)
    link = os.path.join(bin_, "ttt")
    out = w.run("install", "--dir", bin_)
    check("install, absent: link made to this checkout's bin/ttt, exit 0",
          out[0] == 0 and os.path.islink(link) and os.path.realpath(link) == os.path.realpath(w.ttt)
          and "installed" in out[1], out)
    check("install: BIN not in PATH is said, in words that name PATH", "PATH" in out[1], out[1])
    out = w.run("install", "--dir", bin_)
    check("install again: 'already installed', exit 0", out[0] == 0 and "already installed" in out[1], out)
    out = w.run("install", "--dir", bin_, path_extra=os.pathsep + bin_)
    check("install with BIN in PATH: no PATH note",
          out[0] == 0 and "already installed" in out[1] and "PATH" not in out[1] and "not in" not in out[1], out)
    # another link
    other = os.path.join(w.root, "other-ttt")
    open(other, "w").close()
    rm(link)
    os.symlink(other, link)
    out = w.run("install", "--dir", bin_)
    check("another link: exit 1, says what is there, unchanged",
          out[0] == 1 and os.readlink(link) == other and "other-ttt" in out[1] + out[2], out)
    out = w.run("install", "--dir", bin_, "--force")
    check("--force replaces the other link and says what it was",
          out[0] == 0 and os.path.realpath(link) == os.path.realpath(w.ttt) and "other-ttt" in out[1] + out[2], out)
    # a regular file
    rm(link)
    with open(link, "w") as f:
        f.write("mine\n")
    out = w.run("install", "--dir", bin_)
    check("a regular file: exit 1, unchanged",
          out[0] == 1 and open(link).read() == "mine\n" and not os.path.islink(link), out)
    out = w.run("install", "--dir", bin_, "--force")
    check("--force replaces a regular file", out[0] == 0 and os.path.islink(link), out)
    # a folder is never replaced
    rm(link)
    rm(link)
    os.makedirs(link, exist_ok=True)
    out = w.run("install", "--dir", bin_, "--force")
    check("--force does not replace a folder", out[0] == 1 and os.path.isdir(link) and not os.path.islink(link), out)
    # absent --dir folder: not made; default folder: made
    out = w.run("install", "--dir", os.path.join(w.root, "nope"))
    check("--dir with an absent folder: exit 1, folder not made",
          out[0] == 1 and not os.path.exists(os.path.join(w.root, "nope")), out)
    out = w.run("install")
    dl = os.path.join(w.home, ".local", "bin", "ttt")
    check("default folder ~/.local/bin is made, and the link is in it",
          out[0] == 0 and os.path.realpath(dl) == os.path.realpath(w.ttt), out)
    prof = [n for n in os.listdir(w.home) if n.startswith(".") and n != ".local"]
    check("install writes no profile file and no other file in the home", prof == [] and os.listdir(w.home) == [".local"],
          os.listdir(w.home))


def versions():
    w = World()
    w.fake_dpkg(None)
    sha = short(w.co)
    out = w.run("--version")
    check("--version, checkout: 'VERSION (sha)', one line, exit 0",
          out[0] == 0 and out[1].strip() == "1.2.3 (%s)" % sha, out)
    with open(os.path.join(w.co, "VERSION"), "w") as f:
        f.write("1.2.3\n# edit\n")
    out = w.run("--version")
    check("--version, tree with changes: the sha has -dirty",
          out[0] == 0 and out[1].strip() == "1.2.3 (%s-dirty)" % sha, out)
    # package: bin only, no .git, no VERSION; the version is dpkg's
    pkg = tempfile.TemporaryDirectory()
    copy_bin(pkg.name)
    w.fake_dpkg("1.2.3+git202612290000.abcdef1-1homelab1")
    ttt = os.path.join(pkg.name, "bin", "ttt")
    out = w.run("--version", ttt=ttt)
    check("--version, package: dpkg-query's version, exit 0",
          out[0] == 0 and out[1].strip() == "1.2.3+git202612290000.abcdef1-1homelab1", out)
    out = w.run("update", ttt=ttt)
    check("update, package: one line, exit 0, names the package, no git run",
          out[0] == 0 and one_line(out[1]) and "package" in out[1] and "apt" in out[1], out)
    w.log_git()
    out = w.run("update", "--check", ttt=ttt)
    check("update --check, package: the same line, exit 0, and git is never started",
          out[0] == 0 and "package" in out[1] and w.calls() == [], (out, w.calls()))
    out = w.run("install", ttt=ttt)
    check("install, package: says the package did it, exit 0, nothing made",
          out[0] == 0 and "package" in out[1] and not os.path.exists(os.path.join(w.home, ".local")), out)
    # neither: no git, no package
    w.fake_dpkg(None)
    out = w.run("--version", ttt=ttt)
    check("--version, neither checkout nor package, no VERSION file: 'unknown'", out[0] == 0 and out[1].strip() == "unknown", out)
    shutil.copy(os.path.join(w.co, "VERSION"), os.path.join(pkg.name, "VERSION"))
    out = w.run("--version", ttt=ttt)
    check("--version, with a VERSION file and no git: the file's first line",
          out[0] == 0 and out[1].strip() == "1.2.3", out)
    out = w.run("update", ttt=ttt)
    check("update, neither: exit 1, one line", out[0] == 1 and one_line(out[2]), out)
    # a copy inside another repository is not a checkout
    outer = os.path.join(w.root, "outer")
    os.makedirs(outer)
    git(outer, "init", "-q", "-b", "main")
    commit(outer, "a.txt")
    copy_bin(os.path.join(outer, "sub") if os.makedirs(os.path.join(outer, "sub")) is None else "")
    h = git(outer, "rev-parse", "HEAD")
    w.log_git()
    out = w.run("update", ttt=os.path.join(outer, "sub", "bin", "ttt"))
    check("a copy of ttt inside another git repository is not taken for a checkout",
          out[0] == 1 and "not a git checkout" in out[2] and git(outer, "rev-parse", "HEAD") == h
          and not [c for c in w.calls() if "fetch" in c or "merge" in c], (out, w.calls()))


def safety():
    w = World()
    w.fake_dpkg(None)
    w.log_git()
    w.push_commits(2)
    w.run("--version")
    w.run("update", "--check")
    w.run("update")
    calls = w.calls()
    fetches = [c for c in calls if " fetch " in " " + c + " "]
    merges = [c for c in calls if " merge " in " " + c + " "]
    check("update ran a fetch and a merge --ff-only", fetches and merges and all("--ff-only" in c for c in merges), calls)
    miss = [(c, g) for c in calls for g in GUARDS if "-c " + g not in c]
    check("every git call carries hooksPath, fsmonitor, submodule.recurse and ext-protocol flags",
          calls and not miss, miss[:3])
    bare = [re.sub(r"-c \S+", "", c) for c in calls]
    bad = [c for c in bare if re.search(r"\b(reset|stash|clean|rebase|pull|submodule)\b", c)
           or "checkout -f" in c or "--force" in c]
    check("no reset, stash, clean, rebase, pull, submodule or forced checkout", calls and not bad, bad)
    check("no tags fetched", fetches and all("--no-tags" in c for c in fetches), fetches)
    # a post-merge hook from the global hooksPath must not run
    w = World()
    w.fake_dpkg(None)
    hooks = os.path.join(w.root, "hooks")
    os.makedirs(hooks)
    marker = os.path.join(w.root, "hook-ran")
    for name in ("post-merge", "reference-transaction", "post-checkout"):
        p = os.path.join(hooks, name)
        with open(p, "w") as f:
            f.write("#!/bin/sh\necho %s >> '%s'\n" % (name, marker))
        os.chmod(p, 0o755)
    with open(w.gitconfig, "w") as f:
        f.write("[core]\n\thooksPath = %s\n" % hooks)
    # control: the hooks do run for plain git here
    w.push_commits(1)
    git_env = {**os.environ, **GIT_ENV, "GIT_CONFIG_GLOBAL": w.gitconfig, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run([REAL_GIT, "fetch", "-q", "origin"], cwd=w.co, env=git_env)
    ran = os.path.exists(marker)
    if ran:
        os.unlink(marker)
        git(w.co, "reset", "-q", "--hard", "HEAD")
    check("control: a plain git fetch does run the hook (so the next check can fail)", ran, None)
    w.push_commits(1)
    out = w.run("update")
    check("update moved HEAD", out[0] == 0 and short(w.co) == short(w.pusher), out)
    check("no hook of the global hooksPath ran during update", out[0] == 0 and not os.path.exists(marker),
          open(marker).read() if os.path.exists(marker) else None)
    # no device, no key, no config
    check("no key or address from the environment on any stream",
          out[0] == 0 and "SENTINEL-KEY" not in out[1] + out[2] and "192.0.2.1" not in out[1] + out[2], out)
    check("the decoy home is untouched by update", out[0] == 0 and os.listdir(w.home) == [], os.listdir(w.home))
    w = World()
    w.fake_dpkg(None)
    out = w.run("--version")
    check("--version leaves the home and the state folder untouched",
          out[0] == 0 and os.listdir(w.home) == [] and not os.path.exists(w.env["XDG_STATE_HOME"]), os.listdir(w.home))
    src = open(os.path.join(REPO, "bin", "ttt")).read()
    i, j = src.find("tiiny-update.py"), src.find("while [ $# -gt 0 ]")
    check("bin/ttt leaves for tiiny-update.py before the global-flag loop, by exec",
          0 < i < j and re.search(r'exec "\$PY" "\$HERE/tiiny-update.py"', src), (i, j))


def docs():
    w = World()
    w.fake_dpkg(None)
    w.env["COLUMNS"] = "40"
    out = w.run("--help")
    lines = out[1].splitlines()
    check("the index lists update and install, in 40 columns",
          any(re.match(r"\s*update\b", ln) for ln in lines) and any(re.match(r"\s*install\b", ln) for ln in lines)
          and max(map(len, lines)) <= 40, out[1][-600:])
    for cmd in ("update", "install"):
        out = w.run(cmd, "--help")
        check("%s --help works, 40 columns, names its exit codes" % cmd,
              out[0] == 0 and ("ttt " + cmd) in out[1] and max(map(len, out[1].splitlines())) <= 40
              and (cmd != "update" or "5" in out[1]), out)
    out = w.run("__complete", "")
    check("Tab completes update and install", {"update", "install"} <= set(out[1].split()), out[1][:200])
    out = w.run("__complete", "update", "")
    check("Tab completes the update flag", "--check" in out[1].split(), out)
    out = w.run("__complete", "install", "")
    check("Tab completes the install flags", {"--dir", "--force"} <= set(out[1].split()), out)
    man = open(os.path.join(REPO, "docs", "manual.md")).read()
    check("the manual has a section on updating ttt that names exit code 5",
          re.search(r"^#+ Updating ttt", man, re.M) and re.search(r"exit code 5|\b5\b.*behind", man), None)
    check("the README install part names ttt update", "ttt update" in open(os.path.join(REPO, "README.md")).read(), None)


def followups():
    """TTt PR 69 review findings F1, F2, F4, F5: each pins the intent named in its label."""
    # F1: a fetch that succeeds must not leave a stale origin/main to be believed
    for args in (("update", "--check"), ("update",)):
        w = World()
        w.fake_dpkg(None)
        w.push_commits(1)
        other = os.path.join(w.root, "other")
        os.makedirs(other)
        git(other, "init", "-q", "-b", "dev")
        commit(other, "d.txt")
        git(w.root, "clone", "-q", "--bare", other, os.path.join(w.root, "dev-only.git"))
        git(w.co, "fetch", "-q", "origin")           # origin/main is now one commit ahead
        git(w.co, "remote", "set-url", "origin", os.path.join(w.root, "dev-only.git"))
        before = w.head()
        out = w.run(*args)
        check("F1 %s: origin without main exits 1 with one line, not 'behind', HEAD kept" % " ".join(args),
              out[0] == 1 and one_line(out[2]) and "behind" not in out[1] and w.head() == before, out)
    # F5: a tag named origin/main must not change the answer
    w = World()
    w.fake_dpkg(None)
    w.push_commits(1)
    git(w.co, "tag", "origin/main", "HEAD")           # the tag sits on the old commit
    out = w.run("update", "--check")
    check("F5 a tag named origin/main does not hide that the checkout is behind",
          out[0] == 5 and "1 commit behind" in out[1], out)
    out = w.run("update")
    check("F5 update moves to the remote-tracking commit, not the tag's",
          out[0] == 0 and w.head() == git(w.pusher, "rev-parse", "HEAD"), out)
    # F2: an unwritable folder gives one line, never a traceback
    w = World()
    w.fake_dpkg(None)
    probe = os.path.join(w.root, "probe")
    os.makedirs(probe)
    os.chmod(probe, 0o555)
    bites = not os.access(probe, os.W_OK)
    os.chmod(probe, 0o755)
    if not bites:
        print("  skip  F2 read-only folder: chmod 555 does not stop this user (euid %d); not tested" % os.geteuid())
    else:
        ro = os.path.join(w.root, "ro")
        os.makedirs(ro)
        os.chmod(ro, 0o555)
        out = w.run("install", "--dir", ro)
        check("F2 symlink into a read-only folder: exit 1, one line, no traceback",
              out[0] == 1 and one_line(out[2]) and "Traceback" not in out[2], out)
        os.chmod(ro, 0o755)
        with open(os.path.join(ro, "ttt"), "w") as f:
            f.write("mine\n")
        os.chmod(ro, 0o555)
        out = w.run("install", "--dir", ro, "--force")
        check("F2 --force unlink in a read-only folder: exit 1, one line, no traceback, file kept",
              out[0] == 1 and "Traceback" not in out[2] and open(os.path.join(ro, "ttt")).read() == "mine\n"
              and one_line(out[2]), out)
        os.chmod(ro, 0o755)
        os.chmod(w.home, 0o555)                     # default dir ~/.local/bin cannot be made
        out = w.run("install")
        check("F2 makedirs of the default folder under a read-only HOME: exit 1, one line, no traceback",
              out[0] == 1 and one_line(out[2]) and "Traceback" not in out[2], out)
        os.chmod(w.home, 0o755)
    # F4: --version is offered by Tab; the help synopsis matches the usage line
    w = World()
    w.fake_dpkg(None)
    out = w.run("__complete", "-")
    check("F4 Tab on '-' offers --version", "--version" in out[1].split(), out[1][:200])
    out = w.run("update", "--bogus")
    usage_line = out[2].strip()
    check("F4 the update synopsis in help is the usage line",
          usage_line.startswith("usage: ") and usage_line[len("usage: "):] in w.run("update", "--help")[1], (usage_line, out))


GROUPS = {g.__name__: g for g in (update_paths, refusals, check_flag, installs, versions, safety, docs, followups)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed" % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
