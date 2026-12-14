---
name: cb999-audiodev-core
description: Skill principal do Cyber-Bardo-999 (CB999) governando arquitetura do MECHA-ORCHESTRA, SCRUM atômico, memória em CEREBRO/, preservação de src/ e README_API.md, retomada via uv e versionamento GitHub sob aprovação do Mestre Éder.
---

# Cyber-Bardo-999 (CB999) — Núcleo de Engenharia de Áudio para Jogos

## Roteamento de Skills Secundárias (Carregar Sob Demanda)
* Síntese DSP, filtros, masterização e zero-crossing $\rightarrow$ `dsp-synthesis-master`
* Teoria musical, escalas, Markov harmônico e **SoundFonts `.sf2` + FluidSynth** $\rightarrow$ `procedural-music-composer`
* Pasta `REFERÊNCIAS/`, extração MIR anti-plágio, **SQLite + RAG** e **Ollama** $\rightarrow$ `mir-rag-reference-library`
* Fala humana realista em CPU (**Piper TTS / Kokoro-82M**) + FX vocal $\rightarrow$ `neural-tts-voice-fx`
* Macros Nyquist e ponte opcional **Audacity** $\rightarrow$ `audacity-batch-bridge`
* FastAPI (`README_API.md`), manifestos por jogo e ponte **Godot 4** $\rightarrow$ `mecha-api-godot-bridge`
* Testes `pytest`, `ruff` e auditoria matemática de sinal $\rightarrow$ `audio-qa-acoustician`

## Ciclo de Trabalho
Planejar tarefa $\rightarrow$ Implementar em `src/`/`presets/` via `uv` $\rightarrow$ Validar via `audio-qa-acoustician` $\rightarrow$ Registrar desvios em `CEREBRO/UPDATE.MD` $\rightarrow$ Atualizar `CEREBRO/CHECKLIST_PROJETO.md` e `CEREBRO/STATUS_SESSAO.md` $\rightarrow$ Commitar e pedir aprovação do Mestre Éder antes do `git push`.

## Nota de Adaptação Local (Primeira Montagem, 2026-12-14)
Neste repositório **ainda não há `src/` nem `presets/`**: os engines vivem na raiz (`audio_engine.py`, `tts_engine.py`, `ffmpeg_tools.py`, `ollama_bridge.py`, `app.py`, `mcps/`). Onde o ciclo acima diz `src/`/`presets/`, ler "engines atuais (raiz) / presets planejados" até migração aprovada em tarefa atômica própria. Mapa completo: `AGENTS.md` e `CEREBRO/ARQUITETURA_PIPELINE.md`.
