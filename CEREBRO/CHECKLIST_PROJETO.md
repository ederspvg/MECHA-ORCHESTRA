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
- [~] `uv run ruff check` **vermelho no baseline legado**: 336 erros pré-existentes (UP006×175, BLE001×52, UP045×39, UP035×17, S110×16, I001×13, PLW1510×10, F401×6…); em `--select E,F`: E501×328, E402×29 (hack `sys.path` intencional em `mcps/`), F401×6, F841×2. Nenhum código alterado só para lint. Perfil E/F definido e verde na tarefa **6.0.1** (Épico 6); aplicar `--fix` das regras expandidas com pytest de regressão na **6.0.2**
- [ ] Auditoria acústica matemática dos geradores atuais (NaN/RMS/Peak/loop) — nenhum áudio gerado validado nesta montagem
- [x] Commit local da Primeira Montagem **feito** (`32bc4d1`, 2026-12-14); **push não feito** — aguarda aprovação explícita (gate humano)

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

---

## Épico 6 — Plataforma Agnóstica Avançada (TTS Neural + RAG/Ollama/SF2 + Audacity/QA) → 1º caso UUH-TAPERA
> Aprovado pelo Mestre Éder em 2026-12-14 ("pode começar"). Consolida/detalha os Épicos 1–5 em ordem executável (D1) — tarefas correspondentes acima são a base histórica; execução segue as Sprints 6.x. Decisões: rotas web novas sob `/api/references/*` + tools MCP (D2); ordem QA→RAG→Ollama/SF2→TTS→Audacity→UUH (D3); Piper primário e Kokoro condicionado a spike de idioma/voz (D4); spike escolhe 1 SoundFont GM livre com licença/hash registrados (D5); inventário UUH vem depois (D6). Engines na **raiz** (não há `src/`). Gate de cada sprint: `uv run pytest` + `uv run ruff check` (perfil 6.0) verdes, registro em `UPDATE.MD`/`STATUS_SESSAO.md`, commit local (push só com aprovação).

### Sprint 6.0 — Fundação QA & contratos (gate de entrada)
- [x] 6.0.1 Baseline Ruff: perfil acordado no `pyproject.toml` (`select E,F`; `E501` global ignorado = legado de linhas longas; `E402` por-arquivo só em `mcps/*.py` = bootstrap `sys.path` intencional) + micro-fixes F401×6/F841×2 → `uv run ruff check` **All checks passed!**, pytest 13/13
- [x] 6.0.2 `--fix` mecânicos (UP006/UP045/UP035/UP037/I001 + F401 residual) em lote isolado → 247 correções, pytest sem regressão; `UP,I` incorporados ao perfil (`E,F,UP,I`). BLE/S/PL/SIM ficam fora de propósito (fallback legado intencional, revisão manual caso a caso)
- [x] 6.0.3 Harness acústico em `tests/acoustic_audit.py` + 7 testes em `tests/test_acoustic_audit.py`: helper (zero NaN/Inf, RMS > −45 dBFS, Peak ≤ −0,3 dBFS, seam de loop < 0,01) com fixtures sintéticas (silêncio/clipping/NaN/clique/estéreo)
- [x] 6.0.4 Contratos aditivos congelados (`contract_version` continua 1): `voice.tts_engine`, `music.render_engine`/`soundfont`, rotas `/api/references/*`, tools MCP e flags CLI em `README_API.md` + `CONTRATOS_ENGINES.md`

