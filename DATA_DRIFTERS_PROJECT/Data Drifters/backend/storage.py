"""Case-state persistence.

The legal pipeline still consumes the original document/chunk JSON schema. In database
mode each user-owned LegalCase row holds an independent state document and optimistic
version. Evaluation and offline scripts retain the original atomic file-store mode.
"""
import copy
import json
import os
import tempfile
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from uuid import uuid4

from flask import g, has_app_context, has_request_context
from sqlalchemy import update

from backend import config

_lock = threading.Lock()
_case_context = ContextVar("law_lens_case_context", default=None)


class ConcurrentCaseUpdate(RuntimeError):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def empty_store(case_id=None):
    return {
        "case_id": case_id or f"case_{uuid4().hex}",
        "updated_at": _now(),
        "doc_counter": 0,
        "documents": [],
        "outputs": {"missing_info": None, "contradictions": None, "drafts": {}, "timeline": None},
    }


def current_case_id():
    scoped = _case_context.get()
    if scoped:
        return scoped[0]
    if has_request_context() or has_app_context():
        return getattr(g, "case_id", None)
    return None


@contextmanager
def use_case(case_id, user_id=None):
    """Bind a worker/CLI operation to one owned case without a browser session."""
    token = _case_context.set((case_id, user_id))
    old_user = getattr(g, "worker_user_id", None) if has_app_context() else None
    if has_app_context():
        g.case_id = case_id
        g.worker_user_id = user_id
    try:
        yield
    finally:
        _case_context.reset(token)
        if has_app_context():
            g.case_id = None
            g.worker_user_id = old_user


def _database_mode():
    return config.STORAGE_BACKEND == "database" and bool(current_case_id())


def _read_database():
    from backend.database import db
    from backend.models import LegalCase

    record = db.session.get(LegalCase, current_case_id())
    if not record:
        raise ValueError("The active case no longer exists.")
    store = copy.deepcopy(record.state or empty_store(record.id))
    store["_version"] = record.version
    return store


def _write_database(store):
    from backend.database import db
    from backend.models import LegalCase

    case_id = current_case_id()
    record = db.session.get(LegalCase, case_id)
    if not record:
        raise ValueError("The active case no longer exists.")
    state = copy.deepcopy(store)
    version = int(state.pop("_version", record.version))
    state["updated_at"] = _now()
    result = db.session.execute(
        update(LegalCase)
        .where(LegalCase.id == case_id, LegalCase.version == version)
        .values(state=state, version=version + 1, updated_at=datetime.now(timezone.utc))
    )
    if result.rowcount != 1:
        db.session.rollback()
        raise ConcurrentCaseUpdate("This case changed in another request. Reload and try again.")
    db.session.commit()
    db.session.expire_all()
    store.clear()
    store.update(state)
    store["_version"] = version + 1


def _read_file():
    if not config.STORE_PATH.exists():
        store = empty_store()
        _write_file(store)
        return store
    with open(config.STORE_PATH, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _write_file(store):
    store["updated_at"] = _now()
    config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=config.CACHE_DIR, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(store, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_path, config.STORE_PATH)
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def _read():
    return _read_database() if _database_mode() else _read_file()


def _write(store):
    if _database_mode():
        _write_database(store)
    else:
        _write_file(store)


def load_store():
    with _lock:
        store = _read()
        store.pop("_version", None)
        return store


def reserve_doc_id():
    with _lock:
        store = _read()
        store["doc_counter"] = store.get("doc_counter", 0) + 1
        _write(store)
        return f"doc{store['doc_counter']}"


def find_by_hash(file_hash):
    store = load_store()
    return next((doc for doc in store["documents"] if doc.get("file_hash") == file_hash), None)


def add_document(doc):
    with _lock:
        store = _read()
        store["documents"].append(doc)
        store["outputs"] = {"missing_info": None, "contradictions": None, "drafts": {}, "timeline": None}
        _write(store)
        store.pop("_version", None)
        return store


def delete_document(doc_id):
    with _lock:
        store = _read()
        documents = store["documents"]
        removed = next((doc for doc in documents if doc["doc_id"] == doc_id), None)
        if not removed:
            raise ValueError("Unknown document.")
        store["documents"] = [doc for doc in documents if doc["doc_id"] != doc_id]
        store["outputs"] = {"missing_info": None, "contradictions": None, "drafts": {}, "timeline": None}
        live = {chunk["chunk_id"] for doc in store["documents"] for chunk in doc["chunks"]}
        if store.get("embeddings"):
            store["embeddings"]["vectors"] = {
                key: value for key, value in store["embeddings"].get("vectors", {}).items() if key in live
            }
        _write(store)
        return removed


def reset_store():
    """Reset the active store; the multi-case UI normally creates a new case instead."""
    with _lock:
        if _database_mode() or config.STORE_PATH.exists():
            old = _read()
            old.pop("_version", None)
            if old.get("documents"):
                config.ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
                archive_path = config.ARCHIVE_DIR / f"{old['case_id']}_{uuid4().hex[:8]}.json"
                with open(archive_path, "w", encoding="utf-8") as handle:
                    json.dump(old, handle, ensure_ascii=False, indent=2)
        store = empty_store(current_case_id())
        _write(store)
        store.pop("_version", None)
        return store


def save_outputs(expected_doc_ids, **outputs):
    with _lock:
        store = _read()
        if [doc["doc_id"] for doc in store["documents"]] != list(expected_doc_ids):
            return False
        store.setdefault("outputs", {}).update(outputs)
        _write(store)
        return True


def save_embeddings(model, dims, new_vectors):
    with _lock:
        store = _read()
        live = {chunk["chunk_id"] for doc in store["documents"] for chunk in doc["chunks"]}
        cache = store.get("embeddings") or {}
        if cache.get("model") != model or cache.get("dims") != dims:
            cache = {"model": model, "dims": dims, "vectors": {}}
        for chunk_id, vector in new_vectors.items():
            if chunk_id in live:
                cache.setdefault("vectors", {})[chunk_id] = [round(float(x), 5) for x in vector]
        store["embeddings"] = cache
        _write(store)


def save_draft(expected_doc_ids, draft_type, draft):
    with _lock:
        store = _read()
        if [doc["doc_id"] for doc in store["documents"]] != list(expected_doc_ids):
            return False
        store.setdefault("outputs", {}).setdefault("drafts", {})[draft_type] = draft
        _write(store)
        return True


def update_draft(expected_doc_ids, draft_type, updater):
    """Atomically apply an updater to one saved draft and return (saved, draft)."""
    with _lock:
        store = _read()
        if [doc["doc_id"] for doc in store["documents"]] != list(expected_doc_ids):
            return False, None
        drafts = store.setdefault("outputs", {}).setdefault("drafts", {})
        if draft_type not in drafts:
            raise ValueError("No saved draft of this type. Generate it first.")
        updater(drafts[draft_type])
        _write(store)
        return True, copy.deepcopy(drafts[draft_type])


def case_upload_dir():
    case_id = current_case_id()
    path = config.UPLOAD_DIR / case_id if case_id else config.UPLOAD_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path
