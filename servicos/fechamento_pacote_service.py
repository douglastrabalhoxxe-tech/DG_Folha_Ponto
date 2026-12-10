import csv
import io
import json
import re
import zipfile
from datetime import datetime
from typing import Any, cast

from modelos.financeiro_model import get_ajustes, get_fechamento
from modelos.funcionarios_model import get_funcionarios
from modelos.vales_model import get_vales
from nucleo.database import get_conn
from nucleo.field_crypto import decrypt_json_text
from nucleo.utils import fmt_brl
from servicos import ponto_service
from servicos.analytics_service import AnalyticsService


def _fmt_minutes(total: Any) -> str:
    minutes = int(total or 0)
    return f"{minutes // 60:02d}:{minutes % 60:02d}" if minutes > 0 else "00:00"


def _ponto_totais(days: list[dict[str, Any]]) -> dict[str, str]:
    return {
        "t1": _fmt_minutes(sum(day["t1_min"] for day in days)),
        "t2": _fmt_minutes(sum(day["t2_min"] for day in days)),
        "t3": _fmt_minutes(sum(day["t3_min"] for day in days)),
        "t12": _fmt_minutes(sum(day["t1_min"] + day["t2_min"] for day in days)),
        "total": _fmt_minutes(sum(day["total_min"] for day in days)),
        "extras_50": _fmt_minutes(sum(day["extras_50_min"] for day in days)),
        "extras_100": _fmt_minutes(sum(day["extras_100_min"] for day in days)),
        "faltas": _fmt_minutes(sum(day["faltas_min"] for day in days)),
    }


def _safe_filename(value: Any, fallback: Any="arquivo"):
    text = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "").strip())
    text = text.strip("._-")
    return text[:90] or fallback


def _validar_periodo(mes: Any, ano: Any):
    mes = int(mes)
    ano = int(ano)
    if mes < 1 or mes > 12:
        raise ValueError("Mes invalido.")
    if ano < 2000 or ano > 2100:
        raise ValueError("Ano invalido.")
    return mes, ano


def _proximo_mes(mes: Any, ano: Any):
    return (1, ano + 1) if mes == 12 else (mes + 1, ano)


def _month_bounds(mes: Any, ano: Any):
    mes_fim, ano_fim = _proximo_mes(mes, ano)
    return f"{ano:04d}-{mes:02d}-01", f"{ano_fim:04d}-{mes_fim:02d}-01"


def _csv_bytes(rows: Any, headers: Any):
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=headers, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return output.getvalue().encode("utf-8-sig")


def _calcular_financeiro_funcionario(
    func: dict[str, Any], mes: Any, ano: Any, force_all: Any = False
) -> dict[str, Any]:
    fid = int(func["id"])
    days = ponto_service.build_ponto_days(fid, mes, ano, force_all=force_all)
    vales = [item for item in get_vales(fid, mes, ano, force_all=force_all) if item]
    ajustes = [item for item in get_ajustes(fid, mes, ano) if item]
    fechamento = get_fechamento(fid, mes, ano)

    total_vales = sum(float(item.get("valor") or 0) for item in vales)
    total_ajustes = sum(
        float(item.get("valor") or 0)
        if item.get("tipo") == "credito"
        else -float(item.get("valor") or 0)
        for item in ajustes
    )
    total_min = sum(day["total_min"] for day in days)
    extras_50_min = sum(day["extras_50_min"] for day in days)
    extras_100_min = sum(day["extras_100_min"] for day in days)
    faltas_min = sum(day["faltas_min"] for day in days)

    if (func.get("tipo_pagamento") or "hora") == "mensal":
        valor_hora = float(func.get("salario_mensal") or 0) / float(
            func.get("carga_horaria_mensal") or 220.0
        )
        pagamento_ext_50 = (extras_50_min / 60.0) * valor_hora * 1.5
        pagamento_ext_100 = (extras_100_min / 60.0) * valor_hora * 2.0
        desconto_faltas = (faltas_min / 60.0) * valor_hora
        valor_bruto = (
            float(func.get("salario_mensal") or 0)
            + pagamento_ext_50
            + pagamento_ext_100
            - desconto_faltas
        )
    else:
        pagamento_ext_50 = 0.0
        pagamento_ext_100 = 0.0
        desconto_faltas = 0.0
        valor_bruto = (total_min / 60.0) * float(func.get("valor_hora") or 0)

    return {
        "funcionario": func,
        "days": days,
        "vales": vales,
        "ajustes": ajustes,
        "fechamento": fechamento,
        "total_vales": round(total_vales, 2),
        "total_ajustes": round(total_ajustes, 2),
        "total_min": total_min,
        "extras_50_min": extras_50_min,
        "extras_100_min": extras_100_min,
        "faltas_min": faltas_min,
        "pagamento_ext_50": round(pagamento_ext_50, 2),
        "pagamento_ext_100": round(pagamento_ext_100, 2),
        "desconto_faltas": round(desconto_faltas, 2),
        "valor_bruto": round(valor_bruto, 2),
        "valor_final": round(valor_bruto - total_vales + total_ajustes, 2),
    }


