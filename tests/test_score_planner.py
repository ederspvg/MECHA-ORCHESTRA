import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mido

import score_planner as sp

VALID_ABC = """X:1
T:Tema Teste
M:4/4
L:1/4
K:Am
V:1
A2 C2 | E2 A2 | G4 z2 |
V:2
A,2 E2 | A,4 G,2 |
"""


class ScorePlannerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mecha_abc_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_valid_abc_scores_and_converts(self):
        report = sp.score_abc(VALID_ABC)
        self.assertTrue(report["valid"], report)
        self.assertEqual(report["voices"], ["1", "2"])
        self.assertGreaterEqual(report["total_notes"], 8)
        parsed = sp.parse_abc(VALID_ABC)
        out = sp.events_to_midi(parsed["events_by_voice"], 90.0, self.tmp / "tema.mid")
        midi = mido.MidiFile(str(out))
        self.assertGreater(midi.length, 0)
        notes = sum(1 for tr in midi.tracks for msg in tr if msg.type == "note_on")
        self.assertGreater(notes, 0)

    def test_missing_key_and_garbage_are_invalid(self):
        self.assertFalse(sp.score_abc("A2 C2 | E2 A2 |")["valid"])
        bad = sp.score_abc("X:1\nK:C\nV:1\nA2 @@@ |")
        self.assertFalse(bad["valid"])

    def test_chord_and_accidentals(self):
        abc = "X:1\nM:3/4\nL:1/4\nK:G\nV:1\n[^F2 A2]2 | z4 |\n"
        parsed = sp.parse_abc(abc)
        self.assertTrue(parsed["valid"], parsed["errors"])
        midis = [e["midi"] for e in parsed["events_by_voice"]["1"] if e["midi"] is not None]
        self.assertEqual(len(midis), 2)

    def test_fallback_is_valid_and_deterministic(self):
        a = sp.fallback_abc("Tema X")
        b = sp.fallback_abc("Tema X")
        self.assertEqual(a, b)
        self.assertTrue(sp.score_abc(a)["valid"])

    def test_ollama_abc_valid_and_repair(self):
        class FakeClient:
            calls = 0

            def chat(self, model=None, messages=None, format=None, options=None):
                FakeClient.calls += 1
                if FakeClient.calls == 1:
                    content = json.dumps({"abc": "sem cabecalho valido", "bpm": 90})
                else:
                    content = json.dumps({"abc": sp.fallback_abc(), "bpm": 100})
                return {"message": {"content": content}}

        import ollama as ollama_mod

        with patch("ollama_bridge.get_available_models", return_value=["qwen2.5:7b"]), \
             patch.object(ollama_mod, "Client", FakeClient):
            out = sp.ollama_abc("tema escuro", bars=4)
        self.assertEqual(out["source"], "ollama")
        self.assertTrue(out["validation"]["valid"])
        self.assertEqual(FakeClient.calls, 2)


if __name__ == "__main__":
    unittest.main()
