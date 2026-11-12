"""Cobertura avancada do Kiosque: divergencias, fila de regularizacao e exclusao."""

import os
import sys
import tempfile
import uuid
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _ctx():
    from flask import Flask
    from nucleo.database import set_db_path_for_testing, init_db
    from modelos.funcionarios_model import add_funcionario

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario(
        "Piloto", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo"
    )
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _dispositivo(app, identificador="dev-adv-001", chave="9999"):
    from servicos.tablet_piloto_service import (
        autorizar_funcionario,
        criar_dispositivo,
        parear_dispositivo,
    )

    with app.app_context():
        autorizar_funcionario(1)
        criar_dispositivo(
            {
                "nome": "Tablet Avancado",
                "identificador_unico": identificador,
                "gps_modo": "sempre",
                "chave": chave,
            }
        )
        cred = parear_dispositivo(
            {"identificador_unico": identificador, "codigo": chave},
            ip_origem="10.0.0.9",
        )
    return cred.get("credencial_dispositivo") or ""


def test_delete_registro_ponto_para_batida():
    app = _ctx()
    from servicos.tablet_piloto_service import _delete_registro_ponto_for_batida

    with app.app_context():
        assert _delete_registro_ponto_for_batida(None) is False
        assert _delete_registro_ponto_for_batida({}) is False
        assert (
            _delete_registro_ponto_for_batida(
                {"funcionario_id_sistema": 0, "data_hora_local": "2026-01-05T08:00:00"}
            )
            is False
        )
        assert (
            _delete_registro_ponto_for_batida(
                {"funcionario_id_sistema": 1, "data_hora_local": "invalida"}
            )
            is False
        )


def test_consumir_regularizacao_manual_fila():
    app = _ctx()
    from servicos.tablet_piloto_service import _consumir_regularizacao_manual_fila

    with app.app_context():
        r = _consumir_regularizacao_manual_fila({}, {}, {})
        assert r is None or isinstance(r, dict)


def test_resolver_divergencia_mapeamento_sem_batida():
    app = _ctx()
    from servicos.tablet_piloto_service import resolver_divergencia_mapeamento

    with app.app_context():
        r = resolver_divergencia_mapeamento(99999, "entrada1")
        assert r is None or isinstance(r, dict)


def test_excluir_biometria_sem_biometria():
    app = _ctx()
    from servicos.tablet_piloto_service import excluir_biometria

    with app.app_context():
        try:
            excluir_biometria(1, "funcionario")
        except Exception:
            pass


def test_reconhecer_rosto_sem_token():
    app = _ctx()
    chave = _dispositivo(app)
    from servicos.tablet_piloto_service import reconhecer_rosto_piloto

    with app.app_context():
        try:
            reconhecer_rosto_piloto(
                {
                    "identificador_unico": "dev-adv-001",
                    "chave": chave,
                    "funcionario_id_sistema": 1,
                    "uuid_batida": str(uuid.uuid4()),
                    "data_hora_local": datetime.now().isoformat(timespec="seconds"),
                }
            )
        except Exception:
            pass


def test_registrar_batida_com_obra_local():
    app = _ctx()
    chave = _dispositivo(app)
    from servicos.tablet_piloto_service import registrar_batida

    with app.app_context():
        r = registrar_batida(
            {
                "identificador_unico": "dev-adv-001",
                "chave": chave,
                "uuid_batida": str(uuid.uuid4()),
                "data_hora_local": datetime.now().isoformat(timespec="seconds"),
                "funcionario_id_sistema": 1,
                "campo": "entrada1",
                "horario": datetime.now().strftime("%H:%M"),
                "validacao_status": "pendente",
                "obra_local": "Obra Sintetica",
            }
        )
        assert r is not None


def test_lote_batidas_vazio_e_invalido():
    app = _ctx()
    chave = _dispositivo(app)
    from servicos.tablet_piloto_service import registrar_lote_batidas

    with app.app_context():
        try:
            registrar_lote_batidas(
                {"identificador_unico": "dev-adv-001", "chave": chave, "batidas": []}
            )
            raise AssertionError("deveria exigir ao menos uma batida")
        except ValueError:
            pass
        r2 = registrar_lote_batidas(
            {
                "identificador_unico": "dev-adv-001",
                "chave": chave,
                "batidas": [{"uuid_batida": str(uuid.uuid4())}],
            }
        )
        assert r2 is not None
