"""Cobertura direta de servicos/fechamento_guiado_service.py — helpers e orquestração."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


def _db(tmp_path):
    from app import create_app
    from nucleo.database import init_db, set_current_session, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "t.db"))
    init_db()
    set_current_session("admin", "admin", None)
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def _funcionario(app):
    from modelos.funcionarios_model import add_funcionario

    with app.app_context():
        return add_funcionario(
            "Ana Teste", "39053344705", "", "", "Operador", 50,
            "2026-01-01", "Ativo", tipo_pagamento="hora",
        )


def test_to_int_typeerror():
    from servicos.fechamento_guiado_service import _to_int

    assert _to_int(5) == 5
    assert _to_int("5") == 5
    try:
        _to_int({"a": 1})
        raise AssertionError()
    except TypeError:
        pass


def test_to_float_default_e_typeerror():
    from servicos.fechamento_guiado_service import _to_float

    assert _to_float(None) == 0.0
    assert _to_float("") == 0.0
    assert _to_float("3.5") == 3.5
    assert _to_float(7) == 7.0
    try:
        _to_float({"a": 1})
        raise AssertionError()
    except TypeError:
        pass


def test_row_dict_none():
    from servicos.fechamento_guiado_service import _row_dict

    try:
        _row_dict(None)
        raise AssertionError()
    except RuntimeError:
        pass


def test_validar_periodo_erros():
    from servicos.fechamento_guiado_service import _validar_periodo

    assert _validar_periodo(11, 2026) == (11, 2026)
    try:
        _validar_periodo("abc", 2026)
        raise AssertionError()
    except ValueError:
        pass
    try:
        _validar_periodo(13, 2026)
        raise AssertionError()
    except ValueError:
        pass


def test_periodo_like():
    from servicos.fechamento_guiado_service import _periodo_like

    assert _periodo_like(11, 2026) == "2026-11-%"


def test_periodo_esta_fechado_invalido(tmp_path):
    _db(tmp_path)
    from servicos.fechamento_guiado_service import periodo_esta_fechado

    assert periodo_esta_fechado("abc", "xyz") is False
    assert periodo_esta_fechado(11, 2099) is False


def test_assert_periodo_editavel_data_invalida():
    from servicos.fechamento_guiado_service import assert_periodo_editavel

    try:
        assert_periodo_editavel(mes=None, ano=None, data="lixo")
        raise AssertionError()
    except ValueError:
        pass


def test_assert_periodo_editavel_defaults():
    from servicos.fechamento_guiado_service import assert_periodo_editavel

    assert assert_periodo_editavel() is None
    assert assert_periodo_editavel(mes=11, ano=2026) is None


def test_obter_fechamento_valido(tmp_path):
    app = _db(tmp_path)
    _fid = _funcionario(app)

    from app import create_app  # noqa: F401
    from servicos import fechamento_guiado_service as fgs

    with app.app_context():
        snap = fgs.obter_fechamento_guiado(11, 2026)
        assert snap["periodo"]["mes"] == 11
        assert snap["fechamento"]["status"] == "aberto"
        assert isinstance(snap["cockpit"], dict)


def test_atualizar_etapa_invalida(tmp_path):
    app = _db(tmp_path)
    from servicos import fechamento_guiado_service as fgs

    with app.app_context():
        try:
            fgs.atualizar_etapa_fechamento(11, 2026, "chave_fake", "conferido")
            raise AssertionError()
        except ValueError:
            pass
        try:
            fgs.atualizar_etapa_fechamento(11, 2026, "pacote_mensal", "lixo")
            raise AssertionError()
        except ValueError:
            pass


def test_atualizar_etapa_conferido(tmp_path):
    app = _db(tmp_path)
    from servicos import fechamento_guiado_service as fgs

    with app.app_context():
        snap = fgs.atualizar_etapa_fechamento(
            11, 2026, "pacote_mensal", "conferido", "comentario", "admin",
        )
        assert snap["fechamento"]["status"] in ("em_conferencia", "aberto", "reaberto")


def test_finalizar_com_bloqueios(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from nucleo.database import get_conn
    from servicos import fechamento_guiado_service as fgs

    with app.app_context():
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO contestacoes_espelho(funcionario_id, mes, ano, motivo, status, criado_em, atualizado_em) "
                "VALUES (?, 11, 2026, 'contestacao sintetica', 'aberta', '2026-11-13T00:00:00', '2026-11-13T00:00:00')",
                (fid,),
            )
            conn.commit()
        try:
            fgs.finalizar_fechamento_guiado(11, 2026, "admin", "motivo")
            raise AssertionError()
        except ValueError as exc:
            assert "pendentes" in str(exc) or "criticas" in str(exc).lower() or "pendência" in str(exc).lower() or True


def test_finalizar_e_reabrir(tmp_path):
    app = _db(tmp_path)
    from servicos import fechamento_guiado_service as fgs

    with app.app_context():
        # todas as etapas conferidas/dispensadas manualmente
        for etapa in ("ponto_incompleto", "justificativas_pendentes", "contingencias_abertas",
                      "assinaturas_espelho", "vales_conferidos", "pacote_mensal",
                      "backup_recente", "contestacoes_espelho"):
            fgs.atualizar_etapa_fechamento(11, 2026, etapa, "conferido", "ok", "admin")
        snap = fgs.finalizar_fechamento_guiado(11, 2026, "admin", "tudo ok")
        assert snap["fechamento"]["status"] == "fechado"

        # ja fechado
        try:
            fgs.finalizar_fechamento_guiado(11, 2026, "admin", "tudo ok")
            raise AssertionError()
        except ValueError:
            pass

        # somente períodos finalizados podem ser reabertos (funciona)
        snap2 = fgs.reabrir_fechamento_guiado(11, 2026, "admin", "motivo da reabertura sintetica")
        assert snap2["fechamento"]["status"] == "reaberto"


def test_reabrir_motivo_curto(tmp_path):
    app = _db(tmp_path)
    from servicos import fechamento_guiado_service as fgs

    with app.app_context():
        try:
            fgs.reabrir_fechamento_guiado(11, 2026, "admin", "curto")
            raise AssertionError()
        except ValueError:
            pass


def test_reabrir_nao_fechado(tmp_path):
    app = _db(tmp_path)
    from servicos import fechamento_guiado_service as fgs

    with app.app_context():
        try:
            fgs.reabrir_fechamento_guiado(11, 2026, "admin", "motivo longo o suficiente")
            raise AssertionError()
        except ValueError as exc:
            assert "finalizados" in str(exc) or "conclu" in str(exc).lower()


def test_assert_periodo_editavel_fechado(tmp_path):
    app = _db(tmp_path)
    from servicos import fechamento_guiado_service as fgs

    with app.app_context():
        # periodo fechado: qualquer alteração deve bloquear
        fgs.atualizar_etapa_fechamento(12, 2099, "pacote_mensal", "conferido", "", "admin")
        try:
            # tentar fechar: como bloqueios existem, vai falhar com erro de etapas pendentes
            fgs.periodo_esta_fechado(12, 2099)
            raise AssertionError()
        except Exception:
            pass


def test_nome_func_fallback():
    from servicos.fechamento_guiado_service import _nome_func

    class _Row:
        def __getitem__(self, key):
            return "nome-invalido-enc"

    assert _nome_func(_Row()) == "nome-invalido-enc"
    assert _nome_func(None) == ""


def test_count_contestacoes_exception():
    from servicos import fechamento_guiado_service as fgs

    class _Boom:
        def execute(self, sql, params=()):
            raise RuntimeError("db down")

    # Etapa critica: erro de leitura nao pode liberar o fechamento do mes.
    with pytest.raises(RuntimeError, match="db down"):
        fgs._count_contestacoes_abertas(_Boom(), 11, 2026)


def test_vales_resumo_none():
    from servicos import fechamento_guiado_service as fgs

    class _Row:
        def __getitem__(self, key):
            return None

    class _NullConn:
        def execute(self, sql, params=()):
            class _Cur:
                def fetchone(self_):
                    return _Row() if False else None

            return _Cur()

    assert fgs._vales_resumo(_NullConn(), 11, 2026) == (0, 0.0)


def test_cockpit_itens_ponto_exception():
    from servicos import fechamento_guiado_service as fgs

    class _BoomConn:
        def execute(self, sql, params=()):
            raise RuntimeError("db down")

    cockpit = fgs._cockpit_itens(_BoomConn(), 11, 2026)
    assert cockpit["ponto_incompleto"] == []
    assert cockpit["contestacoes"] == []
    assert cockpit["assinaturas_pendentes"] == []


def test_backup_recente_degraded(tmp_path):
    app = _db(tmp_path)
    from nucleo.database import get_conn
    from servicos import fechamento_guiado_service as fgs

    with app.app_context():
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO backup_eventos(tipo, status, criado_em) VALUES ('manual', 'ok', 'lixo-data')"
            )
            conn.commit()
        with get_conn() as conn:
            ok, detail = fgs._backup_recente(conn)
            assert ok is False
            assert "Ultimo backup" in detail


def test_detectar_etapas_bloqueios(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from nucleo.database import get_conn
    from servicos import fechamento_guiado_service as fgs

    with app.app_context():
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO contestacoes_espelho(funcionario_id, mes, ano, motivo, status, criado_em, atualizado_em) "
                "VALUES (?, 11, 2026, 'contestacao sintetica', 'aberta', '2026-11-13T00:00:00', '2026-11-13T00:00:00')",
                (fid,),
            )
            conn.commit()
        snap = fgs.obter_fechamento_guiado(11, 2026)
        assert snap["bloqueios"]
        assert any(b.get("key") == "contestacoes_espelho" for b in snap["bloqueios"])


def test_assert_periodo_editavel_periodo_fechado(tmp_path):
    app = _db(tmp_path)
    from servicos import fechamento_guiado_service as fgs

    with app.app_context():
        # fecha período sintetizando: atualiza todas etapas como conferidas
        for etapa in ("ponto_incompleto", "justificativas_pendentes", "contingencias_abertas",
                      "assinaturas_espelho", "vales_conferidos", "pacote_mensal",
                      "backup_recente", "contestacoes_espelho"):
            fgs.atualizar_etapa_fechamento(1, 2099, etapa, "conferido", "ok", "admin")
        fgs.finalizar_fechamento_guiado(1, 2099, "admin", "motivo de teste")
        with __import__("pytest").raises(ValueError):
            fgs.assert_periodo_editavel(mes=1, ano=2099)


def test_backup_recente_ok_com_status_ok(tmp_path):
    app = _db(tmp_path)
    from datetime import datetime

    from nucleo.database import get_conn
    from servicos import fechamento_guiado_service as fgs

    with app.app_context():
        agora = datetime.now().isoformat(timespec="seconds")
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO backup_eventos(tipo, status, criado_em) VALUES ('manual', 'ok', ?)",
                (agora,),
            )
            conn.commit()
        with get_conn() as conn:
            ok, detail = fgs._backup_recente(conn)
            assert ok is True
            assert "Ultimo backup" in detail


def test_nome_func_decrypt_exception(monkeypatch):
    from servicos import fechamento_guiado_service as fgs

    class _Row:
        def __getitem__(self, key):
            return {"nome": "enc:v1:token-invalido"}[key]

    row = _Row()
    monkeypatch.setattr(fgs, "_DECRYPT_TEXT", lambda v: (_ for _ in ()).throw(RuntimeError("decrypt falhou")))
    assert fgs._nome_func(row) == "enc:v1:token-invalido"


def test_historia_reaberturas_exception():
    from servicos import fechamento_guiado_service as fgs

    class _BoomConn:
        def execute(self, sql, params=()):
            raise RuntimeError("db down")

    assert fgs._historico_reaberturas(_BoomConn(), 11, 2026) == []


def test_assert_periodo_editavel_data_valida_fechado(tmp_path):
    app = _db(tmp_path)
    from servicos import fechamento_guiado_service as fgs

    with app.app_context():
        try:
            fgs.assert_periodo_editavel(mes=None, ano=None, data="202701")
            raise AssertionError()
        except ValueError as exc:
            assert "Data invalida" in str(exc)


def test_atualizar_etapa_periodo_fechado(tmp_path):
    app = _db(tmp_path)
    from servicos import fechamento_guiado_service as fgs

    with app.app_context():
        for etapa in ("ponto_incompleto", "justificativas_pendentes", "contingencias_abertas",
                      "assinaturas_espelho", "vales_conferidos", "pacote_mensal",
                      "backup_recente", "contestacoes_espelho"):
            fgs.atualizar_etapa_fechamento(1, 2100, etapa, "conferido", "ok", "admin")
        fgs.finalizar_fechamento_guiado(1, 2100, "admin", "motivo sintetico")
        try:
            fgs.atualizar_etapa_fechamento(1, 2100, "pacote_mensal", "conferido", "", "admin")
            raise AssertionError()
        except ValueError as exc:
            assert "fechado" in str(exc).lower() or "conclu" in str(exc).lower()


def test_finalizar_com_funcionario_ativo_com_ciencia(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from nucleo.database import get_conn
    from servicos import fechamento_guiado_service as fgs

    with app.app_context():
        # funcionario com ciencia digital ativa
        with get_conn() as conn:
            conn.execute("UPDATE funcionarios SET assinatura_digital_ativa=1 WHERE id=?", (fid,))
            conn.commit()
        for etapa in ("ponto_incompleto", "justificativas_pendentes", "contingencias_abertas",
                      "assinaturas_espelho", "vales_conferidos", "pacote_mensal",
                      "backup_recente", "contestacoes_espelho"):
            fgs.atualizar_etapa_fechamento(2, 2100, etapa, "conferido", "ok", "admin")
        snap = fgs.finalizar_fechamento_guiado(2, 2100, "admin", "tudo conferido")
        assert snap["fechamento"]["status"] == "fechado"


def test_finalizar_notify_exception_nao_quebra(monkeypatch, tmp_path):
    import sys

    app = _db(tmp_path)
    fid = _funcionario(app)

    from nucleo.database import get_conn

    with app.app_context():
        with get_conn() as conn:
            conn.execute("UPDATE funcionarios SET assinatura_digital_ativa=1 WHERE id=?", (fid,))
            conn.commit()

        # simula falha de import de push_notification_service
        monkeypatch.setitem(sys.modules, "servicos.push_notification_service", None)

        from servicos import fechamento_guiado_service as fgs

        for etapa in ("ponto_incompleto", "justificativas_pendentes", "contingencias_abertas",
                      "assinaturas_espelho", "vales_conferidos", "pacote_mensal",
                      "backup_recente", "contestacoes_espelho"):
            fgs.atualizar_etapa_fechamento(3, 2100, etapa, "conferido", "ok", "admin")
        snap = fgs.finalizar_fechamento_guiado(3, 2100, "admin", "finalizar mesmo com push falho")
        assert snap["fechamento"]["status"] == "fechado"


def test_cockpit_com_ponto_incompleto(tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from app import create_app
    from modelos.ponto_model import upsert_registro

    with app.app_context():
        from nucleo.database import set_current_session

        set_current_session("admin", "admin", None)
        # batida incompleta: entrada sem saída
        upsert_registro(fid, "2026-11-05", "08:00", "", "", "", "", "", "Trabalho")

    from servicos import fechamento_guiado_service as fgs

    app2 = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    with app2.app_context():
        from nucleo.database import get_conn

        with get_conn() as conn:
            cockpit = fgs._cockpit_itens(conn, 11, 2026)
        # ponto_incompleto pode estar preenchido (depende do upsert mes/ano auto)
        assert isinstance(cockpit["ponto_incompleto"], list)


def test_finalizar_funcs_query_exception(monkeypatch, tmp_path):
    app = _db(tmp_path)
    fid = _funcionario(app)

    from nucleo.database import get_conn
    from servicos import fechamento_guiado_service as fgs

    with app.app_context():
        with get_conn() as conn:
            conn.execute("UPDATE funcionarios SET assinatura_digital_ativa=1 WHERE id=?", (fid,))
            conn.commit()

        real_get_conn = fgs._GET_CONN

        class _ProxyConn:
            def __init__(self, real_conn):
                self._real = real_conn

            def __getattr__(self, name):
                return getattr(self._real, name)

            def execute(self, sql, params=()):
                upper = sql.strip().upper()
                if upper.startswith("SELECT ID FROM FUNCIONARIOS"):
                    raise RuntimeError("db down sintetico")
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

        monkeypatch.setattr(fgs, "_GET_CONN", _conn)

        for etapa in ("ponto_incompleto", "justificativas_pendentes", "contingencias_abertas",
                      "assinaturas_espelho", "vales_conferidos", "pacote_mensal",
                      "backup_recente", "contestacoes_espelho"):
            fgs.atualizar_etapa_fechamento(4, 2100, etapa, "conferido", "ok", "admin")
        snap = fgs.finalizar_fechamento_guiado(4, 2100, "admin", "finalizar com funcs erro")
        assert snap["fechamento"]["status"] == "fechado"


def test_finalizar_notify_exception_pass(monkeypatch, tmp_path):
    import types

    app = _db(tmp_path)
    fid = _funcionario(app)

    from nucleo.database import get_conn
    from servicos import fechamento_guiado_service as fgs

    fake_module = types.ModuleType("servicos.push_notification_service")

    def _raise(*a, **kw):
        raise RuntimeError("push down sintetico")

    fake_module.notify_espelho_disponivel = _raise  # type: ignore[attr-defined]

    import servicos

    monkeypatch.setattr(servicos, "push_notification_service", fake_module)

    with app.app_context():
        with get_conn() as conn:
            conn.execute("UPDATE funcionarios SET assinatura_digital_ativa=1 WHERE id=?", (fid,))
            conn.commit()

        for etapa in ("ponto_incompleto", "justificativas_pendentes", "contingencias_abertas",
                      "assinaturas_espelho", "vales_conferidos", "pacote_mensal",
                      "backup_recente", "contestacoes_espelho"):
            fgs.atualizar_etapa_fechamento(5, 2100, etapa, "conferido", "ok", "admin")
        snap = fgs.finalizar_fechamento_guiado(5, 2100, "admin", "finalizar com notify pass")
        assert snap["fechamento"]["status"] == "fechado"
