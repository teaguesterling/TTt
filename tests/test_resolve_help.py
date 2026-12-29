#!/usr/bin/env python3
"""resolve-device-ip.py: --help and a bad argument must not discover or write.

    python3 tests/test_resolve_help.py

Intent (TTt#68): a stray `--help` once rewrote the live hosts file and pointed
the app at the wrong unit. Only a plain no-argument run may write. Discovery
and write_target are stubbed, and BASE/HOSTS/CFG point into a temp dir, so no
real file can be touched.
"""
import contextlib
import importlib.util
import io
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "bin", "resolve-device-ip.py")
TEST_IP = "192.0.2.7"  # TEST-NET-1, never a real unit

passed = failed = 0


def check(intent, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print("  ok    %s" % intent)
    else:
        failed += 1
        print("  FAIL  %s\n        %s" % (intent, repr(detail)[:600]))


def run(argv, tmp):
    """Load the script fresh, stub it, run main() with argv. -> (code, out, err, calls, mod)"""
    spec = importlib.util.spec_from_file_location("resolve_device_ip", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.BASE = tmp
    mod.HOSTS = os.path.join(tmp, "hosts")
    mod.CFG = os.path.join(tmp, "etc", "pcsvr-api.yaml")
    calls = {"discover": 0, "write": 0}

    def fake_discover(*a, **k):
        calls["discover"] += 1
        return TEST_IP, "testunit"

    def fake_write(ip):
        calls["write"] += 1

    mod.discover = fake_discover
    mod.write_target = fake_write
    out, err = io.StringIO(), io.StringIO()
    old = sys.argv
    sys.argv = ["resolve-device-ip.py"] + argv
    code = 0
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            mod.main()
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    finally:
        sys.argv = old
    return code, out.getvalue(), err.getvalue(), calls


with tempfile.TemporaryDirectory() as tmp:
    code, out, err, calls = run(["--help"], tmp)
    check("--help exits 0", code == 0, code)
    check("--help prints usage", "usage" in (out + err).lower(), out + err)
    check("--help does not discover", calls["discover"] == 0, calls)
    check("--help does not write", calls["write"] == 0, calls)

    code, out, err, calls = run(["--bogus"], tmp)
    check("unknown argument exits non-zero", code != 0, code)
    check("unknown argument does not discover", calls["discover"] == 0, calls)
    check("unknown argument does not write", calls["write"] == 0, calls)

    code, out, err, calls = run(["--dry-run"], tmp)
    check("--dry-run exits 0", code == 0, code)
    check("--dry-run discovers", calls["discover"] == 1, calls)
    check("--dry-run prints the IP it would write", TEST_IP in out, out)
    check("--dry-run does not write", calls["write"] == 0, calls)

    code, out, err, calls = run([], tmp)
    check("no argument still discovers and writes", (code, calls["discover"], calls["write"]) == (0, 1, 1),
          (code, calls))

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
