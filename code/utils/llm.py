"""Vision-LLM client: Gemini (primary) with Hugging Face fallback.

Handles caching, rate-limit aware retries, daily-quota detection, image
downscaling, and call/token accounting used by the evaluation report.
"""
from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Any

from code.utils.io import project_root


class QuotaExhaustedError(RuntimeError):
    """Raised when the provider reports a daily / hard quota; retrying today is pointless."""


@dataclass
class UsageStats:
    api_calls: int = 0
    cache_hits: int = 0
    failures: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    images_sent: int = 0
    latency_seconds: float = 0.0
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "api_calls": self.api_calls,
            "cache_hits": self.cache_hits,
            "failures": self.failures,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "images_sent": self.images_sent,
            "latency_seconds": round(self.latency_seconds, 2),
            "avg_latency_seconds": round(self.latency_seconds / self.api_calls, 2) if self.api_calls else 0.0,
        }


STATS = UsageStats()
_LAST_CALL = [0.0]
_LOCK = threading.Lock()


def model_name() -> str:
    return os.getenv("GEMINI_MODEL", "gemini-2.5-flash")


def cache_enabled() -> bool:
    return os.getenv("LLM_CACHE", os.getenv("GEMINI_CACHE", "1")) != "0"


def cache_path(prompt: str, image_paths: list[Path]) -> Path:
    payload = {
        "model": model_name(),
        "prompt_sha": sha256(prompt.encode("utf-8")).hexdigest(),
        "images": [_file_digest(path) for path in image_paths],
    }
    digest = sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
    return project_root() / ".cache" / "vlm" / f"{digest}.json"


def review(prompt: str, image_paths: list[Path]) -> dict:
    """Return the parsed JSON answer of the vision model for prompt + images."""
    path = cache_path(prompt, image_paths)
    if cache_enabled() and path.exists():
        STATS.cache_hits += 1
        return json.loads(path.read_text(encoding="utf-8"))

    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    hf_token = os.getenv("HF_TOKEN")
    if not api_key and not hf_token:
        raise RuntimeError("Set GEMINI_API_KEY (or HF_TOKEN) in the environment or .env for visual review.")

    existing = [p for p in image_paths if p.exists()]
    images = [_prepare_image(p) for p in existing]
    labels = [f"[image_id: {p.stem}]" for p in existing]
    errors: list[str] = []
    if api_key:
        try:
            parsed = _call_gemini(api_key, prompt, images, labels)
            _write_cache(path, parsed)
            return parsed
        except QuotaExhaustedError as exc:
            errors.append(f"gemini: {exc}")
            if not hf_token:
                raise
        except Exception as exc:  # noqa: BLE001 - provider errors vary widely
            errors.append(f"gemini: {_short(exc)}")
    if hf_token:
        try:
            parsed = _call_hf(hf_token, prompt, images, labels)
            _write_cache(path, parsed)
            return parsed
        except Exception as exc:  # noqa: BLE001
            errors.append(f"hf: {_short(exc)}")
    STATS.failures += 1
    STATS.errors.append(" | ".join(errors))
    if any("quota" in e.lower() for e in errors) and all(("quota" in e.lower() or e.startswith("hf")) for e in errors):
        raise QuotaExhaustedError(" | ".join(errors))
    raise RuntimeError(" | ".join(errors))


# --------------------------------------------------------------------------- providers


