"""Seletor de modo de execução do Épico 7.1 (diurno / noturno / GPU).

Precedência (decisão D2 do Mestre): item do manifesto > env MECHA_EXECUTION_MODE
> estado local (`output/execution_mode.json`, ignorado pelo Git) > config
versionada (`mcps/mecha_config.json: execution_mode`) > default diurno.
O resolver é puro e testável; efeitos colaterais ficam só em `set_local_mode`.
"""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "mcps" / "mecha_config.json"
LOCAL_STATE_PATH = BASE_DIR / "output" / "execution_mode.json"

MODES = ("diurno_rapido", "noturno_qualidade", "gpu_studio")
DEFAULT_MODE = "diurno_rapido"
ENV_VAR = "MECHA_EXECUTION_MODE"

PROFILES: dict[str, dict] = {
    "diurno_rapido": {
        "label": "Diurno rápido (CPU leve, resposta imediata)",
        "threads": 4,
        "subprocess_isolation": False,
        "ollama_unload_before_neural": False,
        "executors": {
            "voice": "character_engine",          # edge/piper/kokoro travado por personagem
            "music": "item_render_engine",        # dsp/fluidsynth/hybrid/orchestra do item
            "sfx": "dsp",
            "ambience": "dsp",
            "song": "existing_hybrid",            # TTS + synthesize_music atuais
            "separation": None,
        },
    },
    "noturno_qualidade": {
        "label": "Noturno qualidade (CPU 16 GB, sem pressa)",
        "threads": 6,
        "subprocess_isolation": True,
        "ollama_unload_before_neural": True,
        "executors": {
            "voice": "bridge_or_local",
            "music": "bridge_or_item_render_engine",
            "sfx": "bridge_or_dsp",
            "ambience": "bridge_or_dsp",
            "song": "bridge_or_existing_hybrid",
            "separation": "bridge_htdemucs",
        },
    },
    "gpu_studio": {
        "label": "GPU Studio (CUDA dedicada, modelos completos)",
        "threads": 8,
        "subprocess_isolation": True,
        "ollama_unload_before_neural": True,
        "executors": {
            "voice": "bridge_fp16_or_local",
            "music": "bridge_fp16_or_item_render_engine",
            "sfx": "bridge_fp16_or_dsp",
            "ambience": "bridge_fp16_or_dsp",
            "song": "bridge_fp16_or_existing_hybrid",
            "separation": "bridge_htdemucs",
        },
    },
}


def normalize_mode(value, *, default: str | None = None) -> str:
    mode = str(value or "").strip().lower()
    if mode in MODES:
        return mode
    if default is not None and mode == "":
        return default
    raise ValueError(f"modo de execução inválido: {value!r} (use {list(MODES)})")


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def get_configured_mode(config_path: Path = CONFIG_PATH) -> str:
    try:
        return normalize_mode(_read_json(config_path).get("execution_mode"))
    except ValueError:
        return DEFAULT_MODE


def get_local_mode(state_path: Path = LOCAL_STATE_PATH) -> str | None:
    env_mode = os.environ.get(ENV_VAR, "").strip().lower()
    if env_mode in MODES:
        return env_mode
    local = str(_read_json(state_path).get("mode") or "").strip().lower()
    return local if local in MODES else None


def resolve_mode(item_mode=None, *, config_path: Path = CONFIG_PATH,
                 state_path: Path = LOCAL_STATE_PATH) -> tuple[str, str]:
    """Retorna (modo, fonte): item > env > estado local > config > default."""
    if item_mode:
        return normalize_mode(item_mode), "item"
    env_mode = os.environ.get(ENV_VAR, "").strip().lower()
    if env_mode in MODES:
        return env_mode, "environment"
    local = str(_read_json(state_path).get("mode") or "").strip().lower()
    if local in MODES:
        return local, "local"
    configured = str(_read_json(config_path).get("execution_mode") or "").strip().lower()
    if configured in MODES:
        return configured, "config"
    return DEFAULT_MODE, "default"


def set_local_mode(mode: str, state_path: Path = LOCAL_STATE_PATH) -> dict:
    valid = normalize_mode(mode)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(
        {"mode": valid, "updated_at": datetime.now(UTC).isoformat(timespec="seconds")},
        indent=2), encoding="utf-8")
    return {"mode": valid, "profile": profile_for(valid)}


def profile_for(mode: str) -> dict:
    valid = normalize_mode(mode)
    return {"mode": valid, **PROFILES[valid]}


def executor_for(task: str, mode: str) -> dict:
    profile = profile_for(mode)
    return {
        "task": task,
        "mode": profile["mode"],
        "executor": profile["executors"].get(task),
        "subprocess_isolation": profile["subprocess_isolation"],
        "ollama_unload_before_neural": profile["ollama_unload_before_neural"],
        "thread_limit": profile["threads"],
    }


def thread_env_for_mode(mode: str) -> dict[str, str]:
    """ENV de threads p/ subprocessos do modo (diurno: 4 = OMP_NUM_THREADS=4)."""
    threads = str(profile_for(mode)["threads"])
    return {
        "OMP_NUM_THREADS": threads,
        "MKL_NUM_THREADS": threads,
        "OPENBLAS_NUM_THREADS": threads,
        "TOKENIZERS_PARALLELISM": "false",
    }


def mode_status(config_path: Path = CONFIG_PATH, state_path: Path = LOCAL_STATE_PATH) -> dict:
    effective, source = resolve_mode(config_path=config_path, state_path=state_path)
    return {
        "configured_mode": get_configured_mode(config_path),
        "local_mode": get_local_mode(state_path),
        "environment_mode": os.environ.get(ENV_VAR) or None,
        "effective_mode": effective,
        "source": source,
        "profile": profile_for(effective),
        "executors": {task: executor_for(task, effective)["executor"]
                      for task in ("voice", "music", "sfx", "ambience", "song", "separation")},
        "modes": list(MODES),
    }
