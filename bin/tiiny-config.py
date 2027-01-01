#!/usr/bin/env python3
"""`ttt config`: the units this computer knows, by name, and which one is the default.

    ttt config                     list them
    ttt config add NAME            name the unit `tiiny` is logged in to now
    ttt config default [NAME|--none]
    ttt config remove NAME
    ttt config list | keys         the settings that are set; every setting
    ttt config get KEY | set KEY VALUE | unset KEY
    ttt config dir [--all]         the folder of the config file; --all, every place

It keeps no store of its own. A named unit is the vendor's config file under
another name (~/.local/tiiny/NAME.json, what `-C NAME` reads), and the default is
a TTT_DEVICE line in the ttt config file. Units described in ttt/devices.toml are
listed too, but that file is the user's to edit. Nothing here contacts a device,
and no key is ever printed.
"""
import argparse
import contextlib
import fcntl
import os
import re
import sys
import tempfile

import tiinylib as t

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
ENV_NAME = re.compile(r"[A-Z_][A-Z0-9_]*")
BOOL = ("1", "0", "true", "false", "yes", "no", "on", "off")
WS = " \t\v\f\r"        # the spaces that the reader in ttt removes: ASCII only


def table():
    """config-keys.tsv -> {key: (environment name, scope, type, help)}, in file order."""
    rows = {}
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config-keys.tsv"),
              encoding="utf-8") as f:
        for line in f:
            if line.strip() and not line.startswith("#"):
                key, env, scope, kind, text = line.rstrip("\n").split("\t")
                rows[key] = (env, scope, kind, text)
    return rows


KEYS = table()


class Usage(Exception):
    pass


def unit_file(name):
    return t._expand("%s/%s.json" % (t.VENDOR_DIR, name))


def settings_file():
    return os.environ["TTT_CONFIG"]


def check_name(name):
    # `config` is the vendor's own default file, not a unit.
    if not NAME.fullmatch(name) or name == "config" or name.endswith(".json"):
        raise Usage("'%s' can't be a device name: use letters, digits, . _ - "
                    "(and not 'config' or a .json ending)" % t.printable(name))
    return name


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeDecodeError) as e:
        raise t.DeviceError("cannot read %s: %s" % (path, e), "config") from None


def write(path, text, mode=0o600, follow=True):
    """Replace `path` in one step. With `follow`, a symlink (a dotfiles repo, say)
    stays one and its target is rewritten, with the target's mode. Without it the
    link itself is replaced, with `mode`: a unit file holds a key."""
    if follow:
        path = os.path.realpath(path)
    tmp = None
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        if follow and os.path.exists(path):
            mode = os.stat(path).st_mode & 0o777
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".ttt-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except OSError as e:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)
        raise t.DeviceError("cannot write %s: %s" % (path, e), "config") from None


def read_raw(path):
    """The file with its own line ends: read() drops each \\r."""
    try:
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeDecodeError) as e:
        raise t.DeviceError("cannot read %s: %s" % (path, e), "config") from None


def parse(line):
    """One line of the config file -> (device name or "", environment name, value),
    or None for a line that sets nothing. The rules are those of the reader in ttt."""
    line = line.rstrip("\r").lstrip(WS)
    if not line or line.startswith("#") or "=" not in line:
        return None
    key, value = line.split("=", 1)
    key, value = key.rstrip(WS), value.strip(WS)
    value = value[1:] if value.startswith('"') else value
    value = value[:-1] if value.endswith('"') else value
    if ENV_NAME.fullmatch(key):
        return "", key, value
    if key in KEYS:
        return "", KEYS[key][0], value
    if key.startswith("device."):
        rest = key[len("device."):]
        for part in sorted(KEYS, key=len, reverse=True):         # the longest key first
            if rest.endswith("." + part) and len(rest) > len(part) + 1 and KEYS[part][1] == "any":
                return rest[:-len(part) - 1], KEYS[part][0], value
    return None


def entries():
    """[(line number, device, environment name, value)] of the config file."""
    out = []
    for n, line in enumerate(read_raw(settings_file()).split("\n"), 1):
        got = parse(line)
        if got:
            out.append((n,) + got)
    return out


def change(env, device, new):
    """The one function that changes the file. Every line that sets `env` for
    `device` ("" is the general scope) goes; `new`, if any, takes the place of the
    first of them, or comes last. Lines are split on \\n only, and each other line
    keeps its bytes. -> how many lines went."""
    path = settings_file()
    if new is None and not os.path.exists(path):
        return 0                          # nothing to take out: make no folder
    with locked(path):
        return _change(path, env, device, new)


