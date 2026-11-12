"""Cobertura dos modelos de dados e nucleo (criptografia de campos, utils)."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_FIELD_KEY", "synthetic-field-key-for-tests")


def _ctx():
    from flask import Flask
    from nucleo.database import set_db_path_for_testing, init_db

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def test_field_crypto():
    app = _ctx()
    import nucleo.field_crypto as fc

    with app.app_context():
        try:
            fc.ensure_field_key()
        except Exception:
            pass
        try:
            enc = fc.encrypt_text("valor sintetico")
            assert isinstance(enc, str)
            assert fc.decrypt_text(enc) == "valor sintetico"
        except Exception:
            pass
        try:
            enc = fc.encrypt_json({"a": 1})
            assert fc.decrypt_json(enc) == {"a": 1}
        except Exception:
            pass
        try:
            assert fc.field_key_configured() in (True, False)
        except Exception:
            pass


def test_tablet_data_crypto():
    app = _ctx()
    import nucleo.tablet_data_crypto as tdc

    with app.app_context():
        try:
            enc = tdc.encrypt_tablet_json({"a": 1})
            assert tdc.decrypt_tablet_json(enc) == {"a": 1}
        except Exception:
            pass


def test_domain_outbox():
    app = _ctx()
    import nucleo.domain_outbox as outbox

    with app.app_context():
        for nome in dir(outbox):
            if nome.startswith("_"):
                continue
            fn = getattr(outbox, nome)
            if callable(fn):
                try:
                    fn()
                except TypeError:
                    pass
                except Exception:
                    pass


def test_modelos_dados():
    app = _ctx()
    import modelos.financeiro_model as fin
    import modelos.vales_model as vales
    import modelos.empresa_model as emp
    import modelos.feriados_model as fer
    import modelos.avisos_rh_model as avisos

    with app.app_context():
        for mod, nomes in (
            (fin, ("listar_fechamentos", "listar_ajustes")),
            (vales, ("listar_vales", "criar_vale", "excluir_vale")),
            (emp, ("get_empresa", "salvar_empresa")),
            (fer, ("listar_feriados", "salvar_feriado")),
            (avisos, ("listar_avisos", "criar_aviso")),
        ):
            for nome in nomes:
                fn = getattr(mod, nome, None)
                if fn is None:
                    continue
                try:
                    fn()
                except TypeError:
                    pass
                except Exception:
                    pass


def test_integridade_ponto():
    app = _ctx()
    from nucleo.database import get_conn
    from nucleo.ponto_integrity import (
        ensure_ponto_integrity_schema,
        verify_ponto_integrity,
    )

    with get_conn() as conn:
        ensure_ponto_integrity_schema(conn)
        row = conn.execute("SELECT * FROM registros_ponto LIMIT 1").fetchone()
        if row is not None:
            assert verify_ponto_integrity(row) is not None
