"""Download de referências do YouTube para REFERÊNCIAS/ (uso local, nunca versionado).

Usa yt-dlp (API Python) para baixar apenas o ÁUDIO como MP3 de um vídeo,
de uma playlist (primeiros N itens) ou do primeiro resultado de uma busca.
Depois pode disparar a ingestão MIR incremental (references_service), que
extrai somente schemas matemáticos — os MP3s ficam fora do Git (.gitignore).
"""

from pathlib import Path
from typing import Any

from references_service import DEFAULT_DB_PATH, DEFAULT_JSONL_PATH, DEFAULT_REFS_DIR

REFERENCE_CATEGORIES = ("musicas", "falas", "sfx")


def is_url(value: str) -> bool:
    return (value or "").strip().lower().startswith(("http://", "https://"))


def build_source(url_or_query: str, max_items: int = 1) -> str:
    """Monta a fonte yt-dlp: URL direta, playlist (max_items>1) ou ytsearchN."""
    value = (url_or_query or "").strip()
    if not value:
        raise ValueError("url_or_query vazio")
    n = max(1, int(max_items or 1))
    if is_url(value):
        return value
    return f"ytsearch{n}:{value}"


def download_reference(
    url_or_query: str,
    category: str = "musicas",
    max_items: int = 1,
    refs_dir: Path | None = None,
) -> dict[str, Any]:
    """Baixa áudio(s) p/ REFERÊNCIAS/<category>/ como MP3. Retorna metadados."""
    cat = (category or "musicas").strip().lower()
    if cat not in REFERENCE_CATEGORIES:
        raise ValueError(f"category inválida: {category!r} (use {REFERENCE_CATEGORIES})")
    source = build_source(url_or_query, max_items)

    try:
        import yt_dlp
    except ImportError as e:
        raise RuntimeError("yt-dlp não instalado (rode: uv add yt-dlp ou pip install yt-dlp)") from e

    base = Path(refs_dir) if refs_dir else DEFAULT_REFS_DIR
    target_dir = base / cat
    target_dir.mkdir(parents=True, exist_ok=True)

    opts: dict[str, Any] = {
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": str(target_dir / "%(title).120B [%(id)s].%(ext)s"),
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }],
        "quiet": True,
        "no_warnings": True,
        "restrictfilenames": False,
    }
    n = max(1, int(max_items or 1))
    if is_url(source):
        if n > 1 or "list=" in source:
            opts["playlist_items"] = f"1:{n}"
        else:
            opts["noplaylist"] = True

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(source, download=True)

    entries: list[dict[str, Any]] = []
    if isinstance(info, dict) and isinstance(info.get("entries"), list):
        entries = [e for e in info["entries"] if isinstance(e, dict)]
    elif isinstance(info, dict):
        entries = [info]

    files: list[dict[str, Any]] = []
    for e in entries:
        fp = None
        for rd in (e.get("requested_downloads") or []):
            if rd.get("filepath"):
                fp = rd["filepath"]
                break
        if not fp:
            # Post-processor troca a extensão para .mp3 no mesmo caminho base
            base_fp = e.get("filepath") or ""
            if base_fp:
                fp = str(Path(base_fp).with_suffix(".mp3"))
        p = Path(fp) if fp else None
        files.append({
            "path": str(p) if p else None,
            "exists": bool(p and p.exists()),
            "title": e.get("title"),
            "id": e.get("id"),
            "duration_s": e.get("duration"),
            "uploader": e.get("uploader") or e.get("channel"),
            "webpage_url": e.get("webpage_url"),
        })

    return {
        "source": source,
        "category": cat,
        "target_dir": str(target_dir),
        "files": files,
        "count": len([f for f in files if f["exists"]]),
    }


# ---------------------------------------------------------------------------
# Épico 7.4: filtros de metadados, orquestrador c/ limpeza e modo autônomo
# ---------------------------------------------------------------------------

