"""Cobertura de biometria, recibos e diagnosticos do Kiosque."""

import os
import sys
import tempfile
import uuid
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")

PNG_1x1 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
    "z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _ctx():
    from flask import Flask
    from nucleo.database import set_db_path_for_testing, init_db
    from modelos.funcionarios_model import add_funcionario

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario("Bio", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo")
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def test_decode_data_url_invalida():
    app = _ctx()
    from servicos.tablet_piloto_service import _decode_data_url_image

    with app.app_context():
        try:
            _decode_data_url_image("nao-e-data-url")
            raise AssertionError("deveria recusar data url invalida")
        except ValueError:
            pass
        ext, mime, data = _decode_data_url_image(f"data:image/png;base64,{PNG_1x1}")
        assert ext == "png" and mime == "image/png" and data


def test_biometria_exige_funcionario_autorizado():
    app = _ctx()
    from servicos.tablet_piloto_service import cadastrar_biometria_facial

    with app.app_context():
        try:
            cadastrar_biometria_facial(1, f"data:image/png;base64,{PNG_1x1}")
            raise AssertionError("deveria exigir autorizacao do piloto")
        except ValueError:
            pass


def test_biometria_exige_data_url_valida():
    app = _ctx()
    from servicos.tablet_piloto_service import (
        autorizar_funcionario,
        cadastrar_biometria_facial,
    )

    with app.app_context():
        autorizar_funcionario(1)
        try:
            cadastrar_biometria_facial(1, "data:text/plain;base64,QQ==")
            raise AssertionError("deveria recusar data url invalida")
        except ValueError:
            pass


def test_listar_diagnosticos_e_referencias():
    app = _ctx()
    from servicos.tablet_piloto_service import (
        listar_diagnosticos_dispositivo,
        obter_referencias_biometria_funcionario,
        migrar_fotos_biometricas_para_cadastro_principal,
        listar_biometrias,
    )

    with app.app_context():
        assert isinstance(listar_diagnosticos_dispositivo(), list)
        assert isinstance(obter_referencias_biometria_funcionario(1), list)
        assert isinstance(migrar_fotos_biometricas_para_cadastro_principal(), dict)
        assert isinstance(listar_biometrias(), list)


def test_obter_recibo_batida_exige_uuid():
    app = _ctx()
    from servicos.tablet_piloto_service import obter_recibo_batida

    with app.app_context():
        try:
            obter_recibo_batida({})
            raise AssertionError("deveria exigir uuid")
        except ValueError:
            pass


def test_excluir_biometria_e_revisao():
    app = _ctx()
    from servicos.tablet_piloto_service import (
        excluir_biometria,
        atualizar_revisao_batida,
    )

    with app.app_context():
        try:
            excluir_biometria(1, "funcionario")
        except Exception:
            pass
        try:
            atualizar_revisao_batida(
                1, {"status_revisao": "rejeitada", "motivo_rejeicao": "sintetico"}
            )
        except Exception:
            pass
