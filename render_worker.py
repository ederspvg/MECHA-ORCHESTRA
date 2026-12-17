"""Worker de 1 job da fila persistente (Épico 7.2) — roda em subprocesso isolado.

Uso: python -m render_worker --payload <payload.json> --result <result.json>
Payload: {"kind": "manifest"|"ingest", "payload": {...}, "mode": "...", "job_id": "..."}
Ao terminar, o processo morre e devolve toda a RAM dos modelos ao sistema.
"""

import argparse
import json
import sys
from pathlib import Path


def execute(kind: str, payload: dict) -> dict:
    if kind == "ingest":
        from references_service import ingest_references

        return {"ok": True, "report": ingest_references()}
    if kind == "manifest":
        from mcps.mecha_audio import run_manifest

        manifest_path = str(payload.get("manifest_path") or "")
        if not manifest_path:
            return {"ok": False, "error": "payload manifest sem manifest_path"}
        result = run_manifest(
            manifest_path=manifest_path,
            out_root=payload.get("out_root") or None,
            only=payload.get("only") or None,
            force=bool(payload.get("force", False)),
        )
        failed = int(result.get("failed", 0) or 0)
        return {"ok": failed == 0, "report": result,
                "error": None if failed == 0 else f"{failed} item(ns) falharam no lote"}
    return {"ok": False, "error": f"kind de job desconhecido: {kind!r}"}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="render_worker")
    parser.add_argument("--payload", required=True)
    parser.add_argument("--result", required=True)
    args = parser.parse_args(argv)
    result_path = Path(args.result)
    try:
        doc = json.loads(Path(args.payload).read_text(encoding="utf-8"))
        result = execute(str(doc.get("kind") or ""), doc.get("payload") or {})
    except Exception as e:
        result = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:800]}"}
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False)[:500], file=sys.stderr)
    return 0 if result.get("ok") or result.get("status") == "waiting_quota_reset" else 1


if __name__ == "__main__":
    raise SystemExit(main())
