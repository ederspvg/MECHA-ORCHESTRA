import unittest

import numpy as np

from tests.acoustic_audit import (
    assert_acoustic_ok,
    audit_samples,
    loop_seam,
    peak_dbfs,
    rms_dbfs,
)


class AcousticAuditTests(unittest.TestCase):
    def test_good_constant_signal_passes_and_loops(self):
        samples = np.full(4410, 0.25)
        report = assert_acoustic_ok(samples, loop=True)
        self.assertTrue(report["ok"])
        self.assertAlmostEqual(rms_dbfs(samples), 20 * np.log10(0.25), places=6)
        self.assertEqual(loop_seam(samples), 0.0)

    def test_sine_wave_passes(self):
        t = np.arange(44100) / 44100.0
        samples = 0.5 * np.sin(2 * np.pi * 440 * t)
        self.assertTrue(assert_acoustic_ok(samples)["ok"])

    def test_silence_fails_rms(self):
        report = audit_samples(np.zeros(1000))
        self.assertFalse(report["ok"])
        self.assertTrue(any("RMS" in e for e in report["errors"]))

    def test_clipping_fails_peak(self):
        report = audit_samples(np.full(1000, 1.2))
        self.assertFalse(report["ok"])
        self.assertGreater(peak_dbfs(np.full(10, 1.2)), -0.3)

    def test_nan_and_inf_fail(self):
        self.assertFalse(audit_samples(np.array([0.1, np.nan, 0.1]))["ok"])
        self.assertFalse(audit_samples(np.array([0.1, np.inf, 0.1]))["ok"])
        with self.assertRaises(AssertionError):
            assert_acoustic_ok(np.array([np.nan, 0.1]))

    def test_loop_click_fails_only_when_looping(self):
        samples = np.concatenate([np.zeros(500), np.full(500, 0.5)])
        self.assertTrue(audit_samples(samples, loop=False)["ok"])
        self.assertFalse(audit_samples(samples, loop=True)["ok"])

    def test_stereo_metrics_and_seam_per_channel(self):
        samples = np.column_stack([np.full(100, 0.2), np.full(100, -0.2)])
        self.assertTrue(assert_acoustic_ok(samples, loop=True)["ok"])
        click = samples.copy()
        click[-1, 1] = 0.9
        self.assertFalse(audit_samples(click, loop=True)["ok"])


if __name__ == "__main__":
    unittest.main()
