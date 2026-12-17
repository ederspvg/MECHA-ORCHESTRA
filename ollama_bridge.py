import hashlib
import json
import os
import random
import re
from typing import Any

import ollama

# Alinhado aos modelos realmente instalados (UPD-003/6.2.1); override via env.
DEFAULT_MODEL = "qwen2.5:7b"
_PREFERRED_MODELS = ["qwen2.5:7b", "qwen2.5-coder:7b", "llama3.2:3b", "qwen2.5-coder:14b"]


def resolve_ollama_model(available: list[str] | None = None, explicit: str = "") -> str:
    """Env MECHA_OLLAMA_MODEL > explícito disponível > preferidos instalados > 1º disponível > default."""
    env_model = os.environ.get("MECHA_OLLAMA_MODEL", "").strip()
    if env_model:
        return env_model
    avail = available if available is not None else get_available_models()
    if explicit and explicit in avail:
        return explicit
    for preferred in _PREFERRED_MODELS:
        if preferred in avail:
            return preferred
    return avail[0] if avail else DEFAULT_MODEL


def get_available_models() -> list[str]:
    try:
        client = ollama.Client()
        res = client.list()
        models = []
        for m in res.get("models", []):
            name = m.get("name") or m.get("model")
            if name:
                models.append(name)
        return models
    except Exception:
        return []


def check_ollama_health() -> dict[str, Any]:
    models = get_available_models()
    return {
        "connected": len(models) > 0,
        "models": models,
        "default_model": resolve_ollama_model(models),
    }


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    # Try direct parse
    try:
        return json.loads(text)
    except Exception:
        pass
    # Try extracting code block or brace block
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except Exception:
            pass
    return {}


