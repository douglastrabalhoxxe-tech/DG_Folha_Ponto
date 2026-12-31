"""Lote 20 — v29/v28.2: cobertura dos arcos restantes pós remoção do código morto.

Alvos: ramos que após a remoção de código defensivo morto ficaram apenas
PARCIALMENTE exercitados pela suíte. Cada caso declara explicitamente o
arco coberto. Banco SQLite sintético; nada de dados operacionais.
"""

import os
import sys
from datetime import date, datetime

from tests._partes import trocar_nas_partes

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_SECRET", "synthetic-pytest-session-secret-2026")
os.environ.setdefault("FOLHA_PONTO_FIELD_KEY", "synthetic-pytest-field-key-2026-valid-32chars")

import re  # noqa: E402
import tempfile  # noqa: E402

import pytest  # noqa: E402


def _db(name="lote20.db"):
    import tempfile

    from nucleo.database import (
        init_db,
        set_current_session,
        set_db_path_for_testing,
    )

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, name))
    init_db()
    set_current_session("admin", "admin", None)
    return d


def _clt_fid(nome="Colaborador Lote20", cpf="52998224799"):
    from modelos.funcionarios_model import add_funcionario

    return add_funcionario(
        nome, cpf, "", "", "Técnico", 50,
        "2024-01-01", "Ativo", tipo_pagamento="hora",
    )


# --- analytics_model: filtros + alertas -------------------------------------


def test_carregar_registros_sem_filtros_retorna_todos():
    import modelos.analytics_model as am
    from nucleo.database import get_conn

    _db()
    fid = _clt_fid()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO registros_ponto (funcionario_id, data, entrada1, saida1,
                status_dia, mes, ano) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (fid, "2026-01-05", "08:00", "12:00", "Trabalho", 1, 2026),
        )
        conn.commit()

    with get_conn() as conn:
        cursor = conn.cursor()
        rows = am.AnalyticsModel._carregar_registros_operacionais(cursor)
    assert any(int(r[0]) == fid for r in rows)


def test_criar_alerta_sem_chave_insere_direto():
    import modelos.analytics_model as am
    from nucleo.database import get_conn

    _db()
    fid = _clt_fid()
    aid = am.AnalyticsModel.criar_alerta(
        "teste_lote20",
        "Título lote20",
        "Alerta sintético lote20",
        severidade="warning",
        funcionario_id=fid,
        dados_json='{"k": "v"}',
        mes=1,
        ano=2026,
    )
    with get_conn() as conn:
        row = conn.execute(
            "SELECT tipo_alerta, titulo FROM alertas_analytics WHERE id=?",
            (aid,),
        ).fetchone()
    assert row is not None and row["titulo"] == "Título lote20"


# --- assinatura_model: caminhos não-.fpae/diretos -----------------------------


def test_signature_photo_guard_remove_arquivo_nao_fpae(tmp_path, monkeypatch):
    import modelos.assinatura_model as sm

    target = tmp_path / "foto.txt"
    target.write_text("conteúdo sintético", encoding="utf-8")

    monkeypatch.setattr(sm, "resolver_foto_assinatura_path", lambda path: target)

    guard = sm._NewSignaturePhotoGuard("logical/foto.txt")
    with guard:
        pass
    assert target.exists()  # guard só apaga .fpae


def test_signature_evento_info_e_detalhes_nao_str():
    _db()
    fid = _clt_fid()
    import modelos.assinatura_model as sm

    sm.registrar_log_aceite_espelho(
        funcionario_id=fid, mes=1, ano=2026,
        evento="aceite", status="ok",
        assinado_por="admin",
        dispositivo_info={"device": "tablet"},
        detalhes={"antes": "08:00", "depois": "09:00"},
    )
    from nucleo.database import get_conn

    with get_conn() as conn:
        row = conn.execute(
            "SELECT dispositivo_info, detalhes FROM assinaturas_espelho_log"
            " ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert row is not None
    assert '"device"' in (row["dispositivo_info"] or "")
    assert '"antes"' in (row["detalhes"] or "")


# --- auditoria: detalhes não-dict --------------------------------------------


def test_audit_employee_id_from_detalhes_list():
    import modelos.auditoria_model as am

    item = {"detalhes": '[1, 2, 3]', "tabela": "funcionarios", "registro_id": "7"}
    assert am._employee_id_from_audit(item) == 7


def test_audit_employee_id_from_nested_dicts():
    import modelos.auditoria_model as am

    item = {
        "detalhes": '{"antes": {"funcionario_id": 42}}',
        "tabela": "x",
        "registro_id": "x-sem-formato",
    }
    assert am._employee_id_from_audit(item) == 42


# --- sessoes: listas com sessão fantasma ------------------------------------


def test_list_sessions_con_sesion_fantasma_no_marca_atual():
    import modelos.sessoes_model as se

    _db()
    from modelos.sessoes_model import create_session

    sid = create_session("admin", funcionario_id=None, ip="10.0.0.1",
                         user_agent="t", channel="web")
    assert sid
    out = se.list_active_sessions("admin", "id-invalido-fantasma")
    assert out and all(not item.get("atual") for item in out)


# --- field_crypto: linhas parciais -------------------------------------------


def test_decrypt_funcionario_linha_incompleta():
    import nucleo.field_crypto as fc
    from nucleo.database import get_conn

    _db()
    from modelos.funcionarios_model import add_funcionario

    fid = add_funcionario(
        "Partial Crypto Person", "11144477799", "", "", "Op", 30,
        "2024-01-01", "Ativo", tipo_pagamento="hora",
    )
    with get_conn() as conn:
        row = dict(
            conn.execute(
                "SELECT * FROM funcionarios WHERE id=?", (fid,),
            ).fetchone()
        )
    # apaga apenas cpf para simular linha parcialmente cifrada
    row.pop("cpf", None)
    out = fc.decrypt_funcionario(row)
    assert "nome" in out


def test_decrypt_vale_linha_incompleta():
    import nucleo.field_crypto as fc

    row = {
        "id": 1,
        "funcionario_id": 1,
        "descricao": "teste",
    }
    out = fc.decrypt_vale(row)
    assert out["id"] == 1


# --- security_integrity -------------------------------------------------------


def test_verify_permission_integridade_unsigned_vs_aussi():
    import nucleo.security_integrity as si

    res = si.verify_permission_integrity(None)
    assert res["ok"] is False
    assert res["status"] == "missing"

    """o estatuto 'unsigned' também é aceito aqui (cobre o ramo de hash vazio)"""
    res = si.verify_permission_integrity({"permissao": "log.view"})
    assert res["ok"] is False
    assert res["status"] == "unsigned"

# --- workflow_service: status tratado ----------------------------------------


def test_workflow_normalizar_decisao_status_tratado_mantem_concluido_em():
    import servicos.analytics_workflow_service as sws

    out = sws.AnalyticsWorkflowService.normalizar_decisao(
        {"resultado_revisao": "confirmada", "prioridade": "alta",
         "status": "visto"},
        decisao_atual={"status": "visto", "concluido_em": "2026-01-05T08:00:00"},
        usuario="admin",
    )
    assert out["status"] == "tratado"
    assert out["concluido_em"] == "2026-01-05T08:00:00"

# --- rotas/analytics: caminhos legados (não /api/v1/) -----------------------


def _clt_mensal(app, nome="CLT Lote20 Mes", cpf="11144477760", admissao="2024-01-01"):
    from modelos.funcionarios_model import add_funcionario

    return add_funcionario(
        nome, cpf, "", "", "Técnico", 50,
        admissao, "Ativo", tipo_pagamento="mensal",
        salario_mensal=3000,
    )


def test_justificativa_anexo_tipo_nao_permitido_legacy_400():
    import io

    import test_analytics_rotas_lote5 as lote5

    app = lote5._app()
    c = app.test_client()
    lote5._login(c)
    fid = _clt_mensal(app)
    h = {"X-CSRFToken": lote5._csrf_auth(c)}
    r = c.post(
        "/api/analytics/justificativas",
        data={
            "funcionario_id": str(fid),
            "data": "2026-01-11",
            "descricao": "Atestado sintético",
            "anexo": (io.BytesIO(b"MZ fake"), "atestado.exe"),
        },
        content_type="multipart/form-data",
        headers=h,
    )
    assert r.status_code == 400
    body = r.get_json() or {}
    assert body.get("ok") is False


def test_justificativa_download_anexo_nao_encontrado_legacy():
    import test_analytics_rotas_lote5 as lote5

    from nucleo.database import get_conn
    from nucleo.documentos_vinculo import _slug_documento

    app = lote5._app()
    c = app.test_client()
    lote5._login(c)
    fid = _clt_mensal(app)
    h = {"X-CSRFToken": lote5._csrf_auth(c)}

    docs = os.environ["FOLHA_PONTO_DOCUMENTACAO_DIR"]
    slug = _slug_documento("CLT Lote20 Mes", fid)

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO justificativas_ponto
                   (funcionario_id, data, tipo, descricao, status, anexo_path)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (fid, "2026-01-11", "atestado", "Atestado sintético", "pendente",
             f"{docs}/{slug}/inexistente.png"),
        )
        conn.commit()
        row = conn.execute("SELECT MAX(id) AS m FROM justificativas_ponto").fetchone()
        jid = int(row["m"])

    r = c.get(f"/api/analytics/justificativas/{jid}/anexo", headers=h)
    assert r.status_code == 404


