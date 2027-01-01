import json
from contextlib import contextmanager
from typing import Any, cast

from nucleo.database import get_conn
from nucleo.field_crypto import abrir_textos, encrypt_text

CAMPOS_MARCACAO = (
    "entrada1",
    "saida1",
    "entrada2",
    "saida2",
    "entrada3",
    "saida3",
)

CAMPO_LABELS = {
    "entrada1": "Entrada 1",
    "saida1": "Saída 1",
    "entrada2": "Entrada 2",
    "saida2": "Saída 2",
    "entrada3": "Entrada 3",
    "saida3": "Saída 3",
}

ORIGEM_META = {
    "kiosque_fixo": {"label": "Quiosque fixo", "icone": "display"},
    "ponto_movel": {"label": "Ponto móvel", "icone": "phone"},
    "importacao_relogio": {"label": "Relógio importado", "icone": "clock-history"},
    "ajuste_manual": {"label": "Ajuste manual", "icone": "pencil"},
    "lancamento_manual": {"label": "Lançamento manual", "icone": "keyboard"},
    "desconhecida": {"label": "Origem não identificada", "icone": "question-circle"},
}


def _json_load(value: Any) -> dict[str, Any]:
    try:
        parsed = json.loads(value or "{}")
        return cast(dict[str, Any], parsed) if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        return {}


def _json_dump(value: Any) -> str:
    return json.dumps(value or {}, ensure_ascii=False, sort_keys=True)


@contextmanager
def _connection(conn: Any=None):
    if conn is not None:
        yield conn
        return
    with get_conn() as owned:
        yield owned


def _validate_field(campo: Any) -> str:
    campo = str(campo or "").strip()
    if campo not in CAMPOS_MARCACAO:
        raise ValueError(f"Campo de marcação inválido: {campo}")
    return campo


def _public_origin(row: Any) -> dict[str, Any]:
    data = cast(dict[str, Any], dict(row))
    origem = str(data.get("origem") or "desconhecida")
    campo = str(data.get("campo") or "")
    meta = ORIGEM_META.get(origem, ORIGEM_META["desconhecida"])
    return {
        "id": data.get("id"),
        "campo": campo,
        "campo_label": CAMPO_LABELS.get(campo, campo),
        "horario": data.get("horario") or "",
        "origem": origem,
        "origem_label": meta["label"],
        "icone": meta["icone"],
        "dispositivo_id": data.get("dispositivo_id"),
        "dispositivo_nome": data.get("dispositivo_nome") or "",
        "obra_local": data.get("obra_local") or "",
        "referencia_externa": data.get("referencia_externa") or "",
        "detalhes": _json_load(data.get("detalhes_json")),
        "atualizado_em": data.get("atualizado_em") or "",
        "atualizado_por": data.get("atualizado_por") or "",
    }


