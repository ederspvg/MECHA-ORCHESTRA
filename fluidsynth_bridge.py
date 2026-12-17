"""Ponte FluidSynth + SoundFonts (Épico 6.2): MIDI inédito -> WAV via CLI oficial.

O render é por subprocesso com timeout (o pyfluidsynth pode segfaultar se mal
usado). Sem binário/SF2 na máquina, levanta FluidSynthUnavailable e os chamadores
caem para o DSP puro com aviso — nunca quebra o comportamento atual.
"""

import math
import random
import shutil
import subprocess
from pathlib import Path

import numpy as np
from midiutil import MIDIFile

from audio_engine import NOTE_BASE, SCALES

BASE_DIR = Path(__file__).resolve().parent
SOUNDFONTS_DIR = BASE_DIR / "soundfonts"
DEFAULT_SOUNDFONT = "MuseScore_General.sf2"

_LEAD_PROGRAMS = {
    "opera_strings": 48, "warm_pad": 88, "saw_lead": 80, "pluck_harp": 45,
    "gritty_guitar": 29, "bell_fm": 13, "piano_ep": 4, "brass_horn": 61,
}


class FluidSynthUnavailable(RuntimeError):
    pass


def find_fluidsynth() -> str | None:
    return shutil.which("fluidsynth")


def list_soundfonts(soundfonts_dir: Path = SOUNDFONTS_DIR) -> list[dict]:
    if not soundfonts_dir.exists():
        return []
    return [{"name": p.name, "size_bytes": p.stat().st_size}
            for p in sorted(soundfonts_dir.glob("*.sf2"))]


def fluidsynth_health(soundfonts_dir: Path = SOUNDFONTS_DIR) -> dict:
    exe = find_fluidsynth()
    version = None
    if exe:
        try:
            proc = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=10)
            version = (proc.stdout or proc.stderr).splitlines()[0] if (proc.stdout or proc.stderr) else None
        except Exception:
            version = None
    try:
        import fluidsynth  # noqa: F401  (pyfluidsynth opcional; import tardio de propósito)
        py_available = True
    except Exception:
        py_available = False
    fonts = list_soundfonts(soundfonts_dir)
    return {
        "available": bool(exe),
        "path": exe,
        "version": version,
        "pyfluidsynth_available": py_available,
        "soundfonts": fonts,
        "default_soundfont": DEFAULT_SOUNDFONT if any(f["name"] == DEFAULT_SOUNDFONT for f in fonts) else None,
    }


def resolve_soundfont(name_or_path: str | None = None,
                      soundfonts_dir: Path = SOUNDFONTS_DIR) -> Path:
    fonts = {f["name"]: soundfonts_dir / f["name"] for f in list_soundfonts(soundfonts_dir)}
    if name_or_path:
        direct = Path(str(name_or_path))
        if direct.exists():
            return direct
        candidate = fonts.get(direct.name)
        if candidate:
            return candidate
        raise FluidSynthUnavailable(f"SoundFont não encontrado: {name_or_path} (soundfonts/: {sorted(fonts)})")
    if DEFAULT_SOUNDFONT in fonts:
        return fonts[DEFAULT_SOUNDFONT]
    if fonts:
        return fonts[sorted(fonts)[0]]
    raise FluidSynthUnavailable("Nenhum .sf2 em soundfonts/ (rode fetch_fluidsynth_assets.py --soundfont)")


# Catálogo por perfil estilístico (Épico 7.7.2): só arquivos com licença
# verificada entram como disponíveis; perfil sem arquivo verificado resolve
# com erro explícito (nunca baixa/cai em silêncio para outro perfil).
SOUNDFONT_PROFILES: dict[str, dict] = {
    "orchestra": {
        "description": "Orquestra sinfônica (GM completo p/ cordas/metais/madeiras)",
        "files": [{"name": DEFAULT_SOUNDFONT, "license": "MIT", "class": "verde"}],
    },
    "band": {
        "description": "Banda (bateria acústica, baixo elétrico, guitarras, piano/órgão)",
        "files": [],  # spike de licença/download pendente (7.7.2) — nenhum chute de URL
    },
    "electronic": {
        "description": "Eletrônica (synths, basses, drum machines)",
        "files": [],
    },
}


def resolve_soundfont_for_profile(profile: str,
                                  soundfonts_dir: Path = SOUNDFONTS_DIR) -> Path:
    entry = SOUNDFONT_PROFILES.get(profile)
    if entry is None:
        raise FluidSynthUnavailable(f"perfil SoundFont desconhecido: {profile!r} "
                                    f"(use {sorted(SOUNDFONT_PROFILES)})")
    for spec in entry["files"]:
        candidate = soundfonts_dir / spec["name"]
        if candidate.exists():
            return candidate
    raise FluidSynthUnavailable(
        f"perfil {profile!r} sem .sf2 verificado em {soundfonts_dir} "
        f"(catálogo atual: {[f['name'] for f in entry['files']] or 'vazio — spike pendente'})")


