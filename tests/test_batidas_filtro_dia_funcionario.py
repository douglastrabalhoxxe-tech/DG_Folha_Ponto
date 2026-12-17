"""Filtros de batidas: dia exato, janela relativa e funcionário (dados sintéticos)."""

import os

import pytest

from servicos.tablet_piloto_service import listar_batidas
from tests.test_tablet_privacy_read_contracts import active_db as active_db
from tests.test_tablet_privacy_read_contracts import legacy_db as legacy_db
from tests.test_tablet_privacy_read_contracts import protection_seed as protection_seed

DIA_SEED = "2026-01-05"
OUTRO_DIA = "2026-01-06"


def _resumo(itens):
    return sorted((item["funcionario_id_sistema"], str(item["data_hora_local"])[:10]) for item in itens)


def test_sem_filtro_devolve_as_duas_batidas_sinteticas(active_db):
    itens = listar_batidas()
    assert _resumo(itens) == [(1, DIA_SEED), (2, DIA_SEED)]


def test_filtro_por_dia_exato_devolve_apenas_o_dia(active_db):
    itens = listar_batidas(data=DIA_SEED)
    assert _resumo(itens) == [(1, DIA_SEED), (2, DIA_SEED)]


def test_filtro_por_dia_sem_batidas_nao_altera_estado(active_db):
    antes = _resumo(listar_batidas())
    assert listar_batidas(data=OUTRO_DIA) == []
    assert _resumo(listar_batidas()) == antes


@pytest.mark.parametrize("funcionario_id,esperado", [(1, [(1, DIA_SEED)]), (2, [(2, DIA_SEED)])])
def test_filtro_por_funcionario_devolve_apenas_o_titular(active_db, funcionario_id, esperado):
    assert _resumo(listar_batidas(funcionario_id=funcionario_id)) == esperado


def test_filtro_combinado_dia_e_funcionario(active_db):
    assert _resumo(listar_batidas(data=DIA_SEED, funcionario_id=2)) == [(2, DIA_SEED)]
    assert listar_batidas(data=OUTRO_DIA, funcionario_id=2) == []


def test_funcionario_invalido_nao_filtra_e_nao_gera_erro(active_db):
    # 0 e negativo sao ignorados pela consulta; nao viram condicoes impossiveis.
    assert _resumo(listar_batidas(funcionario_id=0)) == [(1, DIA_SEED), (2, DIA_SEED)]
    assert _resumo(listar_batidas(funcionario_id=-5)) == [(1, DIA_SEED), (2, DIA_SEED)]


def test_data_invalida_e_rejeitada_antes_da_consulta(active_db):
    with pytest.raises(ValueError):
        listar_batidas(data="nao-e-uma-data")


def test_janela_relativa_dias_continua_funcionando(active_db):
    # As batidas semeadas sao antigas; 'dias=1' nao deve trazer nenhuma.
    assert listar_batidas(dias=1) == []
    assert listar_batidas(dias=3650) != []


def test_limite_e_respeitado_com_filtros(active_db):
    itens = listar_batidas(data=DIA_SEED, limit=1)
    assert len(itens) == 1
    assert itens[0]["funcionario_id_sistema"] in (1, 2)


def test_http_pagina_e_api_com_sessao_real(active_db):
    """Rota nova, API filtrada e 400 em data inválida — login HTTP real."""
    import re

    from nucleo.database import get_conn
    from nucleo.security_integrity import sign_user

    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()

    # Ensure CSRF works in tests
    active_db.app.config["WTF_CSRF_SSL_STRICT"] = False

    with active_db.app.test_client() as client:
        login_page = client.get("/login").get_data(as_text=True)
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', login_page)
        assert csrf is not None
        resposta_login = client.post("/login", data={
            "username": "admin",
            "password": os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"],
            "csrf_token": csrf.group(1),
        })
        assert resposta_login.status_code in (200, 302), resposta_login.get_data(as_text=True)[:300]

        pagina = client.get("/batidas")
        assert pagina.status_code == 200, pagina.get_data(as_text=True)[:300]
        html = pagina.get_data(as_text=True)
        assert 'id="filtro-data"' in html and 'id="filtro-funcionario"' in html

        api = client.get("/api/v1/dispositivos/batidas?data=" + DIA_SEED + "&funcionario_id=1")
        assert api.status_code == 200, api.get_data(as_text=True)[:300]
        payload = api.get_json()
        itens = payload.get("batidas") or (payload.get("data") or {}).get("batidas") or []
        assert [item["funcionario_id_sistema"] for item in itens] == [1]

        invalida = client.get("/api/v1/dispositivos/batidas?data=invalida")
        assert invalida.status_code == 400, invalida.get_data(as_text=True)[:300]
