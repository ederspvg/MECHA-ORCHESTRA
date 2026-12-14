# ARQUITETURA_PIPELINE — Fluxo REFERÊNCIAS → MIR → SQLite/RAG → Ollama → DSP/SF2/TTS → OGG (CB999)

Legenda: **EXISTENTE** (no repo v3.2.1) · **PLANEJADO** (Épicos 1–5, ainda não implementado) · **NOVO** (criado na Primeira Montagem, infraestrutura)

```text
REFERÊNCIAS/{musicas,falas,sfx}/        (local, fora do Git)
        │  ingestão SHA-256 incremental ................ PLANEJADO (Épico 2)
        ▼
Extrator MIR (librosa/scipy/mutagen)     PLANEJADO  →  só schemas matemáticos
        │
        ├──► reference_library/schemas_catalog.jsonl   NOVO (vazio em 2026-12-14, versionado)
        └──► data/reference_library.sqlite (FTS5+vetor) PLANEJADO (gitignored, reconstruível do .jsonl)
        │
        ▼  busca RAG Top-K (FTS5 + cosseno NumPy) ...... PLANEJADO
Combinador Ollama local + fallback       EXISTENTE (sem RAG) → PLANEJADO (com RAG)
  (ollama_bridge.py: blueprint; offline ⇒ determinístico)
        │
        ▼  mecha_manifest.json (contract_version 1)
Motores (raiz, layout flat):
  ├── audio_engine.py   DSP/MIDI ......... EXISTENTE
  ├── SoundFonts .sf2 + FluidSynth ....... PLANEJADO (Épico 3; sem fluidsynth nesta máquina)
  ├── tts_engine.py     Edge TTS + FX ..... EXISTENTE (~) → Piper/Kokoro PLANEJADO (Épico 1)
  └── ffmpeg_tools.py   mix/loudnorm/export OGG ... EXISTENTE
        │
        ▼
.ogg Vorbis + mecha_report_*.json + mecha_provenance.jsonl ... EXISTENTE
        │
        ├──► Web Studio 8080 (app.py /api/*) .......... EXISTENTE
        ├──► MCP mecha-audio + CLI (mcps/) ............ EXISTENTE
        └──► export_to_godot_folder → jogo (Godot 4) .. EXISTENTE (básico) / presets PLANEJADO
```

## Mapa de arquivos reais (não há `src/`)

| Camada | Arquivo(s) | Estado |
|---|---|---|
| Web/API HTTP | `app.py`, `static/`, `iniciar.bat` (8080) | EXISTENTE |
| DSP/MIDI | `audio_engine.py` (escalas/`SCALES`, `_lowpass/_bandpass`, pink noise, reverb, `synthesize_*`) | EXISTENTE |
| TTS/FX vocal | `tts_engine.py` (perfis Edge, filtros `radio/cave/robot/monster/fina`), `characters.json` | EXISTENTE (~) |
| Export/master | `ffmpeg_tools.py` (loudnorm, loop crossfade, `export_to_godot_folder`) | EXISTENTE |
| Planejamento | `ollama_bridge.py` (blueprint + fallback; ver pendência de nome de modelo em `UPDATE.MD` [UPD-003]) | EXISTENTE |
| MCP/CLI lote | `mcps/mecha_audio.py`, `mcps/mecha_audio_cli.py`, `mcps/mecha_config.json`, `mcps/ffmpeg_wrapper.py`, `mcps/ollama_integration.py` | EXISTENTE |
| Config ambiente | `pyproject.toml` + `.python-version` (3.12/uv, NOVO), `requirements.txt` + `install_dependencies.py` (legado preservado) | NOVO / EXISTENTE |
| Memória CB999 | `CEREBRO/`, `AGENTS.md`, `opencode.json`, `.opencode/` | NOVO |
| Referências/RAG | `REFERÊNCIAS/`, `reference_library/schemas_catalog.jsonl`, `data/*.sqlite`, `presets/` | NOVO (vazio) / PLANEJADO |

## Invariantes

1. **Uma geração por vez** (worker serial do MCP; CPU local) — lotes longos via polling `mecha_job_status`.
2. **`src/` não existe:** qualquer migração da raiz para `src/` é tarefa atômica separada, com imports/testes/`README_API.md` atualizados juntos.
3. **Anti-plágio:** entre `REFERÊNCIAS/` e a síntese só passam schemas (`.jsonl`/SQLite); áudio original nunca entra no pipeline de saída nem no Git.
4. **Validação:** `uv run pytest` + `uv run ruff check` + auditoria acústica (NaN/RMS/Peak/loop) antes de marcar qualquer item do checklist como `[x]`.
