# STATUS-DEV — Handoff de transferência (ler primeiro na outra máquina)

> Checkpoint enxuto de retomada entre máquinas. O detalhe completo está em
> `CEREBRO/STATUS_SESSAO.md` (+ `CHECKLIST_PROJETO.md` e `UPDATE.MD` [UPD-001..016]).
> Documento de bootstrap permanente: `AMBIENTE-BARDO-DEV.MD` (Seção 0, Caso A).

- **Data:** 2026-12-15 · **Repo:** https://github.com/ederspvg/MECHA-ORCHESTRA.git · **Branch:** `main`
- **Onde paramos:** Épico 6 concluído (6.0–6.5) + **Sprints 6.6–6.10** feitas nesta máquina:
  vozes secas (sem reverb default), elenco UUH de 9 personagens testado (43/43),
  download de referências do YouTube + RAG alimentado, preset UUH re-renderizado seco
  e re-auditado 12/12, voz lobisomem do Dimitri substituída por **voz humana grave/
  anasalada** (`deep_nasal`), e **orquestra virtual** (`orchestra.py`: partitura por
  naipe renderizada via sfizz + Sonatina Symphonic Orchestra) com as 10 trilhas do
  Dimitri refeitas **100% instrumentais** (nada de música cantada/MIDI genérico).
  **Sprint 6.12 (2026-12-16):** bases do YouTube p/ a Clara baixadas/ingeridas
  (Phantom 117/D minor, Blood Rave 136, Blood Code 117/D# minor; catálogo com 24
  schemas) e trilha-orquestra dela renderizada+auditada 3/3 em `output/clara_theme/`.
  **Expansão de referências (2026-12-17):** playlists `UUH: Tapera City` (42 faixas)
  e `UUH: Dimitri Guerra` (21) baixadas do YouTube para
  `REFERÊNCIAS/musicas/tapera_city/` e `REFERÊNCIAS/musicas/dimitri_guerra/` e
  ingeridas no RAG (63 novos, 0 falhas; catálogo 24 → **87 schemas**). Os MP3s
  seguem locais/gitignored; só os schemas abstratos vão ao Git. Relatórios em
  `output/_refs_*_20261217.json`.
  **Épico 7 (2026-12-17, commits locais a partir de `b6ae88b`, push aguarda o Mestre):**
  seletor de modo diurno/noturno/GPU, fila persistente c/ subprocesso, bridge Mirli/audio.cpp
  c/ trava de licenças, YouTube autônomo/manual+upload, Google TTS c/ quota/cache (chave no
  `.env` local), ACE-Step via bridge, coral SATB + pyworld, partituras Ollama→orquestra,
  Stable Audio/Dasheng via bridge, loop equal-power, `--count`/mono.
  Testes: `uv run pytest` **123/123** · `uv run ruff check` **verde**.
- **Áudios de teste versionados neste commit (para escuta sem re-renderizar):**
  `output/uuh_tapera/**` (preset seco), `output/uuh_cast_test/**` (elenco v2),
  `output/dimitri_theme/**` (10 trilhas orquestrais + stems pad/pulse/motif),
  `output/clara_theme/**` (3 trilhas da Clara + stems da principal),
  `output/dimitri_voice_human/**`, `output/dimitri_voice_test/**` (forma bestial),
  `output/acceptance_example/**`, `output/audacity_macros/*.ny`.
  ⚠️ Os MP3s de **referência** (`REFERÊNCIAS/`, 87 faixas: 24 antigas + 42 da
  Tapera City + 21 do Dimitri Guerra) **não** vão no Git de propósito: ficam
  locais/gitignored; só os schemas matemáticos abstratos
  (`reference_library/schemas_catalog.jsonl`, 87 registros) estão versionados.
- **Pendente do Mestre (teste final — ele não teve tempo em 2026-12-15):** escutar
  (1) as 10 trilhas orquestrais do Dimitri em `output/dimitri_theme/music/`
  (conferir se ainda soam "MIDI anos 80"), (2) a trilha da Clara em
  `output/clara_theme/music/` (baseada em Phantom of the Opera/Blood Rave/Blood
  Code), (3) a voz humana grave/anasalada do
  Dimitri em `output/dimitri_voice_human/voice/`, (4) o elenco v2 em
  `output/uuh_cast_test/voice/` (timbre/idade por personagem), (5) as macros `.ny`
  no Audacity (se instalar). Decidir também a ciência do **GPL-3 do `piper-tts`**
  antes de distribuir qualquer binário.

## Como preparar o ambiente em outra máquina (Caso A, Windows)

