"""A stand-in Tiiny device on an ephemeral loopback port. Stdlib only.

    dev = FakeDevice(key="key-a", running=[CHAT]).start()
    ... point ttt at dev.addr ...
    dev.requests      # every request: method, path, auth, body

Knobs: `locked` (everything but /api/v1/connect answers 502), `cut` (the SSE
stream closes after the first piece), `delay` (seconds per chat reply),
`finish` (the finish_reason of a chat reply, streamed or not),
`installed` (model ids on the device; default all of TYPES), `pending` (how many
/models/running polls a started model spends in `pending` first), `npu` ({model:
percent of the NPU}; unlisted models take 10), `refuse` (models whose start gets
an error), `music` (False: the music routes 404; "fail": they report an error),
`unloading` (after a stop, that many starts of the model get HTTP 409 "still unloading"),
`logs` (serve the model-log API), `mgmt` (False: /api/v1/models/* 404), `port` (default ephemeral),
`errors` ({path suffix: after}: HTTP 500 for that path once a request whose path ends in `after` came; "" is always),
`nth` ({path suffix: {n: status}}: the n-th request for that path, counted from 1, gets that HTTP status),
`replies` ({path suffix: body}: that reply, 200, in place of the built-in one). With `npu` set, a start that does
not fit unloads the largest loaded models until it does, as the real device does.
"""
import base64
import http.server
import json
import socket
import threading
import time
import urllib.parse

CHAT = "Qwen/Qwen3-8B"
CHAT2 = "Qwen/Qwen3-30B-A3B-Instruct"
ASR = "Qwen/Qwen3-ASR-1.7B"
TTS = "Supertone/supertonic-3"
EMB = "Qwen/Qwen3-Embedding-0.6B"
IMG = "Tongyi-MAI/Z-Image-Turbo"
OCR = "Qwen/Qwen3.6-35B-A3B-Turbo"
TYPES = {CHAT: "Text Generation", CHAT2: "Text Generation", OCR: "Image-Text-to-Text",
         ASR: "ASR", TTS: "Text-to-Speech", EMB: "Text Embedding", IMG: "Text-to-Image"}
CHAT_TYPES = ("Text Generation", "Image-Text-to-Text")
SPEECH = b""  # the audio `say` and `music` return, when a test sets it
INSTALLED = tuple(TYPES)  # what a FakeDevice has unless told otherwise
# Other models a test can install.
RERANK = "Qwen/Qwen3-Reranker-0.6B"
MUSIC = "tencent/SongGeneration-v2-large"
TYPES[MUSIC] = "Music Generation"  # not in INSTALLED unless a test says so
D3, D3_BIG = "vllm-sr/d3-lite", "vllm-sr/d3"  # decision models, for /v1/systemone
TYPES.update({D3: "Text Classification", D3_BIG: "Text Classification"})
TYPES.update({RERANK: "Text Reranking", "Qwen/Qwen3-Embedding-4b": "Text Embedding",
              "nvidia/Parakeet-TDT-0.6B-V3": "ASR", "hexgrad/Kokoro-82M": "Text-to-Speech",
              "google/gemma-4-26B-A4B-it": "Image-Text-to-Text"})


