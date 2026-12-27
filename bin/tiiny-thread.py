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
    for key in ("agent", "config"):
        if key in new:
            new[key] = full(new[key])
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


def words_error(word, takes, words):
    return th.ChatError("%s takes %s; to send these words as a message: ttt chat -- %s"
                        % (word, takes, " ".join([word] + list(words))), 2)


def named(root, scope, ident):
    """The thread that a sub-verb names: its ID word, else -t, else the current one."""
    value = ident if ident is not None else chosen()
    if value is None and th.current(root, scope) is None:
        raise th.ChatError("this terminal has no thread yet", 2)
    return th.select(root, scope, value, use=False, create=False)[0]


def new(root, scope, words):
    name = ""
    if len(words) == 1 and words[0].startswith("--name="):
        name = words[0][len("--name="):]
    elif len(words) == 2 and words[0] == "--name":
        name = words[1]
    elif words:
        raise words_error("new", "--name=NAME and nothing else", words)
    if words and not name:
        raise th.ChatError("--name needs a name", 2)
    thread, _ = th.select(root, scope, "+" + name)
    settings = merge({}, given(), os.getcwd())
    if settings:
        thread.append(th.set_line(settings))
    print(shown(thread))


def listed(root, scope, words):
    if words not in ([], ["--all"]):
        raise words_error("list", "--all and nothing else", words)
    for row in th.listing(root, scope, every=bool(words)):
        print("%s %s  %d turn%s%s" % ("*" if row["current"] else " ", row["name"], row["turns"],
                                     "" if row["turns"] == 1 else "s",
                                     "  (%s)" % row["scope"] if words else ""))


def save(root, scope, words):
    force = "--force" in words
    words = [w for w in words if w != "--force"]
    if len(words) > 2:
        raise words_error("save", "a thread and a file at most", words)
    thread = named(root, scope, words[0] if words else None)
    thread.read()                       # a file that is no thread is not copied
    if len(words) == 2:
        target = os.path.abspath(words[1])
    else:
        base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
        folder = os.path.join(base, "ttt", "chats")
        os.makedirs(folder, mode=0o700, exist_ok=True)
        title = os.path.splitext(os.path.basename(thread.path))[0]
        target = os.path.join(folder, title + ".jsonl")
    if os.path.realpath(target) == os.path.realpath(thread.path):
        raise th.ChatError("%s is the thread itself" % target, 2)
    if os.path.lexists(target) and not force:
        raise th.ChatError("%s exists; --force overwrites it" % target)
    with open(thread.path, "rb") as f:
        data = f.read()
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    except OSError as e:
        raise th.ChatError("cannot write %s: %s" % (target, e.strerror)) from None
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    print(target)


def rename(root, scope, words):
    if len(words) != 2:
        raise words_error("rename", "the old name and the new name", words)
    thread = th.rename(root, scope, named(root, scope, words[0]), words[1])
    t.note("ttt chat: the thread is now %s" % thread.name)


def delete(root, scope, words):
    if len(words) > 1:
        raise words_error("delete", "one thread at most", words)
    thread = named(root, scope, words[0] if words else None)
    if thread.is_file:
        raise th.ChatError("%s is a file of yours, not a thread in ttt's store; rm removes it" % thread.path, 2)
    os.unlink(thread.path)
    th.forget(root, scope, thread)
    t.note("ttt chat: deleted the thread %s" % thread.name)


def clear(root, scope, words):
    if len(words) > 1:
        raise words_error("clear", "one thread at most", words)
    thread = named(root, scope, words[0] if words else None)
    with thread.locked():
        thread.clear()
    t.note("ttt chat: cleared the thread %s" % shown(thread))