def _fallback_blueprint(prompt: str, category: str, style: str, instruments: str, duration: float) -> dict[str, Any]:
    p = f"{prompt} {style} {instruments}".lower()
    rng = random.Random()

    if category == "sfx":
        sfx_type = "impact"
        if any(w in p for w in ["passo", "footstep", "walk", "run", "grama", "madeira", "concreto"]):
            sfx_type = "footsteps"
        elif any(w in p for w in ["tiro", "gun", "shot", "rifle", "pistol", "blast"]):
            sfx_type = "gunshot"
        elif any(w in p for w in ["laser", "sci-fi", "eletron", "ui", "beep", "glitch", "menu", "cyber"]):
            sfx_type = "electronic"
        elif any(w in p for w in ["explos", "bomb", "boom", "deton"]):
            sfx_type = "explosion"
        elif any(w in p for w in ["vento", "wind", "folha", "leaf", "leaves"]):
            sfx_type = "wind"
        elif any(w in p for w in ["agua", "water", "gota", "goteira", "drip", "chuva", "rain"]):
            sfx_type = "water_drip"
        elif any(w in p for w in ["murmur", "crowd", "pessoa", "voz", "talk", "multid"]):
            sfx_type = "murmur"
        elif any(w in p for w in ["fera", "monstro", "beast", "growl", "roar", "drag"]):
            sfx_type = "beast"
        elif any(w in p for w in ["passar", "bird", "ave", "chirp"]):
            sfx_type = "bird"
        elif any(w in p for w in ["ferramenta", "tool", "metal", "martelo", "serra", "anvil", "clang"]):
            sfx_type = "tool_metal"
        elif any(w in p for w in ["cidade", "city", "traffic", "sirene", "urban"]):
            sfx_type = "city"

        material = "default"
        for mat in ["grass", "grama", "wood", "madeira", "concrete", "concreto", "metal", "water"]:
            if mat in p:
                material = mat
                break

        return {
            "category": "sfx",
            "sfx_type": sfx_type,
            "material": material,
            "intensity": round(rng.uniform(0.65, 0.95), 2),
            "pitch_hz": rng.randint(120, 900),
            "repeat_count": rng.randint(3, 6) if sfx_type == "footsteps" else 1,
            "reverb_mix": 0.25,
            "source": "fallback",
        }

    if category == "ambient":
        layers = []
        if any(w in p for w in ["chuva", "rain", "storm", "tempestade"]):
            layers.append("rain")
        if any(w in p for w in ["vento", "wind", "floresta", "forest", "montanha"]):
            layers.append("wind")
        if any(w in p for w in ["gota", "goteira", "drip", "caverna", "cave", "agua", "water"]):
            layers.append("water_drips")
        if any(w in p for w in ["passar", "bird", "floresta", "forest", "manha", "nature"]):
            layers.append("forest_birds")
        if any(w in p for w in ["cidade", "city", "urban", "cyberpunk", "rua", "noite", "traffic"]):
            layers.append("urban_city")
        if any(w in p for w in ["murmur", "crowd", "tavern", "taberna", "pessoas", "bar"]):
            layers.append("crowd_murmur")
        if any(w in p for w in ["trovao", "thunder", "storm", "dark", "horror", "tense"]):
            layers.append("thunder_rumble")
        if not layers:
            layers = ["dark_drone", "wind"]

        return {
            "category": "ambient",
            "layers": layers,
            "density": round(rng.uniform(0.45, 0.85), 2),
            "brightness_hz": rng.randint(800, 3200),
            "reverb_mix": 0.45,
            "mood": style or "atmospheric",
            "source": "fallback",
        }

    # Music fallback with genuine stylistic diversity
    genre_presets = {
        "cyberpunk": {"bpm": rng.randint(118, 134), "scale": "phrygian", "lead": "saw_lead", "bass": "driving_8th", "drums": "industrial_heavy", "chords": [0, 1, 4, 3]},
        "electronic": {"bpm": rng.randint(120, 138), "scale": "minor", "lead": "pluck_harp", "bass": "syncopated_arp", "drums": "techno_4x4", "chords": [0, 5, 6, 4]},
        "rock": {"bpm": rng.randint(110, 145), "scale": "pentatonic_minor", "lead": "gritty_guitar", "bass": "driving_8th", "drums": "rock_kit", "chords": [0, 3, 4, 0]},
        "folk": {"bpm": rng.randint(85, 112), "scale": "dorian", "lead": "pluck_harp", "bass": "walking", "drums": "folk_perc", "chords": [0, 6, 3, 0]},
        "jazz": {"bpm": rng.randint(78, 108), "scale": "dorian", "lead": "piano_ep", "bass": "walking", "drums": "jazz_brush", "chords": [1, 4, 0, 5]},
        "pop": {"bpm": rng.randint(100, 124), "scale": "major", "lead": "piano_ep", "bass": "syncopated_arp", "drums": "techno_4x4", "chords": [0, 4, 5, 3]},
        "opera": {"bpm": rng.randint(64, 88), "scale": "harmonic_minor", "lead": "opera_strings", "bass": "sustained_sub", "drums": "cinematic_boom", "chords": [0, 3, 4, 0]},
        "horror": {"bpm": rng.randint(68, 92), "scale": "phrygian", "lead": "bell_fm", "bass": "sustained_sub", "drums": "cinematic_boom", "chords": [0, 1, 0, 4]},
    }

    chosen_key = "electronic"
    for k in genre_presets:
        if k in p:
            chosen_key = k
            break
    preset = genre_presets[chosen_key]
    roots = ["C", "D", "E", "F", "G", "A", "B"]

    return {
        "category": "music",
        "genre": chosen_key,
        "bpm": preset["bpm"],
        "root_note": rng.choice(roots),
        "scale": preset["scale"],
        "chord_progression": preset["chords"],
        "lead_timbre": preset["lead"],
        "bass_style": preset["bass"],
        "drum_style": preset["drums"],
        "melody_density": round(rng.uniform(0.45, 0.85), 2),
        "brightness_hz": rng.randint(1200, 4200),
        "reverb_mix": 0.35,
        "delay_mix": 0.25,
        "seed": rng.randint(1, 999999),
        "source": "fallback",
    }


