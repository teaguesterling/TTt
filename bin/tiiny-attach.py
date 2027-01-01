#!/usr/bin/env python3
"""Attachments for `--attach FILE` (`-a`) and `@path` words. No device, no key.

    tiiny-attach.py files CMD [--attach=FILE …] -- [WORD …]
        Check each file -> line 1: a JSON list of absolute paths, the --attach files
        and then the files of the @path words; line 2: how many are pictures.
        An error: one line, exit 2.
    tiiny-attach.py words [WORD …]
        The words with each @path replaced by the name of its file, NUL after each.
    tiiny-attach.py blocks      (TTT_ATTACH: the JSON list; the text on stdin)
        The text, then each text file as a fenced block that carries its name.
        A picture is not text: tiinylib sends it beside the text.

An @path is a word that starts with @./, @../, @/ or @~/. Only the words that a
person typed as arguments come here (a command substitution is typed text), and
not the words after `--`. A text from a pipe, --file or a template is never searched.
An @path reads a regular file inside the current folder tree only; -a has no such rule.
Both -a and @path obey the deny list (deny_rule).
"""
import fnmatch
import json
import os
import re
import stat
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import tiinylib  # noqa: E402

AT = re.compile(r"@(?:\./|\.\./|/|~/)\S*\Z")
MARKS = ".,;:!?)]}'\""          # after a path in a sentence; not part of it
MAX_TEXT = 1024 * 1024          # all text attachments of one message
MAX_PICTURE = 32 * 1024 * 1024  # one picture
SECRET_DIRS = (".ssh", ".config", ".codex", ".pi", ".gnupg", ".claude", ".aws", ".kube", ".docker", ".azure", ".password-store",
               ".local/tiiny", ".local/share/tiiny-pcsvr")      # under the home folder
SECRET_HOME_FILES = (".netrc", ".git-credentials", ".npmrc", ".pypirc", ".vault-token", ".dockercfg", ".s3cfg", ".boto",
                     ".terraform.d/credentials.tfrc.json")
SECRET_HOME_PREFIXES = (".claude.json",)      # the file and its backups
SECRET_TREES = ("/root", "/etc/borgmatic.d", "/proc", "/sys")
SECRET_FILES = ("/etc/shadow", "/etc/shadow-", "/etc/gshadow")
SECRET_PARTS = re.compile(r"token|secret|service[-_]account", re.I)      # anywhere in the last part of the name
SECRET_ENDS = (".env", ".pem", ".key", ".p12", ".pfx", ".kdbx", ".tfvars", ".jks", ".keystore", ".ppk")
SECRET_STARTS = ("token", "secret", "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", ".env", "service-account")
SECRET_NAMES = ("auth.json", "models.json", "credentials", "credentials.json", "kubeconfig", ".pgpass", ".my.cnf",
                ".htpasswd", "oauth.json")


class Refused(Exception):
    pass


def shown(path):
    return re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", path)


def open_regular(path, ident=None):
    """tiinylib.open_regular, with Refused for its errors."""
    try:
        return tiinylib.open_regular(path, ident)
    except tiinylib.Changed as e:
        raise Refused(str(e)) from None
    except OSError as e:
        raise Refused("cannot read %s: %s" % (shown(path), e.strerror)) from None


def too_large(what):
    return "%s: the text attachments of one message must total at most 1 MiB" % what


def under(path, folder):
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def env_places():
    """(variable, path, is a folder) for each place that an environment variable names and the ttt code reads."""
    for var, path, folder in (("XDG_CONFIG_HOME", os.environ.get("XDG_CONFIG_HOME"), True),
                              ("TIINY_AUTH_DIR", os.environ.get("TIINY_AUTH_DIR"), True),
                              ("TIINY_TOKEN_FILE", os.environ.get("TIINY_TOKEN_FILE"), False),
                              ("TTT_SELECT_CONFIG", os.environ.get("TTT_SELECT_CONFIG"), False),
                              ("TTT_CONFIG", os.environ.get("TTT_CONFIG"), False),
                              ("PCSVR_DIR", os.environ.get("PCSVR_DIR"), True)):
        if path and (var != "TTT_SELECT_CONFIG" or tiinylib.is_config_path(path)):      # a bare name is not a path
            yield var, os.path.realpath(os.path.expanduser(path)), folder


