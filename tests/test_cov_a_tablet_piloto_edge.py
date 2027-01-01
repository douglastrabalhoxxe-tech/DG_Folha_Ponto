"""Cobertura de ramos residuais (offline, recalculo e token) do piloto."""

import os
import sys
import tempfile
import uuid
from datetime import datetime, timedelta

from tests._partes import trocar_nas_partes

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _ctx():
    from flask import Flask

    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    add_funcionario("Admin Um", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo")
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _preparar(app, nome="dev-edge", gps_modo="sempre", modo_kiosk=False):
    from servicos.tablet_piloto_service import (
        autorizar_funcionario,
        criar_dispositivo,
        parear_dispositivo,
    )

    with app.app_context():
        autorizar_funcionario(1)
        dispositivo_criado = criar_dispositivo(
            {
                "nome": "Tablet Edge",
                "identificador_unico": nome,
                "gps_modo": gps_modo,
                "modo_kiosk": modo_kiosk,
            }
        )
        codigo_pareamento = dispositivo_criado["codigo_pareamento"]
        cred = parear_dispositivo(
            {"identificador_unico": nome, "codigo": codigo_pareamento}, ip_origem="10.0.0.12"
        )
    return cred["credencial_dispositivo"]


def _payload(chave, nome="dev-edge", **extra):
    dados = {
        "identificador_unico": nome,
        "chave": chave,
        "uuid_batida": str(uuid.uuid4()),
        "funcionario_id_sistema": 1,
        "data_hora_local": datetime.now().isoformat(timespec="seconds"),
        "validacao_status": "aprovado_offline",
        "modo": "offline",
        "offline_pacote": {"dados": {"nonce": "n"}, "assinatura": "a"},
        "latitude": -23.5,
        "longitude": -46.6,
        "precisao_metros": 5,
        "obra_local": "Obra Edge",
    }
    dados.update(extra)
    return dados


def _validacao(**extra):
    base = {
        "nonce": "nonce-edge",
        "provision_id": "prov-edge",
        "assinatura": "assinatura",
        "pacote_hash": "hash",
        "confianca_servidor": 0.8,
        "prova_evidencia": {},
        "gps_provisionamento_historico": False,
        "gps_localizacao_atual_recuperada": False,
    }
    base.update(extra)
    return base


def test_batida_offline_ramos_historicos(monkeypatch):
    import pytest

    import servicos.tablet_piloto_service as svc

    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        trocar_nas_partes(monkeypatch, svc, "reservar_nonce_offline", lambda *a, **k: None)
        trocar_nas_partes(
            monkeypatch, svc, "validar_batida_kiosk_offline", lambda p, d: _validacao()
        )
        salva = svc.registrar_batida(_payload(chave), origem_confiavel="portal")
        assert salva["validacao_status"] == "aprovado_offline"
        assert salva["status_aplicacao"] == "aplicado"
        assert salva["offline_nonce"] == "nonce-edge"

        chave_fixo = _preparar(app, nome="dev-fixo", gps_modo="fixo")
        trocar_nas_partes(
            monkeypatch, svc,
            "validar_batida_kiosk_offline",
            lambda p, d: _validacao(gps_provisionamento_historico=True),
        )
        sem_local = _payload(
            chave_fixo,
            nome="dev-fixo",
            data_hora_local=(datetime.now() - timedelta(minutes=5)).isoformat(timespec="seconds"),
        )
        sem_local.pop("latitude")
        sem_local.pop("longitude")
        with pytest.raises(ValueError, match="historica da batida offline"):
            svc.registrar_batida(sem_local)

        historica = svc.registrar_batida(
            _payload(
                chave_fixo,
                nome="dev-fixo",
                data_hora_local=(datetime.now() - timedelta(minutes=40)).isoformat(timespec="seconds"),
            )
        )
        assert "historica validada" in historica["geolocalizacao_justificativa"]

        trocar_nas_partes(
            monkeypatch, svc,
            "validar_batida_kiosk_offline",
            lambda p, d: _validacao(gps_localizacao_atual_recuperada=True),
        )
        atual = svc.registrar_batida(
            _payload(
                chave_fixo,
                nome="dev-fixo",
                data_hora_local=(datetime.now() - timedelta(minutes=50)).isoformat(timespec="seconds"),
            )
        )
        assert "reprovisionamento" in atual["geolocalizacao_justificativa"]


def test_batida_offline_contingencia_aplica_direto(monkeypatch):
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    app = _ctx()
    chave = _preparar(app, nome="dev-conting", gps_modo="fixo", modo_kiosk=True)
    with app.app_context():
        with get_conn() as conn:
            conn.execute(
                "UPDATE tablet_configuracoes SET valor='1' "
                "WHERE chave='aplicacao_producao_habilitada'"
            )
        trocar_nas_partes(monkeypatch, svc, "reservar_nonce_offline", lambda *a, **k: None)
        trocar_nas_partes(
            monkeypatch, svc, "validar_batida_kiosk_offline", lambda p, d: _validacao()
        )
        salva = svc.registrar_batida(_payload(chave, nome="dev-conting"))
        assert salva["status_revisao"] == "aprovada"
        assert salva["status_aplicacao"] == "aplicado"


def test_calcular_saldos_e_delete_registro_diretos():
    import pytest

    import servicos.tablet_piloto_service as svc
    from modelos.ponto_model import upsert_registro

    app = _ctx()
    dia = datetime.now().date().isoformat()
    with app.app_context():
        assert svc._calcular_saldos_ponto_principal(999, dia, [""] * 6) == (
            0.0,
            0.0,
            0.0,
        )
        from nucleo.database import get_conn

        with get_conn() as conn:
            conn.execute(
                "UPDATE funcionarios SET tipo_pagamento='mensal' WHERE id=1"
            )
        with pytest.raises(ValueError, match="Quantidade de horarios"):
            svc._calcular_saldos_ponto_principal(1, dia, [""] * 2)

        upsert_registro(
            1,
            dia,
            "08:00:00",
            "12:00:00",
            "",
            "",
            "",
            "",
            status_dia="Trabalho",
            usuario="teste",
        )
        assert svc._delete_registro_ponto_for_batida(None) is False
        assert svc._delete_registro_ponto_for_batida({"funcionario_id_sistema": 0}) is False
        assert (
            svc._delete_registro_ponto_for_batida(
                {"funcionario_id_sistema": 1, "data_hora_local": "invalida"}
            )
            is False
        )
        assert (
            svc._delete_registro_ponto_for_batida(
                {
                    "funcionario_id_sistema": 1,
                    "data_hora_local": "2020-01-01T08:00:00",
                }
            )
            is False
        )
        assert (
            svc._delete_registro_ponto_for_batida(
                {
                    "funcionario_id_sistema": 1,
                    "data_hora_local": f"{dia}T10:00:00",
                }
            )
            is False
        )
        # Tolerancia de 3 minutos remove a marcacao mais proxima.
        assert (
            svc._delete_registro_ponto_for_batida(
                {
                    "funcionario_id_sistema": 1,
                    "data_hora_local": f"{dia}T08:02:00",
                }
            )
            is True
        )


def test_token_legado_expirado_e_invalido(monkeypatch):
    import pytest
    from itsdangerous import BadSignature, SignatureExpired

    import servicos.tablet_piloto_service as svc

    app = _ctx()
    with app.app_context():
        token = svc._emitir_token_reconhecimento("dev-edge", 1)
        valido = svc._validar_token_reconhecimento(token, "dev-edge", 1)
        assert valido["identificador_unico"] == "dev-edge"

        class _Fake:
            def __init__(self, exc):
                self.exc = exc
                self.calls = 0

            def loads(self, *a, **k):
                self.calls += 1
                if self.calls == 1:
                    return {"identificador_unico": "dev-edge", "funcionario_id_sistema": 1}, datetime.now()
                raise self.exc

        fake_expirado = _Fake(SignatureExpired("x"))
        trocar_nas_partes(
            monkeypatch, svc, "_reconhecimento_serializer", lambda: fake_expirado
        )
        with pytest.raises(ValueError, match="expirada"):
            svc._validar_token_reconhecimento(token, "dev-edge", 1)
        fake_invalido = _Fake(BadSignature("x"))
        trocar_nas_partes(
            monkeypatch, svc, "_reconhecimento_serializer", lambda: fake_invalido
        )
        with pytest.raises(ValueError, match="invalida"):
            svc._validar_token_reconhecimento(token, "dev-edge", 1)


def test_reconhecimento_sem_embedding_e_sem_foto(monkeypatch):
    import pytest

    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        with get_conn() as conn:
            conn.execute(
                """
                INSERT INTO tablet_biometrias (
                    funcionario_id_sistema, versao_modelo, foto_cadastro_path,
                    foto_cadastro_hash, embedding_criptografado,
                    prova_vida_status, status, atualizado_em
                ) VALUES (1, 'sface-2021dec-v1', '', 'h', '', 'desativada',
                          'ativo', '2026-01-01T00:00:00')
                """
            )
        capturado = {}

        def _comparar(foto, refs):
            capturado["refs"] = refs
            return {"aprovado": False, "motivo": "sem_match"}

        trocar_nas_partes(monkeypatch, svc, "comparar_rosto", _comparar)
        resultado = svc.reconhecer_rosto_piloto(
            {
                "identificador_unico": "dev-edge",
                "chave": chave,
                "foto_data_url": (
                    "data:image/png;base64,"
                    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
                    "z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
                ),
                "funcionario_id_sistema": 1,
            }
        )
        assert capturado["refs"] == []
        assert resultado["aprovado"] is False

        with pytest.raises(ValueError, match="Data/hora"):
            svc._emitir_token_reconhecimento(
                "dev-edge", 1, uuid_batida="x", data_hora_local="invalida"
            )
        with pytest.raises(ValueError, match="juntos"):
            svc._emitir_token_reconhecimento("dev-edge", 1, uuid_batida="x")
        with pytest.raises(ValueError, match="UUID"):
            svc._emitir_token_reconhecimento(
                "dev-edge", 1, uuid_batida="x" * 101, data_hora_local="2026-01-01T00:00:00"
            )


def test_diagnostico_json_invalido():
    from nucleo.database import get_conn
    from servicos.tablet_piloto_service import listar_diagnosticos_dispositivo

    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        with get_conn() as conn:
            did = conn.execute(
                "SELECT id FROM tablet_dispositivos LIMIT 1"
            ).fetchone()[0]
            conn.execute(
                """
                INSERT INTO tablet_diagnosticos (
                    dispositivo_id, evento_id, evento, detalhes_json, recebido_em
                ) VALUES (?, 'ev-json', 'sync', 'nao-e-json', '2026-01-01T00:00:00')
                """,
                (did,),
            )
        itens = listar_diagnosticos_dispositivo()
        assert itens[0]["detalhes"] == {}
        assert chave
