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
- [x] Auditoria acústica matemática dos geradores atuais (NaN/RMS/Peak/loop) — executada nas Sprints 6.0.3/6.5 (`audit_batch.py` 12/12; revalidada nesta máquina em 2026-12-15 no re-render UUH-TAPERA)
- [x] Commit local da Primeira Montagem **feito** (`32bc4d1`, 2026-12-14); **push não feito** — aguarda aprovação explícita (gate humano)

## Épico 1 — TTS Neural (falas realistas em CPU)
- [~] TTS atual via Edge (Microsoft) com perfis por gênero/espessura e correção v3.2.1-gender-fix (`tts_engine.py`: Antonio/Francisca/ThalitaMultilingual + reservas pt-PT) e FX por filtro FFmpeg (`clean|radio|cave|robot|monster|fina`)
- [~] Fallback documentado: retry mesmo gênero → pyttsx3 offline → gTTS, com `fallback_warning` (`README_API.md`)
- [x] Piper TTS (`piper-tts`/`onnxruntime`) offline em pt-BR — modelos em `models/tts/` (gitignored) — executado na Sprint 6.3.2/6.3.4 (licença do pacote corrigida p/ GPL-3.0 em [UPD-009])
- [x] Kokoro-82M (`kokoro-onnx`, Apache-2.0) como alternativa expressiva — executado na Sprint 6.3.2/6.3.5
- [x] Pós-processamento vocal DSP ampliado (rádio VHF, reverb de galeria, pitch/formant) integrado à API/MCP — executado na Sprint 6.3.6 (`radio_static`/`entity_mod` + FX existentes)
- [x] Timings word-level **estimados proporcionais** (`word_timings`/`estimated_proportional` no MCP voice, por peso silábico dentro de cada trecho; não são fornecidos pelo engine) — 2026-12-15, testes em `tests/test_mecha_service.py`

## Épico 2 — REFERÊNCIAS/ + MIR + SQLite RAG (anti-plágio)
- [x] Estrutura vazia criada: `REFERÊNCIAS/{musicas,falas,sfx}/` + `REFERÊNCIAS/README.md` (originais fora do Git)
- [x] Catálogo portátil criado vazio: `reference_library/schemas_catalog.jsonl` (0 registros)
- [x] Extrator MIR (`librosa`/`scipy`/`mutagen`): bpm, onset_density, key_scale, pitch_class_hist, chord_markov_matrix, HPSS, centroid, sub_bass_ratio, mfcc_summary, ADSR — executado na Sprint 6.1.3
- [x] Ingestão incremental com hash SHA-256 (pula já indexados) via CLI/endpoint — executado na Sprint 6.1.6/6.1.7
- [x] Banco `data/reference_library.sqlite` (tabela + FTS5 + `embedding_vec`) com rebuild automático a partir do `.jsonl` — executado na Sprint 6.1.5/6.1.8
- [x] Busca RAG híbrida Top-K (FTS5 + cosseno NumPy; embedding Ollama `nomic-embed-text` ou fallback TF-IDF) — executado na Sprint 6.1.9 (cosseno sobre vetor acústico MIR)
- [x] Taxonomia completa por schema: `categoria`, `genero`, `estilo`, `clima`, `instrumentos_inferidos`, `voz_perfil` — executado na Sprint 6.1.2/6.1.4
- [x] Testes de rebuild `.jsonl` → SQLite e de busca RAG (`audio-qa-acoustician`) — executado na Sprint 6.1 (testes em `tests/test_references_service.py`)

