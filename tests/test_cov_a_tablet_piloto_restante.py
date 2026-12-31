"""Cobertura residual do piloto: regularizacao manual, resumo e sync."""

import os
import sys
import uuid
from datetime import datetime

from tests._partes import trocar_nas_partes

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _ctx(tmp_path, monkeypatch, request):
    from flask import Flask

    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import (
        get_current_db_path,
        init_db,
        set_db_path_for_testing,
    )

    db_path = tmp_path / "t.db"
    previous_db_path = get_current_db_path()
    request.addfinalizer(lambda: set_db_path_for_testing(previous_db_path))
    monkeypatch.setenv("FOLHA_PONTO_TABLET_DB", str(db_path))
    set_db_path_for_testing(str(db_path))
    init_db()
    add_funcionario("Admin Um", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo")
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _preparar(app, nome="dev-resto"):
    from servicos.tablet_piloto_service import (
        autorizar_funcionario,
        criar_dispositivo,
        parear_dispositivo,
    )

    with app.app_context():
        autorizar_funcionario(1)
        dispositivo = criar_dispositivo(
            {
                "nome": "Tablet Resto",
                "identificador_unico": nome,
                "gps_modo": "sempre",
                "modo_kiosk": False,
            }
        )
        cred = parear_dispositivo(
            {
                "identificador_unico": nome,
                "codigo": dispositivo["codigo_pareamento"],
            },
            ip_origem="10.0.0.11",
        )
    return cred["credencial_dispositivo"]


def _dispositivo(app, chave, nome="dev-resto"):
    from servicos.tablet_piloto_service import _buscar_dispositivo_autorizado

    with app.app_context():
        return _buscar_dispositivo_autorizado(nome, chave)


def _registro(app, data, **slots):
    from modelos.ponto_model import upsert_registro

    valores = {
        "entrada1": "",
        "saida1": "",
        "entrada2": "",
        "saida2": "",
        "entrada3": "",
        "saida3": "",
    }
    valores.update(slots)
    with app.app_context():
        upsert_registro(
            1,
            data,
            valores["entrada1"],
            valores["saida1"],
            valores["entrada2"],
            valores["saida2"],
            valores["entrada3"],
            valores["saida3"],
            status_dia="Trabalho",
            usuario="teste",
        )
        from nucleo.database import get_conn

        with get_conn() as conn:
            return int(
                conn.execute(
                    "SELECT id FROM registros_ponto WHERE funcionario_id=1 AND data=?",
                    (data,),
                ).fetchone()[0]
            )


def _batida_regularizacao(app, dispositivo_id, **extra):
    from nucleo.database import get_conn

    uid = str(uuid.uuid4())
    dados = {
        "uuid_batida": uid,
        "funcionario_id_sistema": 1,
        "dispositivo_id": dispositivo_id,
        "data_hora_local": datetime.now().isoformat(timespec="seconds"),
        "data_hora_servidor": datetime.now().isoformat(timespec="seconds"),
        "status_aplicacao": "aplicado",
        "revisao_tipo": "regularizacao_manual_fila",
    }
    dados.update(extra)
    with app.app_context(), get_conn() as conn:
        cur = conn.execute(
            f"INSERT INTO tablet_batidas ({', '.join(dados)}) "
            f"VALUES ({', '.join('?' for _ in dados)})",
            tuple(dados.values()),
        )
        return uid, int(cur.lastrowid)


def _payload_regularizacao(uid, hora, **extra):
    dados = {
        "uuid_batida": uid,
        "funcionario_id_sistema": 1,
        "data_hora_local": hora,
        "validacao_status": "aprovado_offline",
        "modo": "offline",
        "offline_pacote": {"dados": {}, "assinatura": "assinatura"},
    }
    dados.update(extra)
    return dados


def test_regularizacao_branches_de_validacao(tmp_path, monkeypatch, request):
    import pytest

    import servicos.tablet_piloto_service as svc

    app = _ctx(tmp_path, monkeypatch, request)
    chave = _preparar(app, "dev-reg")
    disp = _dispositivo(app, chave, "dev-reg")
    dia = datetime.now().date().isoformat()
    hora = datetime.now().strftime("%H:%M:%S")
    registro_id = _registro(app, dia, entrada1=hora)
    uid, _ = _batida_regularizacao(
        app,
        dispositivo_id=disp["id"],
        registro_ponto_id=registro_id,
        campo_ponto="entrada1",
    )

    with app.app_context():
        assert (
            svc._consumir_regularizacao_manual_fila(
                {}, {"revisao_tipo": "outro"}, disp
            )
            is None
        )
        item = {
            "revisao_tipo": "regularizacao_manual_fila",
            "status_aplicacao": "pendente",
            "funcionario_id_sistema": 1,
        }
        with pytest.raises(ValueError, match="ainda nao foi aplicada"):
            svc._consumir_regularizacao_manual_fila({}, item, disp)
        item["status_aplicacao"] = "aplicado"
        with pytest.raises(ValueError, match="prova facial offline"):
            svc._consumir_regularizacao_manual_fila({}, item, disp)
        with pytest.raises(ValueError, match="batida offline original"):
            svc._consumir_regularizacao_manual_fila(
                {"validacao_status": "aprovado_offline"}, item, disp
            )
        with pytest.raises(ValueError, match="Funcionario da regularizacao"):
            svc._consumir_regularizacao_manual_fila(
                {
                    "validacao_status": "aprovado_offline",
                    "modo": "offline",
                    "funcionario_id_sistema": "x",
                },
                item,
                disp,
            )
        with pytest.raises(PermissionError, match="outro funcionario"):
            svc._consumir_regularizacao_manual_fila(
                {
                    "validacao_status": "aprovado_offline",
                    "modo": "offline",
                    "funcionario_id_sistema": 2,
                },
                item,
                disp,
            )
        with pytest.raises(ValueError, match="Vinculo oficial"):
            svc._consumir_regularizacao_manual_fila(
                _payload_regularizacao(uid, ""), item, disp
            )
        with pytest.raises(ValueError, match="Vinculo oficial"):
            svc._consumir_regularizacao_manual_fila(
                _payload_regularizacao(uid, hora),
                dict(item, campo_ponto="invalido"),
                disp,
            )
        with pytest.raises(ValueError, match="Vinculo oficial"):
            svc._consumir_regularizacao_manual_fila(
                _payload_regularizacao(uid, hora),
                dict(item, registro_ponto_id=0),
                disp,
            )
        from datetime import timedelta

        divergente = (datetime.now() + timedelta(hours=6)).strftime("%H:%M:%S")
        with pytest.raises(ValueError, match="nao corresponde ao horario oficial"):
            svc._consumir_regularizacao_manual_fila(
                _payload_regularizacao(uid, f"{dia}T{divergente}"),
                dict(item, registro_ponto_id=registro_id, campo_ponto="entrada1"),
                disp,
            )


def test_regularizacao_consumo_com_sucesso(monkeypatch, tmp_path, request):
    import servicos.tablet_piloto_service as svc

    app = _ctx(tmp_path, monkeypatch, request)
    chave = _preparar(app, "dev-reg2")
    disp = _dispositivo(app, chave, "dev-reg2")
    dia = datetime.now().date().isoformat()
    hora = datetime.now().strftime("%H:%M:%S")
    registro_id = _registro(app, dia, entrada1=hora)
    uid, bid = _batida_regularizacao(
        app,
        dispositivo_id=disp["id"],
        registro_ponto_id=registro_id,
        campo_ponto="entrada1",
    )
    trocar_nas_partes(monkeypatch, svc, "reservar_nonce_offline", lambda *a, **k: None)
    trocar_nas_partes(
        monkeypatch, svc,
        "validar_batida_kiosk_offline",
        lambda payload, dispositivo: {
            "nonce": "nonce-1",
            "provision_id": "prov-1",
            "assinatura": "assinatura",
            "pacote_hash": "hash",
            "confianca_servidor": 0.9,
            "prova_evidencia": {},
        },
    )
    payload = _payload_regularizacao(uid, f"{dia}T{hora}", confianca=0.9)
    with app.app_context():
        item = {
            "revisao_tipo": "regularizacao_manual_fila",
            "status_aplicacao": "aplicado",
            "funcionario_id_sistema": 1,
            "campo_ponto": "entrada1",
            "registro_ponto_id": registro_id,
            "uuid_batida": uid,
            "id": bid,
        }
        consumida = svc._consumir_regularizacao_manual_fila(payload, item, disp)
        assert consumida["revisao_tipo"] == "regularizacao_manual_fila_consumida"
        assert consumida["validacao_status"] == "aprovado_offline"
        assert consumida["offline_nonce"] == "nonce-1"
        assert consumida["data_hora_local"] == f"{dia}T{hora}"

        from nucleo.database import get_conn

        with get_conn() as conn:
            auditoria = conn.execute(
                "SELECT detalhes_json FROM tablet_auditoria "
                "WHERE acao='consumir_regularizacao_manual_fila'"
            ).fetchone()
        assert auditoria is not None


def test_regularizacao_override_manual_de_rosto(monkeypatch, tmp_path, request):
    import pytest

    import servicos.tablet_piloto_service as svc

    app = _ctx(tmp_path, monkeypatch, request)
    chave = _preparar(app, "dev-reg3")
    disp = _dispositivo(app, chave, "dev-reg3")
    dia = datetime.now().date().isoformat()
    hora = datetime.now().strftime("%H:%M:%S")
    registro_id = _registro(app, dia, entrada1=hora)
    uid, bid = _batida_regularizacao(
        app,
        dispositivo_id=disp["id"],
        registro_ponto_id=registro_id,
        campo_ponto="entrada1",
    )
    trocar_nas_partes(monkeypatch, svc, "reservar_nonce_offline", lambda *a, **k: None)

    def _nao_detectado(payload, dispositivo):
        raise PermissionError("motivo=rosto_nao_detectado")

    trocar_nas_partes(monkeypatch, svc, "validar_batida_kiosk_offline", _nao_detectado)
    payload = _payload_regularizacao(uid, f"{dia}T{hora}", confianca=0.75)
    with app.app_context():
        item = {
            "revisao_tipo": "regularizacao_manual_fila",
            "status_aplicacao": "aplicado",
            "funcionario_id_sistema": 1,
            "campo_ponto": "entrada1",
            "registro_ponto_id": registro_id,
            "uuid_batida": uid,
            "id": bid,
        }
        consumida = svc._consumir_regularizacao_manual_fila(payload, item, disp)
        assert consumida["validacao_status"] == "aprovado_offline"
        assert consumida["offline_prova_criptografada"]

        # Revalidacao com outro motivo de PermissionError propaga.
        other = dict(payload, uuid_batida=str(uuid.uuid4()))
        item2 = dict(item, uuid_batida=other["uuid_batida"])

        def _outro_motivo(payload, dispositivo):
            raise PermissionError("motivo=assinatura_invalida")

        trocar_nas_partes(monkeypatch, svc, "validar_batida_kiosk_offline", _outro_motivo)
        with pytest.raises(PermissionError, match="assinatura_invalida"):
            svc._consumir_regularizacao_manual_fila(other, item2, disp)


def test_idempotencia_conteudo_e_auditoria(monkeypatch, tmp_path, request):
    import pytest

    import servicos.tablet_piloto_service as svc

    app = _ctx(tmp_path, monkeypatch, request)
    chave = _preparar(app, "dev-idem")
    disp = _dispositivo(app, chave, "dev-idem")
    uid = str(uuid.uuid4())
    hora = datetime.now().isoformat(timespec="seconds")
    from nucleo.database import get_conn

    with app.app_context():
        with get_conn() as conn:
            conn.execute(
                """
                INSERT INTO tablet_batidas (
                    uuid_batida, funcionario_id_sistema, dispositivo_id,
                    data_hora_local, validacao_status, modo, latitude, longitude,
                    localizacao_status
                ) VALUES (?, 1, ?, ?, 'pendente', 'online', -23.5, -46.6, 'obtida')
                """,
                (uid, disp["id"], hora),
            )
        from nucleo.database import get_conn as _get_conn

        with _get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM tablet_batidas WHERE uuid_batida=?", (uid,)
            ).fetchone()
        item = svc._required_tablet_batida_row_dict(row)
        payload = {
            "uuid_batida": uid,
            "funcionario_id_sistema": 1,
            "data_hora_local": hora,
            "validacao_status": "pendente",
            "modo": "online",
            "latitude": -23.5,
            "longitude": -46.6,
        }
        svc._validar_conteudo_batida_idempotente(payload, item, disp)

        with pytest.raises(svc.BatidaIdempotenciaConflitoError) as exc:
            svc._validar_conteudo_batida_idempotente(
                dict(payload, modo="offline", funcionario_id_sistema=2), item, disp
            )
        assert "modo" in exc.value.campos_divergentes
        assert "funcionario_id_sistema" in exc.value.campos_divergentes

        # Divergir APENAS em modo/validacao_status (mesmo conteudo imutavel) e
        # tratado como idempotente: a fila offline reenviou a mesma UUID apos
        # queda da resposta online. Nao bloqueia.
        so_modo = dict(payload, modo="offline")
        resultado = svc._resolver_batida_idempotente(so_modo, disp)
        assert resultado is not None
        assert str(resultado.get("uuid_batida")) == uid

        # Divergir em conteudo imutavel de verdade (funcionario) continua
        # bloqueado e auditado apenas uma vez.
        conflito = dict(payload, modo="offline", funcionario_id_sistema=2)
        with pytest.raises(svc.BatidaIdempotenciaConflitoError):
            svc._resolver_batida_idempotente(conflito, disp)
        with pytest.raises(svc.BatidaIdempotenciaConflitoError):
            svc._resolver_batida_idempotente(conflito, disp)
        with get_conn() as conn:
            bloqueios = conn.execute(
                "SELECT COUNT(*) FROM tablet_auditoria "
                "WHERE acao='bloquear_reenvio_uuid_divergente'"
            ).fetchone()[0]
            idempotentes = conn.execute(
                "SELECT COUNT(*) FROM tablet_auditoria "
                "WHERE acao='reenvio_idempotente_modo_divergente'"
            ).fetchone()[0]
        assert bloqueios == 1
        assert idempotentes >= 1

        with pytest.raises(ValueError, match="outro dispositivo"):
            svc._resolver_batida_idempotente(
                dict(payload, uuid_batida=uid),
                {"id": int(disp["id"]) + 100},
            )
        with pytest.raises(PermissionError, match="proprio ponto"):
            svc._resolver_batida_idempotente(
                dict(payload, funcionario_id_sistema=2), disp, funcionario_id_permitido=2
            )
        assert svc._resolver_batida_idempotente({"uuid_batida": ""}, disp) is None


