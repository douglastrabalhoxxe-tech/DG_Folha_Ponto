"""Locais permitidos para bater ponto: so avisa.

A Portaria 671 proibe restringir a marcacao; por isso nada aqui bloqueia ou altera a batida.
"""

import logging
import math
from typing import Any

from modelos.auditoria_model import log_acao
from modelos.financeiro_model import proximo_mes
from nucleo.database import get_conn
from nucleo.validacao import ParametroInvalido, parse_int_required
from servicos.analytics_anomalias import _distancia_km
from servicos.analytics_anomalias_service import _localizacoes_tablet
from servicos.rh_comum_service import Payload, identificador, texto

logger = logging.getLogger(__name__)


def listar_locais(*, apenas_ativos: bool = False) -> list[dict[str, Any]]:
    filtro = "WHERE ativo=1" if apenas_ativos else ""
    with get_conn() as conn:
        return [
            dict(linha)
            for linha in conn.execute(f"SELECT * FROM locais_permitidos {filtro} ORDER BY ativo DESC, nome")
        ]


def _grau(payload: Payload, campo: str, limite: float) -> float:
    try:
        valor = float(str(payload.get(campo)).replace(",", "."))
    except ValueError:
        valor = math.nan
    if not abs(valor) <= limite:
        raise ParametroInvalido(campo, "coordenada inválida")
    return valor


def salvar_local(payload: Payload, *, usuario: str) -> int:
    """Cria ou, com ``id``, altera um local."""
    valores = (
        texto(payload, "nome", 80, 2),
        _grau(payload, "latitude", 90),
        _grau(payload, "longitude", 180),
        parse_int_required("raio_metros", fonte=payload, min_value=10, max_value=100_000),
        int(str(payload.get("ativo", "1")) == "1"),
    )
    local_id = identificador(payload, "id") if payload.get("id") else None
    with get_conn() as conn:
        gravado = conn.execute(
            "INSERT INTO locais_permitidos (id, nome, latitude, longitude, raio_metros, ativo) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET nome=excluded.nome, "
            "latitude=excluded.latitude, longitude=excluded.longitude, "
            "raio_metros=excluded.raio_metros, ativo=excluded.ativo",
            (local_id, *valores),
        )
        registro = local_id or int(gravado.lastrowid or 0)
        log_acao(
            usuario, "LOCAL_PERMITIDO_SALVO", "locais_permitidos", registro_id=registro,
            detalhes=dict(zip(("nome", "latitude", "longitude", "raio_metros", "ativo"), valores, strict=True)),
            conn=conn,
        )
        conn.commit()
    return registro


def _fora(locais: list[dict[str, Any]], batida: Any) -> dict[str, Any] | None:
    """Local mais proximo quando a batida esta fora de todos, ja descontada a precisao do GPS."""
    try:
        ponto = (float(batida["latitude"]), float(batida["longitude"]))
        precisao = float(batida.get("precisao_metros") or 0)
    except (KeyError, TypeError, ValueError):
        return None
    distancias = [
        (_distancia_km(ponto, (local["latitude"], local["longitude"])) * 1000, local) for local in locais
    ]
    if any(metros - precisao <= local["raio_metros"] for metros, local in distancias):
        return None
    metros, local = min(distancias, key=lambda item: item[0])
    quando = str(batida.get("data_hora") or batida.get("data_hora_local") or "")
    return {"local": local["nome"], "metros": round(metros), "precisao": round(precisao), "quando": quando}


def _texto(fora: dict[str, Any]) -> str:
    distancia = f"{fora['metros']} m" if fora["metros"] < 1000 else f"{fora['metros'] / 1000:.1f} km"
    return f"Batida das {fora['quando'][11:16]} fora dos locais permitidos: a {distancia} de {fora['local']}."


def aviso_da_batida(batida: dict[str, Any]) -> list[str]:
    """Nunca falha: a batida ja foi aceita."""
    try:
        locais = listar_locais(apenas_ativos=True)
        fora = _fora(locais, batida) if locais else None
    except Exception:
        logger.exception("Falha ao conferir o local da batida")
        return []
    return [_texto(fora)] if fora else []


def avisos_por_registro(funcionario_id: int, mes: int, ano: int) -> dict[int, list[str]]:
    """Avisos de local por dia de ponto (id em registros_ponto)."""
    locais = listar_locais(apenas_ativos=True)
    if not locais:
        return {}
    saida: dict[int, list[str]] = {}
    # A saida de um turno do ultimo dia pode cair no mes seguinte.
    for periodo in ((mes, ano), proximo_mes(mes, ano)):
        for batida in _localizacoes_tablet(*periodo, {funcionario_id}):
            fora = _fora(locais, batida)
            if fora:
                saida.setdefault(batida["registro_ponto_id"], []).append(_texto(fora))
    return saida


def batidas_fora(mes: int, ano: int, funcs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Relatorio do mes das batidas fora de todos os locais ativos."""
    locais = listar_locais(apenas_ativos=True)
    if not locais:
        return []
    nomes = {func["id"]: func["nome"] for func in funcs}
    itens = [
        {**fora, "nome": nomes[batida["funcionario_id"]]}
        for batida in _localizacoes_tablet(mes, ano, set(nomes))
        if (fora := _fora(locais, batida))
    ]
    return sorted(itens, key=lambda item: item["quando"], reverse=True)
