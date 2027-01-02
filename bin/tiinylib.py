#!/usr/bin/env python3
"""tiinylib — the one way TTt reaches a Tiiny device. Stdlib only.

Which device, in order:

1. `--config <path|name>` (TTT_SELECT_CONFIG): a vendor config file, or a name
   meaning ~/.local/tiiny/<name>.json.
2. `--device <name>` / TTT_DEVICE: a [[device]] in ttt/devices.toml under
   $XDG_CONFIG_HOME (default: .config in $HOME), else ~/.local/tiiny/<name>.json.
3. Neither: the vendor CLI's default ~/.local/tiiny/config.json, for the key AND
   the address. An explicit TIINY_IP or TIINY_HOST overrides the address; the
   *.tiiny bridge is only used when that file has none.

A selected device supplies the address and the key together. The key comes from
`tiiny --config <file> auth key`; TIINY_AUTH_KEY overrides it. Two candidates
and no setting is an error.

Every failure is a DeviceError whose message names the cause: a rejected key (and
for which device), a locked /data, an unreachable device. Inference requests to
one device take turns through a lock file; the device serves one at a time.

Shell callers:  tiinylib.py shell-env | key | require-model WHO
                tiinylib.py require-installed WHO MODEL
                tiinylib.py resolve-model WHO NAME | aliases
                tiinylib.py start WHO MODEL    load, without the vendor CLI
                tiinylib.py tiiny ARGS…    the vendor CLI, for a selected device
                tiinylib.py manage ARGS…   the same, for ttt status/models/load…
"""
import contextlib
import dataclasses
import fcntl
import glob
import ipaddress
import json
import os
import re
import shlex
import socket
import subprocess
import sys
import threading
import time
import urllib.parse

VENDOR_DIR = "~/.local/tiiny"
VENDOR_DEFAULT = "~/.local/tiiny/config.json"
KEY_LINE = "API Credentials:"
# Models that sit beside the chat model instead of replacing it.
SERVICE_RE = re.compile(
    r"embed|rerank|asr|whisper|parakeet|tts|supertonic|kokoro|voxcpm|vibevoice|omnivoice|"
    r"songgeneration|ace-step|foundation-1|z-image|qwen-image|flux|hidream|ernie-image|"
    r"hunyuan3d|trellis|vllm-sr/d3", re.IGNORECASE)
NO_CHAT_MODEL = "no chat model loaded — run 'ttt load fast'"

# What each role means, best first: the first one installed on the device wins.
# The Qwen3-30B family comes last: it has failed to serve on a unit.
_Q36, _Q36T = "Qwen/Qwen3.6-35B-A3B", "Qwen/Qwen3.6-35B-A3B-Turbo"
_Q4 = "Qwen/Qwen4-35B-A3B"
_GEMMA = "google/gemma-4-26B-A4B-it"
# The small models, best first: `fast` loads the first one installed, and uses one that is
# loaded. The general instruct defaults: `fast` uses one that is loaded, and `default` names it.
SMALL = ("Qwen/Qwen3-8B", "Qwen/Qwen3-4B-Instruct-2507")
DEFAULTS = (_Q4, _Q36T, _GEMMA)
ROLES = {
    # After the small models, the rest only serve a device that has none of them.
    "fast": SMALL + DEFAULTS + ("openai/gpt-oss-20b", "zai-org/GLM-4.7-Flash",
                                "Qwen/Qwen3-30B-A3B-Instruct"),
    "default": DEFAULTS,  # `-m default` is the loaded one: see Device.resolve_model
    "smart": (_Q36, _Q36T, "Qwen/Qwen3.8-27B", _GEMMA, "openai/gpt-oss-20b",
              "Qwen/Qwen3-30B-A3B-Thinking"),
    "coder": (_Q4, _Q36T, "ornith-ai/Ornith-1.5-35B-A3B-Turbo", _Q36, "Qwen/Qwen3.8-27B",
              "Qwen/Qwen3-Coder-30B-A3B-Instruct-Turbo", "Qwen/Qwen3-Coder-30B-A3B-Instruct"),
    "embed": ("Qwen/Qwen3-Embedding-0.6B", "Qwen/Qwen3-Embedding-4b",
              "Qwen/Qwen3-Embedding-8b"),
    "rerank": ("Qwen/Qwen3-Reranker-0.6B", "Qwen/Qwen3-Reranker-4b",
               "Qwen/Qwen3-Reranker-8b", "tencent/R3-rerank-0.6b"),
    # Chat models that read images: `ocr` talks to them over the chat route.
    "ocr": (_Q4, _Q36T, _GEMMA, _Q36),
    "image": ("Tongyi-MAI/Z-Image-Turbo", "abenzerps/Qwen-Image-2.1-Uncensored-Quantized",
              "baidu/ERNIE-Image-Turbo", "black-forest-labs/FLUX.2-klein-4B"),
    "tts": ("Supertone/supertonic-3", "hexgrad/Kokoro-82M"),
    "asr": ("Qwen/Qwen3-ASR-1.7B", "nvidia/Parakeet-TDT-0.6B-V3",
            "openai/Whisper-large-v3-turbo", "FunAudioLLM/Fun-ASR-Nano"),
    "music": ("tencent/SongGeneration-v2-large",),
    # Decision models, smallest first: `classify` talks to /v1/systemone.
    "classify": ("vllm-sr/d3-lite", "vllm-sr/d3-edge", "vllm-sr/d3-flash", "vllm-sr/d3"),
    # Older alias names, kept so they still work.
    "35b": (_Q36, _Q36T),
    "small": SMALL,
}
# The voices of Supertone/supertonic-3, the first choice for `tts`. Another TTS
# model has its own; the device refuses a voice the loaded model does not have.
VOICES = ("F1", "F2", "F3", "F4", "F5", "M1", "M2", "M3", "M4", "M5")
# The chat roles a device's `chat = "model id"` line in devices.toml puts first.
CHAT_ROLES = ("fast", "coder", "ocr")
LISTED_ROLES = ("fast", "smart", "coder", "embed", "rerank", "ocr", "image", "tts", "asr",
                "music", "classify", "35b", "small")
SAME_AS = {"instruct": "fast", "thinking": "smart", "voice": "tts", "speech": "asr"}


def flag_env(name):
    """A yes-or-no setting from the environment; unset is no."""
    word = (os.environ.get(name) or "").strip().lower()
    if word in ("1", "true", "yes", "on"):
        return True
    if word in ("", "0", "false", "no", "off"):
        return False
    raise DeviceError("%s must be 1 or 0, not '%s'" % (name, word), "config")


def restore_wanted():
    """TTT_RESTORE as a yes or no. `-R` sets it to 1 and `--keep` to 0."""
    return flag_env("TTT_RESTORE")


def _quiet(name):
    try:
        return flag_env(name)
    except DeviceError:
        return False  # bin/ttt refuses a bad value; a bare helper just speaks


def note(text):
    """Progress or a confirmation, for a command that still succeeds. -q hides it."""
    if not _quiet("TTT_QUIET"):
        print(text, file=sys.stderr, flush=True)


def warn(text):
    """The result can differ from what was asked. -q does not hide it."""
    print(text, file=sys.stderr, flush=True)


def max_tokens(default):
    """The limit of an answer: --max-tokens, else the setting chat.max_tokens, else `default`."""
    given = os.environ.get("TTT_MAX_TOKENS")
    return int(given) if given else default


def fit_tokens(default, floor, chars):
    """The limit of an answer beside a prompt of `chars` characters: both must fit
    the 32K context. A limit that the person gave is never raised to `floor`."""
    room = 31000 - chars // 4
    if os.environ.get("TTT_MAX_TOKENS"):
        return max(1, min(max_tokens(default), room))
    return max(floor, min(default, room))


CUT_CODE = 4      # the exit code of a command whose answer the limit cut
CUT = False       # this run had such an answer, and the level asks for the code


def cutoff():
    """What a cut answer does: ok, warn, error (the default) or fail. See --cutoff."""
    level = os.environ.get("TTT_CUTOFF", "")
    return level if level in ("ok", "warn", "error", "fail") else "error"


def cut_warning(limit):
    """An answer that the limit cut: the one line (-q hides it), and the mark for the exit code."""
    global CUT
    level = cutoff()
    if level == "ok":
        return
    cmd = os.environ.get("TTT_CMD")
    note("ttt%s: the answer stops at the limit of %d tokens. Give more with --max-tokens."
         % (" " + cmd if cmd else "", limit))
    CUT = level in ("error", "fail")


def cut_exit():
    """End with CUT_CODE when this run had a cut answer and the level asks for the code."""
    if CUT:
        sys.stdout.flush()
        sys.exit(CUT_CODE)


def trace(text):
    """What -v shows. Never a key, a header value or a body."""
    if _quiet("TTT_VERBOSE"):
        print("ttt: " + text, file=sys.stderr, flush=True)


def user_aliases():
    """Every name in the user's ttt/models file, for completion."""
    path = os.environ.get("TTT_MODELS") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or _expand("~/.config"), "ttt/models")
    names = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                key, eq, value = line.split("#", 1)[0].partition("=")
                if eq and key.strip() and value.strip():
                    names.append(key.strip())
    except OSError:
        pass
    return names


