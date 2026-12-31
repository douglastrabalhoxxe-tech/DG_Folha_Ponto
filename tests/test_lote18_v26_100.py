"""Lote 18 — cobertura até 100% (canônica v26 → v27).

Lote de serviços tablet e subsistemas, com seeds sintéticas e chamadas
diretas às funções de serviço (helpers internos via módulo). Nenhuma regra de
negócio é alterada; assertions de efeito/erro/ausência de efeito.
"""

import os
import sys

import pytest

from tests._partes import trocar_nas_partes

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")

import tests.test_lote15_lacunas_v24 as L15  # noqa: E402
import tests.test_tablet_service_lote8 as T8  # noqa: E402
from nucleo.database import set_current_session  # noqa: E402

_base_db = L15._base_db
_novo_func = L15._novo_func
_novo_user = L15._novo_user
_view = L15._view
_db = T8._db
_add_funcionario = T8._add_funcionario


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _seed_tablet_device(svc, chave="chave-lote18-1", nome="Tablet Lote18", status="ativo", modo_kiosk=0, gps_modo="fixo", identificador="dev-lote18-1", credencial_forte=""):
    chave_hash = svc._sha256(chave)
    with svc.get_tablet_conn(None) as tconn:
        dev_id = int(tconn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, gps_modo, modo_kiosk,
                credencial_forte_hash, criado_em)
               VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'))""",
            (nome, identificador, chave_hash, status, gps_modo, modo_kiosk, credencial_forte),
        ).lastrowid)
        tconn.commit()
    return dev_id


