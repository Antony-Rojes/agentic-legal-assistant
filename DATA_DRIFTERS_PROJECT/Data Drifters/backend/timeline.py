"""Source-linked case timelines with a deterministic dated-passage fallback."""
import re
from datetime import date, datetime, timezone

from backend import config, gemini_client, semantic_validator, storage, validator

MONTHS = {name: index for index, name in enumerate(
    "January February March April May June July August September October November December".split(), 1
)}
MONTHS.update({name[:3].lower(): index for name, index in list(MONTHS.items()) if index >= 1})
MONTH_PATTERN = "|".join(sorted(MONTHS, key=len, reverse=True))
AI_INPUT_LIMIT = 80_000


def _valid_date(year, month, day):
    try:
        if year < 100:
            year = 2000 + year if year <= 69 else 1900 + year
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def find_dates(text):
    """Return (ISO date, matched text), interpreting numeric dates as day-first."""
    found = []
    patterns = [
        (r"\b(?P<y>\d{4})-(?P<m>\d{1,2})-(?P<d>\d{1,2})\b", ("y", "m", "d")),
        (r"\b(?P<d>\d{1,2})[/.](?P<m>\d{1,2})[/.](?P<y>\d{2,4})\b", ("d", "m", "y")),
        (r"\b(?P<d>\d{1,2})(?:st|nd|rd|th)?\s+(?P<month>" + MONTH_PATTERN + r")\s*,?\s*(?P<y>\d{4})\b", ("d", "month", "y")),
        (r"\b(?P<month>" + MONTH_PATTERN + r")\s+(?P<d>\d{1,2})(?:st|nd|rd|th)?\s*,?\s*(?P<y>\d{4})\b", ("month", "d", "y")),
    ]
    for pattern, order in patterns:
        for match in re.finditer(pattern, text or "", flags=re.IGNORECASE):
            values = match.groupdict()
            month = MONTHS.get(values["month"].lower()) if "month" in order else int(values["m"])
            iso = _valid_date(int(values["y"]), month, int(values["d"]))
            if iso:
                found.append((iso, match.group(0), match.start(), match.end()))
    unique, seen = [], set()
    for item in sorted(found, key=lambda value: value[2]):
        if item[0] not in seen:
            seen.add(item[0])
            unique.append(item)
    return unique


def _event_type(text):
    low = text.lower()
    for event_type, words in (
        ("arrest", ("arrest", "apprehend")), ("fir", ("f.i.r", "fir ", "first information")),
        ("remand", ("remand", "custody")), ("hearing", ("hearing", "adjourn", "next date")),
        ("court_order", ("order", "bail granted", "bail rejected", "judgment")),
        ("recovery", ("recovered", "recovery", "seized", "seizure")),
        ("incident", ("occurrence", "incident", "offence", "assault", "theft")),
        ("notice", ("legal notice", "notice dated")),
    ):
        if any(word in low for word in words):
            return event_type
    return "other"


def _date_context(text, start, end, limit=360):
    left = max(0, start - 160)
    right = min(len(text), end + 180)
    snippet = " ".join(text[left:right].split())
    if len(snippet) > limit:
        snippet = snippet[:limit].rsplit(" ", 1)[0]
    return snippet or " ".join(text.split())[:limit]


def _actors_for_chunk(documents, chunk_id):
    actors = []
    for document in documents:
        for key, fact in (document.get("facts") or {}).items():
            if fact.get("chunk_id") == chunk_id and "name" in key:
                value = str(fact.get("value") or "").strip()
                if value and value != "BLANK" and value not in actors:
                    actors.append(value[:120])
    return actors[:8]


def rule_events(documents):
    events = []
    for document in documents:
        for chunk in document.get("chunks") or []:
            text = str(chunk.get("text") or "")
            for iso, display, start, end in find_dates(text):
                quote = _date_context(text, start, end)
                events.append({
                    "date": iso,
                    "display_date": display,
                    "event_type": _event_type(text),
                    "title": f"{display}: {_event_type(text).replace('_', ' ')}",
                    "description": quote,
                    "actors": _actors_for_chunk(documents, chunk["chunk_id"]),
                    "citations": [{"chunk_id": chunk["chunk_id"], "quote": quote}],
                    "source": "rule",
                    "needs_review": False,
                })
    return events


