"""Cobertura complementar de servicos/analytics_service.py."""

import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import date

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _ctx():
    from flask import Flask

    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import init_db, set_current_session, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    from servicos.tablet_piloto_db import init_tablet_piloto_db
    init_tablet_piloto_db()
    fid = add_funcionario(
        "Ana Extras",
        "11144477735",
        "",
        "",
        "Analista",
        50,
        "2026-01-01",
        "Ativo",
        departamento="Operacao",
        tipo_pagamento="hora",
    )
    upsert_registro(
        fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho"
    )
    set_current_session("admin", "admin", None)
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app, fid


def test_helpers_basicos_e_cache_suffix():
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    app, fid = _ctx()
    with app.app_context():
        assert AnalyticsService._normalize_filters({"funcionario_id": str(fid)})["funcionario_id"] == fid
        assert AnalyticsService._cache_suffix() == "default"
        assert AnalyticsService._cache_suffix({"funcionario_id": fid}) == f"funcionario_id={fid}"
        assert AnalyticsService._build_vales_filter_sql(
            1, 2026, {"funcionario_id": fid, "departamento": "Operacao"}
        )[2] == [1, 2026, fid, "Operacao"]
        assert AnalyticsService._build_history_filter_sql(
            {"funcionario_id": fid, "turno": "Diurno", "departamento": "Operacao"}
        )[2] == [fid, "Diurno", "Operacao"]
        assert svc._media_ponderada([1, 2, 3]) > 0
        assert svc._calcular_valor_bruto_mensalista(
            {"salario_mensal": 3200, "carga_horaria_mensal": 220, "tipo_pagamento": "mensal"},
            5,
            0,
            0,
        ) > 0
        _, clauses, params = svc._build_history_filter_sql(
            {"funcionario_id": fid, "turno": "Diurno", "departamento": "Operacao"}
        )
        assert len(clauses) == 4
        assert params == [fid, "Diurno", "Operacao"]


def test_delegates_e_documentos():
    from servicos.analytics_service import AnalyticsService

    app, fid = _ctx()
    svc = AnalyticsService()
    with app.app_context():
        assert svc._periodo_anterior(1, 2026) == (12, 2025)
        assert svc._periodo_seguinte(12, 2025) == (1, 2026)
        assert svc._formatar_periodo(1, 2026) == "jan/2026"
        assert svc._normalizar_data_base(date(2026, 1, 5)) == date(2026, 1, 5)
        assert svc._mes_em_aberto(1, 2026, date(2026, 1, 5)) is True
        assert svc._listar_funcionarios_para_projecao(1, 2026)[fid]["id"] == fid
        assert svc._carregar_historico_pagamento([fid], 1, 2026) == {}
        assert svc._montar_projecao_funcionario(
            {"id": fid, "nome": "Ana Extras", "tipo_pagamento": "hora", "valor_hora": 50},
            [],
            1,
            2026,
        ) is not None
        assert svc._documento_conferencia_periodo("Contrato PJ/Horista", 1, 2026) == (
            0,
            0,
            "cadastro",
        )
        assert svc._documento_conferencia_periodo("espelho", 1, 2026) == (1, 2026, "mensal")
        assert svc._documento_esta_conferido(
            {(fid, "espelho", 1, 2026)},
            fid,
            "espelho",
            1,
            2026,
        )
        assert svc._pct_variacao(120, 100) == 20.0
        assert svc._pct_variacao(120, 0) == 0.0
        assert svc._severidade_por_pontos(70) == "critical"
        assert svc._severidade_por_pontos(35) == "warning"
        assert svc._severidade_por_pontos(0) == "info"
        assert svc._is_clt_row({"tipo_pagamento": "mensal"}) is True


def test_as_helpers_invalid_values():
    import servicos.analytics_service as analytics

    assert analytics._as_mapping_list("nope") == []
    assert analytics._as_mapping_list([{"a": 1}, "nope"]) == [{"a": 1}]
    assert analytics._as_float("nope") == 0.0
    assert analytics._as_int(None) == 0
    assert analytics._as_int("nope") == 0
    assert analytics._as_int(object()) == 0
    assert analytics._as_int("42") == 42


