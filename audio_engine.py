import random
from pathlib import Path
from typing import Any

import numpy as np
from midiutil import MIDIFile
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

SAMPLE_RATE = 44100

NOTE_BASE = {
    "C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3,
    "E": 4, "F": 5, "F#": 6, "GB": 6, "G": 7, "G#": 8,
    "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11,
}

SCALES = {
    "minor": [0, 2, 3, 5, 7, 8, 10],
    "major": [0, 2, 4, 5, 7, 9, 11],
    "dorian": [0, 2, 3, 5, 7, 9, 10],
    "phrygian": [0, 1, 3, 5, 7, 8, 10],
    "harmonic_minor": [0, 2, 3, 5, 7, 8, 11],
    "pentatonic_minor": [0, 3, 5, 7, 10, 12, 15],
    "pentatonic_major": [0, 2, 4, 7, 9, 12, 14],
    "blues": [0, 3, 5, 6, 7, 10, 12],
}


def midi_to_hz(midi_note: int) -> float:
    return 440.0 * (2.0 ** ((midi_note - 69) / 12.0))


def _lowpass(signal: np.ndarray, cutoff_hz: float, sr: int = SAMPLE_RATE, order: int = 3) -> np.ndarray:
    nyq = 0.5 * sr
    cutoff = max(40.0, min(cutoff_hz, nyq - 100.0))
    sos = butter(order, cutoff / nyq, btype="low", output="sos")
    return sosfilt(sos, signal)


def _bandpass(signal: np.ndarray, low_hz: float, high_hz: float, sr: int = SAMPLE_RATE, order: int = 2) -> np.ndarray:
    nyq = 0.5 * sr
    lo = max(30.0, min(low_hz, nyq - 300.0))
    hi = max(lo + 50.0, min(high_hz, nyq - 100.0))
    sos = butter(order, [lo / nyq, hi / nyq], btype="band", output="sos")
    return sosfilt(sos, signal)


def _pink_noise(n_samples: int, rng: np.random.Generator) -> np.ndarray:
    # Voss-McCartney / spectral shaping approximation via FFT
    white = rng.standard_normal(n_samples)
    fft = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n_samples, d=1.0 / SAMPLE_RATE)
    scale = 1.0 / np.sqrt(np.maximum(freqs, 1.0))
    pink = np.fft.irfft(fft * scale, n=n_samples)
    peak = np.max(np.abs(pink))
    return pink / peak if peak > 0 else pink


def _apply_delay_reverb(
    stereo: np.ndarray, delay_sec: float = 0.32, delay_mix: float = 0.25, reverb_mix: float = 0.3
) -> np.ndarray:
    out = stereo.copy()
    n = out.shape[0]
    if delay_mix > 0.01:
        d_samples = int(delay_sec * SAMPLE_RATE)
        if d_samples < n:
            tap1 = np.zeros_like(out)
            tap1[d_samples:, 0] = out[:-d_samples, 1] * 0.65
            tap1[d_samples:, 1] = out[:-d_samples, 0] * 0.65
            d2 = int(delay_sec * 1.5 * SAMPLE_RATE)
            if d2 < n:
                tap1[d2:, 0] += out[:-d2, 0] * 0.35
                tap1[d2:, 1] += out[:-d2, 1] * 0.35
            out = out + delay_mix * _lowpass(tap1, 3200.0) if out.ndim == 1 else out + delay_mix * np.column_stack(
                [_lowpass(tap1[:, 0], 3200.0), _lowpass(tap1[:, 1], 3200.0)]
            )

    if reverb_mix > 0.01:
        rev = np.zeros_like(out)
        taps = [0.029, 0.043, 0.067, 0.089, 0.113, 0.149]
        for idx, t_s in enumerate(taps):
            ds = int(t_s * SAMPLE_RATE)
            if ds < n:
                gain = (0.55 ** idx) * 0.35
                if idx % 2 == 0:
                    rev[ds:, 0] += out[:-ds, 0] * gain
                    rev[ds:, 1] += out[:-ds, 1] * (gain * 0.8)
                else:
                    rev[ds:, 0] += out[:-ds, 1] * (gain * 0.8)
                    rev[ds:, 1] += out[:-ds, 0] * gain
        rev[:, 0] = _lowpass(rev[:, 0], 2600.0)
        rev[:, 1] = _lowpass(rev[:, 1], 2600.0)
        out = out + reverb_mix * rev
    return out