def test_idempotencia_aplicado_e_pacote_offline_divergente(
    tmp_path, monkeypatch, request
):
    import pytest

    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    app = _ctx(tmp_path, monkeypatch, request)
    chave = _preparar(app, "dev-idem2")
    disp = _dispositivo(app, chave, "dev-idem2")
    uid = str(uuid.uuid4())
    hora = datetime.now().isoformat(timespec="seconds")
    with app.app_context():
        with get_conn() as conn:
            conn.execute(
                """
                INSERT INTO tablet_batidas (
                    uuid_batida, funcionario_id_sistema, dispositivo_id,
                    data_hora_local, validacao_status, modo, status_aplicacao,
                    offline_pacote_hash, latitude, longitude, localizacao_status
                ) VALUES (?, 1, ?, ?, 'aprovado', 'online', 'aplicado', '',
                          -23.5, -46.6, 'obtida')
                """,
                (uid, disp["id"], hora),
            )
        item = svc._resolver_batida_idempotente(
            {
                "uuid_batida": uid,
                "data_hora_local": hora,
                "validacao_status": "aprovado",
                "modo": "online",
                "latitude": -23.5,
                "longitude": -46.6,
            },
            disp,
        )
        assert item["status_aplicacao"] == "aplicado"

        uid2 = str(uuid.uuid4())
        with get_conn() as conn:
            conn.execute(
                """
                INSERT INTO tablet_batidas (
                    uuid_batida, funcionario_id_sistema, dispositivo_id,
                    data_hora_local, validacao_status, modo,
                    offline_pacote_hash, latitude, longitude, localizacao_status
                ) VALUES (?, 1, ?, ?, 'aprovado_offline', 'offline', 'hash-antigo',
                          -23.5, -46.6, 'obtida')
                """,
                (uid2, disp["id"], hora),
            )
        payload = {
            "uuid_batida": uid2,
            "data_hora_local": hora,
            "validacao_status": "aprovado_offline",
            "modo": "offline",
            "offline_pacote": {},
            "latitude": -23.5,
            "longitude": -46.6,
        }
        with pytest.raises(ValueError, match="outro pacote"):
            svc._resolver_batida_idempotente(payload, disp)


