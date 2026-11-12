"""Contadores do retorno de comando: HTTP real e credencial sintética validada."""

import pytest

from servicos import tablet_piloto_service as tablet
from tests.test_tablet_privacy_read_contracts import active_db as active_db
from tests.test_tablet_privacy_read_contracts import legacy_db as legacy_db
from tests.test_tablet_privacy_read_contracts import protection_seed as protection_seed
from tests.test_tablet_sensitive_protection_contracts import official, rows

KEY = "synthetic-command-device-credential-not-a-real-key"
COUNTS = ("total_enviado", "total_aceito", "total_rejeitado", "total_pendente")


def command(db):
    digest = tablet._sha256(KEY)
    db.conn.execute("UPDATE tablet_dispositivos SET chave_hash=?,credencial_forte_hash=? WHERE id=1", (digest, digest))
    db.conn.commit()
    created = tablet.solicitar_sincronizacao_dispositivo(1, "synthetic-admin")
    assert created["reutilizado"] is False
    return created["comando"]


def state(db):
    return {"official": official(db.conn), **{name: rows(db.conn, name) for name in
            ("tablet_comandos_dispositivo", "tablet_auditoria", "tablet_batidas", "tablet_dispositivos")}}


def payload():
    return {"identificador_unico": "synthetic-1", "chave": KEY, "status": "concluido",
            "total_enviado": 0, "total_aceito": 0, "total_rejeitado": 0, "total_pendente": 0}


@pytest.mark.parametrize("field", COUNTS)
@pytest.mark.parametrize("value", [[], {}])
def test_http_contagem_json_container_nao_finaliza_comando_nem_audita(active_db, field, value):
    current = command(active_db)
    before = state(active_db)
    response = active_db.app.test_client().post(
        f"/api/v1/dispositivos/comandos/sincronizacao/{current['token']}/resultado",
        json={**payload(), field: value})
    assert response.status_code == 400, response.get_json()
    assert field in str(response.get_json()) and "invalido" in str(response.get_json())
    assert state(active_db) == before


@pytest.mark.parametrize("use_id", [False, True])
def test_http_zero_valido_finaliza_idempotente_sem_gerar_ponto(active_db, use_id):
    current = command(active_db)
    before_official = official(active_db.conn)
    client = active_db.app.test_client()
    url = (f"/api/v1/dispositivos/sincronizacoes/comandos/{current['id']}/resultado" if use_id else
           f"/api/v1/dispositivos/comandos/sincronizacao/{current['token']}/resultado")
    body = payload()
    if use_id:
        body["token"] = current["token"]
    response = client.post(url, json=body)
    assert response.status_code == 200, response.get_json()
    final = rows(active_db.conn, "tablet_comandos_dispositivo")
    assert final[0]["status"] == "concluido" and all(final[0][field] == 0 for field in COUNTS)
    after = state(active_db)
    assert client.post(url, json=body).status_code == 200
    assert state(active_db) == after and official(active_db.conn) == before_official
    assert rows(active_db.conn, "tablet_auditoria")[-1]["acao"] == "finalizar_sincronizacao"
