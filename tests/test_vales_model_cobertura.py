"""Cobertura direta de modelos/vales_model.py — helpers e fluxos sinteticos."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db(tmp_path):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def _funcionario(app, nome="Teste Vale"):
    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import set_current_session

    with app.app_context():
        set_current_session("admin", "admin", None)
        return add_funcionario(
            nome, "39053344705", "", "", "Operador", 50,
            "2026-01-01", "Ativo", tipo_pagamento="hora",
        )


def test_assert_periodo_sem_mes_ano(tmp_path):
    from modelos import vales_model as vm

    _app = _db(tmp_path)
    from nucleo.database import get_conn

    with get_conn() as conn:
        vm._assert_periodo_editavel_conn(conn, None, None)
        vm._assert_periodo_editavel_conn(conn, 11, None)


def test_assert_periodo_fechado(tmp_path):
    _app = _db(tmp_path)
    from modelos import vales_model as vm
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS fechamento_mensal_guiado (
                mes INTEGER, ano INTEGER, status TEXT
            )
            """)
        conn.execute(
            "INSERT INTO fechamento_mensal_guiado(mes, ano, status) VALUES (11, 2026, 'fechado')"
        )
        conn.commit()
        try:
            vm._assert_periodo_editavel_conn(conn, 11, 2026)
            raise AssertionError()
        except ValueError as exc:
            assert "fechado" in str(exc)


