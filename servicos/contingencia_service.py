from datetime import date, datetime
from typing import Any

from modelos.auditoria_model import log_acao
from nucleo.access_scope import can_access_employee, employee_scope_clause
from nucleo.database import get_conn

CENARIOS_CONTINGENCIA = [
    {
        "key": "servidor_indisponivel",
        "label": "Servidor indisponivel",
        "description": "Sistema central fora do ar ou inacessivel no momento da batida.",
    },
    {
        "key": "internet_indisponivel",
        "label": "Internet indisponivel",
        "description": "Aparelho sem conexao para sincronizar ou validar a batida.",
    },
    {
        "key": "camera_indisponivel",
        "label": "Camera indisponivel",
        "description": "Camera bloqueada, quebrada ou sem permissao no aparelho.",
    },
    {
        "key": "gps_indisponivel",
        "label": "GPS indisponivel",
        "description": "Localizacao ausente ou instavel no momento do registro.",
    },
    {
        "key": "reconhecimento_indisponivel",
        "label": "Reconhecimento facial indisponivel",
        "description": "Motor facial, modelo ou biometria sem condicao de validacao.",
    },
    {
        "key": "aparelho_danificado",
        "label": "Aparelho danificado",
        "description": "Terminal fixo ou celular corporativo sem condicao operacional.",
    },
    {
        "key": "funcionario_sem_biometria",
        "label": "Funcionario sem biometria",
        "description": "Funcionario ainda nao possui cadastro facial homologado.",
    },
    {
        "key": "outro",
        "label": "Outro cenario",
        "description": "Ocorrencia operacional fora dos cenarios padrao.",
    },
]

STATUS_CONTINGENCIA = {
    "aberta",
    "em_revisao",
    "resolvida",
    "descartada",
}
SEVERIDADES_CONTINGENCIA = {"baixa", "media", "alta", "critica"}
DIRECOES_CONTINGENCIA = {"entrada", "saida", "intervalo", "ajuste", "nao_aplicavel"}


def _now_iso():
    return datetime.now().isoformat(timespec="seconds")


def _today_iso():
    return date.today().isoformat()


def _clean(value: Any, max_len: Any=500):
    text = str(value or "").strip()
    return text[:max_len]


def _catalog_keys():
    return {item["key"] for item in CENARIOS_CONTINGENCIA}


def _valid_date(value: Any):
    text = _clean(value, 10) or _today_iso()
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("Data da ocorrencia invalida.") from exc
    return text


def _valid_time(value: Any):
    text = _clean(value, 5)
    if not text:
        return ""
    try:
        datetime.strptime(text, "%H:%M")
    except ValueError as exc:
        raise ValueError("Hora da ocorrencia invalida.") from exc
    return text


def _normalizar_funcionario_id(value: Any):
    if value in (None, "", 0, "0"):
        return None
    try:
        fid = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Funcionario invalido.") from exc
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM funcionarios WHERE id=?",
            (fid,),
        ).fetchone()
    if not row:
        raise ValueError("Funcionario nao encontrado.")
    with get_conn() as conn:
        if not can_access_employee(conn, fid):
            raise ValueError("Funcionario fora do escopo permitido.")
    return fid


def catalogo_contingencia() -> dict[str, object]:
    return {
        "cenarios": CENARIOS_CONTINGENCIA,
        "status": sorted(STATUS_CONTINGENCIA),
        "severidades": sorted(SEVERIDADES_CONTINGENCIA),
        "direcoes": sorted(DIRECOES_CONTINGENCIA),
    }


def _serializar(row: Any) -> dict[str, Any]:
    item = dict(row)
    funcionario_id = item.pop("funcionario_id", None)
    item["funcionario"] = {
        "id": funcionario_id,
        "nome": item.pop("funcionario_nome") or "",
        "departamento": item.pop("funcionario_departamento") or "",
    }
    return item


def listar_contingencias(
    status: Any = "", limite: Any = 100
) -> list[dict[str, Any]]:
    limite = max(1, min(int(limite or 100), 300))
    status = _clean(status, 30)
    params: list[object] = []
    conditions: list[str] = []
    if status:
        if status not in STATUS_CONTINGENCIA:
            raise ValueError("Status de contingencia invalido.")
        conditions.append("c.status=?")
        params.append(status)
    with get_conn() as conn:
        scope_clause, scope_params = employee_scope_clause(
            conn,
            "c.funcionario_id",
            force_all=True,
        )
        if scope_clause:
            conditions.append(scope_clause.replace(" AND ", "", 1))
            params.extend(scope_params)
        where = "WHERE " + " AND ".join(conditions) if conditions else ""
        params.append(limite)
        rows = conn.execute(
            f"""
            SELECT c.*,
                   f.nome AS funcionario_nome,
                   f.departamento AS funcionario_departamento
            FROM contingencia_operacional c
            LEFT JOIN funcionarios f ON f.id = c.funcionario_id
            {where}
            ORDER BY c.data_ocorrencia DESC, c.criado_em DESC, c.id DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
    return [_serializar(row) for row in rows]


def resumo_contingencias() -> dict[str, object]:
    with get_conn() as conn:
        scope_clause, params = employee_scope_clause(
            conn,
            "c.funcionario_id",
            force_all=True,
        )
        rows = conn.execute(
            f"""
            SELECT c.status, COUNT(*) AS total
            FROM contingencia_operacional c
            LEFT JOIN funcionarios f ON f.id=c.funcionario_id
            WHERE 1=1 {scope_clause}
            GROUP BY c.status
            """,
            params,
        ).fetchall()
        recentes = conn.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM contingencia_operacional c
            LEFT JOIN funcionarios f ON f.id=c.funcionario_id
            WHERE c.data_ocorrencia >= date('now', '-7 day') {scope_clause}
            """,
            params,
        ).fetchone()
    por_status = {status: 0 for status in sorted(STATUS_CONTINGENCIA)}
    for row in rows:
        por_status[row["status"]] = row["total"]
    return {
        "por_status": por_status,
        "abertas": por_status.get("aberta", 0) + por_status.get("em_revisao", 0),
        "ultimos_7_dias": int(recentes["total"] or 0),
    }


