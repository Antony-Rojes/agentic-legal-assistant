"""Workflow 4 (RAG chat): multi-turn Q&A that combines several supports.

Supports, from most to least authoritative:
  1. Case record     - retrieved passages (+ neighbouring paragraphs), verified facts that match the
                       question, and the case analysis (missing information + contradictions).
  2. Model knowledge - general explanation of Indian law and procedure (legal_context).
  3. Web lookup      - optional Google Search grounding for current legal context (QA_WEB_SEARCH).

Only (1) may state facts about this case. Those sentences carry a chunk ID + exact quote and go through
the same Python validator as drafts, so the zero-fabrication rule is unchanged. (2) and (3) are returned
separately, labelled as general context, and any point that names a party of this case is dropped.

If Gemini is down, an extractive answer is built from matching verified facts and the best-matching
sentences of the top passages, quoted word for word (grounded by construction).
"""
import re

from backend import analyzer, config, drafter, gemini_client, legal_research, prompts, retrieval, storage, validator

MAX_CONTEXT_CHUNKS = 18
NEIGHBOUR_SEEDS = 4
SMALL_CASE_CHARS = 40_000   # below this, every passage is sent (ranked passages first)
MAX_POINTS = 6
INTENTS = ("case", "mixed", "legal", "general")

_GREETING = re.compile(
    r"^\s*(hi|hello|hey|hii+|thanks|thank you|ok(ay)?|good (morning|afternoon|evening)|"
    r"who are you|what can you do|help)\b", re.IGNORECASE)
_LEGAL_HINT = re.compile(
    r"\b(what (is|are) (a|an)\b|what does .{0,40} mean|meaning|define|definition|explain|"
    r"difference between|procedure|process|how (do|does|can|to)|eligib\w*|anticipatory|"
    r"default bail|interim bail|quash\w*|punish\w*|bailable|non-bailable|cognizable|"
    r"limitation|bnss|bns|bsa|crpc|cr\.p\.c|ipc|evidence act|supreme court|high court|judgment|"
    r"precedent|law on|legal position|rights? of)\b", re.IGNORECASE)
_CASE_HINT = re.compile(
    r"\b(this case|the case|accused|complainant|applicant|petitioner|deponent|fir|document|record|"
    r"uploaded|witness|arrest\w*|custody|date of|who|when|where|which section|missing|contradict\w*)\b",
    re.IGNORECASE)
_FOLLOW_UP = re.compile(r"\b(he|she|his|her|him|they|them|their|it|that|this|those|these|same)\b",
                        re.IGNORECASE)
_PARTY_KEYS = re.compile(r"name|complainant|informant|accused|witness|deponent|petitioner|applicant|"
                         r"respondent|judge|advocate|sender|recipient|addressee|noticee", re.IGNORECASE)


# ---------- small helpers ----------

def _history_text(history):
    lines = []
    for turn in (history or [])[-4:]:
        if not isinstance(turn, dict):
            continue
        lines.append(f"Q: {str(turn.get('question', ''))[:300]}")
        lines.append(f"A: {str(turn.get('answer', ''))[:600]}")
    return "\n".join(lines) or "(none)"


def _plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def _heuristic_intent(question):
    if _GREETING.search(question) and len(question.split()) <= 6:
        return "general"
    legal, case = bool(_LEGAL_HINT.search(question)), bool(_CASE_HINT.search(question))
    if legal and case:
        return "mixed"
    if legal:
        return "legal"
    return "case"


def _search_queries(question, history):
    """The question itself, plus a follow-up form that carries the previous question's subject."""
    queries = [question]
    last = history[-1] if history and isinstance(history[-1], dict) else None
    if last:
        previous = str(last.get("question", "")).strip()
        short = len(question.split()) <= 12
        if previous and (short or _FOLLOW_UP.search(question)):
            queries.append(f"{previous} {question}")
    return queries


def _documents_block(documents):
    return "\n".join(
        f"- {d['doc_id']}: {d['filename']} ({d.get('document_type') or 'other'}, "
        f"{d['page_count']} page(s), {len(d['facts'])} verified facts)" for d in documents) or "(none)"


def _fact_label(key):
    return re.sub(r"\s+", " ", re.sub(r"[_\d]+", " ", key)).strip().lower()


