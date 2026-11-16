"""Lote 9 — banco_horas_service, ponto_origem_service."""

import os
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db():
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    return d, db


def _add_funcionario(**kwargs):
    from modelos.funcionarios_model import add_funcionario

    base = dict(
        nome="Ana Banco",
        cpf="52998224725",
        cnpj_terc="",
        pix="",
        cargo="Operador",
        valor_hora=50,
        data_admissao="2025-01-01",
        status="Ativo",
        tipo_pagamento="mensal",
        salario_mensal=5000.0,
        carga_horaria_mensal=220,
        carga_horaria=8,
        departamento="Operacao",
    )
    base.update(kwargs)
    return add_funcionario(**base)


def test_parse_admissao_vazia_e_invalida():
    from servicos.banco_horas_service import _parse_admissao

    assert _parse_admissao("") is None
    assert _parse_admissao("99/99/9999") is None
    assert _parse_admissao("2026-13-40") is None
    assert _parse_admissao("2026-05-10") == date(2026, 5, 10)


def test_politica_banco_horas_vazia_sem_registro():
    d, db = _db()
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute("DELETE FROM banco_horas_config")
        conn.commit()

    from servicos.banco_horas_service import get_politica_banco_horas

    p = get_politica_banco_horas()
    assert p["tipo_acordo"] == "individual"
    assert p["validade_meses"] == 6


def _seed_politica(tipo, validade, obs=""):
    d, db = _db()
    from nucleo.database import get_conn

    conn = get_conn()
    conn.execute(
        """INSERT OR REPLACE INTO banco_horas_config
           (id, tipo_acordo, validade_meses, observacao, atualizado_em, atualizado_por)
           VALUES (1, ?, ?, ?, '2026-01-01T00:00:00', 'teste')""",
        (tipo, validade, obs),
    )
    conn.commit()


def test_politica_banco_horas_individual_acima_seis():
    d, db = _db()
    _seed_politica("individual", 8)
    from servicos.banco_horas_service import get_politica_banco_horas

    p = get_politica_banco_horas()
    assert p["validade_meses"] == 8
    assert "acima de 6 meses" in p["alerta_legal"]


def test_politica_banco_horas_coletivo_acima_de_doze():
    d, db = _db()
    _seed_politica("coletivo", 18)
    from servicos.banco_horas_service import get_politica_banco_horas

    p = get_politica_banco_horas()
    assert p["validade_meses"] == 18
    assert "acima de 12 meses" in p["alerta_legal"]


def test_politica_banco_horas_zero_volta_para_padrao():
    d, db = _db()
    _seed_politica("individual", 0)
    from servicos.banco_horas_service import get_politica_banco_horas

    p = get_politica_banco_horas()
    assert p["validade_meses"] == 6


def test_politica_banco_horas_acima_vinte_quatro_cai_no_teto():
    d, db = _db()
    _seed_politica("coletivo", 48)
    from servicos.banco_horas_service import get_politica_banco_horas

    p = get_politica_banco_horas()
    assert p["validade_meses"] == 24


def test_politica_banco_horas_tipo_invalido_vira_individual():
    d, db = _db()
    _seed_politica("qualquer", 6)
    from servicos.banco_horas_service import get_politica_banco_horas

    p = get_politica_banco_horas()
    assert p["tipo_acordo"] == "individual"


# ------------------------- ponto_origem_service -------------------------


def test_json_load_lixo_retorna_vazio():
    from servicos.ponto_origem_service import _json_load

    assert _json_load("lixo{") == {}
    assert _json_load(None) == {}


def test_registrar_origem_sem_alteracao():
    d, db = _db()
    from modelos.ponto_model import upsert_registro

    fid = _add_funcionario()
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    from servicos.ponto_origem_service import registrar_origem

    primeiro = registrar_origem(fid, "2026-01-05", "entrada1", "08:00", origem="tablet")
    segundo = registrar_origem(fid, "2026-01-05", "entrada1", "08:00", origem="tablet")
    assert primeiro is not None
    assert segundo == primeiro


def test_origens_agrupadas_por_periodo():
    d, db = _db()
    from modelos.ponto_model import upsert_registro

    fid = _add_funcionario()
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    from servicos.ponto_origem_service import listar_origens_periodo, registrar_origem

    registrar_origem(fid, "2026-01-05", "entrada1", "08:00", origem="tablet")
    r = listar_origens_periodo(fid, "2026-01-01", "2026-01-31")
    assert r


def test_descricao_origem_none_e_vazio():
    from servicos.ponto_origem_service import descricao_origem

    assert descricao_origem(None) == ""
    assert descricao_origem({}) == ""


def test_descricao_origem_com_dispositivo_e_obra():
    from servicos.ponto_origem_service import descricao_origem

    item = {
        "origem_label": "Tablet",
        "dispositivo_nome": "Kiosque",
        "obra_local": "Obra A",
    }
    r = descricao_origem(item)
    assert "Dispositivo: Kiosque" in r
    assert "Obra/local: Obra A" in r


