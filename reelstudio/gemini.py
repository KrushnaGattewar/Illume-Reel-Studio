"""Optional cloud helper: Google Gemini (free-tier API) over plain REST. Off unless the user turns it on.

- key from the GEMINI_API_KEY environment variable (never stored in project files)
- model picked automatically from the account's own model list (override with GEMINI_MODEL)
- every call is counted in a small local file, because the API does not report remaining quota
- any failure raises GeminiError with a kind, so callers can fall back to the local model
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import time
from pathlib import Path

BASE = os.environ.get("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")


class GeminiError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind          # nokey | auth | quota | network | model | other


def jpeg_bytes(path: str | Path, width: int = 512, quality: int = 70) -> bytes:
    """Downscaled JPEG: fewer tokens, less data leaves the machine."""
    from PIL import Image

    im = Image.open(path).convert("RGB")
    if im.width > width:
        im = im.resize((width, max(1, int(im.height * width / im.width))))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


SLEEP = time.sleep          # replaced in tests


def rank_models(names: list[str]) -> list[str]:
    """Flash models, best first: newest stable Flash, then Flash-Lite, then previews."""
    def score(n: str):
        short = n.split("/")[-1]
        m = re.match(r"gemini-(\d+(?:\.\d+)?)-flash(-lite)?(-[\w.-]+)?$", short)
        if not m:
            return None
        bad = any(w in short for w in ("preview", "exp", "image", "tts", "audio", "live", "thinking", "latest"))
        return (0 if bad else 1, 0 if m.group(2) else 1, float(m.group(1)))
    return [n for _, n in sorted(((score(n), n) for n in names if score(n)), reverse=True)]


def pick_model(names: list[str]) -> str | None:
    r = rank_models(names)
    return r[0] if r else None


class GeminiClient:
    def __init__(self, key: str | None = None, model: str | None = None, usage_path: str | Path = "gemini_usage.json"):
        self.key = key if key is not None else os.environ.get("GEMINI_API_KEY", "")
        self.model = model or os.environ.get("GEMINI_MODEL") or None
        self.pinned = bool(self.model)           # a model chosen by the user is never swapped
        self.fallbacks: list[str] = []
        self.usage_path = Path(usage_path)

    # -------------------------------------------------------------- http
    def _req(self, method: str, path: str, body: dict | None = None, timeout: int = 60) -> dict:
        import requests

        if not self.key:
            raise GeminiError("nokey", "No key found. Set the GEMINI_API_KEY environment variable and restart the app.")
        try:
            r = requests.request(method, f"{BASE}/{path}", headers={"x-goog-api-key": self.key,
                                 "Content-Type": "application/json"}, json=body, timeout=(15, timeout))
        except requests.Timeout:
            raise GeminiError("busy", "Gemini did not answer in time (slow or overloaded on Google's side).") from None
        except requests.RequestException as e:
            raise GeminiError("network", f"Cannot reach Gemini (internet or firewall): {type(e).__name__}") from None
        if r.status_code == 200:
            return r.json()
        try:
            err = r.json().get("error", {})
        except ValueError:
            err = {}
        msg = err.get("message", r.text[:200])
        if r.status_code == 429:
            raise GeminiError("quota", "Free-tier limit reached for now (too many requests or tokens). "
                                       "The app will use the local model instead. " + msg[:120])
        if r.status_code in (400, 401, 403) and ("API key" in msg or r.status_code in (401, 403)):
            raise GeminiError("auth", "Gemini rejected the key (invalid, expired, or not allowed): " + msg[:140])
        if r.status_code in (500, 502, 503, 504):
            raise GeminiError("busy", "Gemini is overloaded on Google's side right now (temporary). " + msg[:100])
        if r.status_code == 404:
            raise GeminiError("model", f"Model not found: {msg[:140]}")
        raise GeminiError("other", f"Gemini error {r.status_code}: {msg[:200]}")

    # -------------------------------------------------------------- connection check
    def list_models(self) -> list[str]:
        out, token = [], ""
        for _ in range(5):
            d = self._req("GET", "models?pageSize=100" + (f"&pageToken={token}" if token else ""))
            out += [m["name"] for m in d.get("models", []) if "generateContent" in m.get("supportedGenerationMethods", [])]
            token = d.get("nextPageToken", "")
            if not token:
                break
        return out

    def ensure_model(self) -> str:
        if not self.model:
            ranked = rank_models(self.list_models())
            if not ranked:
                raise GeminiError("model", "No suitable Gemini Flash model is available to this key.")
            self.model = ranked[0].split("/")[-1]
            self.fallbacks = [n.split("/")[-1] for n in ranked[1:3]]
        return self.model

    def check(self, real_request: bool = False) -> dict:
        """Step 1 (free, uses no generation quota): key accepted + model list. Step 2 (optional): a tiny real request."""
        res = {"ok": False, "kind": "", "message": "", "model": "", "latency_ms": None}
        try:
            self.ensure_model()
            res["model"] = self.model
            res.update(ok=True, message=f"Key accepted. Using model {self.model}.")
            if real_request:
                t = time.time()
                out = self.generate_json('Reply with exactly this JSON: {"ok": true}', purpose="connection test")
                res["latency_ms"] = int((time.time() - t) * 1000)
                res["message"] = (f"Connected. A real request to {self.model} worked "
                                  f"({res['latency_ms']} ms)." if out.get("ok") else "Reply was unexpected.")
                res["ok"] = bool(out.get("ok"))
        except GeminiError as e:
            res.update(ok=False, kind=e.kind, message=str(e))
        return res

    # -------------------------------------------------------------- generation
    def generate_json(self, prompt: str, images: list[bytes] | None = None, temperature: float = 0.3,
                      purpose: str = "") -> dict:
        self.ensure_model()
        parts = [{"text": prompt}] + [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(b).decode()}}
                                      for b in images or []]
        cfg = {"temperature": temperature, "responseMimeType": "application/json"}
        if getattr(self, "think_off", True):
            cfg["thinkingConfig"] = {"thinkingBudget": 0}      # we only need extraction, not long reasoning: much faster
        body = {"contents": [{"role": "user", "parts": parts}], "generationConfig": cfg}
        d = None
        t_start = time.time()
        for model in [self.model] + ([] if self.pinned else self.fallbacks):
            for attempt in range(3):                       # busy servers usually recover within seconds
                if time.time() - t_start > 60:             # never keep the user waiting more than about a minute
                    break
                try:
                    d = self._req("POST", f"models/{model}:generateContent", body, timeout=75)
                    break
                except GeminiError as e:
                    if e.kind == "other" and "think" in str(e).lower() and "thinkingConfig" in body["generationConfig"]:
                        self.think_off = False                 # this model rejects the setting: send without it
                        del body["generationConfig"]["thinkingConfig"]
                        continue
                    if e.kind != "busy":
                        raise
                    if attempt < 2:
                        SLEEP(2 * (attempt + 1) + 1)
            if d is not None:
                self.last_model = model
                break
        if d is None:
            raise GeminiError("busy", "Gemini is overloaded on Google's side right now. I retried and also tried "
                                      "other models. Try again in a minute, or type the text yourself.")
        um = d.get("usageMetadata", {})
        self._count(um.get("promptTokenCount", 0), um.get("candidatesTokenCount", 0), purpose)
        try:
            text = d["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
        except (KeyError, IndexError, ValueError):
            raise GeminiError("other", "Gemini returned an answer the app could not read as JSON.") from None

    # -------------------------------------------------------------- usage counter (our own; the API has no 'remaining')
    def _load(self) -> dict:
        try:
            return json.loads(self.usage_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _count(self, tin: int, tout: int, purpose: str) -> None:
        d = self._load()
        day = time.strftime("%Y-%m-%d")
        row = d.setdefault(day, {"requests": 0, "tokens_in": 0, "tokens_out": 0})
        row["requests"] += 1
        row["tokens_in"] += int(tin)
        row["tokens_out"] += int(tout)
        d["last"] = {"time": time.strftime("%H:%M:%S"), "tokens": int(tin) + int(tout), "purpose": purpose, "day": day}
        try:
            self.usage_path.parent.mkdir(parents=True, exist_ok=True)
            self.usage_path.write_text(json.dumps(d, indent=1), encoding="utf-8")
        except OSError:
            pass

    def usage(self) -> dict:
        d = self._load()
        row = d.get(time.strftime("%Y-%m-%d"), {"requests": 0, "tokens_in": 0, "tokens_out": 0})
        return {"requests": row["requests"], "tokens": row["tokens_in"] + row["tokens_out"], "last": d.get("last")}


def usage_text(c: GeminiClient, req_limit: int = 0, tok_limit: int = 0) -> str:
    u = c.usage()

    def bar(v, lim):
        if not lim:
            return f"{v:,}"
        pct = min(100, round(100 * v / lim))
        return f"{v:,} / {lim:,}  [{'#' * (pct // 10)}{'.' * (10 - pct // 10)}] {pct}%"
    last = u["last"]
    lt = f"\nLast call: {last['time']}, {last['tokens']:,} tokens ({last['purpose'] or 'request'})" if last else ""
    return (f"Today (counted by this app on this computer):\n  Requests: {bar(u['requests'], req_limit)}\n"
            f"  Tokens:   {bar(u['tokens'], tok_limit)}{lt}\n"
            "Limits are the numbers you type from Google AI Studio; this is not a live reading from Google.")


# -------------------------------------------------------------- reading a clip
def read_clip_text(c: GeminiClient, frames: list[Path], sections: list[tuple[int, float, float]], language_hint: str = "",
                   ready: list[Path] | None = None) -> dict:
    """One request for the whole clip: the text visible in each section, and whether the clip has captions of its own.
    `ready` (the studio always uses this): one already blurred, user-approved picture per section; these are exactly
    what is sent. Without it, `frames` are 1-per-second PNGs named f_001.png (second 0)... (used by tests only).
    `sections` = (id, start, end)."""
    picks = []
    if ready is not None:
        if len(ready) != len(sections):
            raise ValueError("Need exactly one picture per section.")
        picks = [(sid, Path(f)) for (sid, _a, _b), f in zip(sections, ready)]
    else:
        for sid, a, b in sections:
            t = a + 0.75 * (b - a)                       # late in the section: animations have finished
            picks.append((sid, frames[min(len(frames) - 1, max(0, int(t)))]))
    prompt = (
        "These are frames from a short promotional video, one per section, in order. For each frame, write the text "
        "that is visible on screen, exactly as shown and in the original language and script (do not translate). "
        "Join separate text blocks with '. '. Ignore tiny logos and watermarks. Also say whether the video burns in "
        "spoken-word subtitles (captions that follow speech), as opposed to headings and labels. Return JSON: "
        '{"sections":[{"id":1,"onscreen":"..."}],"has_captions":false,"brief":"one sentence: what the video promotes"}.\n'
        "Section ids in order: " + ", ".join(str(s) for s, _ in picks)
    )
    d = c.generate_json(prompt, [jpeg_bytes(f) for _, f in picks], purpose="read on-screen text")
    return {"sections": {int(x["id"]): str(x.get("onscreen", "")).strip() for x in d.get("sections", []) if "id" in x},
            "has_captions": bool(d.get("has_captions", False)), "brief": str(d.get("brief", "")).strip()}


def describe_screenshots(c: GeminiClient, images: list[str], card: dict | None = None) -> list[str]:
    """One short factual description per screenshot, in order (used to write one line per screen)."""
    ctx = f" The project is: {card.get('project_name', '')}. {card.get('what_it_does', '')}" if card else ""
    prompt = (
        f"These are {len(images)} screenshots of a software product, in order.{ctx} For each, write one short factual "
        "description (at most 25 words): which screen it is and the main things visible, using the labels shown. "
        "Describe only what you can see; do not guess. Do not copy personal data such as names, phone numbers or emails. "
        'Return JSON: {"screenshots":[{"id":1,"desc":"..."}]}'
    )
    d = c.generate_json(prompt, [jpeg_bytes(p, 640) for p in images], purpose="describe screenshots")
    by = {int(x["id"]): str(x.get("desc", "")).strip() for x in d.get("screenshots", []) if "id" in x}
    return [by.get(i + 1, "") for i in range(len(images))]
