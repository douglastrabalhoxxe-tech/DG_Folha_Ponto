"""Calendário real do portal e cache de feriados entre bases sintéticas."""

from datetime import date, timedelta

from app import create_app
from modelos import feriados_model
from modelos.funcionarios_model import add_funcionario
from modelos.ponto_model import upsert_registro
from nucleo.database import get_conn, init_db, set_current_session, set_db_path_for_testing
from nucleo.security_integrity import sign_user
from rotas import funcionarios_rotas
from tests._cob_helpers import sessao_admin


def app_sintetico(path):
    set_db_path_for_testing(str(path))
    init_db()
    with get_conn() as conn:
        uid = conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE id=?", (uid,))
        sign_user(conn, uid)
    return create_app({"TESTING": True})


def test_cache_de_feriado_nao_atravessa_bases(tmp_path):
    try:
        app_sintetico(tmp_path / "first.db")
        feriados_model.add_feriado("2032-03-10", "Feriado exclusivo da primeira fixture")
        assert feriados_model.is_feriado("2032-03-10") is True
        app_sintetico(tmp_path / "second.db")
        assert feriados_model.get_feriados(2032) == []
        assert feriados_model.is_feriado("2032-03-10") is False
    finally:
        feriados_model._feriados_cache.clear()


def test_calendario_do_portal_lista_feriado_real_sem_pendencia_falsa(tmp_path):
    app = app_sintetico(tmp_path / "calendar.db")
    holiday = date.today() - timedelta(days=15)
    while holiday.weekday() >= 5:
        holiday -= timedelta(days=1)
    set_current_session("admin", "admin", None)
    try:
        fid = add_funcionario("Pessoa Calendario Sintetico", "11144477735", "", "", "Cargo",
                              20, f"{holiday.year - 1}-01-01", "Ativo", tipo_pagamento="mensal", salario_mensal=3200)
        feriados_model.add_feriado(holiday.isoformat(), "Feriado sintetico do portal")
        with app.test_request_context("/app/funcionario"):
            sessao_admin(app)
            context = funcionarios_rotas._build_funcionario_app_context(fid, holiday.month, holiday.year)
        assert context is not None
        assert any(item["data"] == holiday.isoformat() for item in context["feriados_mes"])
        day = next(item for item in context["dias"] if item["data"] == holiday.isoformat())
        assert day["status_key"] == "feriado"
        assert all(item["data"] != holiday.isoformat() for item in context["pendentes"])
        assert any(item["status_key"] == "sem-justificativa" for item in context["pendentes"])
        assert context["alerta_ponto"]["total"] == len(context["pendentes"])
        assert context["detalhes_cards"]["pendencias"]["resumo"] == str(len(context["pendentes"]))
        with get_conn() as conn:
            assert conn.execute("SELECT count(*) FROM registros_ponto").fetchone()[0] == 0
        # Feriado não esconde uma marcação de trabalho realmente incompleta.
        upsert_registro(fid, holiday.isoformat(), "08:00", "", "", "", "", "")
        with app.test_request_context("/app/funcionario"):
            sessao_admin(app)
            with_punch = funcionarios_rotas._build_funcionario_app_context(fid, holiday.month, holiday.year)
        pending = next(item for item in with_punch["pendentes"] if item["data"] == holiday.isoformat())
        assert pending["status_key"] == "incompleto"
        assert pending["marks"] == ["08:00"]
        upsert_registro(fid, holiday.isoformat(), "08:00", "", "", "", "", "", status_dia="Feriado")
        with app.test_request_context("/app/funcionario"):
            sessao_admin(app)
            explicit_holiday = funcionarios_rotas._build_funcionario_app_context(fid, holiday.month, holiday.year)
        pending = next(item for item in explicit_holiday["pendentes"] if item["data"] == holiday.isoformat())
        assert pending["is_pending"] is True
        assert pending["status_key"] == "feriado"
    finally:
        feriados_model._feriados_cache.clear()
        set_current_session(None, None, None)
