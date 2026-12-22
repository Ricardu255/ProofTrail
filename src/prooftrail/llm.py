"""Minimal OpenAI-compatible JSON client (stdlib only, optional feature)."""

from __future__ import annotations

import json
import os
import urllib.request
from collections.abc import Mapping
from typing import Any


class OpenAICompatibleClient:
    """Calls ``/chat/completions`` and parses a JSON object from the reply."""

    def __init__(
        self,
        model: str,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout: float = 60.0,
    ):
        self.model = model
        self.base_url = (
            base_url
            or os.environ.get("PROOFTRAIL_BASE_URL")
            or "https://api.openai.com/v1"
        ).rstrip("/")
        self.api_key = (
            api_key
            or os.environ.get("PROOFTRAIL_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
            or ""
        )
        self.timeout = timeout

    @classmethod
    def from_env(cls) -> OpenAICompatibleClient:
        model = os.environ.get("PROOFTRAIL_MODEL")
        if not model:
            raise ValueError("PROOFTRAIL_MODEL is required when --use-llm is set")
        return cls(model=model)

    def request_json(self, prompt: str) -> Mapping[str, Any]:
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise ValueError(f"unexpected completion response: {data!r}") from error
        parsed = extract_json_object(content)
        if not isinstance(parsed, Mapping):
            raise ValueError("model reply must be a JSON object")
        return parsed


def extract_json_object(text: str) -> Mapping[str, Any]:
    """Extract the first JSON object from text, tolerating markdown fences."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty model reply")
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        stripped = "\n".join(lines).strip()
    try:
        value = json.loads(stripped)
    except json.JSONDecodeError:
        start = stripped.find("{")
        if start < 0:
            raise ValueError("no JSON object found in model reply") from None
        try:
            value, _ = json.JSONDecoder().raw_decode(stripped[start:])
        except json.JSONDecodeError as error:
            raise ValueError(f"invalid JSON in model reply: {error}") from error
    if not isinstance(value, Mapping):
        raise ValueError("model reply must be a JSON object")
    return value
