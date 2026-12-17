import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile

import fluidsynth_bridge as fb
import neural_audio_bridge as nb
import score_planner as sp
from mcps import mecha_audio as svc
from orchestra import find_sfizz_render
from tests.acoustic_audit import assert_acoustic_ok

ABC = """X:1
T:Tema Curto
M:4/4
L:1/4
K:Am
V:1
A2 C2 | E4 |
V:2
A,2 E2 | A,4 |
"""


class ScoreRenderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mecha_score_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sf2_profiles_catalog(self):
        self.assertEqual(set(fb.SOUNDFONT_PROFILES), {"orchestra", "band", "electronic"})
        with self.assertRaises(fb.FluidSynthUnavailable):
            fb.resolve_soundfont_for_profile("perfil-inexistente")
        with self.assertRaises(fb.FluidSynthUnavailable):  # band ainda sem arquivo verificado
            fb.resolve_soundfont_for_profile("band")

    @unittest.skipUnless(fb.find_fluidsynth() and (fb.SOUNDFONTS_DIR / fb.DEFAULT_SOUNDFONT).exists(),
                         "fluidsynth/SF2 reais ausentes")
    def test_abc_to_fluidsynth_wav_real(self):
        out = self.tmp / "abc.wav"
        result = sp.render_abc_wav(ABC, out, engine="fluidsynth", bpm=120)
        self.assertTrue(out.exists())
        self.assertEqual(result["engine"], "fluidsynth")
        sr, data = wavfile.read(str(out))
        assert_acoustic_ok(data.astype(float) / 32768.0)

    @unittest.skipUnless(find_sfizz_render() is not None and fb.SOUNDFONTS_DIR.exists(),
                         "sfizz/SSO ausentes")
    def test_abc_to_orchestra_wav_real(self):
        from orchestra import SSO_ROOT

        if not SSO_ROOT.exists():
            self.skipTest("SSO ausente")
        out = self.tmp / "abc_orch.wav"
        result = sp.render_abc_wav(ABC, out, engine="orchestra", bpm=120)
        self.assertTrue(out.exists())
        self.assertEqual(result["engine"], "orchestra")
        sr, data = wavfile.read(str(out))
        assert_acoustic_ok(data.astype(float) / 32768.0)

    def test_render_abc_invalid_raises(self):
        with self.assertRaises(ValueError):
            sp.render_abc_wav("A2 C2 |", self.tmp / "x.wav")

    def test_stable_audio_resolution_and_fallback(self):
        out_root = svc.BASE_DIR / "output" / "_unittest_stable"
        out_root.mkdir(parents=True, exist_ok=True)
        self.addCleanup(shutil.rmtree, out_root, True)
        raw = {"id": "m1", "type": "music", "out": "m.ogg", "prompt": "tema",
               "render_engine": "stable-audio"}
        self.assertEqual(svc._resolve_item(raw, {}, out_root)["render_engine"], "stable-audio")
        raw_sfx = {"id": "s1", "type": "sfx", "out": "s.ogg", "prompt": "batida",
                   "render_engine": "stable-audio"}
        self.assertEqual(svc._resolve_item(raw_sfx, {}, out_root)["render_engine"], "stable-audio")
        bad = {"id": "s2", "type": "sfx", "out": "s2.ogg", "prompt": "x", "render_engine": "hybrid"}
        with self.assertRaises(svc.MechaError):
            svc._resolve_item(bad, {}, out_root)

    def test_gen_music_stable_falls_back_to_dsp_with_warning(self):
        item = {"prompt": "tema", "duration_s": 1.0, "render_engine": "stable-audio", "seed": 3}
        bp = {"bpm": 90, "seed": 3}

        def fake_synth(blueprint, duration, out_wav, out_mid=None):
            wavfile.write(out_wav, 44100, np.zeros(4410, dtype=np.int16))
            return out_wav

        with patch.object(svc, "generate_audio_blueprint", return_value=dict(bp)), \
             patch.object(svc, "synthesize_music", side_effect=fake_synth), \
             patch.object(nb, "generate", side_effect=nb.NeuralBridgeUnavailable("sem Mirli")):
            result = svc._gen_music_like(item, self.tmp, lambda p, s: None, lambda: None)
        self.assertEqual(result["render_engine"], "dsp")
        self.assertIn("Stable Audio", result["blueprint"]["render_warning"])


if __name__ == "__main__":
    unittest.main()
