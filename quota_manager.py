"""Rastreador local de cotas Google TTS (Épico 7.5C): anti-429 e anti-billing.

Conta requisições/caracteres por (provedor, bucket) em SQLite local
(`data/quota_usage.sqlite`, ignorado). O dia da cota Gemini zera à meia-noite
`America/Los_Angeles` (documentado pelo Google), por isso os períodos diários
usam esse fuso — nunca a data local da máquina.
"""

import os
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "quota_usage.sqlite"
PACIFIC = ZoneInfo("America/Los_Angeles")
_LOCK = threading.Lock()


def db_path() -> Path:
    return Path(os.environ.get("MECHA_QUOTA_DB_PATH") or DEFAULT_DB_PATH)


def _connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.execute(
        "CREATE TABLE IF NOT EXISTS usage ("
        " provider TEXT, bucket TEXT, period_key TEXT, requests INTEGER, chars INTEGER,"
        " PRIMARY KEY (provider, bucket, period_key))"
    )
    conn.commit()
    return conn


def _period_keys(when: datetime) -> dict[str, str]:
    pac = when.astimezone(PACIFIC)
    utc = when.astimezone(UTC)
    return {
        "day": pac.date().isoformat(),
        "month": pac.strftime("%Y-%m"),
        "minute": utc.strftime("%Y-%m-%dT%H:%M"),
    }


def next_quota_reset(when: datetime | None = None) -> datetime:
    """Próximo reset diário Gemini: meia-noite do Pacífico + 5 min de margem."""
    now = (when or datetime.now(UTC)).astimezone(PACIFIC)
    midnight = now.replace(hour=0, minute=5, second=0, microsecond=0)
    if midnight <= now:
        from datetime import timedelta

        midnight += timedelta(days=1)
    return midnight


def record(provider: str, bucket: str, chars: int = 0, when: datetime | None = None) -> None:
    keys = _period_keys(when or datetime.now(UTC))
    with _LOCK:
        conn = _connect()
        try:
            for kind, period_key in keys.items():
                conn.execute(
                    "INSERT INTO usage (provider, bucket, period_key, requests, chars) VALUES (?,?,?,?,?)"
                    " ON CONFLICT(provider, bucket, period_key) DO UPDATE SET"
                    " requests=requests+1, chars=chars+excluded.chars",
                    (provider, bucket, f"{kind}:{period_key}", 1, int(chars)),
                )
            conn.commit()
        finally:
            conn.close()


def counts(provider: str, bucket: str, when: datetime | None = None,
           path: Path | None = None) -> dict[str, int]:
    keys = _period_keys(when or datetime.now(UTC))
    out = {"requests_today": 0, "chars_today": 0, "requests_minute": 0, "chars_month": 0}
    conn = _connect() if path is None else sqlite3.connect(str(path))
    try:
        rows = conn.execute(
            "SELECT period_key, requests, chars FROM usage WHERE provider=? AND bucket=?",
            (provider, bucket)).fetchall()
    except sqlite3.Error:
        return out
    finally:
        conn.close()
    index = {r[0]: (int(r[1]), int(r[2])) for r in rows}
    req, chars = index.get(f"day:{keys['day']}", (0, 0))
    out["requests_today"], out["chars_today"] = req, chars
    out["requests_minute"] = index.get(f"minute:{keys['minute']}", (0, 0))[0]
    out["chars_month"] = index.get(f"month:{keys['month']}", (0, 0))[1]
    return out


def _cap_int(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name) or default))
    except ValueError:
        return default


def gemini_caps_ok(provider: str, bucket: str, when: datetime | None = None) -> tuple[bool, str]:
    """Tetos conservadores locais (configuráveis) por cima das cotas dinâmicas do Google."""
    current = counts(provider, bucket, when)
    max_rpd = _cap_int("GEMINI_TTS_MAX_RPD", 100)
    max_rpm = _cap_int("GEMINI_TTS_MAX_RPM", 10)
    if current["requests_today"] >= max_rpd:
        return False, f"RPD local atingido ({current['requests_today']}/{max_rpd}) — aguardar reset do Pacífico"
    if current["requests_minute"] >= max_rpm:
        return False, f"RPM local atingido ({current['requests_minute']}/{max_rpm}) — aguardar o próximo minuto"
    return True, ""


# Bucket mensal Cloud -> teto local (90% da franquia gratuita; configuráveis)
CLOUD_MONTHLY_CAPS = {
    "chirp3": ("CLOUD_TTS_CHIRP3_MONTHLY_CHAR_CAP", 900_000),
    "neural2": ("CLOUD_TTS_NEURAL2_MONTHLY_CHAR_CAP", 900_000),
    "studio": ("CLOUD_TTS_STUDIO_MONTHLY_CHAR_CAP", 900_000),
    "wavenet_standard": ("CLOUD_TTS_WAVENET_STANDARD_MONTHLY_CHAR_CAP", 3_600_000),
    "instant_custom": ("CLOUD_TTS_INSTANT_CUSTOM_MONTHLY_CHAR_CAP", 0),
}


def cloud_bucket_for_voice(voice_name: str) -> str:
    name = (voice_name or "").lower()
    if "chirp3" in name:
        return "chirp3"
    if "neural2" in name:
        return "neural2"
    if "studio" in name:
        return "studio"
    if "instant" in name or "custom" in name:
        return "instant_custom"
    return "wavenet_standard"


def cloud_cap_ok(bucket: str, additional_chars: int = 0,
                 when: datetime | None = None) -> tuple[bool, str, dict]:
    env_name, default_cap = CLOUD_MONTHLY_CAPS.get(bucket, ("CLOUD_TTS_MONTHLY_CHAR_CAP", 900_000))
    cap = _cap_int(env_name, default_cap)
    current = counts("google_cloud_tts", bucket, when)
    if current["chars_month"] + int(additional_chars) > cap:
        return False, (f"teto mensal local do bucket {bucket} atingido "
                       f"({current['chars_month']}+{additional_chars}>{cap} caracteres)"), current
    return True, "", current
