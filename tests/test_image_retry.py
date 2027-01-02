#!/usr/bin/env python3
"""`image` tries once more when the device drops the image model before the picture is done.

    python3 tests/test_image_retry.py [group …]

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout.
"""
import os
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
import test_device as td  # noqa: E402
from fakedevice import CHAT, EMB, FakeDevice  # noqa: E402
from test_2b_fix import TIGHT  # noqa: E402
from test_device import Home, check  # noqa: E402
from test_phase2b import QIMG, vendor_painter  # noqa: E402


def image(bad, *extra, drop=True, running=(CHAT,), unloading=0):
    """`ttt image` on a unit whose first `bad` renders fail, by default because the
    device drops the image model. -> (device, result, picture written, renders)"""
    h = Home()
    dev = FakeDevice(running=list(running), installed=[CHAT, EMB, QIMG], npu=TIGHT, unloading=unloading).start()
    h.unit("unit-a", dev)
    vendor_painter(h)
    painter = os.path.join(h.bin, "tiiny")
    os.rename(painter, painter + ".paint")
    count = os.path.join(h.root, "renders")
    stop = ("curl -s -o /dev/null -X POST -H 'Content-Type: application/json' "
            "-H 'Authorization: Bearer %s' -d '{}' 'http://%s/api/v1/models/%s/stop'"
            % (dev.key, dev.addr, urllib.parse.quote(QIMG, safe="")))
    td.script(painter, '''#!/bin/sh
case " $* " in *" run image "*)
  echo x >> %s
  if [ $(wc -l < %s) -le %d ]; then
    %s
    echo 'HTTP Status Error 500: {"code":150004}' >&2; exit 1
  fi;; esac
exec %s.paint "$@"
''' % (count, count, bad, stop if drop else ":", painter))
    out = os.path.join(h.root, "apple.png")
    r = h.ttt("-C", "unit-a", "image", "a red apple", "--out", out, *extra,
              env=h.env(TTT_UNLOAD_WAIT="2"))
    with open(count) as f:
        renders = len(f.readlines())
    made = os.path.exists(out)
    dev.stop()
    return dev, r, made, renders


def dropped():
    print("== the device drops the image model once ==")
    dev, r, made, renders = image(1)
    check("the picture is written on the second try", r[0] == 0 and made and renders == 2, (renders, r))
    check("it says so", "dropped %s" % QIMG in r[2] and "trying once more" in r[2], r)
    check("the image model stays loaded, and it names the model that is out",
          dev.running == [QIMG] and "the device unloaded " + CHAT in r[2], (dev.running, r))
    dev, r, made, renders = image(1, "-R")
    check("with -R the chat model is back", r[0] == 0 and made and dev.running == [CHAT], (dev.running, r))
    dev, r, made, renders = image(1, running=(QIMG,))
    check("the same when the image model was loaded before", r[0] == 0 and made and renders == 2, (renders, r))


def twice():
    print("== the device drops it twice ==")
    dev, r, made, renders = image(2)
    check("it stops after two tries, with an error and no picture",
          r[0] != 0 and not made and renders == 2 and "Traceback" not in r[2], (renders, r))
    dev, r, made, renders = image(2, "-R")
    check("with -R the chat model is back", r[0] != 0 and dev.running == [CHAT], (dev.running, r))


def unloading():
    print("== the device is still unloading the image model when ttt loads it again ==")
    dev, r, made, renders = image(1, unloading=2)
    check("the retry waits for the unload, then the picture is written",
          r[0] == 0 and made and renders == 2 and not dev.busy.get(QIMG), (renders, dev.busy, r))
    dev, r, made, renders = image(1, "-R", unloading=1000)
    check("past the wait limit: an error that names the unload, no picture, the chat model back",
          r[0] != 0 and not made and "still unloading" in r[2] and dev.running == [CHAT]
          and "Traceback" not in r[2], (dev.running, r))


def other():
    print("== a render that fails for another reason ==")
    dev, r, made, renders = image(1, drop=False)
    check("with the image model still loaded, it is not repeated",
          r[0] != 0 and not made and renders == 1 and "once more" not in r[2], (renders, r))
    dev, r, made, renders = image(0)
    check("a render that works runs once", r[0] == 0 and made and renders == 1, (renders, r))


class Clock:
    """A clock for tiinylib: sleep() moves it, so a wait of 600 s costs no time."""

    def __init__(self):
        self.now, self.sleeps = 1000.0, []

    def monotonic(self):
        return self.now

    def sleep(self, s):
        self.sleeps.append(s)
        self.now += s

    def __getattr__(self, name):
        return getattr(time, name)


def start_on(dev, model, envs, is_up=lambda: False, **kw):
    """`_start_and_wait` in this process on a fake clock, with `envs` set.
    -> (error or None, the clock, starts of `model` the device saw)"""
    import tiinylib as t
    clock, saved = Clock(), dict(os.environ)
    os.environ.update({"TTT_LOAD_TIMEOUT": "5", **envs})
    real, t.time = t.time, clock
    try:
        err = None
        try:
            t.Device(dev.addr, "key-a", "test", "plain")._start_and_wait(model, is_up)
        except t.DeviceError as e:
            err = e
        return err, clock, len([p for p in dev.paths("/start") if urllib.parse.quote(model, safe="") in p])
    finally:
        t.time = real
        os.environ.clear()
        os.environ.update(saved)


