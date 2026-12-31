"""Adicional noturno dos paineis, calculado pela mesma regra do fechamento.

O valor sai das marcacoes, e nao da coluna ``adicional_noturno_min``: ela fica
zerada em dias antigos nao regravados e nao acompanha o fechamento do mes.
"""

from collections.abc import Mapping

from modelos.funcionarios_model import get_funcionario
from nucleo.database import get_db
from servicos.kpi_service import KPIService
from servicos.ponto_service import calcular_mensalista_dia, valor_adicional_noturno


def adicional_noturno_por_funcionario(
    mes: int, ano: int, filters: Mapping[str, int | str] | None = None
) -> dict[int, float]:
    """Valor em reais por funcionario; quem nao tem adicional fica de fora."""
    joins, where_sql, params = KPIService._build_fato_filter_sql(
        mes, ano, filters, apenas_horario_fixo=True, apenas_periodo_concluido=True
    )
    rows = get_db().execute(
        f"""
        SELECT rp.funcionario_id, rp.data, rp.entrada1, rp.saida1, rp.entrada2,
               rp.saida2, rp.entrada3, rp.saida3, rp.status_dia
        FROM fato_ponto_dia fp
        {joins}
        JOIN registros_ponto rp
          ON rp.funcionario_id = fp.funcionario_id AND rp.data = fp.data_registro
        WHERE {where_sql}
        ORDER BY rp.funcionario_id
        """,
        params,
    ).fetchall()

    funcionarios: dict[int, dict[str, object]] = {}
    minutos: dict[int, int] = {}
    for fid, data, *marcacoes, status_dia in rows:
        if fid not in funcionarios:
            funcionarios[fid] = dict(get_funcionario(fid, system_access=True))
        dia = calcular_mensalista_dia(
            funcionarios[fid], data, *marcacoes, status_dia or "Trabalho"
        )
        minutos[fid] = minutos.get(fid, 0) + dia["adicional_noturno_min"]

    valores: dict[int, float] = {}
    for fid, total in minutos.items():
        if total:
            func = funcionarios[fid]
            valor_hora = float(str(func["salario_mensal"] or 0)) / float(
                str(func["carga_horaria_mensal"] or 220.0)
            )
            valores[fid] = round(valor_adicional_noturno(total, valor_hora), 2)
    return valores
