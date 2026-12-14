"""Auditoria acústica de lote renderizado (Épico 6.5) + `audio_manifest.json`.

Uso: uv run python audit_batch.py <mecha_report_*.json> --manifest <manifesto.json>
Decodifica cada item ok/skipped (ogg via FFmpeg quando preciso), aplica o
harness de `tests/acoustic_audit.py` (loop do manifesto) e escreve
`audio_manifest.json` (id -> path/loudness/peak/loop/seed) ao lado do relatório.
Exit 1 se qualquer item falhar na auditoria.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from tests.acoustic_audit import audit_samples


def _decode_to_wav(path: Path, work_dir: Path) -> Path:
    if path.suffix.lower() == ".wav":
        return path
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg ausente para decodificar o item")
    out = work_dir / (path.stem + ".wav")
    proc = subprocess.run(
        [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(path),
         "-ar", "44100", str(out)],
        capture_output=True, text=True, timeout=180)
    if proc.returncode != 0 or not out.exists():
        raise RuntimeError(f"FFmpeg falhou ao decodificar {path.name}: {(proc.stderr or '')[-400:]}")
    return out


def _to_float(data) -> np.ndarray:
    arr = np.asarray(data)
    if arr.dtype == np.int16:
        return arr.astype(float) / 32768.0
    if arr.dtype == np.int32:
        return arr.astype(float) / 2147483648.0
    if arr.dtype == np.uint8:
        return (arr.astype(float) - 128.0) / 128.0
    return arr.astype(float)


def audit_rendered_file(path: str | Path, *, loop: bool = False,
                        work_dir: Path | None = None) -> dict:
    src = Path(path)
    owns_tmp = work_dir is None
    tmp_dir = Path(tempfile.mkdtemp(prefix="mecha_audit_")) if owns_tmp else Path(work_dir)
    try:
        wav_path = _decode_to_wav(src, tmp_dir)
        sr, data = wavfile.read(str(wav_path))
        report = audit_samples(_to_float(data), loop=loop)
        report.update({"path": str(src), "sample_rate": int(sr),
                       "duration_s": round(len(data) / float(sr), 3) if sr else 0.0})
        return report
    finally:
        if owns_tmp:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def build_audio_manifest(report: dict, loop_by_id: dict[str, bool],
                         report_path: str | Path) -> dict:
    report_path = Path(report_path)
    items = []
    for entry in report.get("items") or []:
        if entry.get("status") not in ("ok", "skipped"):
            continue
        raw_path = Path(str(entry.get("path") or ""))
        try:
            rel = raw_path.relative_to(report_path.parent).as_posix()
        except ValueError:
            rel = raw_path.name
        items.append({
            "id": entry.get("id"),
            "type": entry.get("type"),
            "path": rel,
            "duration_s": entry.get("duration_s"),
            "loudness_lufs": entry.get("loudness_lufs"),
            "peak_db": entry.get("peak_db"),
            "loop": bool(loop_by_id.get(str(entry.get("id")), False)),
            "loop_seamless": entry.get("loop_seamless"),
            "seed_used": entry.get("seed_used"),
            "sha256": entry.get("sha256"),
        })
    return {
        "contract_version": 1,
        "generated_from": report_path.name,
        "items": items,
    }


def audit_report(report_path: str | Path, manifest_path: str | Path | None = None) -> dict:
    report_path = Path(report_path)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    loop_by_id: dict[str, bool] = {}
    if manifest_path:
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
        defaults = manifest.get("defaults") or {}
        for item in manifest.get("items") or []:
            itype = str(item.get("type") or "")
            default_loop = (defaults.get(itype) or {}).get("loop", itype in ("music", "ambience"))
            loop_by_id[str(item.get("id"))] = bool(item.get("loop", default_loop))
    results = []
    with tempfile.TemporaryDirectory(prefix="mecha_audit_") as td:
        for entry in report.get("items") or []:
            if entry.get("status") not in ("ok", "skipped"):
                results.append({"id": entry.get("id"), "status": entry.get("status"),
                                "ok": False, "errors": [f"item não renderizado: {entry.get('error')}"]})
                continue
            item_id = str(entry.get("id"))
            try:
                res = audit_rendered_file(entry.get("path"), loop=loop_by_id.get(item_id, False),
                                          work_dir=Path(td))
                res.update({"id": item_id, "status": entry.get("status")})
            except Exception as e:
                res = {"id": item_id, "status": entry.get("status"), "ok": False, "errors": [str(e)]}
            results.append(res)
    audio_manifest = build_audio_manifest(report, loop_by_id, report_path)
    audio_manifest_path = report_path.parent / "audio_manifest.json"
    audio_manifest_path.write_text(
        json.dumps(audio_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    audit_out = {
        "report_path": str(report_path),
        "audio_manifest_path": str(audio_manifest_path),
        "total": len(results),
        "passed": sum(1 for r in results if r.get("ok")),
        "failed": sum(1 for r in results if not r.get("ok")),
        "items": results,
    }
    audit_path = report_path.parent / "audit_report.json"
    audit_path.write_text(json.dumps(audit_out, ensure_ascii=False, indent=2), encoding="utf-8")
    audit_out["audit_report_path"] = str(audit_path)
    return audit_out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="audit_batch")
    parser.add_argument("report", help="caminho do mecha_report_*.json")
    parser.add_argument("--manifest", dest="manifest", default="",
                        help="manifesto (p/ flags de loop por item)")
    args = parser.parse_args(argv)
    result = audit_report(args.report, args.manifest or None)
    print(json.dumps({k: result[k] for k in
                      ("report_path", "audio_manifest_path", "audit_report_path", "total", "passed", "failed")},
                     ensure_ascii=False))
    for item in result["items"]:
        if not item.get("ok"):
            print(f"[FALHA] {item.get('id')}: {'; '.join(item.get('errors') or [])}")
    return 0 if result["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
