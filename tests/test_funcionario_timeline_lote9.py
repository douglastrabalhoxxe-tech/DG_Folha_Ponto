"""Lote 9 — Timeline do funcionário (helper + integração densa)."""

import json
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
        nome="Ana Timeline",
        cpf="52998224725",
        cnpj_terc="",
        pix="",
        cargo="Operador",
        valor_hora=50,
        data_admissao="2020-01-01",
        status="Ativo",
        tipo_pagamento="mensal",
        salario_mensal=5000.0,
        carga_horaria_mensal=220,
        carga_horaria=8,
        departamento="Operacao",
    )
    base.update(kwargs)
    return add_funcionario(**base)


def _set_admin(d):
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)


# ------------------------- helpers puros -------------------------


def test_table_exists_e_erro_de_prigma():
    from nucleo.database import get_conn
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    d, db = _db()
    with get_conn() as conn:
        assert FuncionarioTimelineService._table_exists(conn, "tabela_que_nao_existe") is False

    class _Boom:
        def execute(self, *args, **kwargs):
            raise RuntimeError("prigma quebrado")

    assert FuncionarioTimelineService._column_exists(_Boom(), "qualquer_tabela", "x") is False


def test_column_exists_e_inexistente():
    d, db = _db()
    from nucleo.database import get_conn
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    with get_conn() as conn:
        assert FuncionarioTimelineService._column_exists(conn, "funcionarios", "nome") is True
        assert FuncionarioTimelineService._column_exists(conn, "funcionarios", "coluna_inexistente_x") is False
        assert FuncionarioTimelineService._column_exists(conn, "tabela_que_nao_existe", "x") is False


def test_formatar_data_br_fallbacks():
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    assert FuncionarioTimelineService._formatar_data_br(None) == ""
    assert FuncionarioTimelineService._formatar_data_br("") == ""
    assert FuncionarioTimelineService._formatar_data_br("2026-05-10") == "10/05/2026"
    assert FuncionarioTimelineService._formatar_data_br("lixo@@@") == "lixo@@@"


def test_formatar_moeda_invalida():
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    assert FuncionarioTimelineService._formatar_moeda("lixo") == "R$ 0,00"
    assert "R$" in FuncionarioTimelineService._formatar_moeda("1.234,50")


def test_campo_legivel_desconhecido():
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    assert FuncionarioTimelineService._campo_legivel("entrada1") == "entrada 1"
    assert FuncionarioTimelineService._campo_legivel("campo_qualquer_x") == "campo qualquer x"
    assert FuncionarioTimelineService._campo_legivel(None) == ""


def test_parse_dt_invalido_retorna_datetime_minimo():
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    assert FuncionarioTimelineService._parse_dt("lixo@@@").year == 1
    assert FuncionarioTimelineService._parse_dt(None).year == 1
    parsed = FuncionarioTimelineService._parse_dt("2026-01-05T08:00:00")
    assert parsed.year == 2026


def test_safe_json_entrada_nao_string():
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    assert FuncionarioTimelineService._safe_json(None) == {}
    assert FuncionarioTimelineService._safe_json(123) == {}
    assert FuncionarioTimelineService._safe_json("lixo{") == {}
    assert FuncionarioTimelineService._safe_json("[1,2]") == {}


def test_in_period_decisoes():
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    inicio, fim = date(2026, 1, 1), date(2026, 2, 1)
    assert FuncionarioTimelineService._in_period("2026-01-15", inicio, fim) is True
    assert FuncionarioTimelineService._in_period("2025-12-31", inicio, fim) is False
    assert FuncionarioTimelineService._in_period("", inicio, fim) is False
    assert FuncionarioTimelineService._in_period("lixo@@@", inicio, fim) is False


def test_decode_json_variantes():
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    svc = FuncionarioTimelineService()
    assert svc._decode_json("") == {}
    assert svc._decode_json("lixo{") == {}
    assert svc._decode_json("[1,2]") == {}
    assert svc._decode_json(None) == {}