def user_alias(name):
    """The user's own `alias = model id` line in ttt/models, or ""."""
    path = os.environ.get("TTT_MODELS") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or _expand("~/.config"), "ttt/models")
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                key, eq, value = line.split("#", 1)[0].partition("=")
                if eq and key.strip() == name and value.strip():
                    return value.strip()
    except OSError:
        pass
    return ""


def is_role(name):
    return SAME_AS.get(name, name) in ROLES


OPENER = None


def _net():
    """The opener for every request; the HTTP modules load here, on the first one.

    They cost about a third of this module's import, and a helper that only
    resolves the device or completes a word sends no request.
    No proxy and no cross-host redirect: the key goes to the device and nowhere else.
    """
    global OPENER, http, urllib
    if OPENER is None:
        import http.client
        import urllib.error
        import urllib.request

        class _SameHostRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                if (urllib.parse.urlsplit(newurl).netloc
                        != urllib.parse.urlsplit(req.full_url).netloc):
                    return None  # urllib then raises HTTPError for the 3xx
                return super().redirect_request(req, fp, code, msg, headers, newurl)

        OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _SameHostRedirect)
    return OPENER


def helper(file):
    """A helper beside this file as a module (the file names have a dash)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        file[:-3].replace("-", "_"), os.path.join(os.path.dirname(os.path.abspath(__file__)), file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def names():
    """bin/tiiny-names.py as a module."""
    return helper("tiiny-names.py")


def with_agent(messages):
    """`messages` with the -A agent's body as the first part of the system message.
    bin/ttt names the agent file in TTT_SYSTEM_FILE; without one, nothing changes."""
    path = os.environ.get("TTT_SYSTEM_FILE")
    if not path:
        return messages
    body = names().split_agent(path)[1].strip()
    if not body:
        return messages
    if messages and messages[0].get("role") == "system":
        own = messages[0].get("content") or ""
        return [dict(messages[0], content=body + "\n\n" + own)] + list(messages[1:])
    return [{"role": "system", "content": body}] + list(messages)


def fill_template(text):
    """`text` where the -T template says {{input}}; with no placeholder, the
    template, a blank line, the text. bin/ttt names the file in TTT_TEMPLATE_FILE."""
    path = os.environ.get("TTT_TEMPLATE_FILE")
    if not path:
        return text
    with open(path, encoding="utf-8") as f:
        template = f.read().rstrip("\n")
    full = template.replace("{{input}}", text)
    return full if full != template else template + "\n\n" + text


def printable(text):
    """Replace control characters, so device or model text cannot drive the terminal."""
    return re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", text)


PICTURES = {"png": "png", "jpg": "jpeg", "jpeg": "jpeg", "webp": "webp", "gif": "gif", "bmp": "bmp"}


def picture_kind(path):
    """The image type that the ending of a file name means, or "": not a picture."""
    return PICTURES.get(os.path.splitext(path)[1].lower().lstrip("."), "")


def picture_matches(path, head):
    """Do the first bytes of a file fit the picture type of its name?"""
    kind = picture_kind(path)
    if kind == "png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if kind == "jpeg":
        return head.startswith(b"\xff\xd8\xff")
    if kind == "gif":
        return head.startswith((b"GIF87a", b"GIF89a"))
    if kind == "webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if kind == "bmp":
        return head.startswith(b"BM")
    return True


class Changed(Exception):
    """A file that was checked is not that file now."""


def identity(st):
    """What the first read records of a file, and the second read compares: size, device, inode, mtime."""
    return [st.st_size, st.st_dev, st.st_ino, st.st_mtime_ns]


def open_regular(path, ident=None):
    """The open file of a regular file, and its stat. O_NONBLOCK: a FIFO that took the file's place
    cannot hang us. ident: what the check saw (identity); another file is Changed."""
    import stat
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError as e:
        if ident is None:
            raise
        raise Changed("%s changed since it was checked (%s)" % (printable(path), e.strerror)) from None
    st = os.fstat(fd)
    if ident is not None and (not stat.S_ISREG(st.st_mode) or identity(st) != list(ident)):
        os.close(fd)
        raise Changed("%s changed since it was checked" % printable(path))
    if not stat.S_ISREG(st.st_mode):
        os.close(fd)
        raise OSError(22, "not a regular file")
    return os.fdopen(fd, "rb"), st


def data_url(path, kind="", ident=None):
    """The data URL of a picture file. kind: the image type; by default the one of the file name.
    ident: what the check saw; a file that is not that file now is Changed."""
    import base64
    f, _ = open_regular(path, ident)
    with f:
        data = base64.b64encode(f.read()).decode()
    return "data:image/%s;base64,%s" % (kind or picture_kind(path), data)


def attached_pictures():
    """The pictures of --attach and @path for this call (bin/ttt checked them)."""
    if os.environ.get("TTT_PICTURES") != "1":
        return []
    return [p for p in json.loads(os.environ.get("TTT_ATTACH") or "[]") if picture_kind(p)]


def with_pictures(text):
    """The content of a user message: the text, or the text and each attached picture."""
    parts = []
    sizes = dict(zip(json.loads(os.environ.get("TTT_ATTACH") or "[]"), json.loads(os.environ.get("TTT_ATTACH_SIZES") or "[]")))
    for path in attached_pictures():
        try:
            parts.append({"type": "image_url", "image_url": {"url": data_url(path, ident=sizes.get(path))}})
        except Changed as e:
            print("ttt: --attach: %s" % e, file=sys.stderr)
            sys.exit(2)
        except OSError as e:
            raise DeviceError("cannot read the picture %s: %s" % (printable(path), e.strerror), "config") from None
    return [{"type": "text", "text": text}] + parts if parts else text


def is_service_model(model):
    return bool(SERVICE_RE.search(model))
DEVICES_TOML = "ttt/devices.toml"


UNLOAD_WAIT = 120  # seconds a start waits for the device to finish unloading that model
UNLOAD_WAIT_MAX = 600  # the most TTT_UNLOAD_WAIT can ask for
WAIT_POLL_MIN, WAIT_POLL_MAX = 1, 60  # seconds between two starts during that wait


def env_seconds(name, default):
    """A number of seconds from the environment. A bad value says so and gives `default`."""
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        value = float("nan")
    if value != value:  # nan, or text that is not a number
        warn("ttt: %s=%s is not a number of seconds; using %s" % (name, printable(raw)[:40], default))
        return default
    return value


class DeviceError(RuntimeError):
    """Anything that stops a request: configuration, key, lock, network, reply."""

    def __init__(self, message, kind="device", status=None, detail=""):
        super().__init__(message)
        self.kind, self.status = kind, status
        self.detail = detail  # the reply body, not cut as the message is


def runtime_dir(stable=False):
    """ttt's own directory for files of one session: only the owner reads it.
    `stable`: the same directory on every call, or an error; without it, the
    last resort is a new directory for this call."""
    import stat
    import tempfile
    base = os.environ.get("XDG_RUNTIME_DIR")
    places = [os.path.join(base, "ttt")] if base and os.path.isdir(base) else []
    places.append(os.path.join(tempfile.gettempdir(), "ttt-%d" % os.getuid()))
    for path in places:             # one folder for every page, so old pages can be found
        try:
            os.makedirs(path, mode=0o700, exist_ok=True)
            st = os.lstat(path)
            if stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid():
                os.chmod(path, 0o700)
                return path
        except OSError:
            continue
    if stable:
        raise DeviceError("no directory of your own to keep files in: XDG_RUNTIME_DIR is not usable, and "
                          "neither is %s" % places[-1], "config")
    return tempfile.mkdtemp(prefix="ttt-")


def _expand(path):
    return os.path.expanduser(path)


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}  # never quote the file: it holds a key
    return d if isinstance(d, dict) else {}


def _vendor_address(path):
    return _read_json(path).get("deviceAddress") or ""


_ADDRESS = re.compile(r"(?:\[(?P<v6>[^\[\]]*)\]|(?P<host>[A-Za-z0-9_.-]+))(?::(?P<port>[0-9]{1,5}))?")


def check_address(addr):
    """`addr` if it is a host, IPv4 or [IPv6%zone] with an optional :port; else an error.

    The key is sent to this, so a scheme, path, query or fragment is refused rather
    than pasted into a URL. A bare IPv6 address (no port) is accepted too.
    """
    m = _ADDRESS.fullmatch("[%s]" % addr if addr.count(":") > 1 and "[" not in addr else addr)
    ok = bool(m) and 0 < int(m.group("port") or 80) < 65536
    if ok and m.group("v6") is not None:
        ip, percent, zone = m.group("v6").partition("%")
        try:
            ipaddress.IPv6Address(ip)
        except ValueError:
            ok = False
        ok = ok and (not percent or bool(re.fullmatch(r"[A-Za-z0-9_.-]+", zone)))
    if not ok:
        raise DeviceError("invalid device address '%s': give a host name, IPv4 or [IPv6%%zone], "
                          "with an optional :port, and no http://, path, ? or #"
                          % printable(addr)[:80], "config")
    return addr


def check_key(key, source):
    """The key without surrounding whitespace. The error never quotes it."""
    key = key.strip()
    if not all(" " <= c <= "~" for c in key):
        raise DeviceError("the key from %s holds a control character or non-ASCII text; "
                          "set it again" % (source or "the caller"), "config")
    return key


def url_host(addr):
    """`addr` as it goes in a URL: a bare IPv6 address needs brackets, a zone %25."""
    if addr.count(":") > 1 and not addr.startswith("["):
        addr = "[%s]" % addr
    return re.sub(r"%(?!25)", "%25", addr)


def host_only(addr):
    """`addr` without its port or brackets."""
    if addr.startswith("["):
        return addr[1:].split("]")[0]
    return addr if addr.count(":") > 1 else addr.split(":")[0]


# Matched without regard to case. A floor, not a promise: secrets.scrub adds names.
SECRET_NAMES = ("TIINY_AUTH_KEY", "*KEY*", "*TOKEN*", "*SECRET*", "*PASSW*", "*PWD*", "*PASSPHRASE*",
                "*CREDENTIAL*", "*COOKIE*", "*AUTHORIZATION*", "*BEARER*", "*_DSN", "*WEBHOOK*")
URL_PASSWORD = re.compile(r"(://[^/\s:@]+:)[^/\s@]+@")     # scheme://user:PASSWORD@host
SECRET_MIN = 8      # a shorter value is not replaced: ordinary words would go


def secret_name(name, environ=None):
    """Is this the name of a variable whose value is a secret? The built-in
    globs (not for ttt's own TTT_ and TL_ names, which hold paths and numbers),
    the secrets.scrub setting, and the tools.deny setting."""
    import fnmatch
    environ = os.environ if environ is None else environ
    own = environ.get("TTT_SECRETS_SCRUB", "").split() + environ.get("TTT_TOOLS_DENY", "").split()
    if any(fnmatch.fnmatchcase(name, p) for p in own):
        return True
    return (not name.startswith(("TTT_", "TL_"))
            and any(fnmatch.fnmatchcase(name.upper(), p) for p in SECRET_NAMES))


def scrub(text, environ=None):
    """The text with each secret value of the environment replaced by [NAME]
    -> (text, the names replaced)."""
    environ = os.environ if environ is None else environ
    found = []
    for name, value in sorted(environ.items(), key=lambda kv: -len(kv[1])):
        if len(value) >= SECRET_MIN and value in text and secret_name(name, environ):
            text = text.replace(value, "[%s]" % name)
            found.append(name)
    text, n = URL_PASSWORD.subn(r"\1[password]@", text)
    return text, sorted(found) + (["a-password-in-a-URL"] if n else [])


def _env_key():
    if os.environ.get("TTT_KEY_NO_ENV") == "1":
        return None     # ttt chat: a file picked this device, so the key of the environment is not for it
    key = os.environ.get("TIINY_AUTH_KEY")
    return (key, os.environ.get("TTT_KEY_SOURCE") or "TIINY_AUTH_KEY") if key else None


def _vendor_key(path):
    """(key, source) from the vendor CLI. Its output is never echoed: it holds the key."""
    if _env_key():
        return _env_key()
    if os.environ.get("TTT_KEY_NO_ENV") == "1":
        # The vendor CLI can answer with the key of your own login for any file. That is not measured, so
        # ttt does not ask it: a key goes only to a device that you chose.
        raise DeviceError("a transcript file picked the device of %s, so ttt gives it no key. Accept the file "
                          "with -Y (--trusted), or give the device yourself with -C." % printable(path), "config")
    argv = ["tiiny", "--config", path, "auth", "key"]
    shown = "`%s`" % " ".join(map(shlex.quote, argv))
    try:
        r = subprocess.run(argv, capture_output=True, text=True, errors="replace",
                           stdin=subprocess.DEVNULL, timeout=30)
    except FileNotFoundError:
        raise DeviceError("cannot get the device key: the vendor `tiiny` CLI is not on PATH "
                          "(wanted %s). Or set TIINY_AUTH_KEY." % shown, "config") from None
    except (OSError, subprocess.SubprocessError) as e:
        raise DeviceError("cannot get the device key: %s did not finish (%s)"
                          % (shown, type(e).__name__), "config") from None
    for line in r.stdout.splitlines():
        if r.returncode == 0 and line.startswith(KEY_LINE) and line[len(KEY_LINE):].strip():
            return line[len(KEY_LINE):].strip(), shown
    why = "exit %d" % r.returncode if r.returncode else "no '%s' line" % KEY_LINE
    raise DeviceError("cannot get the device key: %s failed (%s)" % (shown, why), "config")


def _registry_entries():
    """Each [[device]] entry of devices.toml, as written: none when the file is missing; DeviceError when it cannot be read."""
    path = os.path.join(os.environ.get("XDG_CONFIG_HOME") or _expand("~/.config"), DEVICES_TOML)
    if not os.path.exists(path):
        return []
    try:
        import tomllib
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except (ImportError, OSError, ValueError) as e:  # tomllib is 3.11+
        raise DeviceError("cannot read %s: %s" % (path, e), "config") from None
    entries = data.get("device", [])
    if not isinstance(entries, list) or not all(isinstance(d, dict) for d in entries):
        raise DeviceError("cannot read %s: device must be [[device]] tables" % path, "config")
    return entries


def _registry():
    return {d["name"]: d for d in _registry_entries() if d.get("name")}


def _vendor_units():
    """Names that have a per-device vendor config. `config.json` is the default, not a unit."""
    paths = glob.glob(os.path.join(_expand(VENDOR_DIR), "*.json"))
    return sorted(n for n in (os.path.basename(p)[:-5] for p in paths) if n != "config")


def vendor_account(path):
    """The account user name the vendor CLI reports for the unit in `path`, or "".

    Only `doctor` asks: the call takes about 2 s. The e-mail address on the next
    line of its answer is left out, since people paste doctor's output.
    """
    try:
        r = subprocess.run(["tiiny", "--config", path, "auth", "info"], capture_output=True,
                           text=True, errors="replace", stdin=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ""
    if r.returncode:
        return ""
    for ln in r.stdout.splitlines():
        label, _, value = ln.partition(":")
        if label.strip().lower() == "username":
            return printable(value.strip())
    return ""


def known_devices():
    return sorted(set(_registry()) | set(_vendor_units()))


def _pcsvr_dir():
    return os.environ.get("TIINY_AUTH_DIR") or _expand("~/.local/share/tiiny-pcsvr/auth_data")


def _pcsvr_key(path):
    return _read_json(path).get("auth_key") or ""


_TRACED = {}   # model id -> True once -v has named it in this process
_HOW = {}      # model id -> how this process came to it ("role fast", …)


@dataclasses.dataclass
class Device:
    addr: str                 # host[:port]; serves /v1, and /api/v1 when direct
    key: str = dataclasses.field(repr=False)
    key_source: str = ""      # where the key came from: a path or a variable name
    name: str = ""
    direct: bool = True       # False: through the *.tiiny bridge and its vhosts
    vendor_config: str = ""   # the vendor CLI file for this unit, if one was selected
    selected: bool = False
    queue: bool = True        # False for a router, which queues by itself
    chat_first: str = ""      # devices.toml `chat`: the model fast, coder and ocr try first

    def __post_init__(self):  # every route to a Device passes here
        self.addr = check_address(self.addr)
        self.key = check_key(self.key, self.key_source)

    @property
    def label(self):
        return self.name or self.addr

    @property
    def base(self):
        return "http://" + url_host(self.addr)

    @property
    def mgmt(self):
        if self.direct:
            return self.base + "/api/v1"
        if os.environ.get("TIINY_MGMT"):
            return os.environ["TIINY_MGMT"]
        # A TIINY_HOST that is not the bridge serves /api/v1 itself. Sending
        # management to the bridge would ask a different unit.
        if not host_only(self.addr).endswith(".tiiny"):
            return self.base + "/api/v1"
        return "http://p8800.api.tiiny/api/v1"

    @property
    def auth_base(self):
        if self.direct:
            return self.base + "/api/v1"
        if os.environ.get("TIINY_AUTH_HOST"):
            return "http://%s/api/v1" % os.environ["TIINY_AUTH_HOST"]
        # Same guard as mgmt: a host that is not the bridge serves /api/v1 itself.
        if not host_only(self.addr).endswith(".tiiny"):
            return self.base + "/api/v1"
        return "http://auth.api.tiiny/api/v1"

    @property
    def auth_headers(self):
        # A direct address needs to be told which vhost the request is for.
        if self.direct:
            return {"Host": os.environ.get("TIINY_AUTH_HOST") or "auth.api.tiiny"}
        return {}

    @property
    def direct_8800(self):
        """The model service's own port, for the routes the gateway cuts or 404s."""
        # A host that is not the bridge is the unit itself, as in mgmt.
        own = self.direct or not host_only(self.addr).endswith(".tiiny")
        host = host_only(self.addr) if own else _vendor_address(_expand(VENDOR_DEFAULT))
        return "http://%s:8800" % url_host(check_address(host_only(host))) if host else ""

    # --- requests -------------------------------------------------------------
    def _unreachable(self, url, e):
        reason = getattr(e, "reason", e)
        kind = "timeout" if isinstance(reason, TimeoutError) else "unreachable"
        host = urllib.parse.urlsplit(url).netloc
        return DeviceError("cannot reach the device at %s (%s)" % (host, reason), kind)

    def _http_error(self, e, model=None):
        if e.code in (401, 403):
            return DeviceError(
                "the device rejected the key (HTTP %d) for device '%s'; the key came from %s"
                % (e.code, self.label, self.key_source), "auth", e.code)
        if e.code == 502:
            state = self.data_state()
            if state == "unlocked":
                why = "while /data reports unlocked: the backend may still be starting"
            else:
                why = "— /data is probably locked. Run:  ttt unlock"
            return DeviceError("device '%s' returned HTTP 502 %s" % (self.label, why),
                               "locked", 502)
        try:
            full = printable(e.read(400).decode("utf-8", "replace"))
        except (OSError, http.client.HTTPException):
            full = ""
        detail = full[:160]
        if e.code == 404 and model and "model_not_found" in detail:
            return DeviceError(printable("%s is not loaded on %s (unloaded since ttt checked); "
                                         "run ttt load %s" % (model, self.label, model)),
                               "no-model", 404)
        return DeviceError("device HTTP %d from %s%s" % (e.code, urllib.parse.urlsplit(e.url).path,
                                                        ": " + detail if detail else ""),
                           "http", e.code, full)

    @contextlib.contextmanager
    def open(self, url, data=None, headers=None, timeout=15, method=None, auth=True):
        """One request, as a response object. `url` starting with / is on the gateway."""
        _net()
        if url.startswith("/"):
            url = self.base + url
        h = {"Authorization": "Bearer " + self.key} if auth else {}
        model = data.get("model") if isinstance(data, dict) else None
        if isinstance(data, (dict, list)):
            data = json.dumps(data).encode()
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        if "%" in self.addr and "Host" not in h:  # a zone is ours, not the server's
            h["Host"] = re.sub(r"%[^\]]*", "", url_host(self.addr))
        req = urllib.request.Request(url, data=data, headers=h,
                                     method=method or ("GET" if data is None else "POST"))
        began, said = time.monotonic(), urllib.parse.urlsplit(url).path

        def traced(status):
            trace("%s %s %s %d ms" % (req.get_method(), said, status,
                                      (time.monotonic() - began) * 1000))
        if model and model not in _TRACED:
            _TRACED[model] = True
            trace("model %s (%s)" % (model, _HOW.get(model, "by id")))
        try:
            resp = OPENER.open(req, timeout=timeout)
            traced(resp.status)
        except urllib.error.HTTPError as e:
            traced(e.code)
            raise self._http_error(e, model) from None
        except OSError as e:
            traced("-")
            raise self._unreachable(url, e) from None
        except http.client.HTTPException as e:
            traced("-")
            raise self._unreachable(url, type(e).__name__) from None
        except ValueError:
            # Never format this one: http.client quotes the header it refuses,
            # and that header holds the key.
            raise DeviceError("could not build the request for the device at %s: a header "
                              "or the URL is not valid" % self.addr, "config") from None
        with resp:
            yield resp

    def fetch(self, url, data=None, **kw):
        with self.open(url, data, **kw) as resp:
            try:
                return resp.read()
            except (OSError, http.client.HTTPException) as e:
                raise self._unreachable(resp.url, e) from None

    def fetch_json(self, url, data=None, **kw):
        raw = self.fetch(url, data, **kw)
        try:
            return json.loads(raw) if raw.strip() else {}
        except ValueError:
            raise DeviceError("unparseable response from the device", "reply") from None

    def api(self, path, data=None, **kw):
        """The management API; `path` is relative to .../api/v1."""
        return self.fetch_json(self.mgmt + path, data, **kw)

    def data_state(self):
        """locked / unlocked / ?. Needs no key, so it answers when the key is wrong."""
        _net()
        try:
            req = urllib.request.Request(
                self.auth_base + "/connect", data=b'{"auth_key":""}', method="POST",
                headers={"Content-Type": "application/json", **self.auth_headers})
            with OPENER.open(req, timeout=8) as r:
                return str(json.loads(r.read()).get("data_state") or "?")
        except (OSError, http.client.HTTPException, ValueError, AttributeError):
            return "?"

    @contextlib.contextmanager
    def lock(self):
        """Take turns: concurrent inference wedges the device."""
        if not self.queue:
            yield
            return
        folder = _expand("~/.cache/ttt")
        os.makedirs(folder, mode=0o700, exist_ok=True)
        with open(os.path.join(folder, re.sub(r"[^\w.-]", "_", self.addr) + ".lock"), "w") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                note("ttt: waiting for another request to %s to finish…" % self.label)
                fcntl.flock(f, fcntl.LOCK_EX)
            yield

    def infer(self, path, data, timeout=300, **kw):
        """A non-chat inference call (embeddings, speech, images…) -> bytes."""
        with self.lock():
            return self.fetch(path, data, timeout=timeout, **kw)

    def infer_json(self, path, data, timeout=300, **kw):
        with self.lock():
            return self.fetch_json(path, data, timeout=timeout, **kw)

    # --- models ---------------------------------------------------------------
    def chat_models(self):
        items = self.fetch_json("/v1/models", timeout=8).get("data") or []
        chat = [m["id"] for m in items if m.get("supports_chat")]
        if not chat and not any("supports_chat" in m for m in items):  # older firmware
            skip = ("text embedding", "text-to-speech", "asr", "text reranking",
                    "music generation")
            chat = [m["id"] for m in items if not is_service_model(m["id"])
                    and not (m.get("type") or "").lower().startswith(skip)]
        return chat

    def require_chat_model(self, role=None):
        """The loaded chat model. The caller must not hold the lock.

        With none loaded, load the one `role` means (default: TTT_CHAT_ROLE, which
        ttt sets for each chat command) and return it. No role: an error.

        `image`, `music` and others can take the chat model out for a while and load
        it again, all under the lock. So no model is only final once we had our turn.
        """
        if role is None and os.environ.get("TTT_PICTURES") == "1":
            return self.require_picture_model()
        want = os.environ.get("TTT_CHAT_MODEL")     # --model on a chat command
        if want:
            return self._named_chat_model(want)
        models = self.chat_models()
        if not models and self.queue:
            with self.lock():
                models = self.chat_models()
        if models:
            _HOW.setdefault(models[0], "the loaded chat model")
            return models[0]
        role = role or os.environ.get("TTT_CHAT_ROLE")
        if not role:
            raise DeviceError(NO_CHAT_MODEL, "no-model")
        model = self.resolve_model(role)
        with self.lock():  # another process may have loaded one while we waited
            models = self.chat_models()
            if models:
                return models[0]
            # ttt stops nothing here: the device unloads what it must, and says so.
            self.require_installed(model)
            self._no_room_notice(model)
            note(printable("no chat model loaded; loading %s (%s) on the device…"
                            % (model, role)))
            self._start_and_wait(model, lambda: model in self.chat_models())
        return model

    def require_picture_model(self):
        """The chat model for a message with a picture: --model or the agent's model,
        else a loaded model that reads pictures, else the setting ocr.model, else the
        role ocr. A text-only model that is loaded goes, as with `ttt ocr`; one line says so."""
        want = os.environ.get("TTT_CHAT_MODEL")
        if want:
            return self._named_chat_model(want)
        target = self.resolve_model(os.environ.get("TTT_OCR_MODEL") or "ocr")
        loaded = self.chat_models()
        for model in loaded:
            if model == target or model in ROLES["ocr"]:
                return model
        self.require_installed(target)
        if loaded:
            note(printable("ttt: a picture needs a model that reads pictures; loading %s in place of %s "
                           "(about a minute)…" % (target, ", ".join(loaded))))
        else:
            note(printable("no chat model loaded; loading %s (ocr) on the device…" % target))
        self.ensure_chat_model(target)
        return target

    def _named_chat_model(self, name):
        """The chat model that --model names: an id, an alias or a role. If it is
        not loaded, load it; the device unloads what it must, and ttt says so."""
        model = self.resolve_model(name)
        if model in self.chat_models():
            _HOW.setdefault(model, "--model")
            return model
        self.require_installed(model)
        if is_service_model(model):
            raise DeviceError("%s is not a chat model; see the ids with:  ttt models" % model, "no-model")
        with self.lock():
            if model not in self.chat_models():  # another process may have loaded it
                # -R puts nothing back for a chat command: say how. The two lists are
                # only for that word, so a device that cannot give one stops nothing.
                before = self._running_or_none() if restore_wanted() else None
                self._no_room_notice(model)
                note(printable("loading %s (--model) on the device…" % model))
                self._start_and_wait(model, lambda: model in self.chat_models())
                if restore_wanted():
                    now = self._running_or_none() if before is not None else None
                    if now is None:
                        note("ttt: -R cannot tell which models the device unloaded for --model; "
                             "see what runs with:  ttt state")
                    for gone in (m for m in before or [] if now is not None and m not in now):
                        note(printable("ttt: -R does not load a model again after --model here; "
                                       "to do it:  ttt load %s" % gone))
        _HOW.setdefault(model, "--model")
        return model

    def running(self):
        reply = self.api("/models/running", timeout=10)
        if not isinstance(reply, dict):
            raise DeviceError("%s answered /models/running with a %s, not an object"
                              % (self.label, type(reply).__name__), "reply")
        return reply.get("running") or []

    def _running_or_none(self):
        try:
            return self.running()
        except DeviceError:
            return None

    def dropped(self, model):
        """True when the device says that `model` is not loaded; False when it cannot say."""
        up = self._running_or_none()
        return up is not None and model not in up

    def installed(self):
        """Ids of every model downloaded to the device."""
        d = self.api("/models/", timeout=15)
        items = d if isinstance(d, list) else d.get("data") or d.get("models") or []
        return [m.get("model_id") or m.get("fullname") for m in items
                if isinstance(m, dict) and (m.get("model_id") or m.get("fullname"))]

    def roles(self, role):
        """The models `role` can mean here, best first."""
        role = SAME_AS.get(role, role)
        return (((self.chat_first,) if self.chat_first and role in CHAT_ROLES else ()) + ROLES[role])

    def pick(self, role, installed):
        """The model `role` means on this device, or "" when none is installed."""
        return user_alias(role) or next((m for m in self.roles(role) if m in installed), "")

    def _loaded_choice(self, role):
        """The loaded chat model that `fast` or `default` means, or "". `default` with none
        loaded is an error: it loads nothing. Any other role asks the device nothing."""
        if role not in ("fast", "default"):
            return ""
        try:
            loaded = self.chat_models()
        except DeviceError:  # a failed lookup is "none loaded": the real call fails later as before
            loaded = []
        small = next((m for m in loaded if m in SMALL), "") if role == "fast" else ""
        model = small or next((m for m in loaded if m in DEFAULTS), "")
        if not model and role == "default":
            raise DeviceError("no default chat model is loaded on %s" % self.label, "no-model")
        return model

    def resolve_model(self, name):
        """A model id for a user's alias, a role name, or (unchanged) a model id."""
        if user_alias(name) or not is_role(name):
            return user_alias(name) or name
        model = self._loaded_choice(SAME_AS.get(name, name))
        if model:
            _HOW[model] = "role %s (loaded)" % name
            trace("role %s -> %s (loaded)" % (name, model))
            return model
        model = self.pick(name, self.installed())
        if not model:
            first = self.roles(name)[0]
            raise DeviceError("no %s model on %s: %s is not installed, nor any other; get it "
                              "with:  %s" % (name, self.label, first, self.download_hint(first)),
                              "not-installed")
        _HOW[model] = "role %s" % name
        trace("role %s -> %s" % (name, model))
        return model

    def download_hint(self, model):
        unit = "-C %s " % shlex.quote(self.name) if self.selected and self.name else ""
        return "ttt %stiiny download %s" % (unit, shlex.quote(model))

    def require_installed(self, model):
        """Checked before anything is stopped or started: the device accepts a start
        for a model it does not have, and then never reports it loaded."""
        if model not in self.installed():
            # TTT_MODEL_FLAG: the model came from --model, so the command has a list.
            # TTT_MODEL_SOURCE: it came from the model setting; say where that is.
            source = os.environ.get("TTT_MODEL_SOURCE")
            raise DeviceError("%s is not installed on %s; get it with:  %s%s"
                              % (model, self.label, self.download_hint(model),
                                 "  (see --model-list)" if os.environ.get("TTT_MODEL_FLAG")
                                 else "  (it is the model setting: %s)" % source if source else ""),
                              "not-installed")

    def _verb(self, model, verb, timeout, claim=True):
        if claim and os.environ.get("TTT_CHANGES_DIR"):
            import tiinychanges
            tiinychanges.claim("load" if verb == "start" else "unload", model, self.name, self.addr)
        self.api("/models/%s/%s" % (urllib.parse.quote(model, safe=""), verb), {}, timeout=timeout)

    def stop(self, model):
        self._verb(model, "stop", 60)

    def _start_and_wait(self, model, is_up):
        poll = env_seconds("TTT_LOAD_POLL", 3)
        poll = min(max(poll, 0), WAIT_POLL_MAX)  # inf is the cap; below 0 is no pause
        wait = env_seconds("TTT_UNLOAD_WAIT", UNLOAD_WAIT)
        wait = min(wait, UNLOAD_WAIT_MAX) if 0 < wait < float("inf") else 0  # 0, below 0 and inf: no wait
        # A start right after a stop gets 409 "still unloading" until the unload ends.
        # Seen when `image` loads its model again after the device dropped it.
        wait_end, said, claimed = time.monotonic() + wait, False, False
        while True:
            try:
                self._verb(model, "start", 180, claim=not claimed)
                break
            except DeviceError as e:
                claimed = True  # one change-ledger line per load, not per poll
                if (e.status == 409 and "still unloading" in (e.detail or str(e))
                        and time.monotonic() < wait_end):
                    if not said:
                        note(printable("waiting for %s to finish unloading (up to %d s)…" % (model, wait)))
                        said = True
                    time.sleep(max(poll, WAIT_POLL_MIN))
                    continue
                if e.kind != "timeout":  # a slow load is polled for below; a refusal is final
                    raise
                break
        limit = float(os.environ.get("TTT_LOAD_TIMEOUT") or 180)
        end = time.monotonic() + limit
        while True:
            if is_up():
                return
            if time.monotonic() >= end:
                raise DeviceError("%s did not report loaded within %ds — check 'ttt models'"
                                  % (model, limit), "load")
            time.sleep(poll)

    def _no_room_notice(self, model):
        """Say what the device will unload to fit `model`, in the device's own figures."""
        try:
            fit = self.api("/models/%s/unload_candidate" % urllib.parse.quote(model, safe=""),
                           timeout=10)
            if not fit.get("unload_required"):
                return
            victim = (fit.get("candidate") or {}).get("model_id") or "another model"
            shares = {m.get("model_id"): m.get("npu_usage") for m in
                      (self.api("/models/running", timeout=10).get("instances") or {})
                      .get("running") or []}
            need = (fit.get("target_model") or {}).get("npu_usage")
        except (DeviceError, AttributeError):
            note("ttt: the device did not say whether %s fits beside the loaded models"
                  % printable(model))
            return
        note(printable("no room beside the loaded models: %s needs %s%% of the NPU, so the "
                        "device will unload %s (%s%%)"
                        % (model, "?" if need is None else need, victim, shares.get(victim, "?"))))

    def ensure_service_model(self, model):
        """A non-chat model. ttt stops nothing for it, but the device unloads
        other models when there is no room."""
        if model in self.running():
            return False
        self.require_installed(model)
        self._no_room_notice(model)
        note(printable("loading %s on the device…" % model))
        self._start_and_wait(model, lambda: model in self.running())
        return True

    @contextlib.contextmanager
    def borrowed(self, model, restore=None):
        """`model` loaded for one job, and it stays loaded. If the device unloaded
        other models to fit it, say so on the way out (failed job too). With
        `restore` (default: TTT_RESTORE=1, which `-R` sets), unload it and load
        them again. The caller holds the lock."""
        if restore is None:
            restore = restore_wanted()  # a bad value stops here, before any load
        before, chat, mine = [], [], False
        if model not in self.running():
            before, chat, mine = self.running(), self.chat_models(), True
        try:
            self.ensure_service_model(model)
            yield
        finally:
            # This run loaded it. With nothing loaded before and no -R there is
            # nothing to say or to give back, so the device is not asked again.
            if mine and (before or restore):
                up = self.running()
                self._give_back(model, [m for m in before if m not in up], chat, restore,
                                model in up)

    def _give_back(self, borrowed, gone, chat, restore, loaded=True):
        """`loaded`: whether `borrowed` came up. The device can make room for a
        model that then fails to load."""
        unit = "-C %s " % shlex.quote(self.name) if self.selected and self.name else ""
        if not gone:
            if restore and loaded:   # -R puts the device back: this run loaded the model
                try:
                    self.stop(borrowed)
                    note(printable("unloaded %s (this run loaded it)" % borrowed))
                except DeviceError as e:   # the job is done; this must not replace its result
                    warn(printable("ttt: -R could not unload %s (%s). To unload it: ttt %sunload %s"
                                   % (borrowed, e, unit, shlex.quote(borrowed))))
            return
        how = "; ".join("ttt %sload %s" % (unit, shlex.quote(m)) for m in gone)
        note(printable("the device unloaded %s" % ", ".join(gone)))
        if not restore:
            what = ("%s stays loaded" if loaded else "%s is not loaded") % borrowed
            (note if loaded else warn)(printable(
                "%s. To get the rest back: %s%s"
                % (what, how, "  (or run with -R)" if loaded else "")))
            return
        try:
            if loaded:
                self.stop(borrowed)
            note(printable("%s %s; loading %s again…" % ("unloaded" if loaded else "did not load",
                                                          borrowed, ", ".join(gone))))
            for m in gone:
                loaded = self.chat_models if m in chat else self.running
                self._start_and_wait(m, lambda: m in loaded())
                note(printable("loaded %s again" % m))
        except DeviceError as e:
            raise DeviceError(printable("could not restore every model (%s). Run: %s" % (e, how)),
                              e.kind) from None

    # --- ttt state ------------------------------------------------------------
    def state_file(self):
        """Where `ttt state save` keeps this unit's set of loaded models."""
        name = re.sub(r"[^A-Za-z0-9._-]", "_", self.name or self.addr)
        if name.startswith("."):
            name = "_" + name[1:]
        root = os.environ.get("XDG_STATE_HOME") or _expand("~/.local/state")
        return os.path.join(root, "ttt", name + ".models")

    def load_state(self, ids):
        """Make `ids` the loaded set -> (stopped, started). A model that is not
        installed is an error before anything is stopped. A start that fails, or a
        set that does not fit, is an error that names what is still to load."""
        want = list(dict.fromkeys(ids))
        with self.lock():
            running = self.running()
            missing = [m for m in want if m not in running]
            if missing:
                have = self.installed()
                for m in missing:
                    if m not in have:
                        raise DeviceError("%s is not installed on %s; get it with:  %s"
                                          % (m, self.label, self.download_hint(m)),
                                          "not-installed")
            gone = [m for m in running if m not in want]
            for m in gone:
                self.stop(m)
            unit = "-C %s " % shlex.quote(self.name) if self.selected and self.name else ""

            def finish(models):
                return "; ".join("ttt %sload %s" % (unit, shlex.quote(m)) for m in models)

            done = []
            try:
                for m in missing:
                    self._no_room_notice(m)
                    note(printable("loading %s on the device…" % m))
                    self._start_and_wait(m, lambda: m in self.running())
                    done.append(m)
            except DeviceError as e:
                left = [m for m in missing if m not in done]
                raise DeviceError("%s. %sStill to load: %s. To finish, run:  %s"
                                  % (e, "ttt unloaded %s. " % ", ".join(gone) if gone else "",
                                     ", ".join(left), finish(left)), e.kind) from None
            up = self.running()
            out = [m for m in want if m not in up]
            if out:
                raise DeviceError("the set does not fit on %s: the device unloaded %s to load "
                                  "the others. To load it anyway, run:  %s"
                                  % (self.label, ", ".join(out), finish(out)), "no-room")
        return gone, missing

    def ensure_chat_model(self, model):
        """Make `model` the resident chat model; service models stay."""
        if model in self.chat_models():
            return False
        with self.lock():  # never evict a model under another process's request
            if model in self.chat_models():
                return False
            self.require_installed(model)
            for other in self.running():
                if other != model and not is_service_model(other):
                    self.stop(other)
            self._start_and_wait(model, lambda: model in self.chat_models())
        return True

    # --- chat -----------------------------------------------------------------
    @contextlib.contextmanager
    def waiting(self):
        """Say on stderr, now and then, that the device has not answered yet."""
        done, began = threading.Event(), time.monotonic()
        pause = float(os.environ.get("TTT_WAIT_NOTICE") or 10)

        def tell():
            wait = pause
            while not done.wait(wait):
                note("ttt: no answer from %s yet (%ds; ctrl-c stops)…"
                      % (self.label, time.monotonic() - began))
                wait = 3 * pause

        thread = threading.Thread(target=tell, daemon=True)
        thread.start()
        try:
            yield
        finally:
            done.set()
            thread.join()

    def chat(self, messages, model, max_tokens, think=False, timeout=300, **extra):
        """One non-streamed round trip -> the first choice ({"message":…, "finish_reason":…}).

        TTT_TIMEOUT (seconds) replaces `timeout`.
        """
        try:
            timeout = float(os.environ.get("TTT_TIMEOUT") or timeout)
        except ValueError:
            timeout = 0
        if not 0 < timeout < 1e6:
            raise DeviceError("TTT_TIMEOUT must be a number of seconds above 0", "config")
        body = {"model": model, "messages": with_agent(messages), "max_tokens": max_tokens, **extra}
        if think is not None:
            body["chat_template_kwargs"] = {"enable_thinking": think}
            if not think:
                body["enable_thinking"] = False  # the device has honoured each spelling
        with self.lock(), self.waiting():
            try:
                d = self.fetch_json("/v1/chat/completions", body, timeout=timeout)
            except DeviceError as e:
                if e.kind != "timeout":
                    raise
                raise DeviceError("no answer from %s within %gs. It may be stalled, or busy "
                                  "with another client; run 'ttt doctor', then retry"
                                  % (self.label, timeout), "timeout") from None
        return (d.get("choices") or [{}])[0]

    def ask(self, prompt, model, max_tokens=1200, **kw):
        """One prompt -> answer text. An empty answer is an error that says which kind;
        one cut off at `max_tokens` says so on stderr."""
        ch = self.chat([{"role": "user", "content": prompt}], model, max_tokens, **kw)
        msg = ch.get("message") or {}
        out = (msg.get("content") or "").strip()
        fin = ch.get("finish_reason")
        if out:
            if fin == "length":
                cut_warning(max_tokens)
                if cutoff() == "fail":
                    cut_exit()      # no answer on stdout
            return out
        if (msg.get("reasoning_content") or "").strip():
            raise DeviceError(
                "the model reasoned for the whole budget and returned no answer "
                "(finish_reason=%s). It is a thinking model and ignored thinking-off: raise "
                "the budget, or load an Instruct model with 'ttt load fast'." % fin, "empty")
        raise DeviceError("the device returned an empty answer (finish_reason=%s)." % fin, "empty")

    def stream(self, messages, model, max_tokens, think=None, on_piece=None, timeout=600):
        """A streamed reply -> (text, finish_reason). A cut or failed stream raises.

        Streaming keeps tokens flowing, so the device's idle timeout does not fire.
        """
        body = {"model": model, "messages": with_agent(messages), "max_tokens": max_tokens, "stream": True}
        if think is not None:
            body["chat_template_kwargs"] = {"enable_thinking": think}
        parts, finish, done, event = [], None, False, ""
        with self.lock(), self.open("/v1/chat/completions", body, timeout=timeout) as resp:
            try:
                for raw in resp:
                    line = raw.decode("utf-8", "replace").strip()
                    if not line:
                        event = ""  # a blank line ends an SSE event
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        done = True
                        break
                    try:
                        payload = json.loads(data)
                    except (ValueError, RecursionError):
                        payload = None
                    reported = payload.get("error") if isinstance(payload, dict) else None
                    if reported or event == "error":
                        if isinstance(reported, dict):
                            reported = reported.get("message") or reported
                        raise DeviceError("the device reported: %s"
                                          % printable(str(reported or data)), "stream")
                    try:
                        chunk = payload["choices"][0]
                        piece = (chunk.get("delta") or {}).get("content")
                    except (TypeError, KeyError, IndexError, AttributeError):
                        continue
                    if piece:
                        parts.append(piece)
                        if on_piece:
                            on_piece(piece)
                    finish = chunk.get("finish_reason") or finish
            except (OSError, http.client.HTTPException) as e:
                raise DeviceError("the stream ended early (%s: %s); retry"
                                  % (type(e).__name__, e), "stream") from None
        if not (finish or done):
            raise DeviceError("the stream ended early (no finish_reason, no [DONE]); retry",
                              "stream")
        return "".join(parts), finish


def router():
    """The optional local woollama router, used only with TTT_VIA_WOOLLAMA=1."""
    url = os.environ.get("TTT_WOOLLAMA_URL") or "http://127.0.0.1:47600"
    addr = urllib.parse.urlsplit(url).netloc
    return Device(addr, "local", "woollama's fixed token", "woollama", queue=False)


def tools_on():
    """This run has tools: bin/ttt found -M files or an agent with `mcp:`."""
    return os.environ.get("TTT_TOOLS_RUN") == "1"


def tools_answer(messages, max_tokens, think=False):
    """The answer to `messages` from the runner with tools (tiiny-chat.py), which
    needs the Python that has fastmcp. Its failure is this command's failure: the
    runner has printed the cause."""
    import subprocess
    argv = [os.environ["TTT_TOOLS_PY"],
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "tiiny-chat.py"),
            "--who", os.environ.get("TTT_TOOLS_WHO", "chat"), "--max-tokens", str(max_tokens),
            "--think", {True: "on", False: "off", None: "default"}[think]]
    for path in os.environ.get("TTT_MCP_FILES", "").split("\n"):
        if path:
            argv += ["--mcp", path]
    for flag, name in (("--max-steps", "TTT_STEPS_FLAG"), ("--agent-steps", "TTT_AGENT_STEPS")):
        if os.environ.get(name):
            argv += [flag, os.environ[name]]
    sys.stdout.flush()
    # Not subprocess.run: on ctrl-c it kills the runner at once, and the runner needs
    # some seconds to end what its tool servers left.
    import signal

    class Ended(Exception):
        """SIGINT, SIGTERM or SIGHUP came: the runner cleans up, then ttt ends as
        that signal ends it."""

    stops = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)

    def ended(signum, frame):
        for s in stops:             # one more signal must not cut the clean-up short
            signal.signal(s, signal.SIG_IGN)
        raise Ended(signum)
    before = {s: signal.getsignal(s) for s in stops}
    for s in stops:
        # Not one that nohup, a background job or the caller set to ignore.
        if before[s] in (signal.SIG_DFL, signal.default_int_handler):
            signal.signal(s, ended)
    runner, end_by = None, None
    try:
        try:
            runner = subprocess.Popen(argv, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      env=dict(os.environ, FASTMCP_ENV_FILE="/dev/null"))
            out = runner.communicate(json.dumps(messages))[0]
        except Ended as e:
            end_by = e.args[0]
            if runner is not None:
                note("ttt %s: stopped; waiting for the clean-up of the tool servers, 8 s at most"
                     % os.environ.get("TTT_TOOLS_WHO", "chat"))
                try:
                    # SIGUSR1, which the runner always handles: the signal may have come
                    # to this process alone, and the runner may have SIGINT set to ignore.
                    runner.send_signal(signal.SIGUSR1)
                    runner.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    runner.kill()
                    runner.wait()
                for pipe in (runner.stdin, runner.stdout):
                    try:
                        pipe.close()
                    except OSError:
                        pass
    finally:
        for s in stops:
            signal.signal(s, before[s] if before[s] is not None else signal.SIG_DFL)
    if end_by == signal.SIGINT:
        raise KeyboardInterrupt
    if end_by is not None:
        signal.signal(end_by, signal.SIG_DFL)
        os.kill(os.getpid(), end_by)
    done = subprocess.CompletedProcess(argv, runner.returncode, out)
    if done.returncode:
        sys.exit(done.returncode)
    return done.stdout[:-1] if done.stdout.endswith("\n") else done.stdout


