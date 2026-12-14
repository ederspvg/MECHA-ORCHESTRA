---
name: audacity-batch-bridge
description: Integração opcional não-bloqueante com Audacity via geração de macros Nyquist (.ny) e suporte auxiliar a mod-script-pipe quando o Audacity estiver aberto em interface gráfica.
---

# Ponte Opcional com Audacity

1. **Regra de Confiabilidade:** Nunca faça o pipeline principal depender de o Audacity estar aberto. Use Python DSP para automação *headless*.
2. **Macros Nyquist (`.ny`):** Gere scripts Nyquist prontos (ex.: eco de galeria, fita K7, rádio policial) para processamento em lote manual pelo Mestre Éder.
3. **`mod-script-pipe` Opcional:** Forneça módulo auxiliar que detecta os *named pipes* do Audacity; se o Audacity não estiver aberto com o módulo ativo, retorne aviso limpo sem quebrar o sistema.
