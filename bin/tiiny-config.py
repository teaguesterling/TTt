#!/usr/bin/env python3
"""`ttt config`: the units this computer knows, by name, and which one is the default.

    ttt config                     list them
    ttt config add NAME            name the unit `tiiny` is logged in to now
    ttt config default [NAME|--none]
    ttt config remove NAME

It keeps no store of its own. A named unit is the vendor's config file under
another name (~/.local/tiiny/NAME.json, what `-C NAME` reads), and the default is
a TTT_DEVICE line in the ttt config file. Units described in ttt/devices.toml are
listed too, but that file is the user's to edit. Nothing here contacts a device,
and no key is ever printed.
"""
import argparse
import os
import re
import sys
import tempfile

import tiinylib as t

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
SPACE = " \t\n\v\f\r"   # bash's [[:space:]]; str.strip() would also take \x1c-\x1f, \x85, \u2028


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
        with open(path, encoding="utf-8", newline="") as f:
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
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except OSError as e:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)
        raise t.DeviceError("cannot write %s: %s" % (path, e), "config") from None


def lines(text):
    """Lines with their endings. Only \\n ends one, as in the loader in bin/ttt;
    str.splitlines() also splits on \\x0b, \\x0c, \\x1c-\\x1e, \\x85 and \\u2028."""
    return re.findall(r"[^\n]*\n|[^\n]+", text)


def parse(line):
    """(key, value) of a config line, exactly as the `read` loop in bin/ttt takes it:
    the key stops at the first space, so an indented line has none; the value is
    trimmed, then loses one quote at each end."""
    key, _, value = line.rstrip("\n").partition("=")
    key = re.split("[" + SPACE + "]", key, maxsplit=1)[0]
    value = value.strip(SPACE)
    value = value[1:] if value.startswith('"') else value
    return key, value[:-1] if value.endswith('"') else value


def file_default():
    """The TTT_DEVICE that the config file sets. ttt takes the first such line that
    has a value, and never reads a last line that has no newline."""
    for line in lines(read(settings_file())):
        if line.endswith("\n"):
            key, value = parse(line)
            if key == "TTT_DEVICE" and value:
                return value
    return ""


def set_default(name):
    path = settings_file()
    kept = [ln for ln in lines(read(path)) if parse(ln)[0] != "TTT_DEVICE"]
    if name:
        if kept and not kept[-1].endswith("\n"):
            kept[-1] += "\n"
        kept.append("TTT_DEVICE=%s\n" % name)
    write(path, "".join(kept), 0o644)


def address(name):
    entry = t._registry().get(name, {})
    path = t._expand(entry.get("config") or unit_file(name))
    return t._entry_address(entry) or (t._vendor_address(path) if os.path.isfile(path) else "")


def shell_default(file_value=None):
    """A TTT_DEVICE from the shell, which wins over the file. ttt put the file's own
    value in the environment before this script ran, so only a different one is the
    shell's. `file_value` is what the file said then, if the script has rewritten it since."""
    env = os.environ.get("TTT_DEVICE", "")
    return env if env != (file_default() if file_value is None else file_value) else ""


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
    shell = shell_default()
    set_default(args.name or "")
    print("%s is the default." % args.name if args.name else
          "No default: ttt uses the device tiiny is logged in to.")
    if shell and shell != args.name:
        print("ttt config: TTT_DEVICE=%s in your shell still wins; unset it to use this."
              % t.printable(shell), file=sys.stderr)


def remove(args):
    name, path = check_name(args.name), unit_file(args.name)
    if name in t._registry():
        raise t.DeviceError("'%s' is in %s: remove it there" % (name, t.DEVICES_TOML), "config")
    if not os.path.lexists(path):
        raise t._unknown(name, "unknown device")
    for other, entry in t._registry().items():
        if entry.get("config") and os.path.realpath(t._expand(entry["config"])) == os.path.realpath(path):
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
    try:
        args = p.parse_args()
        t.run("config", lambda: args.fn(args))
    except Usage as e:
        print("ttt config: %s\n       ttt config --help" % e, file=sys.stderr)
        sys.exit(2)


main()