def test_auditoria_pertence_funcionario_paths():
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    row = {"tabela": "funcionarios", "registro_id": "1"}

    class _Row:
        def __init__(self, d):
            self._d = d

        def __getitem__(self, key):
            return self._d[key]

    assert FuncionarioTimelineService._auditoria_pertence_funcionario(_Row(row), {}, 1) is True
    assert FuncionarioTimelineService._auditoria_pertence_funcionario(_Row(row), {}, 2) is False

    row2 = {"tabela": "registros_ponto", "registro_id": "7_2026-01-05"}
    assert FuncionarioTimelineService._auditoria_pertence_funcionario(_Row(row2), {}, 7) is True
    assert FuncionarioTimelineService._auditoria_pertence_funcionario(_Row(row2), {}, 8) is False

    row3 = {"tabela": "registros_ponto", "registro_id": "abc"}
    assert FuncionarioTimelineService._auditoria_pertence_funcionario(_Row(row3), {}, 1) is False

    row4 = {"tabela": "funcionarios", "registro_id": "1"}
    detalhes = {"funcionario_id": "1"}
    assert FuncionarioTimelineService._auditoria_pertence_funcionario(_Row(row4), detalhes, 1) is True
    detalhes2 = {"funcionario_id": "lixo"}
    assert FuncionarioTimelineService._auditoria_pertence_funcionario(_Row(row4), detalhes2, 1) is True


def test_formatar_auditoria_variantes():
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    class _Row:
        def __init__(self, tabela):
            self._t = tabela

        def __getitem__(self, key):
            values = {"tabela": self._t, "acao": "ALTERAR"}
            return values[key]

    svc = FuncionarioTimelineService()
    out = svc._formatar_auditoria(_Row("funcionarios"), {"campos_alterados": ["nome", "cargo"]})
    assert out[0] == "cadastro"
    out = svc._formatar_auditoria(_Row("funcionarios"), {})
    assert out[0] == "cadastro"
    out = svc._formatar_auditoria(
        _Row("registros_ponto"),
        {"data": "2026-01-05", "alteracoes": [{"campo": "entrada1"}, {"campo": "saida1"}]},
    )
    assert out[0] == "ponto"
    out = svc._formatar_auditoria(_Row("registros_ponto"), {"data": "2026-01-05"})
    assert out[0] == "ponto"
    out = svc._formatar_auditoria(_Row("vales"), {})
    assert out[0] == "financeiro"
    out = svc._formatar_auditoria(_Row("ponto_integridade_log"), {})
    assert out[0] == "auditoria"


# ------------------------- integração densa -------------------------


