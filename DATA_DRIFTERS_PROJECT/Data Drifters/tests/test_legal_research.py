import pytest
from flask import Flask

from backend import legal_research
from backend.database import db


@pytest.fixture
def app_context():
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite:///:memory:", SQLALCHEMY_TRACK_MODIFICATIONS=False)
    db.init_app(app)
    with app.app_context():
        db.create_all()
        yield
        db.session.remove()
        db.drop_all()


def source(key="bns-test-section", text="A person shall not be released from lawful custody except by an order of the competent court."):
    return {
        "source_key": key,
        "title": "Test Criminal Procedure Code",
        "provision": "Section 999",
        "jurisdiction": "India",
        "text": text,
        "source_url": "https://example.com/official-law",
        "effective_from": "2024-01-01",
        "effective_to": None,
    }


def test_import_and_search_source(app_context):
    result = legal_research.import_sources([source()])
    assert result["count"] == 1
    found = legal_research.search_legal_sources("lawful custody court")
    assert found["results"][0]["source_key"] == "bns-test-section"
    assert found["results"][0]["source_url"].startswith("https://")
    assert found["results"][0]["checksum"]


def test_reimport_updates_same_source(app_context):
    legal_research.import_sources([source()])
    legal_research.import_sources([source(text="The competent court may issue a reasoned order after reviewing the complete legal record.")])
    assert legal_research.corpus_status()["sources"] == 1
    assert "reasoned order" in legal_research.get_source("bns-test-section")["text"]


def test_invalid_source_is_reported(app_context):
    result = legal_research.import_sources([source(source_url="http://insecure.example")])
    assert result["count"] == 0
    assert result["errors"]


def test_empty_corpus_and_empty_query(app_context):
    assert legal_research.search_legal_sources("bail")["results"] == []
    with pytest.raises(ValueError):
        legal_research.search_legal_sources("")
