import asyncio
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np

# ---------------------------------------------------------------------------
# Perfis de voz neurais (pt-BR via edge-tts)
# gender: masc/fem | thickness: normal/grossa/fina | pitch_hz/rate_pct são os
# deslocamentos aplicados SOBRE a voz base da Microsoft.
# ---------------------------------------------------------------------------
VOICE_PROFILES: dict[str, dict[str, Any]] = {
    "masc_normal":   {"label": "Masculina normal",        "gender": "masculina", "thickness": "normal", "edge_voice": "pt-BR-AntonioNeural",   "pitch_hz": 0,   "rate_pct": 0,   "default_effect": "clean"},
    "masc_grossa":   {"label": "Masculina grossa/grave",  "gender": "masculina", "thickness": "grossa", "edge_voice": "pt-BR-AntonioNeural",   "pitch_hz": -22, "rate_pct": -10, "default_effect": "clean"},
    "masc_fina":     {"label": "Masculina fina/aguda",    "gender": "masculina", "thickness": "fina",   "edge_voice": "pt-BR-AntonioNeural",   "pitch_hz": 28,  "rate_pct": 12,  "default_effect": "clean"},
    "masc_jovem":    {"label": "Masculina jovem",         "gender": "masculina", "thickness": "normal", "edge_voice": "pt-BR-AntonioNeural",   "pitch_hz": 10,  "rate_pct": 8,   "default_effect": "clean"},
    "masc_idoso":    {"label": "Masculino idoso",         "gender": "masculina", "thickness": "grossa", "edge_voice": "pt-BR-AntonioNeural",   "pitch_hz": -14, "rate_pct": -18, "default_effect": "clean"},
    "fem_normal":    {"label": "Feminina normal",         "gender": "feminina",  "thickness": "normal", "edge_voice": "pt-BR-FranciscaNeural", "pitch_hz": 0,   "rate_pct": 0,   "default_effect": "clean"},
    "fem_grossa":    {"label": "Feminina grossa/grave",   "gender": "feminina",  "thickness": "grossa", "edge_voice": "pt-BR-FranciscaNeural", "pitch_hz": -18, "rate_pct": -6,  "default_effect": "clean"},
    "fem_fina":      {"label": "Feminina fina/aguda",     "gender": "feminina",  "thickness": "fina",   "edge_voice": "pt-BR-ThalitaMultilingualNeural", "pitch_hz": 22,  "rate_pct": 12,  "default_effect": "clean"},
    "fem_jovem":     {"label": "Feminina jovem",          "gender": "feminina",  "thickness": "normal", "edge_voice": "pt-BR-ThalitaMultilingualNeural", "pitch_hz": 8,   "rate_pct": 6,   "default_effect": "clean"},
    "fem_idosa":     {"label": "Feminina idosa",          "gender": "feminina",  "thickness": "grossa", "edge_voice": "pt-BR-FranciscaNeural", "pitch_hz": -10, "rate_pct": -16, "default_effect": "clean"},
    "narrador":      {"label": "Narrador épico",          "gender": "masculina", "thickness": "grossa", "edge_voice": "pt-BR-AntonioNeural",   "pitch_hz": -8,  "rate_pct": -10, "default_effect": "clean"},
    "radio_masc":    {"label": "Locutor de rádio (M)",    "gender": "masculina", "thickness": "normal", "edge_voice": "pt-BR-AntonioNeural",   "pitch_hz": 0,   "rate_pct": 4,   "default_effect": "radio"},
    "radio_fem":     {"label": "Locutora de rádio (F)",   "gender": "feminina",  "thickness": "normal", "edge_voice": "pt-BR-FranciscaNeural", "pitch_hz": 0,   "rate_pct": 4,   "default_effect": "radio"},
    "robo_masc":     {"label": "Robô masculino",          "gender": "masculina", "thickness": "normal", "edge_voice": "pt-BR-AntonioNeural",   "pitch_hz": -6,  "rate_pct": -10, "default_effect": "robot"},
    "robo_fem":      {"label": "Robô feminino",           "gender": "feminina",  "thickness": "normal", "edge_voice": "pt-BR-FranciscaNeural", "pitch_hz": 4,   "rate_pct": -8,  "default_effect": "robot"},
    "monstro":       {"label": "Monstro / fera",          "gender": "masculina", "thickness": "grossa", "edge_voice": "pt-BR-AntonioNeural",   "pitch_hz": -28, "rate_pct": -15, "default_effect": "monster"},
}

