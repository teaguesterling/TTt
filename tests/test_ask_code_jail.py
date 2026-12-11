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
import shutil
import socket
import subprocess
import sys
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


def in_ask(code, h, src, **extra):
    env = dict(os.environ, HOME=h.root, SQUACKIT=SQUACKIT, TIINY_AUTH_KEY="fake-key-0001",
               **extra)
    return subprocess.run([squackit_python(), "-c", code,
                           os.path.join(td.REPO, "bin", "tiiny-ask.py"), src],
                          capture_output=True, text=True, env=env, timeout=120, cwd=h.root)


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

    h, proj, outside = setup()
    p = in_ask(COPY, h, proj, TMPDIR=proj)
    got = json.loads(p.stdout) if p.returncode == 0 else {}
    check("TMPDIR inside the folder: the copy is not copied into itself",
          sorted(got) == ["a.py", "sub/b.py"], (sorted(got)[:6], p.stderr[-600:]))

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


def names(tmp):
    """Our entries in /dev/shm, and everything directly in `tmp`."""
    found = {os.path.join(tmp, n) for n in os.listdir(tmp)}
    for e in os.scandir("/dev/shm"):
        try:
            if e.stat(follow_symlinks=False).st_uid == os.getuid():
                found.add(e.path)
        except OSError:
            pass
    return found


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


def killed_wrapper():
    print("== kill -9 of `ttt` itself ends the run ==")
    kill_mid_run("kill -9 ttt", lambda ttt, pids: ttt)


GROUPS = {g.__name__: g for g in (dotenv, planted_db, linked_db, init_sql, absolute_find,
                                  no_jail, walls, copy_rules, killed,
                                  killed_wrapper)}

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
