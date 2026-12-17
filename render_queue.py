"""Fila persistente de render (Épico 7.2): jobs sobrevivem a pausa/falha/restart.

Arquivo único `output/render_queue.json` (atômico via tmp+replace). Um runner
por vez (lock file com pid/idade). Cada job pesado roda em **subprocesso
isolado** (`render_worker.py`) com as threads do modo no ambiente — ao sair,
o processo leva embora os modelos carregados e devolve a RAM ao sistema.
"""

import json
import os
import subprocess
import sys
import time
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from execution_profiles import profile_for, resolve_mode, thread_env_for_mode

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_QUEUE_PATH = BASE_DIR / "output" / "render_queue.json"
CLAIMABLE = ("queued", "waiting_quota_reset")


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds")


def load_queue(queue_path: Path = DEFAULT_QUEUE_PATH) -> dict:
    try:
        data = json.loads(queue_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("jobs"), list):
            return {"version": 1, "paused": bool(data.get("paused")), "jobs": data["jobs"]}
    except Exception:
        pass
    return {"version": 1, "paused": False, "jobs": []}


def save_queue(queue: dict, queue_path: Path = DEFAULT_QUEUE_PATH) -> None:
    queue_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = queue_path.with_suffix(".tmp.json")
    tmp.write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(queue_path)


@contextmanager
def queue_lock(queue_path: Path = DEFAULT_QUEUE_PATH, stale_after_s: float = 6 * 3600):
    lock_path = queue_path.with_suffix(".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    acquired = False
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, f"{os.getpid()} {_iso(_now())}".encode())
        os.close(fd)
        acquired = True
    except FileExistsError:
        try:
            age = time.time() - lock_path.stat().st_mtime
        except FileNotFoundError:
            age = stale_after_s + 1
        if age <= stale_after_s:
            raise RuntimeError(f"render_queue já em execução (lock < {stale_after_s:.0f}s): {lock_path}")
        lock_path.unlink(missing_ok=True)
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, f"{os.getpid()} {_iso(_now())}".encode())
        os.close(fd)
        acquired = True
    try:
        yield lock_path
    finally:
        if acquired:
            try:
                lock_path.unlink(missing_ok=True)
            except FileNotFoundError:
                pass


def enqueue_job(kind: str, payload: dict, mode: str | None = None,
                queue_path: Path = DEFAULT_QUEUE_PATH) -> dict:
    resolved_mode, source = resolve_mode(mode)
    job = {
        "job_id": uuid.uuid4().hex[:16],
        "kind": kind,
        "payload": payload,
        "mode": resolved_mode,
        "mode_source": source,
        "status": "queued",
        "attempts": 0,
        "created_at": _iso(_now()),
        "started_at": None,
        "finished_at": None,
        "next_attempt_at": None,
        "last_error": None,
        "result": None,
    }
    queue = load_queue(queue_path)
    queue["jobs"].append(job)
    save_queue(queue, queue_path)
    return job


def set_paused(paused: bool, queue_path: Path = DEFAULT_QUEUE_PATH) -> dict:
    queue = load_queue(queue_path)
    queue["paused"] = bool(paused)
    save_queue(queue, queue_path)
    return queue


def reset_failed(queue_path: Path = DEFAULT_QUEUE_PATH) -> int:
    queue = load_queue(queue_path)
    count = 0
    for job in queue["jobs"]:
        if job["status"] == "failed":
            job.update(status="queued", last_error=None, finished_at=None)
            count += 1
    if count:
        save_queue(queue, queue_path)
    return count


