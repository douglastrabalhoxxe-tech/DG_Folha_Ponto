"""Documentos pendentes, conferências e implantação guiada."""

from datetime import date, datetime
from typing import Any

from nucleo.database import get_db
from nucleo.field_crypto import decrypt_text
from servicos.analytics.base import AnalyticsBase
from servicos.analytics.comum import (
    AnalyticsResult,
    AnalyticsRows,
    Filters,
    Payload,
    Record,
    SqlParams,
    _build_funcionario_filter_sql,
)
from servicos.analytics.jornada import AnalyticsJornada
from servicos.analytics_converters import _as_int
from servicos.analytics_risco_trabalhista import is_pj_row


class AnalyticsDocumentos(AnalyticsJornada, AnalyticsBase):
    """Documentos pendentes, conferências e implantação guiada."""

    @staticmethod
    def _documento_conferencia_periodo(
        tipo: str, mes: int, ano: int
    ) -> tuple[int, int, str]:
        if tipo == "Contrato PJ/Horista":
            return 0, 0, "cadastro"
        return int(mes or 0), int(ano or 0), "mensal"

    def _documentos_conferidos(
        self, mes: int, ano: int, filters: Filters = None
    ) -> set[tuple[int, str, int, int]]:
        filtros = self._normalize_filters(filters)
        db = get_db()
        clauses = [
            "dc.status = 'conferido'",
            "((dc.mes = 0 AND dc.ano = 0) OR (dc.mes = ? AND dc.ano = ?))",
            "f.ativo = 1",
        ]
        params: SqlParams = [mes, ano]
        if filtros.get("funcionario_id"):
            clauses.append("dc.funcionario_id = ?")
            params.append(filtros["funcionario_id"])
        if filtros.get("departamento"):
            clauses.append("f.departamento = ?")
            params.append(filtros["departamento"])
        rows = db.execute(
            f"""
            SELECT dc.*
            FROM documentos_conferencias dc
            JOIN funcionarios f ON f.id = dc.funcionario_id
            WHERE {" AND ".join(clauses)}
            """,
            params,
        ).fetchall()
        return {
            (row["funcionario_id"], row["tipo"], row["mes"], row["ano"]) for row in rows
        }

    def _documento_esta_conferido(
        self,
        conferidos: set[tuple[int, str, int, int]],
        funcionario_id: int,
        tipo: str,
        mes: int,
        ano: int,
    ) -> bool:
        conf_mes, conf_ano, _escopo = self._documento_conferencia_periodo(
            tipo, mes, ano
        )
        return (funcionario_id, tipo, conf_mes, conf_ano) in conferidos

    def salvar_documento_conferencia(
        self, payload: Payload, usuario: str = "system"
    ) -> AnalyticsResult:
        funcionario_id = _as_int(payload.get("funcionario_id"))
        tipo = str(payload.get("tipo") or "").strip()
        if not funcionario_id or not tipo:
            return {"erro": "Funcionário e tipo de documento são obrigatórios."}

        mes = _as_int(payload.get("mes"), datetime.now().month)
        ano = _as_int(payload.get("ano"), datetime.now().year)
        conf_mes, conf_ano, escopo = self._documento_conferencia_periodo(tipo, mes, ano)
        now = datetime.now().isoformat()
        db = get_db()
        func = db.execute(
            "SELECT id FROM funcionarios WHERE id=?", (funcionario_id,)
        ).fetchone()
        if not func:
            return {"erro": "Funcionário não encontrado."}

        db.execute(
            """
            INSERT INTO documentos_conferencias (
                funcionario_id, tipo, mes, ano, escopo, status, detalhe,
                referencia, criado_por, criado_em, atualizado_em
            )
            VALUES (?, ?, ?, ?, ?, 'conferido', ?, ?, ?, ?, ?)
            ON CONFLICT(funcionario_id, tipo, mes, ano) DO UPDATE SET
                escopo=excluded.escopo,
                status='conferido',
                detalhe=excluded.detalhe,
                referencia=excluded.referencia,
                atualizado_em=excluded.atualizado_em
            """,
            (
                funcionario_id,
                tipo,
                conf_mes,
                conf_ano,
                escopo,
                payload.get("detalhe") or "",
                payload.get("referencia") or "",
                usuario,
                now,
                now,
            ),
        )
        db.commit()
        self.invalidar_cache_analytics()
        return {
            "ok": True,
            "funcionario_id": funcionario_id,
            "tipo": tipo,
            "mes": conf_mes,
            "ano": conf_ano,
            "escopo": escopo,
            "status": "conferido",
        }

    def obter_central_documentos_pendentes(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        where_sql, params = _build_funcionario_filter_sql(filtros, alias="f")
        funcionarios = cursor.execute(
            f"""
            SELECT f.id, f.nome, f.departamento, f.tipo_pagamento,
                   f.assinatura_digital_ativa, f.cnpj_terceirizado_hash
            FROM funcionarios f
            WHERE {where_sql}
            ORDER BY f.nome
            """,
            params,
        ).fetchall()
        fechados = {
            row["funcionario_id"]: row["status"]
            for row in cursor.execute(
                "SELECT funcionario_id, status FROM fechamentos_mensais WHERE mes=? AND ano=?",
                (mes, ano),
            ).fetchall()
        }
        assinados = {
            row["funcionario_id"]
            for row in cursor.execute(
                "SELECT funcionario_id FROM assinaturas_espelho_ponto WHERE mes=? AND ano=?",
                (mes, ano),
            ).fetchall()
        }
        com_escala = {
            row["funcionario_id"]
            for row in cursor.execute(
                "SELECT DISTINCT funcionario_id FROM escalas_funcionarios WHERE ativo=1"
            ).fetchall()
        }
        justificativas_pendentes: dict[int, int] = {}
        for row in cursor.execute(
            """
            SELECT funcionario_id, COUNT(*) AS total
            FROM justificativas_ponto
            JOIN funcionarios f ON f.id = justificativas_ponto.funcionario_id
            WHERE CAST(strftime('%m', data) AS INTEGER)=?
              AND CAST(strftime('%Y', data) AS INTEGER)=?
              AND justificativas_ponto.status IN ('pendente', 'manual')
              AND f.ativo = 1
              AND f.tipo_pagamento = 'mensal'
              AND COALESCE(f.cnpj_terceirizado_hash, '') = ''
            GROUP BY justificativas_ponto.funcionario_id
            """,
            (mes, ano),
        ).fetchall():
            justificativas_pendentes[row["funcionario_id"]] = row["total"]

        conferidos = self._documentos_conferidos(mes, ano, filtros)
        itens: AnalyticsRows = []
        for row in funcionarios:
            is_pj = is_pj_row(row)
            nome = decrypt_text(row["nome"])
            if not is_pj and row["id"] not in fechados:
                itens.append(
                    {
                        "funcionario_id": row["id"],
                        "funcionario": nome,
                        "tipo": "Fechamento mensal",
                        "status": "pendente",
                        "detalhe": "Conferir e fechar manualmente.",
                        "confirmavel": False,
                        "acao_label": "Abrir fechamento",
                        "acao_href": f"/relatorio/imprimir/{row['id']}/{mes}/{ano}",
                    }
                )
            if (
                not is_pj
                and int(row["assinatura_digital_ativa"] or 0) == 1
                and row["id"] not in assinados
            ):
                itens.append(
                    {
                        "funcionario_id": row["id"],
                        "funcionario": nome,
                        "tipo": "Espelho de ponto",
                        "status": "manual",
                        "detalhe": "Assinatura continua fora do fluxo automatico.",
                        "confirmavel": False,
                        "acao_label": "Abrir espelho",
                        "acao_href": f"/relatorio/imprimir/{row['id']}/{mes}/{ano}",
                    }
                )
            if not is_pj and row["id"] not in com_escala:
                itens.append(
                    {
                        "funcionario_id": row["id"],
                        "funcionario": nome,
                        "tipo": "Escala formal",
                        "status": "manual",
                        "detalhe": "Cadastro informativo melhora os analytics.",
                        "confirmavel": False,
                        "acao_label": "Cadastrar escala",
                        "acao_href": f"/analytics/gestao?mes={mes}&ano={ano}&funcionario_id={row['id']}#tab-escalas",
                    }
                )
            if is_pj and not self._documento_esta_conferido(
                conferidos, row["id"], "Contrato PJ/Horista", mes, ano
            ):
                conf_mes, conf_ano, escopo = self._documento_conferencia_periodo(
                    "Contrato PJ/Horista", mes, ano
                )
                itens.append(
                    {
                        "funcionario_id": row["id"],
                        "funcionario": nome,
                        "tipo": "Contrato PJ/Horista",
                        "status": "manual",
                        "detalhe": "Confirmar contrato/ordem de servico guardado manualmente.",
                        "confirmavel": True,
                        "conferencia_mes": conf_mes,
                        "conferencia_ano": conf_ano,
                        "conferencia_escopo": escopo,
                        "confirmacao_label": "Confirmar documento",
                        "acao_label": "Editar cadastro",
                        "acao_href": f"/funcionarios?edit={row['id']}",
                    }
                )
            if justificativas_pendentes.get(row["id"], 0):
                itens.append(
                    {
                        "funcionario_id": row["id"],
                        "funcionario": nome,
                        "tipo": "Justificativas",
                        "status": "pendente",
                        "detalhe": f"{justificativas_pendentes[row['id']]} justificativa(s) pendente(s).",
                        "confirmavel": False,
                        "acao_label": "Abrir justificativas",
                        "acao_href": f"/analytics/gestao?mes={mes}&ano={ano}&funcionario_id={row['id']}#tab-justificativas",
                    }
                )

        por_tipo: dict[Any, int] = {}
        for item in itens:
            por_tipo[item["tipo"]] = por_tipo.get(item["tipo"], 0) + 1
        return {
            "resumo": {
                "pendencias": len(itens),
                "tipos": len(por_tipo),
                "por_tipo": por_tipo,
            },
            "itens": itens,
            "modo": "checklist_manual",
        }

    def obter_onboarding_guiado(
        self, mes: int | None = None, ano: int | None = None, filters: Filters = None
    ) -> AnalyticsResult:
        db = get_db()
        hoje = date.today()
        mes = int(mes or hoje.month)
        ano = int(ano or hoje.year)
        filtros = self._normalize_filters(filters)
        empresa = db.execute("SELECT nome, cnpj FROM empresa WHERE id=1").fetchone()
        funcionarios = (
            db.execute("SELECT COUNT(*) FROM funcionarios WHERE ativo=1").fetchone()[0]
            or 0
        )
        mensalistas = db.execute("""
            SELECT COUNT(*)
            FROM funcionarios
            WHERE ativo=1
              AND tipo_pagamento='mensal'
              AND COALESCE(cnpj_terceirizado_hash, '') = ''
            """).fetchone()[0] or 0
        horistas = max(0, funcionarios - mensalistas)
        escalas = db.execute("""
            SELECT COUNT(DISTINCT e.funcionario_id)
            FROM escalas_funcionarios e
            JOIN funcionarios f ON f.id = e.funcionario_id
            WHERE e.ativo=1
              AND f.ativo=1
              AND f.tipo_pagamento='mensal'
              AND COALESCE(f.cnpj_terceirizado_hash, '') = ''
            """).fetchone()[0] or 0
        regras = self.obter_regras_trabalhistas()
        documentos = self.obter_central_documentos_pendentes(mes, ano, filtros)
        pendencias_documentos = documentos.get("itens", [])
        salvos = {
            row["chave"]: dict(row)
            for row in db.execute("SELECT * FROM onboarding_itens").fetchall()
        }
        itens_base: list[tuple[str, str, str, bool, str, str, str]] = [
            (
                "empresa",
                "Dados da empresa",
                "empresa",
                bool(
                    empresa and empresa["nome"] and empresa["nome"] != "Minha Empresa"
                ),
                "Nome e dados principais cadastrados.",
                "/configuracoes",
                "Configurar",
            ),
            (
                "funcionarios",
                "Funcionários ativos",
                "cadastro",
                funcionarios > 0,
                f"{funcionarios} funcionário(s) ativo(s).",
                "/funcionarios",
                "Gerenciar",
            ),
            (
                "classificacao",
                "Classificação CLT/PJ/Horista",
                "cadastro",
                mensalistas + horistas > 0,
                f"{mensalistas} CLT mensalista(s), {horistas} horista(s)/PJ.",
                "/funcionarios",
                "Classificar",
            ),
            (
                "regras",
                "Regras trabalhistas CLT de referência",
                "analytics",
                bool(regras),
                "Limites e adicionais configurados para simulação de CLT.",
                f"/analytics/gestao?mes={mes}&ano={ano}#tab-regras",
                "Configurar",
            ),
            (
                "escalas",
                "Escalas informativas CLT",
                "jornada",
                mensalistas == 0 or escalas > 0,
                f"{escalas} escala(s) CLT cadastrada(s) para {mensalistas} CLT ativo(s).",
                f"/analytics/gestao?mes={mes}&ano={ano}#tab-escalas",
                "Cadastrar",
            ),
            (
                "documentos",
                "Documentos e assinatura manual",
                "governanca",
                len(pendencias_documentos) == 0,
                (
                    f"Sem pendências documentais em {mes:02d}/{ano}."
                    if not pendencias_documentos
                    else f"{len(pendencias_documentos)} pendência(s) documental(is) em {mes:02d}/{ano}."
                ),
                f"/analytics/impactos?mes={mes}&ano={ano}#tab-documentos",
                "Abrir",
            ),
            (
                "backup",
                "Backup e saúde técnica",
                "operacao",
                True,
                "Healthcheck, jobs e backup disponíveis.",
                "/configuracoes",
                "Abrir",
            ),
        ]
        itens: AnalyticsRows = []
        for chave, titulo, categoria, ok, detalhe, acao_href, acao_label in itens_base:
            salvo = salvos.get(chave, {})
            status = salvo.get("status") or ("concluido" if ok else "pendente")
            itens.append(
                {
                    "chave": chave,
                    "titulo": titulo,
                    "categoria": categoria,
                    "status": status,
                    "detalhe": detalhe,
                    "comentario": salvo.get("comentario", ""),
                    "automatico_ok": ok,
                    "acao_href": acao_href,
                    "acao_label": acao_label,
                    "confirmavel": False,
                    "funcionario_id": "",
                    "tipo": "",
                }
            )

        def doc_chave(item: Record) -> str:
            raw = f"{item.get('funcionario_id', '')}_{item.get('tipo', '')}"
            slug = "".join(ch.lower() if ch.isalnum() else "_" for ch in raw)
            return "documento_" + "_".join(part for part in slug.split("_") if part)

        for pendencia in pendencias_documentos:
            chave = doc_chave(pendencia)
            salvo = salvos.get(chave, {})
            status_calculado = pendencia.get("status") or "pendente"
            status_padrao = (
                "em_andamento" if status_calculado == "manual" else "pendente"
            )
            itens.append(
                {
                    "chave": chave,
                    "titulo": f"{pendencia.get('funcionario', '-')}: {pendencia.get('tipo', 'Documento')}",
                    "categoria": "governanca",
                    "status": salvo.get("status") or status_padrao,
                    "detalhe": pendencia.get("detalhe")
                    or "Pendência documental calculada.",
                    "comentario": salvo.get("comentario", ""),
                    "automatico_ok": False,
                    "confirmavel": bool(pendencia.get("confirmavel")),
                    "funcionario_id": pendencia.get("funcionario_id") or "",
                    "tipo": pendencia.get("tipo") or "",
                    "acao_href": pendencia.get("acao_href")
                    or f"/analytics/impactos?mes={mes}&ano={ano}#tab-documentos",
                    "acao_label": pendencia.get("acao_label") or "Abrir",
                }
            )
        concluidos = sum(1 for item in itens if item["status"] == "concluido")
        return {
            "resumo": {
                "total": len(itens),
                "concluidos": concluidos,
                "percentual": round(concluidos / max(1, len(itens)) * 100, 1),
            },
            "periodo": {"mes": mes, "ano": ano, "label": f"{mes:02d}/{ano}"},
            "filters": filtros,
            "itens": itens,
        }

    def salvar_onboarding_item(
        self, payload: Payload, usuario: str = "system"
    ) -> AnalyticsResult:
        now = datetime.now().isoformat()
        db = get_db()
        if (
            payload.get("status") == "concluido"
            and payload.get("confirmavel") in (1, True, "1", "true", "on")
            and payload.get("funcionario_id")
            and payload.get("tipo")
        ):
            self.salvar_documento_conferencia(payload, usuario=usuario)

        db.execute(
            """
            INSERT INTO onboarding_itens (chave, titulo, categoria, status, comentario, atualizado_por, atualizado_em)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(chave) DO UPDATE SET
                titulo=excluded.titulo,
                categoria=excluded.categoria,
                status=excluded.status,
                comentario=excluded.comentario,
                atualizado_por=excluded.atualizado_por,
                atualizado_em=excluded.atualizado_em
            """,
            (
                payload.get("chave"),
                payload.get("titulo") or payload.get("chave"),
                payload.get("categoria") or "geral",
                payload.get("status") or "pendente",
                payload.get("comentario") or "",
                usuario,
                now,
            ),
        )
        db.commit()
        mes = _as_int(payload.get("mes")) or None
        ano = _as_int(payload.get("ano")) or None
        return self.obter_onboarding_guiado(mes, ano)

    def obter_assistente_implantacao(
        self, mes: int | None = None, ano: int | None = None, filters: Filters = None
    ) -> AnalyticsResult:
        onboarding = self.obter_onboarding_guiado(mes, ano, filters)
        grupos: dict[Any, dict[str, Any]] = {}
        for item in onboarding["itens"]:
            categoria = item["categoria"]
            grupo = grupos.setdefault(
                categoria,
                {
                    "categoria": categoria,
                    "total": 0,
                    "concluidos": 0,
                    "pendentes": 0,
                    "itens": [],
                },
            )
            grupo["total"] += 1
            if item["status"] == "concluido":
                grupo["concluidos"] += 1
            else:
                grupo["pendentes"] += 1
            grupo["itens"].append(item)
        etapas: AnalyticsRows = []
        for grupo in grupos.values():
            progresso = round(grupo["concluidos"] / max(1, grupo["total"]) * 100, 1)
            grupo["progresso"] = progresso
            grupo["status"] = (
                "Concluído"
                if progresso == 100
                else "Em andamento" if progresso else "Pendente"
            )
            etapas.append(grupo)
        return {
            "progresso_geral": onboarding["resumo"]["percentual"],
            "etapas": etapas,
            "proximas_acoes": [
                item for item in onboarding["itens"] if item["status"] != "concluido"
            ][:8],
        }
