# STATUS_SESSAO — Checkpoint CB999

- **Última Atividade Concluída:** Primeira Montagem CB999 (Seção 0, Caso B) + instalação do `uv` e QA inicial: `uv 0.13.15` exposto por hardlink em `WinGet\Links`, `uv sync` com CPython **3.12.16** (`.venv` + `uv.lock`), `uv run pytest` **13/13 passed**, `uv run ruff check` com baseline legado de 336 erros registrado (nenhum código alterado para lint). Commit local da montagem **autorizado pelo Mestre Éder** neste marco (push **não** autorizado).
- **Sprint Atual:** Sprint 0 — Fundação CB999 (memória persistente + ambiente uv + QA inicial).
- **Próxima Atividade Exata:** Decidir com o Mestre Éder: (a) tarefa atômica "Baseline Ruff" (documentar `select`/`ignore` p/ E501/E402 no `pyproject.toml` + `--fix` mecânicos + pytest de regressão) **antes** do commit, ou (b) commitar a Primeira Montagem agora (incluindo `uv.lock`) registrando a pendência de ruff. Só então pedir aprovação para `git push`.
- **Último Commit/Tag:** `ecaae00` — "add AMBIENTE-BARDO-DEV.MD" (branch `main`; anterior `24fd5ff` MECHA-ORCHESTRA v3.2.1).
- **Resultado Pytest/Ruff/Auditoria Acústica:** `uv run pytest` → **13/13 passed (41,94 s)**, Python 3.12.16/pytest 9.2.0. `uv run ruff check` → **336 erros pré-existentes** (UP006×175, BLE001×52, UP045×39, UP035×17, S110×16, I001×13, PLW1510×10, F401×6, F841×2…; profile E/F: E501×328, E402×29, F401×6, F841×2) — baseline legado, nenhum código tocado. Auditoria acústica de áudio: não executada (nenhum áudio gerado). Não considerar áudio "pronto" sem ela (Lei Anti-Ilusão Sonora).
- **Status Python/uv/FFmpeg/FluidSynth/Piper/Ollama nesta máquina (2026-12-14, pós-uv):**
  - uv: **OK** — `0.13.15` (pacote WinGet; `uv.exe`/`uvx.exe` via hardlink em `%LOCALAPPDATA%\Microsoft\WinGet\Links\`, pois symlink exige admin; `Links` já estava no PATH).
  - Python: alvo **3.12 ativo via uv** — `.venv` com CPython **3.12.16** (`uv.lock` gerado); sistema continua com 3.14/3.13 fora da venv, ignorar em favor de `uv run ...`.
  - FFmpeg/FFprobe: **OK** — `9.1-full_build` via WinGet.
  - FluidSynth: **ausente do PATH** — necessário só para o Épico 3 (`.sf2`).
  - Piper/Kokoro: **ausentes** (Épico 1 pendente). TTS atual é Edge TTS (`tts_engine.py`).
  - Ollama: **OK** — `0.40.21`, com `qwen2.5:7b`/`qwen2.5-coder:7b` instalados (atenção ao nome default em `ollama_bridge.py`, ver [UPD-003]).
  - Audacity (opcional): ausente do PATH. `pytest`/`ruff`: **OK via uv** (dev-deps, só com `uv run`).
- **Pendências em UPDATE.MD:** [UPD-001] Primeira Montagem Caso B · [UPD-002] Compatibilidade V1↔V2 testada (config na forma do documento p/ CLI local 1.19.6; plugin guard dual) · [UPD-003] Divergências doc↔repo real (rotas `/health` inexistentes na skill 5.7, alvos LUFS genéricos ≠ `mcps/mecha_config.json`, `src/` inexistente, nome do modelo default do Ollama) · [UPD-004] uv instalado/sync/QA (pytest verde, ruff baseline 336).
