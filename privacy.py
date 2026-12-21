"""Précautions de saisie pour les questions et les avis."""
import re

CONTACT = re.compile(
    r"[^\s@]+@[^\s@]+\.[^\s@]+|"
    r"(?<!\d)(?:0|\+33\s?)[1-9](?:[ .-]?\d{2}){4}(?!\d)|"
    r"\b(?:ine|n[°o]|numéro|numero|identifiant)\s*(?:d[’']?)?\s*(?:étudiant|etudiant|ine)?\s*[:=]?\s*(?=\w*\d)\w{6,}\b|"
    r"\b(?:mot de passe|password|cl[eé] api)\s*(?:est\s+(?!(?:perdu|oublie|oublié|bloqué|refusé|incorrect|invalide|expiré)\b)|[:=]\s*)\S{5,}|"
    r"\b(?:AQ\.[\w-]{24,}|AIza[\w-]{25,}|sk-[\w-]{20,})\b", re.I
)


def sensitive(text):
    return bool(CONTACT.search(text))
