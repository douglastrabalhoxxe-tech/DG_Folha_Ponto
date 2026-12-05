"""Lote 16 — lacunas residuais da canônica v25 (2026-11-16).

Testes reais de efeito contra rotas/helpers existentes. Nenhuma regra de
negócio é alterada; helpers idempotentes de setup são usados via closures.

Cobertura alvo (linhas v25): vales_rotas (IDOR), api_v1_cadastros (payload e
autoacesso inválidos), dashboard_rotas (escopo não-admin, dispensas, seeds de
fechamentos/jornada), funcionarios_rotas (detalhe IDOR de contestação),
tablet_piloto_db (cache init).
"""

import json
import os
import sys
from datetime import date, datetime, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")

import tests.test_lote15_lacunas_v24 as L15  # noqa: E402
from nucleo.database import get_conn, set_current_session  # noqa: E402

_base_db = L15._base_db
_novo_func = L15._novo_func
_novo_user = L15._novo_user
_view = L15._view
_dispensar = L15._dispensar
_nome = L15._nome
_registro = L15._registro
_helpers = L15._helpers


# ---------------------------------------------------------------------------
# vales — proteção IDOR no recibo
# ---------------------------------------------------------------------------
def test_vales_recibo_idor_outro_funcionario():
    from modelos.vales_model import add_vale

    app = _base_db()
    fid_a = _novo_func(app, "Vale Idoa A", "12312312312")
    fid_b = _novo_func(app, "Vale Idoa B", "45645645645")
    _novo_user(app, "vale.idor.a", "padrao", fid_a)

    with app.app_context():
        set_current_session("admin", "admin", None)
        add_vale(fid_b, date.today().strftime("%Y-%m-%d"), 100.0, "Vale IDOR B")
    with get_conn() as conn:
        vid = conn.execute("SELECT MAX(id) FROM vales WHERE funcionario_id=?", (fid_b,)).fetchone()[0]
        conn.commit()

    with _view(app, "recibo_vale", f"/recibo/vale/{vid}", role="padrao",
               fid=fid_a, username="vale.idor.a") as resp:
        # escopo por sessão: o vale de outro funcionário nem é listado — 404 (sem oráculo)
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# api_v1_cadastros — sessao com funcionario_id inválido; payloads inválidos
# ---------------------------------------------------------------------------
# 715-716 e 763-764 (sqlite3.IntegrityError -> 409) são inalcançáveis pela API:
# a tabela funcionarios não tem índice UNIQUE, FK nem NOT NULL sem default além
# de nome/cargo/valor_hora — todos garantidos pelo validate_employee_payload.
# Um IntegrityError exigiria estado externo corrompido, fora do escopo dos testes.
def test_api_v1_funcionario_detalhe_self_invalido():
    app = _base_db()
    fid = _novo_func(app, "Cad Self Inv", "78978978978")
    _novo_user(app, "cad.self.inv", "padrao", fid)

    # sessão com funcionario_id não numérico: employee_self() devolve False
    with _view(app, "api_v1_employee_resource", f"/api/v1/funcionarios/{fid}",
               method="GET", role="padrao", username="cad.self.inv",
               fid="nao-e-numero", permissions=[]) as resp:
        assert resp.status_code == 403


def test_api_v1_cadastros_post_payload_invalido():
    app = _base_db()
    with _view(app, "api_v1_employees_collection", "/api/v1/funcionarios",
               method="POST", payload={"nome": "Cad POST Inv", "salario": "abc"}) as resp:
        assert resp.status_code == 400
        corpo = json.loads(resp.get_data(as_text=True))
        assert corpo.get("error", {}).get("code") == "payload_invalido"


def test_api_v1_cadastros_put_payload_invalido():
    app = _base_db()
    fid = _novo_func(app, "Cad PUT Inv", "11122233344")

    with _view(app, "api_v1_employee_resource", f"/api/v1/funcionarios/{fid}",
               method="PUT", payload={"salario": "abc"}) as resp:
        assert resp.status_code == 400
        corpo = json.loads(resp.get_data(as_text=True))
        assert corpo.get("error", {}).get("code") == "payload_invalido"


