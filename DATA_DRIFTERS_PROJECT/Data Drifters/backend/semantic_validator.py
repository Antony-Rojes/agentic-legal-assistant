"""Optional local NLI review for claim-to-evidence semantic support.

Deterministic citation checks remain authoritative for source integrity. This module adds
an independent entailment signal and never raises model/dependency failures into drafting.
"""
import logging
import threading

from backend import config

logger = logging.getLogger(__name__)
_pipeline = None
_load_error = None
_lock = threading.Lock()


def reset_semantic_model():
    global _pipeline, _load_error
    with _lock:
        _pipeline = None
        _load_error = None


def _unavailable(reason):
    return {"status": "unavailable", "score": 0.0, "model": config.SEMANTIC_MODEL, "reason": reason}


def _get_pipeline():
    global _pipeline, _load_error
    if not config.SEMANTIC_VALIDATION_ENABLED:
        return None
    if _pipeline is not None:
        return _pipeline
    if _load_error is not None:
        return None
    with _lock:
        if _pipeline is not None or _load_error is not None:
            return _pipeline
        try:
            from transformers import pipeline
            _pipeline = pipeline("text-classification", model=config.SEMANTIC_MODEL, top_k=None)
            return _pipeline
        except Exception as exc:  # missing dependency, download failure, incompatible model
            _load_error = str(exc)
            logger.warning("Semantic validator unavailable: %s", _load_error)
            return None


def _scores(raw):
    """Normalize transformers output into lowercase label -> probability."""
    if isinstance(raw, dict):
        raw = [raw]
    if len(raw) == 1 and isinstance(raw[0], list):
        raw = raw[0]
    result = {}
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip().lower().replace("-", "_").replace(" ", "_")
        try:
            score = max(0.0, min(1.0, float(item.get("score"))))
        except (TypeError, ValueError):
            continue
        if label in ("entailment", "entails", "entailed", "yes"):
            key = "entailment"
        elif label in ("contradiction", "contradicts", "contradicted", "no"):
            key = "contradiction"
        elif label in ("neutral", "uncertain", "unknown"):
            key = "neutral"
        else:
            continue
        result[key] = max(result.get(key, 0.0), score)
    return result


def review_claim(text, cited_text):
    claim = " ".join(str(text or "").split())[:config.SEMANTIC_MAX_CLAIM_CHARS]
    premise = str(cited_text or "")[:config.SEMANTIC_MAX_PREMISE_CHARS]
    if not claim or not premise.strip():
        return _unavailable("A claim and cited source text are required.")
    if not config.SEMANTIC_VALIDATION_ENABLED:
        return _unavailable("Semantic validation is disabled; deterministic checks still apply.")
    classifier = _get_pipeline()
    if classifier is None:
        return _unavailable("The local semantic model is unavailable; deterministic checks still apply.")
    try:
        raw = classifier([(premise, claim)], truncation=True, max_length=512)
        scores = _scores(raw)
        entailment = scores.get("entailment", 0.0)
        contradiction = scores.get("contradiction", 0.0)
        if not scores:
            return _unavailable("The semantic model returned unrecognized labels.")
        if contradiction >= 0.55 and contradiction > entailment:
            return {
                "status": "contradicted", "score": contradiction, "model": config.SEMANTIC_MODEL,
                "reason": "The semantic model found a contradiction between the claim and cited evidence.",
            }
        if entailment >= config.SEMANTIC_MIN_ENTAILMENT:
            return {
                "status": "entailed", "score": entailment, "model": config.SEMANTIC_MODEL,
                "reason": "The cited evidence semantically supports the claim.",
            }
        uncertainty = max(scores.get("neutral", 0.0), 1.0 - entailment)
        return {
            "status": "uncertain", "score": max(0.0, min(1.0, uncertainty)), "model": config.SEMANTIC_MODEL,
            "reason": "Semantic support is uncertain; lawyer review is required.",
        }
    except Exception as exc:
        logger.warning("Semantic review failed: %s", exc)
        return _unavailable("Semantic review failed; deterministic checks still apply.")


def review_factual_sentence(sentence, chunks):
    if not isinstance(sentence, dict):
        return _unavailable("Malformed sentence.")
    by_id = {chunk.get("chunk_id"): chunk for chunk in chunks or [] if isinstance(chunk, dict)}
    cited = []
    for citation in sentence.get("citations") or []:
        if isinstance(citation, dict) and citation.get("chunk_id") in by_id:
            cited.append(by_id[citation["chunk_id"]].get("text") or "")
    if not cited:
        return _unavailable("No valid cited passage is available for semantic review.")
    return review_claim(sentence.get("text"), "\n".join(cited))
