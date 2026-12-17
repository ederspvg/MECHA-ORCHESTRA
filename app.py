import json
import os
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import google_tts as gt
import neural_audio_bridge as nb
import references_service as refs_svc
from audio_engine import (
    synthesize_ambient,
    synthesize_choir,
    synthesize_music,
    synthesize_sfx,
)
from execution_profiles import mode_status, set_local_mode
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
from orchestra import OrchestraUnavailable, compose_and_render
from references_service import ingest_references, schema_summary, search_references
from render_queue import enqueue_job, load_queue, reset_failed, run_queue, set_paused
from score_planner import ollama_abc, render_abc_wav
from tts_engine import (
    format_hz,
    format_rate,
    generate_neural_speech,
    list_voice_effects,
    list_voice_profiles,
    parse_hz_offset,
    parse_rate_offset,
)
from youtube_refs import REFERENCE_CATEGORIES, autonomous_download, download_and_ingest

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "output"
STATIC_DIR = BASE_DIR / "static"
CHARACTERS_FILE = BASE_DIR / "characters.json"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
STATIC_DIR.mkdir(parents=True, exist_ok=True)

PORT = 8080
APP_VERSION = "3.2.1-gender-fix"
SERVER_STARTED_AT = datetime.now().isoformat(timespec="seconds")

DEFAULT_CHARACTERS: list[dict[str, Any]] = [
    {"name": "Narrador", "voice_profile": "narrador", "voice_effect": "", "pitch_offset": "+0Hz", "rate_offset": "+0%", "description": "Narrador épico grave"},
    {"name": "Capitão", "voice_profile": "masc_normal", "voice_effect": "radio", "pitch_offset": "+0Hz", "rate_offset": "+0%", "description": "Comandante via rádio"},
    {"name": "Heroína", "voice_profile": "fem_jovem", "voice_effect": "", "pitch_offset": "+0Hz", "rate_offset": "+0%", "description": "Protagonista jovem"},
    {"name": "Vilã", "voice_profile": "fem_grossa", "voice_effect": "", "pitch_offset": "+0Hz", "rate_offset": "+0%", "description": "Voz feminina grossa/sombria"},
    {"name": "Robô", "voice_profile": "robo_masc", "voice_effect": "robot", "pitch_offset": "+0Hz", "rate_offset": "+0%", "description": "Androide"},
    {"name": "Monstro", "voice_profile": "monstro", "voice_effect": "monster", "pitch_offset": "+0Hz", "rate_offset": "+0%", "description": "Fera/criatura"},
]


def load_characters() -> list[dict[str, Any]]:
    try:
        if CHARACTERS_FILE.exists():
            data = json.loads(CHARACTERS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list) and data:
                return data
    except Exception as e:
        print(f"[CHARACTERS] erro ao ler {CHARACTERS_FILE}: {e}")
    save_characters(DEFAULT_CHARACTERS)
    return list(DEFAULT_CHARACTERS)


def save_characters(characters: list[dict[str, Any]]) -> None:
    CHARACTERS_FILE.write_text(json.dumps(characters, ensure_ascii=False, indent=2), encoding="utf-8")


def find_character(name: str) -> dict[str, Any] | None:
    if not name:
        return None
    key = name.strip().lower()
    for c in load_characters():
        if str(c.get("name", "")).strip().lower() == key:
            return c
    return None


def resolve_character_voice(
    character: str,
    voice_preset: str,
    pitch_offset: str,
    rate_offset: str,
    voice_effect: str,
) -> dict[str, str]:
    """Personagem (se informado) tem prioridade sobre o perfil manual; pitch/rate somam."""
    char = find_character(character or "")
    if not char:
        return {
            "voice": voice_preset or "masc_normal",
            "pitch_offset": pitch_offset or "+0Hz",
            "rate_offset": rate_offset or "+0%",
            "effect": voice_effect or "",
            "character": "",
            "tts_engine": "edge",
            "voice_model": "",
            "google_voice_id": "",
            "google_voice_style": "",
            "google_provider": "",
        }
    pitch = parse_hz_offset(char.get("pitch_offset", "+0Hz")) + parse_hz_offset(pitch_offset)
    rate = parse_rate_offset(char.get("rate_offset", "+0%")) + parse_rate_offset(rate_offset)
    return {
        "voice": str(char.get("voice_profile", "masc_normal")),
        "pitch_offset": format_hz(pitch),
        "rate_offset": format_rate(rate),
        "effect": str(char.get("voice_effect", "") or voice_effect or ""),
        "character": str(char.get("name", character)),
        "tts_engine": str(char.get("tts_engine", "edge") or "edge"),
        "voice_model": str(char.get("voice_model") or char.get("piper_voice") or char.get("kokoro_voice") or ""),
        "google_voice_id": str(char.get("google_voice_id", "") or ""),
        "google_voice_style": str(char.get("google_voice_style", "") or ""),
        "google_provider": str(char.get("google_provider", "") or ""),
    }


load_characters()

app = FastAPI(title="Mecha-Orchestra Studio", version=APP_VERSION)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/output", StaticFiles(directory=str(OUTPUT_DIR)), name="output")


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"status": "error", "message": f"Erro interno no servidor: {str(exc)}"},
    )


