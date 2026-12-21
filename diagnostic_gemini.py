"""Vérification directe de Gemini Flash avec un exemple synthétique."""
import json
import sys
import lancer
import providers
from fournisseur import select, failure

root = lancer.HERE
sys.path.insert(0, str(lancer.PROJECT.expanduser().resolve() / "scripts"))


def main(key=None):
    settings = providers.load()
    if settings.provider != "gemini":
        sys.exit("Le diagnostic est réservé à Gemini. Pour le fournisseur configuré, lance python lancer.py.")
    key = key or providers.read_key(settings, back="annuler")
    if not key:
        return
    api = providers.make_api(settings)
    report = {}
    try:
        model = select(api, key, report, model_id=settings.model)
        report["modele"] = model
    except (OSError, ValueError, RuntimeError) as exc:
        report["erreur"] = failure(exc)
    print(report, flush=True)
    (root/"evaluation/v2/diagnostic-flash.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    if "modele" not in report:
        print("Aucun modèle validé. Le menu permet de réessayer ou de choisir le catalogue local.")
        sys.argv = [str(root/"lancer.py"), "--port", "0", "--diagnostic", "--menu"]
        lancer.main()
        return
    print("Connexion vérifiée. Laisse ce terminal ouvert pour utiliser Bob.")
    sys.argv = [str(root/"lancer.py"), "--port", "8770", "--diagnostic"]
    lancer.main(verified=(api, key, model))


if __name__ == "__main__":
    main()
