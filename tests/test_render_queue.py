import json
import shutil
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

import render_queue as rq


def _fake_ok(result=None):
    captured = {}

    def fake(cmd, env=None, capture_output=None, text=None, timeout=None):
        captured["env"] = env or {}
        captured["cmd"] = cmd
        result_path = Path(cmd[cmd.index("--result") + 1])
        result_path.write_text(json.dumps(result or {"ok": True, "report": {"x": 1}}), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    return fake, captured


class RenderQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mecha_queue_"))
        self.queue = self.tmp / "render_queue.json"
        self.work = self.tmp / "work"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_enqueue_pause_and_run_fake_worker_with_mode_env(self):
        job = rq.enqueue_job("manifest", {"manifest_path": "x.json"}, mode="noturno_qualidade",
                             queue_path=self.queue)
        self.assertEqual(job["status"], "queued")
        rq.set_paused(True, queue_path=self.queue)
        fake, captured = _fake_ok()
        summary = rq.run_queue(queue_path=self.queue, work_root=self.work, run_subprocess=fake,
                               unload=lambda: True)
        self.assertEqual(summary["processed"], 0)
        self.assertTrue(summary["paused"])
        rq.set_paused(False, queue_path=self.queue)
        summary = rq.run_queue(queue_path=self.queue, work_root=self.work, run_subprocess=fake,
                               unload=lambda: True)
        self.assertEqual(summary["done"], 1)
        self.assertEqual(captured["env"]["OMP_NUM_THREADS"], "6")  # noturno
        after = rq.load_queue(self.queue)["jobs"][0]
        self.assertEqual(after["status"], "done")
        self.assertEqual(after["attempts"], 1)

    def test_failure_reset_and_retry(self):
        rq.enqueue_job("ingest", {}, queue_path=self.queue)

        def failing(cmd, env=None, capture_output=None, text=None, timeout=None):
            result_path = Path(cmd[cmd.index("--result") + 1])
            result_path.write_text(json.dumps({"ok": False, "error": "boom"}), encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom")

        summary = rq.run_queue(queue_path=self.queue, work_root=self.work, run_subprocess=failing,
                               unload=lambda: True)
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(rq.reset_failed(queue_path=self.queue), 1)
        fake, _ = _fake_ok()
        summary = rq.run_queue(queue_path=self.queue, work_root=self.work, run_subprocess=fake,
                               unload=lambda: True)
        self.assertEqual(summary["done"], 1)
        self.assertEqual(rq.load_queue(self.queue)["jobs"][0]["attempts"], 2)

    def test_waiting_quota_reset_not_claimed_until_due(self):
        rq.enqueue_job("ingest", {}, mode="noturno_qualidade", queue_path=self.queue)
        future = (datetime.now(UTC) + timedelta(hours=2)).isoformat(timespec="seconds")
        fake, _ = _fake_ok({"ok": False, "status": "waiting_quota_reset", "next_attempt_at": future})
        summary = rq.run_queue(queue_path=self.queue, work_root=self.work, run_subprocess=fake,
                               unload=lambda: True)
        self.assertEqual(summary["waiting_quota_reset"], 1)
        fake2, _ = _fake_ok()
        summary2 = rq.run_queue(queue_path=self.queue, work_root=self.work, run_subprocess=fake2,
                                unload=lambda: True)
        self.assertEqual(summary2["processed"], 0)  # ainda não venceu

    def test_lock_blocks_second_runner(self):
        with rq.queue_lock(self.queue):
            with self.assertRaises(RuntimeError):
                with rq.queue_lock(self.queue):
                    pass

    def test_real_subprocess_worker_ingest(self):
        rq.enqueue_job("ingest", {}, queue_path=self.queue)
        summary = rq.run_queue(queue_path=self.queue, work_root=self.work, max_jobs=1)
        self.assertEqual(summary["done"], 1)
        job = rq.load_queue(self.queue)["jobs"][0]
        self.assertIn("report", job["result"])


if __name__ == "__main__":
    unittest.main()
