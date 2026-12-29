"""OpenAI-compatible Chat Completions adapter with full transport capture.

This is a small standard-library adapter, not a complete vendor SDK. The Trace
captures the JSON request/response bodies and parsed JSON objects, but never
captures HTTP headers (including Authorization/API-key headers).
"""
from __future__ import annotations

import base64
import json
import time
from typing import Any, Sequence
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from ..core.errors import ContractError, ModelCallError
from ..core.models import ModelCallData, ModelCompletion, TokenUsage
from ..core.phase_json import load_strict_json


def _decode_body(body: bytes) -> tuple[str, str | None]:
    try:
        return body.decode("utf-8"), None
    except UnicodeDecodeError:
        # Preserve the exact bytes separately if a provider violates the
        # expected UTF-8 JSON response contract.
        return body.decode("utf-8", errors="replace"), base64.b64encode(body).decode("ascii")


def _parse_json_body(body_text: str) -> Any:
    try:
        return load_strict_json(body_text)
    except ContractError:
        return None


def _parse_usage(raw: Any) -> TokenUsage:
    """Keep independently reported counts. Never coerce or infer missing ones."""
    if not isinstance(raw, dict):
        return TokenUsage.unavailable()
    counts = {}
    for name in ("prompt_tokens", "completion_tokens", "total_tokens"):
        value = raw.get(name)
        if type(value) is int and value >= 0:
            counts[name] = value
    return TokenUsage(**counts, reported=len(counts) == 3)


class OpenAICompatibleChatModel:
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str,
        timeout_seconds: float = 45.0,
        temperature: float | None = 0.2,
    ) -> None:
        if not base_url.startswith("https://"):
            raise ValueError("base_url must be HTTPS (no unencrypted API keys)")
        if not api_key or not model:
            raise ValueError("model and api_key must be nonempty")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.temperature = temperature

    def complete(
        self,
        messages: Sequence[dict[str, str]],
        *,
        json_object: bool = False,
    ) -> ModelCompletion:
        payload: dict[str, Any] = {"model": self.model, "messages": [dict(m) for m in messages]}
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        if json_object:
            payload["response_format"] = {"type": "json_object"}

        request_body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request_body = request_body_bytes.decode("utf-8")
        request = Request(
            url=self.base_url + "/chat/completions",
            data=request_body_bytes,
            headers={
                "Authorization": "Bearer " + self._api_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )

        started = time.perf_counter()
        response_chunks: list[bytes] = []
        response_body_bytes: bytes | None = None
        response_body: str | None = None
        response_body_base64: str | None = None
        response_payload: Any = None
        http_status: int | None = None

        try:
            # Read to EOF in chunks. There is intentionally no fixed body-size
            # cap: a truncated provider response would violate Trace integrity.
            with urlopen(request, timeout=self.timeout_seconds) as response:
                http_status = getattr(response, "status", None)
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    response_chunks.append(chunk)
                response_body_bytes = b"".join(response_chunks)
        except HTTPError as exc:
            response_body_bytes = exc.read()
            response_body, response_body_base64 = _decode_body(response_body_bytes)
            response_payload = _parse_json_body(response_body)
            call_data = ModelCallData(
                request=payload,
                response=response_payload,
                request_body=request_body,
                response_body=response_body,
                response_body_base64=response_body_base64,
                model=self.model,
                http_status=exc.code,
                duration_ms=(time.perf_counter() - started) * 1000,
                status="failed",
                capture_level="transport",
                usage=TokenUsage.unavailable(),
                transport_options={"timeout_seconds": self.timeout_seconds, "temperature": self.temperature},
                error_type="HTTPError",
                error_message=f"HTTP {exc.code}: {exc.reason}",
            )
            raise ModelCallError("Model endpoint returned an HTTP error", call_data) from None
        except (URLError, TimeoutError, OSError) as exc:
            partial_body = b"".join(response_chunks)
            partial_text, partial_base64 = _decode_body(partial_body) if partial_body else (None, None)
            partial_payload = _parse_json_body(partial_text) if partial_text is not None else None
            call_data = ModelCallData(
                request=payload,
                response=partial_payload,
                request_body=request_body,
                response_body=partial_text,
                response_body_base64=partial_base64,
                model=self.model,
                http_status=http_status,
                duration_ms=(time.perf_counter() - started) * 1000,
                status="failed",
                capture_level="transport",
                usage=TokenUsage.unavailable(),
                transport_options={"timeout_seconds": self.timeout_seconds, "temperature": self.temperature},
                error_type=type(exc).__name__,
                error_message=str(exc),
            )
            raise ModelCallError("Could not complete the model HTTP request", call_data) from exc

        response_body, response_body_base64 = _decode_body(response_body_bytes or b"")
        response_payload = _parse_json_body(response_body)
        elapsed_ms = (time.perf_counter() - started) * 1000

        if not isinstance(response_payload, dict):
            call_data = ModelCallData(
                request=payload,
                response=response_payload,
                request_body=request_body,
                response_body=response_body,
                response_body_base64=response_body_base64,
                model=self.model,
                http_status=http_status,
                duration_ms=elapsed_ms,
                status="failed",
                capture_level="transport",
                usage=TokenUsage.unavailable(),
                transport_options={"timeout_seconds": self.timeout_seconds, "temperature": self.temperature},
                error_type="InvalidJSONResponse",
                error_message="Provider response body was not a JSON object",
            )
            raise ModelCallError("Model endpoint returned invalid JSON", call_data)

        usage = _parse_usage(response_payload.get("usage"))

        try:
            text = response_payload["choices"][0]["message"]["content"]
            if not isinstance(text, str):
                raise TypeError("Model response message content must be text")
        except (KeyError, IndexError, TypeError) as exc:
            call_data = ModelCallData(
                request=payload,
                response=response_payload,
                request_body=request_body,
                response_body=response_body,
                response_body_base64=response_body_base64,
                model=response_payload.get("model") or self.model,
                http_status=http_status,
                duration_ms=elapsed_ms,
                status="failed",
                capture_level="transport",
                usage=usage,
                transport_options={"timeout_seconds": self.timeout_seconds, "temperature": self.temperature},
                error_type=type(exc).__name__,
                error_message=str(exc),
            )
            raise ModelCallError("Model response did not contain text content", call_data) from exc

        call_data = ModelCallData(
            request=payload,
            response=response_payload,
            request_body=request_body,
            response_body=response_body,
            response_body_base64=response_body_base64,
            model=response_payload.get("model") or self.model,
            http_status=http_status,
            duration_ms=elapsed_ms,
            status="completed",
            capture_level="transport",
            usage=usage,
            transport_options={"timeout_seconds": self.timeout_seconds, "temperature": self.temperature},
        )
        return ModelCompletion(text=text, usage=usage, call_data=call_data)