def places(homes, entry):
    """Where an entry of the home folder is: by its name, and where a link at that name leads."""
    named = {os.path.join(h, entry) for h in homes}
    return named | {os.path.realpath(p) for p in named}


def vendor_configs():
    """(the real path of each vendor config that devices.toml names, or of the selected one; why the selected device is not known, or "").
    A devices.toml that cannot be read is Refused: the deny list cannot be known. A config file that does not exist holds no secret."""
    try:
        entries = tiinylib._registry_entries()
    except tiinylib.DeviceError as e:
        raise Refused("%s, so the deny list cannot be checked" % e) from None
    if not all(isinstance(e["config"], str) for e in entries if "config" in e):
        raise Refused("devices.toml: config must be a string, so the deny list cannot be checked")
    found = {tiinylib._expand(e["config"]) for e in entries if e.get("config")}
    why = ""
    try:
        found.add(tiinylib.selected_vendor_config())
    except tiinylib.DeviceError as e:
        sel = os.environ.get("TTT_SELECT_CONFIG")
        var, unit = ("TTT_SELECT_CONFIG", sel) if sel else ("TTT_DEVICE", os.environ.get("TTT_DEVICE"))
        if not (tiinylib.is_config_path(sel) or unit in {d.get("name") for d in entries}):
            why = "$%s names '%s', which is not a known device" % (var, unit)
    return {os.path.realpath(p) for p in found if p}, why


def deny_rule(real, home):
    """The rule of the deny list that a resolved path matches, or None. Reads nothing."""
    homes = {home, os.path.realpath(home)}
    for d in SECRET_DIRS:
        if any(under(real, place) for place in places(homes, d)):
            return "under ~/" + d
    for f in SECRET_HOME_FILES:
        if any(real == place for place in places(homes, f)):
            return "the file ~/" + f
    name_home = os.path.basename(real)
    for pre in SECRET_HOME_PREFIXES:
        if name_home.startswith(pre) and os.path.dirname(real) in homes:
            return "the file ~/%s*" % pre
        for h in homes:     # an entry of the home folder that is a link: the file behind it
            try:
                entries = [e for e in os.listdir(h) if e.startswith(pre)]
            except OSError:
                continue
            if any(real == os.path.realpath(os.path.join(h, e)) for e in entries):
                return "the file ~/%s*" % pre
    for tree in SECRET_TREES:
        if under(real, tree):
            return "under " + tree
    if real in SECRET_FILES:
        return "the file " + real
    for var, path, folder in env_places():
        if (under(real, path) if folder else real == path):
            return ("under $" if folder else "the file $") + var
    configs, why = vendor_configs()
    if real in configs:
        return "a vendor config of a device"
    if why:
        raise Refused("%s, so the deny list cannot be checked" % why)
    name = os.path.basename(real).lower()
    for end in SECRET_ENDS:
        if name.endswith(end):
            return "name ends in " + end
    for start in SECRET_STARTS:
        if name.startswith(start):
            return "name starts with " + start
    if name in SECRET_NAMES:
        return "name is " + name
    if SECRET_PARTS.search(name):
        return "name holds token, secret or service-account"
    parts = real.split("/")
    if parts[-1] in ("config", "config.worktree") and any(p == ".git" or p.endswith(".git") for p in parts[:-1]):
        return "the config of a git repository"
    if os.path.dirname(real) == "/etc/ssh" and fnmatch.fnmatch(name, "ssh_host_*_key"):
        return "a host key of ssh"
    return None


