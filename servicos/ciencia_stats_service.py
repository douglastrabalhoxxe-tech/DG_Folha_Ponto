"""Contagem de falhas de ciencia/camera a partir de assinaturas_espelho_log."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from nucleo.database import get_conn
from nucleo.utils import row_has_key


def _classificar_erro(detalhes: str, status: str) -> str:
    text = f"{detalhes or ''} {status or ''}".lower()
    if "biometria" in text and ("sem" in text or "cadastr" in text):
        return "sem_biometria"
    if "rosto" in text and ("diverg" in text or "nao confere" in text or "não confere" in text):
        return "rosto_divergente"
    if "rosto" in text and ("detect" in text or "nenhum" in text):
        return "rosto_nao_detectado"
    if "multipl" in text or "múltipl" in text:
        return "multiplos_rostos"
    if "termo" in text:
        return "termo_nao_aceito"
    if "motor" in text or "indispon" in text:
        return "motor_indisponivel"
    if "ocupad" in text:
        return "motor_ocupado"
    return "outros"


def resumo_falhas_ciencia(*, dias: int = 7) -> dict[str, Any]:
    dias = max(1, min(int(dias or 7), 90))
    desde = (datetime.now() - timedelta(days=dias)).isoformat(timespec="seconds")
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT evento, status, detalhes, criado_em, assinado_em
            FROM assinaturas_espelho_log
            WHERE (evento LIKE '%FALHA%' OR status IN ('erro', 'falha', 'rejeitado'))
              AND COALESCE(criado_em, assinado_em, '') >= ?
            ORDER BY id DESC
            LIMIT 2000
            """,
            (desde,),
        ).fetchall()
    cont: Counter[str] = Counter()
    for r in rows:
        cont[_classificar_erro(r["detalhes"] if row_has_key(r, "detalhes") else "", r["status"])] += 1
    total = sum(cont.values())
    return {
        "ok": True,
        "janela_dias": dias,
        "desde": desde,
        "total_falhas": total,
        "por_motivo": dict(cont.most_common()),
        "motivos_principais": [
            {"motivo": k, "quantidade": v, "percentual": round(v * 100 / total, 1) if total else 0}
            for k, v in cont.most_common(10)
        ],
    }