class FakeDevice:
    def __init__(self, key="key-a", running=(), reply="hello from the fake device",
                 locked=False, cut=False, delay=0.0, ipv6=False, gone=False, installed=None,
                 pending=0, npu=None, refuse=(), music=True, logs=False, port=0, mgmt=True,
                 replies=None, finish="stop", slow=None, info=True, bad_states=(), strict_chat=False,
                 errors=None, nth=None, unloading=0):
        self.unloading = unloading  # after a stop, this many starts of that model get the real 409 "still unloading"
        self.busy = {}  # {model: starts still refused}
        self.nth = nth or {}  # {path suffix: {n: status}}: that status for the n-th request of the path
        self.errors = errors or {}  # {path suffix: after}: a 500, once a request for `after` came ("": always)
        self.strict_chat = strict_chat  # True: chat for a model that is not loaded is a 404, as on a real unit
        self.finish = finish
        self.bad_states = bad_states  # /v1/systemone refuses a state that holds one of these
        self.info = info  # False: no /api/v1/sys/device_info, as on old firmware
        self.slow = slow  # (part of a path, seconds): such a request waits first
        self.mgmt, self.replies = mgmt, dict(replies or {})
        self.music, self.logs, self.port = music, logs, port
        self.npu, self.refuse = npu, refuse  # refuse: models whose start fails
        self.key, self.running, self.reply = key, list(running), reply
        self.ipv6 = ipv6
        self.gone = gone  # the model is listed, then unloaded before the chat call
        self.locked, self.cut, self.delay = locked, cut, delay
        self.requests, self.chat_spans = [], []
        # For a device that a person starts (examples/mock-device.py). None: no limit, as in the tests.
        self.max_body = None      # bytes: a request that says it has more gets 413, unread
        self.read_timeout = None  # seconds: a connection that sends nothing for this long is closed
        self.installed = list(INSTALLED) if installed is None else list(installed)
        self.pending, self.starting = pending, {}  # model -> polls left
        self._srv = None

    def start(self):
        dev = self

        class Handler(_Handler):
            device = dev

        class Server(http.server.ThreadingHTTPServer):
            address_family = socket.AF_INET6 if dev.ipv6 else socket.AF_INET

        self._srv = Server(("::1" if self.ipv6 else "127.0.0.1", self.port), Handler)
        self._srv.daemon_threads = True
        threading.Thread(target=self._srv.serve_forever, daemon=True).start()
        return self

    @property
    def addr(self):
        # IPv6 with a zone, the shape a link-local `deviceAddress` takes. (Loopback
        # only accepts a numeric zone; interface names are for link-local.)
        host = "[::1%1]" if self.ipv6 else "127.0.0.1"
        return "%s:%d" % (host, self._srv.server_address[1])

    def stop(self):
        self._srv.shutdown()
        self._srv.server_close()

    def share(self, model):
        return (self.npu or {}).get(model, 10)

    def fits(self, model):
        return model in self.running or (
            sum(map(self.share, self.running)) + self.share(model) <= 100)

    def paths(self, contains=""):
        return [r["path"] for r in self.requests if contains in r["path"]]