def test_get_vale_by_id_fora_escopo(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from modelos import vales_model as vm

    with app.app_context():
        from nucleo.database import set_current_session

        set_current_session("admin", "admin", None)
        vid = vm.add_vale(fid, "2026-11-13", 100.0, "vale teste")
        vm.set_current_session(None, "padrao", None) if hasattr(vm, "set_current_session") else None
    # usuário padrão sem escopo: deve retornar None
    from nucleo.database import set_current_session

    set_current_session("noscope.user", "padrao", None)
    assert vm.get_vale_by_id(vid) is None


def test_get_vales_sem_func_id(tmp_path):
    _app = _db(tmp_path)

    from modelos import vales_model as vm
    from nucleo.database import set_current_session

    set_current_session("noscope.user", "padrao", None)
    assert vm.get_vales() == []


def test_get_vales_escopo_force_all(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from modelos import vales_model as vm

    with app.app_context():
        from nucleo.database import set_current_session

        set_current_session("admin", "admin", None)
        _vid = vm.add_vale(fid, "2026-11-13", 25.0, "vale escopo")
    from nucleo.database import set_current_session

    set_current_session("noscope.user", "padrao", None)
    resultado = vm.get_vales(force_all=True)
    # scope clause aplicada; fail-closed retorna lista vazia sem escopo
    assert resultado == []


def test_add_vale_fora_escopo(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from modelos import vales_model as vm
    from nucleo.database import set_current_session

    set_current_session("noscope.user", "padrao", None)
    try:
        vm.add_vale(fid, "2026-11-13", 100.0, "vale fora")
        raise AssertionError()
    except ValueError as exc:
        assert "escopo" in str(exc)


def test_add_vale_sem_lastrowid(monkeypatch, tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from modelos import vales_model as vm

    real_get_conn = vm.get_conn


    class _ProxyConn:
        def __init__(self, real_conn):
            self._real = real_conn

        def __getattr__(self, name):
            return getattr(self._real, name)

        def execute(self, sql, params=()):
            if sql.strip().upper().startswith("INSERT INTO VALES"):
                class _FakeCur:
                    lastrowid = None

                return _FakeCur()
            return self._real.execute(sql, params)

    def _conn():
        ctx = real_get_conn()
        real_conn = ctx.__enter__()
        proxy = _ProxyConn(real_conn)

        class _Wrapper:
            def __enter__(self_):
                return proxy

            def __exit__(self_, exc_type, exc, tb):
                return ctx.__exit__(exc_type, exc, tb)

        return _Wrapper()

    monkeypatch.setattr(vm, "get_conn", _conn)
    with app.app_context():
        try:
            vm.add_vale(fid, "2026-11-13", 10.0, "vale sem id")
            raise AssertionError()
        except RuntimeError:
            pass


def test_add_vale_notify_falha_silencioso(monkeypatch, tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from modelos import vales_model as vm

    with app.app_context():
        monkeypatch.setattr(
            "servicos.push_notification_service.notify_vale_lancado",
            lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("push falhou")),
        )
        vid = vm.add_vale(fid, "2026-11-13", 10.0, "vale notify")
        assert isinstance(vid, int)


def test_update_vale_not_found(tmp_path):
    app = _db(tmp_path)

    from modelos import vales_model as vm

    with app.app_context():
        vm.update_vale(9999, "2026-11-13", 10.0, "atualizar")


def test_update_vale_fora_escopo(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from modelos import vales_model as vm

    with app.app_context():
        from nucleo.database import set_current_session

        set_current_session("admin", "admin", None)
        vid = vm.add_vale(fid, "2026-11-13", 50.0, "vale para update")
    from nucleo.database import set_current_session

    set_current_session("noscope.user", "padrao", None)
    try:
        vm.update_vale(vid, "2026-11-14", 60.0, "mudando")
        raise AssertionError()
    except ValueError:
        pass


def test_delete_vale_not_found(tmp_path):
    app = _db(tmp_path)

    from modelos import vales_model as vm

    with app.app_context():
        assert vm.delete_vale(9999, actor="tester", reason="unidade") is False


def test_delete_vale_fora_escopo(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from modelos import vales_model as vm

    with app.app_context():
        from nucleo.database import set_current_session

        set_current_session("admin", "admin", None)
        vid = vm.add_vale(fid, "2026-11-13", 75.0, "vale para delete")
    from nucleo.database import set_current_session

    set_current_session("noscope.user", "padrao", None)
    try:
        vm.delete_vale(vid, actor="noscope.user", reason="unidade")
        raise AssertionError()
    except ValueError:
        pass


def test_delete_vale_rowcount_zero(monkeypatch, tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from modelos import vales_model as vm

    with app.app_context():
        from nucleo.database import set_current_session

        set_current_session("admin", "admin", None)
        vid = vm.add_vale(fid, "2026-11-13", 75.0, "vale delete rowcount")

    real_get_conn = vm.get_conn

    class _ProxyConn:
        def __init__(self, real_conn):
            self._real = real_conn

        def __getattr__(self, name):
            return getattr(self._real, name)

        def execute(self, sql, params=()):
            upper = sql.strip().upper()
            if upper.startswith("DELETE FROM VALES"):
                class _FakeCur:
                    rowcount = 0

                return _FakeCur()
            return self._real.execute(sql, params)

    def _conn():
        ctx = real_get_conn()
        real_conn = ctx.__enter__()
        proxy = _ProxyConn(real_conn)

        class _Wrapper:
            def __enter__(self_):
                return proxy

            def __exit__(self_, exc_type, exc, tb):
                return ctx.__exit__(exc_type, exc, tb)

        return _Wrapper()

    monkeypatch.setattr(vm, "get_conn", _conn)
    with app.app_context():
        try:
            vm.delete_vale(vid, actor="tester", reason="unidade")
            raise AssertionError()
        except RuntimeError as exc:
            assert "mudou" in str(exc)


def test_delete_vale_lastrowid_none(monkeypatch, tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from modelos import vales_model as vm

    with app.app_context():
        from nucleo.database import set_current_session

        set_current_session("admin", "admin", None)
        vid = vm.add_vale(fid, "2026-11-13", 75.0, "vale delete lastrowid")

    real_get_conn = vm.get_conn

    class _ProxyConn:
        def __init__(self, real_conn):
            self._real = real_conn

        def __getattr__(self, name):
            return getattr(self._real, name)

        def execute(self, sql, params=()):
            upper = sql.strip().upper()
            if upper.startswith("INSERT INTO CONTROLE_FLUXO_VALES_CANCELADOS"):
                class _FakeCur:
                    lastrowid = None

                return _FakeCur()
            return self._real.execute(sql, params)

    def _conn():
        ctx = real_get_conn()
        real_conn = ctx.__enter__()
        proxy = _ProxyConn(real_conn)

        class _Wrapper:
            def __enter__(self_):
                return proxy

            def __exit__(self_, exc_type, exc, tb):
                return ctx.__exit__(exc_type, exc, tb)

        return _Wrapper()

    monkeypatch.setattr(vm, "get_conn", _conn)
    with app.app_context():
        try:
            vm.delete_vale(vid, actor="tester", reason="unidade")
            raise AssertionError()
        except RuntimeError as exc:
            assert "cancelamento" in str(exc)


def test_get_vale_by_id_force_all_sem_escopo(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from modelos import vales_model as vm

    with app.app_context():
        from nucleo.database import set_current_session

        set_current_session("admin", "admin", None)
        vid = vm.add_vale(fid, "2026-11-13", 100.0, "vale force all")
    from nucleo.database import set_current_session

    set_current_session("noscope.user", "padrao", None)
    assert vm.get_vale_by_id(vid, force_all=True) is None


def test_delete_vale_com_ciencia_bloqueado(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from modelos import vales_model as vm

    with app.app_context():
        from nucleo.database import set_current_session

        set_current_session("admin", "admin", None)
        vid = vm.add_vale(fid, "2026-11-13", 100.0, "vale ciencia")
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS ciencia_vales_itens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                vale_id INTEGER NOT NULL,
                funcionario_id INTEGER NOT NULL,
                vale_fingerprint TEXT NOT NULL,
                valor_vale REAL NOT NULL DEFAULT 0,
                assinado_em TEXT NOT NULL,
                assinado_por TEXT NOT NULL DEFAULT '',
                termo_versao TEXT NOT NULL DEFAULT '',
                observacao TEXT NOT NULL DEFAULT ''
            )
            """)
        conn.execute(
            "INSERT INTO ciencia_vales_itens(vale_id, funcionario_id, vale_fingerprint, valor_vale, assinado_em) "
            "VALUES (?, ?, ?, ?, ?)",
            (vid, fid, "fingerprint-sintetico", 100.0, "2026-11-13T10:00:00"),
        )
        conn.commit()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    try:
        vm.delete_vale(vid, actor="admin", reason="unidade")
        raise AssertionError()
    except vm.ValeComCienciaError:
        pass


def test_delete_vale_com_ciencia_forcado_preserva_auditoria(tmp_path):
    """Exclusao forcada do gestor remove o vale aceito mas preserva a prova."""
    app = _db(tmp_path)
    fid = _funcionario(app)

    from modelos import vales_model as vm
    from nucleo.database import get_conn, set_current_session

    with app.app_context():
        set_current_session("admin", "admin", None)
        vid = vm.add_vale(fid, "2026-11-13", 100.0, "vale ciencia forcado")

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO ciencia_vales_itens("
            "vale_id, funcionario_id, vale_fingerprint, valor_vale, "
            "assinado_em, assinado_por, termo_versao, observacao"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                vid,
                fid,
                "fingerprint-forcado",
                100.0,
                "2026-11-13T10:00:00",
                "funcionario",
                "v1",
                "aceite sintetico",
            ),
        )
        conn.commit()

    set_current_session("admin", "admin", None)
    assert vm.delete_vale(vid, actor="admin", reason="teste", force=True) is True

    with get_conn() as conn:
        assert (
            conn.execute("SELECT 1 FROM vales WHERE id=?", (vid,)).fetchone()
            is None
        )
        assert (
            conn.execute(
                "SELECT 1 FROM ciencia_vales_itens WHERE vale_id=?", (vid,)
            ).fetchone()
            is None
        )
        ledger = conn.execute(
            "SELECT vale_snapshot_json FROM controle_fluxo_vales_cancelados "
            "WHERE vale_id_original=? ORDER BY id DESC LIMIT 1",
            (vid,),
        ).fetchone()
        assert ledger is not None
        audit = conn.execute(
            "SELECT detalhes FROM auditoria_log WHERE acao='DELETE' AND tabela='vales' "
            "AND registro_id=? ORDER BY id DESC LIMIT 1",
            (vid,),
        ).fetchone()
    assert audit is not None
    from nucleo.field_crypto import decrypt_json

    detalhes = decrypt_json(audit["detalhes"])
    aceite = detalhes["aceite_preservado"]
    assert aceite["total"] == 1
    assert aceite["exclusao_forcada"] is True
    assert aceite["ultimo"]["vale_fingerprint"] == "fingerprint-forcado"
    assert aceite["ultimo"]["assinado_em"] == "2026-11-13T10:00:00"

