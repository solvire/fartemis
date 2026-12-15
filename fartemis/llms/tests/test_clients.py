"""Functional tests for the LLM clients, the factory and the
``test_llm_client`` management command.

External HTTP transports (the Anthropic SDK, DeepL, and the Deepseek
LangChain wrapper) are mocked with ``unittest.mock``. Nothing here touches
the network. The factory/command tests exercise the real request-building
and response-parsing code paths against those mocks.
"""

from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.core.management import call_command
from langchain_core.messages import AIMessage
from langchain_core.messages import HumanMessage
from langchain_core.messages import SystemMessage

from fartemis.llms.clients import AnthropicClient
from fartemis.llms.clients import BaseLLMClient
from fartemis.llms.clients import DeepLClient
from fartemis.llms.clients import DeepseekClient
from fartemis.llms.clients import LLMClientFactory
from fartemis.llms.constants import LLMProvider
from fartemis.llms.management.commands.test_llm_client import Command

ANTHROPIC_PATCH = "fartemis.llms.clients.anthropic.Anthropic"
DEEPL_PATCH = "fartemis.llms.clients.deepl.Translator"
DEEPSEEK_PATCH = "langchain_deepseek.ChatDeepSeek"
FACTORY_PATCH = "fartemis.llms.management.commands.test_llm_client.LLMClientFactory.create"


class StubClient(BaseLLMClient):
    """Minimal concrete subclass so the shared base behavior is testable."""

    def complete(self, prompt, **kwargs):
        return {"text": prompt}

    def chat(self, messages, **kwargs):
        return {"text": ""}

    def embeddings(self, text, **kwargs):
        return {"embeddings": []}

    def function_call(self, messages, functions, **kwargs):
        return {"tool_calls": []}


def _anthropic_text_response(text, model):
    block = SimpleNamespace(type="text", text=text)
    return SimpleNamespace(content=[block], model=model)


def _anthropic_tool_response(name, parameters, model):
    block = SimpleNamespace(
        type="tool_use",
        tool_use=SimpleNamespace(name=name, parameters=parameters),
    )
    return SimpleNamespace(content=[block], model=model)


# ---------------------------------------------------------------------------
# BaseLLMClient
# ---------------------------------------------------------------------------


def test_base_client_stores_model_and_returns_it():
    client = StubClient(model="some-model")
    assert client.get_model() == "some-model"


def test_render_prompt_fills_placeholders():
    client = StubClient()
    assert client.render_prompt("Hi {name}, meet {other}", name="Ada", other="Alan") == (
        "Hi Ada, meet Alan"
    )


def test_render_prompt_missing_variable_raises_value_error():
    client = StubClient()
    with pytest.raises(ValueError, match="Missing variable in prompt template"):
        client.render_prompt("Hi {name}")


def test_base_client_is_abstract():
    with pytest.raises(TypeError):
        BaseLLMClient()


# ---------------------------------------------------------------------------
# AnthropicClient
# ---------------------------------------------------------------------------


@patch(ANTHROPIC_PATCH)
def test_anthropic_client_uses_explicit_api_key_and_provider(mock_anthropic):
    client = AnthropicClient(api_key="key-123", model="claude-test")
    mock_anthropic.assert_called_once_with(api_key="key-123")
    assert client.provider == LLMProvider.ANTHROPIC
    assert client.get_model() == "claude-test"


@patch(ANTHROPIC_PATCH)
def test_anthropic_client_reads_api_key_from_settings(mock_anthropic, settings):
    settings.ANTHROPIC_API_KEY = "from-settings"
    AnthropicClient(model="claude-test")
    mock_anthropic.assert_called_once_with(api_key="from-settings")


@patch(ANTHROPIC_PATCH)
def test_anthropic_complete_builds_user_message_and_parses_text(mock_anthropic):
    mock_anthropic.return_value.messages.create.return_value = (
        _anthropic_text_response("hi there", "claude-x")
    )
    client = AnthropicClient(api_key="k", model="claude-x")

    result = client.complete("Say hi")

    assert result["text"] == "hi there"
    assert result["model"] == "claude-x"
    kwargs = mock_anthropic.return_value.messages.create.call_args.kwargs
    assert kwargs["model"] == "claude-x"
    assert kwargs["messages"] == [{"role": "user", "content": "Say hi"}]
    assert kwargs["max_tokens"] == 1000


