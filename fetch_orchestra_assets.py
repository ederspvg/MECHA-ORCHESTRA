"""Baixa/instala assets locais da Orquestra Virtual (NUNCA versionados):

- sfizz 1.2.3 (win64): renderer SFZ headless -> %LOCALAPPDATA%\\Programs\\sfizz\\1.2.3
- Sonatina Symphonic Orchestra (SSO): clone --depth 1 de peastman/sso
  (CC Sampling Plus 1.0) -> models/orchestra-sso/

Uso: uv run python fetch_orchestra_assets.py [--sfizz] [--sso]
Sem flags: instala os dois (idempotente — pula o que já está presente/verificado).
"""

import argparse
import hashlib
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

SFIZZ_VERSION = "1.2.3"
SFIZZ_URL = f"https://github.com/sfztools/sfizz/releases/download/{SFIZZ_VERSION}/sfizz-{SFIZZ_VERSION}-win64.zip"
SFIZZ_SHA256 = "7431CBE9B7F2E71A9FF4B12FBBE82C766DBF75B1EEDECCA627E7506CB06A9FCC"
SSO_URL = "https://github.com/peastman/sso.git"
SSO_DIR = BASE_DIR / "models" / "orchestra-sso"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(url: str, dest: Path, sha256_expected: str = "") -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    print(f"[download] {url}\n        -> {dest}")
    req = urllib.request.Request(url, headers={"User-Agent": "mecha-orchestra-assets/1.0"})
    with urllib.request.urlopen(req, timeout=180) as resp, open(tmp, "wb") as fh:
        while chunk := resp.read(1024 * 1024):
            fh.write(chunk)
    digest = sha256_file(tmp)
    print(f"[sha256] {digest}")
    if sha256_expected and digest.lower() != sha256_expected.lower():
        tmp.unlink(missing_ok=True)
        raise SystemExit(f"SHA-256 divergiu do pinado ({sha256_expected}); download descartado: {url}")
    tmp.replace(dest)
    return dest


def install_sfizz() -> Path:
    root = Path.home() / "AppData" / "Local" / "Programs" / "sfizz" / SFIZZ_VERSION
    exe = root / "bin" / "Release" / "sfizz_render.exe"
    if exe.exists():
        print(f"[ok] sfizz_render já presente: {exe}")
        return exe
    zip_dest = root / "downloads" / f"sfizz-{SFIZZ_VERSION}-win64.zip"
    if not (zip_dest.exists() and sha256_file(zip_dest).lower() == SFIZZ_SHA256.lower()):
        _download(SFIZZ_URL, zip_dest, SFIZZ_SHA256)
    else:
        print(f"[ok] zip já presente e verificado: {zip_dest}")
    with zipfile.ZipFile(zip_dest) as zf:
        zf.extractall(root)
    proc = subprocess.run([str(exe), "--help"], capture_output=True, text=True, timeout=30)
    first = ((proc.stdout or proc.stderr or "").splitlines() or ["?"])[0]
    print(f"[sfizz_render] {first}")
    return exe


def install_sso() -> Path:
    if (SSO_DIR / ".git").exists():
        print(f"[ok] SSO já clonada: {SSO_DIR}")
        return SSO_DIR
    if SSO_DIR.exists():
        shutil.rmtree(SSO_DIR)
    print(f"[git clone --depth 1] {SSO_URL} -> {SSO_DIR} (~1,3 GB; licença CC Sampling Plus 1.0)")
    proc = subprocess.run(["git", "clone", "--depth", "1", SSO_URL, str(SSO_DIR)])
    if proc.returncode != 0:
        raise SystemExit("git clone da SSO falhou (verifique rede/git).")
    lic = SSO_DIR / "LICENSE"
    if lic.exists():
        print("[licença SSO] " + lic.read_text(encoding="utf-8", errors="replace")[:200].replace("\n", " "))
    return SSO_DIR


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="fetch_orchestra_assets")
    parser.add_argument("--sfizz", action="store_true", help="instala o sfizz_render 1.2.3")
    parser.add_argument("--sso", action="store_true", help="clona a Sonatina Symphonic Orchestra")
    args = parser.parse_args(argv)
    if not (args.sfizz or args.sso):
        args.sfizz = args.sso = True
    if args.sfizz:
        install_sfizz()
    if args.sso:
        install_sso()
    return 0


if __name__ == "__main__":
    sys.exit(main())
