"""
Ciencia digital dos vales/descontos do mes (portal do funcionario).

Regras de produto:
- Cada vale possui sua propria ciencia vinculada ao `vale_id`.
- Um novo vale sempre nasce pendente.
- Alteracoes em data, valor, descricao ou periodo invalidam somente o aceite
  daquele vale e preservam o registro anterior como historico.
- Nao bloqueia o fechamento da folha por si so; o status fica visivel para controle.
"""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
from typing import Any

from modelos.vales_model import get_vales
from nucleo.database import get_conn


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _vale_fingerprint(vale: dict[str, Any]) -> str:
    payload = {
        "vale_id": int(vale.get("id") or 0),
        "data": str(vale.get("data") or ""),
        "valor": f"{float(vale.get('valor') or 0):.2f}",
        "descricao": str(vale.get("descricao") or "").strip(),
        "mes_desconto": int(vale.get("mes_desconto") or 0),
        "ano_desconto": int(vale.get("ano_desconto") or 0),
    }
    serialized = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def enriquecer_vales_com_ciencia(
    vales: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    itens = [dict(vale) for vale in vales]
    ids = [int(vale.get("id") or 0) for vale in itens if vale.get("id")]
    aceites: dict[int, dict[str, Any]] = {}
    if ids:
        placeholders = ",".join("?" for _ in ids)
        with get_conn() as conn:
            rows = conn.execute(
                f"""
                SELECT *
                FROM ciencia_vales_itens
                WHERE vale_id IN ({placeholders})
                ORDER BY vale_id, id DESC
                """,
                ids,
            ).fetchall()
        for row in rows:
            item = dict(row)
            vale_id = int(item["vale_id"])
            if vale_id not in aceites:
                aceites[vale_id] = item

    resultado: list[dict[str, Any]] = []
    for vale in itens:
        vale_id = int(vale.get("id") or 0)
        aceite = aceites.get(vale_id)
        fingerprint_atual = _vale_fingerprint(vale)
        assinado = bool(
            aceite and aceite.get("vale_fingerprint") == fingerprint_atual
        )
        desatualizado = bool(aceite and not assinado)
        vale.update(
            {
                "assinado": assinado,
                "desatualizado": desatualizado,
                "pode_assinar": not assinado,
                "status_ciencia": (
                    "aceito"
                    if assinado
                    else ("desatualizado" if desatualizado else "pendente")
                ),
                "assinado_em": (
                    str(aceite.get("assinado_em") or "")[:19] if aceite else ""
                ),
                "assinado_por": (
                    str(aceite.get("assinado_por") or "") if aceite else ""
                ),
                "termo_versao": (
                    str(aceite.get("termo_versao") or "") if aceite else ""
                ),
            }
        )
        resultado.append(vale)
    return resultado


def get_ciencia_vales(funcionario_id: int, mes: int, ano: int) -> dict[str, Any]:
    vales_periodo = [
        item
        for item in (get_vales(int(funcionario_id), int(mes), int(ano)) or [])
    ]
    vales = enriquecer_vales_com_ciencia(
        vales_periodo
    )
    total = sum(float(v.get("valor") or 0) for v in vales)
    qtd_assinados = sum(1 for vale in vales if vale["assinado"])
    qtd_pendentes = len(vales) - qtd_assinados
    return {
        "assinado": bool(vales) and qtd_pendentes == 0,
        "desatualizado": any(vale["desatualizado"] for vale in vales),
        "obrigatorio": False,
        "mes": int(mes),
        "ano": int(ano),
        "qtd_vales": len(vales),
        "qtd_assinados": qtd_assinados,
        "qtd_pendentes": qtd_pendentes,
        "total_vales": total,
        "pode_assinar": qtd_pendentes > 0,
        "itens": vales,
    }


def registrar_ciencia_vale(
    funcionario_id: int,
    vale_id: int,
    mes: int,
    ano: int,
    *,
    assinado_por: str = "",
    termo_versao: str = "",
    observacao: str = "",
) -> dict[str, Any]:
    vales = [
        item
        for item in (get_vales(int(funcionario_id), int(mes), int(ano)) or [])
    ]
    vale = next(
        (item for item in vales if int(item.get("id") or 0) == int(vale_id)),
        None,
    )
    if not vale:
        raise ValueError("Vale não encontrado neste período para este funcionário.")
    now = _now()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO ciencia_vales_itens (
                vale_id, funcionario_id, vale_fingerprint, valor_vale,
                assinado_em, assinado_por, termo_versao, observacao
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(vale_id),
                int(funcionario_id),
                _vale_fingerprint(vale),
                float(vale.get("valor") or 0),
                now,
                str(assinado_por or "")[:120],
                str(termo_versao or "")[:40],
                str(observacao or "")[:500],
            ),
        )
        conn.commit()
    return get_ciencia_vales(funcionario_id, mes, ano)