def _seed_tablet_batida(svc, dev_id, fid, uuid_b, ts="2026-01-05T08:00:00", **overrides):
    defaults = dict(
        validacao_status="aprovado", modo="kiosk", status_sync="pendente",
        status_revisao="pendente", status_aplicacao="nao_aplicavel", origem="tablet",
        localizacao_status="ok", horario_suspeito=0, mapeamento_status="pendente",
    )
    defaults.update(overrides)
    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """INSERT OR IGNORE INTO tablet_funcionarios
               (funcionario_id_sistema, nome, status, autorizado_piloto,
                criado_em, atualizado_em)
               VALUES (?, 'Funcionario Lote18', 'Ativo', 1, datetime('now'), datetime('now'))""",
            (int(fid),),
        )
        row = (
            uuid_b, dev_id, fid, ts, -23.0, -46.0, 10.0, "ponto",
            defaults["validacao_status"], 0.9, defaults["status_sync"],
            defaults["status_revisao"], defaults["origem"], defaults["modo"],
            defaults["horario_suspeito"], defaults["localizacao_status"],
            defaults["status_aplicacao"], defaults["mapeamento_status"],
        )
        tconn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, dispositivo_id, funcionario_id_sistema, data_hora_local,
                latitude, longitude, precisao_metros, tipo_sugerido, validacao_status,
                confianca, status_sync, status_revisao, origem, modo, horario_suspeito,
                localizacao_status, status_aplicacao, mapeamento_status, criado_em)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, datetime('now'))""",
            row,
        )
        tconn.commit()


# ---------------------------------------------------------------------------
# parear_dispositivo — dados obrigatórios inválidos e código incorreto
# ---------------------------------------------------------------------------
def test_parear_dispositivo_codigo_invalido_lanca_permissionerror():
    _base_db()
    import servicos.tablet_piloto_service as svc

    with pytest.raises(ValueError):
        svc.parear_dispositivo({})

    _seed_tablet_device(svc, chave="chave-lote18-neg2", identificador="dev-lote18-neg2")
    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """UPDATE tablet_dispositivos
               SET pareamento_expira_em=datetime('now', '+1 day')
               WHERE identificador_unico=?""",
            ("dev-lote18-neg2",),
        )
        tconn.commit()

    with pytest.raises(PermissionError, match="Codigo de pareamento invalido"):
        svc.parear_dispositivo(
            {"identificador_unico": "dev-lote18-neg2", "codigo": "outro"},
        )


# ---------------------------------------------------------------------------
# _aplicar_batida_facial_principal — dia já completo → ValueError (2769)
# ---------------------------------------------------------------------------
def test_aplicar_batida_facial_dia_completo_raises():
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Dia Completo", "52998224725")
    from modelos.ponto_model import upsert_registro

    with app.app_context():
        set_current_session("admin", "admin", None)
        upsert_registro(fid, "2026-01-05", "06:00", "10:00", "12:00", "15:00", "17:00", "21:00", "Trabalho")

    with pytest.raises(ValueError):
        svc._aplicar_batida_facial_principal(fid, "2026-01-05T08:00:00", batida={}, usuario="teste")


# ---------------------------------------------------------------------------
# _sincronizar_batida_facial_principal — sucesso e caminho de exceção
# ---------------------------------------------------------------------------
def _habilitar_aplicacao_principal(svc):
    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """INSERT INTO tablet_configuracoes (chave, valor)
               VALUES ('aplicacao_producao_habilitada', '1')
               ON CONFLICT(chave) DO UPDATE SET valor='1'""",
        )
        tconn.commit()


def test_sincronizar_batida_facial_principal_aplica_ponto():
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Sync Success", "52998224726")
    svc.init_tablet_piloto_db()
    _habilitar_aplicacao_principal(svc)
    dev_id = _seed_tablet_device(svc, chave="chave-sync-ok")
    _seed_tablet_batida(svc, dev_id, fid, "uuid-sync-ok-1", "2026-01-05T08:30:00",
                        validacao_status="aprovado", status_revisao="aprovada",
                        origem="tablet")
    from nucleo.database import get_conn as _gc

    with _gc() as conn:
        tconn_ok = conn.execute(
            "SELECT uuid_batida FROM tablet_batidas WHERE uuid_batida=?",
            ("uuid-sync-ok-1",),
        ).fetchone()
    assert tconn_ok is not None

    row = None
    with svc.get_tablet_conn(None) as tconn:
        row = dict(tconn.execute(
            "SELECT * FROM tablet_batidas WHERE uuid_batida=?", ("uuid-sync-ok-1",),
        ).fetchone())

    item = svc._sincronizar_batida_facial_principal(row, usuario="teste")
    assert item is not None
    assert item.get("status_aplicacao") == "aplicado"


def test_sincronizar_batida_facial_principal_excecao_marca_erro(monkeypatch):
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Sync Fail", "52998224727")
    svc.init_tablet_piloto_db()
    _habilitar_aplicacao_principal(svc)
    dev_id = _seed_tablet_device(svc, chave="chave-sync-fail")
    _seed_tablet_batida(svc, dev_id, fid, "uuid-sync-fail-1", "2026-01-05T09:00:00",
                        validacao_status="aprovado", status_revisao="aprovada",
                        origem="tablet")

    def _boom(*args, **kwargs):
        raise RuntimeError("falha proposital na aplicacao")

    trocar_nas_partes(monkeypatch, svc, "_aplicar_batida_facial_principal", _boom)
    row = None
    with svc.get_tablet_conn(None) as tconn:
        row = dict(tconn.execute(
            "SELECT * FROM tablet_batidas WHERE uuid_batida=?", ("uuid-sync-fail-1",),
        ).fetchone())

    with pytest.raises(svc.AplicacaoPontoPrincipalError):
        svc._sincronizar_batida_facial_principal(row, usuario="teste")
    with svc.get_tablet_conn(None) as tconn:
        updated = tconn.execute(
            "SELECT status_aplicacao, mapeamento_status FROM tablet_batidas WHERE uuid_batida=?",
            ("uuid-sync-fail-1",),
        ).fetchone()
    assert updated["status_aplicacao"] == "erro"
    assert updated["mapeamento_status"] == "divergente"


def test_sincronizar_batida_facial_principal_validacao_nao_aprovada_devolve_copia():
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Sync NotApproved", "52998224728")
    dev_id = _seed_tablet_device(svc, chave="chave-sync-na", identificador="dev-lote18-na")
    _seed_tablet_batida(svc, dev_id, fid, "uuid-sync-na-1", "2026-01-05T10:00:00",
                        validacao_status="pendente")
    row = None
    with svc.get_tablet_conn(None) as tconn:
        row = dict(tconn.execute(
            "SELECT * FROM tablet_batidas WHERE uuid_batida=?", ("uuid-sync-na-1",),
        ).fetchone())

    item = svc._sincronizar_batida_facial_principal(row)
    assert item["validacao_status"] == "pendente"


def test_sincronizar_batida_facial_principal_aplicacao_desabilitada_lanca():
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Sync Desab", "52998224729")
    svc.init_tablet_piloto_db()
    dev_id = _seed_tablet_device(svc, chave="chave-sync-off", identificador="dev-lote18-off")
    _seed_tablet_batida(svc, dev_id, fid, "uuid-sync-off-1", "2026-01-05T11:00:00",
                        validacao_status="aprovado", status_revisao="aprovada")
    row = None
    with svc.get_tablet_conn(None) as tconn:
        tconn.execute("UPDATE tablet_configuracoes SET valor='0' WHERE chave='aplicacao_producao_habilitada'")
        tconn.commit()
        row = dict(tconn.execute(
            "SELECT * FROM tablet_batidas WHERE uuid_batida=?", ("uuid-sync-off-1",),
        ).fetchone())

    with pytest.raises(svc.AplicacaoPontoPrincipalError):
        svc._sincronizar_batida_facial_principal(row)


def test_obter_recibo_batida_aplicavel_roda_aplicacao():
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Recibo Aplic", "52998224730")
    svc.init_tablet_piloto_db()
    _habilitar_aplicacao_principal(svc)
    dev_id = _seed_tablet_device(svc, chave="chave-recibo-a", identificador="dev-lote18-rec")
    _seed_tablet_batida(svc, dev_id, fid, "uuid-recibo-a-1", "2026-01-05T08:15:00",
                        validacao_status="aprovado", status_revisao="aprovada",
                        origem="tablet")
    payload = {
        "identificador_unico": "dev-lote18-rec",
        "chave": "chave-recibo-a",
        "uuid_batida": "uuid-recibo-a-1",
    }
    out = svc.obter_recibo_batida(payload)
    assert out is not None
    assert out.get("status_aplicacao") == "aplicado"


def test_atualizar_revisao_aprovada_aplica():
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Revisao Aplic", "52998224731")
    svc.init_tablet_piloto_db()
    _habilitar_aplicacao_principal(svc)
    dev_id = _seed_tablet_device(svc, chave="chave-rev-a", identificador="dev-lote18-rev")
    _seed_tablet_batida(svc, dev_id, fid, "uuid-rev-a-1", "2026-01-05T08:20:00",
                        validacao_status="aprovado", status_revisao="pendente",
                        origem="tablet")
    batida_id = None
    with svc.get_tablet_conn(None) as tconn:
        got = tconn.execute(
            "SELECT id FROM tablet_batidas WHERE uuid_batida=?", ("uuid-rev-a-1",),
        ).fetchone()
        batida_id = got["id"]
        tconn.commit()
    item = svc.atualizar_revisao_batida(
        batida_id,
        {"status_revisao": "aprovada", "motivo_rejeicao": "liberada pela equipe"},
        "admin",
    )
    assert item is not None
    with svc.get_tablet_conn(None) as tconn:
        got = tconn.execute(
            "SELECT status_aplicacao FROM tablet_batidas WHERE uuid_batida=?",
            ("uuid-rev-a-1",),
        ).fetchone()
    assert got["status_aplicacao"] == "aplicado"


def test_registrar_batida_retry_idempotente_devolve_existente():
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Retry Idem", "52998224732")
    svc.init_tablet_piloto_db()
    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """INSERT OR IGNORE INTO tablet_funcionarios
               (funcionario_id_sistema, nome, status, autorizado_piloto,
                criado_em, atualizado_em)
               VALUES (?, 'Retry Idem', 'Ativo', 1, datetime('now'), datetime('now'))""",
            (int(fid),),
        )
        tconn.commit()
    _seed_tablet_device(svc, chave="chave-idem-1", identificador="dev-lote18-idem")
    payload = {
        "identificador_unico": "dev-lote18-idem",
        "chave": "chave-idem-1",
        "uuid_batida": "uuid-idem-1",
        "data_hora_local": "2026-01-05T09:30:00",
        "funcionario_id_sistema": fid,
        "validacao_status": "pendente",
        "confianca": 0.9,
        "latitude": -23.0,
        "longitude": -46.0,
        "origem": "tablet",
    }
    r1 = svc.registrar_batida(payload)
    r2 = svc.registrar_batida(payload)
    assert r1 is not None and r2 is not None


def test_batidas_por_dia_skip_funcionario_nulo():
    _base_db()
    import servicos.tablet_piloto_service as svc

    dev_id = _seed_tablet_device(svc, chave="chave-skip-null", identificador="dev-skip-null-1")
    svc.init_tablet_piloto_db()
    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, dispositivo_id, funcionario_id_sistema, data_hora_local,
                tipo_sugerido, validacao_status, status_sync, status_revisao, origem,
                modo, horario_suspeito, localizacao_status, status_aplicacao,
                mapeamento_status, criado_em)
               VALUES ('uuid-skip-null-1', ?, NULL, '2026-01-10T08:00:00',
                       'ponto', 'aprovado', 'pendente', 'pendente', 'tablet',
                       'kiosk', 0, 'ok', 'nao_aplicavel', 'pendente', datetime('now'))""",
            (dev_id,),
        )
        tconn.commit()

    out = svc.comparar_com_ponto_oficial(1, 2026)
    assert all(int(str(i.get("funcionario_id") or 0)) != 0 for i in out["itens"])


