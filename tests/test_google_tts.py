import base64
import io
import json
import os
import shutil
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import numpy as np
from scipy.io import wavfile

import google_tts as gt
import quota_manager as qm
import tts_engine as te


def _wav_bytes(seconds=0.5, sr=24000, freq=220.0):
    buf = io.BytesIO()
    t = np.arange(int(sr * seconds)) / sr
    wavfile.write(buf, sr, (0.3 * np.sin(2 * np.pi * freq * t) * 32767).astype(np.int16))
    return buf.getvalue()


class _FakeResp:
    def __init__(self, status=200, body=b""):
        self.status = status
        self._body = body
        self.headers = {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class GoogleTtsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mecha_google_"))
        self._env = patch.dict(os.environ, {
            "MECHA_QUOTA_DB_PATH": str(self.tmp / "quota.sqlite"),
            "GEMINI_API_KEY": "test-key",
            "GOOGLE_CLOUD_TTS_API_KEY": "test-key",
        })
        self._env.start()
        self._cache_patch = patch.object(gt, "CACHE_DIR", self.tmp / "cache")
        self._cache_patch.start()

    def tearDown(self):
        self._cache_patch.stop()
        self._env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)
        te._PIPER_VOICE_CACHE.clear()
        te._KOKORO_CACHE.clear()

    def test_quota_day_uses_pacific_date(self):
        # 2026-01-15 07:59 UTC = 2026-01-14 23:59 em Los Angeles (PST)
        when = datetime(2026, 1, 15, 7, 59, tzinfo=UTC)
        qm.record("google_gemini_tts", bucket="m", chars=10, when=when)
        got = qm.counts("google_gemini_tts", "m", when=when)
        self.assertEqual(got["requests_today"], 1)
        self.assertEqual(got["chars_today"], 10)
        reset = qm.next_quota_reset(when)
        self.assertEqual(reset.astimezone(ZoneInfo("America/Los_Angeles")).date().isoformat(), "2026-01-15")

    def test_gemini_synth_cached_second_call_no_http(self):
        wav = _wav_bytes()
        payload = {"steps": [{"content": [{"type": "audio", "data": base64.b64encode(wav).decode()}]}]}
        calls = {"n": 0}

        def fake_urlopen(req, timeout=None):
            calls["n"] += 1
            return _FakeResp(200, json.dumps(payload).encode())

        out1 = self.tmp / "a.wav"
        out2 = self.tmp / "b.wav"
        with patch.object(gt.urllib.request, "urlopen", side_effect=fake_urlopen):
            gt.gemini_synth("Olá serra", out1, voice="Kore", style="warm narrator")
            gt.gemini_synth("Olá serra", out2, voice="Kore", style="warm narrator")
        self.assertEqual(calls["n"], 1)  # segunda chamada veio do cache SHA-256
        self.assertEqual(out1.read_bytes(), wav)
        self.assertEqual(out2.read_bytes(), wav)

    def test_gemini_429_daily_raises_typed(self):
        body = {"error": {"message": "Quota exceeded per day", "details": [
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "3600s"}]}}

        def fake_urlopen(req, timeout=None):
            raise _http_error(429, body)

        with patch.object(gt.urllib.request, "urlopen", side_effect=fake_urlopen):
            with self.assertRaises(gt.GoogleQuotaError) as cm:
                gt.gemini_synth("texto longo de teste", self.tmp / "x.wav")
        self.assertEqual(cm.exception.kind, "daily")
        self.assertIsNotNone(cm.exception.next_attempt_at)

    def test_cloud_chunking_cap_blocks_before_http(self):
        chunks = gt.chunk_text_bytes("Uma frase. " * 600)
        self.assertTrue(all(len(c.encode("utf-8")) <= 4500 for c in chunks))
        self.assertGreater(len(chunks), 1)
        with patch.dict(os.environ, {"CLOUD_TTS_CHIRP3_MONTHLY_CHAR_CAP": "10"}):
            with self.assertRaises(gt.GoogleQuotaError) as cm:
                gt.cloud_synth("texto bem maior que dez caracteres", self.tmp / "c.wav")
        self.assertEqual(cm.exception.kind, "cap")

    def test_cloud_synth_concatenates_chunks(self):
        wav = _wav_bytes(seconds=0.4)
        payload = {"audioContent": base64.b64encode(wav).decode()}

        def fake_urlopen(req, timeout=None):
            return _FakeResp(200, json.dumps(payload).encode())

        long_text = ("Frase de teste número um. " * 30)
        out = self.tmp / "cloud.wav"
        with patch.object(gt.urllib.request, "urlopen", side_effect=fake_urlopen):
            gt.cloud_synth(long_text, out)
        sr, data = wavfile.read(str(out))
        self.assertEqual(sr, 24000)
        self.assertGreater(len(data), 1000)

    def test_tag_normalization_by_engine(self):
        text = "Cuidado <gasp> atrás <short pause> da porta <laugh>"
        self.assertIn("<gasp>", te.normalize_tags_for_engine(text, "gemini"))
        cleaned = te.normalize_tags_for_engine(text, "kokoro")
        self.assertNotIn("<gasp>", cleaned)
        self.assertIn("...", cleaned)  # pausa vira reticências, não some o ritmo

    def test_gemini_does_not_double_pitch_shift(self):
        # Perfil 'monstro' tem pitch -28 Hz; no Gemini o estilo já dá o tom e o
        # pitch-shift pós-síntese engrossava a voz artificialmente (v1 do Dimitri).
        def fake_synth(text, out_wav, **kw):
            wavfile.write(str(out_wav), 24000, np.zeros(2400, dtype=np.int16))
            return out_wav

        out = self.tmp / "g.wav"
        with patch.object(gt, "synthesize_google", side_effect=fake_synth), \
             patch.object(te, "_apply_pitch_shift") as mock_shift:
            res = te.generate_neural_speech("olá", str(out), voice="monstro",
                                             engine="gemini", effect="clean")
        mock_shift.assert_not_called()
        self.assertEqual(res["engine"], "gemini")

    def test_pin_voice_never_falls_back_when_google_fails(self):
        def boom(*a, **k):
            raise gt.GoogleQuotaError("cota diária", kind="daily")

        out = self.tmp / "pin.wav"
        with patch.object(gt, "synthesize_google", side_effect=boom), \
             patch.object(te, "_run_edge_voice", side_effect=AssertionError("Edge não devia ser chamado")):
            res = te.generate_neural_speech("olá", str(out), engine="gemini", pin_voice=True)
        self.assertFalse(res["ok"])
        self.assertIn("pin_voice", res["fallback_warning"])


def _http_error(status, payload):
    import urllib.error

    return urllib.error.HTTPError(
        url="https://example.invalid", code=status, msg="err",
        hdrs=None, fp=io.BytesIO(json.dumps(payload).encode()))


if __name__ == "__main__":
    unittest.main()
