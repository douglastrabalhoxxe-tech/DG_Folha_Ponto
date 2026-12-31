"""Revisão de batidas, divergências e comparação com o ponto oficial."""

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import cast

from nucleo.database import get_conn
from servicos.tablet.aplicacao import (
    ORIGIN_SLOT_LABELS,
    _agendar_refresh_analytics_ponto_principal,
    _calcular_saldos_ponto_principal,
    _delete_registro_ponto_for_batida,
    _destino_batida,
    _ponto_do_dia,
    _refaz_se_ponto_mudou,
    _sincronizar_batida_facial_principal,
)
from servicos.tablet.comum import (
    _batida_pode_aplicar_principal,
    _date_part,
    _hydrate_funcionario_identity,
    _log_auditoria,
    _normalizar_obra_local,
    _parse_iso,
    _protect_batida_sensitive,
    _required_tablet_batida_row_dict,
    _slot_label,
    _slots_from_times,
    _time_part,
    _valid_month_year,
)
from servicos.tablet.tipos import (
    SLOTS_PONTO,
    Record,
    _now_iso,
    _required_row_dict,
    _time_to_seconds,
    decrypt_ponto_row,
    get_tablet_conn,
    init_tablet_piloto_db,
    log_acao,
    registrar_origem,
    upsert_registro,
)


def listar_divergencias_mapeamento(limit: int | str | None=100) -> list[Record]:
    init_tablet_piloto_db()
    limit = max(1, min(int(str(limit or 100)), 300))
    with get_tablet_conn() as conn:
        rows = conn.execute(
            """
            SELECT b.*, f.nome AS funcionario_nome, f.cargo AS funcionario_cargo,
                   d.nome AS dispositivo_nome, d.identificador_unico, d.modo_kiosk
            FROM tablet_batidas b
            LEFT JOIN tablet_funcionarios f
              ON f.funcionario_id_sistema=b.funcionario_id_sistema
            JOIN tablet_dispositivos d ON d.id=b.dispositivo_id
            WHERE b.mapeamento_status='divergente'
            ORDER BY b.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    result: list[Record] = []
    for row in rows:
        item = _hydrate_funcionario_identity(_required_tablet_batida_row_dict(row))
        parsed = _parse_iso(item.get("data_hora_local"))
        official = None
        if parsed and item.get("funcionario_id_sistema"):
            fid = int(str(item["funcionario_id_sistema"]))
            official = _ponto_do_dia(fid, _destino_batida(fid, parsed)[0])
        item["campos_oficiais"] = {
            campo: str((official or {}).get(campo) or "") for campo in SLOTS_PONTO
        }
        result.append(item)
    return result


def confirmar_divergencias_historicas(data_limite: object, usuario: object="admin"):
    """Encerra divergencias antigas sem alterar batidas ou registros oficiais."""
    init_tablet_piloto_db()
    limite = datetime.fromisoformat(str(data_limite)).date().isoformat()
    with get_tablet_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, uuid_batida, funcionario_id_sistema, data_hora_local
            FROM tablet_batidas
            WHERE mapeamento_status='divergente'
              AND substr(data_hora_local, 1, 10) <= ?
            ORDER BY id
            """,
            (limite,),
        ).fetchall()
        for row in rows:
            conn.execute(
                """
                UPDATE tablet_batidas
                SET mapeamento_status='confirmado_historico',
                    mapeamento_observacao='', erro_aplicacao='',
                    status_aplicacao='confirmado_historico'
                WHERE id=?
                """,
                (int(str(row["id"])),),
            )
            _log_auditoria(
                conn,
                "batida",
                row["uuid_batida"],
                "confirmar_divergencia_historica",
                {
                    "batida_id": int(str(row["id"])),
                    "funcionario_id_sistema": row["funcionario_id_sistema"],
                    "data_hora_local": row["data_hora_local"],
                    "data_limite": limite,
                    "criterio": "Pontos anteriores considerados corretos pelo administrador.",
                },
                origem=usuario,
            )
    return len(rows)


