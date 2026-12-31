"""Resumo do sistema, relatório executivo e precificação comercial."""

import calendar
from typing import Any

from nucleo.database import get_db
from servicos.analytics.comum import AnalyticsResult, AnalyticsRows, Filters
from servicos.analytics.estrategico import AnalyticsEstrategico
from servicos.analytics_comercial import (
    fator_complexidade_precificacao,
    implantacao_precificacao,
    plano_recomendado_precificacao,
    suporte_precificacao,
    valor_unitario_precificacao,
)


class AnalyticsComercial(AnalyticsEstrategico):
    """Resumo do sistema, relatório executivo e precificação comercial."""

    def _obter_resumo_auditoria_comercial(
        self,
        mes: int,
        ano: int,
        filters: Filters = None,
        resumo: AnalyticsResult | None = None,
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        resumo = resumo or {}
        periodo = f"{ano}-{mes:02d}"
        db = get_db()
        tratados = (
            db.execute(
                """
            SELECT COUNT(*)
            FROM alerta_decisoes
            WHERE periodo = ? AND tratado_manualmente = 1
            """,
                (periodo,),
            ).fetchone()[0]
            or 0
        )

        if filtros:
            alteracoes = len(self.obter_auditoria_visual(mes, ano, filtros, limite=100))
        else:
            inicio = f"{ano}-{mes:02d}-01"
            fim = f"{ano}-{mes:02d}-{calendar.monthrange(ano, mes)[1]:02d}"
            alteracoes = (
                db.execute(
                    """
                SELECT COUNT(*)
                FROM auditoria_log
                WHERE date(data_hora) BETWEEN ? AND ?
                """,
                    (inicio, fim),
                ).fetchone()[0]
                or 0
            )

        return {
            "alteracoes_auditadas": int(alteracoes or 0),
            "documentos_pendentes": int(resumo.get("documentos_pendentes") or 0),
            "alertas_tratados": int(tratados or 0),
        }

    def obter_resumo_comercial_sistema(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        cache_key = f"resumo_sistema:{mes}:{ano}:{self._cache_suffix(filtros)}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached
        impactos = self.obter_central_impacto_jornada(mes, ano, filtros)
        gestao = self.obter_suite_gestao_avancada(mes, ano, filtros)
        db = get_db()
        resumo: AnalyticsResult = {
            "funcionarios_ativos": db.execute(
                "SELECT COUNT(*) FROM funcionarios WHERE ativo=1"
            ).fetchone()[0]
            or 0,
            "usuarios": db.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] or 0,
            "registros_ponto": db.execute(
                "SELECT COUNT(*) FROM registros_ponto"
            ).fetchone()[0]
            or 0,
            "setores": db.execute(
                "SELECT COUNT(DISTINCT departamento) FROM funcionarios WHERE ativo=1"
            ).fetchone()[0]
            or 0,
            "passivo_clt_estimado": impactos["risco_trabalhista_financeiro"][
                "valor_total_estimado"
            ],
            "alertas_inteligentes": gestao["alertas_inteligentes"]["resumo"]["total"],
            "alertas_tratados": gestao["alertas_inteligentes"]["resumo"]["tratados"],
            "documentos_pendentes": impactos["documentos_pendentes"]["resumo"][
                "pendencias"
            ],
            "anomalias": gestao["anomalias"]["resumo"]["total"],
            "custo_monitorado": gestao["lucratividade"]["resumo"]["custo_total"],
        }
        modulos: list[dict[str, Any]] = [
            {
                "nome": "Ponto e folha operacional",
                "valor": "Controle manual com cálculos, vales, fechamento e relatórios.",
                "href": "/ponto",
            },
            {
                "nome": "Analytics executivo",
                "valor": "Visão financeira, operacional e de risco por período, setor e funcionário.",
                "href": "/analytics/executivo",
            },
            {
                "nome": "Gestão trabalhista preventiva",
                "valor": "Risco CLT estimado, matriz CLT/PJ/Horista e mapa de intervalos.",
                "href": "/analytics/impactos",
            },
            {
                "nome": "Dossiês e auditoria",
                "valor": "Dossiê mensal, alterações do ponto e documentos pendentes.",
                "href": "/analytics/impactos",
                "fragment": "tab-dossie",
            },
            {
                "nome": "Gestão avançada",
                "valor": "Lucratividade, anomalias, calendário de risco, alertas e dashboard de dono.",
                "href": "/analytics/gestao-avancada",
            },
        ]
        diferenciais = [
            "Funcionário por hora é tratado como PJ/contratual nos indicadores trabalhistas.",
            "Assinaturas, documentos e fechamento continuam manuais por decisão operacional.",
            "As estimativas financeiras são apoio de decisão, não lançamento automático na folha.",
            "SQLite mantém implantação simples para equipes pequenas e uso local.",
        ]
        resultado: AnalyticsResult = {
            "mes": mes,
            "ano": ano,
            "resumo": resumo,
            "modulos": modulos,
            "diferenciais": diferenciais,
        }
        self.cache.set(cache_key, resultado, ttl=300)
        return resultado

    def obter_relatorio_executivo_comercial(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        cache_key = f"relatorio_comercial:{mes}:{ano}:{self._cache_suffix(filtros)}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached

        resumo_sistema = self.obter_resumo_comercial_sistema(mes, ano, filtros)
        central = self.obter_central_estrategica(mes, ano, filtros)
        inteligencia = self.obter_inteligencia_operacional(mes, ano, filtros)
        valor = central["relatorio_valor_sistema"]
        qualidade = central["qualidade_dados"]
        alertas = self.obter_central_alertas_inteligentes(mes, ano, filtros)
        riscos = inteligencia["risco_trabalhista_financeiro"]
        checklist = inteligencia["checklist_fechamento"]
        timeline = central["linha_tempo_executiva"]

        resumo_mes = {
            "funcionarios_ativos": resumo_sistema["resumo"]["funcionarios_ativos"],
            "setores": resumo_sistema["resumo"]["setores"],
            "registros_ponto": resumo_sistema["resumo"]["registros_ponto"],
            "custo_monitorado": resumo_sistema["resumo"]["custo_monitorado"],
            "passivo_clt_estimado": resumo_sistema["resumo"]["passivo_clt_estimado"],
        }
        valor_entregue: AnalyticsResult = {
            **valor["resumo"],
            "alertas_tratados": alertas["resumo"]["tratados"],
            "pendencias_fechamento": checklist["pendencias"],
        }
        riscos_resumo = {
            "classificacao": inteligencia["risco_trabalhista"]["classificacao"],
            "score": inteligencia["risco_trabalhista"]["score"],
            "valor_estimado": riscos["valor_total_estimado"],
            "ocorrencias": riscos["ocorrencias"],
            "top_categorias": riscos["por_categoria"][:5],
            "top_funcionarios": riscos["por_funcionario"][:5],
        }
        alertas_resumo = {
            "total": alertas["resumo"]["total"],
            "criticos": alertas["resumo"]["criticos"],
            "atencao": alertas["resumo"]["atencao"],
            "tratados": alertas["resumo"]["tratados"],
            "principais": alertas["alertas"][:10],
        }
        qualidade_resumo = {
            "score": qualidade["score"],
            "cobertura_funcionarios": qualidade["cobertura_funcionarios"],
            "registros_consolidados": qualidade["registros_consolidados"],
            "problemas_total": qualidade["resumo"]["total"],
            "problemas_alta": qualidade["resumo"]["alta"],
            "problemas_media": qualidade["resumo"]["media"],
            "problemas": qualidade["problemas"][:10],
        }

        entregas = [
            {
                "titulo": "Controle operacional mensal",
                "descricao": f"{resumo_mes['registros_ponto']} registro(s) de ponto monitorados no ciclo.",
            },
            {
                "titulo": "Gestao preventiva de risco",
                "descricao": f"R$ {float(riscos_resumo['valor_estimado'] or 0):.2f} em riscos acompanhados para decisao gerencial.",
            },
            {
                "titulo": "Qualidade e rastreabilidade",
                "descricao": f"{qualidade_resumo['score']}% de qualidade com {qualidade_resumo['problemas_total']} ponto(s) de dados para revisao.",
            },
            {
                "titulo": "Alertas tratados",
                "descricao": f"{alertas_resumo['tratados']} alerta(s) com decisao manual registrada.",
            },
        ]
        proximos_passos = [
            "Revisar alertas criticos e pendencias de fechamento antes da apresentacao ao cliente.",
            "Conferir problemas de qualidade de dados para reduzir retrabalho no proximo ciclo.",
            "Apresentar o valor monitorado como estimativa gerencial, sem promessa de automacao juridica ou contabil.",
        ]

        resultado: AnalyticsResult = {
            "periodo": {"mes": mes, "ano": ano, "label": f"{mes:02d}/{ano}"},
            "resumo_mes": resumo_mes,
            "valor_entregue": valor_entregue,
            "riscos": riscos_resumo,
            "alertas": alertas_resumo,
            "qualidade_dados": qualidade_resumo,
            "entregas": entregas,
            "modulos": resumo_sistema["modulos"],
            "diferenciais": resumo_sistema["diferenciais"],
            "linha_tempo": timeline["eventos"][:12],
            "proximos_passos": proximos_passos,
            "premissas": valor["premissas"],
        }
        self.cache.set(cache_key, resultado, ttl=300)
        return resultado

    def obter_painel_precificacao_comercial(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        cache_key = f"precificacao_comercial:{mes}:{ano}:{self._cache_suffix(filtros)}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached

        resumo = self.obter_resumo_comercial_sistema(mes, ano, filtros)["resumo"]
        auditoria_resumo = self._obter_resumo_auditoria_comercial(
            mes, ano, filtros, resumo
        )
        funcionarios = int(resumo["funcionarios_ativos"] or 0)
        usuarios = int(resumo["usuarios"] or 0)
        setores = int(resumo["setores"] or 0)
        documentos = int(resumo["documentos_pendentes"] or 0)
        alertas = int(resumo["alertas_inteligentes"] or 0)
        registros = int(resumo["registros_ponto"] or 0)

        modulos: list[dict[str, Any]] = [
            {
                "codigo": "ponto_folha",
                "nome": "Ponto e folha operacional",
                "ativo": True,
                "valor_base": 180.0,
                "descricao": "Cadastro, registro de ponto, vales, fechamento e relatórios.",
            },
            {
                "codigo": "analytics",
                "nome": "Analytics executivo",
                "ativo": True,
                "valor_base": 140.0,
                "descricao": "Painéis financeiros, operacionais e comparativos mensais.",
            },
            {
                "codigo": "risco_trabalhista",
                "nome": "Gestão trabalhista preventiva",
                "ativo": True,
                "valor_base": 160.0,
                "descricao": "Risco CLT/PJ, mapa de intervalos e qualidade de dados.",
            },
            {
                "codigo": "auditoria_dossies",
                "nome": "Dossiês e auditoria",
                "ativo": True,
                "valor_base": 130.0,
                "descricao": "Pacote mensal, trilha de decisões e documentos pendentes.",
            },
            {
                "codigo": "gestao_avancada",
                "nome": "Gestão avançada",
                "ativo": alertas > 0 or registros > 0,
                "valor_base": 120.0,
                "descricao": "Anomalias, calendário de risco, lucratividade e visão de dono.",
            },
        ]
        modulos_ativos = [item for item in modulos if item["ativo"]]
        valor_modulos = round(sum(item["valor_base"] for item in modulos_ativos), 2)

        valor_por_funcionario = valor_unitario_precificacao(funcionarios)
        valor_funcionarios = round(funcionarios * valor_por_funcionario, 2)
        fator_complexidade = fator_complexidade_precificacao(
            funcionarios=funcionarios,
            usuarios=usuarios,
            setores=setores,
            documentos=documentos,
            alertas=alertas,
        )
        suporte = suporte_precificacao(funcionarios, alertas, documentos)
        implantacao = implantacao_precificacao(
            funcionarios, setores, len(modulos_ativos)
        )
        mensal_base = valor_modulos + valor_funcionarios + suporte["valor"]
        valor_mensal_sugerido = round(mensal_base * fator_complexidade, 2)

        faixas: AnalyticsRows = [
            {
                "nome": "Entrada",
                "limite": "até 10 funcionários",
                "mensal": 490.0,
                "perfil": "Operação simples, poucas rotinas manuais.",
            },
            {
                "nome": "Crescimento",
                "limite": "11 a 30 funcionários",
                "mensal": 790.0,
                "perfil": "Gestão mensal com analytics e dossiês.",
            },
            {
                "nome": "Profissional",
                "limite": "31 a 80 funcionários",
                "mensal": 1290.0,
                "perfil": "Múltiplos setores, auditoria recorrente e suporte ativo.",
            },
            {
                "nome": "Custom",
                "limite": "acima de 80 funcionários",
                "mensal": valor_mensal_sugerido,
                "perfil": "Precificação consultiva por volume e suporte.",
            },
        ]
        recomendacao = plano_recomendado_precificacao(
            funcionarios, valor_mensal_sugerido
        )
        resultado: AnalyticsResult = {
            "periodo": {"mes": mes, "ano": ano, "label": f"{mes:02d}/{ano}"},
            "empresa": {
                "funcionarios": funcionarios,
                "usuarios": usuarios,
                "setores": setores,
                "registros_ponto": registros,
                "documentos_pendentes": documentos,
                "alertas": alertas,
            },
            "modulos": modulos,
            "modulos_ativos": len(modulos_ativos),
            "componentes": {
                "valor_modulos": valor_modulos,
                "valor_funcionarios": valor_funcionarios,
                "valor_por_funcionario": valor_por_funcionario,
                "suporte": suporte,
                "fator_complexidade": fator_complexidade,
                "implantacao": implantacao,
            },
            "precos": {
                "valor_mensal_sugerido": valor_mensal_sugerido,
                "valor_implantacao_sugerido": implantacao["valor"],
                "ticket_primeiro_mes": round(
                    valor_mensal_sugerido + implantacao["valor"], 2
                ),
                "valor_anual_estimado": round(valor_mensal_sugerido * 12, 2),
            },
            "faixas": faixas,
            "recomendacao": recomendacao,
            "argumentos": [
                f"{funcionarios} funcionário(s) ativos e {setores} setor(es) monitorados.",
                f"{len(modulos_ativos)} módulo(s) ativos com valor comercial demonstrável.",
                f"{auditoria_resumo['alteracoes_auditadas']} alteração(ões) auditadas e {auditoria_resumo['documentos_pendentes']} pendência(s) documentais.",
                f"{auditoria_resumo['alertas_tratados']} alerta(s) tratado(s) no ciclo.",
            ],
            "premissas": [
                "Valores são sugestão comercial interna e podem ser ajustados por negociação.",
                "Implantação considera configuração, treinamento e conferência inicial.",
                "Suporte aumenta conforme volume, alertas e pendências mensais.",
            ],
        }
        self.cache.set(cache_key, resultado, ttl=300)
        return resultado