def _matching_facts(documents, question, limit=8):
    """Verified facts whose key or value shares words with the question (no API call)."""
    q = set(retrieval.tokenize(question))
    if not q:
        return []
    scored = []
    for d in documents:
        for key, f in d["facts"].items():
            key_words = set(retrieval.tokenize(_fact_label(key)))
            value_words = set(retrieval.tokenize(str(f["value"])))
            score = 2 * len(q & key_words) + len(q & value_words)
            if score:
                scored.append((score, d["doc_id"], key, f))
    scored.sort(key=lambda t: t[0], reverse=True)
    if scored:  # keep only facts close to the best match, so weak one-word overlaps drop out
        floor = max(2, scored[0][0] // 2)
        scored = [t for t in scored if t[0] >= floor]
    return [{"doc_id": doc_id, "key": key, **f} for _, doc_id, key, f in scored[:limit]]


def _assemble_context(ranked, documents):
    """Ranked passages, then their neighbouring paragraphs; for a small case, every other passage too."""
    position = {}
    for d in documents:
        for i, c in enumerate(d["chunks"]):
            position[c["chunk_id"]] = (d, i)

    neighbours = {}
    for c in ranked[:NEIGHBOUR_SEEDS]:
        if c["chunk_id"] in position:
            d, i = position[c["chunk_id"]]
            for j in (i - 1, i + 1):
                if 0 <= j < len(d["chunks"]):
                    neighbours.setdefault(d["chunks"][j]["chunk_id"], d["chunks"][j])

    everything = [c for d in documents for c in d["chunks"]]
    small = sum(len(c["text"]) for c in everything) <= SMALL_CASE_CHARS
    pool = list(ranked) + list(neighbours.values()) + (everything if small else [])
    limit = len(everything) if small else MAX_CONTEXT_CHUNKS
    out, seen = [], set()
    for c in pool:
        if c["chunk_id"] not in seen and len(out) < limit:
            seen.add(c["chunk_id"])
            out.append(c)
    return out


def _case_analysis(store):
    """Saved analysis if it is current, otherwise a quick rule-only version (pure Python, no Gemini)."""
    documents = store["documents"]
    out = store.get("outputs") or {}
    doc_ids = [d["doc_id"] for d in documents]
    contradictions = out.get("contradictions")
    if not contradictions or contradictions.get("doc_ids") != doc_ids:
        contradictions = {"items": analyzer._rule_contradictions(documents)}
    missing = out.get("missing_info")
    if not missing or missing.get("doc_ids") != doc_ids:
        missing = analyzer.missing_info_report(documents, analyzer.DEFAULT_DRAFT_TYPE, contradictions)
    return missing, contradictions


def _analysis_block(missing, contradictions):
    lines = [f"Readiness for {missing['label']}: {missing['readiness']['required_found']} of "
             f"{missing['readiness']['required_total']} required items found."]
    for f in missing["fields"]:
        if f["status"] == "found":
            src = f["sources"][0]
            lines.append(f"- {f['label']}: found ({f['confidence']} confidence) = {src['value']} | "
                         f"{src['chunk_id']} | \"{src['quote']}\"")
        else:
            lines.append(f"- {f['label']} ({f['importance']}): {f['status']}, {f['reason']}")
    items = contradictions.get("items") or []
    lines.append(f"Contradictions found: {len(items)}")
    for it in items[:10]:
        sides = " vs ".join(f"{s['chunk_id']} \"{s['quote']}\"" for s in it["sides"])
        lines.append(f"- {it['topic']} ({it['severity']}): {sides}")
    return "\n".join(lines)


def _analysis_chunk_ids(missing, contradictions):
    ids = [s["chunk_id"] for f in missing["fields"] if f["status"] == "found" for s in f["sources"][:1]]
    ids += [s["chunk_id"] for it in (contradictions.get("items") or [])[:10] for s in it["sides"]]
    return ids


def _party_words(documents):
    """Words from party names (accused, complainant ...) that must not appear in general context."""
    words = set()
    for d in documents:
        for key, f in d["facts"].items():
            if not _PARTY_KEYS.search(key):
                continue
            for w in re.findall(r"[A-Za-z]{3,}", str(f["value"])):
                low = w.lower()
                if w[0].isupper() and low not in validator.COMMON:
                    words.add(low)
    return words


def _mentions_party(text, party_words):
    return any(w.lower() in party_words for w in re.findall(r"[A-Za-z]{3,}", text or ""))


def _strip_markdown(text):
    return re.sub(r"\*\*|__|`|^#+\s*", "", str(text or ""), flags=re.MULTILINE).strip()


def _clean_points(points, party_words):
    out = []
    for p in points if isinstance(points, list) else []:
        text = re.sub(r"^(\s*([-*\u2022]|\d+[.)])\s*)+", "", _strip_markdown(p))
        if len(text) < 12 or _mentions_party(text, party_words):
            continue
        out.append(text[:500])
        if len(out) >= MAX_POINTS:
            break
    return out


def _clean_reply(text, party_words):
    text = _strip_markdown(text)
    return "" if not text or _mentions_party(text, party_words) else text[:600]


def _web_context(query, party_words, notes):
    if not config.QA_WEB_SEARCH or not query.strip():
        return None
    try:
        text, sources = gemini_client.generate_grounded_text(prompts.QA_WEB_PROMPT.format(query=query[:300]))
    except Exception as e:
        notes.append(f"Web lookup skipped: {str(e)[:160]}")
        return None
    text = _strip_markdown(text)
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if s and not _mentions_party(s, party_words)]
    summary = " ".join(sentences)[:900]
    if not summary:
        return None
    return {"query": query[:300], "summary": summary, "sources": sources}


