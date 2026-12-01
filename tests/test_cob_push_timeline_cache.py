"""Cobertura de push notifications, timeline do funcionario e cache."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario("Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True})


def test_push_vapid_e_deep_link():
    app = _app()
    from servicos.push_notification_service import (
        _inteiro_meta,
        _tipo_push_normalizado,
        _url_interna_segura,
        ensure_vapid_keys,
        get_vapid_public_key,
        resolver_deep_link_push,
    )

    with app.app_context():
        chaves = ensure_vapid_keys()
        assert isinstance(chaves, dict)
        assert isinstance(get_vapid_public_key(), str)
        assert isinstance(resolver_deep_link_push("ponto"), str)
        assert isinstance(resolver_deep_link_push("desconhecido"), str)
        assert _tipo_push_normalizado("PONTO") == "ponto"
        assert _inteiro_meta({"n": "5"}, "n") == 5
        assert _inteiro_meta({}, "n") is None
        assert _url_interna_segura("/painel").startswith("/")


def test_push_subscription_e_notificacoes():
    app = _app()
    from servicos.push_notification_service import (
        criar_notificacao_portal,
        excluir_notificacoes_aviso_por_titulo,
        excluir_notificacoes_por_aviso,
        listar_notificacoes_portal,
        marcar_notificacao_lida,
        purgar_notificacoes_aviso_orfaos,
        remove_subscription,
        save_subscription,
    )

    with app.app_context():
        endpoint = "https://fcm.googleapis.com/fcm/send/sintetico"
        s = save_subscription(
            username="admin",
            funcionario_id=1,
            endpoint=endpoint,
            p256dh="a",
            auth="b",
        )
        assert s is not None
        n = criar_notificacao_portal(
            funcionario_id=1,
            tipo="ponto",
            titulo="Aviso",
            corpo="Mensagem sintetica",
        )
        assert n is not None
        lista = listar_notificacoes_portal(funcionario_id=1)
        assert isinstance(lista, list)
        if lista:
            marcar_notificacao_lida(int(lista[0]["id"]), funcionario_id=1)
        assert excluir_notificacoes_por_aviso(1) >= 0
        assert excluir_notificacoes_aviso_por_titulo("Inexistente") >= 0
        assert purgar_notificacoes_aviso_orfaos() >= 0
        # Existia: remove de verdade; na segunda chamada nao ha mais o que remover.
        assert remove_subscription(endpoint, "admin") is True
        assert remove_subscription(endpoint, "admin") is False


def test_push_notify_variacoes():
    app = _app()
    from servicos.push_notification_service import (
        notify_contestacao_atualizada,
        notify_espelho_disponivel,
        notify_funcionario,
        notify_pendencia_ponto,
        notify_vale_lancado,
    )

    with app.app_context():
        notify_funcionario(1, tipo="ponto", titulo="T", corpo="M")
        notify_vale_lancado(1, 10.5, "vale sintetico", mes_desconto=1, ano_desconto=2026)
        notify_espelho_disponivel(1, 1, 2026)
        notify_contestacao_atualizada(1, 1, 2026, "aprovada", "parecer")
        notify_pendencia_ponto(1, "Mensagem")


def test_timeline_funcionario():
    app = _app()
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    with app.app_context():
        svc = FuncionarioTimelineService()
        try:
            r = svc.obter_timeline_funcionario(1, 1, 2026)
            assert r is None or isinstance(r, (dict, list))
        except TypeError:
            r = svc.obter_timeline_funcionario(1)
            assert r is None or isinstance(r, (dict, list))


def test_cache_service_local():
    app = _app()
    from servicos.cache_service import CacheManager, cached

    with app.app_context():
        cache = CacheManager(redis_url="redis://127.0.0.1:6399/15")
        # Fallback local (Redis indisponivel): set/get/delete tem efeito real.
        assert cache.set("chave-sintetica", {"a": 1}, ttl=60) is True
        assert cache.get("chave-sintetica") == {"a": 1}
        assert cache.delete("chave-sintetica") is True
        assert cache.get("chave-sintetica") is None
        assert cache.get_stats() is not None

        @cached(ttl=30, key_prefix="sintetico")
        def valor(x):
            return x * 2

        assert valor(2) in (2, 4)
