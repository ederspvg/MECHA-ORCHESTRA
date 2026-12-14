# PROMPT TEMPORÁRIO — Épico 6 (registrado p/ retomada; pode ser apagado após o teste final)

## 1. Solicitação original do Mestre Éder (verbatim)

> Cyber-Bardo-999 (CB999), leia CEREBRO/STATUS_SESSAO.md e CEREBRO/CHECKLIST_PROJETO.md.
> Quero planejar no CEREBRO/CHECKLIST_PROJETO.md um novo Épico (dividido em Sprints e tarefas atômicas testáveis) para implementar estes recursos agnósticos no MECHA-ORCHESTRA:
>
> 1. Fala Humana Realista em CPU (`neural-tts-voice-fx`):
>    - Integrar Piper TTS (ONNX em CPU, pt-BR/EN/FR) e/ou Kokoro-82M passando pela cadeia DSP do MECHA-ORCHESTRA (rádio estático, eco de caverna, modulação de entidade), exposto na API e manifestos.
>
> 2. Biblioteca `REFERÊNCIAS/` + SQLite RAG + Ollama + SoundFonts `.sf2` (`mir-rag-reference-library` & `procedural-music-composer`):
>    - Criar pasta `REFERÊNCIAS/` (`musicas/`, `falas/`, `sfx/`) protegida no `.gitignore`.
>    - Implementar botão/endpoint (`POST /references/ingest`) em background job + hash SHA-256 incremental para ler `REFERÊNCIAS/` com `librosa`/`scipy`/`mutagen`, gerar schemas matemáticos anti-plágio e catalogar em `data/reference_library.sqlite` (FTS5 + busca por cosseno NumPy) com snapshot portátil em `reference_library/schemas_catalog.jsonl`.
>    - Implementar planejador híbrido via Ollama local (`localhost:11434`, com fallback determinístico) consultando o RAG para combinar schemas e gerar manifestos inéditos.
>    - Integrar suporte a **FluidSynth + SoundFonts livres (`.sf2`)** tocando padrões MIDI inéditos gerados dos schemas (para timbres orquestrais/guitarras realistas em CPU) misturados ao motor DSP de `src/`.
>
> 3. Ponte Audacity (`audacity-batch-bridge`) & Auditoria Acústica (`audio-qa-acoustician`):
>    - Exportação de macros Nyquist (`.ny`) + `mod-script-pipe` opcional.
>    - Testes `pytest` + validação matemática de sinal (zero NaN, RMS audível, Peak <= -0.3 dBFS, loop sem clique, rebuild `.jsonl -> SQLite`) + atualização de `CEREBRO/UPDATE.MD`.
>
> 4. Primeiro Caso de Uso Real: Criar `presets/uuh_tapera.manifest.json` para gerar as trilhas, falas e SFX de `UUH-TAPERA`.
>
> Apresente primeiro o plano completo no CEREBRO/CHECKLIST_PROJETO.md para minha aprovação antes de iniciar o código da primeira tarefa.

Instruções complementares do Mestre durante a execução:

> pode começar

> pode seguir: neste épico, siga até o final sem perguntar. Só vou testar tudo no final neste caso específico.

## 2. O que já foi feito (commits locais por sprint; detalhe em CEREBRO/UPDATE.MD [UPD-005..011])

- **6.0 QA/contratos** (`111eb06`): Ruff perfil `E,F,UP,I` verde; `tests/acoustic_audit.py` (NaN/RMS/Peak/loop); contratos aditivos congelados.
- **6.1 REFERÊNCIAS+RAG** (`e0d2ff2`): `references_service.py` — MIR (librosa 1.0/mutagen), SQLite+FTS5, ingestão SHA-256 incremental, RAG cosseno, rebuild `.jsonl`→SQLite; MCP `mecha_ingest_references`/`mecha_reference_search`, web `POST /api/references/ingest` + botão na UI, CLI `--ingest-references`/`--references-search`.
- **6.2 Ollama+FluidSynth** (`2c3c26a`): modelo Ollama resolvido por preferência/env; planejador RAG→manifesto c/ fallback determinístico; binário FluidSynth oficial v2.6.4 + MuseScore_General.sf2 MIT pinados por SHA-256 (`fetch_fluidsynth_assets.py`); `render_engine: dsp|fluidsynth|hybrid` auditado ponta-a-ponta.
- **6.3 Piper/Kokoro** (`7beb72a`): TTS offline pt-BR **real** nas duas engines (fallback Edge preservado), modelos pinados (`fetch_piper_voices.py`/`fetch_kokoro_assets.py`), FX `radio_static`/`entity_mod`, API/manifesto/web. **Atenção:** pacote `piper-tts` é GPL-3.0-or-later (não MIT) — decisão do Mestre antes de distribuir.
- **6.4 Audacity** (`8e8fff7`): `audacity_bridge.py` — 4 macros Nyquist `.ny` geradas (`output/audacity_macros/` em runtime) + detector de pipe não-bloqueante; CLI `--export-audacity-macros`/`--audacity-pipe-check`.
- **6.5 UUH-TAPERA** (`bf2cf34`): `presets/uuh_tapera.manifest.json` (12 itens), `--validate-manifest` 12/12, render em lote **12/12 ok**, auditoria acústica **12/12** (`audit_batch.py`), `audio_manifest.json` gerado em `output/uuh_tapera/`.
- Validação final: `uv run pytest` **57/57** · `uv run ruff check` **All checks passed!**

## 3. O que está pendente do teste do Mestre Éder

- [ ] Escutar/gate de qualidade dos 12 áudios UUH (`output/uuh_tapera/**` nesta máquina; regenerar na outra com o comando do `STATUS-DEV.MD`) e aprovar/reprovar timbres, loops, vozes Kokoro `pf_dora`, Piper `cadu` e FX
- [ ] Abrir `output/audacity_macros/*.ny` no Audacity e validar as macros; testar `mod-script-pipe` com o Audacity aberto
- [ ] Decidir a ciência do **GPL-3 do `piper-tts`** (uso interno ok; distribuição embarcada exige revisão)
- [ ] Confirmar/ajustar o inventário UUH (foi autônomo: ids, textos, bpm/key, durações, personagens) — ajustes via params/seeds + `--only <id> --force`
- [ ] Dívidas: regras Ruff expandidas (BLE/S/PL/SIM) fora do perfil; `iniciar.bat` com caminho fixo antigo

## 4. O que falta ser feito

1. Teste final do Mestre (acima) → lista de ajustes.
2. Aplicar ajustes (só params/seeds quando possível; senão, tarefa atômica nova no `CHECKLIST_PROJETO.md`).
3. Re-auditar o lote (`audit_batch.py`) e commitar local; push somente com nova aprovação explícita.
4. Apagar este arquivo temporário após o teste final aprovado (seu conteúdo histórico fica em `CEREBRO/UPDATE.MD`).
