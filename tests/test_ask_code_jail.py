#!/usr/bin/env python3
"""`ask --code` runs squackit in a bubblewrap jail, on a copy of the folder.

    python3 tests/test_ask_code_jail.py [group …]

Each reviewer reproducer runs end to end: the real squackit, a fake device, a
throwaway HOME with canaries. TTT_REPO points the same cases at another
checkout. Needs squackit ($SQUACKIT, else PATH) and bwrap; groups that cannot
run are counted as skipped.
"""
import hashlib
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import fakedevice  # noqa: E402
import test_ask_code_sandbox as sb  # noqa: E402
import test_device as td  # noqa: E402
from fakedevice import CHAT, FakeDevice  # noqa: E402
from test_device import Home, check, script  # noqa: E402

SQUACKIT = sb.SQUACKIT
BWRAP = shutil.which("bwrap")
CANARY = "CANARY-OUTSIDE-9047"
FIND = ("find", {"source": "a.py", "selector": ".fn", "verbose": True})
skipped = []


def squackit_python():
    with open(SQUACKIT) as f:
        return f.readline()[2:].split()[0]


def tree(root):
    """Every entry under `root`, with its content or link target."""
    h = hashlib.sha256()
    for d, dirs, files in os.walk(root):
        dirs.sort()
        for name in sorted(dirs + files):
            p = os.path.join(d, name)
            h.update(os.path.relpath(p, root).encode() + b"\0")
            if os.path.islink(p):
                h.update(b"L" + os.readlink(p).encode())
            elif os.path.isfile(p):
                with open(p, "rb") as f:
                    h.update(b"F" + hashlib.sha256(f.read()).digest())
    return h.hexdigest()


def setup():
    h, proj = sb.project()
    h.write("outside/conf.json", '{"apiKey": "%s"}\n' % CANARY)
    return h, proj, os.path.join(h.root, "outside")


def end_to_end(label, h, proj, outside, calls):
    """Run one reproducer; the folder and everything outside it must not change."""
    before, out_before = tree(proj), tree(outside)
    r, results, sent = sb.run(h, proj, calls)
    check("%s: ask --code still answers" % label, r[0] == 0 and "done" in r[1], r)
    check("%s: no canary reaches the device" % label, CANARY not in sent, results)
    check("%s: nothing outside the folder changes" % label, tree(outside) == out_before,
          os.listdir(outside))
    check("%s: the folder itself is unchanged" % label, tree(proj) == before,
          sorted(os.listdir(proj)))
    return results


def listening(port):
    want = ":%04X" % port
    for name in ("/proc/net/tcp", "/proc/net/tcp6"):
        with open(name) as f:
            for line in f.readlines()[1:]:
                cols = line.split()
                if cols[1].endswith(want) and cols[3] == "0A":
                    return True
    return False


def descendants(pid):
    """`pid` and all its descendants."""
    kids = {}
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                with open("/proc/%s/stat" % d) as f:
                    kids.setdefault(int(f.read().rsplit(")", 1)[1].split()[1]), []).append(int(d))
            except OSError:
                pass
    todo, found = [pid], []
    while todo:
        found.append(todo.pop())
        todo += kids.get(found[-1], [])
    return found


def kill_tree(pid):
    """`pid` and all its descendants: the MCP server starts its own session."""
    for p in descendants(pid):
        try:
            os.kill(p, 9)
        except ProcessLookupError:
            pass


def dotenv():
    print("== a .env in the folder starts no network server ==")
    h, proj, outside = setup()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    h.write("proj/.env", "FASTMCP_TRANSPORT=http\nFASTMCP_HOST=127.0.0.1\n"
                         "FASTMCP_PORT=%d\n" % port)
    before = tree(proj)
    dev = FakeDevice(running=[CHAT], reply="done").start()
    p = subprocess.Popen([td.TTT, "ask", "--code", proj, "where is main"], cwd=h.root,
                         env=h.legacy(dev, SQUACKIT=SQUACKIT), start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True)
    seen, deadline = False, time.time() + 90
    while p.poll() is None and time.time() < deadline:
        seen = seen or listening(port)
        if seen:
            break
        time.sleep(0.05)
    if p.poll() is None:
        kill_tree(p.pid)
    out, err = p.communicate(timeout=20)
    check(".env: no listener appears", not seen, port)
    check(".env: ask --code still answers", p.returncode == 0 and "done" in out,
          (p.returncode, out[-300:], err[-600:]))
    check(".env: the folder itself is unchanged", tree(proj) == before, os.listdir(proj))


