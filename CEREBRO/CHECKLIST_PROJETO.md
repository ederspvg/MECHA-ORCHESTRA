# CHECKLIST_PROJETO — Backlog SCRUM do MECHA-ORCHESTRA (CB999)

> Legenda: `[x]` concluído · `[~]` parcial/em andamento · `[ ]` pendente
> Populado na Primeira Montagem (Seção 0, Caso B) em 2026-12-14, respeitando o que já existe.
> **Nota estrutural:** não há `src/` nem `presets/` — engines na raiz (`audio_engine.py`, `tts_engine.py`, `ffmpeg_tools.py`, `ollama_bridge.py`, `app.py`, `mcps/`). Onde os templates dizem `src/`, ler "engines atuais (raiz), salvo migração aprovada".

## Épico 0 — Base (engines, web, MCP/CLI, ambiente uv)
- [x] Web studio FastAPI na porta 8080 (`app.py` + `iniciar.bat` + `static/`), rotas `/api/*` reais preservadas
- [x] Engine DSP/MIDI na raiz (`audio_engine.py`: escalas, butter/sosfilt, pink noise, delay/reverb, MIDI via midiutil)
- [x] Export/loudnorm via FFmpeg (`ffmpeg_tools.py`: `optimize_and_export`, `export_to_godot_folder`, crossfade de loop)
- [x] Blueprint Ollama com fallback determinístico (`ollama_bridge.py`)
- [x] Elenco de vozes versionado (`characters.json`, ids snake_case) + CRUD no web app
- [x] MCP próprio `mecha-audio` (stdio) + CLI em lote (`mcps/mecha_audio.py`, `mcps/mecha_audio_cli.py`, `mcps/mecha_config.json`) — contrato em `README_API.md`
- [x] Manifesto de lote de referência (`examples/mecha_manifest.example.json`, `contract_version: 1`)
- [x] Testes existentes versionados (`tests/test_mecha_service.py`, estilo unittest sobre `mcps.mecha_audio`)
- [x] Instalador legado preservado (`install_dependencies.py` + `requirements.txt`, via pip/venv)
- [x] **Primeira Montagem CB999 (Seção 0 Caso B):** `AGENTS.md`, `opencode.json`, `.python-version` (3.12), `pyproject.toml`, `.gitignore` reforçado, `CEREBRO/`, `.opencode/{skills,agents,commands,plugins}/`, `REFERÊNCIAS/`, `reference_library/schemas_catalog.jsonl`
- [x] Instalar `uv` nesta máquina (0.13.15 via WinGet; hardlink em `WinGet\Links` porque o symlink exigia admin) e rodar `uv sync` — Python **3.12.16** em `.venv` + `uv.lock` gerado (incluir `uv.lock` no commit)
- [x] Rodar `uv run pytest` — **13/13 passed** (41,94 s, pytest 9.2.0, Python 3.12.16)
- [~] `uv run ruff check` **vermelho no baseline legado**: 336 erros pré-existentes (UP006×175, BLE001×52, UP045×39, UP035×17, S110×16, I001×13, PLW1510×10, F401×6…); em `--select E,F`: E501×328, E402×29 (hack `sys.path` intencional em `mcps/`), F401×6, F841×2. Nenhum código alterado só para lint. Tarefa atômica própria: decidir `select`/`ignore` documentados (E501/E402) + aplicar `--fix` mecânicos com pytest de regressão
- [ ] Auditoria acústica matemática dos geradores atuais (NaN/RMS/Peak/loop) — nenhum áudio gerado validado nesta montagem
- [~] Commit local da Primeira Montagem autorizado pelo Mestre Éder (2026-12-14); **push não feito** — aguarda aprovação explícita (gate humano)

## Épico 1 — TTS Neural (falas realistas em CPU)
- [~] TTS atual via Edge (Microsoft) com perfis por gênero/espessura e correção v3.2.1-gender-fix (`tts_engine.py`: Antonio/Francisca/ThalitaMultilingual + reservas pt-PT) e FX por filtro FFmpeg (`clean|radio|cave|robot|monster|fina`)
- [~] Fallback documentado: retry mesmo gênero → pyttsx3 offline → gTTS, com `fallback_warning` (`README_API.md`)
- [ ] Piper TTS (`piper-tts`/`onnxruntime`, MIT) offline em pt-BR — modelos em `models/tts/` (gitignored)
- [ ] Kokoro-82M (`kokoro-onnx`, Apache-2.0) como alternativa expressiva
- [ ] Pós-processamento vocal DSP ampliado (rádio VHF, reverb de galeria, pitch/formant) integrado à API/MCP
- [ ] Timings word-level (hoje são por trecho/frase — limitação honesta já documentada)