# Vozes pt realmente disponíveis no serviço Edge (verificado via list_voices):
# pt-BR: Antonio (M), Francisca (F), ThalitaMultilingual (F)
# pt-PT (reserva, mesmo gênero): Duarte (M), Raquel (F)
# NOTA: DonatoNeural/BrendaNeural NÃO existem mais no serviço — perfis que os
# usavam falhavam e caiam no gTTS (voz feminina única), travando o gênero.
_FALLBACK_VOICES_BY_GENDER: dict[str, list[str]] = {
    "masculina": ["pt-BR-AntonioNeural", "pt-PT-DuarteNeural"],
    "feminina": ["pt-BR-FranciscaNeural", "pt-BR-ThalitaMultilingualNeural", "pt-PT-RaquelNeural"],
}

_GENDER_BY_EDGE_VOICE: dict[str, str] = {
    "pt-BR-AntonioNeural": "masculina",
    "pt-PT-DuarteNeural": "masculina",
    "pt-BR-FranciscaNeural": "feminina",
    "pt-BR-ThalitaMultilingualNeural": "feminina",
    "pt-PT-RaquelNeural": "feminina",
}

VOICE_EFFECTS: dict[str, dict[str, Any]] = {
    "clean":   {"label": "Limpa (sem efeito)",        "filter": ""},
    "radio":   {"label": "Rádio / toca-fitas Lo-Fi",  "filter": "highpass=f=350,lowpass=f=3400"},
    "cave":    {"label": "Caverna / eco longo",       "filter": "aecho=0.8:0.85:120|200:0.35|0.25,lowpass=f=3200"},
    "robot":   {"label": "Robô futurista",            "filter": "flanger=delay=2:depth=1:regen=0.1:width=50:speed=2,highpass=f=180,aecho=0.8:0.7:40:0.15"},
    "monster": {"label": "Monstro grave",             "filter": "asetrate=33075,aresample=44100,atempo=1.333,aecho=0.8:0.8:90:0.25,lowpass=f=2200"},
    "fina":    {"label": "Fina / esquilo",            "filter": "asetrate=55125,aresample=44100,atempo=0.8"},
    # Épico 6.3: rádio com cama de estática (processamento dedicado) e entidade (pitch+modulação+eco)
    "radio_static": {"label": "Rádio com estática",   "filter": ""},
    "entity_mod":   {"label": "Entidade espectral",   "filter": "asetrate=33075,aresample=44100,atempo=1.333,flanger=delay=2:depth=1:regen=0.3:width=50:speed=0.7,aecho=0.8:0.85:80:0.3,lowpass=f=2600"},
    # Lobisomem: pitch p/ baixo + ressonâncias nasais (900Hz/2500Hz) + corte de graves —
    # soturno e anasalado SEM eco de caverna (secura preservada).
    "werewolf":     {"label": "Lobisomem (grosso anasalado)", "filter": "asetrate=33075,aresample=44100,atempo=1.333,highpass=f=140,equalizer=f=900:width_type=o:width=1.3:g=9,equalizer=f=2500:width_type=o:width=1:g=4,lowpass=f=3600"},
    # Homem adulto grave e anasalado, voz baixa e seca (sem pitch drop de monstro)
    "deep_nasal":   {"label": "Masculina grave anasalada (humana)", "filter": "highpass=f=90,equalizer=f=850:width_type=o:width=1.2:g=6,equalizer=f=2500:width_type=o:width=1:g=3,lowpass=f=5200"},
}

# Motores neurais locais (Épico 6.3): modelos em models/tts/ (gitignored).
TTS_MODELS_DIR = Path(__file__).resolve().parent / "models" / "tts"
_PIPER_DEFAULT_BY_LANG = {"pt": "pt_BR-cadu-medium", "en": "en_US-joe-medium", "fr": "fr_FR-siwis-medium"}
_KOKORO_DEFAULT_BY_LANG = {"pt": "pf_dora", "en": "af_heart", "fr": "ff_siwis"}
_KOKORO_LANG_CODE = {"pt": "pt-br", "en": "en-us", "fr": "fr-fr"}
_PIPER_VOICE_CACHE: dict[str, Any] = {}
_KOKORO_CACHE: dict[str, Any] = {}


