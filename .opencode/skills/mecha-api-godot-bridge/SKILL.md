---
name: mecha-api-godot-bridge
description: Evolução da API FastAPI (README_API.md), contratos mecha_manifest.json, presets agnósticos por jogo (incluindo UUH-TAPERA) e integração direta com AudioDirector.gd da Godot 4.
---

# API FastAPI, Manifestos por Jogo & Ponte Godot 4

1. **Preservação de Contrato (rotas/tools REAIS — corrigido na Primeira Montagem):** Mantenha retrocompatibilidade com o web (`app.py`): `/api/health`, `/api/voice-profiles`, `/api/characters`, `/api/characters/delete`, `/api/tracks`, `/api/generate`, `/api/generate-dialogue`, `/api/mix`, `/api/export-godot`; e com o MCP/CLI (`README_API.md`): tools `mecha_*` (`mecha_health`, `mecha_generate_music/sfx/ambience/voice/song`, `mecha_batch`, `mecha_job_status`, `mecha_cancel_job`, `mecha_list_voices`, `mecha_register_voice`, `mecha_selftest`).
   As rotas `/health`, `/presets`, `/jobs/render-manifest`, `/jobs/{job_id}`, `/render/track` citadas no template original do bootstrap **não existem** neste repo — nunca chamá-las como se existissem (ver `CEREBRO/UPDATE.MD` [UPD-003]). Rotas novas `/references/ingest` e `/references/compose` são **planejadas**, não atuais.
2. **Manifestos por Jogo:** Crie presets reutilizáveis em `presets/` (ex.: `presets/uuh_tapera.manifest.json`) exportando `.ogg` + `audio_manifest.json` pronto para o `AudioDirector.gd` da Godot 4.
   *Nota local:* `presets/` ainda não existe (Épico 5 planejado); o template vigente é `examples/mecha_manifest.example.json` e a saída atual usa `export_to_godot_folder` + `mecha_report_*.json`/`mecha_provenance.jsonl`. Contrato completo: `CEREBRO/CONTRATOS_ENGINES.md`.