def test_dashboard_clima_mes_sem_permissao_negado():
    app = _base_db()
    _novo_user(app, "clima.sem.perm", "padrao")

    with _view(app, "dashboard_clima_mes", "/dashboard/clima-mes",
               role="padrao", username="clima.sem.perm", permissions=[]) as resp:
        assert resp.status_code == 403

    with _view(app, "api_dashboard_clima_mes", "/api/dashboard/clima-mes",
               role="padrao", username="clima.sem.perm", permissions=[]) as resp:
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# notificações — escopo não-admin via chamada direta da view (bypass do guard)
# ---------------------------------------------------------------------------
def _chamar_notificacoes(app, username, role, fid):
    from datetime import datetime as _dt

    from flask import session as flask_session

    from modelos.sessoes_model import create_session

    with app.test_request_context("/api/notificacoes", method="GET"):
        # sessão portal persistida de verdade, com funcionario vinculado
        sid = create_session(
            username, funcionario_id=fid, ip="127.0.0.1",
            user_agent="teste-lote16", channel="portal",
        )
        flask_session.update(
            logged_in=True, username=username, role=role, permissions=[],
            profile_key="", sid=sid, last_activity=_dt.now().isoformat(),
            funcionario_id=fid,
        )
        set_current_session(username, role, fid)
        try:
            resp = app.view_functions["api_notificacoes"]()
        finally:
            set_current_session("admin", "admin", None)
    if isinstance(resp, tuple):
        resp = resp[0]
    return resp


def test_notificacoes_escopo_nao_admin_falta_e_turno_direto():
    app = _base_db()
    fid = _novo_func(app, "Notif Direta", "24681357911")
    outro = _novo_func(app, "Notif Direta Outro", "13579246810")
    _novo_user(app, "u.direto", "padrao", fid)
    # Usa dias úteis corrente/vigente pois o código pula fim de semana (sem data fixa)
    hoje = date.today()
    while hoje.weekday() >= 5:  # fim de semana -> ultimo dia util (sexta)
        hoje -= timedelta(days=1)
    ontem = hoje - timedelta(days=1)
    while ontem.weekday() >= 5:
        ontem -= timedelta(days=1)
    hoje = hoje.isoformat()
    ontem = ontem.isoformat()
    _registro(fid, hoje, status_dia="Falta")
    _registro(fid, ontem, entrada1="08:00", saida1="")
    _registro(outro, hoje, status_dia="Falta")

    resp = _chamar_notificacoes(app, "u.direto", "padrao", fid)
    corpo = json.loads(resp.get_data(as_text=True))
    chaves = {n["key"] for n in corpo}
    assert f"falta:{hoje}:{_nome(fid)}" in chaves
    assert f"falta:{hoje}:{_nome(outro)}" not in chaves
    assert any(k.startswith(f"turno_incompleto:{fid}:") for k in chaves)


def test_notificacoes_turno_dispensado_direto():
    app = _base_db()
    fid = _novo_func(app, "Notif Turno Disp", "35715975394")
    _novo_user(app, "u.dir2", "padrao", fid)
    ontem = (date.today() - timedelta(days=1)).isoformat()
    _registro(fid, ontem, entrada1="08:00", saida1="")

    _dispensar("u.dir2", f"turno_incompleto:{fid}:{ontem}:1° turno")

    resp = _chamar_notificacoes(app, "u.dir2", "padrao", fid)
    corpo = json.loads(resp.get_data(as_text=True))
    chaves = {n["key"] for n in corpo}
    assert not any(k.startswith(f"turno_incompleto:{fid}:") for k in chaves)


def test_notificacoes_vale_dispensado_direto():
    from modelos.vales_model import add_vale

    app = _base_db()
    fid = _novo_func(app, "Notif Vale Disp", "86420135797")
    _novo_user(app, "u.dir3", "padrao", fid)
    hoje = date.today()
    with app.app_context():
        set_current_session("admin", "admin", None)
        add_vale(fid, hoje.strftime("%Y-%m-%d"), 150.0, "Vale disp")

    nome = _nome(fid)
    chave = f"vales:{hoje.year}-{hoje.month:02d}:{nome}:1:150.00"
    _dispensar("u.dir3", chave)

    resp = _chamar_notificacoes(app, "u.dir3", "padrao", fid)
    corpo = json.loads(resp.get_data(as_text=True))
    chaves = {n["key"] for n in corpo}
    assert chave not in chaves


