"""Listagens, recibos, diagnósticos, alertas e resumo."""

import json
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from typing import cast

from nucleo.structured_logger import redact_log_details
from nucleo.tablet_data_crypto import decrypt_tablet_json, encrypt_tablet_json
from servicos.reconhecimento_facial_service import status_motor_facial
from servicos.tablet.acesso import _buscar_dispositivo_autorizado, _validar_autoridade_dispositivo
from servicos.tablet.aplicacao import _sincronizar_batida_facial_principal
from servicos.tablet.comum import (
    _apk_publicado_serializado,
    _batida_pode_aplicar_principal,
    _exigir_recibo_oficial_portal,
    _hydrate_funcionario_identity,
    _mapping_or_empty,
    _required_tablet_batida_row_dict,
)
from servicos.tablet.dispositivos import listar_dispositivos
from servicos.tablet.tipos import (
    Record,
    _now_iso,
    _required_row_dict,
    _tablet_protected_column,
    get_tablet_conn,
    init_tablet_piloto_db,
)


def obter_cursor_eventos_batidas():
    """Retorna o cursor persistente atual, sem estado local do worker."""
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        row = conn.execute(
            "SELECT COALESCE(MAX(id), 0) AS id FROM tablet_batidas"
        ).fetchone()
    return int(str(row["id"] or 0))


def listar_eventos_batidas_desde(cursor: int | str | None=0, limit: int | str | None=50) -> list[Record]:
    """Leitura incremental minima usada pelo canal SSE administrativo."""
    init_tablet_piloto_db()
    cursor = max(0, int(str(cursor or 0)))
    limit = max(1, min(int(str(limit or 50)), 100))
    with get_tablet_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, uuid_batida, dispositivo_id, data_hora_servidor,
                   status_sync, status_revisao, status_aplicacao
            FROM tablet_batidas
            WHERE id > ?
            ORDER BY id
            LIMIT ?
            """,
            (cursor, limit),
        ).fetchall()
    return [_required_row_dict(row) for row in rows]


def obter_recibo_batida(
    payload: Mapping[str, object] | None,
    *,
    funcionario_id_permitido: object=None,
    exigir_modo_kiosk: object=False,
):
    """Confirma que uma UUID pertence ao dispositivo e chegou ao ponto oficial."""
    init_tablet_piloto_db()
    payload = payload or {}
    identificador = str(payload.get("identificador_unico") or "").strip()
    chave = str(payload.get("chave") or "").strip()
    uuid_batida = str(payload.get("uuid_batida") or "").strip()
    if not identificador or not chave:
        raise ValueError("Dispositivo nao informado.")
    if not uuid_batida:
        raise ValueError("UUID da batida e obrigatorio.")
    dispositivo = _buscar_dispositivo_autorizado(identificador, chave)
    if not dispositivo:
        raise PermissionError("Dispositivo nao autorizado.")
    _validar_autoridade_dispositivo(
        dispositivo,
        exigir_modo_kiosk=exigir_modo_kiosk,
    )
    if funcionario_id_permitido is not None:
        funcionario_id_permitido = int(str(funcionario_id_permitido))
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT *
            FROM tablet_batidas
            WHERE uuid_batida=? AND dispositivo_id=?
              AND (? IS NULL OR funcionario_id_sistema=?)
            """,
            (
                uuid_batida,
                int(str(dispositivo["id"])),
                funcionario_id_permitido,
                funcionario_id_permitido,
            ),
        ).fetchone()
    if not row:
        return None
    item = _required_tablet_batida_row_dict(row)
    if _batida_pode_aplicar_principal(item, dispositivo):
        item = _sincronizar_batida_facial_principal(
            item,
            usuario=(
                "sistema:portal_recibo"
                if str(item.get("origem") or "") == "portal"
                else "sistema:kiosque_recibo"
            ),
        )
    return _exigir_recibo_oficial_portal(item)


