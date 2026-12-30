#!/usr/bin/env python3
"""The embedder watchdog must not send its bearer token through a proxy variable.

    python3 tests/test_watchdog_proxy.py

Intent: the token reaches the device and nothing else (the same rule as test_key_routing.py).
Hermetic: a fake device and a local probe listener, no real unit, no real service.
"""
import os
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
import test_device as td  # noqa: E402
from fakedevice import FakeDevice  # noqa: E402
from test_device import check  # noqa: E402
from test_key_routing import Probe  # noqa: E402

SCRIPT = os.path.join(os.path.dirname(HERE), "bin", "tiiny-embedder-watchdog.sh")


def env_for(dev, probe, var):
    env = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
    env.update(TIINY_MGMT="http://%s/api/v1" % dev.addr, TIINY_EMBED_URL="http://%s/v1/embeddings" % dev.addr,
               TIINY_TOKEN=dev.key, WD_PROBE_TIMEOUT="5", WD_MGMT_TIMEOUT="5", WD_INTERVAL="1",
               WD_FAILMAX="1", WD_DRY_RUN="1", WD_HEARTBEAT="0", **{var: "http://" + probe.addr})
    return env


def probe_call():
    print("== the inference probe does not send the token through a proxy variable ==")
    for var in ("http_proxy", "HTTP_PROXY"):
        dev = FakeDevice().start()
        probe = Probe()
        r = subprocess.run(["bash", SCRIPT, "--once"], env=env_for(dev, probe, var), capture_output=True,
                           text=True, timeout=30)
        check("%s set: the probe listener got no request" % var, not probe.data, probe.data)
        check("%s set: the device still answered the probe" % var,
              r.returncode == 0 and "-> 200" in r.stdout and dev.paths("/v1/embeddings"), (r, dev.paths("")))
        dev.stop()


def no_token_call():
    print("== with no token the curl branch still does not use a proxy variable ==")
    dev = FakeDevice().start()
    probe = Probe()
    env = env_for(dev, probe, "http_proxy")
    env.pop("TIINY_TOKEN")
    env.pop("TIINY_TOKEN_FILE", None)
    r = subprocess.run(["bash", SCRIPT, "--once"], env=env, capture_output=True, text=True, timeout=30)
    check("no token, http_proxy set: the probe listener got zero bytes", not probe.data, probe.data)
    check("no token: the request reached the device by the second branch of _curl",
          bool(dev.paths("/v1/embeddings")) and all(not q["auth"] for q in dev.requests),
          (r, dev.paths("")))
    dev.stop()


def mgmt_call():
    print("== the management reachability check does not send the token through a proxy variable ==")
    dev = FakeDevice(errors={"/v1/embeddings": ""}).start()  # inference fails, so the watchdog checks the management API
    probe = Probe()
    p = subprocess.Popen(["bash", SCRIPT], env=env_for(dev, probe, "http_proxy"), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True)
    end = time.monotonic() + 20
    while time.monotonic() < end and not dev.paths("/models/running"):
        time.sleep(0.2)
    p.send_signal(signal.SIGTERM)
    out = p.communicate(timeout=20)[0]
    check("http_proxy set: the probe listener got no request", not probe.data, probe.data)
    check("http_proxy set: the device answered the management check",
          bool(dev.paths("/models/running")), (out, dev.paths("")))
    dev.stop()


GROUPS = {g.__name__: g for g in (probe_call, no_token_call, mgmt_call)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped" % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
