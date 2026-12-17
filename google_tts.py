"""Provedores Google TTS (Épico 7.5B) em REST direto — sem SDK pesado.

- Gemini (`v1beta/interactions`): atuação por `speech_metadata.style`, tags
  inline `<gasp>` etc. no texto verbatim, vozes prontas/personalizadas.
- Cloud TTS (`v1/text:synthesize`): Chirp 3 HD/Neural2/Studio/WaveNet por
  caracteres mensais com franquia gratuita e billing obrigatório.

Segurança: chaves só do ambiente (o `.env` local, se existir, é lido **pelo
programa** via `load_dotenv_local` com `setdefault` — nunca por agente/log).
Cache SHA-256 em `data/tts_cache/` antes de gastar cota; tetos em
`quota_manager.py`; `429` vira `GoogleQuotaError` tipado (minuto vs. diário).
"""

import base64
import hashlib
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
from scipy.io import wavfile

import quota_manager as qm

BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "data" / "tts_cache"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
CLOUD_URL = "https://texttospeech.googleapis.com/v1/text:synthesize"
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash-tts"
DEFAULT_CLOUD_VOICE = "pt-BR-Chirp3-HD-Charon"


class GoogleTTSUnavailable(RuntimeError):
    pass


class GoogleQuotaError(GoogleTTSUnavailable):
    def __init__(self, message: str, *, kind: str = "minute", retry_after_s: float | None = None,
                 next_attempt_at: str | None = None):
        super().__init__(message)
        self.kind = kind  # "minute" | "daily" | "cap"
        self.retry_after_s = retry_after_s
        self.next_attempt_at = next_attempt_at


def load_dotenv_local(path: Path | None = None) -> None:
    """Carrega `.env` local (setdefault) p/ o processo — a chave nunca é logada."""
    env_path = path or (BASE_DIR / ".env")
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def _cache_key(payload: dict) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def cache_get(key_payload: dict) -> Path | None:
    path = CACHE_DIR / f"{_cache_key(key_payload)}.wav"
    return path if path.exists() and path.stat().st_size > 100 else None


def cache_put(key_payload: dict, wav_bytes: bytes) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    dest = CACHE_DIR / f"{_cache_key(key_payload)}.wav"
    dest.write_bytes(wav_bytes)
    return dest


def _http_post_json(url: str, body: dict, headers: dict, timeout_s: float = 120.0):
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return resp.status, resp.read(), dict(resp.headers or {})
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers or {})


def _raise_for_quota(status: int, raw: bytes, provider: str) -> None:
    text = raw.decode("utf-8", "replace")
    if status != 429:
        raise GoogleTTSUnavailable(f"{provider} HTTP {status}: {text[:400]}")
    retry_s = None
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', text)
    if m:
        retry_s = float(m.group(1))
    lowered = text.lower()
    if any(token in lowered for token in ("per day", "daily", "rpd")):
        reset = qm.next_quota_reset()
        raise GoogleQuotaError(
            f"{provider}: cota diária esgotada (429) — retomar após {reset.isoformat()}",
            kind="daily", retry_after_s=retry_s, next_attempt_at=reset.isoformat(timespec="seconds"))
    raise GoogleQuotaError(
        f"{provider}: limite por minuto (429) — retry após {retry_s or 60}s",
        kind="minute", retry_after_s=retry_s or 60.0)


def _enabled() -> bool:
    return (os.environ.get("MECHA_GOOGLE_TTS_ENABLED") or "true").strip().lower() not in ("0", "false", "nao", "não")