def stream_reply(messages, max_tokens, route="", smart=False, into=None):
    """For `ttt code/review/judge`: print the reply as it arrives -> finish_reason.

    `route` names a woollama route; without one the device is called directly with
    its resident chat model, thinking off unless --smart. With tools nothing is
    streamed: the answer is printed when the model has it. `into`: a list that
    gets the text of the answer, for a caller that keeps it.
    """
    if tools_on() and not route:
        answer = tools_answer(messages, max_tokens, None if smart else False)
        print(answer)
        if into is not None:
            into.append(answer)
        return "stop"
    device = router() if route else resolve()
    model = route or device.require_chat_model()
    got = []

    hold = cutoff() == "fail"      # nothing is shown before the end says that the answer is whole

    def show(piece):
        got.append(piece)
        if not hold:
            sys.stdout.write(piece)
            sys.stdout.flush()

    try:
        _, finish = device.stream(messages, model, max_tokens, on_piece=show,
                                  think=None if route or smart else False)
    except DeviceError:
        if got and not hold:
            print()  # keep the error off the end of the partial reply
        raise
    if hold and finish != "length":
        sys.stdout.write("".join(got))
    if not hold or finish != "length":
        print()
    if into is not None:
        into.append("".join(got))
    return finish


def quiet_exit_hook(kind, exc, tb):
    """Ctrl-C and a reader that closed the pipe end the command with no trace.

    Every helper imports this module, so each gets the hook. `finally` blocks and
    context managers have run by the time Python calls it: a `-R` give-back still
    happens.
    """
    code = 130 if issubclass(kind, KeyboardInterrupt) else 141 if issubclass(kind, BrokenPipeError) else 0
    if not code:
        return sys.__excepthook__(kind, exc, tb)
    try:
        sys.stdout.flush()
    except OSError:
        pass
    os._exit(code)  # not sys.exit: the exit-time flush of a closed pipe would complain