@patch(ANTHROPIC_PATCH)
def test_anthropic_complete_respects_max_tokens_override(mock_anthropic):
    mock_anthropic.return_value.messages.create.return_value = (
        _anthropic_text_response("ok", "claude-x")
    )
    client = AnthropicClient(
        api_key="k", model="claude-x", default_params={"max_tokens": 5}
    )

    client.complete("Say hi")

    kwargs = mock_anthropic.return_value.messages.create.call_args.kwargs
    assert kwargs["max_tokens"] == 5


@patch(ANTHROPIC_PATCH)
def test_anthropic_chat_extracts_system_and_maps_roles(mock_anthropic):
    mock_anthropic.return_value.messages.create.return_value = (
        _anthropic_text_response("reply", "claude-x")
    )
    client = AnthropicClient(api_key="k", model="claude-x")

    result = client.chat(
        [
            {"role": "system", "content": "be nice"},
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi"},
        ]
    )

    assert result["text"] == "reply"
    kwargs = mock_anthropic.return_value.messages.create.call_args.kwargs
    assert kwargs["system"] == "be nice"
    assert kwargs["messages"] == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi"},
    ]
    assert kwargs["max_tokens"] == 1000


@patch(ANTHROPIC_PATCH)
def test_anthropic_function_call_builds_tools_and_parses_tool_use(mock_anthropic):
    mock_anthropic.return_value.messages.create.return_value = (
        _anthropic_tool_response("get_weather", {"location": "New York"}, "claude-x")
    )
    client = AnthropicClient(api_key="k", model="claude-x")
    functions = [
        {"name": "get_weather", "description": "weather", "parameters": {}}
    ]

    result = client.function_call(
        [{"role": "user", "content": "weather?"}], functions
    )

    assert result["tool_calls"] == [
        {"name": "get_weather", "arguments": {"location": "New York"}}
    ]
    assert result["text"] == ""
    kwargs = mock_anthropic.return_value.messages.create.call_args.kwargs
    assert kwargs["tools"] == [{"type": "function", "function": functions[0]}]


@patch(ANTHROPIC_PATCH)
def test_anthropic_complete_reraises_provider_errors(mock_anthropic):
    mock_anthropic.return_value.messages.create.side_effect = RuntimeError("boom")
    client = AnthropicClient(api_key="k", model="claude-x")
    with pytest.raises(RuntimeError, match="boom"):
        client.complete("Say hi")


@patch(ANTHROPIC_PATCH)
def test_anthropic_embeddings_not_implemented(mock_anthropic):
    client = AnthropicClient(api_key="k", model="claude-x")
    with pytest.raises(NotImplementedError):
        client.embeddings("text")


# ---------------------------------------------------------------------------
# DeepseekClient
# ---------------------------------------------------------------------------


@patch(DEEPSEEK_PATCH)
def test_deepseek_client_creates_chatdeepseek_with_temperature(mock_chat):
    client = DeepseekClient(
        api_key="k", model="deepseek-chat", default_params={"temperature": 0.3}
    )
    mock_chat.assert_called_once_with(
        model="deepseek-chat", api_key="k", temperature=0.3
    )
    assert client.provider == LLMProvider.DEEPSEEK


@patch(DEEPSEEK_PATCH)
def test_deepseek_complete_invokes_and_parses_content(mock_chat):
    mock_chat.return_value.invoke.return_value = SimpleNamespace(content="deep text")
    client = DeepseekClient(api_key="k", model="deepseek-chat")

    result = client.complete("hello")

    assert result["text"] == "deep text"
    assert result["model"] == "deepseek-chat"
    mock_chat.return_value.invoke.assert_called_once_with("hello")


@patch(DEEPSEEK_PATCH)
def test_deepseek_chat_converts_to_langchain_messages(mock_chat):
    mock_chat.return_value.invoke.return_value = SimpleNamespace(content="reply")
    client = DeepseekClient(api_key="k", model="deepseek-chat")

    result = client.chat(
        [
            {"role": "system", "content": "be nice"},
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi"},
        ]
    )

    assert result["text"] == "reply"
    invoked = mock_chat.return_value.invoke.call_args.args[0]
    assert isinstance(invoked[0], SystemMessage)
    assert isinstance(invoked[1], HumanMessage)
    assert isinstance(invoked[2], AIMessage)
    assert invoked[1].content == "hello"


