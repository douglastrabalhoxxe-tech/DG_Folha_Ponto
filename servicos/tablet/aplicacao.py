"""Aplicação da batida do quiosque no ponto oficial."""

import contextlib
import re
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta
from functools import wraps

from modelos import ponto_model as _ponto_model
from nucleo.database import get_conn
from nucleo.jornada import eh_mensalista
from nucleo.noturno import slot_jornada_anterior
from servicos.tablet.acesso import _aplicacao_principal_habilitada
from servicos.tablet.comum import (
    _log_auditoria,
    _normalizar_obra_local,
    _parse_iso,
    _protect_batida_sensitive,
    _required_dispositivo_row_dict,
    _required_tablet_batida_row_dict,
    _validacao_facial_aprovada,
)
from servicos.tablet.tipos import (
    SLOTS_PONTO,
    AplicacaoPontoPrincipalError,
    Record,
    _merge_import_slots,
    _now_iso,
    _proximo_slot,
    _required_row_dict,
    _row_dict,
    _time_to_seconds,
    calcular_mensalista_dia,
    decrypt_ponto_row,
    get_funcionario,
    get_tablet_conn,
    logger,
    registrar_origem,
    upsert_registro,
)


def _calcular_saldos_ponto_principal(
    funcionario_id: int | str | None,
    iso_date: str,
    slots: Iterable[str | None],
    status_dia: str = "Trabalho",
) -> tuple[float, float, float]:
    """Recalcula HE/falta depois de qualquer mudanca nos slots oficiais."""
    funcionario = _row_dict(
        get_funcionario(int(str(funcionario_id)), force_all=True, system_access=True)
    )
    if not funcionario or not eh_mensalista(funcionario):
        return 0.0, 0.0, 0.0

    slot_values = list(slots)
    if len(slot_values) != len(SLOTS_PONTO):
        raise ValueError("Quantidade de horarios invalida para recalculo do ponto.")
    calculo = calcular_mensalista_dia(
        funcionario,
        iso_date,
        slot_values[0],
        slot_values[1],
        slot_values[2],
        slot_values[3],
        slot_values[4],
        slot_values[5],
        status_dia=status_dia,
    )
    return (
        float(str(calculo["extras_50_min"])) / 60.0,
        float(str(calculo["extras_100_min"])) / 60.0,
        float(str(calculo["faltas_min"])) / 60.0,
    )


def _agendar_refresh_analytics_ponto_principal(
    operacao: object,
    funcionario_id: int | str | None=None,
    data_registro: object=None,
):
    """Agenda a atualizacao derivada sem comprometer a batida oficial."""
    try:
        from servicos.jobs_service import jobs_service

        referencia = (
            datetime.fromisoformat(str(data_registro)).date()
            if funcionario_id and data_registro
            else None
        )
        return jobs_service.enqueue_analytics_refresh(
            created_by="tablet-piloto",
            source=f"tablet-ponto-principal:{operacao}",
            funcionario_id=funcionario_id if referencia else None,
            mes=referencia.month if referencia else None,
            ano=referencia.year if referencia else None,
        )
    except Exception:
        logger.exception(
            "Falha ao agendar refresh do Analytics apos %s do ponto facial",
            operacao,
        )
        return None


def _refaz_se_ponto_mudou[**P, R](gravar: Callable[P, R]) -> Callable[P, R]:
    """Outra batida gravou no mesmo dia: rele o registro e decide de novo.

    So serve a funcoes cujo primeiro efeito e o ``upsert_registro`` versionado.
    """

    @wraps(gravar)
    def com_releitura(*args: P.args, **kwargs: P.kwargs) -> R:
        for _ in range(3):
            with contextlib.suppress(_ponto_model.PontoVersionConflict):
                return gravar(*args, **kwargs)
        return gravar(*args, **kwargs)

    return com_releitura


