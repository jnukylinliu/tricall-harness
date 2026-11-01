"""Minimal Chat Completions adapter for OpenAI-compatible HTTPS endpoints.

This uses the Python standard library. It is not a full vendor SDK; validate
provider compatibility before using it in a production application.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Sequence
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from ..models import TokenUsage


@dataclass(frozen=True)
class ModelCompletion:
    text: str
    usage: TokenUsage = field(default_factory=TokenUsage)


class OpenAICompatibleChatModel:
    def __init__(
        self, *, base_url: str, model: str, api_key: str,
        timeout_seconds: float = 45.0, temperature: float | None = 0.2,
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
        self, messages: Sequence[dict[str, str]], *, json_object: bool = False,
    ) -> ModelCompletion:
        payload: dict[str, Any] = {"model": self.model, "messages": list(messages)}
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        if json_object:
            payload["response_format"] = {"type": "json_object"}
        request = Request(
            url=self.base_url + "/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": "Bearer " + self._api_key,
                     "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read(4_000_000)
        except HTTPError as exc:
            # Do not surface the provider response body (it can contain secrets).
            raise RuntimeError(f"Model endpoint returned HTTP {exc.code}") from None
        except URLError as exc:
            raise ConnectionError("Could not contact model endpoint") from exc
        data = json.loads(body.decode("utf-8"))
        text = data["choices"][0]["message"]["content"]
        if not isinstance(text, str):
            raise ValueError("Model response did not contain text content")
        raw = data.get("usage") or {}
        return ModelCompletion(text, TokenUsage(
            prompt_tokens=int(raw.get("prompt_tokens") or 0),
            completion_tokens=int(raw.get("completion_tokens") or 0),
            total_tokens=int(raw.get("total_tokens") or 0),
        ))
