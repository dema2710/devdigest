"""DeepSeek client tests using mocked HTTP (no API key, no network)."""
from __future__ import annotations

import json

import httpx
import pytest
import respx
from pydantic import BaseModel, Field

from app.llm.client import (
    DeepSeekClient,
    LLMConfigurationError,
    LLMRequestError,
    LLMValidationError,
    parse_json_content,
)
from tests.fakes import make_settings

URL = "https://api.deepseek.com/chat/completions"


class SampleOut(BaseModel):
    answer: str
    score: int = Field(ge=0, le=10)


def _completion(content: str, finish_reason: str = "stop") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "model": "deepseek-chat",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": finish_reason}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        },
    )


def test_parse_json_content_handles_fences_and_prose():
    assert parse_json_content('{"a": 1}') == {"a": 1}
    assert parse_json_content('```json\n{"a": 2}\n```') == {"a": 2}
    assert parse_json_content('Here is the JSON:\n{"a": 3}\nThanks') == {"a": 3}
    with pytest.raises(ValueError):
        parse_json_content("   ")
    with pytest.raises(json.JSONDecodeError):
        parse_json_content("not json at all")


async def test_missing_key_raises_configuration_error_without_http(tmp_path):
    settings = make_settings(tmp_path, deepseek_api_key="")
    client = DeepSeekClient(settings)
    with respx.mock(assert_all_called=False) as mock:
        route = mock.post(URL).mock(return_value=_completion('{"answer": "x", "score": 1}'))
        with pytest.raises(LLMConfigurationError):
            await client.complete_json(system_prompt="s", user_prompt="u", schema=SampleOut, purpose="test")
        assert not route.called


@respx.mock
async def test_successful_structured_completion_and_request_shape(tmp_path):
    settings = make_settings(tmp_path)
    client = DeepSeekClient(settings)
    route = respx.post(URL).mock(return_value=_completion('{"answer": "FastAPI", "score": 8}'))
    result = await client.complete_json(
        system_prompt="You output JSON.", user_prompt="Compare frameworks.", schema=SampleOut, purpose="unit", temperature=0.2
    )
    assert result.data.answer == "FastAPI" and result.data.score == 8
    assert result.usage["total_tokens"] == 15
    assert result.model == "deepseek-chat"
    assert result.attempts == 1
    request = route.calls[0].request
    payload = json.loads(request.content)
    assert payload["model"] == "deepseek-chat"
    assert payload["temperature"] == 0.2
    assert payload["response_format"] == {"type": "json_object"}
    assert payload["messages"][0]["role"] == "system"
    assert request.headers["authorization"] == "Bearer test-key-not-real"


@respx.mock
async def test_retries_transient_503_then_succeeds(tmp_path, monkeypatch):
    settings = make_settings(tmp_path)
    client = DeepSeekClient(settings)
    route = respx.post(URL).mock(
        side_effect=[httpx.Response(503, text="overloaded"), _completion('{"answer": "ok", "score": 5}')]
    )
    result = await client.complete_json(system_prompt="s", user_prompt="u", schema=SampleOut, purpose="retry")
    assert result.data.answer == "ok"
    assert result.attempts == 2
    assert route.call_count == 2


@respx.mock
async def test_retries_timeout_then_succeeds(tmp_path):
    settings = make_settings(tmp_path)
    client = DeepSeekClient(settings)
    route = respx.post(URL).mock(
        side_effect=[httpx.ReadTimeout("timed out"), _completion('{"answer": "ok", "score": 5}')]
    )
    result = await client.complete_json(system_prompt="s", user_prompt="u", schema=SampleOut, purpose="timeout")
    assert result.attempts == 2
    assert route.call_count == 2


@respx.mock
async def test_gives_up_after_max_retries(tmp_path):
    settings = make_settings(tmp_path, llm_max_retries=2)
    client = DeepSeekClient(settings)
    route = respx.post(URL).mock(return_value=httpx.Response(502, text="bad gateway"))
    with pytest.raises(LLMRequestError) as exc_info:
        await client.complete_json(system_prompt="s", user_prompt="u", schema=SampleOut, purpose="fail")
    assert "after 2 attempt" in str(exc_info.value)
    assert route.call_count == 2


@respx.mock
async def test_auth_error_is_not_retried_and_does_not_leak_key(tmp_path):
    settings = make_settings(tmp_path, deepseek_api_key="sk-super-secret-value")
    client = DeepSeekClient(settings)
    route = respx.post(URL).mock(return_value=httpx.Response(401, json={"error": {"message": "invalid key"}}))
    with pytest.raises(LLMConfigurationError) as exc_info:
        await client.complete_json(system_prompt="s", user_prompt="u", schema=SampleOut, purpose="auth")
    assert "sk-super-secret-value" not in str(exc_info.value)
    assert route.call_count == 1


@respx.mock
async def test_invalid_json_is_repaired_on_second_parse_attempt(tmp_path):
    settings = make_settings(tmp_path)
    client = DeepSeekClient(settings)
    route = respx.post(URL).mock(
        side_effect=[_completion("this is not json"), _completion('{"answer": "repaired", "score": 7}')]
    )
    result = await client.complete_json(system_prompt="s", user_prompt="u", schema=SampleOut, purpose="repair")
    assert result.data.answer == "repaired"
    assert result.attempts == 2
    second_payload = json.loads(route.calls[1].request.content)
    assert len(second_payload["messages"]) == 3
    assert "could not be parsed" in second_payload["messages"][2]["content"]


@respx.mock
async def test_schema_validation_failure_then_repair(tmp_path):
    settings = make_settings(tmp_path)
    client = DeepSeekClient(settings)
    route = respx.post(URL).mock(
        side_effect=[
            _completion('{"answer": "bad score", "score": 99}'),
            _completion('{"answer": "good score", "score": 9}'),
        ]
    )
    result = await client.complete_json(system_prompt="s", user_prompt="u", schema=SampleOut, purpose="schema")
    assert result.data.score == 9
    assert route.call_count == 2


@respx.mock
async def test_validation_error_after_all_parse_attempts(tmp_path):
    settings = make_settings(tmp_path, llm_parse_retries=2)
    client = DeepSeekClient(settings)
    route = respx.post(URL).mock(return_value=_completion('{"answer": "x", "score": "not-an-int"}'))
    with pytest.raises(LLMValidationError) as exc_info:
        await client.complete_json(system_prompt="s", user_prompt="u", schema=SampleOut, purpose="invalid")
    assert "failed schema validation" in str(exc_info.value)
    assert route.call_count == 2


@respx.mock
async def test_truncated_output_is_reported(tmp_path):
    settings = make_settings(tmp_path)
    client = DeepSeekClient(settings)
    respx.post(URL).mock(return_value=_completion('{"answer": "cut off', finish_reason="length"))
    with pytest.raises(LLMRequestError) as exc_info:
        await client.complete_json(system_prompt="s", user_prompt="u", schema=SampleOut, purpose="truncated")
    assert "truncated" in str(exc_info.value).lower()
