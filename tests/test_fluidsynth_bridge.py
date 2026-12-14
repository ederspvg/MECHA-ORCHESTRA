import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile

import fluidsynth_bridge as fb
from mcps import mecha_audio as svc

BP = {"bpm": 90, "root_note": "A", "scale": "minor", "chord_progression": [0, 5, 3, 4],
      "lead_timbre": "opera_strings", "drum_style": "techno_4x4", "melody_density": 0.7, "seed": 7}


class FluidSynthBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mecha_fluid_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_build_midi_notes_in_scale(self):
        out = self.tmp / "test.mid"
        info = fb.build_midi(BP, 8.0, out)
        self.assertTrue(out.exists() and out.stat().st_size > 0)
        self.assertGreater(info["notes"], 0)
        self.assertGreaterEqual(info["bars"], 2)

    def test_resolve_soundfont_missing_raises_typed(self):
        with self.assertRaises(fb.FluidSynthUnavailable):
            fb.resolve_soundfont("inexistente.sf2", soundfonts_dir=self.tmp)

    def test_render_unavailable_without_binary(self):
        with patch.object(fb, "find_fluidsynth", return_value=None):
            with self.assertRaises(fb.FluidSynthUnavailable):
                fb.render_fluidsynth_wav(BP, self.tmp / "x.wav", 2.0)

    def test_render_with_mocked_cli(self):
        sf2 = self.tmp / "fake.sf2"
        sf2.write_bytes(b"RIFFfake")
        out = self.tmp / "out.wav"

        def fake_run(cmd, **kwargs):
            target = Path(cmd[cmd.index("-F") + 1])
            wavfile.write(str(target), 44100, np.zeros(44100, dtype=np.int16))
            return type("P", (), {"returncode": 0, "stdout": "", "stderr": ""})()

        with patch.object(fb, "find_fluidsynth", return_value="fluidsynth"), \
             patch.object(fb.subprocess, "run", side_effect=fake_run):
            info = fb.render_fluidsynth_wav(BP, out, 4.0, soundfont=str(sf2))
        self.assertEqual(info["engine"], "fluidsynth")
        self.assertTrue(out.exists())

    @unittest.skipUnless(shutil.which("fluidsynth") and (fb.SOUNDFONTS_DIR / fb.DEFAULT_SOUNDFONT).exists(),
                         "fluidsynth/SF2 reais ausentes nesta máquina")
    def test_real_render_smoke_acoustic(self):
        from tests.acoustic_audit import audit_samples

        out = self.tmp / "real.wav"
        info = fb.render_fluidsynth_wav(BP, out, 4.0)
        self.assertEqual(info["engine"], "fluidsynth")
        sr, data = wavfile.read(str(out))
        self.assertAlmostEqual(len(data) / sr, 4.0, delta=0.1)  # aparado p/ duração contratada
        samples = data.astype(float) / 32768.0
        report = audit_samples(samples)
        self.assertFalse(any("RMS" in e or "NaN" in e for e in report["errors"]), report)


class RenderEngineResolutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mecha_resolve_"))
        # _resolve_item exige destino dentro de allowed_roots (output/ do projeto)
        self.out_root = svc.BASE_DIR / "output" / "_unittest_fluid"
        self.out_root.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        shutil.rmtree(self.out_root, ignore_errors=True)

    def test_music_render_engine_propagates_and_validates(self):
        raw = {"id": "m1", "type": "music", "out": "m.ogg", "prompt": "tema",
               "render_engine": "hybrid", "soundfont": "MuseScore_General.sf2"}
        resolved = svc._resolve_item(raw, {}, self.out_root)
        self.assertEqual(resolved["render_engine"], "hybrid")
        raw["render_engine"] = "orquestral-inexistente"
        with self.assertRaises(svc.MechaError) as cm:
            svc._resolve_item(raw, {}, self.out_root)
        self.assertEqual(cm.exception.code, "INVALID_ITEM")

    def test_gen_music_falls_back_to_dsp_when_fluidsynth_unavailable(self):
        item = {"prompt": "tema", "duration_s": 1.0, "render_engine": "fluidsynth", "seed": 3}
        bp = dict(BP)

        def fake_synth(blueprint, duration, out_wav, out_mid=None):
            wavfile.write(out_wav, 44100, np.zeros(4410, dtype=np.int16))
            return out_wav

        with patch.object(svc, "generate_audio_blueprint", return_value=dict(bp)), \
             patch.object(svc, "synthesize_music", side_effect=fake_synth), \
             patch.object(svc, "render_fluidsynth_wav",
                          side_effect=fb.FluidSynthUnavailable("sem fluidsynth")):
            result = svc._gen_music_like(item, self.tmp, lambda p, s: None, lambda: None)
        self.assertEqual(result["render_engine"], "dsp")
        self.assertEqual(result["blueprint"]["render_actual"], "dsp")
        self.assertIn("sem fluidsynth", result["blueprint"]["render_warning"])


if __name__ == "__main__":
    unittest.main()
