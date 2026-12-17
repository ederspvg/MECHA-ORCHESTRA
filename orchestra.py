"""Orquestra virtual (Sprint 6.10): composição paramétrica por naipe + render
offline via sfizz (SFZ) com a biblioteca Sonatina Symphonic Orchestra (SSO,
CC Sampling Plus 1.0, local em models/orchestra-sso/, nunca versionada).

Substitui o bloco único pad/baixo/lead/bateria do synthesize_music por uma
partitura escrita por naipe — cada um com papel musical, articulações
(sustain/staccato/pizzicato/marcato) e curva de intensidade por seção —
renderizada grupo a grupo e mixada com stems reais (não simulados por filtro).

Sem sfizz ou sem a SSO instalada, levanta OrchestraUnavailable e o chamador
cai para DSP/FluidSynth com aviso no relatório (nunca finge render orquestral).
"""

import math
import os
import random
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
from midiutil import MIDIFile
from scipy.io import wavfile as _scipy_wav

from audio_engine import NOTE_BASE, SCALES, _apply_delay_reverb, save_stereo_wav

BASE_DIR = Path(__file__).resolve().parent
SSO_ROOT = BASE_DIR / "models" / "orchestra-sso" / "Sonatina Symphonic Orchestra"
SR = 44100


class OrchestraUnavailable(RuntimeError):
    pass


def find_sfizz_render() -> Path | None:
    env = os.environ.get("MECHA_SFIZZ_RENDER", "")
    candidates = []
    if env:
        candidates.append(Path(env))
    found = shutil.which("sfizz_render")
    if found:
        candidates.append(Path(found))
    candidates.append(Path.home() / "AppData" / "Local" / "Programs" / "sfizz" / "1.2.3" / "bin" / "Release" / "sfizz_render.exe")
    candidates.append(BASE_DIR / "tools" / "sfizz" / "bin" / "Release" / "sfizz_render.exe")
    for c in candidates:
        if c.exists():
            return c
    return None


# naipe -> (patch SFZ relativo à SSO, ganho L, ganho R)
NAIPE_PATCHES: dict[str, tuple[str, float, float]] = {
    "strings_high_sustain": ("Strings - Notation/1st Violins Sustain.sfz", 0.75, 0.90),
    "strings_high_pizz": ("Strings - Notation/1st Violins Pizzicato.sfz", 0.70, 0.85),
    "strings_mid_sustain": ("Strings - Notation/Violas Sustain.sfz", 0.80, 0.80),
    "strings_low_sustain": ("Strings - Notation/Celli Sustain.sfz", 0.85, 0.75),
    "basses_sustain": ("Strings - Notation/Basses Sustain.sfz", 0.85, 0.85),
    "woodwinds_sustain": ("Woodwinds - Notation/Flutes Sustain.sfz", 0.75, 0.65),
    "brass_sustain": ("Brass - Notation/Horns Sustain.sfz", 0.80, 0.80),
    "brass_staccato": ("Brass - Notation/Trumpets Staccato.sfz", 0.85, 0.85),
    "harp": ("Concert Harp.sfz", 0.60, 0.70),
    "timpani": ("Percussion/Timpani.sfz", 0.90, 0.90),
}

# stems entregues ao contrato (pad/pulse/motif) a partir dos grupos reais
STEM_GROUPS: dict[str, list[str]] = {
    "pad": ["strings_high_sustain", "strings_mid_sustain", "strings_low_sustain", "basses_sustain"],
    "pulse": ["strings_high_pizz", "timpani"],
    "motif": ["strings_high_sustain", "woodwinds_sustain", "brass_sustain"],
}