def generate_audio_blueprint(
    prompt: str,
    category: str = "music",
    style: str = "",
    instruments: str = "",
    duration: float = 30.0,
    model: str = "",
) -> dict[str, Any]:
    """
    Uses local Ollama to convert natural language musical/sound design intent
    into a rich deterministic/procedural DSP blueprint JSON.
    """
    available = get_available_models()
    chosen_model = resolve_ollama_model(available, explicit=model)

    if not available:
        return _fallback_blueprint(prompt, category, style, instruments, duration)

    if category == "music":
        system_prompt = (
            "You are an expert game audio composer and DSP sound architect. "
            "Convert the user's music request into a JSON composition blueprint. "
            "Respond ONLY with valid JSON (no markdown, no explanation) with these exact keys:\n"
            "- genre: string (electronic, cyberpunk, rock, folk, jazz, pop, opera, orchestral, horror, synthwave)\n"
            "- bpm: integer between 60 and 170 (match genre: opera/ambient 65-90, jazz/folk 80-115, rock/pop 105-140, cyberpunk/techno 120-145)\n"
            "- root_note: string (vary creatively among C, C#, D, D#, E, F, F#, G, G#, A, A#, B)\n"
            "- scale: string (match mood: cyberpunk/horror -> phrygian or minor; jazz -> dorian or blues; opera -> harmonic_minor; folk -> dorian or pentatonic_major; pop -> major)\n"
            "- chord_progression: array of 4 to 6 integers from 0 to 6 representing scale degrees (e.g. [0, 5, 3, 4] or [0, 1, 4, 3])\n"
            "- lead_timbre: string (one of warm_pad, saw_lead, pluck_harp, opera_strings, gritty_guitar, bell_fm, piano_ep, brass_horn)\n"
            "- bass_style: string (one of driving_8th, sustained_sub, walking, syncopated_arp, power_chord, none)\n"
            "- drum_style: string (one of techno_4x4, industrial_heavy, rock_kit, jazz_brush, folk_perc, cinematic_boom, none)\n"
            "- melody_density: float between 0.2 and 0.95\n"
            "- brightness_hz: integer between 700 and 5500\n"
            "- reverb_mix: float between 0.1 and 0.65\n"
            "- delay_mix: float between 0.0 and 0.5\n"
            "- mood_summary: short 3-6 word description"
        )
    elif category == "ambient":
        system_prompt = (
            "You are an expert game soundscape designer. "
            "Convert the user's ambient request into a JSON soundscape blueprint. "
            "Respond ONLY with valid JSON with these exact keys:\n"
            "- layers: array of 1 to 4 strings chosen from [wind, rain, water_drips, forest_birds, urban_city, crowd_murmur, thunder_rumble, dark_drone]\n"
            "- density: float between 0.2 and 0.95\n"
            "- brightness_hz: integer between 500 and 4500\n"
            "- reverb_mix: float between 0.15 and 0.7\n"
            "- mood_summary: short 3-6 word description"
        )
    else:
        system_prompt = (
            "You are an expert procedural SFX designer for Godot games. "
            "Convert the user's sound effect request into a JSON DSP blueprint. "
            "Respond ONLY with valid JSON with these exact keys:\n"
            "- sfx_type: string (one of footsteps, gunshot, explosion, impact, electronic, wind, water_drip, leaves, murmur, beast, bird, tool_metal, city)\n"
            "- material: string (e.g. grass, wood, concrete, metal, water, default)\n"
            "- intensity: float between 0.3 and 1.0\n"
            "- pitch_hz: integer between 60 and 2000\n"
            "- repeat_count: integer between 1 and 8\n"
            "- reverb_mix: float between 0.0 and 0.6\n"
            "- mood_summary: short 3-6 word description"
        )

    user_content = (
        f"Category: {category}\n"
        f"Style/Genre hint: {style or 'auto'}\n"
        f"Instruments/Elements hint: {instruments or 'auto'}\n"
        f"Duration: {duration} seconds\n"
        f"Prompt: {prompt}"
    )

    try:
        client = ollama.Client()
        res = client.chat(
            model=chosen_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            format="json",
            options={"temperature": 0.75},
        )
        raw = res.get("message", {}).get("content", "")
        parsed = _extract_json(raw)
        if not parsed:
            raise ValueError("Empty JSON from Ollama")

        fallback = _fallback_blueprint(prompt, category, style, instruments, duration)
        merged = {**fallback, **parsed}
        merged["category"] = category
        merged["model_used"] = chosen_model
        merged["source"] = "ollama"
        merged["seed"] = random.randint(1, 999999)
        return merged
    except Exception as e:
        fb = _fallback_blueprint(prompt, category, style, instruments, duration)
        fb["ollama_error"] = str(e)
        return fb


