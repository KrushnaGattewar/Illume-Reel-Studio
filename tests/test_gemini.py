"""Run: python tests/test_gemini.py   (uses a local fake Gemini server, no internet, no key)"""
import json, os, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

MODE = {"m": "ok"}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, obj):
        b = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.headers.get("x-goog-api-key") != "good":
            return self._send(400, {"error": {"message": "API key not valid. Please pass a valid API key."}})
        self._send(200, {"models": [{"name": "models/gemini-2.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
                                    {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                                    {"name": "models/gemini-3-flash-preview", "supportedGenerationMethods": ["generateContent"]},
                                    {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]}]})
    def do_POST(self):
        n = int(self.headers["Content-Length"]); body = json.loads(self.rfile.read(n))
        if MODE["m"] == "busy_all" or (MODE["m"] == "busy_first" and "gemini-2.5-flash:" in self.path):
            return self._send(503, {"error": {"message": "This model is currently experiencing high demand."}})
        if MODE["m"] == "quota":
            return self._send(429, {"error": {"message": "Resource exhausted"}})
        if MODE["m"] == "nothink" and "thinkingConfig" in body["generationConfig"]:
            return self._send(400, {"error": {"message": "Thinking budget is not supported for this model."}})
        txt = body["contents"][0]["parts"][0]["text"]
        out = {"ok": True} if "ok" in txt and "Reply" in txt else {"sections": [{"id": 1, "onscreen": "नमस्ते"}], "has_captions": False, "brief": "x"}
        self._send(200, {"candidates": [{"content": {"parts": [{"text": json.dumps(out, ensure_ascii=False)}]}}],
                         "usageMetadata": {"promptTokenCount": 300, "candidatesTokenCount": 20}})


def setup():
    srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ["GEMINI_BASE_URL"] = f"http://127.0.0.1:{srv.server_port}/v1beta"
    import importlib, reelstudio.gemini as g; importlib.reload(g); return g


def test_all():
    g = setup(); d = tempfile.mkdtemp(); up = Path(d) / "u.json"
    assert g.pick_model(["models/gemini-2.5-flash-lite", "models/gemini-3-flash-preview", "models/gemini-2.5-flash"]) == "models/gemini-2.5-flash"
    r = g.GeminiClient("", usage_path=up).check(); assert r["kind"] == "nokey"
    r = g.GeminiClient("bad", usage_path=up).check(); assert r["kind"] == "auth", r
    c = g.GeminiClient("good", usage_path=up); r = c.check(); assert r["ok"] and r["model"] == "gemini-2.5-flash", r
    r = c.check(real_request=True); assert r["ok"] and r["latency_ms"] is not None, r
    u = c.usage(); assert u["requests"] == 1 and u["tokens"] == 320, u
    assert "1 / 10" in g.usage_text(c, 10, 0)
    g.SLEEP = lambda s: None
    MODE["m"] = "busy_first"
    c2 = g.GeminiClient("good", usage_path=up); assert c2.check(real_request=True)["ok"] and c2.last_model != "gemini-2.5-flash"
    MODE["m"] = "busy_all"
    assert g.GeminiClient("good", usage_path=up).check(real_request=True)["kind"] == "busy"
    MODE["m"] = "nothink"
    assert g.GeminiClient("good", usage_path=up).check(real_request=True)["ok"]
    MODE["m"] = "quota"
    r = g.GeminiClient("good", usage_path=up).check(real_request=True); assert r["kind"] == "quota", r
    MODE["m"] = "ok"
    glob = sorted(Path("/tmp/clip2").glob("g_*.png"))
    if glob:
        out = g.read_clip_text(c, glob, [(1, 0.0, 5.0)])
        assert out["sections"][1] == "नमस्ते" and out["has_captions"] is False
    g.BASE = "http://127.0.0.1:9/v1beta"
    assert g.GeminiClient("good", usage_path=up).check()["kind"] == "network"


if __name__ == "__main__":
    test_all(); print("ok test_all")
