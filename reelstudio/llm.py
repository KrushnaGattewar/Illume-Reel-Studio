"""Script generation. OllamaLLM is the real one; MockLLM is for tests (no model needed)."""
from __future__ import annotations

import json
import re

from .config import LANG_RULES


def invented_numbers(text: str, card: dict) -> list[str]:
    """Numbers in the narration that do not appear in the project card (likely invented)."""
    card_text = json.dumps(card, ensure_ascii=False)
    return [n for n in re.findall(r"\d+", text) if n not in card_text]


def _validate(shots, roles, card) -> list[str]:
    problems = []
    if not isinstance(shots, list) or len(shots) != len(roles):
        return [f"Expected exactly {len(roles)} shots."]
    for i, s in enumerate(shots, 1):
        text = (s.get("narration") or "").strip() if isinstance(s, dict) else ""
        if not text:
            problems.append(f"Shot {i} has empty narration.")
            continue
        bad = invented_numbers(text, card)
        if bad:
            problems.append(f"Shot {i} uses numbers not in the card: {bad}. Remove them.")
    return problems


class OllamaLLM:
    def __init__(self, model: str = "qwen3.5:4b", host: str = "http://localhost:11434"):
        self.model, self.host = model, host

    def unload(self) -> None:
        """Ask Ollama to free the model (and its GPU memory) right now, before the voice model loads."""
        import requests

        try:
            requests.post(f"{self.host}/api/generate", json={"model": self.model, "keep_alive": 0}, timeout=15)
        except requests.RequestException:
            pass

    def _chat(self, system: str, user: str, temperature: float = 0.6, timeout: int = 900) -> dict:
        import requests

        try:
            return self._chat_raw(requests, system, user, temperature, timeout)
        except requests.ConnectionError:
            raise RuntimeError("Cannot reach Ollama. Start it (open the Ollama app or run `ollama serve`), "
                               "then run again.") from None

    def _chat_raw(self, requests, system: str, user: str, temperature: float, timeout: int = 900) -> dict:
        r = requests.post(
            f"{self.host}/api/chat",
            json={
                "model": self.model, "stream": False, "think": False, "format": "json",
                "keep_alive": "2m", "options": {"temperature": temperature, "num_ctx": 4096},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            },
            timeout=timeout,
        )
        r.raise_for_status()
        return json.loads(r.json()["message"]["content"])

    def generate_script(self, card: dict, language: str, roles: list[str], words_per_shot: int) -> list[str]:
        system = (
            "You write short voiceover scripts for Instagram Reels for a software company.\n"
            f"{LANG_RULES[language]}\n"
            "Tone: professional, confident, engaging. Female narrator. No emojis.\n"
            "STRICT RULES:\n"
            "- Use ONLY facts from the project card. Never invent clients, numbers, percentages, awards or features.\n"
            '- If "result" is empty, talk about benefits implied by the features, with no numbers.\n'
            f"- Exactly {len(roles)} shots with these roles in order: {roles}.\n"
            f"- Each shot about {words_per_shot} words (never more than {words_per_shot + 4}).\n"
            "- The cta shot must invite the viewer to contact the company or comment below.\n"
            '- Output ONLY JSON: {"shots":[{"role":"hook","narration":"..."}]}'
        )
        user = "Project card:\n" + json.dumps(card, ensure_ascii=False, indent=2)
        feedback = ""
        for _ in range(3):
            data = self._chat(system, user + feedback)
            shots = data.get("shots", data) if isinstance(data, dict) else data
            problems = _validate(shots, roles, card)
            if not problems:
                return [s["narration"].strip() for s in shots]
            feedback = "\n\nYour previous answer had problems. Fix them:\n- " + "\n- ".join(problems)
        raise RuntimeError("The model could not produce a valid script after 3 tries: " + "; ".join(problems))

    def rewrite_line(self, card: dict, language: str, role: str, previous: str, words: int) -> str:
        """A fresh alternative for ONE narration line (the dashboard's Regenerate button)."""
        system = (
            f"{LANG_RULES[language]}\n"
            "You write one voiceover line for an Instagram Reel for a software company. Tone: professional, "
            f"confident, engaging. The line's role in the reel is: {role}.\n"
            "STRICT RULES: use ONLY facts from the project card; never invent numbers, clients or features; "
            f"about {words} words (never more than {words + 4}); it must differ clearly from the previous line.\n"
            'Output ONLY JSON: {"narration":"..."}'
        )
        user = "Project card:\n" + json.dumps(card, ensure_ascii=False, indent=2) + f"\n\nPrevious line: {previous}"
        for _ in range(3):
            out = self._chat(system, user, temperature=0.9).get("narration", "").strip()
            if out and out != previous.strip() and not invented_numbers(out, card):
                return out
        return previous

    def shorten_line(self, text: str, max_words: int, language: str, card: dict) -> str:
        system = (
            f"{LANG_RULES[language]}\n"
            f"Rewrite the narration line so it has at most {max_words} words. Keep the meaning and the same language "
            'style. Do not add facts or numbers. Output ONLY JSON: {"narration":"..."}'
        )
        import requests
        for _ in range(2):
            try:
                out = self._chat(system, text, temperature=0.3, timeout=120).get("narration", "").strip()
            except requests.Timeout:
                print("  The script model did not answer in 2 minutes; keeping this line as it is.")
                return text                 # the fit step will use smaller gaps and a small speed-up instead
            if out and len(out.split()) < len(text.split()) and not invented_numbers(out, card):
                return out
        return " ".join(text.split()[:max_words])

    def generate_clip_script(self, onscreen: list[str], budgets: list[int], language: str, brief: str) -> list[str]:
        """One narration line per section of a premade clip, written from that section's on-screen text."""
        system = (
            "You write the voiceover for an existing promotional video. The video is already edited; you write what "
            "the narrator says while each section is on screen.\n"
            f"{LANG_RULES[language]}\n"
            "Tone: professional, confident, engaging. No emojis.\n"
            "STRICT RULES:\n"
            "- Each line must say what that section's on-screen text says, in natural spoken words. Do not talk about "
            "another section's content.\n"
            "- Use ONLY facts from the on-screen text and the brief. Never invent numbers, clients or features.\n"
            "- Each line must have at most the given number of words. Short is fine.\n"
            "- Do not read email addresses aloud; for a contact section say to contact us or comment below.\n"
            f"- Exactly {len(onscreen)} lines, in order.\n"
            '- Output ONLY JSON: {"lines":["...", "..."]}'
        )
        sections = "\n".join(f"{i + 1}. (max {b} words) on-screen: {t}" for i, (t, b) in enumerate(zip(onscreen, budgets)))
        user = f"Brief: {brief}\n\nSections:\n{sections}"
        src = {"on_screen_text": " ".join(onscreen), "brief": brief}
        feedback, last, hard = "", None, []
        for _ in range(3):
            data = self._chat(system, user + feedback)
            lines = data.get("lines", data) if isinstance(data, dict) else data
            problems, hard = [], []
            if not isinstance(lines, list) or len(lines) != len(onscreen):
                problems.append(f"Return exactly {len(onscreen)} lines.")
                hard = problems[:]
            else:
                lines = [str(x).strip() for x in lines]
                for i, (t, b) in enumerate(zip(lines, budgets)):
                    if not t:
                        problems.append(f"Line {i + 1} is empty."); hard.append(problems[-1])
                    if len(t.split()) > b + 2:
                        problems.append(f"Line {i + 1} has {len(t.split())} words; maximum is {b}.")
                    bad = invented_numbers(t, src)
                    if bad:
                        problems.append(f"Line {i + 1} uses numbers not on screen: {bad}."); hard.append(problems[-1])
                last = lines
            if not problems:
                return lines
            feedback = "\n\nYour previous answer had problems. Fix them:\n- " + "\n- ".join(problems)
        if last is not None and not hard:                     # only too-long lines left: trim them one by one
            return [self.shorten_line(t, b, language, src) if len(t.split()) > b + 2 else t
                    for t, b in zip(last, budgets)]
        raise RuntimeError("The model could not write a valid clip script after 3 tries: " + "; ".join(hard or problems))

    def generate_bound_script(self, card: dict, language: str, shots: list[dict], words_per_shot: int) -> list[str]:
        """One line per shot. Shots that show a screenshot come with a description; the line must talk about THAT screen."""
        system = (
            "You write short voiceover scripts for Instagram Reels for a software company.\n"
            f"{LANG_RULES[language]}\n"
            "Tone: professional, confident, engaging. No emojis.\n"
            "STRICT RULES:\n"
            "- Use ONLY facts from the project card and the screen descriptions. Never invent clients, numbers, "
            "percentages, awards or features.\n"
            "- When a shot has a 'screen' description, the line is spoken while that screenshot is on screen, so it must "
            "talk about what that screen shows and nothing from another screen.\n"
            f"- Exactly {len(shots)} lines, in order, matching the roles.\n"
            f"- Each line about {words_per_shot} words (never more than {words_per_shot + 4}).\n"
            "- The cta line must invite the viewer to contact the company or comment below.\n"
            '- Output ONLY JSON: {"lines":["...", "..."]}'
        )
        user = ("Project card:\n" + json.dumps(card, ensure_ascii=False, indent=2) + "\n\nShots:\n"
                + "\n".join(f"{i + 1}. role={x['role']}" + (f"; screen: {x['screen']}" if x.get("screen") else "")
                            for i, x in enumerate(shots)))
        src = {"card": card, "screens": [x.get("screen", "") for x in shots]}
        feedback, last, hard = "", None, []
        for _ in range(3):
            data = self._chat(system, user + feedback)
            lines = data.get("lines", data) if isinstance(data, dict) else data
            problems, hard = [], []
            if not isinstance(lines, list) or len(lines) != len(shots):
                problems.append(f"Return exactly {len(shots)} lines."); hard = problems[:]
            else:
                lines = [str(x).strip() for x in lines]
                for i, t in enumerate(lines):
                    if not t:
                        problems.append(f"Line {i + 1} is empty."); hard.append(problems[-1])
                    if len(t.split()) > words_per_shot + 4:
                        problems.append(f"Line {i + 1} has {len(t.split())} words; maximum is {words_per_shot + 4}.")
                    bad = invented_numbers(t, src)
                    if bad:
                        problems.append(f"Line {i + 1} uses numbers not in the card or screens: {bad}."); hard.append(problems[-1])
                last = lines
            if not problems:
                return lines
            feedback = "\n\nYour previous answer had problems. Fix them:\n- " + "\n- ".join(problems)
        if last is not None and not hard:
            return [self.shorten_line(t, words_per_shot + 4, language, src) if len(t.split()) > words_per_shot + 4 else t
                    for t in last]
        raise RuntimeError("The model could not write a valid script after 3 tries: " + "; ".join(hard or problems))


