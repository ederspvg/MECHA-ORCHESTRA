# MECHA-ORCHESTRA — API para agentes (MCP + CLI headless)

O motor de áudio do MECHA (`audio_engine.py`, `tts_engine.py`, `ffmpeg_tools.py`,
`ollama_bridge.py`) exposto como **servidor MCP `mecha-audio`** e **CLI em lote**,
gerando música, SFX, ambientes, vozes e músicas cantadas para jogos (Godot), com
relatório auditável, idempotência e proveniência. O app web (`app.py`/`iniciar.bat`)
continua funcionando normalmente e não foi alterado estruturalmente.

- Servidor MCP: `mcps/mecha_audio.py` (servidor **`mecha-audio`**, transporte stdio)
- CLI: `mcps/mecha_audio_cli.py` (mesma camada de serviço do MCP)
- Configuração: `mcps/mecha_config.json` (`allowed_roots`, tetos, loudness alvo)
- Elenco de vozes: `characters.json` (raiz do MECHA, com `id` snake_case por personagem)

## Como registrar no OpenCode (projeto consumidor)

Cole no `opencode.json` do **seu projeto/jogo** (não precisa mexer no MECHA a não ser
o `cwd`): mesmo padrão do `godot-mcp` — comando local, cwd fixo, startup amplo.

```jsonc
{
  "mcp": {
    "servers": {
      "mecha-audio": {
        "type": "local",
        "command": [
          "C:\\DEV\\GITHUB\\MECHA-ORCHESTRA\\venv\\Scripts\\python.exe",
          "C:\\DEV\\GITHUB\\MECHA-ORCHESTRA\\mcps\\mecha_audio.py"
        ],
        "cwd": "C:\\DEV\\GITHUB\\MECHA-ORCHESTRA",
        "protocol": "legacy",
        "timeout": { "startup": 60000 }
      }
    }
  }
}
```

Ajuste os caminhos se o MECHA estiver em outra pasta. Depois recarregue (`/reload`)
ou reinicie o OpenCode e confira com `/mcps`.

> Para gerar **direto para dentro do jogo**, registre a pasta de áudio do jogo em
> `allowed_roots` no `mcps/mecha_config.json` (ex.: `"C:\\MeuJogo\\assets\\audio"`),
> além do default `"<MECHA>/output"`. Escrita fora das raízes é rejeitada
> (`PATH_NOT_ALLOWED`), inclusive path traversal com `..`.

## Tools MCP (`mecha-audio`)

Todas as gerações passam por **um único worker serial** (CPU local; nada em paralelo).
Com `wait=true` a tool aguarda até `timeout_s`; se estourar, devolve
`{job_id, status:"running"}` para polling via `mecha_job_status`.

| Tool | Parâmetros principais | Retorno |
|---|---|---|
| `mecha_health` | — | `contract_version`, `mecha_version`, `models[{name,loaded,version}]`, `voices_count`, `ffmpeg_ok`, `ollama_ok`, `queue{running,pending}`, `allowed_roots`, `capabilities{music,sfx,ambience,voice,song,stems}`, `avg_seconds_by_type` |
| `mecha_generate_music` | `prompt`, `out_name\|out_path`, `duration_s=30`, `mood`, `bpm?`, `musical_key?`, `loop=true`, `stems?["pad","pulse","motif"]`, `seed?`, `wait=true`, `timeout_s=600`, `force=false` | `job_id, status, path, duration_s, bpm, loudness_lufs, peak_db, loop_seamless, seed_used` (+ `stems[]` se pedidos) |
| `mecha_generate_sfx` | `prompt`, saída, `duration_s=2`, `loop=false`, `seed?`, `wait`, `timeout_s`, `force` | idem (seed ignorada pelo engine de SFX → `seed_used: null`) |
| `mecha_generate_ambience` | `prompt`, saída, `duration_s=60`, `loop=true`, `seed?`, `wait`, `timeout_s`, `force` | idem |
| `mecha_generate_voice` | `text`, **`character_id` (obrigatório)**, saída, `emotion?`, `voice_effect?`, `pitch_offset?`, `rate_offset?`, `seed?`, `wait`, `timeout_s`, `force` | idem + `timings:[{text,start_s,end_s}]` por trecho (texto longo é dividido em frases e reunido) |
| `mecha_generate_song` | `lyrics` (seções `[verso]/[refrão]/[ponte]`), `style_prompt`, saída, `character_id?` (vazio = instrumental), `bpm?`, `mood?`, `duration_s?`, `seed?`, `wait`, `timeout_s`, `force` | idem + `blueprint.lyric_structure` |
| `mecha_batch` | `manifest_path`, `out_root?`, `only?[ids]`, `force=false`, `wait=true`, `timeout_s=3600` | `job_id, report_path, items:[{id,status,path,error?}]` |
| `mecha_job_status` | `job_id` | `{status: queued\|running\|done\|error\|cancelled, progress_pct?, stage, started_at, finished_at, result?, error?}` |
| `mecha_cancel_job` | `job_id` | snapshot do job (cancelamento cooperativo entre etapas/itens) |
| `mecha_list_voices` | — | elenco de `characters.json`: `id, name, profile/voice_profile, effect/voice_effect, pitch_offset, rate_offset, description, lang` |
| `mecha_register_voice` | `id, name, voice_profile, voice_effect="", pitch_offset="+0Hz", rate_offset="+0%", description="", lang="pt-BR"` | persiste (cria/atualiza por `id`) |
| `mecha_selftest` | — | smoke test ponta a ponta (SFX curto → OGG → loudness medida) |

