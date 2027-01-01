"""Dados que alimentam as páginas e a API do portal do funcionário."""

from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Callable
from datetime import date, datetime
from typing import cast

from flask import url_for

from modelos.usuarios_model import PORTAL_OCULTAR_VALOR_MES_PERMISSION, PORTAL_PONTO_PERMISSION
from rotas.funcionarios.comum import (
    MESES_NOME,
    DecoratedDay,
    Record,
    _decorated_days,
    _fmt_brl_app,
    _fmt_minutes_app,
    _record,
    _session_str,
    _session_value,
    _to_float,
    _to_int,
    aplica_horario_fixo,
    build_ponto_days,
    eh_mensalista,
    get_assinatura,
    get_funcionario,
    get_resumo_mes,
    get_vales,
    has_current_permission,
    has_permission,
    logger,
)
from rotas.funcionarios.dias import (
    _build_alerta_ponto_pendente,
    _build_resumo_salario_comparativo,
    _calendar_grid,
    _decorate_app_day,
    _funcionario_app_mes_month_link,
    _funcionario_app_month_link,
    _funcionario_app_perfil_month_link,
    _iter_months_reverse,
    _month_link,
    _ponto_totais_app,
)


def _build_funcionario_app_context(
    fid: int, mes: int | None = None, ano: int | None = None
) -> Record | None:
    hoje = date.today()
    mes = mes or hoje.month
    ano = ano or hoje.year
    func = get_funcionario(fid)
    if not func:
        return None
    days = build_ponto_days(fid, mes, ano)
    tipo_pagamento = str(func.get("tipo_pagamento") or "hora")
    horario_fixo_aplicavel = aplica_horario_fixo(func)
    dias_app = [
        _decorate_app_day(
            day,
            hoje,
            tipo_pagamento=tipo_pagamento,
            horario_fixo_aplicavel=horario_fixo_aplicavel,
        )
        for day in days
    ]
    totais = _ponto_totais_app(days)
    resumo_funcionario: Record = next(
        (
            item
            for item in get_resumo_mes(mes, ano)
            if _to_int(item.get("id")) == fid
        ),
        cast(Record, {}),
    )
    valor_final_mes = _to_float(resumo_funcionario.get("valor_final"))
    valor_bruto_mes = _to_float(resumo_funcionario.get("valor_bruto"))
    total_ajustes_mes = _to_float(resumo_funcionario.get("total_ajustes"))
    mostrar_valor_mes_portal = not has_permission(PORTAL_OCULTAR_VALOR_MES_PERMISSION)
    salario_comparativo = _build_resumo_salario_comparativo(
        fid, mes, ano, valor_bruto_mes
    )
    vales_mes = get_vales(fid, mes, ano)
    total_vales = (
        sum(_to_float(v.get("valor")) for v in vales_mes)
        if vales_mes
        else 0.0
    )
    vales_historico: list[Record] = []
    historico_periodos = {
        (hist_ano, hist_mes)
        for hist_mes, hist_ano in _iter_months_reverse(mes, ano, 12)
    }
    # O calendario e de recebimento. O mes de desconto pode ser posterior ao
    # lancamento e, por isso, nao pode ser usado para decidir em qual dia o vale
    # aparece (ex.: recebido em julho para desconto em agosto).
    for raw_item in get_vales(fid):
        item = dict(raw_item)
        try:
            data_recebimento = datetime.strptime(
                str(item.get("data") or ""), "%Y-%m-%d"
            ).date()
        except ValueError:
            continue
        if (data_recebimento.year, data_recebimento.month) not in historico_periodos:
            continue
        try:
            mes_desconto = _to_int(
                item.get("mes_desconto"), data_recebimento.month
            )
            ano_desconto = _to_int(item.get("ano_desconto"), data_recebimento.year)
        except (TypeError, ValueError):
            mes_desconto = data_recebimento.month
            ano_desconto = data_recebimento.year
        if mes_desconto not in range(1, 13):
            mes_desconto = data_recebimento.month
        vales_historico.append(
            {
                **item,
                "mes_ref": data_recebimento.month,
                "ano_ref": data_recebimento.year,
                "mes_ref_nome": MESES_NOME[data_recebimento.month],
                "mes_desconto": mes_desconto,
                "ano_desconto": ano_desconto,
                "desconto_label": f"{MESES_NOME[mes_desconto]}/{ano_desconto}",
            }
        )
    vales_historico.sort(key=lambda item: str(item.get("data") or ""), reverse=True)
    # O detalhe de vales abre no mes do resumo (nao no historico inteiro).
    vales_mes_referencia = [
        item
        for item in vales_historico
        if int(item["mes_ref"]) == mes and int(item["ano_ref"]) == ano
    ]
    total_vales_mes_referencia = sum(
        _to_float(item.get("valor")) for item in vales_mes_referencia
    )
    hoje_item = next((item for item in dias_app if item["date_obj"] == hoje), None)
    # Pendencia no portal do funcionario:
    # - turno incompleto (so entrada ou so saida) em dia passado
    # - mensalista/CLT em dia util sem batida e sem justificativa
    # Nao entra: FALTA marcada, status != Trabalho, horista/PJ sem horas
    pendentes = [
        item
        for item in dias_app
        if item["date_obj"] < hoje
        and (item["is_pending"] or item["status_key"] == "sem-justificativa")
    ]
    dias_com_ponto = sum(1 for item in dias_app if item["marks"])

    # MVP portal: espelho do mes + status fechamento + avisos RH
    import modelos.avisos_rh_model as avisos_rh_model
    import modelos.contestacao_model as contestacao_model
    import modelos.financeiro_model as financeiro_model
    import nucleo.database as database
    from servicos.fechamento_guiado_service import periodo_esta_fechado

    listar_contestacoes = cast(
        Callable[..., list[Record]],
        contestacao_model.listar_contestacoes,
    )
    get_fechamento = cast(
        Callable[[int, int, int], Record | None],
        financeiro_model.get_fechamento,
    )
    listar_avisos = cast(
        Callable[..., list[Record]], avisos_rh_model.listar_avisos
    )
    get_conn_portal = cast(
        Callable[[], sqlite3.Connection], database.get_conn
    )

    assinatura = get_assinatura(fid, mes, ano)
    fechamento_individual = get_fechamento(fid, mes, ano) or {}
    aceite_liberado = bool(fechamento_individual.get("aceite_liberado_em"))
    espelho_disponivel = (
        not bool(_to_int(func.get("assinatura_digital_ativa")))
        or aceite_liberado
        or bool(assinatura.get("assinado"))
    )
    contestacoes = listar_contestacoes(funcionario_id=fid, mes=mes, ano=ano, limit=5)
    contestacao_aberta = next(
        (c for c in contestacoes if c.get("status") in ("aberta", "em_analise")),
        None,
    )
    # Aceite/ciencia so aparece se habilitado no cadastro do funcionario
    assinatura_obrigatoria = bool(_to_int(func.get("assinatura_digital_ativa")))
    mostrar_ciencia = assinatura_obrigatoria
    if not mostrar_ciencia:
        ciencia_status = "desabilitada"
        ciencia_label = "Ciência digital não habilitada"
        pode_assinar = False
    elif assinatura.get("assinado") and assinatura.get("valida"):
        ciencia_status = "assinado"
        ciencia_label = "Ciência registrada"
        pode_assinar = False
    elif not aceite_liberado:
        ciencia_status = "aguardando_liberacao"
        ciencia_label = "Aguardando liberação do RH"
        pode_assinar = False
    elif assinatura.get("assinado") and not assinatura.get("valida"):
        ciencia_status = "desatualizada"
        ciencia_label = "Espelho alterado — assinar novamente"
        pode_assinar = True
    else:
        ciencia_status = "pendente"
        ciencia_label = "Aguardando sua ciência"
        pode_assinar = True

    if contestacao_aberta:
        contestacao_label = f"Contestação {contestacao_aberta.get('status')}"
    elif contestacoes:
        ultima = contestacoes[0]
        contestacao_label = f"Última: {ultima.get('status')}"
    else:
        contestacao_label = "Nenhuma contestação"

    fechamento_status = "aberto"
    fechamento_label = "Mês aberto"
    with contextlib.suppress(Exception):
        with get_conn_portal() as _conn:
            row_f = _conn.execute(
                "SELECT status, fechado_em, fechado_por FROM fechamento_mensal_guiado WHERE mes=? AND ano=?",
                (mes, ano),
            ).fetchone()
        if row_f:
            fechamento_status = str(row_f["status"] or "aberto")
            labels_f = {
                "aberto": "Mês aberto",
                "em_conferencia": "Em conferência no RH",
                "fechado": "Mês fechado",
                "reaberto": "Reaberto para ajuste",
            }
            fechamento_label = labels_f.get(fechamento_status, fechamento_status)

    if mostrar_ciencia and ciencia_status == "aguardando_liberacao":
        status_mes_resumo = "Aguardando RH liberar"
        status_mes_tone = "secondary"
    elif mostrar_ciencia and ciencia_status in ("pendente", "desatualizada"):
        status_mes_resumo = "Aguardando sua ciência"
        status_mes_tone = "warning"
    elif fechamento_status == "fechado":
        status_mes_resumo = "Mês fechado"
        status_mes_tone = "success"
    elif fechamento_status == "em_conferencia":
        status_mes_resumo = "Em conferência"
        status_mes_tone = "info"
    elif fechamento_status == "reaberto":
        status_mes_resumo = "Reaberto para ajuste"
        status_mes_tone = "warning"
    else:
        status_mes_resumo = "Mês aberto"
        status_mes_tone = "secondary"

    espelho_card: Record = {
        "mes": mes,
        "ano": ano,
        "mes_label": f"{MESES_NOME[mes]}/{ano}",
        # Espelho no portal (mesma WebView do APK) — camera liberada no Permissions-Policy
        "url_espelho": f"/app/funcionario/espelho?fid={int(fid)}&mes={int(mes)}&ano={int(ano)}",
        "url_espelho_aceitar": (
            f"/app/funcionario/espelho?fid={int(fid)}&mes={int(mes)}&ano={int(ano)}&aceitar=1"
        ),
        # Relatorio oficial (PDF/impressao) — ainda disponivel se precisar
        "url_espelho_relatorio": f"/relatorio/imprimir/{int(fid)}/{int(mes)}/{int(ano)}",
        "ciencia_status": ciencia_status,
        "ciencia_label": ciencia_label,
        "mostrar_ciencia": mostrar_ciencia,
        "assinatura_obrigatoria": assinatura_obrigatoria,
        "aceite_liberado": aceite_liberado,
        "aceite_liberado_em": fechamento_individual.get("aceite_liberado_em") or "",
        "aceite_liberado_por": fechamento_individual.get("aceite_liberado_por") or "",
        "espelho_disponivel": espelho_disponivel,
        "pode_assinar": pode_assinar,
        "assinado_em": str(assinatura.get("assinado_em") or "")[:19],
        "contestacao_aberta": bool(contestacao_aberta),
        "contestacao_label": contestacao_label,
        "contestacoes": contestacoes[:3],
        "pode_contestar": not bool(contestacao_aberta),
    }
    status_fechamento_card: Record = {
        "status": fechamento_status,
        "label": fechamento_label,
        "resumo": status_mes_resumo,
        "tone": status_mes_tone,
        "mes_bloqueado": periodo_esta_fechado(mes, ano),
        "ciencia_status": ciencia_status,
        "ciencia_label": ciencia_label,
        "mostrar_ciencia": mostrar_ciencia,
    }
    avisos_portal = listar_avisos(
        apenas_ativos=True,
        limit=8,
        funcionario_id=fid,
        para_portal=True,
    )

    # Feriados do mes de referencia.
    feriados_mes: list[Record] = []
    try:
        import modelos.feriados_model as feriados_model

        get_feriados = cast(
            Callable[[int], list[Record]], feriados_model.get_feriados
        )

        for raw_row in get_feriados(ano):
            row = dict(raw_row)
            raw = str(row.get("data") or "")[:10]
            if len(raw) < 7:
                continue
            try:
                d_f = date.fromisoformat(raw)
            except ValueError:
                continue
            if d_f.month != int(mes):
                continue
            feriados_mes.append(
                {
                    "data": raw,
                    "data_fmt": d_f.strftime("%d/%m"),
                    "dia_semana": ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"][
                        d_f.weekday()
                    ],
                    "descricao": str(row.get("descricao") or "Feriado"),
                }
            )
    except Exception:
        feriados_mes = []

    # Marca feriados no calendario mini (status visual)
    feriado_datas = {str(feriado.get("data") or "") for feriado in feriados_mes}
    for item in dias_app:
        if (
            item.get("data") in feriado_datas
            and item.get("status_key")
            in (
                "sem-batida",
                "completo",
                "sem-justificativa",
            )
            and (not item.get("marks") or item.get("status_key") == "sem-batida")
        ):
            item["status_key"] = "feriado"
            item["status_dia"] = item.get("status_dia") or "Feriado"

    # O calendário pode justificar dias antes classificados como sem batida.
    # Marcações realmente incompletas continuam pendentes, inclusive em feriado.
    pendentes = [item for item in pendentes if item["is_pending"] or item["status_key"] != "feriado"]
    alerta_ponto = _build_alerta_ponto_pendente(pendentes)

    ciencia_vales = None
    try:
        import modelos.ciencia_vales_model as ciencia_vales_model

        get_ciencia_vales = cast(
            Callable[[int, int, int], Record],
            ciencia_vales_model.get_ciencia_vales,
        )

        ciencia_vales = get_ciencia_vales(fid, mes, ano)
    except Exception:
        ciencia_vales = None

    # Historico de contestacoes: ano atual + recentes; pagina dedicada lista tudo.
    contestacoes_historico = listar_contestacoes(
        funcionario_id=fid,
        ano=ano,
        limit=50,
    )
    contestacoes_todas_recentes = listar_contestacoes(
        funcionario_id=fid,
        limit=100,
    )

    # Atalhos do portal.
    atalhos_portal = [
        {
            "label": "Meu ponto",
            "url": url_for(
                "meu_ponto_mobile", fid=int(fid), mes=int(mes), ano=int(ano)
            ),
            "icon": "bi-calendar2-check",
        },
        {
            "label": "Bater ponto",
            "url": url_for("tablet_ponto"),
            "icon": "bi-fingerprint",
        },
        {
            "label": "Preferências",
            "url": url_for("funcionario_app_preferencias", fid=int(fid)),
            "icon": "bi-sliders",
        },
        {
            "label": "Contestações",
            "url": url_for("funcionario_app_contestacoes", fid=int(fid)),
            "icon": "bi-exclamation-diamond",
        },
        {
            "label": "Perfil",
            "url": url_for("funcionario_app_perfil", fid=int(fid)),
            "icon": "bi-person-badge",
        },
    ]

    # Banco de horas completo (CLT) so se ativo no cadastro.
    banco_horas_card = None
    if _to_int(func.get("banco_horas_ativo")) == 1:
        import servicos.banco_horas_service as banco_horas_service

        try:
            portal_banco_horas_card = cast(
                Callable[[int, int, int], Record],
                banco_horas_service.portal_banco_horas_card,
            )
            banco_horas_card = portal_banco_horas_card(fid, mes, ano)
            if banco_horas_card:
                banco_horas_card["mes_label"] = f"{MESES_NOME[mes]}/{ano}"
        except Exception:
            banco_horas_card = None

    detalhes_cards: dict[str, Record] = {
        "horas": {
            "titulo": "Horas trabalhadas",
            "resumo": totais["total"],
            "vazio": "Nenhuma hora registrada neste mês.",
            "itens": [
                {
                    "titulo": f"{item['dia_str']}/{mes:02d} · {item['dia_sem']}",
                    "valor": item["total"],
                    "detalhe": item["marks_text"] or item["status_dia"],
                }
                for item in dias_app
                if item["total_min"] > 0
            ],
        },
        "extras": {
            "titulo": "Horas extras",
            "resumo": totais["extras"],
            "vazio": "Nenhuma hora extra registrada neste mês.",
            "itens": [
                {
                    "titulo": f"{item['dia_str']}/{mes:02d} · {item['dia_sem']}",
                    "valor": _fmt_minutes_app(
                        item["extras_50_min"] + item["extras_100_min"]
                    ),
                    "detalhe": (f"50% {item['extras_50']} · 100% {item['extras_100']}"),
                }
                for item in dias_app
                if item["extras_50_min"] + item["extras_100_min"] > 0
            ],
        },
        "pendencias": {
            "titulo": "Pendências do ponto",
            "resumo": str(len(pendentes)),
            "vazio": "Nenhuma pendência neste mês.",
            "itens": [
                {
                    "titulo": f"{item['dia_str']}/{mes:02d} · {item['dia_sem']}",
                    "valor": "Revisar",
                    "detalhe": item["marks_text"] or "Sem batidas ou justificativa",
                }
                for item in pendentes
            ],
        },
        "vales": {
            "titulo": "Vales recebidos",
            "summary_label": f"{MESES_NOME[mes]}/{ano}",
            "resumo": (
                f"{len(vales_mes_referencia)} vale(s) · "
                f"{_fmt_brl_app(total_vales_mes_referencia)}"
            ),
            "vazio": f"Nenhum vale recebido em {MESES_NOME[mes]}/{ano}.",
            "mes_referencia": mes,
            "ano_referencia": ano,
            "mes_referencia_label": f"{MESES_NOME[mes]}/{ano}",
            "itens": [
                {
                    "titulo": (
                        f"{datetime.strptime(str(item['data']), '%Y-%m-%d').strftime('%d/%m/%Y')}"
                        f" · {item['mes_ref_nome']}/{item['ano_ref']}"
                    ),
                    "data_iso": str(item["data"]),
                    "data_label": datetime.strptime(
                        str(item["data"]), "%Y-%m-%d"
                    ).strftime("%d/%m/%Y"),
                    "mes_ref": item["mes_ref"],
                    "ano_ref": item["ano_ref"],
                    "mes_ref_nome": item["mes_ref_nome"],
                    "mes_desconto": item["mes_desconto"],
                    "ano_desconto": item["ano_desconto"],
                    "desconto_label": item["desconto_label"],
                    "valor": _fmt_brl_app(item["valor"]),
                    "valor_num": _to_float(item.get("valor")),
                    "detalhe": str(item.get("descricao") or "Vale sem descrição"),
                }
                for item in vales_historico
            ],
        },
        "valor": {
            "titulo": "Valor do mês",
            "summary_label": "Líquido estimado",
            "resumo": _fmt_brl_app(valor_final_mes),
            "vazio": "Nenhum valor calculado para este mês.",
            "itens": [
                {
                    "titulo": "Valor bruto",
                    "valor": _fmt_brl_app(valor_bruto_mes),
                    "detalhe": "Horas trabalhadas e extras calculadas",
                },
                {
                    "titulo": "Vales/descontos",
                    "valor": _fmt_brl_app(total_vales),
                    "detalhe": "Total de vales lançados no mês",
                },
                {
                    "titulo": "Ajustes",
                    "valor": _fmt_brl_app(total_ajustes_mes),
                    "detalhe": "Acréscimos ou descontos manuais",
                },
                {
                    "titulo": "Valor final",
                    "valor": _fmt_brl_app(valor_final_mes),
                    "detalhe": "Valor estimado após vales e ajustes",
                },
                {
                    "titulo": f"Mês passado ({salario_comparativo['mes_anterior_nome']})",
                    "valor": salario_comparativo["valor_anterior_formatado"],
                    "detalhe": salario_comparativo["frase"],
                },
                {
                    "titulo": "Diferença vs. mês passado",
                    "valor": (
                        f"{salario_comparativo['delta_sinal']}"
                        f"{salario_comparativo['delta_formatado']}"
                        f" ({salario_comparativo['percentual_formatado']})"
                    ),
                    "detalhe": salario_comparativo["texto_simples"],
                },
            ],
        },
    }

    if not mostrar_valor_mes_portal:
        detalhes_cards.pop("valor", None)

    portal_onboarding: Record = {
        "pendente": False,
        "status": "indisponivel",
        "atualizado_em": "",
    }
    onboarding_username = _session_str("username").strip()
    onboarding_fid = _session_value("funcionario_id")
    if onboarding_username and str(onboarding_fid or "") == str(fid):
        try:
            import modelos.portal_onboarding_model as portal_onboarding_model

            obter_estado_onboarding = cast(
                Callable[[str, int], Record],
                portal_onboarding_model.obter_estado_onboarding,
            )
            portal_onboarding = obter_estado_onboarding(onboarding_username, fid)
        except Exception:
            logger.exception(
                "Falha ao consultar onboarding do portal para funcionario %s", fid
            )

    import servicos.portal_solicitacoes_service as portal_solicitacoes_service

    build_portal_hub = cast(
        Callable[[int], Record],
        portal_solicitacoes_service.build_portal_hub,
    )
    portal_hub = build_portal_hub(fid)

    return {
        "func": dict(func),
        "mensalista": eh_mensalista(func),
        "horario_fixo_aplicavel": horario_fixo_aplicavel,
        "mes": mes,
        "ano": ano,
        "mes_nome": MESES_NOME[mes],
        "dias": dias_app,
        "dias_reverso": list(reversed(dias_app)),
        "semanas": _calendar_grid(dias_app, mes, ano),
        "totais": totais,
        "valor_final_mes": valor_final_mes,
        "valor_final_mes_formatado": _fmt_brl_app(valor_final_mes),
        "salario_comparativo": salario_comparativo,
        "mostrar_valor_mes_portal": mostrar_valor_mes_portal,
        "total_vales": total_vales,
        "total_vales_formatado": _fmt_brl_app(total_vales),
        "hoje": hoje,
        "hoje_item": hoje_item,
        "pendentes": pendentes,
        "alerta_ponto": alerta_ponto,
        "dias_com_ponto": dias_com_ponto,
        "detalhes_cards": detalhes_cards,
        "espelho_card": espelho_card,
        "status_fechamento_card": status_fechamento_card,
        "avisos_portal": avisos_portal,
        "banco_horas_card": banco_horas_card,
        "feriados_mes": feriados_mes,
        "ciencia_vales": ciencia_vales,
        "contestacoes_historico": contestacoes_historico,
        "contestacoes_todas_recentes": contestacoes_todas_recentes,
        "atalhos_portal": atalhos_portal,
        "portal_onboarding": portal_onboarding,
        "portal_hub": portal_hub,
        "pode_bater_ponto": has_current_permission(PORTAL_PONTO_PERMISSION),
        "url_meu_ponto": url_for(
            "meu_ponto_mobile", fid=int(fid), mes=int(mes), ano=int(ano)
        ),
        "url_contestacoes": url_for("funcionario_app_contestacoes", fid=int(fid)),
        "prev_url": _month_link(fid, mes, ano, -1),
        "next_url": _month_link(fid, mes, ano, 1),
        "home_prev_url": _funcionario_app_month_link(fid, mes, ano, -1),
        "home_next_url": _funcionario_app_month_link(fid, mes, ano, 1),
        "perfil_prev_url": _funcionario_app_perfil_month_link(fid, mes, ano, -1),
        "perfil_next_url": _funcionario_app_perfil_month_link(fid, mes, ano, 1),
        "mes_prev_url": _funcionario_app_mes_month_link(fid, mes, ano, -1),
        "mes_next_url": _funcionario_app_mes_month_link(fid, mes, ano, 1),
    }