def gemini_synth(text: str, out_wav: str | Path, *, voice: str = "Kore", style: str = "",
                 model: str = DEFAULT_GEMINI_MODEL, speaker: str | None = None,
                 timeout_s: float = 300.0) -> Path:
    load_dotenv_local()
    if not _enabled():
        raise GoogleTTSUnavailable("MECHA_GOOGLE_TTS_ENABLED=false no ambiente")
    api_key = os.environ.get("GEMINI_API_KEY") or ""
    if not api_key:
        raise GoogleTTSUnavailable("GEMINI_API_KEY ausente no ambiente (crie o .env local; ver .env.example)")
    payload_key = {"provider": "google_gemini_tts", "model": model, "voice": voice,
                   "style": style, "speaker": speaker, "text": text, "sample_rate": 24000}
    cached = cache_get(payload_key)
    if cached:
        return _copy_to(cached, Path(out_wav))
    ok, reason = qm.gemini_caps_ok("google_gemini_tts", bucket=model)
    if not ok:
        raise GoogleQuotaError(reason, kind="daily" if "RPD" in reason else "minute")
    annotation: dict = {}
    if speaker:
        annotation["speaker"] = speaker
    if style:
        annotation["style"] = style
    content = {"type": "text", "text": text}
    if annotation:
        content["annotations"] = [ {"type": "speech_metadata", **annotation} ]
    body = {
        "model": model,
        "input": [{"type": "user_input", "content": [content]}],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": voice}]},
    }
    qm.record("google_gemini_tts", bucket=model, chars=len(text))
    status, raw, _ = _http_post_json(GEMINI_URL, body, {"x-goog-api-key": api_key}, timeout_s)
    if status == 429:
        _raise_for_quota(status, raw, "Gemini TTS")
    if status != 200:
        raise GoogleTTSUnavailable(f"Gemini TTS HTTP {status}: {raw.decode('utf-8', 'replace')[:400]}")
    data = json.loads(raw.decode("utf-8", "replace"))
    audio_b64 = _last_audio_b64(data)
    if not audio_b64:
        raise GoogleTTSUnavailable(f"Gemini TTS sem bloco de áudio na resposta: {str(data)[:300]}")
    wav_bytes = base64.b64decode(audio_b64)
    cache_put(payload_key, wav_bytes)
    out = Path(out_wav)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(wav_bytes)
    return out


def _last_audio_b64(data: dict) -> str | None:
    found = None
    for step in data.get("steps") or []:
        for item in step.get("content") or []:
            if isinstance(item, dict) and item.get("type") == "audio" and item.get("data"):
                found = str(item["data"])
    return found


