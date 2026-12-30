"""Settings rules that aren't just a default value."""

import pytest

from app.config import Settings


@pytest.mark.parametrize("blank", ["", "  ", None])
def test_blank_llm_key_means_missing(blank: str | None) -> None:
    """Docker Compose passes an empty string when LLM_API_KEY isn't set."""
    assert Settings(llm_api_key=blank).llm_api_key is None


def test_llm_key_is_trimmed() -> None:
    """A stray space or newline from copying the key would make an invalid HTTP header."""
    assert Settings(llm_api_key=" secret\n").llm_api_key == "secret"


def test_llm_model_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """The model can be changed without touching the code."""
    monkeypatch.setenv("LLM_MODEL", "some-other-model")
    assert Settings().llm_model == "some-other-model"