def _ai_prompt(chunks):
    passages = []
    size = 0
    for chunk in chunks:
        line = f"[{chunk['chunk_id']}] {chunk['text']}"
        if size + len(line) > AI_INPUT_LIMIT:
            break
        passages.append(line)
        size += len(line)
    return """Extract a neutral chronology of an Indian legal case from the supplied passages.
Use only explicit evidence. Do not infer dates, people, events, or legal conclusions.
Return JSON only: {"events":[{"date":"YYYY-MM-DD or null","display_date":"date as written or empty",
"event_type":"incident|fir|arrest|remand|hearing|court_order|recovery|notice|other",
"title":"short neutral title","description":"one or two factual sentences","actors":["explicit names"],
"citations":[{"chunk_id":"...","quote":"exact 8-300 character quote from that chunk"}]}]}.
Every event requires at least one real citation. Preserve conflicting dates as separate events.
PASSAGES:
""" + "\n".join(passages)


def _ai_date(value, display_date):
    for candidate in (str(value or ""), str(display_date or "")):
        dates = find_dates(candidate)
        if dates:
            return dates[0][0]
    return None


def ai_events(chunks, documents):
    raw = gemini_client.generate_json(_ai_prompt(chunks))
    proposed = raw.get("events") if isinstance(raw, dict) else None
    if not isinstance(proposed, list):
        raise ValueError("Timeline response did not contain an events list.")
    by_id = {chunk["chunk_id"]: chunk for chunk in chunks}
    events = []
    for item in proposed[:200]:
        if not isinstance(item, dict):
            continue
        citations, cited_text = [], []
        for citation in item.get("citations") or []:
            if not isinstance(citation, dict):
                continue
            verified, _note = validator.check_citation(citation, by_id, chunks)
            if verified and verified not in citations:
                citations.append(verified)
                cited_text.append(by_id[verified["chunk_id"]]["text"])
        description = " ".join(str(item.get("description") or "").split())[:700]
        if not citations or not description:
            continue
        evidence = " ".join(cited_text)
        if validator.unsupported_tokens(description, evidence) or validator.has_negation(description) != validator.has_negation(evidence):
            continue
        semantic = semantic_validator.review_claim(description, evidence)
        if semantic["status"] == "contradicted":
            continue
        actors = [str(actor)[:120] for actor in (item.get("actors") or []) if str(actor).strip()][:8]
        events.append({
            "date": _ai_date(item.get("date"), item.get("display_date")),
            "display_date": str(item.get("display_date") or item.get("date") or "Date not stated")[:80],
            "event_type": str(item.get("event_type") or "other")[:40],
            "title": " ".join(str(item.get("title") or "Case event").split())[:160],
            "description": description,
            "actors": actors,
            "citations": citations,
            "source": "gemini",
            "needs_review": semantic["status"] != "entailed",
            "semantic": semantic,
        })
    return events


def _deduplicate(events):
    result, seen = [], set()
    for event in events:
        key = (event.get("date"), tuple(sorted(c["chunk_id"] for c in event.get("citations") or [])))
        if key in seen:
            continue
        seen.add(key)
        result.append(event)
    return sorted(result, key=lambda event: (event.get("date") is None, event.get("date") or "", event.get("title") or ""))


def build_timeline(documents=None, use_ai=True, save=True):
    documents = storage.load_store()["documents"] if documents is None else documents
    doc_ids = [document["doc_id"] for document in documents]
    chunks = [chunk for document in documents for chunk in document.get("chunks") or []]
    notes, generated = [], []
    if not chunks:
        generated = []
    else:
        if use_ai and config.TIMELINE_AI:
            try:
                generated = ai_events(chunks, documents)
                if not generated:
                    notes.append("No AI timeline events passed verification; dated passages were used instead.")
            except Exception:
                notes.append("AI timeline generation was unavailable; dated passages were used instead.")
        fallback = rule_events(documents)
        known_keys = {(event.get("date"), tuple(sorted(c["chunk_id"] for c in event["citations"]))) for event in generated}
        additions = [event for event in fallback if (event.get("date"), tuple(sorted(c["chunk_id"] for c in event["citations"]))) not in known_keys]
        source = "rules" if not generated else ("mixed" if additions else "gemini")
        generated = _deduplicate(generated + additions)
    if not chunks:
        source = "rules"
    for index, event in enumerate(generated, 1):
        event["id"] = f"event_{index}"
    result = {
        "events": generated,
        "count": len(generated),
        "source": source,
        "notes": notes,
        "doc_ids": doc_ids,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if save:
        result["saved"] = storage.save_outputs(doc_ids, timeline=result) if documents else False
    return result
