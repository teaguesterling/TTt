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


def merge(stored, new, cwd):
    """The stored settings with those of this call over them. A file value (one
    with a /) becomes an absolute path, so it holds from another folder. -C and
    --device both pick the unit, so a new one takes the other away."""
    def full(value):
        return os.path.normpath(os.path.join(cwd, value)) if "/" in value else value
    new = dict(new)
    if "agent" in new:
        new["agent"] = full(new["agent"])
    if "mcp" in new:
        new["mcp"] = [full(m) for m in new["mcp"]]
    out = dict(stored)
    if "config" in new:
        out.pop("device", None)
    elif "device" in new:
        out.pop("config", None)
    out.update(new)
    return th.set_line(out)["set"]


UNSET = {"agent": "agent", "model": "model", "smart": "smart", "mcp": "mcp", "max-steps": "max_steps",
         "config": "config", "device": "device"}


def status(thread):
    _, settings, messages = thread.read()
    turns = sum(1 for m in messages if m["role"] == "user")
    out = ["thread: %s" % shown(thread), "file: %s" % thread.path]
    for key in th.KEYS:
        if settings.get(key):
            value = settings[key]
            out.append("%s: %s" % (key.replace("_", "-"), " ".join(value) if isinstance(value, list)
                                   else "yes" if value is True else value))
    out.append("length: %d turn%s" % (turns, "" if turns == 1 else "s"))
    return "\n".join(out)


def chosen():
    """The -t value of this call, or None."""
    return os.environ.get("TTT_CHAT_T", "") if os.environ.get("TTT_CHAT_T_SET") == "1" else None


def unset(root, scope, words):
    if not words or any(w not in UNSET and w != "all" for w in words):
        raise th.ChatError("unset takes one or more of: %s, all" % ", ".join(UNSET), 2)
    thread, _ = th.select(root, scope, chosen(), use=False, create=False)
    with thread.locked():
        _, stored, _ = thread.read()
        left = {} if "all" in words else {k: v for k, v in stored.items() if k not in [UNSET[w] for w in words]}
        if left != stored:
            thread.append(th.set_line(left))


def verb(argv):
    root = th.store()
    th.wipe(root)
    scope = th.scope_now(os.environ)
    {"unset": unset}[argv[0]](root, scope, argv[1:])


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
    new, has_text = given(), os.environ.get("TTT_CHAT_HAS", "1") != "0"
    if not has_text and not new and chosen() is None and before is None:
        print("this terminal has no thread yet; ttt chat \"your text\" starts one")
        return
    thread, made = th.select(root, scope, chosen())
    if made:
        t.note("ttt chat: new thread %s%s" % (shown(thread), " (before: %s)" % shown(before) if before else ""))
    _, stored, _ = thread.read()
    settings = merge(stored, new, os.getcwd())
    if has_text:
        print("\n".join(["run", thread.path, json.dumps(settings)] + flags(settings)))
    elif new:                   # a call with settings and no message: store them, send nothing
        if settings != stored:
            with thread.locked():
                thread.append(th.set_line(settings))
    else:
        print(status(thread))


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
        if argv[0] == "verb":
            return verb(argv[1:])
        {"plan": plan, "send": send}[argv[0]]()
    except th.ChatError as e:
        print("ttt chat: %s" % e, file=sys.stderr)
        sys.exit(e.code)


if __name__ == "__main__":
    main(sys.argv[1:])
