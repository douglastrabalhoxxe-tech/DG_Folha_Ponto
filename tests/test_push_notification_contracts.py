"""Contratos de caixa/push com SQLite real e DNS/transporte explicitamente locais.

O transporte substitui somente o provedor externo, não autorização, persistência,
resolução de links ou decisões do serviço. Não envia notificações à rede.
"""

import json
import socket
import sys
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from nucleo.database import get_conn
from servicos import push_notification_service as push
from tests.test_portal_solicitacoes_contratos import portal_db as portal_db
from tests.test_portal_solicitacoes_contratos import portal_seed as portal_seed

ENDPOINT = "https://fcm.googleapis.com/fcm/send/synthetic-contract"


@pytest.fixture
def dns(monkeypatch):
    calls = []

    def resolve(host, port, **kwargs):
        calls.append((host, port, kwargs))
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("8.8.8.8", port))]

    monkeypatch.setattr(push.socket, "getaddrinfo", resolve)
    return calls


def notice(fid, *, kind="info", title="Sintetico", username="", meta=None, raw=None):
    nid = push.criar_notificacao_portal(funcionario_id=fid, username=username,
                                      tipo=kind, titulo=title, corpo="Corpo sintetico", meta=meta)
    if raw is not None:
        with get_conn() as conn:
            conn.execute("UPDATE notificacoes_portal SET meta_json=? WHERE id=?", (raw, nid))
            conn.commit()
    return nid


def notices():
    with get_conn() as conn:
        return {int(r["id"]): dict(r) for r in conn.execute("SELECT * FROM notificacoes_portal")}


def subscription(fid, endpoint=ENDPOINT, username="portal.a"):
    return push.save_subscription(username=username, funcionario_id=fid, endpoint=endpoint,
                                  p256dh="synthetic-client-key", auth="synthetic-client-auth")


def subscriptions():
    with get_conn() as conn:
        return {r["endpoint"]: dict(r) for r in conn.execute("SELECT * FROM push_subscriptions")}


@pytest.mark.parametrize("value", ["", "https://other.invalid/a", "//other.invalid/a", "////other.invalid/a",
                                  "relativo", "/\\other", "/%5Cother", "/x\x00y", "/x\x7fy", "http://["])
def test_url_externa_ou_ambigua_nao_vira_deep_link(value):
    assert push._url_interna_segura(value) == ""
    assert push.resolver_deep_link_push("tipo-nao-conhecido", url_fallback=value) == "/app/funcionario/"


@pytest.mark.parametrize("kind,metadata,expected", [
    ("tipo novo", None, "/interno?q=1#secao"),
    ("Vale-Lancado", {"mes_desconto": "2", "ano_desconto": "2026"}, "/app/funcionario/mes?mes=2&ano=2026#vales-descontos"),
    ("espelho", {"mes": 12, "ano": 2100}, "/app/funcionario/espelho?mes=12&ano=2100&aceitar=1"),
    ("ciencia", {"mes": 0, "ano": 2026}, "/app/funcionario/espelho?aceitar=1"),
    ("contestacao", {"ano": 1999, "contestacao_id": -1}, "/app/funcionario/contestacoes"),
    ("contestacao atualizada", {"ano": 2026, "contestacao_id": 7}, "/app/funcionario/contestacoes?ano=2026&id=7"),
    ("aviso", [], "/app/funcionario/mes#avisos-rh"),
])
def test_links_tem_destino_e_parametros_exatos(kind, metadata, expected):
    assert push.resolver_deep_link_push(kind, meta=metadata, url_fallback="/interno?q=1#secao") == expected


@pytest.mark.parametrize("raw,expected", [(None, None), ("", None), ("{}", None), ("null", None),
                                         ("{invalido", None), ("[]", None), ({"aviso_id": 0}, None),
                                         ({"aviso_id": []}, None), ({"aviso_id": "ruim"}, None),
                                         ({"aviso_id": "12"}, 12), ('{"aviso_id": 3}', 3)])
def test_meta_aviso_id_interpreta_conteudo_sem_inventar_identidade(raw, expected):
    assert push._meta_aviso_id(raw) == expected


def test_vapid_ambiente_completo_nao_cria_arquivo(monkeypatch, tmp_path):
    monkeypatch.setenv("FOLHA_PONTO_VAPID_PUBLIC", " public-synthetic ")
    monkeypatch.setenv("FOLHA_PONTO_VAPID_PRIVATE", " private-synthetic ")
    expected = {"public_key": "public-synthetic", "private_key": "private-synthetic",
                "contact": "mailto:synthetic@example.invalid"}
    assert push.ensure_vapid_keys() == expected
    assert push.get_vapid_public_key() == "public-synthetic"
    assert tmp_path / "vapid-keys.json" == push._VAPID_PATH
    assert not push._VAPID_PATH.exists()


