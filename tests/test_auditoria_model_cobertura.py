"""Cobertura direta de modelos/auditoria_model.py — cadeia, employee_id, filtros."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")

from nucleo.database import get_conn, init_db, set_db_path_for_testing


def _db(tmp_path):
    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()


# ============================================================================
# A) _employee_id_from_audit
# ============================================================================

def test_employee_id_detalhes_nativos_nested():
    from modelos.auditoria_model import _employee_id_from_audit

    item = {
        "detalhes": {
            "antes": {"funcionario_id": "42"},
            "depois": {},
        },
        "tabela": "outra",
        "registro_id": "",
    }
    assert _employee_id_from_audit(item) == 42


def test_employee_id_detalhes_json_nested_details_depois():
    from modelos.auditoria_model import _employee_id_from_audit

    item = {
        "detalhes": '{"depois": {"funcionario_id_sistema": 77}}',
        "tabela": "outra",
        "registro_id": "",
    }
    assert _employee_id_from_audit(item) == 77


def test_employee_id_detalhes_invalido_texto():
    from modelos.auditoria_model import _employee_id_from_audit

    item = {"detalhes": "json quebrado{", "tabela": "outra", "registro_id": ""}
    assert _employee_id_from_audit(item) is None


def test_employee_id_sistema_direto():
    from modelos.auditoria_model import _employee_id_from_audit

    item = {
        "detalhes": '{"funcionario_id_sistema": "12"}',
        "tabela": "outra",
        "registro_id": "",
    }
    assert _employee_id_from_audit(item) == 12


def test_employee_id_sistema_tipo_invalido():
    from modelos.auditoria_model import _employee_id_from_audit

    item = {
        "detalhes": '{"funcionario_id": "abc"}',
        "tabela": "outra",
        "registro_id": "",
    }
    assert _employee_id_from_audit(item) is None


def test_employee_id_funcionarios_tabela_registro():
    from modelos.auditoria_model import _employee_id_from_audit

    assert _employee_id_from_audit({"detalhes": "", "tabela": "funcionarios", "registro_id": "391"}) == 391
    assert _employee_id_from_audit({"detalhes": "", "tabela": "outra", "registro_id": ""}) is None


def test_employee_id_registros_ponto_prefixo():
    from modelos.auditoria_model import _employee_id_from_audit

    assert _employee_id_from_audit({"detalhes": "", "tabela": "registros_ponto", "registro_id": "91_3"}) == 91
    assert _employee_id_from_audit({"detalhes": "", "tabela": "registros_ponto", "registro_id": "ab_c"}) is None
    assert _employee_id_from_audit({"detalhes": "", "tabela": "outra", "registro_id": "x_y"}) is None


# ============================================================================
# B) Cadeia global e configuração de chave
# ============================================================================

def test_audit_key_configured(monkeypatch):
    import modelos.auditoria_model as am

    monkeypatch.delenv("FOLHA_PONTO_AUDIT_KEY", raising=False)
    assert am.audit_key_configured() is False
    monkeypatch.setenv("FOLHA_PONTO_AUDIT_KEY", "chave-sintetica-com-32-caracteres-ok")
    assert am.audit_key_configured() is True
    monkeypatch.setenv("FOLHA_PONTO_AUDIT_KEY", "curta")
    assert am.audit_key_configured() is False


def test_log_acao_raise_sem_chave(monkeypatch, tmp_path):
    _app = _db(tmp_path)
    import modelos.auditoria_model as am

    monkeypatch.delenv("FOLHA_PONTO_AUDIT_KEY", raising=False)
    from app import create_app

    with create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True}).app_context():
        assert am.log_acao("admin", "ACAO_TEST", "teste", 1, {"x": 1}, raise_on_error=False) is False
        try:
            am.log_acao("admin", "ACAO_TEST", "teste", 1, {"x": 1}, raise_on_error=True)
            raise AssertionError()
        except RuntimeError:
            pass


def test_verify_audit_chain_sem_chave(monkeypatch, tmp_path):
    _db(tmp_path)
    import modelos.auditoria_model as am

    monkeypatch.delenv("FOLHA_PONTO_AUDIT_KEY", raising=False)
    result = am.verify_audit_chain()
    assert result["ok"] is False
    assert result["error"] == "audit_key_missing"


def test_verify_audit_chain_ok_e_adulterada(tmp_path):
    _app = _db(tmp_path)
    import modelos.auditoria_model as am
    from app import create_app

    with create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True}).app_context():
        am.log_acao("admin", "ACAO_1", "teste", 1, {"a": 1})
    with get_conn() as conn:
        result = am.verify_audit_chain(conn)
        assert result["ok"] is True
        assert result["checked"] >= 1

    # adultera hash_registro da segunda entrada
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM auditoria_log ORDER BY id DESC LIMIT 1"
        ).fetchone()
        conn.execute(
            "UPDATE auditoria_log SET hash_registro='adulterado' WHERE id=?",
            (row["id"],),
        )
        conn.commit()
    with get_conn() as conn:
        result = am.verify_audit_chain(conn)
        assert result["ok"] is False


def test_verify_audit_chain_hash_anterior_divergente(tmp_path):
    _app = _db(tmp_path)
    import modelos.auditoria_model as am
    from app import create_app

    with create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True}).app_context():
        am.log_acao("admin", "ACAO_1", "teste", 1, {"a": 1})
        am.log_acao("admin", "ACAO_2", "teste", 2, {"b": 2})
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM auditoria_log ORDER BY id DESC LIMIT 1"
        ).fetchone()
        conn.execute(
            "UPDATE auditoria_log SET hash_anterior='adulterado' WHERE id=?",
            (row["id"],),
        )
        conn.commit()
    with get_conn() as conn:
        result = am.verify_audit_chain(conn)
        assert result["ok"] is False
        assert result["invalid_id"] == int(row["id"])


# ============================================================================
# C) get_logs_paginated com filtros
# ============================================================================

def test_get_logs_paginated_filtros(tmp_path):
    _app = _db(tmp_path)
    import modelos.auditoria_model as am
    from app import create_app

    with create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True}).app_context():
        am.log_acao("admin", "ACAO_F1", "tabela_um", 1, {"a": 1})
        am.log_acao("admin", "ACAO_F2", "tabela_dois", 2, {"b": 2})
        am.log_acao("tester", "ACAO_F1", "tabela_dois", 3, {"c": 3})

    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    _, total = am.get_logs_paginated(limite=50, offset=0)
    assert total >= 3

    _, t_admin = am.get_logs_paginated(filtro_usuario="admin", limite=50, offset=0)
    _, t_acao = am.get_logs_paginated(filtro_acao="ACAO_F1", limite=50, offset=0)
    _, t_tabela = am.get_logs_paginated(filtro_tabela="tabela_dois", limite=50, offset=0)


def test_verify_audit_chain_sem_conn_propria(tmp_path):
    _db(tmp_path)
    import modelos.auditoria_model as am

    result = am.verify_audit_chain()
    assert "checked" in result


def test_employee_id_nested_valor_invalido():
    from modelos.auditoria_model import _employee_id_from_audit

    item = {
        "detalhes": {
            "antes": {"funcionario_id": "abc"},
            "depois": {"funcionario_id_sistema": "xyz"},
        },
        "tabela": "outra",
        "registro_id": "",
    }
    assert _employee_id_from_audit(item) is None