def refusals():
    print("== only the named 409 is waited for ==")
    dev = FakeDevice(installed=[QIMG], errors={"/start": ""}).start()  # every start is a 500
    err, clock, starts = start_on(dev, QIMG, {"TTT_UNLOAD_WAIT": "30"})
    check("a 500 on start is not retried", err is not None and err.status == 500 and starts == 1, (err, starts))
    dev.stop()
    dev = FakeDevice(installed=[QIMG], nth={"/start": {1: 409}}).start()  # a 409 with another message
    err, clock, starts = start_on(dev, QIMG, {"TTT_UNLOAD_WAIT": "30"})
    check("a 409 that is not 'still unloading' fails at once: one start",
          err is not None and err.status == 409 and starts == 1 and not clock.sleeps, (err, starts, clock.sleeps))
    dev.stop()


def bad_env():
    print("== bad TTT_UNLOAD_WAIT and TTT_LOAD_POLL ==")
    for var in ("TTT_UNLOAD_WAIT", "TTT_LOAD_POLL"):
        for bad in ("abc", "-1", "0", "inf", "nan"):
            dev = FakeDevice(installed=[QIMG], unloading=3000).start()
            dev.busy[QIMG] = 3000
            try:
                err, clock, starts = start_on(dev, QIMG, {var: bad})
            except Exception as e:  # a traceback
                err, clock, starts = e, Clock(), 0
            dev.stop()
            waited = clock.now - 1000.0
            check("%s=%s: an error, no traceback, bounded (%d starts, %.0f s)" % (var, bad, starts, waited),
                  getattr(err, "status", None) == 409 and starts <= 700 and waited <= 1000
                  and all(s >= 1 for s in clock.sleeps[:starts]), (err, starts, clock.sleeps[:3]))
    dev = FakeDevice(installed=[QIMG]).start()
    dev.busy[QIMG] = 3000
    err, clock, starts = start_on(dev, QIMG, {"TTT_UNLOAD_WAIT": "inf"})
    dev.stop()
    check("TTT_UNLOAD_WAIT=inf does not wait for ever", starts <= 1, starts)
    dev = FakeDevice(installed=[QIMG]).start()
    dev.busy[QIMG] = 3000
    err, clock, starts = start_on(dev, QIMG, {"TTT_UNLOAD_WAIT": "30", "TTT_LOAD_POLL": "0"})
    dev.stop()
    check("poll 0 is floored at 1 s: 30 s of wait is at most 31 starts", 2 <= starts <= 31, starts)


def list_reply():
    print("== /models/running answers a list ==")
    import tiinylib as t
    dev = FakeDevice(installed=[QIMG], replies={"/api/v1/models/running": []}).start()
    try:
        got = t.Device(dev.addr, "key-a", "test", "plain").running()
    except t.DeviceError as e:
        got = e
    except Exception as e:
        got = "traceback: %r" % e
    dev.stop()
    check("a list reply is a clear DeviceError or a list, not a traceback",
          isinstance(got, (t.DeviceError, list)), got)


def long_id():
    print("== the 409 body is the real nested shape, and a long model id ==")
    long_id = "vendor/" + "x" * 130
    dev = FakeDevice(installed=[long_id], unloading=2).start()
    dev.busy[long_id] = 2
    err, clock, starts = start_on(dev, long_id, {"TTT_UNLOAD_WAIT": "30"}, is_up=lambda: True)
    dev.stop()
    check("a model id over 110 characters still gets the wait: 3 starts, no error",
          err is None and starts == 3, (err, starts))


def claims_and_note():
    print("== one change-ledger load per load, and a line when the wait starts ==")
    import io
    import tiinylib as t
    dev = FakeDevice(installed=[QIMG]).start()
    dev.busy[QIMG] = 3
    claims = []
    h = Home()
    real_claim = None
    import tiinychanges
    real_claim, tiinychanges.claim = tiinychanges.claim, lambda *a, **k: claims.append(a[:2])
    err_out, sys.stderr = sys.stderr, io.StringIO()
    try:
        err, clock, starts = start_on(dev, QIMG, {"TTT_UNLOAD_WAIT": "30", "TTT_CHANGES_DIR": h.root},
                                      is_up=lambda: True)
        said = sys.stderr.getvalue()
    finally:
        sys.stderr = err_out
        tiinychanges.claim = real_claim
    dev.stop()
    check("4 starts, 1 'load' claim", starts == 4 and claims == [("load", QIMG)], (starts, claims))
    check("one line says it waits", said.count("waiting for") == 1 and "unloading" in said, said)


GROUPS = {g.__name__: g for g in (dropped, twice, unloading, other, refusals, bad_env, list_reply, long_id, claims_and_note)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