## Épico 3 — Combinador Híbrido Ollama + SoundFonts `.sf2`/FluidSynth
- [~] Planejador atual: `ollama_bridge.py` gera blueprint; sem RAG e sem fallback RAG→manifesto ainda
- [x] Combinação/interpolação de schemas Top-K via Ollama local (ex.: `qwen2.5:7b`) com fallback 100% determinístico offline, emitindo `mecha_manifest.json` inédito — executado na Sprint 6.2.2/6.2.3
- [x] Alinhar `DEFAULT_MODEL` do `ollama_bridge.py` aos modelos realmente instalados (ver `UPDATE.MD` [UPD-003]) — executado na Sprint 6.2.1 (`resolve_ollama_model`)
- [x] `fluidsynth` no PATH + `pyfluidsynth` nas dependências — executado na Sprint 6.2.4 (binário oficial v2.6.4 pinado)
- [x] SoundFonts livres CC0/MIT em `soundfonts/` (download local via instalador; nunca commitados) — executado na Sprint 6.2.5 (MuseScore_General MIT)
- [x] Render MIDI inédito via FluidSynth misturado a texturas DSP da raiz (assinatura própria, sem plágio) — executado na Sprint 6.2.6/6.2.7

## Épico 4 — Ponte Audacity / API / Godot
- [x] Contrato web real preservado (`app.py`): `GET /api/health`, `GET /api/voice-profiles`, `GET|POST /api/characters`, `POST /api/characters/delete`, `GET /api/tracks`, `POST /api/generate`, `POST /api/generate-dialogue`, `POST /api/mix`, `POST /api/export-godot`
- [x] Contrato MCP real preservado (`README_API.md`): `mecha_health`, `mecha_generate_{music,sfx,ambience,voice,song}`, `mecha_batch`, `mecha_job_status`, `mecha_cancel_job`, `mecha_list_voices`, `mecha_register_voice`, `mecha_selftest`
- [x] Exportação `.ogg` Vorbis 44,1 kHz com relatório/proveniência e idempotência por `params_hash` (`mcps/mecha_audio.py`)
- [x] Rotas novas `/references/ingest` e `/references/compose` (planejadas na skill `mecha-api-godot-bridge`) — executadas como `/api/references/*` (decisão D2 da Sprint 6.1/6.2)
- [x] Macros Nyquist (`.ny`) para Audacity (eco de galeria, fita K7, rádio) — executado na Sprint 6.4.1 (ponte opcional, nunca bloqueante)
- [x] Auxiliar `mod-script-pipe` do Audacity com aviso limpo quando inativo — executado na Sprint 6.4.2 (detector não-bloqueante)
- [x] Contrato de saída Godot 4 formalizado para `AudioDirector.gd` (ver `CONTRATOS_ENGINES.md` §6 + `audio_manifest.json` da Sprint 6.5.7)

## Épico 5 — Presets de Jogos (começando por UUH-TAPERA)
- [x] Template agnóstico reutilizável (`examples/mecha_manifest.example.json`)
- [x] Criar pasta `presets/` — executado na Sprint 6.5
- [x] `presets/uuh_tapera.manifest.json` exportando `.ogg` + `audio_manifest.json` — executado nas Sprints 6.5.2/6.5.7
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
- [~] 6.5.6 **Gate de escuta do Mestre PENDENTE** (ele testa tudo no final, conforme sua instrução); ajustes só via novos params/seeds + `--only --force` — **áudios re-renderizados nesta máquina em 2026-12-15** (`output/uuh_tapera/`, auditoria 12/12) e prontos p/ escuta
- [x] 6.5.7 Entrega pronta p/ Godot: `.ogg` em `output/uuh_tapera/**` + `audio_manifest.json` (id→path/duração/loudness/peak/loop/seamless/seed/sha256) gerado pelo `audit_batch.py`; copiar p/ pasta do jogo via `export_to_godot_folder`/allowed_roots quando ele apontar o destino

