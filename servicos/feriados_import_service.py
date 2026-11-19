"""Importacao de feriados nacionais para o cadastro local (offline ou online).

A importacao busca a base publica de feriados nacionais e faz upsert no
cadastro local de feriados. A busca so ocorre sob demanda (acao explicita do
usuario) e exige conexao com a internet no momento da operacao. O cadastro
manual permanece sempre disponivel, independente deste recurso.
"""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from modelos.feriados_model import add_feriado

BRASILAPI_FERIADOS_URL = "https://brasilapi.com.br/api/feriados/v1/"
_TIMEOUT_SECONDS = 10.0
_MIN_ANO = 2020
_MAX_ANO = 2035


class FeriadosImportError(Exception):
    """Falha ao consultar ou interpretar a base de feriados nacionais."""


def _fetch_feriados_json(ano: int) -> list[dict[str, Any]]:
    url = f"{BRASILAPI_FERIADOS_URL}{int(ano)}"
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "DG-Folha-Ponto/3.3",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
            raw = response.read().decode("utf-8")
    except Exception as exc:
        raise FeriadosImportError(
            f"Nao foi possivel consultar a base de feriados nacionais: {exc}"
        ) from exc
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise FeriadosImportError(
            "A base de feriados nacionais devolveu uma resposta invalida."
        ) from exc
    if not isinstance(data, list):
        raise FeriadosImportError(
            "Formato inesperado da base de feriados nacionais."
        )
    return [item for item in data if isinstance(item, dict)]


def importar_feriados_nacionais(ano: int | str) -> dict[str, Any]:
    """Importa feriados nacionais do ano informado para o cadastro local.

    Faz upsert (INSERT OR REPLACE) de cada feriado pelo par (data, descricao).
    Retorna map com contagem e relacao dos importados.
    """
    try:
        ano_int = int(ano)
    except (TypeError, ValueError):
        raise ValueError("Ano do feriado invalido.") from None
    if ano_int < _MIN_ANO or ano_int > _MAX_ANO:
        raise ValueError(f"Ano fora da faixa suportada ({_MIN_ANO}-{_MAX_ANO}).")

    itens = _fetch_feriados_json(ano_int)
    importados: list[dict[str, str]] = []
    ignorados: list[dict[str, Any]] = []

    for item in itens:
        tipo = str(item.get("type") or "national").strip().lower()
        if tipo != "national":
            ignorados.append(
                {"data": item.get("date"), "nome": item.get("name"), "motivo": f"tipo={tipo}"}
            )
            continue
        data = str(item.get("date") or "").strip()
        nome = str(item.get("name") or "").strip()
        if len(data) != 10 or data[4] != "-" or not nome:
            ignorados.append(
                {"data": data, "nome": nome, "motivo": "data/nome invalidos"}
            )
            continue
        add_feriado(data, nome)
        importados.append({"data": data, "descricao": nome})

    return {
        "ano": ano_int,
        "total": len(importados),
        "importados": importados,
        "ignorados": ignorados,
    }
