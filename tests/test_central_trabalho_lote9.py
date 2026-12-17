"""Lote 9 — central_trabalho_service (itens, visibilidade, escopo, refresh)."""

import os
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_CENTRAL_START_DATE", "2020-01-01")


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
        nome="Ana Central",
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


def _usuario_setor(username, setor):
    from modelos.usuarios_model import add_usuario, grant_permission
    from nucleo.database import get_conn

    add_usuario(username, os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    import nucleo.security_integrity as security_integrity

    with get_conn() as conn:
        uid = int(
            conn.execute("SELECT id FROM usuarios WHERE username=?", (username,)).fetchone()[0]
        )
        conn.execute(
            "UPDATE usuarios SET profile_key='gestor_setor' WHERE id=?",
            (uid,),
        )
        conn.execute(
            "INSERT OR IGNORE INTO usuario_escopos (username, escopo_tipo, escopo_valor) VALUES (?, 'setor', ?)",
            (username, setor),
        )
        conn.commit()
    with get_conn() as conn:
        security_integrity.sign_user(conn, uid)
    grant_permission(username, "portal.ponto.view")


def _seed_item(conn, chave, origem, tipo, titulo, setor="Operacao", fid=None, prioridade="media", status="aberta"):
    now = datetime.now().isoformat()
    conn.execute(
        """INSERT INTO central_trabalho_itens
           (chave, origem, tipo, titulo, prioridade, status, setor, funcionario_id,
            detectado_em, atualizado_em, ultima_ocorrencia_em)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (chave, origem, tipo, titulo, prioridade, status, setor, fid,
         now, now, now),
    )


def test_work_center_refresh_e_listas():
    d, db = _db()

    from nucleo.database import get_conn
    from servicos.central_trabalho_service import (
        list_work_items,
        refresh_work_center,
    )
    from servicos.tablet_piloto_db import init_tablet_piloto_db

    init_tablet_piloto_db()

    fid_op = _add_funcionario(cpf="39053344705", nome="Maria OP", departamento="Operacao")
    fid_fin = _add_funcionario(cpf="11144477735", nome="Pedro FIN", departamento="Financeiro")

    with get_conn() as conn:
        # alerta analytics na Operação (visível ao gestor) e Finance (fora)
        conn.execute(
            """INSERT INTO alertas_analytics
               (funcionario_id, departamento, tipo_alerta, severidade, titulo, descricao, mes, ano, resolvido)
               VALUES (?, 'Operacao', 'horas_extras', 'critical', 'HE Alice', 'HE excessiva', 1, 2026, 0)""",
            (fid_op,),
        )
        conn.execute(
            """INSERT INTO alertas_analytics
               (funcionario_id, departamento, tipo_alerta, severidade, titulo, descricao, mes, ano, resolvido)
               VALUES (?, 'Financeiro', 'absenteismo', 'warning', 'Ausencia bob', 'detalhe', 1, 2026, 0)""",
            (fid_fin,),
        )
        # justificativa pendente da Operação
        conn.execute(
            """INSERT INTO justificativas_ponto
               (funcionario_id, data, tipo, descricao, status, criado_em)
               VALUES (?, '2026-01-05', 'falta', 'falta sintetica', 'pendente', '2026-01-05T00:00:00')""",
            (fid_op,),
        )
        # contestação da Finance (fora do escopo)
        conn.execute(
            """INSERT INTO contestacoes_espelho
               (funcionario_id, mes, ano, motivo, status, criado_em, atualizado_em)
               VALUES (?, 1, 2026, 'motivo sintetico', 'aberta', '2026-01-05T00:00:00', '2026-01-05T00:00:00')""",
            (fid_fin,),
        )
        conn.commit()

    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)

    items = refresh_work_center()
    assert isinstance(items, list)

    # admin enxerga tudo
    all_items = list_work_items("todas", 500)
    assert any(item["origem"] == "analytics" for item in all_items)

    # escopo: gestor da Operação só vê o que é da Operação
    from nucleo.database import set_current_session

    _usuario_setor("gestor.op", "Operacao")
    set_current_session("gestor.op", "padrao", None)
    scoped = list_work_items("todas", 500)
    assert all(
        item.get("setor") == "Operacao" or item.get("funcionario_id") in (fid_op,)
        for item in scoped
    )
    assert any(item["tipo"] == "alerta_analytics" for item in scoped)
    assert not any(item.get("setor") == "Financeiro" for item in scoped)

    # gestor Grupo Financiero vê só Finance
    _usuario_setor("gestor.fin", "Financeiro")
    set_current_session("gestor.fin", "padrao", None)
    scoped = list_work_items("todas", 500)
    assert not any(item.get("setor") == "Operacao" for item in scoped)


def test_list_work_items_e_update():
    d, db = _db()
    from nucleo.database import get_conn, set_current_session
    from servicos.central_trabalho_service import (
        list_work_items,
        update_work_item,
        work_summary,
    )

    set_current_session("admin", "admin", None)

    with get_conn() as conn:
        _seed_item(conn, "chave-1", "analytics", "alerta_analytics", "Item Teste",
                   setor="Operacao", fid=None, prioridade="alta", status="aberta")
        _seed_item(conn, "chave-2", "operacao", "checklist", "Item financeiro",
                   setor="Financeiro", fid=None, prioridade="media", status="resolvida")
        conn.commit()

    # admin com ambas visões
    all_items = list_work_items("todas", 10)
    assert len(all_items) == 2

    resumo = work_summary(all_items)
    assert isinstance(resumo, dict)

    # update válido via admin (sem escopo restrito)
    row = [i for i in all_items if i["chave"] == "chave-1"][0]
    updated = update_work_item(row["id"], {"status": "em_andamento", "responsavel": "nessa"}, actor="admin")
    assert updated["status"] == "em_andamento"

    # status inválido → ValueError
    import pytest

    with pytest.raises(ValueError):
        update_work_item(row["id"], {"status": "qualquer"}, actor="admin")
    with pytest.raises(ValueError):
        update_work_item(row["id"], {"prioridade": "urgente"}, actor="admin")
    with pytest.raises(ValueError):
        update_work_item(999999, {"status": "em_andamento"}, actor="admin")


def test_refresh_com_registros_incompletos_e_fora_do_corte():
    from nucleo.database import close_all_connections
    close_all_connections()

    d, db = _db()
    import os as _os

    _os.environ["FOLHA_PONTO_CENTRAL_START_DATE"] = "2020-01-01"

    from nucleo.database import get_conn, set_current_session
    from servicos.central_trabalho_service import list_work_items, refresh_work_center
    from servicos.tablet_piloto_db import init_tablet_piloto_db

    init_tablet_piloto_db()
    _add_funcionario()
    # Setup data - close connection before calling refresh_work_center
    with get_conn() as conn:
        from modelos.ponto_model import upsert_registro

        upsert_registro(
            1, "2026-01-05", "08:00", "", "", "", "", "", "Trabalho",
            conn=conn
        )
        # tablet batida com data anterior ao corte → descartada
        conn.execute(
            """INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, cargo, departamento)
               VALUES (1, 'Ana Central', 'Oper', 'Operacao')"""
        )
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa)
               VALUES ('Kiosque CT', 'dev-ct', 'hash', 'ativo', 'Sede', -23.0, -46.0)"""
        )
        disp = conn.execute(
            "SELECT id FROM tablet_dispositivos WHERE identificador_unico='dev-ct'"
        ).fetchone()[0]
        conn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local,
                criado_em, latitude, longitude, precisao_metros, status_revisao)
               VALUES ('u-velho', 1, ?, '2019-12-05T08:00:00', '2019-12-05T08:00:00',
                       -23.0, -46.0, 10.0, 'pendente')""",
            (disp,),
        )
        # solicitacao pendente
        conn.execute(
            """INSERT INTO portal_solicitacoes_cadastrais
               (protocolo, funcionario_id, campo, valor_solicitado, status, criado_em, atualizado_em)
               VALUES ('PROT-CT-1', 1, 'email', 'a@b.c', 'pendente', '2026-01-05T08:00:00', '2026-01-05T08:00:00')"""
        )
        conn.commit()
    # Connection closed here

    set_current_session("admin", "admin", None)
    refresh_work_center()  # Uses its own get_conn()
    all_items = list_work_items("todas", 500)
    assert any(item["origem"] == "ponto" for item in all_items)


def test_refresh_backup_cenarios(monkeypatch, tmp_path):
    d, db = _db()
    import os as _os

    _os.environ["FOLHA_PONTO_CENTRAL_START_DATE"] = "2020-01-01"

    from servicos import central_trabalho_service as svc

    # 1) segredo ausente → item de criptografia
    monkeypatch.setattr(svc, "backup_encryption_configured", lambda: False)
    monkeypatch.setattr(svc, "ultimo_backup_evento", lambda **kwargs: None)
    items = svc._collect_operational()
    assert any(item["chave"] == "backup:encryption_missing" for item in items)

    # 2) backup stale
    monkeypatch.setattr(svc, "backup_encryption_configured", lambda: True)

    class _FakeLatest:
        def __getitem__(self, key):
            if key == "criado_em":
                return "2020-01-01T00:00:00"
            raise KeyError(key)

    monkeypatch.setattr(svc, "ultimo_backup_evento", lambda **kwargs: _FakeLatest())
    items = svc._collect_operational()
    assert any(item["chave"] == "backup:stale" for item in items)

    # 3) latest com criado_em inválido → except silencioso → sem item stale
    class _FakeLatest2:
        def __getitem__(self, key):
            if key == "criado_em":
                return "lixo@@@"
            raise KeyError(key)

    monkeypatch.setattr(svc, "ultimo_backup_evento", lambda **kwargs: _FakeLatest2())
    items = svc._collect_operational()
    assert not any(item["chave"] == "backup:stale" for item in items)


def test_finalizacao_automatica_antes_do_corte():
    d, db = _db()
    import os as _os

    _os.environ["FOLHA_PONTO_CENTRAL_START_DATE"] = "2026-06-01"

    from nucleo.database import get_conn
    from servicos import central_trabalho_service as svc
    from servicos.tablet_piloto_db import init_tablet_piloto_db

    init_tablet_piloto_db()

    with get_conn() as conn:
        _seed_item(conn, "chave-velha", "operacao", "checklist", "Item velho",
                   setor="Operacao", fid=None, status="aberta")
        conn.execute(
            "UPDATE central_trabalho_itens SET detectado_em='2026-01-01T00:00:00' WHERE chave='chave-velha'"
        )
        conn.commit()

    from nucleo.database import set_current_session

    set_current_session("admin", "admin", None)
    svc.refresh_work_center()
    row = get_conn().execute(
        "SELECT status, concluido_em FROM central_trabalho_itens WHERE chave='chave-velha'"
    ).fetchone()
    assert row["status"] == "resolvida"
    assert row["concluido_em"]


def test_list_work_items_ativas_e_prazo_atrasado():
    d, db = _db()
    from datetime import datetime, timedelta

    from nucleo.database import get_conn, set_current_session
    from servicos.central_trabalho_service import list_work_items

    passado = (datetime.now() - timedelta(days=1)).isoformat()
    presente = (datetime.now() + timedelta(days=5)).isoformat()
    with get_conn() as conn:
        _seed_item(conn, "chave-atrasada", "operacao", "checklist", "Item atrasado",
                   setor="Operacao", fid=None, status="aberta")
        _seed_item(conn, "chave-normal", "operacao", "checklist", "Item normal",
                   setor="Operacao", fid=None, status="aberta")
        conn.execute(
            "UPDATE central_trabalho_itens SET prazo=? WHERE chave='chave-atrasada'",
            (passado,),
        )
        conn.execute(
            "UPDATE central_trabalho_itens SET prazo=? WHERE chave='chave-normal'",
            (presente,),
        )
        conn.commit()

    set_current_session("admin", "admin", None)
    items = list_work_items("ativas", 10)
    assert any(item["chave"] == "chave-atrasada" for item in items)
    atrasada = [i for i in items if i["chave"] == "chave-atrasada"][0]
    assert atrasada["atrasada"] is True
    normal = [i for i in items if i["chave"] == "chave-normal"][0]
    assert normal["atrasada"] is False


def test_update_work_item_fora_do_escopo():
    d, db = _db()
    import nucleo.security_integrity as security_integrity
    from nucleo.database import get_conn, set_current_session

    _add_funcionario()

    with get_conn() as conn:
        _seed_item(conn, "chave-escopo", "operacao", "checklist", "Item escopo",
                   setor="Financeiro", fid=None, status="aberta")
        conn.commit()

    from modelos.usuarios_model import add_usuario

    add_usuario("gestor.finx", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='gestor.finx'").fetchone()[0])
        conn.execute("UPDATE usuarios SET profile_key='gestor_setor' WHERE id=?", (uid,))
        conn.execute(
            "INSERT OR IGNORE INTO usuario_escopos (username, escopo_tipo, escopo_valor) VALUES ('gestor.finx', 'setor', 'Financeiro')"
        )
        conn.commit()
    with get_conn() as conn:
        security_integrity.sign_user(conn, uid)


    set_current_session("gestor.finx", "padrao", None)
    from servicos.central_trabalho_service import update_work_item

    row = get_conn().execute(
        "SELECT id FROM central_trabalho_itens WHERE chave='chave-escopo'"
    ).fetchone()
    with __import__("pytest").raises(PermissionError):
        update_work_item(int(row["id"]), {"status": "resolvida"}, actor="gestor.finx")


def test_work_center_start_date_invalida():
    from servicos import central_trabalho_service as svc

    os_environ = __import__("os").environ
    old = os_environ.get("FOLHA_PONTO_CENTRAL_START_DATE")
    try:
        os_environ["FOLHA_PONTO_CENTRAL_START_DATE"] = "lixo@@@"
        d = svc.work_center_start_date()
        assert d == svc.DEFAULT_WORK_CENTER_START_DATE
    finally:
        if old is None:
            os_environ.pop("FOLHA_PONTO_CENTRAL_START_DATE", None)
        else:
            os_environ["FOLHA_PONTO_CENTRAL_START_DATE"] = old


def test_refresh_fora_do_escopo_com_registros_incompletos():
    from nucleo.database import close_all_connections
    close_all_connections()

    d, db = _db()
    import os as _os

    _os.environ["FOLHA_PONTO_CENTRAL_START_DATE"] = "2020-01-01"

    from nucleo.database import get_conn, set_current_session
    from servicos.central_trabalho_service import list_work_items, refresh_work_center
    from servicos.tablet_piloto_db import init_tablet_piloto_db

    init_tablet_piloto_db()
    fid_op = _add_funcionario(cpf="39053344705", nome="Opscop OP", departamento="Operacao")
    fid_fin = _add_funcionario(cpf="11144477735", nome="Opscop FIN", departamento="Financeiro")

    # Setup data - close connection before calling refresh_work_center
    with get_conn() as conn:
        from modelos.ponto_model import upsert_registro

        upsert_registro(fid_op, "2026-01-05", "08:00", "", "", "", "", "", "Trabalho", conn=conn)
        upsert_registro(fid_fin, "2026-01-05", "09:00", "", "", "", "", "", "Trabalho", conn=conn)
        conn.execute(
            """INSERT INTO justificativas_ponto
               (funcionario_id, data, tipo, descricao, status, criado_em)
               VALUES (?, '2026-01-05', 'falta', 'falta fin', 'pendente', '2026-01-05T00:00:00')""",
            (fid_fin,),
        )
        conn.execute(
            """INSERT INTO portal_solicitacoes_cadastrais
               (protocolo, funcionario_id, campo, valor_solicitado, status, criado_em, atualizado_em)
               VALUES ('PROT-SCOPE-1', ?, 'email', 'f@x.y', 'pendente', '2026-01-05T08:00:00', '2026-01-05T08:00:00')""",
            (fid_fin,),
        )
        conn.execute(
            """INSERT INTO contestacoes_espelho
               (funcionario_id, mes, ano, motivo, status, criado_em, atualizado_em)
               VALUES (?, 1, 2026, 'contestacao fin', 'aberta', '2026-01-05T00:00:00', '2026-01-05T00:00:00')""",
            (fid_fin,),
        )
        conn.execute(
            """INSERT INTO alertas_analytics
               (funcionario_id, departamento, tipo_alerta, severidade, titulo, descricao, mes, ano, resolvido)
               VALUES (?, 'Financeiro', 'absenteismo', 'warning', 'Alerta Fin', 'x', 1, 2026, 0)""",
            (fid_fin,),
        )
        conn.commit()
    # Connection closed here

    # usuario com escopo somente da Operacao
    import nucleo.security_integrity as security_integrity
    from modelos.usuarios_model import add_usuario, grant_permission

    add_usuario("gestor.sc", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='gestor.sc'").fetchone()[0])
        conn.execute("UPDATE usuarios SET profile_key='gestor_setor' WHERE id=?", (uid,))
        conn.execute(
            "INSERT OR IGNORE INTO usuario_escopos (username, escopo_tipo, escopo_valor) VALUES ('gestor.sc', 'setor', 'Operacao')"
        )
        conn.commit()
    with get_conn() as conn:
        security_integrity.sign_user(conn, uid)
    grant_permission("gestor.sc", "portal.ponto.view")
    set_current_session("gestor.sc", "padrao", None)
    # All connections closed

    items = refresh_work_center()  # Uses its own get_conn()
    assert isinstance(items, list)

    set_current_session("gestor.sc", "padrao", None)
    scoped = list_work_items("todas", 500)
    assert not any(item.get("setor") == "Financeiro" for item in scoped)
    # o ponto incompleto da Operacao deve aparecer
    assert any(item["origem"] == "ponto" for item in scoped)


def test_refresh_job_failed_e_batida_tablet_fora_do_escopo():
    d, db = _db()
    import os as _os

    _os.environ["FOLHA_PONTO_CENTRAL_START_DATE"] = "2020-01-01"

    from nucleo.database import get_conn, set_current_session
    from servicos.central_trabalho_service import list_work_items, refresh_work_center
    from servicos.tablet_piloto_db import init_tablet_piloto_db

    init_tablet_piloto_db()
    _add_funcionario()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO job_queue
               (job_type, payload_json, status, priority, created_by, scheduled_for, updated_at, last_error)
               VALUES ('analytics.invalidate_cache', '{}', 'failed', 50, 'teste', '2026-01-05T00:00:00', '2026-01-05T00:00:00', 'erro sintetico')"""
        )
        conn.execute(
            """INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, cargo, departamento)
               VALUES (999999, 'Inativo X', 'Oper', 'Operacao')"""
        )
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa)
               VALUES ('Kiosque SC', 'dev-sc', 'hash', 'ativo', 'Sede', -23.0, -46.0)"""
        )
        disp = conn.execute(
            "SELECT id FROM tablet_dispositivos WHERE identificador_unico='dev-sc'"
        ).fetchone()[0]
        conn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local,
                criado_em, latitude, longitude, precisao_metros, status_revisao)
               VALUES ('u-sc-1', 999999, ?, '2026-01-05T08:00:00', '2026-01-05T08:00:00',
                       -23.0, -46.0, 10.0, 'pendente')""",
            (disp,),
        )
        conn.commit()

    set_current_session("admin", "admin", None)
    refresh_work_center()
    all_items = list_work_items("todas", 500)
    assert any(item["tipo"] == "job_falho" for item in all_items)
    assert not any(item["origem"] == "ponto_facial" for item in all_items)


