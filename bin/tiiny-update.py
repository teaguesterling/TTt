#!/usr/bin/env python3
"""`ttt update`, `ttt install` and `ttt --version`: bin/ttt leaves for here before any
device, key or setting is looked for. See docs/superpowers/specs/2026-12-29-ttt-update-install-design.md.

Exit codes: 0 done or current, 1 refused or failed, 2 usage, 5 `update --check`: behind.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.dirname(HERE)
# Nothing a pull brings in may run during an update: no hook (not even one of a global
# core.hooksPath), no fsmonitor, no submodule step, no ext:: remote.
GUARD = ["-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
         "-c", "submodule.recurse=false", "-c", "protocol.ext.allow=never"]
# The full name: a tag called origin/main must not win over the remote-tracking ref.
REMOTE_MAIN = "refs/remotes/origin/main"
PACKAGE_LINE = ("ttt is installed as a package. Update it with your package tool, "
                "for example: apt install --only-upgrade ttt")


def say(msg, stream=sys.stdout):
    print(msg, file=stream)


def refuse(msg, cmd="update"):
    say("ttt %s: %s" % (cmd, msg), sys.stderr)
    sys.exit(1)


def usage(cmd, text):
    say("usage: ttt %s" % text, sys.stderr)
    sys.exit(2)


def git(*argv, timeout=None):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    try:
        p = subprocess.run(["git", *GUARD, *argv], cwd=ROOT, env=env, capture_output=True,
                           text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        return 124, "", str(e)
    except OSError as e:
        return 127, "", str(e)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def kind():
    """'checkout', 'package' or 'neither'. A checkout is a git tree whose top is ROOT."""
    if os.path.exists(os.path.join(ROOT, ".git")):
        rc, top, _ = git("rev-parse", "--show-toplevel")
        if rc == 0 and os.path.realpath(top) == os.path.realpath(ROOT):
            return "checkout"
    try:
        if subprocess.run(["dpkg-query", "-W", "ttt"], capture_output=True).returncode == 0:
            return "package"
    except OSError:
        pass
    return "neither"


def first_line(path):
    try:
        with open(path) as f:
            return f.readline().strip()
    except OSError:
        return ""


def version(args):
    if args:
        usage("--version", "--version")
    k = kind()
    if k == "checkout":
        v = first_line(os.path.join(ROOT, "VERSION")) or "unknown"
        _, sha, _ = git("rev-parse", "--short=7", "HEAD")
        _, dirty, _ = git("status", "--porcelain", "--untracked-files=no")
        say("%s (%s%s)" % (v, sha, "-dirty" if dirty else ""))
    elif k == "package":
        p = subprocess.run(["dpkg-query", "-W", "-f", "${Version}", "ttt"], capture_output=True, text=True)
        say(p.stdout.strip() or "unknown")
    else:
        say(first_line(os.path.join(ROOT, "VERSION")) or "unknown")


def update(args):
    check = verbose = False
    for a in args:
        if a == "--check":
            check = True
        elif a in ("-v", "--verbose"):
            verbose = True
        else:
            usage("update", "update [--check] [-v]")
    k = kind()
    if k == "package":
        say(PACKAGE_LINE)
        return
    if k == "neither":
        refuse("not a git checkout and not a package install. Nothing to update.")
    if os.stat(ROOT).st_uid != os.geteuid():
        refuse("this checkout is not yours. Update it as its owner.")
    if git("remote", "get-url", "origin")[0] != 0:
        refuse("this checkout has no remote named origin.")
    if git("symbolic-ref", "-q", "HEAD")[0] != 0:
        refuse("HEAD is not on a branch. Check out a branch first.")
    if git("status", "--porcelain", "--untracked-files=no")[1]:
        refuse("tracked files have changes. Commit or restore them, then run it again.")
    # An explicit refspec: a remote with no main fails here, and the old ref is never believed.
    rc, _, err = git("fetch", "--no-tags", "-q", "origin", "+refs/heads/main:" + REMOTE_MAIN, timeout=60)
    if rc != 0 and "couldn't find remote ref" in err:
        refuse("origin has no branch main.")
    if rc != 0:
        # git's text can hold the remote URL, and a URL can hold a token: not printed by default.
        if verbose:
            say(err, sys.stderr)
        refuse("fetch failed (git exit %d). Check the network and the remote." % rc)
    rc, new, _ = git("rev-parse", "--verify", "-q", REMOTE_MAIN)
    if rc != 0:
        refuse("origin has no branch main.")
    old = git("rev-parse", "HEAD")[1]
    short = lambda s: git("rev-parse", "--short=7", s)[1]
    if old == new:
        say("%s (%s)" % ("current" if check else "already current", short("HEAD")))
        return
    if git("merge-base", "--is-ancestor", old, new)[0] != 0:
        refuse("this branch has commits that main lacks. Merge or rebase by hand.")
    n = int(git("rev-list", "--count", "HEAD.." + REMOTE_MAIN)[1])
    subjects = git("log", "--reverse", "--format=%s", "HEAD.." + REMOTE_MAIN)[1].splitlines()
    if check:
        say("%d commit%s behind origin/main" % (n, "" if n == 1 else "s"))
    else:
        rc, _, err = git("merge", "--ff-only", "-q", REMOTE_MAIN)
        if rc != 0:
            if verbose:
                say(err, sys.stderr)
            refuse("git could not fast-forward (is an untracked file in the way?). Nothing changed.")
        say("%s -> %s" % (short(old), short("HEAD")))
    for s in subjects[:20]:
        say("  " + s)
    if n > 20:
        say("  ... and %d more" % (n - 20))
    if check:
        sys.exit(5)


def install(args):
    force, bindir, i = False, None, 0
    while i < len(args):
        if args[i] == "--force":
            force = True
        elif args[i] == "--dir" and i + 1 < len(args):
            i += 1
            bindir = args[i]
        else:
            usage("install", "install [--dir DIR] [--force]")
        i += 1
    k = kind()
    if k == "package":
        say("ttt install: the package already put ttt in the PATH.")
        return
    if k == "neither":
        refuse("not a git checkout and not a package install. Nothing to link.", "install")
    default = bindir is None
    bindir = os.path.abspath(os.path.expanduser(bindir or "~/.local/bin"))
    if not os.path.isdir(bindir):
        if not default:
            refuse("the folder %s is absent." % bindir, "install")
        try:
            os.makedirs(bindir)
        except OSError as e:
            refuse("cannot make %s: %s." % (bindir, e.strerror), "install")
    if os.stat(bindir).st_uid != os.geteuid():
        refuse("%s is not yours." % bindir, "install")
    link, target = os.path.join(bindir, "ttt"), os.path.join(os.path.realpath(ROOT), "bin", "ttt")
    if os.path.lexists(link):
        if os.path.islink(link) and os.path.realpath(link) == os.path.realpath(target):
            say("already installed: %s -> %s" % (link, target))
            note(bindir)
            return
        what = ("a link to %s" % os.readlink(link)) if os.path.islink(link) else "a folder" if os.path.isdir(link) else "a file"
        if os.path.isdir(link) and not os.path.islink(link):
            refuse("%s is a folder; ttt does not replace a folder." % link, "install")
        if not force:
            refuse("%s is %s. Use --force to replace it." % (link, what), "install")
        say("replacing %s (it was %s)" % (link, what))
        try:
            os.unlink(link)
        except OSError as e:
            refuse("cannot replace %s: %s." % (link, e.strerror), "install")
    try:
        os.symlink(target, link)
    except OSError as e:
        refuse("cannot link in %s: %s." % (bindir, e.strerror), "install")
    say("installed: %s -> %s" % (link, target))
    note(bindir)


def note(bindir):
    real = os.path.realpath(bindir)
    if not any(p and os.path.realpath(p) == real for p in os.environ.get("PATH", "").split(os.pathsep)):
        say("note: %s is not in your PATH. Add it in your shell profile." % bindir)


if __name__ == "__main__":
    cmd, rest = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    {"update": update, "install": install, "--version": version}[cmd](rest)
