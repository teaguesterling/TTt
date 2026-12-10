#!/usr/bin/env python3
"""Where the key can go, and where it can show up.

    python3 tests/test_review_fixes.py [group …]

One group per review finding (f1 … f11). Hermetic like test_device.py, whose
harness it borrows; TTT_REPO points the same cases at another checkout. The
shell helpers run against a `curl` that records its argv and never opens a
socket, so no case can reach a real address.
"""
import json
import os
import shlex
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import CHAT, CHAT2, FakeDevice  # noqa: E402
from test_device import REPO, Home, check, script  # noqa: E402

BIN = os.path.join(REPO, "bin")
A, B = "192.0.2.11", "192.0.2.12"  # documentation range: nothing answers there

FAKE_CURL = r'''#!%(python)s
import json, os, sys
argv = sys.argv[1:]
fed = []
for i, a in enumerate(argv):
    if i and argv[i - 1] in ("-H", "-d", "--data", "--data-binary") and a.startswith("@"):
        fed.append(sys.stdin.read() if a == "@-" else open(a[1:]).read())
url = next((a for a in argv if a.startswith("http")), "")
with open(%(log)r, "a") as f:
    f.write(json.dumps({"argv": argv, "fed": fed, "url": url}) + "\n")
unlocked = %(log)r + ".unlocked"
if "unlock_with_auth_key" in url:
    open(unlocked, "w").close()
if "-w" in argv:
    sys.stdout.write(os.environ.get("FAKE_CODE", "200"))
elif url.endswith("/connect"):
    print(json.dumps({"data_state": "unlocked" if os.path.exists(unlocked) else "locked"}))
elif url.endswith("/models/import/inspect"):
    print(json.dumps({"import_support": {"supported": True}}))
elif url.endswith("/model-logs/sessions"):
    print(json.dumps({"items": [{"session_id": "s1"}]}))
elif url.endswith("/models/running"):
    print(json.dumps({"running": []}))
else:
    print(json.dumps({"items": []}))
'''


def fake_curl(h):
    log = os.path.join(h.root, "curl.log")
    script(os.path.join(h.bin, "curl"), FAKE_CURL % {"python": sys.executable, "log": log})
    return log


def calls(log):
    if not os.path.exists(log):
        return []
    with open(log) as f:
        return [json.loads(line) for line in f]


def host_of(url):
    return url.split("//", 1)[-1].split("/", 1)[0].split(":")[0]


def sent_to(log, key):
    """Hosts that were sent `key`, by argv or by stdin."""
    return sorted({host_of(c["url"]) for c in calls(log)
                   if key in " ".join(c["argv"] + c["fed"])})


def no_bridge(h, **extra):
    """An environment with no address settings at all, as a user's shell has."""
    return h.env(TIINY_HOST=None, TIINY_MGMT=None, TIINY_AUTH_HOST=None, **extra)


