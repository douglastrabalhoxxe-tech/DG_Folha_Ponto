"""Regras explicáveis de anomalia para revisão humana no Analytics."""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from datetime import date
from math import asin, cos, radians, sin, sqrt
from statistics import median

CAMPOS_HORA = ("entrada1", "saida1", "entrada2", "saida2", "entrada3", "saida3")
RowData = sqlite3.Row | Mapping[str, object]
Anomaly = dict[str, object]
Coordinate = tuple[float, float]


def _valor(row: RowData, chave: str, padrao: object = None) -> object:
    try:
        return row[chave]
    except (KeyError, IndexError):
        return padrao


def _minutos(horario: object) -> int | None:
    texto = str(horario or "").strip()[:5]
    if len(texto) != 5 or texto[2] != ":":
        return None
    try:
        hora, minuto = (int(parte) for parte in texto.split(":", 1))
    except ValueError:
        return None
    if not (0 <= hora <= 23 and 0 <= minuto <= 59):
        return None
    return hora * 60 + minuto


def _item(
    row: RowData,
    tipo: str,
    detalhe: str,
    pontos: int,
    evidencia: str,
    regra: str,
) -> Anomaly:
    return {
        "funcionario_id": _valor(row, "funcionario_id"),
        "funcionario": _valor(row, "funcionario", _valor(row, "nome", "")),
        "departamento": _valor(row, "departamento", "Sem setor") or "Sem setor",
        "data": str(_valor(row, "data", "") or ""),
        "tipo": tipo,
        "detalhe": detalhe,
        "pontos": int(pontos),
        "evidencia": evidencia,
        "regra": regra,
        "revisao_humana_obrigatoria": True,
    }


def _coordenada(item: RowData, prefixo: str = "") -> Coordinate | None:
    try:
        latitude = float(str(_valor(item, f"{prefixo}latitude")))
        longitude = float(str(_valor(item, f"{prefixo}longitude")))
    except (TypeError, ValueError):
        return None
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None
    return latitude, longitude


def _coordenada_fixa(item: RowData) -> Coordinate | None:
    try:
        latitude = float(str(_valor(item, "gps_latitude_fixa")))
        longitude = float(str(_valor(item, "gps_longitude_fixa")))
    except (TypeError, ValueError):
        return None
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None
    return latitude, longitude


def _row_na_data(row: RowData, item: RowData) -> dict[str, object]:
    if isinstance(row, sqlite3.Row):
        base: dict[str, object] = {key: row[key] for key in row.keys()}
    else:
        base = dict(row)
    data_hora = str(_valor(item, "data_hora", "") or "")
    if len(data_hora) >= 10:
        base["data"] = data_hora[:10]
    return base


def _distancia_km(a: Coordinate, b: Coordinate) -> float:
    """Distância Haversine, suficiente para triagem geográfica explicável."""
    lat1, lon1 = (radians(valor) for valor in a)
    lat2, lon2 = (radians(valor) for valor in b)
    dlat, dlon = lat2 - lat1, lon2 - lon1
    termo = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 6371.0088 * 2 * asin(sqrt(min(1, termo)))


def _anomalias_gps(
    localizacoes: Iterable[RowData] | None,
    por_funcionario: Mapping[object, list[RowData]],
) -> list[Anomaly]:
    resultados: list[Anomaly] = []
    validas: list[tuple[RowData, Coordinate, float]] = []
    for item in localizacoes or []:
        coordenada = _coordenada(item)
        if not coordenada:
            continue
        try:
            precisao = float(str(_valor(item, "precisao_metros")))
        except (TypeError, ValueError):
            continue
        if precisao < 0 or precisao > 250:
            continue
        validas.append((item, coordenada, precisao))

    # Primeiro usa a posição fixa cadastrada do dispositivo, quando disponível.
    ja_sinalizadas: set[tuple[object, str, object]] = set()
    for item, coordenada, precisao in validas:
        referencia = _coordenada_fixa(item)
        fid = _valor(item, "funcionario_id")
        if not referencia or fid not in por_funcionario:
            continue
        distancia = _distancia_km(referencia, coordenada)
        if distancia < 1:
            continue
        chave = (
            fid,
            str(_valor(item, "data_hora", ""))[:10],
            _valor(item, "dispositivo_id"),
        )
        if chave in ja_sinalizadas:
            continue
        ja_sinalizadas.add(chave)
        row = _row_na_data(por_funcionario[fid][-1], item)
        resultados.append(
            _item(
                row,
                "Localização distante do dispositivo fixo",
                f"Uma batida está a {distancia:.2f} km da posição fixa cadastrada e requer conferência.",
                65,
                (
                    f"distância={distancia:.2f} km; precisão={precisao:.0f} m; "
                    f"dispositivo={_valor(item, 'dispositivo_nome', _valor(item, 'dispositivo_id', '-'))}"
                ),
                "GPS com precisão de até 250 m e distância mínima de 1 km da posição fixa",
            )
        )

    # Em ponto móvel, compara apenas histórico suficiente do mesmo funcionário e obra/local.
    grupos: defaultdict[
        tuple[object, str], list[tuple[RowData, Coordinate, float]]
    ] = defaultdict(list)
    for item, coordenada, precisao in validas:
        if _coordenada_fixa(item):
            continue
        fid = _valor(item, "funcionario_id")
        local = str(_valor(item, "obra_local", "") or "").strip().casefold()
        if fid in por_funcionario and local:
            grupos[(fid, local)].append((item, coordenada, precisao))
    for (fid, _local), pontos in grupos.items():
        if len(pontos) < 4:
            continue
        centro = (
            median([coordenada[0] for _, coordenada, _ in pontos]),
            median([coordenada[1] for _, coordenada, _ in pontos]),
        )
        for item, coordenada, precisao in pontos:
            distancia = _distancia_km(centro, coordenada)
            if distancia < 5:
                continue
            row = _row_na_data(por_funcionario[fid][-1], item)
            resultados.append(
                _item(
                    row,
                    "Localização móvel fora do padrão recente",
                    f"Uma batida está a {distancia:.2f} km do centro das demais localizações do mesmo local e requer conferência.",
                    45,
                    (
                        f"distância={distancia:.2f} km; precisão={precisao:.0f} m; "
                        f"amostra={len(pontos)}; local={_valor(item, 'obra_local', '-') or '-'}"
                    ),
                    "ao menos quatro pontos do mesmo local, precisão de até 250 m e desvio mínimo de 5 km",
                )
            )
    return resultados


