"""Choix interactif du fournisseur et d'un modèle texte. Aucune écriture sur disque."""
import os
import re
from gemini_api import FLASH, GoogleError

from fournisseur import failure, select
import providers

LOCAL = (None, "", "")
PAGE = 10
ERRORS = (OSError, ValueError, RuntimeError)
HINTS = {
    "HTTP 400": "Vérifie la clé et la compatibilité du modèle avec les requêtes JSON.",
    "HTTP 401": "La clé n’a pas été acceptée.",
    "HTTP 403": "Cette action n’est pas autorisée pour ce compte.",
    "HTTP 404": "Ressource introuvable. Vérifie le modèle ou l’adresse de l’API.",
    "HTTP 503": "Service temporairement indisponible après les tentatives. Essaie un autre modèle ou réessaie plus tard.",
    "HTTP 429": "Quota ou limite de requêtes atteint. Réessaie plus tard.",
    "réseau ou délai": "Vérifie la connexion ou réessaie dans un instant.",
}


def model_choices(api, settings, key):
    """Offer likely chat models only. The selected ID still needs a generation check."""
    provider = settings.provider
    rows = api.models(key)
    names = []
    for row in rows:
        try:
            name = providers.model_id(provider, row)
        except ValueError:
            continue
        if key == name or (len(key) >= 8 and key in name):
            continue
        if re.search(r"(?:^|[-/.])(audio|realtime|tts|image|embedding|embed|transcribe|whisper|moderation|"
                     r"robotics|live|computer-use|search|deep-research|ocr|video)(?:[-/.]|$)", name, re.I):
            continue
        if provider == "openai" and not re.match(r"^(gpt-|chatgpt-|o\d|ft:)", name):
            continue
        if provider == "gemini" and name == "gemini-2.5-flash":
            continue  # Retired alias. Manual IDs still work when available.
        names.append(name)
    # Keep provider order, but show configured and undated aliases first.
    return sorted(dict.fromkeys(names), key=lambda n: (
        n != settings.model, FLASH.index(n) if n in FLASH else len(FLASH),
        bool(re.search(r"-\d{4}-\d\d-\d\d$|-\d{8}$", n))))