def test_timeline_densa(tmp_path, monkeypatch):
    d, db = _db()
    from nucleo.database import get_conn, set_current_session

    _set_admin(d)
    fid = _add_funcionario(nome="Ana Densa")

    # tablet funcionário + batida rejeitada cobrindo biometria e batida
    from servicos.tablet_piloto_db import init_tablet_piloto_db

    init_tablet_piloto_db()

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios
               (funcionario_id_sistema, nome, cargo, departamento, autorizado_piloto, status)
               VALUES (?, 'Ana Densa', 'Oper', 'Ops', 1, 'Ativo')""",
            (fid,),
        )
        conn.execute(
            """INSERT INTO tablet_biometrias
               (funcionario_id_sistema, versao_modelo, status)
               VALUES (?, 'v1', 'ativo')""",
            (fid,),
        )
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa)
               VALUES ('Kiosque TL', 'dev-tl', 'hash', 'ativo', 'Sede', -23.0, -46.0)"""
        )
        disp_id = int(
            conn.execute("SELECT id FROM tablet_dispositivos WHERE identificador_unico='dev-tl'")
            .fetchone()[0]
        )
        conn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local,
                latitude, longitude, precisao_metros, status_revisao, status_aplicacao,
                horario_suspeito, motivo_rejeicao, observacao, status_sync)
               VALUES ('uuid-tl-1', ?, ?, '2026-01-07T08:00:00', -23.0, -46.0, 10.0,
                       'rejeitada', 'erro', 1, 'motivo sintetico', 'obs sintetica', 'pendente')""",
            (fid, disp_id),
        )
        conn.execute(
            """INSERT INTO tablet_auditoria
               (entidade, entidade_id, acao, detalhes_json, origem, criado_em)
               VALUES ('funcionario', ?, 'atualizar', ?, 'tablet', '2026-01-08T09:00:00')""",
            (str(fid), json.dumps({"funcionario_id": fid, "acao": "atualizar"})),
        )
        conn.execute(
            """INSERT INTO justificativas_ponto
               (funcionario_id, data, tipo, descricao, status, criado_em)
               VALUES (?, '2026-01-05', 'falta', 'falta justificada', 'aprovada', '2026-01-05T08:00:00')""",
            (fid,),
        )
        conn.execute(
            """INSERT INTO fechamentos_mensais
               (funcionario_id, mes, ano, valor_liquido, status, observacao, criado_por, atualizado_em)
               VALUES (?, 1, 2026, 4800.0, 'fechado', 'Fechado sintetico', 'admin', '2026-01-20T10:00:00')""",
            (fid,),
        )
        conn.execute(
            """INSERT INTO documentos_conferencias
               (funcionario_id, tipo, mes, ano, escopo, status, detalhe, referencia, criado_por)
               VALUES (?, 'cruzamento_folha', 1, 2026, 'mensal', 'conferido', 'Conferido', 'R-1', 'admin')""",
            (fid,),
        )
        conn.execute(
            """INSERT INTO assinaturas_espelho_ponto
               (funcionario_id, mes, ano, assinado_por, assinado_role, assinado_em, observacao, assinatura_hash)
               VALUES (?, 1, 2026, 'admin', 'RH', '2026-01-28T10:00:00', 'Assinatura sintetica', 'hash-sintetico')""",
            (fid,),
        )
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, total_horas, status_dia, observacao, horas_falta)
               VALUES (?, '2026-01-05', '08:00', '', 0.0, 'Falta', 'falta sintetica', 8.0)""",
            (fid,),
        )
        ponto_id = int(
            conn.execute(
                "SELECT id FROM registros_ponto WHERE funcionario_id=? AND data='2026-01-05'", (fid,)
            ).fetchone()[0]
        )
        conn.execute(
            """INSERT INTO ponto_integridade_log
               (registro_ponto_id, funcionario_id, data, acao, usuario, created_at,
                hash_anterior, hash_novo, chain_hash)
               VALUES (?, ?, '2026-01-05', 'REGISTRAR', 'admin', '2026-01-05T10:00:00', '', 'h', 'chain')""",
            (ponto_id, fid),
        )
        conn.execute(
            """INSERT INTO auditoria_log
               (usuario, acao, tabela, registro_id, detalhes, data_hora)
               VALUES
               ('admin', 'EDITAR', 'funcionarios', ?, ?, '2026-01-10T10:00:00'),
               ('admin', 'EDITAR_PONTO', 'registros_ponto', ?, ?, '2026-01-10T10:30:00'),
               ('admin', 'EDITAR', 'funcionarios', ?, 'not-json{', '2026-01-10T11:30:00'),
               ('admin', 'VALE', 'vales', ?, ?, '2026-01-10T11:00:00')""",
            (
                str(fid),
                json.dumps({"campos_alterados": ["nome", "cargo"]}),
                f"{fid}_2026-01-05",
                json.dumps(
                    {
                        "data": "2026-01-05",
                        "alteracoes": [
                            {"campo": "entrada1"},
                            {"campo": "saida1"},
                        ],
                        "status": "ok",
                    }
                ),
                str(fid),
                str(fid),
                json.dumps({}),
            ),
        )
        conn.commit()

    from modelos.vales_model import add_vale

    # add_vale exige sessão (portal/admin); criar sessão sintética
    set_current_session("admin", "admin", None)
    add_vale(fid, "2026-01-10", "15.50", "Vale transporte sintetico", mes_desconto=1, ano_desconto=2026)

    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    svc = FuncionarioTimelineService()
    r = svc.obter_timeline_funcionario(fid, mes=1, ano=2026)
    assert r is not None
    assert r["funcionario"]["id"] == fid
    assert r["eventos"], "timeline deveria ter eventos"
    categorias = {item["categoria"] for item in r["eventos"]}
    assert "ponto" in categorias


