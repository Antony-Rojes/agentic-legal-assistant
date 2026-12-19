"""Search an explicitly imported, provenance-bearing legal corpus.

No website is scraped implicitly. Corpus administrators supply JSON files containing
source URLs and retrieval dates; every document is checksum-validated before indexing.
"""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from rank_bm25 import BM25Okapi
from sqlalchemy import select

from backend import retrieval
from backend.database import db
from backend.models import LegalSource

SOURCE_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9._:-]{1,199}$")


def _text(value):
    return " ".join(str(value or "").split())


def validate_source(item):
    if not isinstance(item, dict):
        raise ValueError("Each legal source must be a JSON object.")
    source_key = str(item.get("source_key") or "").strip().lower()
    title = _text(item.get("title"))[:500]
    text = _text(item.get("text"))
    source_url = str(item.get("source_url") or "").strip()
    if not SOURCE_KEY_RE.fullmatch(source_key):
        raise ValueError("source_key must be a lowercase, stable identifier.")
    if not title:
        raise ValueError("title is required.")
    if len(text) < 20:
        raise ValueError("text must contain the retrieved legal text.")
    if not source_url.startswith("https://") or len(source_url) > 2000:
        raise ValueError("source_url must be an HTTPS URL.")
    for field in ("effective_from", "effective_to"):
        value = item.get(field)
        if value:
            try:
                datetime.strptime(str(value), "%Y-%m-%d")
            except ValueError:
                raise ValueError(f"{field} must use YYYY-MM-DD.")
    return {
        "source_key": source_key,
        "title": title,
        "provision": _text(item.get("provision"))[:200] or None,
        "jurisdiction": _text(item.get("jurisdiction"))[:100] or "India",
        "text": text,
        "source_url": source_url,
        "effective_from": item.get("effective_from") or None,
        "effective_to": item.get("effective_to") or None,
        "checksum": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }


def import_sources(items):
    if isinstance(items, dict):
        items = items.get("sources")
    if not isinstance(items, list):
        raise ValueError("Corpus JSON must be a list or an object containing sources.")
    imported, errors = [], []
    for index, item in enumerate(items):
        try:
            data = validate_source(item)
            existing = db.session.scalar(select(LegalSource).where(LegalSource.source_key == data["source_key"]))
            if existing is None:
                existing = LegalSource(**data, retrieved_at=datetime.now(timezone.utc), active=True)
                db.session.add(existing)
            else:
                for key, value in data.items():
                    setattr(existing, key, value)
                existing.retrieved_at = datetime.now(timezone.utc)
                existing.active = True
            db.session.commit()
            imported.append(data["source_key"])
        except Exception as exc:
            db.session.rollback()
            errors.append({"index": index, "error": str(exc)})
    return {"imported": imported, "count": len(imported), "errors": errors}


def import_file(path):
    path = Path(path)
    with path.open("r", encoding="utf-8") as handle:
        return import_sources(json.load(handle))


def get_source(source_key):
    record = db.session.scalar(select(LegalSource).where(
        LegalSource.source_key == source_key,
        LegalSource.active.is_(True),
    ))
    if not record:
        raise ValueError("Unknown legal source.")
    return record.as_dict()


def search_legal_sources(query, k=8):
    query = _text(query)
    if not query:
        raise ValueError("Enter a legal research query.")
    if not 1 <= int(k) <= 30:
        raise ValueError("k must be between 1 and 30.")
    records = db.session.scalars(select(LegalSource).where(LegalSource.active.is_(True)).limit(5000)).all()
    if not records:
        return {"query": query, "results": [], "notes": ["No approved legal corpus has been imported."]}
    documents = [retrieval.tokenize(" ".join((record.title, record.provision or "", record.text))) for record in records]
    scores = BM25Okapi(documents).get_scores(retrieval.tokenize(query))
    ranked = sorted(enumerate(scores), key=lambda pair: pair[1], reverse=True)[:int(k)]
    results = []
    query_terms = set(retrieval.tokenize(query))
    for index, score in ranked:
        if score <= 0:
            continue
        record = records[index]
        words = record.text.split()
        best_position = 0
        for position, word in enumerate(words):
            if set(retrieval.tokenize(word)) & query_terms:
                best_position = max(0, position - 35)
                break
        excerpt = " ".join(words[best_position:best_position + 120])
        result = record.as_dict(include_text=False)
        result.update({"score": round(float(score), 4), "excerpt": excerpt})
        results.append(result)
    return {"query": query, "results": results, "notes": []}


def corpus_status():
    count = len(db.session.scalars(select(LegalSource.id).where(LegalSource.active.is_(True))).all())
    return {"sources": count, "ready": count > 0}
