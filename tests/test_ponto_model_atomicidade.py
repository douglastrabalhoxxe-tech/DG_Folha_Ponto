"""Escopo e atomicidade do ponto oficial com SQLite e integridade reais."""

import os

import pytest

from modelos import ponto_model as ponto
from modelos.funcionarios_model import add_funcionario
from nucleo.database import get_conn, init_db, set_current_session, set_db_path_for_testing


@pytest.fixture
def ambiente(tmp_path):
    from app import create_app
    from nucleo.security_integrity import sign_user

    set_db_path_for_testing(str(tmp_path / "ponto.db"))
    init_db()
    set_current_session("admin", "admin", None)
    first = add_funcionario("Pessoa A", "11144477735", "", "", "Cargo", 20, "2025-01-01", "Ativo", departamento="Operacao")
    second = add_funcionario("Pessoa B", "52998224725", "", "", "Cargo", 20, "2025-01-01", "Ativo", departamento="Projetos")
    with get_conn() as conn:
        uid = conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE id=?", (uid,))
        sign_user(conn, uid)
    app = create_app({"TESTING": True})
    yield app, first, second
    set_current_session(None, None, None)


def punch(fid, day="2026-01-05", end="17:00", **kwargs):
    return ponto.upsert_registro(fid, day, "08:00", end, "", "", "", "", observacao="Dado sintetico", **kwargs)


def counts():
    with get_conn() as conn:
        return tuple(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                     for table in ("registros_ponto", "ponto_integridade_log", "dominio_outbox"))


def test_escopo_vinculado_prevalece_sobre_filtro_solicitado(ambiente):
    _app, first, second = ambiente
    punch(first)
    punch(first, "2026-02-02")
    punch(second)
    assert len(ponto.get_registros()) == 3
    assert list(ponto.get_registros_mes(first, 1, 2026)) == ["2026-01-05"]
    set_current_session("pessoa.a", "padrao", first)
    assert {row["funcionario_id"] for row in ponto.get_registros(second)} == {first}
    assert len(ponto.get_registros(first, 1, 2026)) == 1
    assert ponto.get_registros_mes(second, 1, 2026) == {}
    assert list(ponto.get_registros_mes(first, 1, 2026)) == ["2026-01-05"]


