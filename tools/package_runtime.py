"""Package an existing UniAssist 10 snapshot for offline use with Bob."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

REPO = Path(__file__).resolve().parents[1]
# This list deliberately excludes caches, credentials, collection logs and backups.
FILES = (
    "requirements-semantic.txt",
    "scripts/chat_catalogue.py", "scripts/chat_gemini.py", "scripts/prepare_semantic.py",
    *(f"uniassist/{name}.py" for name in (
        "__init__", "answers", "dialogue", "directory", "faq", "guidance", "guide_etudes",
        "maquettes", "recherche_chat", "research_paths", "retrieval", "semantic")),
    "data/collected/documents.json", "data/collected/module_details.json",
    "data/collected/modules.csv", "data/directory/catalogue.json",
    "data/directory/programmes.csv", "data/directory/recursive/documents.jsonl",
    "data/directory/recursive/liens.csv", "data/directory/recursive/programmes.csv",
    "data/index/build_report.json", "data/index/corpus.json", "data/index/e5.npz",
)
SEARCH = "data/index/search.sqlite"
GRAPH = "data/directory/recursive/progression.sqlite"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build(root, dist):
    for name in (*FILES, SEARCH, GRAPH):
        path = root / name
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f"Missing file or symlink in runtime: {name}")
    report = json.loads((root / "data/index/build_report.json").read_bytes())
    for name, expected in {**report["input_hashes"],
                           "data/index/corpus.json": report["corpus_sha256"]}.items():
        if name not in FILES or digest(root / name) != expected:
            raise ValueError(f"Snapshot mismatch: {name}")
    dist.mkdir(exist_ok=True)
    target = dist / "uniassist-10.zip"
    with TemporaryDirectory(dir=dist) as temp:
        tmp = Path(temp)
        # Rebuild copies without free pages or the crawler's URL and state tables.
        with ZipFile(tmp / target.name, "w", ZIP_DEFLATED, compresslevel=5) as archive:
            for name in FILES:
                method = ZIP_STORED if name.endswith(".npz") else ZIP_DEFLATED
                archive.write(root / name, "uniassist-10/" + name, compress_type=method)
            for name in (SEARCH, GRAPH):
                source = sqlite3.connect((root / name).as_uri() + "?mode=ro", uri=True)
                dest = tmp / Path(name).name
                try:
                    if name == SEARCH:
                        metadata = {k: json.loads(v) for k,v in source.execute("SELECT key,value FROM metadata")}
                        if any(metadata.get(k) != report[k] for k in ("input_hashes", "corpus_sha256", "parser_version")):
                            raise ValueError("Index and build report do not match")
                        source.execute("VACUUM INTO ?", (str(dest),))
                    else:
                        graph = sqlite3.connect(dest)
                        try:
                            graph.execute("CREATE TABLE page(id TEXT PRIMARY KEY, kind TEXT, doc TEXT)")
                            graph.execute("CREATE TABLE edge(parent TEXT, child TEXT, PRIMARY KEY(parent, child))")
                            graph.executemany("INSERT INTO page VALUES (?, ?, ?)", source.execute("SELECT id,kind,doc FROM page"))
                            graph.executemany("INSERT INTO edge VALUES (?, ?)", source.execute("SELECT parent,child FROM edge"))
                            graph.commit()
                        finally:
                            graph.close()
                finally:
                    source.close()
                archive.write(dest, "uniassist-10/" + name)
        with ZipFile(tmp / target.name) as archive:
            bad = archive.testzip()
            if bad:
                raise ValueError(f"Invalid ZIP entry: {bad}")
        (tmp / target.name).replace(target)
    target.with_suffix(".zip.sha256").write_text(f"{digest(target)}  {target.name}\n", encoding="ascii")
    print(f"Created {target} ({target.stat().st_size / 2**20:.1f} MiB) and checksum")
    print("Review the catalogue, contact details, source code and distribution rights before sharing.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--projet", type=Path, default=REPO.parent / "uniassist-10")
    args = parser.parse_args()
    build(args.projet.expanduser().resolve(), REPO / "dist")
