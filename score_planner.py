"""Partituras simbólicas via Ollama (Épicos 7.0.2/7.7.1): ABC -> validação -> MIDI.

Subset ABC deliberado e testável (cabeçalhos X/T/M/K/L/V, notas/acordes/pausas,
acidentes, oitavas, durações simples/frações/ponto, compassos). Fora do subset
vira erro explícito de validação — nunca MIDI silenciosamente errado.
"""

import re
from fractions import Fraction
from pathlib import Path

from midiutil import MIDIFile

_BASE_SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_MAJOR_KEYS = {
    "C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F#": 6, "F": -1,
    "Bb": -2, "Eb": -3, "Ab": -4, "Db": -5, "Gb": -6,
}
_MINOR_TO_MAJOR = {"A": "C", "E": "G", "B": "D", "F#": "A", "C#": "E", "G#": "B",
                   "D": "F", "G": "Bb", "C": "Eb", "F": "Ab", "Bb": "Db"}


def _key_accidentals(key: str) -> dict[str, int]:
    """Alterações da armadura (maior/menor natural) por letra."""
    token = (key or "C").strip().replace(" ", "")
    minor = token.endswith(("m", "min"))
    root = token[:-3] if token.endswith("min") else token[:-1] if minor else token
    root = root[:1].upper() + root[1:]
    if minor:
        root = _MINOR_TO_MAJOR.get(root, "C")
    fifths = _MAJOR_KEYS.get(root, 0)
    acc: dict[str, int] = {}
    if fifths > 0:
        for letter in ["F", "C", "G", "D", "A", "E", "B"][:fifths]:
            acc[letter] = 1
    elif fifths < 0:
        for letter in ["B", "E", "A", "D", "G", "C", "F"][: -fifths]:
            acc[letter] = -1
    return acc


def _parse_duration(raw: str, unit: Fraction) -> Fraction:
    """Duração ABC ('2', '/2', '3/2', '/', '2.') em fração de semibreve (whole)."""
    dotted = raw.endswith(".")
    core = raw[:-1] if dotted else raw
    if core in ("", "/"):
        value = Fraction(1, 2) if core == "/" else Fraction(1)
    elif "/" in core:
        num, _, den = core.partition("/")
        value = Fraction(int(num), int(den)) if num and den else Fraction(1, int(den)) if den else Fraction(int(num or 1))
    else:
        value = Fraction(int(core))
    quarters = value * unit * 4
    if dotted:
        quarters *= Fraction(3, 2)
    return quarters


_NOTE_RE = re.compile(r"(\^\^|__|[_^=])?([A-Ga-g])([',]*)(\d*(?:/\d*)?\.?)")


def _tokenize_voice(body: str, unit: Fraction, key_acc: dict[str, int],
                    errors: list[str], voice_id: str,
                    meter_beats: float = 4.0, warnings: list[str] | None = None) -> tuple[list[dict], int]:
    events: list[dict] = []
    beat = Fraction(0)  # posição GLOBAL em batidas (não zera no compasso!)
    bar_beat = Fraction(0)
    bars = 1
    i = 0
    text = re.sub(r'"[^"]*"', "", body)  # símbolos de acorde entre aspas: fora do subset
    while i < len(text):
        ch = text[i]
        if ch in " \t\r\n":
            i += 1
            continue
        if ch == "|":
            bars += 1
            if warnings is not None and bar_beat and abs(float(bar_beat) - meter_beats) > 0.01:
                warnings.append(
                    f"voz {voice_id}: compasso com {float(bar_beat):g} batidas (esperado {meter_beats:g})")
            bar_beat = Fraction(0)
            i += 1
            while i < len(text) and text[i] in "]:":
                i += 1
            continue
        if ch == ":":
            i += 1
            continue
        if ch == "(" and i + 1 < len(text) and text[i + 1].isdigit():
            i += 2  # tuplet (n: ignora a marca; durações ficam do valor escrito
            continue
        if ch in "-~":
            i += 1
            continue
        if ch == "!":
            end = text.find("!", i + 1)
            i = (end + 1) if end != -1 else len(text)
            continue
        if ch in "zxZX":
            m = re.match(r"\d*(?:/\d*)?\.?", text[i + 1:])
            raw_dur = m.group(0) if m else ""
            dur = _parse_duration(raw_dur, unit)
            events.append({"midi": None, "start": float(beat), "dur": float(dur), "voice": voice_id})
            beat += dur
            bar_beat += dur
            i += 1 + len(raw_dur)
            continue
        if ch == "[":
            end = text.find("]", i)
            if end == -1:
                errors.append(f"voz {voice_id}: acorde '[' sem ']'")
                break
            inside = text[i + 1:end]
            m = re.match(r"\d*(?:/\d*)?\.?", text[end + 1:])
            raw_dur = m.group(0) if m else ""
            dur = _parse_duration(raw_dur, unit)
            for nm in _NOTE_RE.finditer(inside):
                midi = _note_midi(nm, key_acc)
                events.append({"midi": midi, "start": float(beat), "dur": float(dur), "voice": voice_id})
            beat += dur
            bar_beat += dur
            i = end + 1 + len(raw_dur)
            continue
        m = _NOTE_RE.match(text, i)
        if m:
            dur = _parse_duration(m.group(4), unit)
            events.append({"midi": _note_midi(m, key_acc), "start": float(beat),
                           "dur": float(dur), "voice": voice_id})
            beat += dur
            bar_beat += dur
            i = m.end()
            continue
        errors.append(f"voz {voice_id}: caractere fora do subset na posição {i}: {ch!r}")
        i += 1
    return events, bars


