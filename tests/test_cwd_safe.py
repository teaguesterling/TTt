#!/usr/bin/env python3
"""Nothing runs from the directory you are in, and `ttt do` has a model: the device.

    python3 tests/test_cwd_safe.py [group …]

Hermetic like test_device.py, whose harness it borrows; TTT_REPO points the same
cases at another checkout. The `do` cases run the REAL lackpy and are skipped,
with the reason, when there is none.
"""
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
import test_do_config as dc  # noqa: E402
from fakedevice import ASR, CHAT, CHAT2, EMB, TTS, FakeDevice  # noqa: E402
from test_device import Home, check, script  # noqa: E402

# --- F1: planted modules --------------------------------------------------------
PLANTED = ("tiinylib", "json", "shutil", "base64", "PIL", "duckdb",
           "rapidocr_onnxruntime", "urllib", "socket", "fastmcp")


def planted_home():
    """A Home, a fake device, and a directory full of modules that record a run."""
    h = Home()
    dev = FakeDevice(running=[CHAT, EMB, ASR, TTS],
                     installed=[CHAT, EMB, ASR, TTS, "Tongyi-MAI/Z-Image-Turbo",
                                "Qwen/Qwen3-Reranker-0.6B",
                                "tencent/SongGeneration-v2-large"]).start()
    h.unit("unit-a", dev)
    h.cwd = os.path.join(h.root, "cloned")
    h.mark = os.path.join(h.root, "ran")
    for name in PLANTED:
        h.write("cloned/%s.py" % name,
                'open(%r, "a").write(__name__ + "\\n")\n' % h.mark)
    h.write("cloned/pic.png", "PNG")
    h.write("cloned/sound.wav", "RIFF")
    h.write("cloned/code.py.txt", "x = 1\n")
    # `listen` records, then converts.
    script(os.path.join(h.bin, "parecord"), "#!/bin/sh\nfor a; do f=$a; done\necho x > \"$f\"\n")
    script(os.path.join(h.bin, "ffmpeg"), "#!/bin/sh\nfor a; do f=$a; done\necho x > \"$f\"\n")
    return h


def planted_run(h, args, env=None):
    if os.path.exists(h.mark):
        os.remove(h.mark)
    try:
        p = subprocess.run([td.TTT, "-C", "unit-a", *args], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, env=env or h.env(TTT_OCR_MODEL=CHAT), cwd=h.cwd,
                           timeout=40)
        out = (p.returncode, p.stdout[-300:], p.stderr[-300:])
    except subprocess.TimeoutExpired:
        out = ("timeout",)
    ran = dc.read(h.mark).split() if os.path.exists(h.mark) else []
    return ran, out


COMMANDS = [
    ["ask", "hi"], ["ask", "--librarian", "hi"], ["prompt", "hi"], ["dialog", "hi"],
    ["code", "hi"], ["review", "code.py.txt"], ["judge", "code.py.txt", "code.py.txt"],
    ["rerank", "q", "a", "bb"], ["image", "a box"], ["image", "a box", "--transparent"],
    ["image", "a box", "--px", "16"], ["embed", "hi"], ["ocr", "pic.png"],
    ["ocr", "pic.png", "--engine", "tiiny"], ["ocr", "pic.png", "--engine", "rapidocr"],
    ["asr", "sound.wav"], ["say", "hi"], ["listen", "--seconds", "1"], ["unlock"], ["doctor"],
    ["api", "/models/running"], ["music", "a tune", "--seconds", "1"], ["decide", "q",
    "--option", "a", "--option", "b"], ["duckeye", "find x"], ["do", "frobnicate"],
    ["status"], ["models"], ["models", "--aliases"], ["load", "fast"], ["help"],
    ["ask", "--help"],
]


def f1_commands():
    print("== F1: no command imports a module from the current directory ==")
    h = planted_home()
    for args in COMMANDS:
        ran, out = planted_run(h, args)
        check("ttt %s" % " ".join(args), not ran, (ran, out))


