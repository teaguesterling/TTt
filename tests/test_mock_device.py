#!/usr/bin/env python3
"""`examples/mock-device.py`: a mock device for the tutorial.

    python3 tests/test_mock_device.py [group …]

Hermetic: each case gives the script a decoy $HOME and a TMPDIR of its own, so
a write to the reader's home or a temp folder that stays is seen.
"""
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from test_device import check  # noqa: E402

MOCK = os.path.join(td.REPO, "examples", "mock-device.py")
DECOY_CONFIG = "model = decoy-model\n"


class Reader:
    """A reader's computer: a decoy home with a ttt config, and a TMPDIR of its own."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home, self.scratch = (os.path.join(self.tmp.name, d) for d in ("home", "scratch"))
        os.makedirs(os.path.join(self.home, ".config/ttt"))
        os.makedirs(self.scratch)
        with open(os.path.join(self.home, ".config/ttt/config"), "w") as f:
            f.write(DECOY_CONFIG)
        self.before = self.listing()
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("TIINY_", "TTT_", "XDG_", "TMUX"))}
        self.env.update(HOME=self.home, TMPDIR=self.scratch, SHELL="/bin/bash",
                        XDG_CONFIG_HOME=os.path.join(self.home, ".config"),
                        TTT_CONFIG=os.path.join(self.home, ".config/ttt/config"))

    def listing(self):
        """Every file of the decoy home, with its text."""
        got = {}
        for top, _, names in os.walk(self.home):
            for name in names:
                with open(os.path.join(top, name), errors="replace") as f:
                    got[os.path.relpath(os.path.join(top, name), self.home)] = f.read()
        return got

    def untouched(self):
        return self.listing() == self.before

    def left(self):
        """What is left in TMPDIR."""
        return os.listdir(self.scratch)

    def mock(self, *argv, stdin=""):
        """Run the script with a command (or with none: the sub-shell reads `stdin`)."""
        try:
            p = subprocess.run([sys.executable, MOCK, *argv], env=self.env, input=stdin, cwd=self.tmp.name,
                               capture_output=True, text=True, start_new_session=True, timeout=120)
        except subprocess.TimeoutExpired:
            return 124, "", "TIMEOUT"
        return p.returncode, p.stdout, p.stderr

    def sh(self, text):
        return self.mock("bash", "-c", text)

    def start(self, text):
        return subprocess.Popen([sys.executable, MOCK, "bash", "-c", text], env=self.env, cwd=self.tmp.name,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, start_new_session=True)


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:  # a process that ended and that nobody has waited for is not alive
        with open("/proc/%d/stat" % pid) as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def listens(addr):
    host, _, port = addr.rpartition(":")
    try:
        socket.create_connection((host, int(port)), timeout=2).close()
    except OSError:
        return False
    return True


def runs():
    print("== the script starts a mock device, and ttt answers through it ==")
    r = Reader()
    out = r.sh('ttt prompt "hello there"')
    check("ttt prompt through the mock: exit 0, and the answer says that it is canned",
          out[0] == 0 and "canned answer" in out[1], out)
    check("the script says on stderr that this is a mock and that answers are canned",
          "mock" in out[2] and "canned" in out[2], out[2])
    check("the script itself prints nothing on stdout: a pipe gets the output of the command only",
          out[1].count("\n") == 1, out[1])
    out = r.sh('ttt ask "why is the sky blue?"')
    check("a question of the tutorial has an answer of its own",
          out[0] == 0 and "blue" in out[1] and "canned answer" not in out[1], out)
    out = r.sh('ttt prompt "hello" ; exit 7')
    check("the exit code of the command is the exit code of the script", out[0] == 7, out)
    out = r.sh('echo "$TIINY_HOST"')
    check("the device of the environment is on loopback", out[1].startswith("127.0.0.1:"), out)
    out = r.sh("ttt config add kitchen >/dev/null && ttt -C kitchen prompt hello && ttt config")
    check("the mock is the unit that tiiny is logged in to: config add names it, and -C reaches it",
          out[0] == 0 and "canned answer" in out[1] and "kitchen" in out[1].split("\n", 1)[1], out)
    out = r.sh('ttt doctor')
    check("ttt doctor passes on the mock", out[0] == 0 and "all checks passed" in out[1], out)
    out = r.sh('ttt options "what should we make for dinner" --json')
    check("ttt options gets a list that it can read", out[0] == 0 and '"label"' in out[1], out)
    out = r.sh('ttt decide "which one?" --option tea --option coffee')
    check("ttt decide gets a decision for the options that were given: the mock takes the last one",
          out[0] == 0 and "choice: coffee" in out[1], out)
    out = r.mock(stdin='ttt prompt "hello there"\n')
    check("with no command the script starts a shell, and the shell has the same environment",
          out[0] == 0 and "canned answer" in out[1], out)
    out = r.sh('cd "$XDG_CONFIG_HOME/ttt" && pwd && echo "$HOME" && command -v ttt tiiny')
    lines = out[1].split()
    check("the config directory, the home, and tiiny are all in the temp folder; ttt is this checkout's",
          out[0] == 0 and len(lines) == 4 and all(p.startswith(r.scratch + os.sep) for p in lines[:2] + lines[3:])
          and os.path.realpath(lines[2]) == os.path.realpath(td.TTT), out)


def chat():
    print("== ttt chat through the mock: one thread continues ==")
    r = Reader()
    out = r.sh('ttt chat "what is a list?" && ttt chat "and a tuple?" && ttt chat')
    check("two calls of ttt chat make one thread of 2 turns",
          out[0] == 0 and "length: 2 turns" in out[1] and out[2].count("new thread") == 1, out)
    check("the thread file is in the temp folder, not in the reader's run-time directory",
          ("file: " + r.scratch + os.sep) in out[1], out[1])
    out = r.sh('ttt chat "one" >/dev/null && ttt chat save')
    check("ttt chat save puts the copy in the temp folder too",
          out[0] == 0 and out[1].startswith(r.scratch + os.sep), out)
    check("after these runs the temp folder is gone", r.left() == [], r.left())


def home():
    print("== the reader's home and ttt config stay as they were ==")
    r = Reader()
    out = r.sh("ttt config set volume 40 && ttt config list && ttt state save && ttt say hi --out hi.wav"
               " && ttt chat hello && ttt chat save")
    check("config set, state save, say and chat save all work", out[0] == 0, out)
    check("the reader's config is not read: its model line is not a setting of the mock",
          "decoy-model" not in out[1] + out[2] and "volume" in out[1], out)
    check("nothing in the reader's home is written or changed", r.untouched(), r.listing())
    check("the work folder of the command is in the temp folder, so hi.wav is not in the reader's folder",
          not os.path.exists(os.path.join(r.tmp.name, "hi.wav")), os.listdir(r.tmp.name))
    check("the temp folder is gone", r.left() == [], r.left())


SLOW = r"""
import runpy, subprocess, sys, time
start = subprocess.Popen.__init__
def slow(self, *a, **k):
    start(self, *a, **k)
    time.sleep(1)
