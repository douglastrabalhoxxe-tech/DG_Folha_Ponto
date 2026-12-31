import configparser
import re
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from modelos.funcionarios_model import get_funcionario, get_funcionarios
from modelos.ponto_model import upsert_registro
from nucleo import paths
from nucleo.database import get_conn
from nucleo.noturno import INICIO_JORNADA_NOTURNA, slot_jornada_anterior
from nucleo.ponto_integrity import decrypt_ponto_row
from nucleo.utils import row_to_dict, rows_to_list
from servicos import ponto_service
from servicos.ponto_origem_service import registrar_origem

PONTO_SLOT_FIELDS = ("entrada1", "saida1", "entrada2", "saida2", "entrada3", "saida3")
PONTO_DUPLICATE_TOLERANCE_SECONDS = 3 * 60
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?$")
BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = paths.config_file()
DEFAULT_EXPECTED_SCHEDULE = {
    "entrada1": "07:30",
    "saida1": "11:45",
    "entrada2": "13:30",
    "saida2": "18:00",
}


def decode_import_bytes(data: Any) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="replace")


def funcionario_options() -> list[dict[str, Any]]:
    funcionarios = rows_to_list(get_funcionarios(apenas_ativos=False))
    return [
        {
            "id": int(func["id"]),
            "nome": func.get("nome", ""),
            "status": func.get("status", ""),
            "ativo": int(func.get("ativo", 0) or 0),
            "relogio_id": func.get("relogio_id") or func["id"],
        }
        for func in funcionarios
    ]


def build_import_preview(text: Any, source_label: Any) -> dict[str, Any]:
    records, parse_meta = _parse_import_text(text)
    funcionarios = funcionario_options()
    proposal: list[dict[str, Any]] = []
    for (relogio_id, nome_relogio, iso_date), times_tipo in records.items():
        matched, match_status, match_message = _match_funcionario(
            relogio_id,
            nome_relogio,
            funcionarios,
        )
        matched_is_active = bool(matched and int(matched.get("ativo", 0) or 0) == 1)
        funcionario_id = matched["id"] if matched and matched_is_active else ""
        if matched and not matched_is_active:
            match_status = "inactive"
            match_message = "Funcionário inativo no sistema; será ignorado se não for ajustado."
        # times_tipo is list of (time, tipo) - preserve order, don't sort!
        times_only = [t for t, _ in times_tipo]
        tipos_only = [tp for _, tp in times_tipo]
        proposal.append(
            {
                "relogio_id": relogio_id,
                "nome_relogio": nome_relogio,
                "data": iso_date,
                "times": times_only,
                "tipos": tipos_only,
                "funcionario_id": funcionario_id,
                "funcionario_nome": matched["nome"] if matched else "",
                "funcionario_status": matched.get("status", "") if matched else "",
                "match_status": match_status,
                "match_message": match_message,
            }
        )

    proposal.sort(key=lambda item: (item["data"], item["nome_relogio"].lower(), item["relogio_id"]))
    existing_keys = _existing_ponto_keys(proposal)
    for item in proposal:
        fid = int(item["funcionario_id"] or 0)
        item["already_exists"] = bool(fid and (fid, item["data"]) in existing_keys)

    matched_count = sum(1 for item in proposal if item["funcionario_id"])
    existing_count = sum(1 for item in proposal if item.get("already_exists"))
    id_matched_count = sum(
        1 for item in proposal
        if item.get("match_message") == "Reconhecido pelo ID do relógio."
    )
    return {
        "ok": True,
        "proposal": proposal,
        "funcionarios": funcionarios,
        "meta": {
            "source": source_label,
            "rows": len(proposal),
            "matched": matched_count,
            "unmatched": len(proposal) - matched_count,
            "existing": existing_count,
            "matched_by_clock_id": id_matched_count,
            "matched_by_name": matched_count - id_matched_count,
            "horarios_esperados": expected_schedule_config(),
            **parse_meta,
        },
    }


