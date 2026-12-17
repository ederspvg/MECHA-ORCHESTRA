import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import argparse
import json
import uuid

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from audacity_bridge import detect_mod_script_pipe, write_macros
from execution_profiles import mode_status, set_local_mode
from mcps.mecha_audio import (
    WORK_ROOT,
    MechaError,
    compose_from_references,
    download_youtube_reference,
    health_data,
    ingest_references_job,
    load_characters,
    reference_search_hits,
    run_manifest,
    run_selftest_sync,
    validate_manifest_file,
)
from render_queue import (
    enqueue_job,
    load_queue,
    reset_failed,
    run_queue,
    set_paused,
)


def _ndjson(payload: dict) -> None:
    print(json.dumps(payload, ensure_ascii=False), flush=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="mecha_audio_cli", description="MECHA-ORCHESTRA headless (lote/headless)")
    parser.add_argument("--manifest", dest="manifest", default="", help="Caminho do manifest JSON")
    parser.add_argument("--out-root", dest="out_root", default="", help="Raiz de saída (deve estar nas allowed_roots)")
    parser.add_argument("--only", dest="only", default="", help="IDs separados por vírgula (regenera só estes)")
    parser.add_argument("--count", dest="count", type=int, default=0,
                        help="Variantes por item neste lote (1-8; sobrescreve o count do manifesto)")
    parser.add_argument("--force", action="store_true", help="Regenera mesmo com hash igual")
    parser.add_argument("--health", action="store_true", help="Mostra health e sai")
    parser.add_argument("--selftest", action="store_true", help="Roda smoke test ponta a ponta")
    parser.add_argument("--list-voices", action="store_true", help="Lista personagens/vozes")
    parser.add_argument("--ingest-references", action="store_true", help="Ingere REFERÊNCIAS/ (SHA-256+MIR) p/ SQLite RAG")
    parser.add_argument("--references-search", dest="references_search", default="", help="Busca RAG nos schemas indexados")
    parser.add_argument("--top-k", dest="top_k", type=int, default=5, help="Top-K da busca RAG")
    parser.add_argument("--compose-from-references", dest="compose_prompt", default="",
                        help="Planeja manifesto inédito via RAG+Ollama/fallback e imprime o draft")
    parser.add_argument("--export-audacity-macros", dest="audacity_dir", default="",
                        help="Exporta macros Nyquist (.ny) do Audacity p/ o diretório")
    parser.add_argument("--audacity-pipe-check", action="store_true",
                        help="Verifica (sem conectar) o mod-script-pipe do Audacity")
    parser.add_argument("--validate-manifest", dest="validate_manifest", default="",
                        help="Valida manifesto (schema+itens+personagens) sem renderizar")
    parser.add_argument("--execution-mode", dest="execution_mode", default="",
                        help="Fixa o modo local (diurno_rapido|noturno_qualidade|gpu_studio)")
    parser.add_argument("--execution-mode-status", action="store_true",
                        help="Mostra modo efetivo, fonte e executores por tarefa")
    parser.add_argument("--queue-add-manifest", dest="queue_manifest", default="",
                        help="Enfileira um manifesto p/ render noturno/GPU (persistente)")
    parser.add_argument("--queue-only", dest="queue_only", default="",
                        help="IDs do enqueue (separados por vírgula)")
    parser.add_argument("--queue-force", action="store_true", help="Force no enqueue da fila")
    parser.add_argument("--queue-mode", dest="queue_mode", default="", help="Modo do job enfileirado")
    parser.add_argument("--queue-run", action="store_true", help="Executa a fila (subprocesso por job)")
    parser.add_argument("--queue-max-jobs", dest="queue_max_jobs", type=int, default=0,
                        help="Limite de jobs nesta execução da fila (0 = todos)")
    parser.add_argument("--queue-retry-failed", action="store_true", help="Reenfileira jobs falhos antes de rodar")
    parser.add_argument("--queue-list", action="store_true", help="Lista a fila persistente")
    parser.add_argument("--queue-pause", action="store_true", help="Pausa a fila")
    parser.add_argument("--queue-resume", action="store_true", help="Retoma a fila")
    parser.add_argument("--youtube-reference", dest="youtube_reference", default="",
                        help="Baixa referência do YouTube (URL de vídeo/playlist ou termo de busca) p/ REFERÊNCIAS/")
    parser.add_argument("--ref-category", dest="ref_category", default="musicas",
                        choices=["musicas", "falas", "sfx"], help="Subpasta de REFERÊNCIAS/ (default musicas)")
    parser.add_argument("--ref-max-items", dest="ref_max_items", type=int, default=1,
                        help="Máx. itens (playlist/busca) a baixar")
    parser.add_argument("--no-ingest", action="store_true",
                        help="Não ingere no RAG após o download do YouTube")
    parser.add_argument("--ref-max-duration", dest="ref_max_duration", type=float, default=0,
                        help="Teto de duração (s) dos áudios do YouTube (0 = sem teto)")
    parser.add_argument("--cleanup", dest="cleanup", default="keep",
                        choices=["keep", "quarantine", "delete_after_ingest"],
                        help="Limpeza dos MP3s baixados após ingerir (default keep)")
    parser.add_argument("--youtube-autonomous", dest="youtube_autonomous", default="",
                        help="Pedido criativo: Ollama gera queries → baixa → ingere no RAG")
    args = parser.parse_args(argv)

    try:
        if args.health:
            _ndjson({"kind": "health", "health": health_data()})
            _ndjson({"status": "ok", **health_data()})
            return 0

        if args.list_voices:
            chars = load_characters()
            _ndjson({"kind": "voices", "count": len(chars)})
            _ndjson({"status": "ok", "voices": chars, "count": len(chars)})
            return 0

        if args.ingest_references:
            report = ingest_references_job(wait=True)
            _ndjson({"kind": "references_ingest", **report})
            print(json.dumps(report, ensure_ascii=False), flush=True)
            return 0 if report.get("status") == "done" and not report.get("failed") else 2

        if args.references_search:
            hits = reference_search_hits(query=args.references_search, top_k=args.top_k)
            _ndjson({"kind": "references_search", "count": len(hits), "hits": hits})
            print(json.dumps({"status": "ok", "count": len(hits), "hits": hits}, ensure_ascii=False), flush=True)
            return 0

        if args.compose_prompt:
            draft = compose_from_references(prompt=args.compose_prompt, top_k=args.top_k)
            _ndjson({"kind": "compose_draft", **draft})
            print(json.dumps(draft, ensure_ascii=False), flush=True)
            return 0

        if args.audacity_dir:
            written = [str(p) for p in write_macros(args.audacity_dir)]
            _ndjson({"kind": "audacity_macros", "files": written})
            print(json.dumps({"status": "ok", "files": written}, ensure_ascii=False), flush=True)
            return 0

        if args.audacity_pipe_check:
            info = detect_mod_script_pipe()
            _ndjson({"kind": "audacity_pipe", **info})
            print(json.dumps({"status": "ok", **info}, ensure_ascii=False), flush=True)
            return 0

        if args.validate_manifest:
            result = validate_manifest_file(args.validate_manifest)
            _ndjson({"kind": "validate_manifest", **result})
            print(json.dumps(result, ensure_ascii=False), flush=True)
            return 0 if result.get("status") == "ok" else 1

        if args.youtube_autonomous:
            from youtube_refs import autonomous_download

            result = autonomous_download(
                args.youtube_autonomous, category=args.ref_category,
                max_items_per_query=args.ref_max_items,
                max_duration_s=args.ref_max_duration or None,
                no_ingest=args.no_ingest, cleanup=args.cleanup)
            _ndjson({"kind": "youtube_autonomous", **result})
            print(json.dumps({"status": "ok", **result}, ensure_ascii=False), flush=True)
            return 0

        if args.youtube_reference:
            result = download_youtube_reference(
                args.youtube_reference, category=args.ref_category,
                max_items=args.ref_max_items, ingest=not args.no_ingest,
                max_duration_s=args.ref_max_duration or None, cleanup=args.cleanup)
            _ndjson({"kind": "youtube_reference", **result})
            print(json.dumps({"status": "ok", **result}, ensure_ascii=False), flush=True)
            return 0

        if args.execution_mode:
            result = {**set_local_mode(args.execution_mode), "status": mode_status()}
            _ndjson({"kind": "execution_mode_set", **result})
            print(json.dumps(result, ensure_ascii=False), flush=True)
            return 0

        if args.execution_mode_status:
            result = mode_status()
            _ndjson({"kind": "execution_mode", **result})
            print(json.dumps(result, ensure_ascii=False), flush=True)
            return 0

        if args.queue_pause or args.queue_resume:
            queue = set_paused(bool(args.queue_pause))
            _ndjson({"kind": "queue_paused", "paused": queue["paused"]})
            print(json.dumps({"status": "ok", "paused": queue["paused"]}, ensure_ascii=False), flush=True)
            return 0

        if args.queue_list:
            queue = load_queue()
            _ndjson({"kind": "queue_list", **queue})
            print(json.dumps({"status": "ok", **queue}, ensure_ascii=False), flush=True)
            return 0

        if args.queue_manifest:
            only = [s.strip() for s in args.queue_only.split(",") if s.strip()] or None
            job = enqueue_job(
                "manifest",
                {"manifest_path": args.queue_manifest, "only": only, "force": bool(args.queue_force)},
                mode=args.queue_mode or None,
            )
            _ndjson({"kind": "queue_enqueued", "job": job})
            print(json.dumps({"status": "ok", "job": job}, ensure_ascii=False), flush=True)
            return 0

        if args.queue_run:
            if args.queue_retry_failed:
                reset_failed()
            summary = run_queue(max_jobs=args.queue_max_jobs or None)
            _ndjson({"kind": "queue_run", **summary})
            print(json.dumps({"status": "ok", **summary}, ensure_ascii=False), flush=True)
            return 0 if summary["failed"] == 0 else 2

        if args.selftest:
            def _prog(pct, stage):
                _ndjson({"kind": "progress", "progress_pct": pct, "stage": stage})

            result = run_selftest_sync(progress=_prog)
            _ndjson({"kind": "selftest_done", **result})
            _ndjson({"status": "ok", **result})
            return 0 if result.get("ok") else 1

        if not args.manifest:
            parser.error("--manifest é obrigatório (ou use --health/--selftest/--list-voices)")

        only = [s.strip() for s in args.only.split(",") if s.strip()] or None
        job_tag = uuid.uuid4().hex[:12]

        def _cb(ev: dict) -> None:
            _ndjson({"kind": ev.get("kind", "progress"), **ev})

        result = run_manifest(
            manifest_path=args.manifest,
            out_root=args.out_root or None,
            only=only,
            force=bool(args.force),
            work_root=WORK_ROOT / job_tag,
            progress_cb=_cb,
            count_override=args.count or None,
        )
        final = {
            "status": "ok" if result.get("failed", 0) == 0 else ("partial" if result.get("ok", 0) + result.get("skipped", 0) > 0 else "error"),
            "report_path": result.get("report_path"),
            "total": result.get("total", 0),
            "ok": result.get("ok", 0),
            "skipped": result.get("skipped", 0),
            "failed": result.get("failed", 0),
            "items": result.get("items", []),
        }
        _ndjson({"kind": "final", **final})
        print(json.dumps(final, ensure_ascii=False), flush=True)
        if final["failed"] == 0:
            return 0
        if final["ok"] + final["skipped"] > 0:
            return 2
        return 1

    except MechaError as e:
        final = {
            "status": "error",
            "error": e.to_dict(),
            "total": 0, "ok": 0, "skipped": 0, "failed": 0, "items": [],
        }
        _ndjson({"kind": "error", "error": e.to_dict()})
        print(json.dumps(final, ensure_ascii=False), flush=True)
        return 1
    except SystemExit:
        raise
    except Exception as e:
        final = {
            "status": "error",
            "error": {"code": "GENERATION_FAILED", "message": str(e)[:800]},
            "total": 0, "ok": 0, "skipped": 0, "failed": 0, "items": [],
        }
        _ndjson({"kind": "error", "error": final["error"]})
        print(json.dumps(final, ensure_ascii=False), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
