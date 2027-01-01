"""Cobertura abrangente de rotas/dashboard_rotas.py — helpers, alertas e rotas."""

import contextlib
import os
import re
import sys
import tempfile
from datetime import date, timedelta
from unittest.mock import patch

from tests._partes import trocar_nas_partes

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


def _criar_app_base():
    """Cria app base; create_app já registra as rotas do dashboard."""
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    return create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})


def _popular_dados(app, fid, fid2):
    """Popula banco com dados sintéticos."""
    from modelos.ponto_model import upsert_registro
    from modelos.usuarios_model import add_usuario
    from modelos.vales_model import add_vale
    from nucleo.database import get_conn, set_current_session
    from nucleo.security_integrity import sign_user

    hoje = date.today()
    while hoje.weekday() >= 5:  # no fim de semana o servico usa o ultimo dia util
        hoje -= timedelta(days=1)

    # Faltas recentes (poucas, para não estourar o limite de 10 notificações)
    for delta in range(1, 4):
        dia = hoje - timedelta(days=delta)
        if dia.weekday() < 5:
            upsert_registro(fid, dia.isoformat(), "", "", "", "", "", "", "Falta")

    # Turno incompleto (entrada sem saída)
    dia_parcial = (hoje - timedelta(days=10)).isoformat()
    upsert_registro(fid, dia_parcial, "08:00:00", "", "13:00:00", "", "", "", "Trabalho")

    # Registro normal para clima-mês
    upsert_registro(fid, "2026-01-15", "08:00:00", "17:00:00", "", "", "", "", "Trabalho")

    add_usuario("dash.user", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    add_usuario("dash.gerente", os.environ["FOLHA_PONTO_SENHA_TESTE"], "admin", fid2)

    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        sign_user(
            conn,
            int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]),
        )
        sign_user(
            conn,
            int(conn.execute("SELECT id FROM usuarios WHERE username='dash.user'").fetchone()[0]),
        )
        sign_user(
            conn,
            int(conn.execute("SELECT id FROM usuarios WHERE username='dash.gerente'").fetchone()[0]),
        )

        # Fechamento aguardando assinatura (mês passado para não fechar o mês atual)
        mes_passado = (hoje.replace(day=1) - timedelta(days=60))
        conn.execute(
            "INSERT INTO fechamentos_mensais (funcionario_id, mes, ano, valor_liquido, status, observacao, criado_por, criado_em, atualizado_em, valor_liquido_centavos) VALUES (?, ?, ?, 3200, 'pago', 'Liberado', 'admin', ?, ?, 320000)",
            (fid, mes_passado.month, mes_passado.year, hoje.isoformat() + "T10:00:00", hoje.isoformat() + "T10:00:00"),
        )

        # Alerta de integridade aberto
        conn.execute(
            "INSERT INTO alertas_analytics (tipo_alerta, funcionario_id, titulo, descricao, severidade, resolvido) VALUES ('violacao_integridade', ?, 'Falha de integridade', 'Registro adulterado', 'critical', 0)",
            (fid,),
        )

        # Job com falha sem resolução
        conn.execute(
            "INSERT INTO job_queue (job_type, payload_json, status, attempts, max_attempts, finished_at, resolved_at, created_at, updated_at, claimed_by, lease_until, heartbeat_at, retry_after) VALUES ('synthetic.failed', '{}', 'failed', 3, 3, ?, '', ?, ?, '', '', '', '')",
            (hoje.isoformat() + "T10:05:00", hoje.isoformat() + "T10:00:00", hoje.isoformat() + "T10:05:00"),
        )

        # Importação recente
        conn.execute(
            "INSERT INTO auditoria_log (usuario, acao, tabela, registro_id, detalhes, data_hora, hash_anterior, hash_registro) VALUES ('admin', 'IMPORT_PONTO', 'registros_ponto', 1, '{}', ?, '', 'hash-teste')",
            (hoje.isoformat() + "T10:10:00",),
        )

        conn.commit()

    with app.app_context():
        set_current_session("admin", "admin", None)
        with contextlib.suppress(Exception):
            add_vale(fid, f"{date.today().year}-{date.today().month:02d}-10", 100.0, "Vale dashboard")


