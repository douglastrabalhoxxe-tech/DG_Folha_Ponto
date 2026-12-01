"""Cenario legado/antigos: exports XLS/XLSX, principal, comparar, previsao."""

import os
import re
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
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
        "Ana Export", "11144477735", "", "", "Analista", 50, "2023-01-01", "Ativo",
        tipo_pagamento="mensal",
    )
    for dia in range(1, 32):
        try:
            dd = date(2026, 1, dia)
        except ValueError:
            continue
        if dd.weekday() < 5:
            upsert_registro(
                fid, dd.isoformat(), "08:00", "17:00", "", "", "", "", "Trabalho"
            )
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(
            conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]
        )
        sign_user(conn, uid)
        conn.commit()
    return create_app(
        {"TESTING": True, "ENABLE_RETIRED_API_INTERNAL_ROUTES": True}
    ), fid


def _login(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={
            "username": "admin",
            "password": "TempTest-2026-A9!",
            "csrf_token": m.group(1) if m else "",
        },
    )
    return ""


def test_exports_e_paineis():
    app, fid = _app()
    from servicos.analytics_service import AnalyticsService

    with app.app_context():
        svc = AnalyticsService()
        svc.sincronizar_periodo(1, 2026)

    c = app.test_client()
    _login(c)
    # Status observados no cenario (nao apenas "nao e' 500").
    esperados = {
        f"/api/analytics/export/dossie-funcionario.xls?funcionario_id={fid}&mes=1&ano=2026": 200,
        f"/api/v1/analytics/exports/employee-dossier.xlsx?funcionario_id={fid}&mes=1&ano=2026": 200,
        "/api/analytics/export/estrategico.xls?mes=1&ano=2026": 200,
        "/api/v1/analytics/exports/strategic.xlsx?mes=1&ano=2026": 200,
        "/api/analytics/principal?mes=1&ano=2026": 200,
        "/api/analytics/rh?mes=1&ano=2026": 200,
        # Departamento inexistente no seed: validacao responde 400.
        "/api/analytics/comparar?mes=1&ano=2026&departamento=Administrativo": 400,
        "/api/analytics/previsao?mes=1&ano=2026": 200,
        "/api/analytics/previsao-sazonal?mes=1&ano=2026": 200,
    }
    for p, esperado in esperados.items():
        r = c.get(p)
        assert r.status_code == esperado, (
            f"{p}: esperado {esperado}, obtido {r.status_code}"
        )
