"""Lote 9 — residuais pós global v21 (recortes verde do lote 9, 2026-11-14).

Objetivo: fechar as lacunas v21 que restaram nos módulos do lote 9 para as
quais existem cenários alcançáveis com dados sintéticos:

- servicos/ponto_import_service.py  (diagnóstico + preview + apply + merge)
- servicos/central_trabalho_service.py  (tablet escopo, operacional, defensivo)
- servicos/banco_horas_service.py  (política + cálculo FIFO)
- nucleo/ponto_integrity.py  (migrate + decrypt_ponto_row)
- servicos/funcionario_timeline_service.py  (ponto sem slots + auditoria)
- servicos/ponto_origem_service.py  (descricao_origem sem dispositivo)
- modelos/backup_model.py  (enumeração sem filtro de status)

Lacunas comprovadamente inalcançáveis (documentadas, sem pragma):
- nucleo/ponto_integrity.py linha 91 e arco (88,91): todo campo de
  PONTO_SIGNED_FIELDS cai em _NUMERIC_FIELDS/_INTEGER_FIELDS/_TEXT_FIELDS/
  observacao; nenhuma tupla chega ao else.
- servicos/ponto_import_service.py linha 201 e arco (200,201):
  build_ponto_pendencias itera `SELECT *` (sqlite3.Row nunca é None);
  decrypt_ponto_row(row) nunca retorna None para Row.
- servicos/banco_horas_service.py linhas 461/515 e arcos (460,461)/(514,515):
  _expire_before(month_end)/_expire_before(as_of) zera restante de crédito com
  expira_em < data de referência antes do laço de débito (e no laço final de
  validade), portanto "expira_em < month_end com restante > 0" não existe.
- servicos/ponto_import_service.py linha 36 e arco (31,36): latin-1 nunca
  falha para bytes (coberto por objeto duck-typed documentado abaixo).
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_CENTRAL_START_DATE", "2020-01-01")


def _db():
    from nucleo.database import (
        init_db,
        set_current_session,
        set_db_path_for_testing,
    )

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    set_current_session("admin", "admin", None)
    return d, db


def _add_funcionario(**kwargs):
    from modelos.funcionarios_model import add_funcionario

    base = dict(
        nome="Ana Residuais",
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


# ------------------------- ponto_import_service -------------------------


def test_decode_import_bytes_objeto_sem_encoding_regressa_errors_replace():
    """Double de fronteira duck-typed: decodificador real levanta nos 4
    encodings e só retorna algo com errors='replace'. Latin-1 com bytes nunca
    falha; o objeto documenta explicitamente esse limite da API."""
    from servicos.ponto_import_service import decode_import_bytes

    class _BadBytes:
        def decode(self, encoding, errors=None):
            if errors == "replace":
                return "texto com replacement sintético"
            raise UnicodeDecodeError(encoding, b"\x81", 0, 1, "sintetico")

    assert decode_import_bytes(_BadBytes()) == "texto com replacement sintético"
    # latin-1 com bytes reais nunca falha
    assert decode_import_bytes(b"\x81") == "\x81"


def test_preview_funcionario_inativo_marcado():
    d, db = _db()
    from nucleo.database import get_conn

    fid = _add_funcionario(nome="Ana Inativa", relogio_id=555)
    with get_conn() as conn:
        conn.execute("UPDATE funcionarios SET ativo=0, status='Inativo' WHERE id=?", (fid,))
        conn.commit()

    from servicos.ponto_import_service import build_import_preview

    text = f"{fid}\tAna Inativa\t1\t05/01/2026 08:00:00"
    r = build_import_preview(text, "arquivo-sintetico.csv")
    item = r["proposal"][0]
    assert item["match_status"] == "inactive"
    assert item["funcionario_id"] == ""
    assert "inativo" in item["match_message"].lower()


def test_match_funcionario_relogio_ambiguo():
    d, db = _db()
    _add_funcionario(nome="Ana X1", cpf="11144477735", relogio_id=777)
    _add_funcionario(nome="Ana X2", cpf="39053344705", relogio_id=777)

    from servicos.ponto_import_service import _match_funcionario, funcionario_options

    matched, status, msg = _match_funcionario(777, "Ana X1", funcionario_options())
    assert matched is None
    assert status == "ambiguous"
    assert "ID" in msg


def test_match_funcionario_nome_ausente():
    d, db = _db()
    _add_funcionario(nome="Ana Qualquer", relogio_id=321)

    from servicos.ponto_import_service import _match_funcionario, funcionario_options

    matched, status, msg = _match_funcionario(999999, "", funcionario_options())
    assert matched is None
    assert status == "unmatched"
    assert "Nome ausente" in msg


def test_match_funcionario_nome_exato_unico():
    d, db = _db()
    fid = _add_funcionario(nome="Ana Exact", relogio_id=888)

    from servicos.ponto_import_service import _match_funcionario, funcionario_options

    matched, status, msg = _match_funcionario(999999, "Ana Exact", funcionario_options())
    assert matched is not None
    assert int(matched["id"]) == fid
    assert status == "ok"
    assert "nome" in msg.lower()


def test_match_funcionario_primeiro_nome_token():
    d, db = _db()
    fid = _add_funcionario(nome="Ana Maria Silva", relogio_id=889)

    from servicos.ponto_import_service import _match_funcionario, funcionario_options

    matched, status, msg = _match_funcionario(999999, "Maria", funcionario_options())
    assert matched is not None
    assert int(matched["id"]) == fid
    assert status == "ok"
    assert "primeiro nome" in msg.lower()

    # dois canditates de token → ambíguo
    _add_funcionario(nome="Joao Maria Silva", cpf="11144477735", relogio_id=890)
    matched, status, msg = _match_funcionario(999999, "Maria", funcionario_options())
    assert matched is None
    assert status == "ambiguous"
    assert "possível" in msg.lower()


def test_match_funcionario_exato_duplicado_ambiguo():
    d, db = _db()
    _add_funcionario(nome="Ana Duplicada", cpf="11144477735", relogio_id=891)
    _add_funcionario(nome="Ana Duplicada", cpf="39053344705", relogio_id=892)

    from servicos.ponto_import_service import _match_funcionario, funcionario_options

    matched, status, msg = _match_funcionario(999999, "Ana Duplicada", funcionario_options())
    assert matched is None
    assert status == "ambiguous"


def test_parse_import_text_variantes_de_data_e_tempo():
    from servicos.ponto_import_service import _parse_import_text

    text = (
        "ID\tNOME\t?\tJORNADA\n"
        "999\tAna\t1\t05/01/2026 08:00\n"  # sem segundos → caminho tokens
        "999\tAna\t1\tABC\n"  # sem tokens suficientes → ignorada
        "999\tAna\t1\t2026-01-05 08:00:00\n"  # formato ISO → split('/') falha
    )
    records, meta = _parse_import_text(text)
    assert meta["ignored_lines"] == 2
    assert meta["total_marks"] == 1
    assert (999, "Ana", "2026-01-05") in records


def test_save_expected_schedule_config_cria_jornada(monkeypatch, tmp_path):
    d, db = _db()
    import servicos.ponto_import_service as svc

    cfg = tmp_path / "config.ini"
    cfg.write_text("")
    monkeypatch.setattr(svc, "CONFIG_PATH", cfg)

    out = svc.save_expected_schedule_config({
        "entrada1": "07:45",
        "saida1": "11:50",
        "entrada2": "13:15",
        "saida2": "18:05",
    })
    assert out["entrada1"] == "07:45"

    import configparser

    parsed = configparser.ConfigParser()
    parsed.read(cfg, encoding="utf-8")
    assert parsed["jornada"]["entrada1"] == "07:45"


def test_apply_import_items_acumula_erros_sem_500():
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    fid = _add_funcionario(nome="Ana Aplic", relogio_id=900)

    from servicos.ponto_import_service import apply_import_items

    r = apply_import_items(
        [
            {"funcionario_id": 999999, "data": "2026-01-05", "times": []},
            {"funcionario_id": fid, "data": "2026-01-05", "times": ["25:99"], "tipos": ["E"]},
        ],
        usuario="teste",
    )
    assert r["processed"] == 0
    errors = r["errors"]
    assert len(errors) == 2
    assert any("inválido" in e["error"].lower() for e in errors)
    assert any("Horário inválido" in e["error"] for e in errors)


def test_time_to_seconds_invalido():
    from servicos.ponto_import_service import _time_to_seconds

    assert _time_to_seconds("07:XX") is None


def test_turnos_incompletos_falta_eh_ignorado():
    from servicos.ponto_import_service import _turnos_incompletos_from_slots

    assert _turnos_incompletos_from_slots(1, "Ana", "2026-01-05",
                                          ["FALTA", "", "", "", "", ""]) == []


def test_merge_import_slots_completo_retorna_none_e_preserva():
    from servicos.ponto_import_service import _merge_import_slots

    row = {
        "entrada1": "07:00",
        "saida1": "11:00",
        "entrada2": "13:00",
        "saida2": "17:00",
        "entrada3": "19:00",
        "saida3": "23:00",
        "observacao": "",
    }
    merged = _merge_import_slots(row, ["08:30"])
    assert merged == ["07:00", "11:00", "13:00", "17:00", "19:00", "23:00"]


def test_calculate_import_extras_data_invalida():
    from servicos.ponto_import_service import _calculate_import_extras

    assert _calculate_import_extras(
        fid=1,
        iso_date="not-a-date",
        slots=["08:00", "17:00", "", "", "", ""],
    ) == (0, 0, 0)


def test_merge_observacao_concatena_base():
    from servicos.ponto_import_service import _merge_observacao

    assert _merge_observacao({"observacao": "Base"}, True, "Nota") == "Base | Nota"
    assert _merge_observacao({"observacao": ""}, True, "Nota") == "Nota"


# ------------------------- central_trabalho_service -------------------------


def test_collect_tablet_escopo_fid_null_e_fora_de_escopo():
    import os as _os
    from datetime import date

    _os.environ["FOLHA_PONTO_CENTRAL_START_DATE"] = "2020-01-01"
    d, db = _db()

    from nucleo.database import get_conn, set_current_session
    from servicos.tablet_piloto_db import init_tablet_piloto_db

    init_tablet_piloto_db()
    fid_op = _add_funcionario(nome="Op Escopo", cpf="52998224725", departamento="Operacao", relogio_id=1001)
    fid_fin = _add_funcionario(nome="Fin Escopo", cpf="11144477735", departamento="Financeiro", relogio_id=1002)

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa)
               VALUES ('Kiosque R1', 'dev-r1', 'hash', 'ativo', 'Sede', -23.0, -46.0)"""
        )
        conn.execute(
            """INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, cargo, departamento)
               VALUES (?, 'Op Escopo', 'Oper', 'Operacao'), (?, 'Fin Escopo', 'Oper', 'Financeiro')""",
            (fid_op, fid_fin),
        )
        disp = conn.execute(
            "SELECT id FROM tablet_dispositivos WHERE identificador_unico='dev-r1'"
        ).fetchone()[0]
        # batida sem funcionario vinculado (nullable)
        conn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local,
                criado_em, latitude, longitude, precisao_metros, status_revisao)
               VALUES ('u-null', NULL, ?, '2026-01-05T08:00:00', '2026-01-05T08:00:00',
                       -23.0, -46.0, 10.0, 'pendente')""",
            (disp,),
        )
        for uuid, fid in (("u-op", fid_op), ("u-fin", fid_fin)):
            conn.execute(
                """INSERT INTO tablet_batidas
                   (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local,
                    criado_em, latitude, longitude, precisao_metros, status_revisao)
                   VALUES (?, ?, ?, '2026-01-05T09:00:00', '2026-01-05T09:00:00',
                           -23.0, -46.0, 10.0, 'pendente')""",
                (uuid, fid, disp),
            )
        conn.commit()

    import nucleo.security_integrity as security_integrity
    from modelos.usuarios_model import add_usuario, grant_permission

    add_usuario("gestor.tc", "SenhaForte1", "padrao")
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='gestor.tc'").fetchone()[0])
        conn.execute("UPDATE usuarios SET profile_key='gestor_setor' WHERE id=?", (uid,))
        conn.execute(
            "INSERT OR IGNORE INTO usuario_escopos (username, escopo_tipo, escopo_valor) VALUES ('gestor.tc', 'setor', 'Operacao')"
        )
        conn.commit()
    with get_conn() as conn:
        security_integrity.sign_user(conn, uid)
    grant_permission("gestor.tc", "portal.ponto.view")

    set_current_session("gestor.tc", "padrao", None)
    from servicos import central_trabalho_service as svc

    with get_conn() as conn:
        items = svc._collect_tablet(conn, date(2020, 1, 1))
    fids = [item.get("funcionario_id") for item in items]
    assert None in fids  # batida sem vínculo não tem escopo a checar
    assert fid_op in fids
    assert fid_fin not in fids


def test_collect_operational_backup_fresco_sem_item(monkeypatch):
    from datetime import datetime

    d, db = _db()
    monkeypatch.setattr(
        "servicos.central_trabalho_service.backup_encryption_configured", lambda: True
    )
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO backup_eventos (tipo, arquivo, status, usuario, origem, detalhes, criado_em)
               VALUES ('geracao', 'b.db', 'ok', 'teste', 'teste', '{}', ?)""",
            (datetime.now().isoformat(),),
        )
        conn.commit()

    from servicos import central_trabalho_service as svc

    items = svc._collect_operational()
    assert not any(item["chave"] == "backup:stale" for item in items)
    assert not any(item["chave"] == "backup:missing" for item in items)


