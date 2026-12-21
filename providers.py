"""Non-secret provider settings and backend-only model adapters."""
from dataclasses import dataclass
import http.client
import json
import os
from pathlib import Path
import re
import tomllib
from urllib.parse import urlsplit, urlencode
import sys

import privacy

CONFIG = Path(__file__).with_name("config.toml")
# Provider ID -> display name, key variable, fixed generation URL.
# Custom URLs never use a vendor key.
PROVIDERS = {
    "gemini": ("Google Gemini", "GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta"),
    "openai": ("OpenAI", "OPENAI_API_KEY", "https://api.openai.com/v1/chat/completions"),
    "anthropic": ("Anthropic Claude", "ANTHROPIC_API_KEY", "https://api.anthropic.com/v1/messages"),
    "mistral": ("Mistral AI", "MISTRAL_API_KEY", "https://api.mistral.ai/v1/chat/completions"),
    "chat-completions": ("Autre API compatible Chat Completions", "UNIASSIST_CHAT_API_KEY", ""),
}
CUSTOM = "chat-completions"


@dataclass(frozen=True)
class Settings:
    provider: str
    model: str
    endpoint: str

    @property
    def key_variable(self):
        return PROVIDERS[self.provider][1]

    @property
    def label(self):
        return PROVIDERS[self.provider][0]


def model_id(provider, name):
    if not isinstance(name, str):
        raise ValueError("Identifiant de modèle invalide.")
    name = name.strip()
    if provider == "gemini":
        name = name.removeprefix("models/")
    pattern = r"[\w.-]+" if provider == "gemini" else r"[\w.:/-]+"
    if (name == "your-model-id" or not 1 <= len(name) <= 200
            or not re.fullmatch(pattern, name, re.ASCII) or privacy.sensitive(name)):
        raise ValueError("Identifiant de modèle invalide. Ne saisis pas de clé ici.")
    return name


def settings_for(provider, model="", endpoint=""):
    """Build settings for the menu, where a model can be picked after authentication."""
    if provider not in PROVIDERS:
        raise ValueError("Fournisseur inconnu. Consulte config.example.toml.")
    if model:
        model = model_id(provider, model)
    if provider != CUSTOM:
        if endpoint:
            raise ValueError("Seule une API personnalisée accepte une URL.")
        return Settings(provider, model, PROVIDERS[provider][2])
    try:
        url = urlsplit(endpoint)
        if (url.scheme != "https" or not url.hostname or url.username is not None
                or url.query or url.fragment or not url.path.strip("/") or url.port == 0
                or not endpoint.isascii() or re.search(r"[\s\\?#\x00-\x1f\x7f]", endpoint)
                or privacy.sensitive(endpoint) or url.hostname == "api.example.org"):
            raise ValueError
    except ValueError:
        raise ValueError("Indique l’URL HTTPS complète de ton API, sans clé, paramètres ni identifiants.") from None
    return Settings(provider, model, endpoint)


def load(path=CONFIG):
    try:
        with path.open("rb") as stream:
            data = tomllib.load(stream)
    except FileNotFoundError:
        data = {}
    except ValueError:
        raise ValueError("Config.toml invalide. Consulte config.example.toml.") from None
    if data.keys() - {"provider", "model", "endpoint"} or not all(isinstance(v, str) for v in data.values()):
        raise ValueError("Garde uniquement provider, model et endpoint dans config.toml. Aucune clé.")
    provider = data.get("provider", "gemini")
    model = data.get("model", "")
    if provider == "gemini":
        model = os.getenv("GEMINI_MODEL") or model
    settings = settings_for(provider, model, data.get("endpoint", ""))
    if not settings.model and provider != "gemini":
        raise ValueError("Indique un modèle dans config.toml ou utilise le menu.")
    return settings


def clean_key(text):
    """Strip paste markers and invisible padding while preserving the token itself."""
    text = text.replace("\x1b[200~", "").replace("\x1b[201~", "")
    return re.sub(r"^[\s\u200b-\u200f\u2060\ufeff]+|[\s\u200b-\u200f\u2060\ufeff]+$", "", text)


def prompt_key(label, back):
    # Terminal echo stays on. Use a fresh line and bypass readline's command history.
    temporary = (sys.stdin.isatty() and sys.stdout.isatty()
                 and os.getenv("TERM", "") not in ("", "dumb"))
    try:
        if temporary:
            print("\x1b[?1049h", end="")
        print(f"Clé API · {label} · saisie visible", flush=True)
        print(f"Colle ta clé sur la ligne suivante, puis appuie sur Entrée. Ligne vide = {back}.", flush=True)
        return sys.stdin.readline()
    finally:
        if temporary:
            print("\x1b[?1049l", end="", flush=True)