## Épico 2 — REFERÊNCIAS/ + MIR + SQLite RAG (anti-plágio)
- [x] Estrutura vazia criada: `REFERÊNCIAS/{musicas,falas,sfx}/` + `REFERÊNCIAS/README.md` (originais fora do Git)
- [x] Catálogo portátil criado vazio: `reference_library/schemas_catalog.jsonl` (0 registros)
- [ ] Extrator MIR (`librosa`/`scipy`/`mutagen`): bpm, onset_density, key_scale, pitch_class_hist, chord_markov_matrix, HPSS, centroid, sub_bass_ratio, mfcc_summary, ADSR
- [ ] Ingestão incremental com hash SHA-256 (pula já indexados) via CLI/endpoint
- [ ] Banco `data/reference_library.sqlite` (tabela + FTS5 + `embedding_vec`) com rebuild automático a partir do `.jsonl`
- [ ] Busca RAG híbrida Top-K (FTS5 + cosseno NumPy; embedding Ollama `nomic-embed-text` ou fallback TF-IDF)
- [ ] Taxonomia completa por schema: `categoria`, `genero`, `estilo`, `clima`, `instrumentos_inferidos`, `voz_perfil`
- [ ] Testes de rebuild `.jsonl` → SQLite e de busca RAG (`audio-qa-acoustician`)

## Épico 3 — Combinador Híbrido Ollama + SoundFonts `.sf2`/FluidSynth
- [~] Planejador atual: `ollama_bridge.py` gera blueprint; sem RAG e sem fallback RAG→manifesto ainda
- [ ] Combinação/interpolação de schemas Top-K via Ollama local (ex.: `qwen2.5:7b`) com fallback 100% determinístico offline, emitindo `mecha_manifest.json` inédito
- [ ] Alinhar `DEFAULT_MODEL` do `ollama_bridge.py` aos modelos realmente instalados (ver `UPDATE.MD` [UPD-003])
- [ ] `fluidsynth` no PATH + `pyfluidsynth` nas dependências (ausentes nesta máquina/deps)
- [ ] SoundFonts livres CC0/MIT em `soundfonts/` (download local via instalador; nunca commitados)
- [ ] Render MIDI inédito via FluidSynth misturado a texturas DSP da raiz (assinatura própria, sem plágio)

## Épico 4 — Ponte Audacity / API / Godot
- [x] Contrato web real preservado (`app.py`): `GET /api/health`, `GET /api/voice-profiles`, `GET|POST /api/characters`, `POST /api/characters/delete`, `GET /api/tracks`, `POST /api/generate`, `POST /api/generate-dialogue`, `POST /api/mix`, `POST /api/export-godot`
- [x] Contrato MCP real preservado (`README_API.md`): `mecha_health`, `mecha_generate_{music,sfx,ambience,voice,song}`, `mecha_batch`, `mecha_job_status`, `mecha_cancel_job`, `mecha_list_voices`, `mecha_register_voice`, `mecha_selftest`
- [x] Exportação `.ogg` Vorbis 44,1 kHz com relatório/proveniência e idempotência por `params_hash` (`mcps/mecha_audio.py`)
- [ ] Rotas novas `/references/ingest` e `/references/compose` (planejadas na skill `mecha-api-godot-bridge`; ainda não existem — não confundir com as rotas atuais)
- [ ] Macros Nyquist (`.ny`) para Audacity (eco de galeria, fita K7, rádio) — ponte opcional, nunca bloqueante
- [ ] Auxiliar `mod-script-pipe` do Audacity com aviso limpo quando inativo
- [ ] Contrato de saída Godot 4 formalizado para `AudioDirector.gd` (ver `CONTRATOS_ENGINES.md`)

## Épico 5 — Presets de Jogos (começando por UUH-TAPERA)
- [x] Template agnóstico reutilizável (`examples/mecha_manifest.example.json`)
- [ ] Criar pasta `presets/` (planejada; não criada na montagem para não simular estrutura inexistente)
- [ ] `presets/uuh_tapera.manifest.json` exportando `.ogg` + `audio_manifest.json`
- [ ] Presets adicionais por jogo/projeto consumidor, sempre via manifesto versionado