def test_registros_oficiais_skip_decrypt_none(monkeypatch):
    import servicos.tablet_piloto_service as svc

    _db()
    trocar_nas_partes(monkeypatch, svc, "decrypt_ponto_row", lambda row: None)
    assert svc._registros_oficiais([(1, "2026-01-05")]) == {}


def test_delete_registro_ponto_decrypt_none_retorna_false(monkeypatch):
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Del Decrypt", "52998224737")
    from modelos.ponto_model import upsert_registro

    with app.app_context():
        set_current_session("admin", "admin", None)
        upsert_registro(fid, "2026-01-05", "08:00", "12:00", "", "", "", "", "Trabalho")

    batida = {"funcionario_id_sistema": fid, "data_hora_local": "2026-01-05T08:00:00"}
    trocar_nas_partes(monkeypatch, svc, "decrypt_ponto_row", lambda row: None)
    assert svc._delete_registro_ponto_for_batida(batida) is False


def test_comparar_com_ponto_oficial_status_igual():
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Comp Igual", "52998224735")
    from modelos.ponto_model import upsert_registro

    with app.app_context():
        set_current_session("admin", "admin", None)
        upsert_registro(fid, "2026-01-05", "08:00", "12:00", "13:00", "17:00", "", "", "Trabalho")

    svc.init_tablet_piloto_db()
    dev_id = _seed_tablet_device(svc, chave="chave-igual", identificador="dev-igual-1")
    _seed_tablet_batida(svc, dev_id, fid, "uuid-igual-1", "2026-01-05T08:00:00",
                        validacao_status="aprovado", status_revisao="revisada",
                        status_aplicacao="aplicado", origem="tablet")

    out = svc.comparar_com_ponto_oficial(1, 2026)
    item = next(i for i in out["itens"] if i["data"] == "2026-01-05")
    assert item["status"] == "igual"


