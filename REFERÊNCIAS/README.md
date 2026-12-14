# REFERÊNCIAS — Biblioteca local de referências (CB999, NÃO versionar originais)

Pasta **local** de escuta/estudo do **Mestre Éder**. Os arquivos de áudio aqui dentro
(mp3/wav/flac/ogg…) **nunca** vão para o GitHub: estão protegidos pelo `.gitignore`
(mais `*.wav`/`*.mp3`/`*.flac` globais) e pelo guard `.opencode/plugins/cb999-guard.js`.
Só este `README.md` e os `.gitkeep` das subpastas são versionados.
(Pasta canônica com acento `REFERÊNCIAS/`; o `.gitignore` também cobre o alias ASCII `REFERENCIAS/` previsto no bootstrap.)

## Subpastas

| Pasta | Uso |
|---|---|
| `musicas/` | Trilhas/músicas de referência (gêneros, climas, escalas) |
| `falas/` | Falas/vozes de referência (perfis vocais, emoções, TTS) |
| `sfx/` | Efeitos/ambiências de referência |

## Como usar (anti-plágio)

1. Coloque os originais **só localmente** em uma das subpastas. Não renomeie para furar o ignore.
2. A ingestão (Épico 2, planejada) calcula `SHA-256`, pula já indexados e extrai **apenas abstrações matemáticas** (bpm, escala, histograma de pitches, HPSS, centroid, MFCC resumido, ADSR…) para:
   - `data/reference_library.sqlite` (local, gitignored, reconstruível), e
   - `reference_library/schemas_catalog.jsonl` (versionado, portátil entre máquinas).
3. Gerações novas nascem de **schemas + síntese própria** (DSP da raiz/`audio_engine.py` e/ou FluidSynth `.sf2` livres) — **nunca** copiando trechos, loops, melodias ou timbres dos originais.
4. Antes de commitar, confira `git status`: nada de `REFERÊNCIAS/` além deste README/`.gitkeep` pode estar staged (o comando `/marco` faz essa checagem).

Enquanto a ingestão não é implementada, use esta pasta apenas para escuta e anotação manual em `CEREBRO/SPECS_SOM_REFERENCIAS.md` / `CEREBRO/UPDATE.MD`.
