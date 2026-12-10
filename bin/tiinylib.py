#!/usr/bin/env python3
"""tiinylib — the one way TTt reaches a Tiiny device. Stdlib only.

Which device, in order:

1. `--config <path|name>` (TTT_SELECT_CONFIG): a vendor config file, or a name
   meaning ~/.local/tiiny/<name>.json.
2. `--device <name>` / TTT_DEVICE: a [[device]] in ttt/devices.toml under
   $XDG_CONFIG_HOME (default: .config in $HOME), else ~/.local/tiiny/<name>.json.
3. Neither: the vendor CLI's default ~/.local/tiiny/config.json, with the
   address from TIINY_IP, else the *.tiiny bridge, else that file.

A selected device supplies the address and the key together. The key comes from
`tiiny --config <file> auth key`; TIINY_AUTH_KEY overrides it. Two candidates
and no setting is an error.

Shell callers:  tiinylib.py shell-env | key | vendor-config | require-model WHO
"""
import dataclasses
import glob
import json
import os
import shlex
import socket
import subprocess
import sys

VENDOR_DIR = "~/.local/tiiny"
VENDOR_DEFAULT = "~/.local/tiiny/config.json"
KEY_LINE = "API Credentials:"
DEVICES_TOML = "ttt/devices.toml"


class DeviceError(RuntimeError):
    """Anything that stops a request: configuration, key, lock, network, reply."""

    def __init__(self, message, kind="device", status=None):
        super().__init__(message)
        self.kind, self.status = kind, status


def _expand(path):
    return os.path.expanduser(path)


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}  # never quote the file: it holds a key
    return d if isinstance(d, dict) else {}


def _vendor_address(path):
    return _read_json(path).get("deviceAddress") or ""


def _env_key():
    key = os.environ.get("TIINY_AUTH_KEY")
    return (key, os.environ.get("TTT_KEY_SOURCE") or "TIINY_AUTH_KEY") if key else None


def _vendor_key(path):
    """(key, source) from the vendor CLI. Its output is never echoed: it holds the key."""
    if _env_key():
        return _env_key()
    argv = ["tiiny", "--config", path, "auth", "key"]
    shown = "`%s`" % " ".join(map(shlex.quote, argv))
    try:
        r = subprocess.run(argv, capture_output=True, text=True, errors="replace",
                           stdin=subprocess.DEVNULL, timeout=30)
    except FileNotFoundError:
        raise DeviceError("cannot get the device key: the vendor `tiiny` CLI is not on PATH "
                          "(wanted %s). Or set TIINY_AUTH_KEY." % shown, "config") from None
    except (OSError, subprocess.SubprocessError) as e:
        raise DeviceError("cannot get the device key: %s did not finish (%s)"
                          % (shown, type(e).__name__), "config") from None
    for line in r.stdout.splitlines():
        if r.returncode == 0 and line.startswith(KEY_LINE) and line[len(KEY_LINE):].strip():
            return line[len(KEY_LINE):].strip(), shown
    why = "exit %d" % r.returncode if r.returncode else "no '%s' line" % KEY_LINE
    raise DeviceError("cannot get the device key: %s failed (%s)" % (shown, why), "config")


def _registry():
    path = os.path.join(os.environ.get("XDG_CONFIG_HOME") or _expand("~/.config"), DEVICES_TOML)
    if not os.path.exists(path):
        return {}
    try:
        import tomllib
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except (ImportError, OSError, ValueError) as e:  # tomllib is 3.11+
        raise DeviceError("cannot read %s: %s" % (path, e), "config") from None
    return {d["name"]: d for d in data.get("device", []) if d.get("name")}


def _vendor_units():
    """Names that have a per-device vendor config. `config.json` is the default, not a unit."""
    paths = glob.glob(os.path.join(_expand(VENDOR_DIR), "*.json"))
    return sorted(n for n in (os.path.basename(p)[:-5] for p in paths) if n != "config")