```powershell
git clone https://github.com/ederspvg/MECHA-ORCHESTRA.git
cd MECHA-ORCHESTRA
git pull
winget install --id astral-sh.uv -e   # se `uv --version` falhar, ver nota abaixo
uv sync --locked                      # CPython 3.12 (.python-version) + deps do uv.lock
ffmpeg -version; ffprobe -version     # devem estar no PATH (ex.: WinGet)
ollama --version; ollama pull qwen2.5:7b
uv run python fetch_fluidsynth_assets.py            # FluidSynth 2.6.4 + MuseScore_General.sf2 (MIT, ~205 MB)
uv run python fetch_orchestra_assets.py             # sfizz_render 1.2.3 + SSO (~1,4 GB), hashes pinados
uv run python fetch_piper_voices.py pt_BR-cadu-medium
uv run python fetch_piper_voices.py pt_BR-jeff-medium
uv run python fetch_piper_voices.py pt_BR-faber-medium
uv run python fetch_kokoro_assets.py                # Kokoro v1.0 (~354 MB, opcional p/ vozes Kokoro)
uv run python fetch_neural_assets.py --audiocpp     # runtime audio.cpp CPU (~41 MB) p/ ~/.local/bin
# opcional: instalar o Mirli (instalador baixado em %LOCALAPPDATA%\Programs\Mirli\downloads)
# e gerar chaves Google no .env local (ver .env.example) p/ validar os provedores 7.5B
uv run pytest; uv run ruff check
```

Notas de máquina:
- **Agentes autônomos:** guia completo em `GUIA_AGENTES.md` (registro MCP `mecha-audio`, receitas por tool/API/CLI, troubleshooting). Serviço web: `uv run python app.py` (porta 8080; o `iniciar.bat` tem caminho fixo antigo).
- **Mirli: já instalado** em `%LOCALAPPDATA%\Soundbox\soundbox-desktop.exe` (v0.10.0; o instalador
  silencioso grava como “Soundbox”, não `mirli.exe`). Servidor local na porta 17494, **sem chave**
  (token só opcional p/ acesso em rede). Validado em 2026-12-17: catálogo com 4 modelos
  verificados, `stable-audio-3-sfx` baixado via bridge e SFX real gerado/auditado
  (`output/_smoke_mirli_sfx.wav`). Os demais modelos baixam pelo próprio Mirli quando usados.
- Confira espaço em disco antes dos downloads pesados (SSO+SF2+Kokoro ≈ 2 GB;
  esta máquina tinha 38 GB livres).
- Se o `uv` do WinGet instalar mas **não** entrar no PATH (aconteceu nas duas
  máquinas): symlink exige admin; funcionou criar **hardlink** de `uv.exe`/`uvx.exe`
  em `%LOCALAPPDATA%\Microsoft\WinGet\Links\` (já no PATH).
- `uv run python fetch_fluidsynth_assets.py --soundfont` pode falhar por SSL
  (`CERTIFICATE_VERIFY_FAILED`) no CPython do uv: rode com
  `$env:SSL_CERT_FILE = (uv run python -m certifi)` antes.
- `iniciar.bat` tem caminho fixo antigo (`C:\DEV\GITHUB\...`): nesta máquina prefira
  `uv run python app.py` (porta 8080).
- Referências de áudio **não** vão no Git: os 21 schemas atuais vieram de
  SIAMÉS *The Wolf*, Heilung *Anoana* e da lista de 20 faixas da playlist do
  Dimitri (SIAMÉS/Shakira/Goldfrapp/Disclosure/Jungle/Jaguar×2/Gemini/Pale
  Moonlight/Blood Moon×2/Rising Sun/Toldem/Dark Overload/Feral Instinct/I Know/
  drift away). Para reconstituir os MP3s: `uv run python -m 
  mcps.mecha_audio_cli --youtube-reference "<Artista> <Título>" --ref-category
  musicas --no-ingest` (repetir por faixa) + `--ingest-references`.
- Áudios gerados de teste **vão** no Git neste commit (ver lista acima) — dá para
  escutar direto após o `git pull`, sem re-renderizar. Para re-renderizar qualquer
  item: manifeste-se com `--only <id> --force` no manifesto correspondente.

## Próximo passo exato ao retomar

1. Rodar o setup acima; confirmar `uv run pytest` 67/67 + ruff verde.
2. **Teste final do Mestre:** escutar `output/dimitri_theme/music/**` (trilhas
   orquestrais), `output/dimitri_voice_human/voice/**`, `output/uuh_cast_test/**`
   e abrir as macros `.ny` no Audacity; anotar ajustes por personagem/faixa.
3. Ajustes: editar o manifesto (`presets/dimitri_theme.manifest.json`,
   `presets/uuh_cast_test.manifest.json`, `presets/uuh_tapera.manifest.json`)
   e re-renderizar só o item com `--only <id> --force`; re-auditar com
   `uv run python audit_batch.py <report> --manifest <manifesto>`.
4. Dívidas conhecidas: loudness de falas <3s desvia do alvo (loudnorm integrado);
   stems `pad/pulse/motif` do modo orquestral são somas de naipes reais (não
   filtros); regras Ruff expandidas (BLE/S/PL/SIM) fora do perfil por revisão
   manual; `iniciar.bat` com caminho fixo; piano-roll na UI é sprint seguinte
   (aprovado: orquestra agora, edição manual depois).