def _app_com_dados():
    """Cria app completo com dados e rotas do dashboard inicializadas UMA vez."""
    app = _criar_app_base()

    # Criar funcionários
    from modelos.funcionarios_model import add_funcionario
    with app.app_context():
        fid = add_funcionario(
            "Ana Dashboard", "11144477735", "", "", "Analista", 50,
            "2026-01-01", "Ativo", tipo_pagamento="hora",
            departamento="Operacao", assinatura_digital_ativa=1,
        )
        fid2 = add_funcionario(
            "Bruno Dashboard", "22255588846", "", "", "Gerente", 100,
            "2026-02-01", "Ativo", tipo_pagamento="mes",
            departamento="Gerencia", assinatura_digital_ativa=1,
        )

    _popular_dados(app, fid, fid2)
    return app, fid, fid2


def _app_helpers():
    """App para testar módulos — create_app já registrou as rotas."""
    return _criar_app_base()


def _login_admin(c):
    """Faz login como admin e retorna CSRF token atualizado (sessão recriada no login)."""
    page = c.get("/login").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert match
    c.post(
        "/login",
        data={
            "username": "admin",
            "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"],
            "csrf_token": match.group(1),
        },
    )
    # Sessão é recriada no login: buscar token fresco de uma página autenticada
    for candidate in ("/dashboard", "/funcionarios", "/configuracoes", "/api/notificacoes"):
        body = c.get(candidate).get_data(as_text=True)
        m2 = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m2:
            return m2.group(1)
    return match.group(1)


def _login_portal(c, username="dash.user", password=os.environ["FOLHA_PONTO_SENHA_TESTE"]):
    """Autentica funcionário pelo formulário de login ainda disponível."""
    response = c.get("/login")
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert match
    response = c.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": match.group(1)},
    )
    assert response.status_code == 302, response.get_data(as_text=True)[:500]
    with c.session_transaction() as portal_session:
        assert portal_session.get("logged_in") is True
        assert portal_session.get("username") == username
        assert portal_session.get("sid")


# ============================================================================
# TESTES DE HELPERS VIA HTTP (os helpers são closures em init_dashboard_routes)
# ============================================================================