@_refaz_se_ponto_mudou
def _delete_registro_ponto_for_batida(
    batida: Mapping[str, object] | None,
) -> bool:
    batida = _required_row_dict(batida) if batida and not isinstance(batida, dict) else batida
    if not batida:
        return False
    funcionario_id = int(str(batida.get("funcionario_id_sistema") or 0))
    if not funcionario_id:
        return False
    parsed = _parse_iso(str(batida.get("data_hora_local") or ""))
    if not parsed:
        return False
    mark = parsed.strftime("%H:%M:%S")
    iso_date = parsed.date().isoformat()
    existing = _ponto_do_dia(funcionario_id, iso_date)
    if not any(str(existing.get(s) or "")[:5] == mark[:5] for s in SLOTS_PONTO):
        anterior = (parsed.date() - timedelta(days=1)).isoformat()
        registro = _ponto_do_dia(funcionario_id, anterior)
        if any(str(registro.get(s) or "") == mark for s in SLOTS_PONTO):
            iso_date, existing = anterior, registro
    if not existing:
        return False

    slots = [str((existing or {}).get(slot) or "").strip() for slot in SLOTS_PONTO]
    removed = False
    for index, value in enumerate(slots):
        if value == mark:
            slots[index] = ""
            removed = True
            break

    if not removed:
        mark_seconds = _time_to_seconds(mark)
        for index, value in enumerate(slots):
            if value:
                existing_seconds = _time_to_seconds(value)
                if (
                    existing_seconds is not None
                    and abs(existing_seconds - mark_seconds) <= 3 * 60
                ):
                    slots[index] = ""
                    removed = True
                    break

    if not removed:
        return False

    status_dia = str((existing or {}).get("status_dia") or "Trabalho")
    observacao = str((existing or {}).get("observacao") or "")
    horas_extras_50, horas_extras_100, horas_falta = _calcular_saldos_ponto_principal(
        int(str(funcionario_id)),
        iso_date,
        slots,
        status_dia,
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
        horas_extras_50=horas_extras_50,
        horas_extras_100=horas_extras_100,
        horas_falta=horas_falta,
        observacao=observacao,
        usuario="tablet-piloto",
        expected_integrity_hash=str(existing.get("integridade_hash") or ""),
    )
    _agendar_refresh_analytics_ponto_principal(
        "remocao",
        funcionario_id,
        iso_date,
    )
    return True


ORIGIN_SLOT_LABELS = {
    "entrada1": "Entrada 1",
    "saida1": "Saída 1",
    "entrada2": "Entrada 2",
    "saida2": "Saída 2",
    "entrada3": "Entrada 3",
    "saida3": "Saída 3",
}


def _mobile_origin_notes(
    funcionario_id: int | str | None,
    iso_date: str,
    official_slots: Iterable[str | None],
) -> list[str]:
    day_start = str(iso_date)
    day_end = (datetime.fromisoformat(day_start).date() + timedelta(days=1)).isoformat()
    with get_tablet_conn() as conn:
        rows = conn.execute(
            """
            SELECT b.data_hora_local, b.obra_local,
                   d.id AS dispositivo_id, d.nome, d.identificador_unico
            FROM tablet_batidas b
            JOIN tablet_dispositivos d ON d.id=b.dispositivo_id
            WHERE b.funcionario_id_sistema=?
              AND b.data_hora_local >= ?
              AND b.data_hora_local < ?
              AND b.validacao_status IN ('aprovado', 'aprovado_offline')
              AND b.status_revisao <> 'rejeitada'
              AND COALESCE(d.modo_kiosk, 0)=0
            ORDER BY b.data_hora_local, b.id
            """,
            (int(str(funcionario_id)), day_start, day_end),
        ).fetchall()

    slot_by_time = {
        str(value or "").strip(): slot
        for slot, value in zip(SLOTS_PONTO, official_slots, strict=False)
        if str(value or "").strip()
    }
    groups: dict[tuple[int, str, str], list[str]] = {}
    for row in rows:
        parsed = _parse_iso(str(row["data_hora_local"] or ""))
        if not parsed:
            continue
        slot = slot_by_time.get(parsed.strftime("%H:%M:%S"))
        if not slot:
            continue
        nome = str(row["nome"] or row["identificador_unico"] or "nao identificado")
        nome = " ".join(nome.replace("|", "/").split())[:80]
        obra_local = _normalizar_obra_local(row["obra_local"])
        key = (int(str(row["dispositivo_id"])), nome, obra_local)
        groups.setdefault(key, [])
        if slot not in groups[key]:
            groups[key].append(slot)

    notes: list[str] = []
    for (_, nome, obra_local), slots in groups.items():
        labels = [ORIGIN_SLOT_LABELS[slot] for slot in SLOTS_PONTO if slot in slots]
        fields = (
            ", ".join(labels[:-1]) + f" e {labels[-1]}" if len(labels) > 1 else labels[0]
        )
        note = f"{fields}: Ponto móvel - Dispositivo: {nome}"
        if obra_local:
            note += f" - Obra/local: {obra_local}"
        notes.append(note)
    return notes