### Sprint 6.6 — Escuta do Mestre, vozes secas, elenco UUH e referências do YouTube (2026-12-15)
- [x] 6.6.1 Vozes secas por padrão: removido `aecho` do efeito `radio` e da mixagem vocal da música cantada (`mix_vocal_with_music`); reverb de blueprint limitado (música/cancão ≤0,25, ambiente ≤0,35, SFX ≤0,15) no serviço MCP; preset UUH com narrador `cave`→`clean` (eco só em cena/efeito explícito: caverna, monstro, entidade)
- [x] 6.6.2 Elenco UUH registrado em `characters.json` (9 personagens com ids da lore + variante `dimitri_besta`; **Raimundo mudo** = sem falas, só cues não-verbais) e lote de teste `presets/uuh_cast_test.manifest.json` renderizado 43/43 (8 falantes × 5 falas Piper/Kokoro/Edge + 3 cues do Raimundo) em `output/uuh_cast_test/`
- [x] 6.6.3 Fixes de ambiente uv: `edge-tts`/`pyttsx3`/`gtts` declarados no `pyproject.toml` (fallback Edge estava sem pacote no `.venv`) e stdout UTF-8 na CLI (nomes com emoji/acentos quebram cp1252)
- [x] 6.6.4 `DEFAULT_REFS_DIR` resolvendo a pasta real `REFERÊNCIAS/` (o alias ASCII apontava p/ pasta inexistente — ingestão varria zero arquivos) + excerpt MIR de 60s por arquivo (duração total preservada no schema)
- [x] 6.6.5 Ingestão das referências locais do Mestre: **72 MP3s** em `REFERÊNCIAS/musicas/` indexados 72/72 no SQLite RAG (catálogo `.jsonl` exportado); busca RAG validada (top hit *EPIC Forest Battle* 152 BPM/D major)
- [x] 6.6.6 Download de referências do YouTube (`youtube_refs.py` + tool MCP `mecha_download_youtube_reference` + CLI `--youtube-reference`): URL única, playlist (primeiros N) ou busca; MP3 192k em `REFERÊNCIAS/<categoria>/` + ingestão incremental — provado com busca "Eivor Helvegen" (403s, indexado)
- [x] 6.6.7 Re-render seco das vozes do preset UUH (`--only` nas 4 falas + tema cantado, `--force`) + reauditoria 12/12 (`audio_manifest.json` integral restaurado)

### Sprint 6.7 — Consistência de timbre por personagem, vozes extras e cues do Raimundo (2026-12-15)
- [x] 6.7.1 Pitch pós-síntese p/ Piper/Kokoro (`_apply_pitch_shift` asetrate+atempo; antes os motores locais ignoravam `pitch_offset`) + emoções com pitch reduzido (medo +6Hz etc.) — timbre estável por personagem entre falas
- [x] 6.7.2 `pin_voice` em voz/cancão via MCP: só a voz primária do personagem (retries nela), sem troca silenciosa de timbre/fallback de gênero divergente
- [x] 6.7.3 Elenco UUH v2 (idades/personalidades): Clara jovem (`pf_dora` pitch+), Lucrécia mais velha/grave/lenta (`fem_idosa` Francisca travada), Dimitri (Piper jeff), Luiz (Piper faber), Samir (Edge Antonio grave/lento), Sylvie (Kokoro `ff_siwis` francês), Kitsune (`af_heart` + máscara rádio) — lote `presets/uuh_cast_test.manifest.json` re-renderizado **43/43** em `output/uuh_cast_test/`
- [x] 6.7.4 Vozes Piper pt-BR `jeff`/`faber` (medium, CC0) baixadas com SHA pinado no `fetch_piper_voices.py`; timbres Kokoro de outros idiomas (54 no pacote) utilizáveis sobre fonemas pt-BR
- [x] 6.7.5 Cues não-verbais dedicados p/ Raimundo (mudo): SFX `paper_scribble`/`soft_steps`/`gentle_taps` em `audio_engine.py` + campo `sfx_type` no manifesto (antes caíam em batidas/cliques genéricos)
- [x] 6.7.6 YouTube retestado com nova busca ("Heilung Anoana", 300s, MP3 em `REFERÊNCIAS/musicas/` + ingestão incremental 74 no catálogo) e RAG/compose validados sobre o acervo real (72 locais + downloads)