def list_voice_profiles() -> list[dict[str, Any]]:
    return [{"id": pid, **data} for pid, data in VOICE_PROFILES.items()]


def list_voice_effects() -> list[dict[str, Any]]:
    return [{"id": eid, "label": data["label"]} for eid, data in VOICE_EFFECTS.items()]


def parse_hz_offset(value: Any) -> int:
    if isinstance(value, (int, float)):
        return int(value)
    m = re.search(r"-?\d+", str(value or "0"))
    return int(m.group(0)) if m else 0


def parse_rate_offset(value: Any) -> int:
    if isinstance(value, (int, float)):
        return int(value)
    m = re.search(r"-?\d+", str(value or "0"))
    return int(m.group(0)) if m else 0


def format_hz(value: int) -> str:
    return f"{'+' if value >= 0 else ''}{int(value)}Hz"


def format_rate(value: int) -> str:
    return f"{'+' if value >= 0 else ''}{int(value)}%"


def resolve_voice_profile(
    voice: str = "masc_normal",
    pitch_offset: str = "+0Hz",
    rate_offset: str = "+0%",
    effect: str | None = None,
) -> dict[str, Any]:
    """Aceita um profile id (ex: 'fem_grossa'), um nome cru '...Neural' ou vazio."""
    key = (voice or "").strip()
    if key in VOICE_PROFILES:
        base = dict(VOICE_PROFILES[key])
        profile_id = key
    elif "Neural" in key:
        profile_id = key
        base = {"label": key, "gender": "", "thickness": "normal", "edge_voice": key,
                "pitch_hz": 0, "rate_pct": 0, "default_effect": "clean"}
    else:
        profile_id = "masc_normal"
        base = dict(VOICE_PROFILES[profile_id])

    pitch_hz = int(np_clip(base.get("pitch_hz", 0) + parse_hz_offset(pitch_offset), -60, 60))
    rate_pct = int(np_clip(base.get("rate_pct", 0) + parse_rate_offset(rate_offset), -50, 50))
    chosen_effect = (effect or "").strip().lower() or base.get("default_effect", "clean")
    if chosen_effect not in VOICE_EFFECTS:
        chosen_effect = base.get("default_effect", "clean")

    return {
        "profile_id": profile_id,
        "label": base.get("label", profile_id),
        "gender": base.get("gender", ""),
        "thickness": base.get("thickness", "normal"),
        "edge_voice": base["edge_voice"],
        "pitch_hz": pitch_hz,
        "rate_pct": rate_pct,
        "pitch": format_hz(pitch_hz),
        "rate": format_rate(rate_pct),
        "effect": chosen_effect,
    }


def np_clip(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(value)))


def _apply_radio_static(wav_path: Path) -> bool:
    """Voz bandpass + cama de estática (anoisesrc) mixada na duração da fala."""
    ffmpeg_exe = shutil.which("ffmpeg")
    if not ffmpeg_exe or not wav_path.exists():
        return False
    filtered_tmp = wav_path.with_suffix(".static.wav")
    cmd = [
        ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(wav_path), "-f", "lavfi", "-i", "anoisesrc=color=white:sample_rate=44100",
        "-filter_complex",
        "[0:a]highpass=f=350,lowpass=f=3400[voice];"
        "[1:a]highpass=f=1200,lowpass=f=6000,volume=0.05[noise];"
        "[voice][noise]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[out]",
        "-map", "[out]", "-ar", "44100", "-ac", "1", str(filtered_tmp),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=60)
        if res.returncode == 0 and filtered_tmp.exists() and filtered_tmp.stat().st_size > 100:
            wav_path.unlink()
            filtered_tmp.rename(wav_path)
            return True
        print(f"[RADIO_STATIC] erro: {res.stderr.decode(errors='replace')[-300:]}")
    except Exception as e:
        print(f"[RADIO_STATIC] exceção: {e}")
    if filtered_tmp.exists():
        filtered_tmp.unlink(missing_ok=True)
    return False