@pytest.mark.parametrize("content", ["{invalid", "[]", '{"public_key":"incomplete"}'])
def test_vapid_arquivo_invalido_e_substituido_so_no_temporario(content, tmp_path):
    from cryptography.hazmat.primitives import serialization

    assert tmp_path / "vapid-keys.json" == push._VAPID_PATH
    push._VAPID_PATH.write_text(content, encoding="utf-8")
    keys = push.ensure_vapid_keys()
    import base64

    private = base64.urlsafe_b64decode(keys["private_key"] + "==")
    public = base64.urlsafe_b64decode(keys["public_key"] + "==")
    expected = ec.derive_private_key(int.from_bytes(private, "big"), ec.SECP256R1()).public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    assert public == expected
    assert json.loads(push._VAPID_PATH.read_text()) == keys
    assert push.ensure_vapid_keys() == keys


def test_vapid_legado_preserva_chaves_e_supre_contato(tmp_path):
    data = {"public_key": "synthetic-public", "private_key": "synthetic-private"}
    push._VAPID_PATH.write_text(json.dumps(data))
    assert push.ensure_vapid_keys() == {**data, "contact": "mailto:synthetic@example.invalid"}
    assert json.loads((tmp_path / "vapid-keys.json").read_text()) == data


def test_vapid_falha_do_provedor_nao_cria_chaveiro(monkeypatch):
    def unavailable(*_args):
        raise RuntimeError("synthetic ECC provider unavailable")

    monkeypatch.setattr(ec, "generate_private_key", unavailable)
    assert push.ensure_vapid_keys() == {"public_key": "", "private_key": "", "contact": "mailto:synthetic@example.invalid"}
    assert not push._VAPID_PATH.exists()


def test_vapid_chmod_indisponivel_preserva_chaveiro_gerado(monkeypatch):
    def unavailable(*_args):
        raise OSError("synthetic chmod unavailable")

    monkeypatch.setattr(push.os, "chmod", unavailable)
    keys = push.ensure_vapid_keys()
    assert len(keys["public_key"]) == 87 and len(keys["private_key"]) == 43
    assert json.loads(push._VAPID_PATH.read_text()) == keys


@pytest.mark.parametrize("endpoint", ["http://fcm.googleapis.com/a", "https://fcm.googleapis.com:bad/a",
                                     "https://[", "https://user:password@fcm.googleapis.com/a",
                                     "https://fcm.googleapis.com/a#x", "https://fcm.googleapis.com:444/a",
                                     "https://fcm.googleapis.com.evil.invalid/a", "https://\ud800.invalid/a"])
def test_endpoint_recusado_antes_de_dns_ou_persistencia(endpoint, dns):
    with pytest.raises(ValueError):
        push._validate_push_endpoint(endpoint)
    assert dns == []


@pytest.mark.parametrize("answers,message", [([], "validar o provedor"),
                                           (["not-an-ip"], "Endereco de push invalido"),
                                           (["127.0.0.1"], "nao publico"),
                                           (["8.8.8.8", "::1"], "nao publico")])
def test_endpoint_rejeita_todos_resultados_dns_inseguros(monkeypatch, answers, message):
    monkeypatch.setattr(push.socket, "getaddrinfo", lambda *_a, **_k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443)) for address in answers])
    with pytest.raises(ValueError, match=message):
        push._validate_push_endpoint(ENDPOINT)


def test_dns_indisponivel_nao_e_aceito(monkeypatch):
    def unavailable(*_a, **_k):
        raise OSError("synthetic DNS unavailable")

    monkeypatch.setattr(push.socket, "getaddrinfo", unavailable)
    with pytest.raises(ValueError, match="validar o provedor"):
        push._validate_push_endpoint(ENDPOINT)