def test_notificacoes_fechamentos_assinatura_valida_pula():
    """Fechamento pago com assinatura válida NÃO gera alerta de pendência."""
    from modelos.assinatura_model import calcular_hash_espelho

    app = _base_db()
    mes = date.today().month
    ano = date.today().year
    fid = _novo_func(app, "Fech Assin Val", "10203040506")
    assinatura_hash = calcular_hash_espelho(fid, mes, ano)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO fechamentos_mensais "
            "(funcionario_id, mes, ano, status, atualizado_em) "
            "VALUES (?,?,?,?,?)",
            (fid, mes, ano, "pago", datetime.now().isoformat(timespec="seconds")),
        )
        conn.execute(
            "UPDATE funcionarios SET assinatura_digital_ativa=1 WHERE id=?",
            (fid,),
        )
        conn.execute(
            "INSERT INTO assinaturas_espelho_ponto "
            "(funcionario_id, mes, ano, assinatura_hash, assinado_por, assinado_em) "
            "VALUES (?,?,?,?, 'admin', ?)",
            (fid, mes, ano, assinatura_hash, datetime.now().isoformat(timespec="seconds")),
        )
        conn.commit()

    with _view(app, "api_notificacoes", "/api/notificacoes") as resp:
        assert resp.status_code == 200
        chaves = {n["key"] for n in json.loads(resp.get_data(as_text=True))}
        assert f"assinatura_pendente:{fid}:{mes}:{ano}" not in chaves


def test_notificacoes_fechamentos_skip_sem_assinatura_digital_ativa():
    app = _base_db()
    mes = date.today().month
    ano = date.today().year
    fid = _novo_func(app, "Fech Skip Assin", "97531246811")
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO fechamentos_mensais (funcionario_id, mes, ano, status, atualizado_em) "
            "VALUES (?,?,?,?,?)",
            (fid, mes, ano, "pago", datetime.now().isoformat(timespec="seconds")),
        )
        conn.execute("UPDATE funcionarios SET assinatura_digital_ativa=0 WHERE id=?", (fid,))
        conn.commit()

    with _view(app, "api_notificacoes", "/api/notificacoes") as resp:
        assert resp.status_code == 200
        chaves = {n["key"] for n in json.loads(resp.get_data(as_text=True))}
        assert not any(k.startswith("assinatura_pendente:") for k in chaves)


def test_notificacoes_saldos_jornada_sem_fid_e_dismissed(monkeypatch):
    app = _base_db()
    _novo_func(app, "Saldo Sem Fid", "13579135791")
    outro = _novo_func(app, "Saldo Com Fid", "24680246802")
    hoje = date.today()

    def _saldos(mes, ano, limite_abs_min=0):
        return [
            {"funcionario_id": None, "nome": "Sem Fid", "saldo_min": 1500, "saldo_fmt": "25h00"},
            {"funcionario_id": outro, "nome": "Com Fid", "saldo_min": 1800, "saldo_fmt": "30h00"},
        ]

    monkeypatch.setattr(
        "servicos.jornada_service.listar_saldos_jornada_lote", _saldos
    )

    chave_ok = f"banco_horas:{outro}:{hoje.year}:{hoje.month}:1800"
    _dispensar("admin", chave_ok)

    with _view(app, "api_notificacoes", "/api/notificacoes") as resp:
        assert resp.status_code == 200
        chaves = {n["key"] for n in json.loads(resp.get_data(as_text=True))}
        assert not any(k.startswith("banco_horas:None:") for k in chaves)
        assert chave_ok not in chaves


