"""Model calls (local Ollama or the Claude Code CLI) with JSON-schema constrained output, validated by pydantic."""
from __future__ import annotations

import copy
import json
import logging
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from .config import CFG

log = logging.getLogger("recipehub.llm")
T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


_LABELS = {"ollama": "Ollama", "claude": "Claude", "codex": "Codex", "agy": "Antigravity"}


def _reason(error: Exception) -> str:
    """A short reason without the command line (it holds the prompt)."""
    if isinstance(error, subprocess.TimeoutExpired):
        return f"timed out after {error.timeout:g}s"
    if isinstance(error, subprocess.SubprocessError):
        return "the command failed"
    return str(error)


def _named(backend: str, error: Exception | None) -> str:
    label = _LABELS[backend]
    reason = _reason(error).strip() if error is not None else "failed"
    if reason.lower().startswith(label.lower()):
        reason = reason[len(label):].lstrip(": ").strip() or "failed"
    return f"{label}: {reason[:300]}"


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


def chat_json(
    model_cls: type[T], system: str, user: str, temperature: float = 0.2, retries: int = 2,
    *, backend: str, think: bool | None = None, model: str | None = None,
    timeout: float | None = None,
) -> T:
    schema = _inline_refs(model_cls.model_json_schema())
    if backend not in _LABELS:
        raise ValueError(f"Unknown model backend: {backend!r}")
    last_error: Exception | None = None
    for attempt in range(1, retries + 2):
        try:
            if backend == "claude":
                result = _claude(schema, system, user, temperature, model=model, timeout=timeout)
            elif backend == "codex":
                result = _codex(schema, system, user, timeout, model=model)
            elif backend == "agy":
                result = _agy(schema, system, user, timeout, model=model)
            else:
                result = _ollama(schema, system, user, temperature, think, model=model, timeout=timeout)
            return model_cls.model_validate(result)
        except (LLMError, httpx.HTTPError, KeyError, ValidationError, ValueError, OSError, subprocess.SubprocessError) as e:
            last_error = e
            log.warning("LLM attempt %d failed (%s): %s", attempt, backend, _reason(e)[:300])
    raise LLMError(_named(backend, last_error))


def _ollama(schema: dict, system: str, user: str, temperature: float, think: bool | None = None,
            *, model: str | None = None, timeout: float | None = None) -> dict:
    payload = {
        "model": model or CFG.model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "format": schema,
        "stream": False,
        "options": {"temperature": temperature, "num_ctx": CFG.num_ctx},
    }
    think = CFG.think if think is None else think
    if think is not None:
        payload["think"] = think
    r = httpx.post(f"{CFG.ollama_url}/api/chat", json=payload, timeout=timeout or CFG.timeout)
    if r.status_code == 400 and "think" in r.text.lower() and "think" in payload:
        payload.pop("think")  # model has no thinking switch
        r = httpx.post(f"{CFG.ollama_url}/api/chat", json=payload, timeout=timeout or CFG.timeout)
    r.raise_for_status()
    return json.loads(r.json()["message"]["content"])


# Claude Code in print mode, signed in with the user's subscription. Isolated from the user's
# settings, hooks, MCP servers, skills and tools: it only answers with JSON matching the schema.
# (--bare would isolate too, but it does not use the subscription login.)
_CLAUDE_CWD = CFG.state_file.parent / "claude-cwd"


def _claude(schema: dict, system: str, user: str, temperature: float, *, model: str | None = None,
            timeout: float | None = None) -> dict:
    _CLAUDE_CWD.mkdir(parents=True, exist_ok=True)
    cmd = [
        CFG.claude_bin, "-p",
        "--model", model or CFG.claude_model,
        "--system-prompt", system,
        "--json-schema", json.dumps(schema),
        "--output-format", "json",
        "--tools", "",
        "--setting-sources", "",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--no-session-persistence",
    ]
    proc = subprocess.run(cmd, input=user, capture_output=True, text=True, cwd=_CLAUDE_CWD,
                          timeout=timeout or CFG.timeout)
    try:
        out = json.loads(proc.stdout)
    except ValueError:
        raise LLMError(f"claude exited {proc.returncode}: {(proc.stderr or proc.stdout).strip()[:300]}")
    if out.get("is_error") or out.get("structured_output") is None:
        raise LLMError(f"claude: {str(out.get('result') or out.get('subtype'))[:300]}")
    return out["structured_output"]


def _codex(schema: dict, system: str, user: str, timeout: float | None, *, model: str | None = None) -> dict:
    def enforce_strict(node):
        if isinstance(node, dict):
            node.pop("default", None)
            if node.get("type") == "object":
                node["additionalProperties"] = False
                properties = node.get("properties", {})
                node["required"] = list(properties)
                for field in properties.values():
                    enforce_strict(field)
            for key in ("items", "anyOf", "allOf", "oneOf"):
                if key in node:
                    enforce_strict(node[key])
        elif isinstance(node, list):
            for value in node:
                enforce_strict(value)

    schema = copy.deepcopy(schema)
    enforce_strict(schema)
    with TemporaryDirectory(prefix="recipehub-review-") as directory:
        schema_path = Path(directory) / "schema.json"
        result_path = Path(directory) / "result.json"
        schema_path.write_text(json.dumps(schema), encoding="utf-8")
        cmd = [
            CFG.codex_bin, "exec", "--ephemeral", "--ignore-user-config", "--ignore-rules",
            "--model", model or CFG.codex_model, "-c", f"model_reasoning_effort={json.dumps(CFG.codex_reasoning_effort)}",
            "--skip-git-repo-check", "--sandbox", "read-only", "--disable", "shell_tool",
            "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
            "--output-schema", str(schema_path), "--output-last-message", str(result_path), "-",
        ]
        proc = subprocess.run(cmd, input=f"{system}\n\n{user}", capture_output=True, text=True, cwd=directory,
                              timeout=timeout or CFG.timeout)
        if proc.returncode:
            raise LLMError(f"Codex exited {proc.returncode}: {proc.stderr.strip()[-300:]}")
        return json.loads(result_path.read_text(encoding="utf-8"))


def _agy(schema: dict, system: str, user: str, timeout: float | None, *, model: str | None = None) -> dict:
    permissions = {key: [] for key in ("allow", "ask")}
    permissions["deny"] = [f"{action}(*)" for action in (
        "read_file", "write_file", "read_url", "execute_url", "command", "mcp",
    )]
    with TemporaryDirectory(prefix="recipehub-review-") as directory:
        cmd = [
            CFG.agy_bin, "--mode", "plan", "--sandbox", "--disable-slash-commands",
            "--model", model or CFG.agy_model,
            "--settings", json.dumps({"toolPermission": "strict", "permissions": permissions}),
            "--input-format", "stream-json", "--output-format", "stream-json",
            "--json-schema", json.dumps(schema),
        ]
        prompt = json.dumps({"event": "user", "message": {"content": f"{system}\n\n{user}"}}) + "\n"
        proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=directory,
                              timeout=timeout or CFG.timeout)
        for line in reversed(proc.stdout.splitlines()):
            if not line.startswith("{"):
                continue
            event = json.loads(line)
            if event.get("event") == "result":
                out = event["result"]
                if not proc.returncode and out.get("status") == "SUCCESS" and "structured_output" in out:
                    return out["structured_output"]
                raise LLMError(f"Antigravity: {str(out.get('error') or out.get('status'))[:300]}")
        raise LLMError(f"Antigravity returned no result: {(proc.stderr or proc.stdout).strip()[-300:]}")
