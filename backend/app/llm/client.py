from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any

import httpx


class LLMError(RuntimeError):
    """Raised when an LLM call fails or times out."""


class LLMClient(ABC):
    """Abstract interface for all LLM interactions (NFR-6)."""

    @abstractmethod
    def generate(self, system_prompt: str, messages: list[dict[str, str]]) -> str:
        """Generate a text response given a system prompt and conversation messages."""


class GeminiClient(LLMClient):
    """Gemini REST API implementation of LLMClient."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.5-flash-lite",
        timeout_seconds: float = 30.0,
    ) -> None:
        if not api_key:
            raise LLMError("GEMINI_API_KEY is not configured.")
        self._api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds

    def generate(self, system_prompt: str, messages: list[dict[str, str]]) -> str:
        contents: list[dict[str, Any]] = []
        for msg in messages:
            role = "model" if msg.get("role") == "assistant" else "user"
            contents.append(
                {
                    "role": role,
                    "parts": [{"text": msg.get("content", "")}],
                }
            )

        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.1},
        }

        url = f"{self.BASE_URL}/{self.model}:generateContent"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }

        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise LLMError(
                f"LLM request timed out after {self.timeout_seconds}s."
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"LLM network error: {type(exc).__name__}") from exc

        if resp.status_code >= 400:
            detail = f"HTTP {resp.status_code}"
            try:
                err_json = resp.json()
                msg = err_json.get("error", {}).get("message")
                if msg:
                    detail = f"{detail}: {msg}"
            except Exception:
                pass
            raise LLMError(f"LLM API error ({detail}).")

        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMError("LLM returned no candidates.")

        parts = candidates[0].get("content", {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        if not text:
            raise LLMError("LLM returned an empty response.")
        return text


class FakeLLMClient(LLMClient):
    """Deterministic fake LLM client for unit tests."""

    def __init__(
        self,
        responses: list[str] | None = None,
        handler: Callable[[str, list[dict[str, str]]], str] | None = None,
    ) -> None:
        self._responses = list(responses or [])
        self._handler = handler
        self.calls: list[dict[str, Any]] = []

    def generate(self, system_prompt: str, messages: list[dict[str, str]]) -> str:
        self.calls.append({"system_prompt": system_prompt, "messages": list(messages)})
        if self._handler is not None:
            return self._handler(system_prompt, messages)
        if not self._responses:
            raise LLMError("FakeLLMClient has no more scripted responses.")
        return self._responses.pop(0)
