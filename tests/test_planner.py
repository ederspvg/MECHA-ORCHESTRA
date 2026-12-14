import json
import os
import unittest
from unittest.mock import patch

import ollama_bridge as ob
from mcps import mecha_audio as svc

SCHEMA = {
    "categoria": "music", "bpm": 96.0, "key_scale": "A minor", "clima": "tenso",
    "content_sha256": "deadbeef", "genero": "mid-tempo", "estilo": "warm",
    "onset_density": 2.0, "spectral_centroid_hz": 1100.0, "sub_bass_ratio": 0.3,
    "duration_s": 30.0, "rel_path": "REFERENCIAS/musicas/x.wav",
}


class _FakeClient:
    responses = []
    calls = 0

    def __init__(self):
        pass

    def chat(self, model=None, messages=None, format=None, options=None):
        _FakeClient.calls += 1
        content = _FakeClient.responses.pop(0)
        return {"message": {"content": content}}


class OllamaModelResolutionTests(unittest.TestCase):
    def test_prefers_installed_qwen25(self):
        avail = ["gemma4:12b", "qwen2.5-coder:7b", "qwen2.5:7b"]
        self.assertEqual(ob.resolve_ollama_model(avail), "qwen2.5:7b")

    def test_env_override_wins(self):
        with patch.dict(os.environ, {"MECHA_OLLAMA_MODEL": "llama3.1:8b"}):
            self.assertEqual(ob.resolve_ollama_model(["qwen2.5:7b"]), "llama3.1:8b")

    def test_explicit_available_and_default_fallback(self):
        self.assertEqual(ob.resolve_ollama_model(["a", "b"], explicit="b"), "b")
        self.assertEqual(ob.resolve_ollama_model([], explicit=""), "qwen2.5:7b")


class ComposeManifestTests(unittest.TestCase):
    def setUp(self):
        _FakeClient.responses = []
        _FakeClient.calls = 0

    def test_ollama_valid_manifest_normalised(self):
        _FakeClient.responses = [json.dumps({"items": [
            {"id": "Tema Negrume", "type": "music", "out": "music/tema.ogg",
             "prompt": "dark drone", "duration_s": 20, "seed": 42}]})]
        with patch.object(ob, "get_available_models", return_value=["qwen2.5:7b"]), \
             patch.object(ob.ollama, "Client", _FakeClient):
            out = ob.compose_manifest_from_schemas("tema escuro", [SCHEMA], duration_s=20)
        self.assertIsNotNone(out)
        self.assertEqual(out["planner"], "ollama")
        item = out["manifest"]["items"][0]
        self.assertEqual(item["id"], "tema_negrume")
        self.assertEqual(item["seed"], 42)

    def test_ollama_repair_attempt_succeeds_second_time(self):
        _FakeClient.responses = [
            "não-json",
            json.dumps({"items": [{"type": "sfx", "prompt": "passo", "duration_s": 99}]}),
        ]
        with patch.object(ob, "get_available_models", return_value=["qwen2.5:7b"]), \
             patch.object(ob.ollama, "Client", _FakeClient):
            out = ob.compose_manifest_from_schemas("passo na grama", [SCHEMA])
        self.assertIsNotNone(out)
        self.assertEqual(_FakeClient.calls, 2)
        item = out["manifest"]["items"][0]
        self.assertEqual(item["type"], "sfx")
        self.assertLessEqual(item["duration_s"], 30.0)  # teto aplicado na normalização

    def test_fallback_deterministic_seed_and_fields(self):
        a = ob.fallback_manifest_from_schemas("tema escuro", [SCHEMA], duration_s=25)
        b = ob.fallback_manifest_from_schemas("tema escuro", [SCHEMA], duration_s=25)
        self.assertEqual(a, b)
        item = a["items"][0]
        self.assertEqual(item["type"], "music")
        self.assertEqual(item["bpm"], 96)
        self.assertEqual(item["musical_key"], "A")

    def test_service_falls_back_when_ollama_unavailable(self):
        with patch.object(svc, "search_references",
                          return_value=[{"score": 1.0, "schema": SCHEMA}]), \
             patch.object(svc, "compose_manifest_from_schemas", return_value=None):
            out = svc.compose_from_references("tema escuro", top_k=3, duration_s=25)
        self.assertEqual(out["planner"], "fallback")
        self.assertEqual(out["manifest"]["contract_version"], 1)
        self.assertEqual(out["sources"][0]["key_scale"], "A minor")


if __name__ == "__main__":
    unittest.main()