def _merge_observacao_facial(
    existing: Mapping[str, object] | None,
    mobile_origin_notes: Iterable[str] | None = None,
) -> str:
    current = str((existing or {}).get("observacao") or "").strip()
    parts = [
        part.strip()
        for part in current.split(" | ")
        if part.strip()
        and not part.strip().casefold().startswith("ponto por facial")
        and not part.strip().casefold().startswith("ponto móvel")
        and not part.strip().casefold().startswith("ponto movel")
        and not re.match(
            r"^(?:entrada|sa[ií]da)\s*[123].*:\s*ponto\s+m[oó]vel\b",
            part.strip(),
            flags=re.IGNORECASE,
        )
    ]
    parts.extend(
        str(note).strip() for note in (mobile_origin_notes or []) if str(note).strip()
    )
    return " | ".join(parts)


def _ponto_do_dia(funcionario_id: int, iso_date: str) -> Record:
    with get_conn() as conn:
        raw = conn.execute(
            "SELECT * FROM registros_ponto WHERE funcionario_id=? AND data=?",
            (funcionario_id, iso_date),
        ).fetchone()
    return (decrypt_ponto_row(raw) if raw else None) or {}


def _destino_batida(funcionario_id: int, parsed: datetime) -> tuple[str, int | None]:
    """Dia em que a jornada comecou e, se for o anterior, o slot da batida."""
    iso_date = parsed.date().isoformat()
    hoje = _ponto_do_dia(funcionario_id, iso_date)
    if any(str(hoje.get(slot) or "").strip() for slot in SLOTS_PONTO):
        return iso_date, None
    anterior = (parsed.date() - timedelta(days=1)).isoformat()
    registro = _ponto_do_dia(funcionario_id, anterior)
    slot = slot_jornada_anterior(
        [str(registro.get(campo) or "") for campo in SLOTS_PONTO],
        parsed.hour * 60 + parsed.minute,
    )
    return (anterior, slot) if slot is not None else (iso_date, None)