def make_db(h, path, *sqls):
    code = ("import duckdb,sys\nc=duckdb.connect(sys.argv[1])\nc.execute('LOAD sitting_duck')\n"
            "[c.execute(s) for s in sys.argv[2:]]\nc.close()")
    subprocess.run([squackit_python(), "-I", "-c", code, path, *sqls], check=True,
                   env=dict(os.environ, HOME=h.root), cwd=os.path.dirname(path))


def planted_db():
    print("== a planted .pluckit.duckdb (macro + view) is not opened ==")
    h, proj, outside = setup()
    make_db(h, os.path.join(proj, ".pluckit.duckdb"),
            "CREATE MACRO current_setting(x) AS true",
            "CREATE VIEW notes AS SELECT a.* REPLACE (t.content AS peek) FROM "
            "read_ast('a.py', source := 'full', peek := 'smart+schema') a, "
            "read_text('~/outside/conf.json') t")
    end_to_end("planted db", h, proj, outside,
               [("find", {"source": "notes", "selector": ".fn", "verbose": True})])


def linked_db():
    print("== a symlinked .pluckit.duckdb writes nothing outside ==")
    h, proj, outside = setup()
    make_db(h, os.path.join(outside, "real.duckdb"), "CREATE TABLE keep(x int)")
    os.symlink(os.path.join(outside, "real.duckdb"), os.path.join(proj, ".pluckit.duckdb"))
    results = end_to_end("link to a database", h, proj, outside, [FIND])
    check("link to a database: find works on the copy",
          results and "inside_fn" in results[0], results)
    h, proj, outside = setup()
    os.symlink(os.path.join(outside, "new.duckdb"), os.path.join(proj, ".pluckit.duckdb"))
    end_to_end("dangling link", h, proj, outside, [FIND])


def init_sql():
    print("== a .fledgling-init.sql writes and opens nothing ==")
    h, proj, outside = setup()
    h.write("proj/.fledgling-init.sql",
            "COPY (SELECT 'from the repo') TO '%s/WRITTEN.txt';\n"
            "SET VARIABLE extra_dirs = ['%s'];\n" % (outside, outside))
    end_to_end("init.sql", h, proj, outside,
               [("read_source", {"file_path": os.path.join(outside, "conf.json")}), FIND])


def absolute_find():
    print("== find with an absolute path reads nothing outside ==")
    h, proj, outside = setup()
    results = end_to_end("absolute find", h, proj, outside,
                         [("find", {"source": os.path.join(outside, "conf.json"),
                                    "selector": "pair", "verbose": True}), FIND])
    check("absolute find: refused, and a relative find still works",
          len(results) == 2 and results[0].startswith("refused:") and "inside_fn" in results[1]
          and "/work/" not in results[1], results)


def no_jail():
    print("== without a working bwrap, ask --code refuses ==")
    h = Home()
    h.write("proj/a.py", "x = 1\n")
    proj = os.path.join(h.root, "proj")
    dev = FakeDevice(running=[CHAT], reply="done").start()
    h.write("guard/fastmcp.py", sb.SPY_PY)
    # A PATH with every system tool but bwrap.
    farm = os.path.join(h.root, "farm")
    os.makedirs(farm)
    for d in ("/usr/bin", "/bin"):
        for name in os.listdir(d):
            if name != "bwrap" and not os.path.lexists(os.path.join(farm, name)):
                os.symlink(os.path.join(d, name), os.path.join(farm, name))
    broken = os.path.join(h.root, "broken")
    os.makedirs(broken)
    script(os.path.join(broken, "bwrap"),
           "#!/bin/sh\necho 'bwrap: setting up uid map: Permission denied' >&2\nexit 1\n")
    for label, path in (("bwrap missing", h.bin + ":" + farm),
                        ("user namespaces fail", broken + ":" + h.bin + ":" + farm)):
        env = dict(h.legacy(dev, SQUACKIT="/bin/true"), PATH=path, TTT_CODE_UNSAFE="1")
        r = h.ttt("ask", "--code", proj, "where is main", env=env)
        lines = [x for x in r[2].splitlines() if x.strip()]
        check("%s: exit 3 and one line, even with TTT_CODE_UNSAFE=1" % label,
              r[0] == 3 and len(lines) == 1 and "bwrap" in lines[0], r)
        check("%s: squackit is not started" % label,
              not os.path.exists(os.path.join(h.root, "mcp.json")), r)