def test_subscriptions_upsert_e_recusas_nao_perdem_estado(portal_db, dns, monkeypatch):
    _app, fid, other = portal_db
    monkeypatch.setattr(push, "_now", lambda: "2026-01-02T03:04:05")
    sid = subscription(fid)
    initial = subscriptions()
    for p256dh, auth in [("", "auth"), ("key", "")]:
        with pytest.raises(ValueError, match="incompletas"):
            push.save_subscription(username="portal.a", funcionario_id=fid,
                                   endpoint=ENDPOINT, p256dh=p256dh, auth=auth)
        assert subscriptions() == initial
    monkeypatch.setattr(push, "_now", lambda: "2026-02-03T04:05:06")
    assert push.save_subscription(username=" portal.b ", funcionario_id=str(other), endpoint=ENDPOINT,
                                  p256dh=" new-key ", auth=" new-auth ", user_agent="u" * 190) == sid
    updated = subscriptions()[ENDPOINT]
    assert updated["funcionario_id"] == other and updated["username"] == "portal.b"
    assert updated["p256dh"] == "new-key" and updated["auth"] == "new-auth"
    assert updated["created_at"] == "2026-01-02T03:04:05"
    assert updated["last_seen_at"] == "2026-02-03T04:05:06" and updated["user_agent"] == "u" * 180
    before_delete = subscriptions()
    assert push.remove_subscription(ENDPOINT, "portal.a") is False
    assert subscriptions() == before_delete
    assert push.remove_subscription(ENDPOINT, "portal.b") is True
    assert subscriptions() == {}
    assert push.remove_subscription(ENDPOINT) is False
    assert len(dns) == 4


@pytest.mark.parametrize("scoped", [True, False])
def test_purga_orfaos_preserva_avisos_ativos_outros_tipos_e_escopo(portal_db, scoped):
    _app, fid, other = portal_db
    with get_conn() as conn:
        for aid, title, active in [(11, "Ativo", 1), (12, "Inativo", 0), (13, "", 1)]:
            conn.execute("INSERT INTO avisos_portal(id,titulo,corpo,ativo,criado_em,atualizado_em) VALUES(?,?, '',?,?,?)",
                         (aid, title, active, "2026-01-01", "2026-01-01"))
        conn.commit()
    keep = {notice(fid, kind="aviso_rh", meta={"aviso_id": 11}),
            notice(fid, kind="aviso_rh", title=" Ativo "), notice(fid, kind="outro", meta={"aviso_id": 12})}
    remove = {notice(fid, kind="aviso_rh", meta={"aviso_id": 12}),
              notice(fid, kind="aviso_rh", meta={"aviso_id": 999}),
              notice(fid, kind="aviso_rh", title="Nao existe"),
              notice(fid, kind="aviso_rh", title="")}
    other_notice = notice(other, kind="aviso_rh", meta={"aviso_id": 12})
    original = notices()
    expected_removed = remove if scoped else remove | {other_notice}
    assert push.purgar_notificacoes_aviso_orfaos(funcionario_id=fid if scoped else None) == len(expected_removed)
    assert notices() == {nid: row for nid, row in original.items() if nid not in expected_removed}
    assert keep <= notices().keys()
    assert push.purgar_notificacoes_aviso_orfaos(funcionario_id=fid if scoped else None) == 0


def test_notificacoes_filtros_leitura_e_recusa_preservam_outros_usuarios(portal_db):
    _app, fid, other = portal_db
    own = notice(fid, username="portal.a")
    broadcast = notice(fid)
    alien_user = notice(fid, username="portal.b")
    alien_employee = notice(other, username="portal.a")
    initial = notices()
    assert [r["id"] for r in push.listar_notificacoes_portal(funcionario_id=fid, username="portal.a", limit=1)] == [broadcast]
    assert push.marcar_notificacao_lida(alien_user, funcionario_id=fid, username="portal.a") is False
    assert push.marcar_notificacao_lida(alien_employee, funcionario_id=fid, username="portal.a") is False
    assert notices() == initial
    assert push.marcar_notificacao_lida(own, funcionario_id=fid, username="portal.a") is True
    assert push.marcar_notificacao_lida(broadcast, funcionario_id=fid, username="portal.a") is True
    assert push.listar_notificacoes_portal(funcionario_id=fid, username="portal.a", apenas_nao_lidas=True) == []
    assert notices()[alien_user] == initial[alien_user] and notices()[alien_employee] == initial[alien_employee]
    assert {r["id"] for r in push.listar_notificacoes_portal()} == initial.keys()


def test_falha_de_purga_nao_impede_leitura_da_caixa(portal_db, monkeypatch):
    _app, fid, _other = portal_db
    nid = notice(fid)

    def unavailable(**_kwargs):
        raise RuntimeError("synthetic optional cleanup unavailable")

    monkeypatch.setattr(push, "purgar_notificacoes_aviso_orfaos", unavailable)
    before = notices()
    assert [r["id"] for r in push.listar_notificacoes_portal(funcionario_id=fid)] == [nid]
    assert notices() == before


