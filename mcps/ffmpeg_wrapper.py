import sys
import os
from typing import Any, Dict, List

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from mcp.server.mcpserver import MCPServer
from ffmpeg_tools import (
    assemble_vocal_track,
    check_ffmpeg_health,
    export_to_godot_folder,
    get_audio_info,
    mix_audio_tracks,
    mix_vocal_with_music,
    optimize_and_export,
    prepare_looped_vocal,
)

mcp = MCPServer("ffmpeg_wrapper")


@mcp.tool()
def ffmpeg_health() -> Dict[str, Any]:
    """Verifica se o FFMPEG está instalado e acessível no PATH."""
    return check_ffmpeg_health()


@mcp.tool()
def ffmpeg_audio_info(file_path: str) -> Dict[str, Any]:
    """Obtém metadados técnicos (duração, taxa de amostragem, canais, bitrate) via ffprobe."""
    return get_audio_info(file_path)


@mcp.tool()
def ffmpeg_optimize_export(
    input_wav: str,
    output_dir: str,
    base_name: str,
    normalize: bool = True,
    export_formats: List[str] | None = None,
) -> Dict[str, Any]:
    """Normaliza volume (EBU R128) e converte áudio para WAV, OGG e MP3 usando FFMPEG."""
    return optimize_and_export(
        input_wav=input_wav,
        output_dir=output_dir,
        base_name=base_name,
        normalize=normalize,
        export_formats=export_formats,
    )


@mcp.tool()
def ffmpeg_mix_tracks(
    track_a: str,
    track_b: str,
    output_path: str,
    vol_a: float = 1.0,
    vol_b: float = 0.45,
) -> Dict[str, Any]:
    """Mixa duas faixas de áudio (ex: música + chuva/ambiente) com controle de volume via FFMPEG."""
    return mix_audio_tracks(track_a=track_a, track_b=track_b, output_path=output_path, vol_a=vol_a, vol_b=vol_b)


@mcp.tool()
def ffmpeg_mix_vocal_and_loop(
    music_path: str,
    vocal_path: str,
    output_path: str,
    target_duration: float = 30.0,
    vocal_volume: float = 1.4,
) -> Dict[str, Any]:
    """Repete/monta a pista vocal na duração da música e mixa por cima com ducking (sidechain)."""
    from pathlib import Path as _P
    looped = str(_P(output_path).with_name(_P(output_path).stem + "_looped.wav"))
    prep = prepare_looped_vocal(vocal_path, target_duration, looped)
    if not prep.get("ok"):
        return prep
    return mix_vocal_with_music(music_path, looped, output_path, vocal_volume=vocal_volume)


@mcp.tool()
def ffmpeg_assemble_vocal_track(
    clip_paths: List[str],
    target_duration: float,
    output_path: str,
    intro_sec: float = 1.0,
    gap_sec: float = 0.5,
    loop_from_index: int | None = None,
) -> Dict[str, Any]:
    """Monta a pista vocal a partir de clipes/seções, repetindo a partir do refrão até preencher a duração."""
    return assemble_vocal_track(
        clip_paths=clip_paths,
        target_duration=target_duration,
        out_path=output_path,
        intro_sec=intro_sec,
        gap_sec=gap_sec,
        loop_from_index=loop_from_index,
    )


@mcp.tool()
def godot_export_audio(source_file: str, godot_dir: str, target_filename: str | None = None) -> Dict[str, Any]:
    """Copia um arquivo de áudio finalizado (WAV/OGG) para a pasta de assets do projeto Godot."""
    return export_to_godot_folder(source_file=source_file, godot_dir=godot_dir, target_filename=target_filename)


if __name__ == "__main__":
    mcp.run(transport="stdio")