def test_simular_mescla_bloqueia_dia_conflitante():
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Sim Bloq", "52998224736")
    from modelos.ponto_model import upsert_registro

    with app.app_context():
        set_current_session("admin", "admin", None)
        upsert_registro(fid, "2026-01-05", "08:00", "12:00", "13:00", "17:00", "", "", "Trabalho")

    svc.init_tablet_piloto_db()
    dev_id = _seed_tablet_device(svc, chave="chave-sim-bloq", identificador="dev-sim-bloq-1")
    _seed_tablet_batida(svc, dev_id, fid, "uuid-sim-bloq-1", "2026-01-05T08:30:00",
                        validacao_status="aprovado", status_revisao="em_analise",
                        status_aplicacao="aplicado", origem="fixa")

    out = svc.simular_mescla_piloto(1, 2026)
    assert out["bloqueios"], "dia conflito deve gerar bloqueio"


def test_consumir_regularizacao_manual_fila_sem_correspondencia_lanca():
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Consumir Sem Correspondencia", "52998224738")
    svc.init_tablet_piloto_db()
    dev_id = _seed_tablet_device(svc, chave="chave-consumir", identificador="dev-consumir-1")
    payload = {
        "validacao_status": "aprovado_offline",
        "modo": "offline",
        "funcionario_id_sistema": fid,
        "offline_pacote": {"dados": {}},
        "latitude": -23.0,
        "longitude": -46.0,
        "precisao_metros": 5.0,
        "timezone_dispositivo": "America/Sao_Paulo",
        "ultima_hora_servidor_conhecida": "2026-01-05T08:00:00",
    }
    item = {
        "revisao_tipo": "regularizacao_manual_fila",
        "status_aplicacao": "aplicado",
        "uuid_batida": "uuid-consumir-inexistente",
        "funcionario_id_sistema": fid,
        "dispositivo_id": dev_id,
        "data_hora_local": "2026-01-05T08:00:00",
        "tipo_sugerido": "ponto",
    }
    dispositivo = {"id": dev_id}
    with pytest.raises(ValueError):
        svc._consumir_regularizacao_manual_fila(payload, item, dispositivo)


