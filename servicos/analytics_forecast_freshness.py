"""Confiabilidade de previsoes e frescor dos dados de Analytics.

O modulo mantem o contrato historico dos dashboards e acrescenta metadados
auditaveis: snapshots, avaliacao previsto x realizado, premissas de cenarios e
estado real da sincronizacao entre a operacao e as tabelas analiticas.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from typing import Any, cast

from nucleo.database import get_db

DEFAULT_SCENARIOS: tuple[dict[str, Any], ...] = (
    {
        "chave": "conservador",
        "nome": "Conservador",
        "fator_absenteismo": 0.90,
        "fator_custo": 0.90,
        "fator_custo_ampliado": 0.90,
        "descricao": "Melhora de controle operacional e menor pressao de custos.",
    },
    {
        "chave": "provavel",
        "nome": "Provavel",
        "fator_absenteismo": 1.00,
        "fator_custo": 1.00,
        "fator_custo_ampliado": 1.00,
        "descricao": "Mantem a tendencia calculada pelo historico recente e sazonalidade.",
    },
    {
        "chave": "agressivo",
        "nome": "Agressivo",
        "fator_absenteismo": 1.18,
        "fator_custo": 1.18,
        "fator_custo_ampliado": 1.18,
        "descricao": "Pressupoe aumento de faltas, horas extras e risco no fechamento.",
    },
)


def ensure_schema():
    db = get_db()
    required = {
        "analytics_forecast_snapshots",
        "analytics_scenario_assumptions",
        "analytics_sync_state",
    }
    existing = {
        row[0]
        for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    if not required.issubset(existing):
        raise RuntimeError("Schema de forecast pendente. Execute as migracoes formais.")
    return db


def _json_dumps(value: Any):
    return json.dumps(
        value or {}, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


def _scope(filters: Any=None):
    filters_json = _json_dumps(filters or {})
    return hashlib.sha256(filters_json.encode("utf-8")).hexdigest()[:24], filters_json


def _safe_json(value: Any, fallback: Any):
    try:
        parsed = json.loads(value or "")
        return parsed if isinstance(parsed, type(fallback)) else fallback
    except (TypeError, ValueError, json.JSONDecodeError):
        return fallback


def _iso_to_datetime(value: Any):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(
            tzinfo=None
        )
    except (TypeError, ValueError):
        return None


def listar_premissas_cenarios() -> list[dict[str, Any]]:
    ensure_schema()
    rows = get_db().execute("""
        SELECT chave, nome, fator_absenteismo, fator_custo,
               fator_custo_ampliado, descricao, ativo,
               atualizado_por, atualizado_em
        FROM analytics_scenario_assumptions
        ORDER BY CASE chave
            WHEN 'conservador' THEN 1
            WHEN 'provavel' THEN 2
            WHEN 'agressivo' THEN 3
            ELSE 4 END, nome
        """).fetchall()
    return [
        {
            **dict(row),
            "ativo": bool(row["ativo"]),
            "fator": float(row["fator_custo"] or 1),
        }
        for row in rows
    ]


def _scenario_factor(
    db: Any, name: str, item: dict[str, Any], key: str, shared_factor: Any
) -> float:
    raw = item.get(name, shared_factor)
    if raw is None:
        current = db.execute(
            f"SELECT {name} FROM analytics_scenario_assumptions WHERE chave=?",
            (key,),
        ).fetchone()
        return float(current[0])
    value = float(raw)
    if not 0.5 <= value <= 2.0:
        raise ValueError(f"{name} deve estar entre 0.5 e 2.0.")
    return value


def salvar_premissas_cenarios(
    payload: Any, usuario: Any = "system"
) -> list[dict[str, Any]]:
    ensure_schema()
    scenarios = (
        cast(dict[str, Any], payload).get("cenarios")
        if isinstance(payload, dict)
        else payload
    )
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError("Informe ao menos um cenario em 'cenarios'.")

    db = get_db()
    now = datetime.now().isoformat(timespec="seconds")
    valid_keys = {
        row["chave"]
        for row in db.execute(
            "SELECT chave FROM analytics_scenario_assumptions"
        ).fetchall()
    }
    for raw_item in cast(list[Any], scenarios):
        if not isinstance(raw_item, dict):
            raise ValueError("Cada cenario deve ser um objeto.")
        item = cast(dict[str, Any], raw_item)
        key = str(item.get("chave") or "").strip().lower()
        if key not in valid_keys:
            raise ValueError(f"Cenario desconhecido: {key or 'sem chave'}.")
        shared_factor = item.get("fator")

        db.execute(
            """
            UPDATE analytics_scenario_assumptions
            SET nome=COALESCE(NULLIF(?, ''), nome),
                fator_absenteismo=?, fator_custo=?, fator_custo_ampliado=?,
                descricao=COALESCE(?, descricao), ativo=COALESCE(?, ativo),
                atualizado_por=?, atualizado_em=?
            WHERE chave=?
            """,
            (
                str(item.get("nome") or "").strip(),
                _scenario_factor(db, "fator_absenteismo", item, key, shared_factor),
                _scenario_factor(db, "fator_custo", item, key, shared_factor),
                _scenario_factor(db, "fator_custo_ampliado", item, key, shared_factor),
                item.get("descricao"),
                int(bool(item["ativo"])) if "ativo" in item else None,
                usuario,
                now,
                key,
            ),
        )
    db.commit()
    return listar_premissas_cenarios()


def _forecast_one_step(
    history: list[dict[str, Any]], index: int, metric: str
) -> float:
    base = history[max(0, index - 3) : index]
    if not base:
        return 0.0
    values = [float(item.get(metric) or 0) for item in base]
    average = sum(values) / len(values)
    trend = (values[-1] - values[0]) / max(1, len(values) - 1)
    return max(0.0, average + trend)


def _metric_validation(
    history: list[dict[str, Any]], metric: str
) -> dict[str, Any]:
    errors: list[float] = []
    percentage_errors: list[float] = []
    for index in range(2, len(history)):
        predicted = _forecast_one_step(history, index, metric)
        actual = float(history[index].get(metric) or 0)
        error = abs(predicted - actual)
        errors.append(error)
        if actual:
            percentage_errors.append(error / abs(actual) * 100)
    return {
        "amostras": len(errors),
        "mae": round(sum(errors) / len(errors), 2) if errors else None,
        "mape": (
            round(sum(percentage_errors) / len(percentage_errors), 2)
            if percentage_errors
            else None
        ),
    }


def _confidence(months: Any, validations: Any) -> dict[str, Any]:
    sample_count = max((item["amostras"] for item in validations.values()), default=0)
    mapes = [item["mape"] for item in validations.values() if item["mape"] is not None]
    average_mape = sum(mapes) / len(mapes) if mapes else None
    data_score = min(60.0, months / 12 * 60)
    validation_score = min(20.0, sample_count / 6 * 20)
    accuracy_score = (
        0.0 if average_mape is None else max(0.0, 20 - min(20, average_mape * 0.4))
    )
    score = round(data_score + validation_score + accuracy_score, 1)
    level = "alta" if score >= 75 else "media" if score >= 50 else "baixa"
    return {
        "score": score,
        "nivel": level,
        "meses_historico": months,
        "amostras_validacao": sample_count,
        "mape_medio": round(average_mape, 2) if average_mape is not None else None,
        "explicacao": (
            "Historico e validacao suficientes para apoiar a decisao."
            if level == "alta"
            else (
                "Use junto com revisao gerencial; a base ainda e moderada."
                if level == "media"
                else "Pouco historico ou erro elevado; trate como estimativa preliminar."
            )
        ),
    }


def _range(predicted: Any, validation: Any, confidence_level: Any):
    mae = validation.get("mae")
    fallback_factor = (
        0.12
        if confidence_level == "alta"
        else 0.20 if confidence_level == "media" else 0.30
    )
    margin = max(float(mae or 0), abs(float(predicted or 0)) * fallback_factor)
    return {
        "minimo": round(max(0.0, float(predicted or 0) - margin), 2),
        "provavel": round(float(predicted or 0), 2),
        "maximo": round(float(predicted or 0) + margin, 2),
        "margem": round(margin, 2),
    }


def _actual_error(predicted: Any, actual: Any):
    error = abs(float(predicted or 0) - float(actual or 0))
    percentage = (error / abs(float(actual)) * 100) if actual not in (None, 0) else None
    return round(error, 2), round(percentage, 2) if percentage is not None else None


def avaliar_snapshots_pendentes(consolidated_loader: Any):
    ensure_schema()
    db = get_db()
    today_key = date.today().year * 100 + date.today().month
    rows = db.execute(
        """
        SELECT * FROM analytics_forecast_snapshots
        WHERE avaliado_em IS NULL AND (alvo_ano * 100 + alvo_mes) < ?
        ORDER BY alvo_ano, alvo_mes, id
        """,
        (today_key,),
    ).fetchall()
    evaluated = 0
    for row in rows:
        filters = _safe_json(row["filters_json"], {})
        history = consolidated_loader(
            referencia_mes=row["alvo_mes"],
            referencia_ano=row["alvo_ano"],
            limite_meses=1,
            filters=filters,
        )
        actual = next(
            (
                item
                for item in history
                if item.get("mes") == row["alvo_mes"]
                and item.get("ano") == row["alvo_ano"]
            ),
            None,
        )
        if not actual:
            continue
        values = (
            float(actual.get("absenteismo") or 0),
            float(actual.get("custo_total") or 0),
            float(actual.get("custo_total_ampliado") or 0),
        )
        errors = (
            _actual_error(row["absenteismo_previsto"], values[0]),
            _actual_error(row["custo_previsto"], values[1]),
            _actual_error(row["custo_ampliado_previsto"], values[2]),
        )
        db.execute(
            """
            UPDATE analytics_forecast_snapshots
            SET absenteismo_realizado=?, custo_realizado=?,
                custo_ampliado_realizado=?, erro_absenteismo=?, erro_custo=?,
                erro_custo_ampliado=?, erro_percentual_absenteismo=?,
                erro_percentual_custo=?, erro_percentual_custo_ampliado=?,
                avaliado_em=?
            WHERE id=?
            """,
            (
                *values,
                errors[0][0],
                errors[1][0],
                errors[2][0],
                errors[0][1],
                errors[1][1],
                errors[2][1],
                datetime.now().isoformat(timespec="seconds"),
                row["id"],
            ),
        )
        evaluated += 1
    if evaluated:
        db.commit()
    return evaluated


def _snapshot_metrics(scope_key: Any) -> dict[str, Any]:
    rows = (
        get_db()
        .execute(
            """
        SELECT * FROM analytics_forecast_snapshots
        WHERE scope_key=? AND avaliado_em IS NOT NULL
        ORDER BY alvo_ano DESC, alvo_mes DESC, gerado_em DESC
        LIMIT 24
        """,
            (scope_key,),
        )
        .fetchall()
    )

    def aggregate(error_field: Any, percentage_field: Any) -> dict[str, float | int | None]:
        errors = [
            float(row[error_field]) for row in rows if row[error_field] is not None
        ]
        percentages = [
            float(row[percentage_field])
            for row in rows
            if row[percentage_field] is not None
        ]
        return {
            "mae": round(sum(errors) / len(errors), 2) if errors else None,
            "mape": (
                round(sum(percentages) / len(percentages), 2) if percentages else None
            ),
            "amostras": len(errors),
        }

    return {
        "snapshots_avaliados": len(rows),
        "absenteismo": aggregate("erro_absenteismo", "erro_percentual_absenteismo"),
        "custo": aggregate("erro_custo", "erro_percentual_custo"),
        "custo_ampliado": aggregate(
            "erro_custo_ampliado", "erro_percentual_custo_ampliado"
        ),
    }


def listar_snapshots(filters: Any = None, limite: Any = 24) -> list[dict[str, Any]]:
    ensure_schema()
    scope_key, _ = _scope(filters)
    rows = (
        get_db()
        .execute(
            """
        SELECT * FROM analytics_forecast_snapshots
        WHERE scope_key=?
        ORDER BY alvo_ano DESC, alvo_mes DESC, gerado_em DESC
        LIMIT ?
        """,
            (scope_key, max(1, min(int(limite or 24), 100))),
        )
        .fetchall()
    )
    return [
        {
            "id": row["id"],
            "periodo_alvo": f"{row['alvo_ano']}-{row['alvo_mes']:02d}",
            "gerado_em": row["gerado_em"],
            "metodo": row["metodo"],
            "meses_historico": row["meses_historico"],
            "confianca": {
                "score": row["confianca_score"],
                "nivel": row["confianca_nivel"],
            },
            "previsto": {
                "absenteismo": row["absenteismo_previsto"],
                "custo": row["custo_previsto"],
                "custo_ampliado": row["custo_ampliado_previsto"],
            },
            "realizado": {
                "absenteismo": row["absenteismo_realizado"],
                "custo": row["custo_realizado"],
                "custo_ampliado": row["custo_ampliado_realizado"],
            },
            "erro_absoluto": {
                "absenteismo": row["erro_absenteismo"],
                "custo": row["erro_custo"],
                "custo_ampliado": row["erro_custo_ampliado"],
            },
            "erro_percentual": {
                "absenteismo": row["erro_percentual_absenteismo"],
                "custo": row["erro_percentual_custo"],
                "custo_ampliado": row["erro_percentual_custo_ampliado"],
            },
            "faixas": _safe_json(row["faixas_json"], {}),
            "premissas": _safe_json(row["premissas_json"], {}),
            "avaliado_em": row["avaliado_em"],
            "status": "avaliado" if row["avaliado_em"] else "aguardando_realizado",
        }
        for row in rows
    ]


def registrar_snapshot(forecast: Any, mes: Any, ano: Any, filters: Any=None):
    ensure_schema()
    current_key = date.today().year * 100 + date.today().month
    target_key = int(ano) * 100 + int(mes)
    if target_key < current_key or not forecast.get("dados_suficientes"):
        return None
    scope_key, filters_json = _scope(filters)
    now = datetime.now()
    db = get_db()
    db.execute(
        """
        INSERT INTO analytics_forecast_snapshots (
            referencia_mes, referencia_ano, alvo_mes, alvo_ano, scope_key,
            filters_json, metodo, gerado_em, gerado_data, meses_historico,
            confianca_score, confianca_nivel, absenteismo_previsto,
            custo_previsto, custo_ampliado_previsto, faixas_json, premissas_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(alvo_ano, alvo_mes, scope_key, gerado_data) DO UPDATE SET
            referencia_mes=excluded.referencia_mes,
            referencia_ano=excluded.referencia_ano,
            metodo=excluded.metodo,
            gerado_em=excluded.gerado_em,
            meses_historico=excluded.meses_historico,
            confianca_score=excluded.confianca_score,
            confianca_nivel=excluded.confianca_nivel,
            absenteismo_previsto=excluded.absenteismo_previsto,
            custo_previsto=excluded.custo_previsto,
            custo_ampliado_previsto=excluded.custo_ampliado_previsto,
            faixas_json=excluded.faixas_json,
            premissas_json=excluded.premissas_json
        """,
        (
            mes,
            ano,
            mes,
            ano,
            scope_key,
            filters_json,
            forecast.get("metodo", "media_ponderada"),
            now.isoformat(timespec="seconds"),
            now.date().isoformat(),
            forecast.get("meses_historico", 0),
            forecast.get("confianca", {}).get("score", 0),
            forecast.get("confianca", {}).get("nivel", "baixa"),
            forecast.get("forecast_absenteismo", 0),
            forecast.get("forecast_custo_total", 0),
            forecast.get(
                "forecast_custo_total_ampliado", forecast.get("forecast_custo_total", 0)
            ),
            _json_dumps(forecast.get("faixas")),
            _json_dumps({"cenarios": listar_premissas_cenarios()}),
        ),
    )
    db.commit()
    return db.execute(
        """
        SELECT id FROM analytics_forecast_snapshots
        WHERE alvo_ano=? AND alvo_mes=? AND scope_key=? AND gerado_data=?
        """,
        (ano, mes, scope_key, now.date().isoformat()),
    ).fetchone()[0]


def enriquecer_forecast(forecast: Any, mes: Any, ano: Any, filters: Any, consolidated_loader: Any, persist: Any=True):
    result = dict(forecast or {})
    history = list(result.get("historico") or [])
    validations = {
        "absenteismo": _metric_validation(history, "absenteismo"),
        "custo": _metric_validation(history, "custo_total"),
        "custo_ampliado": _metric_validation(history, "custo_total_ampliado"),
    }
    confidence = _confidence(len(history), validations)
    ranges = {
        "absenteismo": _range(
            result.get("forecast_absenteismo", 0),
            validations["absenteismo"],
            confidence["nivel"],
        ),
        "custo": _range(
            result.get("forecast_custo_total", 0),
            validations["custo"],
            confidence["nivel"],
        ),
        "custo_ampliado": _range(
            result.get(
                "forecast_custo_total_ampliado", result.get("forecast_custo_total", 0)
            ),
            validations["custo_ampliado"],
            confidence["nivel"],
        ),
    }
    scope_key, _ = _scope(filters)
    avaliar_snapshots_pendentes(consolidated_loader)
    result.update(
        {
            "meses_historico": len(history),
            "validacao_historica": validations,
            "confianca": confidence,
            "faixas": ranges,
            "desempenho_snapshots": _snapshot_metrics(scope_key),
        }
    )
    if persist:
        result["snapshot_id"] = registrar_snapshot(result, mes, ano, filters)
    return result


def registrar_inicio_sincronizacao(origem: Any="analytics_service"):
    ensure_schema()
    now = datetime.now().isoformat(timespec="seconds")
    db = get_db()
    db.execute(
        """
        UPDATE analytics_sync_state
        SET status='executando', iniciado_em=?, origem=?, ultimo_erro=NULL
        WHERE id=1
        """,
        (now, origem),
    )
    db.commit()
    return now


def _source_state() -> dict[str, dict[str, Any]]:
    db = get_db()
    operational = db.execute("""
        SELECT COUNT(*) AS total, MAX(data) AS ultima_data,
               MAX(NULLIF(integridade_atualizada_em, '')) AS ultima_alteracao
        FROM registros_ponto
        """).fetchone()
    facts = db.execute("""
        SELECT COUNT(*) AS total, MAX(data_registro) AS ultima_data,
               MAX(data_criacao) AS ultima_criacao
        FROM fato_ponto_dia
        """).fetchone()
    return {
        "operacional": {
            "registros": int(operational["total"] or 0),
            "ultimo_registro": operational["ultima_data"],
            "ultima_alteracao": operational["ultima_alteracao"],
        },
        "analitico": {
            "fatos": int(facts["total"] or 0),
            "ultimo_fato": facts["ultima_data"],
            "ultima_criacao": facts["ultima_criacao"],
        },
    }


def registrar_fim_sincronizacao(
    iniciado_em: Any, resultado: Any=None, erro: Any=None, origem: Any="analytics_service"
) -> dict[str, dict[str, Any]]:
    ensure_schema()
    db = get_db()
    now = datetime.now()
    started = _iso_to_datetime(iniciado_em) or now
    duration_ms = max(0, int((now - started).total_seconds() * 1000))
    state = _source_state()
    status = "erro" if erro else "sucesso"
    db.execute(
        """
        UPDATE analytics_sync_state
        SET status=?, finalizado_em=?, duracao_ms=?, origem=?, ultimo_erro=?,
            registros_operacionais=?, fatos_analiticos=?,
            ultimo_registro_operacional=?, ultimo_fato_analitico=?, detalhes_json=?
        WHERE id=1
        """,
        (
            status,
            now.isoformat(timespec="seconds"),
            duration_ms,
            origem,
            str(erro)[:1000] if erro else None,
            state["operacional"]["registros"],
            state["analitico"]["fatos"],
            state["operacional"]["ultimo_registro"],
            state["analitico"]["ultimo_fato"],
            _json_dumps(resultado or {}),
        ),
    )
    db.commit()
    return state


def obter_frescor_dados(cache: Any = None) -> dict[str, Any]:
    ensure_schema()
    db = get_db()
    sync = db.execute("SELECT * FROM analytics_sync_state WHERE id=1").fetchone()
    current = _source_state()
    finished = _iso_to_datetime(sync["finalizado_em"] if sync else None)
    seconds_since_sync = (
        max(0, int((datetime.now() - finished).total_seconds())) if finished else None
    )
    operational_date = _iso_to_datetime(current["operacional"]["ultimo_registro"])
    fact_date = _iso_to_datetime(current["analitico"]["ultimo_fato"])
    lag_days = (
        max(0, (operational_date.date() - fact_date.date()).days)
        if operational_date and fact_date
        else None
    )
    count_difference = (
        current["operacional"]["registros"] - current["analitico"]["fatos"]
    )

    sync_status = sync["status"] if sync else "nunca_executado"
    if not current["operacional"]["registros"] and not current["analitico"]["fatos"]:
        state = "sem_dados"
    elif sync_status == "erro":
        state = "erro"
    elif (
        sync_status == "executando"
        and sync
        and (sync_started := _iso_to_datetime(sync["iniciado_em"])) is not None
    ):
        running_for = (datetime.now() - sync_started).total_seconds()
        state = "atrasado" if running_for > 300 else "sincronizando"
    elif count_difference != 0 or (lag_days or 0) > 0:
        state = "atrasado"
    elif not finished:
        state = "desconhecido"
    else:
        state = "atual"

    cache_stats = cast(
        dict[str, Any], cache.get_stats() if cache is not None else {}
    )
    return {
        "estado": state,
        "ultimo_registro_operacional": current["operacional"]["ultimo_registro"],
        "ultima_alteracao_operacional": current["operacional"]["ultima_alteracao"],
        "ultima_sincronizacao_analitica": sync["finalizado_em"] if sync else None,
        "ultimo_fato_analitico": current["analitico"]["ultimo_fato"],
        "segundos_desde_sincronizacao": seconds_since_sync,
        "dias_defasagem_dados": lag_days,
        "diferenca_registros": count_difference,
        "registros_operacionais": current["operacional"]["registros"],
        "fatos_analiticos": current["analitico"]["fatos"],
        "sincronizacao": {
            "status": sync_status,
            "iniciado_em": sync["iniciado_em"] if sync else None,
            "finalizado_em": sync["finalizado_em"] if sync else None,
            "duracao_ms": sync["duracao_ms"] if sync else None,
            "origem": sync["origem"] if sync else None,
            "ultimo_erro": sync["ultimo_erro"] if sync else None,
        },
        "cache": {
            "ativo": bool(cache_stats.get("enabled")),
            "modo": cache_stats.get("backend_mode", "desconhecido"),
            "fallback": bool(cache_stats.get("fallback_active")),
            "hits": int(cache_stats.get("cache_hits", 0) or 0),
            "misses": int(cache_stats.get("cache_misses", 0) or 0),
            "ttl_padrao_segundos": 300,
        },
        "verificado_em": datetime.now().isoformat(timespec="seconds"),
    }
