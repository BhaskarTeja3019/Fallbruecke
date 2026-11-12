"""
Client for any OpenAI-compatible Chat Completions API.

Free options (set in .env):
  Ollama on your own computer (nothing leaves it):
      AI_PROVIDER=llm  AI_BASE_URL=http://localhost:11434/v1  AI_MODEL=qwen2.5:7b
  Mistral AI, free "Experiment" plan (EU company):
      AI_PROVIDER=llm  AI_BASE_URL=https://api.mistral.ai/v1  AI_MODEL=mistral-small-latest  AI_API_KEY=...

Only pseudonymised text is sent. Answers are parsed as JSON and validated field by field;
anything unexpected is dropped, never trusted.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

import httpx
from django.conf import settings


class LlmError(RuntimeError):
    pass


@dataclass
class LlmConfig:
    base_url: str
    model: str
    api_key: str | None
    timeout: int

    @property
    def is_local(self) -> bool:
        # Compare the exact host name: "localhost.example.com" must not count as local.
        from urllib.parse import urlsplit

        host = (urlsplit(self.base_url).hostname or "").lower()
        return host in {"localhost", "127.0.0.1", "::1", "host.docker.internal"}


def llm_config() -> LlmConfig:
    return LlmConfig(settings.AI_BASE_URL, settings.AI_MODEL, settings.AI_API_KEY, settings.AI_TIMEOUT_SECONDS)


def llm_enabled() -> bool:
    return settings.AI_PROVIDER == "llm"


# Tests replace this with an httpx.MockTransport.
_transport: httpx.BaseTransport | None = None


def remote_allowed(cfg: LlmConfig) -> tuple[bool, str]:
    """Cloud AI only when switched on, over https, and to an allow-listed (EU) host."""
    if cfg.is_local:
        return True, "local"
    from urllib.parse import urlparse

    host = (urlparse(cfg.base_url).hostname or "").lower()
    if not settings.AI_ALLOW_REMOTE:
        return False, "Cloud AI is switched off (AI_ALLOW_REMOTE=false). Use a local model or switch it on in .env."
    if not cfg.base_url.startswith("https://"):
        return False, "Remote AI services must use https."
    if host not in settings.AI_REMOTE_HOSTS:
        return False, f"{host} is not on the allowed list (AI_REMOTE_HOSTS)."
    return True, "remote"


def chat_completion(cfg: LlmConfig, messages: list[dict], json_mode: bool = True, max_tokens: int = 1200) -> str:
    ok, why = remote_allowed(cfg)
    if not ok:
        raise LlmError(why)
    headers = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"
    body = {"model": cfg.model, "messages": messages, "temperature": 0.1, "max_tokens": max_tokens}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    try:
        with httpx.Client(timeout=cfg.timeout, transport=_transport, follow_redirects=False) as client:
            res = client.post(f"{cfg.base_url}/chat/completions", headers=headers, json=body)
    except httpx.TimeoutException as exc:
        raise LlmError(f"The AI service did not answer within {cfg.timeout} s.") from exc
    except httpx.HTTPError as exc:
        raise LlmError(f"Cannot reach the AI service at {cfg.base_url}. Is it running?") from exc
    if res.status_code >= 400:
        # Never echo the request (it contains case text); the error body is short and from the provider.
        raise LlmError(f"The AI service answered {res.status_code}: {res.text[:160]}")
    try:
        content = res.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise LlmError("The AI service returned an unexpected answer.") from exc
    if not content:
        raise LlmError("The AI service returned an empty answer.")
    return content


def extract_json(text: str) -> dict:
    text = (text or "").strip()
    for candidate in (text, *re.findall(r"```(?:json)?\s*([\s\S]*?)```", text)):
        try:
            value = json.loads(candidate)
            if isinstance(value, dict):
                return value
        except ValueError:
            pass
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        try:
            value = json.loads(text[start: end + 1])
            if isinstance(value, dict):
                return value
        except ValueError:
            pass
    raise LlmError("The AI did not return valid JSON.")


def ollama_models() -> dict:
    """Models installed in a local Ollama (empty for other providers)."""
    cfg = llm_config()
    if not cfg.is_local:
        return {"ok": None, "models": []}
    base = cfg.base_url[:-3] if cfg.base_url.endswith("/v1") else cfg.base_url
    try:
        with httpx.Client(timeout=5, transport=_transport) as client:
            res = client.get(f"{base}/api/tags")
        res.raise_for_status()
        models = [m.get("name", "") for m in res.json().get("models", [])]
        return {"ok": True, "models": models, "has_model": any(m.split(":")[0] == cfg.model.split(":")[0] and (":" not in cfg.model or m == cfg.model) for m in models)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "models": [], "error": f"Ollama is not reachable at {base}. Is it running? ({type(exc).__name__})"}


def ping() -> dict:
    cfg = llm_config()
    started = time.monotonic()
    try:
        chat_completion(LlmConfig(cfg.base_url, cfg.model, cfg.api_key, min(cfg.timeout, 60)),
                        [{"role": "user", "content": "Reply with the single word: ok"}], json_mode=False, max_tokens=5)
        return {"ok": True, "model": cfg.model, "base_url": cfg.base_url, "ms": int((time.monotonic() - started) * 1000)}
    except LlmError as exc:
        return {"ok": False, "model": cfg.model, "base_url": cfg.base_url, "ms": int((time.monotonic() - started) * 1000), "error": str(exc)}


# ---------- Output validation ----------

def _s(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _list(value, limit_items: int = 6, limit_chars: int = 300) -> list[str]:
    if not isinstance(value, list):
        return []
    out = [_s(v, limit_chars) for v in value if isinstance(v, (str, int, float)) and str(v).strip()]
    return out[:limit_items]


_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _iso_or_none(value) -> str | None:
    v = _s(value, 10)
    return v if _ISO.match(v) else None


def validate_output(raw: dict, allowed_case_types: set[str]) -> dict:
    summary = _s(raw.get("summary"), 2500)
    if not summary:
        raise LlmError("The AI answer had no summary.")
    candidates = []
    for c in raw.get("case_types") or []:
        if not isinstance(c, dict):
            continue
        cid = _s(c.get("id"), 60)
        if cid not in allowed_case_types or any(x["case_type"] == cid for x in candidates):
            continue  # unknown or duplicate category -> dropped, never invented
        try:
            conf = max(0.0, min(1.0, float(c.get("confidence", 0))))
        except (TypeError, ValueError):
            conf = 0.0
        candidates.append({"case_type": cid, "confidence": round(conf, 2), "evidence": _list(c.get("evidence"), 2, 200), "source": "ai"})
    docs = raw.get("document_facts") if isinstance(raw.get("document_facts"), dict) else {}
    timeline = []
    for t in raw.get("timeline") or []:
        if isinstance(t, dict) and _s(t.get("event"), 200):
            timeline.append({"date": _iso_or_none(t.get("date")) or "unknown", "event": _s(t.get("event"), 200), "source": _s(t.get("source") or "stated by you", 80)})
    return {
        "candidates": candidates[:2],
        "document_facts": {
            "letter_date": _iso_or_none(docs.get("letter_date")),
            "end_date": _iso_or_none(docs.get("end_date")),
            "effective_date": _iso_or_none(docs.get("effective_date")),
            "sender": _s(docs.get("sender"), 120) or None,
        },
        "summary": summary,
        "timeline": timeline[:12],
        "missing_documents": _list(raw.get("missing_documents")),
        "facts_to_clarify": _list(raw.get("facts_to_clarify")),
        "questions_for_lawyer": _list(raw.get("questions_for_lawyer")),
        "flags": _list(raw.get("flags")),
        "citations": _list(raw.get("citations"), 8, 40),
    }