def rewind(root, scope, words):
    if len(words) > 1:
        raise words_error("rewind", "one number at most (-t names the thread)", words)
    count = words[0] if words else "1"
    if not (count.isascii() and count.isdigit() and int(count) > 0):
        raise th.ChatError("rewind takes a whole number above 0, not '%s'" % t.printable(count), 2)
    thread = named(root, scope, None)
    with thread.locked():
        removed = thread.rewind(int(count))
    t.note("ttt chat: removed %d turn%s from the thread %s" % (removed, "" if removed == 1 else "s", shown(thread)))


def edit(root, scope, words):
    import shlex
    import shutil
    import subprocess
    if len(words) > 1:
        raise words_error("edit", "one thread at most", words)
    thread = named(root, scope, words[0] if words else None)
    # The lock holds from the copy to the replace: a call that stores a turn in
    # between would lose it, so that call is refused while the editor is open.
    with thread.locked():
        editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or "vi"
        folder = os.path.join(root, "edits")
        os.makedirs(folder, mode=0o700, exist_ok=True)
        copy = os.path.join(folder, "%s.%d.jsonl" % (os.path.splitext(os.path.basename(thread.path))[0], os.getpid()))
        fd = os.open(copy, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f, open(thread.path, "rb") as src:
            shutil.copyfileobj(src, f)
        try:
            rc = subprocess.call(shlex.split(editor) + [copy])
        except (OSError, ValueError) as e:
            os.unlink(copy)
            raise th.ChatError("cannot start the editor '%s': %s" % (t.printable(editor), e)) from None
        if rc != 0:
            os.unlink(copy)
            raise th.ChatError("the editor ended with exit code %d; the thread is unchanged" % rc)
        try:
            th.Thread(copy, is_file=True).read()
        except th.ChatError as e:
            raise th.ChatError("the edit is not a valid thread (%s). The thread is unchanged. Your edit is in %s"
                               % (str(e).replace(copy + ": ", ""), copy)) from None
        try:
            os.replace(copy, thread.path)
        except OSError:         # a transcript file on another filesystem than the store
            try:
                with open(copy, "rb") as src:
                    th.replace_file(thread.path, lambda f: shutil.copyfileobj(src, f))
            except OSError as e:
                raise th.ChatError("cannot write %s: %s. The thread is unchanged. Your edit is in %s"
                                   % (thread.path, e.strerror, copy)) from None
            os.unlink(copy)

def later(root, scope, words):
    raise th.ChatError("background runs (fg, bg) are not in this version of ttt chat", 2)


VERBS = {"unset": unset, "new": new, "list": listed, "save": save, "rename": rename, "delete": delete,
         "clear": clear, "rewind": rewind, "edit": edit, "fg": later, "bg": later}


def verb(argv):
    root = th.store()
    th.wipe(root)
    scope = th.scope_now(os.environ)
    VERBS[argv[0]](root, scope, argv[1:])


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
    if has_text and thread.is_file and stored.get("mcp"):
        # An MCP file starts programs, and this one was named by a file, not by the person now.
        t.warn("ttt chat: this transcript starts tools from: %s" % " ".join(t.printable(m) for m in stored["mcp"]))
    if has_text and thread.is_file:
        # The same for what picks the unit and the agent: an agent file can name MCP files,
        # and a config or a device says where the text goes.
        picked = ["%s=%s" % (k, t.printable(stored[k])) for k in ("agent", "config", "device")
                  if stored.get(k) and k not in new and settings.get(k) == stored[k]]
        if picked:
            t.warn("ttt chat: this transcript sets: %s" % " ".join(picked))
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
            except (t.DeviceError, KeyboardInterrupt) as e:
                t.note("ttt chat: the thread %s is unchanged" % shown(thread))
                if messages and getattr(e, "status", None) in (400, 413):
                    t.note("ttt chat: if the thread is too long for the model, ttt chat rewind N "
                           "or ttt chat clear makes it shorter")
                raise
            if not "".join(got).strip():
                # An empty assistant message in the thread would go to the device in each later call.
                raise th.ChatError("the device gave an empty answer; the thread %s is unchanged" % shown(thread))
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
