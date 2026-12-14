# SPECS_SOM_REFERENCIAS — Taxonomia RAG & Regras Anti-Plágio (CB999)

> Estado em 2026-12-14: **especificação planejada**. Ingestão/MIR/SQLite ainda não implementados (Épico 2). Nada de `REFERÊNCIAS/` versionado.

## 1. Pasta de entrada (local, ignorada pelo Git)
- `REFERÊNCIAS/musicas/` · `REFERÊNCIAS/falas/` · `REFERÊNCIAS/sfx/` (pasta canônica com acento; `.gitignore` também cobre o alias ASCII `REFERENCIAS/`).
- Originais servem **só** como referência local de escuta/análise. **Proibido** commitar mp3/wav/flac/ogg ou copiar trechos/amostras para saídas.
- Permanecem no Git apenas: `REFERÊNCIAS/README.md` e `.gitkeep` das subpastas vazias.

## 2. O que se extrai (só abstrações matemáticas)
Por arquivo, com hash `SHA-256` (ingestão incremental pula já indexados):
- **Música/ambiente:** `bpm`, `onset_density`, `key_scale`, `pitch_class_hist`, `chord_markov_matrix`, `spectral_centroid_hz`, `sub_bass_ratio`, razão Harmônica/Percussiva (HPSS).
- **Qualquer categoria:** `mfcc_summary`, `adsr_envelope`, duração, loudness/peak medidos.
- **Taxonomia enriquecida:** `categoria` (`music|ambience|sfx|voice|song`), `genero`, `estilo`, `clima`, `instrumentos_inferidos`, `voz_perfil` — combinando subpasta + tags ID3 + análise opcional do Ollama.
- **Escalas/modos de referência:** `minor`, `major`, `dorian`, `phrygian`, `harmonic_minor`, `pentatonic_minor/major`, `blues`, `locrian` (alinhar às `SCALES` já presentes em `audio_engine.py`).

## 3. Armazenamento & portabilidade
- Banco ativo local: `data/reference_library.sqlite` (gitignored) — tabela principal + FTS5 + coluna `embedding_vec` (vetor acústico normalizado + embedding textual via Ollama `nomic-embed-text` ou fallback TF-IDF).
- Fonte portátil versionada: `reference_library/schemas_catalog.jsonl` (texto puro, 1 JSON por linha). Toda ingestão o atualiza; em máquina nova sem `.sqlite`, reconstruir o banco a partir dele automaticamente.
- Busca RAG híbrida Top-K: FTS5 (texto) + cosseno NumPy (vetor). O combinador (Ollama local, com fallback determinístico offline) interpola schemas e emite manifesto **inédito** — nunca reutiliza áudio/melodia original.

## 4. Alvos de loudness das saídas (contrato real vigente)
Fonte da verdade: `mcps/mecha_config.json` (não os valores genéricos da skill DSP):
music/ambience/voice/song **−16 LUFS** · SFX **−18 LUFS** · true-peak ≤ **−1 dBTP** (tolerância ±1 LU), medidos por arquivo via loudnorm do FFmpeg.

## 5. Regras anti-plágio inquebráveis
1. De `REFERÊNCIAS/` só saem números (schemas) — nunca amostras, loops ou timbres copiados.
2. `reference_library/schemas_catalog.jsonl` não pode conter caminhos absolutos da máquina nem metadados que identifiquem obra protegida além do necessário à dedup local (hash local fica no SQLite).
3. Mixar sempre camadas próprias (DSP da raiz e/ou FluidSynth com `.sf2` livres) para assinatura sonora única.