def check_deny(path):
    rule = deny_rule(os.path.realpath(path), os.path.expanduser("~"))
    if rule:
        raise Refused("%s is on the deny list (%s)" % (shown(path), rule))


def opened(path, ident=None):
    """The open file of a regular file, and its stat. The deny list is checked on the file that is open
    (its real path from the descriptor), so a link swapped after check_deny cannot lead round it."""
    f, st = open_regular(path, ident)
    real = os.path.realpath("/proc/self/fd/%d" % f.fileno())
    rule = deny_rule(real, os.path.expanduser("~"))
    if rule:
        f.close()
        raise Refused("%s is on the deny list (%s)" % (shown(path), rule))
    return f, st


def text_of(path, ident=None):
    """(the text of a file that can go into a message, its identity from the open file). Refused: every other file."""
    try:
        st = os.stat(path)
    except OSError:
        raise Refused("no such file: %s" % shown(path)) from None
    if stat.S_ISDIR(st.st_mode):
        raise Refused("%s is a folder" % shown(path))
    if not stat.S_ISREG(st.st_mode):
        raise Refused("%s is not a regular file" % shown(path))
    if st.st_size > MAX_TEXT:
        raise Refused(too_large(shown(path)))
    f, st = opened(path, ident)
    with f:
        try:
            raw = f.read(MAX_TEXT + 1)
        except OSError as e:
            raise Refused("cannot read %s: %s" % (shown(path), e.strerror)) from None
    if len(raw) > MAX_TEXT:
        raise Refused(too_large(shown(path)))
    try:
        if b"\0" in raw:
            raise ValueError
        return raw.decode("utf-8"), tiinylib.identity(st)
    except ValueError:
        raise Refused("%s is not text; for a document, try: ttt duckeye FILE | ttt ask …" % shown(path)) from None


