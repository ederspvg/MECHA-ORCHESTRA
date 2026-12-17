"""Biblioteca de referências anti-plágio (Épico 6.1): MIR -> SQLite/FTS5 + cosseno.

Lê arquivos locais de REFERÊNCIAS/, extrai apenas schemas matemáticos abstratos
(nunca copia áudio), cataloga em `data/reference_library.sqlite` (gitignored,
reconstruível) com snapshot portátil em `reference_library/schemas_catalog.jsonl`.
"""

import hashlib
import json
import math
import re
import sqlite3
import warnings
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

BASE_DIR = Path(__file__).resolve().parent


def _default_refs_dir() -> Path:
    # A pasta canônica versionada chama-se "REFERÊNCIAS" (com acento); o alias
    # ASCII "REFERENCIAS" só é usado se for o único existente (máquinas antigas).
    accented = BASE_DIR / "REFERÊNCIAS"
    if accented.exists():
        return accented
    ascii_dir = BASE_DIR / "REFERENCIAS"
    return ascii_dir if ascii_dir.exists() else accented


DEFAULT_REFS_DIR = _default_refs_dir()
DEFAULT_DB_PATH = BASE_DIR / "data" / "reference_library.sqlite"
DEFAULT_JSONL_PATH = BASE_DIR / "reference_library" / "schemas_catalog.jsonl"

SCHEMA_VERSION = 1
AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aiff", ".aif"}
FOLDER_CATEGORY = {"musicas": "music", "falas": "voice", "sfx": "sfx"}

_MAJOR_PROFILE = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
_MINOR_PROFILE = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
_NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def _r(value, ndigits=4):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    return round(v, ndigits)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def feature_vector(schema: dict) -> list[float]:
    """Vetor acústico determinístico (18 dims, L2-normalizado) p/ busca por cosseno."""
    hist = list(schema.get("pitch_class_hist") or [0.0] * 12)
    hist = (hist + [0.0] * 12)[:12]

    def clip(v, hi):
        return float(min(max(float(v or 0.0), 0.0), hi))

    vec = [
        clip((schema.get("bpm") or 0) / 200.0, 1.5),
        clip((schema.get("onset_density") or 0) / 10.0, 1.5),
        clip((schema.get("spectral_centroid_hz") or 0) / 8000.0, 1.5),
        clip(schema.get("sub_bass_ratio") or 0, 1.0),
        clip(schema.get("hpss_harmonic_ratio") or 0, 1.0),
        clip(((schema.get("rms_dbfs") or -60.0) + 60.0) / 60.0, 1.0),
    ] + [clip(h, 1.0) for h in hist]
    arr = np.asarray(vec, dtype=float)
    norm = float(np.linalg.norm(arr))
    return (arr / norm if norm > 0 else arr).tolist()


def _estimate_key(pitch_hist) -> str | None:
    hist = np.asarray(pitch_hist, dtype=float)
    if hist.shape != (12,) or hist.sum() <= 0:
        return None
    best, best_corr = None, -2.0
    for mode, profile in (("major", _MAJOR_PROFILE), ("minor", _MINOR_PROFILE)):
        prof = np.asarray(profile, dtype=float)
        for shift in range(12):
            rotated = np.roll(prof, shift)
            corr = float(np.corrcoef(hist, rotated)[0, 1])
            if corr > best_corr:
                best_corr, best = corr, f"{_NOTE_NAMES[shift]} {mode}"
    return best


def _read_tags(path: Path) -> dict:
    tags = {}
    try:
        import mutagen

        audio = mutagen.File(path, easy=True)
        if audio:
            for key in ("title", "artist", "genre"):
                values = audio.get(key)
                if values:
                    tags[key] = str(values[0])
    except Exception:
        tags = {}
    return tags


