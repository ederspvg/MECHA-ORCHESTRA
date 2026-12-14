# STATUS-DEV — Handoff de transferência (ler primeiro na outra máquina)

> Checkpoint enxuto de retomada entre máquinas. O detalhe completo está em
> `CEREBRO/STATUS_SESSAO.md` (+ `CHECKLIST_PROJETO.md` e `UPDATE.MD` [UPD-001..011]).
> Documento de bootstrap permanente: `AMBIENTE-BARDO-DEV.MD` (Seção 0, Caso A).
> Prompt da melhoria do Épico 6 (temporário): `PROMPT-EPICO6-TEMPORARIO.md`.

- **Data:** 2026-12-14 · **Repo:** https://github.com/ederspvg/MECHA-ORCHESTRA.git · **Branch:** `main`
- **Onde paramos:** **Épico 6 concluído** (Sprints 6.0–6.5) e commitado localmente por sprint
  (`32bc4d1` montagem → `111eb06` 6.0 → `e0d2ff2` 6.1 → `2c3c26a` 6.2 → `7beb72a` 6.3 →
  `8e8fff7` 6.4 → `bf2cf34` 6.5), com **push autorizado pelo Mestre Éder** neste fechamento.
  Testes: `uv run pytest` **57/57** · `uv run ruff check` **verde** (perfil `E,F,UP,I`).
- **Pendente do Mestre (teste final — ele não teve tempo em 2026-12-14):** escutar os áudios
  do lote UUH-TAPERA e as vozes Piper/Kokoro, abrir as macros `.ny` no Audacity e dizer os
  ajustes. Decidir também a ciência do **GPL-3 do pacote `piper-tts`** antes de distribuir.

## Como preparar o ambiente em outra máquina (Caso A, Windows)

```powershell
git clone https://github.com/ederspvg/MECHA-ORCHESTRA.git
cd MECHA-ORCHESTRA
winget install --id astral-sh.uv -e   # se `uv --version` falhar, ver nota abaixo
uv sync                              # baixa CPython 3.12 (.python-version) + deps do uv.lock
ffmpeg -version; ffprobe -version    # devem estar no PATH (ex.: WinGet)
ollama --version                     # planejador/blueprints; fallback determinístico se offline
ollama pull qwen2.5:7b               # recomendado (modelo preferido resolvido pelo código)
uv run python fetch_fluidsynth_assets.py --fluidsynth   # binário oficial pinado -> PATH
uv run python fetch_fluidsynth_assets.py --soundfont    # MuseScore_General.sf2 MIT (~205 MB)
uv run python fetch_piper_voices.py pt_BR-cadu-medium   # voz pt-BR CC0 (~63 MB, opcional/Kokoro abaixo)
uv run python fetch_kokoro_assets.py                    # Kokoro v1.0 Apache-2.0 (~354 MB, opcional)
uv run pytest; uv run ruff check
```

Notas de máquina:
- Se o `uv` do WinGet instalar mas **não** entrar no PATH (aconteceu aqui): symlink exige
  admin; funcionou criar **hardlink** de `uv.exe`/`uvx.exe` em
  `%LOCALAPPDATA%\Microsoft\WinGet\Links\` (já no PATH) apontando p/ o pacote WinGet.
- `iniciar.bat` tem caminho fixo antigo (`C:\DEV\GITHUB\...`): nesta máquina prefira
  `uv run python app.py` (porta 8080).
- Áudios de referência **não** vão no Git: copie manualmente p/ `REFERENCIAS/{musicas,falas,sfx}/`
  nesta máquina (se tiver) e rode `uv run python -m mcps.mecha_audio_cli --ingest-references`.
- Áudios gerados do UUH (`output/uuh_tapera/`, ~2 MB) também não vão no Git: regenere com
  `uv run python -m mcps.mecha_audio_cli --manifest presets/uuh_tapera.manifest.json --out-root output/uuh_tapera`
  (lote completo, alguns minutos) ou copie a pasta por outro meio.

## Próximo passo exato ao retomar

1. Rodar o setup acima e confirmar `57/57` + ruff verde.
2. **Teste final do Mestre:** escutar `output/uuh_tapera/**` (ou regerado), vozes e macros
   `output/audacity_macros/*.ny` no Audacity; anotar ajustes.
3. Ajustes: editar `presets/uuh_tapera.manifest.json` (params/seeds) e re-renderizar só o item
   com `--only <id> --force`; re-auditar com `uv run python audit_batch.py <report> --manifest presets/uuh_tapera.manifest.json`.
4. Dívidas conhecidas: regras Ruff expandidas (BLE/S/PL/SIM) fora do perfil por revisão manual;
   `iniciar.bat` com caminho fixo; gates de escuta (vozes/FX/Audacity) pendentes.