def known_devices():
    return sorted(set(_registry()) | set(_vendor_units()))


def _pcsvr_dir():
    return os.environ.get("TIINY_AUTH_DIR") or _expand("~/.local/share/tiiny-pcsvr/auth_data")


def _pcsvr_key(path):
    return _read_json(path).get("auth_key") or ""


@dataclasses.dataclass
class Device:
    addr: str                 # host[:port]; serves /v1, and /api/v1 when direct
    key: str = dataclasses.field(repr=False)
    key_source: str = ""      # where the key came from: a path or a variable name
    name: str = ""
    direct: bool = True       # False: through the *.tiiny bridge and its vhosts
    vendor_config: str = ""   # the vendor CLI file for this unit, if one was selected
    selected: bool = False

    @property
    def label(self):
        return self.name or self.addr

    @property
    def base(self):
        return "http://" + self.addr

    @property
    def mgmt(self):
        if self.direct:
            return self.base + "/api/v1"
        return os.environ.get("TIINY_MGMT") or "http://p8800.api.tiiny/api/v1"

    @property
    def auth_base(self):
        if self.direct:
            return self.base + "/api/v1"
        return "http://%s/api/v1" % (os.environ.get("TIINY_AUTH_HOST") or "auth.api.tiiny")

    @property
    def auth_headers(self):
        # A direct address needs to be told which vhost the request is for.
        if self.direct:
            return {"Host": os.environ.get("TIINY_AUTH_HOST") or "auth.api.tiiny"}
        return {}

    @property
    def direct_8800(self):
        """The model service's own port, for the routes the gateway cuts or 404s."""
        if self.direct:
            host = self.addr.rsplit(":", 1)[0] if ":" in self.addr else self.addr
        else:
            host = _vendor_address(_expand(VENDOR_DEFAULT))
        return "http://%s:8800" % host if host else ""


def _unknown(name, why):
    known = ", ".join(known_devices()) or "(none found)"
    return DeviceError("%s '%s'. Known devices: %s" % (why, name, known), "config")


def _from_vendor_file(path, name=""):
    name = name or os.path.basename(os.path.realpath(path))
    name = name[:-5] if name.endswith(".json") else name
    addr = _vendor_address(path)
    if not addr:
        raise DeviceError("%s has no deviceAddress (is it a vendor `tiiny` config?)" % path,
                          "config")
    key, source = _vendor_key(path)
    return Device(addr, key, source, name, vendor_config=path, selected=True)


def selected_vendor_config():
    """The vendor config file for the selected device; "" when nothing is selected."""
    sel, name = os.environ.get("TTT_SELECT_CONFIG"), os.environ.get("TTT_DEVICE")
    if sel and (os.sep in sel or sel.endswith(".json")):
        path = os.path.abspath(_expand(sel))
        if not os.path.isfile(path):
            raise DeviceError("--config: no such file: %s" % path, "config")
        return path
    name = sel or name
    if not name:
        return ""
    path = _expand(_registry().get(name, {}).get("config") or "%s/%s.json" % (VENDOR_DIR, name))
    if not os.path.isfile(path):
        raise _unknown(name, "no vendor config %s for device" % path)
    return path


def _named(name):
    """TTT_DEVICE: devices.toml first, then the vendor per-device config."""
    entry = _registry().get(name)
    path = _expand((entry or {}).get("config") or "%s/%s.json" % (VENDOR_DIR, name))
    has_vendor = os.path.isfile(path)
    if entry is None and not has_vendor:
        raise _unknown(name, "unknown device")
    entry = entry or {}
    addr = entry.get("ip") or entry.get("address") or (_vendor_address(path) if has_vendor else "")
    if not addr:
        raise DeviceError("device '%s' has no address: add `ip` to its devices.toml entry, "
                          "or create %s" % (name, path), "config")
    if _env_key() or has_vendor:
        key, source = _vendor_key(path)
    else:
        source = os.path.join(_pcsvr_dir(), "%s.json" % entry.get("serial"))
        key = _pcsvr_key(source) if entry.get("serial") else ""
    if not key:
        raise DeviceError("device '%s' has no key: no vendor config %s, and no pcsvr "
                          "<serial>.json for it" % (name, path), "config")
    return Device(addr, key, source, name, vendor_config=path if has_vendor else "", selected=True)