def test_update_work_item_some_apos_update_lanca():
    d, db = _db()
    from nucleo.database import get_conn, set_current_session

    with get_conn() as conn:
        now = "2026-01-05T08:00:00"
        conn.execute(
            """INSERT INTO central_trabalho_itens
               (chave, origem, tipo, titulo, prioridade, status, setor,
                detectado_em, atualizado_em, ultima_ocorrencia_em)
               VALUES ('chave-tu', 'operacao', 'checklist', 'Item TU', 'media',
                       'aberta', 'Operacao', ?, ?, ?)""",
            (now, now, now),
        )
        conn.execute(
            """CREATE TRIGGER trg_tu AFTER UPDATE ON central_trabalho_itens
               BEGIN DELETE FROM central_trabalho_itens WHERE id=OLD.id; END"""
        )
        conn.commit()

    set_current_session("admin", "admin", None)
    from servicos.central_trabalho_service import update_work_item

    item_id = int(
        get_conn().execute("SELECT id FROM central_trabalho_itens WHERE chave='chave-tu'").fetchone()[0]
    )

    import pytest

    with pytest.raises(RuntimeError, match="reencontrado"):
        update_work_item(item_id, {"status": "resolvida"}, actor="admin")

    with get_conn() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM central_trabalho_itens WHERE chave='chave-tu'"
        ).fetchone()[0] == 0