class _Handler(http.server.BaseHTTPRequestHandler):
    device = None

    def log_message(self, *a):
        pass

    def setup(self):
        self.timeout = self.device.read_timeout  # the socket's timeout, set by the base class
        super().setup()

    def send(self, status, body, ctype="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.handle_any("GET")

    def do_POST(self):
        self.handle_any("POST")

    def handle_any(self, method):
        d = self.device
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        if size < 0 or (d.max_body is not None and size > d.max_body):
            self.close_connection = True
            return self.send(413 if size > 0 else 400, {"error": "the request body is too large for the mock"
                                                       if size > 0 else "bad Content-Length"})
        try:
            raw = self.rfile.read(size)
        except OSError:  # the body did not come in time
            self.close_connection = True
            return None
        try:
            body = json.loads(raw)
        except ValueError:
            body = None
        path = urllib.parse.urlsplit(self.path).path
        d.requests.append({"method": method, "path": path,
                           "auth": self.headers.get("Authorization", ""), "body": body})
        if d.slow and d.slow[0] in path:
            time.sleep(d.slow[1])
        if path == "/api/v1/connect":  # needs no token
            return self.send(200, {"data_state": "locked" if d.locked else "unlocked"})
        if path == "/api/v1/account/unlock_with_auth_key":
            if (body or {}).get("auth_key") != d.key:
                return self.send(401, {"error": "bad key"})
            d.locked = False
            return self.send(200, {"status": "ok", "data_state": "unlocking"})
        if self.headers.get("Authorization") != "Bearer " + d.key:
            return self.send(401, {"error": "unauthorized"})
        if d.locked:
            return self.send(502, b"Bad Gateway", "text/plain")
        for suffix, after in d.errors.items():
            if path.endswith(suffix) and (not after or any(q["path"].endswith(after)
                                                           for q in d.requests[:-1])):
                return self.send(500, b"Internal Server Error", "text/plain")
        for suffix, which in d.nth.items():
            n = sum(q["path"].endswith(suffix) for q in d.requests)
            if path.endswith(suffix) and n in which:
                if suffix.endswith("/chat/completions") and isinstance(d.reply, list) and len(d.reply) > 1:
                    d.reply.pop(0)  # the refused request uses up its reply
                return self.send(which[n], {"error": {"message": "refused by the fake device"}})
        for suffix, reply in d.replies.items():
            if path.endswith(suffix):
                return self.send(200, reply)

        if path == "/v1/models":
            return self.send(200, {"data": [
                {"id": m, "type": TYPES.get(m, ""), "supports_chat": TYPES.get(m) in CHAT_TYPES}
                for m in d.running]})
        if path == "/v1/chat/completions":
            if d.gone:
                return self.send(404, {"error": {"code": "model_not_found",
                                                 "message": "model not found"}})
            return self.chat(body or {})
        if path == "/v1/embeddings":
            if body["model"] in d.starting:
                return self.send(404, {"error": {"code": 404, "type": "model_not_found"}})
            inp = body["input"]
            inp = inp if isinstance(inp, list) else [inp]
            return self.send(200, {"data": [{"index": i, "embedding": [0.5, 0.25]}
                                            for i in range(len(inp))],
                                   "usage": {"total_tokens": 3}})
        if path == "/v1/asr/recognize":
            if not any(TYPES.get(m) == "ASR" for m in d.running):
                return self.send(503, {"error": "asr not loaded"})
            return self.send(200, {"channel": {"alternatives": [{"transcript": "spoken words"}]}})
        if path == "/v1/rerank":
            if body["model"] not in d.running:
                return self.send(404, {"error": {"code": 404, "type": "model_not_found"}})
            # Longer documents score higher, listed in input order.
            return self.send(200, {"results": [
                {"index": i, "relevance_score": len(doc) / 100.0}
                for i, doc in enumerate(body["documents"])]})
        if path == "/v1/audio/speech":
            if (body or {}).get("voice") == "Z9":  # a voice the model does not have
                return self.send(400, {"error": {"message": "unknown voice"}})
            return self.send(200, SPEECH or b"RIFFfake", "audio/wav")
        if path.startswith("/v1/music/generate/") and d.music:
            if body["model"] not in d.running:
                return self.send(404, {"error": {"code": 404, "type": "model_not_found"}})
            if d.music == "fail":
                return self.send(200, {"error": "render failed"})
            return self.send(200, {"session_id": "s1", "duration": 5.0, "sample_rate": 48000,
                                   "channels": 2,
                                   "audio_data": base64.b64encode(SPEECH or b"RIFFmusic").decode()})
        if path == "/api/v1/model-logs/sessions" and d.logs:
            return self.send(200, {"items": [{"session_id": "s1", "status": "running"}]})
        if path == "/api/v1/model-logs/sessions/s1/entries" and d.logs:
            return self.send(200, {"items": [{"ts": "2026-01-01T00:00:00", "level": "info",
                                              "message": "a log line"}]})
        if path == "/v1/systemone" and method == "POST":
            body = body or {}
            if body.get("model") not in d.running:
                return self.send(404, {"error": {"code": 404, "type": "model_not_found"}})
            if not body.get("state") or not body.get("questions"):
                return self.send(400, {"error": {"message": '"state" must be provided'}})
            if any(w in body["state"] for w in d.bad_states):
                return self.send(400, {"error": {"message": "state refused"}})
            return self.send(200, {"model": body["model"], "answers": {
                name: self.answer(q) for name, q in body["questions"].items()}})
        if path == "/api/v1/sys/device_info" and d.info:
            return self.send(200, {"sn": "SN123", "sku_number": "P1", "device_model_name": "Pocket",
                                   "device_model_version": "1.0", "ram": "32G"})
        if path == "/api/v1/sys/storage":
            return self.send(200, {"data": {"total_bytes": 800 * 2 ** 30,
                                            "used_bytes": 300 * 2 ** 30,
                                            "remaining_bytes": 500 * 2 ** 30}})
        if path == "/api/v1/statistics/week_usage":
            if "start_date=" not in self.path:
                return self.send(422, {"error": {"message": "start_date: Field required"}})
            one = {"prompt_tokens": 1000, "completion_tokens": 20, "total_tokens": 1020,
                   "request_count": 2}
            return self.send(200, {"2026-01-01": {CHAT: one}, "2026-01-02": {},
                                   "2026-01-03": {CHAT: one, EMB: dict(one, request_count=1)}})
        if path == "/api/services":
            return self.send(200, [
                {"id": "a", "name": "openwebui", "status": "stopped",
                 "ports": [{"host_port": 9891}], "compose_file": "SECRET-COMPOSE"},
                {"id": "b", "name": "evil\x1b[2J", "status": "running", "ports": []}])
        if path == "/v1/images/generations":
            return self.send(200, {"data": [{"b64_json": base64.b64encode(b"PNGfake").decode()}]})

        if path.startswith("/api/v1/models/") and not d.mgmt:
            return self.send(404, {"error": "no such route"})
        if path == "/api/v1/models/storage":
            return self.send(200, {"success": True, "data": {
                "total_size_bytes": 3 * 2 ** 30, "model_count": 2, "models": [
                    {"model_id": EMB, "size_bytes": 2 ** 30},
                    {"model_id": CHAT, "size_bytes": 2 * 2 ** 30}]}})
        if path == "/api/v1/models/running":
            for m in list(d.starting):
                d.starting[m] -= 1
                if d.starting[m] < 0:
                    del d.starting[m]
                    d.running.append(m)
            waiting = list(d.starting)
            return self.send(200, {"running": list(d.running), "pending": waiting, "instances": {"running": [
                {"model_id": m, "npu_usage": d.share(m), "active_request_count": 0} for m in d.running],
                "pending": waiting}})
        if path == "/api/v1/models/":
            return self.send(200, [{"model_id": m, "type": TYPES.get(m, ""),
                                    "total_size": 2 ** 30,
                                    "status": "running" if m in d.running else "downloaded"}
                                   for m in d.installed])
        if path == "/api/v1/models/npu/status":
            used = 40 if d.npu is None else sum(map(d.share, d.running))
            return self.send(200, {"npu_total": 100, "npu_used": used,
                                   "npu_available": 100 - used})
        if path.endswith("/unload_candidate") and method == "GET":
            model = urllib.parse.unquote(path[len("/api/v1/models/"):-len("/unload_candidate")])
            if model not in d.installed:
                return self.send(404, {"error": {"message": "Model %s not found." % model}})
            used = sum(map(d.share, d.running))
            reply = {"unload_required": d.npu is not None and not d.fits(model),
                     "npu_required": d.share(model), "npu_available": 100 - used,
                     "target_model": {"model_id": model, "npu_usage": d.share(model)}}
            if reply["unload_required"]:
                reply["candidate"] = {"model_id": max(d.running, key=d.share)}
            return self.send(200, reply)
        if path == "/api/v1/models/unload_all":
            d.running.clear()
            return self.send(200, {})
        if path.startswith("/api/v1/models/") and method == "POST":
            model, _, verb = path[len("/api/v1/models/"):].rpartition("/")
            model = urllib.parse.unquote(model)
            if verb == "start":
                if d.busy.get(model):
                    d.busy[model] -= 1
                    return self.send(409, {"error": {"code": "CONFLICT", "message":
                                                     "Model %s is still unloading. Try again after the previous "
                                                     "unload finishes." % model}})
                if model in d.refuse:
                    return self.send(500, b"Internal Server Error", "text/plain")
                # The real device answers 200 even for a model it does not have.
                if model in d.installed and model not in d.running:
                    while d.npu is not None and d.running and not d.fits(model):
                        d.running.remove(max(d.running, key=d.share))
                    if d.pending:
                        d.starting[model] = d.pending
                    else:
                        d.running.append(model)
                return self.send(200, {})
            if verb == "stop":
                if model in d.running:
                    d.running.remove(model)
                    if d.unloading:
                        d.busy[model] = d.unloading
                return self.send(200, {})
        if path == "/api/v1/boom":
            return self.send(500, b"Internal Server Error", "text/plain")
        return self.send(404, {"error": "no such route"})

    @staticmethod
    def answer(q):
        """Like the real device, the question is read from `instructions` only."""
        if q["type"] == "choice":
            names = list(q["criteria"])
            probs = {n: (0.9 if i == len(names) - 1 else 0.1 / (len(names) - 1))
                     for i, n in enumerate(names)}
            return {"type": "choice", "choice": names[-1], "probabilities": probs}
        if q["type"] == "score":
            levels = {str(i): t for i, t in enumerate(q["criteria"])}
            return {"type": "score", "score": 1.25, "legend": levels,
                    "probabilities": {i: 1 / len(levels) for i in levels}}
        return {"type": "noul", "noul": 0.2 if "praise" in q.get("instructions", "") else 0.9}

    def chat(self, body):
        d = self.device
        if isinstance(d.reply, list):  # one reply for each chat request; the last one repeats
            d = type("Turn", (), {})()
            d.__dict__.update(self.device.__dict__)
            d.chat_spans = self.device.chat_spans
            d.reply = self.device.reply.pop(0) if len(self.device.reply) > 1 else self.device.reply[0]
        if d.strict_chat and body.get("model") not in d.running:
            return self.send(404, {"error": {"code": "model_not_found",
                                             "message": "model not found"}})
        began = time.time()
        time.sleep(d.delay)
        d.chat_spans.append((began, time.time()))
        if not body.get("stream"):
            if isinstance(d.reply, dict):  # a scripted message, such as one with tool_calls
                return self.send(200, {"choices": [{"message": d.reply, "finish_reason": "tool_calls"}]})
            return self.send(200, {"choices": [{"message": {"content": d.reply},
                                                "finish_reason": d.finish}]})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()  # HTTP/1.0: closing the connection ends the body
        half = max(1, len(d.reply) // 2)
        for i, piece in enumerate((d.reply[:half], d.reply[half:])):
            last = i == 1
            chunk = {"choices": [{"delta": {"content": piece},
                                  "finish_reason": d.finish if last else None}]}
            self.wfile.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
            self.wfile.flush()
            if d.cut:
                return
        self.wfile.write(b"data: [DONE]\n\n")
