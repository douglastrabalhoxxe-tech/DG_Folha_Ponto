"""Dashboard de indicadores do mes para gestor/RH."""
from __future__ import annotations

from datetime import date
from typing import Any, cast

from modelos.assinatura_model import listar_status_aceites_espelho
from modelos.contestacao_model import contagem_abertas
from modelos.funcionarios_model import get_funcionarios
from nucleo.utils import row_to_dict
from servicos import ponto_service
from servicos.banco_horas_service import calcular_banco_horas, get_politica_banco_horas
from servicos.ponto_import_service import build_ponto_pendencias


def _fmt_min(m: int) -> str:
    sinal = "-" if m < 0 else ""
    m = abs(int(m or 0))
    return f"{sinal}{m // 60:02d}:{m % 60:02d}"


def obter_clima_mes(mes: int | None = None, ano: int | None = None) -> dict[str, Any]:
    hoje = date.today()
    mes = int(mes or hoje.month)
    ano = int(ano or hoje.year)

    funcs = [
        item
        for row in (get_funcionarios(apenas_ativos=True, force_all=True) or [])
        if (item := row_to_dict(row)) is not None
    ]
    total_ativos = len(funcs)

    aceites = cast(
        dict[str, Any],
        listar_status_aceites_espelho(mes, ano, apenas_obrigatorios=True),
    )
    resumo_c = cast(dict[str, Any], aceites.get("resumo") or {})
    obrigatorios = int(resumo_c.get("obrigatorios") or 0)
    assinados = int(resumo_c.get("assinados") or 0)
    pendentes_ciencia = int(resumo_c.get("pendentes") or 0)
    desatualizados = int(resumo_c.get("desatualizados") or 0)
    pct_ciencia = round((assinados / obrigatorios) * 100, 1) if obrigatorios else None

    # Usa a mesma fonte da tela /ponto/pendencias para evitar divergencia.
    pendencias_ponto = build_ponto_pendencias(mes, ano)
    pendencias = cast(
        list[dict[str, Any]], pendencias_ponto.get("pendencias") or []
    )
    pend_ponto = len(
        {
            int(item["funcionario_id"])
            for item in pendencias
            if item.get("funcionario_id")
        }
    )
    extras_50 = 0
    extras_100 = 0
    for f in funcs:
        fid = int(f.get("id") or 0)
        try:
            days = ponto_service.build_ponto_days(fid, mes, ano, force_all=True)
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "clima_mes", "etapa": "build_ponto_days"})
            continue
        for d in days:
            extras_50 += int(d.get("extras_50_min") or 0)
            extras_100 += int(d.get("extras_100_min") or 0)
    contest_abertas = contagem_abertas(mes=mes, ano=ano)

    # BH a vencer em 30 dias (soma minutos)
    bh_a_vencer = 0
    bh_com_saldo = 0
    for f in funcs:
        if int(f.get("banco_horas_ativo") or 0) != 1:
            continue
        try:
            bh = calcular_banco_horas(int(f["id"]), mes, ano)
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "clima_mes", "etapa": "banco_horas"})
            continue
        if not bh.get("ativo"):
            continue
        av = int(bh.get("a_vencer_30_dias_min") or 0)
        if av > 0:
            bh_a_vencer += av
            bh_com_saldo += 1

    politica = get_politica_banco_horas()

    return {
        "ok": True,
        "periodo": {"mes": mes, "ano": ano},
        "funcionarios_ativos": total_ativos,
        "ciencia": {
            "obrigatorios": obrigatorios,
            "assinados": assinados,
            "pendentes": pendentes_ciencia,
            "desatualizados": desatualizados,
            "percentual_aceito": pct_ciencia,
            "sem_biometria": sum(
                1
                for i in cast(list[dict[str, Any]], aceites.get("itens") or [])
                if i.get("status") == "pendente" and not i.get("tem_biometria")
            ),
        },
        "ponto": {
            "funcionarios_com_pendencia": pend_ponto,
            "extras_50_min": extras_50,
            "extras_100_min": extras_100,
            "extras_50_fmt": _fmt_min(extras_50),
            "extras_100_fmt": _fmt_min(extras_100),
        },
        "contestacoes_abertas": contest_abertas,
        "banco_horas": {
            "politica": politica.get("tipo_acordo"),
            "validade_meses": politica.get("validade_meses"),
            "funcionarios_com_credito_a_vencer_30d": bh_com_saldo,
            "minutos_a_vencer_30d": bh_a_vencer,
            "a_vencer_30d_fmt": _fmt_min(bh_a_vencer),
        },
    }
