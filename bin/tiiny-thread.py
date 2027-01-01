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
    return t.printable(thread.path if thread.is_file else thread.name)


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


RISKY = ("agent", "mcp", "config", "device")     # these start programs or say where the text goes
POLICIES = ("all", "none", "known", "warn", "ask")
NAME = __import__("re").compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*\Z")


def policy():
    """The trust policy for a transcript file -> (mode, the keys that may act anyway)."""
    raw = os.environ.get("TTT_CHAT_TRUST") or "known"
    if raw in POLICIES:
        return raw, ()
    keys = [k for k in raw.split(",") if k]
    if keys and all(k in RISKY for k in keys):
        return "known", tuple(keys)
    raise th.ChatError("--trust (or the chat.trust setting) is '%s'; it takes %s, or a list of %s with commas"
                       % (t.printable(raw), ", ".join(POLICIES), ", ".join(RISKY)), 2)


def risky(settings):
    """The settings that are a path -> [(key, value)]. A bare name can only come
    from the person's own config, so it is no risk."""
    def path(value):
        return not NAME.match(value) or value.endswith((".json", ".md"))
    out = [(k, settings[k]) for k in ("agent", "config", "device") if settings.get(k) and path(settings[k])]
    return out + [("mcp", m) for m in settings.get("mcp") or [] if path(m)]


def needs_mark(thread):
    """Does this thread need a signature? Not in ttt's store, not in its folder of saved chats."""
    return thread.is_file and not th.trusted_place(thread.path)


def vouched(thread, stored):
    """Are the stored settings ttt's own work for this person, or free of risk?"""
    if not needs_mark(thread) or not risky(stored):
        return True
    last = thread.last_set()
    return last is not None and th.signed(last, thread.path)


def say_yes(what):
    """--trust=ask: one question on the terminal -> yes or no. No terminal: no."""
    try:
        with open("/dev/tty", "r+") as tty:
            tty.write("ttt chat: this transcript sets: %s\nLet them act? [y/N] " % what)
            tty.flush()
            return tty.readline().strip().lower() in ("y", "yes")
    except OSError:
        return False


UNSET = {"agent": "agent", "model": "model", "smart": "smart", "think": "smart", "mcp": "mcp",
         "max-steps": "max_steps",
         "config": "config", "device": "device"}


def status(thread):
    _, settings, messages = thread.read()
    turns = sum(1 for m in messages if m["role"] == "user")
    out = ["thread: %s" % shown(thread), "file: %s" % t.printable(thread.path)]
    for key in th.KEYS:
        if settings.get(key):
            value = settings[key]
            # A transcript file is data: its values must not drive the terminal.
            out.append("%s: %s" % (key.replace("_", "-"), t.printable(
                " ".join(map(str, value)) if isinstance(value, list) else "yes" if value is True else str(value))))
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
            thread.append(th.set_line(left, sig=needs_mark(thread) and vouched(thread, stored) and thread.path))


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
        print("%s %s  %d turn%s%s" % ("*" if row["current"] else " ", t.printable(row["name"]), row["turns"],
                                     "" if row["turns"] == 1 else "s",
                                     "  (%s)" % t.printable(str(row["scope"])) if words else ""))


def save(root, scope, words):
    force = "--force" in words
    words = [w for w in words if w != "--force"]
    if len(words) > 2:
        raise words_error("save", "a thread and a file at most", words)
    thread = named(root, scope, words[0] if words else None)
    thread.read()                       # a file that is no thread is not copied
    if len(words) == 2:
        target = os.path.abspath(words[1])
        if os.path.islink(target):
            # The write replaces a link; the checks below must judge the place where the file lands.
            raise th.ChatError("%s is a link; ttt does not save onto a link" % target, 2)
        target = os.path.join(os.path.realpath(os.path.dirname(target)), os.path.basename(target))
    else:
        folder = th.chats_dir()
        for part in (th.state_dir(), folder):
            if not th.own_dir(part):
                raise th.ChatError("%s is not a folder that only you can write; ttt does not save there" % part)
        title = os.path.splitext(os.path.basename(thread.path))[0]
        target = os.path.join(folder, title + ".jsonl")
    if os.path.realpath(target) == os.path.realpath(thread.path):
        raise th.ChatError("%s is the thread itself" % target, 2)
    if os.path.lexists(target) and not force:
        raise th.ChatError("%s exists; --force overwrites it" % target)
    lines = thread.lines()
    _, stored, _ = thread.read()
    # Every settings line counts, not only the last: a rewind makes an older line the current one.
    loose = [] if not needs_mark(thread) else [
        pair for line in lines if "set" in line and not th.signed(line, thread.path) for pair in risky(line["set"])]
    if th.trusted_place(target) and (loose or not vouched(thread, stored)):
        # ttt's own folder is trusted: a copy there must not make these settings act.
        raise th.ChatError("this transcript sets: %s\n  ttt did not write these settings for you, so ttt does not "
                           "copy them to its own folder of saved chats.\n  Continue the transcript with -Y first, "
                           "or name a file to save to." % " ".join("%s=%s" % (k, t.printable(v))
                                                                  for k, v in (loose or risky(stored))), 2)
    if not th.trusted_place(target):
        # ttt signs what it wrote for you, so the copy continues with no trust flag. A signature
        # is for one file, so each line that was ttt's work gets the signature of the new file.
        for i, line in enumerate(lines):
            if "set" in line and risky(line["set"]) and (not needs_mark(thread) or th.signed(line, thread.path)):
                mark = th.signature(line["set"], target)
                lines[i] = dict({k: v for k, v in line.items() if k != "sig"}, **({"sig": mark} if mark else {}))
    try:
        th._write(target, lines)
    except OSError as e:
        raise th.ChatError("cannot write %s: %s" % (target, e.strerror)) from None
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
        raise th.ChatError("%s is a file of yours, not a thread in ttt's store; rm removes it" % t.printable(thread.path), 2)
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
    th.sweep_edits(root)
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
        out.append("--think")
    for word in out:
        if "\n" in word:
            raise th.ChatError("a setting of the thread has a line break in it: %s" % t.printable(word))
    return out