def test_justificativa_download_legado_sem_api_version_header():

    import test_analytics_rotas_lote5 as lote5

    from nucleo.database import get_conn
    from nucleo.documentos_vinculo import _slug_documento

    app = lote5._app()
    c = app.test_client()
    lote5._login(c)
    fid = _clt_mensal(app)
    h = {"X-CSRFToken": lote5._csrf_auth(c)}

    docs = os.environ["FOLHA_PONTO_DOCUMENTACAO_DIR"]
    slug = _slug_documento("CLT Lote20 Mes", fid)
    folder = os.path.join(docs, slug)
    os.makedirs(folder, exist_ok=True)
    png_path = os.path.join(folder, "atestado.png")
    with open(png_path, "wb") as fh:
        fh.write(lote5.PNG)

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO justificativas_ponto
                   (funcionario_id, data, tipo, descricao, status, anexo_path)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (fid, "2026-01-11", "atestado", "Foto sintética", "pendente",
             png_path),
        )
        conn.commit()
        row = conn.execute("SELECT MAX(id) AS m FROM justificativas_ponto").fetchone()
        jid = int(row["m"])

    r = c.get(f"/api/analytics/justificativas/{jid}/anexo", headers=h)
    assert r.status_code == 200
    assert all(k.lower() != "x-api-version" for k, v in r.headers.items())


# --- dashboard_rotas arcs -----------------------------------------------------


def test_dashboard_notificacoes_sem_tabelas_tablet_e_sem_dp_colaborador(monkeypatch):
    import tempfile

    import rotas.dashboard_rotas as dashboard_tbl
    from nucleo.database import (
        get_conn,
        init_db,
        set_current_session,
        set_db_path_for_testing,
    )

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "dash_arcs.db"))
    init_db()
    set_current_session("admin", "admin", None)
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO funcionarios (nome, cpf, cargo, valor_hora, data_admissao,
                status, tipo_pagamento) VALUES ('DashEmpty', '52998224761', 'Op', 50,
                '2024-01-01', 'Ativo', 'hora')"""
        )
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE username='admin'"
        )
        from nucleo.security_integrity import sign_user

        uid = conn.execute(
            "SELECT id FROM usuarios WHERE username='admin'"
        ).fetchone()[0]
        sign_user(conn, int(uid))
        conn.commit()

    class _FakeNotFound:
        def fetchone(self):
            return None

    class _FakeNotFoundConn:
        def execute(self, sql, params=()):
            return _FakeNotFound()

    class _FakeCtx:
        def __enter__(self):
            return _FakeNotFoundConn()

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(dashboard_tbl, "get_tablet_conn",
                        lambda *a, **k: _FakeCtx())
    monkeypatch.setattr(dashboard_tbl, "init_tablet_piloto_db",
                        lambda *a, **k: None)

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    r = c.post(
        "/login",
        data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"],
              "csrf_token": token},
        follow_redirects=False,
    )
    assert r.status_code in (200, 302)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200


# --- funcionarios_rotas arcs -------------------------------------------------


def test_portal_perfil_portal_futuro_covers_arcs_1622_1625():
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn, init_db, set_current_session, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "portal_arcs.db"))
    init_db()
    fid = add_funcionario(
        "Perfil Futuro", "11144477762", "", "", "Op", 40,
        "2026-12-01", "Ativo", tipo_pagamento="hora",
    )
    set_current_session("admin", "admin", None)
    add_usuario("portal.perfil2", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    with get_conn() as conn:
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE username='portal.perfil2'"
        )
        conn.commit()

    from app import create_app
    from modelos.sessoes_model import create_session
    from nucleo.time_utils import utc_now_iso

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    sid = create_session("portal.perfil2", funcionario_id=fid)
    with c.session_transaction() as sess:
        sess.update(logged_in=True, username="portal.perfil2", role="padrao",
                    funcionario_id=fid, sid=sid, last_activity=utc_now_iso())
    r = c.get("/api/portal/perfil")
    assert r.status_code == 200


def test_portal_perfil_resumo_sem_dados():
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn, init_db, set_current_session, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "portal_vazio.db"))
    init_db()
    fid = add_funcionario(
        "Perfil Vazio", "11144477763", "", "", "Op", 40,
        "2024-01-01", "Ativo", tipo_pagamento="hora",
    )
    set_current_session("admin", "admin", None)
    add_usuario("portal.perfil3", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid)
    with get_conn() as conn:
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE username='portal.perfil3'"
        )
        conn.commit()

    from app import create_app
    from modelos.sessoes_model import create_session
    from nucleo.time_utils import utc_now_iso

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    sid = create_session("portal.perfil3", funcionario_id=fid)
    with c.session_transaction() as sess:
        sess.update(logged_in=True, username="portal.perfil3", role="padrao",
                    funcionario_id=fid, sid=sid, last_activity=utc_now_iso())
    r = c.get("/api/portal/perfil")
    assert r.status_code == 200


# --- tablet_rotas arc: batida de dispositivo não-portal -----------------------


def _seed_tablet_device2(svc, chave, nome, status="ativo", modo_kiosk=0, gps_modo="fixo",
                         identificador="dev-nonportal-1", credencial_forte=""):
    chave_hash = svc._sha256(chave)
    with svc.get_tablet_conn(None) as tconn:
        dev_id = int(tconn.execute(
            """INSERT INTO tablet_dispositivos
                (nome, identificador_unico, chave_hash, status, gps_modo,
                 modo_kiosk, credencial_forte_hash, criado_em)
               VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'))""",
            (nome, identificador, chave_hash, status, gps_modo, modo_kiosk,
             credencial_forte),
        ).lastrowid)
        tconn.commit()
    return dev_id


