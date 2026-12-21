"""Recherche structurée dans les mentions, parcours, UE et rubriques des fiches."""
from collections import defaultdict
from functools import cached_property, lru_cache
import re
from orientation import degrees, brief


def normalize(norm, text):
    s = norm(text).replace("bio informatique", "bioinformatique")
    s = re.sub(r"\b(?:info|maths?|psycho|bioinfo|svt|ia)\b", lambda m: {
        "info":"informatique", "math":"mathematiques", "maths":"mathematiques",
        "psycho":"psychologie", "bioinfo":"bioinformatique", "svt":"sciences de la vie",
        "ia":"intelligence artificielle"}[m[0]], s)
    return s


def contains(haystack, needle):
    return bool(needle and " "+needle+" " in " "+haystack+" ")


class Directory:
    def __init__(self, cat, norm):
        self.cat = cat
        self.norm = norm

    @cached_property
    def rows(self):
        return [*self.cat.rows, *degrees(self.cat.data/"directory/catalogue.json")]

    @cached_property
    def titles(self):
        titles=[]
        for r in self.rows:
            title=normalize(self.norm,r["title"])
            titles.append((title,r))
            if r["title"].endswith(")"):
                short=normalize(self.norm,r["title"].rsplit("(",1)[0])
                if short and short!=title:
                    titles.append((short,r))
        return titles

    def match(self, t, kind):
        found = [(name,r) for name,r in self.titles if r["degree"]==kind and contains(t,name)]
        return [r for name,r in found if not any(name!=n and contains(n,name) for n,_ in found)]

    @cached_property
    def modules(self):
        index = defaultdict(list)
        for row in self.rows:
            for unit in row["detail"].get("curriculum",[]):
                if unit.get("node_kind") == "teaching" and unit.get("ects"):
                    index[normalize(self.norm,unit["label"])].append((unit,row))
        return index

    def credits(self,t):
        matches = [k for k in self.modules if len(k)>=5 and contains(t,k)]
        if not matches:
            return []
        best=max(matches,key=len)
        records=self.modules[best]
        scoped=[(u,r) for u,r in records if contains(t,normalize(self.norm,r["title"]))]
        return scoped or records

    def track_name(self,track):
        return re.split(r"parcours\s*:?\s*",track["title"],flags=re.I)[-1].strip()

    def track(self,row,t):
        candidates=[]
        for track in row["detail"].get("tracks",[]):
            name=normalize(self.norm,self.track_name(track))
            short=re.sub(r"\s+[a-z]{2,6}$","",name) if track["title"].endswith(")") else name
            acronym=re.search(r"\(([A-Z]{2,10})\)$",track["title"])
            if contains(t,short) or (acronym and contains(t,acronym[1].lower())):
                candidates.append(track)
        return candidates[0] if len(candidates)==1 else None

    def courses(self,row,track=None,semester="",year=""):
        data=self.cat.document(track["url"]) if track else row["detail"]
        by_sem=defaultdict(dict)
        for u in data.get("curriculum",[]):
            if u.get("node_kind")!="teaching":
                continue
            sem=u.get("semester","")
            nums=[int(n) for n in re.findall(r"\d+",sem)]
            if semester and int(semester) not in nums:
                continue
            if year and not semester and not any((n+1)//2==int(year) for n in nums):
                continue
            by_sem[sem][u["label"]]=None
        return by_sem

    def section(self,track,headings):
        doc=self.cat.document(track["url"])
        for title in headings:
            for part in doc.get("sections",[]):
                if self.norm(part["heading"])==title and part["text"].strip():
                    return brief(part["text"])
        return ""

    @cached_property
    def admissions(self):
        # Exclure les parcours explicitement de M2 et les critères de passage en M2.
        result=[]
        for row in self.cat.rows:
            for tr in row["detail"].get("tracks",[]):
                if re.search(r"\b(m2|master 2)\b",self.norm(tr["title"])):
                    continue
                doc=self.cat.document(tr["url"])
                for sec in doc.get("sections",[]):
                    if self.norm(sec["heading"]) not in {"public cible","conditions d admission","pre requis","prerequis"}:
                        continue
                    text=re.split(r"\b(?:M2|Master 2)\b",sec["text"],flags=re.I)[0]
                    if "licence" in text.lower():
                        result.append((row,tr,self.norm(text)))
        return result

    def eligible(self,subject,interest):
        seen=set()
        for row,tr,condition in self.admissions:
            if tr["url"] in seen or not re.search(self.cat.degree_pattern(subject),condition):
                continue
            courses=self.courses(row,tr,year="1")
            evidence=[label for names in courses.values() for label in names
                      if re.search(interest,self.norm(label))]
            if evidence:
                seen.add(tr["url"])
                yield row,tr,evidence

    @cached_property
    def descriptors(self):
        records=[]
        for row in self.rows:
            names=[self.norm(t["title"]) for t in row["detail"].get("tracks",[])]
            labels=[self.norm(u['label']) for u in row['detail'].get("curriculum",[]) if u.get('node_kind')=='teaching']
            records.append((row,self.norm(row['title']),names,labels))
        return records

    def rank(self, concepts, exclude, postbac):
        ranked=[]
        for row,title,tracks,labels in self.descriptors:
            if postbac and row["degree"] not in {"Licence","BUT","Double licence","Licence bidisciplinaire"}:
                continue
            if any(re.search(p,title) for p in exclude):
                continue
            if "programmation" in exclude and (re.search("informatique|logiciel|mathematique",title)
                    or any(re.search(r"programmation|algorithmique|python",l) for l in labels)):
                continue
            score=0
            coverage=0
            for pattern in concepts:
                points=9 if re.search(pattern,title) else 5 if any(re.search(pattern,n) for n in tracks) else 2 if any(re.search(pattern,n) for n in labels) else 0
                score+=points
                coverage+=bool(points)
            if coverage:
                ranked.append((coverage,score,row))
        return sorted(ranked,key=lambda x:(-x[0],-x[1],x[2]["degree"]!="Licence",x[2]["title"]))


@lru_cache(maxsize=2)
def directory(cat,norm):
    return Directory(cat,norm)