def build_inconsistencias(mes: Any, ano: Any) -> dict[str, Any]:
    funcionarios = funcionario_options()
    nomes = {int(func["id"]): func for func in funcionarios}
    ativos = [func for func in funcionarios if func.get("status") == "Ativo"]

    with get_conn() as conn:
        rows_mes = conn.execute(
            """
            SELECT funcionario_id, data, entrada1, saida1, entrada2, saida2, entrada3, saida3
            FROM registros_ponto
            WHERE mes=? AND ano=?
            ORDER BY data, funcionario_id
            """,
            (mes, ano),
        ).fetchall()

    com_ponto = {int(row["funcionario_id"]) for row in rows_mes}
    sem_ponto: list[dict[str, object]] = [
        {
            "funcionario_id": int(func["id"]),
            "nome": func["nome"],
            "relogio_id": func.get("relogio_id") or func["id"],
        }
        for func in ativos
        if int(func["id"]) not in com_ponto
    ]
    batidas_impares: list[dict[str, Any]] = []
    for row in rows_mes:
        marks = [
            row[field]
            for field in PONTO_SLOT_FIELDS
            if str(row[field] or "").strip()
        ]
        if len(marks) % 2 == 1:
            func = nomes.get(int(row["funcionario_id"]), {})
            batidas_impares.append({
                "funcionario_id": int(row["funcionario_id"]),
                "nome": func.get("nome", ""),
                "data": row["data"],
                "marcacoes": marks,
            })

    sem_id_relogio: list[dict[str, object]] = [
        {
            "funcionario_id": int(func["id"]),
            "nome": func["nome"],
        }
        for func in ativos
        if not func.get("relogio_id")
    ]

    return {
        "mes": mes,
        "ano": ano,
        "summary": {
            "ativos_sem_ponto": len(sem_ponto),
            "batidas_impares": len(batidas_impares),
            "sem_id_relogio": len(sem_id_relogio),
        },
        "ativos_sem_ponto": sem_ponto[:50],
        "batidas_impares": batidas_impares[:50],
        "sem_id_relogio": sem_id_relogio[:50],
    }


def build_ponto_pendencias(mes: Any, ano: Any) -> dict[str, Any]:
    funcionarios = funcionario_options()
    nomes = {int(func["id"]): func for func in funcionarios}
    ativos = {
        int(func["id"])
        for func in funcionarios
        if int(func.get("ativo", 0) or 0) == 1 and func.get("status") == "Ativo"
    }
    pendencias: list[dict[str, Any]] = []

    with get_conn() as conn:
        rows_mes = conn.execute(
            """
            SELECT *
            FROM registros_ponto
            WHERE mes=? AND ano=? AND data < ?
            ORDER BY data, funcionario_id
            """,
            (mes, ano, date.today().isoformat()),
        ).fetchall()

    for raw_row in rows_mes:
        row = decrypt_ponto_row(raw_row)
        fid = int(str(row["funcionario_id"]))
        if fid not in ativos:
            continue
        func = nomes.get(fid, {})
        slots = _existing_slots(row)
        for item in _turnos_incompletos_from_slots(fid, func.get("nome", ""), row["data"], slots):
            pendencias.append({
                **item,
                "tipo": "turno_incompleto",
                "descricao": f"{item['turno']} sem {item['campo_faltando']}",
                "status_dia": row.get("status_dia") or "Trabalho",
                "observacao": row.get("observacao") or "",
                "href": f"/ponto?fid={fid}&mes={mes}&ano={ano}&data={row['data']}",
            })

    pendencias.sort(key=lambda item: (item["data"], item["funcionario_nome"], item["turno"]))
    sem_justificativa = sum(1 for item in pendencias if not str(item.get("observacao") or "").strip())
    return {
        "mes": mes,
        "ano": ano,
        "summary": {
            "total": len(pendencias),
            "turnos_incompletos": len(pendencias),
            "sem_justificativa": sem_justificativa,
        },
        "pendencias": pendencias,
        "avisos": _avisos_do_periodo(ativos, nomes, mes, ano),
    }


def _avisos_do_periodo(
    ativos: set[int], nomes: dict[int, Any], mes: Any, ano: Any
) -> list[dict[str, Any]]:
    """Jornada fora do esperado; batida faltando ja esta nas pendencias."""
    from servicos.avisos_ponto_service import listar_avisos

    saida: list[dict[str, Any]] = []
    for fid in sorted(ativos):
        for aviso in listar_avisos(fid, int(mes), int(ano)):
            textos = [t for t in aviso["avisos"] if not t.startswith("Falta a")]
            if textos:
                saida.append({
                    **aviso,
                    "avisos": textos,
                    "funcionario_nome": nomes.get(fid, {}).get("nome", ""),
                    "href": f"/ponto?fid={fid}&mes={mes}&ano={ano}&data={aviso['data']}",
                })
    return sorted(saida, key=lambda item: (item["data"], item["funcionario_nome"]))