# ---------------------------------------------------------------- Gemini (optional, text only) and the fallback wrapper
class GeminiLLM:
    """Same interface as OllamaLLM, answered by Gemini. Compact prompts, one request per script: small token use."""

    def __init__(self, client):
        self.c = client

    def unload(self) -> None:
        pass

    def _json(self, prompt: str, purpose: str, temperature: float = 0.5) -> dict:
        return self.c.generate_json(prompt, temperature=temperature, purpose=purpose)

    def _lines(self, prompt: str, purpose: str, n: int, src: dict, max_words: list[int]) -> list[str]:
        feedback = ""
        problems: list[str] = []
        for _ in range(2):
            d = self._json(prompt + feedback, purpose)
            lines = d.get("lines", d) if isinstance(d, dict) else d
            problems = []
            if not isinstance(lines, list) or len(lines) != n:
                problems.append(f"Return exactly {n} lines.")
            else:
                lines = [str(x).strip() for x in lines]
                for i, (t, mw) in enumerate(zip(lines, max_words)):
                    if not t:
                        problems.append(f"Line {i + 1} is empty.")
                    elif len(t.split()) > mw:
                        problems.append(f"Line {i + 1} has {len(t.split())} words; maximum {mw}.")
                    bad = invented_numbers(t, src)
                    if bad:
                        problems.append(f"Line {i + 1} uses numbers not in the source: {bad}.")
            if not problems:
                return lines
            feedback = "\nProblems with your last answer, fix them: " + " ".join(problems)
        raise RuntimeError("Gemini could not write valid lines: " + "; ".join(problems))

    @staticmethod
    def _card(card: dict) -> str:
        return json.dumps(card, ensure_ascii=False, separators=(",", ":"))

    def generate_script(self, card, language, roles, words_per_shot):
        prompt = (f"{LANG_RULES[language]}\nWrite voiceover lines for an Instagram Reel for a software company. Tone: "
                  "professional, confident, engaging, no emojis. Use ONLY facts in the card; never invent numbers, "
                  f"clients, awards or features. Roles in order: {roles}. About {words_per_shot} words per line "
                  f"(max {words_per_shot + 3}). The cta line invites the viewer to contact the company or comment "
                  f'below. Return JSON {{"lines":[...]}} with exactly {len(roles)} lines.\nCard: {self._card(card)}')
        return self._lines(prompt, "write script", len(roles), card, [words_per_shot + 3] * len(roles))

    def generate_bound_script(self, card, language, shots, words_per_shot):
        listing = "; ".join(f"{i + 1}) {x['role']}" + (f" [screen shows: {x['screen']}]" if x.get("screen") else "")
                            for i, x in enumerate(shots))
        prompt = (f"{LANG_RULES[language]}\nWrite voiceover lines for an Instagram Reel for a software company. Tone: "
                  "professional, confident, engaging, no emojis. Use ONLY facts in the card and screen descriptions; "
                  "never invent numbers, clients or features. A line with a screen is spoken while that screenshot is "
                  "visible, so it must talk about that screen only. "
                  f"Shots: {listing}. About {words_per_shot} words per line (max {words_per_shot + 3}). The cta line "
                  f'invites the viewer to contact the company or comment below. Return JSON {{"lines":[...]}} with '
                  f"exactly {len(shots)} lines.\nCard: {self._card(card)}")
        src = {"card": card, "screens": [x.get("screen", "") for x in shots]}
        return self._lines(prompt, "write script", len(shots), src, [words_per_shot + 3] * len(shots))

    def generate_clip_script(self, onscreen, budgets, language, brief):
        listing = "; ".join(f"{i + 1}) (max {b} words) on screen: {t}" for i, (t, b) in enumerate(zip(onscreen, budgets)))
        prompt = (f"{LANG_RULES[language]}\nWrite the voiceover for an existing promo video, one line per section, "
                  "saying what that section's on-screen text says in natural spoken words. Use ONLY the on-screen text "
                  "and the brief; never invent numbers or features; do not read email addresses aloud (say contact us "
                  f'or comment below). Brief: {brief}. Sections: {listing}. Return JSON {{"lines":[...]}} with exactly '
                  f"{len(onscreen)} lines.")
        src = {"on_screen_text": " ".join(onscreen), "brief": brief}
        return self._lines(prompt, "write clip script", len(onscreen), src, [b + 2 for b in budgets])

    def rewrite_line(self, card, language, role, previous, words):
        prompt = (f"{LANG_RULES[language]}\nWrite ONE different voiceover line (role: {role}, about {words} words, max "
                  f"{words + 3}) for an Instagram Reel for a software company. Use ONLY facts in the card; no invented "
                  f'numbers. It must differ clearly from: "{previous}". Return JSON {{"lines":["..."]}}.\n'
                  f"Card: {self._card(card)}")
        try:
            out = self._lines(prompt, "rewrite line", 1, card, [words + 3])[0]
        except RuntimeError:
            return previous
        return out if out != previous.strip() else previous

    def shorten_line(self, text, max_words, language, card):
        prompt = (f"{LANG_RULES[language]}\nRewrite this voiceover line in at most {max_words} words. Keep the meaning "
                  'and style; add no facts or numbers. Return JSON {"lines":["..."]}.\nLine: ' + text)
        try:
            out = self._lines(prompt, "shorten line", 1, {"t": text, **(card or {})}, [max_words])[0]
            if len(out.split()) < len(text.split()):
                return out
        except RuntimeError:
            pass
        return " ".join(text.split()[:max_words])