### Sprint 6.8 — Voz lobisomem do Dimitri + playlist temática e 10 músicas do personagem (2026-12-15)
- [x] 6.8.1 Efeito `werewolf` em `VOICE_EFFECTS` (pitch p/ baixo + ressonâncias nasais 900/2500Hz, sem eco) — F0 medido 146→105 Hz; 5 falas-teste do Dimitri (lento/grosso/anasalado) em `output/dimitri_voice_test/` via `presets/dimitri_wolf_voice_test.manifest.json`; **vozes do YouTube NÃO baixadas** (MIR não cria timbre — só estatísticas; timbre vem de DSP)
- [x] 6.8.2 Playlist do Mestre: IDs `PLX4kIjZ9iyKY` inexistente no YouTube (sondado) → baixadas pela lista de 20 títulos fornecida (18/20 na 1ª rodada, 20/20 após retry dos 403) em `REFERÊNCIAS/musicas/` + âncora SIAMÉS *The Wolf* já presente = **21 MP3s**; banco resetado a pedido (arquivos antigos apagados pelo Mestre) e re-ingerido (**21 schemas** no SQLite + `.jsonl`)
- [x] 6.8.3 Dez músicas do Dimitri (`presets/dimitri_theme.manifest.json`, temas Wolf/Jungle/Jaguar/Animal/Feral/Dark Gemini/Blood Moon/Moon Light × situações exploração/ação/calma; electro-pop/midtempo 115–125 BPM; DSP+FluidSynth hybrid) renderizadas **10/10** em `output/dimitri_theme/` (loudness ≈−16 LUFS, loops seamless nos itens de loop) + auditoria acústica **10/10** com `audio_manifest.json`
- [x] 6.8.4 RAG/compose revalidados sobre o acervo novo (busca "wolf jaguar jungle dark" → Jaws of the Jaguar 123 BPM/E minor; compose Ollama com fontes Rising Sun/Jungle/She Wolf)

### Sprint 6.9 — Correção pós-escuta: trilhas 100% instrumentais + voz humana grave/anasalada do Dimitri (2026-12-15)
- [x] 6.9.1 Manifesto do Dimitri refeito como **soundtrack instrumental** (10 itens `type: music`, sem `character_id`/`lyrics` — nada de música cantada) com timbres fixados por cena (`lead_timbre`/`bass_style`/`drum_style`/`melody_density` no manifesto têm prioridade sobre o blueprint)
- [x] 6.9.2 Humanização anti-"MIDI anos 80": jitter determinístico de ganho/timing (±8–15 ms) em baixo/lead/bateria do DSP, acentos de baixo, glue `tanh` na mixagem; MIDI do FluidSynth com velocidades/durações/timings humanizados por voz
- [x] 6.9.3 Re-render das 10 trilhas (`output/dimitri_theme/`, hybrid nas atmosféricas e DSP electro nas de ação; retry isolado da `dimitri_jaguar_acao` após `EXPORT_FAILED` por arquivo em uso) + auditoria acústica **10/10** com `audio_manifest.json` integral
- [x] 6.9.4 Voz humana do Dimitri refeita: novo efeito `deep_nasal` (ressonância 850/2500 Hz, **sem** pitch-drop de monstro e sem eco), base Piper faber, perfil `masc_grossa`, fala baixa/lenta; `dimitri_besta` mantém o `werewolf` p/ a forma transformada; lote `presets/dimitri_voice_human_test.manifest.json` 5/5 em `output/dimitri_voice_human/`
- [x] 6.9.5 Pitch pós-síntese (6.7.1) confirmado nas vozes humanas: deslocamentos totais de −22 a −38 Hz por emoção registrados no log do TTS, sem troca de voz (`pin_voice`)

### Sprint 6.12 — Trilha da Clara a partir de referências do YouTube (2026-12-16)
- [x] 6.12.1 Bases baixadas do YouTube p/ `REFERÊNCIAS/musicas/` (MP3, gitignored): *The Phantom of the Opera* (mix RD42JqdlTIbt4 — playlist de rádio com 618 itens; baixada a faixa-âncora), *BLOOD RAVE* (jcC-1xMgPTw, retry após 403) e *Blood Code* (qQEoevHhhbU) + ingestão MIR incremental (catálogo com 24 schemas)
- [x] 6.12.2 Schemas MIR das bases usados no manifesto: Phantom 117 BPM/D minor (tenso), Blood Rave 136 BPM (energico), Blood Code 117 BPM/D# minor (sombrio)
- [x] 6.12.3 Trilha da Clara `presets/clara_theme.manifest.json` — 3 faixas **100% instrumentais orquestrais** (exploração da câmara/fuga/ação, bpm/key do MIR de cada base, stems reais na faixa principal) renderizadas 3/3 em `output/clara_theme/` + auditoria acústica **3/3** com `audio_manifest.json`

