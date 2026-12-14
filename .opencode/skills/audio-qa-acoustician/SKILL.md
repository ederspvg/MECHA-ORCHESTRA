---
name: audio-qa-acoustician
description: Auditoria acústica matemática e testes automatizados (uv run pytest + ruff) verificando ausência de NaN, RMS audível, Peak anti-clipping, continuidade de loop e integridade do SQLite RAG.
---

# QA Acústico & Testes Reais

1. Todo commit exige `uv run pytest` e `uv run ruff check` 100% verdes.
2. **Auditoria Matemática Obrigatória de Sinal em `tests/` (atual: `tests/test_mecha_service.py`):**
   * Verificar `not np.isnan(samples).any()` e `not np.isinf(samples).any()`;
   * Verificar RMS `> -45 dBFS` (não gerou silêncio acidental);
   * Verificar Peak `<= -0.3 dBFS` (sem distorção digital/clipping);
   * Se `loop == true`, validar suavidade da emenda `|samples[-1] - samples[0]| < 0.01`;
   * Validar integridade do rebuild `schemas_catalog.jsonl -> SQLite` e busca RAG.
3. Registrar qualquer falha corrigida em `CEREBRO/UPDATE.MD` antes de marcar o Checklist.