class GenerateRequest(BaseModel):
    prompt: str
    category: str = "music"  # music | ambient | sfx | voice
    style: str = ""
    instruments: str = ""
    duration: float = 30.0
    model: str = ""
    ambient_overlay: str = "none"
    overlay_volume: float = 0.35
    normalize: bool = True
    # Voz / Rádio / Personagem
    speech_text: str = ""
    voice_preset: str = "masc_normal"  # profile id ou voz crua ...Neural
    voice_effect: str = ""             # "", clean, radio, cave, robot, monster, fina
    pitch_offset: str = "+0Hz"
    rate_offset: str = "+0%"
    radio_filter: bool = False
    character: str = ""                # nome do personagem (tem prioridade sobre o perfil)
    tts_engine: str = "edge"           # edge | piper | kokoro | gemini | google-cloud | bridge (Épico 7.5)
    voice_model: str = ""              # voz do motor (ex.: pt_BR-cadu-medium, pf_dora, Kore, voz Cloud)
    voice_style: str = ""              # estilo Google (speech_metadata.style)
    render_engine: str = "dsp"         # dsp|fluidsynth|hybrid|orchestra|stable-audio|dasheng (Épico 7)
    choir: bool = False                # coral SATB caseiro na música
    channels: str = "stereo"           # stereo|mono (mono p/ áudio 3D)
    song_engine: str = ""              # ace-step (canção completa via bridge)
    commercial: bool = False           # trava de licenças do bridge neural
    license_confirmed: bool = False    # confirmação p/ modelos amarelos (ex.: Stable Audio)
    # Música cantada (vazio = somente instrumental)
    lyrics: str = ""


class MixRequest(BaseModel):
    track_a: str
    track_b: str
    vol_a: float = 1.0
    vol_b: float = 0.5


class GodotExportRequest(BaseModel):
    filename: str
    godot_dir: str


class CharacterRequest(BaseModel):
    name: str
    voice_profile: str = "masc_normal"
    voice_effect: str = ""
    tts_engine: str = "edge"
    voice_model: str = ""
    google_voice_id: str = ""
    google_voice_style: str = ""
    google_provider: str = ""
    pitch_offset: str = "+0Hz"
    rate_offset: str = "+0%"
    description: str = ""


class CharacterDeleteRequest(BaseModel):
    name: str


class DialogueLine(BaseModel):
    character: str = "Narrador"
    text: str


class DialogueRequest(BaseModel):
    lines: list[DialogueLine]
    gap_sec: float = 0.5
    normalize: bool = True


@app.get("/", response_class=HTMLResponse)
def read_index():
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        return HTMLResponse("<h1>index.html não encontrado</h1>", status_code=404)
    return HTMLResponse(index_path.read_text(encoding="utf-8"))


@app.get("/api/health")
def api_health():
    return {
        "status": "ok",
        "version": APP_VERSION,
        "started_at": SERVER_STARTED_AT,
        "vocal_support": True,
        "voice_profiles": len(list_voice_profiles()),
        "characters": len(load_characters()),
        "port": PORT,
        "ollama": check_ollama_health(),
        "ffmpeg": check_ffmpeg_health(),
    }


_REF_JOBS: dict[str, dict[str, Any]] = {}
_REF_LOCK = threading.Lock()


def _run_ref_ingest(job_id: str) -> None:
    with _REF_LOCK:
        _REF_JOBS[job_id].update(status="running", started_at=datetime.now().isoformat(timespec="seconds"))
    try:
        report = ingest_references()
        with _REF_LOCK:
            _REF_JOBS[job_id].update(status="done", result=report)
    except Exception as e:
        with _REF_LOCK:
            _REF_JOBS[job_id].update(status="error", error=str(e)[:800])
    finally:
        with _REF_LOCK:
            _REF_JOBS[job_id]["finished_at"] = datetime.now().isoformat(timespec="seconds")


def _run_ref_job(job_id: str, fn) -> None:
    with _REF_LOCK:
        _REF_JOBS[job_id].update(status="running", started_at=datetime.now().isoformat(timespec="seconds"))
    try:
        report = fn()
        with _REF_LOCK:
            _REF_JOBS[job_id].update(status="done", result=report)
    except Exception as e:
        with _REF_LOCK:
            _REF_JOBS[job_id].update(status="error", error=str(e)[:800])
    finally:
        with _REF_LOCK:
            _REF_JOBS[job_id]["finished_at"] = datetime.now().isoformat(timespec="seconds")


def _start_ref_job(fn) -> tuple[dict[str, Any], bool]:
    with _REF_LOCK:
        for job in _REF_JOBS.values():
            if job["status"] in ("queued", "running"):
                return dict(job), False
        job_id = uuid.uuid4().hex
        _REF_JOBS[job_id] = {"job_id": job_id, "status": "queued", "started_at": None,
                             "finished_at": None, "result": None, "error": None}
        job = dict(_REF_JOBS[job_id])
    threading.Thread(target=_run_ref_job, args=(job_id, fn), daemon=True).start()
    return job, True


@app.post("/api/references/ingest")
def api_references_ingest():
    with _REF_LOCK:
        for job in _REF_JOBS.values():
            if job["status"] in ("queued", "running"):
                return {"status": "ok", "already_running": True, "job": dict(job)}
        job_id = uuid.uuid4().hex
        _REF_JOBS[job_id] = {"job_id": job_id, "status": "queued", "started_at": None,
                             "finished_at": None, "result": None, "error": None}
        job = dict(_REF_JOBS[job_id])
    threading.Thread(target=_run_ref_ingest, args=(job_id,), daemon=True).start()
    return JSONResponse(status_code=202, content={"status": "ok", "job": job})


@app.get("/api/references/jobs/{job_id}")
def api_references_job(job_id: str):
    with _REF_LOCK:
        job = _REF_JOBS.get(job_id)
        if job is None:
            return JSONResponse(status_code=404, content={"status": "error", "message": "job não encontrado"})
        return {"status": "ok", "job": dict(job)}


class ExecutionModeRequest(BaseModel):
    mode: str


class YoutubeRefRequest(BaseModel):
    url_or_query: str
    category: str = "musicas"
    max_items: int = 1
    max_duration_s: float = 0
    no_ingest: bool = False
    cleanup: str = "keep"