class HybridLLM:
    """Gemini first, the local model if Gemini is unavailable (no key, busy, limit reached, no internet). After a
    hard failure Gemini is skipped for the rest of the run so one bad moment does not slow every line."""

    def __init__(self, gemini_llm: GeminiLLM, local, log=print):
        self.g, self.local, self.log, self.g_ok = gemini_llm, local, log, True

    def unload(self) -> None:
        self.local.unload() if hasattr(self.local, "unload") else None

    def _call(self, name: str, *a):
        if self.g_ok:
            try:
                return getattr(self.g, name)(*a)
            except Exception as e:  # noqa: BLE001  (GeminiError, RuntimeError, network...)
                kind = getattr(e, "kind", "")
                self.log(f"  Gemini not used for this step ({kind or type(e).__name__}); using the local model.")
                if kind in ("nokey", "auth", "quota", "network", "busy", "model"):
                    self.g_ok = False
        return getattr(self.local, name)(*a)

    def generate_script(self, *a): return self._call("generate_script", *a)
    def generate_bound_script(self, *a): return self._call("generate_bound_script", *a)
    def generate_clip_script(self, *a): return self._call("generate_clip_script", *a)
    def rewrite_line(self, *a): return self._call("rewrite_line", *a)
    def shorten_line(self, *a): return self._call("shorten_line", *a)


