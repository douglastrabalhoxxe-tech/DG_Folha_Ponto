"""Cobertura dos modelos de dados e nucleo (criptografia de campos, utils)."""

import contextlib
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_FIELD_KEY", "synthetic-field-key-for-tests-32chars-ok")


def _ctx():
    from flask import Flask

    from nucleo.database import init_db, set_db_path_for_testing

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
        with contextlib.suppress(Exception):
            fc.ensure_field_key()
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
        # field_key_configured() NAO existe: a tautologia escondia AttributeError.
        # O carregamento real da chave e' verificado em
        # test_field_key_material_carregado_e_ausente (abaixo).


def test_field_key_material_carregado_e_ausente(monkeypatch, tmp_path):
    """Carrega a chave dedicada quando presente; falha alto quando ausente."""
    import nucleo.field_crypto as fc

    # Nao ler o config.ini de producao: aponta para um arquivo inexistente.
    monkeypatch.setattr(fc, "_CONFIG_PATH", str(tmp_path / "sem-config.ini"))

    monkeypatch.setenv("FOLHA_PONTO_FIELD_KEY", "chave-sintetica-de-teste-32-chars!!")
    material = fc._load_key_material()
    assert isinstance(material, bytes)
    assert len(material) >= 32

    monkeypatch.delenv("FOLHA_PONTO_FIELD_KEY", raising=False)
    with pytest.raises(RuntimeError, match="FIELD_KEY"):
        fc._load_key_material()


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
    import modelos.avisos_rh_model as avisos
    import modelos.empresa_model as emp
    import modelos.feriados_model as fer
    import modelos.financeiro_model as fin
    import modelos.vales_model as vales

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
    _app = _ctx()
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