@_refaz_se_ponto_mudou
def resolver_divergencia_mapeamento(batida_id: int | str | None, campo: object, usuario: object="admin") -> Record | None:
    init_tablet_piloto_db()
    campo = str(campo or "").strip()
    if campo not in SLOTS_PONTO:
        raise ValueError("Selecione um campo oficial válido.")
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT b.*, d.nome AS dispositivo_nome, d.identificador_unico, d.modo_kiosk
            FROM tablet_batidas b
            JOIN tablet_dispositivos d ON d.id=b.dispositivo_id
            WHERE b.id=?
            """,
            (int(str(batida_id)),),
        ).fetchone()
    if not row:
        return None
    batida = _required_tablet_batida_row_dict(row)
    if not batida.get("funcionario_id_sistema"):
        raise ValueError("A batida não possui funcionário identificado.")
    parsed = _parse_iso(batida.get("data_hora_local"))
    if not parsed:
        raise ValueError("A batida possui data/hora inválida.")
    funcionario_id = int(str(batida["funcionario_id_sistema"]))
    iso_date = _destino_batida(funcionario_id, parsed)[0]
    mark = parsed.strftime("%H:%M:%S")
    with get_conn() as conn:
        raw = conn.execute(
            "SELECT * FROM registros_ponto WHERE funcionario_id=? AND data=?",
            (funcionario_id, iso_date),
        ).fetchone()
    existing = (decrypt_ponto_row(raw) if raw else None) or {}
    slots = [str(existing.get(slot) or "") for slot in SLOTS_PONTO]
    index = SLOTS_PONTO.index(campo)
    current = slots[index]
    current_seconds = _time_to_seconds(current)
    mark_seconds = _time_to_seconds(mark)
    if current and (
        current_seconds is None
        or mark_seconds is None
        or abs(current_seconds - mark_seconds) > 3 * 60
    ):
        raise ValueError(
            f"{ORIGIN_SLOT_LABELS[campo]} já contém {current[:5]}; escolha outro campo ou corrija o registro oficial."
        )
    slots[index] = current or mark
    status_dia = existing.get("status_dia") or "Trabalho"
    h50, h100, hf = _calcular_saldos_ponto_principal(
        funcionario_id, iso_date, slots, status_dia
    )
    upsert_registro(
        funcionario_id,
        iso_date,
        slots[0],
        slots[1],
        slots[2],
        slots[3],
        slots[4],
        slots[5],
        status_dia=status_dia,
        horas_extras_50=h50,
        horas_extras_100=h100,
        horas_falta=hf,
        observacao=str(existing.get("observacao") or ""),
        usuario=str(usuario),
        expected_integrity_hash=str(existing.get("integridade_hash") or ""),
    )
    origem = "kiosque_fixo" if int(str(batida.get("modo_kiosk") or 0)) else "ponto_movel"
    registrar_origem(
        funcionario_id,
        iso_date,
        campo,
        slots[index],
        origem,
        dispositivo_id=batida.get("dispositivo_id"),
        dispositivo_nome=batida.get("dispositivo_nome")
        or batida.get("identificador_unico")
        or "",
        obra_local=(
            ""
            if origem == "kiosque_fixo"
            else _normalizar_obra_local(batida.get("obra_local"))
        ),
        referencia_externa=str(batida.get("uuid_batida") or ""),
        detalhes={"resolucao_manual": True},
        evento="resolucao_divergencia",
        justificativa="Batida vinculada manualmente ao campo oficial.",
        usuario=str(usuario),
    )
    with get_conn() as conn:
        official = conn.execute(
            "SELECT id FROM registros_ponto WHERE funcionario_id=? AND data=?",
            (funcionario_id, iso_date),
        ).fetchone()
    with get_tablet_conn() as conn:
        conn.execute(
            """
            UPDATE tablet_batidas
            SET registro_ponto_id=?, campo_ponto=?, mapeamento_status='mapeado',
                mapeamento_observacao='', status_aplicacao='aplicado',
                aplicado_principal_em=?, erro_aplicacao=''
            WHERE id=?
            """,
            (int(str(official["id"])), campo, _now_iso(), int(str(batida_id))),
        )
        _log_auditoria(
            conn,
            "batida",
            batida_id,
            "resolver_divergencia_mapeamento",
            {"campo": campo, "data": iso_date, "horario": slots[index]},
            origem=usuario,
        )
        updated = conn.execute(
            "SELECT * FROM tablet_batidas WHERE id=?", (int(str(batida_id)),)
        ).fetchone()
    _agendar_refresh_analytics_ponto_principal(
        "resolucao_divergencia",
        funcionario_id,
        iso_date,
    )
    return _required_row_dict(updated)


def excluir_batida(batida_id: int | str | None, origem: object="admin") -> Record | None:
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        row = conn.execute(
            """
            SELECT *
            FROM tablet_batidas
            WHERE id=?
            """,
            (int(str(batida_id)),),
        ).fetchone()
        if not row:
            return None
        item = _required_tablet_batida_row_dict(row)
        if item.get("registro_ponto_id") or str(item.get("status_aplicacao") or "") == "aplicado":
            raise ValueError(
                "Batida aplicada possui evidencia historica protegida e nao pode ser excluida."
            )
        _log_auditoria(
            conn,
            "batida",
            batida_id,
            "excluir",
            {
                "batida_id": int(str(batida_id)),
                "uuid_batida": item.get("uuid_batida") or "",
                "funcionario_id_sistema": item.get("funcionario_id_sistema"),
                "dispositivo_id": item.get("dispositivo_id"),
                "status_aplicacao": item.get("status_aplicacao") or "",
                "status_revisao": item.get("status_revisao") or "",
            },
            origem=origem or "admin",
        )
        conn.execute("DELETE FROM tablet_batidas WHERE id=?", (int(str(batida_id)),))
    return item


def atualizar_revisao_batida(batida_id: int | str | None, payload: Mapping[str, object] | None, origem: object="admin") -> Record | None:
    init_tablet_piloto_db()
    status = str((payload or {}).get("status_revisao") or "").strip()
    if status not in {
        "pendente",
        "revisada",
        "rejeitada",
        "aprovada",
        "horario_suspeito",
    }:
        raise ValueError("Status de revisao invalido.")
    motivo = str((payload or {}).get("motivo_rejeicao") or "").strip()
    observacao = str((payload or {}).get("observacao") or "").strip()
    revisado_em = _now_iso()
    revisor = str(origem or "admin").strip() or "admin"
    remover_ponto_oficial = False
    with get_tablet_conn() as conn:
        cur = conn.execute(
            """
            UPDATE tablet_batidas
            SET status_revisao=?, motivo_rejeicao=?, observacao=?,
                revisado_por=?, revisado_em=?, revisao_tipo='manual'
            WHERE id=?
            """,
            (status, motivo, observacao, revisor, revisado_em, int(str(batida_id))),
        )
        if not cur.rowcount:
            return None
        row = conn.execute(
            "SELECT * FROM tablet_batidas WHERE id=?", (int(str(batida_id)),)
        ).fetchone()
        _protect_batida_sensitive(
            conn,
            batida_id,
            updates={
                "motivo_rejeicao": motivo,
                "observacao": observacao,
                "revisado_por": revisor,
            },
        )
        row = conn.execute(
            "SELECT * FROM tablet_batidas WHERE id=?", (int(str(batida_id)),)
        ).fetchone()
        _log_auditoria(
            conn,
            "batida",
            batida_id,
            "atualizar_revisao",
            {
                "status_revisao": status,
                "motivo_rejeicao": motivo,
                "observacao": observacao,
                "revisado_por": revisor,
                "revisado_em": revisado_em,
            },
            origem=revisor,
        )
        if status == "rejeitada" and row and row["registro_ponto_id"]:
            remover_ponto_oficial = True
    item = _required_tablet_batida_row_dict(row)
    if status == "rejeitada" and remover_ponto_oficial and item:
        _delete_registro_ponto_for_batida(item)
        with get_tablet_conn() as conn:
            conn.execute(
                "UPDATE tablet_batidas SET registro_ponto_id=NULL, status_aplicacao='nao_aplicavel', aplicado_principal_em='', erro_aplicacao='' WHERE id=?",
                (int(str(batida_id)),),
            )
            row = conn.execute(
                "SELECT * FROM tablet_batidas WHERE id=?", (int(str(batida_id)),)
            ).fetchone()
        item = _required_tablet_batida_row_dict(row)
    log_acao(
        revisor,
        "REVISAO_PONTO_MOVEL",
        "tablet_batidas",
        registro_id=int(str(batida_id)),
        detalhes={
            "batida_id": int(str(batida_id)),
            "funcionario_id_sistema": item.get("funcionario_id_sistema"),
            "dispositivo_id": item.get("dispositivo_id"),
            "status_revisao": status,
            "motivo_rejeicao": motivo,
            "observacao": observacao,
            "obra_local": item.get("obra_local") or "",
            "revisado_por": revisor,
            "revisado_em": revisado_em,
        },
    )
    if status in {"revisada", "aprovada"} and _batida_pode_aplicar_principal(item):
        item = _sincronizar_batida_facial_principal(item, usuario=revisor)
    return item


def _batidas_por_dia(mes: int | str | None, ano: int | str | None) -> dict[tuple[int, str], Record]:
    mes = int(str(mes))
    ano = int(str(ano))
    inicio = f"{ano:04d}-{mes:02d}-01"
    fim = f"{ano + 1:04d}-01-01" if mes == 12 else f"{ano:04d}-{mes + 1:02d}-01"
    with get_tablet_conn() as conn:
        rows = conn.execute(
            """
            SELECT b.*, f.nome AS funcionario_nome, f.cargo AS funcionario_cargo,
                   d.nome AS dispositivo_nome
            FROM tablet_batidas b
            LEFT JOIN tablet_funcionarios f
              ON f.funcionario_id_sistema = b.funcionario_id_sistema
            JOIN tablet_dispositivos d
              ON d.id = b.dispositivo_id
            WHERE b.data_hora_local >= ?
              AND b.data_hora_local < ?
              AND b.status_revisao <> 'rejeitada'
              AND NOT (
                  b.validacao_status IN ('aprovado', 'aprovado_offline')
                  AND b.status_aplicacao IN ('pendente', 'pendente_aprovacao', 'erro')
              )
            ORDER BY b.funcionario_id_sistema, b.data_hora_local
            """,
            (inicio, fim),
        ).fetchall()
    grupos: dict[tuple[int, str], Record] = {}
    for row in rows:
        item = _hydrate_funcionario_identity(_required_tablet_batida_row_dict(row))
        data = _date_part(item.get("data_hora_local"))
        if not data or not item.get("funcionario_id_sistema"):
            continue
        key = (int(str(item["funcionario_id_sistema"])), data)
        grupos.setdefault(
            key,
            {
                "funcionario_id": int(str(item["funcionario_id_sistema"])),
                "funcionario_nome": item.get("funcionario_nome") or "Nao identificado",
                "data": data,
                "batidas": [],
            },
        )
        cast(list[Record], grupos[key]["batidas"]).append(item)
    return grupos


def _registros_oficiais(keys: Iterable[tuple[int, str]]) -> dict[tuple[int, str], Record]:
    if not keys:
        return {}
    por_funcionario: dict[int, list[str]] = {}
    for funcionario_id, data in keys:
        por_funcionario.setdefault(funcionario_id, []).append(data)
    result: dict[tuple[int, str], Record] = {}
    with get_conn() as conn:
        for funcionario_id, datas in por_funcionario.items():
            placeholders = ",".join("?" for _ in datas)
            rows = conn.execute(
                f"""
                SELECT *
                FROM registros_ponto
                WHERE funcionario_id=?
                  AND data IN ({placeholders})
                """,
                [funcionario_id, *datas],
            ).fetchall()
            for row in rows:
                item = decrypt_ponto_row(row)
                if item is None:
                    continue
                result[(int(str(item["funcionario_id"])), item["data"])] = item
    return result


def comparar_com_ponto_oficial(mes: int | str | None=None, ano: int | str | None=None) -> Record:
    mes, ano = _valid_month_year(mes, ano)
    init_tablet_piloto_db()
    grupos = _batidas_por_dia(mes, ano)
    oficiais = _registros_oficiais(grupos.keys())
    itens: list[Record] = []
    for key, grupo in sorted(
        grupos.items(), key=lambda item: (item[0][1], item[1]["funcionario_nome"])
    ):
        batidas_grupo = cast(list[Record], grupo["batidas"])
        times: list[str] = sorted(
            filter(
                None, (_time_part(b.get("data_hora_local")) for b in batidas_grupo)
            )
        )
        sugerido = _slots_from_times(times)
        oficial = oficiais.get(key)
        oficial_slots = {
            slot: (oficial or {}).get(slot, "") or "" for slot in SLOTS_PONTO
        }
        conflitos: list[Record] = []
        preenchimentos: list[Record] = []
        iguais: list[str] = []
        for slot in SLOTS_PONTO:
            if (
                sugerido[slot]
                and oficial_slots[slot]
                and sugerido[slot][:5] != oficial_slots[slot][:5]
            ):
                conflitos.append(
                    {
                        "campo": slot,
                        "campo_label": _slot_label(slot),
                        "oficial": oficial_slots[slot],
                        "piloto": sugerido[slot],
                    }
                )
            elif sugerido[slot] and not oficial_slots[slot]:
                preenchimentos.append(
                    {
                        "campo": slot,
                        "campo_label": _slot_label(slot),
                        "piloto": sugerido[slot],
                    }
                )
            elif sugerido[slot] and oficial_slots[slot]:
                iguais.append(slot)
        status = "sem_registro_oficial" if not oficial else "compativel"
        if conflitos:
            status = "conflito"
        elif preenchimentos and oficial:
            status = "oficial_incompleto"
        elif not preenchimentos and not conflitos and iguais:
            status = "igual"
        itens.append(
            {
                "funcionario_id": grupo["funcionario_id"],
                "funcionario_nome": grupo["funcionario_nome"],
                "data": grupo["data"],
                "status": status,
                "batidas_piloto": times,
                "sugerido": sugerido,
                "oficial": oficial_slots,
                "tem_registro_oficial": bool(oficial),
                "conflitos": conflitos,
                "preenchimentos": preenchimentos,
                "batidas_suspeitas": sum(
                    1
                    for b in batidas_grupo
                    if int(str(b.get("horario_suspeito") or 0)) == 1
                ),
                "batidas_offline": sum(
                    1 for b in batidas_grupo if b.get("modo") == "offline"
                ),
            }
        )
    resumo = {
        "total_dias": len(itens),
        "sem_registro_oficial": sum(
            1 for item in itens if item["status"] == "sem_registro_oficial"
        ),
        "oficial_incompleto": sum(
            1 for item in itens if item["status"] == "oficial_incompleto"
        ),
        "conflitos": sum(1 for item in itens if item["status"] == "conflito"),
        "iguais": sum(1 for item in itens if item["status"] == "igual"),
        "horario_suspeito": sum(item["batidas_suspeitas"] for item in itens),
        "batidas_offline": sum(item["batidas_offline"] for item in itens),
    }
    return {"mes": mes, "ano": ano, "resumo": resumo, "itens": itens}


def simular_mescla_piloto(mes: int | str | None=None, ano: int | str | None=None) -> Record:
    comparacao = comparar_com_ponto_oficial(mes, ano)
    acoes: list[Record] = []
    bloqueios: list[Record] = []
    for item in cast(list[Record], comparacao["itens"]):
        if item["conflitos"]:
            bloqueios.append(
                {
                    "funcionario_id": item["funcionario_id"],
                    "funcionario_nome": item["funcionario_nome"],
                    "data": item["data"],
                    "motivo": "Registro oficial ja possui horario diferente. Simulacao nao sobrescreve.",
                    "conflitos": item["conflitos"],
                }
            )
        for campo in cast(list[Record], item["preenchimentos"]):
            acoes.append(
                {
                    "funcionario_id": item["funcionario_id"],
                    "funcionario_nome": item["funcionario_nome"],
                    "data": item["data"],
                    "campo": campo["campo"],
                    "campo_label": campo["campo_label"],
                    "valor": campo["piloto"],
                    "acao": (
                        "criaria_registro"
                        if not item["tem_registro_oficial"]
                        else "preencheria_campo_vazio"
                    ),
                }
            )
    return {
        "mes": comparacao["mes"],
        "ano": comparacao["ano"],
        "resumo": {
            "acoes_seguras": len(acoes),
            "bloqueios_sobrescrita": len(bloqueios),
            "escrita_oficial_habilitada": False,
        },
        "acoes": acoes,
        "bloqueios": bloqueios,
        "observacao": "Simulacao apenas. Nenhum registro oficial foi criado ou alterado.",
    }


def aplicar_mescla_controlada_piloto(payload: Mapping[str, object] | None=None):
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        config = conn.execute("""
            SELECT valor
            FROM tablet_configuracoes
            WHERE chave='aplicacao_producao_habilitada'
            """).fetchone()
        _log_auditoria(
            conn,
            "mescla",
            "producao",
            "tentativa_bloqueada",
            {"motivo": "aplicacao_producao_habilitada=0"},
        )
    if not config or str(config["valor"]) != "1":
        raise PermissionError(
            "Aplicacao no ponto oficial esta desativada no piloto. "
            "Use apenas a simulacao de mescla ate a validacao final."
        )
    raise PermissionError(
        "Aplicacao no ponto oficial ainda nao foi liberada neste ambiente."
    )
