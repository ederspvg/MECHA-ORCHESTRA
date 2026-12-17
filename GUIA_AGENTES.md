# GUIA_AGENTES — Controlando o MECHA-ORCHESTRA de forma autônoma (MCP/API/CLI)

> Para outro agente de IA (OpenCode/Claude/Cursor) gerar áudio **sozinho**, sem conversa com o Mestre Éder a cada passo.
> Regras permanentes: `AMBIENTE-BARDO-DEV.MD` + `AGENTS.md` + `CEREBRO/STATUS_SESSAO.md`.
> **Nunca** faça `git push` sem aprovação explícita do Mestre. Nunca leia/imprima `.env`.
> Saídas só dentro de `allowed_roots` (`mcps/mecha_config.json`, default `<MECHA>/output`).

## 1. Registro do MCP `mecha-audio` no projeto consumidor

No `opencode.json` **do projeto/jogo** (não do MECHA), depois de `uv sync` no MECHA:

```jsonc
{
  "mcp": {
    "servers": {
      "mecha-audio": {
        "type": "local",
        "command": [
          "<CAMINHO_DO_MECHA>\\.venv\\Scripts\\python.exe",
          "<CAMINHO_DO_MECHA>\\mcps\\mecha_audio.py"
        ],
        "cwd": "<CAMINHO_DO_MECHA>",
        "protocol": "legacy",
        "timeout": { "startup": 60000 }
      }
    }
  }
}
```

Recarregue (`/reload`) e confira com `/mcps`. Para gerar **direto na pasta do jogo**, adicione essa pasta a `allowed_roots` em `mcps/mecha_config.json`. Sem MCP, use a CLI: `uv run python -m mcps.mecha_audio_cli …` na raiz do MECHA.

## 2. Mapa de ferramentas (MCP)

| Grupo | Tools |
|---|---|
| Saúde/voz | `mecha_health` (inclui fila, modo, FluidSynth, refs) · `mecha_selftest` · `mecha_list_voices` · `mecha_register_voice` · `mecha_job_status` · `mecha_cancel_job` |
| Gerar (job + polling) | `mecha_generate_music` · `mecha_generate_sfx` · `mecha_generate_ambience` · `mecha_generate_voice` · `mecha_generate_song` · `mecha_batch` (manifesto) |
| Modo/Fila | `mecha_execution_mode` (ler/fixar modo local) · `mecha_queue_enqueue` · `mecha_queue_run` · `mecha_queue_list` |
| Bridge neural | `mecha_neural_health` · `mecha_neural_models` · `mecha_neural_download` · `mecha_neural_generate` · `mecha_neural_speak` · `mecha_score_render` (ABC→FluidSynth/orquestra) |
| RAG/YouTube | `mecha_ingest_references` · `mecha_reference_search` · `mecha_compose_from_references` · `mecha_download_youtube_reference` · `mecha_youtube_autonomous` · `mecha_validate_manifest` |
| Google cotas | `mecha_google_quota` (contadores/tetos; **nunca** valores de chave) |
| Audacity | `mecha_audacity_macros` |

Padrão de toda geração: a tool enfileira no worker serial; com `wait=true` aguarda `timeout_s`; se estourar, retorna `{job_id, status:"running"}` → faça polling com `mecha_job_status` até `done|error|cancelled`. Nunca dispare gerações em paralelo.

## 3. Parâmetros-chave por tipo (além dos básicos de `README_API.md`)

