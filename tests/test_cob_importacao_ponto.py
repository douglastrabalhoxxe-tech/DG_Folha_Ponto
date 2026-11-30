"""Cobertura da importacao de batidas por arquivo (TSV/CSV)."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import get_conn, init_db, set_current_session, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    set_current_session("admin", "admin", None)
    fid = add_funcionario(
        "Ana Importacao", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
        tipo_pagamento="mensal",
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    upsert_registro(fid, "2026-01-06", "08:00", "", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute("UPDATE funcionarios SET relogio_id='1001' WHERE id=?", (fid,))
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(
            conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
        )
        sign_user(conn, uid)
        conn.commit()
    return fid


def test_preview_e_aplicacao():
    _app()
    from servicos.ponto_import_service import (
        apply_import_items,
        build_import_preview,
        decode_import_bytes,
    )

    texto = (
        "ID\tNome\tExtra\tDataHora\n"
        "1001\tAna Importacao\tx\t05/01/2026 08:00:00\n"
        "1001\tAna Importacao\tx\t06/01/2026 17:00:00\n"
        "1001\tAna Importacao\tx\t07/01/2026 09:00:00\n"
        "1001\tAna Importacao\tx\t07/01/2026 18:30:00\n"
        "9999\tDesconhecido\tx\t07/01/2026 08:00:00\n"
        "@@@\tInvalido\tx\t08/01/2026 08:00:00\n"
    )
    dados = decode_import_bytes(texto.encode("utf-8"))
    assert "Ana Importacao" in dados

    preview = build_import_preview(texto, "sintetico.txt")
    assert preview["ok"] is True
    assert preview["meta"]["rows"] == 4
    assert preview["meta"]["matched"] == 3

    # Somente a data nova e processada; existentes sao preservados.
    total = apply_import_items(preview["proposal"], usuario="teste")
    assert total["processed"] >= 1
    assert total["skipped"] >= 1
    assert total["errors"] == []

    # Reaplicar nao duplica silenciosamente: ja existente permanece skip.
    total2 = apply_import_items(preview["proposal"], usuario="teste")
    assert total2 is not None
    assert total2["processed"] <= 1


def test_inconsistencias_e_pendencias():
    _app()
    from servicos.ponto_import_service import (
        build_inconsistencias,
        build_ponto_pendencias,
        expected_schedule_config,
    )

    r = build_inconsistencias(1, 2026)
    assert isinstance(r, dict)
    r2 = build_ponto_pendencias(1, 2026)
    assert isinstance(r2, dict)
    cfg = expected_schedule_config()
    assert isinstance(cfg, dict)


def test_import_bytes_e_fallback():
    _app()
    from servicos.ponto_import_service import decode_import_bytes

    assert decode_import_bytes(b"texto") == "texto"
    assert decode_import_bytes("texto".encode("latin-1")) == "texto"


def test_find_empty_entrada_saida_slots():
    """Testa as funcoes de busca de slot vazio para entrada/saida com tipo."""
    from servicos.ponto_import_service import (
        _find_empty_entrada_slot,
        _find_empty_saida_slot,
        _find_import_slot,
        _schedule_boundaries_seconds,
        _time_to_seconds,
    )

    lunch, afternoon = _schedule_boundaries_seconds()
    # Configuracao padrao: entrada1=07:30, saida1=11:45, entrada2=13:30, saida2=18:00
    # lunch ~ 12:37, afternoon ~ 15:45

    # Teste _find_empty_entrada_slot - indices 0,2,4
    slots = ["", "", "", "", "", ""]  # todos vazios
    assert _find_empty_entrada_slot(slots, _time_to_seconds("07:30"), lunch, afternoon) == 0
    assert _find_empty_entrada_slot(slots, _time_to_seconds("13:30"), lunch, afternoon) == 2
    assert _find_empty_entrada_slot(slots, _time_to_seconds("19:00"), lunch, afternoon) == 4

    # Slot 0 ocupado -> deve pular para 2
    slots2 = ["08:00:00", "", "", "", "", ""]
    assert _find_empty_entrada_slot(slots2, _time_to_seconds("13:30"), lunch, afternoon) == 2

    # Slots 0 e 2 ocupados -> deve ir para 4
    slots3 = ["08:00:00", "", "13:30:00", "", "", ""]
    assert _find_empty_entrada_slot(slots3, _time_to_seconds("19:00"), lunch, afternoon) == 4

    # Entrada 14:00 (apos lunch, antes do afternoon) -> slot 2 (entrada2)
    assert _find_empty_entrada_slot(slots, _time_to_seconds("14:00"), lunch, afternoon) == 2

    # Entrada antes do lunch mas slot 0 ocupado -> slot 4 (primeiro turno nao completo, so slot 4 aceita)
    assert _find_empty_entrada_slot(["08:00:00", "", "", "", "", ""], _time_to_seconds("09:00"), lunch, afternoon) == 4

    # Entrada 14:00 (apos lunch, antes do afternoon) -> slot 2 (entrada2)
    assert _find_empty_entrada_slot(["", "", "", "", "", ""], _time_to_seconds("14:00"), lunch, afternoon) == 2

    # Teste _find_empty_saida_slot - indices 1,3,5
    slots4 = ["", "", "", "", "", ""]
    assert _find_empty_saida_slot(slots4, _time_to_seconds("11:45"), lunch, afternoon) == 1
    assert _find_empty_saida_slot(slots4, _time_to_seconds("18:00"), lunch, afternoon) == 3
    # 19:00 >= afternoon boundary -> aceita no slot 3 (primeiro saida vazio que aceita)
    assert _find_empty_saida_slot(slots4, _time_to_seconds("19:00"), lunch, afternoon) == 3

    # Slot 1 ocupado -> deve pular para 3
    slots5 = ["", "11:45:00", "", "", "", ""]
    assert _find_empty_saida_slot(slots5, _time_to_seconds("18:00"), lunch, afternoon) == 3

    # Slots 1 e 3 ocupados -> deve ir para 5
    slots6 = ["", "11:45:00", "", "18:00:00", "", ""]
    assert _find_empty_saida_slot(slots6, _time_to_seconds("19:00"), lunch, afternoon) == 5

    # Saida antes do lunch so entra no slot 1 se slot 0 esta preenchido
    # (o _slot_accepts_mark para index 1 exige mark < lunch quando entrada nao esta preenchida)
    assert _find_empty_saida_slot(["", ""], _time_to_seconds("11:00"), lunch, afternoon) == 1

    # NOVA REGRA: se a entrada correspondente ja esta preenchida e a saida esta vazia,
    # a marcacao eh aceita como saida independente do lunch_boundary.
    # Simula o cenário real: entrada1=07:30 preenchida, saida1 vazia, mark=11:45
    assert _find_empty_saida_slot(["07:30:00", "", "", "", "", ""], _time_to_seconds("11:45"), lunch, afternoon) == 1
    assert _find_empty_saida_slot(["07:30:00", "11:45:00", "13:30:00", "", "", ""], _time_to_seconds("18:00"), lunch, afternoon) == 3

    # Saida apos afternoon com slot 1 vazio -> 3 (index 1 nao aceita >= afternoon, index 3 aceita)
    assert _find_empty_saida_slot(["", "", "", "", "", ""], _time_to_seconds("16:00"), lunch, afternoon) == 3

    # Todos slots saida ocupados -> None
    slots7 = ["", "11:45:00", "", "18:00:00", "", "19:00:00"]
    assert _find_empty_saida_slot(slots7, _time_to_seconds("20:00"), lunch, afternoon) is None

    # Nenhum slot entrada disponivel -> None (cobre linha 662 - return None em _find_empty_entrada_slot)
    slots8 = ["08:00:00", "", "13:30:00", "", "19:00:00", ""]
    assert _find_empty_entrada_slot(slots8, _time_to_seconds("14:00"), lunch, afternoon) is None

    # Nenhum slot saida disponivel -> None (cobre linha 697 - return None em _find_empty_saida_slot)
    slots9 = ["", "11:45:00", "", "18:00:00", "", "19:00:00"]
    assert _find_empty_saida_slot(slots9, _time_to_seconds("20:00"), lunch, afternoon) is None

    # _find_import_slot retorna None quando nenhum slot disponivel
    slots10 = ["08:00:00", "11:45:00", "13:30:00", "18:00:00", "19:00:00", "20:00:00"]
    assert _find_import_slot(slots10, _time_to_seconds("14:00"), lunch, afternoon) is None


def test_merge_import_slots_com_tipo():
    """Testa _merge_import_slots com informacao de tipo (E/S)."""
    from servicos.ponto_import_service import _merge_import_slots

    # Sem tipo (compatibilidade) - processa na ordem dada, sem ordenar
    # 11:45 -> slot 0 (entrada1, antes do lunch)
    # 07:30 -> slot 1 (saida1, antes do lunch)
    # 18:00 -> slot 3 (saida2, apos afternoon)
    # 13:30 -> slot 2 (entrada2, apos lunch, first_turn completo)
    times = ["11:45:00", "07:30:00", "18:00:00", "13:30:00"]
    result = _merge_import_slots(None, times)
    assert result == ["11:45:00", "07:30:00", "13:30:00", "18:00:00", "", ""]

    # Com tipo E/S - mesmo ordem invertida, resultado correto
    times2 = ["11:45:00", "07:30:00", "18:00:00", "13:30:00"]
    tipos2 = ["S", "E", "S", "E"]
    result2 = _merge_import_slots(None, times2, tipos2)
    assert result2 == ["07:30:00", "11:45:00", "13:30:00", "18:00:00", "", ""]

    # Apenas entrada (manha)
    times3 = ["07:30:00"]
    tipos3 = ["E"]
    result3 = _merge_import_slots(None, times3, tipos3)
    assert result3 == ["07:30:00", "", "", "", "", ""]

    # Apenas saida (almoco)
    times4 = ["11:45:00"]
    tipos4 = ["S"]
    result4 = _merge_import_slots(None, times4, tipos4)
    assert result4 == ["", "11:45:00", "", "", "", ""]

    # Entrada e saida do mesmo turno
    times5 = ["07:30:00", "11:45:00"]
    tipos5 = ["E", "S"]
    result5 = _merge_import_slots(None, times5, tipos5)
    assert result5 == ["07:30:00", "11:45:00", "", "", "", ""]

    # Segundo turno
    times6 = ["13:30:00", "18:00:00"]
    tipos6 = ["E", "S"]
    result6 = _merge_import_slots(None, times6, tipos6)
    assert result6 == ["", "", "13:30:00", "18:00:00", "", ""]

    # _merge_import_slots com todos slots preenchidos -> return merged (nao ha break pois exatamente 6)
    times7 = ["07:30:00", "11:45:00", "13:30:00", "18:00:00", "19:00:00", "20:00:00"]
    result7 = _merge_import_slots(None, times7)
    assert result7 == ["07:30:00", "11:45:00", "13:30:00", "18:00:00", "19:00:00", "20:00:00"]

    # _merge_import_slots com 7 marcas -> break na 7a (cobre linha 642: break quando empty_index is None)
    times8 = ["07:30:00", "11:45:00", "13:30:00", "18:00:00", "19:00:00", "20:00:00", "21:00:00"]
    result8 = _merge_import_slots(None, times8)
    assert result8 == ["07:30:00", "11:45:00", "13:30:00", "18:00:00", "19:00:00", "20:00:00"]

    # _merge_import_slots com empty_index None apos alguns slots preenchidos (break)
    times9 = ["07:30:00", "11:45:00", "13:30:00", "18:00:00", "19:00:00"]
    result9 = _merge_import_slots(None, times9)
    assert result9 == ["07:30:00", "11:45:00", "13:30:00", "18:00:00", "19:00:00", ""]

def test_parse_import_text_com_tipo():
    """Testa parsing de texto com coluna de tipo E/S."""
    from servicos.ponto_import_service import _parse_import_text

    texto = (
        "ID\tNome\tTipo\tDataHora\n"
        "1001\tAna\tE\t05/01/2026 07:30:00\n"
        "1001\tAna\tS\t05/01/2026 11:45:00\n"
        "1001\tAna\tE\t05/01/2026 13:30:00\n"
        "1001\tAna\tS\t05/01/2026 18:00:00\n"
    )
    records, meta = _parse_import_text(texto)
    assert meta["total_marks"] == 4
    key = list(records.keys())[0]
    assert len(records[key]) == 4
    # Ordem preservada
    assert records[key][0] == ("07:30:00", "E")
    assert records[key][1] == ("11:45:00", "S")
    assert records[key][2] == ("13:30:00", "E")
    assert records[key][3] == ("18:00:00", "S")

    # Testa normalizacao de tipo
    texto2 = (
        "ID\tNome\tTipo\tDataHora\n"
        "1001\tAna\tEntrada\t05/01/2026 07:30:00\n"
        "1001\tAna\tSaida\t05/01/2026 11:45:00\n"
        "1001\tAna\tIN\t05/01/2026 13:30:00\n"
        "1001\tAna\tOUT\t05/01/2026 18:00:00\n"
    )
    records2, _ = _parse_import_text(texto2)
    key2 = list(records2.keys())[0]
    assert records2[key2][0][1] == "E"
    assert records2[key2][1][1] == "S"
    assert records2[key2][2][1] == "E"
    assert records2[key2][3][1] == "S"

    # Testa normalizacao case-insensitive e variacoes
    texto3 = (
        "ID\tNome\tTipo\tDataHora\n"
        "1001\tAna\tentrada\t05/01/2026 07:30:00\n"
        "1001\tAna\tsaida\t05/01/2026 11:45:00\n"
        "1001\tAna\tin\t05/01/2026 13:30:00\n"
        "1001\tAna\tout\t05/01/2026 18:00:00\n"
    )
    records3, _ = _parse_import_text(texto3)
    key3 = list(records3.keys())[0]
    assert records3[key3][0][1] == "E"
    assert records3[key3][1][1] == "S"
    assert records3[key3][2][1] == "E"
    assert records3[key3][3][1] == "S"

    # Testa tipos invalidos viram string vazia
    texto4 = "1001\tAna\tX\t05/01/2026 07:30:00\n"
    records4, _ = _parse_import_text(texto4)
    key4 = list(records4.keys())[0]
    assert records4[key4][0][1] == ""

    # Testa tipo vazio
    texto5 = "1001\tAna\t\t05/01/2026 07:30:00\n"
    records5, _ = _parse_import_text(texto5)
    key5 = list(records5.keys())[0]
    assert records5[key5][0][1] == ""

    # Testa tipo apenas espacos
    texto6 = "1001\tAna\t   \t05/01/2026 07:30:00\n"
    records6, _ = _parse_import_text(texto6)
    key6 = list(records6.keys())[0]
    assert records6[key6][0][1] == ""
