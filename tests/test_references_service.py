import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy.io import wavfile

import references_service as svc

SR = 22050


def _write_tone(path: Path, freqs=(220.0, 330.0), seconds=2.0, amp=0.4):
    t = np.arange(int(SR * seconds)) / SR
    y = np.zeros_like(t)
    for f in freqs:
        y += amp / len(freqs) * np.sin(2 * np.pi * f * t)
    wavfile.write(str(path), SR, y.astype(np.float32))


def _write_noise(path: Path, seconds=1.0, seed=7):
    rng = np.random.default_rng(seed)
    wavfile.write(str(path), SR, (0.3 * rng.standard_normal(int(SR * seconds))).astype(np.float32))


class ReferencesServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mecha_refs_"))
        self.refs = self.tmp / "REFERENCIAS"
        for sub in ("musicas", "falas", "sfx"):
            (self.refs / sub).mkdir(parents=True)
        self.db = self.tmp / "data" / "reference_library.sqlite"
        self.jsonl = self.tmp / "reference_library" / "schemas_catalog.jsonl"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _ingest(self):
        return svc.ingest_references(self.refs, self.db, self.jsonl)

    def test_extract_mir_schema_fields(self):
        path = self.refs / "musicas" / "tone.wav"
        _write_tone(path)
        schema = svc.extract_mir(path, "music", "REFERENCIAS/musicas/tone.wav")
        self.assertEqual(schema["categoria"], "music")
        self.assertAlmostEqual(schema["duration_s"], 2.0, places=1)
        self.assertEqual(len(schema["pitch_class_hist"]), 12)
        self.assertAlmostEqual(sum(schema["pitch_class_hist"]), 1.0, places=2)
        self.assertTrue(schema["key_scale"].endswith(("major", "minor")))
        self.assertAlmostEqual(
            schema["hpss_harmonic_ratio"] + schema["hpss_percussive_ratio"], 1.0, places=2)
        self.assertEqual(len(schema["mfcc_summary"]), 13)
        self.assertEqual(len(schema["chord_markov_matrix"]), 12)
        self.assertEqual(len(schema["embedding_vec"]), 18)
        self.assertAlmostEqual(float(np.linalg.norm(schema["embedding_vec"])), 1.0, places=4)
        self.assertEqual(schema["content_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())

    def test_ingest_incremental_and_jsonl_rebuild(self):
        _write_tone(self.refs / "musicas" / "tone.wav")
        _write_noise(self.refs / "sfx" / "noise.wav")
        first = self._ingest()
        self.assertEqual((first["ingested"], first["skipped"], first["failed"]), (2, 0, 0))
        second = self._ingest()
        self.assertEqual((second["ingested"], second["skipped"]), (0, 2))
        lines = [ln for ln in self.jsonl.read_text(encoding="utf-8").splitlines() if ln.strip()]
        self.assertEqual(len(lines), 2)
        for ln in lines:  # portátil: nenhum path absoluto da máquina
            self.assertNotIn(str(self.tmp).replace("\\", "/"), json.loads(ln)["rel_path"])
        # Apaga o SQLite: a busca deve reconstruí-lo a partir do .jsonl.
        self.db.unlink()
        hits = svc.search_references("tone", top_k=5, db_path=self.db, jsonl_path=self.jsonl)
        self.assertTrue(self.db.exists())
        self.assertTrue(any("tone.wav" in h["schema"]["rel_path"] for h in hits))

    def test_bad_file_does_not_break_ingest(self):
        _write_tone(self.refs / "musicas" / "ok.wav")
        (self.refs / "sfx" / "broken.mp3").write_bytes(b"not audio at all")
        report = self._ingest()
        self.assertEqual(report["ingested"], 1)
        self.assertEqual(report["failed"], 1)
        self.assertIn("broken.mp3", report["errors"][0]["file"])

    def test_search_by_target_features_ranks_closest(self):
        def fake(sha_seed, name, bpm, centroid):
            return {
                "content_sha256": hashlib.sha256(sha_seed.encode()).hexdigest(),
                "categoria": "music", "rel_path": f"REFERENCIAS/musicas/{name}",
                "bpm": bpm, "onset_density": 2.0, "spectral_centroid_hz": centroid,
                "sub_bass_ratio": 0.2, "hpss_harmonic_ratio": 0.7, "rms_dbfs": -18.0,
                "pitch_class_hist": [1.0 / 12] * 12,
            }

        conn = svc.connect_db(self.db)
        try:
            svc.upsert_schema(conn, fake("a", "calmo.wav", 60, 900))
            svc.upsert_schema(conn, fake("b", "agitado.wav", 180, 6000))
        finally:
            conn.close()
        svc.export_jsonl(svc.connect_db(self.db), self.jsonl)
        hits = svc.search_references(
            "", top_k=2, target={"bpm": 175, "spectral_centroid_hz": 5800,
                                 "pitch_class_hist": [1.0 / 12] * 12},
            db_path=self.db, jsonl_path=self.jsonl)
        self.assertIn("agitado.wav", hits[0]["schema"]["rel_path"])


if __name__ == "__main__":
    unittest.main()