def _scale_midi(root_offset: int, intervals: list[int], degree: int, octave: int) -> int:
    idx = degree % len(intervals)
    return 12 * (octave + 1 + degree // len(intervals)) + root_offset + intervals[idx]


def compose_score(blueprint: dict[str, Any], duration_s: float) -> dict[str, Any]:
    """Partitura determinística por naipe (semeada pelo blueprint).

    Seções por fração da peça: intro (<20%), build (20–50%), climax (50–80%),
    release (>80%) — intensidade e papéis variam por seção e por naipe.
    Eventos: {naipe: [{start_beat, dur_beats, midi, velocity}]} com jitter
    humano de timing/velocidade aplicado já na escrita do evento.
    """
    bpm = float(min(max(float(blueprint.get("bpm", 115) or 115), 55.0), 175.0))
    root_offset = NOTE_BASE.get(str(blueprint.get("root_note", "A")).upper().strip(), 9)
    intervals = list(SCALES.get(str(blueprint.get("scale", "minor")).lower(), SCALES["minor"]))
    chords = [int(c) for c in (blueprint.get("chord_progression") or [0, 5, 3, 4]) if isinstance(c, (int, float))]
    if len(chords) < 2:
        chords = [0, 5, 3, 4]
    density = float(min(max(float(blueprint.get("melody_density", 0.6) or 0.6), 0.1), 0.95))
    rng = random.Random(int(blueprint.get("seed", 42) or 42))

    bar_beats = 4.0
    bars = max(1, int(math.ceil(float(duration_s) / (60.0 / bpm * bar_beats))))
    events: dict[str, list[dict[str, Any]]] = {n: [] for n in NAIPE_PATCHES}
    sections: list[dict[str, Any]] = []

    # Motivo melódico: passeio stepwise (fraseado cantável, não sorteio por compasso)
    motif_offsets: list[int] = []
    deg_cursor = 4
    for _ in range(16):
        motif_offsets.append(deg_cursor)
        deg_cursor = max(0, min(9, deg_cursor + rng.choice([-2, -1, -1, 0, 1, 1, 2])))

    def intensity_at(bar_idx: int) -> tuple[str, float]:
        frac = bar_idx / max(1, bars)
        if frac < 0.20:
            return "intro", 0.45
        if frac < 0.50:
            return "build", 0.70
        if frac < 0.80:
            return "climax", 1.00
        return "release", 0.60

    def add(naipe: str, start_beat: float, dur_beats: float, midi_note: int, velocity: float):
        vel = int(max(20, min(122, round(velocity))))
        events[naipe].append({
            "start_beat": round(max(0.0, float(start_beat) + rng.uniform(-0.03, 0.03)), 4),
            "dur_beats": round(float(dur_beats) * rng.uniform(0.92, 1.08), 4),
            "midi": int(midi_note),
            "velocity": vel,
        })

    current_section = None
    sec_start_bar = 0
    for bar in range(bars):
        section, inten = intensity_at(bar)
        if section != current_section:
            if current_section is not None:
                sections.append({"name": current_section, "start_bar": sec_start_bar, "end_bar": bar})
            current_section = section
            sec_start_bar = bar
        deg = chords[bar % len(chords)] % len(intervals)
        t0 = bar * bar_beats
        is_intro = section == "intro"
        is_climax = section == "climax"
        is_build_plus = section in ("build", "climax")

        # Basses: pedal de raiz (sustain)
        add("basses_sustain", t0, bar_beats, _scale_midi(root_offset, intervals, deg, 1), 78 * inten)
        # Celli: raiz -> quinta em duas metades do compasso
        add("strings_low_sustain", t0, 2.0, _scale_midi(root_offset, intervals, deg, 2), 72 * inten)
        add("strings_low_sustain", t0 + 2.0, 2.0, _scale_midi(root_offset, intervals, deg + 4, 2), 68 * inten)
        # Violas: terça sustentada (harmonia média) a partir do build
        if is_build_plus or not is_intro:
            add("strings_mid_sustain", t0, bar_beats, _scale_midi(root_offset, intervals, deg + 2, 3), 62 * inten)

        # Violinos sustain: melodia (frase de 2 compassos, silêncios entre frases)
        start_slot = (bar % 2) * 8
        for slot in range(8):
            if bar == 0 and slot < 4:
                continue
            if rng.random() > 0.35 + density * 0.6:
                continue
            m_deg = deg + motif_offsets[(start_slot + slot) % len(motif_offsets)]
            dur_e = 1.0 if slot % 4 == 0 else 0.5
            add("strings_high_sustain", t0 + slot * 0.5, dur_e,
                _scale_midi(root_offset, intervals, m_deg, 4), (58 + 30 * inten) * rng.uniform(0.88, 1.08))

        # Pizzicato ostinato (build/climax): oitavas em graus do acorde
        if is_build_plus:
            pattern = [deg, deg + 2, deg + 4, deg + 2]
            for slot in range(8):
                add("strings_high_pizz", t0 + slot * 0.5, 0.45,
                    _scale_midi(root_offset, intervals, pattern[slot % 4], 4), 58 * inten)

        # Harpa: arpejo ascendente (intro/build)
        if section in ("intro", "build"):
            arp = [deg, deg + 2, deg + 4, deg + 7, deg + 4, deg + 2]
            for slot in range(6):
                add("harp", t0 + slot * (bar_beats / 6), 0.6,
                    _scale_midi(root_offset, intervals, arp[slot], 4), 52 * inten)

        # Madeiras: contramelodia espaçada em compassos ímpares (build em diante)
        if bar % 2 == 1 and is_build_plus:
            for beat_off in (0.0, 2.0):
                c_deg = deg + 7 + (1 if beat_off else 0)
                add("woodwinds_sustain", t0 + beat_off, 1.8,
                    _scale_midi(root_offset, intervals, c_deg, 4), 60 * inten)

        # Metais sustentados: swell no fim do build e no climax (compassos inteiros)
        if section == "climax" or (section == "build" and bar % 2 == 1):
            for off in (0, 4):
                add("brass_sustain", t0, bar_beats, _scale_midi(root_offset, intervals, deg + off, 3), 68 * inten)
        # Metais staccato: hits de clímax nos tempos 1 e 4
        if is_climax:
            for beat_off in (0.0, 3.5):
                add("brass_staccato", t0 + beat_off, 0.35,
                    _scale_midi(root_offset, intervals, deg + 4, 4), 92 * inten)

        # Tímpanos: tempo 1 (build/climax) + roll no último compasso do build
        if is_build_plus:
            add("timpani", t0, 0.9, _scale_midi(root_offset, intervals, deg, 1), 84 * inten)
        if section == "build" and intensity_at(bar + 1)[0] == "climax":
            for s16 in range(16):
                add("timpani", t0 + s16 * 0.25, 0.22, _scale_midi(root_offset, intervals, deg, 1), 40 + s16 * 2.5)

    if current_section is not None:
        sections.append({"name": current_section, "start_bar": sec_start_bar, "end_bar": bars})

    return {
        "bpm": bpm,
        "bars": bars,
        "sections": sections,
        "events_by_naipe": {n: ev for n, ev in events.items() if ev},
    }


def _write_group_midi(events: list[dict[str, Any]], bpm: float, out_mid: Path) -> None:
    midi = MIDIFile(1)
    midi.addTempo(0, 0, bpm)
    for e in events:
        midi.addNote(0, 0, int(e["midi"]), max(0.0, float(e["start_beat"])), max(0.05, float(e["dur_beats"])), int(e["velocity"]))
    out_mid.parent.mkdir(parents=True, exist_ok=True)
    with open(out_mid, "wb") as fh:
        midi.writeFile(fh)


def _render_group(exe: Path, sfz_path: Path, midi_path: Path, out_wav: Path, duration_s: float) -> None:
    cmd = [str(exe), "--sfz", str(sfz_path), "--midi", str(midi_path), "--wav", str(out_wav),
           "--samplerate", "44100", "--use-eot"]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    if proc.returncode != 0 or not out_wav.exists() or out_wav.stat().st_size == 0:
        tail = (proc.stderr or proc.stdout or "")[-600:]
        raise OrchestraUnavailable(f"sfizz_render falhou ({sfz_path.name}): {tail}")
    # Apara/preenche para a duração contratada
    try:
        sr, data = _scipy_wav.read(str(out_wav))
        target = int(round(float(duration_s) * sr))
        if len(data) > target:
            data = data[:target]
        elif len(data) < target:
            pad = np.zeros((target - len(data),) + data.shape[1:], dtype=data.dtype)
            data = np.concatenate([data, pad], axis=0)
        _scipy_wav.write(str(out_wav), sr, data)
    except Exception:
        pass


def _read_stereo_float(path: Path) -> np.ndarray:
    sr, data = _scipy_wav.read(str(path))
    x = data.astype(np.float64)
    if np.issubdtype(data.dtype, np.integer):
        x = x / float(np.iinfo(data.dtype).max)
    if x.ndim == 1:
        x = np.column_stack([x, x])
    return x


def _mix_groups(group_wavs: dict[str, str], gains: dict[str, tuple[float, float]], n_samples: int) -> np.ndarray:
    mix = np.zeros((n_samples, 2), dtype=np.float64)
    for naipe, path in group_wavs.items():
        gl, gr = gains.get(naipe, (0.8, 0.8))
        x = _read_stereo_float(Path(path))
        n = min(n_samples, len(x))
        if n <= 0:
            continue
        mix[:n, 0] += x[:n, 0] * gl
        mix[:n, 1] += x[:n, 1] * gr
    return mix


def compose_and_render(blueprint: dict[str, Any], duration_s: float, work_dir: str | Path) -> dict[str, Any]:
    """Compõe a partitura por naipe e renderiza cada grupo via sfizz+SSO.

    Retorna {raw_wav, stem_wavs{pad,pulse,motif}, info{...}}.
    Levanta OrchestraUnavailable se sfizz/SSO estiverem ausentes."""
    exe = find_sfizz_render()
    if exe is None:
        raise OrchestraUnavailable(
            "sfizz_render não encontrado (rode fetch_orchestra_assets.py p/ instalar o sfizz 1.2.3)")
    if not SSO_ROOT.exists():
        raise OrchestraUnavailable(
            "Biblioteca SSO não encontrada em models/orchestra-sso (rode fetch_orchestra_assets.py)")

    work = Path(work_dir)
    orch_dir = work / "orchestra"
    orch_dir.mkdir(parents=True, exist_ok=True)

    score = compose_score(blueprint, float(duration_s))
    bpm = float(score["bpm"])
    n_samples = int(float(duration_s) * SR)

    group_wavs: dict[str, str] = {}
    gains: dict[str, tuple[float, float]] = {}
    warnings: list[str] = []
    rendered: dict[str, Any] = {}

    for naipe, (rel_patch, gl, gr) in NAIPE_PATCHES.items():
        evs = score["events_by_naipe"].get(naipe) or []
        if not evs:
            continue
        sfz_path = SSO_ROOT / rel_patch
        if not sfz_path.exists():
            warnings.append(f"patch ausente p/ {naipe}: {rel_patch}")
            continue
        midi_path = orch_dir / f"{naipe}.mid"
        wav_path = orch_dir / f"{naipe}.wav"
        _write_group_midi(evs, bpm, midi_path)
        try:
            _render_group(exe, sfz_path, midi_path, wav_path, float(duration_s))
        except OrchestraUnavailable as e:
            warnings.append(f"{naipe}: {e}")
            continue
        group_wavs[naipe] = str(wav_path)
        gains[naipe] = (gl, gr)
        rendered[naipe] = {"patch": rel_patch, "events": len(evs)}

    if not group_wavs:
        raise OrchestraUnavailable("Nenhum naipe orquestral pôde ser renderizado (patches ausentes).")

    mix = _mix_groups(group_wavs, gains, n_samples)

    # Reverb de sala leve + glue (mesma cola do motor DSP)
    reverb_mix = float(min(max(float(blueprint.get("reverb_mix", 0.25) or 0.0), 0.0), 0.3))
    delay_mix = float(min(max(float(blueprint.get("delay_mix", 0.15) or 0.0), 0.0), 0.2))
    mix = _apply_delay_reverb(mix, delay_sec=60.0 / bpm * 0.75, delay_mix=delay_mix, reverb_mix=reverb_mix)
    mix = np.tanh(mix * 1.15) * 0.85

    fade = min(int(0.8 * SR), n_samples // 6)
    if fade > 0:
        mix[:fade] *= np.linspace(0.0, 1.0, fade)[:, None]
        mix[-fade:] *= np.linspace(1.0, 0.0, fade)[:, None]

    raw_wav = str(work / "orchestra_mix.wav")
    save_stereo_wav(raw_wav, mix)

    stem_wavs: dict[str, str] = {}
    for stem_name, naipe_list in STEM_GROUPS.items():
        sub = {n: p for n, p in group_wavs.items() if n in naipe_list}
        if not sub:
            continue
        stem_mix = _mix_groups(sub, gains, n_samples)
        stem_mix = np.tanh(stem_mix * 1.1) * 0.85
        sp = str(orch_dir / f"stem_{stem_name}.wav")
        save_stereo_wav(sp, stem_mix)
        stem_wavs[stem_name] = sp

    return {
        "raw_wav": raw_wav,
        "stem_wavs": stem_wavs,
        "info": {
            "engine": "orchestra-sso-sfizz",
            "sfizz_render": str(exe),
            "bpm": bpm,
            "bars": score["bars"],
            "sections": score["sections"],
            "naipes": rendered,
            "warnings": warnings,
        },
    }


_VOICE_TO_NAIPE_DEFAULT = [
    "strings_high_sustain", "strings_mid_sustain", "woodwinds_sustain",
    "basses_sustain", "brass_sustain", "harp",
]


def render_events_by_naipe(events_by_voice: dict[str, list[dict[str, Any]]], bpm: float,
                           duration_s: float, work_dir: str | Path,
                           voice_to_naipe: dict[str, str] | None = None) -> dict[str, Any]:
    """Renderiza eventos externos (ex.: do score_planner ABC) por naipe via sfizz+SSO.

    Vozes sem mapeamento explícito caem na ordem padrão de naipes por índice da
    voz ordenada. Eventos no formato do score_planner: {midi, start, dur}.
    Levanta OrchestraUnavailable sem sfizz/SSO (nunca finge render orquestral).
    """
    exe = find_sfizz_render()
    if exe is None:
        raise OrchestraUnavailable(
            "sfizz_render não encontrado (rode fetch_orchestra_assets.py p/ instalar o sfizz 1.2.3)")
    if not SSO_ROOT.exists():
        raise OrchestraUnavailable(
            "Biblioteca SSO não encontrada em models/orchestra-sso (rode fetch_orchestra_assets.py)")
    work = Path(work_dir)
    orch_dir = work / "orchestra_events"
    orch_dir.mkdir(parents=True, exist_ok=True)
    mapping = dict(voice_to_naipe or {})
    for idx, voice_id in enumerate(sorted(events_by_voice)):
        mapping.setdefault(str(voice_id), _VOICE_TO_NAIPE_DEFAULT[idx % len(_VOICE_TO_NAIPE_DEFAULT)])
    by_naipe: dict[str, list[dict[str, Any]]] = {}
    for voice_id, events in events_by_voice.items():
        naipe = mapping.get(str(voice_id))
        if naipe not in NAIPE_PATCHES:
            continue
        for ev in events:
            if ev.get("midi") is None:
                continue
            by_naipe.setdefault(naipe, []).append({
                "midi": int(ev["midi"]), "start_beat": float(ev["start"]),
                "dur_beats": float(ev["dur"]), "velocity": 85,
            })
    n_samples = int(float(duration_s) * SR)
    group_wavs: dict[str, str] = {}
    gains: dict[str, tuple[float, float]] = {}
    warnings: list[str] = []
    rendered: dict[str, Any] = {}
    for naipe, evs in sorted(by_naipe.items()):
        if not evs:
            continue
        rel_patch, gl, gr = NAIPE_PATCHES[naipe]
        sfz_path = SSO_ROOT / rel_patch
        if not sfz_path.exists():
            warnings.append(f"patch ausente p/ {naipe}: {rel_patch}")
            continue
        midi_path = orch_dir / f"{naipe}.mid"
        wav_path = orch_dir / f"{naipe}.wav"
        _write_group_midi(evs, float(bpm), midi_path)
        try:
            _render_group(exe, sfz_path, midi_path, wav_path, float(duration_s))
        except OrchestraUnavailable as e:
            warnings.append(f"{naipe}: {e}")
            continue
        group_wavs[naipe] = str(wav_path)
        gains[naipe] = (gl, gr)
        rendered[naipe] = {"patch": rel_patch, "events": len(evs), "voice_source": str(mapping)}
    if not group_wavs:
        raise OrchestraUnavailable("Nenhum naipe pôde ser renderizado a partir dos eventos.")
    mix = _mix_groups(group_wavs, gains, n_samples)
    mix = _apply_delay_reverb(mix, delay_sec=60.0 / float(bpm) * 0.75, delay_mix=0.15, reverb_mix=0.25)
    mix = np.tanh(mix * 1.15) * 0.85
    fade = min(int(0.8 * SR), n_samples // 6)
    if fade > 0:
        mix[:fade] *= np.linspace(0.0, 1.0, fade)[:, None]
        mix[-fade:] *= np.linspace(1.0, 0.0, fade)[:, None]
    raw_wav = str(work / "orchestra_events_mix.wav")
    save_stereo_wav(raw_wav, mix)
    stem_wavs: dict[str, str] = {}
    for stem_name, naipe_list in STEM_GROUPS.items():
        sub = {n: p for n, p in group_wavs.items() if n in naipe_list}
        if not sub:
            continue
        stem_mix = np.tanh(_mix_groups(sub, gains, n_samples) * 1.1) * 0.85
        sp = str(orch_dir / f"stem_{stem_name}.wav")
        save_stereo_wav(sp, stem_mix)
        stem_wavs[stem_name] = sp
    return {
        "raw_wav": raw_wav,
        "stem_wavs": stem_wavs,
        "info": {
            "engine": "orchestra-events-sfizz",
            "sfizz_render": str(exe),
            "bpm": float(bpm),
            "naipes": rendered,
            "warnings": warnings,
            "voice_to_naipe": mapping,
        },
    }
