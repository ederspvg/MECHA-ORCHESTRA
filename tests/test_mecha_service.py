import json
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

from mcps import mecha_audio as svc

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUT_ROOT = PROJECT_ROOT / "output" / "_unittest_out"


class MechaServiceTests(unittest.TestCase):
    def setUp(self):
        if OUT_ROOT.exists():
            shutil.rmtree(OUT_ROOT)
        OUT_ROOT.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        if OUT_ROOT.exists():
            shutil.rmtree(OUT_ROOT, ignore_errors=True)

    # ---- manifest validation -------------------------------------------------
    def test_valid_manifest(self):
        data = {
            "contract_version": 1,
            "defaults": {},
            "items": [{"id": "x1", "type": "sfx", "out": "x.ogg", "prompt": "click"}],
        }
        out = svc.validate_manifest(data)
        self.assertEqual(len(out["items"]), 1)

    def test_invalid_contract_version(self):
        with self.assertRaises(svc.MechaError) as cm:
            svc.validate_manifest({"contract_version": 99, "items": [{"id": "x"}]})
        self.assertEqual(cm.exception.code, "INVALID_MANIFEST")

    def test_duplicate_ids_rejected(self):
        data = {"contract_version": 1, "items": [{"id": "a"}, {"id": "a"}]}
        with self.assertRaises(svc.MechaError) as cm:
            svc.validate_manifest(data)
        self.assertEqual(cm.exception.code, "INVALID_MANIFEST")

    def test_invalid_item_type(self):
        raw = {"id": "bad", "type": "hologram", "out": "x.ogg", "prompt": "oi"}
        with self.assertRaises(svc.MechaError) as cm:
            svc._resolve_item(raw, {}, OUT_ROOT)
        self.assertEqual(cm.exception.code, "INVALID_ITEM")

    def test_voice_requires_character_id(self):
        raw = {"id": "v1", "type": "voice", "out": "v.ogg", "text": "olá"}
        with self.assertRaises(svc.MechaError) as cm:
            svc._resolve_item(raw, {}, OUT_ROOT)
        self.assertEqual(cm.exception.code, "INVALID_ITEM")

    # ---- path safety -----------------------------------------------------------
    def test_path_traversal_rejected(self):
        raw = {"id": "evil", "type": "sfx", "out": "../evil.ogg", "prompt": "click", "duration_s": 1}
        with self.assertRaises(svc.MechaError) as cm:
            svc._resolve_item(raw, {}, OUT_ROOT)
        self.assertEqual(cm.exception.code, "PATH_NOT_ALLOWED")

    def test_absolute_outside_allowed_roots_rejected(self):
        raw = {"id": "evil2", "type": "sfx", "out": r"C:\Windows\Temp\evil.ogg", "prompt": "click", "duration_s": 1}
        with self.assertRaises(svc.MechaError) as cm:
            svc._resolve_item(raw, {}, OUT_ROOT)
        self.assertEqual(cm.exception.code, "PATH_NOT_ALLOWED")

    def test_relative_inside_allowed_ok(self):
        raw = {"id": "ok1", "type": "sfx", "out": "sub/ok.ogg", "prompt": "click", "duration_s": 1}
        resolved = svc._resolve_item(raw, {}, OUT_ROOT)
        self.assertTrue(str(resolved["dest_path"]).endswith("ok.ogg"))

    # ---- params hash / skip ------------------------------------------------------
    def test_params_hash_stable_and_seed_sensitive(self):
        raw = {"id": "h1", "type": "music", "out": "m.ogg", "prompt": "tema", "duration_s": 10, "seed": 42}
        r1 = svc._resolve_item(raw, {}, OUT_ROOT)
        r2 = svc._resolve_item(dict(raw), {}, OUT_ROOT)
        self.assertEqual(r1["params_hash"], r2["params_hash"])
        raw2 = dict(raw, seed=43)
        r3 = svc._resolve_item(raw2, {}, OUT_ROOT)
        self.assertNotEqual(r1["params_hash"], r3["params_hash"])

    def test_skip_with_mocked_engine(self):
        raw_item = {"id": "smoke1", "type": "sfx", "out": "smoke.ogg", "prompt": "click", "duration_s": 1}
        resolved = svc._resolve_item(raw_item, {}, OUT_ROOT)
        dest = Path(resolved["dest_path"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"dummy-ogg-bytes")
        svc._save_registry(OUT_ROOT, {
            resolved["id"]: {
                "params_hash": resolved["params_hash"],
                "path": str(dest),
                "sha256": "deadbeef",
                "duration_s": 1.0,
                "loudness_lufs": -18.0,
                "peak_db": -1.5,
                "loop_seamless": False,
            }
        })
        manifest = {"contract_version": 1, "defaults": {}, "items": [raw_item]}
        mpath = OUT_ROOT / "manifest.json"
        mpath.write_text(json.dumps(manifest), encoding="utf-8")

        def _boom(*a, **k):
            raise AssertionError("_execute_item não deveria ser chamado em skip")

        with patch.object(svc, "_execute_item", side_effect=_boom), \
             patch.object(svc, "_append_provenance", lambda e: None):
            result = svc.run_manifest(str(mpath), out_root=str(OUT_ROOT))
        self.assertEqual(result["skipped"], 1)
        self.assertEqual(result["failed"], 0)
        self.assertEqual(result["items"][0]["status"], "skipped")

    # ---- voice resolution ----------------------------------------------------------
    def test_character_resolution_by_id(self):
        ch = svc.find_character("capitao")
        self.assertIsNotNone(ch)
        self.assertEqual(ch["name"], "Capitão")
        cfg = svc.character_voice_config("capitao")
        self.assertEqual(cfg["voice"], "masc_normal")

    def test_unknown_character_raises_voice_not_found(self):
        with self.assertRaises(svc.MechaError) as cm:
            svc.character_voice_config("personagem_inexistente_xyz")
        self.assertEqual(cm.exception.code, "VOICE_NOT_FOUND")

    def test_all_default_characters_have_stable_ids(self):
        for c in svc.load_characters():
            self.assertTrue(c.get("id"), f"sem id: {c}")

    # ---- word timings estimados ---------------------------------------------------
    def test_pitch_shift_preserves_duration_and_moves_pitch(self):
        import numpy as np
        from scipy.io import wavfile

        from tts_engine import _apply_pitch_shift

        sr = 44100
        t = np.arange(sr) / sr
        sig = (0.5 * np.sin(2 * np.pi * 150 * t) * 32767).astype(np.int16)
        p = OUT_ROOT / "sine150.wav"
        wavfile.write(str(p), sr, sig)
        self.assertTrue(_apply_pitch_shift(p, 60, "masculina"))
        sr2, data = wavfile.read(str(p))
        x = data.astype(float)
        self.assertAlmostEqual(len(x) / sr2, 1.0, delta=0.08)
        spectrum = np.abs(np.fft.rfft(x * np.hanning(len(x))))
        peak_hz = float(np.argmax(spectrum) * sr2 / len(x))
        self.assertGreater(peak_hz, 180)

    def test_new_sfx_types_produce_audio(self):
        from audio_engine import synthesize_sfx

        for sfx_type in ("paper_scribble", "soft_steps", "gentle_taps"):
            out = str(OUT_ROOT / f"{sfx_type}.wav")
            bp = {"sfx_type": sfx_type, "intensity": 0.8, "reverb_mix": 0.0}
            synthesize_sfx(bp, 1.0, out)
            self.assertTrue(Path(out).exists() and Path(out).stat().st_size > 1000, sfx_type)

    def test_werewolf_effect_is_nasal_and_dry(self):
        from tts_engine import VOICE_EFFECTS
        chain = VOICE_EFFECTS["werewolf"]["filter"]
        self.assertIn("equalizer=f=900", chain)
        self.assertNotIn("aecho", chain)
        self.assertNotIn("aecho", VOICE_EFFECTS["radio"]["filter"])

    def test_deep_nasal_effect_is_dry_and_nasal(self):
        from tts_engine import VOICE_EFFECTS
        chain = VOICE_EFFECTS["deep_nasal"]["filter"]
        self.assertIn("equalizer=f=850", chain)
        self.assertNotIn("aecho", chain)
        self.assertNotIn("asetrate", chain)

    def test_dimitri_theme_manifest_is_all_instrumental(self):
        manifest = json.loads((PROJECT_ROOT / "presets" / "dimitri_theme.manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["items"]), 10)
        for item in manifest["items"]:
            self.assertEqual(item["type"], "music", item["id"])
            self.assertEqual(item.get("render_engine"), "orchestra", item["id"])
            self.assertNotIn("character_id", item)
            self.assertNotIn("lyrics", item)

    def test_clara_theme_manifest_all_orchestra(self):
        manifest = json.loads((PROJECT_ROOT / "presets" / "clara_theme.manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["items"]), 3)
        for item in manifest["items"]:
            self.assertEqual(item["type"], "music", item["id"])
            self.assertEqual(item.get("render_engine"), "orchestra", item["id"])
            self.assertNotIn("lyrics", item)

    def test_orchestra_score_deterministic_and_valid(self):
        from orchestra import compose_score

        bp = {"bpm": 118, "root_note": "D", "scale": "minor", "chord_progression": [0, 5, 3, 4],
              "seed": 1101, "melody_density": 0.45}
        s1 = compose_score(bp, 20.0)
        s2 = compose_score(dict(bp), 20.0)
        self.assertEqual(s1["events_by_naipe"], s2["events_by_naipe"])
        self.assertGreaterEqual(len(s1["events_by_naipe"]), 6)
        for naipe, evs in s1["events_by_naipe"].items():
            for e in evs:
                self.assertGreaterEqual(e["start_beat"], 0.0, naipe)
                self.assertTrue(20 <= e["velocity"] <= 122, naipe)
                self.assertTrue(24 <= e["midi"] <= 100, naipe)

    def test_youtube_source_and_category_validation(self):
        from youtube_refs import build_source, download_reference
        self.assertEqual(build_source("dark ambient floresta", 1), "ytsearch1:dark ambient floresta")
        self.assertEqual(build_source("https://youtube.com/watch?v=x", 1), "https://youtube.com/watch?v=x")
        with self.assertRaises(ValueError):
            download_reference("qualquer", category="filmes")

    def test_word_timings_cover_span_monotonic(self):
        wt = svc._estimate_word_timings("Ola mundo cruel e veloz", 1.0, 5.0)
        self.assertEqual([w["word"] for w in wt], ["Ola", "mundo", "cruel", "e", "veloz"])
        self.assertEqual(wt[0]["start_s"], 1.0)
        self.assertEqual(wt[-1]["end_s"], 5.0)
        for a, b in zip(wt, wt[1:]):
            self.assertLessEqual(a["start_s"], a["end_s"])
            self.assertAlmostEqual(a["end_s"], b["start_s"], places=3)

    def test_word_timings_empty_and_single_word(self):
        self.assertEqual(svc._estimate_word_timings("", 0.0, 3.0), [])
        one = svc._estimate_word_timings("Oi", 2.0, 4.5)
        self.assertEqual(one, [{"word": "Oi", "start_s": 2.0, "end_s": 4.5}])


if __name__ == "__main__":
    unittest.main()
