"""Perfil somente leitura, usado no cadastro, no aplicativo e na API do portal."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import cast

from flask import url_for

from nucleo.jornada import aplica_horario_fixo
from rotas.funcionarios.comum import (
    AnalyticsServiceProtocol,
    Record,
    _fmt_brl_app,
    _record_list,
    _to_float,
    _to_int,
    get_assinatura,
    get_funcionario,
    get_resumo_mes,
    get_vales,
)
from rotas.funcionarios.dias import _build_resumo_salario_comparativo
from servicos.analytics_common import periodo_seguinte
from servicos.folha import configuracao as configuracao_folha


def criar_perfil_somente_leitura(
    analytics_service: AnalyticsServiceProtocol,
) -> Callable[[int], Record | None]:
    """Devolve a função que monta o perfil, ligada ao serviço de analytics das rotas."""

    def _build_profile_readonly_context(fid: int) -> Record | None:
        func = get_funcionario(fid)
        if not func:
            return None

        hoje = date.today()
        ano_atual = hoje.year
        mes_atual = hoje.month
        meses_nome_curto = [
            "",
            "Jan",
            "Fev",
            "Mar",
            "Abr",
            "Mai",
            "Jun",
            "Jul",
            "Ago",
            "Set",
            "Out",
            "Nov",
            "Dez",
        ]

        historico: list[Record] = []
        for item_mes in range(1, mes_atual + 1):
            resumo = get_resumo_mes(item_mes, ano_atual)
            for item in resumo:
                if _to_int(item.get("id")) == fid:
                    valor_bruto = _to_float(item.get("valor_bruto"))
                    historico.append(
                        {
                            "mes": item_mes,
                            "ano": ano_atual,
                            "mes_nome": meses_nome_curto[item_mes],
                            "horas": item.get("total_horas") or 0,
                            "extras_50": item.get("horas_extras_50") or 0,
                            "extras_100": item.get("horas_extras_100") or 0,
                            "faltas": item.get("horas_falta") or 0,
                            "valor_bruto": valor_bruto,
                            "valor_bruto_formatado": _fmt_brl_app(valor_bruto),
                        }
                    )
                    break

        vales_por_mes: list[Record] = []
        for item_mes in range(1, mes_atual + 1):
            vales_mes = get_vales(fid, item_mes, ano_atual)
            total_vales_mes = (
                sum(_to_float(v.get("valor")) for v in vales_mes)
                if vales_mes
                else 0.0
            )
            vales_por_mes.append(
                {
                    "mes": item_mes,
                    "mes_nome": meses_nome_curto[item_mes],
                    "ano": ano_atual,
                    "total": total_vales_mes,
                    "total_formatado": _fmt_brl_app(total_vales_mes),
                }
            )

        relatorios_aceitos: list[Record] = []
        for item_mes in range(1, mes_atual + 1):
            assinatura = get_assinatura(fid, item_mes, ano_atual)
            if not assinatura.get("assinado"):
                continue
            relatorios_aceitos.append(
                {
                    "mes": item_mes,
                    "ano": ano_atual,
                    "mes_nome": meses_nome_curto[item_mes],
                    "assinado_em": assinatura.get("assinado_em") or "",
                    "assinado_por": assinatura.get("assinado_por") or "",
                    "valida": bool(assinatura.get("valida")),
                    "status_label": (
                        "Aceite valido"
                        if assinatura.get("valida")
                        else "Aceite desatualizado"
                    ),
                    "url_relatorio": url_for(
                        "relatorio_imprimir", fid=fid, mes=item_mes, ano=ano_atual
                    ),
                    "url_aceites": url_for(
                        "aceites_eletronicos_page",
                        funcionario_id=fid,
                        mes=item_mes,
                        ano=ano_atual,
                    ),
                }
            )
        relatorios_aceitos.sort(
            key=lambda item: (_to_int(item["ano"]), _to_int(item["mes"])),
            reverse=True,
        )

        def projetar(mes: int, ano: int) -> Record | None:
            projecao = analytics_service.obter_projecao_pagamento(mes, ano, {"funcionario_id": fid})
            return next(iter(_record_list(projecao.get("funcionarios"))), None)

        projecao_funcionario = projetar(mes_atual, ano_atual)
        if projecao_funcionario:
            projecao_funcionario = {
                **projecao_funcionario,
                "proximo_mes": projetar(*periodo_seguinte(mes_atual, ano_atual)),
                # Com a folha ligada, o valor devido ao CLT e o do holerite, nao este.
                "sem_descontos": configuracao_folha.ativa() and aplica_horario_fixo(func),
            }

        # Comparativo do mês corrente (perfil) — mesmo helper da home
        resumo_atual: Record = next(
            (
                item
                for item in get_resumo_mes(mes_atual, ano_atual)
                if _to_int(item.get("id")) == fid
            ),
            cast(Record, {}),
        )
        salario_comparativo = _build_resumo_salario_comparativo(
            fid, mes_atual, ano_atual, _to_float(resumo_atual.get("valor_bruto"))
        )

        return {
            "func": dict(func),
            "historico": historico,
            "vales_por_mes": vales_por_mes,
            "relatorios_aceitos": relatorios_aceitos,
            "projecao_pagamento": projecao_funcionario,
            "salario_comparativo": salario_comparativo,
            "ano_atual": ano_atual,
        }

    return _build_profile_readonly_context