def test_resumo_piloto_e_registrar_sync(tmp_path, monkeypatch, request):
    import pytest

    from nucleo.database import get_conn
    from servicos.tablet_piloto_service import registrar_sync, resumo_piloto

    app = _ctx(tmp_path, monkeypatch, request)
    chave = _preparar(app)
    with app.app_context():
        with pytest.raises(PermissionError):
            registrar_sync({"identificador_unico": "dev-resto", "chave": "x"})

        sem_apk = registrar_sync(
            {
                "identificador_unico": "dev-resto",
                "chave": chave,
                "total_enviado": 2,
                "total_aceito": 1,
                "total_rejeitado": 1,
            },
            ip_origem="10.0.0.11",
        )
        assert sem_apk["total_enviado"] == 2

        com_apk = registrar_sync(
            {
                "identificador_unico": "dev-resto",
                "chave": chave,
                "apk_version": "2.0.0",
                "apk_tipo": "portal",
                "origem": "sync",
            }
        )
        assert com_apk["dispositivo_id"]
        with get_conn() as conn:
            dispositivo = conn.execute(
                "SELECT apk_versao, apk_tipo FROM tablet_dispositivos LIMIT 1"
            ).fetchone()
            historico = conn.execute(
                "SELECT COUNT(*) FROM tablet_apk_historico"
            ).fetchone()[0]
        assert dispositivo["apk_versao"] == "2.0.0"
        assert dispositivo["apk_tipo"] == "portal"
        assert historico == 1

        resumo = resumo_piloto()
        assert resumo["dispositivos"] == 1
        assert resumo["dispositivos_ativos"] == 1
        assert resumo["funcionarios"] == 1
        assert resumo["monitoramento_sync"]["apurado_em"]
        assert "ponto" in resumo["apks_publicados"]
        assert resumo["motor_facial"]