---

## Épico 7 — Estúdio Multi-Hardware (modos Diurno/Noturno/GPU + bridge neural + vozes Google) (aprovado 2026-12-17)
> Decisões do Mestre: **D1** bridge-first (Mirli/audio.cpp como runtime neural único opcional); **D2** precedência item > estado local > config versionada (Noturno pontual por item sem trocar o modo global); **D3** bloquear o que não é livre p/ uso comercial (classes verde/amarelo/vermelho); **D4-rev** NotaGen fora do caminho principal (só plano B se a partitura via Ollama falhar; Ollama precisa escrever bem — benchmark na 7.0), DiffSinger testado **só p/ canto** (risco = repertório PT, não GPU); **D5** manter teto de volume atual (TP −1,5 no export = mais seguro); **D6** Noturno na CPU sem pressa (horas OK, fila persistente) e GPU emprestada só troca o executor — mesmos manifestos/personagens/partituras. Regras `AMBIENTE-BARDO-DEV.MD` integralmente mantidas (zero plágio, auditoria acústica, push só com aprovação).

### Sprint 7.0 — Spikes, licenças e benchmarks (gate)
- [x] 7.0.1 Tabela de licenças em `CONTRATOS_ENGINES.md` §7 (verde/amarelo/vermelho) com evidência primária: Mirli MIT + pesos por modelo, ACE-Step MIT, Qwen3-TTS Apache-2.0, Stable Audio 3 **Community** (não MIT nos pesos), Google Gemini/Cloud (docs oficiais conferidas — modelos 3.8/v1beta/franquias), Piper GPL-3 no pacote × CC0 por voz; Dasheng-AudioGen (URL) = 404 ⇒ via Mirli/audio.cpp; demais = spike, não premissa
- [x] 7.0.2 Benchmark de partitura Ollama: validador/conversor ABC→MIDI em `score_planner.py` (subset estrito). Sem few-shot os 7B falharam (0 válidos, 91–147 s); **com exemplo válido no prompt + regras anti-símbolo-de-acorde, `qwen2.5:7b` (29 notas, 49,7 s) e `qwen2.5-coder:7b` (48 notas/3 vozes, 64,4 s) geraram ABC válido** → caminho Ollama adotado (qualidade musical = escuta do Mestre); modelo maior fica p/ decisão de download dele
- [~] 7.0.3 Benchmark de vozes criado (`voice_benchmark.py`) e rodado com motores atuais: **9 WAVs** (edge/piper/kokoro × narrador/clara/monstro) em `output/voice_benchmark/` + manifesto; Google entrou como `skipped` honesto (sem chave) — candidatos bridge/Google completam na 7.5 p/ escolha final por personagem na escuta dele

### Sprint 7.1 — Seletor de modo (diurno_rapido / noturno_qualidade / gpu_studio)
- [x] 7.1.1 `execution_profiles.py`: resolver `(tipo × modo) → executor` + limites de threads por modo (diurno `OMP_NUM_THREADS=4` aplicado em subprocesso); default versionado `diurno_rapido` em `mecha_config.json`, estado local ignorado (`output/execution_mode.json`), precedência **item > env > local > config > default**
- [x] 7.1.2 Exposição: `GET/PUT /api/execution-mode`, CLI `--execution-mode/--execution-mode-status`, seletor na `static/`, campo opcional `"mode"` por item (validado e gravado no relatório como `execution_mode`/`mode_source`), health do MCP com o bloco completo; testes de precedência/backcompat verdes

