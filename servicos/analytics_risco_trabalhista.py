from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import Protocol, Required, TypedDict, cast

import nucleo.database as database
import nucleo.field_crypto as field_crypto
import nucleo.jornada_legal as jornada_legal
from nucleo.utils import row_has_key
from servicos.kpi_service import KPIService

SqlParam = str | int | float | bytes | None
RowLike = sqlite3.Row | Mapping[str, object]
Filtros = dict[str, str | int]


class RiscoAgregado(TypedDict, total=False):
    funcionario_id: int
    nome: str
    departamento: str
    tipo_pagamento: str
    categoria: str
    valor_estimado: Required[float]
    ocorrencias: Required[int]
    horas_risco: float


class RiscoDetalhe(TypedDict):
    funcionario_id: int
    funcionario: str
    departamento: str
    data: object
    categoria: str
    descricao: str
    horas_risco: float
    valor_estimado: float
    severidade: str


class Semana(TypedDict):
    row: RowLike
    horas: float


class PJMonitorado(TypedDict):
    funcionario_id: int
    nome: str
    departamento: str
    dias_com_ponto: int
    horas_registradas: float
    observacao: str


class KPIServiceProtocol(Protocol):
    @staticmethod
    def normalizar_filtros(
        filters: Mapping[str, object] | None = None,
    ) -> Filtros: ...

    @staticmethod
    def data_limite_referencia(mes: int, ano: int) -> date | None: ...


_GET_DB = cast(Callable[[], sqlite3.Connection], database.get_db)
_DECRYPT_TEXT = cast(Callable[[object], str], field_crypto.decrypt_text)
_KPI_SERVICE = cast(type[KPIServiceProtocol], KPIService)


def _to_float(value: object, default: float = 0.0) -> float:
    if value in (None, ""):
        return default
    if isinstance(value, (str, bytes, bytearray, int, float)):
        return float(value)
    raise TypeError(f"Valor numerico invalido: {type(value).__name__}")


def _to_int(value: object, default: int = 0) -> int:
    if value in (None, ""):
        return default
    if isinstance(value, (str, bytes, bytearray, int, float)):
        return int(value)
    raise TypeError(f"Valor inteiro invalido: {type(value).__name__}")


def divisor_salario_vigente(data: object | None, carga_mensal: object | None) -> float:
    """Divisor legal vigente na data, limitado ao convencional mais favoravel."""
    try:
        convencional = float(carga_mensal)
    except (TypeError, ValueError):
        return float(jornada_legal.divisor_salario_hora(data))
    if convencional <= 0:
        return convencional
    return jornada_legal.divisor_efetivo(data, convencional)


def valor_hora_funcionario(row: RowLike, data: object | None = None) -> float:
    """Valor-hora com o divisor legal da data do fato (44/42/40 -> 220/210/200)."""
    tipo = row["tipo_pagamento"] if row_has_key(row, "tipo_pagamento") else None
    if tipo == "mensal":
        salario = _to_float(row["salario_mensal"])
        carga = row["carga_horaria_mensal"] if row_has_key(row, "carga_horaria_mensal") else None
        divisor = divisor_salario_vigente(data, carga)
        return salario / divisor if divisor > 0 else 0.0
    return _to_float(row["valor_hora"])


def limite_semanal_vigente(
    data: object | None, regras: Mapping[str, object] | None = None
) -> float:
    """Limite semanal legal vigente; a regra gravada so pode ser mais favoravel."""
    legal = jornada_legal.limite_semanal_horas(data)
    if not regras:
        return legal
    configurado = _to_float(regras.get("limite_semanal_horas"), legal)
    return min(legal, configurado) if configurado > 0 else legal


def is_pj_row(row: RowLike) -> bool:
    tipo = str(row["tipo_pagamento"] if row_has_key(row, "tipo_pagamento") else "").strip().lower()
    has_cnpj = bool(
        str(row["cnpj_terceirizado_hash"] if row_has_key(row, "cnpj_terceirizado_hash") else "").strip()
    )
    return has_cnpj or tipo == "hora"


def time_to_minutes(value: object) -> int | None:
    raw = str(value or "").strip()
    if not raw or raw.upper() == "FALTA":
        return None
    parts = raw.split(":")
    if len(parts) < 2:
        return None
    return int(parts[0]) * 60 + int(parts[1])


def intervalo_intrajornada_minutos(row: RowLike) -> int:
    intervalos: list[int] = []
    s1 = time_to_minutes(row["saida1"])
    e2 = time_to_minutes(row["entrada2"])
    s2 = time_to_minutes(row["saida2"])
    e3 = time_to_minutes(row["entrada3"])
    if s1 is not None and e2 is not None and e2 > s1:
        intervalos.append(e2 - s1)
    if s2 is not None and e3 is not None and e3 > s2:
        intervalos.append(e3 - s2)
    return sum(intervalos)