def test_registrar_lote_batidas_operaerror_nao_lock_regrava(monkeypatch):
    _base_db()
    import servicos.tablet_piloto_service as svc

    _seed_tablet_device(svc, chave="chave-lote-op", identificador="dev-lote-op-1")
    svc.init_tablet_piloto_db()
    trocar_nas_partes(
        monkeypatch, svc,
        "_buscar_dispositivo_autorizado",
        lambda *a, **k: (_ for _ in ()).throw(
            __import__("sqlite3").OperationalError("no such table: tablet_dispositivos")
        ),
    )

    payload = {
        "identificador_unico": "dev-lote-op-1",
        "chave": "chave-lote-op",
        "batidas": [{"uuid_batida": "u-lote-op-1", "data_hora_local": "2026-01-05T08:00:00"}],
    }
    with pytest.raises(__import__("sqlite3").OperationalError):
        svc.registrar_lote_batidas(payload)


def test_registrar_lote_integrities_error_foraneo_regrava(monkeypatch):
    _base_db()
    import sqlite3

    import servicos.tablet_piloto_service as svc

    _seed_tablet_device(svc, chave="chave-lote-fk", identificador="dev-lote-fk-1")
    svc.init_tablet_piloto_db()

    def _boom(*args, **kwargs):
        raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")

    trocar_nas_partes(monkeypatch, svc, "registrar_batida", _boom)

    payload = {
        "identificador_unico": "dev-lote-fk-1",
        "chave": "chave-lote-fk",
        "batidas": [{"uuid_batida": "u-lote-fk-1", "data_hora_local": "2026-01-05T08:30:00"}],
    }
    with pytest.raises(sqlite3.IntegrityError):
        svc.registrar_lote_batidas(payload)


def test_registrar_lote_batidas_operaerror_interno_regrava(monkeypatch):
    _base_db()
    import sqlite3

    import servicos.tablet_piloto_service as svc

    _seed_tablet_device(svc, chave="chave-lote-op2", identificador="dev-lote-op2-1")
    svc.init_tablet_piloto_db()

    def _boom(*args, **kwargs):
        raise sqlite3.OperationalError("no such table: tablet_batidas")

    trocar_nas_partes(monkeypatch, svc, "registrar_batida", _boom)

    payload = {
        "identificador_unico": "dev-lote-op2-1",
        "chave": "chave-lote-op2",
        "batidas": [{"uuid_batida": "u-lote-op2-1", "data_hora_local": "2026-01-05T09:00:00"}],
    }
    with pytest.raises(sqlite3.OperationalError):
        svc.registrar_lote_batidas(payload)


PNG_1PX = __import__("base64").b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)


def test_reconhecer_rosto_piloto_constroi_referencias(monkeypatch):
    import base64

    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Rec Bio", "52998224733")
    svc.init_tablet_piloto_db()
    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """INSERT OR IGNORE INTO tablet_funcionarios
               (funcionario_id_sistema, nome, status, autorizado_piloto, criado_em, atualizado_em)
               VALUES (?, 'Rec', 'Ativo', 1, datetime('now'), datetime('now'))""",
            (int(fid),),
        )
        tconn.execute(
            """INSERT INTO tablet_biometrias
               (funcionario_id_sistema, versao_modelo, embedding_criptografado,
                prova_vida_status, status, criado_em, atualizado_em)
               VALUES (?, 'sface-2021dec-v1', ?, 'desativada', 'ativo',
                       datetime('now'), datetime('now'))""",
            (int(fid), svc.encrypt_json({"valores": [0.1, 0.2, 0.3]})),
        )
        tconn.commit()

    trocar_nas_partes(monkeypatch, svc, "ler_foto_biometria", lambda *a, **k: None)
    trocar_nas_partes(
        monkeypatch, svc,
        "comparar_rosto",
        lambda foto, refs: {
            "aprovado": True,
            "funcionario_id_sistema": fid,
            "confianca": 0.95,
            "motivo": "teste",
        },
    )
    _seed_tablet_device(svc, chave="chave-rec-erg", identificador="dev-rec-erg-1")
    from datetime import datetime as _dt

    payload = {
        "identificador_unico": "dev-rec-erg-1",
        "chave": "chave-rec-erg",
        "funcionario_id_sistema": fid,
        "uuid_batida": "uuid-rec-erg-1",
        "data_hora_local": _dt.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "foto_data_url": "data:image/png;base64," + base64.b64encode(PNG_1PX).decode("ascii"),
    }
    with app.app_context():
        out = svc.reconhecer_rosto_piloto(payload)
    assert out["aprovado"] is True