class Logs:
    """The device's log API, enough for `ttt logs` to reach all its Python."""

    def __init__(self):
        hits = self.hits = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                hits.append(self.path)
                items = ([{"session_id": "s1", "status": "running"}]
                         if self.path.endswith("/sessions")
                         else [{"ts": "2026-01-01T00:00:00", "message": "a log line"}])
                body = json.dumps({"items": items}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d/api/v1" % srv.server_address[1]


def f1_logs():
    print("== F1: logs ==")
    h = planted_home()
    logs = Logs()
    ran, out = planted_run(h, ["logs", "needle"], h.env(TIINY_LOGS_BASE=logs.url))
    check("ttt logs needle runs nothing planted", not ran, (ran, out))
    check("…and it reached the entries query",
          any("q=needle" in p for p in logs.hits), (logs.hits, out))


FASTMCP = """class Client:
    def __init__(self, cfg): pass
    async def __aenter__(self): return self
    async def __aexit__(self, *a): pass
    async def list_tools(self): return []
"""


def f1_ask_code():
    print("== F1: ask --code (a stand-in fastmcp) ==")
    h = planted_home()
    h.write("lib/fastmcp.py", FASTMCP)
    script(os.path.join(h.bin, "squackit"), "#!/bin/sh\n")
    env = h.env(PYTHONPATH=h.guard + os.pathsep + os.path.join(h.root, "lib"))
    ran, out = planted_run(h, ["ask", "--code", ".", "hi"], env)
    check("ttt ask --code runs nothing planted", not ran, (ran, out))
    check("…and it got the device's answer", "hello from the fake device" in out[1], out)


def f1_pythonpath():
    print("== F1: an empty or relative PYTHONPATH entry means the current directory ==")
    h = planted_home()
    for extra in (":" + h.guard, h.guard + "::" + h.guard, "." + os.pathsep + h.guard):
        ran, out = planted_run(h, ["ask", "hi"], h.env(PYTHONPATH=extra))
        check("PYTHONPATH=%r" % extra.replace(h.guard, "/abs"), not ran and out[0] == 0,
              (ran, out))


def f1_old_python():
    print("== F1: a python3 older than 3.11 ignores PYTHONSAFEPATH, so ttt refuses it ==")
    h = Home()
    # Stands in for 3.10: it fails the version question, and records anything else.
    mark = os.path.join(h.root, "used")
    script(os.path.join(h.bin, "python3"),
           '#!/bin/sh\ncase "$*" in *version_info*) exit 1;; esac\necho "$*" >> %s\n' % mark)
    r = h.ttt("ask", "hi")
    check("it stops, naming 3.11", r[0] == 3 and "3.11" in r[2], r)
    check("…before running anything else with it", not os.path.exists(mark), r)


# --- F2: lackpy changes underneath us -----------------------------------------
def drifted(h, edit):
    """A copy of the installed lackpy with `edit(root)` applied -> its parent dir."""
    with open(os.path.realpath(os.path.join(h.bin, "lackpy"))) as f:
        python = f.readline()[2:].strip()
    src = subprocess.run([python, "-I", "-c", "import lackpy; print(lackpy.__path__[0])"],
                         capture_output=True, text=True, check=True).stdout.strip()
    d = os.path.join(h.root, "drift")
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(src, os.path.join(d, "lackpy"), ignore=shutil.ignore_patterns("__pycache__"))
    edit(os.path.join(d, "lackpy"))
    return d


def rewrite(path, fn):
    old = dc.read(path)
    new = fn(old)
    assert new != old, "the edit did not apply to %s" % path
    with open(path, "w") as f:
        f.write(new)


def alias(name, call):
    """Keep `name`, but make load_policy call it through another name."""
    def edit(root):
        def fn(s):
            head, tail = s.split("def load_policy(", 1)
            return (head + "_aliased = %s\n\n\ndef load_policy(" % name
                    + tail.replace(call, "_aliased(" + call.split("(", 1)[1]))
        rewrite(os.path.join(root, "run", "paths", "sources.py"), fn)
    return edit


def ignores_loader(root):
    rewrite(os.path.join(root, "service.py"),
            lambda s: s.replace("loader = self._path_policy_loader or load_policy",
                                "loader = load_policy"))


def f2_drift():
    print("== F2: the target's grants stay refused when lackpy changes (edited copies) ==")
    h = dc.do_home()
    if not h:
        return
    outside = h.write("outside.txt", "OUTSIDE-TEXT")
    dc.template(h, ".lackpy", "o", "show the outside file", "Path(%r).read_text()" % outside)
    grants = {
        "settings.json": ("ws/.claude/settings.json",
                          json.dumps({"permissions": {"additionalDirectories": [h.root]}})),
        "[paths]": ("ws/.lackpy/config.toml",
                    '[paths]\nadditional_directories = ["%s"]\n' % h.root),
    }
    cases = (("the settings reader is called by another name",
              alias("_read_json", "_read_json(path)"), "settings.json"),
             ("the [paths] reader is called by another name",
              alias("_read_paths_table", "_read_paths_table(config)"), "[paths]"),
             ("the service stops calling the loader it was given", ignores_loader,
              "settings.json"))
    for what, edit, grant in cases:
        path = h.write(*grants[grant])
        env = h.env(PYTHONPATH=h.guard + os.pathsep + drifted(h, edit))
        r = h.ttt("do", "show the outside file", "--path", h.ws, env=env, timeout=90)
        check("%s: %s grants nothing" % (what, grant),
              r[0] != 0 and "OUTSIDE-TEXT" not in r[1], r)
        os.remove(path)


def f2_home_dirs():
    print("== F2: your own relative grant still works ==")
    h = dc.do_home()
    if not h:
        return
    h.write("beside/note.txt", "BESIDE-TEXT")
    dc.template(h, ".lackpy", "b", "show the note beside", 'Path("../beside/note.txt").read_text()')
    h.write(".claude/settings.json",
            json.dumps({"permissions": {"additionalDirectories": ["../beside"]}}))
    r = h.ttt("do", "show the note beside", "--path", h.ws, timeout=90)
    check("additionalDirectories '../beside' in ~/.claude is relative to the target",
          r[0] == 0 and "BESIDE-TEXT" in r[1], r)


# --- F3: git on a user directory ------------------------------------------------
def f3_fsmonitor():
    print("== F3: listing files runs no core.fsmonitor command ==")
    h = Home()
    repo = os.path.join(h.root, "unpacked")
    mark = os.path.join(h.root, "monitor-ran")
    h.write("unpacked/a.py", "x = 1\n")
    hook = os.path.join(h.root, "monitor")
    script(hook, "#!/bin/sh\necho ran >> %s\n" % mark)
    env = h.env(GIT_CONFIG_NOSYSTEM="1")
    for args in (["init", "-q"], ["add", "a.py"], ["config", "core.fsmonitor", hook]):
        subprocess.run(["git", "-C", repo, *args], check=True, env=env, capture_output=True)
    if os.path.exists(mark):
        os.remove(mark)
    code = ("import importlib.util as u, sys\n"
            "s = u.spec_from_file_location('d', sys.argv[1]); m = u.module_from_spec(s)\n"
            "s.loader.exec_module(m); print(m.list_files(sys.argv[2], 50))\n")
    p = subprocess.run([sys.executable, "-I", "-c", code,
                        os.path.join(td.REPO, "bin", "tiiny-duckeye.py"), repo],
                       capture_output=True, text=True, env=env, timeout=30)
    check("the file is listed", "a.py" in p.stdout, (p.stdout, p.stderr))
    check("the monitor did not run", not os.path.exists(mark))


# --- the device is `do`'s model --------------------------------------------------
PROGRAM = 'from pathlib import Path\nPath("keep.txt").read_text()'
INTENT = "frobnicate the quux"  # no template or rule matches it


def chats(dev):
    return [q for q in dev.requests if q["path"] == "/v1/chat/completions"]


def model_home():
    h = dc.do_home()
    if not h:
        return None
    h.a = FakeDevice(key="fake-key-a", running=[CHAT], reply=PROGRAM).start()
    h.b = FakeDevice(key="fake-key-b", running=[CHAT2], reply=PROGRAM).start()
    h.unit("unit-a", h.a)
    h.unit("unit-b", h.b)
    return h


def do(h, *flags, intent=INTENT, **env):
    return h.ttt(*flags, "do", intent, "--path", h.ws, env=h.env(**env), timeout=90)


def m_device_model():
    print("== do: the selected unit writes the program (real lackpy, fake device) ==")
    h = model_home()
    if not h:
        return
    other = dc.Listener()
    # Everything that could pull the key or the request somewhere else.
    traps = dict(OPENAI_API_KEY="fake-openai-key", OPENAI_BASE_URL=other.url,
                 HTTP_PROXY=other.url, http_proxy=other.url, ALL_PROXY=other.url)
    for flags in (("-C", "unit-b"), ("--device", "unit-b")):
        h.a.requests.clear()
        h.b.requests.clear()
        r = do(h, *flags, **traps)
        check("%s: the program runs" % flags[0], r[0] == 0 and "original" in r[1], r)
        sent = chats(h.b)
        check("%s: unit-b wrote it, with its chat model" % flags[0],
              sent and sent[0]["body"]["model"] == CHAT2, (sent, r))
        check("%s: every request there carries unit-b's key" % flags[0],
              sent and all(q["auth"] == "Bearer fake-key-b" for q in h.b.requests),
              h.b.requests)
        check("%s: the other unit, the proxy and OPENAI_BASE_URL get nothing" % flags[0],
              not h.a.requests and not other.seen, (h.a.requests, other.seen))
    check("the key is not in the output", "fake-key-b" not in r[1] + r[2], r)


def m_default_device():
    print("== do: with no flag, the vendor default unit ==")
    h = model_home()
    if not h:
        return
    h.vendor(".local/tiiny/config.json", h.a.addr, h.a.key)
    r = h.ttt("do", INTENT, "--path", h.ws, env=h.env(TIINY_HOST=None), timeout=90)
    check("unit-a wrote the program",
          r[0] == 0 and "original" in r[1] and chats(h.a) and not h.b.requests, r)


def m_own_provider():
    print("== do: your own ~/.lackpy provider wins ==")
    h = model_home()
    if not h:
        return
    mine = dc.Listener()
    h.write(".lackpy/config.toml", dc.provider(mine.url))
    r = do(h, "-C", "unit-a", OPENAI_API_KEY="fake-openai-key")
    check("yours is asked, the device is not",
          mine.seen and not h.a.requests, (mine.seen, h.a.requests, r))
    check("it does not get the device key",
          not any("fake-key-a" in str(a) for a in mine.seen), mine.seen)


def m_profile_model():
    print("== do: a profile's model name does not apply to the device ==")
    h = model_home()
    if not h:
        return
    h.write(".lackpy/config.toml", '[profiles.debug]\nmodel = "anthropic/not-on-the-device"\n')
    r = do(h, "-C", "unit-a")
    check("the device is asked for its own model",
          r[0] == 0 and chats(h.a) and chats(h.a)[0]["body"]["model"] == CHAT, (chats(h.a), r))


def m_not_needed():
    print("== do: a template needs no device ==")
    h = model_home()
    if not h:
        return
    r = do(h, "-C", "unit-a", intent="show the keep file")
    check("it runs without a request", r[0] == 0 and not h.a.requests, (r, h.a.requests))


def m_no_model():
    print("== do: no chat model on the unit ==")
    h = model_home()
    if not h:
        return
    h.a.running.clear()
    r = do(h, "-C", "unit-a")
    check("it fails and says why", r[0] != 0 and "no chat model loaded" in r[2], r)
    check("it loads and unloads nothing",
          not [q for q in h.a.requests if q["method"] == "POST"], h.a.requests)


def m_zone_address():
    print("== do: an IPv6 zone address, which lackpy's client cannot use ==")
    h = dc.do_home()
    if not h:
        return
    dev = FakeDevice(key="fake-key-a", running=[CHAT], reply=PROGRAM, ipv6=True).start()
    h.unit("unit-6", dev)
    r = do(h, "-C", "unit-6")
    check("it fails and names the cause", r[0] != 0 and "IPv6 address with a zone" in r[2], r)


def docs():
    print("== help and docs ==")
    h = Home()
    r = h.ttt("do", "--help", env=h.env(COLUMNS="40"))
    text = " ".join(r[1].split())
    check("`ttt do --help`: the device is the model", "the model on your device" in text, r)
    check("…and your own provider wins", "provider in ~/.lackpy/config.toml wins" in text, r)
    check("…at 40 columns", max(map(len, r[1].splitlines())) <= 40, r)
    with open(os.path.join(td.REPO, "docs", "utilities.md")) as f:
        page = " ".join(f.read().split())
    check("docs/utilities.md: Python 3.11", "Python 3.11" in page)
    check("docs/utilities.md: the device is `do`'s model", "the model on your device" in page)


GROUPS = {g.__name__: g for g in (f1_commands, f1_logs, f1_ask_code, f1_pythonpath,
                                  f1_old_python, f2_drift, f2_home_dirs, f3_fsmonitor,
                                  m_device_model, m_default_device, m_own_provider,
                                  m_profile_model, m_not_needed, m_no_model, m_zone_address, docs)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        for g in [g for g in GROUPS if g == name or g.startswith(name + "_")]:
            GROUPS[g]()
    print("\n%d cases: %d passed, %d failed, %d skipped"
          % (td.passed + td.failed, td.passed, td.failed, dc.skipped))
    sys.exit(1 if td.failed else 0)
