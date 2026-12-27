#!/usr/bin/env python3
"""`ttt chat`: the thread of a call, and the call itself.

    tiiny-thread.py plan     the first start of `ttt chat`: which thread, which settings
    tiiny-thread.py send     the second start: the message on stdin -> the answer

`plan` reads what the call gave from the environment (TTT_CHAT_T, G_AGENT, …)
and prints, one word on each line: `run`, the thread file, the settings as
JSON, then the settings as flags for the second start. It asks the device
nothing. `send` holds the thread for the call, sends its messages and the new
one, prints the answer as it arrives, and stores the turn only when the answer
is complete.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import tiinylib as t  # noqa: E402
import tiinythread as th  # noqa: E402


def shown(thread):
    return thread.path if thread.is_file else thread.name


def given():
    """The settings that this call gave by flag."""
    env = os.environ
    out = {}
    for key, name in (("agent", "G_AGENT"), ("model", "G_MODEL"), ("max_steps", "G_STEPS"),
                      ("config", "G_CONFIG"), ("device", "G_DEVICE")):
        if env.get(name):
            out[key] = env[name]
    if env.get("G_SMART") == "1":
        out["smart"] = True
    mcp = [m for m in env.get("G_MCP", "").split("\n") if m]
    if mcp:
        out["mcp"] = mcp
    return out


def merge(stored, new):
    out = dict(stored)
    out.update(new)
    return out


def flags(settings):
    """The settings as words of a ttt command line, one flag after the other."""
    out = []
    for key, flag in (("config", "-C"), ("device", "--device"), ("agent", "-A"), ("model", "--model"),
                      ("max_steps", "--max-steps")):
        if settings.get(key):
            out += [flag, str(settings[key])]
    for m in settings.get("mcp") or []:
        out += ["-M", m]
    if settings.get("smart"):
        out.append("--smart")
    for word in out:
        if "\n" in word:
            raise th.ChatError("a setting of the thread has a line break in it: %s" % t.printable(word))
    return out


def plan():
    root = th.store()
    th.wipe(root)
    scope = th.scope_now(os.environ)
    before = th.current(root, scope)
    value = os.environ.get("TTT_CHAT_T", "") if os.environ.get("TTT_CHAT_T_SET") == "1" else None
    thread, made = th.select(root, scope, value)
    if made:
        t.note("ttt chat: new thread %s%s" % (shown(thread), " (before: %s)" % shown(before) if before else ""))
    _, stored, _ = thread.read()
    settings = th.set_line(merge(stored, given()))["set"]
    print("\n".join(["run", thread.path, json.dumps(settings)] + flags(settings)))


def send():
    path = os.environ["TTT_CHAT_FILE"]
    thread = th.Thread(path, is_file=os.path.dirname(path) != os.path.join(th.store(), "threads"))
    text = sys.stdin.read()
    text = text[:-1] if text.endswith("\n") else text       # the here-string of bin/ttt adds one
    settings = json.loads(os.environ.get("TTT_CHAT_SET") or "{}")

    def go():
        with thread.locked():
            _, stored, messages = thread.read()
            ask = [{"role": m["role"], "content": m["content"]} for m in messages]
            ask.append({"role": "user", "content": text})
            got = []
            try:
                finish = t.stream_reply(ask, int(os.environ.get("MAXTOK") or 4096),
                                        smart=os.environ.get("SMART") == "1", into=got)
            except (t.DeviceError, KeyboardInterrupt):
                t.note("ttt chat: the thread %s is unchanged" % shown(thread))
                raise
            lines = [th.set_line(settings, turn=True)] if settings != stored else []
            lines += [{"role": "user", "content": text},
                      {"role": "assistant", "content": "".join(got), "finish": finish}]
            try:
                thread.append(*lines)
            except th.ChatError:
                t.warn("ttt chat: the thread %s is gone; this turn is not stored" % shown(thread))
            if finish == "length":
                t.warn("ttt chat: the answer was cut off at the token limit; it is stored as it is")

    t.run("chat", go)


def main(argv):
    try:
        {"plan": plan, "send": send}[argv[0]]()
    except th.ChatError as e:
        print("ttt chat: %s" % e, file=sys.stderr)
        sys.exit(e.code)


if __name__ == "__main__":
    main(sys.argv[1:])
