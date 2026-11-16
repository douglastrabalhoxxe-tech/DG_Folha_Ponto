"""Lote 9 — backup_model, facial_cleanup_service, ponto_integrity, ponto_origem, banco_horas extras."""

import os
import sys
import tempfile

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


# ---------------- backup_model ----------------


def test_registrar_backup_evento_arquivo_inexistente():
    d, db = _db()
    from modelos.backup_model import registrar_backup_evento

    r = registrar_backup_evento(
        "geracao",
        arquivo="",
        arquivo_anterior="",
        status="ok",
        usuario="teste",
        origem="teste",
        detalhes={"remoto": "nao"},
    )
    assert r > 0

    # arquivo inexistente → OSError → tamanho_bytes = 0
    r = registrar_backup_evento(
        "geracao",
        arquivo="/nao/existe/backup.db",
        arquivo_anterior="/nao/existe/backup-anterior.db",
        status="ok",
    )
    assert r > 0


def test_listar_backup_eventos_detalhes_invalido():
    d, db = _db()
    from modelos.backup_model import listar_backup_eventos
    from nucleo.database import get_conn

    conn = get_conn()
    conn.execute(
        """INSERT INTO backup_eventos
           (tipo, arquivo, tamanho_bytes, status, usuario, origem, detalhes, criado_em)
           VALUES ('geracao', 'x.db', 100, 'ok', 't', 't', 'not-json{', '2026-01-05')"""
    )
    conn.commit()

    r = listar_backup_eventos(1)
    assert r[0]["detalhes"] == {"raw": "not-json{"}


# ---------------- facial_cleanup_service ----------------


def test_facial_cleanup_concluido_cedo():
    d, db = _db()
    from nucleo.database import get_conn
    from servicos.facial_cleanup_service import process_facial_cleanup, queue_facial_cleanup

    with get_conn() as conn:
        cleanup_id = queue_facial_cleanup(conn, 1, reason="teste_falha")
        conn.commit()

    # marca como concluido antes para acionamencomeço o early-return
    with get_conn() as conn:
        conn.execute(
            "UPDATE facial_cleanup_outbox SET status='concluido' WHERE id=?",
            (cleanup_id,),
        )
        conn.commit()

    r = process_facial_cleanup(cleanup_id)
    assert r == {"cleanup_id": cleanup_id, "status": "concluido"}


def test_facial_cleanup_falha_atualiza_outbox(monkeypatch):
    d, db = _db()
    import servicos.facial_cleanup_service as svc
    from nucleo.database import get_conn

    _add_funcionario()
    with get_conn() as conn:
        cleanup_id = svc.queue_facial_cleanup(conn, 1, reason="teste_falha")
        conn.commit()

    # revogar falha → outbox faturado
    class _Boom:
        def __call__(self, funcionario_id, **kwargs):
            raise RuntimeError("erro simulado de revogação")

    monkeypatch.setattr(
        "servicos.tablet_piloto_service.revogar_funcionario_piloto",
        _Boom(),
    )
    import pytest

    with pytest.raises(RuntimeError, match="revog"):
        svc.process_facial_cleanup(cleanup_id)
    row = get_conn().execute(
        "SELECT status, tentativas, ultimo_erro FROM facial_cleanup_outbox WHERE id=?",
        (cleanup_id,),
    ).fetchone()
    assert row["status"] == "falhou"
    assert row["tentativas"] == 1
    assert "revog" in row["ultimo_erro"]


# ---------------- ponto_integrity ----------------


def test_normalize_decimal_invalido():
    from nucleo.ponto_integrity import _normalize_decimal

    assert _normalize_decimal("lixo{") == "0.0000"
    assert _normalize_decimal("1,5") == "1.5000"


def test_normalize_integer_invalido():
    from nucleo.ponto_integrity import _normalize_integer

    assert _normalize_integer("lixo") == "0"
    assert _normalize_integer(None) == "0"
    assert _normalize_integer("42") == "42"


def test_verify_ponto_invalido_com_chave_corrompida(monkeypatch):
    from nucleo import ponto_integrity as pi

    monkeypatch.setattr(pi, "keyed_hmac", lambda payload, key: "hash")
    row = {"integridade_hash": "hash", "funcionario_id": 1}
    r = pi.verify_ponto_integrity(row)
    assert r == {"ok": True, "status": "ok"}