def plan():
    root = th.store()
    th.wipe(root)
    th.sweep_edits(root)
    mode, allowed = policy()
    yes = os.environ.get("TTT_CHAT_YES") == "1"       # -Y or --trust=all on this call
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
    # A transcript file is data, and it can come from another place. Its settings
    # that start programs (mcp, agent) or say where the text goes (config, device)
    # act by themselves only when ttt wrote them for this person, when they are
    # bare names of the person's own config, or when this call gives them again.
    marks, run = [], settings
    ours = vouched(thread, stored)
    loose = [] if ours else [(k, v) for k, v in risky(stored) if k not in new]
    if mode == "none" and needs_mark(thread):
        run = merge({}, new, os.getcwd())           # the settings of the file stay in it, and do not act
    elif has_text and loose:
        ask = [(k, v) for k, v in loose if k not in allowed]
        shown_ask = " ".join("%s=%s" % (k, t.printable(v)) for k, v in ask)
        if ask and mode == "ask" and say_yes(shown_ask):
            yes = True
        elif ask and mode == "warn":
            tools = [v for k, v in ask if k == "mcp"]
            rest = ["%s=%s" % (k, t.printable(v)) for k, v in ask if k != "mcp"]
            if tools:
                t.warn("ttt chat: this transcript starts tools from: %s" % " ".join(t.printable(m) for m in tools))
            if rest:
                t.warn("ttt chat: this transcript sets: %s" % " ".join(rest))
        elif ask and not (mode == "all" or yes):
            raise th.ChatError("this transcript sets: %s\n  ttt did not write these settings for you, and they can start "
                               "programs or send your text to another device.\n  Give them yourself (-A, -M, -C, "
                               "--device), accept them with -Y (--trusted), or go on without them with -U "
                               "(--untrusted)." % shown_ask, 2)
        if not yes and any(k in ("config", "device") for k, _ in loose):
            marks.append("nokey")       # the key of the environment is not for a device that a file picked
    sign = needs_mark(thread) and mode != "none" and (ours or not loose or yes)
    if sign:
        marks.append("sign")
        if not ours:
            marks.append("resign")      # the settings were not signed: write the line also when nothing changed
    if has_text:
        print("\n".join([" ".join(["run"] + marks), thread.path, json.dumps(settings)] + flags(run)))
    elif new:                   # a call with settings and no message: store them, send nothing
        if settings != stored:
            with thread.locked():
                thread.append(th.set_line(settings, sig=needs_mark(thread) and ours and thread.path))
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
            hidden = set()

            def clean(value):
                value, names = t.scrub(value)
                hidden.update(names)
                return value
            said = clean(text)
            ask = [{"role": m["role"], "content": clean(m["content"])} for m in messages]
            ask.append({"role": "user", "content": said})
            if hidden:
                t.warn("ttt chat: secret values removed from the text: %s" % " ".join(sorted(hidden)))
            got = []
            try:
                limit = t.max_tokens(int(os.environ.get("MAXTOK") or 4096))
                finish = t.stream_reply(ask, limit,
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
            marks = os.environ.get("TTT_CHAT_MARKS", "").split()
            lines = []
            if settings != stored or "resign" in marks:
                lines = [th.set_line(settings, turn=settings != stored, sig="sign" in marks and thread.path)]
            lines += [{"role": "user", "content": said},
                      {"role": "assistant", "content": clean("".join(got)), "finish": finish}]
            try:
                thread.append(*lines)
            except th.ChatError:
                t.warn("ttt chat: the thread %s is gone; this turn is not stored" % shown(thread))
            if finish == "length":
                t.cut_warning(limit)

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