def _anomalias_ajustes(
    ajustes: Iterable[RowData] | None,
    por_funcionario: Mapping[object, list[RowData]],
) -> list[Anomaly]:
    por_func: defaultdict[object, list[RowData]] = defaultdict(list)
    for item in ajustes or []:
        fid = _valor(item, "funcionario_id")
        if fid in por_funcionario:
            por_func[fid].append(item)
    resultados: list[Anomaly] = []
    for fid, itens in por_func.items():
        if len(itens) < 5:
            continue
        dias_trabalhados = max(
            1,
            len(
                {
                    str(_valor(row, "data", ""))
                    for row in por_funcionario[fid]
                    if any(_valor(row, campo) for campo in CAMPOS_HORA)
                }
            ),
        )
        proporcao = len(itens) / dias_trabalhados * 100
        row = por_funcionario[fid][-1]
        usuarios = sorted(
            {str(_valor(item, "usuario", "") or "não identificado") for item in itens}
        )
        resultados.append(
            _item(
                row,
                "Ajustes manuais frequentes",
                f"Foram registrados {len(itens)} ajustes manuais em {dias_trabalhados} dia(s) com ponto; o padrão requer conferência.",
                min(100, len(itens) * 10),
                f"ajustes={len(itens)}; proporção={proporcao:.1f}%; responsáveis={', '.join(usuarios[:4])}",
                "cinco ou mais ajustes manuais justificados no período",
            )
        )
    return resultados