def test_index_sem_login_mobile_e_desktop_vao_para_login_portal():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    r = c.get("/", headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 15_0 like Mac OS X)"})
    assert r.status_code == 302
    assert r.headers.get("Location", "") == "/login"
    r = c.get("/", headers={"User-Agent": "Mozilla/5.0 (Linux; Android 12; Pixel 6)"})
    assert r.status_code == 302
    assert r.headers.get("Location", "") == "/login"
    r = c.get("/", headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    assert r.status_code == 302
    assert r.headers.get("Location", "") == "/login"


def test_index_landing_admin_redireciona_para_login(monkeypatch):
    """FOLHA_PONTO_ROOT_LANDING=admin manda a raiz para /login (instancia demo)."""
    app, _, _ = _app_com_dados()
    monkeypatch.setenv("FOLHA_PONTO_ROOT_LANDING", "admin")
    c = app.test_client()
    r = c.get("/", headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    assert r.status_code == 302
    assert r.headers.get("Location", "") == "/login"


def test_index_landing_admin_normaliza_caixa_e_espacos(monkeypatch):
    """O valor da landing e normalizado (strip + lower)."""
    app, _, _ = _app_com_dados()
    monkeypatch.setenv("FOLHA_PONTO_ROOT_LANDING", "  ADMIN  ")
    c = app.test_client()
    r = c.get("/")
    assert r.status_code == 302
    assert r.headers.get("Location", "") == "/login"


def test_index_landing_portal_padrao_sem_variavel(monkeypatch):
    """Sem a variavel, a raiz continua no portal do funcionario (producao)."""
    app, _, _ = _app_com_dados()
    monkeypatch.delenv("FOLHA_PONTO_ROOT_LANDING", raising=False)
    c = app.test_client()
    r = c.get("/")
    assert r.status_code == 302
    assert r.headers.get("Location", "") == "/login"


def test_index_landing_portal_explicito(monkeypatch):
    """Valor explicito 'portal' mantem o comportamento original."""
    app, _, _ = _app_com_dados()
    monkeypatch.setenv("FOLHA_PONTO_ROOT_LANDING", "portal")
    c = app.test_client()
    r = c.get("/")
    assert r.status_code == 302
    assert r.headers.get("Location", "") == "/login"
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200
    payload = r.get_json()
    chaves = {item.get("key", "") for item in payload}
    # faltas e turnos incompletos exercitam os helpers de turno
    assert any(key.startswith("falta:") for key in chaves)
    assert any(key.startswith("turno_incompleto:") for key in chaves)


def test_helper_alertas_ponto_incompleto_via_dashboard():
    app, _, _ = _app_com_dados()

    with patch("rotas.dashboard_rotas.build_operational_readiness_snapshot") as mock_snapshot:
        mock_snapshot.return_value = {"checks": [{"id": "android_apks", "status": "ok"}]}
        c = app.test_client()
        _login_admin(c)
        # O registro parcial usa hoje-10 dias; na virada de mês a consulta
        # precisa acompanhar esse período, e não assumir o mês corrente.
        dia_parcial = date.today() - timedelta(days=10)
        r = c.get(f"/api/dashboard?mes={dia_parcial.month}&ano={dia_parcial.year}")
        assert r.status_code == 200
        data = r.get_json()
        assert isinstance(data["alertas_ponto_incompleto"], list)
        assert len(data["alertas_ponto_incompleto"]) >= 1
        assert "executivo" in data
        assert data["executivo"]["ultimo_upload"] is not None
        assert "totais" in data


def test_helper_alertas_tablet_notificacoes_via_http():
    app, _, _ = _app_com_dados()

    # Sem dados de tablet: apenas verifica que não quebra
    from servicos.tablet_piloto_db import get_tablet_conn, init_tablet_piloto_db
    init_tablet_piloto_db()
    with get_tablet_conn():
        pass

    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200


def test_helper_alertas_apk_publicacao_via_http():
    app, _, _ = _app_com_dados()

    with patch("rotas.dashboard_rotas.build_operational_readiness_snapshot") as mock_snapshot:
        mock_snapshot.return_value = {
            "checks": [
                {"id": "android_apks", "status": "missing", "detail": "APK não encontrado"},
                {"id": "android_signing_key", "status": "missing", "detail": "Chave não encontrada"},
            ]
        }
        c = app.test_client()
        _login_admin(c)
        r = c.get("/api/notificacoes")
        assert r.status_code == 200
        payload = r.get_json()
        chaves = {item.get("key", "") for item in payload}
        assert any("apk_publicacao:" in key for key in chaves)
        assert any("apk_chave:" in key for key in chaves)

    with patch("rotas.dashboard_rotas.build_operational_readiness_snapshot") as mock_snapshot:
        mock_snapshot.side_effect = Exception("Erro simulado")
        c = app.test_client()
        _login_admin(c)
        r = c.get("/api/notificacoes")
        assert r.status_code == 200


# ============================================================================
# TESTES DE ROTAS — INDEX E REDIRECTS
# ============================================================================

def test_index_redirect_mobile_para_login_portal():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    r = c.get("/", headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 15_0 like Mac OS X)"})
    assert r.status_code == 302
    assert r.headers.get("Location", "") == "/login"


def test_index_redirect_sem_login():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    r = c.get("/", headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    assert r.status_code == 302
    assert "login" in r.headers.get("Location", "")


def test_index_redirect_com_login():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_admin(c)
    r = c.get("/")
    assert r.status_code == 302


# ============================================================================
# TESTES DE ROTAS — DASHBOARD CLIMA MÊS
# ============================================================================

def test_dashboard_clima_mes_admin():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_admin(c)
    r = c.get("/dashboard/clima-mes")
    assert r.status_code == 200


def test_dashboard_clima_mes_portal_employee_redirect():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_portal(c)
    r = c.get("/dashboard/clima-mes")
    assert r.status_code == 302
    assert "/app/funcionario" in r.headers.get("Location", "")


def test_dashboard_clima_mes_sem_permissao_negado():
    app, _, _ = _app_com_dados()

    from nucleo.database import get_conn
    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET role='padrao' WHERE username='dash.user'")
        conn.commit()

    c = app.test_client()
    _login_portal(c, "dash.user", os.environ["FOLHA_PONTO_SENHA_TESTE"])
    r = c.get("/dashboard/clima-mes")
    assert r.status_code in (403, 302)


def test_api_dashboard_clima_mes_admin():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/dashboard/clima-mes")
    assert r.status_code == 200
    data = r.get_json()
    assert isinstance(data, dict)


def test_api_dashboard_clima_mes_portal_restrito():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_portal(c)
    r = c.get("/api/dashboard/clima-mes")
    assert r.status_code == 403


# ============================================================================
# TESTES DE ROTAS — DASHBOARD ADMIN
# ============================================================================

def test_dashboard_admin():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_admin(c)
    r = c.get("/dashboard")
    assert r.status_code == 200


def test_dashboard_portal_employee_redirect():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_portal(c)
    r = c.get("/dashboard")
    assert r.status_code == 302


def test_dashboard_nao_admin_redirect():
    app, _, _ = _app_com_dados()

    from nucleo.database import get_conn
    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET role='padrao' WHERE username='dash.user'")
        conn.commit()

    c = app.test_client()
    _login_portal(c, "dash.user", os.environ["FOLHA_PONTO_SENHA_TESTE"])
    r = c.get("/dashboard")
    assert r.status_code == 302


def test_api_dashboard_admin_com_dados():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/dashboard")
    assert r.status_code == 200
    data = r.get_json()
    assert "resumo" in data
    assert "horas_dia" in data
    assert "alertas_ponto_incompleto" in data
    assert "alertas_batidas_externas" in data
    assert "executivo" in data
    assert "totais" in data


def test_api_dashboard_portal_restrito():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_portal(c)
    r = c.get("/api/dashboard")
    assert r.status_code == 403


def test_api_dashboard_nao_admin_restrito():
    app, _, _ = _app_com_dados()

    from nucleo.database import get_conn
    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET role='padrao' WHERE username='dash.user'")
        conn.commit()

    c = app.test_client()
    _login_portal(c, "dash.user", os.environ["FOLHA_PONTO_SENHA_TESTE"])
    r = c.get("/api/dashboard")
    assert r.status_code == 403


def test_api_dashboard_parametros_invalidos():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_admin(c)
    # Mês inválido
    r = c.get("/api/dashboard?mes=13&ano=2026")
    assert r.status_code == 200
    data = r.get_json()
    assert "resumo" in data

    # Ano inválido
    r = c.get("/api/dashboard?mes=1&ano=1900")
    assert r.status_code == 200


# ============================================================================
# TESTES DE ROTAS — NOTIFICAÇÕES
# ============================================================================

def test_api_notificacoes_admin_completo():
    app, _, _ = _app_com_dados()

    with patch("rotas.dashboard_rotas.build_operational_readiness_snapshot") as mock_snapshot:
        mock_snapshot.return_value = {"checks": [{"id": "android_apks", "status": "ok"}]}

        c = app.test_client()
        _login_admin(c)
        r = c.get("/api/notificacoes")
        assert r.status_code == 200
        payload = r.get_json()
        assert isinstance(payload, list)
        assert len(payload) <= 10


def test_api_notificacoes_portal_funcionario():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_portal(c)
    r = c.get("/api/notificacoes")
    assert r.status_code in (403, 302)


def test_api_notificacoes_faltas_nao_justificadas():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200
    payload = r.get_json()
    chaves = {item.get("key", "") for item in payload}
    assert any(key.startswith("falta:") for key in chaves)


def test_api_notificacoes_turnos_incompletos():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200
    payload = r.get_json()
    chaves = {item.get("key", "") for item in payload}
    assert any(key.startswith("turno_incompleto:") for key in chaves)


def test_api_notificacoes_vales_mes_atual():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200
    payload = r.get_json()
    chaves = {item.get("key", "") for item in payload}
    assert any(key.startswith("vales:") for key in chaves)


def test_api_notificacoes_admin_operacional():
    app, _, _ = _app_com_dados()

    with patch("rotas.dashboard_rotas.build_operational_readiness_snapshot") as mock_snapshot:
        mock_snapshot.return_value = {"checks": [{"id": "android_apks", "status": "missing", "detail": "APK não encontrado"}]}

        c = app.test_client()
        _login_admin(c)
        r = c.get("/api/notificacoes")
        assert r.status_code == 200
        payload = r.get_json()
        chaves = {item.get("key", "") for item in payload}
        assert any("apk_publicacao:" in key for key in chaves)


def test_api_notificacoes_backup_desatualizado():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200
    payload = r.get_json()
    chaves = {item.get("key", "") for item in payload}
    assert any(key == "backup:desatualizado" for key in chaves)


def test_api_notificacoes_job_falha(monkeypatch):
    app, _, _ = _app_com_dados()

    # Evita alertas de tablet/APK que podem empurrar job_failed para fora do top 10
    import servicos.tablet_piloto_service as tps
    trocar_nas_partes(monkeypatch, tps, "get_tablet_conn", lambda *a, **k: _fake_tablet_conn())
    trocar_nas_partes(monkeypatch, "servicos.tablet_piloto_service", "get_tablet_conn", lambda *a, **k: _fake_tablet_conn())
    import servicos.monitoring_service as ms
    monkeypatch.setattr(ms, "build_operational_readiness_snapshot", lambda: {"checks": []})
    monkeypatch.setattr("servicos.monitoring_service.build_operational_readiness_snapshot", lambda: {"checks": []})

    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200
    payload = r.get_json()
    chaves = {item.get("key", "") for item in payload}
    assert any(key.startswith("job_failed:") for key in chaves)


def _fake_tablet_conn():
    """Retorna conexao SQLite em memoria com tabelas tablet vazias."""
    import sqlite3
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE tablet_batidas (id INTEGER PRIMARY KEY, dispositivo_id INTEGER, funcionario_id_sistema INTEGER, data_hora_local TEXT, validacao_status TEXT, status_revisao TEXT, status_aplicacao TEXT, modo_kiosk INTEGER, horario_suspeito INTEGER, localizacao_status TEXT, status_sync TEXT, origem TEXT, status_revisao TEXT)")
    conn.execute("CREATE TABLE tablet_dispositivos (id INTEGER PRIMARY KEY, modo_kiosk INTEGER)")
    conn.execute("CREATE TABLE tablet_funcionarios (funcionario_id_sistema INTEGER PRIMARY KEY, autorizado_piloto INTEGER)")
    conn.execute("CREATE TABLE tablet_configuracoes (chave TEXT PRIMARY KEY, valor TEXT)")
    return conn


def test_api_notificacoes_assinatura_pendente():
    """Cenario minimo: so um fechamento 'pago' sem assinatura valida.

    A rota devolve no maximo 10 notificacoes (notifs[:10]); com o cenario
    denso de _app_com_dados as demais alertas ocupavam todas as vagas antes
    do fechamento. Aqui o fechamento e o unico alerta computado relevante.
    """
    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import get_conn, set_current_session
    from nucleo.security_integrity import sign_user

    app = _criar_app_base()
    with app.app_context():
        fid = add_funcionario(
            "Pendente Assinatura", "99988877766", "", "", "Analista", 50,
            "2026-01-01", "Ativo", tipo_pagamento="mes",
            departamento="Operacao", assinatura_digital_ativa=1,
        )
        hoje = date.today()
        while hoje.weekday() >= 5:  # fim de semana -> ultimo dia util
            hoje -= timedelta(days=1)
        mes_passado = hoje.replace(day=1) - timedelta(days=60)
        with get_conn() as conn:
            conn.execute(
                "UPDATE usuarios SET must_change_password=0 WHERE username='admin'"
            )
            sign_user(
                conn,
                int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]),
            )
            conn.execute(
                "INSERT INTO fechamentos_mensais (funcionario_id, mes, ano, valor_liquido, status, observacao, criado_por, criado_em, atualizado_em, valor_liquido_centavos) VALUES (?, ?, ?, 3200, 'pago', 'Liberado', 'admin', ?, ?, 320000)",
                (fid, mes_passado.month, mes_passado.year, hoje.isoformat() + "T10:00:00", hoje.isoformat() + "T10:00:00"),
            )
            conn.commit()
        set_current_session("admin", "admin", None)

    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200
    payload = r.get_json()
    chaves = {item.get("key", "") for item in payload}
    assert any(key.startswith("assinatura_pendente:") for key in chaves)


def test_api_notificacoes_banco_horas_elevado():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200


def test_api_notificacoes_alerta_integridade():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200
    payload = r.get_json()
    chaves = {item.get("key", "") for item in payload}
    assert any(key.startswith("alerta:") for key in chaves)


def test_api_notificacoes_ordenacao_limite():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    _login_admin(c)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200
    payload = r.get_json()
    assert len(payload) <= 10


# ============================================================================
# TESTES DE ROTAS — DISPENSAR NOTIFICAÇÕES
# ============================================================================

def test_api_notificacoes_dispensar_computed():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    csrf = _login_admin(c)
    r = c.post(
        "/api/notificacoes/dispensar",
        json={"kind": "computed", "key": "falta:sintetica:1", "titulo": "Falta"},
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code == 200
    data = r.get_json()
    assert data.get("ok") is True


def test_api_notificacoes_dispensar_computed_sem_chave():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    csrf = _login_admin(c)
    r = c.post(
        "/api/notificacoes/dispensar",
        json={"kind": "computed", "key": "", "titulo": "Sem chave"},
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code == 400
    data = r.get_json()
    assert "error" in data


def test_api_notificacoes_dispensar_alert_valido():
    app, fid, _ = _app_com_dados()

    from nucleo.database import get_conn
    with app.app_context(), get_conn() as conn:
        conn.execute(
            """
            INSERT INTO alertas_analytics (
                tipo_alerta, funcionario_id, severidade, titulo, descricao,
                resolvido, data_criacao
            ) VALUES ('atraso_frequente', ?, 'warning', 'Atrasos', 'Teste', 0, CURRENT_TIMESTAMP)
            """,
            (fid,),
        )
        conn.commit()
        alerta_id = int(
            conn.execute("SELECT id FROM alertas_analytics WHERE resolvido=0").fetchone()[0]
        )

    c = app.test_client()
    csrf = _login_admin(c)
    r = c.post(
        "/api/notificacoes/dispensar",
        json={"kind": "alert", "alert_id": alerta_id},
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code == 200
    data = r.get_json()
    assert data.get("ok") is True

    with app.app_context(), get_conn() as conn:
        row = conn.execute("SELECT resolvido FROM alertas_analytics WHERE id=?", (alerta_id,)).fetchone()
        assert row["resolvido"] == 1


def test_api_notificacoes_dispensar_alert_invalido():
    app, _, _ = _app_com_dados()

    c = app.test_client()
    csrf = _login_admin(c)
    r = c.post(
        "/api/notificacoes/dispensar",
        json={"kind": "alert", "alert_id": 0},
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code == 400


def test_api_notificacoes_dispensar_alert_nao_admin():
    app, _, _ = _app_com_dados()

    from nucleo.database import get_conn
    with app.app_context(), get_conn() as conn:
        conn.execute("UPDATE usuarios SET role='padrao' WHERE username='dash.user'")
        conn.commit()

    c = app.test_client()
    _login_portal(c, "dash.user", os.environ["FOLHA_PONTO_SENHA_TESTE"])
    # CSRF válido para chegar à verificação de papel
    page = c.get("/app/funcionario").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    h = {"X-CSRFToken": match.group(1)} if match else {}
    r = c.post(
        "/api/notificacoes/dispensar",
        json={"kind": "alert", "alert_id": 1},
        headers=h,
    )
    assert r.status_code == 403


# ============================================================================
# TESTES DE ERRO E EDGE CASES
# ============================================================================

def test_api_dashboard_erro_interno():
    app, _, _ = _app_com_dados()

    with patch("rotas.dashboard_rotas.get_resumo_mes", side_effect=Exception("Erro simulado")):
        c = app.test_client()
        _login_admin(c)
        r = c.get("/api/dashboard")
        assert r.status_code == 500
        data = r.get_json()
        assert data.get("error") == "Erro interno ao gerar dashboard"


def test_start_response_timings():
    app = _app_helpers()

    with app.test_request_context("/"):
        from rotas.dashboard_rotas import _start_response_timings
        mark = _start_response_timings(enabled=True)
        mark("teste1")
        mark("teste2")

        mark_disabled = _start_response_timings(enabled=False)
        mark_disabled("teste")


# ============================================================================
# TESTES DE PERMISSÕES E ISOLAMENTO
# ============================================================================

def test_notificacoes_isolamento_por_usuario():
    app, fid1, fid2 = _app_com_dados()

    c = app.test_client()
    _login_portal(c, "dash.user", os.environ["FOLHA_PONTO_SENHA_TESTE"])
    r = c.get("/api/notificacoes")
    assert r.status_code in (403, 302)

    c2 = app.test_client()
    _login_admin(c2)
    r2 = c2.get("/api/notificacoes")
    assert r2.status_code == 200


def test_dashboard_clima_mes_com_permissao_relatorios():
    app, _, _ = _app_com_dados()

    # Usuário não-portal (sem vínculo com funcionário) com permissão relatorios.view
    from modelos.usuarios_model import add_usuario, grant_permission
    with app.app_context():
        add_usuario("dash.gestor", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        grant_permission("dash.gestor", "relatorios.view")

    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": "dash.gestor", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": match.group(1)})
    r = c.get("/dashboard/clima-mes")
    assert r.status_code == 200


def test_api_dashboard_com_permissao_analytics():
    app, _, _ = _app_com_dados()

    # Contrato atual: /api/dashboard exige is_admin(); analytics.view não basta.
    from modelos.usuarios_model import add_usuario, grant_permission
    with app.app_context():
        add_usuario("dash.analytics", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
        grant_permission("dash.analytics", "analytics.view")

    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post("/login", data={"username": "dash.analytics", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"], "csrf_token": match.group(1)})
    r = c.get("/api/dashboard")
    assert r.status_code == 403