"""Contratos, receita e margem real para Analytics.

Custos de folha/ponto continuam sendo valores monitorados. Margem somente e
calculada quando existe receita contratual cadastrada e vigente no periodo.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date, datetime
from typing import Any, cast

from nucleo.database import get_db
from nucleo.field_crypto import decrypt_decimal, decrypt_text
from nucleo.jornada import sql_divisor_da_hora, sql_extra_vai_para_o_banco
from servicos.ponto_service import valor_adicional_noturno

REVENUE_MODELS = {"mensal", "hora"}


def ensure_schema():
    db = get_db()
    required = {"analytics_clientes_receita", "analytics_contratos_receita"}
    existing = {
        row[0]
        for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    if not required.issubset(existing):
        raise RuntimeError(
            "Schema de lucratividade pendente. Execute as migracoes formais."
        )
    return db


def _bool(value: Any, default: bool = True) -> bool:
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() not in {"0", "false", "nao", "não", "inativo"}
    return bool(value)


def _money(value: Any, field: Any) -> float:
    try:
        parsed = round(float(value or 0), 2)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} deve ser numerico.") from exc
    if parsed < 0:
        raise ValueError(f"{field} nao pode ser negativo.")
    return parsed


def _iso_date(value: Any, field: Any, required: Any = False) -> str | None:
    raw = str(value or "").strip()
    if not raw:
        if required:
            raise ValueError(f"{field} e obrigatorio.")
        return None
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field} deve usar AAAA-MM-DD.") from exc


def _cliente_dict(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "nome": row["nome"],
        "codigo": row["codigo"] or "",
        "ativo": bool(row["ativo"]),
        "observacao": row["observacao"] or "",
        "criado_em": row["criado_em"],
        "atualizado_em": row["atualizado_em"],
    }


def listar_clientes(ativo: Any = None) -> list[dict[str, Any]]:
    ensure_schema()
    clauses: list[str] = []
    params: list[object] = []
    if ativo is not None:
        clauses.append("ativo=?")
        params.append(int(_bool(ativo)))
    sql = "SELECT * FROM analytics_clientes_receita"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY ativo DESC, nome COLLATE NOCASE"
    return [_cliente_dict(row) for row in get_db().execute(sql, params).fetchall()]


def obter_cliente(cliente_id: Any) -> dict[str, Any] | None:
    ensure_schema()
    row = (
        get_db()
        .execute(
            "SELECT * FROM analytics_clientes_receita WHERE id=?",
            (cliente_id,),
        )
        .fetchone()
    )
    return _cliente_dict(row) if row else None


def salvar_cliente(
    payload: Any, cliente_id: Any = None, usuario: Any = "system"
) -> dict[str, Any] | None:
    ensure_schema()
    if not isinstance(payload, dict):
        raise ValueError("Payload de cliente invalido.")
    payload = cast(dict[str, Any], payload)
    current = obter_cliente(cliente_id) if cliente_id else None
    if cliente_id and not current:
        raise LookupError("Cliente nao encontrado.")
    current_data = current or {}
    nome = str(payload.get("nome", current_data.get("nome", "")) or "").strip()
    if not nome:
        raise ValueError("nome e obrigatorio.")
    codigo = str(payload.get("codigo", current_data.get("codigo", "")) or "").strip()
    observacao = str(
        payload.get("observacao", current_data.get("observacao", "")) or ""
    ).strip()
    ativo = int(_bool(payload.get("ativo"), current_data.get("ativo", True)))
    now = datetime.now().isoformat(timespec="seconds")
    db = get_db()
    try:
        if cliente_id:
            db.execute(
                """
                UPDATE analytics_clientes_receita
                SET nome=?, codigo=?, observacao=?, ativo=?,
                    atualizado_por=?, atualizado_em=?
                WHERE id=?
                """,
                (nome, codigo, observacao, ativo, usuario, now, cliente_id),
            )
        else:
            cursor = db.execute(
                """
                INSERT INTO analytics_clientes_receita (
                    nome, codigo, observacao, ativo, criado_por,
                    criado_em, atualizado_por, atualizado_em
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (nome, codigo, observacao, ativo, usuario, now, usuario, now),
            )
            cliente_id = cursor.lastrowid
        db.commit()
    except Exception as exc:
        if "UNIQUE" in str(exc).upper():
            raise ValueError("Ja existe cliente com este codigo.") from exc
        raise
    return obter_cliente(cliente_id)