def _seed_analytics_data():
    import os
    import tempfile

    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from modelos.usuarios_model import add_usuario
    from modelos.vales_model import add_vale
    from nucleo.database import get_conn, init_db, set_current_session, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "analytics-extras.db")
    set_db_path_for_testing(db)
    init_db()
    from servicos.tablet_piloto_db import init_tablet_piloto_db
    init_tablet_piloto_db()

    clt = add_funcionario(
        "Ana Absenteista",
        "11144477735",
        "",
        "",
        "Analista",
        30,
        "2025-01-01",
        "Ativo",
        tipo_pagamento="mensal",
        departamento="Operacao",
        banco_horas_ativo=1,
        salario_mensal=3200,
    )
    pj = add_funcionario(
        "Bruno PJ",
        "52998224725",
        "12345678000195",
        "",
        "Consultor",
        5,
        "2025-01-01",
        "Ativo",
        tipo_pagamento="mensal",
        departamento="Projetos",
        salario_mensal=8000,
    )
    add_usuario("analista.extras", "SenhaForte1", "padrao", clt)

    dias = [f"2026-01-{day:02d}" for day in range(5, 31)]
    dias_falta = {"2026-01-06", "2026-01-13", "2026-01-20"}
    for idx, day in enumerate(dias):
        if day in dias_falta:
            upsert_registro(clt, day, "", "", "", "", "", "", "Falta")
            continue
        if idx % 4 == 0:
            upsert_registro(clt, day, "08:30", "12:00", "13:00", "20:00", "", "", "Trabalho")
        else:
            upsert_registro(clt, day, "08:00", "12:00", "13:00", "20:00", "", "", "Trabalho")
    upsert_registro(clt, "2026-01-08", "08:00", "", "", "", "", "", "Trabalho")

    for day in dias:
        if day in dias_falta or day in {"2026-01-08", "2026-01-24"}:
            continue
        upsert_registro(pj, day, "08:00", "17:00", "", "", "", "", "Trabalho")

    set_current_session("admin", "admin", None)
    add_vale(clt, "2026-01-05", 1500.0, "Vale alto", mes_desconto=1, ano_desconto=2026)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO fechamentos_mensais "
            "(funcionario_id, mes, ano, valor_liquido, status, observacao, criado_por, criado_em, atualizado_em, valor_liquido_centavos) "
            "VALUES (?, 1, 2026, 3200, 'pago', 'Fechamento de Janeiro', 'admin', ?, ?, 320000)",
            (clt, "2026-01-31T18:00:00", "2026-01-31T18:00:00"),
        )
        conn.execute(
            "INSERT INTO ajustes_financeiros "
            "(funcionario_id, mes, ano, tipo, valor, descricao, criado_por, criado_em, valor_centavos) "
            "VALUES (?, 1, 2026, 'credito', 250, 'Ajuste sintetico', 'admin', '2026-01-31T18:30:00', 25000)",
            (clt,),
        )
        conn.execute(
            "INSERT INTO backup_eventos "
            "(tipo, arquivo, tamanho_bytes, criptografado, status, usuario, origem, detalhes, criado_em) "
            "VALUES ('backup', 'backup-sint.db', 1024, 1, 'ok', 'admin', 'system', '{}', '2026-01-31T19:00:00')"
        )
        conn.commit()
    from modelos.auditoria_model import log_acao

    for i in range(8):
        log_acao(
            "admin",
            "AJUSTE_MANUAL",
            "registros_ponto",
            registro_id=f"{clt}_2026-01-{(5 + i):02d}",
            detalhes={
                "funcionario_id": clt,
                "tipo_evento": "ajuste_manual",
                "justificativa_alteracao": "Correcao sintetica autorizada",
                "alteracoes": [{"campo": "entrada1", "de": "08:00", "para": "08:30"}],
                "data": "2026-01-31",
            },
        )
    set_current_session("admin", "admin", None)
    cliente = __import__("servicos.cache_service", fromlist=["CacheManager"]).CacheManager()
    cliente.clear_all()
    return clt, pj


@pytest.fixture(scope="module")
def analytics_snapshot(tmp_path_factory, sqlite_test_directory):
    """Prepara via APIs reais uma vez; o snapshot nunca é banco de trabalho."""
    from nucleo.database import get_current_db_path

    ids = _seed_analytics_data()
    snapshot = tmp_path_factory.mktemp("analytics-snapshot") / "seed.db"
    sqlite_test_directory(snapshot.parent)
    with closing(sqlite3.connect(get_current_db_path())) as source, closing(sqlite3.connect(snapshot)) as target:
        source.backup(target)
    return snapshot, ids


@pytest.fixture
def analytics_copy(analytics_snapshot, tmp_path):
    from nucleo.database import init_db, set_current_session, set_db_path_for_testing
    from servicos.tablet_piloto_db import init_tablet_piloto_db

    snapshot, ids = analytics_snapshot

    def clone(name):
        destination = tmp_path / name
        # backup() inclui WAL e cria arquivo independente, sem compartilhar conexões.
        with closing(sqlite3.connect(f"file:{snapshot}?mode=ro", uri=True)) as source, closing(sqlite3.connect(destination)) as target:
            source.backup(target)
        set_db_path_for_testing(str(destination))
        init_db()
        init_tablet_piloto_db()
        set_current_session("admin", "admin", None)
        return ids

    yield clone
    set_current_session(None, None, None)