def registrar_diagnosticos_dispositivo(payload: Mapping[str, object] | None) -> Record:
    init_tablet_piloto_db()
    payload = payload or {}
    identificador = str(payload.get("identificador_unico") or "").strip()
    chave = str(payload.get("chave") or "").strip()
    if not identificador or not chave:
        raise ValueError("Dispositivo nao informado.")
    dispositivo = _buscar_dispositivo_autorizado(identificador, chave)
    if not dispositivo:
        raise PermissionError("Dispositivo nao autorizado.")
    eventos_value: object = payload.get("eventos") or []
    if not isinstance(eventos_value, list):
        raise ValueError("Lista de diagnosticos invalida.")
    eventos_items = cast(list[object], eventos_value)
    if len(eventos_items) > 100:
        raise ValueError("Envie no maximo 100 diagnosticos por lote.")

    aceitos: list[str] = []
    with get_tablet_conn() as conn:
        protected_diagnostics = _tablet_protected_column(
            conn, "tablet_diagnosticos", "detalhes_criptografados"
        )
        for raw_value in eventos_items:
            if not isinstance(raw_value, Mapping):
                continue
            raw = _mapping_or_empty(cast(object, raw_value))
            evento_id = str(raw.get("evento_id") or "").strip()[:100]
            evento = str(raw.get("evento") or "").strip()[:100]
            if not evento_id or not evento:
                continue
            detalhes_raw = raw.get("detalhes")
            detalhes = _mapping_or_empty(detalhes_raw)
            if not detalhes:
                detalhes = {"mensagem": str(detalhes_raw or "")[:1000]}
            detalhes.pop("chave", None)
            detalhes.pop("foto_data_url", None)
            detalhes.pop("foto_movimento_data_url", None)
            detalhes.pop("offline_pacote", None)
            detalhes = redact_log_details(detalhes)
            base_values = (
                int(str(dispositivo["id"])),
                evento_id,
                str(raw.get("app_versao") or "")[:60],
                str(raw.get("nivel") or "info")[:20],
                evento,
                str(raw.get("uuid_batida") or "")[:100],
                (
                    max(0, int(str(raw["fila_pendente"])))
                    if raw.get("fila_pendente") not in (None, "")
                    else None
                ),
                str(raw.get("modo_conexao") or "")[:30],
                str(raw.get("criado_em") or "")[:60],
            )
            if protected_diagnostics:
                token = encrypt_tablet_json(
                    detalhes,
                    table="tablet_diagnosticos",
                    record=f"{dispositivo['id']}:{evento_id}",
                    field="detalhes",
                )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO tablet_diagnosticos (
                        dispositivo_id, evento_id, app_versao, nivel, evento,
                        detalhes_json, detalhes_criptografados, uuid_batida,
                        fila_pendente, modo_conexao, criado_dispositivo_em
                    ) VALUES (?, ?, ?, ?, ?, '{}', ?, ?, ?, ?, ?)
                    """,
                    (*base_values[:5], token, *base_values[5:]),
                )
            else:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO tablet_diagnosticos (
                        dispositivo_id, evento_id, app_versao, nivel, evento,
                        detalhes_json, uuid_batida, fila_pendente, modo_conexao,
                        criado_dispositivo_em
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*base_values[:5], json.dumps(detalhes, ensure_ascii=True)[:8000], *base_values[5:]),
                )
            aceitos.append(evento_id)
        conn.execute(
            "UPDATE tablet_dispositivos SET ultimo_sync_em=? WHERE id=?",
            (_now_iso(), int(str(dispositivo["id"]))),
        )
    return {"evento_ids": aceitos, "total_aceito": len(aceitos)}


def listar_diagnosticos_dispositivo(limit: int | str | None=100) -> list[Record]:
    init_tablet_piloto_db()
    limit = max(1, min(int(str(limit or 100)), 500))
    with get_tablet_conn() as conn:
        rows = conn.execute(
            """
            SELECT l.*, d.nome AS dispositivo_nome,
                   d.identificador_unico
            FROM tablet_diagnosticos l
            JOIN tablet_dispositivos d ON d.id=l.dispositivo_id
            ORDER BY l.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    itens: list[Record] = []
    for row in rows:
        item = _required_row_dict(row)
        token = str(item.pop("detalhes_criptografados", "") or "")
        if token:
            item["detalhes"] = decrypt_tablet_json(
                token,
                table="tablet_diagnosticos",
                record=f"{item['dispositivo_id']}:{item['evento_id']}",
                field="detalhes",
            )
            item.pop("detalhes_json", None)
        else:
            try:
                item["detalhes"] = json.loads(item.pop("detalhes_json") or "{}")
            except (TypeError, ValueError):
                item["detalhes"] = {}
                item.pop("detalhes_json", None)
        itens.append(item)
    return itens


