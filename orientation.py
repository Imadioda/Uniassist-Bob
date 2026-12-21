"""Navigation dans les diplômes hors master. Une sélection par conversation."""
import json
import re
from functools import cached_property, lru_cache

LEVELS = ["Licences", "BUT", "PASS et LAS", "Doubles licences", "Licences bidisciplinaires",
          "Licences pro", "Masters", "Doctorat"]
APPLY = ["L1", "L2", "L3", "M1", "M2", "Doctorat", "Autres démarches"]
KINDS = {
    "PASS & LAS": r"pass|las|l as|acces sante",
    "Double licence": r"doubles? licences?",
    "Licence bidisciplinaire": r"licences? bidisciplinaires?",
    "Licence professionnelle": r"licences? pro(?:fessionnelles?)?|lp",
    "BUT": r"but|b u t|bachelor universitaire de technologie",
    "Doctorat": r"doctorats?|ecoles? doctorales?|these|ed",
    "Licence": r"licences?|l[123]",
}


@lru_cache(maxsize=2)
def degrees(path):
    with path.open() as stream:
        return [r for r in json.load(stream)["rows"] if r["degree"] in KINDS]


def clean(value):
    return " ".join(str(value).split("<!--")[0].split("Lire plus")[0].split())


def brief(value):
    text = clean(value)
    if "Informations RNCP" in text[:40]:
        return ""
    if len(text) <= 460:
        return text
    end = text.rfind(". ", 140, 460)
    return text[:end+1] if end > 0 else text[:450].rsplit(" ", 1)[0] + "…"