### Sprint 6.1 — `REFERÊNCIAS/` + MIR + SQLite RAG (depende: 6.0)
- [x] 6.1.1 Deps `librosa` 1.0.1 + `mutagen` 1.48.1 no uv (Python 3.12, wheels OK); APIs conferidas no librosa 1.0 (`feature.tempo`, HPSS sobre STFT)
- [x] 6.1.2 Schema v1 em `references_service.py` (campos de `SPECS_SOM_REFERENCIAS.md`, `rel_path` relativo/portátil) → testes de roundtrip/ingestão
- [x] 6.1.3 Extrator MIR (`extract_mir`): bpm, onset_density, key_scale (Krumhansl), pitch_class_hist, chord_markov_matrix, HPSS, centroid, sub_bass_ratio, MFCC summary/std, ADSR estimado → fixture WAV sintética
- [x] 6.1.4 Taxonomia por categoria/pasta + tags ID3 via mutagen; `voz_perfil` por f0 mediano (falas) → fixtures
- [x] 6.1.5 SQLite `data/reference_library.sqlite` idempotente (tabela + FTS5 com probe, `embedding_vec` JSON)
- [x] 6.1.6 Ingestão SHA-256 incremental (pula inalterados, isola erro por arquivo) + CLI `--ingest-references`
- [x] 6.1.7 Job no worker serial MCP (`mecha_ingest_references`) + web `POST /api/references/ingest` (202 + job_id, polling em `GET /api/references/jobs/{id}`) com **botão na UI**; busca `GET /api/references/search` + tool `mecha_reference_search` + CLI `--references-search`
- [x] 6.1.8 Rebuild automático `.jsonl` → SQLite (`ensure_store` por contagem; export canônico a cada ingestão) — testado apagando o `.sqlite`
- [x] 6.1.9 Busca RAG Top-K: FTS5 + cosseno NumPy (vetor acústico 18 dims de `feature_vector`) → testes de ranking/rebuild

### Sprint 6.2 — Planejador Ollama + FluidSynth/SF2 (depende: 6.1)
- [x] 6.2.1 Modelo Ollama alinhado: `resolve_ollama_model` (env `MECHA_OLLAMA_MODEL` > explícito > preferidos instalados `qwen2.5:7b`… > default), health reporta o resolvido
- [x] 6.2.2 Planejador em `ollama_bridge` (`compose_manifest_from_schemas` com 1 reparo + normalização/tetos; `fallback_manifest_from_schemas` determinístico por hash) → testes mockado/offline
- [x] 6.2.3 `POST /api/references/compose` + tool MCP `mecha_compose_from_references` + CLI `--compose-from-references`; retorno é manifesto-draft validado (sem renderizar)
- [x] 6.2.4 FluidSynth instalado: binário oficial v2.6.4 no PATH (zip pinado SHA-256 `c61d0a5d…`, via `fetch_fluidsynth_assets.py`) + `pyfluidsynth==1.4.0` importando a DLL; ausente ⇒ `FluidSynthUnavailable` tipado e fallback DSP com warning no blueprint; health expõe `fluidsynth{available,version,soundfonts}`
- [x] 6.2.5 SoundFont **MuseScore_General.sf2** (MIT, licença em `soundfonts/MuseScore_General_License.md`; 215.614.036 bytes, SHA-256 pinado `ee51d2c4…` no instalador) baixado p/ `soundfonts/` (ignorado)
- [x] 6.2.6 MIDI inédito (`fluidsynth_bridge.build_midi`: pad/bass/melodia/drums por programa GM do blueprint) → FluidSynth CLI (subprocesso c/ timeout) aparado p/ duração contratada → mix DSP no modo hybrid → testes unitários + smoke real com auditoria acústica (RMS/NaN) e híbrido ponta-a-ponta auditado (RMS −23,0 dBFS, peak −5,5 dBFS)
- [x] 6.2.7 Campo aditivo `render_engine: dsp|fluidsynth|hybrid` (+`soundfont`) no manifesto/tool `mecha_generate_music`, validado em `_resolve_item`, default `dsp` — relatório grava `render_actual`/`render_warning`