def _apply_voice_effect(wav_path: Path, effect: str) -> bool:
    if not effect or effect == "clean":
        return True
    if effect == "radio_static":
        return _apply_radio_static(wav_path)
    chain = VOICE_EFFECTS.get(effect, {}).get("filter", "")
    if not chain:
        return True
    ffmpeg_exe = shutil.which("ffmpeg")
    if not ffmpeg_exe or not wav_path.exists():
        return False
    filtered_tmp = wav_path.with_suffix(".filtered.wav")
    cmd = [
        ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(wav_path),
        "-af", chain,
        "-ar", "44100", "-ac", "1",
        str(filtered_tmp),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=30)
        if res.returncode == 0 and filtered_tmp.exists() and filtered_tmp.stat().st_size > 100:
            wav_path.unlink()
            filtered_tmp.rename(wav_path)
            return True
        print(f"[VOICE EFFECT {effect}] erro: {res.stderr.decode(errors='replace')[-300:]}")
    except Exception as e:
        print(f"[VOICE EFFECT {effect}] exceção: {e}")
    if filtered_tmp.exists():
        filtered_tmp.unlink(missing_ok=True)
    return False


def _run_edge_voice(voice_name: str, text: str, pitch: str, rate: str, temp_mp3: Path) -> None:
    async def _run_edge():
        import edge_tts
        communicate = edge_tts.Communicate(text, voice_name, pitch=pitch, rate=rate)
        await communicate.save(str(temp_mp3))

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop and loop.is_running():
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor() as pool:
            future = pool.submit(asyncio.run, _run_edge())
            future.result(timeout=30)
    else:
        asyncio.run(_run_edge())


def _try_pyttsx3(text: str, out_path: Path, resolved: dict[str, Any]) -> str | None:
    """
    Fallback offline via vozes do sistema (SAPI/pyttsx3), escolhendo explicitamente
    uma voz do GÊNERO pedido. Retorna o nome da voz usada ou None.
    Nunca usa voz de gênero divergente/desconhecido.
    """
    gender = (resolved.get("gender") or "").lower()
    if gender not in ("masculina", "feminina"):
        return None
    want = "male" if gender == "masculina" else "female"
    try:
        import pyttsx3
        engine = pyttsx3.init()
        try:
            voices = engine.getProperty("voices") or []
            chosen = None
            # Prefere voz do gênero + idioma português; depois só gênero
            for require_pt in (True, False):
                for v in voices:
                    v_gender = str(getattr(v, "gender", "")).lower()
                    haystack = f"{getattr(v, 'id', '')} {getattr(v, 'name', '')} {getattr(v, 'languages', '')}".lower()
                    is_pt = ("portug" in haystack) or ("pt" in haystack)
                    if want in v_gender and (is_pt or not require_pt):
                        chosen = v
                        break
                if chosen is not None:
                    break
            if chosen is None:
                print(f"[PYTTSX3] nenhuma voz {gender} encontrada entre {len(voices)} vozes do sistema")
                return None
            engine.setProperty("voice", chosen.id)
            rate_wpm = int(175 * (1.0 + float(resolved.get("rate_pct", 0)) / 100.0))
            engine.setProperty("rate", max(80, min(320, rate_wpm)))
            engine.save_to_file(text, str(out_path))
            engine.runAndWait()
            engine.stop()
            if out_path.exists() and out_path.stat().st_size > 100:
                return str(getattr(chosen, "name", chosen.id))
            return None
        finally:
            try:
                engine.stop()
            except Exception:
                pass
    except Exception as e:
        print(f"[PYTTSX3 EXCEPTION] {e}")
        return None


def _lang_prefix(edge_voice: str) -> str:
    return (edge_voice or "pt").split("-")[0].lower()[:2]


def _piper_model_path(voice_model: str, edge_voice: str) -> Path:
    name = (voice_model or "").strip()
    if name and Path(name).exists():
        return Path(name)
    stem = name or _PIPER_DEFAULT_BY_LANG.get(_lang_prefix(edge_voice), "pt_BR-cadu-medium")
    stem = stem[:-5] if stem.endswith(".onnx") else stem
    return TTS_MODELS_DIR / f"{stem}.onnx"