`voice_profile` aceita os perfis de `tts_engine.py` (ex.: `masc_normal`, `masc_grossa`,
`masc_fina`, `fem_normal`, `fem_grossa`, `fem_fina`, `fem_jovem`, `narrador`,
`radio_masc`, `radio_fem`, `robo_masc`, `robo_fem`, `monstro`) ou um nome cru
`...Neural` existente. `voice_effect`: `clean|radio|cave|robot|monster|fina`.
`emotion`: `neutral|happy|sad|angry|scared|whisper` (aliases pt: `assustada`, `feliz`,
`triste`, `brava`, `sussurro`…).

## Manifest de lote + CLI

`python -m mcps.mecha_audio_cli` (na raiz do MECHA, com o venv):

```bash
python -m mcps.mecha_audio_cli --manifest <caminho> [--out-root <dir>] [--only id1,id2] [--force]
python -m mcps.mecha_audio_cli --health | --selftest | --list-voices
```

Saída: linhas NDJSON de progresso em stdout + JSON final
`{total, ok, skipped, failed, items:[...]}`.
Exit codes: `0` tudo ok · `2` sucesso parcial · `1` erro fatal.

Formato (`examples/mecha_manifest.example.json` traz um exemplo completo):

```json
{
  "contract_version": 1,
  "defaults": { "music": { "loop": true, "loudness_lufs": -16 }, "sfx": { "loudness_lufs": -18 } },
  "items": [
    {"id": "music_serra_mist", "type": "music", "out": "music/music_serra_mist.ogg",
     "prompt": "...", "duration_s": 90, "loop": true, "stems": ["pad", "pulse", "motif"], "seed": 42},
    {"id": "sfx_heartbeat", "type": "sfx", "out": "sfx/sfx_heartbeat.ogg",
     "prompt": "...", "duration_s": 2, "loop": true, "seed": 7},
    {"id": "fala_clara_01", "type": "voice", "out": "voice/fala_clara_01.ogg",
     "character_id": "clara", "text": "...", "emotion": "assustada"},
    {"id": "tema_cantado", "type": "song", "out": "music/tema.ogg",
     "character_id": "clara", "style_prompt": "...", "lyrics": "[verso]\n..."}
  ]
}
```

Types válidos: `music`, `sfx`, `ambience`, `voice`, `song`.
`defaults` pode fixar `duration_s`/`loop`/`seed`/`loudness_lufs` globalmente ou por tipo.
Exemplo de uso (MCP): um agente chama `mecha_list_voices` → escolhe `character_id` →
`mecha_batch` com o manifest → faz polling em `mecha_job_status` → lê o relatório.

## Export, loop, relatório e idempotência

- **Formato final**: sempre `.ogg` Vorbis (`-q:a 4`, 44,1 kHz), via
  `optimize_and_export` + cópia `export_to_godot_folder` (os wrappers existentes).
  Intermediários WAV ficam em `output/_work/<job_id>` e são apagados ao concluir
  (salvo `keep_work` no config/item).
