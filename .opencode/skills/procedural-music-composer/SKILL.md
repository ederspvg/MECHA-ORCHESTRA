---
name: procedural-music-composer
description: Teoria musical algorítmica para jogos (escalas, modos, Markov harmônico, stems verticais por intensidade) e síntese híbrida com SoundFonts livres (.sf2) via FluidSynth para timbres orquestrais e instrumentos reais em CPU.
---

# Composição Algorítmica & Pulo do Gato (`SoundFonts .sf2` + `FluidSynth`)

1. **Teoria & Adaptação:** Modele progressões por modos (`phrygian`, `locrian`, `harmonic_minor`, `dorian`) e Cadeias de Markov ajustáveis por `intensity` (`low`, `medium`, `high`), gerando *stems* sincronizados por `bpm` e `master_seed`.
2. **O Pulo do Gato (`FluidSynth` + `.sf2` Livres):**
   * Síntese matemática pura (FM/Karplus-Strong) é ideal para *dark ambient*, industrial, *synth* e SFX.
   * Quando o pedido exigir **timbres acústicos/orquestrais ou guitarras realistas** (inspirados em clássicos ou rock/metal sem plágio), gere eventos **MIDI inéditos** a partir dos schemas matemáticos e renderize em áudio usando **`FluidSynth` (`pyfluidsynth` / CLI `fluidsynth -ni`)** carregando **SoundFonts open-source (`.sf2` CC0/MIT)** armazenados localmente em `soundfonts/` (baixados via `install_dependencies.py`, nunca commitados no Git)!
   * Misture as camadas do FluidSynth com texturas/drones DSP do próprio `src/` para assinatura sonora única.
   *Nota local:* hoje o DSP próprio é `audio_engine.py` na raiz (não há `src/`); FluidSynth está ausente desta máquina (Épico 3 pendente).