def listar_batidas(
    limit: int | str | None = 100,
    dias: int | str | None = None,
    *,
    data: str | None = None,
    funcionario_id: int | str | None = None,
) -> list[Record]:
    """Lista batidas com filtro opcional por dia exato e/ou funcionario.

    `data` (AAAA-MM-DD) tem precedencia sobre a janela relativa `dias`, para
    que a tela de consulta possa fixar um unico dia sem combinacoes ambiguas.
    Uma data invalida levanta ValueError antes de qualquer consulta, permitindo
    que a fronteira HTTP responda 400 sem tocar no banco. Identificadores de
    funcionario nao positivos sao ignorados (nao viram condicao impossivel).
    """
    init_tablet_piloto_db()
    limit = max(1, min(int(str(limit or 100)), 500))
    condicoes: list[str] = []
    params: list[object] = []
    if data not in (None, ""):
        dia = date.fromisoformat(str(data))
        condicoes.append("substr(b.data_hora_local, 1, 10) = ?")
        params.append(dia.isoformat())
    elif dias not in (None, ""):
        janela = max(1, min(int(str(dias)), 365))
        corte = (datetime.now().date() - timedelta(days=janela - 1)).isoformat()
        condicoes.append("b.data_hora_local >= ?")
        params.append(corte)
    titular = None
    if funcionario_id not in (None, ""):
        try:
            titular = int(str(funcionario_id))
        except (TypeError, ValueError):
            titular = None
    if titular is not None and titular > 0:
        condicoes.append("b.funcionario_id_sistema = ?")
        params.append(titular)
    filtro = ("WHERE " + " AND ".join(condicoes)) if condicoes else ""
    params.append(limit)
    with get_tablet_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT b.*, f.nome AS funcionario_nome, f.cargo AS funcionario_cargo,
                   d.nome AS dispositivo_nome, d.identificador_unico, d.modo_kiosk
            FROM tablet_batidas b
            LEFT JOIN tablet_funcionarios f
              ON f.funcionario_id_sistema = b.funcionario_id_sistema
            JOIN tablet_dispositivos d
              ON d.id = b.dispositivo_id
            {filtro}
            ORDER BY b.id DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
    return [
        _hydrate_funcionario_identity(_required_tablet_batida_row_dict(row))
        for row in rows
    ]


def listar_quem_bateu_hoje(limit: int | str | None=200) -> Record:
    """Mapa ao vivo: pessoas únicas que registraram batida hoje (mais recente primeiro)."""
    batidas = listar_batidas(limit=limit, dias=1)
    hoje = datetime.now().date().isoformat()
    por_pessoa: dict[str, Record] = {}
    for item in batidas:
        data_hora = str(
            item.get("data_hora_local") or item.get("data_hora_servidor") or ""
        )
        # Garante recorte do dia corrente mesmo se o filtro de dias for frouxo no SQLite
        if data_hora and not data_hora.startswith(hoje):
            continue
        fid = item.get("funcionario_id_sistema")
        chave = str(fid) if fid not in (None, "") else f"anon:{item.get('id')}"
        atual = por_pessoa.get(chave)
        if not atual:
            por_pessoa[chave] = {
                "funcionario_id_sistema": fid,
                "funcionario_nome": item.get("funcionario_nome") or "Não identificado",
                "funcionario_cargo": item.get("funcionario_cargo") or "",
                "qtd_batidas": 1,
                "horarios_batidas": [data_hora] if data_hora else [],
                "ultima_batida_id": item.get("id"),
                "ultima_data_hora_local": item.get("data_hora_local")
                or item.get("data_hora_servidor"),
                "ultimo_dispositivo": item.get("dispositivo_nome")
                or item.get("identificador_unico")
                or "-",
                "ultimo_validacao_status": item.get("validacao_status"),
                "ultimo_status_revisao": item.get("status_revisao"),
                "ultimo_status_aplicacao": item.get("status_aplicacao"),
                "ultimo_horario_suspeito": int(str(item.get("horario_suspeito") or 0)),
            }
            continue
        atual["qtd_batidas"] = int(str(atual.get("qtd_batidas") or 0)) + 1
        horarios = atual.get("horarios_batidas")
        cast(list[str], horarios).append(data_hora)
        # lista já vem ORDER BY id DESC; primeira ocorrência é a mais recente
    pessoas: list[Record] = list(por_pessoa.values())
    for pessoa in pessoas:
        horarios = pessoa.get("horarios_batidas")
        cast(list[str], horarios).sort(
            key=lambda valor: valor.replace("T", " ")
        )
    pessoas.sort(
        key=lambda p: str(p.get("ultima_data_hora_local") or ""),
        reverse=True,
    )
    return {
        "data": hoje,
        "total_pessoas": len(pessoas),
        "total_batidas": sum(int(str(p.get("qtd_batidas") or 0)) for p in pessoas),
        "pessoas": pessoas,
    }