def _note_midi(m: re.Match, key_acc: dict[str, int]) -> int:
    acc_raw, letter, oct_marks = m.group(1) or "", m.group(2), m.group(3) or ""
    if acc_raw == "^^":
        acc = 2
    elif acc_raw == "__":
        acc = -2
    elif acc_raw == "^":
        acc = 1
    elif acc_raw == "_":
        acc = -1
    elif acc_raw == "=":
        acc = 0
    else:
        acc = key_acc.get(letter.upper(), 0)
    octave = 5 if letter.islower() else 4
    octave += oct_marks.count("'") - oct_marks.count(",")
    return 12 * (octave + 1) + _BASE_SEMITONES[letter.upper()] + acc


def parse_abc(text: str) -> dict:
    """Valida e converte ABC (subset) -> eventos por voz. Nunca lança em ABC inválido."""
    errors: list[str] = []
    warnings: list[str] = []
    title, meter, key = "", (4, 4), ""
    unit = Fraction(1, 4)
    voices_raw: dict[str, str] = {"1": ""}
    current = "1"
    body_started = False
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("%") or line.startswith("w:"):
            continue
        header = re.match(r"^([XTMLKV]):\s*(.*)$", line)
        if header and not body_started:
            tag, value = header.group(1), header.group(2).strip()
            if tag == "T":
                title = value
            elif tag == "M":
                mm = re.match(r"(\d+)\s*/\s*(\d+)", value)
                if mm:
                    meter = (int(mm.group(1)), int(mm.group(2)))
            elif tag == "K":
                key = value.split()[0] if value else ""
            elif tag == "L":
                unit = _parse_fraction(value) or unit
            elif tag == "V":
                current = value.split()[0] if value else "1"
                voices_raw.setdefault(current, "")
            continue
        header_v = re.match(r"^V:(\S+)\s*(.*)$", line)
        if header_v:
            body_started = True
            current = header_v.group(1)
            voices_raw.setdefault(current, "")
            voices_raw[current] += " " + header_v.group(2)
            continue
        body_started = True
        voices_raw[current] += " " + line
    if not key:
        errors.append("ABC sem armadura (linha K:) — impossível converter com segurança")
    key_acc = _key_accidentals(key or "C")
    events_by_voice: dict[str, list[dict]] = {}
    bars_by_voice: dict[str, int] = {}
    all_midi: list[int] = []
    for voice_id, body in voices_raw.items():
        meter_beats = meter[0] * 4.0 / meter[1] if meter[1] else 4.0
        events, bars = _tokenize_voice(body, unit, key_acc, errors, voice_id,
                                       meter_beats=meter_beats, warnings=warnings)
        events_by_voice[voice_id] = events
        bars_by_voice[voice_id] = bars
        all_midi.extend(e["midi"] for e in events if e["midi"] is not None)
    if not all_midi:
        errors.append("nenhuma nota encontrada no ABC")
    if any(p < 24 or p > 108 for p in all_midi):
        errors.append(f"nota fora da tessitura segura 24..108: min={min(all_midi)} max={max(all_midi)}")
    bar_values = set(bars_by_voice.values())
    if len(bar_values) > 1:
        warnings.append(f"compassos divergentes por voz: {bars_by_voice}")
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "title": title,
        "meter": meter,
        "key": key,
        "voices": sorted(events_by_voice),
        "bars_by_voice": bars_by_voice,
        "total_notes": len(all_midi),
        "pitch_min": min(all_midi) if all_midi else None,
        "pitch_max": max(all_midi) if all_midi else None,
        "events_by_voice": events_by_voice,
    }


def _parse_fraction(value: str) -> Fraction | None:
    m = re.match(r"(\d+)\s*/\s*(\d+)", value or "")
    if m and int(m.group(2)) != 0:
        return Fraction(int(m.group(1)), int(m.group(2)))
    if re.fullmatch(r"\d+", value or ""):
        return Fraction(1, int(value))
    return None


def events_to_midi(events_by_voice: dict[str, list[dict]], bpm: float, out_mid: str | Path) -> Path:
    voice_ids = sorted(events_by_voice)
    midi = MIDIFile(max(1, len(voice_ids)))
    midi.addTempo(0, 0, float(bpm))
    for track, voice_id in enumerate(voice_ids):
        midi.addTrackName(track, track, f"V{voice_id}")
        for ev in events_by_voice[voice_id]:
            if ev["midi"] is None:
                continue
            midi.addNote(track, track % 16, int(ev["midi"]), float(ev["start"]),
                         max(0.05, float(ev["dur"])), 85)
    out = Path(out_mid)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "wb") as fh:
        midi.writeFile(fh)
    return out


