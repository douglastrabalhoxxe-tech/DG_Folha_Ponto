"""Regressões de identidade exata e contratos HTTP com sessões persistidas."""

import pytest

from modelos.sessoes_model import get_session_row_by_token, is_session_active
from nucleo.database import get_conn
from servicos import push_notification_service as push
from tests.test_portal_solicitacoes_contratos import login
from tests.test_push_notification_contracts import ENDPOINT, notice, notices, subscription, subscriptions
from tests.test_push_notification_contracts import dns as dns
from tests.test_push_notification_contracts import portal_db as portal_db
from tests.test_push_notification_contracts import portal_seed as portal_seed


@pytest.mark.parametrize("raw", [
    '{"nested":{"aviso_id":1}}',
    '{"aviso_id":12,"nested":{"aviso_id":1}}',
    'legacy: "aviso_id": 12',
    'legacy: "aviso_id": 100',
    'legacy: "aviso_id": "12"',
    'legacy: "aviso_id": 1.5',
    'legacy: "aviso_id": 1e2',
    'legacy: "aviso_id": 1, "aviso_id": 2',
    'legacy: "aviso_id": ' + "9" * 5000,
    'legacy without any identifier',
])
def test_fallback_legado_nao_apaga_id_divergente_aninhado_ou_ambiguo(portal_db, raw):
    _app, fid, _other = portal_db
    notice(fid, kind="aviso_rh", raw=raw)
    before = notices()
    assert push.excluir_notificacoes_por_aviso(1) == 0
    assert notices() == before


@pytest.mark.parametrize("raw", [
    'legacy: "aviso_id": 31',
    'legacy: "aviso_id":31}',
    'legacy: "aviso_id": "31"',
    'legacy: "aviso_id":"31",',
    'legacy: "aviso_id": 31, "aviso_id": "31"}',
])
def test_fallback_legado_conserva_formatos_com_identificador_univoco(portal_db, raw):
    _app, fid, _other = portal_db
    target = notice(fid, kind="aviso_rh", raw=raw)
    preserved = notice(fid, kind="outro", raw=raw)
    before = notices()
    assert push.excluir_notificacoes_por_aviso(31) == 1
    assert target not in notices() and notices() == {preserved: before[preserved]}


def test_api_caixa_usa_identidade_da_sessao_e_preserva_notificacao_alheia(portal_db):
    app, fid, other = portal_db
    own = notice(fid, username="portal.a")
    alien = notice(other, username="portal.b")
    client, headers = login(app)
    with client.session_transaction() as sess:
        token = sess["sid"]
    assert is_session_active(token) is True
    assert get_session_row_by_token(token)["funcionario_id"] == fid
    before = notices()
    response = client.get(f"/api/v1/portal/notificacoes?funcionario_id={other}&username=portal.b")
    assert response.status_code == 200
    assert [row["id"] for row in response.get_json()["data"]["notificacoes"]] == [own]
    denied = client.patch(f"/api/v1/portal/notificacoes/{alien}", json={}, headers=headers)
    assert denied.status_code == 200 and denied.get_json()["data"]["ok"] is False
    assert notices() == before
    changed = client.patch(f"/api/v1/portal/notificacoes/{own}", json={}, headers=headers)
    assert changed.status_code == 200 and changed.get_json()["ok"] is True
    assert changed.get_json()["data"] == {}
    assert notices()[own]["lida"] == 1 and notices()[alien] == before[alien]
    assert client.get("/api/v1/portal/notificacoes?nao_lidas=1").get_json()["data"]["notificacoes"] == []


def test_api_inscricoes_nao_remove_endpoint_alheio_e_nao_confia_no_fid_recebido(portal_db, dns):
    app, fid, other = portal_db
    alien_endpoint = ENDPOINT + "-other"
    subscription(other, alien_endpoint, "portal.b")
    client, headers = login(app)
    before = subscriptions()
    denied = client.delete("/api/v1/portal/push/inscricoes", json={"endpoint": alien_endpoint}, headers=headers)
    assert denied.status_code == 200 and denied.get_json()["data"]["ok"] is False
    assert subscriptions() == before
    result = client.post("/api/v1/portal/push/inscricoes", headers=headers, json={
        "endpoint": ENDPOINT, "keys": {"p256dh": "synthetic-key", "auth": "synthetic-auth"},
        "funcionario_id": other, "username": "portal.b",
    })
    assert result.status_code == 200 and result.get_json()["data"]["id"] > 0
    assert subscriptions()[ENDPOINT]["funcionario_id"] == fid
    assert subscriptions()[ENDPOINT]["username"] == "portal.a"
    assert subscriptions()[alien_endpoint] == before[alien_endpoint]
    removed = client.delete("/api/v1/portal/push/inscricoes", json={"endpoint": ENDPOINT}, headers=headers)
    assert removed.status_code == 200 and removed.get_json()["ok"] is True
    assert removed.get_json()["data"] == {}
    assert subscriptions() == before and len(dns) == 2


def test_purga_com_recusa_real_de_trigger_nao_inventa_exclusao(portal_db):
    _app, fid, _other = portal_db
    notice(fid, kind="aviso_rh", meta={"aviso_id": 999})
    before = notices()
    with get_conn() as conn:
        conn.execute("CREATE TRIGGER synthetic_keep_notice BEFORE DELETE ON notificacoes_portal "
                     "BEGIN SELECT RAISE(IGNORE); END")
        conn.commit()
    assert push.purgar_notificacoes_aviso_orfaos(funcionario_id=fid) == 0
    assert notices() == before


def test_helper_administrativo_sem_escopo_e_exclusao_por_titulo(portal_db):
    _app, fid, other = portal_db
    first = notice(fid, kind="aviso_rh", title="Administrativo")
    second = notice(other, kind="aviso_rh", title="Administrativo")
    keep = notice(fid, kind="outro", title="Administrativo")
    assert push.marcar_notificacao_lida(keep) is True
    before = notices()
    assert push.excluir_notificacoes_aviso_por_titulo("Administrativo") == 2
    assert notices() == {keep: before[keep]}
    assert first not in notices() and second not in notices()


@pytest.mark.parametrize("kind,expected_url,title,body", [
    ("espelho", "/app/funcionario/espelho?mes=2&ano=2026&aceitar=1", "Espelho disponivel para ciencia",
     "Seu espelho de 02/2026 esta disponivel para conferencia."),
    ("contestacao", "/app/funcionario/contestacoes?ano=2026", "Contestacao do espelho: aprovada",
     "Sua contestacao de 02/2026 foi atualizada."),
    ("pendencia", "/app/funcionario/ponto", "Pendencia de ponto", "Ha pendencias no seu ponto. Procure o RH."),
])
def test_facades_persistem_texto_e_link_sem_aceites_ou_batidas(portal_db, kind, expected_url, title, body):
    _app, fid, _other = portal_db
    if kind == "espelho":
        push.notify_espelho_disponivel(fid, 2, 2026)
    elif kind == "contestacao":
        push.notify_contestacao_atualizada(fid, 2, 2026, "aprovada")
    else:
        push.notify_pendencia_ponto(fid, "")
    rows = list(notices().values())
    assert len(rows) == 1
    assert (rows[0]["url"], rows[0]["titulo"], rows[0]["corpo"]) == (expected_url, title, body)
    with get_conn() as conn:
        assert conn.execute("SELECT count(*) FROM registros_ponto").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM assinaturas_espelho_ponto").fetchone()[0] == 0
