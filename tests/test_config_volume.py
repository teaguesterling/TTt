#!/usr/bin/env python3
"""`ttt config` (naming units, the default one) and `--play --volume`.

    python3 tests/test_config_volume.py [group …]

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout.
"""
import array
import json
import os
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import fakedevice  # noqa: E402
import test_device as td  # noqa: E402
from fakedevice import CHAT, MUSIC, TTS, FakeDevice  # noqa: E402
from test_device import Home, check, script  # noqa: E402

CONF = ".config/ttt/config"
LOUD = [0, 1000, -1000, 32767, -32768]


def wav(samples=LOUD, kind="h", tag=1, extensible=False, size=None):
    data = array.array(kind, samples).tobytes()
    bits = array.array(kind).itemsize * 8
    fmt = struct.pack("<HHIIHH", 0xFFFE if extensible else tag, 1, 44100,
                      44100 * bits // 8, bits // 8, bits)
    if extensible:
        fmt += struct.pack("<HHIH", 22, bits, 4, tag) + b"\0" * 14
    body = (b"WAVEfmt " + struct.pack("<I", len(fmt)) + fmt + b"LIST" + struct.pack("<I", 3)
            + b"abc\0" + b"data" + struct.pack("<I", len(data) if size is None else size) + data)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def samples(raw, kind="h"):
    return list(array.array(kind, raw[raw.index(b"data") + 8:]))


def speaker(player="", rc=0):
    """A unit that makes audio, and a home whose `player` is a stub that keeps what
    it was given. paplay is the one ttt looks for first."""
    dev = FakeDevice(running=[CHAT, TTS, MUSIC], installed=[CHAT, TTS, MUSIC]).start()
    h = Home()
    if player:
        script(os.path.join(h.bin, player), '#!/bin/sh\ncp "$1" "%s/heard"\nexit %d\n' % (h.root, rc))
    return dev, h


def heard(h):
    path = os.path.join(h.root, "heard")
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return f.read()


def no_player(h, env):
    """`env` with only the tools ttt needs on PATH, so no player of the real machine."""
    only = os.path.join(h.root, "only")
    os.makedirs(only, exist_ok=True)
    for tool in ("bash", "sh", "env", "python3", "cat", "cp", "rm", "mktemp", "dirname", "readlink",
                 "curl", "sed", "grep", "tr", "head"):
        real = shutil.which(tool)
        if real and not os.path.exists(os.path.join(only, tool)):
            script(os.path.join(only, tool), '#!/bin/sh\nexec "%s" "$@"\n' % real)
    return dict(env, PATH=h.bin + os.pathsep + only)


def volume():
    print("== --volume ==")
    fakedevice.SPEECH = wav()
    dev, h = speaker("paplay")
    env = h.legacy(dev)

    r = h.ttt("say", "hi", "--play", "--out", "a.wav", env=env)
    check("with no --volume the audio is played as it came", r[0] == 0 and heard(h) == wav(), r)
    r = h.ttt("say", "hi", "--play", "--volume", "50", "--out", "a.wav", env=env)
    got = heard(h)
    check("--volume 50 scales every sample by an eighth, as a desktop slider does",
          r[0] == 0 and samples(got) == [0, 125, -125, 4095, -4096], (r, samples(got)))
    with open(os.path.join(h.root, "a.wav"), "rb") as f:
        check("the saved file keeps its full level", f.read() == wav())
    r = h.ttt("say", "hi", "--play", "--volume=0", env=env)
    check("--volume=0 is silence, and the temporary file is removed",
          r[0] == 0 and samples(heard(h)) == [0] * 5 and not r[1].strip(), r)
    r = h.ttt("music", "piano", "--play", "--volume", "50%", env=env)
    check("music takes it too, and 50% means 50",
          r[0] == 0 and samples(heard(h)) == [0, 125, -125, 4095, -4096], r)

    h.write(CONF, "TTT_VOLUME=50\n")
    r = h.ttt("say", "hi", "--play", env=env)
    check("TTT_VOLUME in the config file is the default",
          r[0] == 0 and samples(heard(h))[1] == 125, r)
    r = h.ttt("say", "hi", "--play", "--volume", "100", env=env)
    check("the flag wins over it", r[0] == 0 and heard(h) == wav(), r)
    r = h.ttt("say", "hi", "--out", "b.wav", env=env)
    check("TTT_VOLUME without --play changes nothing", r[0] == 0, r)

    before = len(dev.requests)
    for bad in ("101", "loud", "-5", "", "1.5", "99999999999999999999"):
        r = h.ttt("say", "hi", "--play", "--volume", bad, env=env)
        check("--volume %r is bad usage" % bad, r[0] == 2 and "0 to 100" in r[2], r)
    r = h.ttt("say", "hi", "--play", "--volume", env=env)
    check("--volume with no value is bad usage", r[0] == 2 and "0 to 100" in r[2], r)
    r = h.ttt("say", "hi", "--volume", "50", env=env)
    check("--volume without --play is bad usage", r[0] == 2 and "--play" in r[2], r)
    r = h.ttt("say", "hi", "--play", env=dict(env, TTT_VOLUME="loud"))
    check("a bad TTT_VOLUME is named", r[0] == 2 and "TTT_VOLUME" in r[2], r)
    check("none of those asked the device to make audio",
          not [q for q in dev.requests[before:] if "speech" in str(q)], dev.requests[before:])
    r = h.ttt("say", "--play", "--volume", "08", "hi", env=env)
    check("a leading zero is not octal", r[0] == 0, r)
    dev.stop()


def formats():
    print("== audio it can and can't turn down ==")
    for name, audio, kind, want in (
            ("32-bit PCM", wav([8000], "i"), "i", [1000]),
            ("32-bit float", wav([0.5], "f", tag=3), "f", [0.0625]),
            ("an extensible header", wav([8000], extensible=True), "h", [1000]),
            ("a streamed file with no data size", wav([8000], size=0xFFFFFFFF), "h", [1000])):
        fakedevice.SPEECH = audio
        dev, h = speaker("paplay")
        r = h.ttt("say", "hi", "--play", "--volume", "50", env=h.legacy(dev))
        got = heard(h)
        check(name, r[0] == 0 and got and samples(got, kind) == want, r)
        dev.stop()
    for name, audio in (("not a WAV", b"RIFFfake"), ("8-bit audio", wav([1], "b")),
                        ("a header with no audio", wav()[:40])):
        fakedevice.SPEECH = audio
        dev, h = speaker("paplay")
        env = h.legacy(dev)
        r = h.ttt("say", "hi", "--play", "--volume", "10", env=env)
        check("%s: not played loud, and the audio is kept" % name,
              r[0] == 1 and heard(h) is None and "not played" in r[2]
              and "Traceback" not in r[2] and os.path.isfile(r[1].strip()), r)
        if os.path.isfile(r[1].strip()):
            os.unlink(r[1].strip())
        r = h.ttt("say", "hi", "--play", env=env)
        check("%s: with no --volume the player gets it as before" % name,
              r[0] == 0 and heard(h) == audio, r)
        dev.stop()


def players():
    print("== when it can't be played ==")
    fakedevice.SPEECH = wav()
    for cmd in ("say", "music"):
        dev, h = speaker()
        r = h.ttt(cmd, "hi", "--play", env=no_player(h, h.legacy(dev)))
        kept = r[1].strip()
        check("%s with no player: exit 3, and the audio is kept" % cmd,
              r[0] == 3 and "no audio player" in r[2] and os.path.isfile(kept), r)
        if os.path.isfile(kept):
            os.unlink(kept)
        dev.stop()
    dev, h = speaker("paplay", rc=1)
    r = h.ttt("say", "hi", "--play", env=h.legacy(dev))
    kept = r[1].strip()
    check("a player that fails: exit 1, named, and the audio is kept",
          r[0] == 1 and "paplay failed" in r[2] and os.path.isfile(kept), r)
    if os.path.isfile(kept):
        os.unlink(kept)
    dev.stop()


def config():
    print("== ttt config ==")
    a = FakeDevice(running=[CHAT], key="key-a").start()
    b = FakeDevice(running=[CHAT], key="key-b").start()
    h = Home()
    env = h.env()
    store = os.path.join(h.root, ".local/tiiny")

    def text():
        path = os.path.join(h.root, CONF)
        if not os.path.exists(path):
            return ""
        with open(path) as f:
            return f.read()

    r = h.ttt("config", env=env)
    check("nothing set up: it says how to log in", r[0] == 0 and "tiiny login" in r[1], r)
    r = h.ttt("config", "add", "one", env=env)
    check("add before a login says so", r[0] == 1 and "tiiny login" in r[2], r)

    h.vendor(".local/tiiny/config.json", a.addr, a.key)
    r = h.ttt("config", env=env)
    check("logged in, no names: it says how to add one", r[0] == 0 and "config add" in r[1], r)
    r = h.ttt("config", "add", "one", env=env)
    check("add names the unit tiiny is logged in to",
          r[0] == 0 and a.addr in r[1] and "ttt -C one doctor" in r[1], r)
    path = os.path.join(store, "one.json")
    check("only you can read the copy, which holds the key",
          os.path.isfile(path) and os.stat(path).st_mode & 0o777 == 0o600)
    h.vendor(".local/tiiny/config.json", b.addr, b.key)
    r = h.ttt("config", "add", "two", env=env)
    ra, rb = h.ttt("-C", "one", "ask", "hi", env=env), h.ttt("-C", "two", "ask", "hi", env=env)
    check("after a second login each name still reaches its own unit",
          ra[0] == rb[0] == 0 and a.requests and b.requests, (ra, rb))

    r = h.ttt("config", "add", "one", env=env)
    check("add does not replace a name", r[0] == 1 and "--force" in r[2]
          and json.load(open(path))["deviceAddress"] == a.addr, r)
    r = h.ttt("config", "add", "one", "--force", env=env)
    check("--force does", r[0] == 0 and json.load(open(path))["deviceAddress"] == b.addr, r)
    src = h.vendor("elsewhere.json", a.addr, a.key)
    r = h.ttt("config", "add", "one", "--from", src, "--force", env=env)
    check("--from FILE names another vendor config", r[0] == 0 and a.addr in r[1], r)
    for bad in ("../x", "config", "-x", "a b", "", "x.json", ".x"):
        r = h.ttt("config", "add", bad, env=env)
        check("%r is not a name" % bad, r[0] == 2 and "Traceback" not in r[2], r)
    h.write("empty.json", "{}")
    r = h.ttt("config", "add", "three", "--from", "empty.json", env=env)
    check("a file with no address is refused",
          r[0] == 1 and "deviceAddress" in r[2]
          and not os.path.exists(os.path.join(store, "three.json")), r)

    print("== the default ==")
    h.write(CONF, "# mine\nTTT_VOICE=M1\n#TTT_DEVICE=old\n")
    r = h.ttt("config", "default", "two", env=env)
    check("default NAME adds one line to the config file and keeps the rest",
          r[0] == 0 and text() == "# mine\nTTT_VOICE=M1\n#TTT_DEVICE=old\nTTT_DEVICE=two\n",
          (r, text()))
    n = len(b.requests)
    h.vendor(".local/tiiny/config.json", a.addr, a.key)
    r = h.ttt("ask", "hi", env=env)
    check("a plain command then uses it", r[0] == 0 and len(b.requests) > n, r)
    n = len(a.requests)
    r = h.ttt("-C", "one", "ask", "hi", env=env)
    check("-C still wins", r[0] == 0 and len(a.requests) > n, r)
    n = len(a.requests)
    r = h.ttt("ask", "hi", env=dict(env, TTT_DEVICE="one"))
    check("and so does TTT_DEVICE", r[0] == 0 and len(a.requests) > n, r)
    r = h.ttt("config", env=env)
    check("the list marks it", r[0] == 0 and "* two" in r[1] and "  one" in r[1], r)
    check("the list shows addresses and no key",
          a.addr in r[1] and b.addr in r[1] and "key-" not in r[1] + r[2], r)
    r = h.ttt("config", env=dict(env, TTT_DEVICE="one"))
    check("the list says when the shell overrides it", "TTT_DEVICE=one" in r[1], r)
    r = h.ttt("config", "default", env=env)
    check("default alone prints it", r[:2] == (0, "two\n"), r)
    r = h.ttt("config", "default", "nosuch", env=env)
    check("an unknown name is refused and the known ones listed",
          r[0] == 1 and "one, two" in r[2] and "TTT_DEVICE=two" in text(), r)
    r = h.ttt("config", "default", "one", env=env)
    check("a new default replaces the line", r[0] == 0 and text().count("\nTTT_DEVICE=") == 1, text())
    r = h.ttt("config", "default", "--none", env=env)
    check("--none takes it out", r[0] == 0 and "\nTTT_DEVICE=" not in text()
          and "TTT_VOICE=M1" in text(), (r, text()))

    os.rename(os.path.join(h.root, CONF), os.path.join(h.root, "dotfiles-config"))
    os.symlink(os.path.join(h.root, "dotfiles-config"), os.path.join(h.root, CONF))
    r = h.ttt("config", "default", "two", env=env)
    check("a config file that is a symlink stays one",
          r[0] == 0 and os.path.islink(os.path.join(h.root, CONF)) and "TTT_DEVICE=two" in text(), r)

    print("== remove, and mistakes ==")
    r = h.ttt("config", "remove", "two", env=env)
    check("remove forgets the name and clears it as the default",
          r[0] == 0 and not os.path.exists(os.path.join(store, "two.json"))
          and "\nTTT_DEVICE=" not in text(), (r, text()))
    r = h.ttt("config", "remove", "two", env=env)
    check("removing it again is an error", r[0] == 1 and "two" in r[2], r)
    r = h.ttt("config", "remove", "config", env=env)
    check("the vendor's own config can't be removed",
          r[0] == 2 and os.path.exists(os.path.join(store, "config.json")), r)
    h.write(".config/ttt/devices.toml", '[[device]]\nname = "pinned"\nip = "192.0.2.9"\n')
    r = h.ttt("config", env=env)
    check("units in devices.toml are listed", "pinned" in r[1] and "192.0.2.9" in r[1], r)
    for verb in ("add", "remove"):
        r = h.ttt("config", verb, "pinned", env=env)
        check("%s leaves devices.toml to you" % verb, r[0] == 1 and "devices.toml" in r[2], r)
    for argv in (["nosuch"], ["add"], ["remove"], ["default", "one", "--none"], ["--bogus"]):
        r = h.ttt("config", *argv, env=env)
        check("`ttt config %s` is bad usage" % " ".join(argv),
              r[0] == 2 and "Traceback" not in r[2] and "--help" in r[2], r)
    check("no `ttt config` call ran a vendor `tiiny` command",
          not h.vendor_argv(), h.vendor_argv())
    a.stop()
    b.stop()


def keys():
    print("== a config line's key is a name, never a piece of shell ==")
    h = Home()
    env = h.env()
    path = os.path.join(h.root, CONF)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mark = os.path.join(h.root, "MARK")
    for label, key in (("a command in an index", "x[$(touch${IFS}%s)]" % mark),
                       ("backticks", "x[`touch${IFS}%s`]" % mark),
                       ("a name with a dash", "TTT-VOLUME"), ("a name that starts with a digit", "1X")):
        with open(path, "w") as f:
            f.write("%s=1\nTTT_QUIET=maybe\n" % key)
        r = h.ttt("help", env=env)
        check("%s: nothing runs, the line is reported with its number, and the next line is still read" % label,
              not os.path.exists(mark) and "config" in r[2] and "line 1" in r[2]
              and r[0] == 2 and "TTT_QUIET must be 1 or 0" in r[2], (os.path.exists(mark), r))
        if os.path.exists(mark):
            os.unlink(mark)
    with open(path, "w") as f:
        f.write("TTT_QUIET = maybe\n")
    r = h.ttt("help", env=env)
    check("a good name is read as before", r[0] == 2 and "TTT_QUIET must be 1 or 0" in r[2] and "line 1" not in r[2], r)


def config_fixes():
    print("== ttt config: a linked unit file, a devices.toml entry, the shell line (from pull request 32) ==")
    a = FakeDevice(running=[CHAT], key="key-a").start()
    b = FakeDevice(running=[CHAT], key="key-b").start()
    h = Home()
    env = h.env()
    store = os.path.join(h.root, ".local/tiiny")
    h.vendor(".local/tiiny/config.json", a.addr, a.key)
    h.ttt("config", "add", "one", env=env)
    h.vendor(".local/tiiny/config.json", b.addr, b.key)
    h.ttt("config", "add", "two", env=env)

    # --force must replace a link, not write through it.
    victim = os.path.join(h.root, "victim.json")
    with open(victim, "w") as f:
        f.write("untouched")
    os.chmod(victim, 0o644)
    link = os.path.join(store, "sym.json")
    os.symlink(victim, link)
    r = h.ttt("config", "add", "sym", "--force", env=env)
    check("--force on a symlinked unit file leaves the link's target alone",
          open(victim).read() == "untouched" and os.stat(victim).st_mode & 0o777 == 0o644, r)
    check("--force replaces the link with a 0600 file that holds the new copy",
          r[0] == 0 and not os.path.islink(link) and os.stat(link).st_mode & 0o777 == 0o600
          and json.load(open(link))["deviceAddress"] == b.addr, r)

    # remove must not break a devices.toml entry that points at the file.
    h.write(".config/ttt/devices.toml",
            '[[device]]\nname = "alias"\nip = "192.0.2.9"\nconfig = "~/.local/tiiny/one.json"\n')
    r = h.ttt("config", "remove", "one", env=env)
    check("remove refuses a file that a devices.toml entry uses, and names the entry",
          r[0] == 1 and "alias" in r[2] and os.path.exists(os.path.join(store, "one.json")), r)
    h.write(".config/ttt/devices.toml", "")
    r = h.ttt("config", "remove", "one", env=env)
    check("with no such entry it removes the file",
          r[0] == 0 and not os.path.exists(os.path.join(store, "one.json")), r)

    # The "shell still wins" line is for a real shell value only.
    h.ttt("config", "default", "two", env=env)
    h.vendor(".local/tiiny/two2.json", b.addr, b.key)
    r = h.ttt("config", "default", "two2", env=env)
    check("changing a default that is already set does not blame the shell",
          r[0] == 0 and "still wins" not in r[2], r)
    r = h.ttt("config", "default", "two", env=dict(env, TTT_DEVICE="sym"))
    check("a different TTT_DEVICE from the shell is still reported",
          r[0] == 0 and "TTT_DEVICE=sym in your shell still wins" in r[2], r)

    # The shell value wins whatever the file held before: warn when it differs from the new default.
    h.ttt("config", "default", "two", env=env)
    r = h.ttt("config", "default", "two2", env=dict(env, TTT_DEVICE="two"))
    check("a shell value equal to the file's old default is still reported",
          r[0] == 0 and "TTT_DEVICE=two in your shell still wins" in r[2], r)
    r = h.ttt("config", "default", "--none", env=dict(env, TTT_DEVICE="two"))
    check("--none reports a shell value that equals the file's old default",
          r[0] == 0 and "TTT_DEVICE=two in your shell still wins" in r[2], r)
    h.ttt("config", "default", "two", env=env)
    r = h.ttt("config", "default", "two2", env=dict(env, TTT_DEVICE="two2"))
    check("a shell value equal to the new default is not reported",
          r[0] == 0 and "still wins" not in r[2], r)

    # A devices.toml entry with a config that is not text uses no file: remove goes on.
    h.write(".config/ttt/devices.toml", '[[device]]\nname = "odd"\nip = "192.0.2.9"\nconfig = 5\n')
    r = h.ttt("config", "remove", "two2", env=env)
    check("remove does not stop on a devices.toml entry whose config is a number",
          r[0] == 0 and "Traceback" not in r[2]
          and not os.path.exists(os.path.join(store, "two2.json")), r)
    a.stop()
    b.stop()


GROUPS = {g.__name__: g for g in (volume, formats, players, config, keys, config_fixes)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