def apply_import_items(items: Any, usuario: Any = "import") -> dict[str, Any]:
    valid_ids = {
        int(func["id"])
        for func in funcionario_options()
        if int(func.get("ativo", 0) or 0) == 1
    }
    results: dict[str, Any] = {
        "processed": 0,
        "skipped": 0,
        "overwritten": 0,
        "errors": [],
        "items": [],
        "turnos_incompletos": [],
    }
    # A saída depois da meia-noite depende do dia anterior já estar gravado.
    ordenados = sorted(
        items, key=lambda item: str(item.get("data") or "") if isinstance(item, dict) else ""
    )
    validos = [item for item in ordenados if isinstance(item, dict)]
    importados: dict[tuple[int, str], dict[str, Any]] = {}
    for item in ordenados:
        try:
            _apply_import_item(item, valid_ids, results, usuario, validos, importados)
        except Exception as exc:
            results["errors"].append({"item": item, "error": str(exc)})
    return results


def expected_schedule_config() -> dict[str, str]:
    cfg = configparser.ConfigParser()
    cfg.read(CONFIG_PATH, encoding="utf-8")
    schedule: dict[str, str] = {}
    for key, default in DEFAULT_EXPECTED_SCHEDULE.items():
        value = cfg.get("jornada", key, fallback=default).strip()
        schedule[key] = value if TIME_RE.match(value) else default
    return schedule


def save_expected_schedule_config(payload: Any) -> dict[str, str]:
    schedule: dict[str, str] = {}
    payload_map = cast(dict[str, Any], payload or {})
    for key in DEFAULT_EXPECTED_SCHEDULE:
        value = str(payload_map.get(key) or "").strip()
        if not TIME_RE.match(value):
            raise ValueError(f"Horário inválido para {key}.")
        schedule[key] = value[:5]

    cfg = configparser.ConfigParser()
    cfg.read(CONFIG_PATH, encoding="utf-8")
    if "jornada" not in cfg:
        cfg["jornada"] = {}
    for key, value in schedule.items():
        cfg["jornada"][key] = value
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        cfg.write(f)
    return schedule


def _apply_import_item(
    item: dict[str, Any],
    valid_ids: set[int],
    results: dict[str, Any],
    usuario: Any,
    items: list[dict[str, Any]],
    importados: dict[tuple[int, str], dict[str, Any]],
) -> None:
    fid_raw = item.get("funcionario_id")
    if not fid_raw:
        results["skipped"] += 1
        results["items"].append({
            "status": "skipped",
            "data": item.get("data"),
            "nome_relogio": item.get("nome_relogio", ""),
            "motivo": "Funcionário não reconhecido",
        })
        return

    fid = int(fid_raw)
    if fid not in valid_ids:
        raise ValueError("Funcionário inválido para importação.")

    iso_date = str(item.get("data") or "")
    datetime.strptime(iso_date, "%Y-%m-%d")
    times, tipos = _batidas_do_item(item)
    for time_value in times:
        if not TIME_RE.match(time_value):
            raise ValueError(f"Horário inválido: {time_value}")

    existing_row = _registro_do_dia(fid, iso_date)
    existed = existing_row is not None
    if not any(_existing_slots(existing_row)):
        restantes, tipos = _juntar_ao_dia_anterior(
            item, fid, iso_date, times, tipos, results, usuario, importados
        )
        if times and not restantes:
            return
        times = restantes
    if existed and not _registro_do_terminal(existing_row):
        incompletos = _turnos_incompletos_from_slots(
            fid,
            item.get("funcionario_nome", ""),
            iso_date,
            _existing_slots(existing_row),
        )
        results["turnos_incompletos"].extend(incompletos)
        results["skipped"] += 1
        results["items"].append({
            "status": "existing_skipped",
            "funcionario_id": fid,
            "funcionario_nome": item.get("funcionario_nome", ""),
            "data": iso_date,
            "marcacoes": times,
            "turnos_incompletos": incompletos,
            "motivo": "Registro ja existente preservado; correcao manual nao foi sobrescrita.",
        })
        return

    if _segue_ordem_do_terminal(existing_row, fid, iso_date, times, items):
        slots = _slots_em_ordem(_existing_slots(existing_row), times)
    else:
        slots = _merge_import_slots(existing_row, times, tipos)
    incompletos = _turnos_incompletos_from_slots(
        fid,
        item.get("funcionario_nome", ""),
        iso_date,
        slots,
    )
    results["turnos_incompletos"].extend(incompletos)

    _gravar_slots(fid, iso_date, existing_row, slots, item, usuario)
    results["processed"] += 1
    resultado = {
        "status": "merged_facial" if existed else "created",
        "funcionario_id": fid,
        "funcionario_nome": item.get("funcionario_nome", ""),
        "data": iso_date,
        "marcacoes": times,
        "marcacoes_salvas": [value for value in slots if value],
        "turnos_incompletos": incompletos,
    }
    results["items"].append(resultado)
    importados[(fid, iso_date)] = resultado


