import os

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


def build_llm() -> BaseLLM:
    """Claude via API or Claude Code CLI; set LLM_MODEL (and LLM_BASE_URL/LLM_API_KEY) for others."""
    if resolve_provider() == "claude_cli":
        model = os.getenv("LLM_MODEL") or "sonnet"
        return ClaudeCodeLLM(model=model.removeprefix("anthropic/"))
    return LLM(
        model=os.getenv("LLM_MODEL", "anthropic/claude-sonnet-5-5"),
        base_url=os.getenv("LLM_BASE_URL") or None,
        api_key=os.getenv("LLM_API_KEY") or None,
        max_tokens=int(os.getenv("LLM_MAX_TOKENS", "4096")),
        temperature=0.7,
    )