def add_risco_bucket(
    buckets: dict[str, RiscoAgregado],
    chave: str,
    valor: float,
    ocorrencias: int = 1,
) -> None:
    item = buckets.setdefault(chave, {"categoria": chave, "valor_estimado": 0.0, "ocorrencias": 0})
    item["valor_estimado"] += valor
    item["ocorrencias"] += ocorrencias


def obter_risco_trabalhista_financeiro(
    mes: int,
    ano: int,
    filters: Mapping[str, object] | None,
    regras: Mapping[str, object],
) -> dict[str, object]:
    filtros = _KPI_SERVICE.normalizar_filtros(filters)
    db = _GET_DB()
    cursor = db.cursor()

    clauses = [
        "CAST(strftime('%m', rp.data) AS INTEGER) = ?",
        "CAST(strftime('%Y', rp.data) AS INTEGER) = ?",
        "f.ativo = 1",
    ]
    params: list[SqlParam] = [mes, ano]
    data_limite = _KPI_SERVICE.data_limite_referencia(mes, ano)
    if data_limite:
        clauses.append("date(rp.data) <= ?")
        params.append(data_limite.isoformat())
    else:
        clauses.append("1 = 0")
    if filtros.get("funcionario_id"):
        clauses.append("rp.funcionario_id = ?")
        params.append(filtros["funcionario_id"])
    if filtros.get("departamento"):
        clauses.append("f.departamento = ?")
        params.append(filtros["departamento"])

    rows = cursor.execute(
        f"""
        SELECT
            rp.funcionario_id,
            rp.data,
            rp.entrada1,
            rp.saida1,
            rp.entrada2,
            rp.saida2,
            rp.entrada3,
            rp.saida3,
            COALESCE(rp.total_horas, 0) AS total_horas,
            COALESCE(rp.horas_extras, 0) AS horas_extras_50,
            COALESCE(rp.horas_extras_100, 0) AS horas_extras_100,
            COALESCE(rp.status_dia, 'Trabalho') AS status_dia,
            f.nome,
            f.departamento,
            f.tipo_pagamento,
            abrir_valor(f.valor_hora) AS valor_hora,
            abrir_valor(f.salario_mensal) AS salario_mensal,
            f.carga_horaria,
            f.carga_horaria_mensal,
            f.cnpj_terceirizado_hash
        FROM registros_ponto rp
        JOIN funcionarios f ON f.id = rp.funcionario_id
        WHERE {" AND ".join(clauses)}
        ORDER BY rp.funcionario_id, rp.data
        """,
        params,
    ).fetchall()

    feriados: set[str] = {
        str(row[0])
        for row in cursor.execute(
            """
            SELECT data FROM feriados
            WHERE CAST(strftime('%m', data) AS INTEGER) = ?
              AND CAST(strftime('%Y', data) AS INTEGER) = ?
            """,
            (mes, ano),
        ).fetchall()
    }

    por_funcionario: dict[int, RiscoAgregado] = {}
    por_setor: dict[str, RiscoAgregado] = {}
    por_categoria: dict[str, RiscoAgregado] = {}
    detalhes: list[RiscoDetalhe] = []
    semanas: dict[tuple[int, int], Semana] = {}
    jornadas: dict[int, list[RowLike]] = {}
    pjs_monitorados: dict[int, PJMonitorado] = {}

    def add_event(
        row: RowLike,
        categoria: str,
        descricao: str,
        valor: float,
        horas: float = 0.0,
        severidade: str = "warning",
    ) -> None:
        nome = _DECRYPT_TEXT(row["nome"])
        departamento = str(row["departamento"] or "Sem setor")
        fid = _to_int(row["funcionario_id"])
        funcionario = por_funcionario.setdefault(
            fid,
            {
                "funcionario_id": fid,
                "nome": nome,
                "departamento": departamento,
                "tipo_pagamento": str(row["tipo_pagamento"] or "hora"),
                "valor_estimado": 0.0,
                "ocorrencias": 0,
                "horas_risco": 0.0,
            },
        )
        setor = por_setor.setdefault(
            departamento,
            {"departamento": departamento, "valor_estimado": 0.0, "ocorrencias": 0, "horas_risco": 0.0},
        )
        funcionario["valor_estimado"] += valor
        funcionario["ocorrencias"] += 1
        funcionario["horas_risco"] = funcionario.get("horas_risco", 0.0) + horas
        setor["valor_estimado"] += valor
        setor["ocorrencias"] += 1
        setor["horas_risco"] = setor.get("horas_risco", 0.0) + horas
        add_risco_bucket(por_categoria, categoria, valor)
        detalhes.append(
            {
                "funcionario_id": fid,
                "funcionario": nome,
                "departamento": departamento,
                "data": row["data"],
                "categoria": categoria,
                "descricao": descricao,
                "horas_risco": round(horas, 2),
                "valor_estimado": round(valor, 2),
                "severidade": severidade,
            }
        )

    for row in rows:
        data_obj = datetime.strptime(str(row["data"]), "%Y-%m-%d").date()
        valor_hora = valor_hora_funcionario(row, data_obj)
        total_horas = _to_float(row["total_horas"])
        horas_extras = _to_float(row["horas_extras_50"]) + _to_float(
            row["horas_extras_100"]
        )
        carga_diaria = _to_float(row["carga_horaria"], 8.0)

        if is_pj_row(row):
            nome = _DECRYPT_TEXT(row["nome"])
            pj = pjs_monitorados.setdefault(
                _to_int(row["funcionario_id"]),
                {
                    "funcionario_id": _to_int(row["funcionario_id"]),
                    "nome": nome,
                    "departamento": str(row["departamento"] or "Sem setor"),
                    "dias_com_ponto": 0,
                    "horas_registradas": 0.0,
                    "observacao": "PJ/horista excluido das regras CLT estimadas de jornada, intervalo e DSR.",
                },
            )
            if total_horas > 0:
                pj["dias_com_ponto"] += 1
                pj["horas_registradas"] += total_horas
            continue

        funcionario_id = _to_int(row["funcionario_id"])
        week_key = (funcionario_id, data_obj.isocalendar()[1])
        semanas[week_key] = semanas.get(week_key, {"row": row, "horas": 0.0})
        semanas[week_key]["horas"] += total_horas
        jornadas.setdefault(funcionario_id, []).append(row)

        limite_diario = _to_float(regras["limite_diario_horas"], 10.0)
        if total_horas > limite_diario:
            horas = total_horas - limite_diario
            add_event(
                row,
                f"Jornada acima de {limite_diario:g}h",
                "Potencial excesso acima do limite diário usado como referência.",
                horas * valor_hora * _to_float(regras["adicional_extra_50"], 1.5),
                horas,
                "critical",
            )

        limite_extra = _to_float(regras["limite_extra_diaria_horas"], 2.0)
        if horas_extras > limite_extra:
            horas = horas_extras - limite_extra
            add_event(
                row,
                f"Horas extras acima de {limite_extra:g}h/dia",
                f"Quantidade diária de horas extras acima da referência de {limite_extra:g}h.",
                horas * valor_hora * _to_float(regras["adicional_extra_50"], 1.5),
                horas,
                "critical",
            )

        intervalo = intervalo_intrajornada_minutos(row)
        minimo_intervalo = (
            _to_int(regras["intervalo_min_maior_6h"], 60)
            if total_horas > 6
            else _to_int(regras["intervalo_min_4h_6h"], 15)
            if total_horas > 4
            else 0
        )
        if minimo_intervalo and intervalo < minimo_intervalo:
            minutos = minimo_intervalo - intervalo
            horas = minutos / 60.0
            add_event(
                row,
                "Intervalo intrajornada insuficiente",
                f"Intervalo registrado de {intervalo} min; referência mínima de {minimo_intervalo} min.",
                horas * valor_hora * _to_float(regras["adicional_extra_50"], 1.5),
                horas,
                "critical",
            )

        is_domingo = data_obj.weekday() == 6
        is_feriado = row["data"] in feriados
        if total_horas > 0 and (is_domingo or is_feriado):
            categoria = "Trabalho em feriado" if is_feriado else "Trabalho em domingo"
            add_event(
                row,
                categoria,
                "Estimativa considera pagamento em dobro quando não houver compensação informada.",
                total_horas
                * valor_hora
                * _to_float(regras["adicional_domingo_feriado"], 2.0),
                total_horas,
                "warning",
            )

        if total_horas > carga_diaria and horas_extras <= 0:
            horas = total_horas - carga_diaria
            add_event(
                row,
                "Hora extra não destacada",
                "Jornada superou a carga diária, mas sem hora extra destacada no registro.",
                horas * valor_hora * _to_float(regras["adicional_extra_50"], 1.5),
                horas,
                "warning",
            )

    for item in semanas.values():
        horas = item["horas"]
        row = item["row"]
        data_obj = datetime.strptime(str(row["data"]), "%Y-%m-%d").date()
        valor_hora = valor_hora_funcionario(row, data_obj)
        limite_semanal = limite_semanal_vigente(data_obj, regras)
        if horas > limite_semanal:
            excesso = horas - limite_semanal
            add_event(
                row,
                f"Semana acima de {limite_semanal:g}h",
                f"Semana com {round(horas, 2)}h registradas.",
                excesso * valor_hora * _to_float(regras["adicional_extra_50"], 1.5),
                excesso,
                "critical",
            )
        cenario_semanal = _to_float(regras["cenario_semanal_horas"], 40.0)
        if horas > cenario_semanal:
            excesso = horas - cenario_semanal
            add_event(
                row,
                f"Cenário {cenario_semanal:g}h semanal",
                "Simulação gerencial para eventual regra futura ou política interna.",
                excesso * valor_hora * _to_float(regras["adicional_extra_50"], 1.5),
                excesso,
                "info",
            )

    for funcionario_rows in jornadas.values():
        ordenadas = sorted(funcionario_rows, key=lambda item: str(item["data"]))
        consecutivos = 0
        anterior_saida: int | None = None
        anterior_data: date | None = None
        for row in ordenadas:
            data_obj = datetime.strptime(str(row["data"]), "%Y-%m-%d").date()
            valor_hora = valor_hora_funcionario(row, data_obj)
            total_horas = _to_float(row["total_horas"])
            primeira_entrada = next(
                (
                    minutos
                    for field in ("entrada1", "entrada2", "entrada3")
                    if (minutos := time_to_minutes(row[field])) is not None
                ),
                None,
            )
            ultima_saida = next(
                (
                    minutos
                    for field in ("saida3", "saida2", "saida1")
                    if (minutos := time_to_minutes(row[field])) is not None
                ),
                None,
            )

            if anterior_saida is not None and primeira_entrada is not None and anterior_data:
                diff_dias = (data_obj - anterior_data).days
                descanso_min = diff_dias * 24 * 60 + primeira_entrada - anterior_saida
                interjornada_min = (
                    _to_float(regras["interjornada_min_horas"], 11.0) * 60
                )
                if 0 < descanso_min < interjornada_min:
                    horas = (interjornada_min - descanso_min) / 60.0
                    add_event(
                        row,
                        "Interjornada menor que "
                        f"{_to_float(regras['interjornada_min_horas'], 11.0):g}h",
                        f"Descanso entre jornadas estimado em {round(descanso_min / 60, 2)}h.",
                        horas
                        * valor_hora
                        * _to_float(regras["adicional_extra_50"], 1.5),
                        horas,
                        "critical",
                    )

            if total_horas > 0:
                consecutivos += 1
                if consecutivos > _to_int(
                    regras["dsr_max_dias_consecutivos"], 5
                ):
                    add_event(
                        row,
                        "Sequência sem DSR",
                        "Mais de "
                        f"{_to_int(regras['dsr_max_dias_consecutivos'], 5)} dias "
                        "consecutivos com trabalho registrado.",
                        _to_float(row["carga_horaria"], 8.0)
                        * valor_hora
                        * _to_float(regras["adicional_domingo_feriado"], 2.0),
                        _to_float(row["carga_horaria"], 8.0),
                        "critical",
                    )
            else:
                consecutivos = 0

            anterior_saida = ultima_saida if ultima_saida is not None else anterior_saida
            anterior_data = data_obj

    total_estimado = round(sum(item["valor_estimado"] for item in por_funcionario.values()), 2)
    detalhes.sort(key=lambda item: item["valor_estimado"], reverse=True)
    funcionarios = sorted(por_funcionario.values(), key=lambda item: item["valor_estimado"], reverse=True)
    setores = sorted(por_setor.values(), key=lambda item: item["valor_estimado"], reverse=True)
    categorias = sorted(por_categoria.values(), key=lambda item: item["valor_estimado"], reverse=True)
    pjs = sorted(pjs_monitorados.values(), key=lambda item: item["horas_registradas"], reverse=True)

    for collection in (funcionarios, setores, categorias):
        for item in collection:
            item["valor_estimado"] = round(item["valor_estimado"], 2)
            if "horas_risco" in item:
                item["horas_risco"] = round(item["horas_risco"], 2)
    for item in pjs:
        item["horas_registradas"] = round(item["horas_registradas"], 2)

    return {
        "mes": mes,
        "ano": ano,
        "valor_total_estimado": total_estimado,
        "ocorrencias": len(detalhes),
        "funcionarios_afetados": len(funcionarios),
        "pjs_monitorados_total": len(pjs),
        "pjs_monitorados": pjs[:15],
        "por_funcionario": funcionarios[:15],
        "por_setor": setores,
        "por_categoria": categorias,
        "detalhes": detalhes[:50],
        "premissas": [
            "Funcionários por hora ou com CNPJ terceirizado cadastrado são tratados como PJ/contratuais e excluídos do passivo CLT estimado.",
            "Estimativas usam valor-hora cadastrado ou salário mensal dividido pela carga mensal.",
            "Domingos e feriados são estimados em dobro quando não há compensação registrada.",
            "Intervalos, interjornada e excesso semanal são indicadores de risco para gestão preventiva.",
        ],
    }