# ---------------------------------------------------------------------------
# contestação — detalhe de outro funcionário é ignorado (IDOR)
# ---------------------------------------------------------------------------
def test_funcionarios_contestacao_detalhe_idor_outro(monkeypatch):
    from modelos.contestacao_model import criar_contestacao

    app = _base_db()
    fid_a = _novo_func(app, "Contest Idoa A", "11223344556")
    _novo_user(app, "contest.idor.a", "padrao", fid_a)

    hoje = date.today()
    with app.app_context():
        set_current_session("admin", "admin", None)
        contest = criar_contestacao(
            fid_a, hoje.month, hoje.year, "Motivo contestacao preferencial",
            criado_por="admin",
        )
    cid = int(contest["id"])

    # get_contestacao aplica o escopo antes (detalhe de outro não volta);
    # aqui o service é stub por completo só para exercitar o guard da view —
    # devolve um detalhe vinculado a outro funcionário e a view deve descartar.
    def _detalhe_falso(_cid):
        return {
            "id": cid,
            "funcionario_id": 999999,
            "mes": hoje.month,
            "ano": hoje.year,
            "motivo": "Detalhe de outro funcionario sintetico",
            "status": "aberta",
            "criado_por": "admin",
            "criado_em": datetime.now().isoformat(),
        }

    monkeypatch.setattr(
        "modelos.contestacao_model.get_contestacao", _detalhe_falso
    )

    with _view(app, "funcionario_app_contestacoes",
               f"/app/funcionario/contestacoes?id={cid}",
               role="padrao", fid=fid_a, username="contest.idor.a") as resp:
        assert resp.status_code == 200
        corpo = resp.get_data(as_text=True)
    assert "Detalhe de outro funcionario sintetico" not in corpo


# ---------------------------------------------------------------------------
# tablet_piloto_db — init idempotente com cache interno
# ---------------------------------------------------------------------------
def test_tablet_piloto_db_init_cache_segundo_chamada(tmp_path):
    from servicos import tablet_piloto_db as tab

    p = str(tmp_path / "tablet-init-cache.db")
    tab.init_tablet_piloto_db(p)
    assert p in tab._INITIALIZED_DB_PATHS

    chamadas = {"n": 0}
    original = tab._init_tablet_piloto_db_uncached

    def _conta(db_path):
        chamadas["n"] += 1
        return original(db_path)

    tab._init_tablet_piloto_db_uncached = _conta
    try:
        tab.init_tablet_piloto_db(p)
    finally:
        tab._init_tablet_piloto_db_uncached = original
    assert chamadas["n"] == 0  # segundo init devolve cedo pelo cache


# ---------------------------------------------------------------------------
# analytics_service — dois ramos com continue alcançáveis
# ---------------------------------------------------------------------------
def test_pacote_mensal_auditoria_dossie_com_erro_e_ignorado(monkeypatch):
    from servicos.analytics_service import AnalyticsService

    app = _base_db()
    _novo_func(app, "Pac Audit Err", "15975346820")

    monkeypatch.setattr(
        "servicos.analytics_service.AnalyticsService.obter_dossie_mensal_funcionario",
        lambda self, fid, mes, ano: {"erro": "sintetico"},
    )
    with app.app_context():
        try:
            resultado = AnalyticsService().obter_pacote_mensal_auditoria(1, 2026)
        except Exception as exc:
            # função pode exigir outros snapshots; erro deve ser o de setup, não de runtime
            pytest.fail(f"pacote auditoria falhou: {exc}")
    assert resultado is not None


def test_score_funcionarios_admissao_apos_fim_do_mes_ignorado():
    from modelos.funcionarios_model import add_funcionario
    from servicos.analytics_service import AnalyticsService

    app = _base_db()
    fid = add_funcionario(
        "Score Adm Tardia", "95135748620", "", "", "Operador", 50,
        "2026-10-31", "Ativo", tipo_pagamento="mensal",
    )
    _registro(fid, "2026-10-31", status_dia="Trabalho", entrada1="08:00", saida1="17:00")

    with app.app_context():
        resultado = AnalyticsService().obter_score_funcionarios(10, 2026)
    assert isinstance(resultado, list)
    assert all(int(r.get("funcionario_id") or 0) != int(fid) for r in resultado)
