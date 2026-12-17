import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import hashlib
import json
import queue
import re
import shutil
import subprocess
import threading
import time
import unicodedata
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
from mcp.server.mcpserver import MCPServer
from scipy.io import wavfile as _scipy_wav

from audacity_bridge import write_macros
from audio_engine import (
    synthesize_ambient,
    synthesize_choir,
    synthesize_music,
    synthesize_sfx,
)
from execution_profiles import mode_status, resolve_mode, set_local_mode
from ffmpeg_tools import (
    assemble_vocal_track,
    check_ffmpeg_health,
    export_to_godot_folder,
    get_audio_info,
    mix_audio_tracks,
    mix_vocal_with_music,
    optimize_and_export,
)
from fluidsynth_bridge import (
    FluidSynthUnavailable,
    fluidsynth_health,
    render_fluidsynth_wav,
)
from ollama_bridge import (
    check_ollama_health,
    compose_manifest_from_schemas,
    fallback_manifest_from_schemas,
    generate_audio_blueprint,
    structure_lyrics,
)
from orchestra import OrchestraUnavailable
from orchestra import compose_and_render as _orchestra_render
from references_service import (
    ingest_references,
    references_count,
    schema_summary,
    search_references,
)
from render_queue import enqueue_job, load_queue, reset_failed, run_queue
from score_planner import ollama_abc, render_abc_wav
from tts_engine import (
    format_hz,
    format_rate,
    generate_neural_speech,
    list_voice_profiles,
    parse_hz_offset,
    parse_rate_offset,
)
from youtube_refs import autonomous_download as _autonomous_download

CONTRACT_VERSION = 1
try:
    from app import APP_VERSION as MECHA_VERSION
except Exception:
    MECHA_VERSION = "3.2.1-gender-fix"

BASE_DIR = Path(PROJECT_ROOT)
OUTPUT_DIR = BASE_DIR / "output"
WORK_ROOT = OUTPUT_DIR / "_work"
CONFIG_PATH = Path(__file__).resolve().with_name("mecha_config.json")
CHARACTERS_PATH = BASE_DIR / "characters.json"
PROVENANCE_PATH = OUTPUT_DIR / "mecha_provenance.jsonl"

VALID_TYPES = ("music", "sfx", "ambience", "voice", "song")
STEM_FILTERS = {
    "pad": "lowpass=f=900",
    "pulse": "highpass=f=2500",
    "motif": "bandpass=f=1200:width_type=o:width=2",
}
EMOTION_OFFSETS = {
    "neutral": (0, 0),
    "happy": (4, 8),
    "sad": (-6, -10),
    "angry": (3, 16),
    "scared": (6, 18),
    "whisper": (-8, -10),
}

EMOTION_ALIASES = {
    "neutro": "neutral", "feliz": "happy", "alegre": "happy",
    "triste": "sad", "bravo": "angry", "brava": "angry", "raiva": "angry",
    "assustada": "scared", "assustado": "scared", "medo": "scared", "apavorada": "scared",
    "sussurro": "whisper", "sussurrando": "whisper",
    "decepcionado": "sad", "decepcionada": "sad", "desapontado": "sad",
    "sonolento": "whisper", "sonolenta": "whisper", "cansado": "whisper", "cansada": "whisper",
}

DEFAULT_CONFIG: dict[str, Any] = {
    "allowed_roots": ["<MECHA>/output"],
    "ceilings": {"sfx_s": 30, "music_s": 600, "ambience_s": 600, "song_s": 600, "voice_max_chars": 2000},
    "loudness_lufs": {"music": -16, "ambience": -16, "voice": -16, "sfx": -18, "song": -16},
    "keep_work": False,
}


class MechaError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message}


def _err(code: str, message: str) -> MechaError:
    return MechaError(code, message)


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _slugify(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text or "")
    ascii_text = norm.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_text).strip("_")
    return slug or "item"


# ---------------------------------------------------------------------------
# Config / allowed roots
# ---------------------------------------------------------------------------