# ---------- extractive backup (no Gemini) ----------

_ABBREV_END = re.compile(r"(\b(No|Nos|Mr|Mrs|Ms|Dr|Smt|Sri|Shri|vs|Ld|Hon|St|Rs|R/o|S/o|D/o|W/o)|\b[A-Z])\.$")


def _sentences(text):
    """Splits a passage into sentences without breaking after 'No.', 'Smt.', initials and similar."""
    parts, buf = [], ""
    for piece in re.split(r"(?<=[.;!?])\s+", text):
        buf = f"{buf} {piece}".strip() if buf else piece.strip()
        if not _ABBREV_END.search(buf):
            parts.append(buf)
            buf = ""
    if buf:
        parts.append(buf)
    return [p for p in parts if p]


def _best_sentence(chunk_text, q_tokens):
    parts = _sentences(chunk_text)
    best, best_score = None, 0
    for p in parts:
        if len(p) < 15:
            continue
        score = len(q_tokens & set(retrieval.tokenize(p)))
        if score > best_score:
            best, best_score = p, score
    if not best:
        return None
    if len(best) > 200:  # still a verbatim slice of the chunk, cut at a word boundary
        best = best[:200].rsplit(" ", 1)[0]
    return best


def _extractive(question, selected, facts):
    sentences = []
    for f in facts[:4]:
        value = str(f["value"]).strip().rstrip(".")
        if value.upper() == "BLANK":
            text = f"As recorded, the {_fact_label(f['key'])} is left blank in the document."
        else:
            text = f"As recorded, {_fact_label(f['key'])}: {value}."
        sentences.append({"text": text, "type": "fact",
                          "citations": [{"chunk_id": f["chunk_id"], "quote": f["quote"]}]})
    q_tokens = set(retrieval.tokenize(question))
    for c in selected[:3]:
        quote = _best_sentence(c["text"], q_tokens)
        if quote:
            sentences.append({"text": f"The record states: \"{quote}\"", "type": "fact",
                              "citations": [{"chunk_id": c["chunk_id"], "quote": quote}]})
    if not sentences:
        sentences.append({"text": "[information needed: the documents do not contain a matching passage]",
                          "type": "missing", "citations": []})
    return sentences


# ---------- main ----------

def _retrieve(question, history, by_id, mode, k, notes):
    try:
        found = retrieval.retrieve_many(_search_queries(question, history), k_each=k, mode=mode, k_total=k)
        notes += found["notes"]
    except Exception as e:
        notes.append(f"Retrieval failed, keyword search used: {str(e)[:160]}")
        found = retrieval.retrieve(question, k=k, mode="bm25")
    return [by_id[r["chunk_id"]] for r in found["results"] if r["chunk_id"] in by_id], found["mode_used"]


