"""Bridge neural opcional (Épico 7.3): Mirli/audio.cpp local via HTTP, com fallback.

Cliente fino e não-bloqueante para o servidor Mirli (`127.0.0.1:17494`, API
verificada na documentação oficial do projeto): `/api/render` (sincrônico),
`/api/generate` + jobs `/api/jobs/<id>` + `/files/<sound_id>.wav`, `/api/speak`,
`/api/models` (licença comercial por modelo) e `/api/health`. Sem servidor no
ar, levanta `NeuralBridgeUnavailable` e o chamador cai para os motores atuais
— este módulo nunca finge um render.

Trava de licenças (7.3.2): classe por modelo (`verde`/`amarelo`/`vermelho`); em
uso comercial, amarelo exige `confirmed=True` e vermelho é sempre bloqueado.
"""

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_BASE_URL = "http://127.0.0.1:17494"

# modelo canônico -> {mirli_model (id exato quando verificado), classe, licença}
MODEL_LICENSES: dict[str, dict] = {
    "stable-audio-3-sfx": {"mirli_model": "audiocpp-stable-audio-3-sfx", "class": "amarelo",
                           "license": "Stability AI Community License"},
    "stable-audio-3-small-music": {"mirli_model": None, "class": "amarelo",
                                   "license": "Stability AI Community License"},
    "stable-audio-3-medium": {"mirli_model": None, "class": "amarelo",
                              "license": "Stability AI Community License"},
    "ace-step-1.5-turbo": {"mirli_model": "audiocpp-ace-step", "class": "verde",
                           "license": "MIT"},
    "qwen3-tts": {"mirli_model": None, "class": "verde", "license": "Apache-2.0"},
    "kokoro": {"mirli_model": None, "class": "verde", "license": "Apache-2.0 (pesos)"},
    "chatterbox": {"mirli_model": None, "class": "amarelo", "license": "a confirmar por modelo (spike)"},
    "omnivoice": {"mirli_model": None, "class": "amarelo", "license": "a confirmar por modelo (spike)"},
    "seed-vc": {"mirli_model": "audiocpp-seed-vc", "class": "amarelo", "license": "a confirmar por variante"},
    "htdemucs": {"mirli_model": None, "class": "amarelo", "license": "a confirmar por variante"},
    "midashenglm-gen": {"mirli_model": None, "class": "vermelho", "license": "desconhecida"},
}


class NeuralBridgeUnavailable(RuntimeError):
    pass


class LicenseBlockedError(NeuralBridgeUnavailable):
    pass


def base_url() -> str:
    return (os.environ.get("MECHA_MIRLI_URL") or DEFAULT_BASE_URL).rstrip("/")


def _token() -> str:
    return os.environ.get("MECHA_MIRLI_TOKEN") or os.environ.get("MIRLI_API_TOKEN") or ""


def _request(method: str, path: str, body: dict | None = None,
             timeout_s: float = 60.0) -> tuple[int, bytes, dict]:
    url = base_url() + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    headers["X-Soundbox"] = "1"
    token = _token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers or {})


def _detail(raw: bytes) -> str:
    try:
        parsed = json.loads(raw.decode("utf-8", "replace"))
        return str(parsed.get("detail") or parsed)[:400]
    except Exception:
        return raw.decode("utf-8", "replace")[:400]


def health(timeout_s: float = 10.0) -> dict:
    try:
        status, raw, _ = _request("GET", "/api/health", timeout_s=timeout_s)
        if status == 200:
            return {"available": True, **json.loads(raw.decode("utf-8", "replace"))}
        return {"available": False, "status_code": status, "error": _detail(raw)}
    except Exception as e:
        return {"available": False, "error": f"Mirli inacessível em {base_url()}: {e}"}


def list_models(timeout_s: float = 30.0) -> list[dict]:
    status, raw, _ = _request("GET", "/api/models", timeout_s=timeout_s)
    if status != 200:
        raise NeuralBridgeUnavailable(f"GET /api/models falhou ({status}): {_detail(raw)}")
    data = json.loads(raw.decode("utf-8", "replace"))
    return data if isinstance(data, list) else []


def find_model_id(query: str, models: list[dict] | None = None) -> str:
    """Resolve o id exato no catálogo do servidor (sem chutar nomes)."""
    entry = MODEL_LICENSES.get(query) or {}
    if entry.get("mirli_model"):
        return str(entry["mirli_model"])
    catalog = models if models is not None else list_models()
    tokens = [t for t in query.lower().split("-") if len(t) > 2]
    for model in catalog:
        haystack = f"{model.get('id', '')} {model.get('name', '')} {model.get('family', '')}".lower()
        if all(tok in haystack for tok in tokens):
            return str(model["id"])
    raise NeuralBridgeUnavailable(
        f"modelo {query!r} não encontrado no catálogo Mirli (ids: {[m.get('id') for m in catalog][:20]})")