def test_exclusao_por_id_nao_confunde_prefixos_numericos(portal_db):
    _app, fid, _other = portal_db
    notice(fid, kind="aviso_rh", meta={"aviso_id": 12})
    notice(fid, kind="aviso_rh", meta={"aviso_id": 100})
    notice(fid, kind="outro", meta={"aviso_id": 1})
    before = notices()
    assert push.excluir_notificacoes_por_aviso(1) == 0
    assert notices() == before


@pytest.mark.parametrize("legacy", [False, True])
def test_exclusao_por_id_preserva_outros_avisos_e_tipos(portal_db, legacy):
    _app, fid, _other = portal_db
    first = notice(fid, kind="aviso_rh", meta={"aviso_id": 31}, raw='legacy: "aviso_id": 31' if legacy else None)
    second = notice(fid, kind="aviso_rh", meta={"aviso_id": "31"}, raw='legacy: "aviso_id":"31"' if legacy else None)
    keep = notice(fid, kind="aviso_rh", meta={"aviso_id": 32})
    other_type = notice(fid, kind="outro", meta={"aviso_id": 31})
    original = notices()
    assert push.excluir_notificacoes_por_aviso(31) == 2
    assert notices() == {nid: original[nid] for nid in (keep, other_type)}
    assert first not in notices() and second not in notices()
    assert push.excluir_notificacoes_por_aviso(31) == 0


def test_exclusao_por_titulo_vazio_e_caminho_legado_global(portal_db):
    _app, fid, other = portal_db
    own = notice(fid, kind="aviso_rh", title="Aviso legado")
    shared = notice(other, kind="aviso_rh", title="Aviso legado")
    keep = notice(fid, kind="outro", title="Aviso legado")
    original = notices()
    assert push.excluir_notificacoes_aviso_por_titulo(" ") == 0
    assert notices() == original
    # Comportamento legado explicitamente global documentado na função; não
    # inventar um contrato de isolamento setorial para esse helper administrativo.
    assert push.excluir_notificacoes_aviso_por_titulo(" Aviso legado ", fid, corpo="Corpo sintetico") == 2
    assert notices() == {keep: original[keep]} and own not in notices() and shared not in notices()


@pytest.fixture
def transport(monkeypatch, dns):
    calls = []
    sessions = []

    class LocalSession:
        def __init__(self):
            self.max_redirects = 99
            self.closed = False
            sessions.append(self)

        def close(self):
            self.closed = True

    def webpush(**kwargs):
        calls.append(kwargs)

    monkeypatch.setitem(sys.modules, "pywebpush", SimpleNamespace(webpush=webpush))
    monkeypatch.setitem(sys.modules, "requests", SimpleNamespace(Session=LocalSession))
    return calls, sessions


@pytest.mark.parametrize("error,removed", [(None, False), ("410 Gone", True), ("404 Not Found", True),
                                          ("Expired subscription", True), ("UNSUBSCRIBED", True),
                                          ("500 provider unavailable", False)])
