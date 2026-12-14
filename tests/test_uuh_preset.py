import json
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy.io import wavfile

import audit_batch
from mcps import mecha_audio as svc
from mcps.mecha_audio_cli import main as cli_main

PRESET = Path(__file__).resolve().parent.parent / "presets" / "uuh_tapera.manifest.json"


class UuhPresetTests(unittest.TestCase):
    def test_preset_validates_with_all_types_and_engines(self):
        result = svc.validate_manifest_file(str(PRESET))
        self.assertEqual(result["status"], "ok", result["errors"])
        types = {i["type"] for i in result["items"]}
        self.assertTrue({"music", "ambience", "sfx", "voice", "song"} <= types)
        engines = {i["render_engine"] for i in result["items"]}
        self.assertIn("hybrid", engines)
        tts = {i["tts_engine"] for i in result["items"] if i["type"] in ("voice", "song")}
        self.assertTrue({"piper", "kokoro"} <= tts)

    def test_cli_validate_manifest_ok_and_bad_character_fails(self):
        self.assertEqual(cli_main(["--validate-manifest", str(PRESET)]), 0)
        tmp = Path(tempfile.mkdtemp(prefix="mecha_bad_manifest_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        bad = tmp / "bad.json"
        bad.write_text(json.dumps({
            "contract_version": 1,
            "items": [{"id": "v1", "type": "voice", "out": "voice/v.ogg",
                       "text": "olá", "character_id": "personagem-inexistente"}],
        }), encoding="utf-8")
        self.assertEqual(cli_main(["--validate-manifest", str(bad)]), 1)

    def test_audit_rendered_file_and_audio_manifest(self):
        tmp = Path(tempfile.mkdtemp(prefix="mecha_audit_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        good = tmp / "good.wav"
        wavfile.write(str(good), 22050, np.full(22050, int(0.25 * 32767), dtype=np.int16))
        report = audit_batch.audit_rendered_file(good, loop=True)
        self.assertTrue(report["ok"], report)
        silent = tmp / "silent.wav"
        wavfile.write(str(silent), 22050, np.zeros(2205, dtype=np.int16))
        self.assertFalse(audit_batch.audit_rendered_file(silent)["ok"])

        fake_report = {
            "items": [{
                "id": "music_x", "type": "music", "status": "ok",
                "path": str(tmp / "music" / "music_x.ogg"), "duration_s": 24.0,
                "loudness_lufs": -16.1, "peak_db": -1.2, "loop_seamless": True,
                "seed_used": 101, "sha256": "abc",
            }, {"id": "broken", "type": "sfx", "status": "error", "error": {"code": "X"}}],
        }
        manifest = audit_batch.build_audio_manifest(fake_report, {"music_x": True}, tmp / "mecha_report_t.json")
        self.assertEqual(len(manifest["items"]), 1)
        self.assertTrue(manifest["items"][0]["loop"])
        self.assertEqual(manifest["items"][0]["path"], "music/music_x.ogg")


if __name__ == "__main__":
    unittest.main()
