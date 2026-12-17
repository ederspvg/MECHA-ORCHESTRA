# CONTRATOS_ENGINES — Contratos de Saída para Jogos Clientes (CB999)

> Fonte da verdade vigente (conferida em 2026-12-14): `app.py`, `mcps/mecha_audio.py`, `mcps/mecha_config.json`, `README_API.md`, `examples/mecha_manifest.example.json`.
> ⚠️ Rotas `/health`, `/presets`, `/jobs/render-manifest`, `/jobs/{job_id}`, `/render/track` citadas como exemplo na skill 5.7 do bootstrap **não existem** neste repo — não usar.

## 1. Web Studio (FastAPI, `app.py`, porta 8080 — `iniciar.bat`)
- `GET /` (UI) · `GET /api/health` · `GET /api/voice-profiles` · `GET /api/characters` · `POST /api/characters` · `POST /api/characters/delete` · `GET /api/tracks`
- `POST /api/generate` (música/SFX/ambiente) · `POST /api/generate-dialogue` (vozes) · `POST /api/mix` · `POST /api/export-godot`
- **Épico 6 (congela em 6.0.4, implementa em 6.1/6.2):** `POST /api/references/ingest` (202 + `job_id`), `GET /api/references/jobs/{job_id}`, `GET /api/references/search`, `POST /api/references/compose` (draft sem renderizar)
- Elenco: `characters.json` na raiz, `id` snake_case obrigatório para voz via MCP/CLI.

## 2. MCP próprio `mecha-audio` (stdio) + CLI — contrato público para agentes/jogos
Registro no projeto consumidor: ver `README_API.md` (comando/cwd locais do MECHA; **não** gravar o caminho absoluto antigo `C:\DEV\GITHUB\...` em projeto novo — ajustar à máquina).
Tools: `mecha_health`, `mecha_generate_music`, `mecha_generate_sfx`, `mecha_generate_ambience`, `mecha_generate_voice` (`character_id` obrigatório), `mecha_generate_song`, `mecha_batch`, `mecha_job_status`, `mecha_cancel_job`, `mecha_list_voices`, `mecha_register_voice`, `mecha_selftest`.
**Épico 6 (6.1/6.2):** `mecha_ingest_references`, `mecha_reference_search`, `mecha_compose_from_references` (draft, sem renderizar).
CLI equivalente: `python -m mcps.mecha_audio_cli --manifest <arquivo> [--out-root <dir>] [--only ids] [--force] | --health | --list-voices | --selftest` (NDJSON + JSON final; exit 0/2/1).
- Worker único serial; `wait=true`/`timeout_s` com polling via `mecha_job_status` ao estourar.
- Escrita só dentro de `allowed_roots` (`mcps/mecha_config.json`; default `"<MECHA>/output"`) — fora disso `PATH_NOT_ALLOWED`.
- Tetos: SFX ≤ 30 s (engine sintetiza até 15 s/chamada), voz ≤ 2000 caracteres, música/ambiente/canção ≤ 600 s.
- Erros estruturados `{code, message}`: `MODEL_UNAVAILABLE`, `VOICE_NOT_FOUND`, `PATH_NOT_ALLOWED`, `INVALID_MANIFEST`, `INVALID_ITEM`, `GENERATION_FAILED`, `EXPORT_FAILED`, `CANCELLED`.

## 3. Manifesto por jogo (`mecha_manifest.json`, `contract_version: 1`)
Tipos: `music`, `sfx`, `ambience`, `voice`, `song`. `defaults` por tipo (ou globais) fixam `duration_s`/`loop`/`seed`/`loudness_lufs`.
Campos aditivos do Épico 6 (opcionais, default = comportamento atual): item `voice` aceita `tts_engine` (`edge|piper|kokoro`); item `music` aceita `render_engine` (`dsp|fluidsynth|hybrid`) e `soundfont`. Exemplo completo versionado: `examples/mecha_manifest.example.json`. Presets por jogo em `presets/` são **planejados** (Épico 5, começando por `UUH-TAPERA`) — ainda não existem.

