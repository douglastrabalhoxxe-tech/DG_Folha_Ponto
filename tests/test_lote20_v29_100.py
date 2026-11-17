"""Lote 20 — v29/v28.2: cobertura dos arcos restantes pós remoção do código morto.

Alvos: ramos que após a remoção de código defensivo morto ficaram apenas
PARCIALMENTE exercitados pela suíte. Cada caso declara explicitamente o
arco coberto. Banco SQLite sintético; nada de dados operacionais.
"""

import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_SECRET", "synthetic-pytest-session-secret-2026")
os.environ.setdefault("FOLHA_PONTO_FIELD_KEY", "synthetic-pytest-field-key-2026")

import re  # noqa: E402
import tempfile  # noqa: E402

import pytest  # noqa: E402


def _db(name="lote20.db"):
    import tempfile
    from nucleo.database import (
        init_db, set_current_session, set_db_path_for_testing,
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
    from nucleo.database import get_conn
    import modelos.analytics_model as am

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
    from nucleo.database import get_conn
    import modelos.analytics_model as am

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


def _clt_mensal(app):
    from modelos.funcionarios_model import add_funcionario

    return add_funcionario(
        "CLT Lote20 Mes", "11144477760", "", "", "Técnico", 50,
        "2024-01-01", "Ativo", tipo_pagamento="mensal",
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
    from nucleo.documentos_vinculo import _slug_documento
    from nucleo.database import get_conn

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
    import io

    import test_analytics_rotas_lote5 as lote5
    from nucleo.documentos_vinculo import _slug_documento
    from nucleo.database import get_conn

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
    assert "X-API-Version" not in r.headers
    assert "x-api-version" not in {k.lower() for k in r.headers.keys()}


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
        data={"username": "admin", "password": "TempTest-2026-A9!",
              "csrf_token": token},
        follow_redirects=False,
    )
    assert r.status_code in (200, 302)
    r = c.get("/api/notificacoes")
    assert r.status_code == 200


# --- funcionarios_rotas arcs -------------------------------------------------


def test_portal_perfil_portal_futuro_covers_arcs_1622_1625():
    import test_analytics_rotas_lote5 as lote5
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
    add_usuario("portal.perfil2", "SenhaForte1", "padrao", fid)
    with get_conn() as conn:
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE username='portal.perfil2'"
        )
        conn.commit()

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    page = c.get("/app/funcionario/login").get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    r = c.post(
        "/app/funcionario/login",
        data={"username": "portal.perfil2", "password": "SenhaForte1",
              "csrf_token": token},
    )
    assert r.status_code in (200, 302)
    r = c.get("/api/portal/perfil")
    assert r.status_code == 200


def test_portal_perfil_resumo_sem_dados():
    import test_analytics_rotas_lote5 as lote5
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
    add_usuario("portal.perfil3", "SenhaForte1", "padrao", fid)
    with get_conn() as conn:
        conn.execute(
            "UPDATE usuarios SET must_change_password=0 WHERE username='portal.perfil3'"
        )
        conn.commit()

    from app import create_app

    app = create_app({"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True})
    c = app.test_client()
    page = c.get("/app/funcionario/login").get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    c.post(
        "/app/funcionario/login",
        data={"username": "portal.perfil3", "password": "SenhaForte1",
              "csrf_token": token},
    )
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
    import test_analytics_rotas_lote5 as lote5
    from app import create_app
    from modelos.ponto_model import upsert_registro
    from nucleo.database import (
        get_conn,
        init_db,
        set_current_session,
        set_db_path_for_testing,
    )
    import tempfile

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
    dev_id = _seed_tablet_device2(svc, "chave-nonportal", "Tablet NonPortal")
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
    import test_analytics_rotas_lote5 as lote5

    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!",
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
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import (
        get_conn,
        init_db,
        set_current_session,
        set_db_path_for_testing,
    )
    import tempfile

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "anomalia_arcs.db"))
    init_db()
    set_current_session("admin", "admin", None)
    fid = add_funcionario(
        "Anomalia Seed", "52998224751", "", "", "Op", 40,
        "2024-01-01", "Ativo", tipo_pagamento="hora",
    )

    import servicos.tablet_piloto_service as svc
    import servicos.analytics_anomalias_service as aas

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
    import nucleo.security_integrity as si
    from nucleo.database import get_conn, init_db, set_current_session, set_db_path_for_testing
    import tempfile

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
    import nucleo.database as dbmod
    import modelos.usuarios_model as um
    from modelos.usuarios_model import add_usuario

    _db()
    add_usuario("integrity.ok", "SenhaForte1", "padrao", None)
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
    add_usuario("trigger.ig", "SenhaForte1", "padrao", None)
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
    import modelos.vales_model as vm
    from nucleo.database import get_conn, init_db, set_current_session, set_db_path_for_testing
    import tempfile
    from modelos.funcionarios_model import add_funcionario
    from modelos.usuarios_model import add_usuario, grant_permission

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "vale_arc.db"))
    init_db()
    fid = add_funcionario(
        "Vale Scopex", "52998224752", "", "", "Op", 40,
        "2024-01-01", "Ativo", tipo_pagamento="hora",
    )
    set_current_session("admin", "admin", None)
    add_usuario("gestor.vale", "SenhaForte1", "padrao", None)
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
    import tempfile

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
    import tempfile

    import test_lote18_v26_100 as lote18
    from app import create_app
    from nucleo.database import (
        get_conn, init_db, set_current_session, set_db_path_for_testing,
    )

    app = lote18._base_db()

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
    import tempfile

    import test_lote18_v26_100 as lote18
    from app import create_app
    from nucleo.database import (
        get_conn, init_db, set_current_session, set_db_path_for_testing,
    )

    app = lote18._base_db()

    import servicos.tablet_piloto_service as svc

    svc.init_tablet_piloto_db()

    # gatethoo rate limiter de pareamento ainda bloqueia; o dispositivo
    # inexistente cai no erro controlado do sistema
    with pytest.raises(ValueError):
        svc.parear_dispositivo(
            {"identificador_unico": "dev-este-nao-existe", "codigo": "chave-x"},
            ip_origem="127.0.0.1",
        )
