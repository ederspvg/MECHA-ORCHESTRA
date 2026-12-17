import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile

import ffmpeg_tools as ft
import neural_audio_bridge as nb
from mcps import mecha_audio as svc


class LoopAndMonoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mecha_loop_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_make_loopable_equal_power_no_dip_and_seamless(self):
        sr = 44100
        rng = np.random.default_rng(3)
        noise = (0.3 * rng.standard_normal(sr * 4)).astype(np.float64)
        src = self.tmp / "noise.wav"
        wavfile.write(str(src), sr, (noise * 32767).astype(np.int16))
        out = str(self.tmp / "looped.wav")
        svc._make_loopable(str(src), out, fade_sec=0.75)
        sr2, data = wavfile.read(out)
        samples = data.astype(float) / 32768.0
        self.assertLess(abs(samples[-1] - samples[0]), 0.01)
        # meio do crossfade: potência comparável ao sinal (sem o vale linear)
        mid = len(samples) // 2
        window = samples[mid - 1000:mid + 1000]
        self.assertGreater(float(np.sqrt(np.mean(window**2))), 0.1)

    def test_optimize_and_export_mono(self):
        src = self.tmp / "stereo.wav"
        t = np.arange(22050) / 22050.0
        stereo = np.column_stack([0.4 * np.sin(2 * np.pi * 440 * t), 0.4 * np.sin(2 * np.pi * 440 * t)])
        wavfile.write(str(src), 22050, (stereo * 32767).astype(np.int16))
        result = ft.optimize_and_export(str(src), str(self.tmp / "out"), "mono_test",
                                        True, ["ogg"], channels=1)
        self.assertTrue(result["ok"], result)
        info = ft.get_audio_info(result["files"]["ogg"])
        channels = info["info"]["streams"][0]["channels"]
        self.assertEqual(channels, 1)


class CountVariantsTests(unittest.TestCase):
    def setUp(self):
        self.root = svc.BASE_DIR / "output" / "_unittest_count"
        self.root.mkdir(parents=True, exist_ok=True)
        self.addCleanup(shutil.rmtree, self.root, True)

    def _manifest(self, item_extra=None):
        item = {"id": "sfx1", "type": "sfx", "out": "sfx/sfx1.ogg", "prompt": "batida",
                "duration_s": 1, "seed": 10}
        item.update(item_extra or {})
        path = self.root / "manifest.json"
        path.write_text(json.dumps({"contract_version": 1, "defaults": {}, "items": [item]}),
                        encoding="utf-8")
        return path

    def test_count_expands_variants_with_seed_offsets(self):
        seen = []

        def fake_execute(resolved, work_dir, progress, cancel_check):
            seen.append((resolved["id"], resolved["seed"], resolved["dest_path"]))
            Path(resolved["dest_path"]).parent.mkdir(parents=True, exist_ok=True)
            Path(resolved["dest_path"]).write_bytes(b"fake-ogg")
            return {"status": "ok", "path": resolved["dest_path"], "duration_s": 1.0,
                    "loudness_lufs": -18.0, "peak_db": -1.0, "loop_seamless": False,
                    "sha256": "x", "seed_used": resolved.get("seed")}

        with patch.object(svc, "_execute_item", side_effect=fake_execute), \
             patch.object(svc, "_append_provenance", lambda e: None):
            result = svc.run_manifest(str(self._manifest({"count": 3})),
                                      out_root=str(self.root / "out"), force=True)
        self.assertEqual(result["ok"], 3)
        self.assertEqual([s[0] for s in seen], ["sfx1", "sfx1_v2", "sfx1_v3"])
        self.assertEqual([s[1] for s in seen], [10, 11, 12])
        self.assertTrue(seen[1][2].endswith("sfx1_v2.ogg"))

    def test_count_override_and_validation(self):
        out_root = svc.BASE_DIR / "output" / "_unittest_count2"
        out_root.mkdir(parents=True, exist_ok=True)
        self.addCleanup(shutil.rmtree, out_root, True)
        raw = {"id": "m1", "type": "music", "out": "m.ogg", "prompt": "tema", "count": 9}
        with self.assertRaises(svc.MechaError):
            svc._resolve_item(raw, {}, out_root)
        raw["count"] = 2
        resolved = svc._resolve_item(raw, {}, out_root)
        self.assertEqual(resolved["count"], 2)
        self.assertEqual(resolved["channels"], 2)
        raw["channels"] = "mono"
        self.assertEqual(svc._resolve_item(raw, {}, out_root)["channels"], 1)


class DashengTrimTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mecha_dash_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_trim_trailing_silence(self):
        src = self.tmp / "raw.wav"
        sr = 44100
        tone = (0.4 * np.sin(2 * np.pi * 330 * np.arange(sr) / sr) * 32767).astype(np.int16)
        wavfile.write(str(src), sr, np.concatenate([tone, np.zeros(sr, dtype=np.int16)]))
        kept = svc._trim_trailing_silence(str(src))
        self.assertLess(kept, 1.5)

    def test_dasheng_branch_trims_and_returns(self):
        item = {"prompt": "porta batendo", "duration_s": 3.0, "render_engine": "dasheng",
                "allow_noncommercial_test": True}

        def fake_generate(prompt, out_wav, **kw):
            sr = 44100
            tone = (0.4 * np.sin(2 * np.pi * 330 * np.arange(sr) / sr) * 32767).astype(np.int16)
            wavfile.write(str(out_wav), sr, np.concatenate([tone, np.zeros(sr, dtype=np.int16)]))
            return {"path": str(out_wav)}

        with patch.object(nb, "generate", side_effect=fake_generate):
            result = svc._gen_sfx_like(item, self.tmp, lambda p, s: None, lambda: None)
        self.assertEqual(result["blueprint"]["render_engine"], "dasheng")
        self.assertLess(result["blueprint"]["trimmed_to_s"], 1.5)


if __name__ == "__main__":
    unittest.main()