def sh(h, name, *args, env=None):
    try:
        p = subprocess.run([os.path.join(BIN, name), *args], capture_output=True, text=True,
                           env=env or no_bridge(h), cwd=h.root, timeout=30,
                           stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return 124, "", "TIMEOUT"
    return p.returncode, p.stdout, p.stderr


def py(h, code, env=None):
    p = subprocess.run([sys.executable, "-c",
                        "import sys; sys.path.insert(0, %r); import tiinylib as t\n%s" % (BIN, code)],
                       capture_output=True, text=True, env=env or h.env(), timeout=30)
    return p.returncode, p.stdout, p.stderr


# --------------------------------------------------------------------------
def f1():
    print("== F1: the key never appears in an error ==")
    h = Home()
    dev = FakeDevice(key="SECRETKEY", running=[CHAT], reply="ok reply").start()
    commands = (["ask", "hi"], ["api", "/models/running"], ["embed", "x"],
                ["decide", "q?", "--option", "a", "--option", "b"])
    for argv in commands:
        r = h.ttt(*argv, env=h.legacy(dev, key="SECRETKEY\r"))
        check("`ttt %s` with a CRLF key never prints it" % argv[0],
              "SECRETKEY" not in r[1] + r[2] and "Invalid header" not in r[2], r)
    r = h.ttt("ask", "hi", env=h.legacy(dev, key="SECRETKEY\r\n"))
    check("a trailing CR/LF is stripped and the request works", r[0] == 0 and "ok reply" in r[1], r)
    for argv in commands:
        r = h.ttt(*argv, env=h.legacy(dev, key="SECRET\rKEY"))
        check("`ttt %s` rejects a control character, naming the source and not the key" % argv[0],
              r[0] != 0 and "TIINY_AUTH_KEY" in r[2] and "control character" in r[2]
              and "SECRET" not in r[1] + r[2] and "Traceback" not in r[2], r)
    r = py(h, "d = t.Device(%r, 'k')\n"
              "try: d.fetch('/v1/models', headers={'X-Test': 'SECRET\\r'})\n"
              "except t.DeviceError as e: print(e)" % dev.addr)
    check("a header http.client refuses is reported without its value",
          r[0] == 0 and r[1].strip() and "SECRET" not in r[1] + r[2], r)


def f2():
    print("== F2: woollamad-run sends the key to its own device ==")
    h = Home()
    log = fake_curl(h)
    h.vendor(".local/tiiny/unit-a.json", A, "fake-key-a")
    h.vendor(".local/tiiny/unit-b.json", B, "fake-key-b")
    r = sh(h, "woollamad-run.sh", env=no_bridge(h, TTT_DEVICE="unit-b", WOOLLAMAD_BIN="/bin/true"))
    check("TTT_DEVICE=unit-b: unit-b's key goes to unit-b only",
          r[0] == 0 and sent_to(log, "fake-key-b") == [B], (r, calls(log)))
    os.remove(log)
    h.vendor(".local/tiiny/config.json", A, "fake-key-a")
    r = sh(h, "woollamad-run.sh", env=no_bridge(h, WOOLLAMAD_BIN="/bin/true"))
    check("no selection: the default key goes to the default config's address",
          r[0] == 0 and sent_to(log, "fake-key-a") == [A], (r, calls(log)))


def f3():
    print("== F3: unlock and import send the key to its own device ==")
    h = Home()
    log = fake_curl(h)
    h.vendor(".local/tiiny/config.json", A, "fake-key-a")
    r = sh(h, "tiiny-unlock.sh")
    check("tiiny-unlock.sh with the default config talks only to its address",
          r[0] == 0 and sent_to(log, "fake-key-a") == [A]
          and {host_of(c["url"]) for c in calls(log)} == {A}, (r, calls(log)))
    os.remove(log)
    r = sh(h, "tiiny-import-model.sh", "https://example.invalid/org/model", "--inspect-only")
    check("tiiny-import-model.sh with the default config talks only to its address",
          sent_to(log, "fake-key-a") == [A] and {host_of(c["url"]) for c in calls(log)} == {A},
          (r, calls(log)))
    os.remove(log)
    h.vendor(".local/tiiny/unit-b.json", B, "fake-key-b")
    r = sh(h, "tiiny-import-model.sh", "https://example.invalid/org/model", "--inspect-only",
           "--host", "192.0.2.99", env=no_bridge(h, TTT_DEVICE="unit-b"))
    check("import --host with a selected device is refused: its key goes nowhere else",
          r[0] != 0 and "--host" in r[2] and not calls(log), (r, calls(log)))


BAD_ADDRESSES = (
    ("a scheme", "http://{a}"), ("a scheme", "https://{a}"), ("a one-slash scheme", "https:/{a}"),
    ("a path", "{a}/x"), ("a trailing slash", "{a}/"), ("a query", "{a}?x=1"),
    ("a fragment", "{a}#x"), ("userinfo", "user@{a}"), ("a space", "{a} x"),
    ("a port that is not a number", "127.0.0.1:http"), ("a port out of range", "127.0.0.1:70000"),
    ("an unclosed bracket", "[::1"), ("text after the bracket", "[::1]x"),
)


def f4():
    print("== F4: one address grammar, checked before the key is sent ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    for name, pattern in BAD_ADDRESSES:
        bad = pattern.format(a=dev.addr)
        r = h.ttt("ask", "hi", env=h.env(TIINY_IP=bad, TIINY_AUTH_KEY=dev.key))
        check("TIINY_IP with %s is rejected: %s" % (name, pattern),
              r[0] != 0 and "invalid device address" in r[2] and "Traceback" not in r[2]
              and not dev.requests, r)
        dev.requests.clear()
    h.vendor(".local/tiiny/unit-a.json", "http://" + dev.addr, dev.key)
    r = h.ttt("ask", "hi", env=h.env(TTT_DEVICE="unit-a"))
    check("the grammar covers a vendor deviceAddress",
          r[0] != 0 and "invalid device address" in r[2] and not dev.requests, r)
    h.write(".config/ttt/devices.toml", '[[device]]\nname = "unit-a"\nip = "%s/x"\n' % dev.addr)
    r = h.ttt("ask", "hi", env=h.env(TTT_DEVICE="unit-a"))
    check("the grammar covers a devices.toml ip",
          r[0] != 0 and "invalid device address" in r[2] and not dev.requests, r)
    r = h.ttt("status", env=h.env(TTT_DEVICE="unit-a"))
    check("a bad address never reaches the vendor CLI",
          r[0] != 0 and "invalid device address" in r[2] and not h.vendor_argv(), r)
    good = ["api.tiiny", "unit-a.local:8800", "192.0.2.1", "192.0.2.1:80", "[fe80::1%eno1]",
            "[fe80::1%25eno1]:80", "[::1]:8800", "fe80::1%eno1", "::1"]
    r = py(h, "for a in %r: t.Device(a, 'k')\nprint('all accepted')" % good)
    check("host, IPv4, [v6%zone] and an optional port are accepted", "all accepted" in r[1], r)


def f5():
    print("== F5: stopping and starting chat models waits for the device lock ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    code = ("import subprocess, time\n"
            "d = t.Device(%r, %r)\n"
            "with d.lock():\n"
            "    p = subprocess.Popen([sys.executable, '-c', 'import sys; sys.path.insert(0, %%r); '\n"
            "        'import tiinylib as t; t.Device(%%r, %%r).ensure_chat_model(%%r)' %% (%r, d.addr, d.key, %r)])\n"
            "    time.sleep(1.5)\n"
            "    print('waiting' if p.poll() is None else 'finished')\n"
            "    print(d.running())\n"
            "p.wait(20)\n"
            "print(d.running())" % (dev.addr, dev.key, BIN, CHAT2))
    r = py(h, code)
    lines = r[1].splitlines()
    check("while a request holds the lock, the resident model is not stopped",
          r[0] == 0 and lines[:2] == ["waiting", str([CHAT])], r)
    check("after the lock is free, the swap happens", lines[-1:] == [str([CHAT2])], r)


def f6():
    print("== F6: the systemd unit can find `tiiny` ==")
    h = Home()
    fake_curl(h)
    h.vendor(".local/tiiny/config.json", A, "fake-key-a")
    with open(os.path.join(REPO, "deploy", "woollamad.service")) as f:
        unit = f.read()
    paths = [ln.split("PATH=", 1)[1] for ln in unit.splitlines()
             if ln.startswith("Environment=PATH=")]
    path = paths[0].replace("%h", h.root) if paths else ""
    dirs = path.split(":")
    check("the unit sets a PATH holding ~/.local/bin",
          os.path.join(h.root, ".local/bin") in dirs, unit)
    vendor = os.path.join(h.root, ".local/tiiny/bin")  # where the vendor installer puts it
    check("the unit PATH holds ~/.local/tiiny/bin, before the system dirs",
          vendor in dirs and "/usr/bin" in dirs
          and dirs.index(vendor) < min(dirs.index(d) for d in ("/usr/local/bin", "/usr/bin", "/bin")
                                       if d in dirs), unit)
    check("the unit comment no longer says the key comes from pcsvr",
          "reads the device key from" not in unit, unit)


def f7():
    print("== F7: with TIINY_HOST set, load/status act on the unit `ask` uses ==")
    h = Home()
    dev = FakeDevice(running=[CHAT], reply="from the host").start()
    h.vendor(".local/tiiny/config.json", A, dev.key)
    env = h.env(TIINY_HOST=dev.addr, TIINY_MGMT=None)
    r = h.ttt("ask", "hi", env=env)
    check("`ttt ask` goes to TIINY_HOST", r[0] == 0 and "from the host" in r[1], r)
    for argv in (["load", "tts"], ["status"], ["tiiny", "ls"]):
        if os.path.exists(h.tiiny_log):
            os.remove(h.tiiny_log)
        r = h.ttt(*argv, env=env)
        got = h.vendor_argv()
        check("`ttt %s` passes --device-address TIINY_HOST" % argv[0],
              r[0] == 0 and "--device-address" in got
              and got[got.index("--device-address") + 1] == dev.addr, (r, got))


def f8():
    print("== F8: `ttt tiiny` uses the same address as `ttt status` ==")
    h = Home()
    path = h.vendor(".local/tiiny/unit-b.json", A, "fake-key-b")
    h.write(".config/ttt/devices.toml", '[[device]]\nname = "unit-b"\nip = "%s"\n' % B)
    r = h.ttt("tiiny", "unload", "--all", env=h.env(TTT_DEVICE="unit-b"))
    check("`ttt tiiny unload --all` carries the devices.toml address",
          r[0] == 0 and h.vendor_argv() == ["--config", path, "--device-address", B,
                                            "unload", "--all"], (r, h.vendor_argv()))
    h2 = Home()
    h2.vendor(".local/tiiny/config.json", A, "fake-key-a")
    r = h2.ttt("tiiny", "ls", env=h2.env(TIINY_IP=B))
    check("`ttt tiiny` follows TIINY_IP, as `ttt ask` does",
          r[0] == 0 and h2.vendor_argv() == ["--device-address", B, "ls"], (r, h2.vendor_argv()))
    # The user's own flag wins: ttt must not add a second one beside it.
    for own in (["--device-address", A], ["--device-address=" + A]):
        r = h2.ttt("tiiny", *own, "ls", env=h2.env(TIINY_IP=B))
        check("`ttt tiiny %s` with TIINY_IP set passes only the user's address" % own[0],
              r[0] == 0 and h2.vendor_argv() == own + ["ls"], (r, h2.vendor_argv()))


def f8b():
    print("== F8b: extra arguments to status/top/models are not dropped ==")
    h = Home()
    path = h.vendor(".local/tiiny/unit-b.json", A, "fake-key-b")
    for argv, want in ((["status", "--verbose"], ["status", "--verbose"]),
                       (["top", "--once"], ["top", "--once"]),
                       (["models", "--sort", "size"], ["ls", "-l", "--sort", "size"])):
        r = h.ttt("-C", "unit-b", *argv)
        check("`ttt %s` passes them to the vendor CLI" % " ".join(argv),
              h.vendor_argv() == ["--config", path] + want, (r, h.vendor_argv()))


def f9():
    print("== F9: no key (or password) in any curl argv ==")
    key = "fake-argv-key"

    def clean(name, r, log, secrets=(key,)):
        seen = calls(log)
        leaked = [c["argv"] for c in seen if any(s in " ".join(c["argv"]) for s in secrets)]
        fed = " ".join(x for c in seen for x in c["fed"])
        check("%s: the key reaches curl, and not through argv" % name,
              not leaked and all(s in fed for s in secrets), (r, leaked, seen[:3]))

    for name, args, extra, secrets in (
            ("ttt logs", ("ttt", "logs"), {}, (key,)),
            ("tiiny-unlock.sh", ("tiiny-unlock.sh",), {"TIINY_MAIN_PASSWORD": "fake-password"},
             (key, "fake-password")),
            ("woollamad-run.sh", ("woollamad-run.sh",), {"WOOLLAMAD_BIN": "/bin/true"}, (key,)),
            ("tiiny-import-model.sh",
             ("tiiny-import-model.sh", "https://example.invalid/org/model", "--inspect-only"),
             {}, (key,))):
        h = Home()
        log = fake_curl(h)
        h.vendor(".local/tiiny/config.json", A, key)
        r = sh(h, *args, env=no_bridge(h, **extra))
        clean(name, r, log, secrets)
    h = Home()
    log = fake_curl(h)
    r = sh(h, "tiiny-embedder-watchdog.sh", "--once",
           env=h.env(TIINY_TOKEN=key, TIINY_MGMT="http://%s/api/v1" % A,
                     TIINY_EMBED_URL="http://%s/v1/embeddings" % A))
    clean("tiiny-embedder-watchdog.sh", r, log)


def f10():
    print("== F10: `ttt logs` tries no hardcoded address ==")
    h = Home()
    log = fake_curl(h)
    h.vendor(".local/tiiny/config.json", A, "fake-key-a")
    r = sh(h, "ttt", "logs", env=no_bridge(h, FAKE_CODE="000"))
    check("with nothing selected, only the resolved device is tried",
          r[0] != 0 and sent_to(log, "fake-key-a") == [A], (r, sent_to(log, "fake-key-a")))


def f11():
    print("== F11: `ttt say` with no --out/--play writes a file and exits 0 ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    r = h.ttt("say", "hello", env=h.legacy(dev, TMPDIR=h.root))
    out = r[1].strip()
    check("exit 0, and stdout is the audio file", r[0] == 0 and os.path.isfile(out), r)


GROUPS = {f.__name__: f for f in (f1, f2, f3, f4, f5, f6, f7, f8, f8b, f9, f10, f11)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