def desativar_cliente(
    cliente_id: Any, usuario: Any = "system"
) -> dict[str, Any] | None:
    ensure_schema()
    db = get_db()
    if not obter_cliente(cliente_id):
        raise LookupError("Cliente nao encontrado.")
    active_contracts = db.execute(
        "SELECT COUNT(*) FROM analytics_contratos_receita WHERE cliente_id=? AND ativo=1",
        (cliente_id,),
    ).fetchone()[0]
    if active_contracts:
        raise PermissionError(
            "Desative os contratos ativos antes de desativar o cliente."
        )
    db.execute(
        """
        UPDATE analytics_clientes_receita
        SET ativo=0, atualizado_por=?, atualizado_em=? WHERE id=?
        """,
        (usuario, datetime.now().isoformat(timespec="seconds"), cliente_id),
    )
    db.commit()
    return obter_cliente(cliente_id)


def _contrato_dict(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "cliente_id": row["cliente_id"],
        "cliente": row["cliente_nome"],
        "nome": row["nome"],
        "codigo": row["codigo"] or "",
        "vigencia_inicio": row["vigencia_inicio"],
        "vigencia_fim": row["vigencia_fim"],
        "modelo_receita": row["modelo_receita"],
        "receita_mensal": round(float(row["receita_mensal"] or 0), 2),
        "valor_hora": round(float(row["valor_hora"] or 0), 2),
        "horas_vendidas": round(float(row["horas_vendidas"] or 0), 2),
        "centro_custo": row["centro_custo"] or "",
        "departamento": row["departamento"] or "",
        "escopo": row["departamento"] or "Toda a empresa",
        "ativo": bool(row["ativo"]),
        "observacao": row["observacao"] or "",
        "criado_em": row["criado_em"],
        "atualizado_em": row["atualizado_em"],
    }


def _contract_select() -> str:
    return """
        SELECT c.*, cli.nome AS cliente_nome
        FROM analytics_contratos_receita c
        JOIN analytics_clientes_receita cli ON cli.id=c.cliente_id
    """


def listar_contratos(
    ativo: Any = None,
    cliente_id: Any = None,
    departamento: Any = None,
    mes: Any = None,
    ano: Any = None,
) -> list[dict[str, Any]]:
    ensure_schema()
    clauses: list[str] = []
    params: list[object] = []
    if ativo is not None:
        clauses.append("c.ativo=?")
        params.append(int(_bool(ativo)))
    if cliente_id:
        clauses.append("c.cliente_id=?")
        params.append(int(cliente_id))
    if departamento:
        clauses.append("(c.departamento=? OR trim(c.departamento)='')")
        params.append(str(departamento).strip())
    if mes and ano:
        start = f"{int(ano):04d}-{int(mes):02d}-01"
        end = f"{int(ano):04d}-{int(mes):02d}-{monthrange(int(ano), int(mes))[1]:02d}"
        clauses.extend(
            [
                "date(c.vigencia_inicio) <= date(?)",
                "(c.vigencia_fim IS NULL OR trim(c.vigencia_fim)='' OR date(c.vigencia_fim) >= date(?))",
            ]
        )
        params.extend([end, start])
    sql = _contract_select()
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY c.ativo DESC, cli.nome COLLATE NOCASE, c.nome COLLATE NOCASE"
    return [_contrato_dict(row) for row in get_db().execute(sql, params).fetchall()]


def obter_contrato(contrato_id: Any) -> dict[str, Any] | None:
    ensure_schema()
    row = (
        get_db()
        .execute(
            _contract_select() + " WHERE c.id=?",
            (contrato_id,),
        )
        .fetchone()
    )
    return _contrato_dict(row) if row else None


