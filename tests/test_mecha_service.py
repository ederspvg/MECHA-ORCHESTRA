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


if __name__ == "__main__":
    unittest.main()
