# STATUS_SESSAO — Checkpoint CB999

- **Última Atividade Concluída:** Commit local da Primeira Montagem CB999 concluído (`32bc4d1`, sem push; branch `main` ahead 1 de `origin/main`, tree limpa no fechamento) e plano do **Épico 6** persistido em `CHECKLIST_PROJETO.md` com aprovação do Mestre Éder (2026-12-14, decisões D1–D6 conforme a proposta) e tarefa **6.0.1 Baseline Ruff concluída** (perfil E/F no `pyproject.toml`, micro-fixes F401/F841, ruff verde + pytest 13/13; [UPD-005]) e **Sprint 6.0 completa** (6.0.2 `--fix` UP/I + perfil `E,F,UP,I`; 6.0.3 harness acústico com 7 testes; 6.0.4 contratos aditivos congelados; pytest 20/20; [UPD-006]). Antes disso: `uv 0.13.15` + `uv sync` (CPython 3.12.16, `uv.lock`), pytest 13/13 verde.
- **Sprint Atual:** Épico 6 / Sprint 6.0 — Fundação QA & contratos.
- **Próxima Atividade Exata:** Sprint **6.1** — começar pela 6.1.1 (spike/deps `librosa`+`mutagen` no uv) e seguir MIR/SQLite/ingestão/RAG com testes por tarefa. Commits locais por sprint conforme o plano aprovado; push continua **não autorizado**.
- **Último Commit/Tag:** `32bc4d1` — "CB999: Primeira Montagem (Secao 0 Caso B)..." (local; anterior `ecaae00`). Push pendente de aprovação explícita.
- **Resultado Pytest/Ruff/Auditoria Acústica:** `uv run pytest` → **20/20 passed** (13 legados + 7 acústicos da 6.0.3), Python 3.12.16/pytest 9.2.0. `uv run ruff check` → **336 erros pré-existentes** (UP006×175, BLE001×52, UP045×39, UP035×17, S110×16, I001×13, PLW1510×10, F401×6, F841×2…; profile E/F: E501×328, E402×29, F401×6, F841×2) — baseline expandido legado; **perfil E/F acordado verde desde a 6.0.1** (`All checks passed!`, regras UP/BLE/S/I pendentes na 6.0.2). Auditoria acústica de áudio: não executada (nenhum áudio gerado). Não considerar áudio "pronto" sem ela (Lei Anti-Ilusão Sonora).
- **Status Python/uv/FFmpeg/FluidSynth/Piper/Ollama nesta máquina (2026-12-14, pós-uv):**
  - uv: **OK** — `0.13.15` (pacote WinGet; `uv.exe`/`uvx.exe` via hardlink em `%LOCALAPPDATA%\Microsoft\WinGet\Links\`, pois symlink exige admin; `Links` já estava no PATH).
  - Python: alvo **3.12 ativo via uv** — `.venv` com CPython **3.12.16** (`uv.lock` commitado em `32bc4d1`); sistema continua com 3.14/3.13 fora da venv, ignorar em favor de `uv run ...`.
  - FFmpeg/FFprobe: **OK** — `9.1-full_build` via WinGet.
  - FluidSynth: **ausente do PATH** — necessário só para o Épico 6.2 (`.sf2`).
  - Piper/Kokoro: **ausentes** (Épico 6.3 pendente). TTS atual é Edge TTS (`tts_engine.py`).
  - Ollama: **OK** — `0.40.21`, com `qwen2.5:7b`/`qwen2.5-coder:7b` instalados (atenção ao nome default em `ollama_bridge.py`, ver [UPD-003]).
  - Audacity (opcional): ausente do PATH. `pytest`/`ruff`: **OK via uv** (dev-deps, só com `uv run`).
- **Pendências em UPDATE.MD:** [UPD-001] Primeira Montagem Caso B · [UPD-002] Compatibilidade V1↔V2 testada (config na forma do documento p/ CLI local 1.19.6; plugin guard dual) · [UPD-003] Divergências doc↔repo real (rotas `/health` inexistentes na skill 5.7, alvos LUFS genéricos ≠ `mcps/mecha_config.json`, `src/` inexistente, nome do modelo default do Ollama) · [UPD-004] uv instalado/sync/QA (pytest verde, ruff baseline 336).
