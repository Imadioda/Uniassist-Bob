"""Interface locale pour un dossier uniassist-10 existant. Python 3.12."""
import feedback
import privacy
import time
import logging
import local_index
from dialogue import chat_type
import argparse
from collections import OrderedDict, deque
from functools import partial
import providers
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import sys
from threading import Lock, BoundedSemaphore
import webbrowser

HERE = Path(__file__).resolve().parent
PROJECT = Path(os.environ.get("UNIASSIST_PROJET") or HERE.parent / "uniassist-10")
WEB = HERE / "web"
FILES = {"/": ("index.html", "text/html; charset=utf-8"),
         "/style.css": ("style.css", "text/css"),
         "/chat.js": ("chat.js", "text/javascript"),
         "/bob.png": ("bob.png", "image/png"),
         "/bob.js": ("bob.js", "text/javascript"),
         "/logo.png": ("logo.png", "image/png"),
         "/campus.jpg": ("campus.jpg", "image/jpeg")}


class BadRequest(ValueError):
    pass


class Application:
    def __init__(self, core, api, key, model, diagnostic=False):
        self.core = core
        self.chat_type = chat_type(core)
        self.catalogue = core.Catalogue()
        self.search = local_index.local_search(core)
        self.api, self.key, self.model = api, key, model
        self.chats = OrderedDict()
        self.active = set()
        self.touched = {}
        self.feedback_times = deque()
        self.lock = Lock()
        self.token = secrets.token_urlsafe(24)
        self.diagnostic = diagnostic
        self.relay = None

    def dispatch(self, route, payload):
        if route == "/api/config":
            return dict(token=self.token, online=bool(self.key or self.relay), relay=bool(self.relay), localSwitch=True)
        if route == "/api/feedback":
            if isinstance(payload.get("texte"), str) and privacy.sensitive(payload["texte"]):
                raise BadRequest("Retire les coordonnées et identifiants avant d’envoyer ton avis.")
            with self.lock:
                now = time.monotonic()
                while self.feedback_times and now-self.feedback_times[0] >= 60:
                    self.feedback_times.popleft()
                if len(self.feedback_times) >= 10:
                    raise BadRequest("Trop de retours en une minute. Réessaie dans un instant.")
                self.feedback_times.append(now)
            return feedback.receive(payload)
        sid = payload.get("session")
        new = not sid
        local = payload.get("local", False)
        if not isinstance(local, bool):
            raise BadRequest("Mode de conversation invalide.")
        with self.lock:
            now = time.monotonic()
            for old, last in list(self.touched.items()):
                if old not in self.active and now-last >= 1800:
                    self.chats.pop(old, None)
                    del self.touched[old]
            if sid in self.active:
                raise BadRequest("Une question est déjà en cours dans cette conversation.")
            if route == "/api/reset":
                self.chats.pop(sid, None)
                self.touched.pop(sid, None)
                return {}
            question = payload.get("question")
            if not isinstance(question, str) or not 0 < len(question.strip()) <= 2000:
                raise BadRequest("Écris une question de 1 à 2 000 caractères.")
            if privacy.sensitive(question):
                raise BadRequest("Retire les coordonnées, mots de passe et identifiants de ta question avant de l’envoyer.")
            if sid and sid not in self.chats:
                return dict(expired=True)
            if new:
                if len(self.chats) >= 6:
                    idle = next((s for s in self.chats if s not in self.active), None)
                    if idle is None:
                        raise BadRequest("Les six conversations de la démo sont occupées. Réessaie dans un instant.")
                    del self.chats[idle]
                    self.touched.pop(idle, None)
                sid = secrets.token_urlsafe(24)
                self.chats[sid] = self.chat_type(self.catalogue, self.search)
            self.active.add(sid)
            self.chats.move_to_end(sid)
            chat = self.chats[sid]
            if getattr(chat, "local_only", False) and not local:
                # Ne pas réutiliser une question libre locale dans une requête distante.
                chat.pending = None
                chat.guide.pending_question = ""
            chat.local_only = local
            chat.relay = None if local else self.relay
        try:
            provider = (None, "", "") if local else (self.api, self.key, self.model)
            answer = chat.question(*provider, question.strip())
            menu = chat.degree_menu or bool(chat.guide.options and any(
                line.strip().startswith("1. ") for line in answer.splitlines()))
            result = dict(answer=answer, choices=chat.choices, menu=menu,
                          sources=list(chat.sources), session=sid)
            if self.diagnostic:
                result["metrics"] = dict(chat.metrics)
            return result
        except Exception:
            if new:
                with self.lock:
                    self.chats.pop(sid, None)
            raise
        finally:
            with self.lock:
                if sid in self.chats:
                    self.touched[sid] = time.monotonic()
                self.active.discard(sid)
            if self.diagnostic:
                print(json.dumps(chat.metrics, ensure_ascii=False), flush=True)