def _normalize_peak_wav(path: Path, target_dbfs: float = -1.0) -> None:
    """Normaliza o pico do WAV direto (Piper/Kokoro) p/ <= target (export ainda loudnorm)."""
    try:
        from scipy.io import wavfile

        sr, data = wavfile.read(str(path))
        samples = data.astype(float)
        peak = float(abs(samples).max()) if samples.size else 0.0
        if peak <= 0:
            return
        ceiling = 10 ** (target_dbfs / 20.0)
        full = 32767.0 if data.dtype == np.int16 else 1.0
        gain = (ceiling * full) / peak
        if gain < 1.0:
            scaled = np.clip(samples * gain, -full, full)
            wavfile.write(str(path), sr, scaled.astype(data.dtype))
    except Exception as e:
        print(f"[TTS NORMALIZE] {e}")


def _convert_wav_44100(path: Path) -> None:
    """Reamostra o WAV direto p/ 44,1 kHz mono (cadeia do MECHA) via FFmpeg."""
    ffmpeg_exe = shutil.which("ffmpeg")
    if not ffmpeg_exe or not path.exists():
        return
    tmp = path.with_suffix(".44100.wav")
    cmd = [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(path),
           "-ar", "44100", "-ac", "1", str(tmp)]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=60)
        if res.returncode == 0 and tmp.exists() and tmp.stat().st_size > 100:
            path.unlink()
            tmp.rename(path)
        elif tmp.exists():
            tmp.unlink(missing_ok=True)
    except Exception:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def _try_piper_speech(text: str, out_path: Path, resolved: dict[str, Any],
                      voice_model: str = "") -> tuple[str | None, str | None]:
    """Síntese Piper offline; retorna (voz, None) ou (None, aviso)."""
    model_path = _piper_model_path(voice_model, resolved.get("edge_voice", ""))
    if not model_path.exists():
        return None, f"modelo Piper ausente: {model_path} (rode fetch_piper_voices.py {model_path.stem})"
    try:
        from piper_tts import PiperVoice, SynthesisConfig

        cache_key = str(model_path)
        voice = _PIPER_VOICE_CACHE.get(cache_key)
        if voice is None:
            voice = PiperVoice.load(str(model_path))
            _PIPER_VOICE_CACHE[cache_key] = voice
        rate_pct = int(resolved.get("rate_pct", 0) or 0)
        cfg = SynthesisConfig(length_scale=max(0.5, min(2.0, 1.0 / max(0.5, 1.0 + rate_pct / 100.0))))
        with wave.open(str(out_path), "wb") as wf:
            voice.synthesize_wav(text, wf, cfg)
        if out_path.exists() and out_path.stat().st_size > 100:
            return model_path.stem, None
        return None, "Piper não produziu áudio"
    except Exception as e:
        return None, f"falha Piper: {str(e)[:300]}"


def _try_kokoro_speech(text: str, out_path: Path, resolved: dict[str, Any],
                       voice_model: str = "") -> tuple[str | None, str | None]:
    """Síntese Kokoro-82M (fonemas via espeak/misaki; pt-BR verificado no spike)."""
    model_path = TTS_MODELS_DIR / "kokoro-v1.0.onnx"
    voices_path = TTS_MODELS_DIR / "voices-v1.0.bin"
    if not model_path.exists() or not voices_path.exists():
        return None, "modelos Kokoro ausentes em models/tts (rode fetch_kokoro_assets.py)"
    try:
        from kokoro_onnx import Kokoro

        lang = _lang_prefix(resolved.get("edge_voice", ""))
        voice_name = (voice_model or "").strip() or _KOKORO_DEFAULT_BY_LANG.get(lang, "pf_dora")
        kokoro = _KOKORO_CACHE.get("engine")
        if kokoro is None:
            kokoro = Kokoro(str(model_path), str(voices_path))
            _KOKORO_CACHE["engine"] = kokoro
        speed = max(0.5, min(1.5, 1.0 + int(resolved.get("rate_pct", 0) or 0) / 100.0))
        samples = sr = None
        try:
            from misaki.espeak import EspeakG2P

            g2p = _KOKORO_CACHE.get(f"g2p:{lang}")
            if g2p is None:
                g2p = EspeakG2P(language=_KOKORO_LANG_CODE.get(lang, "pt-br"))
                _KOKORO_CACHE[f"g2p:{lang}"] = g2p
            phonemes, _ = g2p(text)
            try:
                samples, sr = kokoro.create(phonemes, voice_name, is_phonemes=True, speed=speed)
            except TypeError:
                samples, sr = kokoro.create(phonemes, voice_name, is_phonemes=True)
        except Exception:
            samples, sr = kokoro.create(text, voice_name, speed=speed,
                                        lang=_KOKORO_LANG_CODE.get(lang, "pt-br"))
        from scipy.io import wavfile

        wavfile.write(str(out_path), int(sr), (np.clip(samples, -1, 1) * 32767).astype(np.int16))
        if out_path.exists() and out_path.stat().st_size > 100:
            return voice_name, None
        return None, "Kokoro não produziu áudio"
    except Exception as e:
        return None, f"falha Kokoro: {str(e)[:300]}"


