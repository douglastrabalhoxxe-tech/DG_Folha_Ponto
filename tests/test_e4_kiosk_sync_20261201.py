"""E4 — JS-11/JS-13: autoridade do dispositivo e timeout de sincronização."""

from __future__ import annotations

from pathlib import Path

from flask import session as flask_session

from tests._cob_helpers import sessao_admin
from tests.test_tablet_privacy_read_contracts import active_db as active_db
from tests.test_tablet_privacy_read_contracts import legacy_db as legacy_db
from tests.test_tablet_sensitive_protection_contracts import protection_seed as protection_seed
from tests.test_tablet_sensitive_protection_contracts import rows
from tests.test_tablet_sync_count_boundaries import KEY, command

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "static" / "js" / "pages" / "tablet_ponto__context1_v26.js"


def test_sync_api_usa_timeout_longo_e_modo_silencioso():
    source = SOURCE.read_text(encoding="utf-8")
    assert "const SYNC_API_TIMEOUT_MS = 120000;" in source
    assert "return await fetch(input, {silent: true, ...init, signal: controller.signal});" in source
    # O AbortController continua propagando cancelamento do chamador.
    assert "upstreamSignal?.addEventListener('abort', abortFromUpstream" in source
    assert "clearTimeout(timeoutId)" in source


def test_polling_e_resultado_remoto_passam_pelo_mesmo_wrapper():
    source = SOURCE.read_text(encoding="utf-8")
    assert "const data = await fetchSyncApi('/api/v1/dispositivos/sincronizacoes/comandos', {" in source
    assert "await fetchSyncApi(`/api/v1/dispositivos/sincronizacoes/comandos/${encodeURIComponent(command.id)}/resultado`" in source
    assert "await fetch('/api/v1/dispositivos/sincronizacoes/comandos', {" not in source
    assert "await fetch(`/api/v1/dispositivos/sincronizacoes/comandos/${encodeURIComponent(command.id)}/resultado`" not in source


def test_cookie_admin_nao_substitui_credencial_nas_rotas_de_sincronizacao(active_db):
    current = command(active_db)
    client = active_db.app.test_client()
    with active_db.app.test_request_context("/"):
        sessao_admin(active_db.app)
        session_state = dict(flask_session)
    with client.session_transaction() as client_session:
        client_session.update(session_state)

    wrong_device = {"identificador_unico": "synthetic-1", "chave": "credencial-invalida"}
    responses = [
        client.post("/api/v1/dispositivos/sincronizacoes/comandos", json=wrong_device),
        client.post(
            f"/api/v1/dispositivos/sincronizacoes/comandos/{current['id']}/resultado",
            json={
                **wrong_device,
                "token": current["token"],
                "status": "concluido",
                "total_enviado": 0,
                "total_aceito": 0,
                "total_rejeitado": 0,
                "total_pendente": 0,
            },
        ),
        client.post(
            "/api/v1/dispositivos/sincronizacoes",
            json={
                **wrong_device,
                "total_enviado": 0,
                "total_aceito": 0,
                "total_rejeitado": 0,
            },
        ),
    ]
    assert [response.status_code for response in responses] == [403, 403, 403]
    persisted = rows(active_db.conn, "tablet_comandos_dispositivo")
    assert persisted[0]["id"] == current["id"]
    assert persisted[0]["status"] == "pendente"

    # A credencial sintética correta, e não o cookie admin, autoriza o polling.
    response = client.post(
        "/api/v1/dispositivos/sincronizacoes/comandos",
        json={"identificador_unico": "synthetic-1", "chave": KEY},
    )
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["data"]["comando"]["id"] == current["id"]