def load_config() -> dict[str, Any]:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        if CONFIG_PATH.exists():
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for k, v in raw.items():
                    cfg[k] = v
        else:
            CONFIG_PATH.write_text(json.dumps(DEFAULT_CONFIG, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    return cfg


def _resolve_root_token(token: str) -> Path:
    s = str(token).replace("<MECHA>", str(BASE_DIR)).replace("{MECHA}", str(BASE_DIR))
    p = Path(os.path.expandvars(os.path.expanduser(s)))
    if not p.is_absolute():
        p = BASE_DIR / p
    return p.resolve()


def allowed_roots() -> list[Path]:
    cfg = load_config()
    roots = cfg.get("allowed_roots") or []
    out: list[Path] = []
    for r in roots:
        try:
            out.append(_resolve_root_token(str(r)))
        except Exception:
            continue
    return out or [OUTPUT_DIR.resolve()]


def default_out_root() -> Path:
    return allowed_roots()[0]


def validate_allowed(dest: Path) -> Path:
    resolved = Path(dest).resolve()
    for root in allowed_roots():
        try:
            resolved.relative_to(root)
            return resolved
        except ValueError:
            continue
    raise _err("PATH_NOT_ALLOWED", f"Caminho fora das raízes permitidas: {resolved}")


def resolve_destination(out_value: str, out_root: str | Path | None = None) -> Path:
    if not out_value or not str(out_value).strip():
        raise _err("INVALID_ITEM", "Campo de saída (out/out_path/out_name) é obrigatório.")
    raw = str(out_value).strip()
    parts = re.split(r"[\\/]+", raw)
    if ".." in parts:
        raise _err("PATH_NOT_ALLOWED", f"Path traversal rejeitado: {raw}")
    p = Path(raw)
    if p.is_absolute():
        candidate = p
    else:
        base = Path(out_root).resolve() if out_root else default_out_root()
        candidate = base / p
    candidate = validate_allowed(candidate.resolve())
    if candidate.suffix.lower() != ".ogg":
        candidate = candidate.with_suffix(".ogg")
    return candidate


# ---------------------------------------------------------------------------
# Characters (characters.json preservado + campo id estável)
# ---------------------------------------------------------------------------

def load_characters() -> list[dict[str, Any]]:
    chars: list[dict[str, Any]] = []
    try:
        if CHARACTERS_PATH.exists():
            data = json.loads(CHARACTERS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, list):
                chars = [c for c in data if isinstance(c, dict)]
    except Exception:
        chars = []

    changed = False
    used: dict[str, int] = {}
    for c in chars:
        cid = str(c.get("id", "")).strip()
        if not cid:
            cid = _slugify(str(c.get("name", "personagem")))
            changed = True
        base = cid
        n = used.get(base, 0) + 1
        used[base] = n
        if n > 1:
            cid = f"{base}_{n}"
            changed = True
        if c.get("id") != cid:
            c["id"] = cid
            changed = True
    if changed and chars:
        try:
            CHARACTERS_PATH.write_text(json.dumps(chars, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    return chars


def save_characters(chars: list[dict[str, Any]]) -> None:
    CHARACTERS_PATH.write_text(json.dumps(chars, ensure_ascii=False, indent=2), encoding="utf-8")


def find_character(character_id: str) -> dict[str, Any] | None:
    if not character_id:
        return None
    chars = load_characters()
    key = str(character_id).strip()
    for c in chars:
        if str(c.get("id", "")) == key:
            return c
    slug = _slugify(key)
    for c in chars:
        if _slugify(str(c.get("name", ""))) == slug:
            return c
    for c in chars:
        if str(c.get("name", "")).strip().lower() == key.lower():
            return c
    return None


def register_character(data: dict[str, Any]) -> dict[str, Any]:
    cid = _slugify(str(data.get("id") or data.get("name") or ""))
    name = str(data.get("name") or "").strip() or cid
    profile = str(data.get("voice_profile") or "masc_normal")
    valid_profiles = {p["id"] for p in list_voice_profiles()}
    if profile not in valid_profiles and "Neural" not in profile:
        raise _err("INVALID_ITEM", f"voice_profile desconhecido: {profile}")
    entry = {
        "name": name,
        "voice_profile": profile,
        "voice_effect": str(data.get("voice_effect", "") or ""),
        "pitch_offset": str(data.get("pitch_offset", "+0Hz") or "+0Hz"),
        "rate_offset": str(data.get("rate_offset", "+0%") or "+0%"),
        "description": str(data.get("description", "") or ""),
        "id": cid,
        "lang": str(data.get("lang", "pt-BR") or "pt-BR"),
        "tts_engine": str(data.get("tts_engine", "edge") or "edge"),
        "voice_model": str(data.get("voice_model", "") or ""),
    }
    chars = load_characters()
    for i, c in enumerate(chars):
        if str(c.get("id", "")) == cid:
            chars[i] = entry
            save_characters(chars)
            return entry
    chars.append(entry)
    save_characters(chars)
    return entry


def character_voice_config(character_id: str, pitch_offset: str = "+0Hz", rate_offset: str = "+0%", effect: str = "") -> dict[str, Any]:
    char = find_character(character_id)
    if char is None:
        raise _err("VOICE_NOT_FOUND", f"Personagem não encontrado: {character_id}")
    return {
        "character": char,
        "voice": str(char.get("voice_profile", "masc_normal")),
        "pitch_offset": format_hz(parse_hz_offset(char.get("pitch_offset", "+0Hz")) + parse_hz_offset(pitch_offset)),
        "rate_offset": format_rate(parse_rate_offset(char.get("rate_offset", "+0%")) + parse_rate_offset(rate_offset)),
        "effect": str(effect or char.get("voice_effect", "") or ""),
        "tts_engine": str(char.get("tts_engine", "edge") or "edge"),
        "voice_model": str(char.get("voice_model") or char.get("piper_voice") or char.get("kokoro_voice") or ""),
        "google_voice_id": str(char.get("google_voice_id", "") or ""),
        "google_voice_style": str(char.get("google_voice_style", "") or ""),
        "google_provider": str(char.get("google_provider", "") or ""),
    }


# ---------------------------------------------------------------------------
# Medições (loudness / duração / loop)
# ---------------------------------------------------------------------------

def measure_loudness(file_path: str) -> dict[str, float] | None:
    exe = shutil.which("ffmpeg")
    if not exe:
        return None
    try:
        proc = subprocess.run(
            [exe, "-hide_banner", "-i", str(Path(file_path).resolve()), "-af", "loudnorm=print_format=json", "-f", "null", "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
        )
        text = proc.stderr or ""
        m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", text, re.DOTALL)
        if not m:
            return None
        data = json.loads(m.group(0))
        return {"loudness_lufs": float(data.get("input_i")), "peak_db": float(data.get("input_tp"))}
    except Exception:
        return None


def probe_duration(file_path: str) -> float | None:
    try:
        info = get_audio_info(str(file_path))
        return float(info.get("info", {}).get("format", {}).get("duration"))
    except Exception:
        return None


def sha256_file(file_path: str) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_wav_float(path: Path) -> tuple[int, np.ndarray]:
    sr, data = _scipy_wav.read(str(path))
    x = data.astype(np.float64)
    if np.issubdtype(data.dtype, np.integer):
        x = x / float(np.iinfo(data.dtype).max)
    return sr, x


def _make_loopable(src_wav: str, out_wav: str, fade_sec: float = 0.75) -> str:
    """Crossfade circular: mistura o fim da faixa no começo da última seção,
    de modo que o fim -> início do loop seja contínuo. Encurta em ~fade_sec."""
    sr, x = _read_wav_float(Path(src_wav))
    fade = int(min(fade_sec * sr, len(x) // 4))
    out_p = Path(out_wav)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    if fade < 64 or len(x) <= fade * 2:
        shutil.copy2(src_wav, out_p)
        return str(out_p)
    y = x[:-fade].copy()
    # Equal-power (Épico 7.8.2): sen²+cos²=1 mantém a potência no meio do
    # crossfade (a rampa linear afunda ~3 dB no centro).
    theta = np.linspace(0.0, np.pi / 2, fade)
    w_in = np.sin(theta)
    w_out = np.cos(theta)
    if y.ndim > 1:
        w_in = w_in[:, None]
        w_out = w_out[:, None]
    y[-fade:] = x[-fade:] * w_out + x[:fade] * w_in
    # Micro-fade de borda (100 ms): o loudnorm/OGG posterior quebraria a
    # continuidade exata fim->início; zerar as bordas garante seam ~0 no loop.
    boundary = min(int(0.10 * sr), len(y) // 8)
    if boundary >= 16:
        ramp_in = np.linspace(0.0, 1.0, boundary)
        ramp_out = np.linspace(1.0, 0.0, boundary)
        if y.ndim > 1:
            y[:boundary] *= ramp_in[:, None]
            y[-boundary:] *= ramp_out[:, None]
        else:
            y[:boundary] *= ramp_in
            y[-boundary:] *= ramp_out
    _scipy_wav.write(str(out_p), sr, (np.clip(y, -1.0, 1.0) * 32767).astype(np.int16))
    return str(out_p)


def _trim_trailing_silence(wav_path: str, threshold_db: float = -50.0) -> float:
    """Corta o silêncio final após o último pico audível (+50 ms) — fim real do SFX (7.8.1)."""
    path = Path(wav_path)
    sr, x = _read_wav_float(path)
    mono = np.max(np.abs(x), axis=1) if x.ndim > 1 else np.abs(x)
    peak = float(mono.max()) if mono.size else 0.0
    if peak <= 0:
        return 0.0
    frame = max(1, int(0.01 * sr))
    thresh = peak * (10 ** (float(threshold_db) / 20.0))
    last = 0
    for start in range(0, len(mono), frame):
        if float(mono[start:start + frame].max(initial=0.0)) > thresh:
            last = start + frame
    keep = min(len(x), last + int(0.05 * sr))
    if keep < len(x):
        kept = x[:keep]
        _scipy_wav.write(str(path), sr, (np.clip(kept, -1.0, 1.0) * 32767).astype(np.int16))
    return keep / float(sr)


def _loop_metrics(ogg_path: str, work_dir: Path, tag: str) -> dict[str, Any]:
    exe = shutil.which("ffmpeg")
    decoded = Path(work_dir) / f"{tag}_decoded.wav"
    if exe:
        proc = subprocess.run(
            [exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(Path(ogg_path).resolve()),
             "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(decoded)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
        )
        if proc.returncode != 0 or not decoded.exists():
            return {"rms_start": None, "rms_end": None, "wrap_jump": None}
    try:
        sr, x = _read_wav_float(decoded)
        mono = x.mean(axis=1) if x.ndim > 1 else x
        n100 = int(0.1 * sr)
        rms_start = float(np.sqrt(np.mean(mono[:n100] ** 2))) if len(mono) > 0 else 0.0
        rms_end = float(np.sqrt(np.mean(mono[-n100:] ** 2))) if len(mono) > 0 else 0.0
        wrap_jump = float(abs(mono[0] - mono[-1])) if len(mono) > 0 else 0.0
        ratio = rms_end / rms_start if rms_start > 1e-6 else (1.0 if rms_end < 1e-6 else 99.0)
        seamless = bool(wrap_jump <= 0.12 and (max(rms_start, rms_end) < 0.03 or 0.25 <= ratio <= 4.0))
        return {
            "rms_start": round(rms_start, 5),
            "rms_end": round(rms_end, 5),
            "wrap_jump": round(wrap_jump, 5),
            "rms_ratio_end_start": round(float(ratio), 3),
            "seamless": seamless,
        }
    except Exception as e:
        return {"rms_start": None, "rms_end": None, "wrap_jump": None, "error": str(e)}


def _export_final(
    src_wav: str,
    dest_path: Path,
    work_dir: Path,
    export_base: str,
    target_lufs: float,
    loop: bool,
    channels: int = 2,
) -> dict[str, Any]:
    """Normaliza (loudnorm iterativo até a tolerância), converte p/ OGG q4 via
    optimize_and_export e copia p/ o destino via export_to_godot_folder."""
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    src = str(src_wav)
    if loop:
        looped = work_dir / f"{export_base}_loopfix.wav"
        src = _make_loopable(src, str(looped))

    cur_i = float(target_lufs)
    cur_tp = -1.5
    meas: dict[str, float] | None = None
    ogg_path: Path | None = None
    for _attempt in range(3):
        ff = optimize_and_export(
            src, str(work_dir), export_base, True, ["ogg"],
            loudnorm_i=cur_i, loudnorm_tp=cur_tp, ogg_quality=4, channels=channels,
        )
        fpath = (ff.get("files") or {}).get("ogg")
        if not fpath or not Path(fpath).exists():
            raise _err("EXPORT_FAILED", f"FFmpeg não gerou o OGG: {ff.get('errors')}")
        ogg_path = Path(fpath)
        meas = measure_loudness(str(ogg_path))
        if meas is None:
            break
        err_i = float(target_lufs) - meas["loudness_lufs"]
        peak = meas["peak_db"]
        if abs(err_i) <= 0.9 and peak <= -0.9:
            break
        cur_i = max(-40.0, min(-8.0, cur_i + err_i))
        if peak > -0.9:
            cur_tp = max(-6.0, min(-1.0, cur_tp - (peak + 1.2)))

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    cp = export_to_godot_folder(str(ogg_path), str(dest_path.parent), dest_path.name)
    if not cp.get("ok"):
        raise _err("EXPORT_FAILED", f"Falha ao copiar para o destino: {cp.get('error')}")

    final_meas = measure_loudness(str(dest_path)) or meas
    metrics = _loop_metrics(str(dest_path), work_dir, export_base) if loop else None
    return {
        "path": str(dest_path),
        "duration_s": probe_duration(str(dest_path)),
        "loudness_lufs": round(final_meas["loudness_lufs"], 2) if final_meas else None,
        "peak_db": round(final_meas["peak_db"], 2) if final_meas else None,
        "loop_seamless": bool(metrics.get("seamless")) if metrics else False,
        "loop_metrics": metrics,
        "sha256": sha256_file(str(dest_path)),
    }


def _make_stem_raw(source_wav: str, stem: str, out_wav: str) -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise _err("EXPORT_FAILED", "FFmpeg não encontrado para gerar stems.")
    chain = STEM_FILTERS[stem]
    cmd = [
        exe, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(Path(source_wav).resolve()),
        "-af", chain, "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
        str(Path(out_wav).resolve()),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    if proc.returncode != 0 or not Path(out_wav).exists():
        raise _err("EXPORT_FAILED", f"Falha ao gerar stem {stem}: {(proc.stderr or '')[-500:]}")
    return out_wav


# ---------------------------------------------------------------------------
# Geração por tipo (retorna wav primário em work_dir + metadados)
# ---------------------------------------------------------------------------

def _check_cancel(cancel_check: Callable[[], None] | None) -> None:
    if cancel_check:
        cancel_check()


def _gen_music_like(item: dict[str, Any], work_dir: Path, progress: Callable, cancel_check) -> dict[str, Any]:
    prompt = str(item.get("prompt") or item.get("style_prompt") or "")
    duration = float(item.get("duration_s") or 30.0)
    bp = generate_audio_blueprint(
        prompt=prompt, category="music",
        style=str(item.get("mood") or item.get("style") or ""),
        instruments=str(item.get("instruments") or ""),
        duration=duration, model=str(item.get("model") or ""),
    )
    if item.get("bpm"):
        try:
            bp["bpm"] = int(item["bpm"])
        except Exception:
            pass
    if item.get("musical_key"):
        m = re.match(r"\s*([A-Ga-g]#?|Db|Eb|Gb|Ab|Bb)", str(item["musical_key"]))
        if m:
            bp["root_note"] = m.group(1).upper().replace("DB", "C#").replace("EB", "D#").replace("GB", "F#").replace("AB", "G#").replace("BB", "A#")
    seed_in = item.get("seed")
    if seed_in is not None:
        try:
            bp["seed"] = int(seed_in)
        except Exception:
            pass
    # Voz seca por padrão (feedback de escuta 2026-12-15): reverb/delay do
    # blueprint são limitados — ambiente molhado só quando o pedido for espaço.
    try:
        bp["reverb_mix"] = min(float(bp.get("reverb_mix", 0.25) or 0.0), 0.25)
    except Exception:
        bp["reverb_mix"] = 0.25
    try:
        bp["delay_mix"] = min(float(bp.get("delay_mix", 0.2) or 0.0), 0.25)
    except Exception:
        bp["delay_mix"] = 0.2
    # Timbres explícitos do manifesto têm prioridade sobre o blueprint do Ollama
    for _k in ("lead_timbre", "bass_style", "drum_style"):
        if item.get(_k):
            bp[_k] = str(item[_k]).lower()
    if item.get("melody_density") is not None:
        try:
            bp["melody_density"] = float(item["melody_density"])
        except Exception:
            pass
    _check_cancel(cancel_check)

    # Épico 7.7.3: Stable Audio via bridge (indisponível/licença => DSP com aviso).
    if str(item.get("render_engine") or "").strip().lower() == "stable-audio":
        try:
            import neural_audio_bridge as nb

            raw_stable = str(Path(work_dir) / "music_stable.wav")
            progress(40, "gerando música via Stable Audio (bridge)")
            result = nb.generate(
                prompt, raw_stable, model_key="stable-audio-3-small-music",
                duration_s=duration, seed=int(bp["seed"]) if str(bp.get("seed", "")).isdigit() else None,
                commercial=bool(item.get("commercial", False)),
                confirmed=bool(item.get("license_confirmed", False)))
            bp["render_engine"] = "stable-audio"
            bp["render_actual"] = "stable-audio"
            bp["bridge"] = result
            return {
                "raw_wav": raw_stable,
                "blueprint": bp,
                "seed_used": bp.get("seed"),
                "render_engine": "stable-audio",
                "model_name": "stable-audio-3-small-music",
            }
        except Exception as e:
            bp["render_warning"] = f"Stable Audio indisponível/bloqueado ({str(e)[:250]}); fallback DSP"

    # Sprint 6.10: orquestra virtual (partitura por naipe via sfizz+SSO).
    # Indisponível => fallback DSP/hybrid abaixo com render_warning (nunca finge).
    render_engine_req = str(item.get("render_engine") or "dsp").strip().lower()
    if render_engine_req == "orchestra":
        try:
            progress(40, "renderizando orquestra (sfizz+SSO)")
            orch = _orchestra_render(bp, duration, work_dir)
            bp["render_engine"] = "orchestra"
            bp["render_actual"] = "orchestra"
            bp["orchestra"] = orch.get("info")
            return {
                "raw_wav": orch["raw_wav"],
                "blueprint": bp,
                "seed_used": bp.get("seed"),
                "render_engine": "orchestra",
                "stem_wavs": orch.get("stem_wavs") or {},
                "model_name": bp.get("model_used") or "procedural-fallback",
            }
        except OrchestraUnavailable as e:
            bp["render_warning"] = f"orquestra indisponível ({e}); fallback DSP"

    progress(35, "sintetizando música")
    raw = str(Path(work_dir) / "music_raw.wav")
    if item.get("choir"):
        # Épico 7.6.2: coral SATB caseiro vira a base (FluidSynth/hybrid ainda mistura por cima)
        synthesize_choir(bp, duration, raw)
        bp["choir"] = True
    else:
        synthesize_music(bp, duration, raw, out_mid=str(Path(work_dir) / "music.mid"))

    # Épico 6.2: render aditivo via FluidSynth/SF2 (fallback DSP com aviso, nunca quebra)
    render_engine = str(item.get("render_engine") or "dsp").strip().lower()
    bp["render_engine"] = render_engine
    render_actual = "dsp"
    if render_engine in ("fluidsynth", "hybrid"):
        try:
            fluid_wav = str(Path(work_dir) / "music_fluidsynth.wav")
            info = render_fluidsynth_wav(
                bp, fluid_wav, duration, soundfont=str(item.get("soundfont") or "") or None)
            bp["fluidsynth_midi_notes"] = info.get("notes")
            bp["soundfont_used"] = info.get("soundfont")
            if render_engine == "fluidsynth":
                raw = fluid_wav
                render_actual = "fluidsynth"
            else:
                mixed = str(Path(work_dir) / "music_hybrid.wav")
                mix = mix_audio_tracks(raw, fluid_wav, mixed, vol_a=0.55, vol_b=0.9)
                if mix.get("ok"):
                    raw = mixed
                    render_actual = "hybrid"
                else:
                    bp["render_warning"] = f"mix híbrido falhou, mantido DSP: {mix.get('error')}"
        except FluidSynthUnavailable as e:
            bp["render_warning"] = str(e)
    bp["render_actual"] = render_actual
    return {
        "raw_wav": raw,
        "blueprint": bp,
        "seed_used": bp.get("seed"),
        "render_engine": render_actual,
        "model_name": bp.get("model_used") or "procedural-fallback",
    }


def _gen_sfx_like(item: dict[str, Any], work_dir: Path, progress: Callable, cancel_check) -> dict[str, Any]:
    prompt = str(item.get("prompt") or "")
    duration = float(item.get("duration_s") or 2.0)
    # Épico 7.7.3: SFX via Stable Audio no bridge (indisponível => DSP abaixo com aviso no bp)
    _stable_warning = None
    # Épico 7.8.1: Dasheng/MiDasheng via bridge + auto-stop (corte do silêncio final).
    if str(item.get("render_engine") or "").strip().lower() == "dasheng":
        try:
            import neural_audio_bridge as nb

            raw_dash = str(Path(work_dir) / "sfx_dasheng.wav")
            progress(35, "gerando SFX via Dasheng (bridge)")
            nb.generate(prompt, raw_dash, model_key="midashenglm-gen",
                        duration_s=min(duration, 120.0),
                        commercial=bool(item.get("commercial", False)),
                        confirmed=bool(item.get("license_confirmed", False)),
                        allow_noncommercial_test=bool(item.get("allow_noncommercial_test", False)))
            kept_s = _trim_trailing_silence(raw_dash)
            return {"raw_wav": raw_dash,
                    "blueprint": {"render_engine": "dasheng", "render_actual": "dasheng",
                                  "trimmed_to_s": round(kept_s, 3)},
                    "seed_used": None, "model_name": "midashenglm-gen"}
        except Exception as e:
            _stable_warning = f"Dasheng indisponível/bloqueado ({str(e)[:250]}); fallback DSP"
    if str(item.get("render_engine") or "").strip().lower() == "stable-audio":
        try:
            import neural_audio_bridge as nb

            raw_stable = str(Path(work_dir) / "sfx_stable.wav")
            progress(35, "gerando SFX via Stable Audio (bridge)")
            nb.generate(prompt, raw_stable, model_key="stable-audio-3-sfx",
                        duration_s=min(duration, 120.0),
                        commercial=bool(item.get("commercial", False)),
                        confirmed=bool(item.get("license_confirmed", False)))
            return {"raw_wav": raw_stable,
                    "blueprint": {"render_engine": "stable-audio", "render_actual": "stable-audio"},
                    "seed_used": None, "model_name": "stable-audio-3-sfx"}
        except Exception as e:
            _stable_warning = f"Stable Audio indisponível/bloqueado ({str(e)[:250]}); fallback DSP"
    bp = generate_audio_blueprint(prompt=prompt, category="sfx", duration=duration, model=str(item.get("model") or ""))
    if _stable_warning:
        bp["render_warning"] = _stable_warning
    if item.get("sfx_type"):
        bp["sfx_type"] = str(item["sfx_type"]).lower()
    try:
        bp["reverb_mix"] = min(float(bp.get("reverb_mix", 0.15) or 0.0), 0.15)
    except Exception:
        bp["reverb_mix"] = 0.15
    _check_cancel(cancel_check)
    progress(35, "sintetizando sfx")
    raw = str(Path(work_dir) / "sfx_raw.wav")
    synthesize_sfx(bp, min(duration, 15.0), raw)
    return {"raw_wav": raw, "blueprint": bp, "seed_used": None, "model_name": bp.get("model_used") or "procedural-fallback"}


def _gen_ambience_like(item: dict[str, Any], work_dir: Path, progress: Callable, cancel_check) -> dict[str, Any]:
    prompt = str(item.get("prompt") or "")
    duration = float(item.get("duration_s") or 60.0)
    _stable_warning = None
    if str(item.get("render_engine") or "").strip().lower() == "stable-audio":
        try:
            import neural_audio_bridge as nb

            raw_stable = str(Path(work_dir) / "ambience_stable.wav")
            progress(35, "gerando ambiência via Stable Audio (bridge)")
            nb.generate(prompt, raw_stable, model_key="stable-audio-3-small-music",
                        duration_s=duration,
                        commercial=bool(item.get("commercial", False)),
                        confirmed=bool(item.get("license_confirmed", False)))
            return {"raw_wav": raw_stable,
                    "blueprint": {"render_engine": "stable-audio", "render_actual": "stable-audio"},
                    "seed_used": None, "model_name": "stable-audio-3-small-music"}
        except Exception as e:
            _stable_warning = f"Stable Audio indisponível/bloqueado ({str(e)[:250]}); fallback DSP"
    bp = generate_audio_blueprint(prompt=prompt, category="ambient", duration=duration, model=str(item.get("model") or ""))
    if _stable_warning:
        bp["render_warning"] = _stable_warning
    try:
        bp["reverb_mix"] = min(float(bp.get("reverb_mix", 0.3) or 0.0), 0.35)
    except Exception:
        bp["reverb_mix"] = 0.3
    _check_cancel(cancel_check)
    progress(35, "sintetizando ambiente")
    raw = str(Path(work_dir) / "ambience_raw.wav")
    synthesize_ambient(bp, duration, raw)
    return {"raw_wav": raw, "blueprint": bp, "seed_used": None, "model_name": bp.get("model_used") or "procedural-fallback"}


def _chunk_text(text: str, max_chars: int = 550) -> list[str]:
    sentences = re.findall(r"[^.!?\n]+[.!?]*\s*", text)
    chunks: list[str] = []
    cur = ""
    for s in sentences:
        s = s.strip()
        if not s:
            continue
        if len(cur) + len(s) + 1 <= max_chars:
            cur = (cur + " " + s).strip()
        else:
            if cur:
                chunks.append(cur)
            while len(s) > max_chars:
                cut = s.rfind(" ", 0, max_chars)
                if cut <= 40:
                    cut = max_chars
                chunks.append(s[:cut].strip())
                s = s[cut:].strip()
            cur = s
    if cur:
        chunks.append(cur)
    return chunks or [text.strip()]


def _emotion_offsets(emotion: str) -> tuple[int, int]:
    key = (emotion or "neutral").strip().lower()
    key = EMOTION_ALIASES.get(key, key)
    if key not in EMOTION_OFFSETS:
        raise _err("INVALID_ITEM", f"emotion desconhecida: {emotion} (use neutral/happy/sad/angry/scared/whisper)")
    return EMOTION_OFFSETS[key]


def _estimate_word_timings(text: str, start_s: float, end_s: float) -> list[dict[str, Any]]:
    """
    Estima o timing de cada palavra dentro de um trecho de voz já sintetizado,
    alocando a duração do trecho proporcionalmente ao peso silábico aproximado
    de cada palavra (grupos de vogais). NÃO é saída do engine de TTS: tratar
    como `estimated_proportional` (legendas/leitura, não karaokê frame-exato).
    """
    words = re.findall(r"\S+", text or "")
    if not words or end_s <= start_s:
        return []

    def _weight(w: str) -> int:
        norm = re.sub(r"[^a-zà-ÿ]", "", w.lower())
        groups = len(re.findall(r"[aeiouáéíóúâêôãõà]+", norm))
        return max(1, groups) + (1 if len(norm) >= 8 else 0)

    weights = [_weight(w) for w in words]
    total_w = float(sum(weights))
    span = float(end_s) - float(start_s)
    out: list[dict[str, Any]] = []
    cursor = float(start_s)
    for i, (w, wt) in enumerate(zip(words, weights)):
        seg_end = float(end_s) if i == len(words) - 1 else cursor + span * (wt / total_w)
        out.append({"word": w, "start_s": round(cursor, 3), "end_s": round(seg_end, 3)})
        cursor = seg_end
    return out


def _gen_voice_like(item: dict[str, Any], work_dir: Path, progress: Callable, cancel_check) -> dict[str, Any]:
    text = str(item.get("text") or "")
    cfg = character_voice_config(
        str(item.get("character_id") or ""),
        pitch_offset=item.get("pitch_offset", "+0Hz"),
        rate_offset=item.get("rate_offset", "+0%"),
        effect=str(item.get("voice_effect") or ""),
    )
    emo_pitch, emo_rate = _emotion_offsets(str(item.get("emotion") or "neutral"))
    base_pitch = parse_hz_offset(cfg["pitch_offset"]) + emo_pitch
    base_rate = parse_rate_offset(cfg["rate_offset"]) + emo_rate
    cfg["pitch_offset"] = format_hz(base_pitch)
    cfg["rate_offset"] = format_rate(base_rate)

    chunks = _chunk_text(text)
    progress(35, "sintetizando voz")
    clip_paths: list[str] = []
    chunk_meta: list[dict[str, Any]] = []
    for i, chunk in enumerate(chunks):
        _check_cancel(cancel_check)
        cw = str(Path(work_dir) / f"voice_chunk{i}.wav")
        res = generate_neural_speech(
            text=chunk, output_wav=cw, voice=cfg["voice"],
            pitch_offset=cfg["pitch_offset"], rate_offset=cfg["rate_offset"],
            effect=cfg["effect"] or None,
            engine=str(item.get("tts_engine") or cfg.get("google_provider") or cfg.get("tts_engine") or "edge"),
            voice_model=str(item.get("voice_model") or cfg.get("google_voice_id") or cfg.get("voice_model") or ""),
            style=str(item.get("voice_style") or cfg.get("google_voice_style") or ""),
            pin_voice=True,
        )
        if not res.get("ok"):
            raise _err("GENERATION_FAILED", f"TTS falhou no trecho {i + 1}/{len(chunks)}")
        clip_paths.append(cw)
        chunk_meta.append({
            "text": chunk, "engine": res.get("engine"), "actual_voice": res.get("actual_voice"),
            "profile": res.get("profile_id"), "effect": res.get("effect"),
            "fallback_warning": res.get("fallback_warning"),
        })

    if len(clip_paths) == 1:
        raw = clip_paths[0]
        dur = probe_duration(raw) or 0.0
        timings = [{"text": chunks[0], "start_s": 0.0, "end_s": round(float(dur), 3)}]
        word_timings = _estimate_word_timings(chunks[0], 0.0, float(dur))
        return {"raw_wav": raw, "blueprint": {"voice_chunks": chunk_meta, "character_id": item.get("character_id"), "emotion": item.get("emotion") or "neutral"}, "seed_used": None, "model_name": chunk_meta[0].get("actual_voice") or "edge-tts", "timings": timings, "word_timings": word_timings, "timings_kind": "estimated_proportional"}

    total = 0.3
    for p in clip_paths:
        total += float(probe_duration(p) or 3.0)
    total += (len(clip_paths) - 1) * 0.35 + 0.5
    assembled = str(Path(work_dir) / "voice_assembled.wav")
    asm = assemble_vocal_track(clip_paths, total, assembled, intro_sec=0.3, gap_sec=0.35, loop_from_index=None)
    if not asm.get("ok"):
        raise _err("GENERATION_FAILED", f"Falha ao unir trechos de voz: {asm.get('error')}")
    timings = []
    word_timings: list[dict[str, Any]] = []
    for seg, chunk in zip(asm.get("segments", []), chunks):
        timings.append({"text": chunk, "start_s": seg.get("start"), "end_s": seg.get("end")})
        word_timings.extend(_estimate_word_timings(chunk, float(seg.get("start") or 0.0), float(seg.get("end") or 0.0)))
    return {"raw_wav": assembled, "blueprint": {"voice_chunks": chunk_meta, "character_id": item.get("character_id"), "emotion": item.get("emotion") or "neutral"}, "seed_used": None, "model_name": chunk_meta[0].get("actual_voice") or "edge-tts", "timings": timings, "word_timings": word_timings, "timings_kind": "estimated_proportional"}


_SECTION_ALIASES = {
    "verso": "verse", "verse": "verse", "estrofe": "verse",
    "refrão": "chorus", "refrao": "chorus", "chorus": "chorus", "coro": "chorus",
    "ponte": "bridge", "bridge": "bridge",
    "intro": "intro", "introducao": "intro", "introdução": "intro",
    "outro": "outro", "final": "outro",
}


def _parse_song_sections(lyrics: str) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = []
    current_type = "verse"
    current_lines: list[str] = []

    def flush():
        text = "\n".join(current_lines).strip()
        if text:
            sections.append({"type": current_type, "text": text, "repeat": 1})

    for line in (lyrics or "").splitlines():
        m = re.match(r"\s*\[(.+?)\]\s*(.*)$", line)
        if m:
            flush()
            current_lines = []
            header = m.group(1).strip().lower()
            current_type = _SECTION_ALIASES.get(header, "verse")
            if m.group(2).strip():
                current_lines.append(m.group(2).strip())
        elif line.strip():
            current_lines.append(line.strip())
    flush()
    return sections


def _gen_song_like(item: dict[str, Any], work_dir: Path, progress: Callable, cancel_check) -> dict[str, Any]:
    lyrics = str(item.get("lyrics") or "")
    style_prompt = str(item.get("style_prompt") or item.get("prompt") or "")

    # Épico 7.6.1: canção completa via ACE-Step no bridge (opt-in explícito do item;
    # indisponível = erro claro, nunca troca silenciosa pelo método híbrido).
    if str(item.get("song_engine") or "").strip().lower() == "ace-step":
        try:
            import neural_audio_bridge as nb

            raw = str(Path(work_dir) / "song_ace.wav")
            progress(35, "gerando canção via ACE-Step (bridge)")
            result = nb.generate(
                style_prompt, raw, model_key="ace-step-1.5-turbo",
                duration_s=float(item.get("duration_s") or 30.0), lyrics=lyrics,
                seed=int(item["seed"]) if item.get("seed") is not None else None,
                commercial=bool(item.get("commercial", False)))
            return {
                "raw_wav": raw,
                "blueprint": {"song_engine": "ace-step", "bridge": result},
                "seed_used": item.get("seed"),
                "render_engine": "ace-step",
                "model_name": "ace-step-1.5-turbo",
            }
        except Exception as e:
            raise _err("MODEL_UNAVAILABLE",
                       f"ACE-Step via bridge indisponível: {str(e)[:400]} "
                       "(instale/inicie o Mirli ou remova song_engine do item)") from e
    character_id = str(item.get("character_id") or "").strip()

    parsed = _parse_song_sections(lyrics)
    if parsed:
        sections = parsed
        structure_source = "bracket-sections"
        loop_from = next((i for i, s in enumerate(sections) if s["type"] == "chorus"), 0)
        prelim_bpm = float(item["bpm"]) if item.get("bpm") else 0.0
        structure_info: dict[str, Any] = {"source": structure_source, "loop_from_index": loop_from, "sections": sections}
    else:
        prelim_bpm = float(item["bpm"]) if item.get("bpm") else 0.0
        st = structure_lyrics(lyrics=lyrics, prompt=style_prompt, style=str(item.get("mood") or ""), duration=float(item.get("duration_s") or 30.0), bpm=prelim_bpm, model=str(item.get("model") or ""))
        sections = st.get("sections") or []
        loop_from = int(st.get("loop_from_index") or 0)
        structure_info = {"source": st.get("source"), "model_used": st.get("model_used"), "loop_from_index": loop_from, "sections": sections}

    # Blueprint musical (precisamos do BPM antes de montar os vocais)
    bp = generate_audio_blueprint(
        prompt=style_prompt, category="music",
        style=str(item.get("mood") or ""), duration=float(item.get("duration_s") or 30.0),
        model=str(item.get("model") or ""),
    )
    if item.get("bpm"):
        try:
            bp["bpm"] = int(item["bpm"])
        except Exception:
            pass
    if item.get("seed") is not None:
        try:
            bp["seed"] = int(item["seed"])
        except Exception:
            pass
    try:
        bp["reverb_mix"] = min(float(bp.get("reverb_mix", 0.25) or 0.0), 0.25)
        bp["delay_mix"] = min(float(bp.get("delay_mix", 0.2) or 0.0), 0.25)
    except Exception:
        bp["reverb_mix"] = 0.25
        bp["delay_mix"] = 0.2
    _check_cancel(cancel_check)

    if not character_id:
        duration = float(item.get("duration_s") or 30.0)
        progress(35, "sintetizando instrumental (sem vocal)")
        raw = str(Path(work_dir) / "song_raw.wav")
        synthesize_music(bp, duration, raw, out_mid=str(Path(work_dir) / "song.mid"))
        return {"raw_wav": raw, "blueprint": {"music": bp, "lyric_structure": structure_info}, "seed_used": bp.get("seed"), "model_name": bp.get("model_used") or "procedural-fallback"}

    cfg = character_voice_config(character_id, pitch_offset=item.get("pitch_offset", "+2Hz"), rate_offset=item.get("rate_offset", "+10%"), effect=str(item.get("voice_effect") or ""))
    bpm_val = float(bp.get("bpm", 0) or 0)
    intro_sec = float(min(2.5, max(1.0, 240.0 / bpm_val))) if 40 <= bpm_val <= 200 else 1.0

    clip_paths: list[str] = []
    for si, sec in enumerate(sections):
        _check_cancel(cancel_check)
        progress(35, "sintetizando vocais da música")
        sec_text = " ".join(str(sec.get("text", "")).split())
        if not sec_text:
            continue
        cw = str(Path(work_dir) / f"song_sec{si}.wav")
        res = generate_neural_speech(
            text=sec_text, output_wav=cw, voice=cfg["voice"],
            pitch_offset=cfg["pitch_offset"], rate_offset=cfg["rate_offset"],
            effect=cfg["effect"] or None,
            engine=str(item.get("tts_engine") or cfg.get("google_provider") or cfg.get("tts_engine") or "edge"),
            voice_model=str(item.get("voice_model") or cfg.get("google_voice_id") or cfg.get("voice_model") or ""),
            style=str(item.get("voice_style") or cfg.get("google_voice_style") or ""),
            pin_voice=True,
        )
        if not res.get("ok"):
            raise _err("GENERATION_FAILED", f"TTS falhou na seção {sec.get('type')}")
        clip_paths.append(cw)

    if not clip_paths:
        raise _err("GENERATION_FAILED", "Nenhuma seção vocal foi sintetizada.")

    if item.get("duration_s"):
        duration = float(item["duration_s"])
    else:
        est = intro_sec + 4.0
        for p in clip_paths:
            est += float(probe_duration(p) or 3.0) + 0.5
        duration = est

    progress(50, "sintetizando instrumental")
    raw_music = str(Path(work_dir) / "song_music.wav")
    synthesize_music(bp, duration, raw_music, out_mid=str(Path(work_dir) / "song.mid"))

    assembled = str(Path(work_dir) / "song_vocal.wav")
    asm = assemble_vocal_track(clip_paths, duration, assembled, intro_sec=intro_sec, gap_sec=0.5, loop_from_index=loop_from)
    if not asm.get("ok"):
        raise _err("GENERATION_FAILED", f"Falha ao montar vocal da música: {asm.get('error')}")

    segments = []
    for seg in asm.get("segments", []):
        meta = sections[seg["index"]] if seg["index"] < len(sections) else {}
        segments.append({**seg, "type": meta.get("type"), "text": str(meta.get("text", ""))[:80]})
    structure_info["segments"] = segments
    structure_info["intro_sec"] = intro_sec

    progress(65, "mixando vocal sobre a música")
    mixed = str(Path(work_dir) / "song_mixed.wav")
    mix_res = mix_vocal_with_music(raw_music, assembled, mixed, vocal_volume=1.4, music_duck_volume=0.55)
    if not mix_res.get("ok"):
        raise _err("GENERATION_FAILED", f"Falha na mixagem da música cantada: {mix_res.get('error')}")

    return {"raw_wav": mixed, "blueprint": {"music": bp, "lyric_structure": structure_info, "character_id": character_id}, "seed_used": bp.get("seed"), "model_name": bp.get("model_used") or "procedural-fallback"}


_DISPATCH = {
    "music": _gen_music_like,
    "sfx": _gen_sfx_like,
    "ambience": _gen_ambience_like,
    "voice": _gen_voice_like,
    "song": _gen_song_like,
}


def _execute_item(resolved: dict[str, Any], work_dir: Path, progress: Callable, cancel_check) -> dict[str, Any]:
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    started = _now_iso()
    t0 = time.time()
    dest = Path(resolved["dest_path"])
    validate_allowed(dest)

    gen_fn = _DISPATCH[resolved["type"]]
    gen = gen_fn(resolved, work_dir, progress, cancel_check)
    _check_cancel(cancel_check)

    progress(75, "exportando ogg normalizado")
    exp = _export_final(gen["raw_wav"], dest, work_dir, "main", float(resolved["loudness_lufs"]),
                        bool(resolved.get("loop")), channels=int(resolved.get("channels", 2)))

    stems_report = []
    for stem in (resolved.get("stems") or []):
        _check_cancel(cancel_check)
        stem_raw = str(work_dir / f"stem_{stem}.wav")
        orchestra_stem = (gen.get("stem_wavs") or {}).get(stem)
        if orchestra_stem:
            stem_raw = orchestra_stem
            stem_kind = "orchestra_naipe"
        else:
            _make_stem_raw(gen["raw_wav"], stem, stem_raw)
            stem_kind = "simulated_filter"
        stem_dest = dest.with_name(f"{dest.stem}_{stem}.ogg")
        validate_allowed(stem_dest)
        sexp = _export_final(stem_raw, stem_dest, work_dir, f"stem_{stem}", float(resolved["loudness_lufs"]),
                             bool(resolved.get("loop")), channels=int(resolved.get("channels", 2)))
        stems_report.append({
            "stem": stem,
            "kind": stem_kind,
            "path": str(stem_dest),
            "loudness_lufs": sexp.get("loudness_lufs"),
            "peak_db": sexp.get("peak_db"),
            "duration_s": sexp.get("duration_s"),
            "loop_seamless": sexp.get("loop_seamless"),
            "loop_metrics": sexp.get("loop_metrics"),
            "sha256": sexp.get("sha256"),
        })

    finished = _now_iso()
    report: dict[str, Any] = {
        "status": "ok",
        "path": str(dest),
        "duration_s": exp.get("duration_s"),
        "loudness_lufs": exp.get("loudness_lufs"),
        "peak_db": exp.get("peak_db"),
        "loop_seamless": exp.get("loop_seamless"),
        "loop_metrics": exp.get("loop_metrics"),
        "sha256": exp.get("sha256"),
        "blueprint": gen.get("blueprint"),
        "model_name": gen.get("model_name"),
        "model_version": MECHA_VERSION,
        "seed": resolved.get("seed"),
        "seed_used": gen.get("seed_used"),
        "execution_mode": resolved.get("mode"),
        "mode_source": resolved.get("mode_source"),
        "params_hash": resolved.get("params_hash"),
        "started_at": started,
        "finished_at": finished,
        "elapsed_s": round(time.time() - t0, 2),
    }
    if gen.get("timings") is not None:
        report["timings"] = gen.get("timings")
    if gen.get("word_timings") is not None:
        report["word_timings"] = gen.get("word_timings")
        report["timings_kind"] = gen.get("timings_kind")
    if stems_report:
        report["stems"] = stems_report
    return report


# ---------------------------------------------------------------------------
# Manifest: validação, resolução, hash, registro e execução em lote
# ---------------------------------------------------------------------------

def _defaults_for(defaults: dict[str, Any], typ: str) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for k in ("duration_s", "loop", "seed", "loudness_lufs", "keep_work", "mode", "count", "channels"):
        if k in defaults:
            merged[k] = defaults[k]
    if "duration" in defaults and "duration_s" not in merged:
        merged["duration_s"] = defaults["duration"]
    per = defaults.get(typ)
    if isinstance(per, dict):
        for k, v in per.items():
            merged[k] = v
    return merged


def _loudness_target(item: dict[str, Any], defaults_merged: dict[str, Any], typ: str) -> float:
    cfg = load_config()
    for src in (item, defaults_merged):
        for k in ("loudness_lufs", "loudness_target", "loudness"):
            if src.get(k) is not None:
                try:
                    return float(src[k])
                except Exception:
                    pass
    per_cfg = (cfg.get("loudness_lufs") or {}).get(typ)
    return float(per_cfg if per_cfg is not None else -16.0)


def compute_params_hash(resolved_like: dict[str, Any]) -> str:
    canonical = json.dumps(resolved_like, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _resolve_item(raw: dict[str, Any], defaults: dict[str, Any], out_root: Path) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise _err("INVALID_ITEM", "Item do manifest não é um objeto JSON.")
    item_id = str(raw.get("id") or "").strip()
    if not item_id:
        raise _err("INVALID_ITEM", "Item sem campo id.")
    typ = str(raw.get("type") or "").strip().lower()
    if typ not in VALID_TYPES:
        raise _err("INVALID_ITEM", f"Item {item_id}: type inválido '{typ}' (use {VALID_TYPES}).")

    cfg = load_config()
    ceilings = cfg.get("ceilings") or {}
    dm = _defaults_for(defaults or {}, typ)

    out_value = raw.get("out") or raw.get("out_path") or raw.get("out_name") or ""
    dest = resolve_destination(str(out_value), out_root)

    default_duration = {"music": 30.0, "sfx": 2.0, "ambience": 60.0, "voice": 0.0, "song": 30.0}[typ]
    duration_raw = raw.get("duration_s", dm.get("duration_s", default_duration))
    try:
        duration = float(duration_raw) if duration_raw is not None else default_duration
    except Exception:
        raise _err("INVALID_ITEM", f"Item {item_id}: duration_s inválida.")

    if typ == "sfx" and duration > float(ceilings.get("sfx_s", 30)):
        raise _err("INVALID_ITEM", f"Item {item_id}: duração SFX acima do teto ({ceilings.get('sfx_s')}s).")
    if typ in ("music", "ambience", "song"):
        cap = float(ceilings.get(f"{typ}_s", ceilings.get("music_s", 600)))
        if duration > cap:
            raise _err("INVALID_ITEM", f"Item {item_id}: duração acima do teto ({cap}s).")

    if typ == "voice":
        text = str(raw.get("text") or "")
        if not text.strip():
            raise _err("INVALID_ITEM", f"Item {item_id}: campo text é obrigatório para voice.")
        if len(text) > int(ceilings.get("voice_max_chars", 2000)):
            raise _err("INVALID_ITEM", f"Item {item_id}: texto acima do limite de {ceilings.get('voice_max_chars')} caracteres.")
        if not str(raw.get("character_id") or "").strip():
            raise _err("INVALID_ITEM", f"Item {item_id}: character_id é obrigatório para voice.")
    if typ == "song":
        if not str(raw.get("lyrics") or "").strip():
            raise _err("INVALID_ITEM", f"Item {item_id}: campo lyrics é obrigatório para song.")
        if not (str(raw.get("style_prompt") or raw.get("prompt") or "").strip()):
            raise _err("INVALID_ITEM", f"Item {item_id}: style_prompt é obrigatório para song.")
    if typ in ("music", "sfx", "ambience") and not str(raw.get("prompt") or "").strip():
        raise _err("INVALID_ITEM", f"Item {item_id}: campo prompt é obrigatório para {typ}.")

    stems = raw.get("stems") or []
    if stems:
        if not isinstance(stems, list) or any(s not in STEM_FILTERS for s in stems):
            raise _err("INVALID_ITEM", f"Item {item_id}: stems inválidos (use apenas {list(STEM_FILTERS)}).")

    render_engine = str(raw.get("render_engine") or dm.get("render_engine") or "dsp").strip().lower()
    if typ == "music" and render_engine not in ("dsp", "fluidsynth", "hybrid", "orchestra", "stable-audio"):
        raise _err("INVALID_ITEM", f"Item {item_id}: render_engine inválido '{render_engine}' (use dsp|fluidsynth|hybrid|orchestra|stable-audio).")
    if typ in ("sfx", "ambience") and render_engine not in ("dsp", "stable-audio", "dasheng"):
        raise _err("INVALID_ITEM", f"Item {item_id}: render_engine inválido '{render_engine}' p/ {typ} (use dsp|stable-audio|dasheng).")
    tts_engine = str(raw.get("tts_engine") or dm.get("tts_engine") or "edge").strip().lower()
    if typ in ("voice", "song") and tts_engine not in (
            "edge", "piper", "kokoro", "gemini", "google-cloud", "google_gemini_tts", "google_cloud_tts", "bridge"):
        raise _err("INVALID_ITEM",
                   f"Item {item_id}: tts_engine inválido '{tts_engine}' "
                   "(use edge|piper|kokoro|gemini|google-cloud|bridge).")
    if raw.get("voice_style") and not isinstance(raw.get("voice_style"), str):
        raise _err("INVALID_ITEM", f"Item {item_id}: voice_style deve ser texto.")
    song_engine = str(raw.get("song_engine") or dm.get("song_engine") or "").strip().lower()
    if song_engine and (typ != "song" or song_engine != "ace-step"):
        raise _err("INVALID_ITEM", f"Item {item_id}: song_engine inválido '{song_engine}' (use ace-step em itens song).")
    # count (variantes 7.8.2): inteiro 1..8 (expansão acontece no run_manifest)
    _count_raw = raw.get("count", dm.get("count", 1))
    if isinstance(_count_raw, bool) or not str(_count_raw).strip().lstrip("-").isdigit():
        raise _err("INVALID_ITEM", f"Item {item_id}: count deve ser inteiro entre 1 e 8.")
    count_val = int(_count_raw)
    if not 1 <= count_val <= 8:
        raise _err("INVALID_ITEM", f"Item {item_id}: count deve ser inteiro entre 1 e 8.")
    # channels (mono 3D ou estéreo)
    _ch_raw = str(raw.get("channels", dm.get("channels", "stereo"))).strip().lower()
    channels_val = {"mono": 1, "1": 1, "stereo": 2, "2": 2}.get(_ch_raw)
    if channels_val is None:
        raise _err("INVALID_ITEM", f"Item {item_id}: channels inválido '{_ch_raw}' (use mono|stereo).")
    try:
        exec_mode, exec_source = resolve_mode(raw.get("mode") or dm.get("mode"))
    except ValueError as e:
        raise _err("INVALID_ITEM", f"Item {item_id}: {e}") from e

    loop_default = {"music": True, "ambience": True, "sfx": False, "voice": False, "song": False}[typ]
    loop_val = raw.get("loop", dm.get("loop", loop_default))
    seed_val = raw.get("seed", dm.get("seed"))
    loudness = _loudness_target(raw, dm, typ)

    # Snapshot de voz resolvida (para o hash mudar se o personagem mudar de voz)
    voice_snapshot: dict[str, Any] = {}
    if typ in ("voice", "song") and str(raw.get("character_id") or "").strip():
        ch = find_character(str(raw["character_id"]))
        if ch:
            voice_snapshot = {
                "character_id": ch.get("id"),
                "voice_profile": ch.get("voice_profile"),
                "voice_effect": ch.get("voice_effect", ""),
                "tts_engine": tts_engine,
                "voice_model": raw.get("voice_model", ""),
                "pitch_offset": ch.get("pitch_offset", "+0Hz"),
                "rate_offset": ch.get("rate_offset", "+0%"),
            }
        else:
            voice_snapshot = {"character_id": str(raw["character_id"]), "voice_profile": None}

    resolved: dict[str, Any] = {
        "id": item_id,
        "type": typ,
        "out": str(out_value),
        "dest_path": str(dest),
        "prompt": raw.get("prompt", ""),
        "style_prompt": raw.get("style_prompt", ""),
        "text": raw.get("text", ""),
        "lyrics": raw.get("lyrics", ""),
        "character_id": raw.get("character_id", ""),
        "voice_effect": raw.get("voice_effect", ""),
        "emotion": raw.get("emotion", "neutral"),
        "pitch_offset": raw.get("pitch_offset", "+0Hz"),
        "rate_offset": raw.get("rate_offset", "+0%"),
        "mood": raw.get("mood", ""),
        "instruments": raw.get("instruments", ""),
        "lead_timbre": raw.get("lead_timbre", ""),
        "bass_style": raw.get("bass_style", ""),
        "drum_style": raw.get("drum_style", ""),
        "melody_density": raw.get("melody_density"),
        "sfx_type": raw.get("sfx_type", ""),
        "model": raw.get("model", ""),
        "bpm": raw.get("bpm"),
        "musical_key": raw.get("musical_key", ""),
        "render_engine": render_engine,
        "soundfont": raw.get("soundfont", ""),
        "tts_engine": tts_engine,
        "voice_model": raw.get("voice_model", ""),
        "song_engine": song_engine,
        "count": count_val,
        "channels": channels_val,
        "choir": bool(raw.get("choir", dm.get("choir", False))),
        "mode": exec_mode,
        "mode_source": exec_source,
        "duration_s": duration,
        "loop": bool(loop_val),
        "seed": seed_val,
        "stems": list(stems),
        "loudness_lufs": loudness,
        "keep_work": bool(raw.get("keep_work", dm.get("keep_work", cfg.get("keep_work", False)))),
        "voice_snapshot": voice_snapshot,
    }

    hash_payload = {k: v for k, v in resolved.items() if k != "dest_path"}
    resolved["params_hash"] = compute_params_hash(hash_payload)
    return resolved


def validate_manifest(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise _err("INVALID_MANIFEST", "Manifest não é um objeto JSON.")
    if data.get("contract_version") != CONTRACT_VERSION:
        raise _err("INVALID_MANIFEST", f"contract_version deve ser {CONTRACT_VERSION}.")
    items = data.get("items")
    if not isinstance(items, list) or not items:
        raise _err("INVALID_MANIFEST", "Manifest sem items (lista não vazia obrigatória).")
    ids = [str(it.get("id")) for it in items if isinstance(it, dict) and it.get("id")]
    if len(ids) != len(set(ids)):
        raise _err("INVALID_MANIFEST", "Manifest com ids duplicados.")
    return {"defaults": data.get("defaults") or {}, "items": items}


def validate_manifest_file(manifest_path: str) -> dict[str, Any]:
    """Valida manifesto sem renderizar: schema + resolução de itens + personagens."""
    mpath = Path(manifest_path).resolve()
    if not mpath.exists():
        raise _err("INVALID_MANIFEST", f"Manifest não encontrado: {mpath}")
    try:
        data = json.loads(mpath.read_text(encoding="utf-8"))
    except Exception as e:
        raise _err("INVALID_MANIFEST", f"Manifest JSON inválido: {e}")
    manifest = validate_manifest(data)
    root = default_out_root()
    items: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for raw in manifest["items"]:
        raw_id = str(raw.get("id")) if isinstance(raw, dict) else "?"
        try:
            resolved = _resolve_item(raw, manifest["defaults"], root)
            if resolved["type"] in ("voice", "song") and resolved.get("character_id"):
                if find_character(str(resolved["character_id"])) is None:
                    raise _err("INVALID_ITEM",
                               f"Item {raw_id}: personagem inexistente '{resolved['character_id']}'.")
        except MechaError as e:
            errors.append({"id": raw_id, **e.to_dict()})
            continue
        items.append({
            "id": resolved["id"], "type": resolved["type"], "out": resolved["out"],
            "duration_s": resolved["duration_s"], "loop": resolved["loop"],
            "seed": resolved["seed"], "render_engine": resolved.get("render_engine", "dsp"),
            "tts_engine": resolved.get("tts_engine", "edge"),
        })
    return {
        "status": "error" if errors else "ok",
        "manifest_path": str(mpath),
        "total": len(manifest["items"]),
        "valid": len(items),
        "errors": errors,
        "items": items,
    }


def _load_registry(out_root: Path) -> dict[str, Any]:
    p = Path(out_root) / "mecha_registry.json"
    try:
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
    except Exception:
        pass
    return {}


def _save_registry(out_root: Path, registry: dict[str, Any]) -> None:
    p = Path(out_root) / "mecha_registry.json"
    tmp = p.with_suffix(".tmp.json")
    tmp.write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def _append_provenance(entry: dict[str, Any]) -> None:
    try:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        with open(PROVENANCE_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _expand_count_variants(raw_items: list[Any], defaults: dict[str, Any],
                           count_override: int | None = None) -> list[Any]:
    """Expande `count` (Épico 7.8.2) em variantes determinísticas (_v2, _v3…) com seed+k."""
    expanded: list[Any] = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            expanded.append(raw)
            continue
        typ = str(raw.get("type") or "")
        dm = _defaults_for(defaults or {}, typ)
        raw_count = count_override if count_override is not None else raw.get("count", dm.get("count", 1))
        if isinstance(raw_count, bool) or not str(raw_count).strip().lstrip("-").isdigit():
            raise _err("INVALID_MANIFEST", f"Item {raw.get('id')}: count deve ser inteiro entre 1 e 8.")
        count = int(raw_count)
        if not 1 <= count <= 8:
            raise _err("INVALID_MANIFEST", f"Item {raw.get('id')}: count deve ser inteiro entre 1 e 8.")
        for n in range(count):
            variant = dict(raw)
            variant.pop("count", None)
            if n > 0:
                variant["id"] = f"{raw.get('id')}_v{n + 1}"
                out_path = Path(str(raw.get("out") or raw.get("out_path") or raw.get("out_name") or "out.ogg"))
                variant["out"] = str(out_path.with_name(f"{out_path.stem}_v{n + 1}{out_path.suffix}"))
                if isinstance(variant.get("seed"), int):
                    variant["seed"] = int(variant["seed"]) + n
                variant["variant_index"] = n + 1
            expanded.append(variant)
    return expanded


def run_manifest(
    manifest_path: str,
    out_root: str | None = None,
    only: list[str] | None = None,
    force: bool = False,
    work_root: Path | None = None,
    progress_cb: Callable[[dict[str, Any]], None] | None = None,
    cancel_check: Callable[[], None] | None = None,
    count_override: int | None = None,
) -> dict[str, Any]:
    def emit(kind: str, payload: dict[str, Any]) -> None:
        if progress_cb:
            try:
                progress_cb({"kind": kind, **payload})
            except Exception:
                pass

    mpath = Path(manifest_path).resolve()
    if not mpath.exists():
        raise _err("INVALID_MANIFEST", f"Manifest não encontrado: {mpath}")
    try:
        data = json.loads(mpath.read_text(encoding="utf-8"))
    except Exception as e:
        raise _err("INVALID_MANIFEST", f"Manifest JSON inválido: {e}")
    manifest = validate_manifest(data)
    defaults = manifest["defaults"]
    raw_items = manifest["items"]

    if only:
        known = {str(it.get("id")) for it in raw_items if isinstance(it, dict)}
        unknown = [o for o in only if o not in known]
        if unknown:
            raise _err("INVALID_MANIFEST", f"IDs pedidos não existem no manifest: {unknown}")
        raw_items = [it for it in raw_items if str(it.get("id")) in set(only)]

    raw_items = _expand_count_variants(raw_items, defaults, count_override=count_override)

    root = Path(out_root).resolve() if out_root else default_out_root()
    validate_allowed(root)
    root.mkdir(parents=True, exist_ok=True)

    registry = _load_registry(root)
    batch_work = Path(work_root) if work_root else (WORK_ROOT / uuid.uuid4().hex[:12])
    batch_work.mkdir(parents=True, exist_ok=True)

    report_items: list[dict[str, Any]] = []
    started_all = _now_iso()

    for raw in raw_items:
        if cancel_check:
            try:
                cancel_check()
            except MechaError:
                raise
        raw_id = str(raw.get("id")) if isinstance(raw, dict) else "?"
        emit("item_start", {"id": raw_id})
        item_started = _now_iso()
        try:
            resolved = _resolve_item(raw, defaults, root)
        except MechaError as e:
            entry = {
                "id": raw_id, "status": "error", "error": e.to_dict(),
                "started_at": item_started, "finished_at": _now_iso(),
            }
            report_items.append(entry)
            _append_provenance(entry)
            emit("item_error", {"id": raw_id, "error": e.to_dict()})
            continue

        dest = Path(resolved["dest_path"])
        reg = registry.get(resolved["id"]) or {}
        if (not force) and reg.get("params_hash") == resolved["params_hash"] and dest.exists():
            entry = {
                "id": resolved["id"], "type": resolved["type"], "status": "skipped",
                "path": str(dest), "params_hash": resolved["params_hash"],
                "sha256": reg.get("sha256"), "started_at": item_started, "finished_at": _now_iso(),
                "duration_s": reg.get("duration_s"), "loudness_lufs": reg.get("loudness_lufs"),
                "peak_db": reg.get("peak_db"), "loop_seamless": reg.get("loop_seamless"),
            }
            report_items.append(entry)
            _append_provenance(entry)
            emit("item_skip", {"id": resolved["id"], "path": str(dest)})
            continue

        item_work = batch_work / _slugify(resolved["id"])
        item_work.mkdir(parents=True, exist_ok=True)

        def _prog(pct, stage, _id=resolved["id"]):
            emit("item_progress", {"id": _id, "progress_pct": pct, "stage": stage})

        try:
            result = _execute_item(resolved, item_work, _prog, cancel_check)
            entry = {"id": resolved["id"], "type": resolved["type"], **result}
            registry[resolved["id"]] = {
                "params_hash": resolved["params_hash"],
                "path": str(dest),
                "sha256": result.get("sha256"),
                "duration_s": result.get("duration_s"),
                "loudness_lufs": result.get("loudness_lufs"),
                "peak_db": result.get("peak_db"),
                "loop_seamless": result.get("loop_seamless"),
                "updated_at": _now_iso(),
            }
            _save_registry(root, registry)
            report_items.append(entry)
            _append_provenance(entry)
            emit("item_done", {"id": resolved["id"], "path": str(dest)})
        except MechaError as e:
            entry = {
                "id": resolved["id"], "type": resolved["type"], "status": "error",
                "error": e.to_dict(), "params_hash": resolved.get("params_hash"),
                "started_at": item_started, "finished_at": _now_iso(),
            }
            report_items.append(entry)
            _append_provenance(entry)
            emit("item_error", {"id": resolved["id"], "error": e.to_dict()})
        except Exception as e:
            entry = {
                "id": resolved["id"], "type": resolved["type"], "status": "error",
                "error": {"code": "GENERATION_FAILED", "message": str(e)[:800]},
                "params_hash": resolved.get("params_hash"),
                "started_at": item_started, "finished_at": _now_iso(),
            }
            report_items.append(entry)
            _append_provenance(entry)
            emit("item_error", {"id": resolved["id"], "error": entry["error"]})
        finally:
            if not resolved.get("keep_work"):
                shutil.rmtree(item_work, ignore_errors=True)

    total = len(report_items)
    ok = sum(1 for i in report_items if i.get("status") == "ok")
    skipped = sum(1 for i in report_items if i.get("status") == "skipped")
    failed = sum(1 for i in report_items if i.get("status") == "error")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_path = root / f"mecha_report_{ts}.json"
    report = {
        "contract_version": CONTRACT_VERSION,
        "mecha_version": MECHA_VERSION,
        "manifest_path": str(mpath),
        "out_root": str(root),
        "started_at": started_all,
        "finished_at": _now_iso(),
        "total": total, "ok": ok, "skipped": skipped, "failed": failed,
        "items": report_items,
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if not load_config().get("keep_work"):
        shutil.rmtree(batch_work, ignore_errors=True)

    return {
        "report_path": str(report_path),
        "total": total, "ok": ok, "skipped": skipped, "failed": failed,
        "items": report_items,
    }


def _execute_single(item: dict[str, Any], job_id: str, progress: Callable, cancel_check) -> dict[str, Any]:
    root = default_out_root()
    resolved = _resolve_item(item, {}, root)
    dest = Path(resolved["dest_path"])
    registry = _load_registry(root)
    reg = registry.get(resolved["id"]) or {}
    if (not item.get("force")) and reg.get("params_hash") == resolved["params_hash"] and dest.exists():
        return {
            "id": resolved["id"], "type": resolved["type"], "status": "skipped",
            "path": str(dest), "params_hash": resolved["params_hash"],
            "duration_s": reg.get("duration_s"), "loudness_lufs": reg.get("loudness_lufs"),
            "peak_db": reg.get("peak_db"), "loop_seamless": reg.get("loop_seamless"),
            "sha256": reg.get("sha256"),
        }
    work_dir = WORK_ROOT / job_id
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        result = _execute_item(resolved, work_dir, progress, cancel_check)
    finally:
        if not resolved.get("keep_work"):
            shutil.rmtree(work_dir, ignore_errors=True)
    entry = {"id": resolved["id"], "type": resolved["type"], **result}
    registry[resolved["id"]] = {
        "params_hash": resolved["params_hash"], "path": str(dest),
        "sha256": result.get("sha256"), "duration_s": result.get("duration_s"),
        "loudness_lufs": result.get("loudness_lufs"), "peak_db": result.get("peak_db"),
        "loop_seamless": result.get("loop_seamless"), "updated_at": _now_iso(),
    }
    _save_registry(root, registry)
    _append_provenance(entry)
    return entry


def run_selftest_sync(progress: Callable | None = None, cancel_check=None) -> dict[str, Any]:
    def _prog(pct, stage):
        if progress:
            progress(pct, stage)

    item = {
        "id": "mecha_selftest", "type": "sfx",
        "out": f"selftest/mecha_selftest_{int(time.time())}.ogg",
        "prompt": "short soft electronic UI click", "duration_s": 1.2, "loop": False,
    }
    resolved = _resolve_item(item, {}, default_out_root())
    work_dir = WORK_ROOT / f"selftest_{uuid.uuid4().hex[:8]}"
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        result = _execute_item(resolved, work_dir, _prog, cancel_check)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
    return {
        "ok": result.get("status") == "ok",
        "path": result.get("path"),
        "duration_s": result.get("duration_s"),
        "loudness_lufs": result.get("loudness_lufs"),
        "peak_db": result.get("peak_db"),
        "sha256": result.get("sha256"),
        "params_hash": result.get("params_hash"),
    }


# ---------------------------------------------------------------------------
# Fila serial (um worker; gerações nunca em paralelo)
# ---------------------------------------------------------------------------

class _Job:
    def __init__(self, job_id: str, kind: str, fn):
        self.id = job_id
        self.kind = kind
        self.fn = fn
        self.status = "queued"
        self.progress_pct = 0
        self.stage = "queued"
        self.started_at: str | None = None
        self.finished_at: str | None = None
        self.result: dict[str, Any] | None = None
        self.error: dict[str, Any] | None = None
        self.event = threading.Event()
        self.cancel_event = threading.Event()
        self.elapsed_s: float | None = None


class JobManager:
    def __init__(self):
        self._queue: queue.Queue[str] = queue.Queue()
        self._jobs: dict[str, _Job] = {}
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._stats: dict[str, list[float]] = {}

    def _ensure_worker(self):
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(target=self._worker_loop, name="mecha-worker", daemon=True)
            self._worker.start()

    def submit(self, kind: str, fn) -> _Job:
        self._ensure_worker()
        job = _Job(uuid.uuid4().hex, kind, fn)
        with self._lock:
            self._jobs[job.id] = job
        self._queue.put(job.id)
        return job

    def snapshot(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            return {
                "job_id": job.id,
                "status": job.status,
                "progress_pct": job.progress_pct,
                "stage": job.stage,
                "started_at": job.started_at,
                "finished_at": job.finished_at,
                "result": job.result,
                "error": job.error,
            }

    def counts(self) -> dict[str, int]:
        with self._lock:
            running = sum(1 for j in self._jobs.values() if j.status == "running")
            pending = sum(1 for j in self._jobs.values() if j.status == "queued")
        return {"running": running, "pending": pending}

    def averages(self) -> dict[str, float]:
        with self._lock:
            return {k: round(sum(v) / len(v), 2) for k, v in self._stats.items() if v}

    def cancel(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            job.cancel_event.set()
            if job.status == "queued":
                job.status = "cancelled"
                job.stage = "cancelled"
                job.finished_at = _now_iso()
                job.error = {"code": "CANCELLED", "message": "Job cancelado antes de iniciar."}
                job.event.set()
            elif job.status == "running":
                job.stage = "cancelling"
            return self.snapshot(job_id)

    def _worker_loop(self):
        while True:
            job_id = self._queue.get()
            try:
                with self._lock:
                    job = self._jobs.get(job_id)
                if job is None:
                    continue
                if job.cancel_event.is_set() or job.status == "cancelled":
                    if job.status != "cancelled":
                        job.status = "cancelled"
                        job.stage = "cancelled"
                        job.finished_at = _now_iso()
                        job.error = {"code": "CANCELLED", "message": "Job cancelado."}
                    job.event.set()
                    continue

                t0 = time.time()
                job.status = "running"
                job.stage = "running"
                job.progress_pct = 5
                job.started_at = _now_iso()

                def _cb(pct, stage, _job=job):
                    with self._lock:
                        _job.progress_pct = int(max(0, min(100, pct)))
                        _job.stage = str(stage)

                def _cancel_check(_job=job):
                    if _job.cancel_event.is_set():
                        raise _err("CANCELLED", "Job cancelado pelo chamador.")

                try:
                    result = job.fn(job.id, _cb, _cancel_check)
                    job.result = result
                    job.status = "done"
                    job.progress_pct = 100
                    job.stage = "done"
                except MechaError as e:
                    job.status = "cancelled" if e.code == "CANCELLED" else "error"
                    job.stage = job.status
                    job.error = e.to_dict()
                except Exception as e:
                    job.status = "error"
                    job.stage = "error"
                    job.error = {"code": "GENERATION_FAILED", "message": str(e)[:800]}
                finally:
                    job.finished_at = _now_iso()
                    job.elapsed_s = round(time.time() - t0, 2)
                    with self._lock:
                        self._stats.setdefault(job.kind, []).append(job.elapsed_s)
                    job.event.set()
            finally:
                self._queue.task_done()


JOB_MANAGER = JobManager()


def _submit_and_wait(kind: str, fn, wait: bool = True, timeout_s: float = 600) -> dict[str, Any]:
    job = JOB_MANAGER.submit(kind, fn)
    if not wait:
        return {"job_id": job.id, "status": "queued"}
    finished = job.event.wait(max(0.1, float(timeout_s)))
    snap = JOB_MANAGER.snapshot(job.id) or {}
    if not finished:
        return {
            "job_id": job.id, "status": "running",
            "progress_pct": snap.get("progress_pct"), "stage": snap.get("stage"),
        }
    if snap.get("status") in ("error", "cancelled"):
        return {"job_id": job.id, "status": snap.get("status"), "error": snap.get("error")}
    result = dict(snap.get("result") or {})
    item_status = result.pop("status", None)
    out: dict[str, Any] = {"job_id": job.id, "status": "done"}
    if item_status is not None:
        out["item_status"] = item_status
    out.update(result)
    return out


def ingest_references_job(wait: bool = True, timeout_s: float = 1800) -> dict[str, Any]:
    """Ingestão incremental de REFERÊNCIAS/ como job na fila serial existente."""
    def _fn(job_id, progress, cancel_check):
        progress(10, "indexando REFERENCIAS (SHA-256 + MIR)")
        report = ingest_references()
        progress(95, "exportando schemas_catalog.jsonl")
        return report

    return _submit_and_wait("references_ingest", _fn, wait=wait, timeout_s=timeout_s)


def reference_search_hits(query: str = "", top_k: int = 5, category: str | None = None) -> list[dict[str, Any]]:
    hits = search_references(query=query, top_k=top_k, category=category or None)
    return [{"score": h["score"], **schema_summary(h["schema"])} for h in hits]


def compose_from_references(
    prompt: str, top_k: int = 5, duration_s: float = 30.0, category: str = ""
) -> dict[str, Any]:
    """RAG -> Ollama (ou fallback determinístico) -> manifesto-draft validado (sem renderizar)."""
    hits = search_references(query=prompt, top_k=top_k, category=category or None)
    schemas = [h["schema"] for h in hits]
    planned = compose_manifest_from_schemas(prompt, schemas, duration_s=duration_s)
    if planned:
        manifest = planned["manifest"]
        planner, model = planned["planner"], planned.get("model")
    else:
        manifest = fallback_manifest_from_schemas(prompt, schemas, duration_s=duration_s)
        planner, model = "fallback", None
    validate_manifest(manifest)
    return {
        "status": "ok",
        "planner": planner,
        "model": model,
        "sources": [{"score": h["score"], **schema_summary(h["schema"])} for h in hits],
        "manifest": manifest,
    }


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

def health_data() -> dict[str, Any]:
    ollama_h = check_ollama_health()
    models_out = []
    loaded_names = set()
    ollama_version = None
    try:
        import ollama as _ollama
        client = _ollama.Client()
        try:
            ps = client.ps()
            for m in ps.get("models", []):
                nm = m.get("name") or m.get("model")
                if nm:
                    loaded_names.add(nm)
        except Exception:
            pass
        try:
            resp = client._client.get("/api/version")
            ollama_version = resp.json().get("version")
        except Exception:
            pass
    except Exception:
        pass

    for name in (ollama_h.get("models") or []):
        models_out.append({"name": name, "loaded": name in loaded_names, "version": ollama_version})

    return {
        "contract_version": CONTRACT_VERSION,
        "mecha_version": MECHA_VERSION,
        "models": models_out,
        "voices_count": len(load_characters()),
        "ffmpeg_ok": bool(check_ffmpeg_health().get("available")),
        "ollama_ok": bool(ollama_h.get("connected")),
        "queue": JOB_MANAGER.counts(),
        "allowed_roots": [str(p) for p in allowed_roots()],
        "capabilities": {
            "music": True, "sfx": True, "ambience": True,
            "voice": True, "song": True, "stems": True,
            "references_ingest": True, "reference_search": True,
        },
        "references_count": references_count(),
        "fluidsynth": fluidsynth_health(),
        "avg_seconds_by_type": JOB_MANAGER.averages(),
        "execution_mode": mode_status(),
    }


load_characters()

mcp = MCPServer("mecha-audio")


# ---------------------------------------------------------------------------
# Tools MCP
# ---------------------------------------------------------------------------

@mcp.tool()
def mecha_health() -> dict[str, Any]:
    """Saúde do MECHA: contrato, modelos Ollama, FFmpeg, fila, raízes permitidas e capacidades."""
    try:
        return health_data()
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}
    except Exception as e:
        return {"status": "error", "error": {"code": "MODEL_UNAVAILABLE", "message": str(e)[:500]}}


@mcp.tool()
def mecha_ingest_references(wait: bool = True, timeout_s: float = 1800) -> dict[str, Any]:
    """Ingere REFERÊNCIAS/ (SHA-256 incremental + MIR) p/ SQLite RAG + schemas_catalog.jsonl."""
    try:
        return ingest_references_job(wait=wait, timeout_s=timeout_s)
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}
    except Exception as e:
        return {"status": "error", "error": {"code": "GENERATION_FAILED", "message": str(e)[:500]}}


@mcp.tool()
def mecha_reference_search(query: str = "", top_k: int = 5, category: str = "") -> dict[str, Any]:
    """Busca RAG nos schemas indexados (FTS5 + cosseno). Retorna hits resumidos."""
    try:
        hits = reference_search_hits(query=query, top_k=top_k, category=category or None)
        return {"status": "ok", "count": len(hits), "hits": hits}
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}
    except Exception as e:
        return {"status": "error", "error": {"code": "GENERATION_FAILED", "message": str(e)[:500]}}


@mcp.tool()
def mecha_compose_from_references(
    prompt: str, top_k: int = 5, duration_s: float = 30.0, category: str = ""
) -> dict[str, Any]:
    """Planeja um manifesto inédito a partir dos schemas RAG (Ollama ou fallback). Não renderiza."""
    try:
        return compose_from_references(prompt=prompt, top_k=top_k, duration_s=duration_s, category=category)
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}
    except Exception as e:
        return {"status": "error", "error": {"code": "MODEL_UNAVAILABLE", "message": str(e)[:500]}}


def _single_job(kind: str, item: dict[str, Any], wait: bool, timeout_s: float) -> dict[str, Any]:
    def _fn(job_id, progress, cancel_check):
        return _execute_single(item, job_id, progress, cancel_check)

    return _submit_and_wait(kind, _fn, wait=wait, timeout_s=timeout_s)


@mcp.tool()
def mecha_generate_music(
    prompt: str,
    out_name: str = "",
    out_path: str = "",
    duration_s: float = 30,
    mood: str = "",
    bpm: int = 0,
    musical_key: str = "",
    loop: bool = True,
    stems: list[str] | None = None,
    seed: int | None = None,
    render_engine: str = "dsp",
    soundfont: str = "",
    mode: str = "",
    choir: bool = False,
    wait: bool = True,
    timeout_s: float = 600,
    force: bool = False,
) -> dict[str, Any]:
    """Gera música instrumental (.ogg) a partir de prompt, com loop/stems/seed/render_engine/mode."""
    out = out_path or out_name
    base = re.sub(r"\.ogg$", "", Path(out).name) if out else "music"
    item = {
        "id": _slugify(base) or f"music_{uuid.uuid4().hex[:6]}",
        "type": "music", "out": out, "prompt": prompt, "duration_s": duration_s,
        "mood": mood, "bpm": bpm or None, "musical_key": musical_key,
        "loop": loop, "stems": stems or [], "seed": seed, "force": force,
        "render_engine": render_engine, "soundfont": soundfont,
        "mode": mode, "choir": choir,
    }
    try:
        return _single_job("music", item, wait, timeout_s)
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}


@mcp.tool()
def mecha_generate_sfx(
    prompt: str,
    out_name: str = "",
    out_path: str = "",
    duration_s: float = 2,
    loop: bool = False,
    seed: int | None = None,
    render_engine: str = "dsp",
    mode: str = "",
    wait: bool = True,
    timeout_s: float = 600,
    force: bool = False,
) -> dict[str, Any]:
    """Gera efeito sonoro (.ogg) a partir de prompt (render_engine dsp|stable-audio|dasheng)."""
    out = out_path or out_name
    base = re.sub(r"\.ogg$", "", Path(out).name) if out else "sfx"
    item = {
        "id": _slugify(base) or f"sfx_{uuid.uuid4().hex[:6]}",
        "type": "sfx", "out": out, "prompt": prompt, "duration_s": duration_s,
        "loop": loop, "seed": seed, "force": force,
        "render_engine": render_engine, "mode": mode,
    }
    try:
        return _single_job("sfx", item, wait, timeout_s)
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}


@mcp.tool()
def mecha_generate_ambience(
    prompt: str,
    out_name: str = "",
    out_path: str = "",
    duration_s: float = 60,
    loop: bool = True,
    seed: int | None = None,
    render_engine: str = "dsp",
    mode: str = "",
    wait: bool = True,
    timeout_s: float = 600,
    force: bool = False,
) -> dict[str, Any]:
    """Gera paisagem sonora ambiente contínua (.ogg)."""
    out = out_path or out_name
    base = re.sub(r"\.ogg$", "", Path(out).name) if out else "ambience"
    item = {
        "id": _slugify(base) or f"ambience_{uuid.uuid4().hex[:6]}",
        "type": "ambience", "out": out, "prompt": prompt, "duration_s": duration_s,
        "loop": loop, "seed": seed, "force": force,
        "render_engine": render_engine, "mode": mode,
    }
    try:
        return _single_job("ambience", item, wait, timeout_s)
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}


@mcp.tool()
def mecha_generate_voice(
    text: str,
    character_id: str,
    out_name: str = "",
    out_path: str = "",
    emotion: str = "neutral",
    voice_effect: str = "",
    pitch_offset: str = "+0Hz",
    rate_offset: str = "+0%",
    tts_engine: str = "edge",
    voice_model: str = "",
    voice_style: str = "",
    mode: str = "",
    seed: int | None = None,
    wait: bool = True,
    timeout_s: float = 600,
    force: bool = False,
) -> dict[str, Any]:
    """Gera fala de personagem (character_id obrigatório, resolvido no elenco). Timings por trecho."""
    out = out_path or out_name
    base = re.sub(r"\.ogg$", "", Path(out).name) if out else "voice"
    item = {
        "id": _slugify(base) or f"voice_{uuid.uuid4().hex[:6]}",
        "type": "voice", "out": out, "text": text, "character_id": character_id,
        "emotion": emotion, "voice_effect": voice_effect,
        "pitch_offset": pitch_offset, "rate_offset": rate_offset,
        "tts_engine": tts_engine, "voice_model": voice_model, "voice_style": voice_style,
        "mode": mode,
        "seed": seed, "force": force,
    }
    try:
        return _single_job("voice", item, wait, timeout_s)
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}


@mcp.tool()
def mecha_generate_song(
    lyrics: str,
    style_prompt: str,
    out_name: str = "",
    out_path: str = "",
    character_id: str = "",
    bpm: int = 0,
    mood: str = "",
    duration_s: float | None = None,
    song_engine: str = "",
    tts_engine: str = "edge",
    voice_model: str = "",
    voice_style: str = "",
    mode: str = "",
    seed: int | None = None,
    wait: bool = True,
    timeout_s: float = 600,
    force: bool = False,
) -> dict[str, Any]:
    """Gera música instrumental ou cantada. Lyrics aceita [verso]/[refrão]/[ponte]; sem character_id = instrumental."""
    out = out_path or out_name
    base = re.sub(r"\.ogg$", "", Path(out).name) if out else "song"
    item = {
        "id": _slugify(base) or f"song_{uuid.uuid4().hex[:6]}",
        "type": "song", "out": out, "lyrics": lyrics, "style_prompt": style_prompt,
        "character_id": character_id, "bpm": bpm or None, "mood": mood,
        "duration_s": duration_s, "seed": seed, "force": force,
        "song_engine": song_engine, "tts_engine": tts_engine,
        "voice_model": voice_model, "voice_style": voice_style, "mode": mode,
    }
    try:
        return _single_job("song", item, wait, timeout_s)
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}


@mcp.tool()
def mecha_batch(
    manifest_path: str,
    out_root: str = "",
    only: list[str] | None = None,
    force: bool = False,
    count: int = 0,
    wait: bool = True,
    timeout_s: float = 3600,
) -> dict[str, Any]:
    """Executa um manifest de lote (mesmo serviço da CLI), com relatório e idempotência."""
    def _fn(job_id, progress, cancel_check):
        def _cb(ev: dict[str, Any]):
            if ev.get("kind") == "item_start":
                progress(5, f"iniciando {ev.get('id')}")
            elif ev.get("kind") == "item_done":
                progress(80, f"concluído {ev.get('id')}")
            elif ev.get("kind") == "item_progress":
                progress(ev.get("progress_pct", 40), f"{ev.get('id')}: {ev.get('stage')}")

        return run_manifest(
            manifest_path=manifest_path,
            out_root=out_root or None,
            only=only,
            force=force,
            work_root=WORK_ROOT / job_id,
            progress_cb=_cb,
            cancel_check=cancel_check,
            count_override=count or None,
        )

    try:
        return _submit_and_wait("batch", _fn, wait=wait, timeout_s=timeout_s)
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}


@mcp.tool()
def mecha_job_status(job_id: str) -> dict[str, Any]:
    """Consulta o estado de um job (queued|running|done|error|cancelled)."""
    snap = JOB_MANAGER.snapshot(job_id)
    if snap is None:
        return {"job_id": job_id, "status": "error", "error": {"code": "INVALID_ITEM", "message": f"Job não encontrado: {job_id}"}}
    return snap


@mcp.tool()
def mecha_cancel_job(job_id: str) -> dict[str, Any]:
    """Cancela um job enfileirado (ou sinaliza cancelamento do em execução)."""
    snap = JOB_MANAGER.cancel(job_id)
    if snap is None:
        return {"job_id": job_id, "status": "error", "error": {"code": "INVALID_ITEM", "message": f"Job não encontrado: {job_id}"}}
    return snap


@mcp.tool()
def mecha_list_voices() -> dict[str, Any]:
    """Lista o elenco de personagens/personas de voz (characters.json)."""
    voices = []
    for c in load_characters():
        voices.append({
            "id": c.get("id"),
            "name": c.get("name"),
            "profile": c.get("voice_profile"),
            "voice_profile": c.get("voice_profile"),
            "effect": c.get("voice_effect", ""),
            "voice_effect": c.get("voice_effect", ""),
            "pitch_offset": c.get("pitch_offset", "+0Hz"),
            "rate_offset": c.get("rate_offset", "+0%"),
            "offsets": {"pitch_offset": c.get("pitch_offset", "+0Hz"), "rate_offset": c.get("rate_offset", "+0%")},
            "description": c.get("description", ""),
            "lang": c.get("lang", "pt-BR"),
        })
    return {"status": "ok", "voices": voices, "count": len(voices)}


@mcp.tool()
def mecha_register_voice(
    id: str,
    name: str = "",
    voice_profile: str = "masc_normal",
    voice_effect: str = "",
    pitch_offset: str = "+0Hz",
    rate_offset: str = "+0%",
    description: str = "",
    lang: str = "pt-BR",
    tts_engine: str = "edge",
    voice_model: str = "",
) -> dict[str, Any]:
    """Cria/atualiza um personagem no elenco (persiste em characters.json)."""
    try:
        entry = register_character({
            "id": id, "name": name or id, "voice_profile": voice_profile,
            "voice_effect": voice_effect, "pitch_offset": pitch_offset,
            "rate_offset": rate_offset, "description": description, "lang": lang,
            "tts_engine": tts_engine, "voice_model": voice_model,
        })
        return {"status": "success", "voice": entry}
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}


def download_youtube_reference(
    url_or_query: str,
    category: str = "musicas",
    max_items: int = 1,
    ingest: bool = True,
    max_duration_s: float | None = None,
    cleanup: str = "keep",
) -> dict[str, Any]:
    """Baixa referência(s) do YouTube p/ REFERÊNCIAS/<category>/ e (opcional) ingere no RAG.

    Épico 7.4: `max_duration_s` filtra metadados (sem lives); `cleanup` =
    keep|quarantine|delete_after_ingest aplicado após a ingestão.
    """
    from youtube_refs import download_and_ingest as _download_and_ingest

    try:
        return _download_and_ingest(
            url_or_query, category=category, max_items=max_items,
            max_duration_s=max_duration_s, no_ingest=not ingest, cleanup=cleanup)
    except ValueError as e:
        raise _err("INVALID_ITEM", str(e)) from e
    except RuntimeError as e:
        raise _err("MODEL_UNAVAILABLE", str(e)) from e
    except Exception as e:
        raise _err("GENERATION_FAILED", f"Download do YouTube falhou: {str(e)[:500]}") from e


@mcp.tool()
def mecha_download_youtube_reference(
    url_or_query: str,
    category: str = "musicas",
    max_items: int = 1,
    ingest: bool = True,
    max_duration_s: float = 0,
    cleanup: str = "keep",
    wait: bool = True,
    timeout_s: float = 900,
) -> dict[str, Any]:
    """
    Baixa áudio(s) do YouTube p/ REFERÊNCIAS/<musicas|falas|sfx>/ como MP3 e
    (ingerir=true) atualiza o SQLite RAG via MIR. Aceita URL de vídeo, URL de
    playlist ou termo de busca (ytsearch). Download roda no worker serial.
    """
    def _fn(job_id, progress, cancel_check):
        progress(20, "baixando referência do YouTube")
        res = download_youtube_reference(url_or_query, category=category, max_items=max_items, ingest=ingest,
                                         max_duration_s=max_duration_s or None, cleanup=cleanup)
        progress(90, "referência baixada/indexada")
        return res

    try:
        return _submit_and_wait("youtube_ref", _fn, wait=wait, timeout_s=timeout_s)
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}


@mcp.tool()
def mecha_execution_mode(mode: str = "") -> dict[str, Any]:
    """Lê (sem argumento) ou fixa o modo de execução local (diurno_rapido|noturno_qualidade|gpu_studio)."""
    try:
        if mode:
            set_local_mode(mode)
        return {"status": "ok", "execution_mode": mode_status()}
    except ValueError as e:
        return {"status": "error", "error": {"code": "INVALID_ITEM", "message": str(e)}}


@mcp.tool()
def mecha_queue_enqueue(manifest_path: str, mode: str = "", only: list[str] | None = None,
                        force: bool = False) -> dict[str, Any]:
    """Enfileira um manifesto na fila persistente (render noturno/GPU com retomada)."""
    try:
        job = enqueue_job("manifest",
                          {"manifest_path": manifest_path, "only": only, "force": force},
                          mode=mode or None)
        return {"status": "ok", "job": job}
    except ValueError as e:
        return {"status": "error", "error": {"code": "INVALID_ITEM", "message": str(e)}}


@mcp.tool()
def mecha_queue_list() -> dict[str, Any]:
    """Lista a fila persistente (resumo por status + jobs sem payload completo)."""
    queue = load_queue()
    counts: dict[str, int] = {}
    jobs = []
    for job in queue.get("jobs") or []:
        counts[job.get("status", "?")] = counts.get(job.get("status", "?"), 0) + 1
        jobs.append({
            "job_id": job.get("job_id"), "kind": job.get("kind"), "status": job.get("status"),
            "mode": job.get("mode"), "attempts": job.get("attempts"),
            "manifest_path": (job.get("payload") or {}).get("manifest_path"),
            "next_attempt_at": job.get("next_attempt_at"), "last_error": job.get("last_error"),
        })
    return {"status": "ok", "paused": queue.get("paused", False), "counts": counts, "jobs": jobs}


@mcp.tool()
def mecha_queue_run(max_jobs: int = 0, retry_failed: bool = False) -> dict[str, Any]:
    """Executa a fila persistente (1 subprocesso por job; trava single-runner)."""
    try:
        if retry_failed:
            reset_failed()
        summary = run_queue(max_jobs=max_jobs or None)
        return {"status": "ok", **summary}
    except RuntimeError as e:
        return {"status": "error", "error": {"code": "INVALID_ITEM", "message": str(e)}}


@mcp.tool()
def mecha_neural_health() -> dict[str, Any]:
    """Saúde do bridge neural (Mirli/audio.cpp) e do FluidSynth nesta máquina."""
    import neural_audio_bridge as nb

    return {"status": "ok", "neural": nb.health(), "fluidsynth": fluidsynth_health()}


@mcp.tool()
def mecha_neural_models() -> dict[str, Any]:
    """Catálogo de modelos do Mirli (id, status, licença comercial, tarefa)."""
    import neural_audio_bridge as nb

    try:
        models = [{
            "id": m.get("id"), "name": m.get("name"), "status": m.get("status"),
            "task": m.get("task"), "category": m.get("category"),
            "commercial": (m.get("license") or {}).get("commercial"),
            "license": (m.get("license") or {}).get("name"),
            "vram_estimate_mb": m.get("vram_estimate_mb"),
        } for m in nb.list_models()]
        return {"status": "ok", "count": len(models), "models": models}
    except Exception as e:
        return {"status": "error", "error": {"code": "MODEL_UNAVAILABLE", "message": str(e)[:500]}}


@mcp.tool()
def mecha_neural_download(model_key: str, wait: bool = True, timeout_s: float = 3600) -> dict[str, Any]:
    """Baixa os pesos de um modelo no Mirli (job); a licença vem no catálogo."""
    import neural_audio_bridge as nb

    def _fn(job_id, progress, cancel_check):
        progress(10, f"baixando modelo {model_key}")
        result = nb.download_model(model_key, timeout_s=float(timeout_s), poll_interval_s=10.0)
        progress(95, "modelo instalado")
        return result

    try:
        return _submit_and_wait("neural_download", _fn, wait=wait, timeout_s=timeout_s + 60)
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}


def _neural_export_job(kind: str, out: str, work_slug: str, generate_fn, loop: bool,
                       wait: bool, timeout_s: float) -> dict[str, Any]:
    def _fn(job_id, progress, cancel_check):
        import neural_audio_bridge as nb

        work_dir = WORK_ROOT / job_id
        work_dir.mkdir(parents=True, exist_ok=True)
        dest = resolve_destination(out, default_out_root())
        raw = str(work_dir / "neural_raw.wav")
        try:
            result = generate_fn(raw)
        except nb.LicenseBlockedError as e:
            raise _err("LICENSE_BLOCKED", str(e)) from e
        except nb.NeuralBridgeUnavailable as e:
            raise _err("MODEL_UNAVAILABLE", str(e)) from e
        progress(75, "exportando ogg normalizado")
        exp = _export_final(raw, dest, work_dir, "main", -16.0, loop)
        return {
            "path": str(dest), "duration_s": exp.get("duration_s"),
            "loudness_lufs": exp.get("loudness_lufs"), "peak_db": exp.get("peak_db"),
            "sha256": exp.get("sha256"), "bridge": result,
        }

    try:
        return _submit_and_wait(kind, _fn, wait=wait, timeout_s=timeout_s)
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}


@mcp.tool()
def mecha_neural_generate(
    prompt: str, out_name: str = "", out_path: str = "",
    model_key: str = "stable-audio-3-sfx", duration_s: float = 5, lyrics: str = "",
    seed: int | None = None, commercial: bool = False, license_confirmed: bool = False,
    loop: bool = False, wait: bool = True, timeout_s: float = 1800,
) -> dict[str, Any]:
    """Gera SFX/música/ambiência via bridge neural (Mirli/audio.cpp) e exporta OGG loudnorm."""
    import neural_audio_bridge as nb

    out = out_path or out_name or f"sfx/{_slugify(prompt) or 'neural'}.ogg"
    return _neural_export_job(
        "neural_generate", out, "neural",
        lambda raw: nb.generate(prompt, raw, model_key=model_key, duration_s=duration_s,
                                lyrics=lyrics or None, seed=seed, commercial=commercial,
                                confirmed=license_confirmed, timeout_s=float(timeout_s)),
        loop, wait, timeout_s)


@mcp.tool()
def mecha_neural_speak(
    text: str, out_name: str = "", out_path: str = "",
    model_key: str = "qwen3-tts", voice_id: str = "",
    commercial: bool = False, license_confirmed: bool = False,
    wait: bool = True, timeout_s: float = 1800,
) -> dict[str, Any]:
    """Fala via bridge neural (Mirli TTS) exportada em OGG loudnorm."""
    import neural_audio_bridge as nb

    out = out_path or out_name or "voice/neural_speak.ogg"
    return _neural_export_job(
        "neural_speak", out, "neural_voice",
        lambda raw: nb.speak(text, raw, model_key=model_key,
                             voice_id=voice_id or None, commercial=commercial,
                             confirmed=license_confirmed, timeout_s=float(timeout_s)),
        False, wait, timeout_s)


@mcp.tool()
def mecha_score_render(
    prompt: str = "", abc_text: str = "", out_name: str = "", out_path: str = "",
    engine: str = "fluidsynth", bpm: int = 0, soundfont: str = "",
    wait: bool = True, timeout_s: float = 900,
) -> dict[str, Any]:
    """Partitura ABC (do Ollama ou fornecida) → MIDI validado → WAV → OGG (FluidSynth ou orquestra)."""
    def _fn(job_id, progress, cancel_check):
        work_dir = WORK_ROOT / job_id
        work_dir.mkdir(parents=True, exist_ok=True)
        if abc_text:
            abc, use_bpm, source = abc_text, float(bpm or 90), "provided"
            planned = None
        else:
            planned = ollama_abc(prompt or "tema instrumental curto", model="")
            abc, use_bpm, source = str(planned.get("abc") or ""), float(bpm or planned.get("bpm") or 90), planned.get("source")
        if engine.strip().lower() not in ("fluidsynth", "orchestra"):
            raise _err("INVALID_ITEM", "engine deve ser fluidsynth|orchestra")
        raw = str(work_dir / "score_raw.wav")
        progress(30, f"renderizando partitura ({source})")
        rendered = render_abc_wav(abc, raw, engine=engine.strip().lower(), bpm=use_bpm,
                                  soundfont=soundfont or None)
        out = out_path or out_name or "music/score.ogg"
        dest = resolve_destination(out, default_out_root())
        exp = _export_final(raw, dest, work_dir, "main", -16.0, False)
        return {"path": str(dest), "duration_s": exp.get("duration_s"),
                "loudness_lufs": exp.get("loudness_lufs"), "peak_db": exp.get("peak_db"),
                "sha256": exp.get("sha256"), "source": source,
                "validation": rendered.get("validation")}

    try:
        return _submit_and_wait("score_render", _fn, wait=wait, timeout_s=timeout_s)
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}


@mcp.tool()
def mecha_google_quota() -> dict[str, Any]:
    """Cotas locais Google (contadores/tetos, presença de chaves — nunca os valores)."""
    import google_tts as gt

    return {"status": "ok", **gt.quota_status()}


@mcp.tool()
def mecha_validate_manifest(manifest_path: str) -> dict[str, Any]:
    """Valida manifesto sem renderizar (schema + resolução + personagens)."""
    try:
        return {"status": "ok", **validate_manifest_file(manifest_path)}
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}


