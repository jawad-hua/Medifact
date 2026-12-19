"""Multi-provider AI abstraction with task-specific models, failover and metadata-only logging.

Providers:
  * Groq   (primary when GROQ_API_KEY is configured)
  * Gemini (automatic backup when Groq is unavailable or its quota is exhausted)
  * MockLLM (explicit, clearly labelled development/demo mode via AI_MODE=mock)

Tasks (separate model configuration with fallbacks):
  * reasoning - extraction, structured clinical JSON, clinician briefs
  * fast      - patient assistant answers
  * vision    - reading images / scanned PDFs

Logging stores only provider, model, task, prompt name, token counts, latency and
status. Patient text, prompts and completions are NEVER written to llm_logs.
"""
from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass, field
from typing import Any, Optional

import httpx
from sqlalchemy.orm import Session

from ..config import settings

GROQ = "groq"
GEMINI = "gemini"
MOCK = "mockllm"


@dataclass
class AIResult:
    text: str = ""
    provider: Optional[str] = None
    model: Optional[str] = None
    task: str = "fast"
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    latency_ms: int = 0
    status: str = "ok"  # ok / error / no_provider
    error_type: Optional[str] = None
    attempts: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status == "ok" and bool(self.text)

    def meta(self) -> dict:
        return {
            "provider": self.provider,
            "model": self.model,
            "task": self.task,
            "latency_ms": self.latency_ms,
            "status": self.status,
            "error_type": self.error_type,
            "providers_tried": [a.get("provider") for a in self.attempts],
            "used_fallback": len(self.attempts) > 1,
        }


def groq_configured() -> bool:
    return bool(settings.groq_api_key)


def gemini_configured() -> bool:
    return bool(settings.gemini_api_key)


def mock_enabled() -> bool:
    return bool(settings.mock_ai_enabled)


def primary_provider() -> Optional[str]:
    if mock_enabled():
        return MOCK
    if groq_configured():
        return GROQ
    if gemini_configured():
        return GEMINI
    return None


def provider_chain() -> list[str]:
    """Ordered providers to try for a task."""
    if mock_enabled():
        return [MOCK]
    chain: list[str] = []
    if groq_configured():
        chain.append(GROQ)
    if gemini_configured():
        chain.append(GEMINI)
    return chain


def ai_available() -> bool:
    return bool(provider_chain())


def task_model(provider: str, task: str) -> str:
    if provider == GROQ:
        if task == "reasoning":
            return settings.groq_reasoning_model
        if task == "vision":
            return settings.groq_vision_model
        return settings.groq_fast_model
    if provider == GEMINI:
        if task == "reasoning":
            return settings.gemini_reasoning_model
        if task == "vision":
            return settings.gemini_vision_model
        return settings.gemini_fast_model
    return f"mockllm-{task}"


def task_configuration() -> dict:
    return {
        "reasoning": {
            "groq": settings.groq_reasoning_model,
            "gemini": settings.gemini_reasoning_model,
            "mock": "mockllm-reasoning",
        },
        "fast": {
            "groq": settings.groq_fast_model,
            "gemini": settings.gemini_fast_model,
            "mock": "mockllm-fast",
        },
        "vision": {
            "groq": settings.groq_vision_model,
            "gemini": settings.gemini_vision_model,
            "mock": "mockllm-vision",
        },
    }


def ai_status() -> dict:
    if mock_enabled():
        mode = "mockllm"
    elif groq_configured():
        mode = "groq"
    elif gemini_configured():
        mode = "gemini"
    else:
        mode = "local_retrieval"
    return {
        "ai_mode": mode,
        "configured_mode": settings.ai_mode,
        "mock_llm_enabled": mock_enabled(),
        "groq_enabled": groq_configured(),
        "gemini_enabled": gemini_configured(),
        "provider_chain": provider_chain(),
        "models": task_configuration(),
        "failover": "Groq -> Gemini -> deterministic fallback" if not mock_enabled() else "MockLLM (development mode)",
    }