def salvar_contrato(
    payload: Any, contrato_id: Any = None, usuario: Any = "system"
) -> dict[str, Any] | None:
    ensure_schema()
    if not isinstance(payload, dict):
        raise ValueError("Payload de contrato invalido.")
    payload = cast(dict[str, Any], payload)
    current = obter_contrato(contrato_id) if contrato_id else None
    if contrato_id and not current:
        raise LookupError("Contrato nao encontrado.")
    current_data = current or {}

    def value(name: str, default: Any = None) -> Any:
        return payload.get(name, current_data.get(name, default))

    try:
        cliente_id = int(value("cliente_id") or 0)
    except (TypeError, ValueError) as exc:
        raise ValueError("cliente_id invalido.") from exc
    cliente = obter_cliente(cliente_id)
    if not cliente:
        raise ValueError("Cliente informado nao existe.")
    nome = str(value("nome", "") or "").strip()
    if not nome:
        raise ValueError("nome e obrigatorio.")
    codigo = str(value("codigo", "") or "").strip()
    inicio = _iso_date(value("vigencia_inicio"), "vigencia_inicio", required=True)
    fim = _iso_date(value("vigencia_fim"), "vigencia_fim")
    if fim and fim < inicio:
        raise ValueError("vigencia_fim nao pode ser anterior a vigencia_inicio.")
    modelo = str(value("modelo_receita", "mensal") or "mensal").strip().lower()
    if modelo not in REVENUE_MODELS:
        raise ValueError("modelo_receita deve ser 'mensal' ou 'hora'.")
    receita_mensal = _money(value("receita_mensal", 0), "receita_mensal")
    valor_hora = _money(value("valor_hora", 0), "valor_hora")
    horas_vendidas = _money(value("horas_vendidas", 0), "horas_vendidas")
    if modelo == "mensal" and receita_mensal <= 0:
        raise ValueError("Contrato mensal exige receita_mensal maior que zero.")
    if modelo == "hora" and (valor_hora <= 0 or horas_vendidas <= 0):
        raise ValueError(
            "Contrato por hora exige valor_hora e horas_vendidas maiores que zero."
        )
    centro_custo = str(value("centro_custo", "") or "").strip()
    departamento = str(value("departamento", "") or "").strip()
    observacao = str(value("observacao", "") or "").strip()
    ativo = int(_bool(payload.get("ativo"), current_data.get("ativo", True)))
    if ativo and not cliente["ativo"]:
        raise ValueError("Ative o cliente antes de ativar o contrato.")
    now = datetime.now().isoformat(timespec="seconds")
    db = get_db()
    values = (
        cliente_id,
        nome,
        codigo,
        inicio,
        fim,
        modelo,
        receita_mensal,
        valor_hora,
        horas_vendidas,
        centro_custo,
        departamento,
        ativo,
        observacao,
    )
    try:
        if contrato_id:
            db.execute(
                """
                UPDATE analytics_contratos_receita
                SET cliente_id=?, nome=?, codigo=?, vigencia_inicio=?, vigencia_fim=?,
                    modelo_receita=?, receita_mensal=?, valor_hora=?, horas_vendidas=?,
                    centro_custo=?, departamento=?, ativo=?, observacao=?,
                    atualizado_por=?, atualizado_em=?
                WHERE id=?
                """,
                (*values, usuario, now, contrato_id),
            )
        else:
            cursor = db.execute(
                """
                INSERT INTO analytics_contratos_receita (
                    cliente_id, nome, codigo, vigencia_inicio, vigencia_fim,
                    modelo_receita, receita_mensal, valor_hora, horas_vendidas,
                    centro_custo, departamento, ativo, observacao,
                    criado_por, criado_em, atualizado_por, atualizado_em
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*values, usuario, now, usuario, now),
            )
            contrato_id = cursor.lastrowid
        db.commit()
    except Exception as exc:
        if "UNIQUE" in str(exc).upper():
            raise ValueError("Ja existe contrato com este codigo.") from exc
        raise
    return obter_contrato(contrato_id)


def desativar_contrato(
    contrato_id: Any, usuario: Any = "system"
) -> dict[str, Any] | None:
    ensure_schema()
    if not obter_contrato(contrato_id):
        raise LookupError("Contrato nao encontrado.")
    db = get_db()
    db.execute(
        """
        UPDATE analytics_contratos_receita
        SET ativo=0, atualizado_por=?, atualizado_em=? WHERE id=?
        """,
        (usuario, datetime.now().isoformat(timespec="seconds"), contrato_id),
    )
    db.commit()
    return obter_contrato(contrato_id)


def _valor_hora(row: Any) -> float:
    if str(row["tipo_pagamento"] or "").lower() == "mensal":
        carga = float(row["carga_horaria_mensal"] or 220)
        return decrypt_decimal(row["salario_mensal"]) / carga if carga else 0
    return decrypt_decimal(row["valor_hora"])


def _itens_custo(
    mes: Any, ano: Any, filters: Any = None
) -> list[dict[str, Any]]:
    filters = cast(dict[str, Any], filters or {})
    clauses: list[str] = ["f.ativo=1"]
    params: list[object] = [mes, ano]
    if filters.get("funcionario_id"):
        clauses.append("f.id=?")
        params.append(filters["funcionario_id"])
    if filters.get("departamento"):
        clauses.append("f.departamento=?")
        params.append(filters["departamento"])
    if filters.get("turno"):
        clauses.append("""
            EXISTS (
                SELECT 1 FROM fato_ponto_dia fp_scope
                WHERE fp_scope.funcionario_id=f.id
                  AND fp_scope.mes=? AND fp_scope.ano=? AND fp_scope.turno=?
            )
            """)
        params.extend([mes, ano, filters["turno"]])
    # O custo usa a hora do cadastro; o fator leva cada dia ao divisor legal da data.
    carga = "COALESCE(NULLIF(f.carga_horaria_mensal, 0), 220)"
    fator = f"({carga} * 1.0 / {sql_divisor_da_hora('f', 'rp.data')})"
    fator_extra = f"(CASE WHEN {sql_extra_vai_para_o_banco('f', 'rp.data')} THEN 0 ELSE {fator} END)"
    domingo = sql_extra_vai_para_o_banco("f", "rp.data", domingo=True)
    fator_domingo = f"(CASE WHEN {domingo} THEN 0 ELSE {fator} END)"
    rows = (
        get_db()
        .execute(
            f"""
        SELECT f.id, f.nome, f.departamento, f.tipo_pagamento, f.valor_hora,
               f.salario_mensal, f.carga_horaria_mensal,
               f.cnpj_terceirizado_hash,
               COUNT(rp.id) AS dias,
               SUM(COALESCE(rp.total_horas, 0)) AS horas,
               SUM(COALESCE(rp.horas_extras, 0)) AS extras_50,
               SUM(COALESCE(rp.horas_extras, 0) * {fator_extra}) AS extras_50_custo,
               SUM(COALESCE(rp.horas_extras_100, 0)) AS extras_100,
               SUM(COALESCE(rp.horas_extras_100, 0) * {fator_domingo}) AS extras_100_custo,
               SUM(CASE WHEN f.tipo_pagamento='mensal'
                         AND COALESCE(f.cnpj_terceirizado_hash, '')=''
                        THEN COALESCE(rp.adicional_noturno_min, 0) * {fator} ELSE 0 END) AS noturno_min,
               SUM(CASE WHEN f.tipo_pagamento='mensal'
                         AND rp.id IS NOT NULL
                         AND COALESCE(rp.total_horas, 0) <= 0
                        THEN 1 ELSE 0 END) AS faltas
        FROM funcionarios f
        LEFT JOIN registros_ponto rp
          ON rp.funcionario_id=f.id
         AND CAST(strftime('%m', rp.data) AS INTEGER)=?
         AND CAST(strftime('%Y', rp.data) AS INTEGER)=?
        WHERE {' AND '.join(clauses)}
        GROUP BY f.id
        ORDER BY f.departamento, ordem_nome(f.nome)
        """,
            params,
        )
        .fetchall()
    )
    vale_rows = (
        get_db()
        .execute(
            "SELECT funcionario_id, valor FROM vales WHERE mes_desconto=? AND ano_desconto=?",
            (mes, ano),
        )
        .fetchall()
    )
    vales: dict[int, float] = {}
    for row in vale_rows:
        try:
            amount = decrypt_decimal(row["valor"])
        except Exception:
            amount = float(row["valor"] or 0)
        vales[row["funcionario_id"]] = vales.get(row["funcionario_id"], 0) + amount

    items: list[dict[str, Any]] = []
    for row in rows:
        hours = float(row["horas"] or 0)
        extra_50 = float(row["extras_50"] or 0)
        extra_100 = float(row["extras_100"] or 0)
        hourly_cost = _valor_hora(row)
        monthly = str(row["tipo_pagamento"] or "").lower() == "mensal"
        is_pj = bool(str(row["cnpj_terceirizado_hash"] or "").strip())
        if monthly:
            base_cost = (
                decrypt_decimal(row["salario_mensal"])
                + float(row["extras_50_custo"] or 0) * hourly_cost * 1.5
                + float(row["extras_100_custo"] or 0) * hourly_cost * 2
            )
            category = "PJ mensal" if is_pj else "CLT"
        else:
            base_cost = hours * decrypt_decimal(row["valor_hora"])
            category = "PJ/Horista" if is_pj else "Horista"
        base_cost += valor_adicional_noturno(
            row["noturno_min"],
            hourly_cost if monthly else decrypt_decimal(row["valor_hora"]),
        )
        advance = round(vales.get(row["id"], 0), 2)
        # Vale e adiantamento de pagamento, nao custo adicional. Ele permanece
        # visivel para conciliacao, sem duplicar o custo da remuneracao.
        total_cost = round(base_cost, 2)
        items.append(
            {
                "funcionario_id": row["id"],
                "nome": decrypt_text(row["nome"]),
                "departamento": row["departamento"] or "Sem setor",
                "categoria": category,
                "horas": round(hours, 2),
                "extras": round(extra_50 + extra_100, 2) if monthly else 0,
                "faltas": row["faltas"] or 0,
                "vales": advance,
                "custo_total": total_cost,
                "custo_hora_real": round(total_cost / hours, 2) if hours else 0,
                "eficiencia_referencia": (
                    round(
                        max(
                            0,
                            min(100, hours / max(1, float(row["dias"] or 0) * 8) * 100),
                        ),
                        2,
                    )
                    if monthly and row["dias"]
                    else 0 if monthly else None
                ),
                "eficiencia_aplicavel": monthly,
                "margem_indicativa": None,
                "margem_disponivel": False,
            }
        )
    return items


def _vigency_factor(contract: dict[str, Any], mes: Any, ano: Any) -> float:
    month_start = date(int(ano), int(mes), 1)
    month_end = date(int(ano), int(mes), monthrange(int(ano), int(mes))[1])
    start = max(month_start, date.fromisoformat(contract["vigencia_inicio"]))
    end = min(
        month_end,
        (
            date.fromisoformat(contract["vigencia_fim"])
            if contract.get("vigencia_fim")
            else month_end
        ),
    )
    active_days = max(0, (end - start).days + 1)
    return active_days / month_end.day


def _contract_revenue(contract: dict[str, Any], mes: Any, ano: Any) -> float:
    factor = _vigency_factor(contract, mes, ano)
    if contract["modelo_receita"] == "mensal":
        return round(contract["receita_mensal"] * factor, 2)
    return round(contract["valor_hora"] * contract["horas_vendidas"] * factor, 2)


def calcular_painel_lucratividade(
    mes: Any, ano: Any, filters: Any = None
) -> dict[str, Any]:
    ensure_schema()
    filters = cast(dict[str, Any], filters or {})
    items = _itens_custo(mes, ano, filters)
    scope_department = filters.get("departamento")
    if filters.get("funcionario_id") and not scope_department:
        row = (
            get_db()
            .execute(
                "SELECT departamento FROM funcionarios WHERE id=?",
                (filters["funcionario_id"],),
            )
            .fetchone()
        )
        scope_department = row[0] if row else None
    contracts = listar_contratos(
        ativo=True,
        departamento=scope_department,
        mes=mes,
        ano=ano,
    )
    for contract in contracts:
        factor = _vigency_factor(contract, mes, ano)
        contract.update(
            {
                "fator_vigencia": round(factor, 4),
                "horas_vendidas_periodo": round(contract["horas_vendidas"] * factor, 2),
                "receita": _contract_revenue(contract, mes, ano),
                "custo_monitorado": 0.0,
                "horas_realizadas": 0.0,
            }
        )

    by_department: dict[str, list[dict[str, Any]]] = {}
    general: list[dict[str, Any]] = []
    for contract in contracts:
        if contract["departamento"]:
            by_department.setdefault(contract["departamento"], []).append(contract)
        else:
            general.append(contract)

    unallocated_cost = 0.0
    unallocated_hours = 0.0
    for item in items:
        candidates = by_department.get(item["departamento"]) or general
        if not candidates:
            unallocated_cost += item["custo_total"]
            unallocated_hours += item["horas"]
            continue
        weights = [max(0.0, contract["receita"]) for contract in candidates]
        weight_total = sum(weights)
        if not weight_total:
            weights = [max(0.0, contract["horas_vendidas"]) for contract in candidates]
            weight_total = sum(weights)
        if not weight_total:
            weights = [1.0 for _ in candidates]
            weight_total = len(candidates)
        for contract, weight in zip(candidates, weights, strict=False):
            ratio = weight / weight_total
            contract["custo_monitorado"] += item["custo_total"] * ratio
            contract["horas_realizadas"] += item["horas"] * ratio

    for contract in contracts:
        revenue = round(contract["receita"], 2)
        cost = round(contract["custo_monitorado"], 2)
        actual_hours = round(contract["horas_realizadas"], 2)
        margin = round(revenue - cost, 2) if revenue > 0 else None
        margin_percent = round(margin / revenue * 100, 2) if revenue > 0 else None
        sold_hours = float(contract["horas_vendidas_periodo"] or 0)
        contract.update(
            {
                "custo_monitorado": cost,
                "horas_realizadas": actual_hours,
                "margem_valor": margin,
                "margem_percentual": margin_percent,
                "margem_disponivel": revenue > 0,
                "cobertura_horas_percentual": (
                    round(actual_hours / sold_hours * 100, 2) if sold_hours else None
                ),
                "ponto_equilibrio_receita": cost,
                "ponto_equilibrio_horas": (
                    round(cost / contract["valor_hora"], 2)
                    if contract["valor_hora"]
                    else None
                ),
                "status_financeiro": (
                    "sem_receita"
                    if revenue <= 0
                    else "positivo" if margin is not None and margin >= 0 else "negativo"
                ),
            }
        )

    total_cost = round(sum(item["custo_total"] for item in items), 2)
    total_hours = round(sum(item["horas"] for item in items), 2)
    total_advances = round(sum(item["vales"] for item in items), 2)
    total_revenue = round(sum(contract["receita"] for contract in contracts), 2)
    allocated_cost = round(total_cost - unallocated_cost, 2)
    total_margin = round(total_revenue - total_cost, 2) if total_revenue > 0 else None
    sold_hours = round(
        sum(contract["horas_vendidas_periodo"] for contract in contracts), 2
    )
    average_sale_rate = round(total_revenue / sold_hours, 2) if sold_hours else None
    revenue_available = total_revenue > 0
    warnings: list[str] = []
    if not contracts:
        warnings.append(
            "Nenhum contrato de receita vigente foi cadastrado para o periodo."
        )
    if contracts and not revenue_available:
        warnings.append(
            "Existem contratos vigentes, mas nenhum possui receita calculavel."
        )
    if unallocated_cost > 0:
        warnings.append(
            f"R$ {unallocated_cost:.2f} de custo monitorado nao possui contrato aplicavel."
        )
    if not revenue_available:
        warnings.append(
            "Margem e ponto de equilibrio em horas permanecem indisponiveis ate cadastrar receita."
        )

    for item in items:
        item["mensagem_receita"] = "Margem calculada por contrato, nao por funcionario."

    return {
        "periodo": {"mes": mes, "ano": ano, "label": f"{mes:02d}/{ano}"},
        "receita_disponivel": revenue_available,
        "avisos": warnings,
        "resumo": {
            # Chaves historicas preservadas com semantica explicita de custo monitorado.
            "custo_total": total_cost,
            "horas_total": total_hours,
            "vales_total": total_advances,
            "custo_hora_medio": (
                round(total_cost / total_hours, 2) if total_hours else 0
            ),
            "receita_total": total_revenue,
            "margem_valor": total_margin,
            "margem_percentual": (
                round(total_margin / total_revenue * 100, 2)
                if total_margin is not None and revenue_available
                else None
            ),
            "contratos_ativos": len(contracts),
            "contratos_com_receita": sum(
                1 for contract in contracts if contract["receita"] > 0
            ),
            "contratos_sem_receita": sum(
                1 for contract in contracts if contract["receita"] <= 0
            ),
            "custo_alocado": allocated_cost,
            "custo_sem_contrato": round(unallocated_cost, 2),
            "cobertura_custos_percentual": (
                round(allocated_cost / total_cost * 100, 2) if total_cost else 0
            ),
            "cobertura_horas_percentual": (
                round((total_hours - unallocated_hours) / total_hours * 100, 2)
                if total_hours
                else 0
            ),
            "ponto_equilibrio_receita": total_cost,
            "ponto_equilibrio_horas": (
                round(total_cost / average_sale_rate, 2) if average_sale_rate else None
            ),
            "valor_venda_hora_medio": average_sale_rate,
        },
        "contratos": contracts,
        "clientes": listar_clientes(ativo=True),
        "itens": items,
    }