# ---------------------------------------------------------------------------
# Estruturação lírica: a IA interpreta a letra e a divide em verso/refrão/ponte
# ---------------------------------------------------------------------------

def _normalize_line(s: str) -> str:
    return re.sub(r"[^a-z0-9à-ÿ ]", "", s.lower()).strip()


def _fallback_lyric_structure(lyrics: str) -> dict[str, Any]:
    raw_lines = [ln.strip() for ln in (lyrics or "").splitlines() if ln.strip()]
    if not raw_lines:
        return {"sections": [], "loop_from_index": None, "source": "fallback"}

    # Blocos separados por linha em branco
    blocks: list[list[str]] = []
    current: list[str] = []
    for ln in (lyrics or "").splitlines():
        if ln.strip():
            current.append(ln.strip())
        elif current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)

    # Linhas repetidas -> refrão (detecção por repetição, típica de refrões)
    seen: dict[str, int] = {}
    for ln in raw_lines:
        key = _normalize_line(ln)
        seen[key] = seen.get(key, 0) + 1
    repeated = [ln for ln in raw_lines if seen.get(_normalize_line(ln), 0) > 1]
    unique_repeated: list[str] = []
    for ln in repeated:
        if ln not in unique_repeated:
            unique_repeated.append(ln)

    if unique_repeated:
        chorus_text = "\n".join(unique_repeated)
        verse_lines = [ln for ln in raw_lines if ln not in unique_repeated]
        sections = []
        if verse_lines:
            sections.append({"type": "verse", "text": "\n".join(verse_lines), "repeat": 1})
        sections.append({"type": "chorus", "text": chorus_text, "repeat": 2})
        loop_from = len(sections) - 1
        return {"sections": sections, "loop_from_index": loop_from, "source": "fallback"}

    if len(blocks) >= 2:
        sections = [{"type": "verse", "text": "\n".join(blocks[0]), "repeat": 1}]
        sections.append({"type": "chorus", "text": "\n".join(blocks[1]), "repeat": 2})
        if len(blocks) > 2:
            sections.append({"type": "bridge", "text": "\n".join([ln for b in blocks[2:] for ln in b]), "repeat": 1})
        return {"sections": sections, "loop_from_index": 1, "source": "fallback"}

    if len(raw_lines) >= 4:
        half = (len(raw_lines) + 1) // 2
        return {
            "sections": [
                {"type": "verse", "text": "\n".join(raw_lines[:half]), "repeat": 1},
                {"type": "chorus", "text": "\n".join(raw_lines[half:]), "repeat": 2},
            ],
            "loop_from_index": 1,
            "source": "fallback",
        }

    return {
        "sections": [{"type": "verse", "text": "\n".join(raw_lines), "repeat": 1}],
        "loop_from_index": 0,
        "source": "fallback",
    }