class YoutubeAutonomousRequest(BaseModel):
    prompt: str
    category: str = "musicas"
    max_items_per_query: int = 1
    queries_count: int = 3
    max_duration_s: float = 0
    no_ingest: bool = False
    cleanup: str = "keep"


class QueueEnqueueRequest(BaseModel):
    manifest_path: str
    mode: str = ""
    only: list[str] | None = None
    force: bool = False


class QueueRunRequest(BaseModel):
    max_jobs: int = 0
    retry_failed: bool = False


class ScoreRenderRequest(BaseModel):
    prompt: str = ""
    abc_text: str = ""
    engine: str = "fluidsynth"
    bpm: float = 0
    soundfont: str = ""
    base_name: str = "score"


class ComposeRequest(BaseModel):
    prompt: str
    top_k: int = 5
    duration_s: float = 30.0
    category: str = ""


@app.post("/api/references/compose")
def api_references_compose(req: ComposeRequest):
    hits = search_references(query=req.prompt, top_k=req.top_k, category=req.category or None)
    schemas = [h["schema"] for h in hits]
    planned = compose_manifest_from_schemas(req.prompt, schemas, duration_s=req.duration_s)
    if planned:
        manifest, planner, model = planned["manifest"], planned["planner"], planned.get("model")
    else:
        manifest = fallback_manifest_from_schemas(req.prompt, schemas, duration_s=req.duration_s)
        planner, model = "fallback", None
    return {"status": "ok", "planner": planner, "model": model,
            "sources": [{"score": h["score"], **schema_summary(h["schema"])} for h in hits],
            "manifest": manifest}


@app.get("/api/references/search")
def api_references_search(q: str = "", top_k: int = 5, category: str = ""):
    hits = search_references(query=q, top_k=top_k, category=category or None)
    return {"status": "ok", "count": len(hits),
            "hits": [{"score": h["score"], **schema_summary(h["schema"])} for h in hits]}


@app.post("/api/references/youtube")
def api_references_youtube(req: YoutubeRefRequest):
    if req.category not in REFERENCE_CATEGORIES or req.cleanup not in ("keep", "quarantine", "delete_after_ingest"):
        return JSONResponse(status_code=400, content={"status": "error",
                                                      "message": "category/cleanup inválidos"})
    job, created = _start_ref_job(lambda: download_and_ingest(
        req.url_or_query, category=req.category, max_items=req.max_items,
        max_duration_s=req.max_duration_s or None, no_ingest=req.no_ingest, cleanup=req.cleanup))
    return JSONResponse(status_code=202 if created else 200,
                        content={"status": "ok", "already_running": not created, "job": job})


@app.post("/api/references/youtube/autonomous")
def api_references_youtube_autonomous(req: YoutubeAutonomousRequest):
    if req.category not in REFERENCE_CATEGORIES or req.cleanup not in ("keep", "quarantine", "delete_after_ingest"):
        return JSONResponse(status_code=400, content={"status": "error",
                                                      "message": "category/cleanup inválidos"})
    job, created = _start_ref_job(lambda: autonomous_download(
        req.prompt, category=req.category, queries_count=req.queries_count,
        max_items_per_query=req.max_items_per_query,
        max_duration_s=req.max_duration_s or None, no_ingest=req.no_ingest, cleanup=req.cleanup))
    return JSONResponse(status_code=202 if created else 200,
                        content={"status": "ok", "already_running": not created, "job": job})