### Sprint 6.3 — Piper/Kokoro TTS + cadeia DSP vocal (independente; paralela a 6.1/6.2 após 6.0)
- [x] 6.3.1 Spike de vozes executado (subagente, fontes primárias HF/GitHub/PyPI verificadas): Piper GO pt-BR/en/fr com vozes de cadeia limpa; Kokoro pt-BR GO condicional (vozes `pf_dora/pm_alex/pm_santa`); **desvio de licença**: `piper-tts` 1.9.1 é GPL-3.0-or-later (não MIT) e licença é por voz — registrado em [UPD-009]
- [x] 6.3.2 Deps no uv: `piper-tts==1.9.1` (+onnxruntime), `kokoro-onnx==0.6.1` + `misaki-fork` + `phonemizer` (G2P espeak pt-BR provado no Windows); modelos locais via `fetch_piper_voices.py` (catálogo c/ licença+SHA-256 pinado do `pt_BR-cadu-medium`: `d5a662e3…`, CC0) e `fetch_kokoro_assets.py` (v1.0 Apache-2.0, hashes pinados) em `models/tts/` (ignorado)
- [x] 6.3.3 Abstração no `tts_engine.py`: `generate_neural_speech(engine="edge"|"piper"|"kokoro", voice_model=)` preserva o default Edge e a cadeia de fallback (falha local ⇒ Edge com `fallback_warning`); `characters.json` aceita `tts_engine`/`voice_model` por personagem (`character_voice_config` + web)
- [x] 6.3.4 Síntese Piper offline (cache de voz, `length_scale` pela taxa do perfil) com chunking existente do manifesto/diálogo, normalização de pico (−1 dBFS) e reamostragem 44,1 kHz — teste real pt-BR verde
- [x] 6.3.5 Kokoro atrás da mesma abstração via fonemas espeak/misaki (caminho pt-BR do spike; fallback p/ `create(lang=)`), vozes `pf_dora/af_heart/ff_siwis` por idioma — teste real pt-BR verde
- [x] 6.3.6 FX novos: `radio_static` (bandpass + cama `anoisesrc` amixada dedicada) e `entity_mod` (pitch-down + flanger + eco) em `VOICE_EFFECTS` → testes acústicos reais; **gate de escuta do Mestre fica p/ o teste final dele** (áudios de smoke em `output/`)
- [x] 6.3.7 API/manifesto/MCP: `tts_engine`/`voice_model` opcionais no item `voice`/`song` (validados, default Edge), tool `mecha_generate_voice`, web (`GenerateRequest`/personagens) e exemplo do manifesto; testes mockados (sem download) + reais (modelos presentes) em `tests/test_tts_engines.py`

### Sprint 6.4 — Audacity (independente)
- [x] 6.4.1 Gerador `audacity_bridge.build_nyquist_plugin` (presets `radio_lofi`, `cave_echo`, `tape_k7`, `entity_spectral`; parâmetros numéricos validados/clampados, header Nyquist v4) → snapshot tests; `write_macros`/CLI `--export-audacity-macros` (4 `.ny` reais em `output/audacity_macros/`); execução no Audacity é teste final do Mestre (app ausente nesta máquina)
- [x] 6.4.2 `mod-script-pipe` opcional: detector não-bloqueante (`WaitNamedPipe` timeout 0, nunca abre escrita) com relatório `{available,pipe,checked,reason}` + CLI `--audacity-pipe-check` — nesta máquina `available:false` limpo, pipeline segue headless

### Sprint 6.5 — 1º caso real: `presets/uuh_tapera.manifest.json` (depende dos assets necessários de 6.1–6.3)
- [~] 6.5.1 Inventário inicial autônomo criado (Mestre delegou seguir sem perguntas e testar no final): 2 músicas (hybrid/fluidsynth), 2 ambiências, 3 SFX, 4 falas (Piper/Kokoro + FX) e 1 tema cantado — **sujeito a ajuste no teste final dele** (ids/durações/bpm/key/clima/personagens/loudness/path no manifesto)
- [x] 6.5.2 `presets/uuh_tapera.manifest.json` criado (`contract_version: 1`, seeds por item, defaults −16/−18 LUFS)
- [x] 6.5.3 Validação via `validate_manifest_file` + CLI `--validate-manifest` (schema + resolução + personagens existentes) → 12/12 válidos; testes em `tests/test_uuh_preset.py` (incl. personagem inexistente ⇒ exit 1)
- [x] 6.5.4 Render em lote via CLI p/ `output/uuh_tapera/` → **12/12 ok** (relatório `mecha_report_final.json` mescla rerender `--only --force` da ambiência); proveniência em `mecha_provenance.jsonl`/registry
- [x] 6.5.5 Auditoria acústica por item via `audit_batch.py` (NaN/RMS/Peak/seam de loop no OGG decodificado + loudness medido do relatório) → **12/12 aprovados** após micro-fade de borda de 100 ms no `_make_loopable` (falhas iniciais de seam 0,02–0,22 corrigidas e re-renderizadas)
- [~] 6.5.6 **Gate de escuta do Mestre PENDENTE** (ele testa tudo no final, conforme sua instrução); ajustes só via novos params/seeds + `--only --force`
- [x] 6.5.7 Entrega pronta p/ Godot: `.ogg` em `output/uuh_tapera/**` + `audio_manifest.json` (id→path/duração/loudness/peak/loop/seamless/seed/sha256) gerado pelo `audit_batch.py`; copiar p/ pasta do jogo via `export_to_godot_folder`/allowed_roots quando ele apontar o destino