def _taxonomy(category: str, feats: dict, tags: dict) -> dict:
    bpm = feats.get("bpm") or 0
    sub = feats.get("sub_bass_ratio") or 0
    centroid = feats.get("spectral_centroid_hz") or 0
    if category == "voice":
        return {"genero": "spoken", "estilo": "speech", "clima": "neutro",
                "instrumentos_inferidos": []}
    if category == "sfx":
        return {"genero": "sfx", "estilo": "efeito", "clima": "neutro",
                "instrumentos_inferidos": []}
    if bpm and bpm < 70:
        clima, genero = "calmo", "ambient"
    elif sub > 0.35:
        clima, genero = "sombrio", "dark"
    elif bpm >= 120:
        clima, genero = "energico", "driving"
    else:
        clima, genero = "tenso", "mid-tempo"
    estilo = "bright" if centroid > 3000 else "warm/low-end" if sub > 0.3 else "balanced"
    return {"genero": tags.get("genre") or genero, "estilo": estilo, "clima": clima,
            "instrumentos_inferidos": []}


def _voice_profile(f0_median) -> str:
    if not f0_median:
        return "unknown"
    if f0_median < 100:
        return "masc_grossa"
    if f0_median < 170:
        return "masc_normal"
    if f0_median < 240:
        return "fem_normal"
    return "fem_jovem"


def extract_mir(path: Path, category: str, rel_path: str) -> dict:
    """Extrai o schema matemático (somente números) de um arquivo de áudio local."""
    import librosa
    import soundfile as sf

    info = sf.info(str(path))
    full_duration = float(info.frames / info.samplerate) if info.samplerate else 0.0
    excerpt_s = min(60.0, full_duration) if full_duration > 0 else 60.0
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        # MIR sobre um trecho inicial de até 60 s (arquivos longos/compilações
        # não travam a ingestão); duration_s do schema continua sendo o total real.
        y, sr = librosa.load(str(path), sr=22050, mono=True, offset=0.0, duration=excerpt_s)
        if y.size < 2048:
            raise ValueError("áudio curto demais para análise MIR")
        duration = float(len(y) / sr)

        tempo_arr = librosa.feature.tempo(y=y, sr=sr)
        bpm = _r(float(tempo_arr[0]), 2) if len(tempo_arr) else None
        onset_times = librosa.onset.onset_detect(y=y, sr=sr, units="time")
        onset_density = _r(len(onset_times) / duration if duration else 0.0)
        chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
        pitch_hist = np.mean(chroma, axis=1)
        total = float(pitch_hist.sum())
        pitch_hist = (pitch_hist / total if total > 0 else pitch_hist).tolist()

        seq = np.argmax(chroma, axis=0)
        markov = np.zeros((12, 12), dtype=float)
        for a, b in zip(seq[:-1], seq[1:], strict=False):
            markov[int(a), int(b)] += 1.0
        row_sums = markov.sum(axis=1, keepdims=True)
        markov = np.divide(markov, row_sums, out=np.zeros_like(markov), where=row_sums > 0)

        spec = librosa.stft(y)
        harmonic, percussive = librosa.decompose.hpss(spec)
        h_energy = float(np.sum(np.abs(harmonic) ** 2))
        p_energy = float(np.sum(np.abs(percussive) ** 2))
        denom = h_energy + p_energy
        harm_ratio = h_energy / denom if denom > 0 else 0.0

        mag2 = np.abs(spec) ** 2
        freqs = librosa.fft_frequencies(sr=sr)
        sub_ratio = float(mag2[freqs <= 60].sum() / mag2.sum()) if mag2.sum() > 0 else 0.0
        centroid = float(np.mean(librosa.feature.spectral_centroid(S=np.abs(spec), sr=sr)))
        mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=13)

        frame_rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=512)[0]
        hop = 512
        peak_frame = int(np.argmax(frame_rms)) if frame_rms.size else 0
        peak_val = float(frame_rms[peak_frame]) if frame_rms.size else 0.0
        attack_s = peak_frame * hop / sr
        above = np.where(frame_rms > 0.1 * peak_val)[0] if peak_val > 0 else np.array([])
        release_s = float((len(frame_rms) - 1 - above[-1]) * hop / sr) if above.size else 0.0
        sustain = float(np.median(frame_rms) / peak_val) if peak_val > 0 else 0.0

        f0_median = None
        if category == "voice":
            try:
                f0 = librosa.yin(y, fmin=50, fmax=1000, sr=sr)
                f0_median = _r(float(np.median(f0)), 1)
            except Exception:
                f0_median = None

    rms = float(np.sqrt(np.mean(y**2))) if y.size else 0.0
    peak = float(np.max(np.abs(y))) if y.size else 0.0
    tags = _read_tags(path)
    feats = {
        "bpm": bpm,
        "spectral_centroid_hz": _r(centroid, 1) or 0.0,
        "sub_bass_ratio": _r(sub_ratio),
    }
    tax = _taxonomy(category, feats, tags)
    schema = {
        "schema_version": SCHEMA_VERSION,
        "content_sha256": sha256_file(path),
        "categoria": category,
        "rel_path": rel_path,
        "ext": path.suffix.lower().lstrip("."),
        "duration_s": _r(full_duration, 3),
        "mir_excerpt_s": _r(duration, 3),
        "sample_rate": int(info.samplerate),
        "channels": int(info.channels),
        "bpm": bpm,
        "onset_density": onset_density,
        "key_scale": _estimate_key(pitch_hist),
        "pitch_class_hist": [ _r(v) or 0.0 for v in pitch_hist ],
        "chord_markov_matrix": [[_r(v) or 0.0 for v in row] for row in markov.tolist()],
        "hpss_harmonic_ratio": _r(harm_ratio),
        "hpss_percussive_ratio": _r(1.0 - harm_ratio),
        "spectral_centroid_hz": feats["spectral_centroid_hz"],
        "sub_bass_ratio": feats["sub_bass_ratio"],
        "mfcc_summary": [_r(v) for v in np.mean(mfcc, axis=1).tolist()],
        "mfcc_std": [_r(v) for v in np.std(mfcc, axis=1).tolist()],
        "adsr_envelope": {
            "attack_s": _r(attack_s, 3),
            "sustain_level": _r(sustain),
            "release_s": _r(release_s, 3),
        },
        "rms_dbfs": _r(20 * np.log10(rms), 2) if rms > 0 else -120.0,
        "peak_dbfs": _r(20 * np.log10(peak), 2) if peak > 0 else -120.0,
        "genero": tax["genero"],
        "estilo": tax["estilo"],
        "clima": tax["clima"],
        "instrumentos_inferidos": tax["instrumentos_inferidos"],
        "voz_perfil": _voice_profile(f0_median) if category == "voice" else None,
        "pitch_median_hz": f0_median,
        "tags": tags,
        "indexed_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    schema["embedding_vec"] = feature_vector(schema)
    return schema


# --------------------------------------------------------------------------- SQLite

def connect_db(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schemas ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " content_sha256 TEXT UNIQUE NOT NULL,"
        " categoria TEXT, rel_path TEXT,"
        " schema_json TEXT NOT NULL, embedding_vec TEXT,"
        " indexed_at TEXT)"
    )
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS schemas_fts "
        "USING fts5(schema_id, rel_path, search_text)"
    )
    conn.commit()
    return conn