def read_key(settings, *, use_env=True, back="catalogue local"):
    label = urlsplit(settings.endpoint).netloc if settings.endpoint else settings.label
    key = clean_key(os.getenv(settings.key_variable, "")) if use_env else ""
    while True:
        if not key:
            key = clean_key(prompt_key(label, back))
        if not key or re.fullmatch(r"[!-~]+", key):
            return key
        print("La clé contient un espace interne ou un caractère invalide. Colle uniquement la clé.")
        key = ""


def make_api(settings):
    import chat_gemini
    if settings.provider == "gemini":
        from gemini_api import Gemini
        return Gemini(settings, chat_gemini.ANSWER)
    adapter = Anthropic if settings.provider == "anthropic" else ChatCompletions
    return adapter(settings, chat_gemini.ANSWER)


class JsonAPI:
    """Shared HTTPS transport. Never follow redirects or print upstream bodies."""

    def __init__(self, settings, answer_prompt):
        self.provider = settings.provider
        self.url = urlsplit(settings.endpoint)
        self.ANSWER = answer_prompt

    def headers(self, key):
        return {"Authorization": "Bearer " + key}

    def http_error(self, response):
        return RuntimeError(f"API HTTP {response.status}")

    def request(self, key, path, body=None, timeout=12):
        conn = http.client.HTTPSConnection(self.url.hostname, self.url.port, timeout=timeout)
        try:
            headers = {**self.headers(key), "Content-Type": "application/json"}
            if body is None:
                conn.request("GET", path, headers=headers)
            else:
                conn.request("POST", path, body=json.dumps(body).encode(), headers=headers)
            response = conn.getresponse()
            if response.status != 200:
                raise self.http_error(response)
            raw = response.read(1_048_577)
            if len(raw) > 1_048_576:
                raise ValueError
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise ValueError
            return result
        except (http.client.HTTPException, OSError):
            raise RuntimeError("Service inaccessible ou délai réseau dépassé.") from None
        except (ValueError, RecursionError):
            raise ValueError("Réponse du service incompatible.") from None
        finally:
            conn.close()


class ChatCompletions(JsonAPI):
    def models(self, key):
        path = self.url.path.rstrip("/")
        if not path.endswith("/chat/completions"):
            return []
        response = self.request(key, path.removesuffix("/chat/completions") + "/models")
        rows = response.get("data")
        if not isinstance(rows, list):
            raise ValueError("Liste de modèles incompatible.")
        return [r.get("id") for r in rows if isinstance(r, dict)
                and not (isinstance(r.get("capabilities"), dict)
                         and r["capabilities"].get("completion_chat") is False)]

    def generate(self, key, model, instruction, data, *, timeout=20, structured=False):
        body = {"model": model, "messages": [
            {"role": "system", "content": instruction},
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
        ]}
        if structured:
            body["response_format"] = {"type": "json_object"}
        if self.provider == "openai":
            body["max_completion_tokens"] = 2048
            body["store"] = False
        result = self.request(key, self.url.path, body, timeout)
        try:
            choice = result["choices"][0]
            text = choice["message"]["content"]
            if choice["finish_reason"] != "stop" or not isinstance(text, str) or not text.strip():
                raise ValueError
            return text
        except (ValueError, IndexError, KeyError, TypeError):
            raise ValueError("Réponse du service incompatible.") from None


class Anthropic(JsonAPI):
    def headers(self, key):
        return {"x-api-key": key, "anthropic-version": "2023-06-01"}

    def models(self, key):
        names = []
        params = {"limit": 100}
        for _ in range(10):
            page = self.request(key, "/v1/models?" + urlencode(params))
            rows = page.get("data")
            if not isinstance(rows, list):
                raise ValueError("Liste de modèles incompatible.")
            names.extend(r.get("id") for r in rows if isinstance(r, dict))
            cursor = page.get("last_id")
            if not page.get("has_more") or not isinstance(cursor, str) or not cursor or cursor == params.get("after_id"):
                break
            params["after_id"] = cursor
        return names

    def generate(self, key, model, instruction, data, *, timeout=20, structured=False):
        if structured:
            instruction += "\nRenvoie uniquement l’objet JSON demandé, sans balises Markdown."
        body = {"model": model, "max_tokens": 2048, "system": instruction,
                "messages": [{"role": "user", "content": json.dumps(data, ensure_ascii=False)}]}
        result = self.request(key, self.url.path, body, timeout)
        blocks = result.get("content")
        if result.get("stop_reason") != "end_turn" or not isinstance(blocks, list):
            raise ValueError("Réponse Claude incomplète.")
        text = "".join(b["text"] for b in blocks if isinstance(b, dict)
                       and b.get("type") == "text" and isinstance(b.get("text"), str)).strip()
        if not text:
            raise ValueError("Réponse Claude vide.")
        return text
