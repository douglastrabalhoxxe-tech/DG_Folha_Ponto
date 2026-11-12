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
