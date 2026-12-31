"""Cobertura direta de servicos/contingencia_service.py — helpers e fluxos.

SQLite sintetico em tmp_path; nada operacional e tocado.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db(tmp_path):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def _funcionario(app, nome="Teste Escopo"):
    from modelos.funcionarios_model import add_funcionario

    with app.app_context():
        return add_funcionario(
            nome, "39053344705", "", "", "Analista", 50,
            "2026-01-01", "Ativo", tipo_pagamento="hora",
        )


def test_valid_date_time():
    from servicos.contingencia_service import _valid_date, _valid_time

    assert _valid_date("2026-11-13") == "2026-11-13"
    try:
        _valid_date("13/11/2026")
        raise AssertionError()
    except ValueError:
        pass
    assert _valid_time("08:30") == "08:30"
    assert _valid_time("") == ""
    try:
        _valid_time("25:99")
        raise AssertionError()
    except ValueError:
        pass


def test_normalizar_funcionario_id_invalido(tmp_path):
    from servicos.contingencia_service import _normalizar_funcionario_id

    assert _normalizar_funcionario_id(None) is None
    assert _normalizar_funcionario_id("") is None
    assert _normalizar_funcionario_id(0) is None
    try:
        _normalizar_funcionario_id("abc")
        raise AssertionError()
    except ValueError as exc:
        assert "Funcionario invalido" in str(exc)


def test_normalizar_funcionario_id_inexistente(tmp_path):
    app = _db(tmp_path)
    from servicos.contingencia_service import _normalizar_funcionario_id

    with app.app_context():
        try:
            _normalizar_funcionario_id(9999)
            raise AssertionError()
        except ValueError as exc:
            assert "nao encontrado" in str(exc)


def test_catalogo_contingencia():
    from servicos.contingencia_service import catalogo_contingencia

    catalogo = catalogo_contingencia()
    assert catalogo["cenarios"]
    assert "aberta" in catalogo["status"]


def test_listar_contingencias_status_invalido(tmp_path):
    app = _db(tmp_path)

    from servicos.contingencia_service import listar_contingencias

    with app.app_context():
        try:
            listar_contingencias("status_inexistente")
            raise AssertionError()
        except ValueError:
            pass


def test_criar_validacao_completa(tmp_path):
    app = _db(tmp_path)

    from servicos import contingencia_service as svc

    with app.app_context():
        cenario_valido = next(iter(svc.CENARIOS_CONTINGENCIA))["key"]
        base = {
            "cenario": cenario_valido,
            "severidade": "media",
            "direcao": "entrada",
            "descricao": "Descricao suficientemente longa para a regra.",
            "funcionario_id": None,
        }
        # cenario invalido
        try:
            svc.criar_contingencia({**base, "cenario": "inexistente"}, "t")
            raise AssertionError()
        except ValueError:
            pass
        # severidade invalida
        try:
            svc.criar_contingencia({**base, "severidade": "urgente"}, "t")
            raise AssertionError()
        except ValueError:
            pass
        # direcao invalida
        try:
            svc.criar_contingencia({**base, "direcao": "lateral"}, "t")
            raise AssertionError()
        except ValueError:
            pass
        # descricao curta
        try:
            svc.criar_contingencia({**base, "descricao": "curta"}, "t")
            raise AssertionError()
        except ValueError:
            pass
        # data invalida
        try:
            svc.criar_contingencia({**base, "data_ocorrencia": "31/12/2026"}, "t")
            raise AssertionError()
        except ValueError:
            pass
        # fluxo completo ok
        item = svc.criar_contingencia(base, "tester")
        assert item["cenario"] == cenario_valido
        assert item["status"] == "aberta"
        # revisar com status invalido
        try:
            svc.revisar_contingencia(item["id"], {"status": "concluida"}, "t")
            raise AssertionError()
        except ValueError:
            pass
        # obter inexistente
        try:
            svc.obter_contingencia(9999)
            raise AssertionError()
        except ValueError:
            pass
        # revisar inexistente
        try:
            svc.revisar_contingencia(9999, {"status": "resolvida"}, "t")
            raise AssertionError()
        except ValueError:
            pass
        # revisar de verdade
        revisada = svc.revisar_contingencia(
            item["id"], {"status": "resolvida", "parecer_revisao": "resolvido em teste"}, "t",
        )
        assert revisada["status"] == "resolvida"
        # lista e resumo nao podem quebrar (admin tem acesso global)
        from nucleo.database import set_current_session

        set_current_session("admin", "admin", None)
        assert svc.listar_contingencias("resolvida")
        resumo = svc.resumo_contingencias()
        assert resumo["por_status"]["resolvida"] >= 1


def test_funcionario_escopo_e_criar_com_funcionario(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from servicos import contingencia_service as svc

    with app.app_context():
        from nucleo.database import set_current_session

        set_current_session("admin", "admin", None)
        item = svc.criar_contingencia(
            {
                "cenario": next(iter(svc.CENARIOS_CONTINGENCIA))["key"],
                "severidade": "critica",
                "direcao": "intervalo",
                "descricao": "Funcionario esqueceu de registrar o retorno.",
                "funcionario_id": fid,
            },
            "tester",
        )
        assert item["funcionario"]["id"] == fid
        revisada = svc.revisar_contingencia(
            item["id"], {"status": "em_revisao"}, "tester",
        )
        assert revisada["status"] == "em_revisao"


def test_escopo_fail_closed_para_usuario_padrao(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from nucleo.database import set_current_session
    from servicos import contingencia_service as svc

    with app.app_context():
        set_current_session("admin", "admin", None)
        item = svc.criar_contingencia(
            {
                "cenario": next(iter(svc.CENARIOS_CONTINGENCIA))["key"],
                "severidade": "baixa",
                "direcao": "nao_aplicavel",
                "descricao": "Contingencia vinculada a funcionario especifico.",
                "funcionario_id": fid,
            },
            "admin",
        )
        # usuario padrao sem escopo: fail-closed em todos os pontos
        set_current_session("noscope", "padrao", None)
        try:
            svc._normalizar_funcionario_id(fid)
            raise AssertionError()
        except ValueError as exc:
            assert "fora do escopo" in str(exc)
        try:
            svc.obter_contingencia(item["id"])
            raise AssertionError()
        except ValueError as exc:
            assert "nao encontrada" in str(exc)
        try:
            svc.revisar_contingencia(item["id"], {"status": "resolvida"}, "noscope")
            raise AssertionError()
        except ValueError as exc:
            assert "nao encontrada" in str(exc)


def test_revisar_update_zera_rowcount(tmp_path, monkeypatch):
    app = _db(tmp_path)

    from nucleo.database import set_current_session
    from servicos import contingencia_service as svc

    with app.app_context():
        set_current_session("admin", "admin", None)
        item = svc.criar_contingencia(
            {
                "cenario": next(iter(svc.CENARIOS_CONTINGENCIA))["key"],
                "severidade": "baixa",
                "direcao": "entrada",
                "descricao": "Descricao suficientemente longa para a regra de dez caracteres.",
            },
            "admin",
        )

    real_get_conn = svc.get_conn

    class _ProxyConn:
        def __init__(self, real_conn):
            self._real = real_conn

        def __getattr__(self, name):
            return getattr(self._real, name)

        def execute(self, sql, params=()):
            if sql.strip().upper().startswith("UPDATE"):
                class _Cur:
                    rowcount = 0

                return _Cur()
            return self._real.execute(sql, params)

    real_ctx_factory = real_get_conn

    def _conn():
        ctx = real_ctx_factory()
        real_conn = ctx.__enter__()
        proxy = _ProxyConn(real_conn)

        class _Wrapper:
            def __enter__(self_):
                return proxy

            def __exit__(self_, exc_type, exc, tb):
                return ctx.__exit__(exc_type, exc, tb)

        return _Wrapper()

    monkeypatch.setattr(svc, "get_conn", _conn)
    with app.app_context():
        try:
            svc.revisar_contingencia(item["id"], {"status": "resolvida"}, "admin")
            raise AssertionError()
        except ValueError as exc:
            assert "nao encontrada" in str(exc)


def test_listar_contingencias_respeita_escopo_de_funcionarios(tmp_path, monkeypatch):
    """Escopo restrito filtra a lista, seja qual for a ordem dos testes."""
    app = _db(tmp_path)
    from nucleo.database import set_current_session
    from servicos import contingencia_service as svc

    set_current_session("admin", "admin", None)
    with app.app_context():
        fid = _funcionario(app)
        base = {
            "cenario": svc.CENARIOS_CONTINGENCIA[0]["key"],
            "descricao": "Descricao sintetica longa o bastante",
            "data_ocorrencia": "2026-01-05",
        }
        do_escopo = svc.criar_contingencia({**base, "funcionario_id": fid}, "t")
        svc.criar_contingencia(base, "t")
        assert len(svc.listar_contingencias()) == 2
        monkeypatch.setattr(svc, "employee_scope_clause", lambda *a, **k: (" AND c.funcionario_id=?", [fid]))
        assert [item["id"] for item in svc.listar_contingencias()] == [do_escopo["id"]]