def test_resumo_origens_misto():
    from servicos.ponto_origem_service import resumo_origens

    origens = {
        "entrada1": {
            "origem": "tablet",
            "origem_label": "Tablet",
            "dispositivo_nome": "Kiosque",
            "obra_local": "",
        },
        "saida1": {"origem": "desconhecida"},
    }
    r = resumo_origens(origens)
    assert r
    assert "Entrada" in r[0]


def test_registrar_origem_com_mudanca_gera_historico():
    d, db = _db()
    from modelos.ponto_model import upsert_registro

    fid = _add_funcionario()
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    from servicos.ponto_origem_service import obter_historico, registrar_origem

    registrar_origem(fid, "2026-01-05", "entrada1", "08:00", origem="tablet", obra_local="Obra A")
    registrar_origem(
        fid,
        "2026-01-05",
        "entrada1",
        "08:30",
        origem="kiosk",
        obra_local="Obra B",
        evento="registro_kiosk",
        justificativa="Teste",
    )
    r = obter_historico(fid, "2026-01-05", "entrada1")
    assert len(r) >= 1
    item = r[0]
    assert item["campo_label"] == "Entrada 1"
    assert item["origem_anterior_label"]
    assert item["origem_nova_label"]
    assert isinstance(item["detalhes_anteriores"], dict)
    assert isinstance(item["detalhes_novos"], dict)


def test_add_ajuste_ano_invalido_lanca():
    d, db = _db()
    import pytest

    from servicos.banco_horas_service import add_ajuste

    fid = _add_funcionario(nome="Ana Ano")
    with pytest.raises(ValueError, match="Ano"):
        add_ajuste(fid, mes=1, ano=1500, minutos=60)


def test_add_ajuste_fora_do_escopo():
    d, db = _db()
    import nucleo.security_integrity as security_integrity
    from nucleo.database import get_conn, set_current_session

    _add_funcionario(cpf="39053344705", nome="Maria OP", departamento="Operacao")
    fid_fin = _add_funcionario(cpf="11144477735", nome="Pedro FIN", departamento="Financeiro")

    from modelos.usuarios_model import add_usuario, grant_permission

    add_usuario("gestor.op", "SenhaForte1", "padrao")
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='gestor.op'").fetchone()[0])
        conn.execute("UPDATE usuarios SET profile_key='gestor_setor' WHERE id=?", (uid,))
        conn.execute(
            "INSERT OR IGNORE INTO usuario_escopos (username, escopo_tipo, escopo_valor) VALUES ('gestor.op', 'setor', 'Operacao')"
        )
        conn.commit()
    with get_conn() as conn:
        security_integrity.sign_user(conn, uid)

    grant_permission("gestor.op", "portal.ponto.view")
    set_current_session("gestor.op", "padrao", None)
    import pytest

    from servicos.banco_horas_service import add_ajuste

    with pytest.raises(PermissionError):
        add_ajuste(fid_fin, mes=1, ano=2026, minutos=60)


def test_politica_individual_acima_de_doze_emite_alerta():
    d, db = _db()
    _seed_politica("individual", 15)
    from servicos.banco_horas_service import get_politica_banco_horas

    p = get_politica_banco_horas()
    assert p["validade_meses"] == 15
    assert "acima de 6 meses" in p["alerta_legal"]


def test_calculo_banco_banco_desativado():
    d, db = _db()
    from servicos.banco_horas_service import calcular_banco_horas

    fid = _add_funcionario(nome="Ana Sem BH", banco_horas_ativo=0)
    r = calcular_banco_horas(fid, 1, 2026)
    assert r["ativo"] is False


def test_calculo_banco_denso():
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    d, db = _db()
    from servicos.banco_horas_service import add_ajuste, calcular_banco_horas

    fid = _add_funcionario(nome="Ana Densa", banco_horas_ativo=1)
    # crédito do mês 1 (FIFO)
    add_ajuste(fid, mes=1, ano=2026, minutos=100, criado_por="teste")
    # débito do mês 2 consome o crédito
    add_ajuste(fid, mes=2, ano=2026, minutos=-100, criado_por="teste")
    # débito do mês 3 sem crédito → saldo devedor
    add_ajuste(fid, mes=3, ano=2026, minutos=-50, criado_por="teste")
    # crédito do mês 4 abate o saldo devedor
    add_ajuste(fid, mes=4, ano=2026, minutos=100, criado_por="teste")

    r = calcular_banco_horas(fid, 4, 2026)
    assert r["ativo"] is True
    extrato = r["extrato"]
    tipos = {item["tipo"] for item in extrato}
    assert "debito" in tipos or "abate_devedor" in tipos
    assert "credito" in tipos
    assert r["situacao"] in {"positivo", "zerado", "negativo"}


def test_calculo_banco_saldo_negativo():
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    d, db = _db()
    from servicos.banco_horas_service import add_ajuste, calcular_banco_horas

    fid = _add_funcionario(nome="Ana Neg", banco_horas_ativo=1)
    add_ajuste(fid, mes=1, ano=2026, minutos=-300, criado_por="teste")

    r = calcular_banco_horas(fid, 1, 2026)
    assert r["situacao"] == "negativo"
    assert r["saldo_acumulado_min"] < 0