def structure_lyrics(
    lyrics: str,
    prompt: str = "",
    style: str = "",
    duration: float = 30.0,
    bpm: float = 0,
    model: str = "",
) -> dict[str, Any]:
    """
    Usa o Ollama para interpretar a letra: agrupar em verso/refrão/ponte
    (respeitando rimas e repetições já presentes), sem reescrever o texto.
    Retorna {sections:[{type,text,repeat}], loop_from_index, source, model_used?}.
    Fallback heurístico determinístico se o Ollama estiver indisponível.
    """
    fallback = _fallback_lyric_structure(lyrics)
    if not fallback["sections"]:
        return fallback

    available = get_available_models()
    if not available:
        return fallback
    chosen_model = resolve_ollama_model(available, explicit=model)

    system_prompt = (
        "You are an expert Brazilian song arranger for game soundtracks. "
        "Analyze the user's lyrics and group the EXACT existing lines into song sections. "
        "Do NOT invent or rewrite lyrics; only group/reorder minimally and mark repetitions the singer should perform. "
        "Detect chorus by repeated lines and rhyme patterns. "
        "IMPORTANT: the most repeated/memorable section (the hook) MUST be classified as type chorus, never as verse or intro. "
        "Use intro only for a short opening section before the first verse. "
        "Respond ONLY with valid JSON with these exact keys:\n"
        "- sections: array of objects {type: one of intro|verse|chorus|bridge|outro, text: string with the exact lines of this section joined by \\n, repeat: integer 1-3}\n"
        "- loop_from_index: integer index of the chorus section (the part to repeat to fill the song), or 0 if there is no chorus"
    )
    user_content = (
        f"Song prompt/style: {prompt} {style}\n"
        f"Duration: {duration} seconds, BPM: {bpm or 'auto'}\n\nLyrics:\n{lyrics}"
    )

    try:
        client = ollama.Client()
        res = client.chat(
            model=chosen_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            format="json",
            options={"temperature": 0.4},
        )
        parsed = _extract_json(res.get("message", {}).get("content", ""))
        sections_raw = parsed.get("sections") if isinstance(parsed, dict) else None
        if not isinstance(sections_raw, list) or not sections_raw:
            raise ValueError("sections ausentes na resposta do Ollama")

        valid_types = {"intro", "verse", "chorus", "bridge", "outro"}
        sections = []
        for s in sections_raw:
            if not isinstance(s, dict):
                continue
            text = str(s.get("text", "")).strip()
            if not text:
                continue
            stype = str(s.get("type", "verse")).lower().strip()
            if stype not in valid_types:
                stype = "verse"
            try:
                rep = int(s.get("repeat", 1))
            except Exception:
                rep = 1
            sections.append({"type": stype, "text": text, "repeat": max(1, min(3, rep))})

        if not sections:
            raise ValueError("Nenhuma seção válida")

        loop_from = parsed.get("loop_from_index", 0)
        try:
            loop_from = int(loop_from)
        except Exception:
            loop_from = 0
        if loop_from < 0 or loop_from >= len(sections):
            # procura o primeiro refrão
            loop_from = next((i for i, s in enumerate(sections) if s["type"] == "chorus"), 0)

        return {
            "sections": sections,
            "loop_from_index": loop_from,
            "source": "ollama",
            "model_used": chosen_model,
        }
    except Exception as e:
        fallback["ollama_error"] = str(e)
        return fallback


# ---------------------------------------------------------------------------
# Planejador híbrido RAG -> manifesto inédito (Épico 6.2.2)
# ---------------------------------------------------------------------------

_VALID_MANIFEST_TYPES = ("music", "sfx", "ambience", "voice", "song")


def _slug(text: str, fallback: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")
    return slug[:48] or fallback


def _seed_from(text: str) -> int:
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:8], 16) % (2**31)