def detectar_anomalias_avancadas(
    rows: Iterable[RowData],
    origens: Iterable[RowData] | None = None,
    localizacoes: Iterable[RowData] | None = None,
    ajustes: Iterable[RowData] | None = None,
) -> list[Anomaly]:
    """Detecta padrões suspeitos sem tomar decisão sobre o funcionário."""
    registros = list(rows or [])
    resultados: list[Anomaly] = []
    por_funcionario: defaultdict[object, list[RowData]] = defaultdict(list)
    extras_por_funcionario: defaultdict[object, float] = defaultdict(float)

    for row in registros:
        fid = _valor(row, "funcionario_id")
        por_funcionario[fid].append(row)
        extras_por_funcionario[fid] += float(
            str(_valor(row, "horas_extras", 0) or 0)
        )
        batidas: list[tuple[object, int]] = []
        for campo in CAMPOS_HORA:
            texto = _valor(row, campo)
            minuto = _minutos(texto)
            if minuto is not None:
                batidas.append((texto, minuto))
        minutos = [minuto for _, minuto in batidas]

        if len(minutos) >= 4 and all(minuto % 15 == 0 for minuto in minutos):
            resultados.append(
                _item(
                    row,
                    "Horários excessivamente arredondados",
                    "Todas as batidas do dia estão em intervalos exatos de 15 minutos.",
                    30,
                    ", ".join(str(texto)[:5] for texto, _ in batidas),
                    "quatro ou mais batidas e 100% dos minutos em 00/15/30/45",
                )
            )
        repetidos = [minuto for minuto, total in Counter(minutos).items() if total > 1]
        if repetidos:
            horario = f"{repetidos[0] // 60:02d}:{repetidos[0] % 60:02d}"
            resultados.append(
                _item(
                    row,
                    "Marcações repetidas no mesmo minuto",
                    f"Há mais de uma marcação às {horario}.",
                    55,
                    ", ".join(str(texto)[:5] for texto, _ in batidas),
                    "duas ou mais batidas com a mesma hora e minuto no dia",
                )
            )

        pares: list[tuple[int, int, str, str]] = []
        for entrada, saida in (
            ("entrada1", "saida1"),
            ("entrada2", "saida2"),
            ("entrada3", "saida3"),
        ):
            inicio, fim = _minutos(_valor(row, entrada)), _minutos(_valor(row, saida))
            if inicio is not None and fim is not None:
                pares.append((inicio, fim, entrada, saida))
                if fim <= inicio:
                    resultados.append(
                        _item(
                            row,
                            "Intervalo de jornada impossível",
                            f"{saida} não ocorre depois de {entrada}.",
                            80,
                            f"{entrada}={_valor(row, entrada)}; {saida}={_valor(row, saida)}",
                            "saída menor ou igual à entrada do mesmo turno",
                        )
                    )
        for anterior, seguinte in zip(pares, pares[1:]):
            if seguinte[0] < anterior[1]:
                resultados.append(
                    _item(
                        row,
                        "Sobreposição de jornadas",
                        f"{seguinte[2]} ocorre antes de {anterior[3]}.",
                        75,
                        f"{anterior[3]}={anterior[1] // 60:02d}:{anterior[1] % 60:02d}; "
                        f"{seguinte[2]}={seguinte[0] // 60:02d}:{seguinte[0] % 60:02d}",
                        "início do turno seguinte anterior ao fim do turno anterior",
                    )
                )

    for fid, itens in por_funcionario.items():
        ordenados = sorted(itens, key=lambda row: str(_valor(row, "data", "")))
        entradas: list[int] = []
        for row in ordenados:
            minuto_entrada = _minutos(_valor(row, "entrada1"))
            if minuto_entrada is None:
                continue
            if len(entradas) >= 4:
                referencia = median(entradas[-10:])
                desvio = abs(minuto_entrada - referencia)
                if desvio >= 180:
                    desvio_minutos = int(round(desvio))
                    resultados.append(
                        _item(
                            row,
                            "Mudança brusca de padrão individual",
                            f"Primeira entrada desviou {desvio_minutos // 60}h{desvio_minutos % 60:02d} do padrão recente.",
                            45,
                            f"entrada={minuto_entrada // 60:02d}:{minuto_entrada % 60:02d}; mediana={int(referencia) // 60:02d}:{int(referencia) % 60:02d}",
                            "desvio de pelo menos três horas após quatro dias com histórico",
                        )
                    )
            entradas.append(minuto_entrada)

        sequencia: list[tuple[date, RowData]] = []
        for row in ordenados:
            try:
                dia = date.fromisoformat(str(_valor(row, "data")))
            except (TypeError, ValueError):
                continue
            if not any(_valor(row, campo) for campo in CAMPOS_HORA):
                continue
            if sequencia and (dia - sequencia[-1][0]).days != 1:
                sequencia = []
            sequencia.append((dia, row))
            if len(sequencia) == 7:
                resultados.append(
                    _item(
                        row,
                        "Sequência excessiva de dias trabalhados",
                        "Foram encontrados sete dias consecutivos com marcação.",
                        65,
                        f"{sequencia[0][0].isoformat()} a {sequencia[-1][0].isoformat()}",
                        "sete dias consecutivos com ao menos uma batida",
                    )
                )

    total_extras = sum(extras_por_funcionario.values())
    if total_extras >= 10 and extras_por_funcionario:
        fid_top, horas_top = max(
            extras_por_funcionario.items(), key=lambda item: item[1]
        )
        participacao = horas_top / total_extras * 100 if total_extras else 0
        if participacao >= 60:
            row = por_funcionario[fid_top][-1]
            resultados.append(
                _item(
                    row,
                    "Horas extras concentradas",
                    f"Um funcionário concentra {participacao:.1f}% das horas extras do período.",
                    45,
                    f"{horas_top:.2f}h de {total_extras:.2f}h",
                    "ao menos 10h no período e concentração individual igual ou superior a 60%",
                )
            )

    por_dispositivo: defaultdict[object, set[object]] = defaultdict(set)
    por_func_dispositivo: Counter[tuple[object, object]] = Counter()
    for origem in origens or []:
        dispositivo = _valor(origem, "dispositivo_id") or _valor(
            origem, "dispositivo_nome"
        )
        fid = _valor(origem, "funcionario_id")
        if not dispositivo or not fid:
            continue
        por_dispositivo[dispositivo].add(fid)
        por_func_dispositivo[(fid, dispositivo)] += 1
    for (fid, dispositivo), total in por_func_dispositivo.items():
        usuarios = len(por_dispositivo[dispositivo])
        if usuarios >= 8 and total >= 4 and fid in por_funcionario:
            row = por_funcionario[fid][-1]
            resultados.append(
                _item(
                    row,
                    "Uso atípico do mesmo dispositivo",
                    f"O dispositivo aparece para {usuarios} funcionários no período.",
                    35,
                    f"dispositivo={dispositivo}; marcações do funcionário={total}",
                    "dispositivo compartilhado por oito ou mais funcionários",
                )
            )

    resultados.extend(_anomalias_gps(localizacoes, por_funcionario))
    resultados.extend(_anomalias_ajustes(ajustes, por_funcionario))

    return resultados
