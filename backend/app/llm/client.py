"""OpenAI-compatible DeepSeek client with structured JSON outputs, retries and tracing."""
from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Generic, Protocol, TypeVar, runtime_checkable

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.services.tracing import Tracer

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """Base class for all LLM-related failures."""


class LLMConfigurationError(LLMError):
    """API key missing or rejected."""


class LLMRequestError(LLMError):
    """Network/API error after retries."""


class LLMValidationError(LLMError):
    """Model returned content that could not be parsed/validated as the schema."""


@dataclass
class LLMResult(Generic[T]):
    data: T
    raw_content: str = ""
    usage: dict[str, Any] = field(default_factory=dict)
    model: str = ""
    latency_ms: int = 0
    attempts: int = 1


@runtime_checkable
class LLMClient(Protocol):
    async def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        purpose: str,
        temperature: float | None = None,
        max_tokens: int | None = None,
        tracer: Tracer | None = None,
        run_id: str | None = None,
    ) -> LLMResult[T]: ...


def parse_json_content(content: str) -> Any:
    """Parse JSON from a model response, tolerating code fences and surrounding prose."""
    text = (content or "").strip()
    if not text:
        raise ValueError("Empty response content")
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.S | re.I)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start : end + 1])
        raise


RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class DeepSeekClient:
    """DeepSeek chat-completions client (OpenAI-compatible API)."""

    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None):
        self.settings = settings
        self._external_client = http_client

    def _endpoint(self) -> str:
        return self.settings.llm_base_url.rstrip("/") + "/chat/completions"

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.settings.deepseek_api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    async def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        purpose: str,
        temperature: float | None = None,
        max_tokens: int | None = None,
        tracer: Tracer | None = None,
        run_id: str | None = None,
    ) -> LLMResult[T]:
        if not self.settings.llm_configured:
            raise LLMConfigurationError(
                "DEEPSEEK_API_KEY is not configured. Add it to the project .env file and restart the backend."
            )

        messages: list[dict[str, str]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        temp = self.settings.llm_temperature if temperature is None else temperature
        max_tok = self.settings.llm_max_tokens if max_tokens is None else max_tokens
        trace_inputs = {
            "model": self.settings.llm_model,
            "temperature": temp,
            "max_tokens": max_tok,
            "messages": messages,
            "purpose": purpose,
        }

        async def _run() -> LLMResult[T]:
            started = time.perf_counter()
            parse_errors: list[str] = []
            total_attempts = 0
            raw_content = ""
            usage: dict[str, Any] = {}
            for parse_attempt in range(max(1, self.settings.llm_parse_retries)):
                call_messages = list(messages)
                if parse_errors:
                    call_messages.append(
                        {
                            "role": "user",
                            "content": (
                                "Your previous response could not be parsed/validated. Error: "
                                + parse_errors[-1][:1200]
                                + "\nReturn ONLY a single valid JSON object matching the requested schema."
                            ),
                        }
                    )
                raw_content, usage, call_attempts = await self._request_with_retry(
                    call_messages, temperature=temp, max_tokens=max_tok
                )
                total_attempts += call_attempts
                try:
                    payload = parse_json_content(raw_content)
                    data = schema.model_validate(payload)
                    latency_ms = int((time.perf_counter() - started) * 1000)
                    return LLMResult(
                        data=data,
                        raw_content=raw_content,
                        usage=usage,
                        model=self.settings.llm_model,
                        latency_ms=latency_ms,
                        attempts=total_attempts,
                    )
                except (ValueError, json.JSONDecodeError, ValidationError) as exc:
                    parse_errors.append(f"{type(exc).__name__}: {exc}")
                    continue
            raise LLMValidationError(
                f"LLM response for '{purpose}' failed schema validation after {max(1, self.settings.llm_parse_retries)} parse attempt(s): "
                + (parse_errors[-1][:1200] if parse_errors else "unknown error")
            )

        if tracer is None:
            return await _run()

        async with tracer.span(f"llm:{purpose}", "llm", inputs=trace_inputs, metadata={"purpose": purpose}) as span:
            try:
                result = await _run()
            except Exception as exc:
                span.add_metadata(parse_failed=isinstance(exc, LLMValidationError))
                raise
            span.set_outputs(
                {
                    "parsed": result.data.model_dump(mode="json"),
                    "usage": result.usage,
                    "model": result.model,
                    "attempts": result.attempts,
                    "latency_ms": result.latency_ms,
                }
            )
            return result

    async def _request_with_retry(
        self, messages: list[dict[str, str]], *, temperature: float, max_tokens: int
    ) -> tuple[str, dict[str, Any], int]:
        payload = {
            "model": self.settings.llm_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "stream": False,
        }
        max_attempts = max(1, self.settings.llm_max_retries)
        last_error: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                data = await self._post_once(payload)
                return self._extract_content(data), data.get("usage", {}) or {}, attempt
            except _NonRetryable as exc:
                raise exc.original from exc
            except _Retryable as exc:
                last_error = exc.original
                if attempt >= max_attempts:
                    break
                delay = min(self.settings.llm_retry_backoff_seconds * (2 ** (attempt - 1)), 12.0)
                if exc.retry_after is not None:
                    delay = max(delay, min(exc.retry_after, 30.0))
                await asyncio.sleep(delay)
        raise LLMRequestError(
            f"DeepSeek request failed after {max_attempts} attempt(s): {type(last_error).__name__}: {last_error}"
        )

    async def _post_once(self, payload: dict[str, Any]) -> dict[str, Any]:
        timeout = httpx.Timeout(self.settings.llm_timeout_seconds, connect=15.0)
        client = self._external_client
        owns_client = client is None
        if client is None:
            client = httpx.AsyncClient(timeout=timeout)
        try:
            response = await client.post(self._endpoint(), headers=self._headers(), json=payload, timeout=timeout)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise _Retryable(exc) from exc
        finally:
            if owns_client and client is not None:
                await client.aclose()

        if response.status_code >= 400:
            body_preview = response.text[:600]
            if response.status_code in (401, 403):
                raise _NonRetryable(
                    LLMConfigurationError(
                        f"DeepSeek rejected the API key (HTTP {response.status_code}). Check DEEPSEEK_API_KEY in .env."
                    )
                )
            if response.status_code in RETRYABLE_STATUS:
                retry_after = None
                try:
                    retry_after = float(response.headers.get("retry-after", ""))
                except ValueError:
                    retry_after = None
                raise _Retryable(
                    LLMRequestError(f"DeepSeek HTTP {response.status_code}: {body_preview}"), retry_after=retry_after
                )
            raise _NonRetryable(
                LLMRequestError(f"DeepSeek HTTP {response.status_code}: {body_preview}")
            )
        try:
            return response.json()
        except ValueError as exc:
            raise _Retryable(LLMRequestError(f"DeepSeek returned non-JSON HTTP body: {response.text[:300]}")) from exc

    def _extract_content(self, data: dict[str, Any]) -> str:
        choices = data.get("choices") or []
        if not choices:
            raise _Retryable(LLMRequestError(f"DeepSeek response has no choices: {str(data)[:300]}"))
        choice = choices[0]
        message = choice.get("message") or {}
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise _Retryable(LLMRequestError("DeepSeek returned an empty message content"))
        finish_reason = choice.get("finish_reason")
        if finish_reason == "length":
            raise _NonRetryable(
                LLMRequestError(
                    "DeepSeek output was truncated (finish_reason=length). Increase LLM_MAX_TOKENS or reduce article length."
                )
            )
        return content


class _Retryable(Exception):
    def __init__(self, original: Exception, retry_after: float | None = None):
        super().__init__(str(original))
        self.original = original
        self.retry_after = retry_after


class _NonRetryable(Exception):
    def __init__(self, original: Exception):
        super().__init__(str(original))
        self.original = original