@contextlib.contextmanager
def locked(path):
    """One writer at a time: a second ttt waits here, then reads what the first
    wrote. The lock is on the folder of the file, so no lock file stays behind.
    A folder that can be written but not opened (mode 0300) gets no lock."""
    folder = os.path.dirname(os.path.realpath(path))
    fd = None
    try:
        os.makedirs(folder, mode=0o700, exist_ok=True)
        fd = os.open(folder, os.O_RDONLY)
    except PermissionError:
        pass
    except OSError as e:
        raise t.DeviceError("cannot write %s: %s" % (path, e), "config") from None
    try:
        if fd is not None:
            fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        if fd is not None:
            os.close(fd)


def _change(path, env, device, new):
    text = read_raw(path)
    end = "\r\n" if text.split("\n", 1)[0].endswith("\r") else "\n"
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()                       # the file ends with an end-of-line
    elif end == "\r\n":
        lines[-1] += "\r"                 # the last line had none: it gets the file's
    out, gone, placed = [], 0, False
    for line in lines:
        got = parse(line)
        if got and got[:2] == (device, env):
            gone += 1
            if new is not None and not placed:
                out.append(new + end.rstrip("\n"))
                placed = True
            continue
        out.append(line)
    if new is not None and not placed:
        out.append(new + end.rstrip("\n"))
    if gone or new is not None:
        write(path, "".join(ln + "\n" for ln in out))      # a new file: 0600
    return gone


def file_default():
    """The device that the config file sets: `device = NAME` or the older
    TTT_DEVICE=NAME. They are one key, and the later line wins, as in ttt."""
    found = ""
    for _n, device, env, value in entries():
        if not device and env == "TTT_DEVICE" and value:
            found = value
    return found


def set_default(name):
    # The older form is written: a ttt from before the settings reads it too.
    change("TTT_DEVICE", "", "TTT_DEVICE=%s" % name if name else None)


def sources():
    """What ttt took from the file for this run: {environment name: (line, scope)}."""
    out = {}
    for row in os.environ.get("TTT_CONFIG_SOURCES", "").splitlines():
        env, line, scope = row.split("\t")
        out[env] = (line, scope)
    return out


def from_shell(env):
    """The name was in the environment when ttt started, so the file did not set it."""
    return env in os.environ.get("TTT_ENV_AT_START", "").split() and env not in sources()


def key_of(name):
    if name not in KEYS:
        raise Usage("%s is not a setting (ttt config keys lists them)" % t.printable(name))
    return KEYS[name]


def target(scope):
    """The device that set and unset write for: only one named on the command line
    (-C NAME, else --device NAME). -> its name, or "" for the general scope."""
    picked = os.environ.get("TTT_SELECT_CONFIG", "")
    if picked and ("/" in picked or picked.endswith(".json")):
        raise Usage("-C FILE has no settings of its own: give -C NAME, or no -C")
    name = picked or (os.environ.get("TTT_DEVICE", "")
                      if os.environ.get("TTT_PICKED_BY") == "--device" else "")
    if not name:
        return ""
    if name not in t.known_devices():
        raise Usage("unknown device '%s': a setting for one device needs a known name"
                    % t.printable(name))
    if "." in name and any(k.startswith(name.rsplit(".", 1)[1] + ".") for k in KEYS):
        raise Usage("device keys cannot be used with the device name %s "
                    "(its last part starts a setting)" % t.printable(name))
    if scope != "any":
        raise Usage("this setting is not for one device: give it with no -C or --device")
    return name


def keys(_args):
    for key, (_env, _scope, _kind, text) in KEYS.items():
        print("%-13s %s" % (key, text))


def listing(_args):
    known, src = t.known_devices(), sources()
    for n, device, _env, _value in entries():
        if device and device not in known:
            print("ttt config: %s line %d: no device is named %s" % (settings_file(), n,
                  t.printable(device)), file=sys.stderr)
    for key, (env, _scope, _kind, _text) in KEYS.items():
        if env in src:
            line, scope = src[env]
            where = "file (line %s)" % line if scope == "general" else "%s (line %s)" % (scope, line)
        elif from_shell(env) and os.environ.get(env):
            where = "environment"
        else:
            continue
        print("%-13s %-24s %s" % (key, t.printable(os.environ.get(env, "")), where))