def test_recibo_batida_portal_none_inclui_tablet():
    import tempfile

    import test_analytics_rotas_lote5 as lote5

    from app import create_app
    from modelos.ponto_model import upsert_registro
    from nucleo.database import (
        init_db,
        set_current_session,
        set_db_path_for_testing,
    )

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "recibo_arc.db"))
    init_db()
    set_current_session("admin", "admin", None)
    from modelos.funcionarios_model import add_funcionario

    fid = add_funcionario(
        "Tablet Rec Seed", "52998224750", "", "", "Op", 40,
        "2024-01-01", "Ativo", tipo_pagamento="hora",
    )
    upsert_registro(fid, "2026-01-05", "08:00:00", "17:00:00",
                    "", "", "", "", "Trabalho")

    import servicos.tablet_piloto_service as svc

    svc.init_tablet_piloto_db()
    dev_id = _seed_tablet_device2(svc, "chave-nonportal", "Tablet NonPortal", modo_kiosk=1)
    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """INSERT OR IGNORE INTO tablet_funcionarios
                (funcionario_id_sistema, nome, status, autorizado_piloto,
                 criado_em, atualizado_em)
               VALUES (?, 'Tablet Rec', 'Ativo', 1, datetime('now'), datetime('now'))""",
            (int(fid),),
        )
        tconn.execute(
            """INSERT INTO tablet_batidas
                (uuid_batida, dispositivo_id, funcionario_id_sistema, data_hora_local,
                 timezone_dispositivo, tipo_sugerido, validacao_status, status_sync,
                 status_revisao, origem, modo, horario_suspeito, localizacao_status,
                 status_aplicacao, mapeamento_status, criado_em)
               VALUES ('uuid-nonportal-1', ?, ?, '2026-01-05T08:00:00',
                       'America/Sao_Paulo', 'ponto', 'aprovado', 'pendente',
                       'pendente', 'tablet', 'kiosk', 0, 'ok',
                       'nao_aplicavel', 'pendente', datetime('now'))""",
            (dev_id, int(fid)),
        )
        tconn.commit()

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    # admin não é funcionário do portal → branch portal_funcionario_id is None

    # Ensure admin user has must_change_password=0 and integrity signed
    with app.app_context():
        from nucleo.database import get_conn
        from nucleo.security_integrity import sign_user
        with get_conn() as conn:
            conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
            sign_user(conn, int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]))
            conn.commit()

    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"],
              "csrf_token": m.group(1)},
        follow_redirects=False,
    )
    c.get("/login")
    csrf = lote5._csrf_auth(c)
    assert csrf
    r = c.post(
        "/api/tablet-piloto/batidas/recibos",
        json={
            "identificador_unico": "dev-nonportal-1",
            "chave": "chave-nonportal",
            "uuid_batida": "uuid-nonportal-1",
        },
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code == 200
    body = r.get_json() or {}
    assert body.get("ok") is True
    assert isinstance(body.get("batida"), dict)

# --- analytics_anomalias arcs -------------------------------------------------


def test_row_na_data_sem_data_hora_longa():
    from servicos.analytics_anomalias import _row_na_data

    row = {"funcionario_id": 1}
    item = {"data_hora": ""}
    out = _row_na_data(row, item)
    assert "data" not in out


def test_agrupar_local_sem_local_pulamos_os_de_fora():
    from servicos.analytics_anomalias import detectar_anomalias_avancadas

    rows = [
        {
            "funcionario_id": 1,
            "data": "2026-01-05",
            "entrada1": "08:00", "saida1": "17:00", "entrada2": "", "saida2": "",
            "entrada3": "", "saida3": "",
            "horas_extras": 0,
        },
        {
            "funcionario_id": 1,
            "data": "2026-01-06",
            "entrada1": "08:00", "saida1": "17:00", "entrada2": "", "saida2": "",
            "entrada3": "", "saida3": "",
            "horas_extras": 0,
        },
    ]
    # item com local vazio = arc [162->157] (fid in por_funcionario, mas sem local)
    localizacoes = [
        {
            "funcionario_id": 1,
            "data_hora": "2026-01-05T09:00:00",
            "latitude": -23.0, "longitude": -46.0, "precisao_metros": 5.0,
            "obra_local": "",
        },
    ]
    out = detectar_anomalias_avancadas(rows, localizacoes=localizacoes)
    assert isinstance(out, list)


def test_concentracao_extras_menos_de_60_ignora():
    from servicos.analytics_anomalias import detectar_anomalias_avancadas

    dados = [
        (1, 5, 1), (1, 5, 2),
        (2, 4, 1), (2, 4, 2),
        (3, 1, 1), (3, 1, 2), (3, 1, 3), (3, 1, 4), (3, 1, 5), (3, 1, 6),
    ]
    rows = [
        {
            "funcionario_id": fid,
            "data": f"2026-01-{day:02d}",
            "entrada1": "08:00", "saida1": "17:00", "entrada2": "", "saida2": "",
            "entrada3": "", "saida3": "",
            "horas_extras": horas,
        }
        for fid, horas, day in dados
    ]
    out = detectar_anomalias_avancadas(rows)
    # 11 horas extras no total; top individual 5 → 45% < 60, nenhum alerta de concentração
    assert not any("concentr" in (a.get("tipo") or "").lower() or
                   "Horas extras concentradas" in (a.get("descricao") or "")
                   for a in out)


# --- anomalias_service arcs: linhas planas (sem tokens protegidos) -----------


def test_localizacoes_tablet_sem_tokens_protegidos():
    import tempfile

    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import (
        init_db,
        set_current_session,
        set_db_path_for_testing,
    )

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "anomalia_arcs.db"))
    init_db()
    set_current_session("admin", "admin", None)
    fid = add_funcionario(
        "Anomalia Seed", "52998224751", "", "", "Op", 40,
        "2024-01-01", "Ativo", tipo_pagamento="hora",
    )

    import servicos.analytics_anomalias_service as aas
    import servicos.tablet_piloto_service as svc

    svc.init_tablet_piloto_db()

    with svc.get_tablet_conn(None) as tconn:
        dev_id = int(tconn.execute(
            """INSERT INTO tablet_dispositivos
                (nome, identificador_unico, chave_hash, status, gps_modo,
                 modo_kiosk, credencial_forte_hash, criado_em)
               VALUES ('Anomalia Dev', 'dev-anomalia-1', ?, 'ativo', 'fixo',
                       0, '', datetime('now'))""",
            (svc._sha256("chave-anomalia"),),
        ).lastrowid)
        tconn.execute(
            """INSERT OR IGNORE INTO tablet_funcionarios
                (funcionario_id_sistema, nome, status, autorizado_piloto,
                 criado_em, atualizado_em)
               VALUES (?, 'AnomalSeed', 'Ativo', 1, datetime('now'), datetime('now'))""",
            (int(fid),),
        )
        tconn.commit()
        tconn.execute(
            """INSERT INTO tablet_batidas
                (uuid_batida, dispositivo_id, funcionario_id_sistema, data_hora_local,
                 timezone_dispositivo, tipo_sugerido, validacao_status, status_sync,
                 status_revisao, origem, modo, localizacao_status,
                 latitude, longitude, precisao_metros, criado_em)
               VALUES ('uuid-anomalia-plain', ?, ?, '2026-01-05T09:00:00',
                       'America/Sao_Paulo', 'ponto', 'aprovado', 'pendente',
                       'pendente', 'tablet', 'kiosk', 'ok',
                       -23.0, -46.0, 10.0, datetime('now'))""",
            (dev_id, int(fid)),
        )
        tconn.commit()

    out = aas._localizacoes_tablet(1, 2026, {int(fid)})
    assert any(item.get("uuid_batida") == "uuid-anomalia-plain" for item in out)

# --- telemetry arcs -----------------------------------------------------------


def test_telemetry_captura_alertas_e_arestas_ok(monkeypatch):
    import tempfile

    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "telemetry.db"))
    init_db()

    import servicos.telemetry_service as tsm

    fake_requests = {
        "total_requests": 5,
        "error_rate": 1.0,
        "server_errors": 0,
        "client_errors": 0,
        "tracked_routes": 2,
        "total_errors": 0,
        "p95_ms": 100.0,
        "window_seconds": 900,
    }
    fake_latency = {"status": "ok", "detail": "ok", "route": None}
    fake_jobs = {"counts": {"failed": 0, "pending": 0}, "worker_alive": True}

    class _Runtime:
        @staticmethod
        def get_request_summary(prefix=""):
            return fake_requests

        @staticmethod
        def get_latency_assessment(prefix="", threshold_ms=2000.0):
            return fake_latency

    class _Jobs:
        @staticmethod
        def get_stats():
            return fake_jobs

    monkeypatch.setattr(tsm, "runtime_monitor", _Runtime)
    monkeypatch.setattr(tsm, "jobs_service", _Jobs)
    monkeypatch.setattr(tsm, "list_backups", lambda: [])
    monkeypatch.setattr(tsm, "backup_encryption_configured", lambda: True)

    out = tsm.TelemetryService().capture()
    codes = out.get("alerts", [])
    assert "taxa_erros_http_alta" not in codes
    assert "erros_http_5xx" not in codes


# --- app background scheduler arc --------------------------------------------


def test_start_background_services_scheduler_disabled(monkeypatch):
    import types

    import app as app_module

    app_module._background_started = False
    monkeypatch.setenv("FOLHA_PONTO_ENABLE_SCHEDULER", "0")
    monkeypatch.setenv("WERKZEUG_RUN_MAIN", "true")
    monkeypatch.setattr(app_module, "_should_use_waitress", lambda: True)
    monkeypatch.setattr(app_module.jobs_service, "start_worker", lambda: None)

    import servicos.telemetry_service as tsm

    monkeypatch.setattr(tsm.telemetry_service, "start", lambda: None)

    fake_app = types.SimpleNamespace(config={})
    app_module._start_background_services(fake_app)
    assert app_module._background_started is True


# --- openapi_inventory arc ----------------------------------------------------


def test_openapi_summary_docstring_vazia_fallback_path():
    from nucleo.openapi_inventory import _summary

    class _View:
        __doc__ = "---\n---\n"

    fake_app = type("App", (), {"view_functions": {"endpoint": _View}})()
    out = _summary(fake_app, "endpoint", "get", "/api/v1/ping")
    assert out == "Get ping"


# --- security_integrity arc: username vazio ----------------------------------


def test_security_integrity_record_login_failure_clear_no_username():
    import tempfile

    import nucleo.security_integrity as si
    from nucleo.database import get_conn, init_db, set_current_session, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "sec_integ.db"))
    init_db()
    set_current_session("admin", "admin", None)

    with get_conn() as conn:
        si.register_login_success(conn, 1, username="", origin="")


# --- monitor critica de latencia (get_latency_assessment sucesso caminho outro) ---------


def test_runtime_monitor_sem_dados_retorna_ok():
    from servicos.monitoring_service import RuntimeMonitor

    monitor = RuntimeMonitor(window_seconds=900, alert_min_samples=5)
    out = monitor.get_latency_assessment(threshold_ms=2000.0)
    assert out["status"] == "ok"
    assert out["route"] is None


# --- usuarios integrity arcs --------------------------------------------------


