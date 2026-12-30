#!/usr/bin/env python3
"""Where the bearer key and the auth call may go.

    python3 tests/test_key_routing.py

Intent: the key reaches the device and nothing else.
  1. `ttt logs` runs curl with the bearer; a proxy variable must not take it
     (tiinylib already refuses a proxy).
  2. A device at an address that is not `*.tiiny` serves /api/v1 itself, so the
     auth call and the :8800 port go to that host, as `mgmt` already does.
  3. `resolve-device-ip.py` takes no abbreviated flag, and `--dry-run` with no
     device found writes and sends nothing.
Hermetic like test_device.py: a fake device and a local probe, no real unit.
"""
import contextlib
import importlib.util
import io
import json
import os
import socket
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
import test_device as td  # noqa: E402
from fakedevice import FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402

import tiinylib  # noqa: E402


class Probe:
    """A listener that records every connection, and answers none."""

    def __init__(self):
        self.s = socket.socket()
        self.s.bind(("127.0.0.1", 0))
        self.s.listen(8)
        self.addr = "127.0.0.1:%d" % self.s.getsockname()[1]
        self.data = []
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            c.settimeout(1)
            try:
                self.data.append(c.recv(4096))
            except OSError:
                self.data.append(b"")
            c.close()


def logs_proxy():
    print("== 1: `ttt logs` does not send the key through a proxy variable ==")
    for var in ("http_proxy", "HTTP_PROXY"):
        h = Home()
        dev = FakeDevice(logs=True).start()
        probe = Probe()
        env = h.legacy(dev, TIINY_LOGS_BASE="http://%s/api/v1" % dev.addr,
                       **{var: "http://" + probe.addr})
        r = h.ttt("logs", env=env)
        check("%s set: the probe got no request" % var, not probe.data, probe.data)
        check("%s set: the device still answered the log query" % var,
              r[0] == 0 and "a log line" in r[1], r)
        dev.stop()


def clean_env():
    for k in ("TIINY_AUTH_HOST", "TIINY_MGMT"):
        os.environ.pop(k, None)


def device(addr, direct=False):
    return tiinylib.Device(addr, "k" * 16, direct=direct)


def auth_and_8800():
    print("== 2, 3: auth_base and direct_8800 keep to a non-.tiiny address ==")
    clean_env()
    with tempfile.TemporaryDirectory() as tmp:
        vendor = os.path.join(tmp, "config.json")
        with open(vendor, "w") as f:
            json.dump({"deviceAddress": "192.0.2.9"}, f)
        old = tiinylib.VENDOR_DEFAULT
        tiinylib.VENDOR_DEFAULT = vendor
        try:
            d = device("192.0.2.7")
            check("auth_base: a non-.tiiny address serves /api/v1 itself",
                  d.auth_base == "http://192.0.2.7/api/v1", d.auth_base)
            d = device("192.0.2.7:8081")
            check("auth_base: its port is kept", d.auth_base == "http://192.0.2.7:8081/api/v1", d.auth_base)
            d = device("api.tiiny")
            check("auth_base: the bridge address still uses auth.api.tiiny",
                  d.auth_base == "http://auth.api.tiiny/api/v1", d.auth_base)
            os.environ["TIINY_AUTH_HOST"] = "auth.example.tiiny"
            check("auth_base: TIINY_AUTH_HOST still wins",
                  device("192.0.2.7").auth_base == "http://auth.example.tiiny/api/v1",
                  device("192.0.2.7").auth_base)
            clean_env()
            d = device("192.0.2.7")
            check("direct_8800: a non-.tiiny address uses its own host, not the vendor address",
                  d.direct_8800 == "http://192.0.2.7:8800", d.direct_8800)
            d = device("api.tiiny")
            check("direct_8800: the bridge address still uses the vendor address",
                  d.direct_8800 == "http://192.0.2.9:8800", d.direct_8800)
            d = device("192.0.2.7", direct=True)
            check("direct device: unchanged (auth_base)", d.auth_base == "http://192.0.2.7/api/v1", d.auth_base)
            check("direct device: unchanged (direct_8800)", d.direct_8800 == "http://192.0.2.7:8800", d.direct_8800)
        finally:
            tiinylib.VENDOR_DEFAULT = old
            clean_env()


SCRIPT = os.path.join(os.path.dirname(HERE), "bin", "resolve-device-ip.py")


def resolve(argv, found):
    """Run main() with argv; discovery is real code over a socket that raises. -> (code, out, err, files)"""
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["PCSVR_DIR"] = tmp
        try:
            spec = importlib.util.spec_from_file_location("resolve_device_ip", SCRIPT)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            calls = {"discover": 0, "write": 0}

            def discover(*a, **k):
                calls["discover"] += 1
                return found

            def write(ip):
                calls["write"] += 1

            mod.discover, mod.write_target = discover, write

            def no_udp(*a, **k):
                raise AssertionError("a socket was opened")

            real = socket.socket
            socket.socket = no_udp
            out, err = io.StringIO(), io.StringIO()
            old, sys.argv = sys.argv, ["resolve-device-ip.py"] + argv
            code = 0
            try:
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    mod.main()
            except SystemExit as e:
                code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
            finally:
                sys.argv = old
                socket.socket = real
            left = [os.path.join(r, f) for r, _, fs in os.walk(tmp) for f in fs]
            return code, out.getvalue(), err.getvalue(), calls, left
        finally:
            os.environ.pop("PCSVR_DIR", None)


def resolve_ip():
    print("== 4: resolve-device-ip.py takes no abbreviated flag, and --dry-run finds nothing safely ==")
    code, out, err, calls, left = resolve(["--dry"], ("192.0.2.7", "testunit"))
    check("--dry (an abbreviation) exits 2", code == 2, (code, err))
    check("--dry does not discover or write", calls == {"discover": 0, "write": 0} and not left, (calls, left))
    code, out, err, calls, left = resolve(["--dry-run"], (None, None))
    check("--dry-run with no device exits 1", code == 1, (code, out, err))
    check("--dry-run with no device says so on stderr", "no Tiiny device" in err, err)
    check("--dry-run with no device writes nothing and does not write_target",
          calls["write"] == 0 and not left, (calls, left))


GROUPS = {g.__name__: g for g in (logs_proxy, auth_and_8800, resolve_ip)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