def test_sync_log_com_coluna_criptografada(tmp_path, monkeypatch, request):
    from nucleo.database import get_conn
    from nucleo.tablet_data_crypto import provision_tablet_data_keyring
    from servicos.tablet_piloto_service import registrar_sync

    keyring = tmp_path / "tablet.keys.json"
    monkeypatch.setenv("FOLHA_PONTO_TABLET_DATA_KEY_FILE", str(keyring))
    provision_tablet_data_keyring(keyring)

    app = _ctx(tmp_path, monkeypatch, request)
    chave = _preparar(app)
    with app.app_context():
        with get_conn() as conn:
            colunas = {
                row["name"] for row in conn.execute("PRAGMA table_info(tablet_sync_log)")
            }
            if "detalhes_criptografados" not in colunas:
                conn.execute(
                    "ALTER TABLE tablet_sync_log "
                    "ADD COLUMN detalhes_criptografados TEXT DEFAULT ''"
                )
            if "tem_erro" not in colunas:
                conn.execute(
                    "ALTER TABLE tablet_sync_log ADD COLUMN tem_erro INTEGER DEFAULT 0"
                )
        item = registrar_sync(
            {
                "identificador_unico": "dev-resto",
                "chave": chave,
                "total_enviado": 1,
                "total_aceito": 0,
                "total_rejeitado": 1,
                "erro": "falha de rede",
            },
            ip_origem="10.0.0.11",
        )
        assert item["total_rejeitado"] == 1