def test_envio_transporte_local_payload_e_falhas_preservam_caixa(portal_db, transport, monkeypatch, error, removed):
    _app, fid, _other = portal_db
    subscription(fid)
    sub = subscriptions()[ENDPOINT]
    calls, sessions = transport
    if error is not None:
        def fail(**kwargs):
            calls.append(kwargs)
            raise RuntimeError(error)

        monkeypatch.setitem(sys.modules, "pywebpush", SimpleNamespace(webpush=fail))
    nid = notice(fid)
    before = notices()
    payload = {"title": "Titulo sintetico", "body": "Ação", "url": "/app/funcionario/"}
    assert push._send_web_push(sub, payload) is (error is None)
    assert notices() == before and nid in before
    assert (ENDPOINT not in subscriptions()) is removed
    assert len(calls) == 1 and len(sessions) == 1
    request = calls[0]
    assert request["subscription_info"] == {"endpoint": ENDPOINT, "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}}
    assert json.loads(request["data"]) == payload
    assert request["ttl"] == 86400 and request["timeout"] == 12
    assert request["vapid_private_key"] == push.ensure_vapid_keys()["private_key"]
    assert request["vapid_claims"] == {"sub": "mailto:synthetic@example.invalid"}
    assert request["requests_session"] is sessions[0]
    assert sessions[0].closed is True and sessions[0].max_redirects == 0


def test_envio_endpoint_invalido_nao_gera_chaves_nem_chama_transporte(transport):
    calls, sessions = transport
    assert push._send_web_push({"endpoint": "https://127.0.0.1/private"}, {"title": "Sintetico"}) is False
    assert calls == [] and sessions == [] and not push._VAPID_PATH.exists()


def test_envio_sem_chaves_ou_dependencia_nao_chama_transporte(transport, monkeypatch):
    calls, sessions = transport
    with pytest.MonkeyPatch.context() as patch:
        def unavailable(*_args):
            raise RuntimeError("synthetic ECC provider unavailable")

        patch.setattr(ec, "generate_private_key", unavailable)
        assert push._send_web_push({"endpoint": ENDPOINT}, {}) is False
    assert calls == [] and sessions == []
    monkeypatch.setitem(sys.modules, "pywebpush", None)
    assert push._send_web_push({"endpoint": ENDPOINT}, {}) is False
    assert calls == [] and sessions == []


def test_envio_sem_requests_nao_cria_sessao_e_preserva_payload(transport, monkeypatch):
    calls, sessions = transport
    monkeypatch.setitem(sys.modules, "requests", None)
    sub = {"endpoint": ENDPOINT, "p256dh": "synthetic-key", "auth": "synthetic-auth"}
    assert push._send_web_push(sub, {"title": "Sem requests"}) is True
    assert len(calls) == 1 and calls[0]["requests_session"] is None and sessions == []


def test_notify_agrega_envios_do_titular_e_persiste_sem_criar_aceite(portal_db, transport, monkeypatch):
    _app, fid, other = portal_db
    subscription(fid)
    second = ENDPOINT + "-failed"
    subscription(fid, second)
    subscription(other, ENDPOINT + "-other", "portal.b")
    calls, sessions = transport

    def send(**kwargs):
        calls.append(kwargs)
        if kwargs["subscription_info"]["endpoint"] == second:
            raise RuntimeError("500 synthetic provider failure")

    monkeypatch.setitem(sys.modules, "pywebpush", SimpleNamespace(webpush=send))
    with get_conn() as conn:
        before = tuple(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                       for table in ("registros_ponto", "assinaturas_espelho_ponto"))
    result = push.notify_funcionario(fid, tipo="espelho", titulo="Conferir", corpo="Corpo sintetico",
                                    username="portal.a", meta={"mes": 2, "ano": 2026})
    assert result == {"notif_id": result["notif_id"], "push_sent": 1, "subscriptions": 2}
    assert len(calls) == 2 and len(sessions) == 2 and all(s.closed for s in sessions)
    row = notices()[result["notif_id"]]
    expected_url = "/app/funcionario/espelho?mes=2&ano=2026&aceitar=1"
    assert row["funcionario_id"] == fid and row["username"] == "portal.a" and row["lida"] == 0
    assert row["url"] == expected_url and json.loads(row["meta_json"]) == {"mes": 2, "ano": 2026}
    for request in calls:
        assert request["subscription_info"]["endpoint"] in {ENDPOINT, second}
        assert json.loads(request["data"]) == {"title": "Conferir", "body": "Corpo sintetico", "url": expected_url,
                                               "tipo": "espelho", "meta": {"mes": 2, "ano": 2026},
                                               "notif_id": result["notif_id"], "tag": f"folha-espelho-{result['notif_id']}",
                                               "requireInteraction": True}
    with get_conn() as conn:
        after = tuple(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                      for table in ("registros_ponto", "assinaturas_espelho_ponto"))
    assert after == before and len(subscriptions()) == 3
    with get_conn() as conn:
        (envio,) = map(dict, conn.execute(
            "SELECT * FROM logs_auditoria WHERE resource='portal_push' AND action='envio'"))
    assert envio["error"] == "push aceito em 1 de 2" and envio["status"] == "success"
    assert ENDPOINT not in str(envio) and "Corpo sintetico" not in str(envio)


@pytest.mark.parametrize("period", [(None, None), ("invalido", 2026)])
def test_vale_sem_periodo_valido_ainda_cria_caixa_sem_envio(portal_db, period):
    _app, fid, _other = portal_db
    assert push.notify_vale_lancado(fid, 10.5, mes_desconto=period[0], ano_desconto=period[1]) is None
    rows = list(notices().values())
    assert len(rows) == 1
    assert rows[0]["url"] == "/app/funcionario/mes#vales-descontos"
    assert rows[0]["corpo"] == ("Foi lançado um vale de R$ 10.50 (Adiantamento). "
                                 "Abra o menu Mês no portal para conferir e confirmar ciência.")
    assert json.loads(rows[0]["meta_json"])["valor"] == 10.5
