"""Baixa/instala assets locais do bridge neural (NUNCA versionados).

- Mirli (app/servidor HTTP): instalador oficial do GitHub (mirli-ai/soundbox)
  p/ %LOCALAPPDATA%\\Programs\\Mirli\\downloads\\ (instalação é manual/interativa;
  o instalador Windows ainda não é assinado).
- audio.cpp (runtime GGUF): zip Windows dos releases oficiais (0xShug0/audio.cpp)
  p/ %LOCALAPPDATA%\\Programs\\audio.cpp\\<tag>\\, com exe/DLLs expostos em
  ~/.local/bin (PATH). SHA-256 computado e impresso p/ pinar após verificar.

Uso: uv run python fetch_neural_assets.py [--mirli] [--audiocpp]
"""

import argparse
import hashlib
import json
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    print(f"[download] {url}\n        -> {dest}")
    req = urllib.request.Request(url, headers={"User-Agent": "mecha-orchestra-assets/1.0"})
    with urllib.request.urlopen(req, timeout=300) as resp, open(tmp, "wb") as fh:
        while chunk := resp.read(1024 * 1024):
            fh.write(chunk)
    digest = _sha256_file(tmp)
    print(f"[sha256] {digest} ({tmp.stat().st_size} bytes)")
    tmp.replace(dest)
    return dest


def _latest_release(repo: str) -> dict:
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/releases/latest",
        headers={"User-Agent": "mecha-orchestra-assets/1.0", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def install_root() -> Path:
    return Path.home() / "AppData" / "Local" / "Programs"


def fetch_mirli_installer() -> Path:
    release = _latest_release("mirli-ai/soundbox")
    tag = str(release.get("tag_name") or "latest")
    assets = [a for a in release.get("assets") or []
              if str(a.get("name", "")).lower().endswith("-setup.exe")
              or "x64" in str(a.get("name", "")).lower() and str(a.get("name", "")).lower().endswith(".exe")]
    if not assets:
        raise SystemExit(f"asset .exe do Mirli não encontrado no release {tag}: "
                         f"{[a.get('name') for a in release.get('assets') or []]}")
    asset = assets[0]
    dest = install_root() / "Mirli" / "downloads" / str(asset["name"])
    if not dest.exists():
        _download(str(asset["browser_download_url"]), dest)
    else:
        print(f"[ok] instalador já presente: {dest} (sha256 {_sha256_file(dest)})")
    print(f"[manual] rode o instalador (não assinado; SmartScreen pode avisar): {dest}")
    print("[manual] depois inicie o Mirli e baixe os modelos pela UI ou via bridge (POST /api/models/<id>/download).")
    return dest


def fetch_audiocpp() -> Path:
    release = _latest_release("0xShug0/audio.cpp")
    tag = str(release.get("tag_name") or "latest")
    candidates = []
    for asset in release.get("assets") or []:
        name = str(asset.get("name", "")).lower()
        if name.endswith(".zip") and "win" in name:
            score = (0 if "cpu" in name else 1 if "vulkan" in name else 3, name)
            candidates.append((score, asset))
    if not candidates:
        raise SystemExit(f"zip Windows do audio.cpp não encontrado no release {tag}: "
                         f"{[a.get('name') for a in release.get('assets') or []]}")
    candidates.sort(key=lambda item: item[0])
    asset = candidates[0][1]
    root = install_root() / "audio.cpp" / tag
    zip_dest = root / "downloads" / str(asset["name"])
    if not zip_dest.exists():
        _download(str(asset["browser_download_url"]), zip_dest)
    else:
        print(f"[ok] zip já presente: {zip_dest} (sha256 {_sha256_file(zip_dest)})")
    extract_root = root / "extracted"
    with zipfile.ZipFile(zip_dest) as zf:
        zf.extractall(extract_root)
    exes = sorted(extract_root.rglob("audiocpp*.exe"))
    if not exes:
        raise SystemExit(f"nenhum audiocpp*.exe no zip extraído em {extract_root}")
    link_dir = Path.home() / ".local" / "bin"
    link_dir.mkdir(parents=True, exist_ok=True)
    src_dir = exes[0].parent
    for artifact in sorted(src_dir.iterdir()):
        if artifact.is_file() and artifact.suffix.lower() in (".exe", ".dll"):
            shutil.copy2(artifact, link_dir / artifact.name)
    print(f"[link] {len(list(link_dir.glob('audiocpp*')))} binário(s) audiocpp expostos em {link_dir}")
    return exes[0]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="fetch_neural_assets")
    parser.add_argument("--mirli", action="store_true", help="baixa o instalador do Mirli")
    parser.add_argument("--audiocpp", action="store_true", help="baixa/expõe o runtime audio.cpp (Windows)")
    args = parser.parse_args(argv)
    if not (args.mirli or args.audiocpp):
        args.mirli = args.audiocpp = True
    if args.mirli:
        fetch_mirli_installer()
    if args.audiocpp:
        fetch_audiocpp()
    return 0


if __name__ == "__main__":
    sys.exit(main())