def _copy_to(src: Path, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(src.read_bytes())
    return dest


def chunk_text_bytes(text: str, max_bytes: int = 4500) -> list[str]:
    """Fatias por sentença respeitando o teto de bytes (Cloud: máx. 5.000/req)."""
    sentences = [s for s in re.split(r"(?<=[.!?\n])\s+", text.strip()) if s.strip()] or [text]
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        if len(sentence.encode("utf-8")) > max_bytes:  # sentença gigante: fatia dura por bytes
            if current:
                chunks.append(current)
                current = ""
            encoded = sentence.encode("utf-8")
            for i in range(0, len(encoded), max_bytes):
                chunks.append(encoded[i:i + max_bytes].decode("utf-8", "ignore"))
            continue
        trial = f"{current} {sentence}".strip()
        if current and len(trial.encode("utf-8")) > max_bytes:
            chunks.append(current)
            current = sentence
        else:
            current = trial
    if current:
        chunks.append(current)
    return chunks


def cloud_synth(text: str, out_wav: str | Path, *, voice_name: str = DEFAULT_CLOUD_VOICE,
                language: str = "pt-BR", timeout_s: float = 300.0) -> Path:
    load_dotenv_local()
    if not _enabled():
        raise GoogleTTSUnavailable("MECHA_GOOGLE_TTS_ENABLED=false no ambiente")
    api_key = os.environ.get("GOOGLE_CLOUD_TTS_API_KEY") or ""
    if not api_key:
        raise GoogleTTSUnavailable("GOOGLE_CLOUD_TTS_API_KEY ausente no ambiente (crie o .env local; ver .env.example)")
    chunks = chunk_text_bytes(text)
    bucket = qm.cloud_bucket_for_voice(voice_name)
    total_chars = sum(len(c) for c in chunks)
    ok, reason, _counts = qm.cloud_cap_ok(bucket, additional_chars=total_chars)
    if not ok:
        raise GoogleQuotaError(reason, kind="cap")
    payload_key = {"provider": "google_cloud_tts", "voice": voice_name,
                   "language": language, "text": text, "sample_rate": 24000}
    cached = cache_get(payload_key)
    if cached:
        return _copy_to(cached, Path(out_wav))
    segments: list[np.ndarray] = []
    sample_rate = 24000
    for chunk in chunks:
        body = {
            "input": {"text": chunk},
            "voice": {"languageCode": language, "name": voice_name},
            "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000},
        }
        qm.record("google_cloud_tts", bucket=bucket, chars=len(chunk))
        status, raw, _ = _http_post_json(CLOUD_URL, body, {"X-Goog-Api-Key": api_key}, timeout_s)
        if status == 429:
            _raise_for_quota(status, raw, "Cloud TTS")
        if status != 200:
            raise GoogleTTSUnavailable(f"Cloud TTS HTTP {status}: {raw.decode('utf-8', 'replace')[:400]}")
        data = json.loads(raw.decode("utf-8", "replace"))
        audio_b64 = str(data.get("audioContent") or "")
        if not audio_b64:
            raise GoogleTTSUnavailable("Cloud TTS sem audioContent na resposta")
        wav_bytes = base64.b64decode(audio_b64)
        import io

        sr, samples = wavfile.read(io.BytesIO(wav_bytes))
        sample_rate = int(sr)
        segments.append(samples.astype(np.int16))
    merged = _concat_crossfade(segments, sample_rate, fade_ms=10)
    out = Path(out_wav)
    out.parent.mkdir(parents=True, exist_ok=True)
    wavfile.write(str(out), sample_rate, merged)
    cache_put(payload_key, out.read_bytes())
    return out


def _concat_crossfade(segments: list[np.ndarray], sample_rate: int, fade_ms: int = 10) -> np.ndarray:
    if not segments:
        return np.zeros(0, dtype=np.int16)
    fade = max(0, int(sample_rate * fade_ms / 1000.0))
    merged = segments[0].astype(float)
    for seg in segments[1:]:
        seg_f = seg.astype(float)
        if fade and len(merged) >= fade and len(seg_f) >= fade:
            overlap = len(merged) - fade
            ramp = np.linspace(0.0, 1.0, fade)
            blended = merged[overlap:] * (1 - ramp) + seg_f[:fade] * ramp
            merged = np.concatenate([merged[:overlap], blended, seg_f[fade:]])
        else:
            merged = np.concatenate([merged, seg_f])
    return np.clip(merged, -32768, 32767).astype(np.int16)


def quota_status() -> dict:
    """Estado de cotas/chaves p/ API/MCP/UI — nomes e contadores, nunca valores de chave."""
    load_dotenv_local()
    cloud = {}
    for bucket, (env_name, default_cap) in qm.CLOUD_MONTHLY_CAPS.items():
        cloud[bucket] = {**qm.counts("google_cloud_tts", bucket),
                         "cap_chars_month": qm._cap_int(env_name, default_cap)}
    return {
        "has_gemini_key": bool(os.environ.get("GEMINI_API_KEY")),
        "has_cloud_key": bool(os.environ.get("GOOGLE_CLOUD_TTS_API_KEY")),
        "enabled": _enabled(),
        "gemini": {**qm.counts("google_gemini_tts", DEFAULT_GEMINI_MODEL),
                   "caps": {"max_rpd": qm._cap_int("GEMINI_TTS_MAX_RPD", 100),
                            "max_rpm": qm._cap_int("GEMINI_TTS_MAX_RPM", 10)}},
        "cloud": cloud,
    }


def synthesize_google(text: str, out_wav: str | Path, *, provider: str = "gemini",
                      voice: str = "", style: str = "", speaker: str | None = None,
                      model: str = "") -> Path:
    """Despacha p/ Gemini ou Cloud conforme `provider` (aliases aceitos)."""
    prov = (provider or "gemini").strip().lower().replace("_tts", "")
    if prov in ("gemini", "google-gemini", "google_gemini"):
        return gemini_synth(text, out_wav, voice=voice or "Kore", style=style,
                            model=model or DEFAULT_GEMINI_MODEL, speaker=speaker)
    if prov in ("google-cloud", "google_cloud", "cloud"):
        return cloud_synth(text, out_wav, voice_name=voice or DEFAULT_CLOUD_VOICE)
    raise GoogleTTSUnavailable(f"provedor Google desconhecido: {provider!r} (use gemini|google-cloud)")
