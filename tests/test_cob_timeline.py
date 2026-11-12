"""Cobertura do servico de timeline do funcionario com dados sinteticos."""

import os
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Timeline Teste", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
        tipo_pagamento="mensal",
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    upsert_registro(fid, "2026-01-06", "08:00", "", "", "", "", "", "Trabalho")

    from modelos.auditoria_model import log_acao

    log_acao("admin", "INSERT", "registros_ponto", registro_id=fid, detalhes={"campo": "entrada1", "valor": "08:00"})
    log_acao("admin", "UPDATE", "funcionarios", registro_id=fid, detalhes={"campo": "cargo", "de": "Analista", "para": "Senior"})
    log_acao("admin", "DELETE", "vales", registro_id=fid, detalhes={"campo": "valor", "motivo": "teste"})
    return fid


def test_timeline_completa():
    fid = _app()
    from nucleo.access_scope import can_access_employee
    from nucleo.database import get_conn, set_current_session
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    set_current_session("admin", "admin", None)
    with get_conn() as conn:
        assert can_access_employee(conn, fid) is True

    hoje = date.today()
    resultado = FuncionarioTimelineService().obter_timeline_funcionario(
        fid, hoje.month, hoje.year, limite_meses=12
    )
    assert isinstance(resultado, dict)
    assert resultado["funcionario"]["id"] == fid
    assert "eventos" in resultado
    assert isinstance(resultado["eventos"], list)


def test_timeline_helpers():
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    for valor in (1700000000, "1700000000", "2026-01-05T08:00:00", "2026-01-05", None):
        resultado = FuncionarioTimelineService._parse_dt(valor)
        assert resultado is not None

    for valor in (1700000000, "lixo"):
        FuncionarioTimelineService._in_period(
            valor, date(2026, 1, 1), date(2026, 12, 31)
        )

    assert FuncionarioTimelineService._safe_json("{}") == {}
    assert FuncionarioTimelineService._safe_json("[1]") in ([], {})
    assert FuncionarioTimelineService._safe_json("invalido") == {}

    service = FuncionarioTimelineService()
    assert service._decode_json("invalido") == {}
    assert service._decode_json("") == {}

    from nucleo.field_crypto import encrypt_json

    encriptado = encrypt_json({"a": 1, "b": [1, 2]})
    assert service._decode_json(encriptado) == {"a": 1, "b": [1, 2]}
