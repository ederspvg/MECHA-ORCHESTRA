---
name: mir-rag-reference-library
description: Ingestão incremental da pasta REFERÊNCIAS/, extração MIR anti-plágio (librosa/scipy), catalogação em SQLite + RAG Híbrido (FTS5 + cosseno NumPy) com exportação portátil .jsonl e combinador criativo via Ollama local.
---

# Biblioteca de Referências Matemáticas, SQLite RAG & Ollama

## 1. Fluxo da Pasta `REFERÊNCIAS/` (Zero Plágio)
* Subpastas padronizadas: `REFERÊNCIAS/musicas/`, `REFERÊNCIAS/falas/`, `REFERÊNCIAS/sfx/`.
* **Botão / Endpoint de Ingestão (`POST /references/ingest` + CLI):** Executa em *background job* calculando hash `SHA-256` de cada arquivo; **pula** arquivos já indexados.
* **Extrator MIR (`librosa`, `scipy`, `mutagen`):** Extrai **apenas abstrações matemáticas**:
  * `bpm`, `onset_density`, `key_scale`, `pitch_class_hist`, `chord_markov_matrix`;
  * `hpss_harmonic_ratio` vs `percussive_ratio`, `spectral_centroid_hz`, `sub_bass_ratio`, `mfcc_summary`, `adsr_envelope`.
  * Enriquece taxonomia (`categoria`, `genero`, `estilo`, `clima`, `instrumentos_inferidos`, `voz_perfil`) combinando pasta + tags ID3 + análise opcional do Ollama.

## 2. Banco SQLite + RAG Híbrido + Portabilidade GitHub
* **Banco Ativo (`data/reference_library.sqlite`):** Usa `sqlite3` nativo com tabela principal + índice **FTS5** para busca textual e coluna `embedding_vec` (vetor acústico normalizado + embedding textual via Ollama `nomic-embed-text` ou fallback TF-IDF) para busca por similaridade de cosseno em NumPy!
* **Portabilidade Multi-Máquina:** Toda ingestão atualiza **`reference_library/schemas_catalog.jsonl`** (texto puro versionado no GitHub). Ao abrir o projeto em outra máquina sem `.sqlite`, o sistema reconstrói `data/reference_library.sqlite` a partir do `.jsonl` automaticamente.

## 3. Planejador Híbrido (Ollama + Determinístico)
* Ao receber um pedido do Mestre Éder, a busca RAG recupera os Top-K schemas mais relevantes no SQLite; o **Ollama local (`localhost:11434`, ex: `qwen2.5:7b`/`llama3.2:3b`, com fallback 100% determinístico se offline)** combina/interpola os schemas e emite um **`mecha_manifest.json` inédito** para o motor `src/` (DSP + FluidSynth `.sf2`) sintetizar.
  *Nota local:* ingestão/RAG/SQLite são **planejados** (Épico 2) — `/references/ingest` ainda não existe; motor atual é a raiz (`audio_engine.py`). Pasta canônica: `REFERÊNCIAS/` (com acento); `.gitignore` também cobre o alias ASCII `REFERENCIAS/`.