@_refaz_se_ponto_mudou
def _aplicar_batida_facial_principal(
    funcionario_id: int | str | None,
    data_hora_local: object,
    batida: Mapping[str, object] | None = None,
    usuario: str = "tablet-facial",
) -> Record:
    parsed = _parse_iso(data_hora_local)
    if not parsed:
        raise ValueError("Data/hora facial invalida para o ponto principal.")
    iso_date, slot_anterior = _destino_batida(int(str(funcionario_id)), parsed)
    mark = parsed.strftime("%H:%M:%S")
    existing = _ponto_do_dia(int(str(funcionario_id)), iso_date) or None
    current_slots = [
        str((existing or {}).get(slot) or "").strip() for slot in SLOTS_PONTO
    ]
    mark_seconds = _time_to_seconds(mark)
    near_existing = any(
        existing_seconds is not None
        and mark_seconds is not None
        and abs(mark_seconds - existing_seconds) <= 3 * 60
        for existing_seconds in (_time_to_seconds(value) for value in current_slots)
    )
    tipo_sugerido = str((batida or {}).get("tipo_sugerido") or "").strip().upper()
    tipo = "E" if tipo_sugerido.startswith(("E", "I", "IN", "ENTRADA")) else ("S" if tipo_sugerido.startswith(("S", "O", "OUT", "SAIDA")) else "")
    destino = slot_anterior
    if destino is not None and current_slots[destino]:
        destino = None
    elif destino is None and not near_existing:
        destino = _proximo_slot(current_slots, mark)
    if destino is None:
        merged_slots = _merge_import_slots(existing, [mark], [tipo] if tipo else None)
    else:
        merged_slots = [*current_slots]
        merged_slots[destino] = mark
    if merged_slots == current_slots and not near_existing:
        raise ValueError(
            "O registro principal ja possui todas as marcacoes do dia; a batida facial ficou no historico para revisao."
        )

    mapped_slot = next(
        (
            slot
            for slot, before, after in zip(SLOTS_PONTO, current_slots, merged_slots, strict=False)
            if before != after and after == mark
        ),
        None,
    )
    if not mapped_slot and near_existing:
        candidates = [
            (abs(mark_seconds - existing_seconds), slot)
            for slot, value in zip(SLOTS_PONTO, merged_slots, strict=False)
            for existing_seconds in [_time_to_seconds(value)]
            if existing_seconds is not None and mark_seconds is not None
        ]
        # near_existing implica candidatos não-vazios
        mapped_slot = min(candidates)[1]

    mobile_origin_notes = _mobile_origin_notes(
        funcionario_id,
        iso_date,
        merged_slots,
    )
    status_dia = str((existing or {}).get("status_dia") or "Trabalho")
    horas_extras_50, horas_extras_100, horas_falta = _calcular_saldos_ponto_principal(
        int(str(funcionario_id)),
        iso_date,
        merged_slots,
        status_dia,
    )
    upsert_registro(
        int(str(funcionario_id)),
        iso_date,
        merged_slots[0],
        merged_slots[1],
        merged_slots[2],
        merged_slots[3],
        merged_slots[4],
        merged_slots[5],
        status_dia=status_dia,
        horas_extras_50=horas_extras_50,
        horas_extras_100=horas_extras_100,
        horas_falta=horas_falta,
        observacao=_merge_observacao_facial(
            existing,
            mobile_origin_notes,
        ),
        usuario=usuario,
        expected_integrity_hash=str((existing or {}).get("integridade_hash") or ""),
    )
    batida = batida or {}
    dispositivo = None
    dispositivo_id = batida.get("dispositivo_id")
    if dispositivo_id:
        with get_tablet_conn() as conn:
            row_dispositivo = conn.execute(
                "SELECT * FROM tablet_dispositivos WHERE id=?",
                (int(str(dispositivo_id)),),
            ).fetchone()
            dispositivo = _required_dispositivo_row_dict(row_dispositivo)
    origem = (
        "kiosque_fixo"
        if int(str((dispositivo or {}).get("modo_kiosk") or 0))
        else "ponto_movel"
    )
    registrar_origem(
        int(str(funcionario_id)),
        iso_date,
        mapped_slot,
        merged_slots[SLOTS_PONTO.index(mapped_slot)],
        origem,
        dispositivo_id=int(str(dispositivo_id)) if dispositivo_id else None,
        dispositivo_nome=str(
            (dispositivo or {}).get("nome")
            or (dispositivo or {}).get("identificador_unico")
            or ""
        ),
        obra_local=(
            ""
            if origem == "kiosque_fixo"
            else _normalizar_obra_local(batida.get("obra_local"))
        ),
        referencia_externa=str(batida.get("uuid_batida") or ""),
        detalhes={
            "validacao_status": batida.get("validacao_status") or "",
            "modo": batida.get("modo") or "",
        },
        evento="batida_facial",
        usuario=usuario,
    )
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM registros_ponto WHERE funcionario_id=? AND data=?",
            (int(str(funcionario_id)), iso_date),
        ).fetchone()
    _agendar_refresh_analytics_ponto_principal(
        "aplicacao",
        funcionario_id,
        iso_date,
    )
    return {
        "registro_ponto_id": int(str(row["id"])),
        "data": iso_date,
        "hora": mark,
        "campo": mapped_slot,
        "acao": "duplicada_proxima" if near_existing else "gravada",
    }