# ------------------------- banco_horas_service -------------------------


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


def test_politica_validade_negativa_cai_no_padrao():
    _seed_politica("individual", -3)
    from servicos.banco_horas_service import get_politica_banco_horas

    assert get_politica_banco_horas()["validade_meses"] == 6

    _seed_politica("coletivo", -3)
    assert get_politica_banco_horas()["validade_meses"] == 12


def test_calculo_banco_credito_abate_devedor_restante_zero():
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    from servicos.banco_horas_service import add_ajuste, calcular_banco_horas

    fid = _add_funcionario(nome="Ana Resid Cred", banco_horas_ativo=1)
    add_ajuste(fid, mes=1, ano=2026, minutos=-300, criado_por="teste")
    add_ajuste(fid, mes=2, ano=2026, minutos=300, criado_por="teste")

    r = calcular_banco_horas(fid, 3, 2026)
    tipos = [item["tipo"] for item in r["extrato"]]
    assert "abate_devedor" in tipos
    assert "credito" not in tipos  # todo o crédito foi abatido no devedor


def test_calculo_banco_break_quando_restante_zerado():
    d, db = _db()
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    from servicos.banco_horas_service import add_ajuste, calcular_banco_horas

    fid = _add_funcionario(nome="Ana Resid Break", banco_horas_ativo=1)
    add_ajuste(fid, mes=1, ano=2026, minutos=100, criado_por="teste")
    add_ajuste(fid, mes=2, ano=2026, minutos=100, criado_por="teste")
    add_ajuste(fid, mes=3, ano=2026, minutos=-100, criado_por="teste")

    r = calcular_banco_horas(fid, 3, 2026)
    tipos = [item["tipo"] for item in r["extrato"]]
    assert "debito_compensado" in tipos


