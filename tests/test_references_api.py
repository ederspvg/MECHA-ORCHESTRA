import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app as webapp
from mcps import mecha_audio as svc
from mcps.mecha_audio_cli import main as cli_main

FAKE_SCHEMA = {
    "content_sha256": "abc123", "categoria": "music", "rel_path": "REFERENCIAS/musicas/x.wav",
    "duration_s": 12.0, "bpm": 90.0, "key_scale": "A minor", "onset_density": 2.0,
    "spectral_centroid_hz": 1200.0, "sub_bass_ratio": 0.2, "hpss_harmonic_ratio": 0.6,
    "rms_dbfs": -18.0, "peak_dbfs": -2.0, "genero": "ambient", "estilo": "warm",
    "clima": "calmo", "voz_perfil": None, "chord_markov_matrix": [[0.0]], "mfcc_summary": [0.0],
}


class ReferencesApiTests(unittest.TestCase):
    def test_mcp_ingest_job_wrapper(self):
        report = {"scanned": 2, "ingested": 1, "skipped": 1, "failed": 0, "errors": [], "catalog_size": 1}
        with patch.object(svc, "ingest_references", return_value=report):
            out = svc.ingest_references_job(wait=True, timeout_s=10)
        self.assertEqual(out["status"], "done")
        self.assertEqual(out["ingested"], 1)

    def test_mcp_search_hits_are_summarised(self):
        with patch.object(svc, "search_references",
                          return_value=[{"score": 0.5, "schema": FAKE_SCHEMA}]):
            hits = svc.reference_search_hits(query="x", top_k=3)
        self.assertEqual(hits[0]["rel_path"], "REFERENCIAS/musicas/x.wav")
        self.assertNotIn("chord_markov_matrix", hits[0])

    def test_cli_search_empty_catalog_returns_zero(self):
        self.assertEqual(cli_main(["--references-search", "zzz-sem-resultado", "--top-k", "2"]), 0)

    def test_web_ingest_job_and_search(self):
        report = {"scanned": 1, "ingested": 1, "skipped": 0, "failed": 0, "errors": [], "catalog_size": 1}
        with patch.object(webapp, "ingest_references", return_value=report), \
             patch.object(webapp, "search_references",
                          return_value=[{"score": 0.9, "schema": FAKE_SCHEMA}]):
            client = TestClient(webapp.app)
            res = client.post("/api/references/ingest")
            self.assertEqual(res.status_code, 202)
            job_id = res.json()["job"]["job_id"]
            job = {}
            for _ in range(100):
                job = client.get(f"/api/references/jobs/{job_id}").json()["job"]
                if job["status"] in ("done", "error"):
                    break
                time.sleep(0.05)
            self.assertEqual(job["status"], "done")
            self.assertEqual(job["result"]["ingested"], 1)
            search = client.get("/api/references/search", params={"q": "x"})
            self.assertEqual(search.status_code, 200)
            self.assertEqual(search.json()["hits"][0]["key_scale"], "A minor")
            self.assertEqual(client.get("/api/references/jobs/inexistente").status_code, 404)


if __name__ == "__main__":
    unittest.main()
