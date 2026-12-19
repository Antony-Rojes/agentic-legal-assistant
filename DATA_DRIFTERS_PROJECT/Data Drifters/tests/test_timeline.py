from backend import timeline


def document(text="The accused was arrested on 12.03.2024 at 6:30 PM."):
    return {
        "doc_id": "doc1", "facts": {},
        "chunks": [{"chunk_id": "doc1-p1-para1", "text": text, "page": 1, "paragraph": 1}],
    }


def test_date_formats_are_day_first_and_validated():
    text = "FIR on 01/02/2024; arrest on 12th March 2024; order on 2024-03-20; invalid 31.02.2024."
    dates = timeline.find_dates(text)
    assert [item[0] for item in dates] == ["2024-02-01", "2024-03-12", "2024-03-20"]


def test_rule_fallback_builds_sorted_cited_events():
    docs = [document("Order passed on 2024-04-01."), document("FIR registered on 10.03.2024.")]
    result = timeline.build_timeline(docs, use_ai=False, save=False)
    assert result["source"] == "rules"
    assert result["count"] == 2
    assert result["events"][0]["date"] == "2024-03-10"
    assert result["events"][0]["citations"][0]["chunk_id"] == "doc1-p1-para1"


def test_unknown_dates_sort_last():
    events = timeline._deduplicate([
        {"date": None, "title": "Unknown", "citations": []},
        {"date": "2024-01-01", "title": "Known", "citations": []},
    ])
    assert events[-1]["date"] is None


def test_invalid_ai_citation_is_rejected(monkeypatch):
    monkeypatch.setattr(timeline.gemini_client, "generate_json", lambda prompt: {"events": [{
        "date": "2024-03-12", "title": "Arrest", "description": "The accused was arrested on 12 March 2024.",
        "actors": [], "citations": [{"chunk_id": "missing", "quote": "not present anywhere"}],
    }]})
    result = timeline.build_timeline([document()], use_ai=True, save=False)
    assert result["source"] == "rules"
    assert result["count"] == 1


def test_ai_failure_uses_fallback(monkeypatch):
    def fail(prompt):
        raise RuntimeError("offline")
    monkeypatch.setattr(timeline.gemini_client, "generate_json", fail)
    result = timeline.build_timeline([document()], use_ai=True, save=False)
    assert result["source"] == "rules"
    assert result["notes"]


def test_empty_documents():
    result = timeline.build_timeline([], use_ai=False, save=False)
    assert result["events"] == []
    assert result["count"] == 0