### Sprint 7.2 — Fila persistente + subprocesso isolado + RAM
- [x] 7.2.1 `render_queue.py` + `output/render_queue.json` (escrita atômica tmp+replace, lock single-runner com roubo após 6 h, estados queued/running/done/failed/paused/waiting_quota_reset; `attempts`, `next_attempt_at`) + CLI `--queue-add-manifest/--queue-run/--queue-list/--queue-pause/--queue-resume/--queue-retry-failed`
- [x] 7.2.2 Worker em subprocesso por job (`render_worker.py`: kinds `manifest`/`ingest`, payload/result JSON, env de threads do modo), encerrando ao fim p/ devolver RAM; unload do Ollama (`keep_alive: 0` via `/api/generate`) só nos modos noturno/GPU antes de cada job; timeout por job no payload (default 7200 s)

### Sprint 7.3 — Bridge neural unificado (Mirli/audio.cpp)
- [x] 7.3.1 `neural_audio_bridge.py`: cliente HTTP do Mirli (`/api/health`, `/api/models`, `/api/generate`+jobs+`/files/<id>.wav`, `/api/speak`, download de modelo) com `NeuralBridgeUnavailable` estruturado e **fallback total** p/ motores atuais; runtime `audiocpp_cli` CPU instalado e verificado (`--list-devices`)
- [x] 7.3.2 Trava de licenças (`MODEL_LICENSES` + campo `commercial` do servidor): verde livre, amarelo exige `confirmed=True` em uso comercial, vermelho sempre bloqueado (teste não-comercial só c/ opt-in explícito); desconhecido = vermelho
- [~] 7.3.3 `fetch_neural_assets.py` pinado: **audio.cpp v0.9.8-mr3-acemusic CPU instalado** (zip 41 MB, SHA-256 impresso, exe/DLLs em `~/.local/bin`, `audiocpp_cli --list-devices` OK); instalador **Mirli 0.10.0 baixado** (34,6 MB, SHA-256 `25e2f6d8…`) — instalação interativa/manual pendente do Mestre (silencioso `/S` não aplicou), e os pesos GGUF baixam pelo próprio Mirli quando ele subir. Tarefas via bridge (generate/speak) implementadas e testadas c/ mock; separação/conversão exigem `sound_id` da biblioteca Mirli (upload não mapeado — spike na retomada)

### Sprint 7.4 — YouTube autônomo + manual
- [x] 7.4.1 Autônomo: `plan_youtube_queries` no Ollama (JSON c/ reparo + fallback determinístico) → `probe_search`/`filter_candidates` (teto de duração, sem lives) → download + MIR imediato; `category_counts` detecta lacuna (<3 schemas) e reforça a query; CLI `--youtube-autonomous`, API `POST /api/references/youtube/autonomous` (job)
- [x] 7.4.2 Manual: `POST /api/references/youtube` (URL/playlist/busca, job em background), CLI `--youtube-reference --ref-max-duration --cleanup`, UI na `static/` (campo YouTube + categoria) e **upload MP3/WAV** (`POST /api/references/upload` multipart, nome sanitizado + dedupe por SHA-256 antes de salvar)
- [x] 7.4.3 Limpeza pós-ingestão configurável (`keep` default | `quarantine` p/ `REFERÊNCIAS/_quarantine/<ts>/` | `delete_after_ingest` só dos arquivos baixados na chamada), aplicada só após ingestão concluída

