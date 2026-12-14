---
name: dsp-synthesis-master
description: Síntese matemática em Python (FM, Subtrativa, Aditiva, Granular, Karplus-Strong), filtros scipy estáveis, reverb algorítmico, normalização LUFS, True Peak Limiter e loops zero-crossing.
---

# Síntese DSP & Masterização em Python

1. **Estabilidade de Filtros:** Em `scipy.signal.butter()`, use apenas frequências de corte escalares constantes por estágio IIR; moduladores LFO devem usar crossfade entre bandas pré-filtradas ou filtros variantes no tempo por blocos.
2. **Loops Sem Estalo:** Para faixas `loop: true`, aplique *crossfade* nas extremidades ou corte estritamente em *zero-crossings* garantindo continuidade de fase/amplitude (`|end - start| < 0.002`).
3. **Masterização Obrigatória:** Passe toda saída por normalização de loudness (LUFS alvo por categoria: música `-16 LUFS`, ambiência `-22 LUFS`, SFX `-12 LUFS`) e *True Peak Limiter* travando picos em `<= -0.5 dBFS` antes de exportar `.ogg` Vorbis via `ffmpeg`.
   *Nota local:* os alvos genéricos acima são de referência da skill; o contrato vigente do repo é `mcps/mecha_config.json` (música/ambiente/voz/cancão −16 LUFS, SFX −18 LUFS, true-peak ≤ −1 dBTP) — ver `CEREBRO/CONTRATOS_ENGINES.md` e `UPDATE.MD` [UPD-003].
