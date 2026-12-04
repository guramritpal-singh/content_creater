"""CrewAI LLM that runs prompts through the local Claude Code CLI (`claude -p`).

Use this when you have a Claude subscription (logged in to Claude Code) but no
Anthropic API key. Usage counts against your Claude plan limits.
"""

import json
import logging
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from crewai import BaseLLM

from content_creater_flow.logs import current_job_id
from content_creater_flow.services import cancel

log = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are a text-generation engine inside an automated pipeline. "
    "Follow the instructions in the input exactly and reply with only the requested output. "
    "Never use tools and never ask clarifying questions."
)


def find_claude_cli() -> str | None:
    return os.getenv("CLAUDE_CLI_PATH") or shutil.which("claude")


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # multi-part content blocks
        return "\n".join(
            part.get("text", "") if isinstance(part, dict) else str(part) for part in content
        )
    return str(content)


class ClaudeCodeLLM(BaseLLM):
    llm_type: str = "claude_cli"
    provider: str = "claude_cli"
    timeout_seconds: int = 900

    def supports_function_calling(self) -> bool:
        return False

    def supports_stop_words(self) -> bool:
        return False

    def get_context_window_size(self) -> int:
        return 200_000

    def _build_prompt(self, messages: str | list[dict[str, Any]]) -> str:
        if isinstance(messages, str):
            return messages
        system = [_text(m["content"]) for m in messages if m.get("role") == "system"]
        turns = [m for m in messages if m.get("role") != "system"]
        parts = []
        if system:
            parts.append("INSTRUCTIONS:\n" + "\n\n".join(system))
        if len(turns) == 1:
            parts.append(_text(turns[0]["content"]))
        else:
            for m in turns:
                parts.append(f"[{m.get('role', 'user')}]\n{_text(m['content'])}")
        return "\n\n".join(parts)

    def _run(self, cmd: list[str], prompt: str, workdir: Path, env: dict, started: float) -> SimpleNamespace:
        """Run the CLI, but keep an eye on the clock and on a stop request, so a job can be stopped
        in the middle of a long answer instead of waiting for it."""
        job_id = current_job_id()
        process = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=workdir,
            env=env,
        )
        pending_input: str | None = prompt
        while True:
            try:
                stdout, stderr = process.communicate(input=pending_input, timeout=1.0)
                return SimpleNamespace(stdout=stdout, stderr=stderr, returncode=process.returncode)
            except subprocess.TimeoutExpired:
                pending_input = None  # the prompt was already sent
            if cancel.requested(job_id):
                process.kill()
                process.communicate()
                log.info("Claude CLI call cancelled after %.0fs", time.monotonic() - started)
                raise cancel.JobCancelled(job_id)
            if time.monotonic() - started > self.timeout_seconds:
                process.kill()
                process.communicate()
                log.error("Claude CLI timed out after %ss", self.timeout_seconds)
                raise TimeoutError(f"claude CLI timed out after {self.timeout_seconds}s")

    def call(
        self,
        messages: str | list[dict[str, Any]],
        tools: list[dict] | None = None,
        callbacks: list[Any] | None = None,
        available_functions: dict[str, Any] | None = None,
        from_task: Any = None,
        from_agent: Any = None,
        response_model: Any = None,
    ) -> str:
        exe = find_claude_cli()
        if not exe:
            raise RuntimeError(
                "The `claude` CLI was not found. Install Claude Code and log in, "
                "or set CLAUDE_CLI_PATH, or set ANTHROPIC_API_KEY to use the API instead."
            )

        prompt = self._build_prompt(messages)
        if response_model is not None:
            prompt += (
                "\n\nReply with only a JSON object matching this schema:\n"
                + json.dumps(response_model.model_json_schema())
            )

        cmd = [
            exe, "-p",
            "--output-format", "json",
            "--no-session-persistence",
            "--tools", "",
            "--strict-mcp-config",
            "--system-prompt", SYSTEM_PROMPT,
            "--model", self.model,
        ]
        # Use the subscription login, never a stray API key, and avoid project context files.
        env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
        workdir = Path(tempfile.gettempdir()) / "content-flow-claude-cli"
        workdir.mkdir(exist_ok=True)

        log.info("Claude CLI call: model %s, prompt %d chars", self.model, len(prompt))
        started = time.monotonic()
        proc = self._run(cmd, prompt, workdir, env, started)

        try:
            data = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"claude CLI returned unreadable output (exit {proc.returncode}): "
                f"{(proc.stderr or proc.stdout)[:300]}"
            ) from exc
        if proc.returncode != 0 or data.get("is_error"):
            log.error("Claude CLI error (exit %s): %s", proc.returncode, str(data.get("result"))[:300])
            raise RuntimeError(f"claude CLI error: {str(data.get('result'))[:300]}")

        usage = data.get("usage") or {}
        try:
            prompt_tokens = (
                usage.get("input_tokens", 0)
                + usage.get("cache_read_input_tokens", 0)
                + usage.get("cache_creation_input_tokens", 0)
            )
            completion_tokens = usage.get("output_tokens", 0)
            self._track_token_usage_internal(
                {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": prompt_tokens + completion_tokens,
                }
            )
        except Exception:  # noqa: BLE001 - usage tracking must never break a call
            pass

        reply = str(data.get("result", "")).strip()
        log.info("Claude CLI answered: %d chars in %.1fs", len(reply), time.monotonic() - started)
        return reply
