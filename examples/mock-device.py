#!/usr/bin/env python3
"""A mock Tiiny device, to try ttt and the tutorial with no real unit.

    examples/mock-device.py                 start a shell that talks to the mock
    examples/mock-device.py COMMAND [ARG…]  run one command there, then stop

The mock is the fake device of the test suite (tests/fakedevice.py) on a
loopback port, with the throwaway home of the tests: a stand-in for the vendor
`tiiny` program, and a config directory, a state directory and a run-time
directory of its own. Nothing of your real home or of your real ttt config is
read or written. The answers are canned: a question of docs/tutorial.md gets
the answer of that page, and every other text gets one fixed sentence.

`exit` (or the end of the command) stops the device and removes the temp
folder. So does ctrl-c while a COMMAND runs. In the shell, ctrl-c is for the
shell, as usual.
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
from test_chat import Chat  # noqa: E402  (the test device, the home and the folders of `ttt chat`)

BODY_LIMIT = 8 * 1024 * 1024  # bytes: a larger request gets 413 and is not read
READ_TIMEOUT = 20             # seconds: a connection that sends nothing for this long is closed
DEFAULT = "This is a canned answer of the mock device."
DINNER = [{"label": "Sheet-pan chicken", "detail": "40 min, uses the chicken"},
          {"label": "Lentil soup", "detail": "30 min, nothing to buy"},
          {"label": "Fried rice", "detail": "20 min, uses yesterday's rice"}]
# Words of the last text -> the answer. The first line that fits wins.
ANSWERS = (
    ("capital of france", "Paris."),
    ("capital of italy", "Rome."),
    ("watchdog", "- The watchdog restarts the embedder.\n- It checks every 60 seconds."),
    ("recipe", "Cook the lentils with an onion and a carrot for 30 minutes. Add salt."),
    ("tuple", "A tuple is like a list, but it cannot change."),
    ("what is a list", "A list is an ordered group of items. You can add and remove items."),
    ("example", "For example: [1, 2, 3] is a list, and (1, 2, 3) is a tuple."),
    ("sky blue", "Rayleigh scattering: air scatters blue light more than red light."),
)
TOOL_QUERY = "query"  # the SQL tool of duckdb_mcp: with -M, a text that has a SELECT calls it
TERSE = "Air scatters blue light most."  # for the sky question, when an agent asks for one short sentence


def tool_reply(messages, tools):
    """With the tool `query` on offer: the call for a text that has a SELECT, then the answer
    that holds the result of the tool. None: not a case of the example tool."""
    if not any((t.get("function") or {}).get("name") == TOOL_QUERY for t in tools or []):
        return None
    if messages and messages[-1].get("role") == "tool":
        return "The tool said: %s" % messages[-1].get("content")
    asked = [str(m.get("content")) for m in messages if m.get("role") == "user"]
    found = re.search(r"\bselect\b.*", asked[-1], re.I | re.S) if asked else None
    if not found:
        return None
    return {"role": "assistant", "content": None,
            "tool_calls": [{"id": "call-1", "type": "function",
                            "function": {"name": TOOL_QUERY, "arguments": json.dumps({"sql": found.group(0)})}}]}


def answer(messages, tools=None):
    """The canned answer for the messages of one chat request."""
    called = tool_reply(messages, tools)
    if called is not None:
        return called
    system = " ".join(str(m.get("content")) for m in messages if m.get("role") == "system")
    asked = [str(m.get("content")) for m in messages if m.get("role") == "user"]
    last = asked[-1] if asked else ""
    if "You lay out the choices" in system:  # ttt options
        return json.dumps(DINNER)
    if "You make one decision" in system:  # ttt decide: its options are JSON strings, one on a line
        options = []
        for line in last.partition("OPTIONS (JSON strings):\n")[2].split("\n\n")[0].splitlines():
            try:
                options.append(json.loads(line))
            except ValueError:
                pass
        if options:
            return json.dumps({"choice": options[-1], "scores": {o: 9 if o == options[-1] else 3 for o in options},
                               "reason": "The mock device always takes the last option."})
    for words, text in ANSWERS:
        if words in last.lower():
            return TERSE if words == "sky blue" and "one short sentence" in system else text
    return DEFAULT


class Canned(list):
    """The `reply` of the fake device: a list of one reply, made anew for each request."""

    dev = None

    def __len__(self):
        return 1

    def __getitem__(self, _):
        body = self.dev.requests[-1]["body"] if self.dev and self.dev.requests else None
        return answer((body or {}).get("messages") or [], (body or {}).get("tools"))


def say(text):
    print("mock device: " + text, file=sys.stderr, flush=True)


def stop(child):
    """End the command or the shell, if it still runs."""
    if child is None or child.poll() is not None:
        return
    for sig, wait in ((signal.SIGHUP, 0), (signal.SIGTERM, 3), (signal.SIGKILL, 3)):
        try:
            child.send_signal(sig)  # an interactive shell takes no SIGTERM, so SIGHUP goes first
            child.wait(timeout=wait)
            return
        except subprocess.TimeoutExpired:
            pass
        except OSError:
            return


def main(argv):
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    canned = Canned()
    os.environ.setdefault("PATH", "/usr/bin:/bin")
    c = Chat(reply=canned, scope="mock")
    canned.dev = c.dev
    c.dev.max_body, c.dev.read_timeout = BODY_LIMIT, READ_TIMEOUT
    h, env = c.u.h, c.u.env
    shutil.rmtree(os.path.join(h.root, ".config/ttt/templates"))  # the template of the tests
    h.vendor(".local/tiiny/config.json", c.dev.addr, c.dev.key)  # as after `tiiny login`
    # The tutorial step "Give the model tools": `ttt ask -M duckdb` starts the duckdb_mcp server.
    h.write(".config/ttt/mcp/duckdb.json", open(os.path.join(REPO, "examples", "mcp-duckdb.json")).read())
    h.write(".bashrc", "PS1='(ttt mock) \\w \\$ '\n")
    os.mkdir(os.path.join(h.root, "tmp"))
    # `ttt chat save` takes a state folder that only the owner can write. With an open umask,
    # `ttt state save` would make it wider first, so the mock makes it here.
    os.makedirs(os.path.join(env["XDG_STATE_HOME"], "ttt"), 0o700)
    env.update(PATH=os.pathsep.join((h.bin, os.path.join(REPO, "bin"), os.environ["PATH"])),
               XDG_CONFIG_HOME=os.path.join(h.root, ".config"), TMPDIR=os.path.join(h.root, "tmp"))
    for name in ("TTT_LOAD_POLL", "TTT_LOAD_TIMEOUT"):  # settings of the tests, not of a reader
        env.pop(name, None)

    # While the command starts, a signal waits: the script must have the command
    # before it can stop it.
    early, starting = [], [True]

    def ended(signum, _):
        if starting[0]:
            early.append(signum)
        elif signum == signal.SIGINT:
            raise KeyboardInterrupt
        else:
            sys.exit(128 + signum)

    signal.signal(signal.SIGTERM, ended)
    signal.signal(signal.SIGHUP, ended)
    signal.signal(signal.SIGINT, ended)
    say("this is a mock, not a real unit. It listens on %s, and its answers are canned." % c.dev.addr)
    say("the home, the config and the threads are in %s. That folder goes when the mock ends." % h.root)
    child = None
    try:
        if not argv:
            say("a shell starts now. `exit` ends the mock.")
            if sys.stdin.isatty():
                signal.signal(signal.SIGINT, lambda *_: None)  # ctrl-c is for the shell
        child = subprocess.Popen(argv or ["bash"], env=env, cwd=c.cwd)
        starting[0] = False
        if early:
            ended(early[0], None)
        while True:  # in short waits: a signal that another thread took is seen between two of them
            try:
                return child.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
    except KeyboardInterrupt:
        return 130
    except OSError as e:
        say("cannot start %s: %s" % ((argv or ["bash"])[0], e.strerror or e))
        return 127
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        stop(child)
        c.dev.stop()
        h.tmp.cleanup()
        if not argv:
            say("stopped.")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