def _call_gemini(api_key: str, prompt: str, images: list[tuple[str, bytes]], labels: list[str]) -> dict:
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        import google.generativeai as genai

    genai.configure(api_key=api_key)
    model = genai.GenerativeModel(
        model_name(),
        generation_config={"temperature": 0, "response_mime_type": "application/json"},
    )
    parts: list[Any] = [prompt]
    for label, (mime, data) in zip(labels, images):
        parts.append(label)
        parts.append({"mime_type": mime, "data": data})

    retries = int(os.getenv("GEMINI_RETRIES", "3"))
    delay = 4.0
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        _throttle()
        started = time.perf_counter()
        try:
            response = model.generate_content(parts, request_options={"timeout": float(os.getenv("LLM_TIMEOUT", "120"))})
            elapsed = time.perf_counter() - started
            usage = getattr(response, "usage_metadata", None)
            STATS.api_calls += 1
            STATS.images_sent += len(images)
            STATS.latency_seconds += elapsed
            if usage is not None:
                STATS.input_tokens += int(getattr(usage, "prompt_token_count", 0) or 0)
                STATS.output_tokens += int(getattr(usage, "candidates_token_count", 0) or 0)
            return loads_json(getattr(response, "text", "") or "{}")
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            message = str(exc)
            if _is_daily_quota(message):
                raise QuotaExhaustedError(_short(exc)) from exc
            if attempt == retries:
                break
            wait = _retry_after(message) or delay
            time.sleep(min(wait + 1.0, 90.0))
            delay *= 2
    raise RuntimeError(_short(last_error))


def _call_hf(token: str, prompt: str, images: list[tuple[str, bytes]], labels: list[str]) -> dict:
    from huggingface_hub import InferenceClient

    client = InferenceClient(api_key=token)
    content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    for label, (mime, data) in zip(labels, images):
        content.append({"type": "text", "text": label})
        encoded = base64.b64encode(data).decode("ascii")
        content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}})
    started = time.perf_counter()
    completion = client.chat.completions.create(
        model=os.getenv("HF_VISION_MODEL", "Qwen/Qwen2.5-VL-72B-Instruct"),
        messages=[{"role": "user", "content": content}],
        max_tokens=2048,
        temperature=0,
    )
    STATS.api_calls += 1
    STATS.images_sent += len(images)
    STATS.latency_seconds += time.perf_counter() - started
    usage = getattr(completion, "usage", None)
    if usage is not None:
        STATS.input_tokens += int(getattr(usage, "prompt_tokens", 0) or 0)
        STATS.output_tokens += int(getattr(usage, "completion_tokens", 0) or 0)
    return loads_json(completion.choices[0].message.content or "{}")


# --------------------------------------------------------------------------- helpers


def loads_json(text: str) -> dict:
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise
        value = json.loads(text[start : end + 1])
    if isinstance(value, list) and value and isinstance(value[0], dict):
        value = value[0]
    if not isinstance(value, dict):
        raise ValueError("Model did not return a JSON object")
    return value


def _prepare_image(path: Path) -> tuple[str, bytes]:
    """Downscale large images (saves tokens/latency); falls back to raw bytes."""
    max_side = int(os.getenv("LLM_MAX_IMAGE_SIDE", "1536"))
    raw = path.read_bytes()
    try:
        import cv2
        import numpy as np

        image = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is not None and max(image.shape[:2]) > max_side:
            scale = max_side / max(image.shape[:2])
            image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            ok, encoded = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
            if ok:
                return "image/jpeg", encoded.tobytes()
    except Exception:  # noqa: BLE001
        pass
    return _mime_type(path), raw


def _mime_type(path: Path) -> str:
    return {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }.get(path.suffix.lower(), "image/jpeg")


def _file_digest(path: Path) -> str:
    if not path.exists():
        return f"missing:{path.name}"
    return sha256(path.read_bytes()).hexdigest()


def _write_cache(path: Path, parsed: dict) -> None:
    if cache_enabled():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")


def _throttle() -> None:
    """Client-side RPM limiter (LLM_MIN_INTERVAL seconds between calls)."""
    interval = float(os.getenv("LLM_MIN_INTERVAL", "4"))
    with _LOCK:
        wait = _LAST_CALL[0] + interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _LAST_CALL[0] = time.monotonic()


def _is_daily_quota(message: str) -> bool:
    lowered = message.lower()
    compact = lowered.replace(" ", "").replace("_", "")
    return "perday" in compact


def _retry_after(message: str) -> float | None:
    match = re.search(r"retry in ([0-9.]+)s", message) or re.search(r"seconds:\s*([0-9]+)", message)
    return float(match.group(1)) if match else None


def _short(exc: Exception | None) -> str:
    return str(exc).splitlines()[0][:300] if exc else "unknown error"