@patch(DEEPSEEK_PATCH)
def test_deepseek_embeddings_and_function_call_not_implemented(mock_chat):
    client = DeepseekClient(api_key="k", model="deepseek-chat")
    with pytest.raises(NotImplementedError):
        client.embeddings("text")
    with pytest.raises(NotImplementedError):
        client.function_call([{"role": "user", "content": "x"}], [])


# ---------------------------------------------------------------------------
# DeepLClient
# ---------------------------------------------------------------------------


@patch(DEEPL_PATCH)
def test_deepl_client_creates_translator(mock_translator):
    client = DeepLClient(api_key="k", model="ignored")
    mock_translator.assert_called_once_with("k")
    assert client.provider == LLMProvider.DEEPL


@patch(DEEPL_PATCH)
def test_deepl_complete_translates_and_parses_result(mock_translator):
    mock_translator.return_value.translate_text.return_value = SimpleNamespace(
        text="Hallo", detected_source_language="EN"
    )
    client = DeepLClient(api_key="k")

    result = client.complete("Hello", target_lang="DE")

    assert result["text"] == "Hallo"
    assert result["detected_source_lang"] == "EN"
    assert result["model"] == "DeepL Translation (EN to DE)"
    mock_translator.return_value.translate_text.assert_called_once_with(
        "Hello", target_lang="DE", source_lang=None
    )


@patch(DEEPL_PATCH)
def test_deepl_chat_translates_last_user_message(mock_translator):
    mock_translator.return_value.translate_text.return_value = SimpleNamespace(
        text="Salut", detected_source_language="EN"
    )
    client = DeepLClient(api_key="k")

    result = client.chat(
        [
            {"role": "user", "content": "First"},
            {"role": "user", "content": "Second"},
        ]
    )

    assert result["text"] == "Salut"
    mock_translator.return_value.translate_text.assert_called_once_with(
        "Second", target_lang="EN", source_lang=None
    )


@patch(DEEPL_PATCH)
def test_deepl_chat_without_user_message_raises_value_error(mock_translator):
    client = DeepLClient(api_key="k")
    with pytest.raises(ValueError, match="No user messages"):
        client.chat([{"role": "assistant", "content": "hi"}])


@patch(DEEPL_PATCH)
def test_deepl_embeddings_and_function_call_not_implemented(mock_translator):
    client = DeepLClient(api_key="k")
    with pytest.raises(NotImplementedError):
        client.embeddings("text")
    with pytest.raises(NotImplementedError):
        client.function_call([{"role": "user", "content": "x"}], [])


# ---------------------------------------------------------------------------
# LLMClientFactory
# ---------------------------------------------------------------------------


def test_get_default_model_uses_settings_value(settings):
    settings.CLAUDE_MODEL = "claude-custom"
    assert LLMClientFactory.get_default_model(LLMProvider.ANTHROPIC) == "claude-custom"


def test_get_default_model_falls_back_to_hardcoded_default():
    assert LLMClientFactory.get_default_model(LLMProvider.OPENAI) == "gpt-4"


def test_get_default_model_unknown_provider_returns_empty_string():
    assert LLMClientFactory.get_default_model("mystery") == ""


def test_get_default_params_returns_temperature_and_max_tokens(settings):
    settings.LLM_TEMPERATURE = 0.5
    settings.LLM_MAX_TOKENS = 111
    params = LLMClientFactory.get_default_params(LLMProvider.OPENAI)
    assert params == {"temperature": 0.5, "max_tokens": 111}


def test_get_default_params_anthropic_overrides(settings):
    settings.CLAUDE_TEMPERATURE = 0.9
    settings.CLAUDE_MAX_TOKENS = 222
    params = LLMClientFactory.get_default_params(LLMProvider.ANTHROPIC)
    assert params["temperature"] == 0.9
    assert params["max_tokens"] == 222


@patch(ANTHROPIC_PATCH)
def test_factory_creates_anthropic_client(mock_anthropic):
    client = LLMClientFactory.create(LLMProvider.ANTHROPIC, api_key="k", model="m")
    assert isinstance(client, AnthropicClient)


@patch(DEEPSEEK_PATCH)
def test_factory_creates_deepseek_client(mock_chat):
    client = LLMClientFactory.create(LLMProvider.DEEPSEEK, api_key="k", model="m")
    assert isinstance(client, DeepseekClient)


