#!/usr/bin/env python3
"""`image` tries once more when the device drops the image model before the picture is done.

    python3 tests/test_image_retry.py [group …]

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout.
"""
import os
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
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


GROUPS = {g.__name__: g for g in (dropped, twice, unloading, other)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, 0 skipped"
          % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