- **Todas:** `mode` opcional (`diurno_rapido|noturno_qualidade|gpu_studio`) — prevalência item > env `MECHA_EXECUTION_MODE` > estado local > config. O relatório grava `execution_mode`/`mode_source`.
- **voice/song:** `tts_engine` (`edge|piper|kokoro|gemini|google-cloud|bridge`), `voice_model` (ex.: `pt_BR-cadu-medium`, `pf_dora`, `Kore`, voz Cloud), `voice_style` (estilo Google). Personagem pode travar tudo em `characters.json` (`tts_engine`, `voice_model`, `google_voice_id/style/provider`); com timbre travado, falha de motor **não** troca a voz em silêncio.
- **music:** `render_engine` (`dsp|fluidsynth|hybrid|orchestra|stable-audio`), `soundfont`, `choir` (coral SATB caseiro).
- **song:** `song_engine: "ace-step"` para canção completa via bridge (exige Mirli no ar; indisponível = erro explícito, sem fallback silencioso).
- **sfx/ambience:** `render_engine` (`dsp|stable-audio|dasheng` em SFX).
- **Manifesto:** `count: 1..8` gera variantes determinísticas (`_v2…`, seed+k); `channels: "mono"` exporta mono p/ áudio 3D; `commercial: true` + `license_confirmed: true` destravam modelos amarelos no bridge (vermelhos ficam bloqueados).
- **Bridge:** `mecha_neural_generate(prompt, out_name, model_key, duration_s, lyrics?, seed?, commercial, license_confirmed)` e `mecha_neural_speak(text, …)`. Modelos/licenças: `mecha_neural_models`. Baixar pesos: `mecha_neural_download`.

## 4. Receitas autônomas (copiar/colar)

**a) Fala natural de um personagem (Google, com cota):**
1. `mecha_google_quota` → conferir tetos Restantes.
2. `mecha_generate_voice(text, character_id="clara", tts_engine="gemini", voice_model="Kore", voice_style="warm narrator, Brazilian Portuguese", wait=true)`.
3. Se `429`/cota: **não insista** — a fila marca `waiting_quota_reset` (jobs de fila) ou aguarde o reset (meia-noite do Pacífico). Reuso idêntico sai do cache sem gastar cota.

**b) Trilha orquestral da partitura (ABC):**
`mecha_score_render(prompt="tema sombrio em Lá menor, 8 compassos", out_name="music/tema.ogg", engine="orchestra")`
— o ABC é gerado pelo Ollama validado (few-shot), convertido e renderizado; o retorno traz `validation`.

**c) Lote noturno com retomada:**
1. `mecha_queue_enqueue(manifest_path="presets/meu_jogo.manifest.json", mode="noturno_qualidade")`
2. `mecha_queue_run()` (pode levar horas; rode e faça polling pelo retorno/`mecha_queue_list`)
3. Falhou no meio? `mecha_queue_run(retry_failed=true)` retoma sem re-renderizar os `done` (idempotência por `params_hash`).

**d) Referências novas sozinho:**
`mecha_youtube_autonomous(prompt="tempestade na floresta para jogo de terror", category="sfx", max_duration_s=600, cleanup="quarantine")`
— o Ollama gera as buscas, o download cai em `REFERÊNCIAS/sfx/` (local, fora do Git) e a ingestão extrai **só schemas matemáticos**. Áudio original de referência **nunca** entra em saída nem em commit.

**e) Música neural (Stable Audio):**
`mecha_neural_generate(prompt="dark orchestral drone, strings", out_name="music/drone.ogg", model_key="stable-audio-3-small-music", duration_s=30, commercial=false)`
— licença Community (amarela): para uso comercial exige `license_confirmed=true` consciente.