@patch(DEEPL_PATCH)
def test_factory_creates_deepl_client(mock_translator):
    client = LLMClientFactory.create(LLMProvider.DEEPL, api_key="k", model="m")
    assert isinstance(client, DeepLClient)


def test_factory_rejects_unsupported_provider():
    with pytest.raises(ValueError, match="Unsupported LLM provider"):
        LLMClientFactory.create("mystery")


# ---------------------------------------------------------------------------
# test_llm_client management command
# ---------------------------------------------------------------------------


class FakeClient:
    """Stand-in for a real client; returns canned, network-free responses."""

    def __init__(self, provider=LLMProvider.ANTHROPIC, model="fake-model"):
        self.provider = provider
        self.model = model
        self.default_params = {"temperature": 0.7, "max_tokens": 1000}

    def render_prompt(self, template, **kwargs):
        return template.format(**kwargs)

    def complete(self, prompt, **kwargs):
        return {"text": "echo:" + prompt, "model": self.model, "raw_response": None}

    def chat(self, messages, **kwargs):
        return {"text": "chat-response", "model": self.model, "raw_response": None}

    def function_call(self, messages, functions, **kwargs):
        return {"text": "", "tool_calls": [], "model": self.model, "raw_response": None}


def _command_options(**overrides):
    options = {
        "provider": None,
        "model": None,
        "tests": None,
        "all_tests": False,
        "test_chat": False,
        "test_function": False,
        "prompt": "prompt",
        "temperature": None,
        "max_tokens": None,
        "verbose": False,
    }
    options.update(overrides)
    return options


def test_determine_tests_defaults_to_completion_and_template():
    command = Command()
    assert command._determine_tests(_command_options()) == ["completion", "template"]


def test_determine_tests_honors_explicit_list():
    command = Command()
    options = _command_options(tests="chat, function")
    assert command._determine_tests(options) == ["chat", "function"]


def test_determine_tests_all_tests_flag():
    command = Command()
    options = _command_options(all_tests=True)
    assert command._determine_tests(options) == [
        "completion",
        "chat",
        "function",
        "template",
    ]


def test_determine_tests_legacy_flags():
    command = Command()
    options = _command_options(test_chat=True, test_function=True)
    assert command._determine_tests(options) == [
        "completion",
        "chat",
        "function",
        "template",
    ]


@patch(FACTORY_PATCH)
def test_handle_runs_requested_tests(mock_create):
    mock_create.return_value = FakeClient()
    out = StringIO()

    call_command(
        "test_llm_client",
        provider=LLMProvider.ANTHROPIC,
        tests="completion,template",
        stdout=out,
        no_color=True,
    )

    output = out.getvalue()
    assert "Initialized" in output
    assert "Completion successful!" in output
    assert "Template completion successful!" in output
    assert "Completed 2 tests" in output


@patch(FACTORY_PATCH)
def test_handle_passes_provider_model_and_params_to_factory(mock_create):
    mock_create.return_value = FakeClient()

    call_command(
        "test_llm_client",
        provider=LLMProvider.ANTHROPIC,
        model="claude-custom",
        temperature=0.9,
        max_tokens=500,
        stdout=StringIO(),
        no_color=True,
    )

    _, kwargs = mock_create.call_args
    assert kwargs["provider"] == LLMProvider.ANTHROPIC
    assert kwargs["model"] == "claude-custom"
    assert kwargs["default_params"] == {"temperature": 0.9, "max_tokens": 500}


@patch(FACTORY_PATCH)
def test_handle_warns_on_unknown_test_name(mock_create):
    mock_create.return_value = FakeClient()
    err = StringIO()

    call_command(
        "test_llm_client",
        provider=LLMProvider.ANTHROPIC,
        tests="bogus",
        stdout=StringIO(),
        stderr=err,
        no_color=True,
    )

    assert "Unknown test: bogus" in err.getvalue()


@patch(FACTORY_PATCH)
def test_handle_reports_factory_errors_to_stderr(mock_create):
    mock_create.side_effect = ValueError("Unsupported LLM provider: mystery")
    err = StringIO()

    call_command(
        "test_llm_client",
        provider=LLMProvider.ANTHROPIC,
        stdout=StringIO(),
        stderr=err,
        no_color=True,
    )

    assert "Error" in err.getvalue()
    assert "Unsupported LLM provider" in err.getvalue()