def _normalize_manifest_items(items: Any, seed_text: str) -> list[dict[str, Any]] | None:
    if not isinstance(items, list) or not items:
        return None
    normalized: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    ceilings = {"sfx": 30.0, "music": 600.0, "ambience": 600.0, "song": 600.0, "voice": 600.0}
    for i, raw in enumerate(items):
        if not isinstance(raw, dict):
            return None
        itype = str(raw.get("type", "")).strip().lower()
        if itype not in _VALID_MANIFEST_TYPES:
            return None
        item_id = _slug(str(raw.get("id", "")), f"{itype}_{i + 1}")
        if item_id in seen_ids:
            item_id = f"{item_id}_{i + 1}"
        seen_ids.add(item_id)
        try:
            duration = float(raw.get("duration_s", 30 if itype in ("music", "ambience") else 2))
        except (TypeError, ValueError):
            duration = 30.0
        duration = max(0.5, min(duration, ceilings[itype]))
        item: dict[str, Any] = {
            "id": item_id,
            "type": itype,
            "out": str(raw.get("out") or f"{itype}s/{item_id}.ogg"),
            "prompt": str(raw.get("prompt") or raw.get("text") or ""),
            "duration_s": duration,
            "loop": bool(raw.get("loop", itype in ("music", "ambience"))),
            "seed": int(raw["seed"]) if str(raw.get("seed", "")).lstrip("-").isdigit()
            else _seed_from(seed_text + item_id),
        }
        if itype == "voice":
            item["text"] = str(raw.get("text") or raw.get("prompt") or "")
            item["character_id"] = str(raw.get("character_id") or "narrador")
        if itype in ("music", "ambience", "song"):
            if raw.get("bpm"):
                try:
                    item["bpm"] = int(float(raw["bpm"]))
                except (TypeError, ValueError):
                    pass
            if raw.get("musical_key"):
                item["musical_key"] = str(raw["musical_key"])
            if raw.get("render_engine"):
                item["render_engine"] = str(raw["render_engine"])
            if raw.get("soundfont"):
                item["soundfont"] = str(raw["soundfont"])
        if itype == "voice" and raw.get("tts_engine"):
            item["tts_engine"] = str(raw["tts_engine"])
        normalized.append(item)
    return normalized or None


def fallback_manifest_from_schemas(
    prompt: str, schemas: list[dict[str, Any]], duration_s: float = 30.0
) -> dict[str, Any]:
    """Manifesto determinístico a partir do schema mais relevante (100% offline)."""
    seed_text = prompt + "|" + "|".join(str(s.get("content_sha256", "")) for s in schemas)
    seed = _seed_from(seed_text)
    top = schemas[0] if schemas else {}
    category = str(top.get("categoria") or "music")
    enriched = prompt
    if top.get("bpm") or top.get("key_scale"):
        enriched = f"{prompt} (ref: {top.get('bpm')} bpm, {top.get('key_scale')}, {top.get('clima') or ''})"
    if category == "voice":
        item = {
            "id": "composed_voice", "type": "voice", "out": "voice/composed_voice.ogg",
            "text": prompt, "character_id": "narrador", "seed": seed,
        }
    elif category == "sfx":
        item = {
            "id": "composed_sfx", "type": "sfx", "out": "sfx/composed_sfx.ogg",
            "prompt": enriched, "duration_s": min(float(duration_s), 30.0),
            "loop": False, "seed": seed,
        }
    elif category == "ambience":
        item = {
            "id": "composed_ambience", "type": "ambience", "out": "ambience/composed_ambience.ogg",
            "prompt": enriched, "duration_s": float(duration_s), "loop": True, "seed": seed,
        }
    else:
        item = {
            "id": "composed_music", "type": "music", "out": "music/composed_music.ogg",
            "prompt": enriched, "duration_s": float(duration_s), "loop": True, "seed": seed,
            "stems": ["pad", "pulse", "motif"],
        }
        if top.get("bpm"):
            item["bpm"] = int(float(top["bpm"]))
        key_scale = str(top.get("key_scale") or "")
        if key_scale:
            item["musical_key"] = key_scale.split()[0]
    return {"contract_version": 1, "defaults": {}, "items": [item]}


