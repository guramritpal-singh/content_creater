import pytest

from content_creater_flow.llm import factory
from content_creater_flow.llm.claude_cli import ClaudeCodeLLM


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("LLM_PROVIDER", "ANTHROPIC_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)


def test_auto_uses_cli_without_api_key(monkeypatch):
    monkeypatch.setattr(factory, "find_claude_cli", lambda: "/usr/bin/claude")
    assert factory.resolve_provider() == "claude_cli"
    llm = factory.build_llm()
    assert isinstance(llm, ClaudeCodeLLM) and llm.model == "sonnet"


def test_auto_prefers_api_when_key_is_set(monkeypatch):
    monkeypatch.setattr(factory, "find_claude_cli", lambda: "/usr/bin/claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert factory.resolve_provider() == "anthropic"


def test_empty_api_key_counts_as_unset(monkeypatch):
    monkeypatch.setattr(factory, "find_claude_cli", lambda: "/usr/bin/claude")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    assert factory.resolve_provider() == "claude_cli"


def test_auto_falls_back_to_api_when_cli_missing(monkeypatch):
    monkeypatch.setattr(factory, "find_claude_cli", lambda: None)
    assert factory.resolve_provider() == "anthropic"


def test_explicit_provider_wins(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "claude_cli")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("LLM_MODEL", "anthropic/opus")
    assert factory.resolve_provider() == "claude_cli"
    assert factory.build_llm().model == "opus"  # API-style prefix is stripped


def test_a_gateway_can_be_named_anything_and_still_gets_tools(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:4000/v1")
    monkeypatch.setenv("LLM_MODEL", "openai/sonnet")
    llm = factory.build_llm()
    assert llm.model == "sonnet" and llm.supports_function_calling()
    assert factory.llm_info() == {"provider": "anthropic", "label": "Claude via a gateway", "model": "sonnet"}


def test_the_openai_prefix_means_nothing_without_a_base_url(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("LLM_MODEL", "openai/sonnet")
    assert factory.llm_info()["label"] == "Claude via the Anthropic API"