def _fts_supported(conn) -> bool:
    try:
        conn.execute("SELECT count(*) FROM schemas_fts LIMIT 1").fetchone()
        return True
    except sqlite3.Error:
        return False


def upsert_schema(conn, schema: dict) -> None:
    vec = schema.get("embedding_vec") or feature_vector(schema)
    schema["embedding_vec"] = vec
    search_text = " ".join(str(x) for x in [
        schema.get("rel_path", ""), schema.get("categoria", ""), schema.get("genero", ""),
        schema.get("estilo", ""), schema.get("clima", ""), schema.get("key_scale") or "",
        " ".join(schema.get("instrumentos_inferidos") or []),
        " ".join(str(v) for v in (schema.get("tags") or {}).values()),
    ])
    conn.execute(
        "INSERT INTO schemas (content_sha256, categoria, rel_path, schema_json, embedding_vec, indexed_at)"
        " VALUES (?, ?, ?, ?, ?, ?)"
        " ON CONFLICT(content_sha256) DO UPDATE SET categoria=excluded.categoria,"
        " rel_path=excluded.rel_path, schema_json=excluded.schema_json,"
        " embedding_vec=excluded.embedding_vec, indexed_at=excluded.indexed_at",
        (schema["content_sha256"], schema.get("categoria"), schema.get("rel_path"),
         json.dumps(schema, ensure_ascii=False), json.dumps(vec),
         schema.get("indexed_at") or datetime.now(UTC).isoformat(timespec="seconds")),
    )
    row = conn.execute("SELECT id FROM schemas WHERE content_sha256=?",
                       (schema["content_sha256"],)).fetchone()
    schema_id = row[0]
    if _fts_supported(conn):
        conn.execute("DELETE FROM schemas_fts WHERE schema_id=?", (str(schema_id),))
        conn.execute("INSERT INTO schemas_fts (schema_id, rel_path, search_text) VALUES (?, ?, ?)",
                     (str(schema_id), schema.get("rel_path", ""), search_text))
    conn.commit()


