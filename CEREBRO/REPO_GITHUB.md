# REPO_GITHUB — Repositório Oficial (CB999)

- **URL oficial (confirmada pelo Mestre Éder em 2026-12-14):** https://github.com/ederspvg/MECHA-ORCHESTRA.git
- **Remote `origin` (push/fetch):** `https://github.com/ederspvg/MECHA-ORCHESTRA.git` — idêntico à URL confirmada.
- **Branch de trabalho:** `main`
- **Último commit na montagem:** `ecaae00` — "add AMBIENTE-BARDO-DEV.MD" (anterior: `24fd5ff` v3.2.1)

## Regras de Push (Gate Humano)

1. **NUNCA** rodar `git push` sem aprovação explícita do **Mestre Éder** (`opencode.json` ainda pergunta antes: `git push *` = `ask`).
2. Todo commit deve incluir, quando aplicável: `AMBIENTE-BARDO-DEV.MD`, `AGENTS.md`, `.opencode/`, `CEREBRO/` e `reference_library/schemas_catalog.jsonl`.
3. **Nunca** versionar: áudios originais de `REFERÊNCIAS/` (mp3/wav/flac/ogg…), `data/reference_library.sqlite*`, `models/tts/`, `soundfonts/*.sf2`, saídas em `output(s)/` — protegidos pelo `.gitignore` e pelo plugin `.opencode/plugins/cb999-guard.js`.
4. Antes de commitar, conferir `git status`: garantir que nada de `REFERÊNCIAS/` nem `.sqlite` esteja staged (ver comando `/marco`).
5. Este arquivo, `CHECKLIST_PROJETO.md`, `STATUS_SESSAO.md` e `UPDATE.MD` são a memória persistente: não sobrescrever às cegas em retomadas (Caso A).