@app.post("/api/references/upload")
def api_references_upload(files: list[UploadFile] = File(...), category: str = Form("musicas")):
    if category not in REFERENCE_CATEGORIES:
        return JSONResponse(status_code=400, content={"status": "error", "message": "category inválida"})
    target_dir = refs_svc.DEFAULT_REFS_DIR / category
    target_dir.mkdir(parents=True, exist_ok=True)
    allowed_exts = {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aiff", ".aif"}
    existing_hashes: dict[str, str] = {}
    for existing in target_dir.iterdir():
        if existing.is_file() and existing.suffix.lower() in allowed_exts:
            try:
                existing_hashes[refs_svc.sha256_file(existing)] = existing.name
            except OSError:
                continue
    saved: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for upload in files or []:
        safe_name = Path(upload.filename or "").name
        suffix = Path(safe_name).suffix.lower()
        if not safe_name or suffix not in allowed_exts:
            skipped.append({"name": upload.filename, "reason": "extensão não permitida"})
            continue
        dest = target_dir / safe_name
        tmp = dest.with_suffix(dest.suffix + ".uploading")
        with open(tmp, "wb") as fh:
            while chunk := upload.file.read(1024 * 1024):
                fh.write(chunk)
        digest = refs_svc.sha256_file(tmp)
        if digest in existing_hashes or dest.exists():
            tmp.unlink(missing_ok=True)
            skipped.append({"name": safe_name, "reason": "conteúdo já presente (hash)", "sha256": digest})
            continue
        tmp.replace(dest)
        existing_hashes[digest] = safe_name
        saved.append({"name": safe_name, "path": str(dest), "sha256": digest})
    job, created = _start_ref_job(lambda: ingest_references())
    return JSONResponse(status_code=202 if created else 200,
                        content={"status": "ok", "saved": saved, "skipped": skipped,
                                 "already_running": not created, "job": job})


@app.get("/api/neural/health")
def api_neural_health():
    return {"status": "ok", "neural": nb.health(), "fluidsynth": fluidsynth_health()}


@app.get("/api/neural/models")
def api_neural_models():
    try:
        models = [{
            "id": m.get("id"), "name": m.get("name"), "status": m.get("status"),
            "task": m.get("task"), "category": m.get("category"),
            "commercial": (m.get("license") or {}).get("commercial"),
            "license": (m.get("license") or {}).get("name"),
        } for m in nb.list_models()]
        return {"status": "ok", "count": len(models), "models": models}
    except Exception as e:
        return JSONResponse(status_code=503, content={"status": "error", "message": str(e)[:500]})


@app.get("/api/google/quota")
def api_google_quota():
    return {"status": "ok", "quota": gt.quota_status()}


@app.get("/api/queue")
def api_queue_list():
    queue = load_queue()
    counts: dict[str, int] = {}
    for job in queue.get("jobs") or []:
        counts[job.get("status", "?")] = counts.get(job.get("status", "?"), 0) + 1
    return {"status": "ok", "paused": queue.get("paused", False), "counts": counts,
            "jobs": queue.get("jobs") or []}


@app.post("/api/queue/enqueue")
def api_queue_enqueue(req: QueueEnqueueRequest):
    try:
        job = enqueue_job("manifest",
                          {"manifest_path": req.manifest_path, "only": req.only, "force": req.force},
                          mode=req.mode or None)
    except ValueError as e:
        return JSONResponse(status_code=400, content={"status": "error", "message": str(e)})
    return {"status": "ok", "job": job}


@app.post("/api/queue/run")
def api_queue_run(req: QueueRunRequest):
    def _run():
        if req.retry_failed:
            reset_failed()
        return run_queue(max_jobs=req.max_jobs or None)

    job, created = _start_ref_job(_run)
    return JSONResponse(status_code=202 if created else 200,
                        content={"status": "ok", "already_running": not created, "job": job})


@app.post("/api/queue/pause")
def api_queue_pause():
    queue = set_paused(True)
    return {"status": "ok", "paused": queue.get("paused", True)}


@app.post("/api/queue/resume")
def api_queue_resume():
    queue = set_paused(False)
    return {"status": "ok", "paused": queue.get("paused", False)}


@app.post("/api/audacity/macros")
def api_audacity_macros():
    from audacity_bridge import write_macros

    written = [str(p) for p in write_macros(OUTPUT_DIR / "audacity_macros")]
    return {"status": "ok", "files": written}


@app.post("/api/scores/render")
def api_scores_render(req: ScoreRenderRequest):
    def _render():
        if req.abc_text:
            abc, use_bpm = req.abc_text, float(req.bpm or 90)
        else:
            planned = ollama_abc(req.prompt or "tema instrumental curto")
            abc, use_bpm = str(planned.get("abc") or ""), float(req.bpm or planned.get("bpm") or 90)
        safe_base = "".join(c if c.isalnum() or c in "-_" else "_" for c in (req.base_name or "score"))[:48] or "score"
        out_wav = OUTPUT_DIR / f"{safe_base}.wav"
        render_abc_wav(abc, out_wav, engine=req.engine, bpm=use_bpm,
                       soundfont=req.soundfont or None)
        return {"path": str(out_wav), "url": f"/output/{safe_base}.wav",
                "engine": req.engine, "bpm": use_bpm}

    job, created = _start_ref_job(_render)
    return JSONResponse(status_code=202 if created else 200,
                        content={"status": "ok", "already_running": not created, "job": job})


@app.get("/api/execution-mode")
def api_execution_mode_get():
    return {"status": "ok", "execution_mode": mode_status()}


@app.put("/api/execution-mode")
def api_execution_mode_set(req: ExecutionModeRequest):
    try:
        result = set_local_mode(req.mode)
    except ValueError as e:
        return JSONResponse(status_code=400, content={"status": "error", "message": str(e)})
    return {"status": "ok", "mode": result["mode"], "execution_mode": mode_status()}


@app.get("/api/voice-profiles")
def api_voice_profiles():
    return {"status": "ok", "profiles": list_voice_profiles(), "effects": list_voice_effects()}


@app.get("/api/characters")
def api_list_characters():
    return {"status": "ok", "characters": load_characters()}


@app.post("/api/characters")
def api_save_character(req: CharacterRequest):
    name = req.name.strip()
    if not name:
        return JSONResponse(status_code=400, content={"status": "error", "message": "Nome do personagem é obrigatório."})
    entry = {
        "name": name,
        "voice_profile": req.voice_profile or "masc_normal",
        "voice_effect": req.voice_effect or "",
        "pitch_offset": req.pitch_offset or "+0Hz",
        "rate_offset": req.rate_offset or "+0%",
        "description": req.description or "",
    }
    if req.tts_engine and req.tts_engine != "edge":
        entry["tts_engine"] = req.tts_engine
    if req.voice_model:
        entry["voice_model"] = req.voice_model
    if getattr(req, "google_voice_id", ""):
        entry["google_voice_id"] = req.google_voice_id
    if getattr(req, "google_voice_style", ""):
        entry["google_voice_style"] = req.google_voice_style
    if getattr(req, "google_provider", ""):
        entry["google_provider"] = req.google_provider
    chars = load_characters()
    replaced = False
    for i, c in enumerate(chars):
        if str(c.get("name", "")).strip().lower() == name.lower():
            chars[i] = entry
            replaced = True
            break
    if not replaced:
        chars.append(entry)
    save_characters(chars)
    return {"status": "success", "character": entry, "characters": chars}


@app.post("/api/characters/delete")
def api_delete_character(req: CharacterDeleteRequest):
    chars = [c for c in load_characters() if str(c.get("name", "")).strip().lower() != req.name.strip().lower()]
    save_characters(chars)
    return {"status": "success", "characters": chars}


@app.get("/api/tracks")
def list_tracks():
    files = []
    for p in sorted(OUTPUT_DIR.glob("*.wav"), key=lambda x: x.stat().st_mtime, reverse=True):
        if "_raw" in p.name or "_vocal" in p.name or "_singing" in p.name or "_ov" in p.name or "_mix" in p.name or "_looped" in p.name or "_line" in p.name or "_scene" in p.name:
            continue
        files.append({"filename": p.name, "url": f"/output/{p.name}", "size_kb": round(p.stat().st_size / 1024, 1)})
    return {"status": "ok", "tracks": files[:30]}


@app.post("/api/generate")
def api_generate(req: GenerateRequest):
    category = req.category.strip().lower()
    stamp = f"{int(time.time())}_{uuid.uuid4().hex[:5]}"
    base_name = f"mecha_{category}_{stamp}"

    raw_wav = str(OUTPUT_DIR / f"{base_name}_raw.wav")
    looped_vocal_wav = str(OUTPUT_DIR / f"{base_name}_looped.wav")
    singing_wav = str(OUTPUT_DIR / f"{base_name}_singing.wav")
    overlay_wav = str(OUTPUT_DIR / f"{base_name}_ov.wav")
    overlay_mix_wav = str(OUTPUT_DIR / f"{base_name}_mix.wav")

    intermediates: list[str] = []
    mid_path: str | None = None
    vocal_mixed = False
    vocal_error: str | None = None
    blueprint: dict[str, Any] = {}

    # Resolve voz (perfil manual ou personagem) uma única vez para esta requisição
    voice_cfg = resolve_character_voice(req.character, req.voice_preset, req.pitch_offset, req.rate_offset, req.voice_effect)

    if category == "voice":
        effective_duration = max(1.0, float(req.duration))
        text_to_speak = req.speech_text.strip() or req.prompt
        res_tts = generate_neural_speech(
            text=text_to_speak,
            output_wav=raw_wav,
            voice=voice_cfg["voice"],
            pitch_offset=voice_cfg["pitch_offset"],
            rate_offset=voice_cfg["rate_offset"],
            radio_filter=req.radio_filter,
            effect=voice_cfg["effect"] or None,
            engine=getattr(req, "tts_engine", "edge") or voice_cfg.get("google_provider") or voice_cfg.get("tts_engine", "edge"),
            voice_model=getattr(req, "voice_model", "") or voice_cfg.get("google_voice_id") or voice_cfg.get("voice_model", ""),
            style=getattr(req, "voice_style", "") or voice_cfg.get("google_voice_style", ""),
        )
        if not res_tts.get("ok"):
            return JSONResponse(status_code=400, content={"status": "error", "message": "Falha ao sintetizar voz neural."})
        blueprint = {
            "category": "voice",
            "text": text_to_speak,
            "character": voice_cfg["character"] or None,
            "voice_profile": res_tts.get("profile_id"),
            "edge_voice": res_tts.get("edge_voice"),
            "engine": res_tts.get("engine"),
            "actual_voice": res_tts.get("actual_voice"),
            "fallback_warning": res_tts.get("fallback_warning"),
            "pitch": res_tts.get("pitch"),
            "rate": res_tts.get("rate"),
            "effect": res_tts.get("effect"),
        }
        intermediates.append(raw_wav)
        source_for_ffmpeg = raw_wav

    else:
        if category not in ["music", "ambient", "sfx"]:
            category = "music"
        effective_duration = max(0.4, min(float(req.duration), 15.0)) if category == "sfx" else max(5.0, min(float(req.duration), 300.0))

        blueprint = generate_audio_blueprint(
            prompt=req.prompt,
            category=category,
            style=req.style,
            instruments=req.instruments,
            duration=effective_duration,
            model=req.model,
        )
        source_for_ffmpeg = raw_wav

        if category == "music":
            # Épico 7: motores alternativos (ACE-Step/orquestra/Stable/coral/FluidSynth)
            _render_engine = str(getattr(req, "render_engine", "dsp") or "dsp").lower()
            _ace_done = False
            if getattr(req, "song_engine", "") == "ace-step" and req.lyrics and req.lyrics.strip():
                try:
                    nb.generate(req.style or req.prompt, raw_wav, model_key="ace-step-1.5-turbo",
                                duration_s=effective_duration, lyrics=req.lyrics,
                                commercial=bool(getattr(req, "commercial", False)),
                                confirmed=bool(getattr(req, "license_confirmed", False)))
                    blueprint["song_engine"] = "ace-step"
                    _ace_done = True
                    intermediates.append(raw_wav)
                except Exception as e:
                    blueprint["song_engine_warning"] = str(e)[:300]
            if _ace_done:
                pass
            elif getattr(req, "choir", False):
                synthesize_choir(blueprint, effective_duration, raw_wav)
                intermediates.append(raw_wav)
            elif _render_engine == "orchestra":
                try:
                    _orch = compose_and_render(blueprint, effective_duration, OUTPUT_DIR / f"{base_name}_orch")
                    raw_wav = _orch["raw_wav"]
                    source_for_ffmpeg = raw_wav
                    blueprint["render_engine"] = "orchestra"
                    intermediates.append(raw_wav)
                except OrchestraUnavailable as e:
                    blueprint["render_warning"] = f"orchestra indisponível ({e}); fallback DSP"
                    mid_path = str(OUTPUT_DIR / f"{base_name}.mid")
                    synthesize_music(blueprint, effective_duration, raw_wav, out_mid=mid_path)
                    intermediates.append(raw_wav)
            elif _render_engine == "stable-audio":
                try:
                    nb.generate(req.prompt, raw_wav, model_key="stable-audio-3-small-music",
                                duration_s=effective_duration,
                                commercial=bool(getattr(req, "commercial", False)),
                                confirmed=bool(getattr(req, "license_confirmed", False)))
                    blueprint["render_engine"] = "stable-audio"
                    intermediates.append(raw_wav)
                except Exception as e:
                    blueprint["render_warning"] = f"Stable Audio indisponível/bloqueado ({str(e)[:250]}); fallback DSP"
                    mid_path = str(OUTPUT_DIR / f"{base_name}.mid")
                    synthesize_music(blueprint, effective_duration, raw_wav, out_mid=mid_path)
                    intermediates.append(raw_wav)
            else:
                mid_path = str(OUTPUT_DIR / f"{base_name}.mid")
                synthesize_music(blueprint, effective_duration, raw_wav, out_mid=mid_path)
                intermediates.append(raw_wav)
                if _render_engine in ("fluidsynth", "hybrid"):
                    try:
                        _fluid_wav = str(OUTPUT_DIR / f"{base_name}_fluid.wav")
                        render_fluidsynth_wav(blueprint, _fluid_wav, effective_duration)
                        intermediates.append(_fluid_wav)
                        if _render_engine == "fluidsynth":
                            source_for_ffmpeg = _fluid_wav
                            blueprint["render_actual"] = "fluidsynth"
                        else:
                            _mixed = str(OUTPUT_DIR / f"{base_name}_hybrid.wav")
                            _mixr = mix_audio_tracks(raw_wav, _fluid_wav, _mixed, vol_a=0.55, vol_b=0.9)
                            if _mixr.get("ok") and os.path.exists(_mixed):
                                intermediates.append(_mixed)
                                source_for_ffmpeg = _mixed
                                blueprint["render_actual"] = "hybrid"
                            else:
                                blueprint["render_warning"] = f"mix híbrido falhou ({_mixr.get('error')}); mantido DSP"
                    except FluidSynthUnavailable as e:
                        blueprint["render_warning"] = str(e)

            # ---- MÚSICA CANTADA: IA estrutura a letra -> TTS por seção -> assemble -> mix c/ ducking ----
            if req.lyrics and req.lyrics.strip() and not _ace_done:
                blueprint["lyrics"] = req.lyrics
                blueprint["voice_character"] = voice_cfg["character"] or None
                try:
                    bpm_val = float(blueprint.get("bpm", 0) or 0)
                except Exception:
                    bpm_val = 0.0
                intro_sec = float(min(2.5, max(1.0, 240.0 / bpm_val))) if 40 <= bpm_val <= 200 else 1.0
                gap_sec = 0.5

                structure = structure_lyrics(
                    lyrics=req.lyrics,
                    prompt=req.prompt,
                    style=req.style,
                    duration=effective_duration,
                    bpm=bpm_val,
                    model=req.model,
                )
                sections = structure.get("sections") or []
                blueprint["lyric_structure"] = {
                    "source": structure.get("source"),
                    "model_used": structure.get("model_used"),
                    "loop_from_index": structure.get("loop_from_index"),
                    "intro_sec": intro_sec,
                    "gap_sec": gap_sec,
                    "sections": sections,
                }
                print(f"[LYRICS] estrutura ({structure.get('source')}): {[(s.get('type'), s.get('repeat')) for s in sections]}")

                try:
                    # TTS por seção única (cache em memória por texto+voz)
                    clip_paths: list[str] = []
                    clip_meta: list[dict[str, Any]] = []
                    for si, sec in enumerate(sections):
                        sec_text = " ".join(str(sec.get("text", "")).split())
                        if not sec_text:
                            continue
                        sec_wav = str(OUTPUT_DIR / f"{base_name}_sec{si}.wav")
                        res_s = generate_neural_speech(
                            text=sec_text,
                            output_wav=sec_wav,
                            voice=voice_cfg["voice"],
                            pitch_offset=voice_cfg["pitch_offset"],
                            rate_offset=voice_cfg["rate_offset"],
                            radio_filter=False,
                            effect=voice_cfg["effect"] or None,
                            engine=getattr(req, "tts_engine", "edge") or voice_cfg.get("google_provider") or voice_cfg.get("tts_engine", "edge"),
                            voice_model=getattr(req, "voice_model", "") or voice_cfg.get("google_voice_id") or voice_cfg.get("voice_model", ""),
                            style=getattr(req, "voice_style", "") or voice_cfg.get("google_voice_style", ""),
                        )
                        if not res_s.get("ok") or not os.path.exists(sec_wav):
                            raise RuntimeError(f"TTS falhou na seção {sec.get('type')}")
                        intermediates.append(sec_wav)
                        clip_paths.append(sec_wav)
                        clip_meta.append({
                            "type": sec.get("type", "verse"),
                            "text": str(sec.get("text", "")),
                            "repeat": int(sec.get("repeat", 1) or 1),
                            "profile": res_s.get("profile_id"),
                            "engine": res_s.get("engine"),
                            "actual_voice": res_s.get("actual_voice"),
                            "effect": res_s.get("effect"),
                        })

                    if not clip_paths:
                        raise RuntimeError("Nenhuma seção vocal gerada")

                    # Expande repetições (refrão x2...) e calcula loop_from no índice expandido
                    expanded_paths: list[str] = []
                    expanded_meta: list[dict[str, Any]] = []
                    loop_from_expanded = 0
                    raw_loop = structure.get("loop_from_index") or 0
                    for si, meta in enumerate(clip_meta):
                        if si == int(raw_loop):
                            loop_from_expanded = len(expanded_paths)
                        for _ in range(max(1, meta["repeat"])):
                            expanded_paths.append(clip_paths[si])
                            expanded_meta.append(meta)

                    asm = assemble_vocal_track(
                        expanded_paths,
                        effective_duration,
                        looped_vocal_wav,
                        intro_sec=intro_sec,
                        gap_sec=gap_sec,
                        loop_from_index=loop_from_expanded,
                    )
                    print(f"[LYRICS] assemble: ok={asm.get('ok')} segmentos={asm.get('loops')} erro={asm.get('error')}")
                    if not asm.get("ok"):
                        vocal_error = f"Falha ao montar pista vocal: {asm.get('error')}"
                    else:
                        intermediates.append(looped_vocal_wav)
                        segments = []
                        for seg in asm.get("segments", []):
                            meta = expanded_meta[seg["index"]] if seg["index"] < len(expanded_meta) else {}
                            segments.append({**seg, "type": meta.get("type"), "text": meta.get("text", "")[:80]})
                        blueprint["lyric_structure"]["segments"] = segments
                        blueprint["vocal_loops"] = asm.get("loops")
                        blueprint["vocal_duration"] = (clip_meta[0].get("duration") if clip_meta else None)

                        mix_res = mix_vocal_with_music(raw_wav, looped_vocal_wav, singing_wav, vocal_volume=1.4, music_duck_volume=0.55)
                        print(f"[VOCAL] mix: {mix_res}")
                        if mix_res.get("ok") and os.path.exists(singing_wav):
                            intermediates.append(singing_wav)
                            source_for_ffmpeg = singing_wav
                            vocal_mixed = True
                        else:
                            vocal_error = f"Falha na mixagem vocal: {mix_res.get('error')}"
                except Exception as e:
                    vocal_error = str(e)
                    print(f"[VOCAL ERROR] {e}")

                blueprint["vocal_mixed"] = vocal_mixed
                if vocal_error:
                    blueprint["vocal_error"] = vocal_error

        elif category == "ambient":
            _amb_done = False
            if str(getattr(req, "render_engine", "dsp") or "dsp").lower() == "stable-audio":
                try:
                    nb.generate(req.prompt, raw_wav, model_key="stable-audio-3-small-music",
                                duration_s=effective_duration,
                                commercial=bool(getattr(req, "commercial", False)),
                                confirmed=bool(getattr(req, "license_confirmed", False)))
                    blueprint["render_engine"] = "stable-audio"
                    _amb_done = True
                    intermediates.append(raw_wav)
                except Exception as e:
                    blueprint["render_warning"] = f"Stable Audio indisponível/bloqueado ({str(e)[:250]}); fallback DSP"
            if not _amb_done:
                synthesize_ambient(blueprint, effective_duration, raw_wav)
                intermediates.append(raw_wav)
        else:
            _sfx_done = False
            _reng = str(getattr(req, "render_engine", "dsp") or "dsp").lower()
            if _reng in ("stable-audio", "dasheng"):
                try:
                    nb.generate(req.prompt, raw_wav,
                                model_key="stable-audio-3-sfx" if _reng == "stable-audio" else "midashenglm-gen",
                                duration_s=effective_duration,
                                commercial=bool(getattr(req, "commercial", False)),
                                confirmed=bool(getattr(req, "license_confirmed", False)),
                                allow_noncommercial_test=bool(getattr(req, "license_confirmed", False)))
                    blueprint["render_engine"] = _reng
                    _sfx_done = True
                    intermediates.append(raw_wav)
                except Exception as e:
                    blueprint["render_warning"] = f"{_reng} indisponível/bloqueado ({str(e)[:250]}); fallback DSP"
            if not _sfx_done:
                synthesize_sfx(blueprint, effective_duration, raw_wav)
                intermediates.append(raw_wav)

    # ---- Camada ambiente opcional (por cima do que já foi mixado, incl. vocal) ----
    if req.ambient_overlay and req.ambient_overlay != "none" and category in ["music", "voice"]:
        try:
            synthesize_ambient({"layers": [req.ambient_overlay], "density": 0.65, "reverb_mix": 0.4}, effective_duration, overlay_wav)
            intermediates.append(overlay_wav)
            mix_res = mix_audio_tracks(source_for_ffmpeg, overlay_wav, overlay_mix_wav, vol_a=1.0, vol_b=float(req.overlay_volume))
            if mix_res.get("ok") and os.path.exists(overlay_mix_wav):
                intermediates.append(overlay_mix_wav)
                source_for_ffmpeg = overlay_mix_wav
        except Exception as e:
            print(f"[OVERLAY ERROR] {e}")

    # ---- Pós-processamento final (única normalização) + conversão WAV/OGG/MP3 ----
    ff_res = optimize_and_export(
        input_wav=source_for_ffmpeg,
        output_dir=str(OUTPUT_DIR),
        base_name=base_name,
        normalize=req.normalize,
        export_formats=["wav", "ogg", "mp3"],
        channels=1 if str(getattr(req, "channels", "stereo")).lower() == "mono" else 2,
    )

    if not ff_res.get("files"):
        return JSONResponse(status_code=500, content={"status": "error", "message": f"FFmpeg falhou na exportação: {ff_res.get('errors')}"})

    final_paths = set(ff_res.get("files", {}).values())
    for tmp in intermediates:
        if tmp not in final_paths and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass

    files_out = ff_res.get("files", {})
    urls = {fmt: f"/output/{Path(p).name}" for fmt, p in files_out.items()}
    if mid_path and os.path.exists(mid_path):
        urls["mid"] = f"/output/{Path(mid_path).name}"

    return {
        "status": "success",
        "version": APP_VERSION,
        "category": category,
        "duration": effective_duration,
        "base_name": base_name,
        "vocal_mixed": vocal_mixed if category == "music" else None,
        "vocal_error": vocal_error,
        "files": urls,
        "primary_url": urls.get("wav") or urls.get("ogg") or urls.get("mp3"),
        "blueprint": blueprint,
        "ffmpeg_used": ff_res.get("ffmpeg_used", False),
    }


@app.post("/api/generate-dialogue")
def api_generate_dialogue(req: DialogueRequest):
    lines = [ln for ln in req.lines if ln.text and ln.text.strip()]
    if not lines:
        return JSONResponse(status_code=400, content={"status": "error", "message": "Nenhuma fala informada na cena."})

    stamp = f"{int(time.time())}_{uuid.uuid4().hex[:5]}"
    base_name = f"mecha_dialogue_{stamp}"
    scene_wav = str(OUTPUT_DIR / f"{base_name}_scene.wav")

    intermediates: list[str] = []
    clip_paths: list[str] = []
    blueprint_lines: list[dict[str, Any]] = []

    for i, ln in enumerate(lines):
        cfg = resolve_character_voice(ln.character, "masc_normal", "+0Hz", "+0%", "")
        line_wav = str(OUTPUT_DIR / f"{base_name}_line{i}.wav")
        res = generate_neural_speech(
            text=ln.text.strip(),
            output_wav=line_wav,
            voice=cfg["voice"],
            pitch_offset=cfg["pitch_offset"],
            rate_offset=cfg["rate_offset"],
            effect=cfg["effect"] or None,
            engine=cfg.get("google_provider") or cfg.get("tts_engine", "edge"),
            voice_model=cfg.get("google_voice_id") or cfg.get("voice_model", ""),
            style=cfg.get("google_voice_style", ""),
        )
        if not res.get("ok"):
            return JSONResponse(status_code=400, content={"status": "error", "message": f"Falha na voz da fala {i + 1} ({ln.character})."})
        intermediates.append(line_wav)
        clip_paths.append(line_wav)
        blueprint_lines.append({
            "character": cfg["character"] or ln.character,
            "text": ln.text.strip(),
            "voice_profile": res.get("profile_id"),
            "edge_voice": res.get("edge_voice"),
            "engine": res.get("engine"),
            "actual_voice": res.get("actual_voice"),
            "fallback_warning": res.get("fallback_warning"),
            "pitch": res.get("pitch"),
            "rate": res.get("rate"),
            "effect": res.get("effect"),
        })

    # Duração total estimada via ffprobe de cada fala
    total = 0.3
    for p in clip_paths:
        try:
            info = get_audio_info(p)
            total += float(info.get("info", {}).get("format", {}).get("duration", 0))
        except Exception:
            total += 3.0
    total += max(0, len(clip_paths) - 1) * float(req.gap_sec) + 0.6

    asm = assemble_vocal_track(clip_paths, total, scene_wav, intro_sec=0.3, gap_sec=float(req.gap_sec), loop_from_index=None)
    if not asm.get("ok"):
        return JSONResponse(status_code=500, content={"status": "error", "message": f"Falha ao montar a cena: {asm.get('error')}"})
    intermediates.append(scene_wav)

    for bl, dur in zip(blueprint_lines, asm.get("clip_durations", [])):
        bl["duration"] = dur

    ff_res = optimize_and_export(scene_wav, str(OUTPUT_DIR), base_name, normalize=req.normalize, export_formats=["wav", "ogg", "mp3"])
    if not ff_res.get("files"):
        return JSONResponse(status_code=500, content={"status": "error", "message": f"FFmpeg falhou: {ff_res.get('errors')}"})

    final_paths = set(ff_res.get("files", {}).values())
    for tmp in intermediates:
        if tmp not in final_paths and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass

    urls = {fmt: f"/output/{Path(p).name}" for fmt, p in ff_res.get("files", {}).items()}
    return {
        "status": "success",
        "version": APP_VERSION,
        "category": "dialogue",
        "duration": round(total, 2),
        "base_name": base_name,
        "files": urls,
        "primary_url": urls.get("wav") or urls.get("ogg"),
        "blueprint": {"lines": blueprint_lines, "segments": asm.get("segments")},
        "ffmpeg_used": ff_res.get("ffmpeg_used", False),
    }


@app.post("/api/mix")
def api_mix(req: MixRequest):
    path_a = OUTPUT_DIR / Path(req.track_a).name
    path_b = OUTPUT_DIR / Path(req.track_b).name
    stamp = f"{int(time.time())}_{uuid.uuid4().hex[:5]}"
    base_name = f"mecha_remix_{stamp}"
    raw_mix = str(OUTPUT_DIR / f"{base_name}_raw.wav")

    res = mix_audio_tracks(str(path_a), str(path_b), raw_mix, vol_a=req.vol_a, vol_b=req.vol_b)
    if not res.get("ok"):
        return JSONResponse(status_code=400, content={"status": "error", "message": res.get("error", "Falha ao mixar")})

    ff_res = optimize_and_export(raw_mix, str(OUTPUT_DIR), base_name, normalize=True, export_formats=["wav", "ogg", "mp3"])
    if os.path.exists(raw_mix):
        try:
            os.remove(raw_mix)
        except OSError:
            pass

    urls = {fmt: f"/output/{Path(p).name}" for fmt, p in ff_res.get("files", {}).items()}
    return {"status": "success", "files": urls, "primary_url": urls.get("wav")}


@app.post("/api/export-godot")
def api_export_godot(req: GodotExportRequest):
    src = OUTPUT_DIR / Path(req.filename).name
    res = export_to_godot_folder(str(src), req.godot_dir)
    if not res.get("ok"):
        return JSONResponse(status_code=400, content={"status": "error", "message": res.get("error")})
    return {"status": "success", "copied_to": res["copied_to"]}


if __name__ == "__main__":
    print(f"Iniciando Mecha-Orchestra Studio {APP_VERSION} em http://127.0.0.1:{PORT}")
    uvicorn.run(app, host="127.0.0.1", port=PORT, reload=False)