sys.excepthook = quiet_exit_hook


def run(who, fn):
    """Run a command body; a DeviceError becomes `ttt <who>: <cause>` and exit 1."""
    try:
        out = fn()
        cut_exit()
        return out
    except DeviceError as e:
        sys.stdout.flush()
        path = os.environ.get("TTT_STATUS_FILE")
        if path:
            # One input of many (bin/ttt, the input set): the parent names the input
            # in the message, and the HTTP status tells it to go on or to stop.
            with open(path, "w", encoding="utf-8") as f:
                f.write("%s\n%s" % (e.status or "", e))
            sys.exit(1)
        sys.exit("ttt %s: %s" % (who, e))
    except KeyboardInterrupt:
        sys.exit(130)


def _unknown(name, why):
    known = ", ".join(known_devices()) or "(none found)"
    return DeviceError("%s '%s'. Known devices: %s" % (why, name, known), "config")


def _from_vendor_file(path, name=""):
    name = name or os.path.basename(os.path.realpath(path))
    name = name[:-5] if name.endswith(".json") else name
    addr = _vendor_address(path)
    if not addr:
        raise DeviceError("%s has no deviceAddress (is it a vendor `tiiny` config?)" % path,
                          "config")
    key, source = _vendor_key(path)
    return Device(addr, key, source, name, vendor_config=path, selected=True)