**f) Exemplo completo reproduzível — teste noturno (trilha + fala do Dimitri, validado em 2026-12-17):**
1. `mecha_neural_health` (Mirli no ar) e `mecha_google_quota` (teto do dia). Se o modelo de música não estiver `installed` em `mecha_neural_models`: `mecha_neural_download(model_key="stable-audio-3-small-music", wait=true)`.
2. Manifesto já versionado em `presets/dimitri_night_test.manifest.json` (trilha `render_engine:"stable-audio"`, 18 s, loop) + `presets/dimitri_voice_v2_test.manifest.json` (fala Gemini `voice_model:"Orus"` com `voice_style` de narrador brasileiro calmo/sombrio em pitch natural — sem forçar grave).
3. `mecha_queue_enqueue(manifest_path="presets/dimitri_night_test.manifest.json", mode="noturno_qualidade")` → `mecha_queue_run()` → acompanhar com `mecha_queue_list` até `done` (equivalente CLI: `--queue-add-manifest … --queue-mode noturno_qualidade` + `--queue-run`).
4. Auditar: localize o `output/mecha_report_*.json` mais recente e rode `uv run python audit_batch.py <report> --manifest presets/dimitri_night_test.manifest.json` (esperado: 2/2 aprovados; saídas em `output/music/trilha_tuneis_darktechno.ogg` e `output/voice/fala_dimitri_escuridao.ogg`).
   Atalho por tool única (sem fila): `mecha_generate_music(prompt=…, render_engine="stable-audio", mode="noturno_qualidade", duration_s=18, loop=true)` + `mecha_generate_voice(text="Sei que está aí, eu posso te ver mesmo na escuridão...", character_id="dimitri_guerra", tts_engine="gemini", voice_model="Orus", voice_style="…", mode="noturno_qualidade")`.

## 5. REST (web, porta 8080) e CLI equivalentes

- Web: `GET /api/health` · `GET /api/execution-mode` + `PUT` · `GET /api/neural/health|models` · `GET /api/queue` · `POST /api/queue/enqueue|run|pause|resume` (run é job 202, polling em `GET /api/references/jobs/{id}`) · `GET /api/google/quota` · `POST /api/audacity/macros` · `POST /api/scores/render` (202 + job) · refs/YouTube/upload/compose já existentes · geração normal em `POST /api/generate` (aceita `tts_engine`, `voice_model`, `voice_style`, `render_engine`, `choir`, `channels`, `song_engine`, `commercial`, `license_confirmed`).
- CLI (`uv run python -m mcps.mecha_audio_cli`): `--manifest … [--only ids] [--force] [--count N]` · `--execution-mode/--execution-mode-status` · `--queue-add-manifest/--queue-run/--queue-list/--queue-pause/--queue-resume/--queue-retry-failed` · `--youtube-reference/--youtube-autonomous/--ref-max-duration/--cleanup` · `--ingest-references/--references-search/--compose-from-references` · `--validate-manifest` · `--export-audacity-macros/--audacity-pipe-check` · `--health/--selftest/--list-voices`.

## 6. Troubleshooting rápido

| Sintoma | Ação |
|---|---|
| Mirli indisponível no bridge | Abrir o app Mirli (`%LOCALAPPDATA%\Soundbox\soundbox-desktop.exe`) e baixar o modelo; o resto dos motores segue sem ele |
| `MODEL_UNAVAILABLE` em FluidSynth | `uv run python fetch_fluidsynth_assets.py` (binário + SF2) |
| Orquestra indisponível | `uv run python fetch_orchestra_assets.py` (sfizz+SSO) |
| `LICENSE_BLOCKED` | Modelo amarelo em uso comercial sem `license_confirmed`, ou vermelho: troque o modelo/preset |
| Google `429` | Minuto: aguarde o `retry_after_s`. Dia: pare e retome após o reset (fila) — nunca faça loop de retry |
| Job travado na fila | `mecha_queue_list`; confira pausa; `retry_failed=true` só p/ falhas reais |
| Voz errada trocada | Verifique `pin_voice`/timbre travado do personagem — por desenho ela **não** troca em silêncio |

## 7. Limites honestos

- Modo `gpu_studio` só seleciona executores; CUDA real exige a máquina com GPU (mesmos manifestos).
- Bridge neural exige Mirli aberto + modelo baixado; sem isso, os motores locais (Kokoro/Piper/DSP/FluidSynth/orquestra) são o caminho — sempre com aviso no relatório, nunca render fingido.
- Cotas do Google são dinâmicas por projeto; os tetos locais default são conservadores e configuráveis no `.env` (ver `.env.example`).
