import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_bool(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() not in ("0", "false", "no", "off", "")


def env_float(name, default):
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
GEMINI_FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "")
GEMINI_EMBED_MODEL = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")
EMBED_DIMS = int(os.getenv("EMBED_DIMS", "256"))
QA_WEB_SEARCH = env_bool("QA_WEB_SEARCH", True)

SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-before-deployment")
REDIS_URL = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "database").strip().lower()
SYNC_JOBS = env_bool("SYNC_JOBS", True)

UPLOAD_DIR = BASE_DIR / "data" / "uploads"
CACHE_DIR = BASE_DIR / "data" / "cache"
ARCHIVE_DIR = BASE_DIR / "data" / "archive"
STORE_PATH = CACHE_DIR / "store.json"
FRONTEND_DIR = BASE_DIR / "frontend"
LEGAL_CORPUS_DIR = BASE_DIR / "legal_corpus"
DATABASE_URL = os.getenv("DATABASE_URL") or "sqlite:///" + (CACHE_DIR / "lawlens.db").as_posix()

MAX_UPLOAD_MB = 25
OCR_MIN_CHARS = 40

SEMANTIC_VALIDATION_ENABLED = env_bool("SEMANTIC_VALIDATION_ENABLED", True)
SEMANTIC_MODEL = os.getenv("SEMANTIC_MODEL", "cross-encoder/nli-deberta-v3-small")
SEMANTIC_MIN_ENTAILMENT = env_float("SEMANTIC_MIN_ENTAILMENT", 0.70)
SEMANTIC_MAX_PREMISE_CHARS = int(os.getenv("SEMANTIC_MAX_PREMISE_CHARS", "6000"))
SEMANTIC_MAX_CLAIM_CHARS = int(os.getenv("SEMANTIC_MAX_CLAIM_CHARS", "1500"))
TIMELINE_AI = env_bool("TIMELINE_AI", True)

for folder in (UPLOAD_DIR, CACHE_DIR, ARCHIVE_DIR, LEGAL_CORPUS_DIR):
    folder.mkdir(parents=True, exist_ok=True)
