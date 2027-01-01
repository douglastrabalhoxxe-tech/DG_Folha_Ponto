"""Central estratégica, qualidade dos dados, painel do dono e gestão avançada."""

import calendar

from nucleo.database import get_db
from nucleo.field_crypto import decrypt_text
from servicos.analytics.comum import AnalyticsResult, AnalyticsRows, Filters, SqlParams, _build_funcionario_filter_sql
from servicos.analytics.inteligencia import AnalyticsInteligencia
from servicos.analytics.receitas import AnalyticsReceitas
from servicos.analytics_converters import _as_float, _as_mapping


class AnalyticsEstrategico(AnalyticsInteligencia, AnalyticsReceitas):
    """Central estratégica, qualidade dos dados, painel do dono e gestão avançada."""

    def obter_comparador_cenarios_estrategicos(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        financeiro = self.obter_dashboard_financeiro(mes, ano, filters)
        simulador = self.obter_simulador_cenarios(mes, ano, filters)
        matriz = self.obter_matriz_clt_pj_horista(mes, ano, filters)
        risco = self.obter_risco_trabalhista_financeiro(mes, ano, filters)
        resumo_financeiro = _as_mapping(financeiro.get("resumo"))
        total_atual = _as_float(
            resumo_financeiro.get("custo_total") or financeiro.get("custo_total")
        )
        impacto_40h = _as_float(simulador.get("impacto_incremental_40h"))
        passivo = _as_float(risco.get("valor_total_estimado"))
        custo_regularizacao = round(passivo * 0.35, 2)
        return {
            "resumo": {
                "custo_atual": round(total_atual, 2),
                "impacto_40h": round(impacto_40h, 2),
                "passivo_estimado": round(passivo, 2),
                "colaboradores": matriz["resumo"]["total"],
            },
            "cenarios": [
                {
                    "nome": "Atual",
                    "custo_estimado": round(total_atual, 2),
                    "risco_estimado": round(passivo, 2),
                    "impacto": "Base operacional atual",
                    "recomendacao": "Manter monitoramento e decisões manuais documentadas.",
                },
                {
                    "nome": "Jornada 40h",
                    "custo_estimado": round(total_atual + impacto_40h, 2),
                    "risco_estimado": round(max(0, passivo - impacto_40h * 0.2), 2),
                    "impacto": f"Incremento previsto de R$ {impacto_40h:.2f}",
                    "recomendacao": "Avaliar setores com maior impacto antes de alterar política.",
                },
                {
                    "nome": "Regularização dirigida",
                    "custo_estimado": round(total_atual + custo_regularizacao, 2),
                    "risco_estimado": round(passivo * 0.55, 2),
                    "impacto": "Prioriza vínculos e pendências de maior valor provável.",
                    "recomendacao": "Usar como simulação de gestão; não altera vínculo automaticamente.",
                },
            ],
            "premissas": [
                "Funcionários por hora e PJs são tratados como contratuais nos indicadores trabalhistas.",
                "Os valores são estimativas gerenciais e não substituem análise jurídica ou contábil.",
                "Nenhum cenário altera ponto, contrato, assinatura ou fechamento.",
            ],
        }

    def obter_centro_evidencias(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        alertas = self.obter_central_alertas_inteligentes(mes, ano, filters)
        documentos = self.obter_central_documentos_pendentes(mes, ano, filters)
        auditoria = self.obter_auditoria_visual(mes, ano, filters, limite=25)
        decisoes = self.listar_decisoes_alertas(mes, ano)
        evidencias: AnalyticsRows = []
        for item in alertas["alertas"][:20]:
            evidencias.append(
                {
                    "origem": "Alerta",
                    "titulo": item["titulo"],
                    "funcionario": item.get("funcionario") or "-",
                    "status": item.get("decisao", {}).get("status", "pendente"),
                    "valor": item.get("valor") or 0,
                    "atalho": f"/analytics/gestao-avancada?mes={mes}&ano={ano}",
                }
            )
        for item in documentos["itens"][:20]:
            evidencias.append(
                {
                    "origem": "Documento",
                    "titulo": item["tipo"],
                    "funcionario": item["funcionario"],
                    "status": item["status"],
                    "valor": 0,
                    "atalho": f"/analytics/impactos?mes={mes}&ano={ano}",
                }
            )
        for item in auditoria[:20]:
            evidencias.append(
                {
                    "origem": "Auditoria",
                    "titulo": item["acao"],
                    "funcionario": item.get("funcionario") or "-",
                    "status": item.get("status") or "registrado",
                    "valor": 0,
                    "atalho": "/auditoria",
                }
            )
        return {
            "resumo": {
                "alertas": alertas["resumo"]["total"],
                "documentos": documentos["resumo"]["pendencias"],
                "alteracoes": len(auditoria),
                "decisoes": len(decisoes),
            },
            "evidencias": evidencias[:50],
        }

    def obter_painel_qualidade_dados(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        complementares = self.obter_analytics_complementares(mes, ano, filters)
        qualidade_base = complementares["qualidade_dados"]
        filtros = self._normalize_filters(filters)
        db = get_db()
        where_func, params_func = _build_funcionario_filter_sql(
            filtros, alias="f"
        )
        funcionarios = db.execute(
            f"""
            SELECT id, nome, cargo, departamento, tipo_pagamento,
                   abrir_valor(valor_hora) AS valor_hora, abrir_valor(salario_mensal) AS salario_mensal,
                   carga_horaria_mensal, cpf_hash, cnpj_terceirizado_hash, data_admissao
            FROM funcionarios f
            WHERE {where_func}
            """,
            params_func,
        ).fetchall()
        problemas: AnalyticsRows = []
        for row in funcionarios:
            nome = decrypt_text(row["nome"])
            if not row["departamento"]:
                problemas.append(
                    {
                        "tipo": "Cadastro",
                        "funcionario": nome,
                        "detalhe": "Setor sem preenchimento",
                        "severidade": "media",
                    }
                )
            if not row["cargo"]:
                problemas.append(
                    {
                        "tipo": "Cadastro",
                        "funcionario": nome,
                        "detalhe": "Cargo sem preenchimento",
                        "severidade": "media",
                    }
                )
            if row["tipo_pagamento"] == "mensal" and (
                float(row["salario_mensal"] or 0) <= 0
                or float(row["carga_horaria_mensal"] or 0) <= 0
            ):
                problemas.append(
                    {
                        "tipo": "Financeiro",
                        "funcionario": nome,
                        "detalhe": "Mensalista sem salário ou carga mensal válida",
                        "severidade": "alta",
                    }
                )
            if row["tipo_pagamento"] == "hora" and float(row["valor_hora"] or 0) <= 0:
                problemas.append(
                    {
                        "tipo": "Financeiro",
                        "funcionario": nome,
                        "detalhe": "Horista/PJ sem valor-hora válido",
                        "severidade": "alta",
                    }
                )
            if not row["cpf_hash"] and not row["cnpj_terceirizado_hash"]:
                problemas.append(
                    {
                        "tipo": "Documento",
                        "funcionario": nome,
                        "detalhe": "Sem CPF/CNPJ cadastrado",
                        "severidade": "baixa",
                    }
                )
            if not row["data_admissao"]:
                problemas.append(
                    {
                        "tipo": "Cadastro",
                        "funcionario": nome,
                        "detalhe": "Data de admissão ausente",
                        "severidade": "baixa",
                    }
                )
        score = max(
            0,
            qualidade_base["score"]
            - min(35, len([p for p in problemas if p["severidade"] == "alta"]) * 5),
        )
        return {
            "score": round(score, 1),
            "cobertura_funcionarios": qualidade_base["cobertura_funcionarios"],
            "registros_consolidados": qualidade_base["registros_consolidados"],
            "problemas": problemas[:60],
            "resumo": {
                "total": len(problemas),
                "alta": len([p for p in problemas if p["severidade"] == "alta"]),
                "media": len([p for p in problemas if p["severidade"] == "media"]),
                "baixa": len([p for p in problemas if p["severidade"] == "baixa"]),
            },
        }

    def obter_relatorio_valor_sistema(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        financeiro = self.obter_dashboard_financeiro(mes, ano, filters)
        risco = self.obter_risco_trabalhista_financeiro(mes, ano, filters)
        alertas = self.obter_central_alertas_inteligentes(mes, ano, filters)
        qualidade = self.obter_painel_qualidade_dados(mes, ano, filters)
        riscos_em_alertas = sum(
            float(item.get("valor") or 0) for item in alertas["alertas"]
        )
        riscos_tratados = sum(
            float(item.get("valor") or 0)
            for item in alertas["alertas"]
            if _as_mapping(item.get("decisao")).get("tratado_manualmente")
        )
        horas_extras = _as_mapping(financeiro.get("horas_extras"))
        indicadores = _as_mapping(financeiro.get("indicadores"))
        custo_total = _as_float(indicadores.get("custo_total_periodo"))
        risco_total = _as_float(risco.get("valor_total_estimado"))
        passivo_evitado = round(
            riscos_tratados
            + (risco_total * 0.15 if alertas["resumo"]["tratados"] else 0),
            2,
        )
        return {
            "resumo": {
                "passivo_evitado": passivo_evitado,
                "horas_extras_monitoradas": round(
                    _as_float(horas_extras.get("total")), 2
                ),
                "custo_horas_extras_monitorado": round(
                    _as_float(horas_extras.get("custo_estimado")), 2
                ),
                "inconsistencias_encontradas": qualidade["resumo"]["total"]
                + alertas["resumo"]["criticos"],
                "riscos_acompanhados_reais": round(
                    max(risco_total, riscos_em_alertas), 2
                ),
                "custo_total_monitorado": round(custo_total, 2),
            },
            "detalhes": [
                {
                    "indicador": "Passivo evitado",
                    "valor": passivo_evitado,
                    "leitura": "Valor de risco com tratamento manual registrado ou mitigacao documentada.",
                },
                {
                    "indicador": "Horas extras monitoradas",
                    "valor": round(_as_float(horas_extras.get("total")), 2),
                    "leitura": f"Custo estimado de R$ {_as_float(horas_extras.get('custo_estimado')):.2f}.",
                },
                {
                    "indicador": "Inconsistencias encontradas",
                    "valor": qualidade["resumo"]["total"]
                    + alertas["resumo"]["criticos"],
                    "leitura": "Soma de problemas de dados e alertas criticos do periodo.",
                },
                {
                    "indicador": "Riscos acompanhados em reais",
                    "valor": round(max(risco_total, riscos_em_alertas), 2),
                    "leitura": "Estimativa gerencial para acompanhamento, sem substituir analise juridica ou contabil.",
                },
            ],
            "premissas": [
                "Passivo evitado depende de decisao manual registrada nos alertas.",
                "Riscos PJ/Horista permanecem como monitoramento contratual, fora do passivo CLT automatico.",
                "Os valores ajudam a demonstrar o valor do sistema, mas nao geram lancamentos financeiros.",
            ],
        }

    def obter_linha_tempo_executiva_mensal(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        db = get_db()
        inicio = f"{ano}-{mes:02d}-01"
        fim = f"{ano}-{mes:02d}-{calendar.monthrange(ano, mes)[1]:02d}"
        eventos: AnalyticsRows = []

        def add_evento(
            data: str,
            categoria: str,
            titulo: str,
            detalhe: str = "",
            severidade: str = "info",
            valor: float = 0,
            origem: str = "sistema",
        ) -> None:
            eventos.append(
                {
                    "data": (data or inicio)[:10],
                    "categoria": categoria,
                    "titulo": titulo,
                    "detalhe": detalhe,
                    "severidade": severidade,
                    "valor": round(float(valor or 0), 2),
                    "origem": origem,
                }
            )

        for alerta in self.obter_central_alertas_inteligentes(mes, ano, filtros)[
            "alertas"
        ]:
            if alerta.get("severidade") == "critical":
                add_evento(
                    alerta.get("data") or inicio,
                    "Alerta critico",
                    alerta.get("titulo") or "Alerta critico",
                    alerta.get("descricao") or "",
                    "critical",
                    alerta.get("valor") or 0,
                    "analytics",
                )

        for decisao in self.listar_decisoes_alertas(mes, ano):
            add_evento(
                decisao.get("atualizado_em") or decisao.get("criado_em") or inicio,
                "Decisao",
                decisao.get("titulo") or decisao.get("tipo") or "Decisao de alerta",
                decisao.get("comentario") or decisao.get("status") or "",
                "success" if decisao.get("tratado_manualmente") else "info",
                0,
                decisao.get("criado_por") or "analytics",
            )

        fechamento_params: SqlParams = [mes, ano]
        fechamento_where = ["fm.mes = ?", "fm.ano = ?"]
        if filtros.get("funcionario_id"):
            fechamento_where.append("fm.funcionario_id = ?")
            fechamento_params.append(filtros["funcionario_id"])
        if filtros.get("departamento"):
            fechamento_where.append("f.departamento = ?")
            fechamento_params.append(filtros["departamento"])
        for row in db.execute(
            f"""
            SELECT fm.*, f.nome
            FROM fechamentos_mensais fm
            JOIN funcionarios f ON f.id = fm.funcionario_id
            WHERE {" AND ".join(fechamento_where)}
            ORDER BY fm.atualizado_em DESC
            """,
            fechamento_params,
        ).fetchall():
            nome = decrypt_text(row["nome"])
            add_evento(
                row["atualizado_em"] or row["criado_em"],
                "Fechamento",
                f"Fechamento {row['status']}: {nome}",
                row["observacao"]
                or f"Valor liquido R$ {float(row['valor_liquido'] or 0):.2f}",
                "success" if row["status"] in ("pago", "transferido") else "warning",
                row["valor_liquido"] or 0,
                row["criado_por"] or "relatorio",
            )

        ajuste_params: list[object] = [inicio, fim]
        ajuste_where = ["date(af.criado_em) BETWEEN ? AND ?"]
        if filtros.get("funcionario_id"):
            ajuste_where.append("af.funcionario_id = ?")
            ajuste_params.append(filtros["funcionario_id"])
        if filtros.get("departamento"):
            ajuste_where.append("f.departamento = ?")
            ajuste_params.append(filtros["departamento"])
        for row in db.execute(
            f"""
            SELECT af.*, f.nome
            FROM ajustes_financeiros af
            JOIN funcionarios f ON f.id = af.funcionario_id
            WHERE {" AND ".join(ajuste_where)}
            ORDER BY af.criado_em DESC
            """,
            ajuste_params,
        ).fetchall():
            add_evento(
                row["criado_em"],
                "Ajuste",
                f"Ajuste {row['tipo']}: {decrypt_text(row['nome'])}",
                row["descricao"] or "",
                "warning",
                row["valor"] or 0,
                row["criado_por"] or "financeiro",
            )

        for row in db.execute(
            """
            SELECT *
            FROM backup_eventos
            WHERE date(criado_em) BETWEEN ? AND ?
            ORDER BY criado_em DESC
            LIMIT 20
            """,
            (inicio, fim),
        ).fetchall():
            add_evento(
                row["criado_em"],
                "Backup",
                f"Backup {row['status']}",
                row["arquivo"] or row["tipo"],
                "success" if row["status"] == "ok" else "warning",
                0,
                row["origem"] or "backup",
            )

        auditoria_params: list[object] = [inicio, fim]
        auditoria_where = ["date(data_hora) BETWEEN ? AND ?"]
        if filtros.get("funcionario_id"):
            auditoria_where.append("registro_id = ?")
            auditoria_params.append(filtros["funcionario_id"])
        for row in db.execute(
            f"""
            SELECT usuario, acao, tabela, registro_id, data_hora
            FROM auditoria_log
            WHERE {" AND ".join(auditoria_where)}
            ORDER BY data_hora DESC
            LIMIT 25
            """,
            auditoria_params,
        ).fetchall():
            add_evento(
                row["data_hora"],
                "Mudanca relevante",
                row["acao"],
                f"{row['tabela'] or '-'} #{row['registro_id'] or '-'}",
                "info",
                0,
                row["usuario"],
            )

        eventos.sort(key=lambda item: (item["data"], item["categoria"], item["titulo"]))
        return {
            "periodo": {"mes": mes, "ano": ano, "label": f"{mes:02d}/{ano}"},
            "resumo": {
                "total": len(eventos),
                "alertas_criticos": len(
                    [e for e in eventos if e["categoria"] == "Alerta critico"]
                ),
                "decisoes": len([e for e in eventos if e["categoria"] == "Decisao"]),
                "fechamentos": len(
                    [e for e in eventos if e["categoria"] == "Fechamento"]
                ),
                "backups": len([e for e in eventos if e["categoria"] == "Backup"]),
            },
            "eventos": eventos[:120],
        }

    def obter_biblioteca_observacoes_padronizadas(self) -> AnalyticsResult:
        return {
            "categorias": [
                {
                    "categoria": "alertas",
                    "titulo": "Alertas e riscos",
                    "observacoes": [
                        "Alerta revisado pela gestao; manter acompanhamento no proximo fechamento.",
                        "Evidencia conferida manualmente e pendencia encaminhada ao responsavel interno.",
                        "Risco conhecido e aceito temporariamente, com nova revisao prevista no proximo ciclo.",
                        "Necessaria validacao documental antes de considerar o item tratado.",
                    ],
                },
                {
                    "categoria": "auditoria",
                    "titulo": "Auditoria",
                    "observacoes": [
                        "Alteracao conferida contra documento ou solicitacao interna registrada.",
                        "Lancamento manual realizado para corrigir inconsistencia identificada na importacao.",
                        "Registro mantido para rastreabilidade; sem impacto financeiro automatico.",
                        "Revisao feita por amostragem, com pontos criticos preservados para acompanhamento.",
                    ],
                },
                {
                    "categoria": "fechamento",
                    "titulo": "Fechamento manual",
                    "observacoes": [
                        "Fechamento conferido manualmente antes da marcacao como pago.",
                        "Saldo transferido para o proximo mes por decisao operacional registrada.",
                        "Pendencia documental nao bloqueia o fechamento, mas permanece em acompanhamento.",
                        "Valores revisados em conjunto com ponto, vales e ajustes do periodo.",
                    ],
                },
            ],
            "uso_recomendado": [
                "Usar como comentario inicial e complementar com responsavel, data e documento quando existir.",
                "Evitar texto que prometa regularizacao automatica de contrato, assinatura, ponto ou folha.",
                "Registrar decisao humana quando o item envolver risco financeiro ou trabalhista.",
            ],
        }

    def obter_central_estrategica(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        cache_key = f"estrategico:{mes}:{ano}:{self._cache_suffix(filtros)}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached
        dados = {
            "comparador_cenarios": self.obter_comparador_cenarios_estrategicos(
                mes, ano, filtros
            ),
            "assistente_implantacao": self.obter_assistente_implantacao(
                mes, ano, filters
            ),
            "centro_evidencias": self.obter_centro_evidencias(mes, ano, filtros),
            "mapa_dependencias": self.obter_mapa_dependencias_operacionais(
                mes, ano, filtros
            ),
            "qualidade_dados": self.obter_painel_qualidade_dados(mes, ano, filtros),
            "relatorio_valor_sistema": self.obter_relatorio_valor_sistema(
                mes, ano, filtros
            ),
            "linha_tempo_executiva": self.obter_linha_tempo_executiva_mensal(
                mes, ano, filtros
            ),
            "biblioteca_observacoes": self.obter_biblioteca_observacoes_padronizadas(),
            "previsoes_cenarios": self.obter_comparacao_previsoes_cenarios(
                mes, ano, filtros
            ),
            "frescor_dados": self.obter_frescor_analytics(),
        }
        self.cache.set(cache_key, dados, 300)
        return dados

    def obter_dashboard_dono(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        db = get_db()
        funcionarios = (
            db.execute("SELECT COUNT(*) FROM funcionarios WHERE ativo=1").fetchone()[0]
            or 0
        )
        usuarios = db.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] or 0
        registros = (
            db.execute("SELECT COUNT(*) FROM registros_ponto").fetchone()[0] or 0
        )
        backups = db.execute("SELECT COUNT(*) FROM backup_eventos").fetchone()[0] or 0
        inteligencia = self.obter_central_alertas_inteligentes(mes, ano, filters)
        lucro = self.obter_painel_lucratividade_contratos(mes, ano, filters)
        return {
            "resumo": {
                "empresas": 1,
                "usuarios": usuarios,
                "funcionarios_ativos": funcionarios,
                "registros_ponto": registros,
                "backups": backups,
                "alertas_inteligentes": inteligencia["resumo"]["total"],
                "custo_total_monitorado": lucro["resumo"]["custo_total"],
            },
            "modulos": [
                {"nome": "Folha/Ponto", "status": "ativo", "href": "/ponto"},
                {
                    "nome": "Analytics",
                    "status": "ativo",
                    "href": "/analytics/executivo",
                },
                {
                    "nome": "Impactos e Dossies",
                    "status": "ativo",
                    "href": "/analytics/impactos",
                },
                {
                    "nome": "Rentabilidade",
                    "status": "ativo",
                    "href": "/analytics/gestao-avancada",
                },
            ],
        }

    def obter_suite_gestao_avancada(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        cache_key = f"gestao_avancada:{mes}:{ano}:{self._cache_suffix(filtros)}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached
        resultado: AnalyticsResult = {
            "mes": mes,
            "ano": ano,
            "lucratividade": self.obter_painel_lucratividade_contratos(
                mes, ano, filters
            ),
            "anomalias": self.obter_analise_anomalias(mes, ano, filters),
            "ranking_setores": self.obter_ranking_eficiencia_setores(mes, ano, filters),
            "calendario_risco": self.obter_calendario_risco(mes, ano, filters),
            "comparador_mensal": self.obter_comparador_mensal_automatico(
                mes, ano, filters
            ),
            "alertas_inteligentes": self.obter_central_alertas_inteligentes(
                mes, ano, filters
            ),
            "dashboard_dono": self.obter_dashboard_dono(mes, ano, filters),
        }
        self.cache.set(cache_key, resultado, ttl=300)
        return resultado