subprocess.Popen.__init__ = slow
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def ends():
    print("== when the script ends, nothing is left ==")
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        r = Reader()
        p = r.start('echo "$$ $TIINY_HOST"; exec sleep 300')
        words = p.stdout.readline().split()
        ok = len(words) == 2 and words[0].isdigit()
        check("%s: the command runs and the device listens" % sig.name, ok and listens(words[1]), words)
        if not ok:
            p.kill()
            p.wait()
            continue
        child, addr = int(words[0]), words[1]
        os.kill(p.pid, sig)
        try:
            rc = p.wait(timeout=15)
        except subprocess.TimeoutExpired:
            rc = None
            p.kill()
            p.wait()
        err = p.stderr.read()
        check("%s to the script: it ends, with no trace" % sig.name,
              rc is not None and rc != 0 and "Traceback" not in err, (rc, err))
        until = time.time() + 5
        while alive(child) and time.time() < until:
            time.sleep(0.1)
        check("%s: the command that the script started is gone" % sig.name, not alive(child), child)
        check("%s: the device does not listen any more" % sig.name, not listens(addr), addr)
        check("%s: the temp folder is gone" % sig.name, r.left() == [], r.left())
        if alive(child):
            os.kill(child, signal.SIGKILL)
    # The kernel can give a signal to any thread. The thread of the device takes it here.
    import ctypes
    import platform
    number = {"x86_64": 234, "aarch64": 131}.get(platform.machine())
    r = Reader()
    p = r.start('echo "$$ $TIINY_HOST"; exec sleep 300')
    words = p.stdout.readline().split()
    others = [int(t) for t in os.listdir("/proc/%d/task" % p.pid) if int(t) != p.pid]
    if number is None or len(words) != 2 or not others:
        check("SIGTERM to another thread of the script: the test can run here", False, (number, words, others))
        p.kill()
    else:
        ctypes.CDLL(None, use_errno=True).syscall(number, p.pid, others[0], int(signal.SIGTERM))
        try:
            rc = p.wait(timeout=15)
        except subprocess.TimeoutExpired:
            rc = None
            p.kill()
        check("SIGTERM that another thread of the script takes: the script ends all the same",
              rc is not None and rc != 0, rc)
        until = time.time() + 5
        while alive(int(words[0])) and time.time() < until:
            time.sleep(0.1)
        check("…the command that the script started is gone", not alive(int(words[0])), words[0])
        check("…the device does not listen any more", not listens(words[1]), words[1])
        check("…the temp folder is gone", r.left() == [], r.left())
        if alive(int(words[0])):
            os.kill(int(words[0]), signal.SIGKILL)
    p.wait()
    # A signal can come while the script still starts its command. SLOW makes that
    # moment one second long: the command runs, and the script does not have it yet.
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        r = Reader()
        p = subprocess.Popen([sys.executable, "-c", SLOW, MOCK, "bash", "-c", 'echo "$$ $TIINY_HOST"; exec sleep 300'],
                             env=r.env, cwd=r.tmp.name, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, start_new_session=True)
        words = p.stdout.readline().split()
        child = int(words[0]) if len(words) == 2 and words[0].isdigit() else 0
        if child:
            os.kill(p.pid, sig)
        try:
            rc = p.wait(timeout=15)
        except subprocess.TimeoutExpired:
            rc = None
            p.kill()
            p.wait()
        until = time.time() + 5
        while child and alive(child) and time.time() < until:
            time.sleep(0.1)
        gone = bool(child) and not alive(child)
        if child and not gone:  # it holds the stderr of the script open
            os.kill(child, signal.SIGKILL)
        err = p.stderr.read()
        check("%s while the script starts its command: the script ends, with no trace" % sig.name,
              child and rc is not None and rc != 0 and "Traceback" not in err, (words, rc, err))
        check("%s while the script starts its command: the command is gone, and the temp folder"
              % sig.name, gone and r.left() == [], (child, gone, r.left()))
    r = Reader()
    out = r.sh('echo "$TIINY_HOST"')
    check("after a command that ends by itself: no device, no temp folder",
          out[0] == 0 and not listens(out[1].strip()) and r.left() == [], (out, r.left()))