def test_calculo_banco_movimento_zero_com_ajuste():
    d, db = _db()
    from modelos.ponto_model import upsert_registro
    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    from servicos.banco_horas_service import add_ajuste, calcular_banco_horas

    fid = _add_funcionario(nome="Ana Resid Mov0", banco_horas_ativo=1)
    upsert_registro(fid, "2026-01-05", "08:00", "12:00", "13:00", "19:00", "", "", "Trabalho")
    add_ajuste(fid, mes=1, ano=2026, minutos=-120, criado_por="teste")

    r = calcular_banco_horas(fid, 1, 2026)
    assert r["movimento_mes_min"] == 0
    assert r["saldo_mes_min"] == 120


# ------------------------- nucleo/ponto_integrity.py -------------------------


def test_decrypt_ponto_row_sem_observacao():
    from nucleo.ponto_integrity import decrypt_ponto_row

    row = {"funcionario_id": 1}
    out = decrypt_ponto_row(row)
    assert out is not None
    assert out["integridade_status"] == "unsigned"
    assert "observacao" not in out


def test_migrate_ponto_integridade_ok_sem_mudanca():
    d, db = _db()
    from nucleo.database import get_conn
    from nucleo.ponto_integrity import calculate_ponto_hash, migrate_ponto_integrity

    fid = _add_funcionario(nome="Ana OkVazio")
    data = {
        "funcionario_id": fid,
        "data": "2026-02-05",
        "entrada1": "08:00",
        "saida1": "17:00",
        "entrada2": "",
        "saida2": "",
        "entrada3": "",
        "saida3": "",
        "total_horas": 8.0,
        "status_dia": "Trabalho",
        "horas_extras": 0.0,
        "horas_extras_100": 0.0,
        "horas_falta": 0.0,
        "mes": 2,
        "ano": 2026,
        "observacao": "",
    }
    integridade_hash = calculate_ponto_hash(data)

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, total_horas, status_dia,
                horas_extras, horas_extras_100, horas_falta, mes, ano, observacao,
                integridade_hash)
               VALUES (?, '2026-02-05', '08:00', '17:00', 8.0, 'Trabalho', 0.0, 0.0, 0.0,
                       2, 2026, '', ?)""",
            (fid, integridade_hash),
        )
        conn.commit()

    with get_conn() as conn:
        migrate_ponto_integrity(conn)

    with get_conn() as conn:
        row = conn.execute(
            "SELECT observacao, integridade_hash FROM registros_ponto WHERE funcionario_id=?",
            (fid,),
        ).fetchone()
    assert row["observacao"] == ""
    assert row["integridade_hash"] == integridade_hash


# ------------------------- funcionario_timeline_service -------------------------


def test_timeline_ponto_sem_horarios_nem_observacao():
    d, db = _db()
    from nucleo.database import get_conn, set_current_session

    set_current_session("admin", "admin", None)
    fid = _add_funcionario(nome="Ana Vazia Timeline")

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, entrada2, saida2,
                entrada3, saida3, total_horas, status_dia, horas_falta, observacao)
               VALUES (?, '2026-01-05', '', '', '', '', '', '', 0.0, 'Trabalho', 0.0, '')""",
            (fid,),
        )
        conn.commit()

    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    r = FuncionarioTimelineService().obter_timeline_funcionario(fid, mes=1, ano=2026)
    assert r is not None
    ponto = [e for e in r["eventos"] if e["categoria"] == "ponto"]
    assert ponto
    assert any("Dia registrado sem observação." in str(e.get("detalhe") or "") for e in ponto)


