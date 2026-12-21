"""Tester une génération JSON avant de lancer une session en ligne."""
import json
import re
import time

from gemini_api import FLASH, Gemini


def failure(exc):
    http = re.search(r"HTTP (\d{3})", str(exc))
    if http:
        return "HTTP " + http[1]
    if isinstance(exc, (TimeoutError, OSError)) or "délai" in str(exc):
        return "réseau ou délai"
    return type(exc).__name__


def select(api, key, report, *, model_id="", listed=None):
    """Probe only the requested ID, or use the bounded Flash list in automatic mode."""
    if isinstance(api, Gemini):
        api.automatic = ()
    if model_id:
        names = [model_id]
    else:
        if api.provider != "gemini":
            raise ValueError("Identifiant de modèle obligatoire.")
        if listed is None:
            listed = api.models(key)
        names = [name for name in FLASH if name in listed]
    report["disponibles"] = names
    report["essais"] = []
    if not names:
        raise ValueError("Aucun modèle Flash de la sélection automatique annoncé.")
    deadline = time.monotonic() + 42
    for model in names:
        start = time.monotonic()
        remaining = deadline - start
        if remaining < 1:
            break
        detail = {"modele":model}
        try:
            raw = api.generate(key, model, api.ANSWER, {
                "question":"Combien de crédits vaut ce module ?",
                "extraits":[{"n":1, "texte":"Ce module vaut 3 crédits."}]},
                timeout=30 if model_id else min(14, remaining), structured=True)
            data = json.loads(raw)
            valid = (isinstance(data, dict) and data.get("sources") == [1]
                     and type(data["sources"][0]) is int and isinstance(data.get("reponse"), str)
                     and re.search(r"\b3\b", data["reponse"]))
            status = "validé" if valid else "réponse non conforme"
        except (ValueError, OSError, RuntimeError) as exc:
            status = failure(exc)
        if isinstance(api, Gemini):
            detail["requêtes"] = getattr(api.trace, "attempts", [])
        detail.update(statut=status, secondes=round(time.monotonic()-start, 2))
        report["essais"].append(detail)
        if status == "validé":
            if not model_id:
                # A failed startup candidate must not receive student questions.
                api.automatic = tuple(names[names.index(model):])
            return model
        if status in {"HTTP 400","HTTP 401","HTTP 402","HTTP 403","HTTP 429"}:
            break
    raise RuntimeError("Aucun modèle texte validé")