def _json_safe(value: object) -> object:
    """Converte datas e estruturas do contexto do portal em JSON-serializavel."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, dict):
        mapping = cast(dict[object, object], value)
        return {str(key): _json_safe(item) for key, item in mapping.items()}
    if isinstance(value, (list, tuple)):
        values = cast(list[object] | tuple[object, ...], value)
        return [_json_safe(item) for item in values]
    if isinstance(value, sqlite3.Row):
        return {str(key): _json_safe(value[key]) for key in dict(value)}
    return str(value)


def _serialize_portal_day(day: DecoratedDay | None) -> Record | None:
    if not day:
        return None
    data = _record(_json_safe(dict(day)))
    # Remover objetos pesados/redundantes se existirem
    data.pop("date_obj", None)
    return data


def _build_portal_api_payload(context: Record | None, *, view: str) -> Record | None:
    """Payload JSON compartilhado por /api/portal/home e /api/portal/mes."""
    if not context:
        return None
    func = _record(context.get("func"))
    # Nao vazar campos sensiveis demais no portal API (manter o essencial)
    func_pub: Record = {
        "id": func.get("id"),
        "nome": func.get("nome"),
        "cargo": func.get("cargo"),
        "departamento": func.get("departamento") or func.get("setor"),
        "status": func.get("status"),
        "tipo_pagamento": func.get("tipo_pagamento"),
        "relogio_id": func.get("relogio_id"),
        "assinatura_digital_ativa": _to_int(func.get("assinatura_digital_ativa")),
        "banco_horas_ativo": _to_int(func.get("banco_horas_ativo")),
        "carga_horaria": func.get("carga_horaria"),
        "carga_horaria_mensal": func.get("carga_horaria_mensal"),
        # valores de pagamento formatados no frontend a partir de cards; numeros se presentes
        "valor_hora": func.get("valor_hora"),
        "salario_mensal": func.get("salario_mensal"),
    }
    espelho_card = _record(context.get("espelho_card"))
    links: Record = {
        "home_prev": context.get("home_prev_url"),
        "home_next": context.get("home_next_url"),
        "mes_prev": context.get("mes_prev_url"),
        "mes_next": context.get("mes_next_url"),
        "ponto_prev": context.get("prev_url"),
        "ponto_next": context.get("next_url"),
        "perfil_prev": context.get("perfil_prev_url"),
        "perfil_next": context.get("perfil_next_url"),
        "espelho": espelho_card.get("url_espelho"),
        "espelho_aceitar": espelho_card.get("url_espelho_aceitar"),
        "espelho_relatorio": espelho_card.get("url_espelho_relatorio"),
        "bater_ponto": (
            url_for("funcionario_app_bater_ponto")
            if context.get("pode_bater_ponto")
            else None
        ),
    }
    payload: Record = {
        "ok": True,
        "view": view,
        "funcionario": _json_safe(func_pub),
        "periodo": {
            "mes": context.get("mes"),
            "ano": context.get("ano"),
            "mes_nome": context.get("mes_nome"),
        },
        "totais": _json_safe(context.get("totais") or {}),
        "total_vales": context.get("total_vales"),
        "total_vales_formatado": context.get("total_vales_formatado"),
        "hoje": _json_safe(context.get("hoje")),
        "hoje_item": _serialize_portal_day(
            cast(DecoratedDay | None, context.get("hoje_item"))
        ),
        "dias_com_ponto": context.get("dias_com_ponto"),
        "mensalista": bool(context.get("mensalista")),
        "horario_fixo_aplicavel": bool(context.get("horario_fixo_aplicavel")),
        "pontualidade_aplicavel": bool(context.get("horario_fixo_aplicavel")),
        "alerta_ponto": _json_safe(context.get("alerta_ponto") or {}),
        "permissoes": {
            "bater_ponto": bool(context.get("pode_bater_ponto")),
        },
        "detalhes_cards": _json_safe(context.get("detalhes_cards") or {}),
        "espelho_card": _json_safe(context.get("espelho_card") or {}),
        "status_fechamento_card": _json_safe(
            context.get("status_fechamento_card") or {}
        ),
        "avisos_portal": _json_safe(context.get("avisos_portal") or []),
        "banco_horas_card": _json_safe(context.get("banco_horas_card")),
        "pendentes": [
            _serialize_portal_day(day)
            for day in _decorated_days(context.get("pendentes"))
        ],
        "links": links,
    }
    if context.get("mostrar_valor_mes_portal"):
        payload.update(
            {
                "valor_final_mes": context.get("valor_final_mes"),
                "valor_final_mes_formatado": context.get("valor_final_mes_formatado"),
                "salario_comparativo": _json_safe(
                    context.get("salario_comparativo") or {}
                ),
            }
        )
    if view == "home":
        # Home: dias resumidos (calendario leve) + cards
        payload["dias"] = [
            {
                "data": d.get("data"),
                "dia": d.get("dia") or d.get("dia_str"),
                "dia_sem": d.get("dia_sem"),
                "total": d.get("total"),
                "total_min": d.get("total_min"),
                "status_key": d.get("status_key"),
                "status_dia": d.get("status_dia"),
                "marks_text": d.get("marks_text"),
                "is_pending": d.get("is_pending"),
                "is_weekend": d.get("is_weekend"),
                "horario_fixo_aplicavel": d.get("horario_fixo_aplicavel"),
            }
            for d in _decorated_days(context.get("dias"))
        ]
    elif view == "mes":
        # Mes: status/espelho/avisos + calendario mini + feriados + contestacoes
        dias_context = _decorated_days(context.get("dias"))
        pendentes_context = _decorated_days(context.get("pendentes"))
        payload["dias_resumo"] = {
            "total_dias": len(dias_context),
            "com_ponto": context.get("dias_com_ponto"),
            "pendencias": len(pendentes_context),
        }
        calendario_mini: list[Record] = []
        semanas = cast(list[list[Record]], context.get("semanas") or [])
        for week in semanas:
            for cell in week:
                cell_day = _record(cell.get("day"))
                cell_date = cell.get("date")
                date_text = cell_day.get("data")
                if not date_text:
                    date_text = (
                        cell_date.isoformat()
                        if isinstance(cell_date, date)
                        else str(cell_date or "")
                    )
                calendario_mini.append(
                    {
                        "data": date_text,
                        "dia": cell_date.day if isinstance(cell_date, date) else None,
                        "current_month": cell.get("current_month"),
                        "status_key": cell_day.get("status_key") or "sem-batida",
                        "total": cell_day.get("total"),
                        "is_today": cell_date == context.get("hoje"),
                    }
                )
        payload["calendario_mini"] = calendario_mini
        payload["feriados_mes"] = _json_safe(context.get("feriados_mes") or [])
        payload["contestacoes_historico"] = _json_safe(
            context.get("contestacoes_historico") or []
        )
        payload["atalhos"] = _json_safe(context.get("atalhos_portal") or [])
    return payload