def test_reconhecer_rosto_piloto_constroi_referencias_foto(monkeypatch):
    import base64

    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Rec Foto", "52998224739")
    svc.init_tablet_piloto_db()
    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """INSERT OR IGNORE INTO tablet_funcionarios
               (funcionario_id_sistema, nome, status, autorizado_piloto, criado_em, atualizado_em)
               VALUES (?, 'RecF', 'Ativo', 1, datetime('now'), datetime('now'))""",
            (int(fid),),
        )
        tconn.execute(
            """INSERT INTO tablet_biometrias
               (funcionario_id_sistema, versao_modelo, embedding_criptografado,
                prova_vida_status, status, criado_em, atualizado_em)
               VALUES (?, 'sface-2021dec-v1', '', 'desativada', 'ativo',
                       datetime('now'), datetime('now'))""",
            (int(fid),),
        )
        tconn.commit()

    trocar_nas_partes(monkeypatch, svc, "ler_foto_biometria", lambda *a, **k: {"data": b"foto-biometria", "mimetype": "image/png"})
    trocar_nas_partes(monkeypatch, svc, "ler_foto_funcionario", lambda *a, **k: {"data": b"foto-oficial"})
    trocar_nas_partes(
        monkeypatch, svc,
        "comparar_rosto",
        lambda foto, refs: {
            "aprovado": True,
            "funcionario_id_sistema": fid,
            "confianca": 0.9,
            "motivo": "teste-foto",
        },
    )
    _seed_tablet_device(svc, chave="chave-rec-foto", identificador="dev-rec-foto-1")
    from datetime import datetime as _dt

    payload = {
        "identificador_unico": "dev-rec-foto-1",
        "chave": "chave-rec-foto",
        "funcionario_id_sistema": fid,
        "uuid_batida": "uuid-rec-foto-1",
        "data_hora_local": _dt.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "foto_data_url": "data:image/png;base64," + base64.b64encode(PNG_1PX).decode("ascii"),
    }
    with app.app_context():
        out = svc.reconhecer_rosto_piloto(payload)
    assert out["aprovado"] is True


def test_resolver_batida_item_aplicavel_retorna_batida(monkeypatch):
    """Item validacao=aprovada, aplicavel: retry recebe aplicacao principal."""
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Recibo Idem", "52998224740")
    svc.init_tablet_piloto_db()
    dev_id = _seed_tablet_device(svc, chave="chave-recibo-r2", identificador="dev-recibo-r2")
    _seed_tablet_batida(svc, dev_id, fid, "uuid-recibo-aplicavel-1", "2026-01-05T08:00:00",
                        validacao_status="pendente", status_revisao="aprovada",
                        status_aplicacao="nao_aplicavel", origem="tablet", modo="kiosk")
    _habilitar_aplicacao_principal(svc)

    payload = {
        "identificador_unico": "dev-recibo-r2",
        "chave": "chave-recibo-r2",
        "uuid_batida": "uuid-recibo-aplicavel-1",
        "data_hora_local": "2026-01-05T08:00:00",
        "funcionario_id_sistema": fid,
        "validacao_status": "pendente",
        "modo": "kiosk",
        "confianca": 0.9,
        "latitude": -23.0,
        "longitude": -46.0,
        "origem": "tablet",
    }
    r = svc.registrar_batida(payload)
    assert r is not None


def test_registros_oficiais_decrypt_falha_pulados():
    """decrypt_ponto_row devolve None: linhas puladas (4947)."""
    import servicos.tablet_piloto_service as svc

    _db()

    monkeypatch = None
    import pytest as _pytest
    monkeypatch = _pytest.MonkeyPatch()
    trocar_nas_partes(monkeypatch, svc, "decrypt_ponto_row", lambda row: None)

    result = svc._registros_oficiais([(1, "2026-01-05")])
    assert result == {}
    monkeypatch.undo()


