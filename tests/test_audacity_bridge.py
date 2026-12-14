import shutil
import tempfile
import unittest
from pathlib import Path

import audacity_bridge as ab
from mcps.mecha_audio_cli import main as cli_main


class AudacityBridgeTests(unittest.TestCase):
    def test_all_presets_build_valid_headers(self):
        for preset_id, preset in ab.NYQUIST_PRESETS.items():
            text = ab.build_nyquist_plugin(preset_id)
            self.assertTrue(text.startswith(";nyquist plug-in"), preset_id)
            self.assertIn(f';name "{preset["label"]}"', text)
            self.assertIn("(setf result", text)
            for name, _label, _default, _lo, _hi in preset["controls"]:
                self.assertIn(f";control {name} ", text)

    def test_params_are_validated_and_clamped(self):
        text = ab.build_nyquist_plugin("radio_lofi", {"lowpass": 2000})
        self.assertIn("2000", text)
        clamped = ab.build_nyquist_plugin("radio_lofi", {"lowpass": 99999})
        self.assertIn("12000", clamped)
        with self.assertRaises(ValueError):
            ab.build_nyquist_plugin("radio_lofi", {"lowpass": "alto; (system \"x\")"})
        with self.assertRaises(KeyError):
            ab.build_nyquist_plugin("preset-inexistente")

    def test_write_macros_creates_files(self):
        tmp = Path(tempfile.mkdtemp(prefix="mecha_ny_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        written = ab.write_macros(tmp)
        self.assertEqual({p.name for p in written}, {f"{pid}.ny" for pid in ab.NYQUIST_PRESETS})
        for path in written:
            self.assertIn(";nyquist plug-in", path.read_text(encoding="utf-8"))

    def test_pipe_detector_never_blocks_and_reports(self):
        info = ab.detect_mod_script_pipe()
        self.assertIsInstance(info["available"], bool)
        self.assertTrue(info["checked"])
        if not info["available"]:
            self.assertIn("headless", info["reason"])

    def test_cli_exports_macros_and_checks_pipe(self):
        tmp = Path(tempfile.mkdtemp(prefix="mecha_ny_cli_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        dest = tmp / "macros"
        self.assertEqual(cli_main(["--export-audacity-macros", str(dest)]), 0)
        self.assertTrue((dest / "radio_lofi.ny").exists())
        self.assertEqual(cli_main(["--audacity-pipe-check"]), 0)


if __name__ == "__main__":
    unittest.main()
