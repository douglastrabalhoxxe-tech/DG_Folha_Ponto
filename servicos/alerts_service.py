"""
Alerts Service - Serviço de alertas automáticos para analytics
Gera avisos baseado em regras de negócio

Requer *app context* do Flask: usa ``current_app``/``has_request_context``.
"""

import json
from typing import Any

from flask import has_request_context

from modelos.analytics_model import AnalyticsModel
from nucleo.access_scope import can_access_employee, resolve_employee_scope
from nucleo.database import get_current_user, get_db
from nucleo.field_crypto import decrypt_text
from servicos.analytics_workflow_service import AnalyticsWorkflowService
from servicos.kpi_service import KPIService


class AlertsService:
    """Serviço de Alertas Automáticos para Analytics"""

    # Fallback somente para bancos ainda sem política configurada.
    LIMITES_PADRAO = {
        "assiduidade": {"atencao": 92.0, "critico": 88.0},
        "absenteismo": {"atencao": 5.0, "critico": 8.0},
        "horas_extras": {"atencao": 10.0, "critico": 20.0},
    }
    LIMITE_ATRASOS = 10
    TIPOS_GERENCIADOS = {
        "assiduidade_baixa",
        "absenteismo_alto",
        "atrasos_frequentes",
        "horas_extras_excessivas",
        "departamento_assiduidade_baixa",
        "departamento_absenteismo_alto",
    }

    @staticmethod
    def _politica(
        indicador: Any, mes: Any, ano: Any, departamento: Any = None
    ) -> dict[str, Any]:
        referencia = f"{int(ano):04d}-{int(mes):02d}-01"
        meta = AnalyticsWorkflowService.obter_meta(
            indicador,
            referencia,
            "departamento" if departamento else "",
            departamento or "",
        )
        padrao = AlertsService.LIMITES_PADRAO[indicador]
        return {
            "atencao": float(str(meta["limite_atencao"])) if meta else padrao["atencao"],
            "critico": float(str(meta["limite_critico"])) if meta else padrao["critico"],
            "meta_id": int(str(meta["id"])) if meta else None,
        }

    @staticmethod
    def _row_allowed(db: Any, row: Any, scope: Any=None):
        if not has_request_context():
            return True
        scope = scope or resolve_employee_scope(db)
        if scope.global_access:
            return True
        item = dict(row)
        funcionario_id = item.get("funcionario_id")
        if funcionario_id:
            return can_access_employee(db, int(funcionario_id))
        departamento = str(item.get("departamento") or "").strip()
        return bool(departamento and departamento in scope.sectors)

    @staticmethod
    def _filter_rows(db: Any, rows: Any):
        if not has_request_context():
            return [dict(row) for row in rows]
        scope = resolve_employee_scope(db)
        return [dict(row) for row in rows if AlertsService._row_allowed(db, row, scope)]

    @staticmethod
    def _filter_generated(
        alerts: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if not alerts or not has_request_context():
            return alerts
        db = get_db()
        ids = [int(item["alerta_id"]) for item in alerts]
        placeholders = ",".join("?" for _ in ids)
        rows = db.execute(
            f"SELECT id, funcionario_id, departamento FROM alertas_analytics "
            f"WHERE id IN ({placeholders})",
            ids,
        ).fetchall()
        allowed = {int(row["id"]) for row in AlertsService._filter_rows(db, rows)}
        return [item for item in alerts if int(item["alerta_id"]) in allowed]

    @staticmethod
    def _registrar_alerta(
        *,
        mes: Any,
        ano: Any,
        tipo_alerta: Any,
        titulo: Any,
        descricao: Any,
        severidade: Any,
        dados: dict[str, Any],
        funcionario_id: Any=None,
        departamento: Any=None,
    ):
        escopo = (
            f"func:{funcionario_id}" if funcionario_id else f"dept:{departamento or ''}"
        )
        chave = f"{ano}-{mes:02d}:{tipo_alerta}:{escopo}".lower()
        dados = {**(dados or {}), "mes": mes, "ano": ano}
        alerta_id = AnalyticsModel.criar_alerta(
            tipo_alerta=tipo_alerta,
            titulo=titulo,
            descricao=descricao,
            severidade=severidade,
            funcionario_id=funcionario_id,
            departamento=departamento,
            dados_json=json.dumps(dados),
            mes=mes,
            ano=ano,
            chave_alerta=chave,
        )
        return alerta_id, chave

    @staticmethod
    def verificar_alertas(mes: Any, ano: Any) -> list[dict[str, Any]]:
        """Verificar e gerar alertas para o período"""
        alertas_gerados: list[dict[str, Any]] = []

        # 1. Alertas de assiduidade baixa
        alertas_gerados.extend(AlertsService._verificar_assiduidade_baixa(mes, ano))

        # 2. Alertas de absenteísmo alto
        alertas_gerados.extend(AlertsService._verificar_absenteismo_alto(mes, ano))

        # 3. Alertas de atrasos frequentes
        alertas_gerados.extend(AlertsService._verificar_atrasos_frequentes(mes, ano))

        # 4. Alertas de horas extras excessivas
        alertas_gerados.extend(
            AlertsService._verificar_horas_extras_excessivas(mes, ano)
        )

        # 5. Alertas de departamentos críticos
        alertas_gerados.extend(
            AlertsService._verificar_departamentos_criticos(mes, ano)
        )

        AnalyticsModel.reconciliar_alertas_automaticos(
            mes,
            ano,
            AlertsService.TIPOS_GERENCIADOS,
            {item["chave"] for item in alertas_gerados},
        )
        return AlertsService._filter_generated(alertas_gerados)

    @staticmethod
    def _verificar_assiduidade_baixa(
        mes: Any, ano: Any
    ) -> list[dict[str, Any]]:
        """Verifica funcionários com assiduidade abaixo do limite"""
        db = get_db()
        cursor = db.cursor()

        alertas: list[dict[str, Any]] = []
        politica = AlertsService._politica("assiduidade", mes, ano)
        limite = politica["atencao"]

        # Obter todos os funcionários
        cursor.execute("""
            SELECT id, nome
            FROM funcionarios
            WHERE ativo=1
              AND tipo_pagamento='mensal'
            """)
        funcionarios = cursor.fetchall()

        for func_id, nome_encrypted in funcionarios:
            nome = decrypt_text(nome_encrypted)
            kpi = KPIService.calcular_assiduidade(func_id, mes, ano)
            taxa = float(str(kpi["taxa_assiduidade"] or 0))

            if int(str(kpi.get("dias_uteis") or 0)) > 0 and taxa < limite:
                alerta_id, chave = AlertsService._registrar_alerta(
                    mes=mes,
                    ano=ano,
                    tipo_alerta="assiduidade_baixa",
                    titulo=f"Assiduidade baixa: {nome}",
                    descricao=f"Funcionário {nome} tem assiduidade de {taxa}%, abaixo do limite de {limite}%",
                    severidade="critical" if taxa < politica["critico"] else "warning",
                    funcionario_id=func_id,
                    dados={
                        "taxa_atual": taxa,
                        "limite": limite,
                        "meta_id": politica["meta_id"],
                        "dias_presentes": kpi["dias_presentes"],
                        "dias_uteis": kpi["dias_uteis"],
                    },
                )
                alertas.append(
                    {
                        "alerta_id": alerta_id,
                        "tipo": "assiduidade_baixa",
                        "funcionario": nome,
                        "valor": taxa,
                        "chave": chave,
                    }
                )

        return alertas

    @staticmethod
    def _verificar_absenteismo_alto(
        mes: Any, ano: Any
    ) -> list[dict[str, Any]]:
        """Verifica funcionários com absenteísmo alto"""
        db = get_db()
        cursor = db.cursor()

        alertas: list[dict[str, Any]] = []
        politica = AlertsService._politica("absenteismo", mes, ano)
        limite = politica["atencao"]

        cursor.execute("""
            SELECT id, nome
            FROM funcionarios
            WHERE ativo=1
              AND tipo_pagamento='mensal'
            """)
        funcionarios = cursor.fetchall()

        for func_id, nome_encrypted in funcionarios:
            nome = decrypt_text(nome_encrypted)
            kpi = KPIService.calcular_absenteismo(func_id, mes, ano)
            taxa = float(str(kpi["taxa_absenteismo"] or 0))

            if taxa > limite:
                alerta_id, chave = AlertsService._registrar_alerta(
                    mes=mes,
                    ano=ano,
                    tipo_alerta="absenteismo_alto",
                    titulo=f"Absenteísmo alto: {nome}",
                    descricao=f"Funcionário {nome} tem absenteísmo de {taxa}%, acima do limite de {limite}%",
                    severidade="critical" if taxa > politica["critico"] else "warning",
                    funcionario_id=func_id,
                    dados={
                        "taxa_atual": taxa,
                        "limite": limite,
                        "meta_id": politica["meta_id"],
                        "faltas": kpi["faltas"],
                    },
                )
                alertas.append(
                    {
                        "alerta_id": alerta_id,
                        "tipo": "absenteismo_alto",
                        "funcionario": nome,
                        "valor": taxa,
                        "chave": chave,
                    }
                )

        return alertas

    @staticmethod
    def _verificar_atrasos_frequentes(
        mes: Any, ano: Any
    ) -> list[dict[str, Any]]:
        """Verifica funcionários com atrasos frequentes"""
        alertas: list[dict[str, Any]] = []

        # Top atrasos
        top_atrasos = KPIService.listar_top_atrasos(mes, ano, limite=50)

        for item in top_atrasos:
            if int(str(item["total_atrasos"] or 0)) > AlertsService.LIMITE_ATRASOS:
                alerta_id, chave = AlertsService._registrar_alerta(
                    mes=mes,
                    ano=ano,
                    tipo_alerta="atrasos_frequentes",
                    titulo=f"Atrasos frequentes: {item['nome']}",
                    descricao=f"Funcionário {item['nome']} tem {item['total_atrasos']} atrasos no mês, acima do limite de {AlertsService.LIMITE_ATRASOS}",
                    severidade="warning",
                    funcionario_id=item["funcionario_id"],
                    dados={
                        "total_atrasos": item["total_atrasos"],
                        "total_minutos": item["total_minutos"],
                        "limite": AlertsService.LIMITE_ATRASOS,
                    },
                )
                alertas.append(
                    {
                        "alerta_id": alerta_id,
                        "tipo": "atrasos_frequentes",
                        "funcionario": item["nome"],
                        "valor": item["total_atrasos"],
                        "chave": chave,
                    }
                )

        return alertas

    @staticmethod
    def _verificar_horas_extras_excessivas(
        mes: Any, ano: Any
    ) -> list[dict[str, Any]]:
        """Verifica funcionários com horas extras excessivas"""
        db = get_db()
        cursor = db.cursor()

        alertas: list[dict[str, Any]] = []
        politica = AlertsService._politica("horas_extras", mes, ano)
        limite = politica["atencao"]

        cursor.execute("""
            SELECT id, nome
            FROM funcionarios
            WHERE ativo=1
              AND tipo_pagamento='mensal'
            """)
        funcionarios = cursor.fetchall()

        for func_id, nome_encrypted in funcionarios:
            nome = decrypt_text(nome_encrypted)
            kpi = KPIService.calcular_horas_extras(func_id, mes, ano)
            he = float(str(kpi["total_horas_extras"] or 0))

            if he > limite:
                alerta_id, chave = AlertsService._registrar_alerta(
                    mes=mes,
                    ano=ano,
                    tipo_alerta="horas_extras_excessivas",
                    titulo=f"Horas extras excessivas: {nome}",
                    descricao=f"Funcionário {nome} tem {he}h de horas extras, acima do limite de {limite}h",
                    severidade="critical" if he > politica["critico"] else "warning",
                    funcionario_id=func_id,
                    dados={
                        "horas_extras": he,
                        "limite": limite,
                        "meta_id": politica["meta_id"],
                        "dias_com_he": kpi["dias_com_horas_extras"],
                    },
                )
                alertas.append(
                    {
                        "alerta_id": alerta_id,
                        "tipo": "horas_extras_excessivas",
                        "funcionario": nome,
                        "valor": he,
                        "chave": chave,
                    }
                )

        return alertas

    @staticmethod
    def _verificar_departamentos_criticos(
        mes: Any, ano: Any
    ) -> list[dict[str, Any]]:
        """Verifica departamentos com métricas críticas"""
        db = get_db()
        cursor = db.cursor()

        alertas: list[dict[str, Any]] = []

        cursor.execute("SELECT DISTINCT departamento FROM funcionarios WHERE ativo = 1")
        departamentos = [r[0] for r in cursor.fetchall()]

        for depto in departamentos:
            kpi = KPIService.calcular_kpis_departamento(depto, mes, ano)

            if not kpi:
                continue
            if not kpi.get("jornada_aplicavel", False):
                continue

            politica_assiduidade = AlertsService._politica(
                "assiduidade", mes, ano, departamento=depto
            )
            politica_absenteismo = AlertsService._politica(
                "absenteismo", mes, ano, departamento=depto
            )

            # Assiduidade baixa no departamento
            taxa_assiduidade = float(str(kpi.get("taxa_assiduidade", 100) or 0))
            if taxa_assiduidade < politica_assiduidade["atencao"]:
                alerta_id, chave = AlertsService._registrar_alerta(
                    mes=mes,
                    ano=ano,
                    tipo_alerta="departamento_assiduidade_baixa",
                    titulo=f"Assiduidade baixa no departamento {depto}",
                    descricao=f"Departamento {depto} tem assiduidade de {kpi['taxa_assiduidade']}%, abaixo do esperado",
                    severidade=(
                        "critical"
                        if taxa_assiduidade < politica_assiduidade["critico"]
                        else "warning"
                    ),
                    departamento=depto,
                    dados={
                        **kpi,
                        "limite": politica_assiduidade["atencao"],
                        "meta_id": politica_assiduidade["meta_id"],
                    },
                )
                alertas.append(
                    {
                        "alerta_id": alerta_id,
                        "tipo": "departamento_assiduidade_baixa",
                        "departamento": depto,
                        "valor": kpi["taxa_assiduidade"],
                        "chave": chave,
                    }
                )

            # Absenteísmo alto no departamento
            taxa_absenteismo = float(str(kpi.get("taxa_absenteismo", 0) or 0))
            if taxa_absenteismo > politica_absenteismo["atencao"]:
                alerta_id, chave = AlertsService._registrar_alerta(
                    mes=mes,
                    ano=ano,
                    tipo_alerta="departamento_absenteismo_alto",
                    titulo=f"Absenteísmo alto no departamento {depto}",
                    descricao=f"Departamento {depto} tem absenteísmo de {kpi['taxa_absenteismo']}%",
                    severidade=(
                        "critical"
                        if taxa_absenteismo > politica_absenteismo["critico"]
                        else "warning"
                    ),
                    departamento=depto,
                    dados={
                        **kpi,
                        "limite": politica_absenteismo["atencao"],
                        "meta_id": politica_absenteismo["meta_id"],
                    },
                )
                alertas.append(
                    {
                        "alerta_id": alerta_id,
                        "tipo": "departamento_absenteismo_alto",
                        "departamento": depto,
                        "valor": kpi["taxa_absenteismo"],
                        "chave": chave,
                    }
                )

        return alertas

    @staticmethod
    def obter_alertas_nao_resolvidos():
        """Obter todos os alertas não resolvidos"""
        db = get_db()
        return AlertsService._filter_rows(
            db,
            AnalyticsModel.obter_alertas_nao_resolvidos(),
        )

    @staticmethod
    def obter_alertas_por_severidade():
        """Obter alertas agrupados por severidade"""
        db = get_db()
        cursor = db.cursor()

        cursor.execute("""
            SELECT id, funcionario_id, departamento, severidade
            FROM alertas_analytics
            WHERE resolvido = 0
            """)
        rows = AlertsService._filter_rows(db, cursor.fetchall())
        counts: dict[str, int] = {}
        for row in rows:
            severity = str(row.get("severidade") or "info")
            counts[severity] = counts.get(severity, 0) + 1

        return {
            "info": 0,
            "warning": 0,
            "critical": 0,
            **counts,
        }

    @staticmethod
    def resolver_alerta(alerta_id: Any):
        """Marcar alerta como resolvido"""
        from modelos.auditoria_model import log_acao

        db = get_db()
        row = db.execute(
            "SELECT id, funcionario_id, departamento FROM alertas_analytics WHERE id=?",
            (int(alerta_id),),
        ).fetchone()
        if not row:
            raise ValueError("Alerta não encontrado.")
        if not AlertsService._row_allowed(db, row):
            raise PermissionError("Alerta fora do seu escopo de acesso.")
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            """
            UPDATE alertas_analytics
            SET resolvido=1, data_resolucao=CURRENT_TIMESTAMP
            WHERE id=?
            """,
            (int(alerta_id),),
        )
        log_acao(
            get_current_user() or "system",
            "ALERTA_ANALYTICS_RESOLVIDO",
            "alertas_analytics",
            registro_id=int(alerta_id),
            detalhes={
                "funcionario_id": row["funcionario_id"],
                "departamento": row["departamento"],
            },
            conn=db,
            raise_on_error=True,
        )
        db.commit()

    @staticmethod
    def obter_resumo_alertas() -> dict[str, object]:
        """Obter resumo de alertas para o período atual"""
        from datetime import datetime

        mes = datetime.now().month
        ano = datetime.now().year

        alertas = AlertsService.verificar_alertas(mes, ano)
        por_severidade = AlertsService.obter_alertas_por_severidade()

        return {
            "total": len(alertas),
            "por_severidade": por_severidade,
            "mes": mes,
            "ano": ano,
            "data_atualizacao": datetime.now().isoformat(),
        }
