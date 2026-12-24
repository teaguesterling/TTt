#!/usr/bin/env python3
"""The PR #7 review findings, and `image` on a device with no room for it.

    python3 tests/test_2b_fix.py [group …]

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout. The `do` cases run the REAL lackpy (from PATH, or
TTT_TEST_LACKPY) and are skipped, with the reason, when there is none.
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
from fakedevice import CHAT, EMB, RERANK, FakeDevice  # noqa: E402
from test_device import Home, check  # noqa: E402
from test_phase2b import QIMG, dead_address, vendor_painter  # noqa: E402

skipped = 0
REPO = os.environ.get("TTT_REPO") or os.path.dirname(HERE)


def template(h, name, pattern, program):
    """A lackpy template: the deterministic tier, so no model is needed."""
    os.makedirs(os.path.join(h.root, ".lackpy", "templates"), exist_ok=True)
    h.write(".lackpy/templates/%s.tmpl" % name,
            '---\nname: %s\npattern: "%s"\n---\nfrom pathlib import Path\n%s\n'
            % (name, pattern, program))


def f1_do_read_only():
    global skipped
    print("== F1: `do` is read-only (real lackpy) ==")
    lackpy = os.environ.get("TTT_TEST_LACKPY") or shutil.which("lackpy")
    if not lackpy or not os.access(lackpy, os.X_OK):
        skipped += 1
        print("  SKIP  no lackpy on PATH or in TTT_TEST_LACKPY")
        return
    h = Home()
    os.symlink(os.path.realpath(lackpy), os.path.join(h.bin, "lackpy"))
    template(h, "over", "overwrite the keep file", 'Path("keep.txt").write_text("overwritten")')
    template(h, "make", "make a new file", 'Path("new.txt").write_text("x")')
    template(h, "read", "show the keep file", 'Path("keep.txt").read_text()')
    template(h, "gone", "show a missing file", 'Path("no-such.txt").read_text()')
    ws = os.path.join(h.root, "ws")
    os.makedirs(ws)
    keep = h.write("ws/keep.txt", "original")

    def do(intent):
        return h.ttt("do", intent, "--path", ws, timeout=90)

    r = do("show the keep file")
    check("a read works", r[0] == 0 and "original" in r[1], r)
    r = do("overwrite the keep file")
    check("a program that overwrites a file is refused",
          r[0] != 0 and "read-only" in r[1] + r[2], r)
    check("…and the file is unchanged", open(keep).read() == "original", open(keep).read())
    r = do("make a new file")
    check("a program that creates a file is refused, and there is no file",
          r[0] != 0 and not os.path.exists(os.path.join(ws, "new.txt")), r)
    h.write(".lackpy/config.toml", '[profile]\ndefault = "w"\n[profiles.w]\n'
            'policy = { read_only = false }\n')
    r = do("overwrite the keep file")
    check("a profile of yours that allows writes does not override it",
          r[0] != 0 and open(keep).read() == "original", r)
    os.remove(os.path.join(h.root, ".lackpy", "config.toml"))
    r = do("show a missing file")
    check("a run that fails exits non-zero with its reason",
          r[0] != 0 and "no-such.txt" in r[2] and "Traceback" not in r[2], r)


def f1_help():
    print("== F1: help and docs say `do` is read-only ==")
    h = Home()
    r = h.ttt("do", "--help")
    check("`ttt do --help` says read-only", r[0] == 0 and "read-only" in r[1], r)
    r = h.ttt("help")
    # Plan C: `do` will move to a plugin, so the index no longer has a line for it.
    # A `do` line that came back would have to say read-only again.
    check("`ttt help` has no `do` line, or the line says read-only",
          all("read-only" in ln for ln in r[1].splitlines() if ln.split()[:1] == ["do"]), r)
    for doc in ("README.md", "docs/index.md", "docs/utilities.md"):
        lines = [ln for ln in open(os.path.join(REPO, doc)) if ln.startswith("ttt do ")]
        check("%s says read-only" % doc, lines and all("read-only" in ln for ln in lines), lines)


def f2_rerank():
    print("== F2: `rerank` with management down ranks with a prompt ==")
    h = Home()
    dev = FakeDevice(running=[CHAT], installed=[CHAT, RERANK], reply="2,1").start()
    env = dict(h.legacy(dev), TIINY_MGMT="http://%s/api/v1" % dead_address())
    r = h.ttt("rerank", "q", "first", "second", env=env)
    check("it ranks with a prompt to the chat model",
          r[0] == 0 and r[1].split() == ["1.", "second", "2.", "first"], r)
    check("…and says the installed models could not be listed",
          "could not list" in r[2] and "prompt" in r[2], r)
    r = h.ttt("rerank", "q", "first", "second", "--model", RERANK, env=env)
    check("with --model it still fails rather than using another model",
          r[0] != 0 and "cannot reach" in r[2] and not r[1], r)


def f3_config_example():
    print("== F3: no setting that nothing reads ==")
    text = open(os.path.join(REPO, "deploy", "ttt.config.example")).read()
    check("the example no longer offers TIIBRARIAN_CORPUS", "TIIBRARIAN_CORPUS" not in text)


def image_run(npu, *extra, mode="ok", running=(CHAT,)):
    h = Home()
    dev = FakeDevice(running=list(running), installed=[CHAT, EMB, QIMG], npu=npu).start()
    h.unit("unit-a", dev)
    vendor_painter(h, mode)
    out = os.path.join(h.root, "apple.png")
    r = h.ttt("-C", "unit-a", "image", "a red apple", "--out", out, *extra)
    return dev, r, os.path.exists(out)


TIGHT = {CHAT: 49, QIMG: 62}


def g_restore():
    print("== G: an image model that does not fit: say so, then with -R put the chat model back ==")
    dev, r, made = image_run(TIGHT, "-R")
    said = [ln for ln in r[2].splitlines() if "unload" in ln and CHAT in ln]
    check("before loading, it names the model that will be unloaded and the NPU figures",
          said and "62%" in said[0] and r[2].index(said[0]) < r[2].index("generating"), r)
    check("it never claims the chat model stays", "does not evict" not in r[2], r)
    check("the picture is written", r[0] == 0 and made, r)
    check("afterwards the chat model is loaded and the image model is not",
          dev.running == [CHAT], dev.running)
    check("…and it reports both",
          "unloaded " + QIMG in r[2] and "loaded %s again" % CHAT in r[2], r)


def g_keep():
    print("== G: --keep leaves the image model loaded ==")
    dev, r, made = image_run(TIGHT, "--keep")
    check("the image model stays, the chat model is not reloaded",
          r[0] == 0 and made and dev.running == [QIMG], (dev.running, r))
    check("…and it says how to get the chat model back", "ttt -C unit-a load " + CHAT in r[2], r)


def g_failed_render():
    print("== G: a failed render with -R still puts the chat model back ==")
    dev, r, made = image_run(TIGHT, "-R", mode="fail")
    check("it fails, and the chat model is loaded again",
          r[0] != 0 and not made and dev.running == [CHAT], (dev.running, r))


def g_fits():
    print("== G: an image model that fits unloads nothing ==")
    dev, r, made = image_run({CHAT: 20, QIMG: 30})
    check("both stay loaded; nothing is stopped",
          r[0] == 0 and made and dev.running == [CHAT, QIMG] and not dev.paths("/stop"),
          (dev.running, r))
    check("…and it says nothing about unloading",
          "unload" not in r[2] and "does not evict" not in r[2], r)


def note_key():
    print("== note: `image --help` says whose key the vendor CLI uses ==")
    r = Home().ttt("image", "--help")
    text = " ".join(r[1].split())
    check("it says the vendor config's key is used, not TIINY_AUTH_KEY",
          r[0] == 0 and "TIINY_AUTH_KEY" in text and "vendor config" in text, r)
    check("it documents --restore", "--restore" in r[1], r)


GROUPS = {g.__name__: g for g in (f1_do_read_only, f1_help, f2_rerank, f3_config_example,
                                  g_restore, g_keep, g_failed_render, g_fits, note_key)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        for g in [g for g in GROUPS if g == name or g.startswith(name + "_")]:
            GROUPS[g]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, skipped))
    sys.exit(1 if td.failed else 0)