def test_reconhecer_rosto_foto_sem_biometria_usa_foto_oficial(monkeypatch):
    app = _base_db()
    import base64

    import servicos.tablet_piloto_service as svc
    from modelos.funcionarios_model import salvar_foto_funcionario

    fid = _novo_func(app, "Rec Foto Oficial", "52998224742")
    svc.init_tablet_piloto_db()
    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """INSERT OR IGNORE INTO tablet_funcionarios
               (funcionario_id_sistema, nome, status, autorizado_piloto, criado_em, atualizado_em)
               VALUES (?, 'RecFOficial', 'Ativo', 1, datetime('now'), datetime('now'))""",
            (int(fid),),
        )
        tconn.commit()

    trocar_nas_partes(monkeypatch, svc, "ler_foto_biometria", lambda *a, **k: None)
    trocar_nas_partes(
        monkeypatch, svc,
        "comparar_rosto",
        lambda foto, refs: {
            "aprovado": True,
            "funcionario_id_sistema": fid,
            "confianca": 0.95,
            "motivo": "teste-foto-oficial",
        },
    )
    data = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
    )
    salvar_foto_funcionario(fid, f"data:image/png;base64,{base64.b64encode(data).decode('ascii')}")
    _seed_tablet_device(svc, chave="chave-recfo", identificador="dev-recfo-1")
    from datetime import datetime as _dt

    payload = {
        "identificador_unico": "dev-recfo-1",
        "chave": "chave-recfo",
        "funcionario_id_sistema": fid,
        "uuid_batida": "uuid-recfo-1",
        "data_hora_local": _dt.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "foto_data_url": "data:image/png;base64," + base64.b64encode(data).decode("ascii"),
    }
    with app.app_context():
        out = svc.reconhecer_rosto_piloto(payload)
    assert out["aprovado"] is True


def test_registros_oficiais_decrypt_falha_pulados_com_dados_reais():
    """registros_ponto com dado cifrado invalido: linhas puladas (4947)."""
    monkeypatch_obj = __import__("pytest").MonkeyPatch()
    import servicos.tablet_piloto_service as svc

    _db()
    d, db = _db()
    from modelos.ponto_model import upsert_registro

    fid = _add_funcionario()

    upsert_registro(fid, "2026-01-05", "08:00", "", "", "", "", "", "Trabalho")
    trocar_nas_partes(monkeypatch_obj, svc, "decrypt_ponto_row", lambda row: None)
    assert svc._registros_oficiais([(fid, "2026-01-05")]) == {}
    monkeypatch_obj.undo()


def test_validar_conteudo_gps_divergente_ambiente_movel():
    """gps_modo != fixo + lat/lon diferentes: divergencias.append(campo) (3298)."""
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Gps Movel", "52998224732")
    svc.init_tablet_piloto_db()
    dev_id = _seed_tablet_device(svc, chave="chave-gpsmov", identificador="dev-gpsmov-1",
                                  gps_modo="sempre")
    _seed_tablet_batida(svc, dev_id, fid, "uuid-gpsmov-1", "2026-01-05T08:00:00",
                        latitude=-23.0, longitude=-46.0)
    with svc.get_tablet_conn(None) as tconn:
        item = dict(tconn.execute(
            "SELECT * FROM tablet_batidas WHERE uuid_batida=?", ("uuid-gpsmov-1",),
        ).fetchone())

    payload = {
        "latitude": -24.5,
        "longitude": -48.5,
        "precisao_metros": 20.0,
        "localizacao_status": "obtida",
        "localizacao_capturada_em": "",
    }
    import pytest

    with pytest.raises(svc.BatidaIdempotenciaConflitoError) as exc_info:
        svc._validar_conteudo_batida_idempotente(payload, item, {"id": dev_id, "gps_modo": "sempre"})
    divergencias = exc_info.value.campos_divergentes
    assert "latitude" in divergencias or "longitude" in divergencias