def test_formatar_auditoria_alteracoes_com_item_nao_mapping():
    from servicos.funcionario_timeline_service import FuncionarioTimelineService

    class _Row:
        def __getitem__(self, key):
            values = {"tabela": "registros_ponto", "acao": "ALTERAR"}
            return values[key]

    out = FuncionarioTimelineService()._formatar_auditoria(
        _Row(),
        {"data": "2026-01-05", "alteracoes": ["texto", {"label": "entrada1"}]},
    )
    assert out[0] == "ponto"
    assert "entrada 1" in str(out[2])


# ------------------------- ponto_origem_service -------------------------


def test_descricao_origem_obra_local_sem_dispositivo():
    from servicos.ponto_origem_service import descricao_origem

    r = descricao_origem({"origem_label": "Tablet", "obra_local": "Obra A"})
    assert "Obra/local: Obra A" in r
    assert "Dispositivo" not in r


# ------------------------- backup_model -------------------------


def test_ultimo_backup_evento_sem_filtro_de_status():
    d, db = _db()
    from modelos.backup_model import ultimo_backup_evento
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO backup_eventos (tipo, arquivo, tamanho_bytes, status,
               usuario, origem, detalhes, criado_em)
               VALUES ('geracao', 'x.db', 10, 'falhou', 't', 't', '{}', '2026-01-05T00:00:00')"""
        )
        conn.execute(
            """INSERT INTO backup_eventos (tipo, arquivo, tamanho_bytes, status,
               usuario, origem, detalhes, criado_em)
               VALUES ('geracao', 'y.db', 10, 'ok', 't', 't', '{}', '2026-01-06T00:00:00')"""
        )
        conn.commit()

    r = ultimo_backup_evento(tipo="geracao", status=None)
    assert r is not None
    assert r["arquivo"] == "y.db"  # mais recente, status ignorado
