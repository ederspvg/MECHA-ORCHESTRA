"""Download de referências do YouTube para REFERÊNCIAS/ (uso local, nunca versionado).

Usa yt-dlp (API Python) para baixar apenas o ÁUDIO como MP3 de um vídeo,
de uma playlist (primeiros N itens) ou do primeiro resultado de uma busca.
Depois pode disparar a ingestão MIR incremental (references_service), que
extrai somente schemas matemáticos — os MP3s ficam fora do Git (.gitignore).
"""

from pathlib import Path
from typing import Any

from references_service import DEFAULT_REFS_DIR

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