def registrar_origem(
    funcionario_id: Any,
    data: Any,
    campo: Any,
    horario: Any,
    origem: Any,
    *,
    dispositivo_id: Any=None,
    dispositivo_nome: Any="",
    obra_local: Any="",
    referencia_externa: Any="",
    detalhes: Any=None,
    evento: Any="registro",
    justificativa: Any="",
    usuario: Any="system",
    conn: Any=None,
) -> dict[str, Any] | None:
    campo = _validate_field(campo)
    horario = str(horario or "").strip()
    origem = str(origem or "desconhecida").strip()
    detalhes_json = _json_dump(detalhes)
    with _connection(conn) as db:
        record = db.execute(
            "SELECT id FROM registros_ponto WHERE funcionario_id=? AND data=?",
            (int(funcionario_id), str(data)),
        ).fetchone()
        registro_id = int(record["id"]) if record else None
        current = db.execute(
            """
            SELECT * FROM ponto_marcacao_origens
            WHERE funcionario_id=? AND data=? AND campo=?
            """,
            (int(funcionario_id), str(data), campo),
        ).fetchone()
        current_data: dict[str, Any] = dict(current) if current else {}
        previous_details = current_data.get("detalhes_json") or "{}"
        changed = any(
            (
                str(current_data.get("horario") or "") != horario,
                str(current_data.get("origem") or "") != (origem if horario else ""),
                str(current_data.get("dispositivo_nome") or "") != str(dispositivo_nome or ""),
                str(current_data.get("obra_local") or "") != str(obra_local or ""),
                previous_details != detalhes_json,
            )
        )
        if not changed:
            return _public_origin(current) if current else None

        db.execute(
            """
            INSERT INTO ponto_marcacao_historico (
                registro_ponto_id, funcionario_id, data, campo,
                horario_anterior, horario_novo, origem_anterior, origem_nova,
                detalhes_anterior_json, detalhes_novo_json, evento,
                justificativa, usuario
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                registro_id,
                int(funcionario_id),
                str(data),
                campo,
                current_data.get("horario") or "",
                horario,
                current_data.get("origem") or "",
                origem if horario else "",
                previous_details,
                detalhes_json,
                str(evento or "registro"),
                encrypt_text(justificativa or ""),
                str(usuario or "system"),
            ),
        )
        if not horario:
            db.execute(
                "DELETE FROM ponto_marcacao_origens WHERE funcionario_id=? AND data=? AND campo=?",
                (int(funcionario_id), str(data), campo),
            )
            return None

        db.execute(
            """
            INSERT INTO ponto_marcacao_origens (
                registro_ponto_id, funcionario_id, data, campo, horario, origem,
                dispositivo_id, dispositivo_nome, obra_local, referencia_externa,
                detalhes_json, atualizado_em, atualizado_por
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?)
            ON CONFLICT(funcionario_id, data, campo) DO UPDATE SET
                registro_ponto_id=excluded.registro_ponto_id,
                horario=excluded.horario,
                origem=excluded.origem,
                dispositivo_id=excluded.dispositivo_id,
                dispositivo_nome=excluded.dispositivo_nome,
                obra_local=excluded.obra_local,
                referencia_externa=excluded.referencia_externa,
                detalhes_json=excluded.detalhes_json,
                atualizado_em=CURRENT_TIMESTAMP,
                atualizado_por=excluded.atualizado_por
            """,
            (
                registro_id,
                int(funcionario_id),
                str(data),
                campo,
                horario,
                origem,
                dispositivo_id,
                str(dispositivo_nome or ""),
                str(obra_local or ""),
                str(referencia_externa or ""),
                detalhes_json,
                str(usuario or "system"),
            ),
        )
        row = db.execute(
            "SELECT * FROM ponto_marcacao_origens WHERE funcionario_id=? AND data=? AND campo=?",
            (int(funcionario_id), str(data), campo),
        ).fetchone()
        return _public_origin(row)


def listar_origens_periodo(
    funcionario_id: Any, data_inicio: Any, data_fim: Any, conn: Any = None
) -> dict[str, dict[str, dict[str, Any]]]:
    with _connection(conn) as db:
        rows = db.execute(
            """
            SELECT * FROM ponto_marcacao_origens
            WHERE funcionario_id=? AND data BETWEEN ? AND ?
            ORDER BY data, id
            """,
            (int(funcionario_id), str(data_inicio), str(data_fim)),
        ).fetchall()
    grouped: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        item = _public_origin(row)
        grouped.setdefault(str(row["data"]), {})[str(row["campo"])] = item
    return grouped


def obter_historico(
    funcionario_id: Any, data: Any, campo: Any, conn: Any = None
) -> list[dict[str, Any]]:
    campo = _validate_field(campo)
    with _connection(conn) as db:
        rows = db.execute(
            """
            SELECT * FROM ponto_marcacao_historico
            WHERE funcionario_id=? AND data=? AND campo=?
            ORDER BY id DESC
            """,
            (int(funcionario_id), str(data), campo),
        ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        item = abrir_textos("ponto_marcacao_historico", row)
        item["campo_label"] = CAMPO_LABELS[campo]
        origem_anterior = str(item.get("origem_anterior") or "")
        origem_nova = str(item.get("origem_nova") or "")
        item["origem_anterior_label"] = ORIGEM_META.get(
            origem_anterior, ORIGEM_META["desconhecida"]
        )["label"] if origem_anterior else ""
        item["origem_nova_label"] = ORIGEM_META.get(
            origem_nova, ORIGEM_META["desconhecida"]
        )["label"] if origem_nova else ""
        item["detalhes_anteriores"] = _json_load(item.pop("detalhes_anterior_json", "{}"))
        item["detalhes_novos"] = _json_load(item.pop("detalhes_novo_json", "{}"))
        result.append(item)
    return result


def descricao_origem(item: Any) -> str:
    if not item:
        return ""
    text = str(item.get("origem_label") or "Origem não identificada")
    if item.get("dispositivo_nome"):
        text += f" - Dispositivo: {item['dispositivo_nome']}"
    if item.get("obra_local"):
        text += f" - Obra/local: {item['obra_local']}"
    return text


def resumo_origens(origens: Any) -> list[str]:
    lines: list[str] = []
    origin_map = cast(dict[str, dict[str, Any]], origens or {})
    for campo in CAMPOS_MARCACAO:
        item = origin_map.get(campo)
        if item and item.get("origem") not in {"desconhecida", "kiosque_fixo"}:
            lines.append(f"{CAMPO_LABELS[campo]}: {descricao_origem(item)}")
    return lines
