#!/usr/bin/env python3
"""`packaging/build-deb.sh`: the .deb is built from a clean commit, is the same
bytes for the same commit, holds what ttt needs and nothing of the site, and the
installed layout runs `ttt` from a read-only folder through a link.

    python3 tests/test_deb_build.py

Hermetic: the script is run on a throwaway git repo that holds a copy of this
tree at one fixed commit time. `ttt` runs only from an unpacked package, against
a fake device on loopback, with a throwaway $HOME and the local router port
refused. It needs dpkg-deb and git.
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
from fakedevice import CHAT, FakeDevice  # noqa: E402

REPO = os.environ.get("TTT_REPO") or os.path.dirname(HERE)
SCRIPT = os.path.join("packaging", "build-deb.sh")

passed = failed = 0


def check(intent, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print("  ok    %s" % intent)
    else:
        failed += 1
        print("  FAIL  %s\n        %s" % (intent, repr(detail)[:600]))


GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def run(argv, cwd=None, env=None, **kw):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(argv, cwd=cwd, env=e, capture_output=True, text=True, **kw)


def git(repo, *args, when="2026-01-02T03:04:05+00:00"):
    return run(["git", "-C", repo, *args],
               env=dict(GIT_ENV, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when))


def make_repo(root, when="2026-01-02T03:04:05+00:00"):
    """A git repo with a copy of this tree (tracked and new files, not ignored ones)."""
    repo = os.path.join(root, "repo")
    os.makedirs(repo)
    listed = run(["git", "-C", REPO, "ls-files", "-co", "--exclude-standard", "-z"]).stdout
    for rel in filter(None, listed.split("\0")):
        src = os.path.join(REPO, rel)
        if not os.path.isfile(src):
            continue
        dst = os.path.join(repo, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst, follow_symlinks=False)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "tree", when=when)
    return repo


def build(repo, outdir, **env):
    return run(["bash", os.path.join(repo, SCRIPT), outdir], cwd=repo, env=env)


def field(deb, name):
    r = run(["dpkg-deb", "-f", deb, name])
    return r.stdout.strip()


def listing(deb):
    r = run(["dpkg-deb", "-c", deb])
    return r.stdout.splitlines()


def files(deb):
    """path -> (mode string, owner) for each member, './' and link targets removed."""
    out = {}
    for line in listing(deb):
        cols = line.split(None, 5)
        path = cols[5].split(" -> ")[0]
        out[path.lstrip("./").rstrip("/")] = (cols[0], cols[1])
    return out


def sha256(path):
    return run(["sha256sum", path]).stdout.split()[0]


# --------------------------------------------------------------------------
def refusals(tmp):
    print("== the script refuses what it cannot build cleanly ==")
    repo = make_repo(os.path.join(tmp, "a"))
    out = os.path.join(tmp, "a", "out")
    os.makedirs(out)
    with open(os.path.join(repo, "bin", "ttt"), "a") as f:
        f.write("# local edit\n")
    r = build(repo, out)
    check("a dirty tree is refused, with a message, and leaves nothing in OUTDIR",
          r.returncode != 0 and "dirty" in r.stderr and not os.listdir(out), (r.returncode, r.stderr, os.listdir(out)))
    git(repo, "checkout", "--", "bin/ttt")
    with open(os.path.join(repo, "stray.txt"), "w") as f:
        f.write("x\n")
    r = build(repo, out)
    check("an untracked file is a dirty tree too (git archive would hide it)",
          r.returncode != 0 and not os.listdir(out), (r.returncode, r.stderr))
    os.unlink(os.path.join(repo, "stray.txt"))
    r = build(repo, os.path.join(tmp, "a", "no-such-folder"))
    check("a missing OUTDIR is refused", r.returncode != 0 and "no such folder" in r.stderr, r.stderr)
    r = run(["bash", os.path.join(repo, SCRIPT)], cwd=repo)
    check("no argument prints the usage and fails", r.returncode != 0 and "usage" in r.stderr, r.stderr)


def package_shape(tmp):
    print("== what the package is ==")
    repo = make_repo(os.path.join(tmp, "b"))
    out = os.path.join(tmp, "b", "out")
    os.makedirs(out)
    r = build(repo, out)
    lines = r.stdout.strip().splitlines()
    check("the build succeeds and prints one line: sha256 and path", r.returncode == 0 and len(lines) == 1, (r.returncode, r.stderr, r.stdout))
    if r.returncode != 0 or not lines:
        return None
    digest, deb = lines[0].split(None, 1)
    sha = git(repo, "rev-parse", "--short=7", "HEAD").stdout.strip()
    with open(os.path.join(REPO, "VERSION")) as f:
        base = f.read().strip()
    want = "%s+git202601020304.%s-1homelab1" % (base, sha)
    check("the printed sha256 is the file's own", digest == sha256(deb), (digest, sha256(deb)))
    check("the file is OUTDIR/ttt_<version>_all.deb and OUTDIR holds nothing else",
          deb == os.path.join(out, "ttt_%s_all.deb" % want) and os.listdir(out) == [os.path.basename(deb)],
          (deb, os.listdir(out)))
    check("Version is VERSION + git UTC commit time + short sha + -1homelab1", field(deb, "Version") == want, field(deb, "Version"))
    check("Package ttt, Architecture all", field(deb, "Package") == "ttt" and field(deb, "Architecture") == "all")
    # The floor is what pysafe.sh refuses below; the package must say the same.
    with open(os.path.join(REPO, "bin", "pysafe.sh")) as f:
        m = re.search(r"version_info < \((\d+), (\d+)\)", f.read())
    floor = "%s.%s" % m.groups()
    depends = field(deb, "Depends")
    check("Depends: bash and python3 at the floor pysafe.sh enforces, and nothing else",
          depends == "bash, python3 (>= %s)" % floor, (depends, floor))
    check("curl is recommended; the optional parts are suggested, and none is a hard dependency",
          "curl" in field(deb, "Recommends") and all(p in field(deb, "Suggests") for p in ("ffmpeg", "zenity", "python3-tk"))
          and not re.search(r"ffmpeg|zenity|python3-tk|fastmcp|lackpy|duckdb", depends), (field(deb, "Recommends"), field(deb, "Suggests")))
    # Installed-Size from the file sizes only (not disk blocks): each regular file
    # rounded up to 1 KiB, plus 1 for each folder and link, DEBIAN not counted.
    kib = 0
    for ln in listing(deb):
        cols = ln.split(None, 5)
        kib += -(-int(cols[2]) // 1024) if cols[0][0] == "-" else 1
    check("Installed-Size is computed from the file sizes, not from disk blocks",
          field(deb, "Installed-Size") == str(kib), (field(deb, "Installed-Size"), kib))
    names = run(["sh", "-c", "ar t %s" % deb]).stdout.split()
    control = run(["sh", "-c", "dpkg-deb -e %s %s/ctl && ls %s/ctl" % (deb, tmp, tmp)]).stdout.split()
    check("no maintainer script", not {"preinst", "postinst", "prerm", "postrm"} & set(control), control)
    check("md5sums are there", "md5sums" in control, control)
    member = files(deb)
    check("/usr/bin/ttt is a link to the real file under /usr/lib/ttt",
          member.get("usr/bin/ttt", ("",))[0].startswith("l")
          and "usr/lib/ttt/bin/ttt" in [ln.split(" -> ")[0].split()[-1].lstrip(".") for ln in listing(deb) if "usr/lib/ttt/bin/ttt" in ln][0].lstrip("/"),
          [ln for ln in listing(deb) if "usr/bin" in ln])
    check("the link is relative, so an unpacked tree runs from anywhere",
          any(re.search(r"usr/bin/ttt -> \.\./lib/ttt/bin/ttt$", ln) for ln in listing(deb)), listing(deb)[:6])
    need = ["usr/lib/ttt/bin/ttt", "usr/lib/ttt/bin/pysafe.sh", "usr/lib/ttt/bin/tiinylib.py", "usr/lib/ttt/bin/tiiny-help.py",
            "usr/lib/ttt/bin/config-keys.tsv", "usr/lib/ttt/share/agents/code.md", "usr/lib/ttt/share/agents/librarian.md",
            "usr/lib/ttt/examples/duckeye-card.md", "usr/share/doc/ttt/copyright"]
    check("the core scripts, the agents and the card are in", all(n in member for n in need), [n for n in need if n not in member])
    left_out = ("device-watch.sh", "pick-device-ip.sh", "woollamad-run.sh", "tiiny-embedder-watchdog.sh",
                "tiiny-import-model.sh", "tiiny-unlock.sh", "tiiny-device", "resolve-device-ip.py", "discover.py")
    check("the workstation and daemon scripts are left out", not [n for n in member if os.path.basename(n) in left_out],
          [n for n in member if os.path.basename(n) in left_out])
    check("launcher, wine, litinf, deploy and tests are left out; of docs only tutorial.md ships",
          not [n for n in member if re.match(r"(usr/lib/ttt/)?(launcher|wine|litinf|deploy|tests)(/|$)", n)]
          and sorted(n for n in member if re.match(r"(usr/lib/ttt/)?docs/.", n)) == ["usr/lib/ttt/docs/tutorial.md"],
          sorted(n for n in member if re.match(r"(usr/lib/ttt/)?docs/", n)))
    check("no __pycache__, no .git, no virtualenv", not [n for n in member if re.search(r"__pycache__|\.git|\.venv|\.pyc$", n)])
    bad = [n for n, (mode, owner) in member.items()
           if owner != "root/root" or (mode[0] == "-" and mode[1:] not in ("rwxr-xr-x", "rw-r--r--")) or (mode[0] == "d" and mode[1:] != "rwxr-xr-x")]
    check("every member is root:root, files 0755 or 0644, folders 0755", not bad, bad[:5])
    tracked = run(["git", "-C", repo, "ls-tree", "-r", "HEAD", "--", "bin", "share", "examples/duckeye-card.md", "docs/tutorial.md"]).stdout.splitlines()
    execbit = {"usr/lib/ttt/" + ln.split("\t")[1]: ln.split()[0] == "100755" for ln in tracked}
    wrong = [n for n, x in execbit.items() if n in member and (member[n][0] == "-rwxr-xr-x") != x]
    check("a file is executable exactly when git says so, and bin/ttt is", not wrong and member["usr/lib/ttt/bin/ttt"][0] == "-rwxr-xr-x", wrong)
    gone = [n for n in execbit if n not in member and os.path.basename(n) not in left_out]
    check("every tracked file under bin/, share/, examples/duckeye-card.md and docs/tutorial.md is in the package unless it is named in the left-out list", not gone, gone)
    check("the package holds no file that git does not track there", not [n for n in member if n.startswith("usr/lib/ttt/") and not n.endswith("/") and member[n][0][0] == "-" and n not in execbit], [n for n in member if n.startswith("usr/lib/ttt/") and member[n][0][0] == "-" and n not in execbit])
    check("no member is named like a login, token or vendor config file",
          not [n for n in member if re.search(r"auth|token|\.json$|\.env$|\.toml$|credential", os.path.basename(n))], list(member))
    return repo, out, deb, member


def no_site_detail(tmp, deb):
    print("== nothing of the site is in the package ==")
    root = os.path.join(tmp, "x")
    os.makedirs(root)
    run(["dpkg-deb", "-x", deb, root])
    run(["dpkg-deb", "-e", deb, os.path.join(root, "CONTROL")])
    pat = r"/home/|/srv/|/sl/|/opt/spack|spack|\.spack|/root/|/Users/|homelab\.|ssh-|BEGIN [A-Z ]*PRIVATE|ghp_[A-Za-z0-9]|sk-[A-Za-z0-9]{10}"
    hits = run(["grep", "-rIEn", "--exclude-dir=CONTROL", "--exclude=copyright", pat, root]).stdout.splitlines()
    check("no home path, shared folder, Spack path, key or token in any file (the control field 'homelab1' in Version is the only site word)",
          not hits, hits[:8])
    ctl = run(["grep", "-rIEn", r"/home/|/srv/|spack|teague", os.path.join(root, "CONTROL", "control")]).stdout
    check("no personal name or path in the control file", not ctl, ctl)
    named = run(["grep", "-rIliE", "teague|sterling", "--exclude-dir=CONTROL", root]).stdout.split()
    check("a personal name is in the licence text only, which MIT requires",
          [os.path.relpath(p, root) for p in named] == ["usr/share/doc/ttt/copyright"], named)
    other = run(["grep", "-rIn", "--exclude-dir=CONTROL", "-E", "[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+", os.path.join(root, "usr")]).stdout.splitlines()
    pub = [ln for ln in other if not re.search(r"127\.0\.0\.1|0\.0\.0\.0|172\.20\.19\.\d+|192\.168\.\d+\.\d+", ln)]
    check("no address except the vendor's fixed ones and loopback", not pub, pub[:5])


def empty_file(tmp):
    print("== one size rule: a file is its size rounded up to 1 KiB (empty is 0), a folder or link is 1 ==")
    repo = make_repo(os.path.join(tmp, "e"))
    os.makedirs(os.path.join(repo, "share", "empty-dir-test"), exist_ok=True)
    open(os.path.join(repo, "share", "empty-dir-test", "empty"), "w").close()
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "empty file")
    out = os.path.join(tmp, "e", "out")
    os.makedirs(out)
    r = build(repo, out)
    deb = r.stdout.split(None, 1)[1].strip() if r.returncode == 0 and r.stdout.strip() else None
    if not deb:
        check("the build with an empty file succeeds", False, (r.returncode, r.stderr))
        return
    rows = [ln.split(None, 5) for ln in listing(deb)]
    kib = sum(-(-int(c[2]) // 1024) if c[0][0] == "-" else 1 for c in rows)
    has = [c for c in rows if c[0][0] == "-" and int(c[2]) == 0 and c[5].endswith("empty-dir-test/empty")]
    check("an empty regular file counts 0 in Installed-Size, as the test counts it",
          bool(has) and field(deb, "Installed-Size") == str(kib), (field(deb, "Installed-Size"), kib, bool(has)))


def maintainer(tmp):
    print("== the maintainer line comes from the environment ==")
    repo = make_repo(os.path.join(tmp, "m"))
    out = os.path.join(tmp, "m", "out")
    os.makedirs(out)
    r = build(repo, out)
    deb = r.stdout.split()[-1]
    m = field(deb, "Maintainer")
    check("the default is neutral: no name from this machine", re.fullmatch(r"[A-Za-z ]+ <[^@ ]+@example\.invalid>", m)
          and os.environ.get("USER", "-") not in m, m)
    for bad in ("", "a <a@example.invalid>\nInstalled-Size: 1", "a <a@example.invalid>\rX: y"):
        left = set(os.listdir(out))
        r = build(repo, out, TTT_DEB_MAINTAINER=bad)
        check("a maintainer that is empty or holds a newline or carriage return is refused (%r)" % bad[:12],
              r.returncode != 0 and "TTT_DEB_MAINTAINER" in r.stderr and set(os.listdir(out)) == left, (r.returncode, r.stderr))
    os.unlink(deb)
    r = build(repo, out, TTT_DEB_MAINTAINER="Pack Ager <pack@example.invalid>")
    deb = r.stdout.split()[-1]
    check("TTT_DEB_MAINTAINER sets it", field(deb, "Maintainer") == "Pack Ager <pack@example.invalid>", field(deb, "Maintainer"))


def repeatable(tmp):
    print("== the same commit gives the same bytes ==")
    repo = make_repo(os.path.join(tmp, "r"))
    sums = []
    for i, extra in enumerate(({}, {"TZ": "Asia/Tokyo", "LC_ALL": "C", "TMPDIR": os.path.join(tmp, "r")}, {"SOURCE_DATE_EPOCH": "1"})):
        out = os.path.join(tmp, "r", "out%d" % i)
        os.makedirs(out)
        r = build(repo, out, **extra)
        sums.append(r.stdout.split()[0] if r.returncode == 0 else r.stderr)
    check("twice, with another time zone, locale and TMPDIR, the sha256 is equal", sums[0] == sums[1] and len(sums[0]) == 64, sums)
    check("a SOURCE_DATE_EPOCH from outside does not change the bytes (the commit time rules)", sums[0] == sums[2], sums)
    out = os.path.join(tmp, "r", "out5")
    os.makedirs(out)
    cpu = str(min(os.sched_getaffinity(0)))  # a job may not have CPU 0
    r = run(["taskset", "-c", cpu, "bash", os.path.join(repo, SCRIPT), out], cwd=repo)
    one = r.stdout.split()[0] if r.returncode == 0 and r.stdout.split() else None
    check("on one CPU (%s) the bytes are the same as on all of them" % cpu, one == sums[0], (r.returncode, r.stdout, r.stderr))
    full = git(repo, "rev-parse", "HEAD").stdout.strip()
    built = r.stdout.split(None, 1)[1].strip() if one else None
    check("the sha in the version is the first 7 characters of the full sha",
          bool(built) and ("." + full[:7] + "-1homelab1") in field(built, "Version"), (full, built))
    old = os.umask(0o077)
    try:
        out = os.path.join(tmp, "r", "out3")
        os.makedirs(out)
        r = build(repo, out)
    finally:
        os.umask(old)
    check("a strict umask does not change the bytes either", r.returncode == 0 and r.stdout.split()[0] == sums[0], r.stdout)
    with open(os.path.join(repo, "VERSION"), "a"):
        pass
    git(repo, "commit", "-q", "--allow-empty", "-m", "later", when="2026-01-02T03:05:05+00:00")
    out = os.path.join(tmp, "r", "out4")
    os.makedirs(out)
    r = build(repo, out)
    new = r.stdout.split(None, 1)[1].strip()
    old_deb = [os.path.join(tmp, "r", "out0", n) for n in os.listdir(os.path.join(tmp, "r", "out0"))][0]
    cmp = run(["dpkg", "--compare-versions", field(new, "Version"), "gt", field(old_deb, "Version")])
    check("a later commit compares higher under dpkg, so it upgrades", cmp.returncode == 0, (field(new, "Version"), field(old_deb, "Version")))


class Home:
    def __init__(self, root):
        self.root = root
        os.makedirs(os.path.join(root, "guard"))
        with open(os.path.join(root, "guard", "sitecustomize.py"), "w") as f:
            f.write("import socket\n_c = socket.socket.connect\n"
                    "def connect(self, a):\n"
                    "    if isinstance(a, tuple) and (a[1] == 47600 or a[0] == '172.20.19.89'):\n"
                    "        raise ConnectionRefusedError('blocked by the test')\n"
                    "    return _c(self, a)\n"
                    "socket.socket.connect = connect\n")

    def env(self, dev):
        keep = {k: v for k, v in os.environ.items() if not k.startswith(("TIINY_", "TTT_", "XDG_")) and not k.lower().endswith("_proxy")}
        keep.update({"HOME": self.root, "XDG_RUNTIME_DIR": self.root, "PYTHONPATH": os.path.join(self.root, "guard"),
                     "TIINY_HOST": dev.addr, "TIINY_AUTH_HOST": dev.addr, "TIINY_MGMT": "http://%s/api/v1" % dev.addr,
                     "TIINY_AUTH_KEY": dev.key})
        return keep


def installed_layout(tmp, deb):
    print("== the unpacked package runs, from a read-only folder, through its link ==")
    root = os.path.join(tmp, "u")
    os.makedirs(root)
    run(["dpkg-deb", "-x", deb, root])
    before = sorted(os.path.join(d, n) for d, _, fs in os.walk(root) for n in fs)
    for d, ds, fs in os.walk(root):
        for n in ds + fs:
            p = os.path.join(d, n)
            if not os.path.islink(p):
                os.chmod(p, os.stat(p).st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
    home = Home(os.path.join(tmp, "home"))
    dev = FakeDevice(key="fake-key", running=[CHAT], reply="from the package").start()
    ttt = os.path.join(root, "usr", "bin", "ttt")
    env = home.env(dev)
    env["PATH"] = "/usr/bin:/bin"  # no host squackit, tiiny or fastmcp python
    r = run([ttt, "--help"], cwd=home.root, env=env, timeout=30)
    check("ttt --help works from the unpacked tree", r.returncode == 0 and "task commands" in r.stdout, (r.returncode, r.stderr[-300:]))
    r = run([ttt, "prompt", "hi"], cwd=home.root, env=env, timeout=30, stdin=subprocess.DEVNULL)
    check("a real command reaches the fake device and prints its answer",
          r.returncode == 0 and "from the package" in r.stdout and dev.requests, (r.returncode, r.stdout, r.stderr[-300:]))
    r = run([ttt, "ask", "--code", "x"], cwd=home.root, env=env, timeout=30, stdin=subprocess.DEVNULL)
    check("a part that is not installed is said, with exit 3, not a trace",
          r.returncode == 3 and "needs" in r.stderr and "Traceback" not in r.stderr, (r.returncode, r.stderr[-300:]))
    r = run([ttt, "tutorial"], cwd=home.root, env=env, timeout=30, stdin=subprocess.DEVNULL)
    step1 = re.search(r"^## 1\. (.+)$", open(os.path.join(REPO, "docs", "tutorial.md")).read(), re.M).group(1).strip()
    check("`ttt tutorial` prints step 1 from the package, exit 0, no network and no git checkout",
          r.returncode == 0 and step1 in r.stdout, (r.returncode, r.stdout[:200], r.stderr[-300:]))
    r = run([ttt, "tutorial", "--mock"], cwd=home.root, env=env, timeout=30, stdin=subprocess.DEVNULL)
    check("`ttt tutorial --mock` says the mock device is in the git checkout only, exit 3, no trace",
          r.returncode == 3 and "git checkout" in r.stderr and len(r.stderr.strip().splitlines()) == 1 and "Traceback" not in r.stderr,
          (r.returncode, r.stderr[-300:]))
    r = run([ttt, "image", "x"], cwd=home.root, env=env, timeout=30, stdin=subprocess.DEVNULL)
    check("the vendor CLI missing is said, with exit 3", r.returncode == 3 and "tiiny" in r.stderr and "Traceback" not in r.stderr,
          (r.returncode, r.stderr[-300:]))
    after = sorted(os.path.join(d, n) for d, _, fs in os.walk(root) for n in fs)
    check("running wrote nothing beside its own files (read-only tree, no __pycache__)", before == after, set(after) ^ set(before))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        refusals(tmp)
        built = package_shape(tmp)
        if built:
            repo, out, deb, member = built
            no_site_detail(tmp, deb)
            installed_layout(tmp, deb)
        empty_file(tmp)
        maintainer(tmp)
        repeatable(tmp)
        # read-only files in the unpacked tree stop the folder from being removed
        for d, ds, fs in os.walk(tmp):
            for n in ds:
                try:
                    os.chmod(os.path.join(d, n), 0o755)
                except OSError:
                    pass
    print("\n%d passed, %d failed" % (passed, failed))
    sys.exit(1 if failed else 0)


main()
