import os
import sys
from typing import Any

# Garante acesso aos módulos da raiz do projeto
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from mcp.server.mcpserver import MCPServer

from ollama_bridge import (
    check_ollama_health,
    generate_audio_blueprint,
    structure_lyrics,
)

mcp = MCPServer("ollama_integration")


@mcp.tool()
def ollama_health() -> dict[str, Any]:
    """Verifica se o Ollama local está online e lista os modelos disponíveis."""
    return check_ollama_health()


@mcp.tool()
def create_audio_blueprint(
    prompt: str,
    category: str = "music",
    style: str = "",
    instruments: str = "",
    duration: float = 30.0,
    model: str = "",
) -> dict[str, Any]:
    """
    Usa o Ollama local para traduzir uma descrição em linguagem natural em um blueprint JSON
    com BPM, escala, progressão de acordes, timbres, bateria e camadas sonoras.
    """
    return generate_audio_blueprint(
        prompt=prompt,
        category=category,
        style=style,
        instruments=instruments,
        duration=duration,
        model=model,
    )


@mcp.tool()
def create_lyric_structure(
    lyrics: str,
    prompt: str = "",
    style: str = "",
    duration: float = 30.0,
    bpm: float = 0,
    model: str = "",
) -> dict[str, Any]:
    """
    Usa o Ollama para interpretar uma letra e dividi-la em verso/refrão/ponte,
    detectando repetições e rimas, com loop_from_index do refrão.
    """
    return structure_lyrics(lyrics=lyrics, prompt=prompt, style=style, duration=duration, bpm=bpm, model=model)


if __name__ == "__main__":
    mcp.run(transport="stdio")
