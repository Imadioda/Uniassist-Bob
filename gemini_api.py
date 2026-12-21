"""Gemini Developer API for Bob. Keep model failover explicit and bounded."""
import json
import random
import re
from threading import local
import time
from urllib.parse import urlencode

from providers import JsonAPI, model_id

# Versioned text models with a published free tier. Account access still varies.
# https://ai.google.dev/gemini-api/docs/pricing
FLASH = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash")
TRANSIENT = {502, 503, 504}


class GoogleError(RuntimeError):
    """Only locally defined classifications may reach diagnostics."""
    def __init__(self, status, reason, delay=0):
        self.status = status
        self.reason = reason
        self.delay = delay
        super().__init__(f"Gemini HTTP {status} · {reason}")


def google_error(response):
    status = response.status
    category = {400:"requête refusée", 401:"clé refusée", 403:"accès refusé",
                404:"ressource introuvable", 429:"quota ou fréquence",
                503:"service temporairement indisponible"}.get(status,"erreur du service")
    # Discard the body immediately after classification. It can contain user input.
    try:
        info = json.loads(response.read(32768))["error"]
        msg = str(info.get("message", "")).lower()
        details = info.get("details") or []
        reasons = [d.get("reason") for d in details if isinstance(d, dict)]
        if "leaked" in msg:
            category = "clé signalée comme divulguée"
        elif "API_KEY_INVALID" in reasons or "api key not valid" in msg or "api key expired" in msg:
            category = "clé invalide ou expirée"
        elif "SERVICE_DISABLED" in reasons:
            category = "API non activée sur ce projet"
        elif "user location" in msg:
            category = "région non prise en charge"
        elif status == 404 and ("model" in msg or "generatecontent" in msg):
            category = "modèle inaccessible pour generateContent"
        elif status == 503 and ("demand" in msg or "overload" in msg):
            category = "modèle temporairement saturé"
        elif status == 429 and "perday" in msg:
            category = "quota journalier atteint"
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        pass
    retry = response.getheader("Retry-After") or ""
    delay = int(retry) if isinstance(retry, str) and re.fullmatch(r"[0-9]{1,9}", retry) else 0
    return GoogleError(status, category, delay)


class Gemini(JsonAPI):
    def __init__(self, settings, answer_prompt):
        super().__init__(settings, answer_prompt)
        self.automatic = ()
        self.trace = local()

    def headers(self, key):
        return {"x-goog-api-key": key}

    def http_error(self, response):
        return google_error(response)

    def models(self, key):
        params = {"pageSize": 100}
        names = []
        for _ in range(10):
            path = "/v1beta/models?" + urlencode(params)
            try:
                page = self.request(key, path)
            except GoogleError as exc:
                if exc.status not in TRANSIENT or exc.delay > 4:
                    raise
                time.sleep(max(exc.delay, 1 + random.uniform(0, .3)))
                page = self.request(key, path)
            if not isinstance(page.get("models"), list):
                raise ValueError("Liste de modèles incompatible.")
            for item in page["models"]:
                if not isinstance(item, dict):
                    continue
                methods = item.get("supportedGenerationMethods")
                if isinstance(methods, list) and "generateContent" in methods:
                    try:
                        name = model_id("gemini", item.get("name"))
                    except ValueError:
                        continue
                    if name != key and not (len(key) >= 8 and key in name):
                        names.append(name)
            cursor = page.get("nextPageToken")
            if not isinstance(cursor, str) or not cursor or cursor == params.get("pageToken"):
                break
            params["pageToken"] = cursor
        return list(dict.fromkeys(names))

    def generate(self, key, model, instruction, data, *, timeout=20, structured=False):
        config = {"maxOutputTokens": 2048}
        if structured:
            config["responseMimeType"] = "application/json"
        body = {"systemInstruction": {"parts":[{"text":instruction}]},
                "contents":[{"role":"user","parts":[{"text":json.dumps(data, ensure_ascii=False)}]}],
                "generationConfig":config}
        deadline = time.monotonic() + timeout
        self.trace.attempts = []
        # The probe itself and manual selections never switch models. Only auto mode
        # can move to another eligible Flash model during a conversation.
        targets = self.automatic or (model_id("gemini", model),)
        idx = 0
        for attempt in range(3):
            current = targets[idx]
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            entry = {"modele":current}
            self.trace.attempts.append(entry)
            try:
                result = self.request(key, f"/v1beta/models/{current}:generateContent", body, remaining)
            except GoogleError as exc:
                entry.update(http=exc.status, motif=exc.reason)
                if attempt == 2 or exc.status not in TRANSIENT | {404}:
                    raise
                if exc.status == 404 or (attempt > 0 and idx+1 < len(targets)):
                    if idx+1 >= len(targets):
                        raise
                    idx += 1
                delay = 0 if exc.status == 404 else max(exc.delay, 2**attempt + random.uniform(0, .3))
                if time.monotonic() + delay + 1 >= deadline:
                    raise
                if delay:
                    time.sleep(delay)
                continue
            entry["http"] = 200
            text = self._text(result)
            if idx and self.automatic == targets:
                self.automatic = (current,) + tuple(t for t in targets if t != current)
            return text

    @staticmethod
    def _text(result):
        candidates = result.get("candidates")
        for candidate in candidates if isinstance(candidates, list) else ():
            if not isinstance(candidate, dict) or candidate.get("finishReason", "STOP") != "STOP":
                continue
            content = candidate.get("content")
            parts = content.get("parts") if isinstance(content, dict) else None
            if isinstance(parts, list):
                text = "\n".join(p["text"] for p in parts if isinstance(p, dict)
                                 and not p.get("thought") and isinstance(p.get("text"), str)).strip()
                if text:
                    return text
        raise RuntimeError("Réponse Gemini vide ou incomplète.")