CLEANUP_MODES = ("keep", "quarantine", "delete_after_ingest")


def filter_candidates(entries: list[dict], max_duration_s: float | None = None,
                      exclude_live: bool = True) -> list[dict]:
    """Filtra metadados do yt-dlp: duração máxima, sem lives, itens válidos."""
    out: list[dict] = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        if exclude_live and (entry.get("is_live") or str(entry.get("live_status") or "") == "is_live"):
            continue
        duration = entry.get("duration")
        try:
            duration_f = float(duration) if duration is not None else None
        except (TypeError, ValueError):
            duration_f = None
        if max_duration_s and duration_f is not None and duration_f > float(max_duration_s):
            continue
        url = entry.get("webpage_url") or entry.get("url") or ""
        if not url and entry.get("id"):
            url = f"https://www.youtube.com/watch?v={entry['id']}"
        if not url:
            continue
        out.append({
            "id": entry.get("id"), "title": entry.get("title"), "url": url,
            "duration_s": duration_f, "uploader": entry.get("uploader") or entry.get("channel"),
        })
    return out


def probe_search(query: str, max_items: int = 5, max_duration_s: float | None = None,
                 refs_dir: Path | None = None) -> list[dict]:
    """Pesquisa via ytsearch SEM baixar; devolve candidatos filtrados (metadados)."""
    del refs_dir  # probe não escreve em disco (parâmetro reservado p/ simetria)
    try:
        import yt_dlp
    except ImportError as e:
        raise RuntimeError("yt-dlp não instalado (rode: uv add yt-dlp)") from e
    n = max(1, int(max_items or 1))
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "extract_flat": "in_playlist"}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{max(n * 2, n)}:{query}", download=False)
    entries = info.get("entries") if isinstance(info, dict) else None
    return filter_candidates(list(entries or []), max_duration_s=max_duration_s)[:n]


def _probe_one(url: str) -> dict:
    import yt_dlp

    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True}) as ydl:
        info = ydl.extract_info(url, download=False)
    candidates = filter_candidates([info] if isinstance(info, dict) else [])
    return candidates[0] if candidates else {}


def _apply_cleanup(files: list[Path], mode: str, refs_dir: Path) -> list[dict]:
    actions: list[dict] = []
    if mode == "keep":
        return [{"file": str(p), "action": "kept"} for p in files]
    if mode == "quarantine":
        from datetime import datetime

        qdir = refs_dir / "_quarantine" / datetime.now().strftime("%Y%m%d_%H%M%S")
        qdir.mkdir(parents=True, exist_ok=True)
        for path in files:
            dest = qdir / path.name
            suffix = 1
            while dest.exists():
                dest = qdir / f"{path.stem}_{suffix}{path.suffix}"
                suffix += 1
            path.replace(dest)
            actions.append({"file": str(path), "action": "quarantined", "to": str(dest)})
        return actions
    # delete_after_ingest
    for path in files:
        try:
            path.unlink(missing_ok=True)
            actions.append({"file": str(path), "action": "deleted_after_ingest"})
        except OSError as e:
            actions.append({"file": str(path), "action": "delete_failed", "error": str(e)})
    return actions