def test_escopo_setorial_real_sem_vinculo_e_acesso_negado(ambiente):
    from modelos.usuarios_model import add_usuario
    from nucleo.access_scope import replace_user_scopes

    _app, first, second = ambiente
    punch(first)
    punch(second)
    add_usuario("gestor.sintetico", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    with get_conn() as conn:
        replace_user_scopes(conn, "gestor.sintetico", [{"tipo": "setor", "valor": "Operacao"}])
    set_current_session("gestor.sintetico", "padrao", None)
    rows = ponto.get_registros()
    assert [row["funcionario_id"] for row in rows] == [first]
    assert rows[0]["func_nome"] == "Pessoa A"
    assert [row["funcionario_id"] for row in ponto.get_registros(first)] == [first]
    assert ponto.get_registros(second) == []
    assert ponto.get_registros_mes(second, 1, 2026, force_all=True) == {}
    assert list(ponto.get_registros_mes(first, 1, 2026, force_all=True)) == ["2026-01-05"]
    with get_conn() as conn:
        replace_user_scopes(conn, "gestor.sintetico", [])
    assert ponto.get_registros() == []


def test_versao_obsoleta_nao_altera_ponto_auditoria_ou_outbox(ambiente):
    from nucleo.ponto_integrity import verify_ponto_integrity

    _app, first, _second = ambiente
    original = punch(first)
    current = punch(first, end="18:00", expected_integrity_hash=original["integridade_hash"])
    before = counts()
    with pytest.raises(ponto.PontoVersionConflict) as conflict:
        punch(first, end="19:00", expected_integrity_hash=original["integridade_hash"])
    assert conflict.value.current_version == current["integridade_hash"]
    assert counts() == before
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM registros_ponto WHERE funcionario_id=?", (first,)).fetchone()
        assert row["saida1"] == "18:00"
        assert row["observacao"].startswith("enc:v1:")
        assert verify_ponto_integrity(row) == {"ok": True, "status": "ok"}


@pytest.mark.parametrize("operation", ["update", "delete_data", "delete_id"])
def test_integridade_adulterada_bloqueia_mutacao_sem_efeitos(ambiente, operation):
    _app, first, _second = ambiente
    original = punch(first)
    with get_conn() as conn:
        conn.execute("UPDATE registros_ponto SET saida1='23:00' WHERE id=?", (original["id"],))
    before = counts()
    with pytest.raises(ValueError, match="integridade invalida"):
        if operation == "update":
            punch(first, end="18:00")
        elif operation == "delete_data":
            ponto.delete_registro_data(first, "2026-01-05")
        else:
            ponto.delete_registro(original["id"])
    assert counts() == before


def test_falha_na_auditoria_desfaz_insert_e_preserva_outbox(ambiente, monkeypatch):
    _app, first, _second = ambiente
    before = counts()

    def fail(*_args, **_kwargs):
        raise RuntimeError("auditoria sintetica indisponivel")

    monkeypatch.setattr(ponto, "record_ponto_integrity_event", fail)
    with pytest.raises(RuntimeError, match="auditoria sintetica"):
        punch(first)
    assert counts() == before
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        with pytest.raises(RuntimeError, match="auditoria sintetica"):
            punch(first, conn=conn)
        assert conn.in_transaction  # Exceção não toma posse da transação externa.
        conn.rollback()
    assert counts() == before


def test_conexao_do_chamador_controla_commit_e_rollback(ambiente):
    _app, first, _second = ambiente
    before = counts()
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        inserted = punch(first, conn=conn)
        assert inserted["integridade_ok"] is True
        assert conn.in_transaction
        conn.rollback()
    assert counts() == before
    original = punch(first)
    before_delete = counts()
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ponto.delete_registro_data(first, "2026-01-05", conn=conn, expected_integrity_hash=original["integridade_hash"])
        assert conn.in_transaction
        assert conn.execute("SELECT count(*) FROM registros_ponto").fetchone()[0] == 0
        conn.rollback()
    assert counts() == before_delete


def test_exclusao_por_id_audita_e_invalida_analytics(ambiente):
    _app, first, _second = ambiente
    original = punch(first)
    before = counts()
    ponto.delete_registro(original["id"], usuario="auditor.sintetico")
    assert counts() == (before[0] - 1, before[1] + 1, before[2] + 1)
    with get_conn() as conn:
        event = conn.execute("SELECT acao, usuario FROM ponto_integridade_log ORDER BY id DESC LIMIT 1").fetchone()
        assert tuple(event) == ("DELETE", "auditor.sintetico")
    after = counts()
    ponto.delete_registro(original["id"])
    assert counts() == after
    ponto.delete_registro_data(first, "2026-01-05")
    assert counts() == after
    blanked = punch(first, "2026-01-06")
    assert ponto.upsert_registro(first, "2026-01-06", "", "", "", "", "", "",
                                 expected_integrity_hash=blanked["integridade_hash"]) is None
    assert ponto.get_registros(first, 1, 2026) == []


def test_bearer_valido_autoriza_sem_aproveitar_cookie(ambiente):
    from flask import session

    from modelos.sessoes_model import create_session
    from nucleo.auth import require_validated_session_permission

    app, _first, _second = ambiente
    token = create_session("admin", channel="api", with_refresh=True)["access_token"]
    with app.test_request_context("/api/v1/ponto", headers={"Authorization": f"Bearer {token}"}):
        session.update(logged_in=True, username="intruso.sintetico", sid="cookie-invalido", role="padrao")
        assert require_validated_session_permission("ponto.import") is None
        assert session["username"] == "admin"
        assert session["role"] == "admin"