class MockLLM:
    """Deterministic stand-in. `verbose=True` makes long lines to exercise the fit loop."""

    def __init__(self, verbose: bool = False):
        self.verbose = verbose

    def generate_script(self, card, language, roles, words_per_shot):
        co, pn = card.get("company", "Your Company"), card.get("project_name", "this project")
        feats = card.get("key_features") or ["smart features"]
        T = {
            "english": {
                "hook": "Is running your business getting harder every single day?",
                "problem": "Manual work, scattered data and slow reports hold your team back.",
                "project": f"Meet {pn}, a custom solution built by {co}.",
                "feature": "Here you get {f} in one simple screen.",
                "benefit": "Your team saves time and sees everything clearly.",
                "cta": f"Contact {co} today, or comment below.",
            },
            "hindi": {
                "hook": "क्या आपका कारोबार संभालना हर दिन मुश्किल होता जा रहा है?",
                "problem": "हाथ का काम, बिखरा डेटा और धीमी रिपोर्ट आपकी टीम को रोकते हैं।",
                "project": f"मिलिए {pn} से, जिसे {co} ने खास आपके लिए बनाया है।",
                "feature": "यहाँ आपको एक ही स्क्रीन पर मिलता है {f}।",
                "benefit": "आपकी टीम का समय बचता है और सब कुछ साफ़ दिखता है।",
                "cta": f"आज ही {co} से संपर्क करें या नीचे कमेंट करें।",
            },
            "hinglish": {
                "hook": "क्या आपका business हर दिन मुश्किल होता जा रहा है?",
                "problem": "Manual काम, बिखरा data और slow reports आपकी team को रोकते हैं।",
                "project": f"मिलिए {pn} से, जिसे {co} ने खास आपके लिए बनाया है।",
                "feature": "यहाँ आपको एक ही screen पर मिलता है {f}।",
                "benefit": "आपकी team का time बचता है और सब कुछ साफ़ दिखता है।",
                "cta": f"आज ही {co} से contact करें या नीचे comment करें।",
            },
        }
        T["hinglish_hindi"] = T["hindi"]
        lines, fi = [], 0
        for role in roles:
            t = T[language][role]
            if role == "feature":
                t = t.format(f=feats[fi % len(feats)])
                fi += 1
            if self.verbose and role not in ("cta",):
                t = t + " " + t
            lines.append(t)
        return lines

    def rewrite_line(self, card, language, role, previous, words):
        return previous.rstrip("।. ") + " (rewritten)"

    def shorten_line(self, text, max_words, language, card):
        return " ".join(text.split()[:max_words]).rstrip(",")

    def generate_clip_script(self, onscreen, budgets, language, brief):
        out = []
        for t, b in zip(onscreen, budgets):
            words = [w for w in t.replace(".", " ").replace(":", " ").split() if "@" not in w]
            out.append(" ".join(words[:b]))
        return out

    def generate_bound_script(self, card, language, shots, words_per_shot):
        base = self.generate_script(card, language, [x["role"] for x in shots], words_per_shot)
        return [f"{b} ({x['screen'].split()[0]})" if x.get("screen") else b for b, x in zip(base, shots)]
