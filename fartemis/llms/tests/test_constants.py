"""Tests for the LLM provider and model-name constants.

These are plain value objects: no database, no network. The display-name
lookup is the interesting behavior; the model-name values are asserted
against known-good literals so a silent rename is caught.
"""

import pytest

from fartemis.llms.constants import LLMProvider
from fartemis.llms.constants import ModelName

PROVIDER_CODES = {
    LLMProvider.ANTHROPIC,
    LLMProvider.DEEPSEEK,
    LLMProvider.DEEPL,
    LLMProvider.OPENAI,
    LLMProvider.MISTRAL,
    LLMProvider.GOOGLE,
    LLMProvider.OLLAMA,
}


def test_provider_codes_have_expected_values():
    assert LLMProvider.ANTHROPIC == "anthropic"
    assert LLMProvider.DEEPSEEK == "deepseek"
    assert LLMProvider.DEEPL == "deepl"
    assert LLMProvider.OPENAI == "openai"
    assert LLMProvider.MISTRAL == "mistral"
    assert LLMProvider.GOOGLE == "google"
    assert LLMProvider.OLLAMA == "ollama"


def test_choices_cover_every_provider():
    codes = [code for code, _label in LLMProvider.CHOICES]
    assert set(codes) == PROVIDER_CODES
    assert len(codes) == len(PROVIDER_CODES)


def test_choices_labels_are_nonempty_strings():
    for code, label in LLMProvider.CHOICES:
        assert isinstance(code, str)
        assert isinstance(label, str)
        assert label.strip()


@pytest.mark.parametrize(("provider", "expected"), LLMProvider.CHOICES)
def test_get_display_name_returns_label_for_known_provider(provider, expected):
    assert LLMProvider.get_display_name(provider) == expected


def test_get_display_name_returns_input_for_unknown_provider():
    assert LLMProvider.get_display_name("mystery") == "mystery"


def test_model_name_values_are_known_literals():
    assert ModelName.CLAUDE_3_OPUS == "claude-3-opus-20240229"
    assert ModelName.CLAUDE_3_SONNET == "claude-3-7-sonnet-20250219"
    assert ModelName.CLAUDE_3_HAIKU == "claude-3-haiku-20240307"
    assert ModelName.GPT_4 == "gpt-4"
    assert ModelName.GPT_4_TURBO == "gpt-4-turbo-preview"
    assert ModelName.GPT_3_5_TURBO == "gpt-3.5-turbo"
    assert ModelName.MISTRAL_LARGE == "mistral-large-latest"
    assert ModelName.GEMINI_PRO == "gemini-pro"
    assert ModelName.LLAMA_3 == "llama3"


def test_all_model_name_attributes_are_nonempty_strings():
    for name, value in vars(ModelName).items():
        if name.startswith("_"):
            continue
        assert isinstance(value, str)
        assert value.strip()
