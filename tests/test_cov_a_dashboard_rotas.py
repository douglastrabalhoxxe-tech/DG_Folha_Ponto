"""Cobertura densa das notificacoes/avisos do dashboard com DB sintetico."""

import os
import re
import sys
import tempfile
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    fid = add_funcionario(
        "Ana Alertas", "11144477735", "", "", "Analista", 50,
        "2026-01-01", "Ativo", tipo_pagamento="hora",
        departamento="Operacao", assinatura_digital_ativa=1,
    )
    hoje = date.today()
    for delta in range(3):
        dia = (hoje - timedelta(days=delta)).isoformat()
        upsert_registro(fid, dia, "", "", "", "", "", "", "Falta")
    # Turno parcial em data anterior ao dia corrente: dois turnos sem saida.
    dia_parcial = (hoje - timedelta(days=2)).isoformat()
    upsert_registro(fid, dia_parcial, "08:00:00", "", "13:00:00", "", "", "", "Trabalho")

    add_usuario("alertas.user", "SenhaForte1", "padrao", fid)
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        sign_user(
            conn,
            int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]),
        )
        sign_user(
            conn,
            int(conn.execute("SELECT id FROM usuarios WHERE username='alertas.user'").fetchone()[0]),
        )
        # Fechamento aguardando assinatura/digital.
        conn.execute(
            "INSERT INTO fechamentos_mensais (funcionario_id, mes, ano, valor_liquido, status, observacao, criado_por, criado_em, atualizado_em, valor_liquido_centavos) VALUES (?, ?, ?, 3200, 'pago', 'Liberado', 'admin', ?, ?, 320000)",
            (fid, hoje.month, hoje.year, hoje.isoformat() + "T10:00:00", hoje.isoformat() + "T10:00:00"),
        )
        # Alerta de integridade aberto.
        conn.execute(
            "INSERT INTO alertas_analytics (tipo_alerta, funcionario_id, titulo, descricao, severidade, resolvido) VALUES ('violacao_integridade', ?, 'Falha de integridade', 'Registro adulterado', 'critical', 0)",
            (fid,),
        )
        # Job com falha sem resolução.
        conn.execute(
            "INSERT INTO job_queue (job_type, payload_json, status, attempts, max_attempts, finished_at, resolved_at, created_at, updated_at, claimed_by, lease_until, heartbeat_at, retry_after) VALUES ('synthetic.failed', '{}', 'failed', 3, 3, ?, '', ?, ?, '', '', '', '')",
            (hoje.isoformat() + "T10:05:00", hoje.isoformat() + "T10:00:00", hoje.isoformat() + "T10:05:00"),
        )
        # Importação recente.
        conn.execute(
            "INSERT INTO auditoria_log (usuario, acao, tabela, registro_id, detalhes, data_hora, hash_anterior, hash_registro) VALUES ('admin', 'IMPORT_PONTO', 'registros_ponto', 1, '{}', ?, '', 'hash-teste')",
            (hoje.isoformat() + "T10:10:00",),
        )
        conn.commit()
    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    return app, fid


def _login(c):
    page = c.get("/login").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert match
    c.post(
        "/login",
        data={
            "username": "admin",
            "password": "TempTest-2026-A9!",
            "csrf_token": match.group(1),
        },
    )


def test_api_notificacoes_e_dispensadas(monkeypatch):
    app, fid = _app()
    monkeypatch.setattr(
        "rotas.dashboard_rotas.build_operational_readiness_snapshot",
        lambda: {"checks": [{"id": "android_apks", "status": "ok"}]},
    )

    # Semeia pendencias pesadas de tablet não-kiosk, rejeições e biometria ausente.
    from servicos.tablet_piloto_db import get_tablet_conn
    from servicos.tablet_piloto_service import autorizar_funcionario, criar_dispositivo

    autorizar_funcionario(fid)
    criar_dispositivo({
        "nome": "Tablet Dash",
        "identificador_unico": "dash-dev",
        "gps_modo": "sempre",
        "chave": "9911",
        "modo_kiosk": False,
    })
    ontem = (date.today() - timedelta(days=1)).isoformat()
    with get_tablet_conn() as conn:
        dispositivo_id = conn.execute(
            "SELECT id FROM tablet_dispositivos WHERE identificador_unico='dash-dev'"
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO tablet_batidas (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local, validacao_status, status_revisao, status_aplicacao, horario_suspeito, origem, obra_local) VALUES ('uuid-dash-1', ?, ?, ?, 'aprovado', 'horario_suspeito', 'pendente_aprovacao', 1, 'tablet', 'Obra Dash')",
            (fid, dispositivo_id, f"{ontem}T18:00:00"),
        )
        conn.execute(
            "INSERT INTO tablet_biometrias (funcionario_id_sistema, versao_modelo, foto_cadastro_path, foto_cadastro_hash, embedding_criptografado, prova_vida_status, prova_vida_motivo, prova_vida_acao, prova_vida_confianca, prova_vida_movimento, status, origem_cadastro, atualizado_em, excluido_em) VALUES (?, 'sface-2021dec-v1', 'biometria/fake.enc', ?, ?, 'aprovado', '', '', 0.9, '', 'ativo', 'teste', '2026-01-05T10:00:00', '')",
            (fid, "b" * 64, __import__("nucleo.field_crypto", fromlist=["encrypt_json"]).encrypt_json({"modelo": "sface-2021dec-v1", "valores": [0.01 * i for i in range(128)]})),
        )
        conn.commit()

    c = app.test_client()
    _login(c)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200, r.get_data(as_text=True)[:500]
    payload = r.get_json(silent=True) or []
    assert isinstance(payload, list)
    chaves = {item.get("key", "") for item in payload}
    assert any(key.startswith("turno_incompleto:") for key in chaves)
    assert any("alerta:" in key for key in chaves)
    assert any("job_failed:" in key for key in chaves)
    assert any("assinatura_pendente:" in key for key in chaves)
    assert any("tablet" in key for key in chaves)

    # Dispara e marca um alerta de integridade como resolvido.
    alert_item = next((item for item in payload if str(item.get("key", "")).startswith("alerta:")), None)
    assert alert_item
    page = c.get("/dashboard").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    h = {"X-CSRFToken": match.group(1)} if match else {}
    r = c.post(
        "/api/notificacoes/dispensar",
        json={"kind": "alert", "alert_id": alert_item["alert_id"]},
        headers=h,
    )
    assert r.status_code == 200

    # Tipo inválido/id inválido retornam 400.
    r = c.post(
        "/api/notificacoes/dispensar",
        json={"kind": "alert", "alert_id": 0},
        headers=h,
    )
    assert r.status_code == 400


def _login_portal(c, username="alertas.user", password="SenhaForte1"):
    response = c.get("/login")
    assert response.status_code == 200
    match = re.search(
        r'name="csrf_token" value="([^"]+)"',
        response.get_data(as_text=True),
    )
    assert match
    response = c.post(
        "/login",
        data={
            "username": username,
            "password": password,
            "csrf_token": match.group(1),
        },
    )
    assert response.status_code == 302, response.get_data(as_text=True)[:500]
    with c.session_transaction() as portal_session:
        assert portal_session.get("logged_in") is True
        assert portal_session.get("username") == username
        assert portal_session.get("sid")


def test_api_notificacoes_portal_restrita():
    app, _fid = _app()
    c = app.test_client()
    _login_portal(c)
    assert c.get("/api/notificacoes").status_code in (403, 302)
