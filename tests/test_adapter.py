from __future__ import annotations

import pytest

from fraud_workbench.llm.adapter import LLMAdapter, LLMCapError, LLMConfigError, get_adapter


def test_mock_complete_offline() -> None:
    adapter = get_adapter("mock", max_rounds=3, max_tokens=256, max_cost_usd=1.0)
    resp = adapter.complete([{"role": "user", "content": "Map the fraud label column."}])
    assert resp.provider == "mock"
    assert "MOCK_RESPONSE" in resp.text
    assert resp.round_index == 1
    assert resp.cost_usd == 0.0


def test_round_cap() -> None:
    adapter = LLMAdapter("mock", max_rounds=1, max_tokens=256)
    adapter.complete([{"role": "user", "content": "one"}])
    with pytest.raises(LLMCapError):
        adapter.complete([{"role": "user", "content": "two"}])


def test_token_cap() -> None:
    adapter = LLMAdapter("mock", max_tokens=8, max_rounds=2)
    with pytest.raises(LLMCapError):
        adapter.complete([{"role": "user", "content": "x" * 200}])


def test_cost_cap_blocks_live_provider_before_network() -> None:
    adapter = LLMAdapter(
        "anthropic",
        max_tokens=4096,
        max_rounds=4,
        max_cost_usd=0.0000001,
        api_key="not-a-real-key",
    )
    with pytest.raises(LLMCapError):
        adapter.complete([{"role": "user", "content": "hello world " * 50}])


def test_live_provider_requires_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    adapter = LLMAdapter("openai", max_cost_usd=10.0, api_key=None)
    with pytest.raises(LLMConfigError):
        adapter.complete([{"role": "user", "content": "hi"}])


def test_unknown_provider() -> None:
    with pytest.raises(LLMConfigError):
        LLMAdapter("local-llm")