def download_and_ingest(
    url_or_query: str,
    category: str = "musicas",
    max_items: int = 1,
    max_duration_s: float | None = None,
    no_ingest: bool = False,
    cleanup: str = "keep",
    refs_dir: Path | None = None,
    db_path: Path | None = None,
    jsonl_path: Path | None = None,
) -> dict:
    """Baixa (c/ filtros) + ingere no RAG + limpeza opcional dos MP3s baixados."""
    if cleanup not in CLEANUP_MODES:
        raise ValueError(f"cleanup inválido: {cleanup!r} (use {list(CLEANUP_MODES)})")
    base = Path(refs_dir) if refs_dir else DEFAULT_REFS_DIR
    files: list[Path] = []
    downloads: list[dict] = []
    if max_duration_s and not is_url(url_or_query):
        for cand in probe_search(url_or_query, max_items=max_items, max_duration_s=max_duration_s):
            result = download_reference(cand["url"], category=category, max_items=1, refs_dir=base)
            downloads.append(result)
            files.extend(Path(f["path"]) for f in result["files"] if f.get("path") and f.get("exists"))
    elif max_duration_s and is_url(url_or_query):
        probe = _probe_one(url_or_query)
        if probe and probe.get("duration_s") is not None and float(probe["duration_s"]) > float(max_duration_s):
            raise ValueError(f"áudio acima do teto de duração ({max_duration_s}s): {probe.get('duration_s')}s")
        result = download_reference(url_or_query, category=category, max_items=max_items, refs_dir=base)
        downloads.append(result)
        files.extend(Path(f["path"]) for f in result["files"] if f.get("path") and f.get("exists"))
    else:
        result = download_reference(url_or_query, category=category, max_items=max_items, refs_dir=base)
        downloads.append(result)
        files.extend(Path(f["path"]) for f in result["files"] if f.get("path") and f.get("exists"))

    ingest_report = None
    ingest_error = None
    cleanup_actions: list[dict] = []
    if not no_ingest:
        try:
            from references_service import ingest_references

            kwargs = {}
            if db_path is not None:
                kwargs["db_path"] = Path(db_path)
            if jsonl_path is not None:
                kwargs["jsonl_path"] = Path(jsonl_path)
            ingest_report = ingest_references(refs_dir=base, **kwargs)
        except Exception as e:
            ingest_error = str(e)[:800]
        else:
            cleanup_actions = _apply_cleanup(files, cleanup, base)
    else:
        cleanup_actions = [{"file": str(p), "action": "kept (no_ingest)"} for p in files]
    return {
        "downloads": downloads,
        "downloaded_files": [str(p) for p in files],
        "ingest": ingest_report,
        "ingest_error": ingest_error,
        "cleanup": {"mode": cleanup, "actions": cleanup_actions},
    }


def autonomous_download(
    prompt: str,
    category: str = "musicas",
    queries_count: int = 3,
    max_items_per_query: int = 1,
    max_duration_s: float | None = None,
    no_ingest: bool = False,
    cleanup: str = "keep",
    refs_dir: Path | None = None,
    db_path: Path | None = None,
    jsonl_path: Path | None = None,
) -> dict:
    """Pedido criativo -> queries do Ollama -> download+ingestão por query (1.7.4.1)."""
    from ollama_bridge import plan_youtube_queries
    from references_service import category_counts

    base = Path(refs_dir) if refs_dir else DEFAULT_REFS_DIR
    plan = plan_youtube_queries(prompt, category=category, count=queries_count)
    counts = category_counts(db_path=db_path or DEFAULT_DB_PATH,
                             jsonl_path=jsonl_path or DEFAULT_JSONL_PATH)
    folder_map = {"musicas": "music", "falas": "voice", "sfx": "sfx"}
    gap = int(counts.get(folder_map.get(category, "music"), 0) or 0) < 3
    queries = list(plan.get("queries") or [])
    if gap and prompt.strip() and prompt.strip() not in queries:
        queries.append(prompt.strip())
    reports: list[dict] = []
    errors: list[dict] = []
    for query in queries:
        try:
            reports.append({
                "query": query,
                **download_and_ingest(query, category=category, max_items=max_items_per_query,
                                      max_duration_s=max_duration_s, no_ingest=no_ingest,
                                      cleanup=cleanup, refs_dir=base,
                                      db_path=db_path, jsonl_path=jsonl_path),
            })
        except Exception as e:
            errors.append({"query": query, "error": str(e)[:500]})
    return {
        "prompt": prompt,
        "category": category,
        "plan": plan,
        "rag_gap_category": gap,
        "rag_counts": counts,
        "reports": reports,
        "errors": errors,
        "downloaded": sum(len(r.get("downloads") or []) for r in reports),
    }