def is_config_path(value):
    """Is a TTT_SELECT_CONFIG value a path (it has a separator or ends in .json), not a device name?"""
    return bool(value) and (os.sep in value or value.endswith(".json"))


def selected_vendor_config():
    """The vendor config file for the selected device; "" when nothing is selected."""
    sel, name = os.environ.get("TTT_SELECT_CONFIG"), os.environ.get("TTT_DEVICE")
    if is_config_path(sel):
        path = os.path.abspath(_expand(sel))
        if not os.path.isfile(path):
            raise DeviceError("--config: no such file: %s" % path, "config")
        return path
    name = sel or name
    if not name:
        return ""
    path = _expand(_registry().get(name, {}).get("config") or "%s/%s.json" % (VENDOR_DIR, name))
    if not os.path.isfile(path):
        raise _unknown(name, "no vendor config %s for device" % path)
    return path


def _named(name):
    """TTT_DEVICE: devices.toml first, then the vendor per-device config."""
    entry = _registry().get(name)
    path = _expand((entry or {}).get("config") or "%s/%s.json" % (VENDOR_DIR, name))
    has_vendor = os.path.isfile(path)
    if entry is None and not has_vendor:
        raise _unknown(name, "unknown device")
    entry = entry or {}
    addr = _entry_address(entry) or (_vendor_address(path) if has_vendor else "")
    if not addr:
        raise DeviceError("device '%s' has no address: add `ip` to its devices.toml entry, "
                          "or create %s" % (name, path), "config")
    if _env_key() or has_vendor:
        key, source = _vendor_key(path)
    else:
        source = os.path.join(_pcsvr_dir(), "%s.json" % entry.get("serial"))
        key = _pcsvr_key(source) if entry.get("serial") else ""
    if not key:
        raise DeviceError("device '%s' has no key: no vendor config %s, and no pcsvr "
                          "<serial>.json for it" % (name, path), "config")
    return Device(addr, key, source, name, vendor_config=path if has_vendor else "", selected=True,
                  chat_first=str(entry.get("chat") or ""))