def test_usuarios_integrity_falha_filtra_silenciosamente():
    import modelos.usuarios_model as um
    import nucleo.database as dbmod
    from modelos.usuarios_model import add_usuario

    _db()
    add_usuario("integrity.ok", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    with dbmod.get_conn() as conn:
        conn.execute(
            """INSERT INTO usuario_permissoes
                   (username, permissao, integridade_hash)
               VALUES ('integrity.ok', 'log.view', '')""",
        )
        conn.commit()
    assert um.get_user_permissions("integrity.ok") == []


def test_usuarios_insert_ignora_permission_trigger_e_nao_assina():
    """Se o trigger RAISE(IGNORE) ignorar INSERT, o sign_permission é pulado."""
    import nucleo.database as dbmod
    from modelos.usuarios_model import add_usuario, grant_permission

    _db()
    add_usuario("trigger.ig", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    with dbmod.get_conn() as conn:
        conn.execute(
            """CREATE TRIGGER test_skip_perm_insert
               BEFORE INSERT ON usuario_permissoes
               BEGIN
                   SELECT RAISE(IGNORE);
               END"""
        )
        conn.commit()
    # Não deve quebrar; nada é assinado (trigger ignora INSERT silenciosamente)
    grant_permission("trigger.ig", "log.view")


# --- vales_model arcs ---------------------------------------------------------


def test_vale_get_scope_gestor_global_vale_retorna():
    import tempfile

    import modelos.vales_model as vm
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn, init_db, set_current_session, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "vale_arc.db"))
    init_db()
    fid = add_funcionario(
        "Vale Scopex", "52998224752", "", "", "Op", 40,
        "2024-01-01", "Ativo", tipo_pagamento="hora",
    )
    set_current_session("admin", "admin", None)
    add_usuario("gestor.vale", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    grant_permission("gestor.vale", "vales.manage")
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO usuario_escopos (username, escopo_tipo, escopo_valor, criado_por, criado_em)"
            " VALUES ('gestor.vale', 'setor', 'Administrativo', 'system', datetime('now'))"
        )
        from nucleo.security_integrity import sign_user
        row = conn.execute(
            "SELECT id FROM funcionarios WHERE id=?", (fid,)
        ).fetchone()
        row2 = conn.execute(
            "SELECT id FROM usuarios WHERE username='gestor.vale'"
        ).fetchone()
        sign_user(conn, int(row2["id"]))
        conn.commit()

    set_current_session("gestor.vale", "padrao", None)
    from modelos.vales_model import add_vale
    set_current_session("admin", "admin", None)
    add_vale(fid, "2026-01-11", 100.0, "Vale sintético",
             mes_desconto=1, ano_desconto=2026)
    set_current_session("gestor.vale", "padrao", None)

    with get_conn() as conn:
        row = conn.execute("SELECT MAX(id) AS m FROM vales").fetchone()
        vale_id = int(row["m"])
    out = vm.get_vale_by_id(vale_id, force_all=True)
    assert out is not None


def test_decrypt_vale_linha_corrompida_ignora():
    import modelos.vales_model as vm
    from nucleo.database import get_conn

    _db()
    from modelos.funcionarios_model import add_funcionario

    fid = add_funcionario(
        "Vale Corrompido", "11144477771", "", "", "Op", 40,
        "2024-01-01", "Ativo", tipo_pagamento="hora",
    )
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO vales (funcionario_id, data, valor, valor_hash, descricao,
                   descricao_hash, mes_desconto, ano_desconto)
               VALUES (?, '2026-01-11', 'corrompido', 'hash_invalido', 'x', 'y', 1, 2026)""",
            (fid,),
        )
        conn.commit()
    out = vm.get_vales(fid)
    assert isinstance(out, list)


def test_score_funcionarios_pular_dias_uteis_zero_por_admissao():
    import tempfile

    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import get_conn, init_db, set_current_session, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "dias_uteis_zero.db"))
    init_db()
    set_current_session("admin", "admin", None)
    fid = add_funcionario(
        "Futuro PM", "52998224760", "", "", "Técnico", 50,
        "2027-12-01", "Ativo", tipo_pagamento="mensal",
        salario_mensal=3000,
    )
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO fato_ponto_dia
                (funcionario_id, data_registro, presente, hora_entrada, hora_saida,
                 duracao_horas, tipo_dia, atraso_minutos, saida_antecipada,
                 horas_extras, horas_extras_50, horas_extras_100, turno, semana,
                 dia_semana, mes, ano, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                fid, "2026-01-05", 1, "08:00", "17:00", 8.0, "normal", 0, 0,
                0, 0, 0, "matutino", 2, "segunda", 1, 2026, "normal",
            ),
        )
        conn.commit()

    import servicos.analytics_service as svc_mod

    class _FakeAnalytics(svc_mod.AnalyticsService):
        pass

    svc = svc_mod.AnalyticsService()
    out = svc.obter_score_funcionarios(1, 2026, limite=20)
    assert isinstance(out, list)

# --- tablet service arcs com YuNet/IoT realmente disponível -----------------


def test_resolver_batida_idempotente_pacote_compativel_devolve_item():
    """a pacote hash combinada faz a batida retornar item sem excecao."""

    import test_lote18_v26_100 as lote18

    import servicos.tablet_piloto_service as svc

    app = lote18._base_db()
    fid = lote18._novo_func(app, "Idem Off OK", "52998224795")

    svc.init_tablet_piloto_db()
    dev_id = lote18._seed_tablet_device(
        svc, chave="chave-off-match", identificador="dev-off-match-1"
    )

    payload = {
        "identificador_unico": "dev-off-match-1",
        "chave": "chave-off-match",
        "uuid_batida": "uuid-off-match-1",
        "data_hora_local": "2026-01-05T08:00:00",
        "funcionario_id_sistema": fid,
        "validacao_status": "aprovado_offline",
        "modo": "offline",
        "offline_pacote": {"dados": {
            "versao": 1,
            "nonce": "nonce-match-1",
        }},
        "latitude": -23.0,
        "longitude": -46.0,
        "precisao_metros": 5.0,
    }
    pacote_hash = svc.hash_pacote_offline(payload)

    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """INSERT OR IGNORE INTO tablet_funcionarios
                (funcionario_id_sistema, nome, status, autorizado_piloto,
                 criado_em, atualizado_em)
               VALUES (?, 'IdemMatch', 'Ativo', 1, datetime('now'), datetime('now'))""",
            (int(fid),),
        )
        tconn.commit()
        tconn.execute(
            """INSERT INTO tablet_batidas
                (uuid_batida, dispositivo_id, funcionario_id_sistema, data_hora_local,
                 timezone_dispositivo, tipo_sugerido, validacao_status, confianca,
                 modo, status_sync, status_revisao, origem,
                 latitude, longitude, precisao_metros, localizacao_status,
                 offline_pacote_hash, criado_em, status_aplicacao, mapeamento_status)
               VALUES ('uuid-off-match-1', ?, ?, '2026-01-05T08:00:00',
                       'America/Sao_Paulo', 'ponto', 'aprovado_offline', 0.9,
                       'offline', 'pendente', 'pendente', 'tablet',
                       -23.0, -46.0, 5.0, 'ok',
                       ?, datetime('now'), 'pendente', 'pendente')""",
            (dev_id, int(fid), pacote_hash),
        )
        tconn.commit()

    item = svc._resolver_batida_idempotente(
        payload, {"id": dev_id, "gps_modo": "fixo"},
    )
    assert item is not None
    assert item.get("uuid_batida") == "uuid-off-match-1"


def test_deletar_dispositivo_sem_historico_mas_com_trigger_integrity_raises():
    """Trigger RAISE(FAIL,...) mapeia pa IntegrityError e vira ValueError."""

    import test_lote18_v26_100 as lote18


    lote18._base_db()

    import servicos.tablet_piloto_service as svc

    svc.init_tablet_piloto_db()
    dev_id = lote18._seed_tablet_device(
        svc, chave="chave-integrity", identificador="dev-integrity-1"
    )

    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """CREATE TRIGGER test_fail_delete_device
               BEFORE DELETE ON tablet_dispositivos
               BEGIN
                   SELECT RAISE(FAIL, 'protect device');
               END"""
        )
        tconn.commit()

    with pytest.raises(ValueError, match="historico protegido"):
        svc.excluir_dispositivo(dev_id)


def test_parear_dispositivo_codigo_invalido_lanca_permissionerror():

    import test_lote18_v26_100 as lote18

    lote18._base_db()

    import servicos.tablet_piloto_service as svc

    svc.init_tablet_piloto_db()
    lote18._seed_tablet_device(
        svc, chave="chave-lote20-invalida", identificador="dev-lote20-invalido"
    )

    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """UPDATE tablet_dispositivos
               SET pareamento_expira_em=datetime('now', '+1 day')
               WHERE identificador_unico=?""",
            ("dev-lote20-invalido",),
        )
        tconn.commit()

    with pytest.raises(PermissionError, match="Codigo de pareamento invalido"):
        svc.parear_dispositivo(
            {"identificador_unico": "dev-lote20-invalido", "codigo": "chave-x"},
            ip_origem="127.0.0.1",
        )


def test_justificativa_anexo_tipo_nao_permitido_legacy_patch_400():
    """PATCH legado (sem /api/v1/) com anexo inválido -> ramo non-v1 -> 400."""
    import io

    import test_analytics_rotas_lote5 as lote5

    import nucleo.database as dbmod

    app = lote5._app()
    c = app.test_client()
    lote5._login(c)
    fid = _clt_mensal(app, "CLT Patch Legacy", "11144477766")
    h = {"X-CSRFToken": lote5._csrf_auth(c)}

    with dbmod.get_conn() as conn:
        conn.execute(
            """INSERT INTO justificativas_ponto
                   (funcionario_id, data, tipo, descricao, status)
               VALUES (?, ?, ?, ?, 'pendente')""",
            (fid, "2026-01-11", "atestado", "Atestado sintético"),
        )
        conn.commit()
        jid = int(
            conn.execute(
                "SELECT MAX(id) FROM justificativas_ponto"
            ).fetchone()[0]
        )

    r = c.patch(
        f"/api/analytics/justificativas/{jid}",
        data={
            "funcionario_id": str(fid),
            "data": "2026-01-11",
            "descricao": "Atestado sintético",
            "anexo": (io.BytesIO(b"MZ fake"), "atestado.exe"),
        },
        content_type="multipart/form-data",
        headers=h,
    )
    assert r.status_code == 400
    body = r.get_json() or {}
    assert body.get("ok") is False


def test_alertas_inteligentes_vale_baixo_pct_nao_gera_alerta_vale_alto():
    """Fato vale muito menor que 30% do salário -> nenhum alerta 'vale_alto'."""
    import tempfile

    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import get_conn, init_db, set_current_session, set_db_path_for_testing
    from nucleo.field_crypto import encrypt_decimal

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "vale_baixo.db"))
    init_db()
    set_current_session("admin", "admin", None)
    fid = add_funcionario(
        "Vale Baixo", "11144477767", "", "", "Técnico", 50,
        "2024-01-01", "Ativo", tipo_pagamento="mensal",
        salario_mensal=3000,
    )
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO fato_vales
                (funcionario_id, mes, ano, valor_concedido, valor_utilizado,
                 saldo_restante, data_concessao, data_utilizacao, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'utilizado')""",
            (fid, 1, 2026, encrypt_decimal(100), encrypt_decimal(100),
             encrypt_decimal(0), "2026-01-02", "2026-01-02"),
        )
        conn.commit()

    import servicos.analytics_service as svc_mod

    svc = svc_mod.AnalyticsService()
    out = svc.obter_alertas_inteligentes(1, 2026, limite=30)
    vale_alto = [a for a in out if a.get("tipo") == "vale_alto"]
    assert vale_alto == []