@pytest.fixture
def analytics_data(analytics_copy):
    return analytics_copy("analytics.db")


def test_snapshot_analitico_nao_compartilha_mutacoes(analytics_copy):
    from nucleo.database import get_conn

    clt, pj = analytics_copy("first.db")
    with get_conn() as conn:
        original = conn.execute("SELECT nome FROM funcionarios WHERE id=?", (clt,)).fetchone()[0]
        conn.execute("UPDATE funcionarios SET nome='alterado' WHERE id=?", (clt,))
        conn.execute("DELETE FROM registros_ponto WHERE funcionario_id=?", (pj,))
    assert analytics_copy("second.db") == (clt, pj)
    with get_conn() as conn:
        assert conn.execute("SELECT nome FROM funcionarios WHERE id=?", (clt,)).fetchone()[0] == original
        assert conn.execute("SELECT count(*) FROM registros_ponto WHERE funcionario_id=?", (pj,)).fetchone()[0] > 0


def test_futuro_consolidado_e_alertas_com_dados_pesados(analytics_data):
    clt, pj = analytics_data
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    svc.cache.clear_all()
    svc.sincronizar_periodo(1, 2026)
    svc.cache.clear_all()
    assert svc.obter_consolidado_mensal(12, 2099) is not None
    assert svc.obter_consolidado_mensal(1, 2026) is not None

    r = svc.obter_risco_vinculo_pj(1, 2026)
    assert isinstance(r, list)
    assert any(item["funcionario_id"] == pj for item in r)

    r = svc.obter_banco_horas_analytics(1, 2026)
    assert r is not None
    timeline = svc.obter_linha_tempo_executiva_mensal(1, 2026, {"funcionario_id": clt, "departamento": "Operacao"})
    assert timeline is not None
    alertas = svc.obter_alertas_inteligentes(1, 2026)
    assert isinstance(alertas, list)
    ids = {item["funcionario_id"] for item in alertas if isinstance(item, dict)}
    assert clt in ids or pj in ids
    auditoria = svc.obter_auditoria_visual(1, 2026, {"funcionario_id": clt, "departamento": "Operacao"})
    assert isinstance(auditoria, list)


def test_justificativas_escopo_setorial_e_atualizacao(analytics_data):
    clt, pj = analytics_data
    from modelos.usuarios_model import add_usuario
    from nucleo.access_scope import replace_user_scopes
    from nucleo.database import get_conn, set_current_session
    from servicos.analytics_service import AnalyticsService

    add_usuario("setor.extras", "SenhaForte1", "padrao", None)
    with get_conn() as conn:
        replace_user_scopes(
            conn,
            "setor.extras",
            [{"tipo": "setor", "valor": "Operacao"}],
        )
        conn.commit()

    svc = AnalyticsService()
    svc.cache.clear_all()
    criado = svc.criar_justificativa(
        {
            "funcionario_id": clt,
            "data": "2026-01-15",
            "tipo": "atestado",
            "descricao": "Atestado sintetico",
        }
    )
    assert isinstance(criado, list)
    with get_conn() as conn:
        justificativa_id = conn.execute(
            "SELECT id FROM justificativas_ponto WHERE funcionario_id=?",
            (clt,),
        ).fetchone()[0]

    set_current_session("setor.extras", "padrao", None)
    rows = svc.listar_justificativas(1, 2026, {"departamento": "Operacao"})
    assert any(row["funcionario_id"] == clt for row in rows)

    with get_conn() as conn:
        replace_user_scopes(
            conn,
            "setor.extras",
            [{"tipo": "setor", "valor": "Projetos"}],
        )
        conn.commit()
    # A pessoa PJ nao tem escopo e a operacao nao esta no setor permitido.
    with __import__("pytest").raises(PermissionError):
        svc.atualizar_justificativa(justificativa_id, {"status": "aprovado"})

    with get_conn() as conn:
        replace_user_scopes(
            conn,
            "setor.extras",
            [{"tipo": "setor", "valor": "Operacao"}],
        )
        conn.commit()
    assert svc.atualizar_justificativa(justificativa_id, {"status": "invalido"}) == {
        "erro": "Status de justificativa inválido."
    }
    r = svc.atualizar_justificativa(
        justificativa_id,
        {"status": "aprovado", "anexo_path": "documentacao/atestado.pdf"},
    )
    assert isinstance(r, list)
    with get_conn() as conn:
        vinculado = conn.execute(
            "SELECT caminho FROM justificativa_anexos WHERE justificativa_id=?",
            (justificativa_id,),
        ).fetchone()
    assert vinculado["caminho"] == "documentacao/atestado.pdf"

    # PJ/Horista retorna erro sem gravar solicitacao.
    with get_conn() as conn:
        replace_user_scopes(
            conn,
            "setor.extras",
            [{"tipo": "setor", "valor": "Projetos"}],
        )
        conn.commit()
    r = svc.criar_justificativa(
        {
            "funcionario_id": pj,
            "data": "2026-01-16",
            "tipo": "atestado",
            "descricao": "Justificativa PJ sintetica",
        }
    )
    assert r["erro"].startswith("Justificativas")