def _resolves(host):
    try:
        socket.getaddrinfo(host_only(host), None)
        return True
    except (OSError, UnicodeError):
        return False


def _entry_address(entry):
    return entry.get("ip") or entry.get("address") or ""


def _env_address(file_addr, warn=False):
    """With no device selected: (address, direct) that TIINY_IP or TIINY_HOST puts
    in place of the default file's `file_addr`, else None. Requests and the
    vendor CLI's flags both come from here, so they name the same unit."""
    ip = os.environ.get("TIINY_IP")
    if ip:
        return ip, True
    host = os.environ.get("TIINY_HOST")
    if host:
        if _resolves(host) or not file_addr:
            return host, False
        # Say so: silently ignoring a typo'd TIINY_HOST would be worse than failing.
        if warn:
            print("ttt: TIINY_HOST=%s does not resolve; using %s from %s"
                  % (host, file_addr, _expand(VENDOR_DEFAULT)), file=sys.stderr)
    return None


def _ambiguous(names):
    return DeviceError("more than one device and none selected. Pass --config <name> (-C), "
                       "or set TTT_DEVICE=<name>. Devices: %s" % ", ".join(names), "config")


def _single_key():
    """The key when no device is selected. Returns (key, source) or a whole Device."""
    if _env_key():
        return _env_key()
    default = _expand(VENDOR_DEFAULT)
    if os.path.exists(default):
        return _vendor_key(default)
    names = known_devices()
    if len(names) > 1:
        raise _ambiguous(names)
    if names:
        return _named(names[0])
    files = sorted(glob.glob(os.path.join(_pcsvr_dir(), "*.json")))
    if len(files) > 1:
        raise _ambiguous([os.path.basename(f)[:-5] for f in files])
    if files and _pcsvr_key(files[0]):
        return _pcsvr_key(files[0]), files[0]
    raise DeviceError(
        "no device token. Easiest fix: the vendor CLI --\n"
        "       tiiny scan && tiiny connect && tiiny login\n"
        "       which writes %s.\n"
        "       Or set TIINY_AUTH_KEY, or describe your units in ttt/devices.toml\n"
        "       in your config directory." % VENDOR_DEFAULT, "config")


