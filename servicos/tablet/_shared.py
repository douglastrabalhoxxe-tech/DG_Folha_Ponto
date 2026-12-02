"""Auxiliares puros compartilhados entre a fachada do piloto e a unidade de sync.

O modulo ``servicos.tablet_piloto_service`` permanece como fachada e delega a
logica de sincronizacao a ``servicos.tablet.sync``. Os auxiliares puros usados
dos dois lados vivem aqui para que exista uma unica fonte de verdade (sem
duplicacao de codigo e sem dependencia de import entre os modulos).

Este modulo nao importa a fachada nem qualquer servico com efeito colateral:
sao funcoes puras/adaptadores de schema.
"""

import sqlite3
from collections.abc import Mapping
from datetime import datetime
from typing import Any, cast

Record = dict[str, Any]


def _now_iso():
    return datetime.now().isoformat(timespec="seconds")


def _row_dict(row: object) -> Record | None:
    if row is None:
        return None
    if isinstance(row, sqlite3.Row):
        return {str(key): row[key] for key in dict(row)}
    if isinstance(row, Mapping):
        mapping = cast(Mapping[object, object], row)
        return {str(key): value for key, value in mapping.items()}
    raise TypeError("Registro SQLite ou mapping esperado.")


def _required_row_dict(row: object) -> Record:
    item = _row_dict(row)
    if item is None:
        raise ValueError("Registro esperado nao foi encontrado.")
    return item


def _tablet_protected_column(
    conn: sqlite3.Connection,
    table: str,
    column: str,
) -> bool:
    return any(
        str(row["name"]) == column
        for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
    )


def _normalizar_apk_tipo(value: object):
    tipo = str(value or "").strip().lower()
    if tipo in {"portal", "ponto"}:
        return tipo
    return "ponto"


def _apk_versao_payload(payload: Mapping[str, object] | None):
    return str(
        (payload or {}).get("apk_version")
        or (payload or {}).get("app_version")
        or (payload or {}).get("versao_apk")
        or ""
    ).strip()[:80]
