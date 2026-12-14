import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile

import tts_engine as te
from tests.acoustic_audit import assert_acoustic_ok


class PiperKokoroUnitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mecha_tts_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        te._PIPER_VOICE_CACHE.clear()
        te._KOKORO_CACHE.clear()

    def test_piper_default_voice_by_lang(self):
        self.assertEqual(te._piper_model_path("", "pt-BR-AntonioNeural").name, "pt_BR-cadu-medium.onnx")
        self.assertEqual(te._piper_model_path("", "en-US-JennyNeural").name, "en_US-joe-medium.onnx")
        self.assertEqual(te._piper_model_path("pt_BR-faber-medium", "pt-BR-x").name, "pt_BR-faber-medium.onnx")

    def test_piper_missing_model_warns(self):
        with patch.object(te, "TTS_MODELS_DIR", self.tmp):
            voz, aviso = te._try_piper_speech("olá", self.tmp / "x.wav", {"edge_voice": "pt-BR-AntonioNeural", "rate_pct": 0})
        self.assertIsNone(voz)
        self.assertIn("ausente", aviso)

    def test_kokoro_missing_models_warns(self):
        with patch.object(te, "TTS_MODELS_DIR", self.tmp):
            voz, aviso = te._try_kokoro_speech("olá", self.tmp / "x.wav", {"edge_voice": "pt-BR-AntonioNeural", "rate_pct": 0})
        self.assertIsNone(voz)
        self.assertIn("ausentes", aviso)

    def test_generate_with_mocked_piper_skips_edge(self):
        out = self.tmp / "fala.wav"

        def fake_try(text, out_path, resolved, voice_model=""):
            wavfile.write(str(out_path), 22050, np.zeros(2205, dtype=np.int16))
            return "pt_BR-cadu-medium", None

        with patch.object(te, "_try_piper_speech", side_effect=fake_try), \
             patch.object(te, "_normalize_peak_wav", return_value=None), \
             patch.object(te, "_convert_wav_44100", return_value=None), \
             patch.object(te, "_run_edge_voice", side_effect=AssertionError("Edge não devia ser chamado")):
            res = te.generate_neural_speech("olá mundo", str(out), engine="piper", effect="clean")
        self.assertTrue(res["ok"])
        self.assertEqual(res["engine"], "piper")
        self.assertEqual(res["requested_engine"], "piper")

    def test_new_fx_registered_and_applied(self):
        effects = {e["id"] for e in te.list_voice_effects()}
        self.assertIn("radio_static", effects)
        self.assertIn("entity_mod", effects)
        wav_path = self.tmp / "voz.wav"
        t = np.arange(22050) / 22050.0
        wavfile.write(str(wav_path), 22050, (0.4 * np.sin(2 * np.pi * 220 * t) * 32767).astype(np.int16))
        self.assertTrue(te._apply_voice_effect(wav_path, "radio_static"))
        sr, data = wavfile.read(str(wav_path))
        assert_acoustic_ok(data.astype(float) / 32768.0)
        self.assertTrue(te._apply_voice_effect(wav_path, "entity_mod"))


@unittest.skipUnless((te.TTS_MODELS_DIR / "pt_BR-cadu-medium.onnx").exists(), "voz Piper pt-BR ausente")
class PiperRealTests(unittest.TestCase):
    def test_piper_ptbr_real_synth_normalised_44100(self):
        tmp = Path(tempfile.mkdtemp(prefix="mecha_piper_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        out = tmp / "fala.wav"
        res = te.generate_neural_speech("Atenção, intrusos a bordo da serra.", str(out),
                                         engine="piper", effect="clean")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["engine"], "piper")
        sr, data = wavfile.read(str(out))
        self.assertEqual(sr, 44100)
        assert_acoustic_ok(data.astype(float) / 32768.0)


@unittest.skipUnless((te.TTS_MODELS_DIR / "kokoro-v1.0.onnx").exists(), "modelos Kokoro ausentes")
class KokoroRealTests(unittest.TestCase):
    def test_kokoro_ptbr_real_synth(self):
        tmp = Path(tempfile.mkdtemp(prefix="mecha_kokoro_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        out = tmp / "fala.wav"
        res = te.generate_neural_speech("Atenção, intrusos a bordo da serra.", str(out),
                                         engine="kokoro", effect="clean")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["engine"], "kokoro")
        sr, data = wavfile.read(str(out))
        self.assertEqual(sr, 44100)
        assert_acoustic_ok(data.astype(float) / 32768.0)


if __name__ == "__main__":
    unittest.main()