- **Loudness**: loudnorm iterativo com medição real por arquivo — alvos configuráveis
  (defaults: música/ambiente/voz/cancão −16 LUFS, SFX −18 LUFS; true-peak ≤ −1 dBTP,
  tolerância ±1 LU). Cada item reporta `loudness_lufs` e `peak_db` **medidos**.
- **Loop**: crossfade circular de emenda + medição da descontinuidade
  (RMS inicial/final, salto início↔fim) → `loop_seamless` + `loop_metrics`.
  Atenção: o crossfade encurta a faixa em ~0,75 s.
- **Stems**: arquivos `_pad/_pulse/_motif` derivados da mixagem final por filtros
  (lowpass/banda/alta) — **simulados, não trilhas multitrack nativas**; cada um com
  seu próprio relatório de loudness/loop dentro do item.
- **Relatório**: `mecha_batch` grava `<out_root>/mecha_report_<timestamp>.json` com,
  por item: id, tipo, path, blueprint final, modelo+versão, `seed`/`seed_used`,
  duração real, loudness, pico, `loop_seamless`, `sha256`, `params_hash`,
  timestamps e status/erro. O mesmo conteúdo é anexado em append-only em
  `output/mecha_provenance.jsonl` (proveniência para créditos do jogo).
- **Idempotência**: `params_hash` = SHA-256 do JSON canônico do item resolvido.
  Se existir arquivo com o mesmo hash no registro (`<out_root>/mecha_registry.json`),
  o item retorna `skipped` sem regenerar; `force=true` regenera. `--only` regenera
  somente os ids pedidos.

## Erros estruturados

| Código | Quando |
|---|---|
| `MODEL_UNAVAILABLE` | Ollama indisponível para blueprint (cai para procedural, mas health sinaliza) / engine ausente |
| `VOICE_NOT_FOUND` | `character_id` não existe no elenco |
| `PATH_NOT_ALLOWED` | destino fora de `allowed_roots` ou traversal (`..`) |
| `INVALID_MANIFEST` | contrato/estrutura do manifest inválida, ids duplicados, `only` desconhecido |
| `INVALID_ITEM` | item inválido (tipo/campos/tetos/duração/emotion/stem) |
| `GENERATION_FAILED` | falha de síntese/TTS/mixagem durante a geração |
| `EXPORT_FAILED` | falha de conversão/normalização/cópia via FFmpeg |
| `CANCELLED` | job cancelado via `mecha_cancel_job` |

Sem stack trace cru nas respostas: erros voltam como `{code, message}`.

## Épico 6 — contratos aditivos (Sprints 6.1–6.3, `contract_version` continua 1)

Campos **opcionais** em itens do manifesto (omitidos = comportamento atual):

- `voice`: `"tts_engine": "edge"|"piper"|"kokoro"` (default `edge`, compatível) e o `characters.json` pode fixar `tts_engine` por personagem. Efeitos `voice_effect` aceitam também os presets do Épico 6.3 (`radio_static`, `entity_mod`, além de `radio|cave|robot|monster|fina|clean`).
- `music`: `"render_engine": "dsp"|"fluidsynth"|"hybrid"|"orchestra"` (default `dsp`) e `"soundfont"` opcional (nome de arquivo em `soundfonts/`, gitignored). Sem FluidSynth/SF2 na máquina, o render cai para DSP com aviso no blueprint/relatório.

RAG/planejador (Sprints 6.1–6.2):

- Web: `POST /api/references/ingest` → `202 {job_id, status}`, `GET /api/references/jobs/{job_id}`, `GET /api/references/search?q=&top_k=&category=`, `POST /api/references/compose` (retorna manifesto-draft + fontes + `planner/model`; **não** renderiza).
- MCP: `mecha_ingest_references`, `mecha_reference_search`, `mecha_compose_from_references`, `mecha_download_youtube_reference` (baixa MP3 do YouTube p/ `REFERÊNCIAS/<musicas|falas|sfx>/` via yt-dlp e ingere no RAG; CLI `--youtube-reference "<url|busca>" --ref-category musicas --ref-max-items N [--no-ingest]`).
- CLI: `--ingest-references`, `--references-search <texto>`, `--compose-from-references <prompt>`, `--validate-manifest <path>`, `--export-audacity-macros <dir>`.

Guia completo p/ agentes autônomos (registro MCP, receitas, troubleshooting): **`GUIA_AGENTES.md`**.