def _adsr(n_samples: int, attack: float = 0.02, decay: float = 0.12, sustain: float = 0.65, release: float = 0.15) -> np.ndarray:
    a = min(int(attack * SAMPLE_RATE), n_samples // 3)
    r = min(int(release * SAMPLE_RATE), n_samples // 2)
    d = min(int(decay * SAMPLE_RATE), max(0, n_samples - a - r))
    s = max(0, n_samples - a - d - r)
    parts = []
    if a > 0:
        parts.append(np.linspace(0.0, 1.0, a))
    if d > 0:
        parts.append(np.linspace(1.0, sustain, d))
    if s > 0:
        parts.append(np.full(s, sustain))
    if r > 0:
        parts.append(np.linspace(sustain, 0.0, r))
    env = np.concatenate(parts) if parts else np.ones(n_samples)
    if len(env) < n_samples:
        env = np.pad(env, (0, n_samples - len(env)))
    return env[:n_samples]


def _synth_voice(freq: float, dur_sec: float, timbre: str, cutoff_hz: float) -> np.ndarray:
    n = max(64, int(dur_sec * SAMPLE_RATE))
    t = np.arange(n) / SAMPLE_RATE
    phase = 2.0 * np.pi * freq * t

    if timbre == "warm_pad":
        wave = (
            0.5 * np.sin(phase)
            + 0.3 * np.sin(phase * 1.003)
            + 0.2 * np.sin(phase * 2.0)
        )
        env = _adsr(n, attack=0.25, decay=0.3, sustain=0.75, release=0.35)
        return _lowpass(wave * env, min(cutoff_hz, 2400.0))

    if timbre == "saw_lead":
        # Band-limited additive sawtooth (clean, rich, zero aliasing)
        wave = np.zeros(n)
        for h in range(1, 9):
            if freq * h < 12000:
                wave += ((-1) ** (h + 1)) * np.sin(phase * h) / h
        wave *= 0.55
        env = _adsr(n, attack=0.015, decay=0.15, sustain=0.6, release=0.12)
        return _lowpass(wave * env, cutoff_hz)

    if timbre == "gritty_guitar":
        wave = np.zeros(n)
        for h in range(1, 10):
            if freq * h < 10000:
                wave += np.sin(phase * h) / (h ** 0.85)
        wave = np.tanh(wave * 1.8) * 0.55
        env = _adsr(n, attack=0.008, decay=0.22, sustain=0.55, release=0.15)
        return _lowpass(wave * env, min(cutoff_hz, 3200.0))

    if timbre == "pluck_harp":
        wave = 0.65 * np.sin(phase) + 0.25 * np.sin(phase * 2.0) + 0.12 * np.sin(phase * 3.0)
        env = np.exp(-5.5 * t) * _adsr(n, attack=0.005, decay=0.1, sustain=0.4, release=0.1)
        return _lowpass(wave * env, cutoff_hz)

    if timbre == "piano_ep":
        wave = 0.7 * np.sin(phase) + 0.22 * np.sin(phase * 2.0) + 0.08 * np.sin(phase * 4.0)
        env = np.exp(-3.2 * t) * _adsr(n, attack=0.005, decay=0.2, sustain=0.5, release=0.12)
        return _lowpass(wave * env, min(cutoff_hz, 3800.0))

    if timbre == "bell_fm":
        mod = 2.5 * np.sin(2.0 * np.pi * (freq * 2.41) * t) * np.exp(-4.0 * t)
        wave = np.sin(phase + mod) * 0.65
        env = np.exp(-3.0 * t) * _adsr(n, attack=0.004, decay=0.2, sustain=0.35, release=0.2)
        return wave * env

    if timbre == "opera_strings":
        vib = 1.0 + 0.004 * np.sin(2.0 * np.pi * 5.2 * t)
        p = 2.0 * np.pi * freq * vib * t
        wave = 0.5 * np.sin(p) + 0.3 * np.sin(p * 2.0) + 0.15 * np.sin(p * 3.0)
        env = _adsr(n, attack=0.18, decay=0.2, sustain=0.8, release=0.25)
        return _lowpass(wave * env, min(cutoff_hz, 3000.0))

    if timbre == "brass_horn":
        wave = np.zeros(n)
        for h in range(1, 7):
            wave += np.sin(phase * h) / (h ** 1.1)
        env = _adsr(n, attack=0.07, decay=0.15, sustain=0.75, release=0.18)
        return _lowpass(wave * env * 0.6, min(cutoff_hz, 2600.0))

    # Default clean sine-triangle
    wave = 0.7 * np.sin(phase) + 0.25 * np.sin(phase * 2.0)
    env = _adsr(n)
    return wave * env


def _synth_drum_hit(kind: str, rng: np.random.Generator) -> np.ndarray:
    if kind == "kick":
        n = int(0.28 * SAMPLE_RATE)
        t = np.arange(n) / SAMPLE_RATE
        freq_sweep = 48.0 + 110.0 * np.exp(-28.0 * t)
        phase = 2.0 * np.pi * np.cumsum(freq_sweep) / SAMPLE_RATE
        return np.sin(phase) * np.exp(-9.5 * t) * 0.85

    if kind == "boom":
        n = int(0.9 * SAMPLE_RATE)
        t = np.arange(n) / SAMPLE_RATE
        freq_sweep = 36.0 + 70.0 * np.exp(-12.0 * t)
        phase = 2.0 * np.pi * np.cumsum(freq_sweep) / SAMPLE_RATE
        body = np.sin(phase) * np.exp(-3.5 * t)
        rumble = _lowpass(rng.standard_normal(n), 280.0) * np.exp(-4.0 * t)
        return (body * 0.75 + rumble * 0.45)

    if kind == "snare":
        n = int(0.22 * SAMPLE_RATE)
        t = np.arange(n) / SAMPLE_RATE
        tone = np.sin(2.0 * np.pi * 185.0 * t) * np.exp(-18.0 * t)
        noise = _bandpass(rng.standard_normal(n), 900.0, 5500.0) * np.exp(-14.0 * t)
        return (tone * 0.45 + noise * 0.6)

    if kind == "hat":
        n = int(0.08 * SAMPLE_RATE)
        t = np.arange(n) / SAMPLE_RATE
        noise = _bandpass(rng.standard_normal(n), 5000.0, 11000.0) * np.exp(-42.0 * t)
        return noise * 0.35

    if kind == "rim":
        n = int(0.09 * SAMPLE_RATE)
        t = np.arange(n) / SAMPLE_RATE
        return (np.sin(2.0 * np.pi * 620.0 * t) + 0.5 * np.sin(2.0 * np.pi * 1240.0 * t)) * np.exp(-32.0 * t) * 0.4

    return np.zeros(int(0.05 * SAMPLE_RATE))


def _mix_in(buf: np.ndarray, sample: np.ndarray, start_idx: int, gain_l: float, gain_r: float) -> None:
    if start_idx >= buf.shape[0] or start_idx < 0:
        return
    end_idx = min(buf.shape[0], start_idx + len(sample))
    length = end_idx - start_idx
    if length <= 0:
        return
    buf[start_idx:end_idx, 0] += sample[:length] * gain_l
    buf[start_idx:end_idx, 1] += sample[:length] * gain_r


def save_stereo_wav(filepath: str, stereo: np.ndarray, sr: int = SAMPLE_RATE) -> str:
    Path(filepath).parent.mkdir(parents=True, exist_ok=True)
    peak = np.max(np.abs(stereo))
    if peak > 0:
        stereo = stereo / peak * 0.85
    pcm = (np.clip(stereo, -1.0, 1.0) * 32767.0).astype(np.int16)
    wavfile.write(filepath, sr, pcm)
    return filepath


def synthesize_music(blueprint: dict[str, Any], duration: float, out_wav: str, out_mid: str | None = None) -> str:
    seed = int(blueprint.get("seed", random.randint(1, 999999)))
    rng = np.random.default_rng(seed)
    py_rng = random.Random(seed)

    bpm = float(np.clip(float(blueprint.get("bpm", 115)), 55.0, 175.0))
    root_name = str(blueprint.get("root_note", "A")).upper().strip()
    root_offset = NOTE_BASE.get(root_name, 9)
    scale_name = str(blueprint.get("scale", "minor")).lower().strip()
    scale_intervals = SCALES.get(scale_name, SCALES["minor"])

    chords = blueprint.get("chord_progression") or [0, 5, 3, 4]
    if not isinstance(chords, list) or len(chords) < 2:
        chords = [0, 5, 3, 4]

    lead_timbre = str(blueprint.get("lead_timbre", "saw_lead")).lower()
    bass_style = str(blueprint.get("bass_style", "driving_8th")).lower()
    drum_style = str(blueprint.get("drum_style", "techno_4x4")).lower()
    melody_density = float(np.clip(float(blueprint.get("melody_density", 0.6)), 0.15, 0.95))
    brightness_hz = float(np.clip(float(blueprint.get("brightness_hz", 2800)), 600.0, 6500.0))
    reverb_mix = float(np.clip(float(blueprint.get("reverb_mix", 0.3)), 0.0, 0.7))
    delay_mix = float(np.clip(float(blueprint.get("delay_mix", 0.22)), 0.0, 0.6))

    n_samples = int(duration * SAMPLE_RATE)
    stereo = np.zeros((n_samples, 2), dtype=np.float64)

    beat_sec = 60.0 / bpm
    bar_sec = beat_sec * 4.0
    total_bars = max(1, int(np.ceil(duration / bar_sec)))

    def scale_midi(degree: int, octave: int = 4) -> int:
        idx = degree % len(scale_intervals)
        oct_shift = degree // len(scale_intervals)
        return 12 * (octave + 1 + oct_shift) + root_offset + scale_intervals[idx]

    midi = MIDIFile(3) if out_mid else None
    if midi:
        midi.addTempo(0, 0, bpm)

    # Pre-synthesize drum hits
    kick = _synth_drum_hit("kick", rng)
    boom = _synth_drum_hit("boom", rng)
    snare = _synth_drum_hit("snare", rng)
    hat = _synth_drum_hit("hat", rng)
    rim = _synth_drum_hit("rim", rng)

    # Create 2 memorable melodic motifs (A and B) so sections vary musically!
    motif_a = [py_rng.choice([0, 1, 2, 3, 4, 5, 6, 7]) for _ in range(8)]
    motif_b = [py_rng.choice([2, 4, 5, 6, 7, 8, 9]) for _ in range(8)]

    for bar in range(total_bars):
        bar_start_sec = bar * bar_sec
        if bar_start_sec >= duration:
            break

        # Section energy progression (Intro -> Main -> Peak -> Bridge -> Outro)
        is_intro = bar == 0 and total_bars >= 4
        is_bridge = (total_bars >= 8) and (bar % 8 in [6, 7])
        section_gain = 0.65 if is_intro else (0.8 if is_bridge else 1.0)

        deg = int(chords[bar % len(chords)]) % len(scale_intervals)
        chord_notes = [scale_midi(deg, 3), scale_midi(deg + 2, 3), scale_midi(deg + 4, 3)]
        pad_timbre = "opera_strings" if lead_timbre == "opera_strings" else "warm_pad"

        # 1. Pad / Harmony per bar
        pad_dur = min(bar_sec + 0.15, duration - bar_start_sec + 0.1)
        for idx_n, m_note in enumerate(chord_notes):
            voice = _synth_voice(midi_to_hz(m_note), pad_dur, pad_timbre, brightness_hz * 0.85)
            pan = 0.4 + 0.2 * (idx_n - 1)
            pgain = 0.26 * float(py_rng.uniform(0.9, 1.08))
            _mix_in(stereo, voice, int(bar_start_sec * SAMPLE_RATE), pgain * (1.0 - pan * 0.3), pgain * (0.7 + pan * 0.3))
            if midi:
                midi.addNote(0, 0, m_note, bar * 4, 4, 70)

        # 2. Bassline
        if bass_style != "none":
            if bass_style == "sustained_sub":
                b_note = scale_midi(deg, 2)
                b_voice = _synth_voice(midi_to_hz(b_note), bar_sec, "warm_pad", 420.0)
                _mix_in(stereo, b_voice, int(bar_start_sec * SAMPLE_RATE), 0.45 * section_gain, 0.45 * section_gain)
                if midi:
                    midi.addNote(1, 1, b_note, bar * 4, 4, 90)
            else:
                steps = 8 if bass_style in ["driving_8th", "syncopated_arp", "power_chord"] else 4
                step_sec = bar_sec / steps
                for s in range(steps):
                    if bass_style == "syncopated_arp" and s in [1, 5]:
                        continue
                    note_deg = deg if bass_style != "walking" else deg + (s % 4)
                    b_note = scale_midi(note_deg, 2)
                    b_voice = _synth_voice(midi_to_hz(b_note), step_sec * 0.85, "saw_lead" if "driving" in bass_style else "warm_pad", 550.0)
                    accent = [1.0, 0.72, 0.88, 0.72][s % 4] * float(py_rng.uniform(0.9, 1.05))
                    t_idx = int((bar_start_sec + s * step_sec + float(py_rng.uniform(-0.012, 0.012))) * SAMPLE_RATE)
                    _mix_in(stereo, b_voice, t_idx, 0.38 * section_gain * accent, 0.38 * section_gain * accent)
                    if midi:
                        midi.addNote(1, 1, b_note, bar * 4 + s * (4.0 / steps), 4.0 / steps, 92)

        # 3. Lead Melody / Arpeggio (skip heavy lead during intro)
        if not is_intro:
            motif = motif_b if (bar // 4) % 2 == 1 else motif_a
            steps = 8
            step_sec = bar_sec / steps
            for s in range(steps):
                if py_rng.random() > melody_density:
                    continue
                m_deg = deg + motif[(s + bar) % len(motif)]
                m_note = scale_midi(m_deg, 4)
                dur_note = step_sec * (1.4 if s % 2 == 0 else 0.85)
                l_voice = _synth_voice(midi_to_hz(m_note), dur_note, lead_timbre, brightness_hz)
                pan_l = 0.55 if s % 2 == 0 else 0.45
                lgain = float(py_rng.uniform(0.8, 1.05))
                t_idx = int((bar_start_sec + s * step_sec + float(py_rng.uniform(-0.015, 0.015))) * SAMPLE_RATE)
                _mix_in(stereo, l_voice, t_idx, 0.34 * pan_l * section_gain * lgain, 0.34 * (1.0 - pan_l + 0.1) * section_gain * lgain)
                if midi:
                    midi.addNote(2, 2, m_note, bar * 4 + s * 0.5, 0.5, int(py_rng.randint(80, 102)))

        # 4. Drums / Percussion
        if drum_style != "none" and not is_intro:
            step_16 = bar_sec / 16.0
            for s in range(16):
                jg = float(py_rng.uniform(0.88, 1.06))
                jt = int(py_rng.uniform(-0.008, 0.008) * SAMPLE_RATE)
                t_idx = int((bar_start_sec + s * step_16) * SAMPLE_RATE) + jt
                if drum_style in ["techno_4x4", "industrial_heavy"]:
                    if s % 4 == 0:
                        _mix_in(stereo, kick, t_idx, 0.55 * jg, 0.55 * jg)
                    if s in [4, 12] or (drum_style == "industrial_heavy" and s == 14):
                        _mix_in(stereo, snare, t_idx, 0.42 * jg, 0.42 * jg)
                    if s % 2 == 1 or (drum_style == "industrial_heavy" and s % 2 == 0):
                        _mix_in(stereo, hat, t_idx, 0.22 * jg, 0.25 * jg)
                elif drum_style == "rock_kit":
                    if s in [0, 6, 8, 10]:
                        _mix_in(stereo, kick, t_idx, 0.55 * jg, 0.55 * jg)
                    if s in [4, 12]:
                        _mix_in(stereo, snare, t_idx, 0.48 * jg, 0.48 * jg)
                    if s % 2 == 0:
                        _mix_in(stereo, hat, t_idx, 0.24 * jg, 0.20 * jg)
                elif drum_style == "jazz_brush":
                    if s in [0, 10]:
                        _mix_in(stereo, kick, t_idx, 0.35 * jg, 0.35 * jg)
                    if s in [0, 4, 7, 8, 12, 15]:
                        _mix_in(stereo, hat, t_idx, 0.18 * jg, 0.22 * jg)
                elif drum_style == "folk_perc":
                    if s in [0, 8]:
                        _mix_in(stereo, kick, t_idx, 0.42 * jg, 0.42 * jg)
                    if s in [4, 12, 14]:
                        _mix_in(stereo, rim, t_idx, 0.35 * jg, 0.30 * jg)
                elif drum_style == "cinematic_boom":
                    if s == 0:
                        _mix_in(stereo, boom, t_idx, 0.62 * jg, 0.62 * jg)
                    if s == 8 and bar % 2 == 1:
                        _mix_in(stereo, snare, t_idx, 0.32 * jg, 0.32 * jg)

    stereo = _apply_delay_reverb(stereo, delay_sec=beat_sec * 0.75, delay_mix=delay_mix, reverb_mix=reverb_mix)

    # Cola de mixagem: saturação suave (glue) antes dos fades — menos "MIDI seco"
    stereo = np.tanh(stereo * 1.2) * 0.85

    # Smooth fade-in and fade-out
    fade = min(int(1.5 * SAMPLE_RATE), n_samples // 6)
    if fade > 0:
        stereo[:fade] *= np.linspace(0.0, 1.0, fade)[:, None]
        stereo[-fade:] *= np.linspace(1.0, 0.0, fade)[:, None]

    if midi and out_mid:
        with open(out_mid, "wb") as f:
            midi.writeFile(f)

    return save_stereo_wav(out_wav, stereo)


def synthesize_ambient(blueprint: dict[str, Any], duration: float, out_wav: str) -> str:
    rng = np.random.default_rng()
    n_samples = int(duration * SAMPLE_RATE)
    t = np.arange(n_samples) / SAMPLE_RATE
    stereo = np.zeros((n_samples, 2), dtype=np.float64)

    layers = blueprint.get("layers") or ["dark_drone", "wind"]
    density = float(np.clip(float(blueprint.get("density", 0.6)), 0.15, 0.95))
    brightness = float(np.clip(float(blueprint.get("brightness_hz", 2000)), 400.0, 5000.0))
    reverb_mix = float(np.clip(float(blueprint.get("reverb_mix", 0.45)), 0.0, 0.75))

    for layer in layers:
        l_name = str(layer).lower()
        if l_name == "wind":
            p_l = _lowpass(_pink_noise(n_samples, rng), min(brightness, 950.0))
            p_r = _lowpass(_pink_noise(n_samples, rng), min(brightness, 950.0))
            gust = 0.45 + 0.35 * np.sin(2.0 * np.pi * 0.13 * t) + 0.2 * np.sin(2.0 * np.pi * 0.047 * t + 1.1)
            stereo[:, 0] += p_l * gust * 0.42
            stereo[:, 1] += p_r * np.roll(gust, int(0.4 * SAMPLE_RATE)) * 0.42

        elif l_name == "rain":
            rain_l = _bandpass(_pink_noise(n_samples, rng), 800.0, min(brightness + 1800.0, 6500.0))
            rain_r = _bandpass(_pink_noise(n_samples, rng), 800.0, min(brightness + 1800.0, 6500.0))
            stereo[:, 0] += rain_l * 0.36
            stereo[:, 1] += rain_r * 0.36

        elif l_name == "water_drips":
            count = int(duration * (0.8 + density * 1.5))
            for _ in range(count):
                pos = int(rng.uniform(0.1, max(0.2, duration - 0.3)) * SAMPLE_RATE)
                dn = int(0.14 * SAMPLE_RATE)
                dt = np.arange(dn) / SAMPLE_RATE
                f0 = rng.uniform(550.0, 1450.0)
                sweep = f0 * (1.0 + 0.6 * (dt / 0.14))
                drip = np.sin(2.0 * np.pi * np.cumsum(sweep) / SAMPLE_RATE) * np.exp(-26.0 * dt) * 0.38
                pan = rng.uniform(0.15, 0.85)
                _mix_in(stereo, drip, pos, 1.0 - pan, pan)

        elif l_name == "forest_birds":
            count = int(duration * (0.4 + density * 0.9))
            for _ in range(count):
                pos = int(rng.uniform(0.1, max(0.2, duration - 0.5)) * SAMPLE_RATE)
                chirp_len = int(rng.uniform(0.08, 0.18) * SAMPLE_RATE)
                ct = np.arange(chirp_len) / SAMPLE_RATE
                f_base = rng.uniform(1800.0, 3900.0)
                f_mod = f_base + rng.uniform(400.0, 1100.0) * np.sin(2.0 * np.pi * rng.uniform(14.0, 28.0) * ct)
                chirp = np.sin(2.0 * np.pi * np.cumsum(f_mod) / SAMPLE_RATE) * _adsr(chirp_len, 0.01, 0.04, 0.5, 0.04) * 0.22
                pan = rng.uniform(0.1, 0.9)
                _mix_in(stereo, chirp, pos, 1.0 - pan, pan)

        elif l_name == "crowd_murmur":
            for band_hz in [380.0, 680.0, 1150.0, 1850.0]:
                n_l = _bandpass(_pink_noise(n_samples, rng), band_hz * 0.8, band_hz * 1.25)
                n_r = _bandpass(_pink_noise(n_samples, rng), band_hz * 0.8, band_hz * 1.25)
                cadence = 0.5 + 0.45 * np.sin(2.0 * np.pi * rng.uniform(1.8, 4.2) * t + rng.uniform(0, 3.14))
                stereo[:, 0] += n_l * cadence * 0.22
                stereo[:, 1] += n_r * np.roll(cadence, int(0.15 * SAMPLE_RATE)) * 0.22

        elif l_name == "urban_city":
            traffic = _lowpass(_pink_noise(n_samples, rng), 320.0)
            swell = 0.6 + 0.35 * np.sin(2.0 * np.pi * 0.09 * t)
            stereo[:, 0] += traffic * swell * 0.42
            stereo[:, 1] += np.roll(traffic, int(0.08 * SAMPLE_RATE)) * swell * 0.42

        elif l_name == "thunder_rumble":
            count = max(1, int(duration / 12.0))
            for _ in range(count):
                pos = int(rng.uniform(0.5, max(1.0, duration - 4.0)) * SAMPLE_RATE)
                rn = int(min(4.5, duration * 0.4) * SAMPLE_RATE)
                rumble = _lowpass(_pink_noise(rn, rng), 180.0) * _adsr(rn, 0.25, 1.2, 0.4, 1.5) * 0.85
                _mix_in(stereo, rumble, pos, 0.8, 0.75)

        else:  # dark_drone
            for f in [55.0, 82.41, 110.0, 164.81]:
                det = rng.uniform(0.996, 1.004)
                lfo = 0.5 + 0.45 * np.sin(2.0 * np.pi * rng.uniform(0.04, 0.12) * t)
                stereo[:, 0] += np.sin(2.0 * np.pi * f * t) * lfo * 0.14
                stereo[:, 1] += np.sin(2.0 * np.pi * f * det * t) * lfo * 0.14

    stereo = _apply_delay_reverb(stereo, delay_sec=0.45, delay_mix=0.2, reverb_mix=reverb_mix)
    fade = min(int(1.5 * SAMPLE_RATE), n_samples // 6)
    if fade > 0:
        stereo[:fade] *= np.linspace(0.0, 1.0, fade)[:, None]
        stereo[-fade:] *= np.linspace(1.0, 0.0, fade)[:, None]
    return save_stereo_wav(out_wav, stereo)


def synthesize_sfx(blueprint: dict[str, Any], duration: float, out_wav: str) -> str:
    rng = np.random.default_rng()
    sfx_type = str(blueprint.get("sfx_type", "impact")).lower()
    material = str(blueprint.get("material", "default")).lower()
    intensity = float(np.clip(float(blueprint.get("intensity", 0.8)), 0.2, 1.0))
    pitch_hz = float(np.clip(float(blueprint.get("pitch_hz", 300)), 50.0, 3000.0))
    repeat_count = int(np.clip(int(blueprint.get("repeat_count", 1)), 1, 12))
    reverb_mix = float(np.clip(float(blueprint.get("reverb_mix", 0.25)), 0.0, 0.65))

    dur = float(np.clip(duration, 0.3, 15.0))
    n_samples = int(dur * SAMPLE_RATE)
    stereo = np.zeros((n_samples, 2), dtype=np.float64)

    if sfx_type == "footsteps":
        steps = max(repeat_count, min(10, int(dur / 0.42)))
        interval = dur / max(1, steps)
        for s in range(steps):
            pos = int(s * interval * SAMPLE_RATE)
            sn = int(0.18 * SAMPLE_RATE)
            st = np.arange(sn) / SAMPLE_RATE
            if "grass" in material or "grama" in material or "leaves" in material:
                hit = _bandpass(rng.standard_normal(sn), 1200.0, 5200.0) * np.exp(-22.0 * st) * 0.7
            elif "wood" in material or "madeira" in material:
                thump = np.sin(2.0 * np.pi * rng.uniform(115.0, 145.0) * st) * np.exp(-26.0 * st)
                snap = _bandpass(rng.standard_normal(sn), 500.0, 1800.0) * np.exp(-30.0 * st)
                hit = thump * 0.7 + snap * 0.45
            elif "metal" in material:
                hit = (np.sin(2.0 * np.pi * 410.0 * st) + 0.6 * np.sin(2.0 * np.pi * 920.0 * st)) * np.exp(-16.0 * st) * 0.65
            else:
                thump = np.sin(2.0 * np.pi * 95.0 * st) * np.exp(-24.0 * st)
                grit = _bandpass(rng.standard_normal(sn), 700.0, 3200.0) * np.exp(-28.0 * st)
                hit = thump * 0.6 + grit * 0.5
            pan = 0.45 if s % 2 == 0 else 0.55
            _mix_in(stereo, hit * intensity, pos, pan, 1.0 - pan)

    elif sfx_type == "gunshot":
        t = np.arange(n_samples) / SAMPLE_RATE
        crack = _bandpass(rng.standard_normal(n_samples), 600.0, 6500.0) * np.exp(-18.0 * t)
        punch = np.sin(2.0 * np.pi * (65.0 + 180.0 * np.exp(-45.0 * t)) * t) * np.exp(-20.0 * t)
        tail = _lowpass(_pink_noise(n_samples, rng), 900.0) * np.exp(-4.5 * t) * 0.4
        mono = (crack * 0.7 + punch * 0.65 + tail) * intensity
        stereo[:, 0] = mono
        stereo[:, 1] = mono

    elif sfx_type in ["explosion", "impact"]:
        t = np.arange(n_samples) / SAMPLE_RATE
        sub = np.sin(2.0 * np.pi * (38.0 + 95.0 * np.exp(-10.0 * t)) * t) * np.exp(-2.8 * t)
        blast = _lowpass(_pink_noise(n_samples, rng), 1100.0) * np.exp(-2.4 * t)
        crackle = _bandpass(rng.standard_normal(n_samples), 1500.0, 5000.0) * np.exp(-4.0 * t) * 0.35
        mono = (sub * 0.75 + blast * 0.8 + crackle) * intensity
        stereo[:, 0] = mono
        stereo[:, 1] = np.roll(mono, 45)

    elif sfx_type == "electronic":
        t = np.arange(n_samples) / SAMPLE_RATE
        sweep = pitch_hz * (1.5 * np.exp(-6.0 * t) + 0.35)
        mod = 2.0 * np.sin(2.0 * np.pi * (pitch_hz * 0.5) * t)
        mono = np.sin(2.0 * np.pi * np.cumsum(sweep) / SAMPLE_RATE + mod) * _adsr(n_samples, 0.01, 0.12, 0.4, 0.2) * intensity
        stereo[:, 0] = mono
        stereo[:, 1] = mono

    elif sfx_type == "beast":
        t = np.arange(n_samples) / SAMPLE_RATE
        f0 = rng.uniform(62.0, 95.0)
        fm = 4.0 * np.sin(2.0 * np.pi * rng.uniform(18.0, 32.0) * t)
        growl = np.tanh(np.sin(2.0 * np.pi * f0 * t + fm) * 2.5)
        throat = _bandpass(_pink_noise(n_samples, rng), 250.0, 950.0)
        env = _adsr(n_samples, 0.08, 0.25, 0.7, 0.35)
        mono = _lowpass((growl * 0.65 + throat * 0.45) * env, 1400.0) * intensity
        stereo[:, 0] = mono
        stereo[:, 1] = mono

    elif sfx_type == "bird":
        return synthesize_ambient({"layers": ["forest_birds"], "density": 0.9, "reverb_mix": 0.25}, dur, out_wav)

    elif sfx_type in ["wind", "water_drip", "murmur", "city"]:
        layer_map = {"wind": "wind", "water_drip": "water_drips", "murmur": "crowd_murmur", "city": "urban_city"}
        return synthesize_ambient({"layers": [layer_map[sfx_type]], "density": 0.8, "reverb_mix": reverb_mix}, dur, out_wav)

    elif sfx_type in ["paper_scribble", "paper_write", "scribble"]:
        pos = int(0.05 * SAMPLE_RATE)
        while pos < n_samples - int(0.06 * SAMPLE_RATE):
            stroke_dur = float(rng.uniform(0.06, 0.22))
            sn = int(stroke_dur * SAMPLE_RATE)
            st = np.arange(sn) / SAMPLE_RATE
            env = np.sin(np.pi * np.clip(st / max(stroke_dur, 1e-6), 0, 1)) ** 1.5
            noise = _bandpass(rng.standard_normal(sn), 1300.0, 3800.0)
            squeak = np.sin(2.0 * np.pi * (1700.0 + 600.0 * st) * st) * 0.10
            hit = (noise * 0.55 + squeak) * env * intensity
            _mix_in(stereo, hit, pos, 0.5, 0.5)
            pos += sn + int(rng.uniform(0.02, 0.14) * SAMPLE_RATE)

    elif sfx_type in ["soft_steps", "soft_footsteps"]:
        steps = max(2, min(8, int(dur / 0.45)))
        interval = dur / max(1, steps)
        for s in range(steps):
            pos = int(s * interval * SAMPLE_RATE)
            sn = int(0.16 * SAMPLE_RATE)
            st = np.arange(sn) / SAMPLE_RATE
            grit = _lowpass(rng.standard_normal(sn), 700.0) * np.exp(-20.0 * st) * 0.35
            thump = np.sin(2.0 * np.pi * 65.0 * st) * np.exp(-22.0 * st) * 0.35
            _mix_in(stereo, (grit + thump) * intensity, pos, 0.45 if s % 2 == 0 else 0.55,
                    0.55 if s % 2 == 0 else 0.45)

    elif sfx_type in ["gentle_taps", "soft_tap"]:
        tap_positions = [0.08, 0.45, 0.78]
        for frac in tap_positions:
            pos = int(frac * dur * SAMPLE_RATE)
            sn = int(0.14 * SAMPLE_RATE)
            st = np.arange(sn) / SAMPLE_RATE
            tap = (np.sin(2.0 * np.pi * 260.0 * st) + 0.4 * np.sin(2.0 * np.pi * 520.0 * st)) * np.exp(-18.0 * st)
            click = _bandpass(rng.standard_normal(sn), 900.0, 3000.0) * np.exp(-30.0 * st) * 0.25
            _mix_in(stereo, (tap * 0.6 + click) * intensity, pos, 0.5, 0.5)

    elif sfx_type == "tool_metal":
        t = np.arange(n_samples) / SAMPLE_RATE
        ratios = [1.0, 2.32, 3.87, 5.14]
        mono = np.zeros(n_samples)
        for idx, r in enumerate(ratios):
            mono += np.sin(2.0 * np.pi * (pitch_hz * r) * t) * np.exp(-(4.5 + idx * 2.5) * t) / (idx + 1)
        stereo[:, 0] = mono * intensity
        stereo[:, 1] = mono * intensity

    else:
        return synthesize_ambient({"layers": ["wind"], "density": 0.7, "reverb_mix": 0.3}, dur, out_wav)

    stereo = _apply_delay_reverb(stereo, delay_sec=0.18, delay_mix=0.1, reverb_mix=reverb_mix)
    return save_stereo_wav(out_wav, stereo)


def synthesize_choir(blueprint: dict[str, Any], duration: float, out_wav: str) -> str:
    """Coral SATB paramétrico (Épico 7.6.2): 4 naipes cantando os tons do acorde.

    Cada voz = osciladores harmônicos com vibrato, desafinação sementeada por
    naipe, envelope por compasso e panning próprio; mix + reverb leve do motor.
    É um placeholder musical honesto (timbre vocal sintético), não um SVS neural.
    """
    seed = int(blueprint.get("seed", 42) or 42)
    rng = np.random.default_rng(seed)
    bpm = float(np.clip(float(blueprint.get("bpm", 100)), 55.0, 175.0))
    root_offset = NOTE_BASE.get(str(blueprint.get("root_note", "A")).upper().strip(), 9)
    scale_intervals = SCALES.get(str(blueprint.get("scale", "minor")).lower(), SCALES["minor"])
    chords = [int(c) for c in (blueprint.get("chord_progression") or [0, 5, 3, 4])
              if isinstance(c, (int, float))]
    if len(chords) < 2:
        chords = [0, 5, 3, 4]

    def scale_midi(degree: int, octave: int) -> int:
        idx = degree % len(scale_intervals)
        return 12 * (octave + 1 + degree // len(scale_intervals)) + root_offset + scale_intervals[idx]

    n_samples = int(duration * SAMPLE_RATE)
    stereo = np.zeros((n_samples, 2), dtype=np.float64)
    bar_sec = 60.0 / bpm * 4.0
    total_bars = max(1, int(np.ceil(duration / bar_sec)))
    # (grau relativo ao acorde, oitava, pan L, ganho)
    parts = [
        ("soprano", 4, 4, 0.35, 0.42),
        ("alto", 2, 4, 0.65, 0.40),
        ("tenor", 2, 3, 0.45, 0.42),
        ("bass", 0, 2, 0.50, 0.48),
    ]
    detunes = {name: float(rng.uniform(-6.0, 6.0)) for name, *_ in parts}
    harmonics = [(1.0, 1.0), (2.0, 0.45), (3.0, 0.22), (4.0, 0.10)]

    for bar in range(total_bars):
        deg = chords[bar % len(chords)]
        start = int(bar * bar_sec * SAMPLE_RATE)
        seg_len = min(int(bar_sec * SAMPLE_RATE), max(0, n_samples - start))
        if seg_len <= 0:
            break
        t = np.arange(seg_len) / SAMPLE_RATE
        envelope = np.minimum(1.0, np.minimum(t / 0.08, (bar_sec - t) / 0.12)).clip(0.0, 1.0)
        for name, rel, octave, pan, gain in parts:
            freq = midi_to_hz(scale_midi(deg + rel, octave))
            freq *= 2 ** (detunes[name] / 1200.0)
            vibrato = 1.0 + 0.006 * np.sin(2 * np.pi * 5.5 * t + detunes[name])
            phase = 2 * np.pi * np.cumsum(freq * vibrato) / SAMPLE_RATE
            tone = np.zeros(seg_len)
            for mult, amp in harmonics:
                tone += amp * np.sin(phase * mult)
            tone *= envelope * gain
            stereo[start:start + seg_len, 0] += tone * (1.0 - pan * 0.6)
            stereo[start:start + seg_len, 1] += tone * (0.4 + pan * 0.6)

    stereo = _apply_delay_reverb(
        stereo, delay_sec=0.18, delay_mix=0.12,
        reverb_mix=float(np.clip(float(blueprint.get("reverb_mix", 0.4)), 0.0, 0.7)))
    return save_stereo_wav(out_wav, stereo)


class PyWorldUnavailable(RuntimeError):
    pass


def melody_shift_wav(src_wav: str, out_wav: str, blueprint: dict[str, Any]) -> str:
    """Canto diurno leve (Épico 7.6.2): força o F0 da fala às notas do blueprint.

    Usa WORLD (dio/stonemask/cheaptrick/D4C): mantém envelope espectral e
    aperiodicidade da voz sintetizada, substituindo a curva de F0 voiced pela
    melodia (tons do acorde por batida, oitava da voz soprano). Sem pyworld,
    levanta PyWorldUnavailable (chamador decide o fallback explícito).
    """
    try:
        import pyworld as pw
        from scipy.io import wavfile as _wav
    except Exception as e:  # pragma: no cover - dependência opcional em runtime
        raise PyWorldUnavailable(f"pyworld indisponível: {e}") from e

    sr, data = _wav.read(str(src_wav))
    y = data.astype(np.float64)
    if y.ndim > 1:
        y = y.mean(axis=1)
    if np.issubdtype(data.dtype, np.integer):
        y /= float(np.iinfo(data.dtype).max)
    if float(np.max(np.abs(y))) <= 0:
        raise PyWorldUnavailable("WAV de origem silencioso para melody shift")

    f0, t = pw.dio(y, sr)
    f0 = pw.stonemask(y, f0, t, sr)
    sp = pw.cheaptrick(y, f0, t, sr)
    ap = pw.d4c(y, f0, t, sr)

    bpm = float(np.clip(float(blueprint.get("bpm", 100)), 55.0, 175.0))
    beat_sec = 60.0 / bpm
    root_offset = NOTE_BASE.get(str(blueprint.get("root_note", "A")).upper().strip(), 9)
    intervals = SCALES.get(str(blueprint.get("scale", "minor")).lower(), SCALES["minor"])
    chords = [int(c) for c in (blueprint.get("chord_progression") or [0, 5, 3, 4])
              if isinstance(c, (int, float))]
    if len(chords) < 2:
        chords = [0, 5, 3, 4]

    def scale_midi(degree: int, octave: int = 4) -> int:
        idx = degree % len(intervals)
        return 12 * (octave + 1 + degree // len(intervals)) + root_offset + intervals[idx]

    new_f0 = f0.copy()
    for i, frame_t in enumerate(t):
        if f0[i] <= 0:
            continue  # unvoiced (consoantes/ruído) fica como está
        beat = int(frame_t / beat_sec)
        bar = beat // 4
        deg = chords[bar % len(chords)] + (4 if beat % 2 == 0 else 2)
        new_f0[i] = midi_to_hz(scale_midi(deg, 4))

    synthesized = pw.synthesize(new_f0, sp, ap, sr)
    peak = float(np.max(np.abs(synthesized))) if synthesized.size else 0.0
    if peak <= 0:
        raise PyWorldUnavailable("síntese WORLD resultou em silêncio")
    ceiling = 10 ** (-1.0 / 20.0)
    if peak > ceiling:
        synthesized = synthesized * (ceiling / peak)
    _wav.write(str(out_wav), sr, (np.clip(synthesized, -1.0, 1.0) * 32767).astype(np.int16))
    return str(out_wav)