def resolve(warn=False):
    """The device this process should talk to."""
    d = _resolve(warn)
    if not os.environ.get("TTT_TRACED_DEVICE"):  # once per command, not per helper
        os.environ["TTT_TRACED_DEVICE"] = "1"
        trace("device %s at %s, key from %s" % (d.name or "-", d.addr, d.key_source or "-"))
    return d


def _resolve(warn=False):
    sel = os.environ.get("TTT_SELECT_CONFIG")
    if sel:
        return _from_vendor_file(selected_vendor_config(),
                                 "" if os.sep in sel or sel.endswith(".json") else sel)
    if os.environ.get("TTT_DEVICE"):
        return _named(os.environ["TTT_DEVICE"])

    found = _single_key()
    if isinstance(found, Device):
        return found
    key, source = found
    addr = _vendor_address(_expand(VENDOR_DEFAULT))
    override = _env_address(addr, warn)
    if override:
        return Device(override[0], key, source, direct=override[1])
    # The address from the same file as the key, so they name the same unit.
    if addr:
        return Device(addr, key, source)
    return Device("api.tiiny", key, source, direct=False)


def vendor_flags(passthrough=False, address=True):
    """Global flags that point the vendor CLI at the unit `ttt` would talk to.

    Needs no key, so `ttt tiiny login` works. `passthrough` (`ttt tiiny …`) adds
    --config only for a selected device, and never stops on an ambiguous setup.
    `address=False` (the user gave --device-address) adds no address of ours.
    """
    path, addr = selected_vendor_config(), ""
    if path:
        if not os.environ.get("TTT_SELECT_CONFIG"):
            addr = _entry_address(_registry().get(os.environ["TTT_DEVICE"], {}))
    else:
        default = _expand(VENDOR_DEFAULT)
        has_default = os.path.exists(default)
        names = known_devices()
        if not passthrough:
            if has_default:
                path = default
            elif len(names) > 1:
                raise _ambiguous(names)
            elif _vendor_units():
                path = _expand("%s/%s.json" % (VENDOR_DIR, _vendor_units()[0]))
        if not (has_default or _env_key()) and len(names) == 1:
            # resolve() takes the only unit there is, with that unit's address.
            addr = _entry_address(_registry().get(names[0], {}))
        else:
            override = _env_address(_vendor_address(default))
            addr = override[0] if override else ""
    flags = ["--config", path] if path else []
    if addr and address:
        flags += ["--device-address", check_address(addr)]
    return flags