class Orientation:
    def __init__(self, chat, core):
        self.chat = chat
        self.norm = core.norm
        self.reset()

    def reset(self):
        self.row = self.track = None
        self.items = []
        self.pending = ""
        self.year = ""
        self.pending_semester = ""
        self.last_courses = None

    @cached_property
    def rows(self):
        return degrees(self.chat.catalogue.data / "directory/catalogue.json")

    @cached_property
    def links(self):
        index = {}
        for row in [*self.rows, *self.chat.catalogue.rows]:
            title = self.norm(row["title"])
            degree = self.norm(row["degree"])
            index[degree + " " + title] = row["url"]
            if title.startswith(degree+" ") or row["degree"] in {"PASS & LAS","Doctorat"}:
                index[title] = row["url"]
        return index

    def official(self, text):
        match = re.search(r"\b(?:fiche|lien)(?: officielle?)? (?:de la |du |de |pour |vers )?(.+)", text)
        if not match:
            return None
        name = match[1]
        url = self.links.get(name)
        if not url:
            name = re.sub(r"^(licence|master|but|doctorat) (?:de |en |d )", r"\1 ", name)
            url = self.links.get(name)
        if url:
            self.chat.metrics["route"] = "fiche officielle"
            return self.chat.say(url, urls=[url])
        return None

    def start(self):
        self.reset()
        self.chat.guide.clear()
        self.chat.pending = None
        self.chat.step = ""

    def menu(self, title, items, intent=""):
        self.items = items
        self.pending = intent
        self.chat.degree_menu = True
        lines = [f"{i}. {item['title']}" for i, item in enumerate(items, 1)]
        return self.chat.say("\n".join([title] + lines), urls=[r["url"] for r in items])

    def admission(self, level):
        doc = self.chat.catalogue.admin["S02"]
        if level in {"l1", "l2", "l3"}:
            platform = "Parcoursup" if level == "l1" else "eCandidat"
            text = (f"Pour entrer en {level.upper()}, commence en général par {platform}. "
                    "Vérifie sur la fiche de la formation les dates et les pièces à fournir. "
                    "Si tu es ressortissant d’un pays hors EEE et résides dans un pays couvert par Études en France, vérifie la procédure dédiée avant de déposer ton dossier.")
        else:
            section = next((s for s in doc["sections"] if level in self.norm(s["heading"])), None)
            text = brief(section["text"]) if section else "Les modalités dépendent de la formation. Consulte la rubrique qui correspond à ton profil sur la page des candidatures."
        self.pending = ""
        return self.chat.say(text, urls=[doc["provenance"]["final_url"]] + ([self.row["url"]] if self.row else []))

    def handle(self, t):
        say = self.chat.say
        t = re.sub(r"\bl ([123])\b", r"l\1", t)
        t = re.sub(r"\b(?:licence|licences) ([123])\b", r"l\1", t)
        if self.last_courses and t == "tous les cours":
            semester, year = self.last_courses
            return self.detail("courses", semester, year, full=True)
        if re.search(r"\bbut\b", t) and re.search(r"\blicence\b", t) and re.search(
                r"\b(difference|differences|entre|ou|comparer|compare|hesite|choisir|vs)\b",t):
            self.start()
            subject = "informatique" if "informatique" in t else ""
            choices = ["Licence " + subject, "BUT " + subject] if subject else ["Licences","BUT"]
            rows = [r for r in self.rows if subject and r["degree"] in {"Licence","BUT"}
                    and self.norm(r["title"]) in {"informatique","informatique info"}]
            if rows:
                return say("La licence Informatique propose notamment un parcours d’informatique fondamentale. Le BUT Informatique met l’accent sur les mises en situation professionnelles et les stages. Pour choisir, regarde les cours et la place de la pratique dans chaque parcours. Lequel veux-tu explorer ?",
                           choices, [r["url"] for r in rows])
            return say("Le BUT se prépare en IUT et met l’accent sur les situations professionnelles. En licence, les cours et la spécialisation varient selon le parcours. Quelle discipline veux-tu comparer ?", choices,
                       ["https://odf.u-paris.fr/"])
        t = re.sub(r"\b(premier|1er|deuxieme|second|2eme|troisieme|quatrieme|cinquieme|sixieme) semestre\b",
                   lambda m: "semestre " + dict(premier="1",deuxieme="2",second="2",troisieme="3",
                    quatrieme="4",cinquieme="5",sixieme="6").get(m[1],m[1][0]), t)
        t = re.sub(r"\b(premiere|deuxieme|troisieme) annee de licence\b",
                   lambda m: "l" + {"premiere":"1","deuxieme":"2","troisieme":"3"}[m[1]], t)
        if re.search(r"\b(terminale|apres le bac|lyceen|lyceenne)\b",t) and not re.search(r"\b(licence|but|pass|las|master)\b",t):
            tokens = set(t.split()) - {"le","la","de","des","en","et","du","les","l","a","je","un","une","d","au","pour","avec","quelles","formation","formations","apres","bac","terminale","lyceen","lyceenne"}
            tokens = {{"info":"informatique", "maths":"mathematiques", "psycho":"psychologie"}.get(w,w) for w in tokens}
            rows = [r for r in self.rows if r["degree"] in {"Licence","Double licence","BUT","Licence bidisciplinaire"}
                    and tokens.intersection(self.norm(r["title"]).split())]
            self.start()
            if rows:
                return self.menu("Voici des pistes après le bac. Laquelle veux-tu découvrir ?",
                                 [dict(r, title=r["degree"]+" · "+r["title"], original=r) for r in rows])
            return say("Après le bac, tu peux explorer ces voies. Quelle matière t’intéresse ?", ["Licences","BUT","Doubles licences","PASS et LAS"])
        if t in {"orientation", "je suis perdu", "je suis perdue", "je ne sais pas quoi faire",
                 "je cherche une formation", "trouver une formation", "choisir une formation",
                 "formations", "quelles formations proposez vous", "apres le bac", "que faire apres le bac"}:
            self.start()
            return say("Quel type de formation t’intéresse ? Si tu hésites, indique une matière et ton niveau, par exemple « Je suis en terminale et j’aime l’informatique ».", LEVELS)
        if t in {"mes demarches", "demarches et inscriptions", "demarches", "autres demarches"}:
            self.start()
            return say("Où en es-tu dans tes démarches ?", ["Comment candidater ?", "Comment m’inscrire ?", "Certificat de scolarité", "Convention de stage"])
        if self.pending == "apply" and t in {"m1", "m2"}:
            self.start()
            self.chat.step = "year"
            return None
        if re.search(r"\b(masters?|m[12])\b", t):
            self.reset()
            return None
        level = re.search(r"\b(?:l|licence )([123])\b", t)
        semester = re.search(r"\b(?:s|semestre )0?([1-6])\b", t)
        if level and semester and (int(semester[1])+1)//2 != int(level[1]):
            return say(f"Le semestre {semester[1]} ne correspond pas à la L{level[1]} dans la numérotation sur six semestres. Peux-tu préciser l’année et le semestre souhaités ?")
        apply = bool(re.search(r"\b(candidater|postuler|candidature|deposer ma candidature)\b", t))
        if self.pending == "apply" and t in {"l1","l2","l3","doctorat"}:
            return self.admission(t)
        if apply and level:
            self.start()
            return self.admission("l" + level[1])
        if apply and "doctorat" in t:
            self.start()
            return self.admission("doctorat")
        if apply and ("licence" in t or not re.search(r"\b(but|pass|las)\b",t) and self.row and self.row["degree"] == "Licence") and "pro" not in t:
            self.pending = "apply"
            return say("Pour quelle année de licence veux-tu déposer ton dossier ?", ["L1", "L2", "L3"])
        if apply and not self.chat.guide.row and t in {"comment candidater", "candidater", "postuler", "deposer une candidature", "candidature"}:
            if self.row:
                return self.detail("admission")
            self.start()
            self.pending = "apply"
            return say("Pour quelle année ou quel diplôme veux-tu candidater ?", APPLY)
        if self.items:
            ordinal = re.fullmatch(r"(?:(?:je prends|je choisis) )?(?:(?:le|la|numero) )?(premier|premiere|deuxieme|second|seconde|troisieme|[0-9]+)(?: parcours)?", t)
            if ordinal:
                t = {"premier":"1", "premiere":"1", "deuxieme":"2", "second":"2", "seconde":"2", "troisieme":"3"}.get(ordinal[1],ordinal[1])
        if self.items and t.isdigit():
            if not 1 <= int(t) <= len(self.items):
                return say("Choisis un numéro de la dernière liste.")
            item = self.items[int(t)-1]
            self.items = []
            if "degree" in item:
                selected = item.get("original",item)
                if selected["degree"] in {"Master","Double master"}:
                    self.start()
                    return self.chat.guide.open(selected,overview=True)
                self.row = selected
            else:
                self.track = item
            return self.detail(self.pending)
        if self.row and t in {"lien","fiche officielle","source","sources"}:
            tracks = self.row["detail"].get("tracks", [])
            url = (self.track or (tracks[0] if len(tracks)==1 else self.row))["url"]
            return say(url, urls=[url])
        kind = next((k for k, pattern in KINDS.items() if re.search(r"\b("+pattern+r")\b", t)), None)
        if kind == "PASS & LAS" and "pass" in t and re.search(r"\bl ?as\b", t):
            self.start()
            return say("En PASS, la santé est ta matière principale (48 crédits sur 60). Tu choisis aussi une mineure hors santé.\n\nEn LAS, c’est l’inverse : tu suis une licence dans une discipline qui t’intéresse, avec une option santé. Tu peux ainsi poursuivre dans cette discipline.\n\nQuelle voie veux-tu explorer ?", ["PASS","LAS"], [r["url"] for r in self.rows if r["degree"] == kind])
        intent = next((k for k, p in [
            ("courses", r"cours|matieres|enseignements|ues?|programme|semestre|s[1-6]"),
            ("tracks", r"parcours|specialites"),
            ("admission", r"admission|conditions|pre requis|prerequis|candidater|candidature"),
            ("career", r"debouches|metiers"),
            ("place", r"lieu|campus|ou se|adresse|site"),
            ("duration", r"duree|dure|combien (?:de temps|d annees)|credits|ects"),
            ("internship", r"stages?"),
            ("next", r"poursuite|apres"),
            ("intro", r"presentation|objectifs|presente|c est quoi") ] if re.search(r"\b("+p+r")\b",t)), "")
        if self.row and "licence" in self.row["degree"].lower() and level and re.fullmatch(
                r"(?:(?:et|plutot|les cours|cours|en|pour|la|le|programme|du|de|cette annee) )*l[123](?: (?:s|semestre )[1-6])?", t):
            return self.detail("courses", semester[1] if semester else "", level[1])
        if self.row and self.row["degree"] == "BUT" and re.fullmatch(r"(?:et )?(?:en )?but ?[123]", t):
            return self.detail("courses", year=t[-1])
        if not kind:
            if self.items and not self.row and intent:
                self.pending_semester = semester[1] if semester else ""
                return self.menu("Pour quelle formation ?", self.items, intent)
            if self.items and self.row and intent:
                self.pending_semester = semester[1] if semester else ""
            if self.row and intent:
                return self.detail(intent, semester[1] if semester else "", level[1] if level else "")
            if self.items and self.row and not intent:
                hits = [i for i in self.items if t and t in self.norm(i["title"])]
                if len(hits)==1:
                    self.track = hits[0]
                    return self.detail(self.pending)
            if self.items and self.items[0].get("degree") and not intent:
                matches = [r for r in self.items if t == self.norm(r["title"])]
                if not matches and len(t)>2:
                    matches = [r for r in self.items if t in self.norm(r["title"]).split()]
                if len(matches) == 1:
                    self.row = matches[0]
                    self.items = []
                    return self.detail(self.pending)
            return None
        self.start()
        if kind == "BUT" and re.search(r"\bbut [123]\b",t):
            self.year = re.search(r"\bbut ([123])\b",t)[1]
        rows = [r for r in self.rows if r["degree"] == kind]
        text = re.sub(r"\b("+KINDS[kind]+r")\b", " ", t)
        text = re.sub(r"\b(?:semestre|s) ?0?[1-6]\b", " ", text)
        if kind == "PASS & LAS":
            rows = [r for r in rows if ("pass" in t) == ("PASS" in r["title"])]
        else:
            aliases = {"info":"informatique", "psycho":"psychologie", "maths":"mathematiques",
                       "biologie":"vie", "bio":"vie", "eco":"economie", "droit":"droit"}
            def words(s):
                return {w for w in self.norm(s).split() if w not in {
                    "le","la","les","de","des","du","et","en","un","une","d","l","a","au","pour","licence","parcours","ecole","doctorale"}}
            vocabulary = [words(r["title"]) for r in rows]
            tokens = {aliases.get(w,w) for w in words(text)}
            if len(tokens)>1 and "formation" in tokens and "education" not in tokens:
                tokens.discard("formation")
            wanted = tokens.intersection(set().union(*vocabulary))
            if not wanted and re.search(r"\b(?:licences?|but|doctorat) (?:de |en |d )[a-z]+",t) and kind not in {"Licence bidisciplinaire","Licence professionnelle","Double licence"}:
                return say("Je ne reconnais pas cette spécialité dans le catalogue. Peux-tu préciser son intitulé ou consulter la liste ?", [kind], ["https://odf.u-paris.fr/"])
            if wanted:
                matches = [r for r, names in zip(rows, vocabulary) if wanted <= names]
                rows = [r for r in matches if words(r["title"]) == wanted] or matches
        if not rows:
            return say("Je n’ai pas trouvé cette combinaison. Tu peux préciser le nom de la formation ?", LEVELS)
        if len(rows) > 1:
            self.year = level[1] if level else ""
            self.pending_semester = semester[1] if semester else ""
            return self.menu(f"Voici les fiches de la rubrique « {kind} ». Laquelle veux-tu explorer ?", rows, intent)
        self.row = rows[0]
        return self.detail(intent, semester[1] if semester else "", level[1] if level else "")

    def detail(self, intent="", semester="", year="", full=False):
        row = self.row
        info = row["detail"]
        tracks = info.get("tracks", [])
        if semester or year:
            self.year = year
        if not semester and intent == "courses":
            semester = self.pending_semester if self.pending == "courses" else ""
        self.pending = ""
        self.items = []
        self.last_courses = None
        if tracks and (intent == "tracks" or len(tracks)>1 and not self.track and intent in {"courses","admission","internship","career","next"}):
            self.track = None
            self.pending_semester = semester
            return self.menu(f"{row['degree']} · {row['title']}\nQuel parcours veux-tu consulter ?", tracks, "" if intent=="tracks" else intent)
        track = self.track or (tracks[0] if len(tracks)==1 else None)
        doc = self.chat.catalogue.document(track["url"]) if track else {}
        sections = {**info["sections"], **{s["heading"]:s["text"] for s in doc.get("sections", [])}}
        fields = {**info["fields"], **doc.get("fields",{})}
        title = track["title"] if track else row["degree"] + " · " + row["title"]
        urls = list(dict.fromkeys([(track or row)["url"],row["url"]]))
        choices = ["Voir les cours", "Conditions d’admission", "Fiche officielle"]
        if row["degree"] == "Doctorat":
            choices = ["Présentation", "Conditions d’admission", "Fiche officielle"]
        if len(tracks)>1:
            choices.insert(0,"Voir les parcours")
        if intent=="courses":
            units = doc.get("curriculum") or (info["curriculum"] if len(tracks)<=1 else [])
            groups = {}
            for unit in units:
                if unit["node_kind"] != "teaching":
                    continue
                sem = unit.get("semester","")
                nums = [int(x) for x in re.findall(r"\d+",sem)]
                if semester and int(semester) not in nums:
                    continue
                if not semester and self.year and not any((n+1)//2 == int(self.year) for n in nums):
                    continue
                groups.setdefault(sem,{}).setdefault(unit["label"],None)
            if groups:
                lines = [title, "Voici les enseignements référencés. Certains sont au choix."]
                truncated = False
                for sem, names in groups.items():
                    lines.append(sem + "\n" + "\n".join("• "+n for n in (names if full else list(names)[:20])))
                    if not full and len(names)>20:
                        truncated = True
                        lines.append(f"… et {len(names)-20} autres enseignements.")
                if self.year and not semester:
                    expected = {int(self.year)*2-1, int(self.year)*2}
                    missing = expected - {int(n) for sem in groups for n in re.findall(r"\d+",sem)}
                    for n in sorted(missing):
                        lines.append(f"Semestre {n} · Je n’ai pas les cours de ce semestre dans la fiche disponible.")
                actions = ["Fiche officielle","Conditions d’admission"]
                if truncated:
                    self.last_courses = (semester, self.year)
                    actions.insert(0,"Tous les cours")
                return self.chat.say("\n\n".join(lines), actions, urls)
            if semester or self.year:
                return self.chat.say(f"{title}\nJe n’ai pas de liste de cours vérifiée pour cette période. La fiche du parcours peut préciser le programme.", ["Fiche officielle"], urls)
        keys = {"courses":["Programme"],"admission":["Conditions d'admission","Modalités de candidature","Public cible"],
                "career":["Débouchés professionnels"], "internship":["Stages et projets tutorés","Stage"],
                "next":["Poursuite d'études"], "intro":["Présentation","Objectifs"]}
        facts = {"place":["Lieu(x) de formation"],"duration":["Durée","ECTS"]}
        labels = facts.get(intent, ["Durée","ECTS","Niveau(x) d'entrée","Lieu(x) de formation"])
        details = [k+" · "+clean(fields[k]) for k in labels if fields.get(k)]
        if intent in keys:
            details = [brief(sections[k]) for k in keys[intent] if sections.get(k) and brief(sections[k])][:1]
        if not intent and not self.track and len(tracks)>1:
            details.append(f"La fiche propose {len(tracks)} parcours. Tu peux voir leurs intitulés ou explorer les cours.")
        if not details and intent=="admission" and row["degree"]=="Licence":
            self.pending = "apply"
            return self.chat.say("Pour quelle année veux-tu connaître la procédure ?",["L1","L2","L3"], urls)
        if not details:
            details = ["Je n’ai pas ce détail dans la fiche disponible. Tu peux consulter la source officielle."]
        return self.chat.say(title+"\n\n"+"\n".join(details), choices, urls)
