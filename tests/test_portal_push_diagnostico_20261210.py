"""Diagnóstico de ativação de push: o Portal registra no servidor o motivo real.

Rota ``POST /api/v1/portal/push/diagnostico`` grava em ``logs_auditoria`` a fase
e o motivo (permissao, SW, subscribe, servidor), **sem** persistir endpoint nem
chaves da inscrição.
"""

import json

from nucleo.database import get_conn
from nucleo.field_crypto import decrypt_json
from tests.test_portal_solicitacoes_contratos import login
from tests.test_portal_solicitacoes_contratos import portal_db as portal_db
from tests.test_push_notification_contracts import portal_seed as portal_seed


def _logs_push():
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT username, event_type, resource, action, status, details, timestamp
            FROM logs_auditoria
            WHERE resource='portal_push'
            ORDER BY id
            """
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["details"] = decrypt_json(d["details"]) if d.get("details") else None
        out.append(d)
    return out


def test_diagnostico_requer_login(portal_db):
    app, _fid, _other = portal_db
    client = app.test_client()
    resp = client.post("/api/v1/portal/push/diagnostico", json={"fase": "inicio"})
    # Sem sessao/CSRF a rota recusa antes de gravar qualquer coisa.
    assert resp.status_code in (400, 401, 403, 302)
    assert _logs_push() == []


def test_diagnostico_registra_motivo_e_nao_persiste_segredos(portal_db):
    app, fid, _other = portal_db
    client, headers = login(app)
    payload = {
        "fase": "resultado",
        "motivo": "permissao-bloqueada",
        "contexto": {
            "permission": "denied",
            "swSuportado": True,
            "endpoint": "https://fcm.googleapis.com/fcm/send/NAO-DEVE-PERSISTIR",
            "keys": {"p256dh": "NAO-DEVE-PERSISTIR", "auth": "NAO-DEVE-PERSISTIR"},
        },
    }
    resp = client.post("/api/v1/portal/push/diagnostico", json=payload, headers=headers)
    assert resp.status_code == 200
    assert resp.get_json()["ok"] is True

    logs = _logs_push()
    assert len(logs) == 1
    entry = logs[0]
    assert entry["resource"] == "portal_push"
    assert entry["action"] == "diagnostico_resultado"
    assert entry["status"] == "warning"
    detalhes = entry["details"]
    assert isinstance(detalhes, dict)
    assert detalhes.get("motivo") == "permissao-bloqueada"
    assert detalhes.get("permission") == "denied"
    bruto = json.dumps(detalhes, ensure_ascii=False)
    assert "NAO-DEVE-PERSISTIR" not in bruto
    assert "fcm/send" not in bruto


def test_diagnostico_ok_marca_success(portal_db):
    app, fid, _other = portal_db
    client, headers = login(app)
    resp = client.post(
        "/api/v1/portal/push/diagnostico",
        json={"fase": "resultado", "motivo": "ok", "contexto": {"permission": "granted"}},
        headers=headers,
    )
    assert resp.status_code == 200
    logs = _logs_push()
    assert logs[-1]["status"] == "success"
    assert logs[-1]["details"]["motivo"] == "ok"


def test_motivo_da_falha_fica_legivel_e_sucesso_nao_grava_erro(portal_db):
    app, _fid, _other = portal_db
    client, headers = login(app)
    for motivo in ("subscribe-falhou:AbortError", "ok"):
        client.post(
            "/api/v1/portal/push/diagnostico",
            json={"fase": "resultado", "motivo": motivo},
            headers=headers,
        )
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT error FROM logs_auditoria WHERE resource='portal_push' ORDER BY id"
        ).fetchall()
    assert [r["error"] for r in rows] == ["subscribe-falhou:AbortError", None]


def test_link_da_notificacao_com_barra_final_abre_o_portal(portal_db):
    """Avisos gravados com /app/funcionario/ abriam uma pagina de erro 404."""
    app, _fid, _other = portal_db
    client, _headers = login(app)
    assert client.get("/app/funcionario/").status_code == 200