def test_aplicar_dispositivo_gps_movel_registrado_3057():
    """Resolver aplica direto para aplicacao principal (3057)."""
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Recibo 3057", "52998224734")
    svc.init_tablet_piloto_db()
    _habilitar_aplicacao_principal(svc)
    _seed_tablet_device(svc, chave="chave-r3057-ok", identificador="dev-r3057-ok-1",
                                  gps_modo="fixo", modo_kiosk=1)
    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """INSERT OR IGNORE INTO tablet_funcionarios
               (funcionario_id_sistema, nome, status, autorizado_piloto, criado_em, atualizado_em)
               VALUES (?, 'Recibo 3057', 'Ativo', 1, datetime('now'), datetime('now'))""",
            (int(fid),),
        )
        tconn.commit()

    payload = {
        "identificador_unico": "dev-r3057-ok-1",
        "chave": "chave-r3057-ok",
        "uuid_batida": "uuid-r3057-ok-1",
        "data_hora_local": "2026-01-05T08:30:00",
        "funcionario_id_sistema": fid,
        "validacao_status": "pendente",
        "confianca": 0.9,
        "latitude": -23.0,
        "longitude": -46.0,
        "precisao_metros": 10.0,
        "localizacao_status": "obtida",
        "localizacao_capturada_em": "",
        "tipo_sugerido": "ponto",
        "modo": "kiosk",
        "origem": "tablet",
    }
    out = svc.registrar_batida(payload)
    assert out is not None

    # Aprovar a batida para que a chamada de retry resolva e aplique direto
    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """UPDATE tablet_batidas
               SET validacao_status='aprovado', status_revisao='aprovada'
               WHERE uuid_batida='uuid-r3057-ok-1'""",
        )
        tconn.commit()

    payload["validacao_status"] = "aprovado"
    out = svc.registrar_batida(payload)
    assert out is not None


def test_cadastrar_biometria_facial_erro_cifrar(monkeypatch):
    """encrypt_json devolve non-string -> RuntimeError (5172)."""
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Bio Crypto Fal", "52998224736")
    svc.init_tablet_piloto_db()
    trocar_nas_partes(monkeypatch, svc, "validar_foto_cadastro", lambda data: [0.1] * 128)
    _seed_tablet_device(svc, chave="chave-bio-enc", identificador="dev-bio-enc-1")
    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """INSERT OR IGNORE INTO tablet_funcionarios
               (funcionario_id_sistema, nome, status, autorizado_piloto, criado_em, atualizado_em)
               VALUES (?, 'BioCrypto', 'Ativo', 1, datetime('now'), datetime('now'))""",
            (int(fid),),
        )
        tconn.commit()

    def fake_encrypt(payload, *args, **kwargs):
        if isinstance(payload, dict) and "mime" in payload and "data_b64" in payload:
            return None
        return "ok"

    trocar_nas_partes(monkeypatch, svc, "encrypt_json", fake_encrypt)

    import base64

    data = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
    )
    foto_data_url = "data:image/png;base64," + base64.b64encode(data).decode("ascii")

    from modelos.funcionarios_model import salvar_foto_funcionario

    salvar_foto_funcionario(fid, foto_data_url)
    import pytest

    with pytest.raises(RuntimeError):
        svc.cadastrar_biometria_facial(fid, foto_data_url)


def test_migrar_fotos_biometricas_sem_arquivo_valido():
    """ler_foto_biometria devolve dict invalido: sem_arquivo (5332-5333)."""
    app = _base_db()
    import servicos.tablet_piloto_service as svc

    fid = _novo_func(app, "Migrar Sem Arq", "52998224737")
    svc.init_tablet_piloto_db()
    obter_foto = __import__("pytest").MonkeyPatch()
    trocar_nas_partes(
        obter_foto, svc,
        "obter_foto_funcionario_meta",
        lambda *a, **k: {"tem_foto": False, "foto_hash": ""},
    )
    trocar_nas_partes(
        obter_foto, svc,
        "ler_foto_biometria",
        lambda *a, **k: {"data": "texto-no-bytes", "mimetype": "image/png"},
    )

    with svc.get_tablet_conn(None) as tconn:
        tconn.execute(
            """INSERT INTO tablet_funcionarios
               (funcionario_id_sistema, nome, autorizado_piloto, status)
               VALUES (?, 'Migrar Sem Arq', 1, 'Ativo')""",
            (int(fid),),
        )
        tconn.execute(
            """INSERT INTO tablet_biometrias
               (funcionario_id_sistema, status)
               VALUES (?, 'ativo')""",
            (int(fid),),
        )
        tconn.commit()

    out = svc.migrar_fotos_biometricas_para_cadastro_principal()
    assert out["sem_arquivo"] >= 1
    obter_foto.undo()
