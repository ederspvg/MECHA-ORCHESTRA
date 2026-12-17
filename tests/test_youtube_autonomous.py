import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import app as webapp
import ollama_bridge as ob
import references_service as refs_svc
import youtube_refs as yr


class YoutubeFilterTests(unittest.TestCase):
    def test_filter_candidates_duration_and_live(self):
        entries = [
            {"id": "a", "title": "curto", "duration": 120, "webpage_url": "https://youtu.be/a"},
            {"id": "b", "title": "longo", "duration": 3600, "webpage_url": "https://youtu.be/b"},
            {"id": "c", "title": "live", "duration": 300, "is_live": True, "webpage_url": "https://youtu.be/c"},
            {"id": "d", "title": "sem duracao", "webpage_url": "https://youtu.be/d"},
        ]
        out = yr.filter_candidates(entries, max_duration_s=600)
        self.assertEqual([c["id"] for c in out], ["a", "d"])

    def test_plan_queries_fallback_deterministic(self):
        with patch.object(ob, "get_available_models", return_value=[]):
            plan = ob.plan_youtube_queries("synthwave sombrio", count=3)
        self.assertEqual(plan["source"], "fallback")
        self.assertIn("synthwave sombrio", plan["queries"][0])


class DownloadAndIngestCleanupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mecha_yt_"))
        self.refs = self.tmp / "REFERENCIAS"
        self.target = self.refs / "musicas"
        self.target.mkdir(parents=True)
        self.audio = self.target / "faixa.mp3"
        self.audio.write_bytes(b"fake-mp3")
        self.download_result = {
            "source": "x", "category": "musicas", "target_dir": str(self.target),
            "files": [{"path": str(self.audio), "exists": True, "title": "faixa", "id": "x"}],
            "count": 1,
        }

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, cleanup):
        with patch.object(yr, "download_reference", return_value=dict(self.download_result)), \
             patch.object(yr, "ingest_references",
                          return_value={"ingested": 1, "skipped": 0, "failed": 0}) \
             if hasattr(yr, "ingest_references") else \
             patch("references_service.ingest_references",
                   return_value={"ingested": 1, "skipped": 0, "failed": 0}):
            return yr.download_and_ingest("https://youtu.be/x", cleanup=cleanup, refs_dir=self.refs)

    def test_cleanup_keep(self):
        out = self._run("keep")
        self.assertTrue(self.audio.exists())
        self.assertEqual(out["cleanup"]["actions"][0]["action"], "kept")

    def test_cleanup_quarantine(self):
        out = self._run("quarantine")
        self.assertFalse(self.audio.exists())
        quarantined = list((self.refs / "_quarantine").rglob("faixa.mp3"))
        self.assertEqual(len(quarantined), 1)
        self.assertEqual(out["cleanup"]["actions"][0]["action"], "quarantined")

    def test_cleanup_delete_after_ingest(self):
        out = self._run("delete_after_ingest")
        self.assertFalse(self.audio.exists())
        self.assertEqual(out["cleanup"]["actions"][0]["action"], "deleted_after_ingest")

    def test_autonomous_gap_and_reports(self):
        fake_download = {"downloads": [self.download_result], "downloaded_files": [str(self.audio)],
                         "ingest": {"ingested": 1}, "ingest_error": None, "cleanup": {"mode": "keep", "actions": []}}
        with patch.object(ob, "get_available_models", return_value=[]), \
             patch.object(yr, "download_and_ingest", return_value=fake_download) as mock_dl, \
             patch.object(refs_svc, "category_counts", return_value={}):
            out = yr.autonomous_download("tempestade na floresta", category="sfx",
                                         refs_dir=self.refs)
        self.assertTrue(out["rag_gap_category"])
        self.assertGreaterEqual(len(out["reports"]), 1)
        self.assertGreaterEqual(mock_dl.call_count, 1)


class WebYoutubeUploadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mecha_upload_"))
        self.refs = self.tmp / "REFERENCIAS"
        for sub in ("musicas", "falas", "sfx"):
            (self.refs / sub).mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _wait_job(self, client, job_id):
        import time

        job = {}
        for _ in range(100):
            job = client.get(f"/api/references/jobs/{job_id}").json()["job"]
            if job["status"] in ("done", "error"):
                break
            time.sleep(0.05)
        return job

    def test_youtube_endpoint_job(self):
        fake = {"downloads": [], "ingest": {"ingested": 1}}
        with patch.object(webapp, "download_and_ingest", return_value=fake):
            client = TestClient(webapp.app)
            res = client.post("/api/references/youtube", json={
                "url_or_query": "https://youtu.be/x", "category": "musicas", "cleanup": "keep"})
            self.assertEqual(res.status_code, 202)
            job = self._wait_job(client, res.json()["job"]["job_id"])
        self.assertEqual(job["status"], "done")

    def test_upload_saves_and_dedupes_by_hash(self):
        fake_ingest = {"scanned": 1, "ingested": 1, "skipped": 0, "failed": 0, "errors": [], "catalog_size": 1}
        with patch.object(refs_svc, "DEFAULT_REFS_DIR", self.refs), \
             patch.object(webapp, "ingest_references", return_value=fake_ingest):
            client = TestClient(webapp.app)
            payload = {"files": ("tema.mp3", b"fake-audio-bytes", "audio/mpeg")}
            res = client.post("/api/references/upload", files=payload, data={"category": "musicas"})
            self.assertEqual(res.status_code, 202)
            saved = res.json()["saved"]
            self.assertEqual(len(saved), 1)
            self.assertTrue((self.refs / "musicas" / "tema.mp3").exists())
            job = self._wait_job(client, res.json()["job"]["job_id"])
            self.assertEqual(job["status"], "done")
            # mesmo conteúdo de novo -> duplicado por hash (e job de ingestão pode já existir)
            res2 = client.post("/api/references/upload", files=payload, data={"category": "musicas"})
            self.assertEqual(len(res2.json()["skipped"]), 1)


if __name__ == "__main__":
    unittest.main()
