"""Benchmark de vozes faladas (Épico 7.0.3): mesmas falas PT em vários motores.

Gera WAVs comparáveis em output/voice_benchmark/ + benchmark_manifest.json
(motor, voz real, duração, RMS/peak) para escuta/escolha por personagem.
Motores Google entram como `skipped` honesto quando a chave não está no
ambiente (nunca lê .env diretamente — só variáveis já exportadas).
"""

import argparse
import json
import os
from pathlib import Path

import numpy as np
from scipy.io import wavfile

import tts_engine as te

LINES = [
    {"archetype": "narrador", "profile": "narrador", "effect": "clean",
     "text": "O caminho termina onde a mata fecha. Depois disso, só quem conhece a serra volta."},
    {"archetype": "clara", "profile": "fem_jovem", "effect": "clean",
     "text": "Tem alguém aí? Eu ouvi um barulho estranho atrás da serra."},
    {"archetype": "monstro", "profile": "monstro", "effect": "monster",
     "text": "Corre... a mata já conhece o teu nome."},
]

# (profile, voice_model) por arquétipo x engine local
_LOCAL_VOICES = {
    "piper": {"narrador": "pt_BR-cadu-medium", "clara": "pt_BR-faber-medium", "monstro": "pt_BR-cadu-medium"},
    "kokoro": {"narrador": "pm_alex", "clara": "pf_dora", "monstro": "pm_alex"},
}
_GOOGLE_ENGINES = {"gemini": "GEMINI_API_KEY", "google-cloud": "GOOGLE_CLOUD_TTS_API_KEY"}


def _metrics(path: Path) -> dict:
    sr, data = wavfile.read(str(path))
    samples = data.astype(float)
    if data.dtype == np.int16:
        samples /= 32768.0
    rms = float(np.sqrt(np.mean(samples**2))) if samples.size else 0.0
    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    return {
        "sample_rate": int(sr),
        "duration_s": round(len(data) / float(sr), 3) if sr else 0.0,
        "rms_dbfs": round(20 * float(np.log10(rms)), 2) if rms > 0 else -120.0,
        "peak_dbfs": round(20 * float(np.log10(peak)), 2) if peak > 0 else -120.0,
    }


def run_benchmark(out_dir: Path, engines: list[str]) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    entries: list[dict] = []
    for engine in engines:
        engine = engine.strip().lower()
        for line in LINES:
            base = {"engine": engine, "archetype": line["archetype"], "text": line["text"]}
            if engine in _GOOGLE_ENGINES:
                env_name = _GOOGLE_ENGINES[engine]
                if not os.environ.get(env_name):
                    entries.append({**base, "status": "skipped",
                                    "reason": f"{env_name} ausente no ambiente (provedor chega na 7.5B)"})
                    continue
                entries.append({**base, "status": "skipped",
                                "reason": "chave presente, mas provedor Google só é executado a partir da Sprint 7.5B"})
                continue
            voice_model = _LOCAL_VOICES.get(engine, {}).get(line["archetype"], "")
            dest = out_dir / f"{engine}_{line['archetype']}.wav"
            try:
                res = te.generate_neural_speech(
                    text=line["text"], output_wav=str(dest), voice=line["profile"],
                    effect=line["effect"], engine=engine, voice_model=voice_model,
                )
                if res.get("ok") and dest.exists():
                    entries.append({**base, "status": "ok", "path": dest.name,
                                    "actual_voice": res.get("actual_voice"),
                                    "requested_engine": res.get("requested_engine"),
                                    "fallback_warning": res.get("fallback_warning"),
                                    **_metrics(dest)})
                else:
                    entries.append({**base, "status": "failed", "reason": "síntese não produziu áudio utilizável"})
            except Exception as e:
                entries.append({**base, "status": "failed", "reason": str(e)[:300]})
    manifest = {"lines": LINES, "entries": entries}
    (out_dir / "benchmark_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="voice_benchmark")
    parser.add_argument("--out", dest="out", default="output/voice_benchmark")
    parser.add_argument("--engines", dest="engines", default="edge,piper,kokoro,gemini,google-cloud")
    args = parser.parse_args(argv)
    manifest = run_benchmark(Path(args.out), [e.strip() for e in args.engines.split(",") if e.strip()])
    for entry in manifest["entries"]:
        print(json.dumps(entry, ensure_ascii=False))
    ok = sum(1 for e in manifest["entries"] if e["status"] == "ok")
    print(json.dumps({"status": "ok", "generated": ok, "total": len(manifest["entries"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