def _write_log(
    db: Optional[Session],
    *,
    provider: Optional[str],
    model: Optional[str],
    task: str,
    prompt_name: str,
    user_id: Optional[str],
    result: AIResult,
    status: str,
    error_type: Optional[str] = None,
) -> None:
    if db is None:
        return
    try:
        from ..models import LLMLog

        db.add(LLMLog(
            provider=(provider or "none")[:30], model=(model or "")[:120] or None, task=task[:30],
            prompt_name=(prompt_name or "unknown")[:80], user_id=user_id,
            input_tokens=result.input_tokens, output_tokens=result.output_tokens,
            total_tokens=result.total_tokens, latency_ms=result.latency_ms,
            status=status, error_type=(error_type or "")[:80] or None,
        ))
        db.flush()
    except Exception:
        # Logging must never break a medical-record workflow.
        pass


def _classify_error(exc: Exception) -> str:
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    status_code = getattr(exc, "status_code", None)
    if status_code in (429, 402) or "rate limit" in text or "quota" in text or "429" in text or "resource_exhausted" in text:
        return "quota_exhausted"
    if "timeout" in name or "timed out" in text or "timeout" in text:
        return "timeout"
    if status_code in (401, 403) or "invalid api key" in text or "unauthorized" in text or "authentication" in text:
        return "auth_error"
    return type(exc).__name__[:80]


def _groq_call(task: str, system: str, user: str, *, json_mode: bool, images: list[bytes] | None,
               max_tokens: int | None) -> AIResult:
    model = task_model(GROQ, task)
    started = time.time()
    res = AIResult(task=task, provider=GROQ, model=model)
    try:
        from groq import Groq

        client = Groq(api_key=settings.groq_api_key, timeout=settings.groq_timeout_seconds)
        if images:
            content: list[dict] = [{"type": "text", "text": system + "\n\n" + user}]
            for image_bytes in images[:3]:
                encoded = base64.b64encode(image_bytes).decode("ascii")
                content.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
                })
            messages = [{"role": "user", "content": content}]
        else:
            messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        kwargs: dict[str, Any] = {
            "model": model, "messages": messages, "temperature": 0 if json_mode else 0.1,
            "max_completion_tokens": max_tokens or (4096 if images or json_mode else 1600),
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        resp = client.chat.completions.create(**kwargs)
        res.text = (resp.choices[0].message.content or "").strip()
        usage = getattr(resp, "usage", None)
        if usage is not None:
            res.input_tokens = getattr(usage, "prompt_tokens", None)
            res.output_tokens = getattr(usage, "completion_tokens", None)
            res.total_tokens = getattr(usage, "total_tokens", None)
        res.status = "ok" if res.text else "error"
        res.error_type = None if res.text else "empty_response"
    except Exception as exc:
        res.status = "error"
        res.error_type = _classify_error(exc)
    res.latency_ms = int((time.time() - started) * 1000)
    return res


def _gemini_call(task: str, system: str, user: str, *, json_mode: bool, images: list[bytes] | None,
                 max_tokens: int | None) -> AIResult:
    model = task_model(GEMINI, task)
    started = time.time()
    res = AIResult(task=task, provider=GEMINI, model=model)
    try:
        parts: list[dict] = [{"text": user}]
        for image_bytes in images[:3]:
            parts.append({
                "inline_data": {
                    "mime_type": "image/jpeg",
                    "data": base64.b64encode(image_bytes).decode("ascii"),
                }
            })
        generation_config: dict[str, Any] = {
            "temperature": 0 if json_mode else 0.1,
            "maxOutputTokens": max_tokens or (4096 if images or json_mode else 1600),
        }
        if json_mode:
            generation_config["responseMimeType"] = "application/json"
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": generation_config,
        }
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        resp = httpx.post(url, params={"key": settings.gemini_api_key}, json=body,
                          timeout=settings.gemini_timeout_seconds)
        if resp.status_code >= 400:
            err_text = resp.text.lower()
            if resp.status_code == 429 or "quota" in err_text or "resource_exhausted" in err_text:
                res.error_type = "quota_exhausted"
            elif resp.status_code in (401, 403):
                res.error_type = "auth_error"
            else:
                res.error_type = f"http_{resp.status_code}"
            res.status = "error"
        else:
            data = resp.json()
            candidates = data.get("candidates") or []
            texts: list[str] = []
            if candidates:
                for part in ((candidates[0].get("content") or {}).get("parts") or []):
                    if isinstance(part, dict) and part.get("text"):
                        texts.append(part["text"])
            res.text = "".join(texts).strip()
            usage = data.get("usageMetadata") or {}
            res.input_tokens = usage.get("promptTokenCount")
            res.output_tokens = usage.get("candidatesTokenCount")
            res.total_tokens = usage.get("totalTokenCount")
            res.status = "ok" if res.text else "error"
            if not res.text:
                res.error_type = "empty_response"
    except Exception as exc:
        res.status = "error"
        res.error_type = _classify_error(exc)
    res.latency_ms = int((time.time() - started) * 1000)
    return res