def pick_model(settings, names):
    page = 0
    visible = names
    print(f"\nÉtape 3/3 · Choisis un modèle · {settings.label}")
    print("Un court test de génération vérifiera ton choix et peut consommer du quota.")
    automatic = settings.provider == "gemini" and any(n in names for n in FLASH)
    if automatic:
        print("  A  Auto Flash · conseillé · Entrée pour tester les modèles dans cet ordre")
        print("     " + " → ".join(n for n in FLASH if n in names))
        print("     Offre gratuite disponible selon ton projet Google. Vérifie ton niveau dans AI Studio.")
    if not names:
        print("Aucune liste disponible. Tu peux saisir l’identifiant exact du modèle.")
    while True:
        first = page * PAGE
        for number, name in enumerate(visible[first:first + PAGE], first + 1):
            print(f"  {number:>2}  {name}" + ("  · configuré" if name == settings.model else ""))
        if len(visible) > PAGE:
            print(f"  Page {page+1}/{(len(visible)+PAGE-1)//PAGE}   + suivante   - précédente")
        if names:
            print("  /texte  Filtrer la liste     /  Effacer le filtre")
        print("  K  Changer de clé     R  Fournisseurs     0  Mode local")
        choice = input("Numéro ou identifiant du modèle > ").strip()
        if automatic and choice.lower() in ("a", "auto", ""):
            return ""
        if choice.lower() in ("r", "k", "0"):
            return choice.lower()
        if choice.startswith("/") and names:
            term = choice[1:].strip().lower()
            visible = [n for n in names if term in n.lower()]
            if not visible:
                print("Aucun résultat. Tape / pour retrouver toute la liste.")
            page = 0
            continue
        if choice in ("+", "-"):
            page = min(max(0, page + (1 if choice == "+" else -1)), max(0, (len(visible)-1)//PAGE))
            continue
        if choice.isdecimal():
            if len(choice) <= 6 and 1 <= int(choice) <= len(visible):
                return visible[int(choice)-1]
            print("Choisis un numéro de la liste.")
            continue
        try:
            return providers.model_id(settings.provider, choice)
        except ValueError as exc:
            print(exc)


def connect(settings, *, use_env):
    api = providers.make_api(settings)
    while True:
        if use_env and os.getenv(settings.key_variable, "").strip():
            print(f"  Utilisation de {settings.key_variable} pour {settings.label}.")
        key = providers.read_key(settings, use_env=use_env, back="retour")
        if not key:
            return None
        print("Recherche des modèles disponibles…", flush=True)
        try:
            names = model_choices(api, settings, key)
        except ERRORS as exc:
            status = failure(exc)
            print("Liste indisponible ·", status, HINTS.get(status, ""))
            if isinstance(exc, GoogleError):
                print("Google ·", exc.reason)
            if status == "HTTP 401" or (isinstance(exc, GoogleError) and exc.reason.startswith("clé")):
                use_env = False
                continue
            # A restricted API key can allow generation but forbid listing models.
            names = []
        while True:
            model = pick_model(settings, names)
            if model == "k":
                use_env = False
                break
            if model == "r":
                return None
            if model == "0":
                return LOCAL
            if model == key or (len(key) >= 8 and key in model):
                print("Saisis uniquement l’identifiant du modèle.")
                continue
            report = {}
            print("Test du modèle…", flush=True)
            try:
                selected = select(api, key, report, model_id=model, listed=names)
            except ERRORS as exc:
                attempts = report.get("essais")
                status = attempts[-1]["statut"] if attempts else failure(exc)
                for attempt in attempts or []:
                    requests = attempt.get("requêtes") or [{}]
                    print("  ", attempt["modele"], "·", attempt["statut"], requests[-1].get("motif", ""))
                print("Échec du test ·", status, HINTS.get(status, "Essaie un autre modèle."))
                if model and status in ("HTTP 404", "HTTP 503") and any(n in names for n in FLASH) and settings.provider == "gemini":
                    print("Tape A pour essayer automatiquement les Flash compatibles, ou 0 pour le mode local.")
                if status == "HTTP 401":
                    use_env = False
                    break
                continue
            print(f"✓ {settings.label} · {selected} validé")
            return api, key, selected


def choose():
    print("\nUniAssist · Bob\nSaisis ta clé uniquement à l’étape 2. Bob ne l’enregistre pas.")
    try:
        default = providers.load()
    except ValueError as exc:
        print("Configuration ignorée ·", exc)
        default = None
    options = {str(i): p for i, p in enumerate(providers.PROVIDERS, 1)}
    while True:
        print("\nÉtape 1/3 · Choisis un fournisseur")
        for code, provider in options.items():
            print(f"  {code}  {providers.PROVIDERS[provider][0]}")
        print("  0  Catalogue local · sans API")
        choice = input("Ton choix > ").strip()
        if choice == "0":
            return LOCAL
        provider = options.get(choice)
        if not provider:
            print("Saisis le numéro d’une option.")
            continue
        saved = default if default and default.provider == provider else None
        endpoint = ""
        use_env = True
        if provider == providers.CUSTOM:
            print("Indique l’URL complète de confiance, sans clé, terminée en général par /chat/completions.")
            if saved:
                print(f"Entrée pour utiliser {saved.endpoint}")
            endpoint = input("URL HTTPS ou R pour revenir > ").strip()
            if endpoint.lower() == "r":
                continue
            # Never send an environment key to a URL typed at the prompt.
            if endpoint:
                saved = None
                use_env = False
            elif saved:
                endpoint = saved.endpoint
        try:
            settings = providers.settings_for(provider, saved.model if saved else "", endpoint)
        except ValueError as exc:
            print(exc)
            continue
        print(f"\nÉtape 2/3 · {settings.label}")
        result = connect(settings, use_env=use_env)
        if result is not None:
            return result
