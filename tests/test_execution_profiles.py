import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import app as webapp
import execution_profiles as ep
from mcps import mecha_audio as svc
from mcps.mecha_audio_cli import main as cli_main


class ExecutionProfilesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mecha_mode_"))
        self.config = self.tmp / "mecha_config.json"
        self.state = self.tmp / "execution_mode.json"
        self.config.write_text(json.dumps({"execution_mode": "gpu_studio"}), encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k != ep.ENV_VAR}
        self._env_patch = patch.dict(os.environ, env, clear=True)
        self._env_patch.start()

    def tearDown(self):
        self._env_patch.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_precedence_item_env_local_config_default(self):
        self.assertEqual(ep.resolve_mode(config_path=self.config, state_path=self.state),
                         ("gpu_studio", "config"))
        ep.set_local_mode("noturno_qualidade", state_path=self.state)
        self.assertEqual(ep.resolve_mode(config_path=self.config, state_path=self.state),
                         ("noturno_qualidade", "local"))
        with patch.dict(os.environ, {ep.ENV_VAR: "diurno_rapido"}):
            self.assertEqual(ep.resolve_mode(config_path=self.config, state_path=self.state),
                             ("diurno_rapido", "environment"))
            self.assertEqual(ep.resolve_mode("noturno_qualidade", config_path=self.config,
                                             state_path=self.state), ("noturno_qualidade", "item"))
        missing = self.tmp / "sem-config.json"
        self.assertEqual(ep.resolve_mode(config_path=missing, state_path=self.tmp / "sem-local.json"),
                         ("diurno_rapido", "default"))

    def test_invalid_modes_raise(self):
        with self.assertRaises(ValueError):
            ep.normalize_mode("turbo-max")
        with self.assertRaises(ValueError):
            ep.set_local_mode("turbo-max", state_path=self.state)
        with self.assertRaises(ValueError):
            ep.resolve_mode("turbo-max", config_path=self.config, state_path=self.state)

    def test_thread_env_and_executors(self):
        env = ep.thread_env_for_mode("diurno_rapido")
        self.assertEqual(env["OMP_NUM_THREADS"], "4")
        self.assertIsNone(ep.executor_for("separation", "diurno_rapido")["executor"])
        self.assertEqual(ep.executor_for("separation", "noturno_qualidade")["executor"], "bridge_htdemucs")
        self.assertTrue(ep.executor_for("voice", "gpu_studio")["subprocess_isolation"])

    def test_resolve_item_mode_propagation_and_validation(self):
        out_root = svc.BASE_DIR / "output" / "_unittest_mode"
        out_root.mkdir(parents=True, exist_ok=True)
        self.addCleanup(shutil.rmtree, out_root, True)
        raw = {"id": "m1", "type": "music", "out": "m.ogg", "prompt": "tema", "mode": "noturno_qualidade"}
        resolved = svc._resolve_item(raw, {}, out_root)
        self.assertEqual(resolved["mode"], "noturno_qualidade")
        self.assertEqual(resolved["mode_source"], "item")
        raw["mode"] = "modo-invalido"
        with self.assertRaises(svc.MechaError) as cm:
            svc._resolve_item(raw, {}, out_root)
        self.assertEqual(cm.exception.code, "INVALID_ITEM")

    def test_web_endpoint_and_cli_status(self):
        state = ep.LOCAL_STATE_PATH
        previous = state.read_text(encoding="utf-8") if state.exists() else None
        self.addCleanup(lambda: state.unlink(missing_ok=True) if previous is None
                        else state.write_text(previous, encoding="utf-8"))
        client = TestClient(webapp.app)
        got = client.get("/api/execution-mode")
        self.assertEqual(got.status_code, 200)
        self.assertIn(got.json()["execution_mode"]["effective_mode"], ep.MODES)
        put = client.put("/api/execution-mode", json={"mode": "noturno_qualidade"})
        self.assertEqual(put.status_code, 200)
        self.assertEqual(put.json()["execution_mode"]["effective_mode"], "noturno_qualidade")
        bad = client.put("/api/execution-mode", json={"mode": "turbo"})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(cli_main(["--execution-mode-status"]), 0)


if __name__ == "__main__":
    unittest.main()