def check_license(model_key: str, *, commercial: bool = False, confirmed: bool = False,
                  server_commercial: str | None = None) -> dict:
    """Classe efetiva: o servidor manda quando informa `commercial` (yes/no/conditional)."""
    entry = MODEL_LICENSES.get(model_key) or {}
    lic_class = entry.get("class") or "vermelho"
    license_name = entry.get("license") or "desconhecida"
    if server_commercial == "yes":
        lic_class = "verde"
    elif server_commercial == "no":
        lic_class = "vermelho"
    elif server_commercial == "conditional":
        lic_class = "amarelo" if lic_class == "verde" else lic_class
    allowed = lic_class == "verde" or not commercial or (confirmed and lic_class == "amarelo")
    if lic_class == "vermelho" and not commercial:
        allowed = False  # teste isolado exige opt-in explícito do chamador (ver ensure_license)
    return {"model": model_key, "license": license_name, "class": lic_class,
            "commercial": bool(commercial), "confirmed": bool(confirmed), "allowed": allowed}


def ensure_license(model_key: str, *, commercial: bool = False, confirmed: bool = False,
                   allow_noncommercial_test: bool = False,
                   server_commercial: str | None = None) -> dict:
    info = check_license(model_key, commercial=commercial, confirmed=confirmed,
                         server_commercial=server_commercial)
    if info["allowed"]:
        return info
    if not commercial and allow_noncommercial_test:
        return {**info, "allowed": True, "noncommercial_test": True}
    raise LicenseBlockedError(
        f"Licença bloqueada p/ {model_key} (classe={info['class']}, licença={info['license']}, "
        f"commercial={commercial}, confirmed={confirmed}). "
        "Use um modelo verde ou confirme a condição (amarelo) explicitamente.")


def download_model(model_key: str, *, timeout_s: float = 3600.0, poll_interval_s: float = 10.0) -> dict:
    """Pede o download dos pesos de um modelo ao Mirli e aguarda o job terminar."""
    models = list_models()
    model_id = find_model_id(model_key, models)
    status, raw, _ = _request("POST", f"/api/models/{model_id}/download", {}, timeout_s=60.0)
    if status != 202:
        raise NeuralBridgeUnavailable(f"download do modelo {model_id} falhou ({status}): {_detail(raw)}")
    job_id = str(json.loads(raw.decode("utf-8", "replace")).get("job_id") or "")
    job = _poll_job(job_id, timeout_s, poll_interval_s)
    return {"model": model_key, "model_id": model_id, "job_id": job_id, "status": job.get("status")}


def _server_commercial(models: list[dict], model_id: str) -> str | None:
    for model in models:
        if str(model.get("id")) == model_id:
            return str((model.get("license") or {}).get("commercial") or "") or None
    return None


def _poll_job(job_id: str, timeout_s: float, interval_s: float = 5.0) -> dict:
    deadline = time.monotonic() + float(timeout_s)
    while True:
        status, raw, _ = _request("GET", f"/api/jobs/{job_id}", timeout_s=60.0)
        if status != 200:
            raise NeuralBridgeUnavailable(f"poll do job {job_id} falhou ({status}): {_detail(raw)}")
        job = json.loads(raw.decode("utf-8", "replace"))
        state = str(job.get("status") or "")
        if state in ("done", "error", "cancelled"):
            if state != "done":
                raise NeuralBridgeUnavailable(
                    f"job Mirli {job_id} terminou como {state}: {job.get('error') or job.get('failure')}")
            return job
        if time.monotonic() > deadline:
            raise NeuralBridgeUnavailable(f"timeout de {timeout_s}s aguardando job Mirli {job_id}")
        time.sleep(max(0.5, float(interval_s)))


def _download_sound(sound_id: str, out_wav: Path, timeout_s: float) -> Path:
    status, raw, _ = _request("GET", f"/files/{sound_id}.wav", timeout_s=timeout_s)
    if status != 200 or not raw:
        raise NeuralBridgeUnavailable(f"download do som {sound_id} falhou ({status}): {_detail(raw)}")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    out_wav.write_bytes(raw)
    return out_wav


