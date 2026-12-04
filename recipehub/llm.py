"""Ollama calls with JSON-schema constrained output, validated by pydantic."""
from __future__ import annotations

import copy
import logging
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from .config import CFG

log = logging.getLogger("recipehub.llm")
T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


def _inline_refs(schema: dict) -> dict:
    schema = copy.deepcopy(schema)
    defs = schema.pop("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(defs[node["$ref"].split("/")[-1]])
            return {k: walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    return walk(schema)


def chat_json(model_cls: type[T], system: str, user: str, temperature: float = 0.2, retries: int = 2) -> T:
    payload = {
        "model": CFG.model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "format": _inline_refs(model_cls.model_json_schema()),
        "stream": False,
        "options": {"temperature": temperature, "num_ctx": CFG.num_ctx},
    }
    if CFG.think is not None:
        payload["think"] = CFG.think

    last_error: Exception | None = None
    attempts = 0
    while attempts <= retries:
        attempts += 1
        try:
            r = httpx.post(f"{CFG.ollama_url}/api/chat", json=payload, timeout=CFG.timeout)
            if r.status_code == 400 and "think" in r.text.lower() and "think" in payload:
                payload.pop("think")  # model has no thinking switch
                attempts -= 1
                continue
            r.raise_for_status()
            content = r.json()["message"]["content"]
            return model_cls.model_validate_json(content)
        except (httpx.HTTPError, KeyError, ValidationError, ValueError) as e:
            last_error = e
            log.warning("LLM attempt %d failed: %s", attempts, str(e)[:300])
    raise LLMError(f"Model call failed: {last_error}")
