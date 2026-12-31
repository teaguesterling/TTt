#!/usr/bin/env python3
"""`ttt` against a fake device: which unit it talks to, and what it says when
that goes wrong.

    python3 tests/test_device.py [group …]

Hermetic: a throwaway $HOME with fake keys, fake devices on loopback, stub
`curl`/`tiiny`/`ffmpeg` on PATH, and a guard that refuses the local router port.
TTT_REPO points the same cases at another checkout, which is how each bug is
shown to fail on main.
"""
import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
from fakedevice import ASR, CHAT, CHAT2, EMB, TTS, FakeDevice  # noqa: E402

REPO = os.environ.get("TTT_REPO") or os.path.dirname(HERE)
TTT = os.path.join(REPO, "bin", "ttt")

passed = failed = 0


def check(intent, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print("  ok    %s" % intent)
    else:
        failed += 1
        print("  FAIL  %s\n        %s" % (intent, repr(detail)[:600]))


def script(path, text):
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, 0o755)


class Home:
    """A throwaway $HOME and the stubs a hermetic run needs."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.bin = os.path.join(self.root, "stubs")
        os.makedirs(self.bin)
        # status/doctor probe the local router with curl, and `logs` falls back to
        # the device's fixed USB address. Never touch either.
        script(os.path.join(self.bin, "curl"),
               '#!/bin/sh\nfor a in "$@"; do case "$a" in *127.0.0.1:47600*|*172.20.19.89*) exit 7;; esac; done\n'
               'exec %s "$@"\n' % shlex.quote(shutil.which("curl")))
        # The real vendor CLI would reach a real device. `auth key` prints the
        # file's "stubKey"; anything else records its argv and exits with the
        # number in $HOME/tiiny.exit, if there is one.
        self.tiiny_log = os.path.join(self.root, "tiiny.argv")
        script(os.path.join(self.bin, "tiiny"),
               '#!/bin/sh\n'
               'if [ "$1 $3 $4" = "--config auth key" ]; then\n'
               '  k=$(sed -n \'s/.*"stubKey": "\\([^"]*\\)".*/\\1/p\' "$2")\n'
               '  [ -n "$k" ] || { echo "not logged in" >&2; exit 1; }\n'
               '  echo "Provider: tiiny"; echo "API Credentials: $k"; exit 0\n'
               'fi\n'
               'if [ "$1 $3 $4" = "--config auth info" ] && [ ! -f %s ]; then\n'
               '  echo "Username: tester"; echo "Email: t@example.invalid"; exit 0\n'
               'fi\n'
               'case " $* " in *" run image "*)\n'
               '  prev=; for a in "$@"; do [ "$prev" = -o ] && printf PNGfake > "$a"; prev="$a"; done;;\n'
               'esac\n'
               'printf "%%s\\n" "$@" > %s\necho stub-tiiny\n'
               'if [ -f %s ]; then exit $(cat %s); fi\n'
               % tuple(map(shlex.quote, (self.root + "/tiiny.exit", self.tiiny_log,
                                         self.root + "/tiiny.exit", self.root + "/tiiny.exit"))))
        # 2 s of silence as raw PCM16, whatever the input.
        script(os.path.join(self.bin, "ffmpeg"), "#!/bin/sh\nhead -c 64000 /dev/zero\n")
        guard = os.path.join(self.root, "guard")
        os.makedirs(guard)
        with open(os.path.join(guard, "sitecustomize.py"), "w") as f:
            f.write("import socket\n_c = socket.socket.connect\n"
                    "def connect(self, a):\n"
                    "    if isinstance(a, tuple) and (a[1] == 47600 or a[0] == '172.20.19.89'):\n"
                    "        raise ConnectionRefusedError('blocked by the test')\n"
                    "    return _c(self, a)\n"
                    "socket.socket.connect = connect\n")
        self.guard = guard

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        return path

    def vendor(self, rel, addr, key):
        """A vendor config. Its stored authKey is stale on purpose: ttt must ask the CLI."""
        return self.write(rel, json.dumps({"deviceAddress": addr, "stubKey": key,
                                           "account": {"authKey": "stale-key-in-file"}}))

    def unit(self, name, dev, key=None):
        """A vendor per-device config, as `~/.local/tiiny/<name>.json`."""
        return self.vendor(".local/tiiny/%s.json" % name, dev.addr, key or dev.key)

    def vendor_argv(self):
        """What the stub vendor CLI was last run with."""
        if not os.path.exists(self.tiiny_log):
            return []
        with open(self.tiiny_log) as f:
            return f.read().split()

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("TIINY_", "TTT_", "XDG_")) and not k.lower().endswith("_proxy")
               and k != "ROUTE"}
        env.update({
            "HOME": self.root, "PATH": self.bin + os.pathsep + env["PATH"],
            "PYTHONPATH": self.guard, "XDG_RUNTIME_DIR": self.root,
            # Nothing may fall through to a real bridge.
            "TIINY_HOST": "no-bridge.invalid", "TIINY_AUTH_HOST": "no-bridge.invalid",
            "TIINY_MGMT": "http://no-bridge.invalid/api/v1",
            "TTT_LOAD_POLL": "0.1", "TTT_LOAD_TIMEOUT": "3",
        })
        env.update(extra)
        return {k: v for k, v in env.items() if v is not None}

    def legacy(self, dev, key=None, **extra):
        """The pre-TTT_DEVICE way to name a device; main understands this too."""
        return self.env(TIINY_HOST=dev.addr, TIINY_AUTH_HOST=dev.addr,
                        TIINY_MGMT="http://%s/api/v1" % dev.addr,
                        TIINY_AUTH_KEY=key or dev.key, **extra)

    def ttt(self, *args, env=None, stdin="", timeout=25):
        try:
            p = subprocess.run([TTT, *args], capture_output=True, text=True, input=stdin,
                               env=env or self.env(), timeout=timeout, cwd=self.root)
        except subprocess.TimeoutExpired:
            return 124, "", "TIMEOUT after %ss" % timeout
        return p.returncode, p.stdout, p.stderr


def two_units():
    h = Home()
    a = FakeDevice(key="fake-key-a", running=[CHAT], reply="from unit a").start()
    b = FakeDevice(key="fake-key-b", running=[CHAT2], reply="from unit b").start()
    h.unit("unit-a", a)
    h.unit("unit-b", b)
    return h, a, b


# --------------------------------------------------------------------------
def selection():
    print("== one setting picks address and key together (B1-B5, C11, C14) ==")
    h, a, b = two_units()
    r = h.ttt("ask", "hi", env=h.env(TTT_DEVICE="unit-b"))
    check("B4/B5: TTT_DEVICE picks that unit's address and key",
          r[0] == 0 and "from unit b" in r[1] and not a.requests
          and all(q["auth"] == "Bearer fake-key-b" for q in b.requests if q["auth"]), r)
    r = h.ttt("ask", "hi", "--device", "unit-a", env=h.env(TTT_DEVICE="unit-b"))
    check("--device wins over TTT_DEVICE", r[0] == 0 and "from unit a" in r[1], r)
    r = h.ttt("api", "/models/running", env=h.env(TTT_DEVICE="unit-b"))
    check("B2: the management API is on the same address, port 80 style",
          r[0] == 0 and CHAT2 in r[1], r)
    r = h.ttt("api", "/models/running",
              env=h.env(TTT_DEVICE="unit-a", TIINY_AUTH_KEY="some-other-key"))
    check("TIINY_AUTH_KEY overrides the vendor key, and the 401 says that is where it came from",
          r[0] != 0 and "401" in r[2] and "TIINY_AUTH_KEY" in r[2]
          and "some-other-key" not in r[1] + r[2], r)
    r = h.ttt("api", "/models/running", env=h.env(TIINY_IP=a.addr, TIINY_AUTH_KEY=a.key))
    check("B1/C11: TIINY_IP reaches the management API without a forced :8800",
          r[0] == 0 and CHAT in r[1], r)

    before = len(a.requests) + len(b.requests)
    r = h.ttt("ask", "hi", env=h.env())
    check("B4/C14: two units and no setting stops, naming both",
          r[0] != 0 and "unit-a" in r[2] and "unit-b" in r[2] and "TTT_DEVICE" in r[2]
          and len(a.requests) + len(b.requests) == before, r)
    r = h.ttt("ask", "hi", env=h.env())
    check("the message offers --config/-C first, then TTT_DEVICE",
          -1 < r[2].find("--config") < r[2].find("TTT_DEVICE") and "-C" in r[2], r)

    # The *.tiiny bridge resolves, and it leads to the OTHER unit.
    h5 = Home()
    h5.vendor(".local/tiiny/config.json", b.addr, b.key)
    with open(os.path.join(h5.guard, "sitecustomize.py"), "a") as f:
        f.write("_g = socket.getaddrinfo\n"
                "def gai(host, port, *a, **k):\n"
                "    if str(host).endswith('api.tiiny'):\n"
                "        host, port = '127.0.0.1', %s\n"
                "    return _g(host, port, *a, **k)\n"
                "socket.getaddrinfo = gai\n" % a.addr.split(":")[1])
    n = len(a.requests)
    r = h5.ttt("ask", "hi", env=h5.env(TIINY_HOST=None, TIINY_MGMT=None, TIINY_AUTH_HOST=None))
    check("with no setting, the address comes from the same file as the key, not the bridge",
          r[0] == 0 and "from unit b" in r[1] and len(a.requests) == n, r)

    r = h.ttt("ask", "hi", env=h.env(TTT_DEVICE="unit-z"))
    check("an unknown device name lists the known ones",
          r[0] != 0 and "unit-z" in r[2] and "unit-a" in r[2] and "unit-b" in r[2], r)

    h2 = Home()
    for serial in ("SERIAL-ONE", "SERIAL-TWO"):
        h2.write(".local/share/tiiny-pcsvr/auth_data/%s.json" % serial,
                 json.dumps({"auth_key": "fake-" + serial}))
    r = h2.ttt("api", "/models/running", env=h2.env(TIINY_HOST=a.addr, TIINY_MGMT="http://%s/api/v1" % a.addr))
    check("C14: two pcsvr key files are never resolved by taking the first",
          r[0] != 0 and "TTT_DEVICE" in r[2] and "SERIAL-ONE" in r[2] and "SERIAL-TWO" in r[2]
          and "fake-SERIAL" not in r[1] + r[2], r)

    h3 = Home()
    h3.write(".config/ttt/devices.toml",
             '[[device]]\nname = "unit-a"\nip = "%s"\n\n[[device]]\nname = "unit-b"\nip = "%s"\n'
             % (a.addr, b.addr))
    h3.vendor(".local/tiiny/unit-a.json", "192.0.2.1", a.key)
    h3.vendor(".local/tiiny/unit-b.json", "192.0.2.1", b.key)
    r = h3.ttt("ask", "hi", env=h3.env(TTT_DEVICE="unit-b"))
    check("devices.toml supplies the address, the unit's vendor config the key",
          r[0] == 0 and "from unit b" in r[1], r)

    h4 = Home()
    h4.write(".config/ttt/devices.toml",
             '[[device]]\nname = "unit-a"\nserial = "SERIAL-ONE"\nip = "%s"\n' % a.addr)
    h4.write(".local/share/tiiny-pcsvr/auth_data/SERIAL-ONE.json", json.dumps({"auth_key": a.key}))
    h4.write(".local/share/tiiny-pcsvr/auth_data/SERIAL-TWO.json", json.dumps({"auth_key": "no"}))
    r = h4.ttt("ask", "hi", env=h4.env(TTT_DEVICE="unit-a"))
    check("with no vendor config, the serial picks the pcsvr key file",
          r[0] == 0 and "from unit a" in r[1], r)


def config_flag():
    print("== --config / -C, `ttt tiiny`, and the key order ==")
    h, a, b = two_units()
    path_b = os.path.join(h.root, ".local/tiiny/unit-b.json")
    for argv in (["--config", path_b, "ask", "hi"], ["ask", "hi", "-C", path_b],
                 ["-C", "unit-b", "ask", "hi"], ["ask", "--config=unit-b", "hi"]):
        r = h.ttt(*argv, env=h.env(TTT_DEVICE="unit-a"))
        check("%s wins over TTT_DEVICE" % " ".join(x.replace(h.root, "~") for x in argv),
              r[0] == 0 and "from unit b" in r[1], r)
    r = h.ttt("-C", "unit-z", "ask", "hi")
    check("-C with an unknown name lists the known ones",
          r[0] != 0 and "unit-a" in r[2] and "unit-b" in r[2], r)

    r = h.ttt("-C", "unit-b", "tiiny", "ls", "--json", "-C", "kept")
    argv = h.vendor_argv()
    check("`ttt -C x tiiny …` runs the vendor CLI with that unit's config, args untouched",
          r[0] == 0 and argv == ["--config", path_b, "ls", "--json", "-C", "kept"], (r, argv))

    h2 = Home()
    h2.vendor(".local/tiiny/config.json", a.addr, a.key)
    h2.vendor(".tiiny/config.json", b.addr, b.key)
    r = h2.ttt("ask", "hi")
    check("with no setting, the vendor default ~/.local/tiiny/config.json is used",
          r[0] == 0 and "from unit a" in r[1], r)
    h3 = Home()
    h3.vendor(".tiiny/config.json", b.addr, b.key)
    n = len(b.requests)
    r = h3.ttt("ask", "hi")
    check("the stale ~/.tiiny/config.json is not read",
          r[0] != 0 and "no device token" in r[2] and len(b.requests) == n, r)

    h4 = Home()
    path = h4.vendor(".local/tiiny/unit-a.json", a.addr, "fake-key-wrong-zzz")
    r = h4.ttt("ask", "hi", env=h4.env(TTT_DEVICE="unit-a"))
    check("a 401 names the device and the config path, never the key",
          r[0] != 0 and "401" in r[2] and "unit-a" in r[2] and path in r[2]
          and "fake-key-wrong-zzz" not in r[1] + r[2], r)
    h4.write(".local/tiiny/unit-a.json", json.dumps({"deviceAddress": a.addr}))
    r = h4.ttt("ask", "hi", env=h4.env(TTT_DEVICE="unit-a"))
    check("a failing `tiiny auth key` exits non-zero, naming the command and config path",
          r[0] != 0 and "auth key" in r[2] and path in r[2] and "Traceback" not in r[2], r)

    r = h.ttt("--help")
    check("--help documents the device flags",
          r[0] == 0 and all(s in r[1] for s in ("--config", "-C", "--device", "TTT_DEVICE")), r)


def errors():
    print("== a rejected key is a failure with its real cause (C1-C4, C12, C13) ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    bad = h.legacy(dev, key="wrong-key")
    h.write("pic.png", "x")
    h.write("a.wav", "x")
    wrong = ("(none)", "no chat model loaded", "no models loaded", "did not load", "failed to load")
    # status, top, models, load and unload are the vendor CLI's: see `vendor`.
    for bug, argv in (("C3", ["ask", "hi"]),
                      ("C3", ["prompt", "hi"]), ("C3", ["rerank", "q", "x", "y"]),
                      ("C3", ["duckeye", "find x"]), ("C4", ["embed", "x"]),
                      ("C4", ["say", "x"]), ("C4", ["asr", "a.wav"]), ("C4", ["ocr", "pic.png"]),
                      ("C4", ["image", "a cat"]), ("-", ["api", "/models/running"])):
        r = h.ttt(*argv, env=bad, timeout=20)
        text = r[1] + r[2]
        check("%s: `ttt %s` with a bad key exits non-zero and says 401" % (bug, " ".join(argv)),
              r[0] not in (0, 124) and "401" in text and not any(w in text for w in wrong), r)

    r = h.ttt("doctor", env=bad)
    check("C13: doctor does not blame the proxy for a 401",
          r[0] != 0 and "401" in r[1] and "NOT proxied" not in r[1], r)

    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    dead = "127.0.0.1:%d" % s.getsockname()[1]
    s.close()
    gone = h.env(TIINY_HOST=dead, TIINY_AUTH_HOST=dead, TIINY_MGMT="http://%s/api/v1" % dead,
                 TIINY_AUTH_KEY="k")
    r = h.ttt("doctor", env=gone)
    check("C12: an unreachable device is not reported as HTTP 000000",
          r[0] != 0 and "000000" not in r[1] + r[2], r)
    r = h.ttt("ask", "hi", env=gone)
    check("an unreachable device is named as unreachable",
          r[0] != 0 and "cannot reach" in r[2] and "Traceback" not in r[2], r)

    dev.locked = True
    for argv in (["ask", "hi"], ["doctor"], ["api", "/models/running"], ["embed", "x"]):
        r = h.ttt(*argv, env=h.legacy(dev))
        check("502: `ttt %s` on a locked device says `ttt unlock`" % argv[0],
              r[0] not in (0, 124) and "ttt unlock" in r[1] + r[2], r)


def working():
    print("== the commands work against a healthy device ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev)
    h.write("pic.png", "x")
    for argv, want in ((["ask", "hi"], dev.reply), (["prompt", "hi"], dev.reply),
                       (["embed", "x"], "[0.5, 0.25]"),
                       (["api", "/models/running"], CHAT), (["doctor"], "all checks passed")):
        r = h.ttt(*argv, env=env)
        check("`ttt %s` succeeds" % " ".join(argv), r[0] == 0 and want in r[1], r)
    r = h.ttt("say", "x", "--out", os.path.join(h.root, "s.wav"), env=env)
    check("`ttt say` writes the audio",
          r[0] == 0 and open(os.path.join(h.root, "s.wav"), "rb").read() == b"RIFFfake", r)
    r = h.ttt("image", "a cat", "--out", os.path.join(h.root, "i.png"), env=env)
    check("`ttt image` writes the picture",
          r[0] == 0 and open(os.path.join(h.root, "i.png"), "rb").read() == b"PNGfake", r)
    dev.reply = "2,1"
    r = h.ttt("rerank", "q", "x", "y", env=env)
    check("`ttt rerank` orders the candidates", r[0] == 0 and r[1].startswith("1. y"), r)
    dev.running[:] = []
    r = h.ttt("ask", "hi", env=env)
    check("with a good key and nothing loaded, `ask` loads a chat model and says so",
          r[0] == 0 and "no chat model loaded; loading" in r[2] and dev.running, r)
    dev.running[:] = []
    dev.locked = True
    r = h.ttt("unlock", env=env)
    check("`ttt unlock` unlocks", r[0] == 0 and dev.locked is False, r)

    dev2 = FakeDevice(running=[CHAT], delay=0.8).start()
    e2 = h.legacy(dev2)
    procs = [subprocess.Popen([TTT, "prompt", "hi"], env=e2, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
             for _ in range(2)]
    codes = [p.wait(timeout=30) for p in procs]
    spans = sorted(dev2.chat_spans)
    check("two requests to one device take turns (the device serves one at a time)",
          codes == [0, 0] and len(spans) == 2 and spans[1][0] >= spans[0][1] - 0.05,
          (codes, spans))


def models():
    print("== loading a model leaves the others alone (C5) ==")
    h = Home()
    h.write("a.wav", "x")
    dev = FakeDevice(running=[CHAT]).start()
    r = h.ttt("asr", "a.wav", env=h.legacy(dev))
    check("C5: `ttt asr` transcribes and the chat model stays resident",
          r[0] == 0 and "spoken words" in r[1] and CHAT in dev.running and ASR in dev.running
          and not dev.paths("/stop"), (r, dev.running, dev.paths("/stop")))
    dev = FakeDevice(running=[CHAT, TTS, EMB]).start()
    h.write("pic.png", "x")
    r = h.ttt("ocr", "pic.png", "--model", CHAT2, env=h.legacy(dev))
    check("loading a chat model (for ocr) replaces only the chat model",
          r[0] == 0 and sorted(dev.running) == sorted([CHAT2, TTS, EMB]), (r, dev.running))


def vendor():
    print("== device management is the vendor CLI (C1, C2, C6) ==")
    h, a, b = two_units()
    path = os.path.join(h.root, ".local/tiiny/unit-b.json")
    for argv, want in ((["status"], ["status"]), (["top"], ["top"]), (["models"], ["ls", "-l"]),
                       (["models", "--all"], ["ls", "-d"]),
                       (["models", "--json"], ["ls", "-l", "--json"]),
                       (["status", "--json"], ["status", "--json"]),
                       (["load", "tts"], ["load", "-y", TTS]),
                       (["load", ASR], ["load", "-y", ASR]),
                       (["unload", "embed"], ["unload", "-y", EMB]),
                       (["unload", "--all"], ["unload", "--all", "-y"])):
        if os.path.exists(h.tiiny_log):
            os.remove(h.tiiny_log)
        r = h.ttt("-C", "unit-b", *argv)
        # `load` reads the installed list first; nothing here changes a device.
        check("`ttt %s` runs `tiiny %s` for that unit and changes nothing itself"
              % (" ".join(argv), " ".join(want)),
              r[0] == 0 and h.vendor_argv() == ["--config", path] + want and not a.requests
              and all(q["method"] == "GET" for q in b.requests), (r, h.vendor_argv()))
        if argv[0] not in ("load", "unload"):  # a role name is looked up on the device
            check("`ttt %s` sends no request of its own" % " ".join(argv), not b.requests,
                  b.requests)
        del b.requests[:]
    h.write("tiiny.exit", "7")
    for argv in (["status"], ["top"], ["load", "tts"]):
        r = h.ttt("-C", "unit-b", *argv)
        check("`ttt %s` exits with the vendor CLI's code when it fails" % argv[0], r[0] == 7, r)
    os.remove(os.path.join(h.root, "tiiny.exit"))
    r = h.ttt("status")
    check("with two units and no setting, status stops and names them",
          r[0] != 0 and "unit-a" in r[2] and "unit-b" in r[2], r)
    h.write(".config/ttt/devices.toml", '[[device]]\nname = "unit-b"\nip = "192.0.2.9"\n')
    r = h.ttt("status", env=h.env(TTT_DEVICE="unit-b"))
    check("an address set in devices.toml reaches the vendor CLI too",
          r[0] == 0 and h.vendor_argv() == ["--config", path, "--device-address", "192.0.2.9",
                                            "status"], (r, h.vendor_argv()))


def bare():
    print("== a bare shell: env -i, HOME and PATH only ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    h.vendor(".local/tiiny/config.json", dev.addr, dev.key)
    only = os.path.join(h.root, "vendorbin")  # holds nothing but the stub `tiiny`
    os.makedirs(only)
    shutil.copy(os.path.join(h.bin, "tiiny"), os.path.join(only, "tiiny"))

    def run(*argv, path=only + ":/usr/bin:/bin"):
        p = subprocess.run(["env", "-i", "HOME=" + h.root, "PATH=" + path, TTT, *argv],
                           capture_output=True, text=True, timeout=25, cwd=h.root,
                           stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout, p.stderr

    for argv, want in ((["ask", "hi"], dev.reply), (["code", "x"], dev.reply),
                       (["prompt", "hi"], dev.reply), (["embed", "x"], "[0.5"),
                       (["api", "/models/running"], CHAT), (["models"], "stub-tiiny")):
        r = run(*argv)
        check("env -i ttt %s" % " ".join(argv), r[0] == 0 and want in r[1], r)

    for argv in (["ask", "hi"], ["models"]):
        r = run(*argv, path="/usr/bin:/bin")
        check("without `tiiny` on PATH, `ttt %s` says so in one line" % argv[0],
              r[0] != 0 and len(r[2].strip().splitlines()) == 1 and "tiiny" in r[2]
              and "PATH" in r[2], r)

    v6 = FakeDevice(running=[CHAT], ipv6=True, reply="over ipv6").start()
    h.vendor(".local/tiiny/config.json", v6.addr, v6.key)
    r = run("ask", "hi")
    check("an IPv6 deviceAddress with a zone works", r[0] == 0 and "over ipv6" in r[1], r)
    p = subprocess.run([sys.executable, "-c",
                        "import sys; sys.path.insert(0, sys.argv[1]); import tiinylib as t; "
                        "print(t.Device('fe80::1%eno1', 'k').base)", os.path.join(REPO, "bin")],
                       capture_output=True, text=True)
    check("a bare link-local address with a zone becomes a valid URL",
          p.stdout.strip() == "http://[fe80::1%25eno1]", (p.stdout, p.stderr[-200:]))


def symlink():
    print("== ttt installed as a symlink ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    os.makedirs(os.path.join(h.root, "a"))
    os.makedirs(os.path.join(h.root, "b"))
    first = os.path.join(h.root, "a/ttt")
    os.symlink(TTT, first)
    second = os.path.join(h.root, "b/ttt")
    os.symlink("../a/ttt", second)  # a relative link to a link
    for name, link in (("a symlink", first), ("a chain of symlinks", second)):
        for argv, want in ((["ask", "hi"], dev.reply), (["--help"], "ttt <cmd> --help")):
            p = subprocess.run([link, *argv], capture_output=True, text=True, timeout=25,
                               cwd=h.root, env=h.legacy(dev), stdin=subprocess.DEVNULL)
            check("`ttt %s` through %s" % (argv[0], name), p.returncode == 0 and want in p.stdout,
                  (p.returncode, p.stdout[:200], p.stderr[-300:]))


def gone():
    print("== the model is unloaded between ttt's check and the call ==")
    h = Home()
    dev = FakeDevice(running=[CHAT], gone=True).start()
    for argv in (["ask", "hi"], ["code", "x"], ["prompt", "hi"],
                 ["decide", "q?", "--option", "a", "--option", "b"]):
        r = h.ttt(*argv, env=h.legacy(dev))
        # Progress lines are fine; the error itself is the one line.
        err = [ln for ln in r[2].splitlines() if not ln.endswith("…")]
        err, count = "\n".join(err), len(err)
        check("`ttt %s` says the model is not loaded, in one line" % argv[0],
              r[0] == 1 and count == 1 and CHAT + " is not loaded on " in err
              and "ttt load " + CHAT in err and "model_not_found" not in err, r)


def extras():
    print("== a missing optional piece exits 3 and says how to get it ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    for mod in ("PIL", "fastmcp"):  # shadow them, installed or not
        with open(os.path.join(h.guard, mod + ".py"), "w") as f:
            f.write("raise ImportError('not installed')\n")
    env = h.legacy(dev, TIIBRARIAN_PY="/nonexistent/python")
    for argv, piece in ((["image", "a cat", "--transparent"], "Pillow"),
                        (["image", "a cat", "--px", "16"], "Pillow"),
                        (["ask", "--code", "hi"], "fastmcp"),
                        (["ask", "--librarian", "hi"], "duckdb")):
        r = h.ttt(*argv, env=env)
        check("`ttt %s` without %s" % (" ".join(argv), piece),
              r[0] == 3 and piece in r[2] and "Traceback" not in r[2], r)


COMMANDS = ("ask prompt dialog code review judge decide rerank duckeye do image ocr embed say "
            "asr listen music config status top models load unload unlock doctor logs api tiiny").split()


def help_():
    print("== help fits a phone, and never touches the device ==")
    h = Home()
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev, COLUMNS="40")

    def narrow(r):
        return [ln for ln in r[1].splitlines() if len(ln) > 40]

    top = h.ttt("--help", env=env)
    check("`ttt --help` at 40 columns", top[0] == 0 and not narrow(top), (top[0], narrow(top)))
    # The model words moved under `model`; their old names are named in one block.
    older = top[1].split("Older names (they still work)")[-1].split("\n\n")[0].replace(",", " ").split()
    unlisted = [c for c in COMMANDS if c not in older and not any(ln.split()[:1] == [c] for ln in top[1].splitlines())]
    # `do` will move to a plugin (plan C), so it is the one command that the index leaves out.
    check("the index lists every command but `do`", unlisted == ["do"], unlisted)
    check("the index ends by saying where the detail is",
          top[1].strip().endswith("ttt <cmd> --help for details"), top[1][-80:])
    for cmd in COMMANDS:
        r = h.ttt(cmd, "--help", env=env, timeout=10)
        short = h.ttt(cmd, "-h", env=env, timeout=10)
        check("`ttt %s --help` and -h print its usage in 40 columns" % cmd,
              r[0] == 0 and "ttt " + cmd in r[1] and not narrow(r) and short[:2] == r[:2],
              (r[0], narrow(r), r[1][:200], r[2][:200]))
    r = h.ttt("ask", "a question", "--help", env=env, timeout=10)
    check("--help after the payload is still help, not part of the question", r[0] == 0, r)
    check("no help call reached the device or the vendor CLI",
          not dev.requests and not h.vendor_argv(), (dev.requests[:2], h.vendor_argv()))
    r = h.ttt("ask", "--help", env=h.env(COLUMNS="40"))
    check("help needs no configured device", r[0] == 0, r)
    wide = h.ttt("asr", "--help", env=h.legacy(dev, COLUMNS="100"))
    check("detail wraps to the terminal width",
          wide[0] == 0 and any(len(ln) > 40 for ln in wide[1].splitlines())
          and all(len(ln) <= 100 for ln in wide[1].splitlines()), wide[1])


def direct():
    print("== code, review and judge call the device; woollama is opt-in ==")
    h = Home()
    h.write("f.py", "x = 1\n")
    h.write("rubric", "1. x\n")
    dev = FakeDevice(running=[CHAT]).start()
    env = h.legacy(dev)
    for argv in (["code", "write x"], ["review", "f.py"], ["judge", "rubric", "f.py"]):
        n = len(dev.requests)
        r = h.ttt(*argv, env=env)
        sent = [q["body"] for q in dev.requests[n:] if q["path"] == "/v1/chat/completions"]
        check("`ttt %s` streams from the device with the resident model" % argv[0],
              r[0] == 0 and dev.reply in r[1] and sent and sent[0]["model"] == CHAT
              and sent[0]["stream"] is True, (r, sent))
    router = FakeDevice(key="local", reply="via the router").start()
    via = h.legacy(dev, TTT_VIA_WOOLLAMA="1", TTT_WOOLLAMA_URL="http://" + router.addr)
    # The route names are whatever bin/ttt carries; the shape is what matters.
    for extra, fast in (([], True), (["--smart"], False)):
        r = h.ttt("code", "write x", *extra, env=via)
        sent = [q["body"]["model"] for q in router.requests if q["body"]]
        check("TTT_VIA_WOOLLAMA=1 %s sends the router its %s route" %
              (" ".join(extra), "fast" if fast else "smart"),
              r[0] == 0 and "via the router" in r[1] and sent and sent[-1].endswith("/default")
              and sent[-1].endswith("-fast/default") == fast, (r, sent))
    dev.cut = True
    for argv in (["code", "write x"], ["review", "f.py"], ["judge", "rubric", "f.py"]):
        r = h.ttt(*argv, env=env)
        check("`ttt %s` on a stream cut mid-reply exits non-zero and says so" % argv[0],
              r[0] != 0 and "ended early" in r[2], r)


def decide():
    print("== ttt decide ==")
    h = Home()
    good = json.dumps({"choice": "A", "scores": {"A": 8, "B": 3}, "reason": "cheaper"})
    dev = FakeDevice(running=[CHAT], reply=good).start()
    r = h.ttt("decide", "Which?", "--option", "A", "--option", "B", "--json", env=h.legacy(dev))
    rec = json.loads(r[1]) if r[0] == 0 else {}
    check("`ttt decide` asks the device with no route and prints the record",
          rec.get("choice") == "A" and rec.get("route") == CHAT and rec.get("model_raw") == good, r)
    r = h.ttt("decide", "Which?", "--option", "A", "--option", "B", "--response", "-",
              stdin=good, env=h.env())
    check("`ttt decide --response -` needs no device", r[0] == 0 and "choice: A" in r[1], r)
    r = h.ttt("decide", "Which?", "--option", "A", "--option", "B",
              env=h.legacy(dev, key="wrong-key"))
    check("`ttt decide` with a bad key exits 1 and says 401", r[0] == 1 and "401" in r[2], r)
    r = h.ttt("decide", "Which?", "--option", "A", env=h.legacy(dev))
    check("`ttt decide` with bad arguments exits 2", r[0] == 2, r)
    h2, a, b = two_units()
    b.reply = good
    r = h2.ttt("-C", "unit-b", "decide", "Which?", "--option", "A", "--option", "B")
    check("-C selects the unit for decide too", r[0] == 0 and b.requests and not a.requests, r)


GROUPS = {f.__name__: f for f in (selection, config_flag, errors, working, models, vendor, bare,
                                  symlink, gone, extras, help_, direct, decide)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped" % (passed + failed, passed, failed))
    sys.exit(1 if failed else 0)