def score_abc(text: str) -> dict:
    parsed = parse_abc(text)
    return {k: parsed[k] for k in
            ("valid", "errors", "warnings", "title", "meter", "key", "voices",
             "bars_by_voice", "total_notes", "pitch_min", "pitch_max")}


_FALLBACK_ABC = """X:1
T:Composed Fallback
M:4/4
L:1/4
K:Am
V:1
A2 C2 | E2 A2 | G2 E2 | A4 |
V:2
A,2 E2 | A2 E2 | C2 G2 | A4 |
"""


def fallback_abc(title: str = "Composed Fallback") -> str:
    return _FALLBACK_ABC.replace("Composed Fallback", title)


def render_abc_wav(abc_text: str, out_wav: str | Path, *, engine: str = "fluidsynth",
                   bpm: float | None = None, soundfont: str | None = None,
                   voice_to_naipe: dict[str, str] | None = None) -> dict:
    """ABC -> eventos validados -> MIDI -> WAV (FluidSynth) ou mix orquestral (sfizz+SSO)."""
    parsed = parse_abc(abc_text)
    if not parsed["valid"]:
        raise ValueError(f"ABC inválido: {parsed['errors'][:3]}")
    out = Path(out_wav)
    out.parent.mkdir(parents=True, exist_ok=True)
    use_bpm = float(bpm or 90.0)
    max_beat = 0.0
    for events in parsed["events_by_voice"].values():
        for ev in events:
            max_beat = max(max_beat, float(ev["start"]) + float(ev["dur"]))
    duration_s = max_beat * 60.0 / use_bpm if use_bpm else 0.0
    eng = (engine or "fluidsynth").strip().lower()
    if eng == "fluidsynth":
        from fluidsynth_bridge import render_midi_wav

        midi_path = out.with_suffix(".mid")
        events_to_midi(parsed["events_by_voice"], use_bpm, midi_path)
        info = render_midi_wav(midi_path, out, duration_s, soundfont=soundfont)
        return {"path": str(out), "engine": "fluidsynth", "bpm": use_bpm,
                "duration_s": duration_s, "validation": score_abc(abc_text), "render": info}
    if eng == "orchestra":
        from orchestra import render_events_by_naipe

        result = render_events_by_naipe(
            parsed["events_by_voice"], use_bpm, duration_s, out.parent,
            voice_to_naipe=voice_to_naipe)
        import shutil

        shutil.copy2(result["raw_wav"], out)
        return {"path": str(out), "engine": "orchestra", "bpm": use_bpm,
                "duration_s": duration_s, "validation": score_abc(abc_text),
                "render": result.get("info")}
    raise ValueError(f"engine ABC desconhecido: {engine!r} (use fluidsynth|orchestra)")


def ollama_abc(prompt: str, bars: int = 8, model: str = "") -> dict:
    """Ollama escreve ABC (subset validado) com 1 reparo; fallback determinístico se falhar."""
    import ollama as _ollama_mod

    from ollama_bridge import _extract_json, get_available_models, resolve_ollama_model

    available = get_available_models()
    if not available:
        return {"abc": fallback_abc(), "bpm": 90.0, "source": "fallback", "model": None,
                "validation": score_abc(fallback_abc())}
    chosen = resolve_ollama_model(available, explicit=model)
    system = (
        "Voce escreve partituras em ABC notation (subset estrito validado por programa): "
        "cabecalhos X:, T:, M:4/4, L:1/4, K:<tom>, ate 3 vozes com V:1/V:2/V:3, "
        "notas SOMENTE letras A-G/a-g com duracoes simples (1,2,4,/2), pausas z, compassos |. "
        "PROIBIDO escrever simbolos de acorde (ex.: 'Am2' e invalido — escreva as notas uma a uma "
        "ou em acorde [CEG]2). Copie o formato deste exemplo valido:\n"
        f"{fallback_abc()}\n"
        "Responda SOMENTE JSON {\"abc\": \"...\", \"bpm\": <60-140>}."
    )
    user = f"Pedido musical: {prompt}\nCompassos por voz: aprox. {bars}. Melodia cantavel e baixo simples."
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    client = _ollama_mod.Client()
    last_report = None
    for _attempt in range(2):
        try:
            res = client.chat(model=chosen, messages=messages, format="json",
                              options={"temperature": 0.6})
            parsed = _extract_json(res.get("message", {}).get("content", ""))
            abc = str(parsed.get("abc") or "")
            report = score_abc(abc)
            last_report = report
            if report["valid"]:
                try:
                    bpm = float(parsed.get("bpm", 90))
                except (TypeError, ValueError):
                    bpm = 90.0
                return {"abc": abc, "bpm": max(55.0, min(175.0, bpm)),
                        "source": "ollama", "model": chosen, "validation": report}
            messages.append({"role": "user",
                             "content": f"ABC invalido: {report['errors'][:3]}. Reenvie SOMENTE o JSON corrigido."})
        except Exception:
            break
    return {"abc": fallback_abc(), "bpm": 90.0, "source": "fallback", "model": chosen,
            "validation": last_report or score_abc(fallback_abc())}