def _scale_midi(root_offset: int, intervals: list[int], degree: int, octave: int) -> int:
    idx = degree % len(intervals)
    return 12 * (octave + 1 + degree // len(intervals)) + root_offset + intervals[idx]


def build_midi(blueprint: dict, duration_s: float, out_mid: str | Path) -> dict:
    """MIDI inédito (pad/bass/melodia/drums, programas GM) a partir do blueprint."""
    bpm = float(min(max(float(blueprint.get("bpm", 115)), 55.0), 175.0))
    root_offset = NOTE_BASE.get(str(blueprint.get("root_note", "A")).upper().strip(), 9)
    intervals = list(SCALES.get(str(blueprint.get("scale", "minor")).lower(), SCALES["minor"]))
    chords = [int(c) for c in (blueprint.get("chord_progression") or [0, 5, 3, 4])
              if isinstance(c, (int, float))]
    if len(chords) < 2:
        chords = [0, 5, 3, 4]
    density = float(min(max(float(blueprint.get("melody_density", 0.6)), 0.0), 1.0))
    rng = random.Random(int(blueprint.get("seed", 42) or 42))
    bars = max(1, int(math.ceil(float(duration_s) / (60.0 / bpm * 4.0))))

    midi = MIDIFile(4)
    midi.addTempo(0, 0, bpm)
    lead_prog = _LEAD_PROGRAMS.get(str(blueprint.get("lead_timbre", "")).lower(), 48)
    midi.addProgramChange(0, 0, 0, 48)           # strings ensemble (pad)
    midi.addProgramChange(1, 1, 0, 38)           # synth bass
    midi.addProgramChange(2, 2, 0, lead_prog)    # melodia conforme timbre
    drum_style = str(blueprint.get("drum_style", "techno_4x4")).lower()
    note_count = 0
    for bar in range(bars):
        deg = chords[bar % len(chords)]
        t0 = bar * 4
        for off in (0, 2, 4):
            midi.addNote(0, 0, _scale_midi(root_offset, intervals, deg + off, 3), t0, 4, rng.randint(58, 78))
            note_count += 1
        for beat in (0, 2):
            accent = 92 if beat == 0 else 78
            midi.addNote(1, 1, _scale_midi(root_offset, intervals, deg, 1),
                         t0 + beat + rng.uniform(-0.02, 0.02), 1.8, max(40, min(110, accent + rng.randint(-5, 5))))
            note_count += 1
        for beat in range(4):
            if rng.random() <= density:
                choice = rng.choice([deg, deg + 2, deg + 4, deg + 7])
                midi.addNote(2, 2, _scale_midi(root_offset, intervals, choice, 4),
                             t0 + beat + rng.uniform(-0.03, 0.03), rng.uniform(0.7, 1.1), rng.randint(65, 98))
                note_count += 1
        if drum_style != "none":
            for beat in (0, 2):
                midi.addNote(3, 9, 36, t0 + beat + rng.uniform(-0.01, 0.01), 0.4, rng.randint(100, 118))   # kick
                note_count += 1
            for beat in (1, 3):
                midi.addNote(3, 9, 38, t0 + beat + rng.uniform(-0.015, 0.015), 0.3, rng.randint(92, 108))   # snare
                note_count += 1
            for half in range(8):
                hat_vel = rng.randint(52, 68) if half % 2 == 0 else rng.randint(36, 54)
                midi.addNote(3, 9, 42, t0 + half * 0.5 + rng.uniform(-0.02, 0.02), 0.15, hat_vel)  # hat fechado
                note_count += 1
    Path(out_mid).parent.mkdir(parents=True, exist_ok=True)
    with open(out_mid, "wb") as fh:
        midi.writeFile(fh)
    return {"bpm": bpm, "bars": bars, "notes": note_count, "path": str(out_mid)}


def render_midi_wav(
    midi_path: str | Path,
    out_wav: str | Path,
    duration_s: float,
    soundfont: str | None = None,
    timeout_s: float = 180.0,
) -> dict:
    """Renderiza um MIDI existente (ex.: do score_planner) via FluidSynth CLI."""
    exe = find_fluidsynth()
    if not exe:
        raise FluidSynthUnavailable("fluidsynth não está no PATH (rode fetch_fluidsynth_assets.py --fluidsynth)")
    sf_path = resolve_soundfont(soundfont)
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [exe, "-ni", "-r", "44100", "-F", str(out_wav), str(sf_path), str(midi_path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=float(timeout_s))
    except subprocess.TimeoutExpired as e:
        raise FluidSynthUnavailable(f"fluidsynth estourou timeout de {timeout_s}s") from e
    if proc.returncode != 0 or not out_wav.exists() or out_wav.stat().st_size == 0:
        tail = (proc.stderr or proc.stdout or "")[-600:]
        raise FluidSynthUnavailable(f"fluidsynth falhou (rc={proc.returncode}): {tail}")
    _trim_wav(out_wav, float(duration_s))
    return {"path": str(out_wav), "midi_path": str(midi_path), "soundfont": sf_path.name,
            "engine": "fluidsynth"}


def render_fluidsynth_wav(
    blueprint: dict,
    out_wav: str | Path,
    duration_s: float,
    soundfont: str | None = None,
    timeout_s: float = 180.0,
) -> dict:
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    midi_path = out_wav.with_suffix(".mid")
    info = build_midi(blueprint, duration_s, midi_path)
    rendered = render_midi_wav(midi_path, out_wav, duration_s, soundfont=soundfont,
                               timeout_s=timeout_s)
    return {**rendered, **info}


def _trim_wav(path: Path, duration_s: float) -> None:
    """Apara/preenche o WAV renderizado para a duração contratada (como o DSP faz)."""
    try:
        from scipy.io import wavfile

        sr, data = wavfile.read(str(path))
        target = int(round(duration_s * sr))
        if len(data) > target:
            data = data[:target]
        elif len(data) < target:
            pad = np.zeros((target - len(data),) + data.shape[1:], dtype=data.dtype)
            data = np.concatenate([data, pad], axis=0)
        wavfile.write(str(path), sr, data)
    except Exception:
        pass  # WAV ilegível aqui já foi sinalizado acima; não mascarar o render