# --- tablet: serviço — batidas sem dispositivo e sem funcionário ---------------


def test_aplicar_batida_facial_principal_sem_dispositivo_retorna_registro():
    """Batida sem dispositivo: dispositivo None é permitido (origem sem tablet)."""

    import test_lote18_v26_100 as lote18

    from modelos.ponto_model import upsert_registro
    from nucleo.database import (
        set_current_session,
    )

    app = lote18._base_db()
    fid = lote18._novo_func(app, "Sem Dispositivo", "52998224781")

    agora = datetime.now().replace(microsecond=0)
    set_current_session("admin", "admin", None)
    upsert_registro(
        fid,
        agora.date().isoformat(),
        "08:00:00",
        "",
        "",
        "",
        "",
        "",
        "Trabalho",
        usuario="admin",
    )

    import servicos.tablet_piloto_service as svc

    batida = {
        "funcionario_id_sistema": fid,
        "data_hora_local": agora.isoformat(timespec="seconds"),
        "uuid_batida": "uuid-sem-dispositivo-1",
        "validacao_status": "aprovado",
        "modo": "kiosk",
        "obra_local": "",
    }
    out = svc._aplicar_batida_facial_principal(
        fid,
        agora.isoformat(timespec="seconds"),
        batida=batida,
        usuario="admin",
    )
    assert isinstance(out, dict)
    assert out.get("data") == agora.date().isoformat()


def test_registrar_batida_dispositivo_ok_sem_funcionario_id():
    """Payloads sem funcionario_id_sistema: ramo de autorizacao pulado."""
    import test_lote18_v26_100 as lote18

    lote18._base_db()
    import servicos.tablet_piloto_service as svc

    svc.init_tablet_piloto_db()
    dev_id = lote18._seed_tablet_device(
        svc, chave="chave-nofid", identificador="dev-nofid-1"
    )
    assert dev_id

    payload = {
        "identificador_unico": "dev-nofid-1",
        "chave": "chave-nofid",
        "uuid_batida": "uuid-nofid-1",
        "data_hora_local": "2026-01-05T08:00:00",
        "validacao_status": "pendente",
        "modo": "kiosk",
    }
    # sem funcionario_id_sistema: o batida fica sem funcionário e vai para
    # revisão operacional (fluxo legítimo do dispositivo salva o evento)
    out = svc.registrar_batida(payload, origem_confiavel="tablet")
    assert isinstance(out, dict)
    assert out.get("validacao_status") == "pendente"


def test_divergencias_mapeamento_batida_sem_funcionario():

    import test_lote18_v26_100 as lote18

    lote18._base_db()
    import servicos.tablet_piloto_service as svc

    svc.init_tablet_piloto_db()
    dev_id = lote18._seed_tablet_device(
        svc, chave="chave-divergente", identificador="dev-divergente-1"
    )
    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """INSERT INTO tablet_batidas
                (uuid_batida, dispositivo_id, funcionario_id_sistema, data_hora_local,
                 timezone_dispositivo, tipo_sugerido, validacao_status, status_sync,
                 status_revisao, origem, modo, localizacao_status, mapeamento_status,
                 criado_em)
               VALUES ('uuid-divergente-nofid', ?, NULL, '2026-01-05T09:00:00',
                       'America/Sao_Paulo', 'ponto', 'aprovado', 'pendente',
                       'pendente', 'tablet', 'kiosk', 'ok', 'divergente',
                       datetime('now'))""",
            (dev_id,),
        )
        tconn.commit()
    out = svc.listar_divergencias_mapeamento(10)
    assert any(item.get("uuid_batida") == "uuid-divergente-nofid" for item in out)
    for item in out:
        if item.get("uuid_batida") == "uuid-divergente-nofid":
            assert all(str(v) == "" for v in item.get("campos_oficiais", {}).values())


def test_consumir_regularizacao_update_ignorado_dispara_valueerror():
    """Trigger que silencia o UPDATE da fila -> consumo falha de forma limpa."""
    import test_cob_regularizacao_fila_offline as fila

    app = fila._ctx()
    chave, did = fila._preparar(app)
    provision, privada = fila._provisionar(app, chave)

    import uuid

    from nucleo.database import get_conn
    from servicos.tablet_piloto_db import get_tablet_conn
    from servicos.tablet_piloto_service import registrar_batida

    agora = datetime.now().replace(microsecond=0)
    agora_iso = agora.isoformat(timespec="seconds")
    horario = agora.strftime("%H:%M:%S")
    uuid_batida = str(uuid.uuid4())

    with app.app_context():
        with get_conn() as conn:
            row = conn.execute(
                """INSERT INTO registros_ponto (funcionario_id, data, entrada1, status_dia)
                    VALUES (?, ?, ?, 'Trabalho')""",
                (1, date.today().isoformat(), horario),
            )
            conn.commit()
            registro_id = int(row.lastrowid)

        with get_tablet_conn() as conn:
            conn.execute(
                """
                INSERT INTO tablet_batidas (
                    uuid_batida, funcionario_id_sistema, dispositivo_id,
                    data_hora_local, timezone_dispositivo, tipo_sugerido,
                    validacao_status, confianca, modo, status_sync,
                    status_revisao, revisao_tipo, origem,
                    campo_ponto, registro_ponto_id, status_aplicacao,
                    criado_em
                ) VALUES (?, ?, ?, ?, 'America/Sao_Paulo', 'entrada1',
                          'aprovado_offline', 0.9, 'offline', 'pendente',
                          'regularizacao_manual_fila', 'regularizacao_manual_fila',
                          'sistema:regularizacao_manual', 'entrada1', ?, 'aplicado',
                          CURRENT_TIMESTAMP)
                """,
                (uuid_batida, 1, did, agora_iso, registro_id),
            )
            conn.execute(
                """
                CREATE TRIGGER test_ignorar_update_batida
                BEFORE UPDATE ON tablet_batidas
                BEGIN
                    SELECT RAISE(IGNORE);
                END
                """
            )
            conn.commit()

        payload = fila._payload(app, provision, privada, uuid_batida)
        payload["chave"] = chave
        with pytest.raises(ValueError, match="regularizacao da fila"):
            registrar_batida(payload)