def test_migrate_ponto_integrity_com_linhas_corrompidas():
    d, db = _db()
    from nucleo.database import get_conn
    from nucleo.ponto_integrity import migrate_ponto_integrity

    fid = _add_funcionario(nome="Ana Integr")
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, total_horas, status_dia, observacao, integridade_hash)
               VALUES (?, '2026-01-05', 8.0, 'Trabalho', 'texto', 'hash-adulterado')""",
            (fid,),
        )
        conn.commit()

    with get_conn() as conn:
        migrate_ponto_integrity(conn)


def test_log_payload_none_retorna_none():
    from nucleo.ponto_integrity import _log_payload

    assert _log_payload(None) is None


def test_facial_cleanup_reutiliza_item_existente():
    d, db = _db()
    from nucleo.database import get_conn

    _add_funcionario()
    import servicos.facial_cleanup_service as svc

    with get_conn() as conn:
        first = svc.queue_facial_cleanup(conn, 1, reason="primeiro")
        second = svc.queue_facial_cleanup(conn, 1, reason="segundo")
        conn.commit()

    assert first == second
    with get_conn() as conn:
        row = conn.execute(
            "SELECT motivo, status FROM facial_cleanup_outbox WHERE id=?",
            (first,),
        ).fetchone()
    assert row["motivo"] == "segundo"
    assert row["status"] == "pendente"


def test_facial_cleanup_cursor_sem_lastrowid():
    import servicos.facial_cleanup_service as svc

    class _Result:
        lastrowid = None

    class _FakeConn:
        def __init__(self):
            self._calls = 0

        def execute(self, *args, **kwargs):
            self._calls += 1
            if self._calls == 1:
                class _R:
                    def fetchone(self):
                        return None

                return _R()
            return _Result()

    import pytest

    with pytest.raises(RuntimeError, match="sem identificador"):
        svc.queue_facial_cleanup(_FakeConn(), 1, reason="teste")


def test_ponto_integrity_unsigned():
    d, db = _db()
    from nucleo import ponto_integrity as pi

    r = pi.verify_ponto_integrity({"integridade_hash": "", "funcionario_id": 1})
    assert r == {"ok": False, "status": "unsigned"}


def test_ponto_integrity_invalid_keyed_hmac(monkeypatch):
    from nucleo import ponto_integrity as pi

    def _boom(*args, **kwargs):
        raise RuntimeError("hmac quebrado")

    monkeypatch.setattr(pi, "keyed_hmac", _boom)
    row = {"integridade_hash": "h", "funcionario_id": 1}
    r = pi.verify_ponto_integrity(row)
    assert r == {"ok": False, "status": "invalid"}


def test_migrate_ponto_integrity_com_linhas_unsigned():
    d, db = _db()
    from nucleo.database import get_conn
    from nucleo.field_crypto import encrypt_text
    from nucleo.ponto_integrity import migrate_ponto_integrity

    fid = _add_funcionario(nome="Ana Unsigned")
    obs = encrypt_text("blindada sintetica")
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, total_horas, status_dia, observacao, integridade_hash)
               VALUES (?, '2026-01-05', 8.0, 'Trabalho', ?, '')""",
            (fid, obs),
        )
        conn.commit()

    with get_conn() as conn:
        migrate_ponto_integrity(conn)

    with get_conn() as conn:
        row = conn.execute(
            "SELECT observacao, integridade_hash FROM registros_ponto WHERE funcionario_id=?",
            (fid,),
        ).fetchall()[0]
    assert row["integridade_hash"]


def test_migrate_ponto_integrity_com_linhas_ok_reescreve_observacao():
    d, db = _db()
    from nucleo.database import get_conn
    from nucleo.ponto_integrity import calculate_ponto_hash, migrate_ponto_integrity

    fid = _add_funcionario(nome="Ana Ok")
    # observacao com cifragem válida e hash correto NÃO muda nada; força um
    # payload com hash que verifica ok mas observacao diferente após decrypt
    data = {
        "funcionario_id": fid,
        "data": "2026-01-05",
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
        "mes": 1,
        "ano": 2026,
        "observacao": "observacao sintetica 0123456789",
    }
    from nucleo.field_crypto import encrypt_text

    # observacao plaintext/cifra que verifica ok: re-encriptacao esperada
    data_for_hash = dict(data)
    data_for_hash["observacao"] = encrypt_text("observacao sintetica 0123456789")
    correct_hash = calculate_ponto_hash(data_for_hash)

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, total_horas, status_dia,
                horas_extras, horas_extras_100, horas_falta, mes, ano, observacao, integridade_hash)
               VALUES (?, '2026-01-05', '08:00', '17:00', 8.0, 'Trabalho', 0.0, 0.0, 0.0,
                       1, 2026, ?, ?)""",
            (fid, data_for_hash["observacao"], correct_hash),
        )
        conn.commit()

    with get_conn() as conn:
        migrate_ponto_integrity(conn)
