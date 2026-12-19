from backend import semantic_validator


def setup_function():
    semantic_validator.reset_semantic_model()
    semantic_validator.config.SEMANTIC_VALIDATION_ENABLED = True
    semantic_validator.config.SEMANTIC_MIN_ENTAILMENT = 0.70


def teardown_function():
    semantic_validator.reset_semantic_model()


def test_empty_inputs_are_unavailable():
    assert semantic_validator.review_claim("", "source")["status"] == "unavailable"
    assert semantic_validator.review_claim("claim", "")["status"] == "unavailable"


def test_disabled_model_never_loads_dependencies():
    semantic_validator.config.SEMANTIC_VALIDATION_ENABLED = False
    result = semantic_validator.review_claim("claim", "source")
    assert result["status"] == "unavailable"
    assert "disabled" in result["reason"]


def test_label_score_normalization():
    raw = [[{"label": "CONTRADICTION", "score": 0.1},
            {"label": "ENTAILMENT", "score": 0.8},
            {"label": "NEUTRAL", "score": 0.1}]]
    assert semantic_validator._scores(raw) == {"contradiction": 0.1, "entailment": 0.8, "neutral": 0.1}


def test_entailment_and_contradiction(monkeypatch):
    responses = [
        [[{"label": "entailment", "score": 0.94}]],
        [[{"label": "contradiction", "score": 0.91}, {"label": "entailment", "score": 0.02}]],
    ]
    semantic_validator._pipeline = lambda pairs, **kwargs: responses.pop(0)
    assert semantic_validator.review_claim("The accused was arrested.", "The accused was arrested.")["status"] == "entailed"
    assert semantic_validator.review_claim("The accused was released.", "The accused was arrested.")["status"] == "contradicted"


def test_neutral_requires_human_review():
    semantic_validator._pipeline = lambda pairs, **kwargs: [[
        {"label": "neutral", "score": 0.75}, {"label": "entailment", "score": 0.15}
    ]]
    result = semantic_validator.review_claim("A legal conclusion.", "A related passage.")
    assert result["status"] == "uncertain"
    assert "lawyer review" in result["reason"]


def test_model_failure_is_safe(monkeypatch):
    def broken(pairs, **kwargs):
        raise RuntimeError("model failed")
    semantic_validator._pipeline = broken
    assert semantic_validator.review_claim("claim", "source")["status"] == "unavailable"


def test_sentence_uses_only_cited_chunks():
    chunks = [{"chunk_id": "c1", "text": "First source"}, {"chunk_id": "c2", "text": "Second source"}]
    semantic_validator._pipeline = lambda pairs, **kwargs: [[{"label": "entailment", "score": 0.9}]]
    result = semantic_validator.review_factual_sentence(
        {"text": "Claim", "citations": [{"chunk_id": "c2"}]}, chunks
    )
    assert result["status"] == "entailed"
    assert semantic_validator.review_factual_sentence({"text": "Claim", "citations": []}, chunks)["status"] == "unavailable"
