"""Model-agnostic LLM client for Quant OS.

Default provider: Ollama (http://localhost:11434) running a local model.
Escape hatch: set QUANTOS_LLM_PROVIDER to "openai" or "anthropic" to use a
hosted model without changing any calling code.

Only one public function: `chat_json`. It always returns a parsed dict and
guarantees the result is valid JSON, retrying with the parse error fed back
to the model up to `max_retries` times. No abstractions, no frameworks.

Every call is logged to out/runs/<run_id>.jsonl so compile runs are replayable:
provider, model, prompt-hash, latency, attempt, success, and parser-error
string are written one record per HTTP round-trip. This satisfies the
"reproducibility" mandate recorded in docs/CHANGELOG.md.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from threading import Lock
from uuid import uuid4


_RUN_LOG_DIR = Path("out/runs")
_RUN_ID = f"{datetime.now():%Y%m%dT%H%M%S}-{uuid4().hex[:8]}"
_LOG_LOCK = Lock()


def _log_call(record: dict) -> None:
    """Append one JSONL record to out/runs/<run_id>.jsonl. Best-effort."""
    try:
        _RUN_LOG_DIR.mkdir(parents=True, exist_ok=True)
        path = _RUN_LOG_DIR / f"{_RUN_ID}.jsonl"
        with _LOG_LOCK:
            with path.open("a", encoding="utf-8") as h:
                h.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        # Logging must never break a compile run.
        pass


def _hash_prompt(system: str, user: str) -> str:
    return hashlib.sha256(f"{system}\n\n{user}".encode("utf-8")).hexdigest()[:16]


def current_run_id() -> str:
    """Exposes the active run id so callers (compiler, scripts) can cite it
    in provenance sidecars and CI artefact names."""
    return _RUN_ID


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    model: str
    base_url: str
    api_key: str | None
    temperature: float
    max_retries: int

    @classmethod
    def from_env(cls) -> "LLMConfig":
        provider = os.getenv("QUANTOS_LLM_PROVIDER", "ollama").strip().lower()
        retries = int(os.getenv("QUANTOS_LLM_MAX_RETRIES", "3"))
        temperature = float(os.getenv("QUANTOS_LLM_TEMPERATURE", "0.2"))

        if provider == "ollama":
            return cls(
                provider="ollama",
                model=os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct"),
                base_url=os.getenv("OLLAMA_HOST", "http://localhost:11434"),
                api_key=None,
                temperature=temperature,
                max_retries=retries,
            )
        if provider == "openai":
            return cls(
                provider="openai",
                model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
                api_key=os.getenv("OPENAI_API_KEY"),
                temperature=temperature,
                max_retries=retries,
            )
        if provider == "anthropic":
            return cls(
                provider="anthropic",
                model=os.getenv("ANTHROPIC_MODEL", "claude-3-5-haiku-latest"),
                base_url=os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com"),
                api_key=os.getenv("ANTHROPIC_API_KEY"),
                temperature=temperature,
                max_retries=retries,
            )
        raise ValueError(f"Unknown QUANTOS_LLM_PROVIDER: {provider!r}")


def _post_ollama(cfg: LLMConfig, system: str, user: str) -> str:
    import httpx

    payload = {
        "model": cfg.model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "stream": False,
        "format": "json",
        "options": {"temperature": cfg.temperature},
    }
    with httpx.Client(timeout=120.0) as client:
        resp = client.post(f"{cfg.base_url}/api/chat", json=payload)
        resp.raise_for_status()
        data = resp.json()
    return data["message"]["content"]


def _post_openai(cfg: LLMConfig, system: str, user: str) -> str:
    import httpx

    if not cfg.api_key:
        raise RuntimeError("OPENAI_API_KEY is not set")
    payload = {
        "model": cfg.model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": cfg.temperature,
        "response_format": {"type": "json_object"},
    }
    headers = {"Authorization": f"Bearer {cfg.api_key}"}
    with httpx.Client(timeout=120.0) as client:
        resp = client.post(
            f"{cfg.base_url}/chat/completions",
            json=payload,
            headers=headers,
        )
        resp.raise_for_status()
        data = resp.json()
    return data["choices"][0]["message"]["content"]


def _post_anthropic(cfg: LLMConfig, system: str, user: str) -> str:
    import httpx

    if not cfg.api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not set")
    payload = {
        "model": cfg.model,
        "max_tokens": 4096,
        "system": system,
        "messages": [{"role": "user", "content": user}],
        "temperature": cfg.temperature,
    }
    headers = {
        "x-api-key": cfg.api_key,
        "anthropic-version": "2023-06-01",
    }
    with httpx.Client(timeout=120.0) as client:
        resp = client.post(
            f"{cfg.base_url}/v1/messages",
            json=payload,
            headers=headers,
        )
        resp.raise_for_status()
        data = resp.json()
    return data["content"][0]["text"]


_PROVIDER_DISPATCH = {
    "ollama": _post_ollama,
    "openai": _post_openai,
    "anthropic": _post_anthropic,
}


class LLMJSONError(RuntimeError):
    """Raised when the model cannot produce valid JSON after max_retries."""


def _user_with_schema(user: str, schema_hint: str) -> str:
    return (
        f"{user}\n\n"
        "Respond with ONE JSON object and nothing else. Do not wrap it in "
        "markdown fences. Do not add commentary before or after. The object "
        f"must conform to this schema:\n\n{schema_hint}"
    )


def chat_json(system: str, user: str, schema_hint: str) -> dict:
    """Send system + user to the configured LLM, return parsed JSON dict.

    Retries with the parser error fed back into the conversation so the model
    can self-correct. Raises LLMJSONError if it still fails after max_retries.
    """
    cfg = LLMConfig.from_env()
    post = _PROVIDER_DISPATCH[cfg.provider]
    enriched_user = _user_with_schema(user, schema_hint)
    prompt_hash = _hash_prompt(system, enriched_user)
    started_overall = time.perf_counter()

    def _log(attempt: int, kind: str, latency_ms: float | None, *,
             raw: str = "", error: str = "", success: bool = False) -> None:
        _log_call({
            "run_id": _RUN_ID,
            "ts": datetime.now().isoformat(timespec="seconds"),
            "provider": cfg.provider,
            "model": cfg.model,
            "prompt_hash": prompt_hash,
            "attempt": attempt,
            "kind": kind,
            "latency_ms": int(latency_ms) if latency_ms is not None else None,
            "success": success,
            "raw_chars": len(raw),
            "error": error,
            "schema_hint_len": len(schema_hint),
            "overall_ms_so_far": int((time.perf_counter() - started_overall) * 1000.0),
        })

    raw = ""
    last_error = "no attempt made"
    for attempt in range(1, cfg.max_retries + 1):
        if attempt == 1:
            current_user = enriched_user
        else:
            current_user = (
                enriched_user
                + f"\n\nPREVIOUS ATTEMPT FAILED:\n{last_error}\n\n"
                "Try again. Emit only valid JSON."
            )
        t0 = time.perf_counter()
        try:
            raw = post(cfg, system, current_user)
            latency_ms = (time.perf_counter() - t0) * 1000.0
            parsed = json.loads(raw)
            _log(attempt, "parse_ok", latency_ms, raw=raw, success=True)
            return parsed
        except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
            latency_ms = (time.perf_counter() - t0) * 1000.0
            last_error = f"{type(exc).__name__}: {exc}"
            _log(attempt, "parse_fail", latency_ms, raw=raw, error=last_error)
            continue
        except Exception as exc:
            latency_ms = (time.perf_counter() - t0) * 1000.0
            _log(attempt, "http_fail", latency_ms, raw=raw, error=str(exc))
            raise RuntimeError(
                f"LLM provider {cfg.provider} ({cfg.model}) request failed: {exc}"
            ) from exc

    raise LLMJSONError(
        f"Provider {cfg.provider} model {cfg.model} failed to emit valid JSON "
        f"after {cfg.max_retries} attempts. Last error: {last_error}. "
        f"Final raw output:\n{raw[:1000]}"
    )


def is_available() -> bool:
    """Cheap probe used by the CLI to give a helpful error if no provider is up."""
    cfg = LLMConfig.from_env()
    if cfg.provider in ("openai", "anthropic"):
        return bool(cfg.api_key)
    # ollama
    import httpx

    try:
        with httpx.Client(timeout=3.0) as client:
            r = client.get(f"{cfg.base_url}/api/tags")
            return r.status_code == 200
    except Exception:
        return False
