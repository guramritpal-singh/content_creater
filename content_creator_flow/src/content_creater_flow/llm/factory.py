import os
from functools import lru_cache

from crewai import BaseLLM, LLM

from content_creater_flow.llm.claude_cli import ClaudeCodeLLM, find_claude_cli


def resolve_provider() -> str:
    """LLM_PROVIDER = auto | anthropic | claude_cli.

    auto uses the Anthropic API when ANTHROPIC_API_KEY is set, otherwise the
    logged-in Claude Code CLI (your Claude subscription).
    """
    provider = os.getenv("LLM_PROVIDER", "auto").lower()
    if provider == "auto":
        if os.getenv("ANTHROPIC_API_KEY") or os.getenv("LLM_BASE_URL"):
            return "anthropic"
        return "claude_cli" if find_claude_cli() else "anthropic"
    return provider


def llm_info() -> dict:
    """Which model the agents use, for display. Never includes keys."""
    if resolve_provider() == "claude_cli":
        return {
            "provider": "claude_cli",
            "label": "Claude via your Claude Code login",
            "model": (os.getenv("LLM_MODEL") or "sonnet").removeprefix("anthropic/"),
        }
    model = os.getenv("LLM_MODEL", "anthropic/claude-sonnet-5-5")
    if _gateway_model():
        return {"provider": "anthropic", "label": "Claude via a gateway", "model": model.removeprefix("openai/")}
    return {"provider": "anthropic", "label": "Claude via the Anthropic API", "model": model}


def _gateway_model() -> str | None:
    """The model name to send when LLM_MODEL is `openai/<name>` and LLM_BASE_URL is set (an OpenAI-style gateway)."""
    model = os.getenv("LLM_MODEL") or ""
    if os.getenv("LLM_BASE_URL") and model.startswith("openai/"):
        return model.removeprefix("openai/")
    return None


@lru_cache(maxsize=4)
def _gateway_llm(model: str, base_url: str, api_key: str, max_tokens: int) -> BaseLLM:
    """One client per set of settings. Creating an OpenAI-style client takes over a second (its TLS setup), and
    every step builds all four agents, so without this each job would spend a minute just building clients."""
    return LLM(model=model, provider="openai", base_url=base_url, api_key=api_key, max_tokens=max_tokens, temperature=0.7)


def build_llm() -> BaseLLM:
    """Claude via API or Claude Code CLI; set LLM_MODEL (and LLM_BASE_URL/LLM_API_KEY) for others.

    `LLM_MODEL=openai/<name>` with `LLM_BASE_URL` talks to an OpenAI-style gateway under any name you like
    (say `openai/sonnet`). The provider is named explicitly, because CrewAI otherwise judges tool support by
    the name and a name like `sonnet` would get no tools."""
    if resolve_provider() == "claude_cli":
        model = os.getenv("LLM_MODEL") or "sonnet"
        return ClaudeCodeLLM(model=model.removeprefix("anthropic/"))
    if gateway := _gateway_model():
        return _gateway_llm(
            gateway,
            os.getenv("LLM_BASE_URL"),
            os.getenv("LLM_API_KEY") or "gateway",
            int(os.getenv("LLM_MAX_TOKENS", "4096")),
        )
    return LLM(
        model=os.getenv("LLM_MODEL", "anthropic/claude-sonnet-5-5"),
        base_url=os.getenv("LLM_BASE_URL") or None,
        api_key=os.getenv("LLM_API_KEY") or None,
        max_tokens=int(os.getenv("LLM_MAX_TOKENS", "4096")),
        temperature=0.7,
    )
