#!/usr/bin/env python3
"""`ttt` picks up the device address and key from the vendor CLI's own config.

    python3 tests/test_vendor_config_fallback.py

Hermetic: runs against a throwaway $HOME holding a synthetic
`~/.local/tiiny/config.json`, a stub `tiiny` on PATH, and an unresolvable
`.invalid` name for the bridge, so it needs neither a device nor a network.

WHY THIS EXISTS. The vendor `tiiny` CLI runs natively on Linux and knows both
facts: the address (`deviceAddress` in its config) and the key (`tiiny auth
key`). Using them makes `ttt` work with no Wine, no pcsvr and no bridge. The
bridge name is still preferred when it resolves.
"""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TTT = os.path.join(HERE, os.pardir, "bin", "ttt")
ADDR = "203.0.113.17"          # TEST-NET-3: routable-looking, never a real host
KEY = "vendor-config-key-not-real"

fails = 0
with tempfile.TemporaryDirectory() as home:
    os.makedirs(os.path.join(home, ".local", "tiiny"))
    with open(os.path.join(home, ".local", "tiiny", "config.json"), "w") as f:
        json.dump({"deviceAddress": ADDR}, f)
    # A stub vendor CLI: `tiiny --config F auth key` prints the key. The real one
    # is never run, and ttt must get the key from it, not from the file.
    with open(os.path.join(home, "tiiny"), "w") as f:
        f.write('#!/bin/sh\necho "API Credentials: %s"\n' % KEY)
    os.chmod(os.path.join(home, "tiiny"), 0o755)

    env = dict(os.environ)
    env["HOME"] = home
    env["TIINY_HOST"] = "no-bridge.invalid"          # the bridge does not exist here
    env["TIINY_AUTH_HOST"] = "no-bridge.invalid"
    for k in ("TIINY_IP", "TIINY_AUTH_KEY", "TIINY_MGMT", "TTT_DEVICE", "XDG_CONFIG_HOME"):
        env.pop(k, None)

    # `ttt` also probes the local woollama router with curl. A test must not
    # touch that port on the machine running it, so a stub curl fails those URLs
    # (as curl does when nothing listens) and passes every other call through.
    stub = os.path.join(home, "curl")
    with open(stub, "w") as f:
        f.write('#!/bin/sh\nfor a in "$@"; do case "$a" in *127.0.0.1:47600*) exit 7;; esac; done\n'
                'exec %s "$@"\n' % shlex.quote(shutil.which("curl")))
    os.chmod(stub, 0o755)
    env["PATH"] = home + os.pathsep + env["PATH"]

    p = subprocess.run([TTT, "doctor"], capture_output=True, text=True, env=env, timeout=180)
    out = p.stdout + p.stderr
    print(out, end="")
    print("--- exit %d ---\n" % p.returncode)

    # 1. the address from the vendor config is the one it talks to
    if ADDR in out:
        print("ok: used deviceAddress from the vendor config")
    else:
        print("FAIL: never used deviceAddress %s from the vendor config" % ADDR)
        fails += 1

    # 2. it did NOT demand a token: the key came from the same file
    if "no device token" in out:
        print("FAIL: demanded TIINY_AUTH_KEY although the vendor CLI has the key")
        fails += 1
    else:
        print("ok: took the key from the vendor CLI")

    # 3. the key itself is never echoed
    if KEY in out:
        print("FAIL: the auth key appears in output")
        fails += 1
    else:
        print("ok: key not echoed")

print("\n%d failure(s)" % fails)
sys.exit(1 if fails else 0)