### Sprint 7.5 — Vozes naturais (locais via bridge + Google)
- [~] 7.5A Locais via bridge: `engine="bridge"` no `tts_engine` delega ao `neural_audio_bridge.speak` (modelo por `voice_model`, default `qwen3-tts`); tags não-verbais normalizadas por backend (`normalize_tags_for_engine`: Gemini/bridge mantêm `<gasp>`…, locais viram pausa/remoção) e timbre travado sem troca silenciosa (falha bridge/Google c/ `pin_voice` = erro explícito). Síntese real Qwen/Chatterbox aguarda Mirli instalado + pesos (7.3) e a escuta do Mestre
- [x] 7.5B Google REST implementado (`google_tts.py`, sem SDK): Gemini `v1beta/interactions` (verbatim + `speech_metadata.style` + tags; WAV unário direto) e Cloud `v1/text:synthesize` (LINEAR16 24 kHz); desligáveis por `MECHA_GOOGLE_TTS_ENABLED`, chaves só do ambiente/`.env` local (leitura pelo programa; `.env.example` versionado, `.env` ignorado); campos `google_voice_id/style/provider` e `voice_style` no manifesto/personagens/web. **Chamada real pendente da chave do Mestre** (testes usam HTTP mockado)
- [x] 7.5C `quota_manager.py` (SQLite `data/quota_usage.sqlite`): contadores por provedor/bucket/dia-Pacífico (`ZoneInfo`, dep `tzdata`), mês e minuto; tetos locais Gemini RPD/RPM configuráveis (`GEMINI_TTS_MAX_*`) e Cloud mensais por família (90% da franquia, Instant Custom = 0); cache SHA-256 em `data/tts_cache/` **antes** da rede; `429` tipado (minuto c/ `RetryInfo` vs. diário → `next_quota_reset` meia-noite do Pacífico +5 min, integrável ao `waiting_quota_reset` da fila); chunking Cloud ≤ 4.500 bytes c/ crossfade de 10 ms

### Sprint 7.6 — Canto, canções completas e corais
- [~] 7.6.1 ACE-Step via bridge implementado: item `song` com `"song_engine": "ace-step"` gera canção completa (prompt+letra+seed, trava de licença) e **falha explícita** se o Mirli estiver indisponível; `separate_stems` no bridge (`POST /api/separate` + download por stem) pronto — render real aguarda Mirli+pesos (7.3)
- [x] 7.6.2 Coral SATB caseiro em `synthesize_choir` (4 naipes nas notas do acorde, vibrato/detune/panning/reverb; item `"choir": true`) + **canto diurno pyworld**: spike GO (wheel `pyworld 0.3.5` Windows/py3.12) e `melody_shift_wav` (WORLD forçando F0 às notas do blueprint) com teste real de deslocamento de F0
- [~] 7.6.3 DiffSinger/SoulX: **no-go PT por ora** — nenhuma voz acústica DiffSinger em português verificada (modelos/datasets zh/en; dataset próprio é projeto separado) e o SoulX do catálogo audio.cpp é zh/en/yue + SVC. Ficam como candidatos GPU se surgirem vozes PT; canto PT segue com ACE-Step (bridge), híbrido TTS+pyworld e coral SATB

### Sprint 7.7 — Partituras com IA + SoundFonts por estilo
- [x] 7.7.1 Planejador ABC (few-shot da 7.0.2) + `render_abc_wav`: ABC validado → MIDI → **FluidSynth real** e **orquestra sfizz+SSO real** (mapeamento voz→naipe em `orchestra.render_events_by_naipe`, stems reais por grupo)
- [~] 7.7.2 Catálogo `SOUNDFONT_PROFILES` em `fluidsynth_bridge.py` (orquestra = MuseScore_General MIT verificado; banda/eletrônica **vazios de propósito** até spike de licença/download por arquivo — perfil sem arquivo verificado falha explícito, nunca chute de URL); stems verticais já existem por naipe na orquestra e por filtro no DSP
- [x] 7.7.3 Stable Audio 3 via bridge: `render_engine: stable-audio` em música (small-music) e SFX (small-sfx) com trava Community (amarelo: `commercial`+`license_confirmed`), fallback DSP c/ warning quando indisponível/bloqueado

### Sprint 7.8 — SFX/ambientes naturais
- [x] 7.8.1 Dasheng/MiDasheng via bridge (`render_engine: dasheng` em SFX, licença vermelha ⇒ só teste não-comercial opt-in) com `_trim_trailing_silence` (corta após o último pico audível +50 ms) — testado c/ WAV real de 1 s + 1 s de silêncio
- [x] 7.8.2 Loop **equal-power** (sen/cos) no `_make_loopable` mantendo o micro-fade de borda; **`count` 1–8** no manifesto + `--count` na CLI (variantes determinísticas `_v2…` c/ seed+k via expansão no `run_manifest`); exportação **mono** (`"channels": "mono"`) p/ áudio 3D via `optimize_and_export(channels=)`; teto de volume atual (TP −1,5) mantido por decisão D5