@mcp.tool()
def mecha_youtube_autonomous(
    prompt: str, category: str = "musicas", max_items_per_query: int = 1,
    max_duration_s: float = 0, queries_count: int = 3,
    no_ingest: bool = False, cleanup: str = "keep",
    wait: bool = True, timeout_s: float = 1800,
) -> dict[str, Any]:
    """Pedido criativo → queries do Ollama → download → MIR/RAG (com cleanup pós-ingestão)."""
    def _fn(job_id, progress, cancel_check):
        progress(15, "planejando queries e baixando referências")
        return _autonomous_download(
            prompt, category=category, queries_count=queries_count,
            max_items_per_query=max_items_per_query,
            max_duration_s=max_duration_s or None, no_ingest=no_ingest, cleanup=cleanup)

    try:
        return _submit_and_wait("youtube_autonomous", _fn, wait=wait, timeout_s=timeout_s)
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}


@mcp.tool()
def mecha_audacity_macros(out_dir: str = "output/audacity_macros") -> dict[str, Any]:
    """Exporta as macros Nyquist (.ny) do Audacity p/ um diretório dentro das raízes permitidas."""
    target = Path(out_dir)
    if not target.is_absolute():
        target = BASE_DIR / target
    try:
        validate_allowed(target / "_probe_")
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}
    written = [str(p) for p in write_macros(target)]
    return {"status": "ok", "files": written}


@mcp.tool()
def mecha_selftest() -> dict[str, Any]:
    """Smoke test ponta a ponta: gera um SFX curto, exporta OGG e mede loudness/pico."""
    def _fn(job_id, progress, cancel_check):
        return run_selftest_sync(progress=progress, cancel_check=cancel_check)

    try:
        return _submit_and_wait("selftest", _fn, wait=True, timeout_s=300)
    except MechaError as e:
        return {"status": "error", "error": e.to_dict()}


if __name__ == "__main__":
    mcp.run(transport="stdio")
