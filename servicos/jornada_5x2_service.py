"""Aplicacao da EC 141/2026 (escala 5x2) por funcionario e por data.

Nao recalcula o passado: todas as regras sao derivadas da data de referencia
informada pelo chamador. O regime individual (:func:`salvar_regime`) e opcional
e complementa — nunca afrouxa — os direitos legais.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from nucleo import jornada_legal
from nucleo.database import get_conn


def _normalizar_data(data: object | None) -> date:
    if data is None:
        return date.today()
    if isinstance(data, datetime):
        return data.date()
    if isinstance(data, date):
        return data
    return date.fromisoformat(str(data)[:10])


def obter_regime(funcionario_id: object) -> dict[str, Any]:
    """Regime cadastrado ou o padrao legal (sem gravar nada)."""
    fid = int(funcionario_id)
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM jornada_regime_funcionario WHERE funcionario_id=?", (fid,)
        ).fetchone()
    if row is None:
        return {
            "funcionario_id": fid,
            "regime": jornada_legal.REGIME_NORMAL,
            "escolaridade_superior": False,
            "renda_mensal": 0.0,
            "atividade": "demais",
            "atualizado_em": "",
            "atualizado_por": "",
            "padrao": True,
        }
    return {
        "funcionario_id": fid,
        "regime": str(row["regime"]),
        "escolaridade_superior": int(row["escolaridade_superior"] or 0) == 1,
        "renda_mensal": float(row["renda_mensal"] or 0),
        "atividade": str(row["atividade"] or "demais"),
        "atualizado_em": str(row["atualizado_em"] or ""),
        "atualizado_por": str(row["atualizado_por"] or ""),
        "padrao": False,
    }


def salvar_regime(
    funcionario_id: object, payload: dict[str, Any], usuario: str = "system"
) -> dict[str, Any]:
    """Persiste o regime individual com validacao fechada.

    Valores invalidos sao recusados com ValueError antes de qualquer escrita.
    """
    fid = int(funcionario_id)
    regime = str((payload or {}).get("regime") or jornada_legal.REGIME_NORMAL)
    if not jornada_legal.regime_valido(regime):
        raise ValueError(f"Regime de jornada invalido: {regime}")

    escolaridade = (payload or {}).get("escolaridade_superior")
    flag = str(escolaridade).strip().lower() in ("1", "true", "sim", "yes")
    try:
        renda = float((payload or {}).get("renda_mensal") or 0)
    except (TypeError, ValueError) as exc:
        raise ValueError("renda_mensal deve ser numerica.") from exc
    if renda < 0:
        raise ValueError("renda_mensal nao pode ser negativa.")
    atividade = str((payload or {}).get("atividade") or "demais").strip() or "demais"

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO jornada_regime_funcionario (
                funcionario_id, regime, escolaridade_superior, renda_mensal,
                atividade, atualizado_em, atualizado_por
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(funcionario_id) DO UPDATE SET
                regime=excluded.regime,
                escolaridade_superior=excluded.escolaridade_superior,
                renda_mensal=excluded.renda_mensal,
                atividade=excluded.atividade,
                atualizado_em=excluded.atualizado_em,
                atualizado_por=excluded.atualizado_por
            """,
            (
                fid,
                regime,
                int(flag),
                renda,
                atividade,
                datetime.now().isoformat(timespec="seconds"),
                str(usuario or "system"),
            ),
        )
        conn.commit()
    return obter_regime(fid)


def resumo_vigencia(data: object | None = None) -> dict[str, Any]:
    """Foto das regras legais vigentes na data — util para API e auditedoria."""
    dia = _normalizar_data(data)
    return {
        "data_referencia": dia.isoformat(),
        "limite_semanal_horas": jornada_legal.limite_semanal_horas(dia),
        "divisor_salario_hora": jornada_legal.divisor_salario_hora(dia),
        "exige_dois_reposos": jornada_legal.exige_dois_reposos(dia),
        "limite_diario_horas": jornada_legal.limite_diario_horas(),
        "inicio_vigencia_42h": jornada_legal.VIGENCIA_42H.isoformat(),
        "inicio_vigencia_40h": jornada_legal.VIGENCIA_40H.isoformat(),
        "periodo_saldo_banco_horas": jornada_legal.periodo_saldo_banco_horas(dia),
    }


def regras_para_funcionario(
    funcionario_id: object,
    data: object | None = None,
    *,
    teto_inss: object = 0,
) -> dict[str, Any]:
    """Regras vigentes ja aplicadas ao regime individual do funcionario."""
    dia = _normalizar_data(data)
    regime = obter_regime(funcionario_id)
    with get_conn() as conn:
        row = conn.execute(
            "SELECT carga_horaria_mensal FROM funcionarios WHERE id=?",
            (int(funcionario_id),),
        ).fetchone()
    carga = row["carga_horaria_mensal"] if row is not None else None

    isento = jornada_legal.alta_renda_isenta_controle_jornada(
        regime["escolaridade_superior"], regime["renda_mensal"], teto_inss
    )
    resultado = resumo_vigencia(dia)
    resultado.update(
        {
            "funcionario_id": regime["funcionario_id"],
            "regime": regime["regime"],
            "atividade": regime["atividade"],
            "divisor_efetivo": jornada_legal.divisor_efetivo(dia, carga),
            "limite_semanal_regime": jornada_legal.limite_semanal_regime(
                dia, regime["regime"]
            ),
            "limite_diario_regime": jornada_legal.limite_diario_horas(regime["regime"]),
            "isento_controle_jornada": isento,
            "preserva_repousos": jornada_legal.preserva_repousos(isento),
            "frequencia_minima_domingo": jornada_legal.frequencia_minima_domingo(
                regime["atividade"]
            ),
        }
    )
    return resultado