def answer(question, history=None, mode=retrieval.DEFAULT_MODE, use_retrieval=True, k=8):
    question = (question or "").strip()
    if not question:
        raise ValueError("Question is empty.")
    store = storage.load_store()
    documents = store["documents"]
    if not documents:
        raise ValueError("Upload at least one document first.")
    history = [h for h in (history or []) if isinstance(h, dict)]
    chunks = drafter.all_chunks(documents)
    by_id = {c["chunk_id"]: c for c in chunks}
    guessed_intent = _heuristic_intent(question)
    notes = []

    # Support 1: case record = ranked passages + passages behind matching facts and the case analysis,
    # expanded with neighbouring paragraphs (or the whole record when the case is small).
    matched_facts = _matching_facts(documents, question)
    missing, contradictions = _case_analysis(store)
    if guessed_intent == "general":
        selected, info = [], {"mode_used": "not needed (conversation)", "chunk_ids": []}
    elif use_retrieval:
        ranked, mode_used = _retrieve(question, history, by_id, mode, k, notes)
        support_ids = [f["chunk_id"] for f in matched_facts] + _analysis_chunk_ids(missing, contradictions)
        ranked += [by_id[cid] for cid in dict.fromkeys(support_ids) if cid in by_id][:8]
        selected = _assemble_context(ranked, documents)
        info = {"mode_used": mode_used, "chunk_ids": [c["chunk_id"] for c in selected]}
    else:
        selected = chunks
        info = {"mode_used": "all chunks (no retrieval)", "chunk_ids": [c["chunk_id"] for c in chunks]}
    party_words = _party_words(documents)

    # Supports 1 + 2 in one Gemini call: grounded case answer and general legal context.
    source = "gemini"
    intent, legal_points, reply, follow_ups = guessed_intent, [], "", []
    needs_web, web_query = False, ""
    try:
        raw = gemini_client.generate_json(prompts.QA_PROMPT.format(
            history=_history_text(history), documents=_documents_block(documents),
            analysis=_analysis_block(missing, contradictions),
            facts=drafter.facts_block(documents, 20_000),
            passages=drafter.passages_block(selected), question=question))
        if not isinstance(raw, dict):
            raise RuntimeError("Gemini returned an unexpected answer format.")
        intent = str(raw.get("intent") or guessed_intent).lower()
        intent = intent if intent in INTENTS else guessed_intent
        raw_sentences = raw.get("case_answer") or raw.get("sentences") or []
        if not isinstance(raw_sentences, list):
            raw_sentences = []
        legal_points = _clean_points(raw.get("legal_context"), party_words)
        reply = _clean_reply(raw.get("reply"), party_words) if intent == "general" else ""
        follow_ups = [str(f).strip()[:160] for f in (raw.get("follow_ups") or []) if str(f).strip()][:3]
        needs_web = bool(raw.get("needs_web"))
        web_query = str(raw.get("web_query") or "").strip()
        if not raw_sentences and not legal_points and not reply:
            raise RuntimeError("Gemini returned an empty answer.")
    except Exception as e:
        notes.append(f"Gemini answer failed, extractive answer used: {str(e)[:200]}")
        source = "extractive_backup"
        raw_sentences = [] if intent == "general" else _extractive(question, selected, matched_facts)
        if intent == "legal" and all(r["type"] == "missing" for r in raw_sentences):
            raw_sentences = []  # a general legal question: no case passage to quote is not a gap
        if intent == "legal":
            needs_web, web_query = True, question

    # Support 3: web lookup for current legal context, only when it adds something.
    web = None
    if intent in ("legal", "mixed") and (needs_web or (intent == "legal" and not legal_points)):
        web = _web_context(web_query or question, party_words, notes)

    # Approved corpus authorities remain separate from model-generated context and case evidence.
    authorities = []
    if intent in ("legal", "mixed"):
        try:
            authorities = legal_research.search_legal_sources(question, k=4)["results"]
        except Exception:
            notes.append("Approved legal-source search is unavailable.")

    sentences, removed, stats = validator.validate_sentences(raw_sentences, chunks)
    if any(s["status"] in ("verified", "repaired") for s in sentences):
        # Keep the answer readable: unverifiable claims are listed in `removed`, not shown as placeholders.
        sentences = [s for s in sentences if s["status"] != "replaced"]
    if not sentences and intent in ("case", "mixed"):
        sentences = [{"text": "[information needed: the documents do not support an answer]",
                      "type": "missing", "citations": [], "status": "missing", "issues": []}]
    if intent == "legal" and not legal_points and not web and not sentences:
        notes.append("General legal context is unavailable right now (Gemini could not be reached).")
    if intent == "general" and not reply and not sentences:
        reply = ("I answer questions about the uploaded case documents with verified citations, "
                 "and add general legal context where it helps.")

    supports = []
    if info["chunk_ids"]:
        supports.append({"id": "passages", "label": "Case passages", "detail": _plural(len(info["chunk_ids"]), "passage") + " read"})
    if matched_facts and intent != "general":
        supports.append({"id": "facts", "label": "Verified facts", "detail": _plural(len(matched_facts), "fact") + " matched"})
    if intent in ("case", "mixed") and source == "gemini":
        supports.append({"id": "analysis", "label": "Case analysis", "detail": "gaps and contradictions"})
    if legal_points:
        supports.append({"id": "knowledge", "label": "Legal knowledge", "detail": "general context"})
    if web:
        supports.append({"id": "web", "label": "Web search", "detail": _plural(len(web["sources"]), "source")})
    if authorities:
        supports.append({"id": "authorities", "label": "Approved legal corpus", "detail": _plural(len(authorities), "authority")})

    return {"question": question, "intent": intent, "sentences": sentences, "reply": reply,
            "legal_context": {"points": legal_points, "web": web, "authorities": authorities},
            "follow_ups": follow_ups, "supports": supports,
            "removed": removed, "validation": stats, "retrieval": info, "source": source,
            "notes": notes, "raw_sentences": raw_sentences}
