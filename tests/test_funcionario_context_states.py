"""Estados de apresentação do portal; DB/sessão reais e contrato de assinatura controlado."""

import copy
import os
import sqlite3
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import pytest
from flask import session

from modelos.funcionarios_model import add_funcionario
from modelos.sessoes_model import create_session
from modelos.usuarios_model import add_usuario, get_user_permissions
from nucleo.database import get_conn, init_db, set_current_session, set_db_path_for_testing
from nucleo.security_integrity import sign_user
from rotas import funcionarios_rotas as routes
from tests._partes import trocar_nas_partes


@pytest.fixture(scope="module")
def context_seed(tmp_path_factory, sqlite_test_directory):
    import app as app_module
    import nucleo.database as database
    import nucleo.field_crypto as crypto

    root = tmp_path_factory.mktemp("employee-context-seed")
    sqlite_test_directory(root)
    cfg = root / "synthetic.ini"
    cfg.write_text("[server]\nsecret_key=synthetic-context\n", encoding="utf-8")
    seed = root / "seed.db"
    with pytest.MonkeyPatch.context() as patch:
        for module in (app_module, database, crypto):
            patch.setattr(module, "_CONFIG_PATH", str(cfg))
        set_db_path_for_testing(str(seed))
        init_db()
        fid = add_funcionario("Pessoa Contexto", "11144477735", "", "", "Cargo", 20, "2025-01-01", "Ativo",
                              tipo_pagamento="mensal", salario_mensal=3200, assinatura_digital_ativa=1)
        uid = add_usuario("context.employee", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
        with get_conn() as conn:
            conn.execute("UPDATE usuarios SET must_change_password=0 WHERE id=?", (uid,))
            sign_user(conn, uid)
        app = app_module.create_app({"TESTING": True})
    return seed, app, fid


@pytest.fixture
def context_db(tmp_path, context_seed):
    seed, app, fid = context_seed
    path = tmp_path / "context.db"
    with closing(sqlite3.connect(f"file:{seed}?mode=ro", uri=True)) as src, closing(sqlite3.connect(path)) as dst:
        src.backup(dst)
    set_db_path_for_testing(str(path))
    init_db()
    config = copy.deepcopy(dict(app.config))
    with app.app_context():
        yield app, fid
    assert dict(app.config) == config
    set_current_session(None, None, None)


def render(context_db):
    app, fid = context_db
    with app.test_request_context("/app/funcionario/mes"):
        session.update(logged_in=True, username="context.employee", role="padrao", funcionario_id=fid,
                       sid=create_session("context.employee", funcionario_id=fid),
                       permissions=get_user_permissions("context.employee"))
        set_current_session("context.employee", "padrao", fid)
        return routes._build_funcionario_app_context(fid, 1, 2026)


@pytest.mark.parametrize("enabled,released,signed,valid,status,can_sign", [
    (False, False, False, False, "desabilitada", False),
    (True, False, False, False, "aguardando_liberacao", False),
    (True, True, False, False, "pendente", True),
    (True, True, True, False, "desatualizada", True),
    (True, False, True, True, "assinado", False),
    (True, True, True, True, "assinado", False),
])
def test_ciencia_renderizada_nao_assina_pelo_funcionario(context_db, monkeypatch, enabled, released, signed, valid, status, can_sign):
    from modelos.financeiro_model import liberar_fechamento_aceite

    _app, fid = context_db
    with get_conn() as conn:
        conn.execute("UPDATE funcionarios SET assinatura_digital_ativa=? WHERE id=?", (int(enabled), fid))
    if released:
        set_current_session("admin", "admin", None)
        liberar_fechamento_aceite(fid, 1, 2026, 3000, usuario="admin", observacao="Liberacao sintetica")
    # Só o resultado do repositório de assinatura é controlado para testar a
    # apresentação. Não cria uma assinatura nem simula validação criptográfica.
    trocar_nas_partes(monkeypatch, routes, "get_assinatura", lambda *_args: {"assinado": signed, "valida": valid, "assinado_em": "2026-01-31T18:00:00"})
    context = render(context_db)
    card = context["espelho_card"]
    assert card["ciencia_status"] == status
    assert card["pode_assinar"] is can_sign
    assert card["espelho_disponivel"] is (not enabled or released or signed)
    assert card["assinatura_obrigatoria"] is enabled
    with get_conn() as conn:
        assert conn.execute("SELECT count(*) FROM assinaturas_espelho_ponto").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM registros_ponto").fetchone()[0] == 0


@pytest.mark.parametrize("status,summary,tone", [("aberto", "Mês aberto", "secondary"),
    ("em_conferencia", "Em conferência", "info"), ("fechado", "Mês fechado", "success"),
    ("reaberto", "Reaberto para ajuste", "warning"), ("custom-state", "Mês aberto", "secondary")])
def test_estados_do_fechamento_nao_mudam_registro_oficial(context_db, status, summary, tone):
    _app, fid = context_db
    with get_conn() as conn:
        conn.execute("UPDATE funcionarios SET assinatura_digital_ativa=0 WHERE id=?", (fid,))
        conn.execute("INSERT INTO fechamento_mensal_guiado(mes,ano,status) VALUES (1,2026,?)", (status,))
    context = render(context_db)
    card = context["status_fechamento_card"]
    assert (card["status"], card["resumo"], card["tone"]) == (status, summary, tone)
    assert card["mes_bloqueado"] is (status == "fechado")


@pytest.mark.parametrize("previous,current,direction,percentage", [(None, 0, "sem_base", 0),
    (0, 0, "igual", 0), (0, 100, "acima", 100), (None, 100, "acima", 0),
    (100, 200, "acima", 100), (100, 50, "abaixo", -50), (100, 100, "igual", 0),
    (500, 500.01, "acima", 0), (500.01, 500, "abaixo", 0)])
def test_comparativo_monetario_consistente_com_os_centavos(monkeypatch, previous, current, direction, percentage):
    calls = []

    def summary(month, year):
        calls.append((month, year))
        return [{"id": 99, "valor_bruto": 999999}] if previous is None else [
            {"id": 99, "valor_bruto": 999999}, {"id": 1, "valor_bruto": previous},
        ]

    trocar_nas_partes(monkeypatch, routes, "get_resumo_mes", summary)
    result = routes._build_resumo_salario_comparativo(1, 1, 2026, current)
    assert calls == [(12, 2025)]
    assert result["direcao"] == direction
    assert result["percentual"] == percentage
    assert result["delta"] == round(current - (previous or 0), 2)
    assert result["valor_atual"] == round(current, 2)
    assert result["valor_anterior"] == round(previous or 0, 2)
    assert result["tem_base_anterior"] is (previous is not None)


def test_comparativo_sem_virada_de_ano(monkeypatch):
    calls = []

    def summary(month, year):
        calls.append((month, year))
        return []

    trocar_nas_partes(monkeypatch, routes, "get_resumo_mes", summary)
    result = routes._build_resumo_salario_comparativo(1, 6, 2026, 0)
    assert calls == [(5, 2026)]
    assert result["mes_anterior"] == 5 and result["ano_anterior"] == 2026
    assert result["direcao"] == "sem_base"


def test_links_de_mes_e_serializacao_preservam_tipos(context_db):
    app, fid = context_db
    builders = [routes._month_link, routes._funcionario_app_month_link, routes._funcionario_app_perfil_month_link,
                routes._funcionario_app_mes_month_link]
    with app.test_request_context("/"):
        for build in builders:
            for month, year, delta, expected_month, expected_year in [(1, 2026, -1, 12, 2025), (12, 2026, 1, 1, 2027), (6, 2026, 1, 7, 2026)]:
                url = build(fid, month, year, delta)
                parsed = urlsplit(url)
                query = parse_qs(parsed.query)
                assert query["mes"] == [str(expected_month)] and query["ano"] == [str(expected_year)]
    with get_conn() as conn:
        row = conn.execute("SELECT 7 AS value").fetchone()
    value = {1: (date(2026, 1, 1), datetime(2026, 1, 1, 8, 0), Decimal("1.25"), row, None, True)}
    assert routes._json_safe(value) == {"1": ["2026-01-01", "2026-01-01T08:00:00", "1.25", {"value": 7}, None, True]}


def test_historico_de_vales_usa_recebimento_e_contestacoes_reais(context_db):
    from modelos import contestacao_model
    from modelos.vales_model import add_vale

    _app, fid = context_db
    set_current_session("admin", "admin", None)
    add_vale(fid, "2026-01-05", 25, "Recebido janeiro, desconto fevereiro", mes_desconto=2, ano_desconto=2026)
    add_vale(fid, "2024-01-05", 10, "Fora da janela", mes_desconto=1, ano_desconto=2024)
    add_vale(fid, "2026-01-07", 15, "Legado com desconto invalido", mes_desconto=1, ano_desconto=2026)
    add_vale(fid, "2026-01-08", 5, "Legado com data invalida", mes_desconto=1, ano_desconto=2026)
    with get_conn() as conn:
        conn.execute("UPDATE vales SET mes_desconto=13 WHERE data='2026-01-07'")
        conn.execute("UPDATE vales SET data='invalid-date' WHERE data='2026-01-08'")
    created = contestacao_model.criar_contestacao(fid, 1, 2026, "Contestacao sintetica detalhada", criado_por="context.employee")
    context = render(context_db)
    items = context["detalhes_cards"]["vales"]["itens"]
    assert {item["data_iso"] for item in items} == {"2026-01-05", "2026-01-07"}
    january = next(item for item in items if item["data_iso"] == "2026-01-05")
    assert (january["mes_ref"], january["mes_desconto"], january["valor_num"]) == (1, 2, 25)
    legacy = next(item for item in items if item["data_iso"] == "2026-01-07")
    assert legacy["mes_desconto"] == 1
    assert context["espelho_card"]["contestacao_aberta"] is True
    assert context["espelho_card"]["pode_contestar"] is False
    set_current_session("admin", "admin", None)
    contestacao_model.tratar_contestacao(created["id"], status=contestacao_model.STATUS_ACEITA,
                                       parecer_rh="Parecer sintetico", tratado_por="admin")
    closed = render(context_db)
    assert closed["espelho_card"]["contestacao_aberta"] is False
    assert closed["espelho_card"]["contestacao_label"] == f"Última: {contestacao_model.STATUS_ACEITA}"
    assert closed["espelho_card"]["pode_contestar"] is True


def test_ocultar_valor_usa_permissao_persistida_e_remove_card(context_db):
    from modelos.usuarios_model import grant_permission

    before = render(context_db)
    assert before["mostrar_valor_mes_portal"] is True
    assert "valor" in before["detalhes_cards"]
    set_current_session("admin", "admin", None)
    grant_permission("context.employee", routes.PORTAL_OCULTAR_VALOR_MES_PERMISSION)
    after = render(context_db)
    assert after["mostrar_valor_mes_portal"] is False
    assert "valor" not in after["detalhes_cards"]


def test_feriados_do_provedor_malformados_nao_quebram_calendario(context_db, monkeypatch):
    import modelos.feriados_model as holidays

    monkeypatch.setattr(holidays, "get_feriados", lambda _year: [
        {"data": ""}, {"data": "2026-02-31"}, {"data": "2026-02-01"},
        {"data": "2026-01-06", "descricao": "Feriado sintetico"},
    ])
    context = render(context_db)
    assert [day["data"] for day in context["feriados_mes"]] == ["2026-01-06"]
    assert all(day["data"] != "2026-01-06" for day in context["pendentes"])


@pytest.mark.parametrize("provider", ["bank", "ciencia", "onboarding"])
def test_servicos_opcionais_indisponiveis_tem_fallback_sem_mutar_ponto(context_db, monkeypatch, provider):
    import modelos.ciencia_vales_model as science
    import modelos.portal_onboarding_model as onboarding
    import servicos.banco_horas_service as bank

    _app, fid = context_db
    with get_conn() as conn:
        conn.execute("UPDATE funcionarios SET banco_horas_ativo=1 WHERE id=?", (fid,))

    def unavailable(*_args, **_kwargs):
        raise RuntimeError("synthetic optional provider unavailable")

    module, method = {"bank": (bank, "portal_banco_horas_card"), "ciencia": (science, "get_ciencia_vales"),
                      "onboarding": (onboarding, "obter_estado_onboarding")}[provider]
    monkeypatch.setattr(module, method, unavailable)
    context = render(context_db)
    if provider == "bank":
        assert context["banco_horas_card"] is None
    elif provider == "ciencia":
        assert context["ciencia_vales"] is None
    else:
        assert context["portal_onboarding"]["status"] == "indisponivel"
    with get_conn() as conn:
        assert conn.execute("SELECT count(*) FROM registros_ponto").fetchone()[0] == 0


def test_feriado_trabalhado_permanece_completo_e_admin_preview_sem_onboarding(context_db):
    from modelos.feriados_model import add_feriado
    from modelos.ponto_model import upsert_registro
    from tests._cob_helpers import sessao_admin

    app, fid = context_db
    set_current_session("admin", "admin", None)
    add_feriado("2026-01-06", "Feriado sintetico trabalhado")
    upsert_registro(fid, "2026-01-06", "08:00", "17:00", "", "", "", "")
    with app.test_request_context("/funcionarios"):
        sessao_admin(app)
        context = routes._build_funcionario_app_context(fid, 1, 2026)
        assert routes._build_funcionario_app_context(999999, 1, 2026) is None
    day = next(item for item in context["dias"] if item["data"] == "2026-01-06")
    assert day["status_key"] == "completo" and day["total_min"] == 540
    assert day["extras_100_min"] == 540
    assert context["portal_onboarding"]["status"] == "indisponivel"


def test_banco_desativado_entre_snapshot_e_leitura_nao_cria_card(context_db, monkeypatch):
    import servicos.banco_horas_service as bank

    _app, fid = context_db
    with get_conn() as conn:
        conn.execute("UPDATE funcionarios SET banco_horas_ativo=1 WHERE id=?", (fid,))
    original = bank.portal_banco_horas_card

    def concurrently_disabled(*args):
        with get_conn() as conn:
            conn.execute("UPDATE funcionarios SET banco_horas_ativo=0 WHERE id=?", (fid,))
        return original(*args)

    monkeypatch.setattr(bank, "portal_banco_horas_card", concurrently_disabled)
    assert render(context_db)["banco_horas_card"] is None


def test_falha_de_leitura_no_status_guiado_nao_muda_ponto(context_db, monkeypatch):
    import nucleo.database as database

    original = database.get_conn

    class ReadFailure:
        def __init__(self):
            self.conn = original()

        def __enter__(self):
            return self

        def execute(self, sql, *args):
            if "SELECT status, fechado_em, fechado_por" in sql:
                raise sqlite3.OperationalError("synthetic read failure")
            return self.conn.execute(sql, *args)

        def __exit__(self, *args):
            return self.conn.__exit__(*args)

        def __getattr__(self, name):
            return getattr(self.conn, name)

    monkeypatch.setattr(database, "get_conn", ReadFailure)
    context = render(context_db)
    assert context["status_fechamento_card"]["status"] == "aberto"
    with original() as conn:
        assert conn.execute("SELECT count(*) FROM registros_ponto").fetchone()[0] == 0


@pytest.mark.parametrize("field", ["mes_desconto", "ano_desconto"])
def test_historico_com_periodo_legado_nao_numerico_usa_data_sem_reescrever_vale(context_db, field):
    from modelos.vales_model import add_vale, get_vales

    _app, fid = context_db
    set_current_session("admin", "admin", None)
    add_vale(fid, "2026-01-09", 12.5, "Periodo legado sintetico", mes_desconto=2, ano_desconto=2026)
    with get_conn() as conn:
        # Colunas SQLite de afinidade INTEGER aceitam texto legado. Os nomes
        # abaixo são fixos do parametrizador, nunca dados de uma requisição.
        sql = {"mes_desconto": "UPDATE vales SET mes_desconto='legacy-invalid'",
               "ano_desconto": "UPDATE vales SET ano_desconto='legacy-invalid'"}[field]
        conn.execute(sql)
    before = get_vales(fid)
    context = render(context_db)
    items = context["detalhes_cards"]["vales"]["itens"]
    assert len(items) == 1
    assert (items[0]["mes_desconto"], items[0]["ano_desconto"], items[0]["valor_num"]) == (1, 2026, 12.5)
    assert get_vales(fid) == before


def test_vales_detalhe_resume_o_mes_de_referencia(context_db):
    """O card de vales abre no mes do resumo, nao no historico inteiro."""
    from modelos.vales_model import add_vale

    _app, fid = context_db
    vazio = render(context_db)["detalhes_cards"]["vales"]
    assert vazio["resumo"].startswith("0 vale(s)")
    assert vazio["vazio"] == "Nenhum vale recebido em Janeiro/2026."

    set_current_session("admin", "admin", None)
    add_vale(fid, "2026-01-05", 25, "Vale janeiro A", mes_desconto=1, ano_desconto=2026)
    add_vale(fid, "2026-01-20", 15, "Vale janeiro B", mes_desconto=1, ano_desconto=2026)
    add_vale(fid, "2025-12-10", 99, "Vale dezembro anterior", mes_desconto=12, ano_desconto=2025)

    card = render(context_db)["detalhes_cards"]["vales"]
    assert (card["mes_referencia"], card["ano_referencia"]) == (1, 2026)
    assert card["mes_referencia_label"] == "Janeiro/2026"
    assert card["summary_label"] == "Janeiro/2026"
    assert card["resumo"].startswith("2 vale(s)")
    assert "40,00" in card["resumo"]
    assert card["vazio"] == "Nenhum vale recebido em Janeiro/2026."
    # O historico continua disponivel para o usuario navegar a outros meses.
    assert {item["data_iso"] for item in card["itens"]} == {
        "2026-01-05",
        "2026-01-20",
        "2025-12-10",
    }


def test_falha_no_provedor_de_feriados_preserva_calculo_e_dados(context_db, monkeypatch):
    import modelos.feriados_model as holidays

    set_current_session("admin", "admin", None)
    holidays.add_feriado("2026-01-06", "Feriado sintetico")
    baseline = render(context_db)
    assert [item["data"] for item in baseline["feriados_mes"]] == ["2026-01-06"]

    def unavailable(_year):
        raise sqlite3.OperationalError("synthetic calendar provider unavailable")

    # O cálculo já carregou seu cache: a falha subsequente afeta somente a
    # consulta opcional do calendário, não substitui o cálculo de ponto.
    monkeypatch.setattr(holidays, "get_feriados", unavailable)
    context = render(context_db)
    assert context["feriados_mes"] == []
    # A marcação visual de feriado depende dessa consulta e fica indisponível;
    # os cálculos e registros oficiais, ao contrário, precisam ser preservados.
    calculation_fields = ("data", "total_min", "extras_100_min", "marks", "tem_registro", "integridade_ok")
    assert [tuple(day[key] for key in calculation_fields) for day in context["dias"]] == [
        tuple(day[key] for key in calculation_fields) for day in baseline["dias"]
    ]
    assert baseline["dias"][5]["status_key"] == "feriado"
    assert context["dias"][5]["status_key"] != "feriado"
    with get_conn() as conn:
        assert conn.execute("SELECT count(*) FROM feriados WHERE data='2026-01-06'").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM registros_ponto").fetchone()[0] == 0
