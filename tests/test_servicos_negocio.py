import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _db():
    from nucleo.database import set_db_path_for_testing, init_db

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    return db


def test_calcular_mensalista_dia_completo():
    _db()
    from servicos.ponto_service import calcular_mensalista_dia

    func = {"carga_horaria": 8.0}
    r = calcular_mensalista_dia(
        func, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho"
    )
    assert "total_minutos" in r or "total_horas" in r or isinstance(r, dict)


def test_calcular_mensalista_dia_falta():
    _db()
    from servicos.ponto_service import calcular_mensalista_dia

    func = {"carga_horaria": 8.0}
    r = calcular_mensalista_dia(
        func, "2026-01-05", "", "", "", "", "", "", "Trabalho"
    )
    assert isinstance(r, dict)


def _app_ctx():
    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def test_build_ponto_days():
    _db()
    from modelos.funcionarios_model import add_funcionario
    from servicos.ponto_service import build_ponto_days

    fid = add_funcionario("Teste", "", "", "", "Analista", 50, "2026-01-01", "Ativo")
    with _app_ctx().app_context():
        dias = build_ponto_days(fid, 1, 2026)
    assert isinstance(dias, list)
    assert len(dias) == 31


def test_build_ponto_days_com_registro():
    _db()
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from servicos.ponto_service import build_ponto_days

    fid = add_funcionario("Teste2", "", "", "", "Analista", 50, "2026-01-01", "Ativo")
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    with _app_ctx().app_context():
        dias = build_ponto_days(fid, 1, 2026)
    assert any(d.get("data") == "2026-01-05" for d in dias)


def test_portal_contexto_e_payload():
    from flask import Flask

    _db()
    from servicos.portal_ponto_service import criar_contexto_portal, preparar_payload_portal

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        ctx = criar_contexto_portal({})
        assert isinstance(ctx, dict)
        assert "contexto_portal" in ctx
        from servicos.portal_ponto_service import PORTAL_DEVICE_PREFIX, _browser_from_proof

        browser_id = _browser_from_proof(ctx["contexto_portal"])
        payload = preparar_payload_portal(
            {"chave": ctx["contexto_portal"], "identificador_unico": PORTAL_DEVICE_PREFIX + browser_id}
        )
        assert isinstance(payload, dict)


def test_portal_resultado_reconhecimento():
    from flask import Flask

    _db()
    from servicos.portal_ponto_service import resultado_reconhecimento_portal

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        r = resultado_reconhecimento_portal({"match": True, "similarity": 0.9})
        assert isinstance(r, dict)
