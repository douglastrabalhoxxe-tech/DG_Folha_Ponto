"""Composição leve do Cockpit Executivo a partir dos contratos existentes."""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Any, cast

from nucleo.database import get_db
from servicos.analytics_workflow_service import AnalyticsWorkflowService


def _canal_origem(valor: Any) -> str:
    origem = str(valor or "desconhecida").strip().lower()
    if any(token in origem for token in ("apk", "android", "portal_funcionario")):
        return "apk_portal"
    if any(token in origem for token in ("tablet", "kiosk", "quiosque", "terminal")):
        return "terminal_quiosque"
    if any(token in origem for token in ("import", "arquivo", "planilha")):
        return "importacao"
    if any(token in origem for token in ("manual", "ajuste", "admin")):
        return "ajuste_manual"
    if any(token in origem for token in ("web", "navegador", "browser")):
        return "navegador"
    return "desconhecida"


def obter_integridade_captura(
    mes: Any, ano: Any, filters: Any = None
) -> dict[str, Any]:
    filtros = cast(dict[str, Any], dict(filters or {}))
    clauses = ["substr(o.data, 1, 7)=?", "f.ativo=1"]
    params: list[object] = [f"{int(ano):04d}-{int(mes):02d}"]
    if filtros.get("funcionario_id"):
        clauses.append("o.funcionario_id=?")
        params.append(int(filtros["funcionario_id"]))
    if filtros.get("departamento"):
        clauses.append("f.departamento=?")
        params.append(filtros["departamento"])
    rows = get_db().execute(
        f"""
        SELECT o.origem, o.dispositivo_id, o.dispositivo_nome, o.detalhes_json
        FROM ponto_marcacao_origens o
        JOIN funcionarios f ON f.id=o.funcionario_id
        WHERE {' AND '.join(clauses)}
        """,
        params,
    ).fetchall()
    canais = Counter(_canal_origem(row["origem"]) for row in rows)
    dispositivos = {
        str(row["dispositivo_id"] or row["dispositivo_nome"] or "").strip()
        for row in rows
        if row["dispositivo_id"] or row["dispositivo_nome"]
    }
    total = len(rows)
    identificadas = total - canais.get("desconhecida", 0)
    return {
        "total_marcacoes": total,
        "origem_identificada": identificadas,
        "percentual_identificado": round(identificadas / total * 100, 2) if total else 0.0,
        "dispositivos": len(dispositivos),
        "canais": [
            {"canal": canal, "total": canais.get(canal, 0)}
            for canal in (
                "navegador",
                "apk_portal",
                "terminal_quiosque",
                "importacao",
                "ajuste_manual",
                "desconhecida",
            )
        ],
    }


def montar_cockpit(
    service: Any,
    mes: Any,
    ano: Any,
    filters: Any,
    kpis: Any,
    financeiro: Any,
    comparacao: Any,
    previsao: Any,
) -> dict[str, Any]:
    filtros = cast(dict[str, Any], filters or {})
    referencia = date(int(ano), int(mes), 1).isoformat()
    metas = cast(list[dict[str, Any]], AnalyticsWorkflowService.listar_metas(
        referencia,
        "departamento" if filtros.get("departamento") else "",
        filtros.get("departamento", ""),
    ))
    metas_por_indicador = {item["indicador"]: item for item in metas}
    alertas = cast(
        dict[str, Any],
        service.obter_central_alertas_inteligentes(mes, ano, filters),
    )
    acoes: list[dict[str, Any]] = []
    for alerta in cast(list[dict[str, Any]], alertas.get("alertas") or []):
        decisao = cast(dict[str, Any], alerta.get("decisao") or {})
        if decisao.get("status") == "tratado":
            continue
        acoes.append({
            **alerta,
            "responsavel": decisao.get("responsavel") or "Não atribuído",
            "prioridade": decisao.get("prioridade") or (
                "critica" if alerta.get("severidade") == "critical" else "alta"
            ),
            "vencimento": decisao.get("vencimento") or "Sem prazo",
            "sla_horas": decisao.get("sla_horas", 24),
            "impacto_financeiro": float(
                decisao.get("impacto_financeiro") or alerta.get("valor") or 0
            ),
            "evidencia": decisao.get("evidencia") or alerta.get("descricao") or "",
            "proximo_passo": decisao.get("proximo_passo") or "Revisar evidência e registrar decisão.",
        })
    acoes.sort(
        key=lambda item: (
            {"critica": 0, "alta": 1, "media": 2, "baixa": 3}.get(item["prioridade"], 4),
            -int(item.get("pontos") or 0),
        )
    )
    return {
        "metas": metas,
        "metas_por_indicador": metas_por_indicador,
        "acoes_hoje": acoes[:12],
        "resumo_acoes": {
            "abertas": len(acoes),
            "criticas": sum(1 for item in acoes if item["prioridade"] == "critica"),
            "sem_responsavel": sum(1 for item in acoes if item["responsavel"] == "Não atribuído"),
            "sem_prazo": sum(1 for item in acoes if item["vencimento"] == "Sem prazo"),
        },
        "captura": obter_integridade_captura(mes, ano, filters),
        "forecast_confianca": cast(dict[str, Any], previsao).get("confianca", {}),
        "comparacao": comparacao,
        "kpis": kpis,
        "financeiro": cast(dict[str, Any], financeiro).get("indicadores", {}),
    }
