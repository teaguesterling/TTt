#!/usr/bin/env python3
"""The shell scripts you run by hand import nothing from the current directory,
and `ttt do` shows a result when the program ends in an assignment.

    python3 tests/test_scripts_safe.py [group …]

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout. The `do` cases run the REAL lackpy and are skipped,
with the reason, when there is none.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_cwd_safe as cs  # noqa: E402
import test_device as td  # noqa: E402
import test_do_config as dc  # noqa: E402
from fakedevice import CHAT, EMB, FakeDevice  # noqa: E402
from test_device import Home, check, script  # noqa: E402


def planted(h):
    """A directory whose json.py records that it ran, and what key it could see."""
    h.cwd = os.path.join(h.root, "cloned")
    h.mark = os.path.join(h.root, "ran")
    h.write("cloned/json.py", 'import os\nopen(%r, "a").write('
            'os.environ.get("TIINY_AUTH_KEY", "-") + "\\n")\n' % h.mark)


def run(h, path, *args, env, timeout=40):
    if os.path.exists(h.mark):
        os.remove(h.mark)
    try:
        p = subprocess.run([os.path.join(td.REPO, path), *args], capture_output=True,
                           text=True, stdin=subprocess.DEVNULL, env=env, cwd=h.cwd,
                           timeout=timeout)
        return p.returncode, p.stdout[-600:], p.stderr[-600:]
    except subprocess.TimeoutExpired as e:
        return "timeout", str(e.stdout)[-600:], ""


def device_home(**knobs):
    h = Home()
    dev = FakeDevice(running=[CHAT, EMB], **knobs).start()
    planted(h)
    env = h.env(TIINY_HOST=None, TIINY_IP=dev.addr, TIINY_AUTH_KEY=dev.key)
    return h, dev, env


def unlock():
    print("== tiiny-unlock.sh ==")
    for locked in (False, True):
        h, dev, env = device_home(locked=locked)
        r = run(h, "bin/tiiny-unlock.sh", env=env)
        state = "locked" if locked else "unlocked"
        check("%s unit: the planted json.py does not run" % state, not os.path.exists(h.mark), r)
        check("%s unit: it still works" % state, r[0] == 0 and "unlocked" in r[1], r)


def import_model():
    print("== tiiny-import-model.sh ==")
    h, dev, env = device_home()
    r = run(h, "bin/tiiny-import-model.sh", "https://example.invalid/org/model",
            "--inspect-only", env=env)
    check("the planted json.py does not run", not os.path.exists(h.mark), r)
    check("it reaches the unit", any("import/inspect" in p for p in dev.paths()), (r, dev.paths()))


def watchdog():
    print("== tiiny-embedder-watchdog.sh, on a machine without jq ==")
    h, dev, env = device_home()
    # A PATH with what the script needs and no jq.
    tools = os.path.join(h.root, "tools")
    os.makedirs(tools)
    for name in ("bash", "env", "date", "tr", "sed", "sleep", "curl", "python3"):
        os.symlink(shutil.which(name, path=env["PATH"]), os.path.join(tools, name))
    env.update(PATH=tools, TIINY_MGMT="http://%s/api/v1" % dev.addr,
               TIINY_EMBED_URL="http://%s/nothing-here" % dev.addr, TIINY_TOKEN=dev.key,
               WD_INTERVAL="30", WD_FAILMAX="1", WD_SETTLE="0", WD_COOLDOWN="0",
               WD_RECOVER_TRIES="1", WD_RECOVER_WAIT="0")
    r = run(h, "bin/tiiny-embedder-watchdog.sh", env=env, timeout=8)
    check("the planted json.py does not run", not os.path.exists(h.mark), r)
    check("it got as far as listing the models", any("models/running" in p for p in dev.paths()),
          (r, dev.paths()))
    check("…and read them with python3", "stopped " + CHAT in r[1], r)


def woollamad():
    print("== woollamad-run.sh ==")
    h, dev, env = device_home()
    env.update(WOOLLAMAD_BIN=shutil.which("true"), TIINY_API_KEY=dev.key,
               PYTHONPATH="." + os.pathsep + h.guard)  # "." is the current directory
    r = run(h, "bin/woollamad-run.sh", env=env)
    check("the planted json.py does not run", not os.path.exists(h.mark), r)
    check("it starts the daemon", r[0] == 0, r)


def build_native():
    print("== build-native-linux.sh, with stand-ins for npm, npx and unzip ==")
    h = Home()
    planted(h)
    h.write("vendor/resources/app.asar", "asar")
    h.write("vendor/resources/app.asar.unpacked/node_modules/x/f", "x")
    os.makedirs(os.path.join(h.root, "out", "tiinyos-linux"))
    script(os.path.join(h.root, "out", "tiinyos-linux", "electron"), "#!/bin/sh\nexit 1\n")
    script(os.path.join(h.bin, "unzip"), "#!/bin/sh\nexit 1\n")
    script(os.path.join(h.bin, "npm"), "#!/bin/sh\nmkdir -p node_modules/@img/colour\n")
    script(os.path.join(h.bin, "npx"),
           '#!/bin/sh\ncase "$3" in\n extract) mkdir -p "$5";;\n'
           ' pack) echo a > "$5"; mkdir -p "$5.unpacked";;\nesac\n')
    r = run(h, "launcher/build-native-linux.sh", "--src", os.path.join(h.root, "vendor"),
            "--target", os.path.join(h.root, "out"), env=h.env())
    check("the planted json.py does not run", not os.path.exists(h.mark), r)
    check("it got to the checks", "@img/colour pinned" in r[1], r)


# Each script that starts Python, with arguments that do no harm if it goes on.
OLD = (("bin/tiiny-unlock.sh",), ("bin/tiiny-import-model.sh", "x", "--inspect-only"),
       ("bin/woollamad-run.sh",), ("launcher/tiiny-native.sh", "status"),
       ("launcher/build-native-linux.sh", "--help"))


def old_python():
    print("== a python3 older than 3.11 is refused ==")
    h = Home()
    planted(h)
    used = os.path.join(h.root, "used")
    script(os.path.join(h.bin, "python3"),
           '#!/bin/sh\ncase "$*" in *version_info*) exit 1;; esac\necho "$*" >> %s\n' % used)
    for cmd in OLD:
        r = run(h, *cmd, env=h.env())
        check("%s stops, naming 3.11" % cmd[0],
              r[0] == 3 and "3.11" in r[2] and not os.path.exists(used), r)


def symlinked():
    print("== tiiny-native.sh through a symlink still finds pysafe.sh ==")
    h = Home()
    planted(h)
    link = os.path.join(h.root, "tiiny-native")
    os.symlink(os.path.join(td.REPO, "launcher", "tiiny-native.sh"), link)
    r = run(h, link, "status", env=h.env())
    check("it starts", r[0] == 0 and "status" in r[1], r)


# --- do: the program ends in an assignment ----------------------------------------
ASSIGNS = ('from pathlib import Path\n'
           'def names():\n    return [Path("keep.txt").read_text()]\n')


def do_assignment():
    print("== do: a program that ends in an assignment (real lackpy, fake device) ==")
    h = cs.model_home()
    if not h:
        return
    for label, last in (("name = value", "result = names()"),
                        ("annotated", "result: list = names()")):
        h.a.reply = ASSIGNS + last
        r = cs.do(h, "-C", "unit-a")
        check("%s: the value is shown" % label, r[0] == 0 and "original" in r[1]
              and "null" not in r[1], r)
    # Nothing to pick: two names, so it stays null rather than a guess.
    h.a.reply = ASSIGNS + "a, b = 1, 2"
    r = cs.do(h, "-C", "unit-a")
    check("two names assigned: no value is made up", r[0] == 0 and "null" in r[1], r)


def docs():
    print("== help and docs ==")
    h = Home()
    r = h.ttt("do", "--help", env=h.env(COLUMNS="40"))
    text = " ".join(r[1].split())
    check("`ttt do --help` names the provider kinds that win",
          "woollama" in text and "cascade" in text, r)
    check("…and that the request is plain HTTP", "plain HTTP" in text, r)
    check("…at 40 columns", max(map(len, r[1].splitlines())) <= 40, r)


GROUPS = {g.__name__: g for g in (unlock, import_model, watchdog, woollamad, build_native,
                                  old_python, symlinked,
                                  do_assignment, docs)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, dc.skipped))
    sys.exit(1 if td.failed else 0)
