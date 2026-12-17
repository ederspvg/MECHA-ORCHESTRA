import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile

import audio_engine as ae
import neural_audio_bridge as nb
from mcps import mecha_audio as svc
from tests.acoustic_audit import assert_acoustic_ok

BP = {"bpm": 90, "root_note": "A", "scale": "minor", "chord_progression": [0, 5, 3, 4],
      "seed": 11, "reverb_mix": 0.3}


class ChoirAndMelodyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mecha_choir_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_choir_synth_audible(self):
        out = str(self.tmp / "choir.wav")
        ae.synthesize_choir(BP, 4.0, out)
        sr, data = wavfile.read(out)
        self.assertEqual(sr, 44100)
        assert_acoustic_ok(data.astype(float) / 32768.0)

    def test_melody_shift_moves_f0_to_target_note(self):
        src = self.tmp / "fala.wav"
        t = np.arange(44100 * 2) / 44100.0
        harmonic = sum(np.sin(2 * np.pi * 220 * n * t) / n for n in range(1, 9))
        wavfile.write(str(src), 44100, (0.35 * harmonic * 32767).astype(np.int16))
        out = str(self.tmp / "canto.wav")
        ae.melody_shift_wav(str(src), out, {**BP, "bpm": 120, "chord_progression": [0, 5, 3, 4]})
        sr, data = wavfile.read(out)
        self.assertAlmostEqual(len(data) / sr, 2.0, delta=0.1)
        segment = data[int(0.05 * sr):int(0.30 * sr)].astype(float)
        spectrum = np.abs(np.fft.rfft(segment * np.hanning(len(segment))))
        peak_hz = float(np.fft.rfftfreq(len(segment), 1 / sr)[int(np.argmax(spectrum))])
        # 1º batida: grau 0+4 na escala menor de A (oitava 4) = MIDI 76 (E5 ≈ 659 Hz)
        self.assertAlmostEqual(peak_hz, 659.0, delta=60.0)


class AceStepBranchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mecha_ace_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_song_engine_ace_step_uses_bridge(self):
        item = {"lyrics": "[verso]\nLá lá lá", "style_prompt": "dark folk", "duration_s": 8.0,
                "song_engine": "ace-step", "seed": 5}

        def fake_generate(prompt, out_wav, **kw):
            wavfile.write(str(out_wav), 44100, np.zeros(4410, dtype=np.int16))
            return {"path": str(out_wav), "model_id": "audiocpp-ace-step"}

        with patch.object(nb, "generate", side_effect=fake_generate):
            result = svc._gen_song_like(item, self.tmp, lambda p, s: None, lambda: None)
        self.assertEqual(result["render_engine"], "ace-step")

    def test_song_engine_ace_step_unavailable_is_explicit_error(self):
        item = {"lyrics": "[verso]\nLá", "style_prompt": "folk", "song_engine": "ace-step"}
        with patch.object(nb, "generate", side_effect=nb.NeuralBridgeUnavailable("sem servidor")):
            with self.assertRaises(svc.MechaError) as cm:
                svc._gen_song_like(item, self.tmp, lambda p, s: None, lambda: None)
        self.assertEqual(cm.exception.code, "MODEL_UNAVAILABLE")

    def test_resolve_item_choir_and_song_engine_validation(self):
        out_root = svc.BASE_DIR / "output" / "_unittest_singing"
        out_root.mkdir(parents=True, exist_ok=True)
        self.addCleanup(shutil.rmtree, out_root, True)
        raw = {"id": "c1", "type": "music", "out": "c.ogg", "prompt": "tema", "choir": True}
        self.assertTrue(svc._resolve_item(raw, {}, out_root)["choir"])
        bad = {"id": "s1", "type": "song", "out": "s.ogg", "lyrics": "[verso]\nx",
               "style_prompt": "folk", "song_engine": "outro-motor"}
        with self.assertRaises(svc.MechaError):
            svc._resolve_item(bad, {}, out_root)


class SeparateStemsTests(unittest.TestCase):
    def test_separate_stems_downloads_each_sound(self):
        tmp = Path(tempfile.mkdtemp(prefix="mecha_sep_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        responses = [
            (200, [{"id": "audiocpp-htdemucs-sep", "license": {"commercial": "yes"}}]),
            (202, {"job_id": "sep1"}),
            (200, {"id": "sep1", "status": "done", "result": {"sounds": ["voc1", "bas1"]}}),
            (200, b"RIFFvoc"),
            (200, b"RIFFbas"),
        ]
        calls = []

        def fake(method, path, body=None, timeout_s=60.0):
            calls.append(path)
            status, payload = responses.pop(0)
            raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
            return status, raw, {}

        out_dir = tmp / "stems"
        with patch.object(nb, "_request", side_effect=fake):
            result = nb.separate_stems("mix1", out_dir, keep=["vocals"], poll_interval_s=0.01)
        self.assertEqual(len(result["stems"]), 2)
        self.assertTrue(all(Path(s["path"]).exists() for s in result["stems"]))


if __name__ == "__main__":
    unittest.main()
