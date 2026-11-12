"""JSON válido com strings não finitas não pode contaminar cadastro/Analytics."""

import math

import pytest

from modelos.funcionarios_model import get_funcionario
from nucleo.database import get_conn
from tests.test_cob_cadastros_v1 import _app, _login

FIELDS = ("carga_horaria", "carga_horaria_mensal", "valor_hora", "salario_mensal")


@pytest.fixture
def client_admin():
    app = _app()
    client = app.test_client()
    csrf = _login(client)
    assert csrf
    return client, {"X-CSRFToken": csrf}


def test_criacao_rejeita_valores_nao_finitos_sem_persistencia(client_admin):
    client, headers = client_admin
    with get_conn() as conn:
        employees = conn.execute("SELECT count(*) FROM funcionarios").fetchone()[0]
        outbox = conn.execute("SELECT count(*) FROM dominio_outbox").fetchone()[0]
    for field in FIELDS:
        for value in ("nan", "inf", "-inf"):
            response = client.post("/api/v1/funcionarios", json={"nome": "Pessoa Numerica Sintetica", field: value}, headers=headers)
            assert response.status_code == 400, (field, value, response.get_json())
            assert field in str(response.get_json())
            with get_conn() as conn:
                assert conn.execute("SELECT count(*) FROM funcionarios").fetchone()[0] == employees
                assert conn.execute("SELECT count(*) FROM dominio_outbox").fetchone()[0] == outbox


def test_patch_nao_finito_preserva_dados_e_zero_centavo_continuam_validos(client_admin):
    client, headers = client_admin
    created = client.post("/api/v1/funcionarios", json={"nome": "Pessoa Numerica Sintetica",
                          "valor_hora": 0, "salario_mensal": 0.01, "carga_horaria": 7.25, "carga_horaria_mensal": 180}, headers=headers)
    assert created.status_code == 201, created.get_json()
    fid = created.get_json()["data"]["id"]
    before = get_funcionario(fid, force_all=True)
    assert before["valor_hora"] == 0 and before["salario_mensal"] == 0.01
    with get_conn() as conn:
        outbox = conn.execute("SELECT count(*) FROM dominio_outbox").fetchone()[0]
    for field in FIELDS:
        for value in ("nan", "inf", "-inf"):
            response = client.patch(f"/api/v1/funcionarios/{fid}", json={field: value}, headers=headers)
            assert response.status_code == 400, (field, value, response.get_json())
            assert field in str(response.get_json())
            actual = get_funcionario(fid, force_all=True)
            assert all(actual[key] == before[key] and math.isfinite(actual[key]) for key in FIELDS)
            with get_conn() as conn:
                assert conn.execute("SELECT count(*) FROM dominio_outbox").fetchone()[0] == outbox
