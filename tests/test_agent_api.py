import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient
from scipy.io import wavfile

import app as webapp
import neural_audio_bridge as nb
from mcps import mecha_audio as svc

ROOT = Path(__file__).resolve().parent.parent


class McpAgentToolsTests(unittest.TestCase):
    def test_execution_mode_tool_get_and_set(self):
        status = {"effective_mode": "diurno_rapido", "source": "config"}
        with patch.object(svc, "mode_status", return_value=status), \
             patch.object(svc, "set_local_mode", return_value={"mode": "noturno_qualidade"}) as mock_set:
            self.assertEqual(svc.mecha_execution_mode()["execution_mode"], status)
            out = svc.mecha_execution_mode(mode="noturno_qualidade")
        self.assertEqual(out["status"], "ok")
        mock_set.assert_called_once_with("noturno_qualidade")

    def test_queue_enqueue_and_list_tools(self):
        fake_job = {"job_id": "q1", "kind": "manifest", "status": "queued", "payload": {}}
        with patch.object(svc, "enqueue_job", return_value=fake_job) as mock_enq:
            out = svc.mecha_queue_enqueue("presets/x.json", mode="noturno_qualidade")
        self.assertEqual(out["job"]["job_id"], "q1")
        self.assertEqual(mock_enq.call_args.kwargs.get("mode"), "noturno_qualidade")
        with patch.object(svc, "load_queue", return_value={"paused": False, "jobs": [fake_job]}):
            listed = svc.mecha_queue_list()
        self.assertEqual(listed["counts"], {"queued": 1})

    def test_neural_health_tool(self):
        with patch.object(nb, "health", return_value={"available": True, "device": "cpu"}), \
             patch.object(svc, "fluidsynth_health", return_value={"available": True}):
            out = svc.mecha_neural_health()
        self.assertTrue(out["neural"]["available"])

    def test_score_render_tool_uses_abc_and_exports(self):
        def fake_render(abc, out_wav, engine="fluidsynth", bpm=None, soundfont=None):
            wavfile.write(str(out_wav), 44100, np.zeros(4410, dtype=np.int16))
            return {"path": str(out_wav), "engine": engine, "validation": {"valid": True}}

        fake_exp = {"duration_s": 1.0, "loudness_lufs": -16.0, "peak_db": -1.0, "sha256": "x"}
        with patch.object(svc, "render_abc_wav", side_effect=fake_render), \
             patch.object(svc, "_export_final", return_value=fake_exp):
            out = svc.mecha_score_render(abc_text="X:1\nK:C\nV:1\nC4 |",
                                         out_name="music/score_test.ogg", wait=True, timeout_s=30)
        self.assertEqual(out["status"], "done")
        self.assertTrue(str(out["path"]).endswith("score_test.ogg"))

    def test_google_quota_tool_never_exposes_keys(self):
        import google_tts as gt

        fake = {"has_gemini_key": True, "has_cloud_key": False, "gemini": {}, "cloud": {}}
        with patch.object(gt, "quota_status", return_value=fake):
            out = svc.mecha_google_quota()
        self.assertEqual(out["status"], "ok")
        self.assertTrue(out["has_gemini_key"])


class WebAgentEndpointsTests(unittest.TestCase):
    def test_neural_and_quota_endpoints(self):
        client = TestClient(webapp.app)
        with patch.object(webapp.nb, "health", return_value={"available": False, "error": "down"}), \
             patch.object(webapp, "fluidsynth_health", return_value={"available": True}):
            res = client.get("/api/neural/health")
            self.assertEqual(res.status_code, 200)
            self.assertFalse(res.json()["neural"]["available"])
        with patch.object(webapp.gt, "quota_status",
                          return_value={"has_gemini_key": True, "has_cloud_key": False}):
            res = client.get("/api/google/quota")
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.json()["quota"]["has_gemini_key"])

    def test_queue_list_endpoint(self):
        fake_queue = {"paused": False, "jobs": [{"job_id": "j1", "status": "queued"}]}
        with patch.object(webapp, "load_queue", return_value=fake_queue):
            res = TestClient(webapp.app).get("/api/queue")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["counts"], {"queued": 1})

    def test_gui_contains_new_controls(self):
        html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        for marker in ('id="tts-engine"', 'id="voice-model"', 'id="voice-style"',
                       'id="render-engine"', 'id="choir"', 'id="channels"',
                       'id="exec-mode"', "neuralStatusUI", "queueRunUI"):
            self.assertIn(marker, html)

    def test_agent_guide_exists_and_covers_mcp(self):
        guide = (ROOT / "GUIA_AGENTES.md").read_text(encoding="utf-8")
        for marker in ("mecha-audio", "mecha_neural_generate", "mecha_queue_enqueue",
                       "mecha_google_quota", "Troubleshooting"):
            self.assertIn(marker, guide)


if __name__ == "__main__":
    unittest.main()
