"""Baixa modelos Kokoro-82M v1.0 (Apache-2.0) p/ models/tts/ (gitignored).

Fonte: release model-files-v1.1 do kokoro-onnx (arquivos v1.0).
Vozes pt-BR: pf_dora (F), pm_alex (M), pm_santa (M) — lang_code 'p'/espeak pt-br.
Uso: uv run python fetch_kokoro_assets.py
"""

import hashlib
import sys
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
MODELS_DIR = BASE_DIR / "models" / "tts"
_BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1"

FILES = {
    "kokoro-v1.0.onnx": {"url": f"{_BASE}/kokoro-v1.0.onnx",
                        "sha256": "beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a"},
    "voices-v1.0.bin": {"url": f"{_BASE}/voices-v1.0.bin",
                        "sha256": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"},
}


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
    with urllib.request.urlopen(req, timeout=180) as resp, open(tmp, "wb") as fh:
        while chunk := resp.read(1024 * 1024):
            fh.write(chunk)
    tmp.replace(dest)
    return dest


def fetch_kokoro_assets() -> list[Path]:
    out = []
    for name, entry in FILES.items():
        dest = MODELS_DIR / name
        if not dest.exists():
            _download(entry["url"], dest)
        digest = _sha256_file(dest)
        print(f"[sha256] {name}: {digest} ({dest.stat().st_size} bytes)")
        if entry["sha256"] and digest.lower() != entry["sha256"].lower():
            raise SystemExit(f"SHA-256 divergiu do pinado para {name}")
        out.append(dest)
    return out


if __name__ == "__main__":
    sys.exit(0 if fetch_kokoro_assets() else 1)