def test_timeline_tables_ausentes_retornam_vazio():
    d, db = _db()

    _set_admin(d)
    fid = _add_funcionario(nome="Ana Tabless")

    # monkeypatch _table_exists para devolver False seletivamente
    from servicos import funcionario_timeline_service as svc_mod

    svc = svc_mod.FuncionarioTimelineService()

    original = svc._table_exists

    def fake_exists(conn, table_name):
        if table_name in {
            "documentos_conferencias",
            "assinaturas_espelho_ponto",
            "fechamentos_mensais",
            "ponto_integridade_log",
        }:
            return False
        return original(conn, table_name)

    svc._table_exists = fake_exists
    r = svc.obter_timeline_funcionario(fid, mes=1, ano=2026)
    assert r is not None


def test_decode_json_double_fallback():
    import servicos.funcionario_timeline_service as svc_mod

    svc = svc_mod.FuncionarioTimelineService()

    # decrypt_json explode → decrypt_text com json valido
    svc._decode_json = svc._decode_json  # mantem
    original = svc_mod.decrypt_json
    svc_mod.decrypt_json = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    try:
        svc_mod.decrypt_text = lambda value: json.dumps({"k": "v"})
        assert svc._decode_json("x") == {"k": "v"}
        # decrypt_text retorna vazio → {}
        svc_mod.decrypt_text = lambda value: ""
        assert svc._decode_json("x") == {}
        # texto nao-json → {}
        svc_mod.decrypt_text = lambda value: "lixo{"
        assert svc._decode_json("x") == {}
        # texto com lista → {}
        svc_mod.decrypt_text = lambda value: "[1,2]"
        assert svc._decode_json("x") == {}
        # decrypt_text explode → {}
        svc_mod.decrypt_text = lambda value: (_ for _ in ()).throw(RuntimeError("boom"))
        assert svc._decode_json("x") == {}
    finally:
        svc_mod.decrypt_json = original


def test_auditoria_pertence_funcionario_except():
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    class _Row:
        def __init__(self, tabela, registro_id):
            self._d = {"tabela": tabela, "registro_id": registro_id}

        def __getitem__(self, key):
            return self._d[key]

    row = _Row("registros_ponto", "xyz")
    detalhes = {"funcionario_id": "lixo@@@"}
    assert FuncionarioTimelineService._auditoria_pertence_funcionario(row, detalhes, 1) is False


def test_adicionar_eventos_tablet_exception(monkeypatch):
    import servicos.funcionario_timeline_service as svc_mod

    svc = svc_mod.FuncionarioTimelineService()

    def _boom(*args, **kwargs):
        raise RuntimeError("tablet indisponivel")

    monkeypatch.setattr(svc_mod, "get_tablet_conn", _boom, raising=False)
    svc._adicionar_eventos_tablet([], 1, date(2026, 1, 1), date(2026, 2, 1))
    # nao levantou → except rodou


def test_timeline_auditoria_tablet_batida_com_detalhes_invalidos(tmp_path, monkeypatch):
    d, db = _db()
    import servicos.funcionario_timeline_service as svc_mod
    from nucleo.database import get_conn

    monkeypatch.setenv("FOLHA_PONTO_CENTRAL_START_DATE", "2020-01-01")

    _set_admin(d)
    fid = _add_funcionario(nome="Ana Batida")

    from servicos.tablet_piloto_db import init_tablet_piloto_db

    init_tablet_piloto_db()

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, cargo, departamento)
               VALUES (?, 'Ana Batida', 'Oper', 'Ops')""",
            (fid,),
        )
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa)
               VALUES ('Kiosque TI', 'dev-ti', 'hash', 'ativo', 'Sede', -23.0, -46.0)"""
        )
        conn.execute(
            """INSERT INTO tablet_auditoria (entidade, entidade_id, acao, detalhes_json, origem, criado_em)
               VALUES ('batida', ?, 'atualizar', ?, 'tablet', '2026-01-10T10:00:00')""",
            (str(fid), json.dumps({"funcionario_id_sistema": "lixo@@@"})),
        )
        conn.commit()

    svc = svc_mod.FuncionarioTimelineService()
    r = svc.obter_timeline_funcionario(fid, mes=1, ano=2026)
    assert r is not None


def test_table_exists_real():
    d, db = _db()
    from nucleo.database import get_conn
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    with get_conn() as conn:
        assert FuncionarioTimelineService._table_exists(conn, "funcionarios") is True
        assert FuncionarioTimelineService._column_exists(conn, "funcionarios", "nome") is True