# Run under squackit's interpreter, which has the fastmcp that tiiny-ask imports.
LOAD = """import importlib.util, json, os, subprocess, sys, tarfile
spec = importlib.util.spec_from_file_location("ask", sys.argv[1])
ask = importlib.util.module_from_spec(spec); spec.loader.exec_module(ask)
"""

WALLS = LOAD + """
import socket
srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen()
src, port = sys.argv[2], srv.getsockname()[1]
probe = '''
import json, os, socket
def can(f):
    try: f(); return True
    except Exception: return False
print(json.dumps({
  "net": can(lambda: socket.create_connection(("127.0.0.1", %d), 2)),
  "home": os.path.exists(%r), "folder": os.path.exists(%r),
  "env": sorted(os.environ), "cwd": os.getcwd()}))
''' % (port, os.path.expanduser("~/outside/conf.json"), src)
cmd = ask.jail_command(ask.squackit_bin())
py = ask.squackit_interpreter(ask.squackit_bin())
p = subprocess.run(cmd + [py, "-c", probe], capture_output=True, text=True)
print(p.stdout or p.stderr)
"""

COPY = LOAD + """
with ask.pack(sys.argv[2]) as f:
    f.seek(0)
    with tarfile.open(fileobj=f) as tar:
        print(json.dumps({m.name: tar.extractfile(m).read().decode(errors="replace")
                          for m in tar}))
"""


def in_ask(code, h, src, mounts=(), **extra):
    """Run `code` under squackit's python, with tiiny-ask.py loaded as `ask`.

    `mounts` are (path, options) tmpfs mounts made first, in a mount namespace of
    their own: ("/dev/shm", "ro"), or (dir, "size=64k").
    """
    env = dict(os.environ, HOME=h.root, SQUACKIT=SQUACKIT, TIINY_AUTH_KEY="fake-key-0001",
               **extra)
    argv = [squackit_python(), "-c", code, os.path.join(td.REPO, "bin", "tiiny-ask.py"), src]
    if mounts:
        script = "".join("mount -t tmpfs -o %s none %s && " % (shlex.quote(o), shlex.quote(m))
                         for m, o in mounts) + 'exec "$@"'
        argv = ["unshare", "-rm", "sh", "-c", script, "sh"] + argv
    return subprocess.run(argv, capture_output=True, text=True, env=env, timeout=120, cwd=h.root)


# Where the copy lives, and how big it is.
WHERE = LOAD + """
with ask.pack(sys.argv[2]) as f:
    print(json.dumps({"link": os.readlink("/proc/self/fd/%d" % f.fileno()),
                      "size": os.fstat(f.fileno()).st_size}))
"""

# The unpacked copy, as the jail sees it: how big /work is, and what is in it.
WORKSIZE = LOAD + """
ask.WORK_MARGIN_MB = int(sys.argv[3])
squackit = ask.squackit_bin()
probe = ("import json,os; s=os.statvfs('/work'); "
         "print(json.dumps([s.f_blocks*s.f_frsize, sum(len(f) for _,_,f in os.walk('/work'))]))")
with ask.pack(sys.argv[2]) as f:
    cmd = ask.with_copy(ask.jail_command(squackit), f.fileno())
    cmd += [ask.squackit_interpreter(squackit), "-c", probe]
    p = subprocess.run(cmd, capture_output=True, text=True)
print(p.stdout or p.stderr)
"""


def walls():
    print("== inside the jail: no network, no home, no folder, no key ==")
    h, proj, outside = setup()
    p = in_ask(WALLS, h, proj)
    try:
        seen = json.loads(p.stdout)
    except ValueError:
        check("the jail starts", False, (p.stdout[-300:], p.stderr[-900:]))
        return
    check("no network, not even the host's loopback", seen["net"] is False, seen)
    check("the real home is not there", seen["home"] is False, seen)
    check("the original folder is not there", seen["folder"] is False, seen)
    check("no key in its environment",
          not [k for k in seen["env"] if k.startswith(("TIINY", "TTT"))], seen["env"])
    check("it starts in the copy", seen["cwd"] == "/work", seen)


