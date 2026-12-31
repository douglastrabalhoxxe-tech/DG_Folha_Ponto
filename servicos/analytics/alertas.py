"""Alertas, decisões, metas e auditoria visual."""

import calendar
import json
from collections.abc import Mapping
from datetime import datetime
from typing import Any, cast

from nucleo.database import get_db
from nucleo.field_crypto import decrypt_text
from servicos.analytics.comum import (
    AnalyticsResult,
    AnalyticsRows,
    Filters,
    Payload,
    Record,
    SqlParams,
    _build_fato_filter_sql,
    decrypt_json_text,
)
from servicos.analytics.documentos import AnalyticsDocumentos
from servicos.analytics_anomalias_service import AnalyticsServiceProtocol
from servicos.analytics_anomalias_service import obter_analise_anomalias as calcular_analise_anomalias
from servicos.analytics_converters import _as_int, _as_mapping_list
from servicos.analytics_workflow_service import AnalyticsWorkflowService, Meta
from servicos.kpi_service import KPIService


class AnalyticsAlertas(AnalyticsDocumentos):
    """Alertas, decisões, metas e auditoria visual."""

    def obter_analise_anomalias(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        return calcular_analise_anomalias(
            cast(AnalyticsServiceProtocol, self), mes, ano, filters
        )

    def obter_central_alertas_inteligentes(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        alertas: AnalyticsRows = []
        for item in self.obter_analise_anomalias(mes, ano, filters)["anomalias"][:20]:
            alertas.append(
                self._risco_item(
                    "anomalia",
                    item["tipo"],
                    item["detalhe"],
                    item["pontos"],
                    item["funcionario_id"],
                    item["funcionario"],
                    item["data"],
                )
            )
        risco_financeiro = self.obter_risco_trabalhista_financeiro(
            mes, ano, filters
        )
        for item in _as_mapping_list(risco_financeiro.get("detalhes"))[:20]:
            pontos = 80 if item["severidade"] == "critical" else 45
            alertas.append(
                self._risco_item(
                    "risco_clt",
                    item["categoria"],
                    item["descricao"],
                    pontos,
                    item["funcionario_id"],
                    item["funcionario"],
                    item["data"],
                    item["valor_estimado"],
                )
            )
        for item in self.obter_risco_vinculo_pj(mes, ano, filters)[:20]:
            if item["score"] >= 35:
                alertas.append(
                    self._risco_item(
                        "risco_pj",
                        f"Risco PJ: {item['nome']}",
                        ", ".join(item["sinais"]),
                        item["score"],
                        item["funcionario_id"],
                        item["nome"],
                    )
                )
        for item in self.obter_central_documentos_pendentes(mes, ano, filters)["itens"][
            :30
        ]:
            alertas.append(
                self._risco_item(
                    "documento",
                    item["tipo"],
                    item["detalhe"],
                    35,
                    item["funcionario_id"],
                    item["funcionario"],
                )
            )
        alertas.sort(key=lambda item: item["pontos"], reverse=True)
        periodo = f"{ano}-{mes:02d}"
        decisoes = {
            item["alert_key"]: item for item in self.listar_decisoes_alertas(mes, ano)
        }
        for alerta in alertas:
            alerta["key"] = self._alerta_key(alerta, periodo)
            decisao = decisoes.get(alerta["key"])
            alerta["decisao"] = decisao or {
                "status": "pendente",
                "comentario": "",
                "tratado_manualmente": 0,
            }
        return {
            "resumo": {
                "total": len(alertas),
                "criticos": sum(1 for i in alertas if i["severidade"] == "critical"),
                "atencao": sum(1 for i in alertas if i["severidade"] == "warning"),
                "tratados": sum(
                    1 for i in alertas if i["decisao"].get("tratado_manualmente")
                ),
            },
            "alertas": alertas[:80],
        }

    @staticmethod
    def _alerta_key(alerta: Record, periodo: str) -> str:
        raw = "|".join(
            [
                periodo,
                str(alerta.get("tipo") or ""),
                str(alerta.get("funcionario_id") or ""),
                str(alerta.get("data") or ""),
                str(alerta.get("titulo") or ""),
            ]
        )
        return raw.lower().replace(" ", "_")[:220]

    def listar_decisoes_alertas(
        self, mes: int, ano: int
    ) -> list[Mapping[str, Any]]:
        AnalyticsWorkflowService.garantir_schema()
        periodo = f"{ano}-{mes:02d}"
        rows = (
            get_db()
            .execute(
                """
            SELECT *
            FROM alerta_decisoes
            WHERE periodo=?
            ORDER BY atualizado_em DESC
            """,
                (periodo,),
            )
            .fetchall()
        )
        return [dict(row) for row in rows]

    def salvar_decisao_alerta(
        self, payload: Payload, usuario: str = "system"
    ) -> list[Mapping[str, Any]]:
        periodo = str(
            payload.get("periodo")
            or f"{_as_int(payload.get('ano'), datetime.now().year)}-"
            f"{_as_int(payload.get('mes'), datetime.now().month):02d}"
        )
        now = datetime.now().isoformat()
        db = AnalyticsWorkflowService.garantir_schema()
        atual = db.execute(
            "SELECT * FROM alerta_decisoes WHERE alert_key=? AND periodo=?",
            (payload.get("alert_key") or payload.get("key"), periodo),
        ).fetchone()
        workflow = AnalyticsWorkflowService.normalizar_decisao(
            payload,
            dict(atual) if atual else None,
            usuario=usuario,
        )
        tratado_manualmente = payload.get("tratado_manualmente") in (
            1,
            True,
            "1",
            "true",
            "on",
        ) or workflow["resultado_revisao"] in {"confirmada", "falso_positivo"}
        db.execute(
            """
            INSERT INTO alerta_decisoes (
                alert_key, tipo, titulo, funcionario_id, periodo, status,
                comentario, tratado_manualmente, criado_por, criado_em, atualizado_em,
                responsavel, prioridade, vencimento, sla_horas, impacto_financeiro,
                evidencia, proximo_passo, concluido_em, resultado_revisao,
                revisado_por, revisado_em
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(alert_key, periodo) DO UPDATE SET
                tipo=excluded.tipo,
                titulo=excluded.titulo,
                funcionario_id=excluded.funcionario_id,
                status=excluded.status,
                comentario=excluded.comentario,
                tratado_manualmente=excluded.tratado_manualmente,
                responsavel=excluded.responsavel,
                prioridade=excluded.prioridade,
                vencimento=excluded.vencimento,
                sla_horas=excluded.sla_horas,
                impacto_financeiro=excluded.impacto_financeiro,
                evidencia=excluded.evidencia,
                proximo_passo=excluded.proximo_passo,
                concluido_em=excluded.concluido_em,
                resultado_revisao=excluded.resultado_revisao,
                revisado_por=excluded.revisado_por,
                revisado_em=excluded.revisado_em,
                atualizado_em=excluded.atualizado_em
            """,
            (
                payload.get("alert_key") or payload.get("key"),
                payload.get("tipo") or "analytics",
                payload.get("titulo") or "",
                payload.get("funcionario_id") or None,
                periodo,
                workflow["status"],
                payload.get("comentario") or "",
                1 if tratado_manualmente else 0,
                usuario,
                now,
                now,
                workflow["responsavel"],
                workflow["prioridade"],
                workflow["vencimento"],
                workflow["sla_horas"],
                workflow["impacto_financeiro"],
                workflow["evidencia"],
                workflow["proximo_passo"],
                workflow["concluido_em"],
                workflow["resultado_revisao"],
                workflow["revisado_por"],
                workflow["revisado_em"],
            ),
        )
        db.commit()
        self.invalidar_cache_analytics()
        return self.listar_decisoes_alertas(
            int(periodo.split("-")[1]), int(periodo.split("-")[0])
        )

    def listar_metas_analytics(
        self,
        data_referencia: str = "",
        escopo_tipo: str = "",
        escopo_valor: str = "",
    ) -> list[Meta]:
        return AnalyticsWorkflowService.listar_metas(
            data_referencia, escopo_tipo, escopo_valor
        )

    def salvar_meta_analytics(
        self, payload: Payload, usuario: str = "system"
    ) -> list[Meta]:
        resultado = AnalyticsWorkflowService.salvar_meta(payload, usuario)
        self.invalidar_cache_analytics()
        return resultado

    def obter_alertas_inteligentes(
        self, mes: int, ano: int, filters: Filters = None, limite: int = 30
    ) -> AnalyticsRows:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        join_sql, where_sql, params = _build_fato_filter_sql(
            mes,
            ano,
            filtros,
            apenas_mensal=True,
            apenas_periodo_concluido=True,
        )
        alertas: AnalyticsRows = []

        rows = cursor.execute(
            f"""
            SELECT
                fp.funcionario_id,
                f.nome,
                COUNT(*) AS dias,
                SUM(CASE
                    WHEN fp.presente = 0 AND fp.tipo_dia = 'normal'
                     AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
                     AND NOT EXISTS (
                         SELECT 1 FROM feriados fer
                         WHERE date(fer.data) = date(fp.data_registro)
                     )
                    THEN 1 ELSE 0 END
                ) AS faltas,
                SUM(CASE
                    WHEN COALESCE(f.cnpj_terceirizado_hash, '') = ''
                     AND fp.atraso_minutos > 0
                     AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
                     AND NOT EXISTS (
                         SELECT 1 FROM feriados fer
                         WHERE date(fer.data) = date(fp.data_registro)
                     )
                    THEN 1 ELSE 0 END
                ) AS atrasos,
                SUM(CASE
                    WHEN COALESCE(f.cnpj_terceirizado_hash, '') = ''
                     AND CAST(strftime('%w', fp.data_registro) AS INTEGER) BETWEEN 1 AND 5
                     AND NOT EXISTS (
                         SELECT 1 FROM feriados fer
                         WHERE date(fer.data) = date(fp.data_registro)
                     )
                    THEN COALESCE(fp.atraso_minutos, 0) ELSE 0 END
                ) AS minutos_atraso,
                SUM(COALESCE(fp.horas_extras, 0)) AS horas_extras,
                SUM(CASE WHEN COALESCE(fp.duracao_horas, 0) > 10 THEN 1 ELSE 0 END) AS jornadas_longas,
                SUM(CASE WHEN fp.saida_antecipada > 0 THEN 1 ELSE 0 END) AS saidas_antecipadas
            FROM fato_ponto_dia fp
            {join_sql}
            JOIN funcionarios f ON fp.funcionario_id = f.id
            WHERE {where_sql}
              AND f.tipo_pagamento = 'mensal'
            GROUP BY fp.funcionario_id, f.nome
            """,
            params,
        ).fetchall()

        for row in rows:
            nome = decrypt_text(row["nome"])
            if (row["faltas"] or 0) >= 3:
                alertas.append(
                    self._risco_item(
                        "faltas_recorrentes",
                        f"Faltas recorrentes: {nome}",
                        f"{row['faltas']} falta(s) normal(is) no período.",
                        min(90, 25 + int(row["faltas"] or 0) * 12),
                        row["funcionario_id"],
                        nome,
                        valor=row["faltas"],
                    )
                )
            if (row["horas_extras"] or 0) >= 20:
                alertas.append(
                    self._risco_item(
                        "horas_extras_altas",
                        f"Horas extras altas: {nome}",
                        f"{round(row['horas_extras'] or 0, 2)}h extras acumuladas.",
                        min(85, 25 + int(row["horas_extras"] or 0) * 2),
                        row["funcionario_id"],
                        nome,
                        valor=round(row["horas_extras"] or 0, 2),
                    )
                )
            if (row["jornadas_longas"] or 0) > 0:
                alertas.append(
                    self._risco_item(
                        "jornada_longa",
                        f"Jornada acima de 10h: {nome}",
                        f"{row['jornadas_longas']} dia(s) com duração superior a 10h.",
                        min(80, 35 + int(row["jornadas_longas"] or 0) * 15),
                        row["funcionario_id"],
                        nome,
                        valor=row["jornadas_longas"],
                    )
                )
            if (row["atrasos"] or 0) >= 5:
                alertas.append(
                    self._risco_item(
                        "atrasos_recorrentes",
                        f"Atrasos recorrentes: {nome}",
                        f"{row['atrasos']} atraso(s), totalizando {row['minutos_atraso'] or 0} min.",
                        min(70, 15 + int(row["atrasos"] or 0) * 8),
                        row["funcionario_id"],
                        nome,
                        valor=row["atrasos"],
                    )
                )

        reg_where = [
            "CAST(strftime('%m', rp.data) AS INTEGER) = ?",
            "CAST(strftime('%Y', rp.data) AS INTEGER) = ?",
            "f.ativo = 1",
        ]
        reg_params: SqlParams = [mes, ano]
        data_limite = KPIService.data_limite_referencia(mes, ano)
        if data_limite:
            reg_where.append("date(rp.data) <= ?")
            reg_params.append(data_limite.isoformat())
        else:
            reg_where.append("1 = 0")
        if filtros.get("funcionario_id"):
            reg_where.append("rp.funcionario_id = ?")
            reg_params.append(filtros["funcionario_id"])
        if filtros.get("departamento"):
            reg_where.append("f.departamento = ?")
            reg_params.append(filtros["departamento"])

        incompletos = cursor.execute(
            f"""
            SELECT
                rp.funcionario_id,
                f.nome,
                COUNT(*) AS total,
                MAX(rp.data) AS ultima_data
            FROM registros_ponto rp
            JOIN funcionarios f ON f.id = rp.funcionario_id
            WHERE {" AND ".join(reg_where)}
              AND COALESCE(rp.status_dia, 'Trabalho') = 'Trabalho'
              AND (
                    (COALESCE(rp.entrada1, '') != '' AND COALESCE(rp.saida1, '') = '')
                 OR (COALESCE(rp.entrada1, '') = '' AND COALESCE(rp.saida1, '') != '')
                 OR (COALESCE(rp.entrada2, '') != '' AND COALESCE(rp.saida2, '') = '')
                 OR (COALESCE(rp.entrada2, '') = '' AND COALESCE(rp.saida2, '') != '')
                 OR (COALESCE(rp.entrada3, '') != '' AND COALESCE(rp.saida3, '') = '')
                 OR (COALESCE(rp.entrada3, '') = '' AND COALESCE(rp.saida3, '') != '')
              )
            GROUP BY rp.funcionario_id, f.nome
            ORDER BY total DESC, ultima_data DESC
            """,
            reg_params,
        ).fetchall()
        for row in incompletos:
            nome = decrypt_text(row["nome"])
            alertas.append(
                self._risco_item(
                    "registro_incompleto",
                    f"Registro incompleto: {nome}",
                    (
                        f"{row['total']} registro(s) com entrada ou saída pendente; "
                        f"mais recente em {row['ultima_data']}."
                    ),
                    min(75, 45 + int(row["total"] or 0) * 5),
                    row["funcionario_id"],
                    nome,
                    data=row["ultima_data"],
                    valor=row["total"],
                )
            )

        vales = self._listar_vales_por_funcionario(mes, ano, filtros)
        for item in vales.values():
            salario_ref = item.get("salario_ref") or 0
            if salario_ref > 0 and item["vales"] / salario_ref >= 0.3:
                alertas.append(
                    self._risco_item(
                        "vale_alto",
                        f"Vale acima de 30%: {item['nome']}",
                        f"Vales de R$ {item['vales']:.2f} sobre referência de R$ {salario_ref:.2f}.",
                        45,
                        item["funcionario_id"],
                        item["nome"],
                        valor=round(item["vales"], 2),
                    )
                )

        ajustes = self.obter_auditoria_visual(
            mes,
            ano,
            filtros,
            limite=None,
            apenas_ajustes_manuais=True,
        )
        contagem_ajustes: dict[Any, dict[str, Any]] = {}
        for item in ajustes:
            fid = item.get("funcionario_id")
            if not fid:
                continue
            contagem_ajustes[fid] = contagem_ajustes.get(
                fid,
                {"nome": item.get("funcionario"), "total": 0},
            )
            contagem_ajustes[fid]["total"] += 1
        for fid, item in contagem_ajustes.items():
            total = item["total"]
            if total >= 8:
                alertas.append(
                    self._risco_item(
                        "muitos_ajustes_manuais",
                        f"Muitos ajustes manuais: {item['nome'] or 'funcionario'}",
                        f"{total} alteração(ões) manual(is) justificadas no período.",
                        min(75, 20 + total * 6),
                        fid,
                        item.get("nome"),
                        valor=total,
                    )
                )

        alertas.sort(key=lambda item: (item["pontos"], item["titulo"]), reverse=True)
        return alertas[:limite]

    def obter_auditoria_visual(
        self,
        mes: int,
        ano: int,
        filters: Filters = None,
        *,
        limite: int | None = 20,
        apenas_ajustes_manuais: bool = False,
    ) -> AnalyticsRows:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        clauses = [
            "tabela = 'registros_ponto'",
            "registro_id GLOB ?",
        ]
        params = [f"*_{ano}-{mes:02d}-*"]
        if apenas_ajustes_manuais:
            clauses.append("acao = 'AJUSTE_MANUAL'")
        inicio = f"{ano}-{mes:02d}-01"
        ultimo = calendar.monthrange(ano, mes)[1]
        fim = f"{ano}-{mes:02d}-{ultimo:02d}"

        rows = cursor.execute(
            f"""
            SELECT id, usuario, acao, registro_id, detalhes, data_hora
            FROM auditoria_log
            WHERE {" AND ".join(clauses)}
            ORDER BY data_hora DESC
            """,
            params,
        ).fetchall()
        eventos: AnalyticsRows = []
        for row in rows:
            try:
                raw_detalhes: object = (
                    json.loads(decrypt_text(row["detalhes"])) if row["detalhes"] else {}
                )
            except Exception:
                try:
                    raw_detalhes = (
                        decrypt_json_text(row["detalhes"]) if row["detalhes"] else {}
                    )
                except Exception:
                    raw_detalhes = {}
            detalhes = (
                cast(AnalyticsResult, raw_detalhes)
                if isinstance(raw_detalhes, dict)
                else {}
            )
            registro_id = str(row["registro_id"] or "")
            data_registro_extraida = registro_id.rsplit("_", 1)[-1]
            data_registro_id: str | None = (
                data_registro_extraida
                if inicio <= data_registro_extraida <= fim
                else None
            )
            data = str(detalhes.get("data") or data_registro_id or "")
            if not data or not (inicio <= data <= fim):
                continue
            funcionario_id = detalhes.get("funcionario_id")
            if funcionario_id in (None, ""):
                prefixo = registro_id.split("_", 1)[0]
                funcionario_id = int(prefixo) if prefixo.isdigit() else None
            elif str(funcionario_id).isdigit():
                funcionario_id = int(funcionario_id)
            if (
                filtros.get("funcionario_id")
                and funcionario_id != filtros["funcionario_id"]
            ):
                continue
            nome = None
            departamento = None
            if funcionario_id:
                func = cursor.execute(
                    "SELECT nome, departamento FROM funcionarios WHERE id = ?",
                    (funcionario_id,),
                ).fetchone()
                if func:
                    if (
                        filtros.get("departamento")
                        and func["departamento"] != filtros["departamento"]
                    ):
                        continue
                    nome = decrypt_text(func["nome"])
                    departamento = func["departamento"] or "Sem setor"
                elif filtros.get("departamento"):
                    continue
            elif filtros.get("departamento"):
                continue
            raw_alteracoes = detalhes.get("alteracoes")
            alteracoes = (
                cast(list[object], raw_alteracoes)
                if isinstance(raw_alteracoes, list)
                else []
            )
            tipo_evento = str(detalhes.get("tipo_evento") or "")
            justificativa_alteracao = str(
                detalhes.get("justificativa_alteracao") or ""
            ).strip()
            ajuste_manual = bool(
                alteracoes
                and justificativa_alteracao
                and row["acao"] == "AJUSTE_MANUAL"
                and tipo_evento == "ajuste_manual"
            )
            if apenas_ajustes_manuais and not ajuste_manual:
                continue
            eventos.append(
                {
                    "id": row["id"],
                    "usuario": row["usuario"],
                    "acao": row["acao"],
                    "data_hora": row["data_hora"],
                    "registro_id": row["registro_id"],
                    "funcionario_id": funcionario_id,
                    "funcionario": nome,
                    "departamento": departamento,
                    "data": data,
                    "status": detalhes.get("status"),
                    "tipo_evento": tipo_evento,
                    "origem": detalhes.get("origem"),
                    "alteracoes": alteracoes,
                    "ajuste_manual": ajuste_manual,
                    "justificativa_alteracao": justificativa_alteracao or None,
                    "campos": {
                        key: value
                        for key, value in detalhes.items()
                        if key
                        in {
                            "entrada1",
                            "saida1",
                            "entrada2",
                            "saida2",
                            "entrada3",
                            "saida3",
                            "status",
                        }
                    },
                    "antes": detalhes.get("antes"),
                    "depois": detalhes.get("depois") or detalhes,
                }
            )
            if limite is not None and len(eventos) >= limite:
                break
        return eventos
