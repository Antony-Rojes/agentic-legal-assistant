import pytest

from backend import semantic_validator


@pytest.fixture(autouse=True)
def disable_semantic_model_for_unit_tests():
    previous = semantic_validator.config.SEMANTIC_VALIDATION_ENABLED
    semantic_validator.config.SEMANTIC_VALIDATION_ENABLED = False
    semantic_validator.reset_semantic_model()
    yield
    semantic_validator.config.SEMANTIC_VALIDATION_ENABLED = previous
    semantic_validator.reset_semantic_model()
