"""Baixa/instala assets locais (NUNCA versionados): binário FluidSynth + SoundFont.

- FluidSynth: zip oficial pinado (v2.6.4) verificado por SHA-256 publicado; extrai
  para %LOCALAPPDATA%\\Programs\\FluidSynth e expõe exe/DLLs em ~/.local/bin (PATH).
- SoundFont: MuseScore_General.sf2 (MIT, ver MuseScore_General_License.md) p/
  soundfonts/; SHA-256 computado e pinado abaixo após o 1º download verificado.

Uso: uv run python fetch_fluidsynth_assets.py [--fluidsynth] [--soundfont]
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
SOUNDFONTS_DIR = BASE_DIR / "soundfonts"

FLUIDSYNTH_VERSION = "2.6.4"
FLUIDSYNTH_URL = (f"https://github.com/FluidSynth/fluidsynth/releases/download/"
                  f"v{FLUIDSYNTH_VERSION}/fluidsynth-v{FLUIDSYNTH_VERSION}-win10-x64-cpp11.zip")
FLUIDSYNTH_SHA256 = "c61d0a5df1228b67efed6d7265ca51075153f6d7edb5d38bbb5fc4b806282ac4"

SF2_NAME = "MuseScore_General.sf2"
SF2_URL = "https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/MuseScore_General.sf2"
SF2_LICENSE_URL = "https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/MuseScore_General_License.md"
SF2_SHA256 = "ee51d2c4b1525e70f19a45909c4fd7a2e26d91d115fa89dbf5a6bc413d8b9bf3"  # pinado no 1º download verificado (215.614.036 bytes)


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
    downloaded = 0
    with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as fh:
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            fh.write(chunk)
            downloaded += len(chunk)
            if downloaded % (16 * 1024 * 1024) < 1024 * 1024:
                print(f"  {downloaded / (1024 * 1024):.0f} MiB ...", flush=True)
    digest = sha256_file(tmp)
    print(f"[sha256] {digest} ({downloaded} bytes)")
    if sha256_expected and digest.lower() != sha256_expected.lower():
        tmp.unlink(missing_ok=True)
        raise SystemExit(f"SHA-256 divergiu do pinado ({sha256_expected}); download descartado: {url}")
    tmp.replace(dest)
    return dest


def install_dir() -> Path:
    return Path.home() / "AppData" / "Local" / "Programs" / "FluidSynth"


def link_dir() -> Path:
    path = Path.home() / ".local" / "bin"
    path.mkdir(parents=True, exist_ok=True)
    return path


def install_fluidsynth() -> Path:
    root = install_dir()
    zip_dest = root / "downloads" / f"fluidsynth-v{FLUIDSYNTH_VERSION}-win10-x64-cpp11.zip"
    if not (zip_dest.exists() and sha256_file(zip_dest).lower() == FLUIDSYNTH_SHA256):
        _download(FLUIDSYNTH_URL, zip_dest, FLUIDSYNTH_SHA256)
    else:
        print(f"[ok] zip já presente e verificado: {zip_dest}")
    extract_root = root / f"v{FLUIDSYNTH_VERSION}"
    with zipfile.ZipFile(zip_dest) as zf:
        zf.extractall(extract_root)
    bin_src = next(extract_root.rglob("fluidsynth.exe")).parent
    target = link_dir()
    for artifact in sorted(bin_src.iterdir()):
        if artifact.suffix.lower() in (".exe", ".dll"):
            shutil.copy2(artifact, target / artifact.name)
            print(f"[link] {target / artifact.name}")
    proc = subprocess.run([str(target / "fluidsynth.exe"), "--version"],
                          capture_output=True, text=True, timeout=30)
    print("[version]", (proc.stdout or proc.stderr).splitlines()[0] if (proc.stdout or proc.stderr) else "?")
    return target / "fluidsynth.exe"


def install_soundfont() -> Path:
    dest = SOUNDFONTS_DIR / SF2_NAME
    if dest.exists() and SF2_SHA256 and sha256_file(dest).lower() == SF2_SHA256.lower():
        print(f"[ok] SoundFont já presente e verificado: {dest}")
    elif dest.exists() and not SF2_SHA256:
        print(f"[ok] SoundFont presente (sem pin ainda): {dest}")
    else:
        _download(SF2_URL, dest, SF2_SHA256)
        print(f"[pin] SHA-256 de {SF2_NAME}: {sha256_file(dest)} (preencher SF2_SHA256 no script)")
    license_dest = SOUNDFONTS_DIR / "MuseScore_General_License.md"
    if not license_dest.exists():
        try:
            _download(SF2_LICENSE_URL, license_dest)
        except Exception as e:
            print(f"[aviso] licença não baixada: {e}")
    return dest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="fetch_fluidsynth_assets")
    parser.add_argument("--fluidsynth", action="store_true", help="baixa/instala o binário FluidSynth")
    parser.add_argument("--soundfont", action="store_true", help="baixa o MuseScore_General.sf2")
    args = parser.parse_args(argv)
    if not (args.fluidsynth or args.soundfont):
        args.fluidsynth = args.soundfont = True
    if args.fluidsynth:
        install_fluidsynth()
    if args.soundfont:
        install_soundfont()
    return 0


if __name__ == "__main__":
    sys.exit(main())