def check(path):
    """Can this file go with a message? A picture is only looked at, not read.
    The identity that comes back is the one of the open file that was checked, not of a new stat by path."""
    check_deny(path)
    if not tiinylib.picture_kind(path):
        return text_of(path)[1]
    try:
        st = os.stat(path)
    except OSError:
        raise Refused("no such file: %s" % shown(path)) from None
    if not stat.S_ISREG(st.st_mode):
        raise Refused("%s is not a regular file" % shown(path))
    if not st.st_size:
        raise Refused("%s is empty" % shown(path))
    if st.st_size > MAX_PICTURE:
        raise Refused("%s is a picture of %d MiB; the most is 32 MiB" % (shown(path), -(-st.st_size // (1024 * 1024))))
    f, st = opened(path)
    with f:
        head = f.read(16)
    if not tiinylib.picture_matches(path, head):
        raise Refused("%s is not a %s picture" % (shown(path), tiinylib.picture_kind(path)))
    return tiinylib.identity(st)


def inside(token):
    """The path of an @./ word. Refused: every other @path word, and a path part that starts with a dot."""
    where = "use -a FILE for such a file"
    if not token.startswith("@./"):
        raise Refused("%s is outside the current folder; %s" % (shown(token), where))
    cwd = os.path.realpath(os.getcwd())
    if cwd in ("/", os.path.realpath(os.path.expanduser("~"))):
        raise Refused("@path is not read when the current folder is / or your home folder; use -a FILE")
    if any(part.startswith(".") for part in token[3:].split("/")):
        raise Refused("%s has a part that starts with a dot; %s" % (shown(token), where))
    return token[1:], cwd


def at_file(token):
    """An @path word -> (the path, the marks after it). The longest path that is a file wins."""
    path, cwd = inside(token)
    tail = ""
    while not os.path.lexists(path) and path and path[-1] in MARKS:
        path, tail = path[:-1], path[-1] + tail
    if not os.path.lexists(path):
        raise Refused("no such file: %s" % shown(token[1:]))
    if os.path.islink(path):
        raise Refused("%s is a symbolic link; use -a FILE" % shown(path))
    real = os.path.realpath(path)
    if not under(real, cwd):
        raise Refused("%s is outside the current folder; use -a FILE" % shown(path))
    if any(part.startswith(".") for part in os.path.relpath(real, cwd).split("/")):
        raise Refused("%s leads to a part that starts with a dot; use -a FILE" % shown(path))
    return path, tail


def split(word, scan=True):
    """A typed word -> its pieces: (text, None) or (the name, the path of an @path)."""
    for piece in re.split(r"(\s+)", word):
        if scan and AT.match(piece):
            path, tail = at_file(piece)
            yield os.path.basename(path) + tail, path
        else:
            yield piece, None


def block(path, ident=None):
    """The fenced block of a text file. ident: what the first read saw; a file that is not that file now is refused."""
    try:
        text = text_of(path, ident)[0]
    except Refused as e:
        if ident is None or "changed since" in str(e):
            raise
        raise Refused("%s changed since it was checked (%s)" % (shown(path), e)) from None
    ticks = "`" * max(3, 1 + max((len(m) for m in re.findall(r"`+", text)), default=0))
    name = re.sub(r"[`\x00-\x1f\x7f-\x9f]", "_", os.path.basename(path))
    return "%s%s\n%s%s%s" % (ticks, name, text, "" if text.endswith("\n") or not text else "\n", ticks)


def scan_of(flags, count):
    """How many words are scanned for @path: all, or the number of --scan=N (the words before `--`)."""
    for f in flags:
        if f.startswith("--scan="):
            return min(count, int(f[len("--scan="):]))
    return count


def total_text(paths):
    """All text attachments of one message must fit in 1 MiB."""
    total = sum(os.path.getsize(p) for p in paths if not tiinylib.picture_kind(p))
    if total > MAX_TEXT:
        raise Refused("the text attachments are %d KiB in all; one message takes at most 1 MiB" % (-(-total // 1024)))


def main(argv):
    mode, rest = argv[0], argv[1:]
    if mode == "files":
        who, rest = rest[0], rest[1:]
        cut = rest.index("--")
        paths = [a[len("--attach="):] for a in rest[:cut] if a.startswith("--attach=")]
        words = rest[cut + 1:]
        try:
            for word in words[:scan_of(rest[:cut], len(words))]:
                paths += [path for _, path in split(word) if path]
            idents = [check(path) for path in paths]
            total_text(paths)
        except Refused as e:
            print("ttt %s: --attach: %s" % (who, e), file=sys.stderr)
            return 2
        print(json.dumps([os.path.abspath(p) for p in paths]))
        print(sum(1 for p in paths if tiinylib.picture_kind(p)))
        print(json.dumps(idents))
    elif mode == "words":
        n = scan_of(rest[:1], len(rest) - 1) if rest[:1] and rest[0].startswith("--scan=") else len(rest)
        words = rest[1:] if rest[:1] and rest[0].startswith("--scan=") else rest
        try:
            out = ["".join(text for text, _ in split(word, i < n)) + "\0" for i, word in enumerate(words)]
        except Refused as e:
            print("ttt: --attach: %s" % e, file=sys.stderr)
            return 2
        sys.stdout.write("".join(out))
    elif mode == "blocks":
        paths = json.loads(os.environ.get("TTT_ATTACH") or "[]")
        idents = json.loads(os.environ.get("TTT_ATTACH_SIZES") or "[]") or [None] * len(paths)
        try:
            for p in paths:         # a second guard: the deny list again, at the send
                check_deny(p)
            blocks = [block(p, n) for p, n in zip(paths, idents) if not tiinylib.picture_kind(p)]
        except Refused as e:
            print("ttt: --attach: %s" % e, file=sys.stderr)
            return 2
        sys.stdout.write("\n\n".join([sys.stdin.read()] + blocks))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