def test_public_dashboards_sem_argumentos_e_filtros(analytics_data):
    clt, pj = analytics_data
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    assert svc.obter_dashboard_principal() is not None
    assert svc.obter_dashboard_operacional() is not None
    assert svc.obter_dashboard_financeiro() is not None
    assert svc.obter_dashboard_rh() is not None
    assert svc.obter_dashboard_rh(1, 2026, {"departamento": "Operacao"}) is not None
    assert svc.obter_dashboard_rh(1, 2026, {"funcionario_id": clt}) is not None
    assert svc.obter_dashboard_operacional(1, 2026, {"departamento": "Operacao"}) is not None
    assert svc.obter_dashboard_financeiro(1, 2026, {"funcionario_id": clt}) is not None

    assert svc._sql_valor_hora_base() .strip().startswith("CASE")
    assert "CASE" in svc._sql_horas_extras_50()
    assert "CASE" in svc._sql_custo_horas_extras()


def test_receita_contratos_crud_e_analise(analytics_data):
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    cliente = svc.salvar_cliente_receita(
        {"nome": "Cliente Cobertura", "codigo": "CLI-COV", "observacao": "Sintetico", "ativo": True}
    )
    assert cliente and cliente["nome"] == "Cliente Cobertura"
    cliente_id = int(cliente["id"])

    contrato = svc.salvar_contrato_receita(
        {
            "cliente_id": cliente_id,
            "nome": "Contrato Cobertura",
            "codigo": "CONTR-COV",
            "vigencia_inicio": "2026-01-01",
            "vigencia_fim": "2026-12-31",
            "modelo_receita": "mensal",
            "receita_mensal": 12000,
            "departamento": "Operacao",
            "ativo": True,
        }
    )
    assert contrato and contrato["nome"] == "Contrato Cobertura"
    assert svc.obter_cliente_receita(cliente_id)["codigo"] == "CLI-COV"
    assert svc.listar_clientes_receita(ativo=True)
    assert svc.listar_contratos_receita(ativo=True, cliente_id=cliente_id, departamento="Operacao", mes=1, ano=2026)

    svc.desativar_contrato_receita(int(contrato["id"]), "admin")
    svc.desativar_cliente_receita(cliente_id, "admin")


def test_alta_densidade_public_functions_entregam_dados_reais(analytics_data):
    clt, pj = analytics_data
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    svc.cache.clear_all()
    svc.sincronizar_periodo(1, 2026)
    svc.cache.clear_all()

    assert svc.obter_mapa_conformidade_diario(1, 2026)["dias"]
    simulador = svc.obter_simulador_cenarios(1, 2026)
    assert simulador is not None
    complementares = svc.obter_analytics_complementares(1, 2026)
    assert complementares is not None
    assert complementares["qualidade_dados"] is not None
    assert svc.obter_painel_qualidade_dados(1, 2026) is not None
    documentos = svc.obter_central_documentos_pendentes(1, 2026)
    assert documentos is not None
    svc.obter_central_alertas_inteligentes(1, 2026)
    svc.obter_centro_evidencias(1, 2026)
    svc.obter_analytics_complementares(1, 2026, {"funcionario_id": clt, "departamento": "Operacao"})
    assert svc.obter_matriz_clt_pj_horista(1, 2026)["resumo"]["clt"] >= 1


def test_sincronizacao_incremental_e_regras_trabalhistas(analytics_data):
    clt, _pj = analytics_data
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    svc.sincronizar_periodo(1, 2026)
    svc.sincronizar_funcionarios_periodos([(clt, 1, 2026), (clt, 1, 2026)])
    svc.sincronizar_funcionario(clt)
    regras = svc.salvar_regras_trabalhistas({"limite_diario_horas": 8})
    assert regras is not None


def test_qualidade_dados_com_cadastro_ruim(analytics_data):
    from modelos.funcionarios_model import add_funcionario
    from servicos.analytics_service import AnalyticsService

    svc = AnalyticsService()
    svc.cache.clear_all()
    add_funcionario(
        "Funcionario Ruim",
        "39053344705",
        "",
        "",
        "",
        0,
        "",
        "Ativo",
        tipo_pagamento="mensal",
        departamento="",
        salario_mensal=0,
        carga_horaria_mensal=0,
    )
    svc.cache.clear_all()
    painel = svc.obter_painel_qualidade_dados(1, 2026)
    assert painel["problemas"]
    assert any("Funcionario Ruim" in str(item.get("funcionario", "")) or item.get("detalhe") for item in painel["problemas"])