def _batidas_do_item(item: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Horários e tipos (E/S) do item, sem repetição e na ordem do arquivo."""
    raw_times = cast(list[Any], item.get("times") or [])
    raw_tipos = cast(list[Any], item.get("tipos") or [])
    # Preserve order and pair times with tipos - don't sort!
    seen_times: set[str] = set()
    times: list[str] = []
    tipos: list[str] = []
    for idx, time_value in enumerate(raw_times):
        t = str(time_value).strip()[:8]
        tipo = raw_tipos[idx] if idx < len(raw_tipos) else ""
        tp = str(tipo).strip().upper()
        if t and t not in seen_times:
            seen_times.add(t)
            times.append(t)
            tipos.append(tp if tp in ("E", "S") else "")
    return times, tipos


def _registro_do_dia(fid: int, iso_date: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        raw = conn.execute(
            "SELECT * FROM registros_ponto WHERE funcionario_id=? AND data=?",
            (fid, iso_date),
        ).fetchone()
    return cast(dict[str, Any], decrypt_ponto_row(raw)) if raw else None


def _registro_do_terminal(registro: dict[str, Any] | None) -> bool:
    observacao = str((registro or {}).get("observacao") or "")
    return any(
        marca in observacao for marca in ("Ponto por facial", "Ponto móvel", "Ponto movel")
    )


def _batidas_da_vespera(slots: list[str], times: list[str]) -> tuple[list[str], list[str]]:
    """Completa os horários do dia anterior com as batidas que pertencem a ele.

    Mesma regra do terminal: só as primeiras batidas do dia podem voltar, uma a
    uma. Devolve os horários completados e as batidas usadas (ou repetidas).
    """
    completos = slots[:]
    usadas: list[str] = []
    for mark in sorted(times):
        slot = slot_jornada_anterior(completos, int(mark[:2]) * 60 + int(mark[3:5]))
        if slot is None:
            break
        completos[slot] = completos[slot] or mark
        usadas.append(mark)
    return completos, usadas


def _compactar(slots: list[str]) -> list[str]:
    usados = [valor for valor in slots if valor and valor != "FALTA"]
    return usados + [""] * (len(slots) - len(usados))


def _juntar_ao_dia_anterior(
    item: dict[str, Any],
    fid: int,
    iso_date: str,
    times: list[str],
    tipos: list[str],
    results: dict[str, Any],
    usuario: Any,
    importados: dict[tuple[int, str], dict[str, Any]],
) -> tuple[list[str], list[str]]:
    """Leva a saída de depois da meia-noite para o dia em que o turno começou.

    Devolve as batidas que ficam no próprio dia. Um registro anterior que não
    veio desta importação nem do terminal, ou de mês fechado, é preservado: a
    batida só é avisada.
    """
    anterior = (date.fromisoformat(iso_date) - timedelta(days=1)).isoformat()
    registro = _registro_do_dia(fid, anterior)
    resultado = importados.get((fid, anterior))
    editavel = resultado is not None or (
        _registro_do_terminal(registro)
        and not ponto_service.periodo_esta_fechado(int(anterior[5:7]), int(anterior[:4]))
    )
    antes = _existing_slots(registro)
    if not editavel:
        antes = _compactar(antes)
    slots, usadas = _batidas_da_vespera(antes, times)
    if not usadas:
        return times, tipos

    nome = item.get("funcionario_nome", "")
    novas = [mark for mark in usadas if mark in slots and mark not in antes]
    lista = ", ".join(usadas)
    status = "turno_noturno"
    if not novas:
        motivo = f"Batida {lista} já registrada no turno de {anterior}."
    elif editavel:
        motivo = f"Batida {lista} gravada em {anterior}, dia em que o turno começou."
        _gravar_slots(fid, anterior, registro, slots, item, usuario)
        incompletos = _turnos_incompletos_from_slots(fid, nome, anterior, slots)
        results["turnos_incompletos"] = [
            pendente
            for pendente in results["turnos_incompletos"]
            if (pendente["funcionario_id"], pendente["data"]) != (fid, anterior)
        ] + incompletos
        if resultado is None:
            resultado = {
                "status": "merged_facial",
                "funcionario_id": fid,
                "funcionario_nome": nome,
                "data": anterior,
                "marcacoes": [],
            }
            results["processed"] += 1
            results["items"].append(resultado)
            importados[(fid, anterior)] = resultado
        resultado["marcacoes"] = [*resultado["marcacoes"], *usadas]
        resultado["marcacoes_salvas"] = [value for value in slots if value]
        resultado["turnos_incompletos"] = incompletos
    else:
        status = "existing_skipped"
        motivo = (
            f"Batida {lista} pertence ao turno de {anterior}, que já estava registrado e foi "
            "preservado. Confira e complete esse dia manualmente."
        )
        results["skipped"] += 1
        results["turnos_incompletos"].extend(
            _turnos_incompletos_from_slots(fid, nome, anterior, _existing_slots(registro))
        )
    results["items"].append({
        "status": status,
        "funcionario_id": fid,
        "funcionario_nome": nome,
        "data": iso_date,
        "marcacoes": usadas,
        "motivo": motivo,
    })
    restantes = [
        (mark, tipo) for mark, tipo in zip(times, tipos, strict=True) if mark not in usadas
    ]
    return [mark for mark, _ in restantes], [tipo for _, tipo in restantes]


def _segue_ordem_do_terminal(
    existing_row: dict[str, Any] | None,
    fid: int,
    iso_date: str,
    times: list[str],
    items: list[dict[str, Any]],
) -> bool:
    """Jornada noturna ou que termina depois da meia-noite no mesmo arquivo."""
    atuais = _existing_slots(existing_row)
    segundos = [_time_to_seconds(mark) for mark in [*atuais, *times]]
    if min((s for s in segundos if s is not None), default=0) >= INICIO_JORNADA_NOTURNA * 60:
        return True
    seguinte = (date.fromisoformat(iso_date) + timedelta(days=1)).isoformat()
    slots = _slots_em_ordem(atuais, times)
    return any(
        _batidas_da_vespera(
            slots, [mark for mark in _batidas_do_item(outro)[0] if TIME_RE.match(mark)]
        )[1]
        for outro in items
        if str(outro.get("funcionario_id") or "") == str(fid) and outro.get("data") == seguinte
    )


def _slots_em_ordem(slots: list[str], times: list[str]) -> list[str]:
    """Encaixa as batidas uma a uma, como o terminal faz."""
    atuais = slots[:]
    for mark in sorted(times):
        segundos = _time_to_seconds(mark)
        repetida = any(
            usado is not None
            and segundos is not None
            and abs(segundos - usado) <= PONTO_DUPLICATE_TOLERANCE_SECONDS
            for usado in map(_time_to_seconds, atuais)
        )
        destino = None if repetida else _proximo_slot(atuais, mark)
        if destino is None:
            atuais = _merge_import_slots(dict(zip(PONTO_SLOT_FIELDS, atuais, strict=True)), [mark])
        else:
            atuais[destino] = mark
    return atuais


def _proximo_slot(slots: list[str], mark: str) -> int | None:
    """Batida posterior a tudo o que ha no dia vai para o campo seguinte."""
    usados = [i for i, valor in enumerate(slots) if valor]
    if not usados:
        return 0
    ultimo = _time_to_seconds(slots[usados[-1]])
    atual = _time_to_seconds(mark)
    if usados[-1] >= 5 or ultimo is None or atual is None or atual <= ultimo:
        return None
    return usados[-1] + 1


def _gravar_slots(
    fid: int,
    iso_date: str,
    existing_row: dict[str, Any] | None,
    slots: list[str],
    item: dict[str, Any],
    usuario: Any,
) -> None:
    e1, s1, e2, s2, e3, s3 = slots
    status_dia = str((existing_row or {}).get("status_dia") or "Trabalho")
    h50, h100, hf = _calculate_import_extras(fid, iso_date, slots, status_dia)
    import_note = (
        f"Importado do relógio ponto. "
        f"ID relógio: {item.get('relogio_id', '')}; "
        f"Nome relógio: {item.get('nome_relogio', '')}"
    )
    observacao = _merge_observacao(existing_row, existing_row is not None, import_note)
    upsert_registro(
        fid,
        iso_date,
        e1 or "",
        s1 or "",
        e2 or "",
        s2 or "",
        e3 or "",
        s3 or "",
        status_dia,
        h50 / 60.0,
        h100 / 60.0,
        hf / 60.0,
        observacao,
        usuario=usuario,
        expected_integrity_hash=str((existing_row or {}).get("integridade_hash") or ""),
    )
    previous_slots = _existing_slots(existing_row)
    for campo, previous, current in zip(PONTO_SLOT_FIELDS, previous_slots, slots, strict=False):
        if not current or current == previous:
            continue
        registrar_origem(
            fid,
            iso_date,
            campo,
            current,
            "importacao_relogio",
            dispositivo_nome=str(item.get("nome_relogio") or "Relógio ponto"),
            referencia_externa=str(item.get("relogio_id") or ""),
            detalhes={
                "relogio_id": item.get("relogio_id"),
                "nome_relogio": item.get("nome_relogio", ""),
            },
            evento="importacao",
            usuario=usuario,
        )


def _normalize_name(value: Any) -> str:
    normalized = unicodedata.normalize("NFKD", str(value or ""))
    without_accents = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", without_accents.lower()).strip()


def _match_funcionario(
    relogio_id: Any,
    nome_relogio: Any,
    funcionarios: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, str, str]:
    id_matches = [
        func for func in funcionarios
        if int(func.get("relogio_id") or func.get("id") or 0) == int(relogio_id or 0)
    ]
    if len(id_matches) == 1:
        return id_matches[0], "ok", "Reconhecido pelo ID do relógio."
    if len(id_matches) > 1:
        return None, "ambiguous", "Mais de um funcionário usa este ID do relógio."

    nome_norm = _normalize_name(nome_relogio)
    if not nome_norm:
        return None, "unmatched", "Nome ausente no arquivo."

    exact_matches = [
        func for func in funcionarios
        if _normalize_name(func.get("nome")) == nome_norm
    ]
    if len(exact_matches) == 1:
        return exact_matches[0], "ok", "Reconhecido por nome."

    token_matches: list[dict[str, Any]] = []
    for func in funcionarios:
        tokens = _normalize_name(func.get("nome")).split()
        if nome_norm in tokens:
            token_matches.append(func)

    if len(token_matches) == 1:
        return token_matches[0], "ok", "Reconhecido pelo primeiro nome."
    if len(exact_matches) > 1 or len(token_matches) > 1:
        return None, "ambiguous", "Mais de um funcionário possível."
    return None, "unmatched", "Funcionário não encontrado."


def _parse_import_text(
    text: Any,
) -> tuple[dict[tuple[int, str, str], list[tuple[str, str]]], dict[str, int]]:
    """Parse import text preserving entry/exit order and type.

    Returns records with list of (time, tipo) tuples where tipo is 'E' (entrada)
    or 'S' (saida) when detectable, or '' when unknown.
    """
    dt_re = re.compile(r"(\d{2}/\d{2}/\d{4})\s+(\d{2}:\d{2}:\d{2})")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if lines and lines[0].startswith("ID"):
        lines = lines[1:]
    # Use list of (time, tipo) to preserve order and entry/exit info
    records: dict[tuple[int, str, str], list[tuple[str, str]]] = {}
    ignored = 0
    total_marks = 0
    for line in lines:
        parts = [part.strip() for part in line.split("\t")]
        if len(parts) < 4:
            ignored += 1
            continue
        fid_raw = parts[0].strip()
        nome_relogio = parts[1].strip()
        # parts[2] may contain entry/exit type (E/S, Entrada/Saida, etc.)
        tipo_raw = parts[2].strip().upper() if len(parts) > 2 else ""
        tempo_field = parts[3]
        try:
            relogio_id = int(fid_raw)
        except Exception:
            ignored += 1
            continue
        match = dt_re.search(tempo_field)
        if not match:
            tokens = tempo_field.strip().split()
            if len(tokens) >= 2:
                date_part = tokens[-2]
                time_part = tokens[-1]
            else:
                ignored += 1
                continue
        else:
            date_part = match.group(1)
            time_part = match.group(2)
        try:
            day, month, year = date_part.split("/")
            iso_date = f"{year}-{month.zfill(2)}-{day.zfill(2)}"
        except Exception:
            ignored += 1
            continue
        hhmmss = time_part[:8]
        # Normalize tipo: 'E'/'ENTRADA'/'I'/'IN' -> 'E'; 'S'/'SAIDA'/'O'/'OUT' -> 'S'
        tipo = ""
        if tipo_raw:
            if tipo_raw.startswith(("E", "I", "IN", "ENTRADA")):
                tipo = "E"
            elif tipo_raw.startswith(("S", "O", "OUT", "SAIDA")):
                tipo = "S"
        key = (relogio_id, nome_relogio, iso_date)
        records.setdefault(key, []).append((hhmmss, tipo))
        total_marks += 1
    return records, {"ignored_lines": ignored, "total_marks": total_marks}


def _existing_ponto_keys(
    proposal: list[dict[str, Any]],
) -> set[tuple[int, str]]:
    keys = [
        (int(item["funcionario_id"]), item["data"])
        for item in proposal
        if item.get("funcionario_id") and item.get("data")
    ]
    if not keys:
        return set()

    existing: set[tuple[int, str]] = set()
    with get_conn() as conn:
        for fid, iso_date in keys:
            row = conn.execute(
                """
                SELECT 1 FROM registros_ponto
                WHERE funcionario_id=? AND data=?
                """,
                (fid, iso_date),
            ).fetchone()
            if row:
                existing.add((fid, iso_date))
    return existing


def _time_to_seconds(value: Any) -> int | None:
    raw = str(value or "").strip()
    if not raw or raw.upper() == "FALTA":
        return None
    try:
        parts = raw.split(":")
        seconds = int(parts[2]) if len(parts) > 2 else 0
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + seconds
    except (TypeError, ValueError, IndexError):
        return None


def _turnos_incompletos_from_slots(
    funcionario_id: Any,
    funcionario_nome: Any,
    iso_date: Any,
    slots: list[str],
) -> list[dict[str, Any]]:
    labels = ("1° turno", "2° turno", "3° turno")
    incompletos: list[dict[str, Any]] = []
    for index, label in enumerate(labels):
        entrada = str(slots[index * 2] or "").strip()
        saida = str(slots[index * 2 + 1] or "").strip()
        if entrada.upper() == "FALTA" or saida.upper() == "FALTA":
            continue
        if bool(entrada) == bool(saida):
            continue
        incompletos.append({
            "funcionario_id": funcionario_id,
            "funcionario_nome": funcionario_nome,
            "data": iso_date,
            "turno": label,
            "campo_faltando": "saída" if entrada else "entrada",
            "marcacao": entrada or saida,
        })
    return incompletos


def _schedule_boundaries_seconds() -> tuple[int, int]:
    schedule = expected_schedule_config()
    s1 = _time_to_seconds(schedule["saida1"])
    e2 = _time_to_seconds(schedule["entrada2"])
    s2 = _time_to_seconds(schedule["saida2"])
    lunch_boundary = int((s1 + e2) / 2) if s1 is not None and e2 is not None else (12 * 3600 + 37 * 60)
    afternoon_exit_boundary = int((e2 + s2) / 2) if e2 is not None and s2 is not None else (15 * 3600 + 45 * 60)
    return lunch_boundary, afternoon_exit_boundary


def _merge_import_slots(
    existing_row: Any, imported_times: Any, imported_tipos: Any = None
) -> list[str]:
    """Merge imported times into slots using entry/exit type when available.

    Args:
        existing_row: Existing ponto record or None
        imported_times: List of time strings (HH:MM:SS)
        imported_tipos: Optional list of 'E' (entrada) or 'S' (saida) for each time
    """
    existing_slots = _existing_slots(existing_row)
    existing_seconds_by_slot = [_time_to_seconds(value) for value in existing_slots]
    seen = {seconds for seconds in existing_seconds_by_slot if seconds is not None}
    merged = existing_slots[:]
    lunch_boundary, afternoon_exit_boundary = _schedule_boundaries_seconds()

    for idx, mark in enumerate(imported_times):
        mark_seconds = _time_to_seconds(mark)
        if mark_seconds is None or any(
            abs(mark_seconds - existing_seconds) <= PONTO_DUPLICATE_TOLERANCE_SECONDS
            for existing_seconds in seen
        ):
            continue

        # If we have tipo info, use it to find the correct slot
        if imported_tipos and idx < len(imported_tipos):
            tipo = imported_tipos[idx]
            if tipo == "E":
                # Entrada: find first empty entrada slot (even indices: 0, 2, 4)
                empty_index = _find_empty_entrada_slot(merged, mark_seconds, lunch_boundary, afternoon_exit_boundary)
            elif tipo == "S":
                # Saida: find first empty saida slot (odd indices: 1, 3, 5)
                empty_index = _find_empty_saida_slot(merged, mark_seconds, lunch_boundary, afternoon_exit_boundary)
            else:
                empty_index = _find_import_slot(merged, mark_seconds, lunch_boundary, afternoon_exit_boundary)
        else:
            empty_index = _find_import_slot(merged, mark_seconds, lunch_boundary, afternoon_exit_boundary)

        if empty_index is None:
            break

        merged[empty_index] = mark
        seen.add(mark_seconds)

    return merged


def _find_empty_entrada_slot(
    slots: list[str],
    mark_seconds: int,
    lunch_boundary: int,
    afternoon_exit_boundary: int,
) -> int | None:
    """Find first empty entrada slot (indices 0, 2, 4) that accepts the mark."""
    for index in (0, 2, 4):
        if slots[index]:
            continue
        if _slot_accepts_mark(slots, index, mark_seconds, lunch_boundary, afternoon_exit_boundary):
            return index
    return None


def _find_empty_saida_slot(
    slots: list[str],
    mark_seconds: int,
    lunch_boundary: int,
    afternoon_exit_boundary: int,
) -> int | None:
    """Find first empty saida slot (indices 1, 3, 5) that accepts the mark."""
    for index in (1, 3, 5):
        if slots[index]:
            continue
        if _slot_accepts_mark(slots, index, mark_seconds, lunch_boundary, afternoon_exit_boundary):
            return index
    return None


def _find_import_slot(
    slots: list[str],
    mark_seconds: int,
    lunch_boundary: int,
    afternoon_exit_boundary: int,
) -> int | None:
    for index, current_value in enumerate(slots):
        if current_value:
            continue
        if _slot_accepts_mark(
            slots,
            index,
            mark_seconds,
            lunch_boundary,
            afternoon_exit_boundary,
        ):
            return index
    return None


def _slot_accepts_mark(
    slots: list[str],
    index: int,
    mark_seconds: int,
    lunch_boundary: int,
    afternoon_exit_boundary: int,
) -> bool:
    # Regra de negocio: se o campo de entrada correspondente ja esta preenchido
    # e este campo de saida esta vazio, aceita a marcacao como saida,
    # independente do limite de horario do almoço. Isso evita que uma saida1
    # seja "escorregada" para saida2 quando o lunch_boundary esta mal configurado
    # (ex.: jornada com todos os campos em 08:00 no config.ini).
    if index in (1, 3, 5):
        entrada_index = index - 1
        if slots[entrada_index] and not slots[index]:
            return True
    if index in (0, 1):
        return mark_seconds < lunch_boundary
    if index == 2:
        first_turn_complete = bool(slots[0] and slots[1])
        return mark_seconds < afternoon_exit_boundary and (
            mark_seconds >= lunch_boundary or first_turn_complete
        )
    if index == 3:
        return bool(slots[2]) or mark_seconds >= afternoon_exit_boundary
    return True


def _existing_slots(existing_row: Any) -> list[str]:
    if not existing_row:
        return [""] * 6
    return [str(existing_row.get(field) or "").strip() for field in PONTO_SLOT_FIELDS]


def _calculate_import_extras(
    fid: Any,
    iso_date: Any,
    slots: list[str],
    status_dia: Any = "Trabalho",
) -> tuple[int, int, int]:
    try:
        datetime.strptime(iso_date, "%Y-%m-%d")
    except (ValueError, TypeError):
        return 0, 0, 0

    func = row_to_dict(get_funcionario(fid))
    if not func or (func.get("tipo_pagamento") or "hora") != "mensal":
        return 0, 0, 0

    calc = ponto_service.calcular_mensalista_dia(func, iso_date, *slots, status_dia=status_dia)
    return (
        int(calc["extras_50_min"]),
        int(calc["extras_100_min"]),
        int(calc["faltas_min"]),
    )


def _merge_observacao(existing_row: Any, existed: Any, import_note: Any) -> str:
    row_map = cast(dict[str, Any], existing_row or {})
    existing_obs = str(row_map.get("observacao") or "").strip()
    observacao = existing_obs if existed else import_note
    if existed and import_note not in observacao:
        observacao = f"{existing_obs} | {import_note}" if existing_obs else import_note
    return observacao