def criar_contingencia(payload: Any, usuario: Any="system"):
    payload = payload or {}
    cenario = _clean(payload.get("cenario"), 40)
    if cenario not in _catalog_keys():
        raise ValueError("Cenario de contingencia invalido.")
    severidade = _clean(payload.get("severidade"), 20) or "media"
    if severidade not in SEVERIDADES_CONTINGENCIA:
        raise ValueError("Severidade invalida.")
    direcao = _clean(payload.get("direcao"), 30) or "nao_aplicavel"
    if direcao not in DIRECOES_CONTINGENCIA:
        raise ValueError("Direcao de contingencia invalida.")
    descricao = _clean(payload.get("descricao"), 1200)
    if len(descricao) < 10:
        raise ValueError("Descreva a contingencia com pelo menos 10 caracteres.")

    funcionario_id = _normalizar_funcionario_id(payload.get("funcionario_id"))
    now = _now_iso()
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            """
            INSERT INTO contingencia_operacional (
                cenario, severidade, status, funcionario_id, data_ocorrencia,
                hora_ocorrencia, direcao, origem, descricao, acao_tomada,
                responsavel, criado_por, criado_em, atualizado_em
            )
            VALUES (?, ?, 'aberta', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cenario,
                severidade,
                funcionario_id,
                _valid_date(payload.get("data_ocorrencia")),
                _valid_time(payload.get("hora_ocorrencia")),
                direcao,
                _clean(payload.get("origem"), 80) or "painel",
                descricao,
                _clean(payload.get("acao_tomada"), 1200),
                _clean(payload.get("responsavel"), 120) or usuario,
                usuario or "system",
                now,
                now,
            ),
        )
        log_acao(
            usuario,
            "CREATE_CONTINGENCY",
            "contingencia_operacional",
            registro_id=int(cur.lastrowid or 0),
            detalhes={
                "cenario": cenario,
                "severidade": severidade,
                "funcionario_id": funcionario_id,
            },
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
        item_id = cur.lastrowid
    return obter_contingencia(item_id)


def obter_contingencia(item_id: Any):
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT c.*,
                   f.nome AS funcionario_nome,
                   f.departamento AS funcionario_departamento
            FROM contingencia_operacional c
            LEFT JOIN funcionarios f ON f.id = c.funcionario_id
            WHERE c.id=?
            """,
            (int(item_id),),
        ).fetchone()
        if (
            row
            and row["funcionario_id"]
            and not can_access_employee(
                conn,
                int(row["funcionario_id"]),
            )
        ):
            row = None
    if not row:
        raise ValueError("Contingencia nao encontrada.")
    return _serializar(row)


def revisar_contingencia(item_id: Any, payload: Any, usuario: Any="system"):
    payload = payload or {}
    status = _clean(payload.get("status"), 30)
    if status not in STATUS_CONTINGENCIA:
        raise ValueError("Status de contingencia invalido.")
    now = _now_iso()
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id, funcionario_id, status FROM contingencia_operacional WHERE id=?",
            (int(item_id),),
        ).fetchone()
        if not existing or (
            existing["funcionario_id"]
            and not can_access_employee(conn, int(existing["funcionario_id"]))
        ):
            raise ValueError("Contingencia nao encontrada.")
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            """
            UPDATE contingencia_operacional
            SET status=?,
                acao_tomada=COALESCE(NULLIF(?, ''), acao_tomada),
                responsavel=COALESCE(NULLIF(?, ''), responsavel),
                revisado_por=?,
                revisado_em=?,
                parecer_revisao=?,
                atualizado_em=?
            WHERE id=?
            """,
            (
                status,
                _clean(payload.get("acao_tomada"), 1200),
                _clean(payload.get("responsavel"), 120),
                usuario or "system",
                now,
                _clean(payload.get("parecer_revisao"), 1200),
                now,
                int(item_id),
            ),
        )
        log_acao(
            usuario,
            "REVIEW_CONTINGENCY",
            "contingencia_operacional",
            registro_id=int(item_id),
            detalhes={"status_before": existing["status"], "status_after": status},
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
    if cur.rowcount == 0:
        raise ValueError("Contingencia nao encontrada.")
    return obter_contingencia(item_id)
