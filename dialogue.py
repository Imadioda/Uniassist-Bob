"""Adaptation du moteur UniAssist à la conversation web."""
import re
from time import perf_counter
from moteur import Planner
from fournisseur import failure
from gemini_api import Gemini
from providers import PROVIDERS
from orientation import Orientation
from services import student_service

SUBJECTS = ["Droit", "Informatique", "Psychologie", "Biologie", "Maths", "Économie"]
STYLE = """
Réponds comme un tuteur étudiant. En français, tutoie. Commence par répondre
directement, sans répéter la question. Explique les sigles utiles. Privilégie
deux à quatre phrases simples, sans Markdown. Pour une démarche, précise la
prochaine action. Garde toutes les conditions et exceptions pertinentes.
Si plusieurs formations conviennent, demande une seule précision utile.
Respecte le format JSON et les règles de sources indiqués plus haut."""


def chat_type(core):
    class WebChat(core.Chat):
        step = ""
        relay = None

        def __init__(self, *args):
            super().__init__(*args)
            self.orientation = Orientation(self, core)
            self.planner = Planner(self, core)

        def generate(self, api, key, model, instruction, payload, stage, deadline):
            if stage == "redaction":
                instruction += STYLE
            begin = perf_counter()
            event = {"etape": stage, "modele": model}
            provider = getattr(api, "provider", "gemini")
            if provider not in PROVIDERS:
                provider = "gemini"
            self.metrics.setdefault(provider, []).append(event)
            if isinstance(api, Gemini):
                api.trace.attempts = []
            try:
                result = super().generate(api,key,model,instruction,payload,stage,deadline)
                if stage == "plan":
                    if not all(isinstance(result.get(k),list) and all(isinstance(x,str) for x in result[k]) for k in ("themes","exclus")) or type(result.get("postbac")) is not bool:
                        raise ValueError("Plan invalide")
                if stage == "redaction":
                    refs = result.get("sources")
                    text = result.get("reponse")
                    if not isinstance(refs,list) or not isinstance(text,str) or not text.strip():
                        raise ValueError("Format invalide")
                    if any(type(n) is not int or not 1<=n<=len(payload["extraits"]) for n in refs):
                        raise ValueError("Citation invalide")
                    cited = " ".join(" ".join(str(value) for field,value in payload["extraits"][n-1].items() if field!="n") for n in refs)
                    numbers = set(re.findall(r"\b[0-9]+(?:[.,][0-9]+)?\b",text))
                    cited_numbers = set(re.findall(r"\b[0-9]+(?:[.,][0-9]+)?\b",cited))
                    if refs and (re.search(r"https?://|www\.",text) or not numbers.issubset(cited_numbers)):
                        raise ValueError("Information non sourcée")
                    event["citations"] = len(refs)
                if stage == "reformulation":
                    if not isinstance(result.get("query"),str) or not isinstance(result.get("intent"),str):
                        raise ValueError("Plan invalide")
                event["statut"] = "validé"
                return result
            except (OSError,ValueError,RuntimeError) as exc:
                event["statut"] = str(exc) if str(exc) in {"Citation invalide","Information non sourcée","Format invalide","Plan invalide"} else failure(exc)
                raise
            finally:
                if isinstance(api, Gemini) and api.trace.attempts:
                    event["requêtes"] = api.trace.attempts
                    event["modele"] = api.trace.attempts[-1]["modele"]
                    self.metrics["appels_api"] += len(api.trace.attempts) - 1
                event["ms"] = round((perf_counter()-begin)*1000)

        def say(self, text, choices=(), urls=()):
            self.choices = list(choices)
            self.display_sources = list(urls)
            return text

        def _question(self, api, key, model, q, start):
            q = self.planner.resolve(q)
            reply = self.respond(api,key,model,q,start)
            provider = getattr(api, "provider", None)
            if provider in PROVIDERS and provider != "gemini":
                self.metrics["route"] = self.metrics["route"].replace("Gemini", PROVIDERS[provider][0])
            self.planner.memory.choices = tuple(self.choices)
            self.metrics["sources"] = len(self.sources)
            return reply

        def respond(self, api, key, model, q, start):
            self.choices = []
            self.degree_menu = False
            g = self.guide
            t = core.basic(q)
            if re.fullmatch(r"(?:ok |super |parfait )?(?:merci(?: beaucoup| bob| pour ton aide)?|ok|super|parfait|genial|cool)", t):
                return self.say("Avec plaisir ! On peut continuer sur cette formation si tu veux." if g.row
                                else "Avec plaisir ! Je suis là si tu as une autre question.")
            if t in {"au revoir", "a bientot", "bonne journee", "bye"}:
                return self.say("À bientôt et bonne continuation dans tes études !")
            if t in {"bonjour", "salut", "bonsoir", "coucou", "hey", "bob", "ca va", "comment ca va",
                     "tu fais quoi", "qui es tu", "t es qui", "aide", "que peux tu faire", "tu peux m aider"}:
                return self.say("Bonjour ! Je peux t’aider à choisir une formation, à explorer les cours ou à préparer tes démarches. Par quoi veux-tu commencer ?",
                                ["Trouver une formation", "Voir les cours", "Mes démarches", "Vie étudiante"])
            reply = self.planner.execute(q,api,key,model,start)
            if reply:
                return reply
            reply = student_service(self, t)
            if reply is not None:
                return reply
            reply = self.orientation.handle(t)
            if reply is not None:
                return reply
            if t in {"trouver un master", "je veux faire un master"}:
                return self.subjects()
            if t == "voir les cours" and not g.row and not g.options:
                return self.say("De quelle formation veux-tu voir les cours ? Donne-moi son nom ou choisis un exemple.",
                                ["Cours de L1 droit", "Cours du BUT informatique", "UE du master bioinformatique"])
            if t == "voir les cours":
                q = "Quelles sont les UE ?"
            if t in {"comment s inscrire", "comment m inscrire", "je veux m inscrire", "inscription", "comment faire pour m inscrire"}:
                self.step = "inscription"
                return self.say("Tu veux déposer une candidature ou tu as déjà reçu une réponse positive ?",
                                ["Déposer une candidature", "Déjà admis"])
            if t in {"deja admis", "deja admise", "inscription administrative"} or (
                    self.step == "inscription" and t in {"admis", "admise", "je suis admis", "je suis admise"}):
                self.step = ""
                return self.say("Pour une première inscription, commence par obtenir ton attestation de CVEC (paiement ou exonération). Suis ensuite le lien d’inscription de l’université, puis active ton compte étudiant. La FAQ détaille les étapes et les pièces à fournir.",
                                urls=[self.catalogue.admin["S03"]["provenance"]["final_url"]])
            apply = re.fullmatch(r"(?:(?:et |comment |je veux |je voudrais |pour )?(?:faire pour )?(?:candidater|postuler|deposer (?:ma|une) candidature|candidature))(?: (?:en |au |pour le |pour un )?(?:master ?[12]?|m[12]))?", t)
            if apply or (self.step == "year" and re.fullmatch(r"(?:en |le )?(?:m|master ?)[12]", t)):
                y = core.level(t) or g.year
                if not y:
                    self.step = "year"
                    return self.say("Tu souhaites candidater en première ou en deuxième année de master ?", ["M1", "M2"])
                self.step = ""
                platform = "Mon Master" if y == "1" else "eCandidat"
                return self.say(f"Pour une candidature en M{y}, commence en général par {platform}. Cherche la formation, puis vérifie son calendrier et les pièces demandées avant de déposer ton dossier.\n\nSi tu es ressortissant d’un pays hors EEE et que tu résides dans un pays couvert par « Études en France », suis cette procédure. Vérifie les modalités propres à ton parcours sur sa fiche.",
                                urls=[self.catalogue.admin["S02"]["provenance"]["final_url"]] + ([g.track_url or g.row["url"]] if g.row else []))
            in_masters = self.step == "masters"
            self.step = ""
            if t == "tous les masters":
                return g.mentions(self.catalogue.rows)
            if g.options and g.options[0].kind == "master" and t in {
                    "les parcours", "quels sont les parcours", "parcours", "voir les cours", "les cours", "les ue"}:
                g.menu_programme = ("", "", "", False, "parcours" in t)
                return g.menu("Pour quel master ? Choisis une mention pour voir " +
                              ("ses parcours." if "parcours" in t else "ses cours."), g.options)
            if not self.pending:
                domain = re.sub(r"^(?:(?:je veux faire|j aimerais faire|je voudrais faire|je cherche|j aime|je m interesse a|plutot|en) )?(?:(?:de |du |la |l |les |un master en )+)?", "", t)
                domain = {"math": "mathematiques", "maths": "mathematiques", "psycho": "psychologie"}.get(domain, domain)
                if domain and not re.search(r"\b(master|masters|parcours|m[12]|ue|stage)\b", domain) and not domain.isdigit():
                    rows = self.catalogue.find(domain)
                    if rows and (not g.options or not any(core.words(i.label) == t for i in g.options)):
                        if not in_masters and not g.row and not g.options:
                            options = [r["degree"]+" "+domain for r in self.orientation.rows
                                       if domain in core.words(r["title"]).split()]
                            if options:
                                return self.say("Quel diplôme t’intéresse dans ce domaine ?",
                                                list(dict.fromkeys(options)) + ["Master "+domain])
                        q = "master " + domain
            answer = super()._question(api, key, model, q, start)
            if self.relay and not key and self.metrics["route"].startswith("RAG ") and not g.sources and not self.metrics["route"].endswith("clarification"):
                scope = g.scope() or {}
                question = q + (" — master " + scope["master"] if scope.get("master") else "")
                before = perf_counter()
                result = self.relay.answer(question[:2000])
                self.metrics["relais_ms"] = round((perf_counter()-before)*1000)
                self.metrics["relais"] = "accepté" if result else "sans réponse exploitable"
                if result:
                    self.metrics["route"] = "relais"
                    g.sources = result["sources"]
                    return self.say(result["answer"], urls=g.sources)
            if "Gemini" in answer and "Gemini" not in q:
                return self.say("Je n’ai pas pu vérifier cette information. Peux-tu préciser la formation ou la démarche ?")
            if answer.startswith("Tu veux les parcours de M1"):
                self.choices = ["M1", "M2"]
            if answer.startswith("Tu veux les UE du master 1"):
                self.choices = ["M1", "M2"]
                return f"Pour le master {g.row['title']}, tu veux voir les cours de première année (M1) ou de deuxième année (M2) ?"
            if answer.startswith("Voici les masters correspondants") and len(g.options) == 1:
                answer = g.choose(g.options[0])
            if "Tu veux voir les UE ou le lien" in answer:
                self.choices = ["Voir les cours", "Comment candidater ?", "Lien"]
            if answer.startswith("Tu veux déposer une candidature en M1"):
                self.choices = ["M1", "M2"]
            if answer.startswith("Voici les masters correspondants"):
                return answer.replace("Voici les masters correspondants. Lequel t’intéresse ?", f"J’ai trouvé {len(g.options)} masters. Lequel veux-tu explorer ?")
            return answer

        def subjects(self):
            self.orientation.reset()
            self.guide.clear()
            self.pending = None
            self.step = "masters"
            return self.say("On peut commencer par une matière que tu aimes. Quel domaine t’intéresse ? Tu peux aussi me dire quelle licence tu prépares, par exemple « Quels masters après une licence de biologie ? »",
                            SUBJECTS + ["Tous les masters"])

        def structured(self, plan, q):
            if plan.get("intent") == "mentions" and plan.get("target") == "*":
                return self.subjects()
            return super().structured(plan, q)

        def synthesise(self, api, key, model, q, context, evidence, deadline, problem):
            if key and not problem:
                result = super().synthesise(api, key, model, q, context, evidence, deadline, problem)
                if not self.metrics["route"].endswith("extraits"):
                    return result
            # Un score lexical élevé peut ne refléter que le titre d'une UE.
            self.guide.sources = []
            terms = set(core.basic(q).split()) - set("je tu comment quel quels quelle quelles sont pour dans avec avoir faire est les des une sur mon mes que cette peux universite paris cite".split())
            terms = {w for w in terms if len(w) > 2}
            for item in evidence:
                heading = item["rubrique"].split(" · ")[-1]
                if not terms or not terms <= set(core.words(heading).split()):
                    continue
                body = item["texte"].strip()
                if len(body) <= 650 and len(body) >= 30 and body.endswith((".", "!", "?")):
                    self.guide.sources = [item["url"]]
                    return f'{item["titre"]}\n{body}'
            if context:
                return self.say(f"Je n’ai pas trouvé cette information pour {context['master']}. Tu peux vérifier la fiche officielle ou me demander le programme.",
                                ["Voir les cours"], [self.guide.track_url or self.guide.row["url"]])
            return self.say("Je n’ai pas trouvé de réponse fiable dans le catalogue. Je peux t’aider sur les formations et les démarches de Paris Cité. Quelle formation ou démarche t’intéresse ?",
                            ["Trouver une formation", "Mes démarches"])

    return WebChat