def compose_manifest_from_schemas(
    prompt: str,
    schemas: list[dict[str, Any]],
    duration_s: float = 30.0,
    model: str = "",
) -> dict[str, Any] | None:
    """Ollama combina os schemas RAG e emite manifesto inédito; None se falhar.

    Inclui 1 tentativa de reparo quando a 1ª resposta não valida.
    """
    available = get_available_models()
    if not available:
        return None
    chosen = resolve_ollama_model(available, explicit=model)
    summaries = []
    for s in schemas:
        summaries.append({
            "categoria": s.get("categoria"), "bpm": s.get("bpm"), "key_scale": s.get("key_scale"),
            "onset_density": s.get("onset_density"), "genero": s.get("genero"),
            "estilo": s.get("estilo"), "clima": s.get("clima"),
            "centroid_hz": s.get("spectral_centroid_hz"), "sub_bass_ratio": s.get("sub_bass_ratio"),
            "duration_s": s.get("duration_s"),
        })
    system_prompt = (
        "Voce planeja audio procedural inedito para jogos (NUNCA copie obras de referencia; "
        "use os schemas apenas como abstracoes numericas de estilo). Responda SOMENTE com JSON "
        "de um manifesto: {\"items\":[{\"id\",\"type\",\"out\",\"prompt\",\"duration_s\",\"loop\",\"seed\"}]} "
        "com type em music|sfx|ambience|voice|song, out terminando em .ogg, stems apenas em music, "
        "voice exige text e character_id. Gere 1 a 4 itens coerentes com o pedido."
    )
    user_content = (
        f"Pedido: {prompt}\nDuracao alvo (s): {duration_s}\n"
        f"Schemas de referencia (Top-K): {json.dumps(summaries, ensure_ascii=False)}"
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]
    client = ollama.Client()
    last_error = ""
    for attempt in range(2):
        try:
            res = client.chat(
                model=chosen, messages=messages, format="json",
                options={"temperature": 0.7},
            )
            raw = res.get("message", {}).get("content", "")
            parsed = _extract_json(raw)
            items = _normalize_manifest_items(
                parsed.get("items") if isinstance(parsed, dict) else None, prompt)
            if items:
                manifest = {"contract_version": 1, "defaults": {}, "items": items}
                return {"manifest": manifest, "planner": "ollama", "model": chosen}
            last_error = "JSON sem items validos"
            messages.append({"role": "assistant", "content": raw[:500]})
            messages.append({"role": "user",
                             "content": f"Resposta invalida ({last_error}). Reenvie SOMENTE o JSON corrigido."})
        except Exception as e:
            last_error = str(e)
            break
    return None


def plan_youtube_queries(prompt: str, category: str = "musicas", count: int = 3) -> dict[str, Any]:
    """Queries otimizadas p/ ytsearch a partir do pedido criativo (Épico 7.4.1).

    Ollama em JSON com 1 reparo; fallback determinístico por templates quando
    o Ollama está indisponível ou a resposta não valida.
    """
    count = max(1, min(6, int(count or 3)))
    fallback_queries: list[str] = []
    for template in ("{p}", "{p} reference", "{p} instrumental", "{p} loop"):
        q = template.format(p=prompt.strip())
        if q and q not in fallback_queries:
            fallback_queries.append(q)
    fallback_queries = fallback_queries[:count]
    available = get_available_models()
    if not available:
        return {"queries": fallback_queries, "source": "fallback", "model": None}
    chosen = resolve_ollama_model(available)
    system = (
        "Voce gera consultas de busca do YouTube para coletar REFERENCIAS de audio "
        "(estilo/ambiente/efeito), nao obras para copiar. Responda SOMENTE JSON "
        '{"queries": ["...", ...]} com exatamente ' + str(count) + " consultas curtas em ingles/portugues, "
        "sem aspas extras, variando angulos (genero, instrumento, clima, uso em jogos)."
    )
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": f"Categoria: {category}\nPedido: {prompt}"},
    ]
    client = ollama.Client()
    for _attempt in range(2):
        try:
            res = client.chat(model=chosen, messages=messages, format="json",
                              options={"temperature": 0.7})
            parsed = _extract_json(res.get("message", {}).get("content", ""))
            raw_queries = parsed.get("queries") if isinstance(parsed, dict) else None
            if isinstance(raw_queries, list):
                queries = []
                for q in raw_queries:
                    text = str(q).strip()
                    if text and text not in queries:
                        queries.append(text)
                if queries:
                    return {"queries": queries[:count], "source": "ollama", "model": chosen}
            messages.append({"role": "user",
                             "content": "Resposta invalida. Reenvie SOMENTE o JSON {\"queries\": [...]}."})
        except Exception:
            break
    return {"queries": fallback_queries, "source": "fallback", "model": chosen}
