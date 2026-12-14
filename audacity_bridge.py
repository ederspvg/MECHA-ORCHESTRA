"""Ponte opcional Audacity (Épico 6.4): macros Nyquist (.ny) + detector de pipe.

Gera arquivos de plugin Nyquist texto-puro (validar abrindo no Audacity — ele
não é dependência do pipeline principal). O detector de `mod-script-pipe`
apenas verifica existência do named pipe (WaitNamedPipe, timeout 0); nunca
abre conexão de escrita, logo nunca bloqueia nem quebra a automação.
"""

import ctypes
import sys
from pathlib import Path

# preset_id -> (label, [(controle, rótulo, default, min, max)], corpo Nyquist com {params})
NYQUIST_PRESETS: dict[str, dict] = {
    "radio_lofi": {
        "label": "CB999 Radio Lo-Fi",
        "controls": [
            ("highpass", "Highpass Hz", 350.0, 80.0, 2000.0),
            ("lowpass", "Lowpass Hz", 3400.0, 800.0, 12000.0),
            ("drive", "Drive (clip)", 0.85, 0.1, 1.5),
        ],
        "body": "(mult 0.9 (clip (lp (hp s {highpass}) {lowpass}) {drive}))",
    },
    "cave_echo": {
        "label": "CB999 Cave Echo",
        "controls": [
            ("delay_sec", "Delay (s)", 0.18, 0.03, 1.0),
            ("mix", "Echo mix", 0.35, 0.0, 0.9),
            ("lowpass", "Lowpass Hz", 3200.0, 500.0, 12000.0),
        ],
        "body": ("(let ((delayed (delay (lp s {lowpass}) {delay_sec} {delay_sec})))\n"
                 "  (sum s (mult delayed {mix})))"),
    },
    "tape_k7": {
        "label": "CB999 Tape K7",
        "controls": [
            ("lowpass", "Lowpass Hz", 4200.0, 800.0, 12000.0),
            ("drive", "Drive (clip)", 0.7, 0.1, 1.5),
            ("flutter_mix", "Flutter mix", 0.08, 0.0, 0.5),
        ],
        "body": ("(let ((sig (clip (lp (hp s 120) {lowpass}) {drive})))\n"
                 "  (sum sig (mult (delay sig 0.012 0.012) {flutter_mix})))"),
    },
    "entity_spectral": {
        "label": "CB999 Entity Spectral",
        "controls": [
            ("delay_sec", "Delay (s)", 0.07, 0.01, 0.5),
            ("mix", "Echo mix", 0.5, 0.0, 0.95),
            ("lowpass", "Lowpass Hz", 2600.0, 400.0, 8000.0),
        ],
        "body": ("(let ((dark (lp s {lowpass}))\n"
                 "       (delayed (delay dark {delay_sec} {delay_sec})))\n"
                 "  (clip (sum dark (mult delayed {mix})) 0.85))"),
    },
}


def _fmt(value: float) -> str:
    return f"{float(value):.6f}".rstrip("0").rstrip(".") or "0"


def build_nyquist_plugin(preset_id: str, params: dict | None = None) -> str:
    """Monta o texto .ny de um preset, com parâmetros numéricos validados/clampados."""
    preset = NYQUIST_PRESETS.get(preset_id)
    if preset is None:
        raise KeyError(f"preset Nyquist desconhecido: {preset_id} (use {sorted(NYQUIST_PRESETS)})")
    params = dict(params or {})
    values: dict[str, float] = {}
    control_lines = []
    for name, label, default, lo, hi in preset["controls"]:
        raw = params.get(name, default)
        try:
            value = float(raw)
        except (TypeError, ValueError) as e:
            raise ValueError(f"parâmetro {name} deve ser numérico, veio: {raw!r}") from e
        value = min(max(value, lo), hi)
        values[name] = value
        control_lines.append(f';control {name} "{label}" real "" {_fmt(value)} {_fmt(lo)} {_fmt(hi)}')
    body = preset["body"].format(**{k: _fmt(v) for k, v in values.items()})
    lines = [
        ";nyquist plug-in",
        ";version 4",
        ";type effect",
        f';name "{preset["label"]}"',
        ';action "MECHA-ORCHESTRA CB999 (macro gerada; pipeline principal é headless)"',
        *control_lines,
        f"(setf result {body})",
    ]
    return "\n".join(lines) + "\n"


def write_macros(out_dir: str | Path, params_by_preset: dict[str, dict] | None = None) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for preset_id in NYQUIST_PRESETS:
        dest = out / f"{preset_id}.ny"
        dest.write_text(build_nyquist_plugin(preset_id, (params_by_preset or {}).get(preset_id)),
                        encoding="utf-8")
        written.append(dest)
    return written


_PIPE_CANDIDATES = [
    r"\\.\pipe\audacity_script_pipe.0",
    r"\\.\pipe\audacity_script_pipe.1",
    r"\\.\pipe\audacity_script_pipe.to_audacity",
    r"\\.\pipe\audacity_script_pipe.from_audacity",
    r"\\.\pipe\audacity_script_pipe",
]


def _pipe_exists(name: str) -> bool:
    if sys.platform.startswith("win"):
        try:
            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            return bool(kernel32.WaitNamedPipeW(name, 0))
        except Exception:
            return False
    return Path(name).exists()


def detect_mod_script_pipe() -> dict:
    """Detector não-bloqueante: só verifica existência dos pipes conhecidos."""
    checked = list(_PIPE_CANDIDATES) if sys.platform.startswith("win") else [
        "/tmp/audacity_script_pipe.to_audacity", "/tmp/audacity_script_pipe.from_audacity"]
    found = next((name for name in checked if _pipe_exists(name)), None)
    return {
        "available": found is not None,
        "pipe": found,
        "checked": checked,
        "reason": ("" if found else
                   "mod-script-pipe não detectado (Audacity fechado ou módulo inativo) — "
                   "pipeline segue headless via DSP Python, sem bloqueio."),
    }