def _sincronizar_batida_facial_principal(
    batida: Mapping[str, object],
    usuario: str = "tablet-facial",
) -> Record:
    if not _validacao_facial_aprovada(batida.get("validacao_status")):
        return dict(batida)
    if not _aplicacao_principal_habilitada():
        raise AplicacaoPontoPrincipalError(
            "Gravacao facial no ponto principal esta desabilitada."
        )
    try:
        result = _aplicar_batida_facial_principal(
            int(str(batida.get("funcionario_id_sistema"))),
            batida.get("data_hora_local"),
            batida=batida,
            usuario=usuario,
        )
    except Exception as exc:
        with get_tablet_conn() as conn:
            conn.execute(
                """
                UPDATE tablet_batidas
                SET status_aplicacao='erro', erro_aplicacao=?,
                    mapeamento_status='divergente', mapeamento_observacao=?
                WHERE uuid_batida=?
                """,
                (str(exc)[:500], str(exc)[:500], batida["uuid_batida"]),
            )
            failed = conn.execute(
                "SELECT id FROM tablet_batidas WHERE uuid_batida=?",
                (batida["uuid_batida"],),
            ).fetchone()
            if failed:  # pragma: no branch
                _protect_batida_sensitive(
                    conn,
                    failed["id"],
                    updates={
                        "erro_aplicacao": str(exc)[:500],
                        "mapeamento_observacao": str(exc)[:500],
                    },
                )
        raise AplicacaoPontoPrincipalError(str(exc)) from exc

    applied_at = _now_iso()
    with get_tablet_conn() as conn:
        conn.execute(
            """
            UPDATE tablet_batidas
            SET registro_ponto_id=?, status_aplicacao='aplicado',
                aplicado_principal_em=?, erro_aplicacao='', campo_ponto=?,
                mapeamento_status='mapeado', mapeamento_observacao='',
                status_revisao=CASE
                    WHEN origem='portal' THEN 'aprovada'
                    ELSE status_revisao
                END,
                revisado_por=CASE
                    WHEN origem='portal' THEN ?
                    ELSE revisado_por
                END,
                revisado_em=CASE
                    WHEN origem='portal' THEN ?
                    ELSE revisado_em
                END,
                revisao_tipo=CASE
                    WHEN origem='portal' THEN 'automatica_portal_funcionario'
                    ELSE revisao_tipo
                END
            WHERE uuid_batida=?
            """,
            (
                result["registro_ponto_id"],
                applied_at,
                result["campo"],
                usuario,
                applied_at,
                batida["uuid_batida"],
            ),
        )
        row = conn.execute(
            "SELECT * FROM tablet_batidas WHERE uuid_batida=?",
            (batida["uuid_batida"],),
        ).fetchone()
        _protect_batida_sensitive(
            conn,
            row["id"],
            updates={
                "erro_aplicacao": "",
                "mapeamento_observacao": "",
                "revisado_por": (
                    usuario if str(row["origem"] or "") == "portal" else batida.get("revisado_por") or ""
                ),
            },
        )
        row = conn.execute(
            "SELECT * FROM tablet_batidas WHERE id=?",
            (int(str(row["id"])),),
        ).fetchone()
        _log_auditoria(
            conn,
            "batida",
            str(batida["uuid_batida"]),
            "aplicar_ponto_principal",
            result,
            origem=usuario,
        )
    return _required_tablet_batida_row_dict(row)
