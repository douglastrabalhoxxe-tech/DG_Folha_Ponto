"""Jornada e risco trabalhista: regras, conformidade, intervalos, banco de horas e vínculo PJ."""

from datetime import datetime
from typing import Any

from nucleo.database import get_db
from nucleo.field_crypto import decrypt_text
from servicos.analytics.comum import (
    AnalyticsResult,
    AnalyticsRows,
    Filters,
    Payload,
    Record,
    _build_funcionario_filter_sql,
)
from servicos.analytics.sincronizacao import AnalyticsSincronizacao
from servicos.analytics_converters import _as_float, _as_mapping_list
from servicos.analytics_risco_trabalhista import (
    intervalo_intrajornada_minutos,
    is_pj_row,
    time_to_minutes,
    valor_hora_funcionario,
)
from servicos.analytics_risco_trabalhista import (
    obter_risco_trabalhista_financeiro as calcular_risco_trabalhista_financeiro,
)
from servicos.jornada_service import resumo_jornada_funcionario
from servicos.kpi_service import KPIService


class AnalyticsJornada(AnalyticsSincronizacao):
    """Jornada e risco trabalhista: regras, conformidade, intervalos, banco de horas e vínculo PJ."""

    def obter_regras_trabalhistas(self) -> AnalyticsResult:
        from servicos.analytics_regras_service import AnalyticsRegrasService

        return AnalyticsRegrasService().obter_regras_trabalhistas()

    def salvar_regras_trabalhistas(
        self, payload: Payload, usuario: str = "system"
    ) -> AnalyticsResult:
        from servicos.analytics_regras_service import AnalyticsRegrasService

        resultado = AnalyticsRegrasService().salvar_regras_trabalhistas(payload, usuario)
        self.reconstruir_analytics_operacionais()
        return resultado

    def obter_risco_trabalhista_financeiro(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        return calcular_risco_trabalhista_financeiro(
            mes,
            ano,
            filters,
            self.obter_regras_trabalhistas(),
        )

    def obter_mapa_conformidade_diario(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        rows = self._listar_registros_ponto_periodo(mes, ano, filters)
        data_limite = KPIService.data_limite_referencia(mes, ano)
        feriados = {
            row[0]
            for row in get_db()
            .execute(
                """
                SELECT data FROM feriados
                WHERE CAST(strftime('%m', data) AS INTEGER) = ?
                  AND CAST(strftime('%Y', data) AS INTEGER) = ?
                """,
                (mes, ano),
            )
            .fetchall()
        }
        mapa: dict[Any, dict[str, Any]] = {}
        for row in rows:
            if not data_limite or str(row["data"]) > data_limite.isoformat():
                continue
            data_obj = datetime.strptime(row["data"], "%Y-%m-%d").date()
            chave = row["data"]
            item = mapa.setdefault(
                chave,
                {
                    "data": chave,
                    "dia": data_obj.day,
                    "dia_semana": data_obj.strftime("%a"),
                    "status": "ok",
                    "peso": 0,
                    "riscos": [],
                    "funcionarios": 0,
                    "pjs": 0,
                    "clts": 0,
                },
            )
            item["funcionarios"] += 1
            is_pj = is_pj_row(row)
            if is_pj:
                item["pjs"] += 1
                continue
            item["clts"] += 1

            riscos: list[str] = []
            total_horas = float(row["total_horas"] or 0)
            extras = float(row["horas_extras"] or 0) + float(
                row["horas_extras_100"] or 0
            )
            intervalo = intervalo_intrajornada_minutos(row)
            if total_horas > 10:
                riscos.append("Jornada > 10h")
            if extras > 2:
                riscos.append("HE > 2h")
            if total_horas > 6 and intervalo is not None and intervalo < 60:
                riscos.append("Intervalo < 1h")
            if (
                total_horas > 4
                and total_horas <= 6
                and intervalo is not None
                and intervalo < 15
            ):
                riscos.append("Intervalo < 15min")
            if total_horas > 0 and (data_obj.weekday() == 6 or row["data"] in feriados):
                riscos.append("Domingo/feriado")
            if any(
                (row[entrada] and not row[saida]) or (not row[entrada] and row[saida])
                for entrada, saida in (
                    ("entrada1", "saida1"),
                    ("entrada2", "saida2"),
                    ("entrada3", "saida3"),
                )
            ):
                riscos.append("Ponto incompleto")

            if riscos:
                item["riscos"].extend(riscos[:])
                item["peso"] += len(riscos)
                item["status"] = "risco" if item["peso"] >= 3 else "atencao"

        dias = [mapa[key] for key in sorted(mapa)]
        resumo = {
            "ok": sum(1 for item in dias if item["status"] == "ok"),
            "atencao": sum(1 for item in dias if item["status"] == "atencao"),
            "risco": sum(1 for item in dias if item["status"] == "risco"),
            "total": len(dias),
        }
        return {"dias": dias, "resumo": resumo}

    def obter_risco_vinculo_pj(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsRows:
        rows = self._listar_registros_ponto_periodo(mes, ano, filters)
        pjs: dict[Any, dict[str, Any]] = {}
        for row in rows:
            if not is_pj_row(row):
                continue
            total_horas = float(row["total_horas"] or 0)
            if total_horas <= 0:
                continue
            item = pjs.setdefault(
                row["funcionario_id"],
                {
                    "funcionario_id": row["funcionario_id"],
                    "nome": decrypt_text(row["nome"]),
                    "departamento": row["departamento"] or "Sem setor",
                    "dias_com_ponto": 0,
                    "horas": 0.0,
                    "dias_jornada_cheia": 0,
                    "score": 0,
                    "sinais": [],
                },
            )
            item["dias_com_ponto"] += 1
            item["horas"] += total_horas
            if total_horas >= float(row["carga_horaria"] or 8) * 0.9:
                item["dias_jornada_cheia"] += 1

        for item in pjs.values():
            score = 0
            sinais: list[str] = []
            if item["dias_com_ponto"] >= 18:
                score += 35
                sinais.append("muitos dias com ponto no mês")
            if item["horas"] >= 160:
                score += 35
                sinais.append("carga mensal semelhante a jornada integral")
            if item["dias_jornada_cheia"] >= 12:
                score += 20
                sinais.append("jornada diária recorrente")
            item["score"] = min(100, score)
            item["classificacao"] = (
                "Alto" if score >= 70 else "Moderado" if score >= 35 else "Baixo"
            )
            item["horas"] = round(item["horas"], 2)
            item["sinais"] = sinais or ["monitoramento informativo"]
        return sorted(pjs.values(), key=lambda item: item["score"], reverse=True)

    def obter_banco_horas_analytics(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        where_sql, params = _build_funcionario_filter_sql(filtros, alias="f")
        rows = cursor.execute(
            f"""
            SELECT id, nome, departamento, tipo_pagamento, banco_horas_ativo, cnpj_terceirizado_hash
            FROM funcionarios f
            WHERE {where_sql}
            ORDER BY ordem_nome(nome)
            """,
            params,
        ).fetchall()
        itens: AnalyticsRows = []
        total_pos = 0
        total_neg = 0
        for row in rows:
            if is_pj_row(row):
                continue
            resumo = resumo_jornada_funcionario(row["id"], mes, ano)
            if not resumo or not resumo.get("banco_horas_ativo"):
                continue
            saldo_min = int(str(resumo.get("saldo_min") or 0))
            if saldo_min > 0:
                total_pos += saldo_min
            if saldo_min < 0:
                total_neg += abs(saldo_min)
            itens.append(
                {
                    "funcionario_id": row["id"],
                    "nome": decrypt_text(row["nome"]),
                    "departamento": row["departamento"] or "Sem setor",
                    "saldo_min": saldo_min,
                    "saldo_fmt": resumo.get("saldo_fmt"),
                    "situacao": resumo.get("situacao"),
                    "trabalhado_fmt": resumo.get("trabalhado_fmt"),
                    "esperado_fmt": resumo.get("esperado_fmt"),
                }
            )
        itens.sort(key=lambda item: abs(item["saldo_min"]), reverse=True)
        return {
            "ativos": len(itens),
            "saldo_positivo_min": total_pos,
            "saldo_negativo_min": total_neg,
            "saldo_positivo_fmt": self._fmt_minutos(total_pos),
            "saldo_negativo_fmt": self._fmt_minutos(total_neg),
            "top_saldos": itens[:12],
        }

    def obter_simulador_cenarios(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        rows = self._listar_registros_ponto_periodo(mes, ano, filters)
        total_44 = 0.0
        total_40 = 0.0
        por_func: dict[Any, dict[str, Any]] = {}
        semanas: dict[tuple[Any, Any], dict[str, Any]] = {}
        for row in rows:
            if is_pj_row(row):
                continue
            data_obj = datetime.strptime(row["data"], "%Y-%m-%d").date()
            key = (row["funcionario_id"], data_obj.isocalendar()[1])
            semanas.setdefault(key, {"row": row, "horas": 0.0})
            semanas[key]["horas"] += float(row["total_horas"] or 0)
        for item in semanas.values():
            row = item["row"]
            horas = item["horas"]
            valor_hora = valor_hora_funcionario(row)
            excesso_44 = max(0.0, horas - 44)
            excesso_40 = max(0.0, horas - 40)
            custo_44 = excesso_44 * valor_hora * 1.5
            custo_40 = excesso_40 * valor_hora * 1.5
            total_44 += custo_44
            total_40 += custo_40
            if custo_40 > 0:
                func = por_func.setdefault(
                    row["funcionario_id"],
                    {
                        "funcionario_id": row["funcionario_id"],
                        "nome": decrypt_text(row["nome"]),
                        "departamento": row["departamento"] or "Sem setor",
                        "impacto_40h": 0.0,
                        "impacto_incremental": 0.0,
                    },
                )
                func["impacto_40h"] += custo_40
                func["impacto_incremental"] += max(0.0, custo_40 - custo_44)
        ranking = sorted(
            por_func.values(),
            key=lambda item: item["impacto_incremental"],
            reverse=True,
        )
        for item in ranking:
            item["impacto_40h"] = round(item["impacto_40h"], 2)
            item["impacto_incremental"] = round(item["impacto_incremental"], 2)
        return {
            "custo_cenario_44h": round(total_44, 2),
            "custo_cenario_40h": round(total_40, 2),
            "impacto_incremental_40h": round(max(0.0, total_40 - total_44), 2),
            "ranking_impacto_40h": ranking[:10],
        }

    def obter_matriz_clt_pj_horista(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        where_sql, params = _build_funcionario_filter_sql(filtros, alias="f")
        rows = cursor.execute(
            f"""
            SELECT
                f.id,
                f.nome,
                f.cargo,
                f.departamento,
                f.tipo_pagamento,
                abrir_valor(f.valor_hora) AS valor_hora,
                abrir_valor(f.salario_mensal) AS salario_mensal,
                f.carga_horaria,
                f.cnpj_terceirizado_hash,
                COUNT(rp.id) AS dias_com_ponto,
                ROUND(SUM(COALESCE(rp.total_horas, 0)), 2) AS horas_mes,
                ROUND(SUM(COALESCE(rp.horas_extras, 0) + COALESCE(rp.horas_extras_100, 0)), 2) AS horas_extras
            FROM funcionarios f
            LEFT JOIN registros_ponto rp
                ON rp.funcionario_id = f.id
               AND CAST(strftime('%m', rp.data) AS INTEGER) = ?
               AND CAST(strftime('%Y', rp.data) AS INTEGER) = ?
            WHERE {where_sql}
            GROUP BY f.id
            ORDER BY f.departamento, ordem_nome(f.nome)
            """,
            [mes, ano, *params],
        ).fetchall()

        itens: AnalyticsRows = []
        resumo = {"clt": 0, "pj": 0, "horista_pj": 0, "total": 0}
        for row in rows:
            tipo = str(row["tipo_pagamento"] or "hora").lower()
            aplica_calculo_mensal = tipo == "mensal"
            has_cnpj = bool(str(row["cnpj_terceirizado_hash"] or "").strip())
            if tipo == "mensal" and not has_cnpj:
                categoria = "CLT"
                chave = "clt"
                aplica_clt = True
                observacao = "Entra nos indicadores CLT estimados."
            elif tipo == "hora":
                categoria = "Horista/PJ"
                chave = "horista_pj"
                aplica_clt = False
                observacao = "Tratado como PJ/contratual; fora do passivo CLT estimado."
            else:
                categoria = "PJ"
                chave = "pj"
                aplica_clt = False
                observacao = (
                    "PJ mensal: mantém saldo de faltas/HE; atraso por chegada não se aplica."
                    if aplica_calculo_mensal
                    else "Contrato PJ/terceirizado; fora do passivo CLT estimado."
                )

            horas_mes = float(row["horas_mes"] or 0)
            custo_ref = (
                float(row["salario_mensal"] or 0)
                if tipo == "mensal"
                else horas_mes * float(row["valor_hora"] or 0)
            )
            resumo[chave] += 1
            resumo["total"] += 1
            itens.append(
                {
                    "funcionario_id": row["id"],
                    "nome": decrypt_text(row["nome"]),
                    "cargo": row["cargo"] or "",
                    "departamento": row["departamento"] or "Sem setor",
                    "tipo_pagamento": tipo,
                    "categoria": categoria,
                    "aplica_clt": aplica_clt,
                    "calculo_mensal_aplicavel": aplica_calculo_mensal,
                    "pontualidade_aplicavel": aplica_clt,
                    "dias_com_ponto": row["dias_com_ponto"] or 0,
                    "horas_mes": round(horas_mes, 2),
                    "horas_extras": (
                        round(row["horas_extras"] or 0, 2)
                        if aplica_calculo_mensal
                        else 0.0
                    ),
                    "custo_referencia": round(custo_ref, 2),
                    "observacao": observacao,
                }
            )
        return {"resumo": resumo, "itens": itens}

    def obter_mapa_intervalos(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        rows = self._listar_registros_ponto_periodo(mes, ano, filters)
        regras = self.obter_regras_trabalhistas()
        data_limite = KPIService.data_limite_referencia(mes, ano)
        ocorrencias: AnalyticsRows = []
        por_funcionario: dict[Any, dict[str, Any]] = {}
        anteriores: dict[Any, Any] = {}

        def add(
            row: Record,
            tipo: str,
            esperado: str,
            realizado: str,
            severidade: str = "atencao",
        ) -> None:
            nome = decrypt_text(row["nome"])
            item: AnalyticsResult = {
                "funcionario_id": row["funcionario_id"],
                "funcionario": nome,
                "departamento": row["departamento"] or "Sem setor",
                "data": row["data"],
                "tipo": tipo,
                "esperado": esperado,
                "realizado": realizado,
                "severidade": severidade,
            }
            ocorrencias.append(item)
            bucket = por_funcionario.setdefault(
                row["funcionario_id"],
                {
                    "funcionario_id": row["funcionario_id"],
                    "nome": nome,
                    "departamento": item["departamento"],
                    "ocorrencias": 0,
                },
            )
            bucket["ocorrencias"] += 1

        for row in rows:
            if is_pj_row(row):
                continue
            if not data_limite or str(row["data"]) > data_limite.isoformat():
                continue
            total_horas = float(row["total_horas"] or 0)
            intervalo = intervalo_intrajornada_minutos(row)
            minimo = (
                int(regras["intervalo_min_maior_6h"] or 60)
                if total_horas > 6
                else int(regras["intervalo_min_4h_6h"] or 15) if total_horas > 4 else 0
            )
            if minimo and intervalo is not None and intervalo < minimo:
                add(row, "Intrajornada", f"{minimo} min", f"{intervalo} min", "risco")

            primeira = next(
                (
                    time_to_minutes(row[field])
                    for field in ("entrada1", "entrada2", "entrada3")
                    if time_to_minutes(row[field]) is not None
                ),
                None,
            )
            ultima = next(
                (
                    time_to_minutes(row[field])
                    for field in ("saida3", "saida2", "saida1")
                    if time_to_minutes(row[field]) is not None
                ),
                None,
            )
            anterior = anteriores.get(row["funcionario_id"])
            data_obj = datetime.strptime(row["data"], "%Y-%m-%d").date()
            if anterior and primeira is not None:
                descanso = (
                    (data_obj - anterior["data"]).days * 1440
                    + primeira
                    - anterior["saida"]
                )
                esperado = float(regras["interjornada_min_horas"] or 11) * 60
                if 0 < descanso < esperado:
                    add(
                        row,
                        "Interjornada",
                        self._fmt_minutos(esperado),
                        self._fmt_minutos(descanso),
                        "risco",
                    )
            if ultima is not None:
                anteriores[row["funcionario_id"]] = {"data": data_obj, "saida": ultima}

            incompleto = any(
                (row[entrada] and not row[saida]) or (not row[entrada] and row[saida])
                for entrada, saida in (
                    ("entrada1", "saida1"),
                    ("entrada2", "saida2"),
                    ("entrada3", "saida3"),
                )
            )
            if incompleto:
                add(
                    row,
                    "Marcação incompleta",
                    "pares de entrada/saida",
                    "registro parcial",
                    "atencao",
                )

        ranking = sorted(
            por_funcionario.values(), key=lambda item: item["ocorrencias"], reverse=True
        )
        resumo = {
            "ocorrencias": len(ocorrencias),
            "funcionarios_afetados": len(ranking),
            "intrajornada": sum(
                1 for item in ocorrencias if item["tipo"] == "Intrajornada"
            ),
            "interjornada": sum(
                1 for item in ocorrencias if item["tipo"] == "Interjornada"
            ),
            "incompletos": sum(
                1 for item in ocorrencias if item["tipo"] == "Marcação incompleta"
            ),
        }
        return {
            "resumo": resumo,
            "ocorrencias": ocorrencias[:80],
            "ranking": ranking[:12],
        }

    def obter_calendario_risco(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        mapa = self.obter_mapa_conformidade_diario(mes, ano, filters)
        intervalos = self.obter_mapa_intervalos(mes, ano, filters)
        risco_fin = self.obter_risco_trabalhista_financeiro(mes, ano, filters)
        por_data: dict[str, AnalyticsResult] = {
            item["data"]: {**item, "valor_estimado": 0.0, "intervalos": 0}
            for item in mapa["dias"]
        }
        for item in intervalos["ocorrencias"]:
            dia = por_data.setdefault(
                str(item["data"]),
                {
                    "data": item["data"],
                    "status": "atencao",
                    "riscos": [],
                    "peso": 0,
                    "funcionarios": 0,
                    "pjs": 0,
                    "clts": 0,
                    "valor_estimado": 0.0,
                    "intervalos": 0,
                },
            )
            dia["intervalos"] += 1
            dia["peso"] += 1
            dia["riscos"].append(item["tipo"])
        for item in _as_mapping_list(risco_fin.get("detalhes")):
            data_key = str(item["data"])
            dia = por_data.setdefault(
                data_key,
                {
                    "data": item["data"],
                    "status": "atencao",
                    "riscos": [],
                    "peso": 0,
                    "funcionarios": 0,
                    "pjs": 0,
                    "clts": 0,
                    "valor_estimado": 0.0,
                    "intervalos": 0,
                },
            )
            dia["valor_estimado"] += _as_float(item.get("valor_estimado"))
            dia["peso"] += 2
            dia["riscos"].append(item["categoria"])
        dias: AnalyticsRows = []
        for item in por_data.values():
            item["valor_estimado"] = round(item["valor_estimado"], 2)
            if item["peso"] >= 5:
                item["status"] = "risco"
            elif item["peso"] > 0:
                item["status"] = "atencao"
            dias.append(item)
        dias.sort(key=lambda item: item["data"])
        return {
            "dias": dias,
            "resumo": {
                "risco": sum(1 for i in dias if i["status"] == "risco"),
                "atencao": sum(1 for i in dias if i["status"] == "atencao"),
                "ok": sum(1 for i in dias if i["status"] == "ok"),
            },
        }

    def obter_mapa_dependencias_operacionais(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsResult:
        rows = self._listar_registros_ponto_periodo(mes, ano, filters)
        setores: dict[str, dict[str, Any]] = {}
        funcionarios: dict[Any, dict[str, Any]] = {}
        for row in rows:
            setor = row["departamento"] or "Sem setor"
            horas = float(row["total_horas"] or 0)
            custo = horas * valor_hora_funcionario(row)
            setor_item = setores.setdefault(
                setor,
                {"setor": setor, "funcionarios": set(), "horas": 0.0, "custo": 0.0},
            )
            setor_item["funcionarios"].add(row["funcionario_id"])
            setor_item["horas"] += horas
            setor_item["custo"] += custo
            func = funcionarios.setdefault(
                row["funcionario_id"],
                {
                    "funcionario_id": row["funcionario_id"],
                    "nome": decrypt_text(row["nome"]),
                    "setor": setor,
                    "categoria": "PJ/Horista" if is_pj_row(row) else "CLT",
                    "horas": 0.0,
                    "custo": 0.0,
                },
            )
            func["horas"] += horas
            func["custo"] += custo
        total_horas = sum(item["horas"] for item in setores.values())
        total_custo = sum(item["custo"] for item in setores.values())
        setores_saida: AnalyticsRows = []
        for item in setores.values():
            setores_saida.append(
                {
                    "setor": item["setor"],
                    "funcionarios": len(item["funcionarios"]),
                    "horas": round(item["horas"], 2),
                    "custo": round(item["custo"], 2),
                    "participacao_horas": round(
                        item["horas"] / max(1, total_horas) * 100, 1
                    ),
                    "participacao_custo": round(
                        item["custo"] / max(1, total_custo) * 100, 1
                    ),
                }
            )
        setores_saida.sort(key=lambda item: item["participacao_horas"], reverse=True)
        pessoas_chave = sorted(
            funcionarios.values(), key=lambda item: item["horas"], reverse=True
        )[:12]
        for item in pessoas_chave:
            item["horas"] = round(item["horas"], 2)
            item["custo"] = round(item["custo"], 2)
            item["participacao_horas"] = round(
                item["horas"] / max(1, total_horas) * 100, 1
            )
        return {
            "resumo": {
                "setores": len(setores_saida),
                "pessoas_chave": len(pessoas_chave),
                "horas_monitoradas": round(total_horas, 2),
                "custo_monitorado": round(total_custo, 2),
            },
            "setores": setores_saida,
            "pessoas_chave": pessoas_chave,
        }