## 4. Formato & qualidade do áudio entregue
- **Formato final:** `.ogg` Vorbis 44,1 kHz (`-q:a 4`) via `ffmpeg_tools.optimize_and_export`; intermediários WAV em `output/_work/<job_id>` apagados ao concluir.
- **Loudness medido por arquivo** (loudnorm iterativo): música/ambiente/voz/cancão **−16 LUFS**, SFX **−18 LUFS**, true-peak ≤ −1 dBTP, tolerância ±1 LU (`mcps/mecha_config.json`).
- **Loop:** crossfade circular + métricas (`loop_seamless`, `loop_metrics`) no relatório; crossfade encurta ~0,75 s.
- **Stems:** `_pad/_pulse/_motif` **simulados** por filtragem da mixagem (lowpass/banda/alta) — não são multitrack nativos.
- **Relatório/proveniência:** `<out_root>/mecha_report_<timestamp>.json` + append-only `output/mecha_provenance.jsonl` (sha256, `params_hash`, seed/`seed_used`, loudness/peak medidos, blueprint). **Idempotência:** mesmo `params_hash` + arquivo existente ⇒ `skipped`; `force=true` regenera.

## 5. Limitações honestas (registrar, nunca fingir)
- Seed só afeta música/cancão; SFX/ambiente/voz ignoram seed no engine atual ⇒ `seed_used: null`.
- Timings de voz: por trecho/frase + `word_timings` estimados proporcionais (`estimated_proportional`, MCP voice); não são word-level fornecidos pelo engine.
- Vozes pt-BR Edge hoje: Antonio (M), Francisca (F), ThalitaMultilingual (F) (+ Duarte/Raquel pt-PT reserva); grossa/fina = pitch/rate sobre a base.

## 6. Ponte Godot 4 / UUH-TAPERA (saída para o jogo)
- `ffmpeg_tools.export_to_godot_folder` + rota `POST /api/export-godot` copiam o `.ogg` final para a pasta do jogo; o lote gera relatório com paths prontos para o `AudioDirector.gd` montar sua tabela de clips.
- Contrato futuro (Épicos 4–5): `presets/uuh_tapera.manifest.json` → `.ogg` + `audio_manifest.json` (id, path, loop, loudness, peak, seed). Até lá, inventar esse arquivo **não** é permitido como se existisse.
- MCP externo Godot no `opencode.json` permanece **desativado** (`enabled: false` na forma compatível V1↔V2 vigente; ver `UPDATE.MD` [UPD-002]) — testes ao vivo só quando ele autorizar habilitar.

## 7. Tabela de licenças por modelo/provedor (Épico 7.0.1 — verificada em fontes primárias em 2026-12-17)

Classes p/ assets finais de projeto: **VERDE** = livre p/ uso comercial (com atribuição quando a licença pede) · **AMAREDO** = condicional (exige confirmação registrada: receita, atribuição, termos de serviço ou obrigação de engine) · **VERMELHO** = bloqueado em presets `commercial:true` (NC, pesquisa-somente, licença desconhecida/morta). A trava é consultada pelo bridge/quota_manager antes de renderizar (7.3/7.5); licença desconhecida = vermelho por padrão.