def get(args):
    env = key_of(args.key)[0]
    if env not in sources() and not (from_shell(env) and os.environ.get(env)):
        sys.exit(1)
    print(os.environ[env])


def check_value(key, kind, value):
    if "\n" in value or "\r" in value:
        raise Usage("a value is one line")
    if kind in ("int", "count") and not (value.isascii() and value.isdigit()):
        raise Usage("%s takes a number, not '%s'" % (key, t.printable(value)))
    if kind == "count" and int(value) < 1:
        raise Usage("%s takes a whole number above 0, not '%s'" % (key, t.printable(value)))
    if kind == "list" and "," in value:
        raise Usage("%s takes names or patterns with a blank between them, not a comma; "
                    "you can also give one on each line of the file" % key)
    if kind == "cutoff" and value not in ("ok", "warn", "error", "fail"):
        raise Usage("%s takes ok, warn, error or fail, not '%s'" % (key, t.printable(value)))
    if kind == "bool" and value.lower() not in BOOL:
        raise Usage("%s takes 1 or 0, not '%s'" % (key, t.printable(value)))
    if value != value.strip(WS) or value[:1] == '"' or value[-1:] == '"':
        raise Usage("a value cannot start or end with a space or a quote mark")


def set_(args):
    env, scope, kind, _text = key_of(args.key)
    check_value(args.key, kind, args.value)
    device = target(scope)
    name = "device.%s.%s" % (device, args.key) if device else args.key
    change(env, device, "%s = %s" % (name, args.value))
    t.note("%s = %s  (%s)" % (name, args.value, settings_file()))
    if from_shell(env):
        print("ttt config: %s=%s in the environment wins over the file."
              % (env, t.printable(os.environ.get(env, ""))), file=sys.stderr)
    using = os.environ.get("TTT_DEVICE", "") or file_default()
    if not device and using:
        own = [v for _n, d, e, v in entries() if d == using and e == env]
        if own:
            print("ttt config: the device %s has its own value, %s, which wins there. To change it:\n"
                  "    ttt -C %s config set %s %s"
                  % (t.printable(using), t.printable(own[-1]), using, args.key, args.value),
                  file=sys.stderr)


def unset(args):
    env, scope, _kind, _text = key_of(args.key)
    device = target(scope)
    name = "device.%s.%s" % (device, args.key) if device else args.key
    if not change(env, device, None):
        print("ttt config: %s is not set in %s" % (name, settings_file()), file=sys.stderr)


def address(name):
    entry = t._registry().get(name, {})
    path = t._expand(entry.get("config") or unit_file(name))
    return t._entry_address(entry) or (t._vendor_address(path) if os.path.isfile(path) else "")


def shell_default():
    """A TTT_DEVICE from the shell, which wins over the file. ttt has already put
    the file's own value in the environment, so only a different one is the shell's."""
    env = os.environ.get("TTT_DEVICE", "")
    return env if "TTT_DEVICE" not in sources() and env != file_default() else ""


def where(args):
    """Print paths. No folder is made and no device is asked."""
    folder = os.path.dirname(settings_file()) or "."    # a bare name has its folder here
    if not args.all:
        print(folder)
        return
    for label, path in (("config", folder), ("devices", os.path.join(t.config_home(), t.DEVICES_TOML)),
                        ("models", t.models_path()), ("state", t.state_root())):
        print("%-8s%s" % (label, path))


def show(_args):
    names, default = t.known_devices(), file_default()
    for name in names:
        print("%s %s\n    %s" % ("*" if name == default else " ", t.printable(name),
                                 t.printable(address(name)) or "no address"))
    vendor = t._expand(t.VENDOR_DEFAULT)
    if not names:
        print("No named devices.")
        if os.path.isfile(vendor):
            print("ttt uses the one tiiny is logged in to. To name it:\n    ttt config add NAME")
        else:
            print("Log in to one first:\n    tiiny scan && tiiny connect && tiiny login")
        return
    print()
    if default:
        print("* is the default. -C NAME picks another.")
        if default not in names:
            print("The default is '%s', which is not in this list. To change it:\n"
                  "    ttt config default NAME" % t.printable(default))
    elif os.path.isfile(vendor):
        print("No default: ttt uses the one tiiny is logged in to%s."
              % (" (%s)" % t.printable(t._vendor_address(vendor)) if t._vendor_address(vendor) else ""))
    elif len(names) == 1:
        print("No default, but it is the only one, so ttt uses it.")
    else:
        print("No default. Set one:\n    ttt config default NAME")
    if shell_default():
        print("TTT_DEVICE=%s in your shell wins over the default."
              % t.printable(shell_default()))