def page():
    print("== each answer of the mock is an answer of the tutorial ==")
    import importlib.util
    import re
    spec = importlib.util.spec_from_file_location("mock_device", MOCK)
    mock = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mock)
    with open(os.path.join(td.REPO, "docs", "tutorial.md")) as f:
        text = f.read()
    typed = "\n".join(re.findall(r"```bash\n(.*?)```", text, re.S)).lower()
    for words, reply in mock.ANSWERS:
        check("the tutorial has a command with the words '%s'" % words, words in typed, words)
        check("the tutorial shows the answer for '%s'" % words,
              all(line in text for line in reply.splitlines()), reply)
        got = mock.answer([{"role": "user", "content": "Please: %s?" % words.upper()}])
        check("the mock answers a text with '%s', in any case, with that answer" % words, got == reply, got)
    sky = [{"role": "system", "content": "Answer in one short sentence. No lists."},
           {"role": "user", "content": "why is the sky blue?"}]
    check("with an agent that asks for one short sentence, the sky question gets the short answer of the page",
          mock.answer(sky) == mock.TERSE and mock.TERSE in text, mock.answer(sky))
    check("the short answer is for the sky question only",
          mock.answer([sky[0], {"role": "user", "content": "what is a list?"}]) == dict(mock.ANSWERS)["what is a list"])
    check("the last text decides: an earlier question does not",
          mock.answer([{"role": "user", "content": "why is the sky blue?"}, {"role": "assistant", "content": "x"},
                       {"role": "user", "content": "and a tuple?"}]) == dict(mock.ANSWERS)["tuple"])
    check("the fixed sentence for every other text is on the page",
          mock.answer([{"role": "user", "content": "zzz"}]) == mock.DEFAULT and mock.DEFAULT in text)
    check("the three choices of ttt options are on the page",
          all(o["label"] in text and o["detail"] in text for o in mock.DINNER))


PROBE = r"""
import os, socket, sys, time
host, port = os.environ["TIINY_HOST"].rsplit(":", 1)
def talk(data, wait):
    s = socket.create_connection((host, int(port)), timeout=5)
    s.sendall(data)
    s.settimeout(wait)
    began, got = time.time(), b""
    try:
        while True:
            piece = s.recv(65536)
            if not piece:
                break
            got += piece
    except socket.timeout:
        return "open", time.time() - began
    return got.split(b"\r\n")[0].decode(), time.time() - began
big = b"POST /v1/chat/completions HTTP/1.1\r\nHost: x\r\nContent-Length: 99999999\r\n\r\n{}"
print("big", *talk(big, 8))
print("slow", *talk(b"POST /v1/chat/completions HTTP/1.1\r\nHost: x\r\n", 40))
print("part", *talk(b"POST /v1/chat/completions HTTP/1.1\r\nHost: x\r\nContent-Length: 50\r\n\r\n{", 40))
"""


def limits():
    print("== the mock ends a request that is too large or too slow ==")
    r = Reader()
    with open(os.path.join(r.tmp.name, "probe.py"), "w") as f:
        f.write(PROBE)
    out = r.mock(sys.executable, os.path.join(r.tmp.name, "probe.py"))
    got = {line.split()[0]: line.partition(" ")[2] for line in out[1].splitlines() if line.strip()}
    check("a request that says it has 100 MB gets 413 at once, and the mock reads none of it",
          got.get("big", "").startswith("HTTP/1.0 413") and float(got["big"].split()[-1]) < 5, (got, out[2]))
    for name, what in (("slow", "headers that never end"), ("part", "a body that never comes")):
        said = got.get(name, "open 0")
        check("%s: the mock closes the connection in about 20 seconds" % what,
              not said.startswith("open") and 10 < float(said.split()[-1]) < 35, (got, out[2]))
    out = r.sh('ttt prompt "hello there"')
    check("a usual request still gets its answer", out[0] == 0 and "canned answer" in out[1], out)


GROUPS = {g.__name__: g for g in (runs, chat, home, ends, page, limits)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, 0))
    sys.exit(1 if td.failed else 0)
