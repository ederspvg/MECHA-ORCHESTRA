import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
from scipy.io import wavfile as _scipy_wavfile


def check_ffmpeg_health() -> dict[str, Any]:
    exe = shutil.which("ffmpeg")
    if not exe:
        return {"available": False, "path": None, "version": None}
    try:
        proc = subprocess.run(
            [exe, "-version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        first_line = proc.stdout.splitlines()[0] if proc.stdout else "unknown"
        return {"available": proc.returncode == 0, "path": exe, "version": first_line}
    except Exception as e:
        return {"available": False, "path": exe, "error": str(e)}


def get_audio_info(file_path: str) -> dict[str, Any]:
    path = Path(file_path).resolve()
    if not path.exists():
        return {"ok": False, "error": f"Arquivo não encontrado: {path}"}
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return {"ok": True, "path": str(path), "size_bytes": path.stat().st_size}
    try:
        proc = subprocess.run(
            [ffprobe, "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        if proc.returncode != 0:
            return {"ok": False, "error": proc.stderr}
        data = json.loads(proc.stdout or "{}")
        return {"ok": True, "path": str(path), "info": data}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def optimize_and_export(
    input_wav: str,
    output_dir: str,
    base_name: str,
    normalize: bool = True,
    export_formats: list[str] | None = None,
    loudnorm_i: float = -16.0,
    loudnorm_tp: float = -1.5,
    ogg_quality: int = 6,
    channels: int = 2,
) -> dict[str, Any]:
    """
    Uses FFMPEG to normalize audio (EBU R128 / loudnorm ou gentle limiter) e converter
    para WAV (Godot SFX), OGG Vorbis (Godot Music/Loop) e MP3 (YouTube).
    loudnorm_i / loudnorm_tp / ogg_quality são configuráveis (defaults = comportamento histórico).
    `channels` 1 = mono (SFX p/ áudio espacial 3D), 2 = estéreo (default histórico).
    """
    src = Path(input_wav).resolve()
    out_dir = Path(output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if export_formats is None:
        export_formats = ["wav", "ogg", "mp3"]

    ffmpeg_exe = shutil.which("ffmpeg")
    if not ffmpeg_exe:
        return {
            "ok": True,
            "ffmpeg_used": False,
            "files": {"wav": str(src)},
            "warning": "FFMPEG não encontrado no PATH; retornando WAV bruto.",
        }

    af_chain = f"highpass=f=25,loudnorm=I={float(loudnorm_i):.2f}:TP={float(loudnorm_tp):.2f}:LRA=11" if normalize else "highpass=f=25"

    results: dict[str, str] = {}
    errors: list[str] = []

    for fmt in export_formats:
        fmt_clean = fmt.lower().strip()
        target = out_dir / f"{base_name}.{fmt_clean}"
        # Avoid in-place overwrite conflict if src == target
        temp_target = out_dir / f"{base_name}.tmp.{fmt_clean}"

        cmd = [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src)]
        if af_chain:
            cmd.extend(["-af", af_chain])

        n_channels = 1 if int(channels) == 1 else 2
        if fmt_clean == "wav":
            cmd.extend(["-ar", "44100", "-ac", str(n_channels), "-c:a", "pcm_s16le", str(temp_target)])
        elif fmt_clean == "ogg":
            cmd.extend(["-ar", "44100", "-ac", str(n_channels), "-c:a", "libvorbis", "-q:a", str(int(ogg_quality)), str(temp_target)])
        elif fmt_clean == "mp3":
            cmd.extend(["-ar", "44100", "-ac", str(n_channels), "-c:a", "libmp3lame", "-b:a", "192k", str(temp_target)])
        else:
            continue

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
            if proc.returncode == 0 and temp_target.exists():
                if target.exists():
                    target.unlink()
                temp_target.rename(target)
                results[fmt_clean] = str(target)
            else:
                errors.append(f"{fmt_clean}: {proc.stderr.strip()}")
                if temp_target.exists():
                    temp_target.unlink()
        except Exception as e:
            errors.append(f"{fmt_clean}: {e}")
            if temp_target.exists():
                temp_target.unlink()

    if "wav" not in results and src.exists():
        results["wav"] = str(src)

    return {
        "ok": len(results) > 0,
        "ffmpeg_used": True,
        "files": results,
        "errors": errors,
    }


def prepare_looped_vocal(
    vocal_wav: str,
    target_duration: float,
    out_path: str,
    intro_sec: float = 1.0,
    gap_sec: float = 0.6,
    sr_target: int = 44100,
) -> dict[str, Any]:
    """
    Repete a frase vocal (com pequenos silêncios entre repetições) ao longo de toda a
    duração da música, começando após o intro. Sem isso, um vocal TTS de ~2-3s fica
    inaudível sob 15-180s de instrumental.
    """
    src = Path(vocal_wav).resolve()
    if not src.exists():
        return {"ok": False, "error": f"Vocal não encontrado: {src}"}
    try:
        sr, data = _scipy_wavfile.read(str(src))
        if data.ndim > 1:
            mono = data.mean(axis=1)
        else:
            mono = data.astype(np.float64)
        if np.issubdtype(data.dtype, np.integer):
            mono = mono / float(np.iinfo(data.dtype).max)
        else:
            mono = mono.astype(np.float64)
        if sr != sr_target:
            # Reamostragem linear simples (suficiente para voz falada)
            n_new = int(len(mono) * sr_target / sr)
            mono = np.interp(np.linspace(0, len(mono) - 1, n_new), np.arange(len(mono)), mono)

        total_n = int(float(target_duration) * sr_target)
        buf = np.zeros(total_n, dtype=np.float64)
        start = int(float(intro_sec) * sr_target)
        gap = int(float(gap_sec) * sr_target)
        loops = 0
        pos = start
        if len(mono) == 0:
            return {"ok": False, "error": "Vocal vazio"}
        while pos < total_n:
            end = min(pos + len(mono), total_n)
            if end <= pos:
                break
            buf[pos:end] += mono[: end - pos]
            loops += 1
            pos = end + gap
            if loops > 200:
                break

        stereo = np.column_stack([buf, buf])
        peak = np.max(np.abs(stereo))
        if peak > 0:
            stereo = stereo / peak * 0.85
        out = Path(out_path).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        _scipy_wavfile.write(str(out), sr_target, (np.clip(stereo, -1.0, 1.0) * 32767).astype(np.int16))
        return {"ok": True, "path": str(out), "loops": loops, "vocal_duration": round(len(mono) / sr_target, 2)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _read_mono_float(path: str, sr_target: int = 44100) -> np.ndarray:
    sr, data = _scipy_wavfile.read(str(Path(path).resolve()))
    if data.ndim > 1:
        mono = data.astype(np.float64).mean(axis=1)
    else:
        mono = data.astype(np.float64)
    if np.issubdtype(data.dtype, np.integer):
        mono = mono / float(np.iinfo(data.dtype).max)
    if sr != sr_target and len(mono) > 1:
        n_new = int(len(mono) * sr_target / sr)
        mono = np.interp(np.linspace(0, len(mono) - 1, n_new), np.arange(len(mono)), mono)
    return mono


def assemble_vocal_track(
    clip_paths: list[str],
    target_duration: float,
    out_path: str,
    intro_sec: float = 1.0,
    gap_sec: float = 0.5,
    loop_from_index: int | None = None,
    sr_target: int = 44100,
) -> dict[str, Any]:
    """
    Monta a pista vocal a partir de vários clipes (seções da letra ou falas):
    toca os clipes em ordem a partir de `intro_sec`, com `gap_sec` entre eles.
    Ao terminar a lista, se `loop_from_index` não for None, volta para esse índice
    (ex.: o refrão) e repete até preencher `target_duration` — é assim que a IA
    estrutura verso -> refrão -> refrão -> ponte -> refrão... dentro da música.
    Retorna também o timeline de segmentos {index,start,end} para validação/UI.
    """
    if not clip_paths:
        return {"ok": False, "error": "Nenhum clipe vocal informado"}
    try:
        clips = [_read_mono_float(p, sr_target) for p in clip_paths]
        clips = [c for c in clips if len(c) > 0]
        if not clips:
            return {"ok": False, "error": "Clipes vocais vazios"}

        total_n = int(float(target_duration) * sr_target)
        buf = np.zeros(total_n, dtype=np.float64)
        gap = int(float(gap_sec) * sr_target)
        pos = int(float(intro_sec) * sr_target)
        segments: list[dict[str, Any]] = []

        idx = 0
        guard = 0
        while pos < total_n and guard < 500:
            guard += 1
            clip = clips[idx]
            end = min(pos + len(clip), total_n)
            if end <= pos:
                break
            buf[pos:end] += clip[: end - pos]
            segments.append({
                "index": idx,
                "start": round(pos / sr_target, 3),
                "end": round(end / sr_target, 3),
                "duration": round((end - pos) / sr_target, 3),
            })
            pos = end + gap
            idx += 1
            if idx >= len(clips):
                if loop_from_index is None:
                    break
                idx = max(0, min(int(loop_from_index), len(clips) - 1))

        stereo = np.column_stack([buf, buf])
        peak = np.max(np.abs(stereo))
        if peak > 0:
            stereo = stereo / peak * 0.85
        out = Path(out_path).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        _scipy_wavfile.write(str(out), sr_target, (np.clip(stereo, -1.0, 1.0) * 32767).astype(np.int16))
        return {
            "ok": True,
            "path": str(out),
            "loops": len(segments),
            "segments": segments,
            "clip_durations": [round(len(c) / sr_target, 3) for c in clips],
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def mix_vocal_with_music(
    music_path: str,
    vocal_path: str,
    output_path: str,
    vocal_volume: float = 1.4,
    music_duck_volume: float = 0.55,
) -> dict[str, Any]:
    """
    Mixagem dedicada voz-sobre-música:
    - sidechaincompress abaixa a música enquanto a voz canta (ducking audível)
    - voz com volume reforçado + eco curto de estúdio
    - amix duration=first (duração exata do instrumental), sem loudnorm aqui
      (a normalização acontece uma única vez em optimize_and_export)
    """
    ffmpeg_exe = shutil.which("ffmpeg")
    if not ffmpeg_exe:
        return {"ok": False, "error": "FFMPEG não encontrado no PATH para mixagem vocal."}

    src_music = Path(music_path).resolve()
    src_vocal = Path(vocal_path).resolve()
    out = Path(output_path).resolve()
    if not src_music.exists() or not src_vocal.exists():
        return {"ok": False, "error": f"Faixas não encontradas: music={src_music.exists()} vocal={src_vocal.exists()}"}

    # Duração exata do instrumental para apad/atrim (sidechain pode encurtar ~0,1s)
    target_dur = None
    try:
        info = get_audio_info(str(src_music))
        target_dur = float(info.get("info", {}).get("format", {}).get("duration"))
    except Exception:
        target_dur = None
    pad_part = f",apad=whole_dur={target_dur:.3f},atrim=0:{target_dur:.3f}" if target_dur else ""

    filter_complex = (
        f"[0:a]aresample=44100,aformat=sample_fmts=fltp{pad_part}[gmusic];"
        "[1:a]aresample=44100,aformat=sample_fmts=fltp,asplit=2[vmain][vside];"
        "[gmusic][vside]sidechaincompress=threshold=0.015:ratio=8:attack=15:release=280:makeup=1[ducked];"
        f"[ducked]volume={float(music_duck_volume):.2f}[mvol];"
        f"[vmain]volume={float(vocal_volume):.2f}[vfin];"
        "[mvol][vfin]amix=inputs=2:duration=first:normalize=0:dropout_transition=0,"
        "alimiter=limit=0.95[out]"
    )

    cmd = [
        ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src_music),
        "-i", str(src_vocal),
        "-filter_complex", filter_complex,
        "-map", "[out]",
        "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
        str(out),
    ]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        if proc.returncode != 0:
            return {"ok": False, "error": (proc.stderr.strip() or "Erro no FFMPEG (mix vocal)")[-1200:]}
        return {"ok": True, "output_path": str(out)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def mix_audio_tracks(
    track_a: str,
    track_b: str,
    output_path: str,
    vol_a: float = 1.0,
    vol_b: float = 0.45,
) -> dict[str, Any]:
    ffmpeg_exe = shutil.which("ffmpeg")
    if not ffmpeg_exe:
        return {"ok": False, "error": "FFMPEG não encontrado no PATH para mixagem."}

    src_a = Path(track_a).resolve()
    src_b = Path(track_b).resolve()
    out = Path(output_path).resolve()
    if not src_a.exists() or not src_b.exists():
        return {"ok": False, "error": "Uma ou ambas as faixas selecionadas não existem."}

    filter_complex = (
        f"[0:a]volume={vol_a:.2f}[a0];"
        f"[1:a]volume={vol_b:.2f}[a1];"
        f"[a0][a1]amix=inputs=2:duration=longest:dropout_transition=2:normalize=0,"
        f"loudnorm=I=-16:TP=-1.5:LRA=11[out]"
    )

    cmd = [
        ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src_a),
        "-i", str(src_b),
        "-filter_complex", filter_complex,
        "-map", "[out]",
        "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
        str(out),
    ]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        if proc.returncode != 0:
            return {"ok": False, "error": proc.stderr.strip() or "Erro no FFMPEG amix"}
        return {"ok": True, "output_path": str(out)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def export_to_godot_folder(source_file: str, godot_dir: str, target_filename: str | None = None) -> dict[str, Any]:
    src = Path(source_file).resolve()
    if not src.exists():
        return {"ok": False, "error": f"Arquivo de origem não encontrado: {src}"}
    dest_dir = Path(godot_dir).expanduser().resolve()
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_name = target_filename or src.name
        dest_path = dest_dir / dest_name
        shutil.copy2(str(src), str(dest_path))
        return {"ok": True, "copied_to": str(dest_path)}
    except Exception as e:
        return {"ok": False, "error": str(e)}
