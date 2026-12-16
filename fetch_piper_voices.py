"""Baixa vozes Piper (.onnx + .onnx.json) p/ models/tts/ (gitignored, uso local).

Catálogo verificado no spike 6.3.1 (HuggingFace rhasspy/piper-voices):
licenças por cadeia de dataset/base — ver campo "license". O pacote
`piper-tts` 1.9.1 é GPL-3.0-or-later (não MIT; ver UPDATE).
Uso: uv run python fetch_piper_voices.py pt_BR-cadu-medium [--list]
"""

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
MODELS_DIR = BASE_DIR / "models" / "tts"
_HF = "https://huggingface.co/rhasspy/piper-voices/resolve/main"

VOICE_CATALOG: dict[str, dict] = {
    "pt_BR-cadu-medium": {
        "url": f"{_HF}/pt/pt_BR/cadu/medium/pt_BR-cadu-medium.onnx", "lang": "pt-BR",
        "size_bytes": 63221984, "license": "dataset CC0 + base rdh CC0",
        "sha256": "d5a662e3f606d5a49dd29ba9ce90c304ae45dd9543f8b0c773bcb0de282499de",
    },
    "pt_BR-faber-medium": {
        "url": f"{_HF}/pt/pt_BR/faber/medium/pt_BR-faber-medium.onnx", "lang": "pt-BR",
        "size_bytes": 63221984, "license": "dataset CC0 + base hifi_tts_92 CC-BY-4.0",
        "sha256": "75e913eb463db0b6ac7ddf68d3e4c9ac19ace36dc3b710a81039b448352b8ffc",
    },
    "pt_BR-jeff-medium": {
        "url": f"{_HF}/pt/pt_BR/jeff/medium/pt_BR-jeff-medium.onnx", "lang": "pt-BR",
        "size_bytes": 63221984, "license": "dataset CC0 + base rdh CC0",
        "sha256": "82ddcdb01a0342f078bd89ce2815eda27185818d15e15f06fb9a72ac3bce94e1",
    },
    "en_US-joe-medium": {
        "url": f"{_HF}/en/en_US/joe/medium/en_US-joe-medium.onnx", "lang": "en-US",
        "size_bytes": 63221984, "license": "dataset CC0 + base rdh CC0",
        "sha256": "",
    },
    "en_US-kathleen-medium": {
        "url": f"{_HF}/en/en_US/kathleen/medium/en_US-kathleen-medium.onnx", "lang": "en-US",
        "size_bytes": 63221984, "license": "dataset CC0 + base hifi_tts_92 CC-BY-4.0",
        "sha256": "",
    },
    "fr_FR-siwis-medium": {
        "url": f"{_HF}/fr/fr_FR/siwis/medium/fr_FR-siwis-medium.onnx", "lang": "fr-FR",
        "size_bytes": 63221984, "license": "SIWIS CC-BY-4.0 + base hifi_tts_92 CC-BY-4.0",
        "sha256": "",
    },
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


def fetch_voice(name: str) -> Path:
    if name not in VOICE_CATALOG:
        raise SystemExit(f"Voz fora do catálogo: {name}. Disponíveis: {sorted(VOICE_CATALOG)}")
    entry = VOICE_CATALOG[name]
    dest = MODELS_DIR / f"{name}.onnx"
    if not dest.exists():
        _download(entry["url"], dest)
    else:
        print(f"[ok] já presente: {dest}")
    config_dest = MODELS_DIR / f"{name}.onnx.json"
    if not config_dest.exists():
        _download(entry["url"] + ".json", config_dest)
    digest = _sha256_file(dest)
    print(f"[sha256] {name}: {digest} ({dest.stat().st_size} bytes; licença: {entry['license']})")
    if entry["sha256"] and digest.lower() != entry["sha256"].lower():
        raise SystemExit(f"SHA-256 divergiu do pinado para {name}")
    return dest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="fetch_piper_voices")
    parser.add_argument("voices", nargs="*", help="nomes do catálogo (ex.: pt_BR-cadu-medium)")
    parser.add_argument("--list", action="store_true", help="lista o catálogo e sai")
    args = parser.parse_args(argv)
    if args.list or not args.voices:
        for name, entry in VOICE_CATALOG.items():
            present = (MODELS_DIR / f"{name}.onnx").exists()
            print(f"{name} [{entry['lang']}] {entry['size_bytes']}B licença={entry['license']} presente={present}")
        return 0
    for name in args.voices:
        fetch_voice(name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