def unload_ollama(timeout_s: float = 30.0) -> bool:
    """Descarrega o modelo Ollama da RAM (`keep_alive: 0`) antes de job neural pesado."""
    try:
        from ollama_bridge import resolve_ollama_model

        model = resolve_ollama_model()
        body = json.dumps({"model": model, "prompt": "", "keep_alive": 0}).encode("utf-8")
        req = urllib.request.Request(
            "http://127.0.0.1:11434/api/generate", data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def _next_claimable(queue: dict) -> dict | None:
    now = _now()
    for job in queue["jobs"]:
        if job["status"] == "queued":
            return job
        if job["status"] == "waiting_quota_reset":
            nxt = job.get("next_attempt_at")
            try:
                if nxt and datetime.fromisoformat(nxt) <= now:
                    return job
            except ValueError:
                return job
    return None


def _run_one(job: dict, queue_path: Path, work_root: Path,
             run_subprocess=subprocess.run) -> dict:
    payload_path = work_root / f"payload_{job['job_id']}.json"
    result_path = work_root / f"result_{job['job_id']}.json"
    work_root.mkdir(parents=True, exist_ok=True)
    payload_path.write_text(json.dumps(
        {"kind": job["kind"], "payload": job.get("payload") or {}, "mode": job.get("mode"),
         "job_id": job["job_id"]}, ensure_ascii=False), encoding="utf-8")
    env = dict(os.environ)
    env.update(thread_env_for_mode(job.get("mode") or "diurno_rapido"))
    env["PYTHONPATH"] = str(BASE_DIR) + os.pathsep + env.get("PYTHONPATH", "")
    timeout_s = float((job.get("payload") or {}).get("timeout_s", 7200))
    cmd = [sys.executable, "-m", "render_worker", "--payload", str(payload_path),
           "--result", str(result_path)]
    proc = run_subprocess(cmd, env=env, capture_output=True, text=True, timeout=timeout_s)
    result: dict[str, Any] = {}
    if result_path.exists():
        try:
            result = json.loads(result_path.read_text(encoding="utf-8"))
        except Exception:
            result = {}
    return {"exit_code": proc.returncode, "result": result,
            "stderr_tail": (proc.stderr or "")[-800:]}


def run_queue(queue_path: Path = DEFAULT_QUEUE_PATH, max_jobs: int | None = None,
              work_root: Path | None = None, run_subprocess=subprocess.run,
              unload=unload_ollama) -> dict:
    work_root = Path(work_root) if work_root else queue_path.parent / "_queue_work"
    summary = {"processed": 0, "done": 0, "failed": 0, "waiting_quota_reset": 0, "paused": False}
    with queue_lock(queue_path):
        while True:
            if max_jobs is not None and summary["processed"] >= int(max_jobs):
                break
            queue = load_queue(queue_path)
            if queue.get("paused"):
                summary["paused"] = True
                break
            job = _next_claimable(queue)
            if job is None:
                break
            profile = profile_for(job.get("mode") or "diurno_rapido")
            if profile["ollama_unload_before_neural"]:
                unload()
            job.update(status="running", attempts=int(job.get("attempts", 0)) + 1,
                       started_at=_iso(_now()))
            save_queue(queue, queue_path)
            summary["processed"] += 1
            try:
                outcome = _run_one(job, queue_path, work_root, run_subprocess=run_subprocess)
            except Exception as e:
                outcome = {"exit_code": 1, "result": {}, "stderr_tail": str(e)}
            result = outcome.get("result") or {}
            queue = load_queue(queue_path)
            current = next((j for j in queue["jobs"] if j["job_id"] == job["job_id"]), job)
            current["finished_at"] = _iso(_now())
            if result.get("status") == "waiting_quota_reset":
                current["status"] = "waiting_quota_reset"
                current["next_attempt_at"] = result.get("next_attempt_at") or _iso(
                    _now() + timedelta(hours=1))
                current["result"] = result
                summary["waiting_quota_reset"] += 1
            elif outcome.get("exit_code") == 0 and result.get("ok", True):
                current["status"] = "done"
                current["result"] = result
                current["last_error"] = None
                summary["done"] += 1
            else:
                current["status"] = "failed"
                current["last_error"] = result.get("error") or outcome.get("stderr_tail") or "worker falhou"
                summary["failed"] += 1
            save_queue(queue, queue_path)
    return summary