def generate(prompt: str, out_wav: str | Path, *, model_key: str = "stable-audio-3-sfx",
             duration_s: float = 5.0, lyrics: str | None = None, seed: int | None = None,
             commercial: bool = False, confirmed: bool = False,
             allow_noncommercial_test: bool = False, timeout_s: float = 1800.0,
             poll_interval_s: float = 5.0) -> dict:
    """Gera SFX/música/ambiência via Mirli (job assíncrono + download do WAV final)."""
    models = list_models()
    model_id = find_model_id(model_key, models)
    lic = ensure_license(model_key, commercial=commercial, confirmed=confirmed,
                         allow_noncommercial_test=allow_noncommercial_test,
                         server_commercial=_server_commercial(models, model_id))
    body: dict = {"model": model_id, "prompt": prompt[:2000], "duration_s": float(duration_s)}
    if lyrics:
        body["lyrics"] = lyrics[:4000]
    if seed is not None:
        body["seed"] = int(seed)
    status, raw, _ = _request("POST", "/api/generate", body, timeout_s=60.0)
    if status != 202:
        raise NeuralBridgeUnavailable(f"POST /api/generate falhou ({status}): {_detail(raw)}")
    job_id = str(json.loads(raw.decode("utf-8", "replace")).get("job_id") or "")
    if not job_id:
        raise NeuralBridgeUnavailable("resposta do Mirli sem job_id")
    job = _poll_job(job_id, timeout_s, poll_interval_s)
    sounds = ((job.get("result") or {}).get("sounds") or [])
    if not sounds:
        raise NeuralBridgeUnavailable(f"job {job_id} done sem sounds: {job.get('result')}")
    out = _download_sound(str(sounds[0]), Path(out_wav), timeout_s)
    return {"path": str(out), "model": model_key, "model_id": model_id,
            "job_id": job_id, "sound_id": str(sounds[0]), "license": lic}


def separate_stems(sound_id: str, out_dir: str | Path, *, model_key: str = "htdemucs",
                   keep: list[str] | None = None, rest: str = "merge",
                   commercial: bool = False, confirmed: bool = False,
                   timeout_s: float = 1800.0, poll_interval_s: float = 5.0) -> dict:
    """Separa stems de um som **da biblioteca do Mirli** (`POST /api/separate`)."""
    models = list_models()
    model_id = find_model_id(model_key, models)
    lic = ensure_license(model_key, commercial=commercial, confirmed=confirmed,
                         server_commercial=_server_commercial(models, model_id))
    body: dict = {"model": model_id, "source_sound_id": sound_id}
    if keep:
        body["stems"] = {"keep": list(keep), "rest": rest}
    status, raw, _ = _request("POST", "/api/separate", body, timeout_s=60.0)
    if status != 202:
        raise NeuralBridgeUnavailable(f"POST /api/separate falhou ({status}): {_detail(raw)}")
    job_id = str(json.loads(raw.decode("utf-8", "replace")).get("job_id") or "")
    job = _poll_job(job_id, timeout_s, poll_interval_s)
    sounds = ((job.get("result") or {}).get("sounds") or [])
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for sound in sounds:
        dest = out / f"stem_{sound}.wav"
        _download_sound(str(sound), dest, timeout_s)
        written.append({"sound_id": str(sound), "path": str(dest)})
    return {"model": model_key, "model_id": model_id, "job_id": job_id,
            "license": lic, "stems": written}


def speak(text: str, out_wav: str | Path, *, model_key: str = "qwen3-tts",
          voice_id: str | None = None, speaker: str | None = None,
          commercial: bool = False, confirmed: bool = False,
          allow_noncommercial_test: bool = False, timeout_s: float = 1800.0,
          poll_interval_s: float = 5.0) -> dict:
    """Fala via Mirli (`POST /api/speak`, 1 linha) com a mesma trava de licenças."""
    models = list_models()
    model_id = find_model_id(model_key, models)
    lic = ensure_license(model_key, commercial=commercial, confirmed=confirmed,
                         allow_noncommercial_test=allow_noncommercial_test,
                         server_commercial=_server_commercial(models, model_id))
    line: dict = {"text": text[:20000]}
    if voice_id:
        line["voice_id"] = voice_id
    if speaker:
        line["speaker"] = speaker
    body = {"model": model_id, "lines": [line]}
    status, raw, _ = _request("POST", "/api/speak", body, timeout_s=60.0)
    if status != 202:
        raise NeuralBridgeUnavailable(f"POST /api/speak falhou ({status}): {_detail(raw)}")
    job_id = str(json.loads(raw.decode("utf-8", "replace")).get("job_id") or "")
    job = _poll_job(job_id, timeout_s, poll_interval_s)
    sounds = ((job.get("result") or {}).get("sounds") or [])
    if not sounds:
        raise NeuralBridgeUnavailable(f"job de fala {job_id} done sem sounds")
    out = _download_sound(str(sounds[0]), Path(out_wav), timeout_s)
    return {"path": str(out), "model": model_key, "model_id": model_id,
            "job_id": job_id, "sound_id": str(sounds[0]), "license": lic}