Tools MCP do Épico 7: `mecha_execution_mode` · `mecha_queue_enqueue/run/list` · `mecha_neural_health/models/download/generate/speak` · `mecha_score_render` · `mecha_google_quota` · `mecha_validate_manifest` · `mecha_youtube_autonomous` · `mecha_audacity_macros`. Web: `GET /api/neural/health|models`, `GET /api/google/quota`, `GET/POST /api/queue…`, `POST /api/audacity/macros`, `POST /api/scores/render` (202 + job). Manifesto aceita `mode`, `count` (1–8 variantes), `channels` (`mono`), `choir`, `song_engine: "ace-step"`, `commercial`/`license_confirmed` (trava de licenças do bridge).

## Épico 7 — modo de execução (diurno / noturno / GPU)

`execution_mode` pode ser fixado por item do manifesto (`"mode"`), pela config versionada (`mcps/mecha_config.json`), pelo estado local da máquina (`output/execution_mode.json`, ignorado) ou pela env `MECHA_EXECUTION_MODE`. **Precedência: item > env > estado local > config > `diurno_rapido`.** O relatório de cada item grava `execution_mode` + `mode_source`.

- `diurno_rapido` — motores atuais (Kokoro/Piper/Edge, FluidSynth, DSP, orquestra), threads limitados a 4 nos subprocessos. Resposta imediata.
- `noturno_qualidade` — fila persistente com 1 motor pesado por subprocesso isolado, unload do Ollama antes de jobs neurais; qualidade máxima sem GPU, sem pressa (pode ir à fila e retomar depois — ver `--queue-*`).
- `gpu_studio` — mesmos manifestos/personagens/partituras, executores completos via bridge (CUDA) quando disponíveis.

Web: `GET/PUT /api/execution-mode` (seletor na UI) · CLI: `--execution-mode <modo>`, `--execution-mode-status` · Health do MCP inclui `execution_mode` (efetivo/fonte/executores por tarefa).

## Limitações honestas

- **Seed**: música/cancão usam a seed do blueprint (motifs/arranjos variam com ela).
  SFX, ambiente e voz **ignoram** a seed no engine atual → `seed_used: null` no
  relatório (registrado com honestidade, sem fingir reprodutibilidade).
- **Timings de voz**: por trecho/frase (início/fim de cada chunk sintetizado), mais
  `word_timings` **estimados proporcionais** por palavra dentro de cada trecho
  (`timings_kind: "estimated_proportional"` no MCP `voice`) — não são word-level
  fornecidos pelo engine.
- **Stems**: simulados por filtragem da mixagem (não são saídas multitrack do motor).
- **Vozes pt-BR no Edge hoje**: Antonio (M), Francisca (F), ThalitaMultilingual (F)
  (+ Duarte/Raquel pt-PT como reserva do mesmo gênero). Grossa/fina = pitch/rate
  sobre essas bases. Se o serviço falhar, há retry no mesmo gênero → pyttsx3 offline
  do mesmo gênero → gTTS (com `fallback_warning` explícito no blueprint).
  **Vozes locais extras (2026-12-15):** Piper pt-BR `cadu`/`jeff`/`faber` (medium,
  CC0) e os 54 timbres Kokoro (incl. `pf_dora`/`pm_alex`/`pm_santa` pt e timbres de
  outros idiomas sobre fonemas pt-BR, ex. `ff_siwis` p/ sotaque francês aproximado).
  Piper/Kokoro aplicam pitch via pós-processo (asetrate+atempo) quando o perfil
  pede deslocamento; com `pin_voice` (personagens via MCP) o timbre nunca é
  trocado em silêncio — se a voz primária falhar, o item falha em vez de trocar.
- **Fila serial**: uma geração por vez (CPU); lotes longos levam minutos.
  `wait=true` com `timeout_s` estourado devolve `status:"running"` para polling.
- Tetos (configuráveis em `mecha_config.json`): SFX ≤ 30 s, voz ≤ 2000 caracteres,
  música/ambiente/cancão ≤ 600 s. O engine de SFX sintetiza até 15 s por chamada
  (acima disso a duração real reportada será menor que a pedida).
- O web app (`iniciar.bat` / `app.py`, porta 8080) não foi alterado pela API:
  `optimize_and_export` só ganhou parâmetros opcionais com os defaults antigos.
