"""Model-agnostic LLM adapter with hard token, round, and cost caps.

Phase 1 ships a working mock provider so the rest of the workbench stays
offline. Anthropic, OpenAI, and Gemini are wired through environment
variables and optional HTTP calls for Phase 2/3.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Literal

ProviderName = Literal["mock", "anthropic", "openai", "gemini"]

# Conservative public list prices (USD per 1M tokens) used only for cap accounting.
PRICE_PER_MTOK = {
    "mock": {"input": 0.0, "output": 0.0},
    "anthropic": {"input": 3.0, "output": 15.0},
    "openai": {"input": 2.5, "output": 10.0},
    "gemini": {"input": 1.25, "output": 5.0},
}

DEFAULT_MODELS = {
    "mock": "mock-offline",
    "anthropic": "claude-sonnet-4-5",
    "openai": "gpt-4.1-mini",
    "gemini": "gemini-2.0-flash",
}


class LLMCapError(RuntimeError):
    """Raised when a token, round, or cost cap would be exceeded."""


class LLMConfigError(RuntimeError):
    """Raised when a live provider is selected without credentials."""


@dataclass
class LLMResponse:
    provider: str
    model: str
    text: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    round_index: int
    raw: dict[str, Any] = field(default_factory=dict)


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def _cost(provider: str, input_tokens: int, output_tokens: int) -> float:
    prices = PRICE_PER_MTOK[provider]
    return (input_tokens * prices["input"] + output_tokens * prices["output"]) / 1_000_000


class LLMAdapter:
    """Thin chat adapter. complete() is the only method Phase 2/3 should call."""

    def __init__(
        self,
        provider: str = "mock",
        *,
        model: str | None = None,
        max_tokens: int = 4096,
        max_rounds: int = 8,
        max_cost_usd: float = 1.0,
        api_key: str | None = None,
    ) -> None:
        name = provider.strip().lower()
        if name not in PRICE_PER_MTOK:
            raise LLMConfigError(
                f"Unknown provider {provider!r}. Use mock, anthropic, openai, or gemini."
            )
        self.provider = name
        self.model = model or DEFAULT_MODELS[name]
        self.max_tokens = max_tokens
        self.max_rounds = max_rounds
        self.max_cost_usd = max_cost_usd
        self.api_key = api_key
        self.rounds_used = 0
        self.tokens_used = 0
        self.cost_used = 0.0

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        if self.rounds_used >= self.max_rounds:
            raise LLMCapError(
                f"Round cap reached ({self.max_rounds}). Refusing another model call."
            )

        prompt_text = "\n".join(m.get("content", "") for m in messages)
        input_tokens = estimate_tokens(prompt_text)
        request_max = min(max_tokens or self.max_tokens, self.max_tokens)
        session_token_budget = self.max_tokens * max(self.max_rounds, 1)
        if input_tokens > self.max_tokens:
            raise LLMCapError(
                f"Prompt uses ~{input_tokens} tokens, above max_tokens={self.max_tokens}."
            )
        if self.tokens_used + input_tokens > session_token_budget:
            raise LLMCapError("Token budget for this adapter session would be exceeded.")

        projected_cost = self.cost_used + _cost(self.provider, input_tokens, request_max)
        if projected_cost > self.max_cost_usd + 1e-12:
            raise LLMCapError(
                f"Cost cap ${self.max_cost_usd:.4f} would be exceeded "
                f"(projected ${projected_cost:.4f})."
            )

        if self.provider == "mock":
            text = self._mock_complete(messages)
            raw: dict[str, Any] = {"mode": "mock"}
        else:
            text, raw = self._live_complete(messages, request_max, temperature)

        output_tokens = estimate_tokens(text)
        if output_tokens > request_max:
            text = text[: request_max * 4]
            output_tokens = estimate_tokens(text)

        cost = _cost(self.provider, input_tokens, output_tokens)
        self.rounds_used += 1
        self.tokens_used += input_tokens + output_tokens
        self.cost_used += cost
        if self.cost_used > self.max_cost_usd + 1e-12:
            raise LLMCapError("Cost cap exceeded after the call.")

        return LLMResponse(
            provider=self.provider,
            model=self.model,
            text=text,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost,
            round_index=self.rounds_used,
            raw=raw,
        )

    def _mock_complete(self, messages: list[dict[str, str]]) -> str:
        last = messages[-1]["content"] if messages else ""
        snippet = last.strip().replace("\n", " ")[:240]
        return (
            "MOCK_RESPONSE: offline adapter received "
            f"{len(messages)} message(s). Last prompt: {snippet}"
        )

    def _live_complete(
        self,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
    ) -> tuple[str, dict[str, Any]]:
        key = self.api_key or _api_key_for(self.provider)
        if not key:
            raise LLMConfigError(
                f"Provider {self.provider} requires an API key in the environment."
            )
        if self.provider == "anthropic":
            return _anthropic(key, self.model, messages, max_tokens, temperature)
        if self.provider == "openai":
            return _openai(key, self.model, messages, max_tokens, temperature)
        return _gemini(key, self.model, messages, max_tokens, temperature)


def _api_key_for(provider: str) -> str:
    env = {
        "anthropic": "ANTHROPIC_API_KEY",
        "openai": "OPENAI_API_KEY",
        "gemini": "GEMINI_API_KEY",
    }[provider]
    return os.environ.get(env, "").strip()


def _post_json(url: str, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"LLM HTTP {exc.code}: {body[:500]}") from exc


def _anthropic(
    key: str,
    model: str,
    messages: list[dict[str, str]],
    max_tokens: int,
    temperature: float,
) -> tuple[str, dict[str, Any]]:
    system = ""
    converted = []
    for msg in messages:
        if msg.get("role") == "system":
            system += msg.get("content", "") + "\n"
        else:
            converted.append({"role": msg.get("role", "user"), "content": msg.get("content", "")})
    payload: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "messages": converted,
    }
    if system.strip():
        payload["system"] = system.strip()
    raw = _post_json(
        "https://api.anthropic.com/v1/messages",
        payload,
        {
            "content-type": "application/json",
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
        },
    )
    text = "".join(
        block.get("text", "") for block in raw.get("content", []) if block.get("type") == "text"
    )
    return text, raw


def _openai(
    key: str,
    model: str,
    messages: list[dict[str, str]],
    max_tokens: int,
    temperature: float,
) -> tuple[str, dict[str, Any]]:
    raw = _post_json(
        "https://api.openai.com/v1/chat/completions",
        {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        },
        {"content-type": "application/json", "authorization": f"Bearer {key}"},
    )
    text = raw["choices"][0]["message"]["content"]
    return text, raw


def _gemini(
    key: str,
    model: str,
    messages: list[dict[str, str]],
    max_tokens: int,
    temperature: float,
) -> tuple[str, dict[str, Any]]:
    contents = []
    for msg in messages:
        role = "user" if msg.get("role") != "assistant" else "model"
        contents.append({"role": role, "parts": [{"text": msg.get("content", "")}]})
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        f"?key={key}"
    )
    raw = _post_json(
        url,
        {
            "contents": contents,
            "generationConfig": {"maxOutputTokens": max_tokens, "temperature": temperature},
        },
        {"content-type": "application/json"},
    )
    text = raw["candidates"][0]["content"]["parts"][0]["text"]
    return text, raw


def get_adapter(
    provider: str | None = None,
    **overrides: Any,
) -> LLMAdapter:
    """Build an adapter from environment variables, defaulting to mock."""
    return get_analyst_adapter(provider, **overrides)


def get_analyst_adapter(
    provider: str | None = None,
    **overrides: Any,
) -> LLMAdapter:
    """Analyst adapter. Reads FRAUD_LLM_* and defaults to mock."""
    name = (provider or os.environ.get("FRAUD_LLM_PROVIDER") or "mock").strip().lower()
    return LLMAdapter(
        provider=name,
        model=overrides.get("model") or os.environ.get("FRAUD_LLM_MODEL") or None,
        max_tokens=int(overrides.get("max_tokens") or os.environ.get("FRAUD_LLM_MAX_TOKENS") or 4096),
        max_rounds=int(overrides.get("max_rounds") or os.environ.get("FRAUD_LLM_MAX_ROUNDS") or 8),
        max_cost_usd=float(
            overrides.get("max_cost_usd") or os.environ.get("FRAUD_LLM_MAX_COST_USD") or 1.0
        ),
        api_key=overrides.get("api_key"),
    )


def get_auditor_adapter(
    provider: str | None = None,
    **overrides: Any,
) -> LLMAdapter:
    """Independent auditor adapter. Reads AUDITOR_LLM_* and defaults to mock.

    The auditor provider is intentionally separate from the analyst so a run can
    pair, for example, Claude as analyst and OpenAI or Gemini as auditor.
    """
    name = (provider or os.environ.get("AUDITOR_LLM_PROVIDER") or "mock").strip().lower()
    return LLMAdapter(
        provider=name,
        model=overrides.get("model") or os.environ.get("AUDITOR_LLM_MODEL") or None,
        max_tokens=int(
            overrides.get("max_tokens") or os.environ.get("AUDITOR_LLM_MAX_TOKENS") or 4096
        ),
        max_rounds=int(overrides.get("max_rounds") or os.environ.get("AUDITOR_LLM_MAX_ROUNDS") or 4),
        max_cost_usd=float(
            overrides.get("max_cost_usd") or os.environ.get("AUDITOR_LLM_MAX_COST_USD") or 1.0
        ),
        api_key=overrides.get("api_key"),
    )
