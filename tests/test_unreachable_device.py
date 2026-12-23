#!/usr/bin/env python3
"""`ttt doctor` when the device cannot be reached — the first thing a new user hits.

    python3 tests/test_unreachable_device.py

No device and no network: every name below is under `.invalid`, which RFC 2606
guarantees will never resolve. That makes this the one path that is always
reproducible, and it is also the most likely first experience of anyone who
clones TTt without the `*.tiiny` bridge host — the default `HOST` is a NAME
(`api.tiiny`) served by a dnsmasq+Caddy bridge most people will not have.

Two things it pins, both found 2026-10-05:

1. `device_state` returned `"?\\n?"` rather than `"?"`. `set -euo pipefail` is
   on, so when curl fails the PIPELINE fails even though the python fallback
   already printed `?` — and the `|| printf '?'` fired as well. The caller
   interpolates that into a sentence, so the status output broke across two
   lines and the second was a bare `? — run 'ttt unlock'` with no context.
2. An unreachable device must exit non-zero, so a script can tell success from
   a device that is simply not there.

(`ttt status` is the vendor CLI now; these live on in `ttt doctor`.)
"""
import os
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TTT = os.path.join(HERE, os.pardir, "bin", "ttt")

# An EMPTY $HOME, not the real one: `ttt` now falls back to the vendor CLI's
# ~/.tiiny/config.json when a name does not resolve, so on a configured machine
# this test would quietly reach the real device and assert nothing. The case
# under test is a host with no bridge AND nothing configured — a clone and run.
home = tempfile.TemporaryDirectory()
env = dict(os.environ)
env.update({
    "HOME": home.name,
    "TIINY_HOST": "no-bridge.invalid",
    "TIINY_AUTH_HOST": "no-bridge.invalid",
    "TIINY_MGMT": "http://no-bridge.invalid/api/v1",
    "TIINY_AUTH_KEY": "dummy-not-a-real-token",
})
for k in ("TIINY_IP", "TTT_DEVICE", "XDG_CONFIG_HOME"):
    env.pop(k, None)

# `ttt` also probes the local woollama router with curl. A test must not touch
# that port on the machine running it, so a stub curl fails those URLs (as curl
# does when nothing listens) and passes every other call to the real one.
stub = os.path.join(home.name, "curl")
with open(stub, "w") as f:
    f.write('#!/bin/sh\nfor a in "$@"; do case "$a" in *127.0.0.1:47600*) exit 7;; esac; done\n'
            'exec %s "$@"\n' % shlex.quote(shutil.which("curl")))
os.chmod(stub, 0o755)
env["PATH"] = home.name + os.pathsep + env["PATH"]

p = subprocess.run([TTT, "doctor"], capture_output=True, text=True, env=env, timeout=180)
out = p.stdout
print(out, end="")
print("--- exit %d ---\n" % p.returncode)

fails = 0

# 1. every line of the report is a report line, not the tail of a broken one.
LABELS = ("user ", "device ", "hardware ", "key ",
          "name ", "reachable ", "/data ", "management API", "NPU", "models loaded", "woollama")
stray = [ln for ln in out.splitlines() if ln and not ln.startswith(LABELS)
         and ln != "see above: at least one check failed."]
if stray:
    print("FAIL: output has line(s) that are not part of the report: %r" % stray)
    print("      (device_state leaking a newline splits its caller's sentence)")
    fails += 1
else:
    print("ok: no stray lines")

# 2. the unknown lock state is reported once, as one token.
if out.count("?") > 1:
    print("FAIL: the unknown-state marker appears %d times; expected 1" % out.count("?"))
    fails += 1
else:
    print("ok: unknown lock state reported once")

# 3. an unreachable device is a failure, not a success.
if "no response" not in out:
    print("FAIL: expected 'no response' against an unresolvable host; got:\n%s" % out)
    fails += 1
elif p.returncode == 0:
    print("FAIL: the device did not answer but the exit code is 0")
    fails += 1
else:
    print("ok: unreachable device exits non-zero (%d)" % p.returncode)

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)