| Modelo / provedor | Licença (pesos/serviço) | Classe | Evidência / status |
|---|---|---|---|
| DSP próprio (`audio_engine.py`), FluidSynth CLI | próprio / LGPL-2.1 (binário, uso via subprocesso) | VERDE (uso interno/subprocesso) | repo local; MuseScore_General.sf2 **MIT** (licença em `soundfonts/`) |
| SSO (Sonatina Symphonic Orchestra, sfizz) | CC Sampling Plus 1.0 | AMARELO (ler `LICENSE` local; sem redistribuir samples isolados) | `models/orchestra-sso/LICENSE` |
| Kokoro-82M (+kokoro-onnx) | Apache-2.0 (pesos) / MIT (pacote) | VERDE | spike 6.3.1 (HF `hexgrad/Kokoro-82M`) |
| Piper — vozes `cadu`/`jeff` | CC0 (dataset+base) | VERDE (pesos) | HF `rhasspy/piper-voices` (MODEL_CARD/voices.json) |
| Piper — vozes `faber`/`kathleen`/`siwis` | CC0/CC-BY (cadeia) | VERDE c/ atribuição | idem (atribuição Hi-Fi TTS/SIWIS quando aplicável) |
| Piper — engine `piper-tts` ≥1.9 | **GPL-3.0-or-later** (pacote, não MIT) | AMARELO (embarcar/redistribuir o engine) | PyPI + `piper1-gpl` (spike 6.3.1) |
| Piper — `lessac`/`ryan`/`amy`/`tom` | research-only / BY-NC-SA / sem licença / AGPL | VERMELHO | idem — **não usar** |
| Edge TTS (serviço Microsoft) | Termos do serviço (não é licença de modelo) | AMARELO (revisar ToS p/ shipping) | uso atual interno; spike de termos na 7.0 |
| ACE-Step 1.5 (Turbo/Base/XL) | **MIT** | VERDE | GitHub `ACE-Music/ACE-Step-1.5` + tabela Mirli (verificado 2026-12-17) |
| Qwen3-TTS 0.6B/1.7B | **Apache-2.0** | VERDE | GitHub `QwenLM/Qwen3-TTS` (verificado; PT listado) |
| Stable Audio 3 (small/medium) | Stability AI Community License (código MIT ≠ pesos) | AMARELO (grátis <US$1M receita; confirmar antes de shipping) | README oficial + tabela Mirli (verificado) |
| MiniMax Music 3 | Community (condicional) | AMARELO | tabela Mirli (verificado) |
| Mirli/Soundbox (app) | MIT (app; **pesos de terceiros seguem as licenças acima**) | VERDE (app) | GitHub `mirli-ai/soundbox` (verificado) |
| audio.cpp (runtime) | própria do repo (modelos seguem licenças individuais; docs/model_licenses por família) | AMARELO por modelo | GitHub `0xShug0/audio.cpp` (verificado) |
| Chatterbox / Orpheus / OmniVoice | alegadas MIT/Apache por modelo (variam) | AMARELO até o spike 7.0.3 confirmar modelo/voz exatos | catálogo Mirli/audio.cpp; pacotes individuais **não** verificados nesta rodada |
| Seed-VC | código/pesos separados por variante | AMARELO (só `gpu_studio`; confirmar pesos) | catálogo audio.cpp (`seed_vc`) |
| HTDemucs / separação | MIT (código Demucs; pesos por variante) | AMARELO até spike confirmar variante | catálogo audio.cpp (`htdemucs`) |
| Google Gemini TTS (AI Studio) | Termos do serviço Gemini (tier gratuito pode usar dados p/ melhoria; direitos do áudio gerado a confirmar no spike) | AMARELO (opt-in, chave do Mestre) | docs oficiais `ai.google.dev/gemini-api/docs/speech-generation` (verificado 2026-12-17: modelos 3.8, v1beta, quotas dinâmicas/projeto) |
| Google Cloud TTS (Chirp 3 HD/Neural2/Studio/WaveNet) | Termos GCP; franquia mensal grátis, billing obrigatório | AMARELO (teto local 90% da franquia; custo pré-lote) | página oficial de pricing (verificado: 1M/1M/1M/4M chars) |
| NotaGen | MIT (código); pesos por escala | FORA do caminho principal (plano B pós-benchmark Ollama) | GitHub verificado (setup antigo torch/CUDA) |
| Dasheng-AudioGen (URL do pedido) | — | VERMELHO (link morto 404; via verificada = MiDashengLM-Gen no audio.cpp, licença do modelo a confirmar) | 404 em 2026-12-17 |
| DiffSinger + datasets de vozes | Apache-2.0 (código); datasets/vozes frequentemente NC/restritos | AMARELO/VERMELHO por voz (spike PT na 7.6) | não verificado nesta rodada |

> Nota: `README_API.md` §Épico 6 está desatualizado quanto a `render_engine` (falta `orchestra`, Sprint 6.10) — corrigir na documentação da 7.1.
