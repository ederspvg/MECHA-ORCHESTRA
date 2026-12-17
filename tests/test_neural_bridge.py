import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import neural_audio_bridge as nb


def _fake_request_factory(responses):
    calls = []

    def fake(method, path, body=None, timeout_s=60.0):
        calls.append({"method": method, "path": path, "body": body})
        status, payload = responses.pop(0)
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        return status, raw, {}

    return fake, calls


class NeuralBridgeLicenseTests(unittest.TestCase):
    def test_green_allowed_yellow_needs_confirmation_red_blocked(self):
        self.assertTrue(nb.check_license("ace-step-1.5-turbo", commercial=True)["allowed"])
        self.assertFalse(nb.check_license("stable-audio-3-sfx", commercial=True)["allowed"])
        self.assertTrue(nb.check_license("stable-audio-3-sfx", commercial=True, confirmed=True)["allowed"])
        self.assertFalse(nb.check_license("midashenglm-gen", commercial=True, confirmed=True)["allowed"])
        self.assertFalse(nb.check_license("midashenglm-gen")["allowed"])  # desconhecida = vermelho
        self.assertTrue(nb.ensure_license("midashenglm-gen", allow_noncommercial_test=True)["allowed"])

    def test_unknown_model_is_red(self):
        info = nb.check_license("modelo-inventado")
        self.assertEqual(info["class"], "vermelho")
        with self.assertRaises(nb.LicenseBlockedError):
            nb.ensure_license("modelo-inventado", commercial=True)

    def test_server_report_overrides_local_class(self):
        info = nb.check_license("stable-audio-3-sfx", commercial=True, server_commercial="yes")
        self.assertTrue(info["allowed"])


class NeuralBridgeHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mecha_bridge_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_generate_polls_job_and_downloads(self):
        responses = [
            (200, [{"id": "audiocpp-stable-audio-3-sfx", "license": {"commercial": "conditional"}}]),
            (202, {"job_id": "job1"}),
            (200, {"id": "job1", "status": "running"}),
            (200, {"id": "job1", "status": "done", "result": {"sounds": ["sound1"]}}),
            (200, b"RIFFfake-wav-bytes"),
        ]
        fake, calls = _fake_request_factory(responses)
        out = self.tmp / "sfx.wav"
        with patch.object(nb, "_request", side_effect=fake), \
             patch.object(nb.time, "sleep", return_value=None):
            result = nb.generate("porta batendo", out, model_key="stable-audio-3-sfx",
                                 duration_s=3, commercial=True, confirmed=True,
                                 poll_interval_s=0.01)
        self.assertEqual(result["sound_id"], "sound1")
        self.assertEqual(out.read_bytes(), b"RIFFfake-wav-bytes")
        self.assertTrue(any(c["path"] == "/api/generate" for c in calls))

    def test_generate_license_block_happens_before_http_generate(self):
        responses = [(200, [{"id": "audiocpp-stable-audio-3-sfx",
                             "license": {"commercial": "conditional"}}])]
        fake, calls = _fake_request_factory(responses)
        with patch.object(nb, "_request", side_effect=fake):
            with self.assertRaises(nb.LicenseBlockedError):
                nb.generate("x", self.tmp / "x.wav", model_key="stable-audio-3-sfx", commercial=True)
        self.assertFalse(any(c["path"] == "/api/generate" for c in calls))

    def test_download_model_polls_job(self):
        responses = [
            (200, [{"id": "audiocpp-ace-step", "license": {"commercial": "yes"}}]),
            (202, {"job_id": "dl1"}),
            (200, {"id": "dl1", "status": "done", "result": {}}),
        ]
        fake, calls = _fake_request_factory(responses)
        with patch.object(nb, "_request", side_effect=fake), \
             patch.object(nb.time, "sleep", return_value=None):
            out = nb.download_model("ace-step-1.5-turbo", poll_interval_s=0.01)
        self.assertEqual(out["model_id"], "audiocpp-ace-step")
        self.assertTrue(any("/download" in c["path"] for c in calls))

    def test_health_unavailable_is_structured(self):
        def boom(method, path, body=None, timeout_s=60.0):
            raise ConnectionError("refused")

        with patch.object(nb, "_request", side_effect=boom):
            health = nb.health()
        self.assertFalse(health["available"])
        self.assertIn("inacessível", health["error"])

    def test_speak_polls_and_downloads(self):
        responses = [
            (200, [{"id": "audiocpp-qwen3-tts", "license": {"commercial": "yes"}}]),
            (202, {"job_id": "job9"}),
            (200, {"id": "job9", "status": "done", "result": {"sounds": ["snd9"]}}),
            (200, b"RIFFvoice"),
        ]
        fake, calls = _fake_request_factory(responses)
        out = self.tmp / "fala.wav"
        with patch.object(nb, "_request", side_effect=fake), \
             patch.object(nb.time, "sleep", return_value=None):
            result = nb.speak("Olá, serra.", out, model_key="qwen3-tts", poll_interval_s=0.01)
        self.assertEqual(result["sound_id"], "snd9")
        self.assertTrue(any(c["path"] == "/api/speak" for c in calls))


if __name__ == "__main__":
    unittest.main()