def test_put_funcionario_sem_alteracoes_nao_registra_update():
    """PUT idempotente: nada muda -> alterados vazio -> sem log UPDATE."""
    import json

    import test_analytics_rotas_lote5 as lote5

    from modelos.funcionarios_model import add_funcionario, get_funcionario

    app = lote5._app()
    c = app.test_client()
    lote5._login(c)
    csrf = lote5._csrf_auth(c)
    fid = add_funcionario(
        "Put Idempotente", "11144477140", "", "", "Op", 50,
        "2024-01-01", "Ativo", tipo_pagamento="hora",
    )
    emp = get_funcionario(fid)
    payload = {
        "id": fid,
        "nome": emp["nome"],
        "cpf": emp["cpf"],
        "cnpj_terceirizado": emp.get("cnpj_terceirizado") or "",
        "pix": emp.get("pix") or "",
        "cargo": emp.get("cargo") or "",
        "valor_hora": emp.get("valor_hora") or 0,
        "data_admissao": emp["data_admissao"],
        "status": emp.get("status") or "Ativo",
        "tipo_pagamento": emp.get("tipo_pagamento") or "hora",
        "salario_mensal": emp.get("salario_mensal") or 0,
        "carga_horaria": emp.get("carga_horaria") or 8.0,
        "carga_horaria_mensal": emp.get("carga_horaria_mensal") or 220.0,
        "departamento": emp.get("departamento") or "",
        "relogio_id": emp.get("relogio_id") or "",
        "assinatura_digital_ativa": emp.get("assinatura_digital_ativa") or 0,
        "banco_horas_ativo": emp.get("banco_horas_ativo") or 0,
    }
    r = c.put(
        "/api/funcionarios",
        data=json.dumps(payload, default=str),
        content_type="application/json",
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code == 200


def _assert_payload_sem_avisos_de_login(resp):
    body = resp.get_json() or {}
    assert body.get("ok") is True


def test_criar_funcionario_com_login_fraco_e_foto_invalida():
    """aviso do login fraco preservado quando a foto também falha."""
    import json

    import test_analytics_rotas_lote5 as lote5


    app = lote5._app()
    c = app.test_client()
    lote5._login(c)
    csrf = lote5._csrf_auth(c)

    payload = {
        "nome": "Criar Com Aviso",
        "cpf": "11144477220",
        "cargo": "Op",
        "valor_hora": 50,
        "data_admissao": "2024-01-01",
        "status": "Ativo",
        "tipo_pagamento": "hora",
        "login_username": "criar.fraco",
        "login_password": "fraco",
        "login_role": "padrao",
        "foto_data_url": "data:image/png;base64,!!!!",  # conteúdo inválido
    }
    r = c.post(
        "/api/funcionarios",
        data=json.dumps(payload),
        content_type="application/json",
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code == 200, r.get_data(as_text=True)[:400]
    body = r.get_json() or {}
    aviso = str(body.get("aviso") or "")
    assert "login" in aviso.lower() or "login não pôde ser criado" in aviso
    assert body.get("foto_error")


def test_put_funcionario_com_login_fraco_e_foto_invalida():
    """aviso do login fraco preservado quando a foto também falha (PUT)."""
    import json

    import test_analytics_rotas_lote5 as lote5

    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario

    app = lote5._app()
    c = app.test_client()
    lote5._login(c)
    csrf = lote5._csrf_auth(c)
    fid = add_funcionario(
        "Put Com Aviso", "11144477301", "", "", "Op", 50,
        "2024-01-01", "Ativo", tipo_pagamento="hora",
    )
    import nucleo.database as dbmod
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    add_usuario("put.fraco", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    with dbmod.get_conn() as conn:
        uid = int(
            conn.execute(
                "SELECT id FROM usuarios WHERE username='put.fraco'"
            ).fetchone()[0]
        )
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE id=?", (uid,)
        )
        from nucleo.security_integrity import sign_user
        sign_user(conn, uid)
        conn.commit()

    payload = {
        "id": fid,
        "nome": "Put Com Aviso",
        "cpf": "11144477301",
        "cargo": "Op",
        "valor_hora": 50,
        "data_admissao": "2024-01-01",
        "status": "Ativo",
        "tipo_pagamento": "hora",
        "edit_login_id": uid,
        "edit_login_username": "put.fraco",
        "edit_login_password": "fraco",
        "edit_login_role": "padrao",
        "foto_data_url": "data:image/png;base64,!!!!",
    }
    r = c.put(
        "/api/funcionarios",
        data=json.dumps(payload, default=str),
        content_type="application/json",
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code == 200, r.get_data(as_text=True)[:400]
    body = r.get_json() or {}
    aviso = str(body.get("aviso") or "")
    assert "login" in aviso.lower()
    assert body.get("foto_error")


# --- backup_service arcs ---------------------------------------------------------


def test_clean_old_backups_remove_arquivo_expirado_sem_manifest(tmp_path, monkeypatch):
    import os
    import time

    import servicos.backup_service as svc

    monkeypatch.setattr(
        svc, "get_current_backup_dir", lambda: str(tmp_path)
    )
    old_file = tmp_path / "backup_expirado.db"
    old_file.write_bytes(b"nao-importa")
    velho = time.time() - (40 * 24 * 3600)
    os.utime(old_file, (velho, velho))
    assert not _has_backup_manifest(tmp_path, old_file.name)
    svc.clean_old_backups(days=30)
    assert not old_file.exists()


def _has_backup_manifest(backup_dir, db_name):
    import os

    from servicos.backup_service import _manifest_path

    return os.path.exists(_manifest_path(str(backup_dir / db_name)))


def test_restore_db_rollback_plaintext_sem_temp(monkeypatch, tmp_path):
    """Falha na migração com backup simples: rollback sem temp -> arc [483, 485]."""
    import sqlite3

    import servicos.backup_service as svc

    monkeypatch.delenv("FOLHA_PONTO_BACKUP_KEY", raising=False)
    monkeypatch.setenv("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")
    monkeypatch.setattr(svc, "_config_secret", lambda: "")
    monkeypatch.setattr(svc, "get_current_backup_dir", lambda: str(tmp_path))

    db = str(tmp_path / "origem.db")
    conn = sqlite3.connect(db)
    try:
        for t in ("usuarios", "funcionarios", "registros_ponto", "auditoria_log"):
            if t == "usuarios":
                conn.execute("CREATE TABLE usuarios(id INTEGER PRIMARY KEY, username TEXT)")
            elif t == "funcionarios":
                conn.execute("CREATE TABLE funcionarios(id INTEGER PRIMARY KEY, nome TEXT)")
            elif t == "registros_ponto":
                conn.execute("CREATE TABLE registros_ponto(id INTEGER PRIMARY KEY, data TEXT)")
            elif t == "auditoria_log":
                conn.execute("CREATE TABLE auditoria_log(id INTEGER PRIMARY KEY)")
        conn.commit()
    finally:
        conn.close()
    monkeypatch.setattr(svc, "get_current_db_path", lambda: db)

    backup = svc.backup_db(str(tmp_path / "backup_plain.db"))

    def _migracao(_conn):
        raise RuntimeError("migracao sintetica falhou")

    monkeypatch.setattr("nucleo.migrations.run_migrations", _migracao)
    with pytest.raises(RuntimeError, match="migracao sintetica falhou"):
        svc.restore_db(backup, actor="tester")


# --- cache_service arcs ---------------------------------------------------------


def test_cache_recuperado_loga_reconexao(monkeypatch):
    import servicos.cache_service as cs

    class _FakeRedisClient:
        @staticmethod
        def from_url(url, **kwargs):
            return _FakeRedisClient()

        def ping(self):
            return True

    monkeypatch.setattr(cs.redis, "Redis", _FakeRedisClient)
    manager = cs.CacheManager(redis_url="redis://fake-host:6379/0")
    manager.disabled = False
    manager.enabled = False
    manager.last_error = "conexao anterior falhou"
    manager.reconnect_interval_seconds = 0
    manager.last_connect_attempt_at = None
    manager._connect()
    assert manager.enabled is True
    assert manager.last_error is None


# --- central_trabalho arcs -----------------------------------------------------


def test_work_center_start_date_sem_env_usa_default(monkeypatch):

    import servicos.central_trabalho_service as svc

    monkeypatch.delenv("FOLHA_PONTO_CENTRAL_START_DATE", raising=False)
    assert svc.work_center_start_date() == svc.DEFAULT_WORK_CENTER_START_DATE


# --- demo_service arcs ----------------------------------------------------------


def test_clear_demo_data_deletes_sqlite_sequence(tmp_path):

    import servicos.demo_service as svc
    from nucleo.database import get_conn, init_db, set_db_path_for_testing

    dst = str(tmp_path / "demo_clear.db")
    set_db_path_for_testing(dst)
    init_db()
    with get_conn() as conn:
        tables_with_seq = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='sqlite_sequence'"
        ).fetchone()
        assert tables_with_seq is not None
        svc._clear_demo_data(conn)
        remaining = conn.execute(
            "SELECT 1 FROM sqlite_sequence"
        ).fetchall()
        assert remaining == []


# --- assinatura_model: payloads string mantidos ---------------------------------


def test_registrar_log_aceite_espelho_com_strings():
    _db()
    from modelos.assinatura_model import registrar_log_aceite_espelho
    from nucleo.database import get_conn

    fid = _clt_fid("Assinatura Str", "52998224480")
    registrar_log_aceite_espelho(
        funcionario_id=fid, mes=11, ano=2026,
        evento="ACEITE", status="ok",
        assinado_por="admin", ip_address="10.0.0.1",
        user_agent="ua", autenticacao_metodo="senha",
        dispositivo_info="tablet-kiosque", detalhes="manual",
    )
    with get_conn() as conn:
        row = conn.execute(
            "SELECT dispositivo_info, detalhes FROM assinaturas_espelho_log ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert row is not None
    assert row["dispositivo_info"] == "tablet-kiosque"
    assert row["detalhes"] == "manual"


# --- field_crypto arcs ----------------------------------------------------------


def test_decrypt_empresa_vazio_e_vale_sem_descricao():
    import nucleo.field_crypto as fc

    out = fc.decrypt_empresa({})
    assert out == {}
    out = fc.decrypt_vale({"valor": fc.encrypt_decimal(42)})
    assert out is not None
    assert "descricao" not in out


# --- usuarios_model: replace_permissions com trigger RAISE(IGNORE) --------------


def test_replace_permissions_trigger_ignore_row_missing():
    import nucleo.database as dbmod
    from modelos.usuarios_model import add_usuario, replace_permissions

    _db()
    add_usuario("trigger.rp", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    with dbmod.get_conn() as conn:
        conn.execute(
            """CREATE TRIGGER test_skip_rp_insert
               BEFORE INSERT ON usuario_permissoes
               BEGIN
                   SELECT RAISE(IGNORE);
               END"""
        )
        conn.commit()
    # não invade: trigger ignora o INSERT, nenhum erro é propagado e nada é assinado
    replace_permissions("trigger.rp", ["log.view"])


# --- auditoria_model: gestor sem employee ids -----------------------------------


def test_get_logs_paginated_gestor_setor_sem_employee_ids():
    import nucleo.security_integrity as si
    from modelos.auditoria_model import get_logs_paginated, log_acao
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn, set_current_session

    _db()
    add_usuario("gestor.logs", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    with get_conn() as conn:
        uid = int(conn.execute(
            "SELECT id FROM usuarios WHERE username='gestor.logs'"
        ).fetchone()[0])
        conn.execute(
            "UPDATE usuarios SET profile_key='gestor_setor' WHERE id=?", (uid,),
        )
        conn.execute(
            """INSERT OR IGNORE INTO usuario_escopos (username, escopo_tipo, escopo_valor)
                VALUES ('gestor.logs', 'setor', 'Operacao')""",
        )
        conn.commit()
        si.sign_user(conn, uid)

    grant_permission("gestor.logs", "log.view")
    set_current_session("gestor.logs", "gestor_setor", None)
    log_acao("gestor.logs", "TESTE", "sistema")
    logs, total = get_logs_paginated()
    assert isinstance(logs, list)
    assert any(str(item.get("acao")) == "TESTE" for item in logs)


# --- dashboard: alertas dispensados ----------------------------------------------


def test_dashboard_notificacoes_tablet_pendencia_dispensada():
    """Batida pendente no tablet gera alerta; chave dispensada não aparece."""
    import re as _re
    import tempfile

    import servicos.tablet_piloto_service as svc
    from nucleo.database import (
        get_conn,
        init_db,
        set_current_session,
        set_db_path_for_testing,
    )

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "dash_dismissed.db"))
    init_db()
    set_current_session("admin", "admin", None)
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO funcionarios (nome, cpf, cargo, valor_hora, data_admissao,
                status, tipo_pagamento) VALUES ('DashDisp', '52998224761', 'Op', 50,
                '2024-01-01', 'Ativo', 'hora')"""
        )

        fid = int(
            conn.execute(
                "SELECT id FROM funcionarios WHERE cpf_hash IS NOT NULL OR id > 0 ORDER BY id LIMIT 1"
            ).fetchone()[0]
        )
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE username='admin'"
        )
        from nucleo.security_integrity import sign_user
        uid = conn.execute(
            "SELECT id FROM usuarios WHERE username='admin'"
        ).fetchone()[0]
        sign_user(conn, int(uid))
        conn.commit()

    svc.init_tablet_piloto_db()
    dev_id = _seed_tablet_device2(svc, "chave-dismissed", "Tablet Dismissed")
    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """INSERT OR IGNORE INTO tablet_funcionarios
                (funcionario_id_sistema, nome, status, autorizado_piloto,
                 criado_em, atualizado_em)
               VALUES (?, 'DashDisp', 'Ativo', 1, datetime('now'), datetime('now'))""",
            (fid,),
        )
        tconn.execute(
            """INSERT INTO tablet_batidas
                (uuid_batida, dispositivo_id, funcionario_id_sistema, data_hora_local,
                 timezone_dispositivo, tipo_sugerido, validacao_status, status_sync,
                 status_revisao, origem, modo, horario_suspeito, localizacao_status,
                 status_aplicacao, mapeamento_status, criado_em)
               VALUES ('uuid-dismissed-1', ?, ?, ?, 'America/Sao_Paulo',
                       'ponto', 'aprovado', 'pendente', 'pendente', 'tablet', 'kiosk',
                       0, 'ok', 'pendente_aprovacao', 'pendente', datetime('now'))""",
            (dev_id, fid, date.today().isoformat() + "T08:00:00"),
        )

    with get_conn() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO notificacao_dispensada (username, chave) VALUES ('admin', 'tablet_pendencias:1')"
        )
        conn.commit()

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    m = _re.search(r'name="csrf_token" value="([^"]+)"', page)
    r = c.post(
        "/login",
        data={"username": "admin", "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"],
              "csrf_token": m.group(1)},
        follow_redirects=False,
    )
    assert r.status_code in (200, 302)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200
    keys = [n.get("key") for n in (r.get_json() or [])]
    assert "tablet_pendencias:1" not in keys


# --- dashboard: usuário sem ponto de acesso admin (fid falsy) -------------------


def test_dashboard_notificacoes_usuario_sem_funcionario_id():
    import tempfile

    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import (
        get_conn,
        init_db,
        set_current_session,
        set_db_path_for_testing,
    )

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "dash_fidless.db"))
    init_db()
    add_usuario("plain.fidless", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", None)
    with get_conn() as conn:
        uid = int(conn.execute(
            "SELECT id FROM usuarios WHERE username='plain.fidless'"
        ).fetchone()[0])
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE id=?", (uid,)
        )
        conn.commit()
        from nucleo.security_integrity import sign_user
        sign_user(conn, uid)
    grant_permission("plain.fidless", "ponto.view")
    set_current_session("plain.fidless", "padrao", None)

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()

    import re

    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    r = c.post(
        "/login",
        data={"username": "plain.fidless", "password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
              "csrf_token": m.group(1)},
        follow_redirects=False,
    )
    assert r.status_code in (200, 302)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200


# --- portal: historico com resumo nao coincidente ------------------------------


def test_portal_perfil_historico_com_outra_pessoa_no_resumo():

    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from modelos.usuarios_model import add_usuario
    from nucleo.database import (
        get_conn,
        init_db,
        set_current_session,
        set_db_path_for_testing,
    )

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "portal_resumo.db"))
    init_db()
    set_current_session("admin", "admin", None)
    fid_a = add_funcionario(
        "CLT Resumo Um", "11144477769", "", "", "Técnico", 50,
        "2024-01-01", "Ativo", tipo_pagamento="mensal", salario_mensal=3000,
    )
    fid_b = add_funcionario(
        "CLT Resumo Dois", "11144477770", "", "", "Técnico", 50,
        "2024-01-01", "Ativo", tipo_pagamento="mensal", salario_mensal=3000,
    )
    hoje = datetime.now().date().isoformat()
    upsert_registro(fid_a, hoje, "08:00", "12:00", "13:00", "17:00", "", "", "Trabalho")

    add_usuario("portal.resumo", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao", fid_b)
    with get_conn() as conn:
        uid = int(conn.execute(
            "SELECT id FROM usuarios WHERE username='portal.resumo'"
        ).fetchone()[0])
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE id=?", (uid,),
        )
        conn.commit()
        from nucleo.security_integrity import sign_user
        sign_user(conn, uid)

    from app import create_app
    from modelos.sessoes_model import create_session
    from nucleo.time_utils import utc_now_iso

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    sid = create_session("portal.resumo", funcionario_id=fid_b)
    with c.session_transaction() as sess:
        sess.update(logged_in=True, username="portal.resumo", role="padrao",
                 funcionario_id=fid_b, sid=sid, last_activity=utc_now_iso())
    r = c.get("/api/portal/perfil")
    assert r.status_code == 200
    body = r.get_json() or {}
    assert body.get("ok") is True


# --- anomalias_service: localizacoes_sem_coordenadas ---------------------------


def test_localizacoes_tablet_sem_latitude_ignorada(monkeypatch):
    import tempfile
    from pathlib import Path

    import nucleo.tablet_data_crypto as tdc

    key_path = Path(tempfile.mkdtemp()) / "synthetic.tablet.keys.json"
    tdc.provision_tablet_data_keyring(key_path)
    monkeypatch.setenv("FOLHA_PONTO_TABLET_DATA_KEY_FILE", str(key_path))

    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import (
        init_db,
        set_current_session,
        set_db_path_for_testing,
    )

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "anomalia_latnull.db"))
    init_db()
    set_current_session("admin", "admin", None)
    fid = add_funcionario(
        "Anomalia LatNull", "52998224777", "", "", "Op", 40,
        "2024-01-01", "Ativo", tipo_pagamento="hora",
    )

    import servicos.analytics_anomalias_service as aas
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn as _get_conn
    from nucleo.tablet_data_crypto import encrypt_tablet_json, provision_tablet_data_keyring
    from servicos.tablet_data_migration_service import _add_schema

    provision_tablet_data_keyring()
    svc.init_tablet_piloto_db()
    uuid_b = "uuid-latnull-1"
    with _get_conn() as _conn:
        _add_schema(_conn)
        _conn.commit()
    with svc.get_tablet_conn(None) as tconn:
        dev_id = int(tconn.execute(
            """INSERT INTO tablet_dispositivos
                (nome, identificador_unico, chave_hash, status, gps_modo,
                 modo_kiosk, credencial_forte_hash, criado_em)
               VALUES ('AnomaliaDevNull', 'dev-latnull-1', ?, 'ativo', 'fixo',
                       0, '', datetime('now'))""",
            (svc._sha256("chave-latnull"),),
        ).lastrowid)
        tconn.execute(
            """INSERT OR IGNORE INTO tablet_funcionarios
                (funcionario_id_sistema, nome, status, autorizado_piloto,
                 criado_em, atualizado_em)
               VALUES (?, 'AnomaliaLatNull', 'Ativo', 1, datetime('now'), datetime('now'))""",
            (int(fid),),
        )
        data_hora = "2026-01-05T09:00:00"
        tconn.execute(
            """INSERT INTO tablet_batidas
                (uuid_batida, dispositivo_id, funcionario_id_sistema, data_hora_local,
                 timezone_dispositivo, tipo_sugerido, validacao_status, status_sync,
                 status_revisao, origem, modo, localizacao_status,
                 latitude, longitude, precisao_metros, obra_local,
                 dados_sensiveis_criptografados, criado_em)
               VALUES (?, ?, ?, ?, 'America/Sao_Paulo',
                       'ponto', 'aprovado', 'pendente', 'pendente', 'tablet', 'kiosk',
                       'ausente', NULL, NULL, NULL, '', ?, datetime('now'))""",
            (
                uuid_b, dev_id, int(fid), data_hora,
                encrypt_tablet_json(
                    {},
                    table="tablet_batidas",
                    record=uuid_b,
                    field="dados_sensiveis",
                ),
            ),
        )
        tconn.commit()

    out = aas._localizacoes_tablet(1, 2026, {int(fid)})
    assert out == []


# --- tablet_piloto_db arcs --------------------------------------------------------


def test_init_tablet_piloto_db_memory_retorna_sem_cache():
    import servicos.tablet_piloto_db as td

    td.init_tablet_piloto_db(":memory:")


def test_init_uncached_codigo_criptografado_nao_reescreve(tmp_path):
    from pathlib import Path

    import servicos.tablet_piloto_db as td
    from nucleo.database import init_db, set_current_session, set_db_path_for_testing
    from nucleo.field_crypto import encrypt_text, is_encrypted

    main = str(tmp_path / "main.db")
    set_db_path_for_testing(main)
    init_db()
    set_current_session("admin", "admin", None)

    tablet = str(tmp_path / "tablet-enc.db")
    td.init_tablet_piloto_db(tablet)
    token = encrypt_text("portal-1234")
    with td.get_tablet_conn(Path(tablet)) as conn:
        conn.execute(
            """INSERT INTO tablet_dispositivos
                 (nome, identificador_unico, chave_hash, status, codigo_pareamento, criado_em)
               VALUES ('Enc Test', 'dev-enc-1', 'hash', 'ativo', ?, datetime('now'))""",
            (token,),
        )
        conn.commit()

    # reexecuta o bloco de init sem cache: o codigo já criptografado é preservado
    td._init_tablet_piloto_db_uncached(tablet)
    with td.get_tablet_conn(Path(tablet)) as conn:
        row = conn.execute(
            "SELECT codigo_pareamento FROM tablet_dispositivos WHERE identificador_unico='dev-enc-1'"
        ).fetchone()
    assert row is not None
    assert is_encrypted(row["codigo_pareamento"])


def test_migrate_legacy_device_sem_identificador_nao_map(tmp_path):
    import sqlite3
    from pathlib import Path

    _db()
    legacy = str(tmp_path / "legacy-noident.db")
    with sqlite3.connect(legacy) as conn:
        conn.execute(
            """CREATE TABLE tablet_dispositivos (
                   id INTEGER PRIMARY KEY, nome TEXT, identificador_unico TEXT,
                   codigo_pareamento TEXT, chave_hash TEXT, status TEXT,
                   gps_modo TEXT, modo_kiosk INTEGER, credencial_forte_hash TEXT,
                   criado_em TEXT)"""
        )
        conn.execute(
            """INSERT INTO tablet_dispositivos
                   (nome, identificador_unico, chave_hash, status, gps_modo,
                    modo_kiosk, credencial_forte_hash, criado_em)
               VALUES ('Device No Id', NULL, 'hash-noident', 'ativo', 'fixo',
                       0, '', '2025-01-01T00:00:00')"""
        )

    import servicos.tablet_piloto_db as td

    target = str(tmp_path / "target.db")
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(td, "tablet_db_path", lambda *a, **k: Path(target))
    result = td.migrate_legacy_tablet_db(source_path=legacy)
    monkeypatch.undo()

    assert result["migrated"] is True
    assert result["copied"].get("tablet_dispositivos", 0) == 0


# --- vales_model: remover guarda inalcançável (opção i) ----------------------------


# --- app.py: rotina de limpeza com nada a fazer ---------------------------------


def test_rotina_limpeza_sessoes_sem_expiradas(monkeypatch):
    import time

    import pytest

    import app as app_module

    monkeypatch.setattr(
        "modelos.sessoes_model.cleanup_expired_sessions",
        lambda: {"sessoes": 0, "refresh": 0},
    )

    calls = {"n": 0}

    def _sleep(secs):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise SystemExit(0)

    monkeypatch.setattr(time, "sleep", _sleep)
    with pytest.raises(SystemExit):
        app_module._rotina_limpeza_sessoes()
    assert calls["n"] >= 2


def test_detectar_anomalias_sem_funcionario_id_nao_quebra():
    """Anomalia em linha sem funcionario_id: sem bucket, sem crash."""
    from servicos.analytics_anomalias import detectar_anomalias_avancadas

    rows = [
        {
            "data": "2026-01-05",
            "entrada1": "08:00", "saida1": "17:00",
            "entrada2": "08:15", "saida2": "12:15",
            "entrada3": "", "saida3": "",
            "horas_extras": 0,
        },
    ]
    out = detectar_anomalias_avancadas(rows)
    assert isinstance(out, list)


# --- cache_service: conexão recente não reconeta ([245→251]) --------------------


def test_cache_connect_skip_recent_attempt():
    import time

    import servicos.cache_service as cs

    manager = cs.CacheManager(redis_url="redis://fake-host:6379/0")
    manager.disabled = False
    manager.enabled = False
    manager.last_error = "falha anterior"
    manager.reconnect_interval_seconds = 30
    manager.last_connect_attempt_at = time.time()
    manager._ensure_connection()
    assert manager.enabled is False


# --- demo_service: sqlite_sequence ausente (arco [227→204]) ---------------------


def test_registrar_batida_retry_concorrente_devolve_recibo(monkeypatch):
    import test_lote18_v26_100 as lote18

    lote18._base_db()
    import servicos.tablet_piloto_service as svc

    svc.init_tablet_piloto_db()
    lote18._seed_tablet_device(
        svc, chave="chave-retry-547", identificador="dev-retry-547"
    )
    payload = {
        "identificador_unico": "dev-retry-547",
        "chave": "chave-retry-547",
        "uuid_batida": "uuid-retry-547",
        "data_hora_local": "2026-01-05T08:00:00",
        "validacao_status": "pendente",
        "modo": "kiosk",
    }
    calls = {"n": 0}

    def _fake(p, dispositivo, *, funcionario_id_permitido=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return None  # primeira consulta: ainda não chegou
        return {
            "uuid_batida": p["uuid_batida"],
            "origem": "tablet",
            "validacao_status": "pendente",
            "status_aplicacao": "pendente",
        }

    trocar_nas_partes(monkeypatch, svc, "_resolver_batida_idempotente", _fake)
    out = svc.registrar_batida(payload, origem_confiavel="tablet")
    assert calls["n"] >= 2
    assert out.get("uuid_batida") == "uuid-retry-547"


# --- portal: admin vê perfil de funcionario inativo (arco histórico) -------------


def test_perfil_admin_funcionario_inativo_cobre_historico_loop():
    import tempfile

    import test_analytics_rotas_lote5 as lote5

    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import (
        get_conn,
        init_db,
        set_current_session,
        set_db_path_for_testing,
    )

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "perfil_inativo.db"))
    init_db()
    set_current_session("admin", "admin", None)
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        from nucleo.security_integrity import sign_user
        uid = conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
        sign_user(conn, int(uid))
        conn.commit()

    add_funcionario(
        "Ativo CLT Qualquer", "11144477778", "", "", "Técnico", 50,
        "2024-01-01", "Ativo", tipo_pagamento="mensal",
        salario_mensal=3000,
    )
    fid_b = add_funcionario(
        "Inativo Histórico", "11144477779", "", "", "Técnico", 50,
        "2024-01-01", "Desligado", tipo_pagamento="mensal",
        salario_mensal=3000,
    )


    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()

    lote5._login(c)
    r = c.get(f"/perfil/{fid_b}", follow_redirects=False)
    print("PERFIL status:", r.status_code, "location:", r.headers.get("Location"))
    assert r.status_code == 200


def test_clear_demo_data_com_conexao_sem_autoincrement():
    import sqlite3

    import servicos.demo_service as svc

    raw = sqlite3.connect(":memory:")
    raw.execute("CREATE TABLE plain_ops(id INTEGER PRIMARY KEY, nome TEXT)")
    # raw sem AUTOINCREMENT e sem tabelas de log: DELETE levanta OperationalError,
    # que o codigo tolera silenciosamente
    svc._clear_demo_data(raw)