def _apply_pitch_shift(wav_path: Path, pitch_hz: int, gender: str = "") -> bool:
    """Desloca o pitch de WAV já sintetizado (Piper/Kokoro ignoram pitch_offset;
    Edge já aplica no serviço). Preserva a duração via atempo inverso."""
    if not pitch_hz or not wav_path.exists():
        return True
    base = 120.0 if gender == "masculina" else 195.0 if gender == "feminina" else 160.0
    ratio = max(0.7, min(1.45, (base + float(pitch_hz)) / base))
    if abs(ratio - 1.0) < 0.01:
        return True
    ffmpeg_exe = shutil.which("ffmpeg")
    if not ffmpeg_exe:
        return False
    tmp = wav_path.with_suffix(".pitch.wav")
    chain = f"asetrate={int(44100 * ratio)},aresample=44100,atempo={1.0 / ratio:.4f}"
    cmd = [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(wav_path),
           "-af", chain, "-ar", "44100", "-ac", "1", str(tmp)]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=60)
        if res.returncode == 0 and tmp.exists() and tmp.stat().st_size > 100:
            wav_path.unlink()
            tmp.rename(wav_path)
            return True
        print(f"[PITCH SHIFT] erro: {(res.stderr or b'').decode(errors='replace')[-300:]}")
    except Exception as e:
        print(f"[PITCH SHIFT] exceção: {e}")
    if tmp.exists():
        tmp.unlink(missing_ok=True)
    return False


_INLINE_TAG_RE = re.compile(r"<([a-zA-Z][a-zA-Z \-]{1,30})>")


def normalize_tags_for_engine(text: str, engine: str) -> str:
    """Tags vocais inline por backend (Épico 7.5): Gemini/Chatterbox leem `<gasp>`;
    motores locais/Cloud as removeriam como texto — viram silêncio/pausa ou somem."""
    eng = (engine or "edge").strip().lower()
    if eng in ("gemini", "bridge"):
        return text

    def _repl(match: re.Match) -> str:
        tag = match.group(1).strip().lower()
        return "... " if "pause" in tag else ""

    return _INLINE_TAG_RE.sub(_repl, text)


