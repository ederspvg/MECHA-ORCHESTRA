"""Auditoria acústica matemática de amostras (Épico 6.0.3, Lei Anti-Ilusão Sonora).

Funções puras sobre arrays NumPy (mono 1D ou estéreo 2D `[samples, channels]`):
sem NaN/Inf, RMS audível, peak anti-clipping e emenda de loop sem clique.
Limiares padrão do plano: RMS > -45 dBFS, Peak <= -0.3 dBFS, seam < 0.01.
"""

import numpy as np

MIN_RMS_DBFS = -45.0
MAX_PEAK_DBFS = -0.3
MAX_LOOP_SEAM = 0.01


def _as_array(samples):
    arr = np.asarray(samples, dtype=float)
    if arr.ndim not in (1, 2) or arr.size == 0:
        raise ValueError(f"samples deve ser array 1D/2D não-vazio, veio shape={arr.shape}")
    return arr


def rms_dbfs(samples) -> float:
    arr = _as_array(samples)
    rms = float(np.sqrt(np.mean(arr**2)))
    return -120.0 if rms <= 0 else 20.0 * np.log10(rms)


def peak_dbfs(samples) -> float:
    arr = _as_array(samples)
    peak = float(np.max(np.abs(arr)))
    return -120.0 if peak <= 0 else 20.0 * np.log10(peak)


def loop_seam(samples) -> float:
    arr = _as_array(samples)
    if arr.ndim == 1:
        return float(abs(arr[-1] - arr[0]))
    return float(np.max(np.abs(arr[-1, :] - arr[0, :])))


def audit_samples(
    samples,
    *,
    loop: bool = False,
    min_rms_dbfs: float = MIN_RMS_DBFS,
    max_peak_dbfs: float = MAX_PEAK_DBFS,
    max_loop_seam: float = MAX_LOOP_SEAM,
) -> dict:
    """Retorna métricas + lista de erros (vazia = aprovado)."""
    arr = _as_array(samples)
    errors = []
    nan_count = int(np.isnan(arr).sum())
    inf_count = int(np.isinf(arr).sum())
    if nan_count:
        errors.append(f"NaN presente ({nan_count} amostras)")
    if inf_count:
        errors.append(f"Inf presente ({inf_count} amostras)")
    rms = rms_dbfs(arr) if not (nan_count or inf_count) else -120.0
    peak = peak_dbfs(arr) if not (nan_count or inf_count) else 999.0
    if rms <= min_rms_dbfs:
        errors.append(f"RMS baixo demais: {rms:.2f} dBFS (mínimo > {min_rms_dbfs})")
    if peak > max_peak_dbfs:
        errors.append(f"Peak alto demais: {peak:.2f} dBFS (máximo <= {max_peak_dbfs})")
    seam = loop_seam(arr) if loop else None
    if loop and seam >= max_loop_seam:
        errors.append(f"Emenda de loop com clique: seam={seam:.4f} (>= {max_loop_seam})")
    return {
        "shape": list(arr.shape),
        "nan_count": nan_count,
        "inf_count": inf_count,
        "rms_dbfs": rms,
        "peak_dbfs": peak,
        "loop_seam": seam,
        "ok": not errors,
        "errors": errors,
    }


def assert_acoustic_ok(samples, **kwargs) -> dict:
    """Levanta AssertionError com todas as falhas; retorna o relatório se ok."""
    report = audit_samples(samples, **kwargs)
    if not report["ok"]:
        raise AssertionError("Falha na auditoria acústica: " + "; ".join(report["errors"]))
    return report