def test_lista_gestor_visibilidade_setor_sem_escopo():
    d, db = _db()
    from nucleo.database import get_conn, set_current_session

    _add_funcionario()
    with get_conn() as conn:
        _seed_item(conn, "chave-geral", "ponto", "checklist", "Item Setor OP",
                   setor="Operacao", fid=None, status="aberta")
        _seed_item(conn, "chave-fin", "ponto", "checklist", "Item Setor FIN",
                   setor="Financeiro", fid=None, status="aberta")
        conn.commit()

    import nucleo.security_integrity as security_integrity
    from modelos.usuarios_model import add_usuario, grant_permission

    add_usuario("gestor.sec", os.environ["FOLHA_PONTO_SENHA_TESTE"], "padrao")
    with get_conn() as conn:
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='gestor.sec'").fetchone()[0])
        conn.execute("UPDATE usuarios SET profile_key='gestor_setor' WHERE id=?", (uid,))
        conn.execute(
            "INSERT OR IGNORE INTO usuario_escopos (username, escopo_tipo, escopo_valor) VALUES ('gestor.sec', 'setor', 'Operacao')"
        )
        conn.commit()
    with get_conn() as conn:
        security_integrity.sign_user(conn, uid)
    grant_permission("gestor.sec", "portal.ponto.view")
    set_current_session("gestor.sec", "padrao", None)
    from servicos.central_trabalho_service import list_work_items

    items = list_work_items("todas", 500)
    assert any(item["chave"] == "chave-geral" for item in items)
    assert not any(item["chave"] == "chave-fin" for item in items)


def test_list_work_items_prazo_invalido():
    d, db = _db()
    from nucleo.database import get_conn, set_current_session

    _add_funcionario()
    with get_conn() as conn:
        _seed_item(conn, "chave-prazo", "operacao", "checklist", "Item prazo lixo",
                   setor="Operacao", fid=None, status="aberta")
        conn.execute(
            "UPDATE central_trabalho_itens SET prazo='lixo@@@' WHERE chave='chave-prazo'"
        )
        conn.commit()

    set_current_session("admin", "admin", None)
    from servicos.central_trabalho_service import list_work_items

    items = list_work_items("todas", 10)
    item = [i for i in items if i["chave"] == "chave-prazo"][0]
    assert item["atrasada"] is False