def _listar_logs_ajustes_manuais(
    mes: Any, ano: Any
) -> list[dict[str, Any]]:
    inicio, fim = _month_bounds(mes, ano)
    tabelas = (
        "registros_ponto",
        "vales",
        "ajustes_financeiros",
        "fechamentos_mensais",
        "assinaturas_espelho_ponto",
        "justificativas_ponto",
    )
    placeholders = ",".join("?" for _ in tabelas)
    with get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT id, usuario, acao, tabela, registro_id, detalhes, data_hora
            FROM auditoria_log
            WHERE data_hora >= ?
              AND data_hora < ?
              AND COALESCE(tabela, '') IN ({placeholders})
            ORDER BY data_hora DESC, id DESC
            LIMIT 1000
            """,
            (inicio, fim, *tabelas),
        ).fetchall()
    logs: list[dict[str, Any]] = []
    for row in rows:
        detalhes = decrypt_json_text(row["detalhes"]) if row["detalhes"] else ""
        logs.append(
            {
                "id": row["id"],
                "data_hora": row["data_hora"],
                "usuario": row["usuario"],
                "acao": row["acao"],
                "tabela": row["tabela"] or "",
                "registro_id": row["registro_id"] or "",
                "detalhes": detalhes or "",
            }
        )
    return logs


def _xlsx_fechamento_rows(
    financeiros: list[dict[str, Any]],
    analytics_dados: dict[str, Any],
    logs: list[dict[str, Any]],
) -> list[list[object]]:
    rows: list[list[object]] = [["Secao", "Nome", "Valor", "Detalhe"]]
    resumo = analytics_dados["resumo"]
    for chave, valor in resumo.items():
        rows.append(["Resumo auditoria", chave, valor, analytics_dados["periodo"]["label"]])

    for item in financeiros:
        func = cast(dict[str, Any], item["funcionario"])
        fechamento = cast(dict[str, Any], item.get("fechamento") or {})
        rows.append(
            [
                "Resumo financeiro",
                func.get("nome") or f"Funcionario {func.get('id')}",
                fmt_brl(item["valor_final"]),
                (
                    f"Bruto {fmt_brl(item['valor_bruto'])}; "
                    f"vales {fmt_brl(item['total_vales'])}; "
                    f"ajustes {fmt_brl(item['total_ajustes'])}; "
                    f"fechamento {fechamento.get('status', 'aberto')}"
                ),
            ]
        )
        rows.append(
            [
                "Horas extras e faltas",
                func.get("nome") or f"Funcionario {func.get('id')}",
                f"HE50 {_fmt_minutes(item['extras_50_min'])} / HE100 {_fmt_minutes(item['extras_100_min'])}",
                f"Faltas {_fmt_minutes(item['faltas_min'])}; total {_fmt_minutes(item['total_min'])}",
            ]
        )
        for vale in item["vales"]:
            rows.append(
                [
                    "Vales",
                    func.get("nome") or f"Funcionario {func.get('id')}",
                    fmt_brl(float(vale.get("valor") or 0)),
                    f"{vale.get('data') or ''} | {vale.get('descricao') or ''}",
                ]
            )
        for ajuste in item["ajustes"]:
            rows.append(
                [
                    "Ajustes financeiros",
                    func.get("nome") or f"Funcionario {func.get('id')}",
                    fmt_brl(float(ajuste.get("valor") or 0)),
                    f"{ajuste.get('tipo') or ''} | {ajuste.get('descricao') or ''}",
                ]
            )

    for item in analytics_dados["justificativas"]:
        rows.append(
            [
                "Justificativas",
                item.get("funcionario_nome") or item.get("funcionario") or "",
                item.get("status") or "",
                f"{item.get('data') or ''} | {item.get('tipo') or ''} | {item.get('descricao') or ''}",
            ]
        )
    for item in analytics_dados["documentos_pendentes"]:
        rows.append(
            [
                "Documentos pendentes",
                item.get("funcionario") or "",
                item.get("status") or "",
                f"{item.get('tipo') or ''} | {item.get('detalhe') or ''}",
            ]
        )
    for item in analytics_dados["checklist"]:
        secao = "Pendencias resolvidas" if item.get("status") == "ok" else "Pendencias abertas"
        rows.append([secao, item.get("item") or "", item.get("status") or "", f"Total: {item.get('total')}"])
    for item in logs:
        rows.append(
            [
                "Logs de ajustes manuais",
                item["usuario"],
                item["acao"],
                f"{item['data_hora']} | {item['tabela']} #{item['registro_id']} | {item['detalhes']}",
            ]
        )
    return rows


def _build_manifest(
    mes: Any,
    ano: Any,
    files: list[str],
    financeiros: list[dict[str, Any]],
    analytics_dados: dict[str, Any],
    logs: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "tipo": "pacote_fechamento_mensal",
        "periodo": {"mes": mes, "ano": ano, "label": f"{mes:02d}/{ano}"},
        "gerado_em": datetime.now().isoformat(timespec="seconds"),
        "arquivos": files,
        "resumo": {
            "funcionarios": len(financeiros),
            "espelhos_pdf": len([item for item in files if item.endswith(".pdf")]),
            "valor_final_total": round(sum(item["valor_final"] for item in financeiros), 2),
            "horas_total": _fmt_minutes(sum(item["total_min"] for item in financeiros)),
            "horas_extras_50": _fmt_minutes(sum(item["extras_50_min"] for item in financeiros)),
            "horas_extras_100": _fmt_minutes(sum(item["extras_100_min"] for item in financeiros)),
            "faltas": _fmt_minutes(sum(item["faltas_min"] for item in financeiros)),
            "documentos_pendentes": analytics_dados["resumo"].get("documentos_pendentes", 0),
            "justificativas": analytics_dados["resumo"].get("justificativas", 0),
            "logs_ajustes_manuais": len(logs),
        },
        "observacao": (
            "Pacote de conferencia e arquivo interno. Nao altera fechamento, "
            "assinatura, ponto oficial ou status de pagamento."
        ),
    }


def _xlsx_contabil_rows(
    financeiros: list[dict[str, Any]], mes: Any, ano: Any
) -> list[list[object]]:
    """Layout fixo para conferencia contábil/folha (import manual)."""
    headers = [
        "competencia",
        "funcionario_id",
        "funcionario_nome",
        "cpf",
        "departamento",
        "cargo",
        "tipo_pagamento",
        "tipo_contrato",
        "horas_trabalhadas_hhmm",
        "horas_extras_50_hhmm",
        "horas_extras_100_hhmm",
        "faltas_hhmm",
        "valor_bruto",
        "valor_he_50",
        "valor_he_100",
        "desconto_faltas",
        "total_vales",
        "total_ajustes",
        "valor_liquido",
        "status_pagamento",
        "assinatura_espelho",
    ]
    headers_objects: list[object] = [header for header in headers]
    rows: list[list[object]] = [headers_objects]
    competencia = f"{int(ano):04d}-{int(mes):02d}"
    for item in financeiros:
        func = cast(dict[str, Any], item["funcionario"] or {})
        fech = cast(dict[str, Any], item.get("fechamento") or {})
        rows.append(
            [
                competencia,
                func.get("id"),
                func.get("nome") or "",
                func.get("cpf") or "",
                func.get("departamento") or "",
                func.get("cargo") or "",
                func.get("tipo_pagamento") or "",
                func.get("tipo_contrato") or func.get("vinculo") or "",
                _fmt_minutes(item.get("total_min") or 0),
                _fmt_minutes(item.get("extras_50_min") or 0),
                _fmt_minutes(item.get("extras_100_min") or 0),
                _fmt_minutes(item.get("faltas_min") or 0),
                round(float(item.get("valor_bruto") or 0), 2),
                round(float(item.get("pagamento_ext_50") or 0), 2),
                round(float(item.get("pagamento_ext_100") or 0), 2),
                round(float(item.get("desconto_faltas") or 0), 2),
                round(float(item.get("total_vales") or 0), 2),
                round(float(item.get("total_ajustes") or 0), 2),
                round(float(item.get("valor_final") or 0), 2),
                fech.get("status") or "aberto",
                "sim" if item.get("assinatura_valida") else "nao",
            ]
        )
    return rows


def gerar_export_contabil(
    mes: Any, ano: Any, force_all: Any = False
) -> dict[str, Any]:
    """Gera planilha contábil/folha do periodo (XLSX)."""
    from modelos.assinatura_model import get_assinatura

    mes, ano = _validar_periodo(mes, ano)
    funcionarios = cast(
        list[dict[str, Any]],
        get_funcionarios(apenas_ativos=False, force_all=force_all),
    )
    financeiros: list[dict[str, Any]] = []
    for func in funcionarios:
        item = _calcular_financeiro_funcionario(func, mes, ano, force_all=force_all)
        has_activity = (
            str(func.get("status") or "Ativo") == "Ativo"
            or item["total_min"] > 0
            or bool(item["vales"])
            or bool(item["ajustes"])
            or bool(item["fechamento"])
        )
        if not has_activity:
            continue
        try:
            assin = cast(dict[str, object], get_assinatura(int(func["id"]), mes, ano))
            item["assinatura_valida"] = bool(assin and assin.get("valida"))
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "fechamento_pacote", "etapa": "assinatura_financeiro"})
            item["assinatura_valida"] = False
        financeiros.append(item)

    content = AnalyticsService.xlsx_bytes(
        _xlsx_contabil_rows(financeiros, mes, ano),
        sheet_name="Contabil",
        title=f"Export contábil {mes:02d}-{ano}",
    )
    return {
        "filename": f"export_contabil_{mes:02d}_{ano}.xlsx",
        "content": content,
        "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "total_funcionarios": len(financeiros),
    }


def gerar_pacote_fechamento_mensal(
    mes: Any, ano: Any, force_all: Any = False
) -> dict[str, Any]:
    mes, ano = _validar_periodo(mes, ano)
    analytics = AnalyticsService()
    analytics_dados = analytics.obter_pacote_mensal_auditoria(mes, ano)
    funcionarios = cast(
        list[dict[str, Any]],
        get_funcionarios(apenas_ativos=False, force_all=force_all),
    )
    financeiros: list[dict[str, Any]] = []
    logs = _listar_logs_ajustes_manuais(mes, ano)
    files: list[str] = []
    output = io.BytesIO()

    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as package:
        for func in funcionarios:
            item = _calcular_financeiro_funcionario(func, mes, ano, force_all=force_all)
            has_activity = (
                str(func.get("status") or "Ativo") == "Ativo"
                or item["total_min"] > 0
                or bool(item["vales"])
                or bool(item["ajustes"])
                or bool(item["fechamento"])
            )
            if not has_activity:
                continue
            financeiros.append(item)
            pdf_name = (
                "espelhos_ponto/"
                f"{int(func['id']):04d}_{_safe_filename(func.get('nome'), 'funcionario')}_{mes:02d}_{ano}.pdf"
            )
            package.writestr(
                pdf_name,
                ponto_service.exportar_ponto_pdf(
                    func,
                    item["days"],
                    _ponto_totais(item["days"]),
                    mes,
                    ano,
                ),
            )
            files.append(pdf_name)

        fechamento_xlsx = AnalyticsService.xlsx_bytes(
            _xlsx_fechamento_rows(financeiros, analytics_dados, logs),
            sheet_name="Fechamento",
            title=f"Fechamento {mes:02d}-{ano}",
        )
        fechamento_xlsx_name = f"planilhas/fechamento_mensal_{mes:02d}_{ano}.xlsx"
        package.writestr(fechamento_xlsx_name, fechamento_xlsx)
        files.append(fechamento_xlsx_name)

        # Inclui layout contábil fixo no pacote mensal
        for item in financeiros:
            try:
                from modelos.assinatura_model import get_assinatura

                assin = cast(
                    dict[str, object],
                    get_assinatura(int(item["funcionario"]["id"]), mes, ano),
                )
                item["assinatura_valida"] = bool(assin and assin.get("valida"))
            except Exception as exc:
                # L3: log detalhado do erro (mensagem ao usuario preservada).
                from nucleo.error_logger import log_exception
                log_exception(exc, {"origem": "fechamento_pacote", "etapa": "assinatura_contabil"})
                item["assinatura_valida"] = False
        contabil_xlsx = AnalyticsService.xlsx_bytes(
            _xlsx_contabil_rows(financeiros, mes, ano),
            sheet_name="Contabil",
            title=f"Export contábil {mes:02d}-{ano}",
        )
        contabil_name = f"planilhas/export_contabil_{mes:02d}_{ano}.xlsx"
        package.writestr(contabil_name, contabil_xlsx)
        files.append(contabil_name)

        auditoria_xlsx_name = f"planilhas/pacote_auditoria_{mes:02d}_{ano}.xlsx"
        package.writestr(
            auditoria_xlsx_name,
            analytics.exportar_pacote_mensal_auditoria_xlsx(mes, ano),
        )
        files.append(auditoria_xlsx_name)

        vales_rows: list[dict[str, object]] = [
            {
                "funcionario_id": item["funcionario"]["id"],
                "funcionario": item["funcionario"].get("nome") or "",
                "data": vale.get("data") or "",
                "valor": vale.get("valor") or 0,
                "descricao": vale.get("descricao") or "",
            }
            for item in financeiros
            for vale in item["vales"]
        ]
        vales_name = f"dados/vales_{mes:02d}_{ano}.csv"
        package.writestr(
            vales_name,
            _csv_bytes(vales_rows, ["funcionario_id", "funcionario", "data", "valor", "descricao"]),
        )
        files.append(vales_name)

        logs_name = f"dados/logs_ajustes_manuais_{mes:02d}_{ano}.csv"
        package.writestr(
            logs_name,
            _csv_bytes(logs, ["id", "data_hora", "usuario", "acao", "tabela", "registro_id", "detalhes"]),
        )
        files.append(logs_name)

        manifest_name = "manifesto_fechamento.json"
        manifest = _build_manifest(
            mes,
            ano,
            files + [manifest_name],
            financeiros,
            analytics_dados,
            logs,
        )
        package.writestr(
            manifest_name,
            json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
        )
        files.append(manifest_name)

    output.seek(0)
    return {
        "filename": f"pacote_fechamento_{mes:02d}_{ano}.zip",
        "content": output.getvalue(),
    }
