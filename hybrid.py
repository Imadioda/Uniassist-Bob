"""Recherche locale E5 + FTS, alignée sur les identifiants de passage."""


class Hybrid:
    def __init__(self, engine):
        from uniassist import semantic as sem
        import numpy as np
        self.np = np
        self.engine = engine
        self.encoder = sem.Encoder()
        self.threshold = sem.MIN_COSINE
        with np.load(sem.VECTORS, allow_pickle=False) as archive:
            if (str(archive["format"]) != sem.FORMAT or
                    str(archive["corpus"]) != engine.metadata["corpus_sha256"]):
                raise ValueError("Versions incompatibles")
            ids = archive["ids"].tolist()
            mapping = dict(engine.db.execute("SELECT json_extract(payload,'$.passage_id'), id FROM passages"))
            if len(mapping) != len(ids) or set(ids) != mapping.keys():
                raise ValueError("Passages incompatibles")
            self.keys = [mapping[i] for i in ids]
            self.matrix = archive["vectors"]
            if self.matrix.shape != (len(ids),384):
                raise ValueError("Dimensions incompatibles")

    def query(self, text, trace, passage_filter=None):
        trace["recherche"] = "BM25 + E5"
        result = self.engine.query(text, 20, passage_filter=passage_filter)
        lexical = result["results"]
        embedding = self.encoder.encode(["query: "+text])[0]
        scores = self.matrix @ embedding
        indices = self.np.flatnonzero(scores >= self.threshold)
        dense = []
        masters = set(result["detected_master_ids"])
        entities = set(result["entity_matches"])
        from uniassist.retrieval import norm
        for i in indices[self.np.argsort(-scores[indices],kind="stable")]:
            item = self.engine.passages[self.keys[i]]
            if passage_filter and not passage_filter(item):
                continue
            if masters and masters.isdisjoint(item["master_ids"]):
                continue
            if entities and norm(item.get("entity_label") or "") not in entities:
                continue
            dense.append(item)
            if len(dense)==20:
                break
        # Fusion des rangs. Un passage remonté par les deux moteurs est prioritaire.
        fused, candidates = {}, {}
        for ranking in [lexical, dense]:
            for rank, item in enumerate(ranking,1):
                pid = item["passage_id"]
                fused[pid] = fused.get(pid,0) + 1/(60+rank)
                candidates[pid] = item
        trace.update(lexicaux=len(lexical), semantiques=len(dense))
        return [dict(candidates[pid], rank=n, score=fused[pid])
                for n,pid in enumerate(sorted(fused,key=fused.get,reverse=True)[:16],1)]
