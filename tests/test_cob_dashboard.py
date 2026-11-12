"""Cobertura de rotas/dashboard_rotas.py: notificacoes com dados sinteticos."""

import contextlib
import json
import os
import sys
import tempfile
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app(falta_hoje=False, turno_incompleto=True, com_vale=True, com_fechamento=True):
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Ana Notif", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo"
    )
    hoje = date.today()
    dia_falta = hoje - timedelta(days=1)
    while dia_falta.weekday() >= 5:
        dia_falta -= timedelta(days=1)
    upsert_registro(fid, dia_falta.isoformat(), "", "", "", "", "", "", "Falta")
    if turno_incompleto:
        upsert_registro(
            fid,
            (hoje - timedelta(days=2)).isoformat(),
            "08:00",
            "",
            "",
            "",
            "",
            "",
            "Trabalho",
        )

    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(
            conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
        )
        sign_user(conn, uid)
        conn.commit()

    app = create_app({"TESTING": True})
    if com_vale:
        from modelos.vales_model import add_vale
        from nucleo.database import set_current_session

        with app.app_context():
            set_current_session("admin", "admin", None)
            with contextlib.suppress(Exception):
                add_vale(fid, "2026-01-10", 100.0, "Vale notif")
    if com_fechamento:
        from nucleo.database import get_conn as gc

        with app.app_context(), gc() as conn:
                conn.execute(
                    "UPDATE funcionarios SET assinatura_digital_ativa=1 WHERE id=?",
                    (fid,),
                )
                conn.execute(
                    "INSERT INTO fechamentos_mensais (funcionario_id, mes, ano, valor_liquido, status, atualizado_em) VALUES (?, ?, ?, 0, 'pago', CURRENT_TIMESTAMP)",
                    (fid, hoje.month, hoje.year),
                )
                conn.commit()
    return app, fid



def test_notificacoes_computadas():
    app, fid = _app()
    from _cob_helpers import sessao_admin

    with app.test_request_context("/api/notificacoes"):
        sessao_admin(app)
        resp = app.view_functions["api_notificacoes"]()
        assert resp.status_code == 200
        corpo = json.loads(resp.get_data(as_text=True))
        assert isinstance(corpo, list)


def test_notificacoes_dispensar():
    app, fid = _app()
    from _cob_helpers import sessao_admin

    with app.test_request_context(
        "/api/notificacoes/dispensar",
        method="POST",
        json={"kind": "computed", "key": "falta:sintetica:1", "titulo": "Falta"},
    ):
        sessao_admin(app)
        resp = app.view_functions["api_notificacoes_dispensar"]()
        assert resp[1] == 200 if isinstance(resp, tuple) else resp.status_code == 200

    with app.test_request_context(
        "/api/notificacoes/dispensar",
        method="POST",
        json={"kind": "computed", "key": "", "titulo": "Sem chave"},
    ):
        sessao_admin(app)
        resp = app.view_functions["api_notificacoes_dispensar"]()
        status = resp[1] if isinstance(resp, tuple) else resp.status_code
        assert status == 400


def test_notificacoes_dispensar_alerta():
    app, fid = _app()
    from _cob_helpers import sessao_admin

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

    with app.test_request_context(
        "/api/notificacoes/dispensar",
        method="POST",
        json={"kind": "alert", "alert_id": alerta_id},
    ):
        sessao_admin(app)
        resp = app.view_functions["api_notificacoes_dispensar"]()
        status = resp[1] if isinstance(resp, tuple) else resp.status_code
        assert status == 200

    with app.test_request_context(
        "/api/notificacoes/dispensar",
        method="POST",
        json={"kind": "alert", "alert_id": 0},
    ):
        sessao_admin(app)
        resp = app.view_functions["api_notificacoes_dispensar"]()
        status = resp[1] if isinstance(resp, tuple) else resp.status_code
        assert status == 400
