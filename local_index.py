"""Recherche locale avec chargement à la demande des passages SQLite."""
import hashlib
import json
import sqlite3
from threading import Lock
from functools import lru_cache


class Passages:
    def __init__(self, db):
        self.db = db
        self.read = lru_cache(maxsize=1024)(self._read)

    def _read(self, key):
        row = self.db.execute("SELECT payload FROM passages WHERE id=?", (key,)).fetchone()
        return json.loads(row[0])

    def __getitem__(self, key):
        return self.read(key)


def prepare(search):
    # Appelé exclusivement dans le worker SQLite de SharedSearch.
    from uniassist import retrieval as r

    class LocalSearcher(r.Searcher):
        def __init__(self):
            self.index, self.corpus = r.INDEX, r.CORPUS
            self._checked_stamp = None
            self.db = sqlite3.connect(self.index.resolve().as_uri() + "?mode=ro", uri=True)
            try:
                self.metadata = {k: json.loads(v) for k, v in self.db.execute("SELECT key,value FROM metadata")}
                if self.metadata["parser_version"] != r.VERSION:
                    raise ValueError("Version de l’index incompatible.")
                for name, expected in self.metadata.get("input_hashes", {}).items():
                    with (r.ROOT / name).open("rb") as stream:
                        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                            raise ValueError("Les sources ont changé. Reconstruis l’index.")
                self.check_current()
                self.passages = Passages(self.db)
                labels = self.db.execute("""
                    SELECT DISTINCT json_extract(payload,'$.entity_label') FROM passages
                    WHERE coalesce(json_extract(payload,'$.catalogue_id'),'') != ''
                """)
                self.entities = {}
                for (label,) in labels:
                    if label:
                        key = r.norm(label)
                        if len(key.split()) >= 2:
                            self.entities[key] = label
            except Exception:
                self.close()
                raise

    search.engine = LocalSearcher()


def local_search(core):
    class LocalSearch(core.SharedSearch):
        def __init__(self):
            super().__init__("bm25")
            self.lock = Lock()
            self.ready = None
            self.hybrid = None
            self.degraded = ""

        def warmup(self):
            with self.lock:
                if self.ready is None:
                    self.ready = self.worker.submit(prepare, self)
                return self.ready

        def retrieve(self, text, trace, passage_filter):
            from time import perf_counter
            from hybrid import Hybrid
            start = perf_counter()
            try:
                if not self.degraded:
                    try:
                        if self.hybrid is None:
                            self.hybrid = Hybrid(self.engine)
                            self.method = "hybrid"
                        return self.hybrid.query(text, trace, passage_filter)
                    except (ImportError, OSError, ValueError, RuntimeError) as exc:
                        self.degraded = type(exc).__name__
                trace.update(recherche="BM25", repli=self.degraded)
                return self.engine.query(text, 16, passage_filter=passage_filter)["results"]
            finally:
                trace["recherche_ms"] = round((perf_counter()-start)*1000)


        def query(self, text, trace, passage_filter=None):
            from time import perf_counter
            start = perf_counter()
            self.warmup().result()
            waited = round((perf_counter() - start) * 1000)
            if waited:
                trace["ouverture_index_ms"] = waited
            return self.worker.submit(self.retrieve, text, trace, passage_filter).result()

    return LocalSearch()
