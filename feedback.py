"""Conservation locale et notification SMTP facultative pour la démo Bob."""
from contextlib import closing
from email.message import EmailMessage
import logging
import os
from pathlib import Path
import smtplib
import sqlite3
import ssl

STORE = Path(__file__).resolve().parent / "retours.sqlite3"
LABELS = {"avis": "Avis", "probleme": "Problème"}


def receive(payload):
    kind, body = payload.get("type"), payload.get("texte")
    if not isinstance(kind, str) or kind not in LABELS or not isinstance(body, str) or not 1 <= len(body.strip()) <= 2000:
        raise ValueError("Choisis un type de retour et écris entre 1 et 2 000 caractères.")
    body = body.strip()
    STORE.touch(mode=0o600, exist_ok=True)
    STORE.chmod(0o600)
    with closing(sqlite3.connect(STORE)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS retours
            (id INTEGER PRIMARY KEY, date_utc TEXT DEFAULT CURRENT_TIMESTAMP,
             type TEXT NOT NULL, texte TEXT NOT NULL)""")
        db.execute("INSERT INTO retours(type, texte) VALUES (?, ?)", (kind, body))
    recipient = os.getenv("BOB_MAIL_TO")
    if recipient:
        try:
            sender = os.environ["BOB_MAIL_FROM"]
            message = EmailMessage()
            message["From"], message["To"] = sender, recipient
            message["Subject"] = f"Bob · {LABELS[kind]}"
            message.set_content(body)
            with smtplib.SMTP_SSL(os.environ["BOB_SMTP_HOST"], int(os.getenv("BOB_SMTP_PORT", "465")),
                                  timeout=5, context=ssl.create_default_context()) as server:
                if os.getenv("BOB_SMTP_USER"):
                    server.login(os.environ["BOB_SMTP_USER"], os.environ["BOB_SMTP_PASSWORD"])
                server.send_message(message)
        except (OSError, ValueError, KeyError, smtplib.SMTPException) as exc:
            logging.warning("Retour enregistré. Notification mail en échec (%s).", type(exc).__name__)
    return {"saved": True}