def generate_neural_speech(
    text: str,
    output_wav: str,
    voice: str = "masc_normal",
    pitch_offset: str = "+0Hz",
    rate_offset: str = "+0%",
    radio_filter: bool = False,
    effect: str | None = None,
    engine: str = "edge",
    voice_model: str = "",
    pin_voice: bool = False,
    style: str = "",
) -> dict[str, Any]:
    """
    Gera fala neural resolvendo perfil de voz + efeito. `engine` (Épico 6.3):
    "edge" (default histórico), "piper" ou "kokoro" (offline; falha cai p/ Edge
    com fallback_warning explícito). `voice_model` = nome da voz do motor local.
    - voice: profile id ('fem_grossa', 'monstro'...) ou nome cru 'pt-BR-...Neural'
    - effect: ''/None = padrão do perfil; 'radio' etc. força um efeito
    - radio_filter=True (legado): força efeito 'radio' se nenhum efeito explícito

    Robustez de gênero: se a voz primária falhar no serviço, tenta outras vozes
    DO MESMO GÊNERO (incl. pt-PT), depois pyttsx3 offline com voz do mesmo
    gênero, e só por último gTTS — sempre sinalizando o motor REAL usado em
    `engine`/`actual_voice`/`fallback_warning` (nunca troca de gênero em silêncio).
    """
    resolved = resolve_voice_profile(voice, pitch_offset, rate_offset, effect)
    if (radio_filter and not effect) or (radio_filter and effect == ""):
        if resolved["effect"] == "clean":
            resolved["effect"] = "radio"

    out_path = Path(output_wav).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    temp_mp3 = out_path.with_suffix(".tmp.mp3")

    gender = resolved.get("gender") or _GENDER_BY_EDGE_VOICE.get(resolved.get("edge_voice", ""), "")
    if pin_voice:
        # Consistência de timbre por personagem: só a voz primária (3 tentativas);
        # nunca substitui por outra voz/engines de fallback.
        attempts: list[str] = [resolved["edge_voice"]] * 3
    else:
        attempts = []
        for cand in [resolved["edge_voice"]] + _FALLBACK_VOICES_BY_GENDER.get(gender, []):
            if cand and cand not in attempts:
                attempts.append(cand)

    engine_used: str | None = None
    actual_voice: str | None = None
    fallback_warning: str | None = None
    produced_direct_wav = False

    import time as _time

    engine_norm = (engine or "edge").strip().lower()
    _engine_aliases = {"google_gemini_tts": "gemini", "google_cloud_tts": "google-cloud"}
    engine_norm = _engine_aliases.get(engine_norm, engine_norm)
    if engine_norm not in ("edge", "piper", "kokoro", "gemini", "google-cloud", "bridge"):
        fallback_warning = f"tts_engine '{engine}' inválido; usando edge."
        engine_norm = "edge"
    text = normalize_tags_for_engine(text, engine_norm)
    if engine_norm == "piper":
        voz_real, aviso = _try_piper_speech(text, out_path, resolved, voice_model)
        if voz_real:
            engine_used, actual_voice, produced_direct_wav = "piper", voz_real, True
            _normalize_peak_wav(out_path)
            _convert_wav_44100(out_path)
            _apply_pitch_shift(out_path, int(resolved.get("pitch_hz", 0) or 0), gender)
        else:
            fallback_warning = f"Piper indisponível ({aviso}); tentando Edge."
    elif engine_norm == "kokoro":
        voz_real, aviso = _try_kokoro_speech(text, out_path, resolved, voice_model)
        if voz_real:
            engine_used, actual_voice, produced_direct_wav = "kokoro", voz_real, True
            _normalize_peak_wav(out_path)
            _convert_wav_44100(out_path)
            _apply_pitch_shift(out_path, int(resolved.get("pitch_hz", 0) or 0), gender)
        else:
            fallback_warning = f"Kokoro indisponível ({aviso}); tentando Edge."

    elif engine_norm in ("gemini", "google-cloud"):
        # Épico 7.5B: provedores Google (REST, quota/cache em google_tts.py).
        try:
            from google_tts import synthesize_google

            provider = "gemini" if engine_norm == "gemini" else "google-cloud"
            synthesize_google(text, out_path, provider=provider,
                              voice=voice_model or "", style=style)
            engine_used, actual_voice, produced_direct_wav = provider, voice_model or provider, True
            _normalize_peak_wav(out_path)
            _convert_wav_44100(out_path)
            # Sem pitch-shift aqui: o estilo do Gemini já controla o tom; aplicar
            # o pitch do perfil por cima engrossava a voz artificialmente (ogro).
        except Exception as e:
            if pin_voice:
                # Timbre travado: nunca troca a voz em silêncio (nem p/ Edge).
                return {
                    "ok": False,
                    "path": str(out_path),
                    **resolved,
                    "engine": None,
                    "requested_engine": engine_norm,
                    "actual_voice": None,
                    "fallback_warning": f"Google indisponível e pin_voice ativo: {e}",
                }
            fallback_warning = f"Google indisponível ({str(e)[:250]}); tentando Edge."
    elif engine_norm == "bridge":
        # Épico 7.5A: voz via bridge neural (Mirli/audio.cpp); sem servidor, cai p/ Edge.
        try:
            import neural_audio_bridge as nb

            result = nb.speak(text, out_path, model_key=voice_model or "qwen3-tts")
            engine_used, actual_voice, produced_direct_wav = "bridge", result.get("sound_id"), True
            _normalize_peak_wav(out_path)
            _convert_wav_44100(out_path)
            if not style:  # com estilo definido, o tom vem do modelo — sem pitch duplicado
                _apply_pitch_shift(out_path, int(resolved.get("pitch_hz", 0) or 0), gender)
        except Exception as e:
            if pin_voice:
                return {
                    "ok": False,
                    "path": str(out_path),
                    **resolved,
                    "engine": None,
                    "requested_engine": engine_norm,
                    "actual_voice": None,
                    "fallback_warning": f"Bridge indisponível e pin_voice ativo: {e}",
                }
            fallback_warning = f"Bridge indisponível ({str(e)[:250]}); tentando Edge."

    if engine_used is None:
        for av in attempts:
            if temp_mp3.exists():
                temp_mp3.unlink(missing_ok=True)
            try:
                _run_edge_voice(av, text, resolved["pitch"], resolved["rate"], temp_mp3)
            except Exception as e:
                print(f"[EDGE-TTS] voz={av} falhou: {str(e)[:220]} — tentando próxima do mesmo gênero")
                _time.sleep(0.6)
                continue
            if temp_mp3.exists() and temp_mp3.stat().st_size > 100:
                engine_used = "edge-tts"
                actual_voice = av
                break

    if engine_used is None and pin_voice:
        fallback_warning = "pin_voice: voz primária indisponível; nenhuma voz substituta usada (consistência de timbre do personagem)."

    if engine_used is None and not pin_voice:
        # Fallback offline respeitando o gênero
        py_name = _try_pyttsx3(text, out_path, {**resolved, "gender": gender})
        if py_name:
            engine_used = "pyttsx3-offline"
            actual_voice = py_name
            produced_direct_wav = True
            fallback_warning = "Serviço neural indisponível; usada voz do sistema (pyttsx3) do mesmo gênero."

    if engine_used is None and not pin_voice:
        # Último recurso: gTTS (voz feminina padrão — por isso o aviso explícito)
        try:
            from gtts import gTTS
            tts = gTTS(text=text, lang="pt", slow=False)
            tts.save(str(temp_mp3))
            if temp_mp3.exists() and temp_mp3.stat().st_size > 100:
                engine_used = "gtts-fallback"
                actual_voice = "gTTS (padrão)"
                fallback_warning = (
                    "Voz neural e vozes do sistema indisponíveis; usado gTTS (voz feminina padrão) — "
                    "o gênero do perfil pode NÃO ter sido respeitado."
                )
        except Exception as ex:
            print(f"[GTTS EXCEPTION] {ex}")

    ffmpeg_exe = shutil.which("ffmpeg")
    if not produced_direct_wav and temp_mp3.exists() and temp_mp3.stat().st_size > 100 and ffmpeg_exe:
        cmd = [
            ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(temp_mp3),
            "-ar", "44100", "-ac", "1",
            str(out_path),
        ]
        subprocess.run(cmd, capture_output=True, timeout=30)
        temp_mp3.unlink(missing_ok=True)
    elif not produced_direct_wav and temp_mp3.exists() and temp_mp3.stat().st_size > 100:
        temp_mp3.rename(out_path)

    ok = out_path.exists() and out_path.stat().st_size > 100
    if ok:
        _apply_voice_effect(out_path, resolved["effect"])

    print(
        f"[TTS] perfil={resolved['profile_id']} pedida={resolved['edge_voice']} "
        f"motor={engine_used} voz_real={actual_voice} "
        f"pitch={resolved['pitch']} rate={resolved['rate']} efeito={resolved['effect']} "
        f"ok={ok} tamanho={out_path.stat().st_size if out_path.exists() else 0}"
    )
    return {
        "ok": ok,
        "path": str(out_path),
        **resolved,
        "engine": engine_used,
        "requested_engine": engine_norm,
        "actual_voice": actual_voice,
        "fallback_warning": fallback_warning,
    }
