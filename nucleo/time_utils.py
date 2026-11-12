"""Política central de datas: UTC no armazenamento e horário local na interface."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = timezone.utc


def _load_sao_paulo_timezone() -> tzinfo:
    try:
        return ZoneInfo("America/Sao_Paulo")
    except ZoneInfoNotFoundError:  # Python portátil antes da instalação do tzdata.
        return timezone(timedelta(hours=-3), name="America/Sao_Paulo")


SAO_PAULO: tzinfo = _load_sao_paulo_timezone()


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_now_iso(*, timespec: str = "seconds") -> str:
    return utc_now().isoformat(timespec=timespec).replace("+00:00", "Z")


def local_now() -> datetime:
    return utc_now().astimezone(SAO_PAULO)


def local_today() -> date:
    return local_now().date()


def local_date_start_utc_iso(day: date) -> str:
    local_start = datetime.combine(day, time.min, tzinfo=SAO_PAULO)
    return (
        local_start.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    )


def parse_stored_datetime(value: object) -> datetime:
    """Lê ISO novo em UTC e trata timestamp legado sem fuso como São Paulo."""

    raw = str(value or "").strip()
    if not raw:
        raise ValueError("Timestamp vazio.")
    parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=SAO_PAULO)
    return parsed.astimezone(UTC)


def to_local(value: object) -> datetime:
    return parse_stored_datetime(value).astimezone(SAO_PAULO)
