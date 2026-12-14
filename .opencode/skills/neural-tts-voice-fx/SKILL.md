---
name: neural-tts-voice-fx
description: Geração de fala humana realista em CPU usando Piper TTS (MIT) e Kokoro-82M (Apache-2.0) com pós-processamento DSP (rádio, eco de caverna, voz espectral) integrada à API do MECHA-ORCHESTRA.
---

# Fala Humana Realista em CPU (`Piper TTS` / `Kokoro-82M`)

1. **Motores Recomendados para CPU (Sem GPU NVIDIA):**
   * **Piper TTS (`piper-tts` / `onnxruntime`):** Primário para falas rápidas em `pt-BR`, `en-US`, `fr-FR` (~63 MB por voz medium). Licença: pacote `piper-tts` ≥1.9 é **GPL-3.0-or-later** (não MIT) e a licença de cada voz é a da sua cadeia de dataset (usar só vozes de cadeia limpa — catálogo em `fetch_piper_voices.py`).
   * **Kokoro-82M (`kokoro-onnx`, Apache-2.0):** Alternativa expressiva leve para entonação dramática.
2. **Pós-Processamento Vocal DSP:** Passe o áudio cru do TTS por filtros de rádio VHF (`bandpass 320–2400 Hz + saturação leve`), reverb de galeria/catacumba ou *pitch/formant shift* para entidades sobrenaturais.
3. **Armazenamento:** Salve modelos `.onnx` em `models/tts/` (no `.gitignore`), baixando automaticamente sob demanda via `install_dependencies.py`.
   *Nota local:* hoje o TTS real é Edge TTS em `tts_engine.py` (perfis pt-BR por gênero + FX `radio/cave/robot/monster/fina`, fallback pyttsx3/gTTS). Piper/Kokoro são **planejados** (Épico 1) e ainda não estão nas dependências.
