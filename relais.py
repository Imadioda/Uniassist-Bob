"""Réutilisation facultative d’une démo connectée active sur la même machine."""
from http.client import HTTPConnection, HTTPException
import json


class Relay:
    def __init__(self, port):
        self.port = port
        config = self.request("config")
        if not config.get("online") or config.get("relay"):
            raise ValueError("Le serveur indiqué doit utiliser une API directement.")
        self.token = config.get("token")
        if not isinstance(self.token, str) or not self.token:
            raise ValueError("Configuration du relais invalide.")

    def request(self, route, payload=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=40)
        try:
            if payload is None:
                conn.request("GET", "/api/config")
            else:
                conn.request("POST", "/api/"+route, json.dumps(payload),
                             {"X-UniAssist": self.token, "Content-Type":"application/json"})
            result = conn.getresponse()
            if result.status != 200:
                raise RuntimeError("Relais indisponible.")
            data = json.loads(result.read(512001))
            if not isinstance(data, dict):
                raise ValueError("Format du relais invalide.")
            return data
        finally:
            conn.close()

    def answer(self, question):
        try:
            result = self.request("chat", {"question":question})
            if result.get("session"):
                self.request("reset", {"session":result["session"]})
            urls = result.get("sources")
            if (isinstance(urls, list) and urls and all(isinstance(u, str) and u.startswith("https://") for u in urls)
                    and not result.get("menu") and isinstance(result.get("answer"), str) and result["answer"].strip()):
                return result
        except (ValueError, RuntimeError, HTTPException, OSError):
            return None