def listar_alertas_operacionais_fila(limit: int | str | None=50) -> Record:
    """Lista excecoes de fila que exigem tratamento operacional.

    A consulta agrega o diagnostico controlado enviado pelo quiosque. Ela nao
    devolve UUID, funcionario, dispositivo, fotos, credenciais, payloads nem
    os detalhes tecnicos guardados no diagnostico.
    """
    init_tablet_piloto_db()
    limit = max(1, min(int(str(limit or 50)), 200))
    with get_tablet_conn() as conn:
        total = conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM (
                SELECT 1
                FROM tablet_diagnosticos d
                LEFT JOIN tablet_batidas b ON b.uuid_batida=d.uuid_batida
                WHERE d.evento='sincronizacao_batida_bloqueada_para_regularizacao'
                  AND d.uuid_batida <> ''
                  AND COALESCE(b.status_aplicacao, '') <> 'aplicado'
                GROUP BY d.dispositivo_id, d.uuid_batida
            ) alertas
            """
        ).fetchone()["total"]
        rows = conn.execute(
            """
            SELECT
                MAX(d.recebido_em) AS ocorrido_em,
                'pendencia_bloqueada_no_quiosque' AS motivo,
                'Revise a pendencia no quiosque e regularize a marcacao pelo fluxo administrativo.'
                    AS acao_recomendada
            FROM tablet_diagnosticos d
            LEFT JOIN tablet_batidas b ON b.uuid_batida=d.uuid_batida
            WHERE d.evento='sincronizacao_batida_bloqueada_para_regularizacao'
              AND d.uuid_batida <> ''
              AND COALESCE(b.status_aplicacao, '') <> 'aplicado'
            GROUP BY d.dispositivo_id, d.uuid_batida
            ORDER BY ocorrido_em DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return {
        "total": int(str(total or 0)),
        "itens": [_required_row_dict(row) for row in rows],
    }


def resumo_piloto() -> Record:
    init_tablet_piloto_db()
    hoje = datetime.now().date().isoformat()
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM tablet_dispositivos) AS dispositivos,
                (SELECT COUNT(*) FROM tablet_dispositivos WHERE status='ativo') AS dispositivos_ativos,
                (SELECT COUNT(*) FROM tablet_funcionarios WHERE autorizado_piloto=1) AS funcionarios,
                (SELECT COUNT(*) FROM tablet_biometrias WHERE status='ativo') AS biometrias,
                (SELECT COUNT(*) FROM tablet_batidas) AS batidas,
                (SELECT COUNT(*) FROM tablet_batidas WHERE modo='offline') AS batidas_offline,
                (SELECT COUNT(*) FROM tablet_batidas WHERE horario_suspeito=1) AS horario_suspeito,
                (SELECT COUNT(*) FROM tablet_batidas WHERE status_revisao IN ('pendente', 'horario_suspeito')) AS pendentes_revisao,
                (SELECT COUNT(*) FROM tablet_batidas WHERE mapeamento_status='divergente') AS divergencias_mapeamento,
                (SELECT COUNT(*) FROM tablet_batidas WHERE data_hora_local >= ?) AS batidas_hoje,
                (
                    SELECT COUNT(DISTINCT COALESCE(CAST(funcionario_id_sistema AS TEXT), 'anon-' || CAST(id AS TEXT)))
                    FROM tablet_batidas
                    WHERE data_hora_local >= ?
                ) AS pessoas_hoje
            """,
            (hoje, hoje),
        ).fetchone()
    resumo = _required_row_dict(row)
    dispositivos = listar_dispositivos()
    resumo["apk_atencao"] = sum(
        1
        for item in dispositivos
        if _mapping_or_empty(item.get("apk_status")).get("status") != "atualizado"
    )
    filas_reportadas = [
        _mapping_or_empty(item.get("monitoramento")).get("fila_pendente_reportada")
        for item in dispositivos
        if _mapping_or_empty(item.get("monitoramento")).get(
            "fila_pendente_reportada"
        )
        is not None
    ]
    resumo["monitoramento_sync"] = {
        "dispositivos_com_fila_reportada": sum(
            1 for fila in filas_reportadas if int(str(fila or 0)) > 0
        ),
        "fila_pendente_reportada_total": sum(
            int(str(fila or 0)) for fila in filas_reportadas
        ),
        "dispositivos_sem_relato_de_fila": len(dispositivos) - len(filas_reportadas),
        "falhas_sync_consecutivas_total": sum(
            int(
                str(
                    _mapping_or_empty(item.get("monitoramento")).get(
                        "falhas_sync_consecutivas"
                    )
                    or 0
                )
            )
            for item in dispositivos
        ),
        "apurado_em": _now_iso(),
    }
    alertas_fila = listar_alertas_operacionais_fila()
    resumo["alertas_operacionais"] = {
        "pendencias_bloqueadas": alertas_fila["total"],
        "itens": alertas_fila["itens"],
        "apurado_em": _now_iso(),
    }
    resumo["apks_publicados"] = {
        apk_tipo: _apk_publicado_serializado(apk_tipo)
        for apk_tipo in ("portal", "ponto")
    }
    resumo["motor_facial"] = status_motor_facial()
    return resumo