def load_jsonl(jsonl_path: Path = DEFAULT_JSONL_PATH) -> tuple[list[dict], list[str]]:
    schemas, errors = [], []
    if not jsonl_path.exists():
        return schemas, errors
    for i, line in enumerate(jsonl_path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
            if not obj.get("content_sha256"):
                raise ValueError("sem content_sha256")
            schemas.append(obj)
        except Exception as e:
            errors.append(f"linha {i}: {e}")
    return schemas, errors


def export_jsonl(conn, jsonl_path: Path = DEFAULT_JSONL_PATH) -> int:
    rows = conn.execute("SELECT schema_json FROM schemas ORDER BY rel_path").fetchall()
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = jsonl_path.with_suffix(".jsonl.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(json.loads(row[0]), ensure_ascii=False) + "\n")
    tmp.replace(jsonl_path)
    return len(rows)


def rebuild_from_jsonl(db_path: Path = DEFAULT_DB_PATH,
                       jsonl_path: Path = DEFAULT_JSONL_PATH) -> dict:
    schemas, errors = load_jsonl(jsonl_path)
    conn = connect_db(db_path)
    try:
        conn.execute("DELETE FROM schemas")
        if _fts_supported(conn):
            conn.execute("DELETE FROM schemas_fts")
        conn.commit()
        for schema in schemas:
            upsert_schema(conn, schema)
        count = conn.execute("SELECT count(*) FROM schemas").fetchone()[0]
    finally:
        conn.close()
    return {"rebuilt": count, "errors": errors}


def ensure_store(db_path: Path = DEFAULT_DB_PATH,
                 jsonl_path: Path = DEFAULT_JSONL_PATH) -> int:
    """Garante o SQLite: reconstrói do .jsonl se ausente/desatualizado (contagem)."""
    conn = connect_db(db_path)
    try:
        count = conn.execute("SELECT count(*) FROM schemas").fetchone()[0]
    finally:
        conn.close()
    schemas, _ = load_jsonl(jsonl_path)
    if schemas and count != len(schemas):
        rebuild_from_jsonl(db_path, jsonl_path)
        count = len(schemas)
    return count


def _fts_query(text: str) -> str:
    terms = re.findall(r"[\wÀ-ÿ]+", text or "")
    return " OR ".join(f'"{t}"' for t in terms)


def search_references(query: str = "", top_k: int = 5, category: str | None = None,
                      target: dict | None = None,
                      db_path: Path = DEFAULT_DB_PATH,
                      jsonl_path: Path = DEFAULT_JSONL_PATH) -> list[dict]:
    """RAG v1: FTS5 (texto) + cosseno NumPy (vetor acústico de `target`), Top-K."""
    ensure_store(db_path, jsonl_path)
    conn = connect_db(db_path)
    try:
        rows = conn.execute("SELECT schema_json, embedding_vec FROM schemas").fetchall()
        schemas = [json.loads(r[0]) for r in rows]
        if category:
            schemas = [s for s in schemas if s.get("categoria") == category]
        fts_rank: dict[str, int] = {}
        fts_query = _fts_query(query)
        if fts_query and _fts_supported(conn):
            try:
                fts_rows = conn.execute(
                    "SELECT schema_id, rank FROM schemas_fts WHERE schemas_fts MATCH ? ORDER BY rank",
                    (fts_query,),
                ).fetchall()
                id_to_hash = {}
                for r in conn.execute("SELECT id, content_sha256 FROM schemas").fetchall():
                    id_to_hash[str(r[0])] = r[1]
                for fh in fts_rows:
                    h = id_to_hash.get(str(fh[0]))
                    if h:
                        fts_rank[h] = len(fts_rank)
            except sqlite3.Error:
                fts_rank = {}
    finally:
        conn.close()

    target_vec = np.asarray(feature_vector(target), dtype=float) if target else None
    scored = []
    for schema in schemas:
        score = 0.0
        if target_vec is not None:
            vec = np.asarray(schema.get("embedding_vec") or feature_vector(schema), dtype=float)
            score += float(np.dot(target_vec, vec))
        if query:
            rank = fts_rank.get(schema.get("content_sha256"))
            if rank is None and target_vec is None:
                continue
            if rank is not None:
                score += 1.0 / (1.0 + rank)
        scored.append({"score": round(score, 6), "schema": schema})
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[: max(1, int(top_k))]


def schema_summary(schema: dict) -> dict:
    """Resumo leve de um schema p/ API/MCP (sem matrizes/MFCC completos)."""
    keys = (
        "content_sha256", "categoria", "rel_path", "duration_s", "bpm", "key_scale",
        "onset_density", "spectral_centroid_hz", "sub_bass_ratio", "hpss_harmonic_ratio",
        "rms_dbfs", "peak_dbfs", "genero", "estilo", "clima", "voz_perfil",
    )
    return {k: schema.get(k) for k in keys}


def references_count(db_path: Path = DEFAULT_DB_PATH,
                     jsonl_path: Path = DEFAULT_JSONL_PATH) -> int:
    try:
        return ensure_store(db_path, jsonl_path)
    except Exception:
        return 0


def category_counts(db_path: Path = DEFAULT_DB_PATH,
                    jsonl_path: Path = DEFAULT_JSONL_PATH) -> dict[str, int]:
    """Contagem de schemas por categoria (music/voice/sfx) — lacunas p/ busca autônoma."""
    schemas, _ = load_jsonl(jsonl_path)
    if not schemas:
        try:
            ensure_store(db_path, jsonl_path)
            conn = connect_db(db_path)
            try:
                rows = conn.execute(
                    "SELECT categoria, count(*) FROM schemas GROUP BY categoria").fetchall()
                return {str(r[0]): int(r[1]) for r in rows}
            finally:
                conn.close()
        except Exception:
            return {}
    counts: dict[str, int] = {}
    for schema in schemas:
        cat = str(schema.get("categoria") or "music")
        counts[cat] = counts.get(cat, 0) + 1
    return counts


# --------------------------------------------------------------------------- Ingestão

def iter_reference_files(refs_dir: Path = DEFAULT_REFS_DIR):
    for folder, category in FOLDER_CATEGORY.items():
        base = refs_dir / folder
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            if path.is_file() and path.suffix.lower() in AUDIO_EXTS:
                yield path, category


def ingest_references(refs_dir: Path = DEFAULT_REFS_DIR,
                      db_path: Path = DEFAULT_DB_PATH,
                      jsonl_path: Path = DEFAULT_JSONL_PATH) -> dict:
    """Ingestão incremental SHA-256: pula hashes já indexados, isola erro por arquivo."""
    ensure_store(db_path, jsonl_path)
    conn = connect_db(db_path)
    known = {r[0] for r in conn.execute("SELECT content_sha256 FROM schemas").fetchall()}
    conn.close()
    report = {"scanned": 0, "ingested": 0, "skipped": 0, "failed": 0, "errors": []}
    for path, category in iter_reference_files(refs_dir):
        rel_path = f"{refs_dir.name}/{path.relative_to(refs_dir).as_posix()}"
        report["scanned"] += 1
        digest = sha256_file(path)
        if digest in known:
            report["skipped"] += 1
            continue
        try:
            schema = extract_mir(path, category, rel_path)
            conn = connect_db(db_path)
            try:
                upsert_schema(conn, schema)
            finally:
                conn.close()
            known.add(digest)
            report["ingested"] += 1
        except Exception as e:  # erro isolado por arquivo não derruba a ingestão
            report["failed"] += 1
            report["errors"].append({"file": rel_path, "error": str(e)})
    conn = connect_db(db_path)
    try:
        exported = export_jsonl(conn, jsonl_path)
    finally:
        conn.close()
    report["catalog_size"] = exported
    return report
