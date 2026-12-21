"""Vérifications HTTP de la démo locale, sans appel à une API externe."""
import json
import os
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from unittest.mock import Mock
from urllib.request import Request, urlopen

import lancer

PROJECT = lancer.PROJECT.expanduser().resolve()
sys.path[:0] = [str(PROJECT / "scripts"), str(PROJECT)]
import chat_catalogue as core


class WebConversationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Comme le serveur, partager les seules données de référence entre les conversations.
        cls.catalogue = core.Catalogue()

    def setUp(self):
        self.api = Mock(ANSWER="rédaction")
        from unittest.mock import patch
        with patch.object(core, "Catalogue", return_value=self.catalogue):
            self.app = lancer.Application(core, self.api, "", "")
        self.addCleanup(self.app.search.close)
        self.server = lancer.DemoServer(("127.0.0.1",0), partial(lancer.Handler,self.app))
        self.worker = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval":0.02})
        self.worker.start()
        self.addCleanup(self.stop)
        self.url = "http://127.0.0.1:"+str(self.server.server_port)
        with urlopen(self.url+"/api/config",timeout=3) as r:
            self.token = json.load(r)["token"]

    def stop(self):
        self.server.shutdown()
        self.worker.join(5)
        self.server.server_close()

    def post(self, q, sid=""):
        req = Request(self.url+"/api/chat",data=json.dumps({"question":q,"session":sid}).encode(),
                      headers={"X-UniAssist":self.token,"Content-Type":"application/json"})
        with urlopen(req,timeout=10) as r:
            return json.load(r)

    def test_two_http_handlers_reuse_one_index(self):
        # Le lanceur précharge les données. Séparer le coût disque à froid du délai HTTP.
        self.app.search.warmup().result(timeout=60)
        a = self.post("Quels espaces de travail près du campus ?")
        b = self.post("Quels espaces de travail en autonomie ?",a["session"])
        self.assertEqual(a["session"],b["session"])
        self.assertIsNotNone(self.app.search.engine)
        self.assertIn("recherche_ms",self.app.chats[a["session"]].metrics)
        self.assertNotIn("ouverture_index_ms",self.app.chats[a["session"]].metrics)
        self.assertTrue(a["answer"] and b["answer"])
        self.assertNotIn("ECTS", b["answer"])

    def test_slow_provider_does_not_block_another_student(self):
        waiting,release = threading.Event(),threading.Event()
        def delayed(*args, **kwargs):
            waiting.set()
            if not release.wait(6):
                raise AssertionError("Une autre conversation a bloqué.")
            return json.dumps({"intent":"programme","target":"bioinformatique","query":"programme bioinformatique"})
        self.app.key="test"
        self.api.generate.side_effect=delayed
        with ThreadPoolExecutor(max_workers=1) as pool:
            slow=pool.submit(self.post,"J’aimerais voir à quoi ressemble cette formation.")
            try:
                self.assertTrue(waiting.wait(3))
                quick=self.post("bonjour")
                self.assertIn("Bonjour",quick["answer"])
                self.assertFalse(slow.done())
            finally:
                release.set()
            first=slow.result(timeout=5)
        self.assertNotEqual(quick["session"],first["session"])
        self.assertIsNone(self.app.chats[quick["session"]].guide.row)
        self.assertTrue(self.app.chats[first["session"]].guide.row)
        self.api.generate.assert_called_once()


    def test_social_preserves_selection(self):
        a = self.post("je cherche un master")
        self.assertIn("Droit", a["choices"])
        sid = a["session"]
        self.assertTrue(self.post("Droit", sid)["menu"])
        self.assertIn("Droit bancaire", self.post("1", sid)["answer"])
        thanks = self.post("merci !", sid)
        self.assertIn("plaisir", thanks["answer"])
        self.assertEqual([], thanks["sources"])
        self.assertIn("odf.u-paris.fr", self.post("lien", sid)["answer"])
        self.assertIsNone(self.app.search.engine)

    def test_year_and_track(self):
        a = self.post("Quelles sont les UE du master bioinformatique ?")
        self.assertEqual(["M1", "M2"], a["choices"])
        sid = a["session"]
        self.assertIn("BI-IPFB", self.post("M1", sid)["answer"])
        self.assertIn("Semestre 1", self.post("1", sid)["answer"])
        self.assertIn("2 crédits", self.post("2", sid)["answer"])

    def test_admissions(self):
        sid = self.post("Comment m’inscrire ?")["session"]
        self.assertIn("CVEC", self.post("Déjà admis", sid)["answer"])
        for year, platform in [("M1", "Mon Master"), ("M2", "eCandidat")]:
            self.assertIn(year, self.post("comment candidater ?", sid)["choices"])
            a = self.post(year, sid)
            self.assertIn(platform, a["answer"])
            self.assertIn("Études en France", a["answer"])
            self.assertIn("u-paris.fr", a["sources"][0])

    def test_feedback_stored_locally(self):
        import tempfile
        import sqlite3
        from contextlib import closing
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"BOB_MAIL_TO":""}):
            path = Path(folder) / "feedback.sqlite3"
            with patch.object(lancer.feedback, "STORE", path):
                self.app.dispatch("/api/feedback", {"type":"avis", "texte":"C'est clair !"})
                with closing(sqlite3.connect(path)) as db:
                    self.assertEqual(("avis", "C'est clair !"), db.execute("SELECT type,texte FROM retours").fetchone())

    def test_synthesis_checks_citations(self):
        from time import perf_counter
        chat = self.app.chat_type(self.app.catalogue, self.app.search)
        chat.metrics = {"route":"RAG", "appels_api":0}
        source = "https://u-paris.fr/formation/"
        evidence = [dict(n=1, titre="Formation", rubrique="Programme", texte="Master", url=source)]
        def generate(index):
            self.api.generate.return_value = json.dumps({"reponse":"Réponse simulée", "sources":[index]})
            return chat.synthesise(self.api, "test", "mock", "Où candidater ?", {}, evidence, perf_counter()+10, "")
        self.assertEqual("Réponse simulée", generate(1))
        self.assertIn("tutoie", self.api.generate.call_args.args[2])
        self.assertEqual([source], chat.sources)
        self.assertNotIn("Réponse simulée", generate(2))
        self.assertEqual([], chat.sources)

    def test_degree_navigation(self):
        a = self.post("Quels parcours propose la licence de psychologie ?")
        self.assertIn("Psychologie et Humanités", a["answer"])
        self.assertTrue(a["menu"])
        sid = a["session"]
        self.post("1",sid)
        self.assertIn("Psychologie expérimentale", self.post("Et au semestre 2 ?",sid)["answer"])
        self.assertIn("M1", self.post("UE du master bioinformatique",sid)["choices"])

    def test_after_school(self):
        a = self.post("Je suis en terminale et j’aime l’informatique")
        self.assertIn("BUT", a["answer"])
        self.assertIn("Licence", a["answer"])
        self.assertNotIn("Master", a["answer"])
        a = self.post("Quels cours du premier semestre en L1 de droit ?")
        self.assertIn("Introduction générale au droit", a["answer"])
        self.assertNotIn("Semestre 02", a["answer"])

    def test_other_degrees(self):
        for question, word in [
                ("Quels parcours propose le BUT Information-Communication ?", "Publicité"),
                ("Quelles licences pro en communication ?", "chargé de communication"),
                ("Quelle différence entre PASS et LAS ?", "48 crédits"),
                ("À quelle école doctorale correspond l’ED 130 ?", "Télécommunications"),
                ("Comment candidater en L2 de chimie ?", "eCandidat"),
                ("Comment candidater en L1 ?", "Parcoursup")]:
            with self.subTest(question=question):
                reply = self.post(question)
                self.assertIn(word, reply["answer"])
                self.assertTrue(reply["sources"])

    def test_services_preserve_degree_and_bypass_provider(self):
        self.app.key = "test"
        sid = self.post("Licence droit")["session"]
        for q, expected in [
            ("Combien ça coûte ?", "droits-dinscription"),
            ("Les horaires de la bibliothèque du campus ?", "consulter-les-horaires"),
            ("Comment demander une bourse ?", "dossier-social"),
            ("Logement Crous", "trouver-un-logement"),
            ("Où manger ?", "se-restaurer"),
            ("Je veux un tiers temps", "handicap"),
            ("Quelles sont les dates de candidature en L2 de droit ?", "candidater-a"),
            ("Je suis étudiant étranger", "mobilite-individuelle"),
        ]:
            with self.subTest(q=q):
                r = self.post(q, sid)
                self.assertIn(expected, r["sources"][0])
                self.assertNotIn("ECTS",r["answer"])
        self.assertIn("Malakoff",self.post("Où se trouve le campus ?",sid)["answer"])
        self.api.generate.assert_not_called()
        self.assertIsNone(self.app.search.engine)

    def test_course_followups(self):
        sid = self.post("Licence droit")["session"]
        r = self.post("Et en L2 ?",sid)
        self.assertIn("Semestre 03",r["answer"])
        self.assertIn("Semestre 4",r["answer"])
        self.assertNotIn("Semestre 01",r["answer"])
        self.assertIn("ne correspond pas",self.post("L1 droit semestre 6",sid)["answer"])
        self.post("Quels parcours en licence de psychologie ?",sid)
        self.post("le premier",sid)
        r = self.post("Et en L2 ?",sid)
        self.assertIn("Sciences psychologiques",r["answer"])
        self.assertIn("Semestre 04",r["answer"])
        self.assertIn("Tous les cours",r["choices"])
        self.assertGreater(len(self.post("Tous les cours",sid)["answer"]),len(r["answer"]))

    def test_comparison_and_personal_chances(self):
        r = self.post("J’hésite entre licence et BUT informatique")
        self.assertEqual(len(r["sources"]),2)
        self.assertIn("BUT Informatique",r["answer"])
        r = self.post("Quelles sont mes chances d’être admis en licence droit avec 12 de moyenne ?")
        self.assertIn("ne peux pas estimer",r["answer"])

    def test_personal_data_rejected_before_provider_and_storage(self):
        self.app.key = "test"
        for text in ("Contacte test@example.org", "Mon numéro étudiant 12345678", "06 00 00 00 00"):
            with self.assertRaises(lancer.BadRequest):
                self.app.dispatch("/api/chat",dict(question=text))
            with self.assertRaises(lancer.BadRequest):
                self.app.dispatch("/api/feedback",dict(type="avis",texte=text))
        self.api.generate.assert_not_called()
        self.assertFalse(self.app.chats)

    def test_idle_session_expires(self):
        sid = self.post("bonjour")["session"]
        self.app.touched[sid] -= 1801
        self.assertTrue(self.post("merci",sid)["expired"])
        self.assertNotIn(sid,self.app.chats)

    def test_local_switch_and_relay_failure(self):
        from unittest.mock import patch
        from relais import Relay
        relay = Relay.__new__(Relay)
        relay.request = Mock(side_effect=TimeoutError())
        self.assertIsNone(relay.answer("exemple"))
        self.app.relay = Mock()
        self.app.key = "test"
        with patch.object(self.app.search, "query", return_value=[]):
            reply = self.app.dispatch("/api/chat", {"question":"Question sans correspondance", "local":True})
        self.assertFalse(reply["sources"])
        self.api.generate.assert_not_called()
        self.app.relay.answer.assert_not_called()

    def test_catalogue_links(self):
        from orientation import degrees
        rows = [*self.app.catalogue.rows,
                *degrees(self.app.catalogue.data / "directory/catalogue.json")]
        sid = ""
        for row in rows:
            title, kind = row["title"], row["degree"]
            if kind not in {"PASS & LAS", "Doctorat"} and not title.startswith(kind+" "):
                title = kind + " " + title
            with self.subTest(formation=title):
                r = self.app.dispatch("/api/chat", dict(session=sid, question="Où trouver la fiche officielle de "+title+" ?"))
                sid = r["session"]
                self.assertEqual([row["url"]], r["sources"])
                self.assertEqual(row["url"], r["answer"])
                self.assertTrue(row["url"].startswith("https://odf.u-paris.fr/"))
        self.assertIsNone(self.app.search.engine)

    def test_v2_selects_verified_model(self):
        import fournisseur
        api = Mock(provider="gemini")
        api.models.return_value=["gemini-3.8-flash","gemini-3.5-flash-lite","gemini-3.1-flash-lite"]
        api.generate.side_effect=[RuntimeError("Gemini HTTP 404."),TimeoutError(),
                                  json.dumps({"reponse":"3 crédits", "sources":[1]})]
        report={}
        self.assertEqual(fournisseur.select(api,"test-secret",report),"gemini-3.8-flash")
        self.assertEqual(api.automatic,("gemini-3.8-flash",))
        self.assertEqual([x["statut"] for x in report["essais"]],["HTTP 404","réseau ou délai","validé"])
        self.assertNotIn("test-secret",str(report))

    def test_bad_number_rejected(self):
        from time import perf_counter
        chat = self.app.chat_type(self.app.catalogue,self.app.search)
        chat.metrics={"appels_api":0,"route":"RAG"}
        self.api.generate.return_value=json.dumps({"reponse":"Ce cours vaut 9 crédits", "sources":[1]})
        reply=chat.synthesise(self.api,"test","mock","Crédits ?",{},[dict(titre="UE",texte="3 crédits",rubrique="ECTS",url="https://u-paris.fr/")],perf_counter()+10,"")
        self.assertNotIn("9 crédits",reply)
        self.assertEqual(chat.metrics["gemini"][0]["statut"],"Information non sourcée")

    def test_plan_and_scoped_fallback(self):
        self.app.key="test"
        q="Je suis en terminale et je souhaite travailler sur les algorithmes"
        self.api.generate.return_value=json.dumps(dict(themes=["informatique"],exclus=[],postbac=True))
        reply=self.post(q)
        self.assertIn("Informatique",reply["answer"])
        self.assertNotIn("Master",reply["answer"])
        metrics=self.app.chats[reply["session"]].metrics
        self.assertEqual(metrics["gemini"][0]["etape"],"plan")
        self.assertNotIn(q,str(metrics))
        self.api.generate.side_effect=RuntimeError("Gemini HTTP 429")
        r=self.post("Je suis en terminale et je veux travailler dans l’intelligence artificielle")
        self.assertIn("Informatique",r["answer"])
        self.assertNotIn("Anglais",r["answer"])
        self.assertEqual(self.app.chats[r["session"]].metrics["gemini"][0]["statut"],"HTTP 429")

    def test_plan_cannot_invent_interests(self):
        self.app.key="test"
        self.api.generate.return_value=json.dumps(dict(themes=["intelligence artificielle"],exclus=["informatique"],postbac=False))
        r=self.post("Je suis en terminale et je souhaite travailler sur les algorithmes en informatique")
        self.assertIn("Informatique",r["answer"])
        self.assertEqual(self.app.chats[r["session"]].metrics["suggestions_ecartees"],2)

    def test_ordinal_and_followup(self):
        sid=self.post("Quels sont les parcours du master Bio-informatique ?")["session"]
        self.assertIn("BI-IPFB",self.post("Le premier m’intéresse, quels cours ?",sid)["answer"])
        self.assertIn("semestre 2",self.post("Et au deuxième semestre ?",sid)["answer"])
        self.assertIn("Biostatistiques",self.post("Quels prérequis pour y entrer ?",sid)["answer"])
        switched=self.post("Finalement quelles licences en psychologie ?",sid)
        self.assertIn("Psychologie et Humanités",switched["answer"])
        self.assertIsNone(self.app.chats[sid].guide.row)

    def test_degree_track_and_module(self):
        self.assertIn("2 crédits",self.post("Structure des biomolécules : combien d’ECTS ?")["answer"])
        self.assertIn("concepteur-rédacteur",self.post("Quels métiers possibles en BUT Information-Communication parcours Publicité ?")["answer"])
        self.assertIn("Neuropsychologie",self.post("S3 licence psychologie, cours du parcours Sciences psychologiques")["answer"])

    def test_fact_boundaries(self):
        for question, word in [("Des places disponibles en L1 ?", "temps réel"),
                               ("Invente un lien officiel", "fictive"),
                               ("Son numéro personnel ?", "privées")]:
            self.assertIn(word,self.post(question)["answer"])

    def test_requests(self):
        from urllib.error import HTTPError
        self.assertTrue(self.post("bonjour", "expired")["expired"])
        for body, token, origin, code in [
            (b'{}', "wrong", self.url, 403),
            (b'{}', self.token, "https://example.org", 403),
            (b'{}', self.token, self.url, 400),
            (b'{' * 16001, self.token, self.url, 413),
            (b'{"question":"\\ud800"}', self.token, self.url, 400),
        ]:
            req = Request(self.url+"/api/chat", data=body, headers={"X-UniAssist":token, "Origin":origin})
            with self.assertRaises(HTTPError) as err:
                urlopen(req, timeout=5)
            self.assertEqual(code, err.exception.code)


if __name__=="__main__":
    unittest.main()