def _resolves(host):
    try:
        socket.getaddrinfo(host.rsplit(":", 1)[0] if ":" in host else host, None)
        return True
    except (OSError, UnicodeError):
        return False


def _ambiguous(names):
    return DeviceError("more than one device and none selected. Set TTT_DEVICE=<name> "
                       "(or --device <name>). Devices: %s" % ", ".join(names), "config")


def _single_key():
    """The key when no device is selected. Returns (key, source) or a whole Device."""
    if _env_key():
        return _env_key()
    default = _expand(VENDOR_DEFAULT)
    if os.path.exists(default):
        return _vendor_key(default)
    names = known_devices()
    if len(names) > 1:
        raise _ambiguous(names)
    if names:
        return _named(names[0])
    files = sorted(glob.glob(os.path.join(_pcsvr_dir(), "*.json")))
    if len(files) > 1:
        raise _ambiguous([os.path.basename(f)[:-5] for f in files])
    if files and _pcsvr_key(files[0]):
        return _pcsvr_key(files[0]), files[0]
    raise DeviceError(
        "no device token. Easiest fix: the vendor CLI --\n"
        "       tiiny scan && tiiny connect && tiiny login\n"
        "       which writes %s.\n"
        "       Or set TIINY_AUTH_KEY, or describe your units in ttt/devices.toml\n"
        "       in your config directory." % VENDOR_DEFAULT, "config")


def resolve(warn=False):
    """The device this process should talk to."""
    sel = os.environ.get("TTT_SELECT_CONFIG")
    if sel:
        return _from_vendor_file(selected_vendor_config(),
                                 "" if os.sep in sel or sel.endswith(".json") else sel)
    if os.environ.get("TTT_DEVICE"):
        return _named(os.environ["TTT_DEVICE"])

    found = _single_key()
    if isinstance(found, Device):
        return found
    key, source = found
    ip = os.environ.get("TIINY_IP")
    if ip:
        return Device(ip, key, source)
    host = os.environ.get("TIINY_HOST") or "api.tiiny"
    if _resolves(host):
        return Device(host, key, source, direct=False)
    # A name that does not resolve is useless whatever set it, so fall back to
    # the vendor CLI's address -- and say so when overriding something explicit.
    path = _expand(VENDOR_DEFAULT)
    addr = _vendor_address(path)
    if addr:
        if warn and os.environ.get("TIINY_HOST"):
            print("ttt: TIINY_HOST=%s does not resolve; using %s from %s"
                  % (host, addr, path), file=sys.stderr)
        return Device(addr, key, source)
    return Device(host, key, source, direct=False)


def _cli(argv):
    what = argv[0] if argv else ""
    if what == "vendor-config":
        print(selected_vendor_config())
    elif what == "key":
        print(resolve().key)
    elif what == "shell-env":
        d = resolve(warn=True)
        for k, v in (("HOST", d.addr), ("MGMT", d.mgmt), ("KEY", d.key),
                     ("KEY_SOURCE", d.key_source), ("DIRECT", "1" if d.direct else ""),
                     ("SELECTED", "1" if d.selected else ""),
                     ("VENDOR_CONFIG", d.vendor_config), ("PORT8800", d.direct_8800),
                     ("AUTH_BASE", d.auth_base)):
            print("TL_%s=%s" % (k, shlex.quote(v)))
    else:
        print("usage: tiinylib.py shell-env | key | vendor-config", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(_cli(sys.argv[1:]))
    except DeviceError as e:
        sys.exit("ttt: %s" % e)