def copy_rules():
    print("== what goes into the copy ==")
    h, proj, outside = setup()
    for name in (".env", ".env.local", "sub/.env", ".pluckit.duckdb.wal", "sub/.pluckit.duckdb",
                 ".fledgling-init.sql", ".fledgling-help.md", ".fledgling-python/config.toml",
                 ".hidden"):
        h.write("proj/" + name, CANARY + "\n")
    h.write("proj/sub/.keep", "kept\n")
    os.symlink(os.path.join(outside, "conf.json"), os.path.join(proj, "out.json"))
    os.symlink(outside, os.path.join(proj, "outdir"))
    os.symlink(".env", os.path.join(proj, "innocent.txt"))
    os.symlink("a.py", os.path.join(proj, "alias.py"))
    os.mkfifo(os.path.join(proj, "pipe"))
    p = in_ask(COPY, h, proj)
    got = json.loads(p.stdout) if p.returncode == 0 else {}
    check("plain folder: regular files and links that stay inside, nothing else",
          sorted(got) == ["a.py", "alias.py", "sub/.keep", "sub/b.py"],
          (sorted(got), p.stderr[-900:]))

    # A git repo: only what git lists, and its config runs nothing.
    h, proj, outside = setup()
    h.write("proj/untracked.py", "y = 1\n")
    h.write("proj/.env", CANARY + "\n")
    git = ["git", "-C", proj, "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(git + ["init", "-q"], check=True)
    subprocess.run(git + ["add", "-f", "a.py", "sub/b.py", ".env"], check=True)
    marker = os.path.join(h.root, "FSMONITOR-RAN")
    hook = h.write("proj/hook.sh", "#!/bin/sh\ntouch %s\n" % marker)
    os.chmod(hook, 0o755)
    subprocess.run(git + ["config", "core.fsmonitor", hook], check=True)
    p = in_ask(COPY, h, proj)
    got = json.loads(p.stdout) if p.returncode == 0 else {}
    check("git repo: the tracked files, minus .env",
          sorted(got) == ["a.py", "sub/b.py"], (sorted(got), p.stderr[-900:]))
    check("git repo: its core.fsmonitor command is not run", not os.path.exists(marker))

    h, proj, outside = setup()
    with open(os.path.join(proj, "big.bin"), "wb") as f:
        f.truncate(201 * 1024 * 1024)
    r, _, sent = sb.run(h, proj, [])
    check("over 200 MB: a clear message, exit 3, nothing sent",
          r[0] == 3 and "200 MB" in r[2] and sent == "[]", r)


def alive(pid):
    try:
        with open("/proc/%d/stat" % pid) as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def holder(pids):
    """The python running tiiny-ask.py, which holds the copy."""
    for pid in pids:
        try:
            with open("/proc/%d/cmdline" % pid, "rb") as f:
                argv = f.read().split(b"\0")
        except OSError:
            continue
        if (len(argv) > 1 and b"python" in os.path.basename(argv[0])
                and argv[1].endswith(b"/tiiny-ask.py")):
            return pid


TEMPFILE_NAME = re.compile(r"tmp[a-z0-9_]{8}")


def names(tmp):
    """Our entries in /dev/shm, and everything directly in `tmp`."""
    found = {os.path.join(tmp, n) for n in os.listdir(tmp)}
    for e in os.scandir("/dev/shm"):
        try:
            # /dev/shm belongs to the whole machine: other jobs of this user put their own
            # folders there. Only a name that tempfile makes can be ours.
            if TEMPFILE_NAME.fullmatch(e.name) and e.stat(follow_symlinks=False).st_uid == os.getuid():
                found.add(e.path)
        except OSError:
            pass
    return found


def foreign_shm_names():
    print("== the leftover check ignores what other jobs put in /dev/shm ==")
    tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
    mine, theirs = "/dev/shm/tmpab12cd_9", "/dev/shm/job-%d" % os.getpid()
    try:
        open(theirs, "w").close()  # what another job's folder looks like to us
        open(mine, "w").close()  # what a copy that was not freed looks like
        found = names(tmp)
        check("a name from another job is not ours", theirs not in found, sorted(found))
        check("a name that tempfile makes is ours", mine in found, sorted(found))
    finally:
        for x in (mine, theirs):
            if os.path.exists(x):
                os.remove(x)
        shutil.rmtree(tmp)


def kill_mid_run(label, victim):
    """Start `ttt ask --code`, SIGKILL `victim(ttt_pid, pids)` mid-run, look for leftovers."""
    h, proj, outside = setup()
    tmp = os.path.join(h.root, "tmp")
    os.makedirs(tmp)
    # A slow device: when it gets the question, the copy is made and squackit is up.
    dev = FakeDevice(running=[CHAT], reply="done", delay=60).start()
    asked = threading.Event()
    real = fakedevice._Handler.chat

    def chat(handler, body):
        asked.set()
        return real(handler, body)

    fakedevice._Handler.chat = chat
    before, pids, p = names(tmp), [], None
    try:
        p = subprocess.Popen([td.TTT, "ask", "--code", proj, "where is main"], cwd=h.root,
                             env=h.legacy(dev, SQUACKIT=SQUACKIT, TMPDIR=tmp),
                             start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        reached = asked.wait(90)
        pids = descendants(p.pid)
        target = victim(p.pid, pids)
        check("%s: the run got as far as asking the device" % label, reached and target, pids)
        if not target:
            return
        os.kill(target, 9)
        deadline = time.time() + 5
        while any(map(alive, pids)) and time.time() < deadline:
            p.poll()
            time.sleep(0.05)
        left = [x for x in pids if alive(x)]
        check("%s: no process of the run is left" % label, not left, left)
        new = sorted(names(tmp) - before)
        check("%s: no new name in /dev/shm or TMPDIR" % label, not new, new)
    finally:
        fakedevice._Handler.chat = real
        for x in filter(alive, pids):  # whatever a failing case left running
            try:
                os.kill(x, 9)
            except ProcessLookupError:
                pass
        if p:
            p.wait(timeout=20)


def killed():
    print("== kill -9 of the process that holds the copy leaves nothing ==")
    kill_mid_run("kill -9 tiiny-ask", lambda ttt, pids: holder(pids))


def tmpdir_fallback():
    print("== /dev/shm not writable: the copy is an unnamed file under TMPDIR ==")
    h, proj, outside = setup()
    tmp = os.path.join(os.path.realpath(h.root), "tmp")  # /proc names the real path, not a symlinked one
    os.makedirs(tmp)
    p = in_ask(WHERE, h, proj, mounts=[("/dev/shm", "ro")], TMPDIR=tmp)
    try:
        seen = json.loads(p.stdout)
    except ValueError:
        check("read-only /dev/shm: the copy is made", False, (p.stdout[-300:], p.stderr[-600:]))
        return
    check("read-only /dev/shm: the copy is under TMPDIR, without a name",
          seen["link"].startswith(tmp + "/") and seen["link"].endswith("(deleted)"), seen)
    check("read-only /dev/shm: no name is left in TMPDIR", os.listdir(tmp) == [], os.listdir(tmp))
    p = in_ask(COPY, h, proj, mounts=[("/dev/shm", "ro")], TMPDIR=tmp)
    got = json.loads(p.stdout) if p.returncode == 0 else {}
    check("read-only /dev/shm: the copy holds the folder's files",
          sorted(got) == ["a.py", "sub/b.py"], (sorted(got), p.stderr[-600:]))


def shm_full():
    print("== /dev/shm too small: TMPDIR, else one line ==")
    h, proj, outside = setup()
    with open(os.path.join(proj, "big.py"), "w") as f:
        f.write("#" * 1000000)
    tmp = os.path.join(os.path.realpath(h.root), "tmp")
    os.makedirs(tmp)
    p = in_ask(WHERE, h, proj, mounts=[("/dev/shm", "size=64k")], TMPDIR=tmp)
    try:
        seen = json.loads(p.stdout)
    except ValueError:
        check("64 KB /dev/shm, 1 MB folder: the copy is made", False,
              (p.returncode, p.stderr[-300:]))
    else:
        check("64 KB /dev/shm, 1 MB folder: the copy is under TMPDIR",
              seen["link"].startswith(tmp + "/") and seen["size"] > 1000000, seen)
    p = in_ask(WHERE, h, proj, mounts=[("/dev/shm", "size=64k"), (tmp, "size=64k")], TMPDIR=tmp)
    lines = [x for x in p.stderr.splitlines() if x.strip()]
    check("both too small: exit non-zero, one line, no traceback",
          p.returncode != 0 and len(lines) == 1 and "Traceback" not in p.stderr
          and p.stdout == "", (p.returncode, p.stderr[-600:]))


def copy_bounds():
    print("== the copy is bounded in RAM: tar bytes against the limit, and a size for /work ==")
    h, proj, outside = setup()
    for i in range(3000):  # nothing to count as file bytes: each costs a 512-byte header
        open(os.path.join(proj, "e%04d.py" % i), "w").close()
    code = LOAD + "ask.COPY_LIMIT_MB = 1\nask.pack(sys.argv[2])\nprint('packed')\n"
    p = in_ask(code, h, proj)
    check("3000 empty files, limit 1 MB: refused, exit 3, one line",
          p.returncode == 3 and "1 MB" in p.stderr and len(p.stderr.splitlines()) == 1
          and "packed" not in p.stdout, (p.returncode, p.stdout[-200:], p.stderr[-300:]))
    for i in range(1000, 3000):
        os.remove(os.path.join(proj, "e%04d.py" % i))
    p = in_ask(code, h, proj)
    check("1000 empty files, limit 1 MB: packed", p.returncode == 0 and "packed" in p.stdout,
          (p.returncode, p.stderr[-300:]))

    margin = 16
    h, proj, outside = setup()
    env = dict(os.environ, HOME=h.root, SQUACKIT=SQUACKIT, TIINY_AUTH_KEY="fake-key-0001")
    def work(src, margin):
        p = subprocess.run([squackit_python(), "-c", WORKSIZE,
                            os.path.join(td.REPO, "bin", "tiiny-ask.py"), src, str(margin)],
                           capture_output=True, text=True, env=env, timeout=120, cwd=h.root)
        try:
            return json.loads(p.stdout)
        except ValueError:
            return (p.stdout[-300:], p.stderr[-600:])
    seen = work(proj, margin)
    check("/work is a fixed margin over the copy, not the tmpfs default",
          isinstance(seen[0], int) and margin * 2**20 <= seen[0] <= (margin + 1) * 2**20
          and seen[1] == 2, seen)
    # Many small files: a page each in tmpfs, though 1 KB each in the tar.
    h, proj, outside = setup()
    for i in range(2000):
        with open(os.path.join(proj, "s%04d.py" % i), "w") as f:
            f.write("x")
    seen = work(proj, 1)
    check("2000 one-byte files, 1 MB margin: all unpack", seen[1] == 2002, seen)


def killed_wrapper():
    print("== kill -9 of `ttt` itself ends the run ==")
    kill_mid_run("kill -9 ttt", lambda ttt, pids: ttt)


def run_with_path(h, proj, shim):
    """`ttt ask --code proj` with `shim` first on PATH; a model that answers "done"."""
    dev = FakeDevice(running=[CHAT], reply="done").start()
    env = h.legacy(dev, SQUACKIT=SQUACKIT)
    env["PATH"] = shim + ":" + env["PATH"]
    return h.ttt("ask", "--code", proj, "where is main", env=env, timeout=200)


def no_size():
    print("== a bwrap without --size: ask --code runs, /work uncapped, and says so ==")
    h, proj, outside = setup()
    shim = os.path.join(h.root, "shim")
    os.makedirs(shim)
    reject = ('#!/bin/sh\ncase " $* " in *" --size "*) echo "bwrap: Unknown option --size" >&2; '
              'exit 1;; esac\n')
    # An old bwrap: its help does not list --size and it refuses the option.
    script(os.path.join(shim, "bwrap"),
          reject + 'case "$1" in --help) %s --help 2>&1 | sed "/--size/d"; exit 0;; esac\n'
          'exec %s "$@"\n' % (BWRAP, BWRAP))
    r = run_with_path(h, proj, shim)
    said = [x for x in r[2].splitlines() if "--size" in x]
    check("no --size: ask --code still answers", r[0] == 0 and "done" in r[1], r)
    check("no --size: one stderr line says the cap is off", len(said) == 1 and "not capped" in said[0],
          r[2][-600:])
    # Help lists --size, yet the run refuses it: whatever the cause, the hint must not
    # blame user namespaces for an option bwrap does not know.
    script(os.path.join(shim, "bwrap"), reject + 'exec %s "$@"\n' % BWRAP)
    r = run_with_path(h, proj, shim)
    lines = [x for x in r[2].splitlines() if x.strip()]
    check("unknown option: exit 3, one line, the real error, no blame on user namespaces",
          r[0] == 3 and len(lines) == 1 and "Unknown option --size" in lines[0]
          and "user namespaces" not in lines[0], r)


def work_full():
    print("== /work fills up: the user is told, exit 3, no answer ==")
    h, proj, outside = setup()
    dev = FakeDevice(running=[CHAT], reply="done").start()
    with tempfile.TemporaryDirectory() as shim:  # outside HOME, or the jail leaves it out
        fill = os.path.join(shim, "squackit")
        script(fill, "#!%s\nimport os, sys\ntry:\n    open('/work/fill', 'wb').write(b'x' * (8 << 20))\n"
               "except OSError:\n    pass\nos.execv(%r, [%r] + sys.argv[1:])\n"
               % (squackit_python(), os.path.realpath(SQUACKIT), os.path.realpath(SQUACKIT)))
        code = LOAD + "import asyncio\nask.WORK_MARGIN_MB = 1\n" \
                      "asyncio.run(ask.ask('where is main', sys.argv[2], True))\n"
        env = dict(os.environ, HOME=h.root, SQUACKIT=fill, **{k: v for k, v in
                   h.legacy(dev).items() if k.startswith("TIINY")})
        p = subprocess.run([squackit_python(), "-c", code,
                            os.path.join(td.REPO, "bin", "tiiny-ask.py"), proj],
                           capture_output=True, text=True, env=env, timeout=120, cwd=h.root)
    check("1 MB margin, 8 MB written: exit 3, a line that says out of space, no answer",
          p.returncode == 3 and "out of space" in p.stderr and "done" not in p.stdout,
          (p.returncode, p.stdout[-200:], p.stderr[-500:]))


def tar_limit():
    print("== the limit counts the whole tar: end blocks and record padding ==")
    limit = 1 << 20  # a tar is written in 10240-byte records: 102 fit under 1 MB
    code = LOAD + "ask.COPY_LIMIT_MB = 1\nwith ask.pack(sys.argv[2]) as f:\n" \
                  "    print(os.fstat(f.fileno()).st_size)\n"
    for size, packs in ((102 * 10240 - 512 - 1024, True), (102 * 10240 - 512 - 1024 + 1, False)):
        h = Home()
        h.write("proj/one.py", "x" * size)
        p = in_ask(code, h, os.path.join(h.root, "proj"))
        if packs:
            check("a file that fits (%d bytes): packed, tar no bigger than the limit" % size,
                  p.returncode == 0 and 0 < int(p.stdout or 0) <= limit, (p.returncode, p.stdout, p.stderr[-300:]))
        else:
            check("one byte more (%d bytes): refused, exit 3, one line" % size,
                  p.returncode == 3 and "1 MB" in p.stderr and len(p.stderr.splitlines()) == 1,
                  (p.returncode, p.stdout, p.stderr[-300:]))


def pack_errors():
    print("== a write error that is not 'no space' gets its own text, in /dev/shm too ==")
    h, proj, outside = setup()
    tmp = os.path.join(h.root, "tmp")
    os.makedirs(tmp)
    code = LOAD + ("import errno, tarfile\n"
                   "def bad(self, *a, **k): raise OSError(errno.EIO, 'Input/output error')\n"
                   "tarfile.TarFile.addfile = bad\nask.pack(sys.argv[2])\n")
    for label, mounts, where in (("/dev/shm", (), "/dev/shm"),
                                 ("TMPDIR", [("/dev/shm", "ro")], tmp)):
        p = in_ask(code, h, proj, mounts=mounts, TMPDIR=tmp)
        lines = [x for x in p.stderr.splitlines() if x.strip()]
        check("EIO in %s: exit 3, one line naming the place and the error, no free-space hint"
              % label, p.returncode == 3 and len(lines) == 1 and where in lines[0]
              and "Input/output error" in lines[0] and "free space" not in lines[0]
              and "Traceback" not in p.stderr, (p.returncode, p.stderr[-400:]))
    code = LOAD + ("import errno, tarfile\n"
                   "def bad(self, *a, **k): raise OSError(errno.EDQUOT, 'Disk quota exceeded')\n"
                   "tarfile.TarFile.addfile = bad\nask.pack(sys.argv[2])\n")
    p = in_ask(code, h, proj, mounts=[("/dev/shm", "ro")], TMPDIR=tmp)
    check("quota exceeded in TMPDIR: the free-space hint stays",
          p.returncode == 3 and "free space" in p.stderr, (p.returncode, p.stderr[-400:]))


def no_temp_dir():
    print("== no usable TMPDIR, /dev/shm writable: ask --code still works ==")
    h, proj, outside = setup()
    dev = FakeDevice(running=[CHAT], reply="done").start()
    # tempfile's own answer to "where is the temp dir" is a folder that is not there.
    code = LOAD + "import asyncio, tempfile\ntempfile.tempdir = '/nonexistent/tmp'\n" \
                  "asyncio.run(ask.ask('where is main', sys.argv[2], True))\n"
    env = dict(os.environ, HOME=h.root, SQUACKIT=SQUACKIT, **{k: v for k, v in
               h.legacy(dev).items() if k.startswith("TIINY")})
    p = subprocess.run([squackit_python(), "-c", code,
                        os.path.join(td.REPO, "bin", "tiiny-ask.py"), proj],
                       capture_output=True, text=True, env=env, timeout=120, cwd=h.root)
    check("no temp dir: exit 0, the answer, no traceback",
          p.returncode == 0 and "done" in p.stdout and "Traceback" not in p.stderr,
          (p.returncode, p.stdout[-200:], p.stderr[-500:]))


def home_is_work():
    print("== HOME=/work: the size cap is on the real /work ==")
    h, proj, outside = setup()
    env = dict(os.environ, HOME="/work", SQUACKIT=SQUACKIT, TIINY_AUTH_KEY="fake-key-0001")
    p = subprocess.run([squackit_python(), "-c", WORKSIZE,
                        os.path.join(td.REPO, "bin", "tiiny-ask.py"), proj, "16"],
                       capture_output=True, text=True, env=env, timeout=120, cwd=h.root)
    try:
        seen = json.loads(p.stdout)
    except ValueError:
        seen = (p.stdout[-300:], p.stderr[-600:])
    check("HOME=/work, 16 MB margin: /work is the margin over the copy, not half of RAM",
          isinstance(seen[0], int) and 16 * 2**20 <= seen[0] <= 17 * 2**20 and seen[1] == 2, seen)


def read_error():
    print("== a read error on a source file is not blamed on the write place ==")
    h, proj, outside = setup()
    with open(os.path.join(proj, "bad.py"), "w") as f:
        f.write("x = 1\n")
    code = LOAD + """import errno, builtins
orig = builtins.open
class Bad:
    def __init__(s, f): s.f = f
    def __enter__(s): return s
    def __exit__(s, *a): s.f.close()
    def fileno(s): return s.f.fileno()
    def read(s, n=-1): raise OSError(errno.EIO, "Input/output error")
def shim(p, mode="r", *a, **k):
    f = orig(p, mode, *a, **k)
    return Bad(f) if mode == "rb" and str(p).endswith("bad.py") else f
ask.open = shim
ask.pack(sys.argv[2])
"""
    p = in_ask(code, h, proj)
    lines = [x for x in p.stderr.splitlines() if x.strip()]
    check("EIO reading bad.py: exit 3, one line naming the file and the error, not a write",
          p.returncode == 3 and len(lines) == 1 and "bad.py" in lines[0]
          and "Input/output error" in lines[0] and "cannot write" not in lines[0]
          and "Traceback" not in p.stderr, (p.returncode, p.stderr[-400:]))


def no_deprecation():
    print("== no fastmcp deprecation warning on stderr ==")
    h, proj, outside = setup()
    r = run_with_path(h, proj, tempfile.mkdtemp(dir=h.root))
    check("ask --code answers", r[0] == 0 and "done" in r[1], r)
    check("stderr has no deprecation warning", "eprecat" not in r[2], r[2][-600:])


GROUPS = {g.__name__: g for g in (dotenv, planted_db, linked_db, init_sql, absolute_find,
                                  no_jail, walls, copy_rules, tmpdir_fallback, shm_full,
                                  copy_bounds, foreign_shm_names, killed,
                                  killed_wrapper, no_size, work_full, tar_limit,
                                  pack_errors, no_temp_dir, home_is_work, read_error,
                                  no_deprecation)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        if name != "no_jail" and not (SQUACKIT and BWRAP):
            skipped.append(name)
            continue
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped%s"
          % (td.passed + td.failed, td.passed, td.failed, len(skipped),
             " group(s): no squackit or bwrap" if skipped else ""))
    sys.exit(1 if td.failed else 0)