def _claim_vendor(flags, args):
    """Record who asks the vendor CLI for a model change. The unit comes from what the CLI gets."""
    import tiinychanges
    change = tiinychanges.vendor_change(args)
    if not change:
        return
    given = dict(zip(flags, flags[1:]))  # --config PATH, --device-address ADDR
    words = [w for a in args for w in a.split("=", 1)]
    own = {k: v for k, v in zip(words, words[1:]) if k in tiinychanges.TAKES_VALUE}
    given.update(own)
    path = given.get("--config") or _expand(VENDOR_DEFAULT)
    try:
        addr = given.get("--device-address") or _vendor_address(path)
    except DeviceError:
        addr = ""
    # The same name that resolve() gives the device: the selected name, or the file of a selected path.
    sel = os.environ.get("TTT_SELECT_CONFIG") or os.environ.get("TTT_DEVICE") or ""
    if "--config" in own or not sel or os.sep in sel or sel.endswith(".json"):
        sel = os.path.splitext(os.path.basename(os.path.realpath(path)))[0]
    tiinychanges.claim(change[0], change[1], sel, addr or "")


def exec_vendor(flags, args):
    sys.stdout.flush()
    if os.environ.get("TTT_CHANGES_DIR"):
        _claim_vendor(flags, args)
    try:
        os.execvp("tiiny", ["tiiny"] + flags + args)
    except FileNotFoundError:
        print("ttt: this needs the vendor `tiiny` CLI, and it is not on PATH", file=sys.stderr)
        sys.exit(3)


def _state(argv):
    """`ttt state`, `ttt state save [--out FILE]`, `ttt state load [FILE]`."""
    import argparse
    p = argparse.ArgumentParser(prog="ttt state")
    sub = p.add_subparsers(dest="verb")
    sub.add_parser("save").add_argument("--out")
    sub.add_parser("load").add_argument("file", nargs="?")
    a = p.parse_args(argv)
    d = resolve()
    try:
        if a.verb == "load":
            path = a.file or d.state_file()
            try:
                with (sys.stdin if path == "-" else open(path, encoding="utf-8")) as f:
                    ids = [ln.strip() for ln in f if ln.strip() and not ln.lstrip().startswith("#")]
            except UnicodeDecodeError:
                print("ttt state: %s is not a UTF-8 text file of model ids" % path,
                      file=sys.stderr)
                return 3
            except OSError as e:
                hint = "" if a.file else "; run 'ttt state save' first"
                print("ttt state: cannot read %s: %s%s" % (path, e.strerror, hint), file=sys.stderr)
                return 3
            if not ids and path == "-":
                print("ttt state: nothing on stdin; that would unload every model. To do "
                      "that, run:  ttt unload --all", file=sys.stderr)
                return 2
            gone, started = d.load_state(ids)
            for word, models in (("unloaded", gone), ("loaded", started)):
                if models:
                    print(printable("%s %s" % (word, ", ".join(models))), file=sys.stderr)
            if not gone and not started:
                print("nothing to do: the device already has that set loaded", file=sys.stderr)
            return 0
        running = d.running()
        text = "".join(m + "\n" for m in running)
        out = getattr(a, "out", None)
        if a.verb is None or out == "-":
            # Each id by itself: printable() also takes the newline between two ids.
            sys.stdout.write("".join(printable(m) + "\n" for m in running))
            return 0
        path = out or d.state_file()
        try:
            if os.path.dirname(path):
                os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        except OSError as e:
            print("ttt state: cannot write %s: %s" % (path, e.strerror), file=sys.stderr)
            return 1
        print(printable("saved %d model%s to %s" % (len(running), "" if len(running) == 1 else "s",
                                                    path)), file=sys.stderr)
        return 0
    except DeviceError as e:
        print(printable("ttt state: %s" % e), file=sys.stderr)
        return 3 if e.kind == "not-installed" else 1
    except KeyboardInterrupt:
        return 130


def _cli(argv):
    what = argv[0] if argv else ""
    if what == "require-model":
        who = argv[1] if len(argv) > 1 else "ask"
        print(run(who, lambda: resolve().require_chat_model()))
    elif what == "state":
        return _state(argv[1:])
    elif what == "voice-list":
        print("\n".join(VOICES))
    elif what == "model-list":
        role = argv[1]

        def show():
            d = resolve()
            have, up = d.installed(), d.running()
            if role == "chat":
                # A chat command: every installed chat model, and first the one that
                # this command uses (--model, the agent's model:, the loaded one, the role).
                want = os.environ.get("TTT_CHAT_MODEL")
                loaded = [] if want else d.chat_models()
                first = (d.resolve_model(want) if want else loaded[0] if loaded
                         else d.pick(os.environ.get("TTT_CHAT_ROLE") or "fast", have))
                ids = [m for r in ("fast", "smart", "coder") for m in d.roles(r) if m in have]
                ids = [m for m in dict.fromkeys(([first] if first else []) + ids)]
            else:
                ids = [m for m in d.roles(role) if m in have]
                if user_alias(role) and user_alias(role) not in ids:
                    ids.insert(0, user_alias(role))  # the user's own line for this role
            for m in ids:
                mark = "  loaded" if m in up else "  installed" if m in have else "  not installed"
                print(printable(m) + (mark if sys.stdout.isatty() else ""))
            note("any installed model id is also accepted (see: ttt models --all)")
        run("--model-list", show)
    elif what == "resolve-model":
        who, name = argv[1], argv[2]
        # A model id or the user's own alias needs no device.
        if user_alias(name) or not is_role(name):
            print(user_alias(name) or name)
        else:
            print(run(who, lambda: resolve().resolve_model(name)))
    elif what == "full-id":
        who, name = argv[1], argv[2]
        if "/" in name:  # already an id: no need to ask the device
            print(name)
            return
        have = run(who, lambda: resolve().installed())
        found = [m for m in have if m.split("/", 1)[-1] == name]
        if name in have or not found:
            print(name)
        elif len(found) == 1:
            print(found[0])
        else:
            print("ttt %s: %s matches more than one model; use the full id:\n  %s"
                  % (who, name, "\n  ".join(found)), file=sys.stderr)
            sys.exit(2)
    elif what == "aliases":
        d = resolve()
        have = run("models", d.installed)
        for role in LISTED_ROLES:
            model = d.pick(role, have)
            mark = "" if not model or model in have else "  (not installed)"
            print("%-7s %s%s" % (role, model or "not installed", mark))
    elif what == "start":
        who, model = argv[1], argv[2]

        def start():
            d = resolve()
            if model in d.running():
                print("already loaded: %s" % model)
                return
            note("loading %s…" % model)
            d._start_and_wait(model, lambda: model in d.running())
            print("loaded: %s" % model)

        run(who, start)
    elif what == "require-installed":
        run(argv[1], lambda: resolve().require_installed(argv[2]))
    elif what == "tiiny":
        own = any(a.split("=", 1)[0] == "--device-address" for a in argv[1:])
        exec_vendor(vendor_flags(passthrough=True, address=not own), argv[1:])
    elif what == "claim":  # for a caller that captures what the vendor CLI prints
        if os.environ.get("TTT_CHANGES_DIR"):
            _claim_vendor(vendor_flags(), argv[1:])
    elif what == "manage":
        exec_vendor(vendor_flags(), argv[1:])
    elif what == "key":
        print(resolve().key)
    elif what == "shell-env":
        d = resolve(warn=True)
        for k, v in (("HOST", d.addr), ("BASE", d.base), ("MGMT", d.mgmt), ("KEY", d.key),
                     ("NAME", d.name),
                     ("KEY_SOURCE", d.key_source), ("DIRECT", "1" if d.direct else ""),
                     ("SELECTED", "1" if d.selected else ""),
                     ("VENDOR_CONFIG", d.vendor_config), ("PORT8800", d.direct_8800),
                     ("AUTH_BASE", d.auth_base)):
            print("TL_%s=%s" % (k, shlex.quote(v)))
        print("export TTT_TRACED_DEVICE=1")
    else:
        print("usage: tiinylib.py shell-env | key | require-model WHO | tiiny … | manage …",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(_cli(sys.argv[1:]))
    except DeviceError as e:
        sys.exit("ttt: %s" % e)