def _mock_call(task: str, system: str, user: str, *, json_mode: bool, images: list[bytes] | None,
               max_tokens: int | None) -> AIResult:
    started = time.time()
    model = task_model(MOCK, task)
    # Explicitly labelled demo output. Contains no invented clinical facts.
    if json_mode:
        text = json.dumps({
            "mockllm": True,
            "note": "MockLLM development mode. Deterministic parsers provide the structured fields.",
        })
    else:
        text = "[MockLLM development mode — no real AI model was called. The answer below is from deterministic record retrieval.]"
    res = AIResult(text=text, provider=MOCK, model=model, task=task, status="ok",
                   input_tokens=max(1, len(user) // 4), output_tokens=max(1, len(text) // 4),
                   total_tokens=max(1, len(user) // 4) + max(1, len(text) // 4))
    res.latency_ms = max(1, int((time.time() - started) * 1000))
    return res


def generate(
    task: str,
    system: str,
    user: str,
    *,
    json_mode: bool = False,
    images: list[bytes] | None = None,
    max_tokens: int | None = None,
    prompt_name: str = "unknown",
    db: Optional[Session] = None,
    user_id: Optional[str] = None,
) -> AIResult:
    """Generate text with automatic provider failover.

    Returns an AIResult. When no provider is configured (or all fail), status is
    'no_provider'/'error' and callers must use their deterministic fallback.
    """
    task = task if task in ("reasoning", "fast", "vision") else "fast"
    chain = provider_chain()
    started = time.time()
    if not chain:
        result = AIResult(task=task, status="no_provider", error_type="no_provider", latency_ms=0)
        _write_log(db, provider=None, model=None, task=task, prompt_name=prompt_name, user_id=user_id,
                   result=result, status="no_provider", error_type="no_provider")
        return result

    attempts: list[dict] = []
    last: Optional[AIResult] = None
    for provider in chain:
        if provider == GROQ:
            attempt = _groq_call(task, system, user, json_mode=json_mode, images=images, max_tokens=max_tokens)
        elif provider == GEMINI:
            attempt = _gemini_call(task, system, user, json_mode=json_mode, images=images, max_tokens=max_tokens)
        else:
            attempt = _mock_call(task, system, user, json_mode=json_mode, images=images, max_tokens=max_tokens)
        attempts.append({"provider": provider, "model": attempt.model, "status": attempt.status,
                         "error_type": attempt.error_type, "latency_ms": attempt.latency_ms})
        _write_log(db, provider=provider, model=attempt.model, task=task, prompt_name=prompt_name,
                   user_id=user_id, result=attempt, status="ok" if attempt.ok else "error",
                   error_type=attempt.error_type)
        last = attempt
        if attempt.ok:
            attempt.attempts = attempts
            if len(attempts) > 1:
                attempt.meta_extra = {"failover": True}
            return attempt
        if provider == MOCK:
            break
    result = last or AIResult(task=task, status="error", error_type="no_provider")
    result.attempts = attempts
    result.latency_ms = int((time.time() - started) * 1000)
    result.status = "error"
    return result
