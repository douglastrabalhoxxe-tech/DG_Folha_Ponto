"""Cobertura do banco de horas, dashboard e configuracoes."""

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
    from nucleo.database import get_conn, set_db_path_for_testing
    from nucleo.security_integrity import sign_user
    from tests._model_db import copy_model_to

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    copy_model_to(db)
    set_db_path_for_testing(db)
    fid = add_funcionario("Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo")
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True}), fid


def _login(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={"username": "admin", "password": "TempTest-2026-A9!", "csrf_token": m.group(1) if m else ""},
    )
    for path in ("/funcionarios", "/configuracoes"):
        body = c.get(path).get_data(as_text=True)
        m2 = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m2:
            return m2.group(1)
    return ""


def test_politica_banco_horas():
    app, fid = _app()
    from servicos.banco_horas_service import (
        get_politica_banco_horas,
        save_politica_banco_horas,
    )

    with app.app_context():
        p = get_politica_banco_horas()
        assert isinstance(p, dict)
        s = save_politica_banco_horas(tipo_acordo="individual", validade_meses=6)
        assert isinstance(s, dict)


def test_ajustes_banco_horas():
    app, fid = _app()
    from nucleo.database import set_current_session
    from servicos.banco_horas_service import add_ajuste, calcular_banco_horas, listar_ajustes

    set_current_session("admin", "admin", None)
    with app.app_context():
        r = add_ajuste(
            fid,
            mes=1,
            ano=2026,
            minutos=60,
            descricao="ajuste sintetico",
        )
        assert r is not None
        assert isinstance(listar_ajustes(fid, 1, 2026), list)
        calc = calcular_banco_horas(fid, 1, 2026)
        assert calc is not None
        card = __import__(
            "servicos.banco_horas_service", fromlist=["portal_banco_horas_card"]
        ).portal_banco_horas_card(fid, 1, 2026)
        assert card is None or isinstance(card, dict)


def test_helpers_banco_horas():
    from servicos.banco_horas_service import (
        _add_months,
        _fmt_minutos,
        _iter_months,
        _month_end,
        _month_start,
        _parse_admissao,
    )

    assert isinstance(_fmt_minutos(90), str)
    assert isinstance(_month_end(1, 2026), date)
    assert isinstance(_month_start(1, 2026), date)
    assert isinstance(_add_months(date(2026, 1, 31), 1), date)
    assert _parse_admissao("2026-01-01") is not None
    assert _parse_admissao("invalido") is None
    assert len(list(_iter_months(date(2026, 1, 1), date(2026, 3, 31)))) == 3


def test_dashboard_rotas():
    app, fid = _app()
    c = app.test_client()
    _login(c)
    esperados = {
        "/dashboard": 200,
        "/api/dashboard": 404,             # legada aposentada
        "/dashboard/clima-mes": 200,
        "/api/dashboard/clima-mes": 404,   # legada aposentada
        "/api/notificacoes": 404,          # legada aposentada
    }
    for p, esperado in esperados.items():
        r = c.get(p)
        assert r.status_code == esperado, (
            f"{p}: esperado {esperado}, obtido {r.status_code}"
        )


def test_dashboard_notificacao_dispensar():
    app, fid = _app()
    c = app.test_client()
    csrf = _login(c)
    # /api/notificacoes/dispensar e' legada aposentada do mapa publico (404).
    r = c.post(
        "/api/notificacoes/dispensar",
        json={"chave": "sintetica"},
        headers={"X-CSRFToken": csrf},
    )
    assert r.status_code == 404, (
        f"esperado 404 (aposentada), obtido {r.status_code}"
    )


def test_config_rotas_get_e_mutacoes():
    app, fid = _app()
    c = app.test_client()
    csrf = _login(c)
    h = {"X-CSRFToken": csrf}
    for p in (
        "/api/v1/configuracao",
        "/api/v1/configuracao/empresa",
        "/api/v1/configuracao/jornada",
        "/api/v1/configuracao/feriados/2026",
        "/api/v1/configuracao/backups",
        "/api/v1/configuracao/time-bank-policy",
    ):
        r = c.get(p)
        assert r.status_code == 200, f"{p}: esperado 200, obtido {r.status_code}"

    # Jornada com apenas entrada1: validacao exige os demais campos (400).
    r1 = c.put("/api/v1/configuracao/jornada", json={"entrada1": "08:00"}, headers=h)
    assert r1.status_code == 400, (
        f"PUT jornada incompleta: esperado 400, obtido {r1.status_code}"
    )
    # Caminho de backup valido: aceito (200).
    r2 = c.patch(
        "/api/v1/configuracao/caminhos",
        json={"backup": "/tmp/backup-sintetico"},
        headers=h,
    )
    assert r2.status_code == 200, (
        f"PATCH caminhos valido: esperado 200, obtido {r2.status_code}"
    )
    # Atalhos em formato invalido: validacao responde 400.
    r3 = c.post("/api/v1/configuracao/atalhos", json={"atalhos": []}, headers=h)
    assert r3.status_code == 400, (
        f"POST atalhos invalido: esperado 400, obtido {r3.status_code}"
    )




def test_expiracao_banco_horas():
    from calendar import monthrange
    from datetime import date

    from modelos.ponto_model import upsert_registro

    hoje = date.today()
    # Semeia TODOS os meses desde 24 atrás (janela de lookback) com credito
    # positivo: cada dia util do mes com turno de 08:00-20:00.
    def _subtract_months(base, delta):
        m = base.month - delta
        y = base.year
        while m <= 0:
            m += 12
            y -= 1
        return y, m

    app, fid = _app()
    from nucleo.database import get_conn, set_current_session
    from servicos.banco_horas_service import calcular_banco_horas

    with app.app_context():
        with get_conn() as conn:
            conn.execute(
                "UPDATE funcionarios SET banco_horas_ativo=1 WHERE id=?", (fid,)
            )
            conn.commit()

        set_current_session("admin", "admin", None)
        for delta in range(0, 23):
            ano, mes = _subtract_months(date(hoje.year, hoje.month, 1), delta)
            for dia in range(1, monthrange(ano, mes)[1] + 1):
                dd = date(ano, mes, dia)
                if dd.weekday() >= 5:
                    continue
                upsert_registro(
                    fid,
                    dd.isoformat(),
                    "08:00",
                    "20:00",
                    "",
                    "",
                    "",
                    "",
                    "Trabalho",
                )

        r = calcular_banco_horas(fid, hoje.month, hoje.year)
        assert r.get("ativo") in (True, 1)
        tipos = {e.get("tipo") for e in r.get("extrato", [])}
        assert "expiracao" in tipos
        assert int(r.get("total_expirado_min") or 0) > 0