def add(args):
    name = check_name(args.name)
    source = os.path.abspath(t._expand(args.source or t.VENDOR_DEFAULT))
    path = unit_file(name)
    if not os.path.isfile(source):
        raise t.DeviceError(
            "no such file: %s" % source if args.source else
            "tiiny is not logged in to a device on this computer. First run:\n"
            "       tiiny scan && tiiny connect && tiiny login", "config")
    addr = t._vendor_address(source)
    if not addr:
        raise t.DeviceError("%s has no deviceAddress (is it a vendor `tiiny` config?)" % source,
                            "config")
    if name in t._registry():
        raise t.DeviceError("'%s' is already in %s: edit it there" % (name, t.DEVICES_TOML),
                            "config")
    if os.path.lexists(path) and not args.force:
        raise t.DeviceError("'%s' already exists (%s). --force replaces it."
                            % (name, t.printable(t._vendor_address(path)) or "no address"), "config")
    write(path, read(source), follow=False)
    print("%s is %s. Check it:\n    ttt -C %s doctor" % (name, t.printable(addr), name))


def default(args):
    if args.none == bool(args.name):
        if args.none:
            raise Usage("give a name or --none, not both")
        print(file_default() or "none")
        return
    if args.name and args.name not in t.known_devices():
        raise t._unknown(args.name, "unknown device")
    if args.name:
        check_name(args.name)
    set_default(args.name or "")
    print("%s is the default." % args.name if args.name else
          "No default: ttt uses the device tiiny is logged in to.")
    if shell_default():
        print("ttt config: TTT_DEVICE=%s in your shell still wins; unset it to use this."
              % t.printable(shell_default()), file=sys.stderr)


def remove(args):
    name, path = check_name(args.name), unit_file(args.name)
    if name in t._registry():
        raise t.DeviceError("'%s' is in %s: remove it there" % (name, t.DEVICES_TOML), "config")
    if not os.path.lexists(path):
        raise t._unknown(name, "unknown device")
    for other, entry in t._registry().items():
        used = entry.get("config")
        if isinstance(used, str) and used and os.path.realpath(t._expand(used)) == os.path.realpath(path):
            raise t.DeviceError("'%s' in %s uses %s: change it there first"
                                % (other, t.DEVICES_TOML, t.printable(path)), "config")
    was_default = file_default() == name
    try:
        os.unlink(path)
    except OSError as e:
        raise t.DeviceError("cannot remove %s: %s" % (path, e), "config") from None
    print("removed %s" % name)
    if was_default:
        set_default("")
        print("It was the default. Set another:\n    ttt config default NAME")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Usage(message)


def main():
    p = Parser(prog="ttt config", add_help=False, allow_abbrev=False)
    p.set_defaults(fn=show)
    sub = p.add_subparsers(parser_class=Parser)
    a = sub.add_parser("add", add_help=False, allow_abbrev=False)
    a.add_argument("name")
    a.add_argument("--from", dest="source")
    a.add_argument("--force", action="store_true")
    a.set_defaults(fn=add)
    d = sub.add_parser("default", add_help=False, allow_abbrev=False)
    d.add_argument("name", nargs="?")
    d.add_argument("--none", action="store_true")
    d.set_defaults(fn=default)
    r = sub.add_parser("remove", add_help=False, allow_abbrev=False)
    r.add_argument("name")
    r.set_defaults(fn=remove)
    w = sub.add_parser("dir", add_help=False, allow_abbrev=False)
    w.add_argument("--all", action="store_true")
    w.set_defaults(fn=where)
    for word, fn, names in (("list", listing, ()), ("keys", keys, ()), ("get", get, ("key",)),
                            ("set", set_, ("key", "value")), ("unset", unset, ("key",))):
        c = sub.add_parser(word, add_help=False, allow_abbrev=False)
        for n in names:
            c.add_argument(n)
        c.set_defaults(fn=fn)
    try:
        args = p.parse_args()
        t.run("config", lambda: args.fn(args))
    except Usage as e:
        print("ttt config: %s\n       ttt config --help" % e, file=sys.stderr)
        sys.exit(2)


main()