class DemoServer(ThreadingHTTPServer):
    # Close the shared index only after all in-flight handlers have returned.
    daemon_threads = False

    def __init__(self, *args, **kwargs):
        self.slots = BoundedSemaphore(16)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    timeout = 45

    def __init__(self, app, *args, **kwargs):
        self.app = app
        super().__init__(*args, **kwargs)

    def reply(self, status, body, kind="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def valid_host(self):
        return self.headers.get("Host") in {f"{name}:{self.server.server_port}" for name in ("localhost", "127.0.0.1")}

    def do_GET(self):
        if not self.valid_host():
            return self.reply(403, {})
        path = self.path.partition("?")[0]
        if path == "/api/config":
            return self.reply(200, self.app.dispatch(path, {}))
        resource = FILES.get(path)
        if resource and (WEB / resource[0]).is_file():
            return self.reply(200, (WEB / resource[0]).read_bytes(), resource[1])
        self.reply(404, {})

    def do_POST(self):
        origin = self.headers.get("Origin")
        if origin and origin != "http://" + self.headers.get("Host", ""):
            return self.reply(403, {})
        if not self.valid_host() or self.headers.get("X-UniAssist") != self.app.token:
            return self.reply(403, {})
        if self.path not in ("/api/chat", "/api/reset", "/api/feedback"):
            return self.reply(404, {})
        try:
            if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1:
                return self.reply(400, {})
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16000:
                return self.reply(413, {})
            raw = self.rfile.read(size)
            if len(raw) != size:
                return self.reply(400, {})
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict) or not isinstance(payload.get("session", ""), str):
                raise ValueError("Requête invalide.")
            for value in payload.values():
                if isinstance(value, str):
                    value.encode("utf-8")
        except (ValueError, RecursionError, TimeoutError):
            return self.reply(400, {"error": "Requête invalide."})
        try:
            self.reply(200, self.app.dispatch(self.path, payload))
        except ValueError as exc:
            self.reply(400, {"error": str(exc) if isinstance(exc, BadRequest) else "Demande invalide."})
        except Exception as exc:
            logging.warning("Erreur du service local (%s)", type(exc).__name__)
            self.reply(500, {"error": "Le service est momentanément indisponible. Réessaie dans un instant."})

    def log_message(self, *args):
        pass


def configure_provider(verified=None, *, menu=False):
    if verified:
        # Keep the validated client and its approved fallback models.
        return verified
    if menu:
        from choix_modele import choose
        return choose()
    settings = providers.load()
    key = providers.read_key(settings)
    if not key:
        return None, "", ""
    from fournisseur import select
    api = providers.make_api(settings)
    report = {}
    try:
        model = select(api, key, report, model_id=settings.model)
    except (RuntimeError, ValueError, OSError):
        logging.warning("Connexion au modèle impossible. Démarrage avec le catalogue local.")
        return None, "", ""
    finally:
        print("Validation", settings.provider, report, flush=True)
    return api, key, model


def main(verified=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--projet", type=Path, default=PROJECT)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--sans-navigateur", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--menu", action="store_true", help="Choisir le fournisseur et le modèle dans le terminal.")
    mode.add_argument("--config", action="store_true", help="Utiliser config.toml sans afficher le menu.")
    mode.add_argument("--relais", type=int, help="Port d’une instance locale connectée à un modèle.")
    mode.add_argument("--local", action="store_true", help="Tester le catalogue sans API de génération.")
    parser.add_argument("--diagnostic", action="store_true", help="Chronométrer chaque étape dans le terminal.")
    args = parser.parse_args()
    project = args.projet.expanduser().resolve()
    if not (project / "scripts/chat_catalogue.py").is_file():
        sys.exit(f"chat_catalogue.py introuvable dans {project}/scripts. Vérifie le dossier ou utilise --projet.")
    sys.path[:0] = [str(project / "scripts"), str(project)]
    import chat_catalogue as core
    key = ""
    api = None
    model = ""
    if not args.local and args.relais is None:
        menu = args.menu or (not args.config and sys.stdin.isatty())
        api, key, model = configure_provider(verified, menu=menu)
    app = Application(core, api, key, model, args.diagnostic)
    if args.relais:
        from relais import Relay
        try:
            app.relay = Relay(args.relais)
            model = "catalogue + relais"
        except (OSError, RuntimeError, ValueError):
            logging.warning("Relais indisponible. Démarrage avec le catalogue local.")
    with DemoServer(("127.0.0.1", args.port), partial(Handler, app)) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        print(f"UniAssist · {model or 'catalogue local'} · {url}\nCtrl+C pour arrêter.", flush=True)
        app.search.warmup()
        if not args.sans_navigateur:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    app.search.close()


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nDémarrage annulé.")
    except (OSError, ImportError, ValueError, RuntimeError) as exc:
        sys.exit(f"Démarrage impossible : {exc}")
