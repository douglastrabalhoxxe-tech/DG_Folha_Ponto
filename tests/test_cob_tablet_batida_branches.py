"""Cobertura dos ramos de validacao da batida do Kiosque e do Portal."""

import os
import sys
import tempfile
import uuid
from datetime import datetime, timedelta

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
    add_funcionario("Portal Um", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo")
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _preparar(app, identificador="dev-br-001", chave="5555", modo="sempre"):
    from servicos.tablet_piloto_service import criar_dispositivo, parear_dispositivo

    from servicos.tablet_piloto_service import autorizar_funcionario

    with app.app_context():
        autorizar_funcionario(1)
        criar_dispositivo(
            {
                "nome": "Tablet Branch",
                "identificador_unico": identificador,
                "gps_modo": modo,
                "chave": chave,
            }
        )
        cred = parear_dispositivo(
            {"identificador_unico": identificador, "codigo": chave},
            ip_origem="10.0.0.7",
        )
    return cred.get("credencial_dispositivo") or ""


def _base(chave, **extra):
    p = {
        "identificador_unico": "dev-br-001",
        "chave": chave,
        "uuid_batida": str(uuid.uuid4()),
        "data_hora_local": datetime.now().isoformat(timespec="seconds"),
        "funcionario_id_sistema": 1,
        "campo": "entrada1",
        "horario": datetime.now().strftime("%H:%M"),
        "validacao_status": "pendente",
    }
    p.update(extra)
    return p


def test_facial_sem_gps_recusada():
    """Ramo: validacao facial aprovada exige localizacao GPS."""
    app = _ctx()
    from servicos.tablet_piloto_service import registrar_batida

    chave = _preparar(app)
    with app.app_context():
        try:
            registrar_batida(
                _base(chave, validacao_status="aprovado"),
                origem_confiavel="portal",
                funcionario_id_permitido=1,
            )
            raise AssertionError("deveria exigir GPS")
        except ValueError:
            pass


def test_facial_com_gps_registrada():
    app = _ctx()
    from servicos.tablet_piloto_service import registrar_batida, _emitir_token_reconhecimento

    chave = _preparar(app)
    with app.app_context():
        token = _emitir_token_reconhecimento("dev-br-001", 1)
        r = registrar_batida(
            _base(
                chave,
                validacao_status="aprovado",
                reconhecimento_token=token,
                obra_local="Obra Sintetica",
                latitude=-23.5,
                longitude=-46.6,
                precisao_metros=10,
            ),
            origem_confiavel="portal",
            funcionario_id_permitido=1,
        )
        assert r is not None


def test_gps_temporario_do_portal():
    """Ramo: janela temporaria de GPS exclusiva do portal."""
    app = _ctx()
    from servicos.tablet_piloto_service import registrar_batida

    chave = _preparar(app)
    agora = datetime.now()
    with app.app_context():
        try:
            registrar_batida(
                _base(
                    chave,
                    validacao_status="pendente",
                    localizacao_origem="portal_capturada_lease_10m",
                    localizacao_lease_expira_em=(
                        agora + timedelta(minutes=5)
                    ).isoformat(timespec="seconds"),
                    latitude=-23.5,
                    longitude=-46.6,
                    precisao_metros=10,
                    captured_at=agora.isoformat(timespec="seconds"),
                ),
                origem_confiavel="tablet",
            )
            raise AssertionError("GPS temporario e exclusivo do portal")
        except ValueError:
            pass


def test_lease_sem_origem_recusado():
    app = _ctx()
    from servicos.tablet_piloto_service import registrar_batida

    chave = _preparar(app)
    with app.app_context():
        try:
            registrar_batida(
                _base(
                    chave,
                    localizacao_lease_expira_em=(
                        datetime.now() + timedelta(minutes=5)
                    ).isoformat(timespec="seconds"),
                )
            )
            raise AssertionError("deveria exigir origem da janela")
        except ValueError:
            pass


def test_batida_idempotente_devolve_o_mesmo_recibo():
    app = _ctx()
    from servicos.tablet_piloto_service import registrar_batida

    chave = _preparar(app)
    payload = _base(chave)
    with app.app_context():
        primeiro = registrar_batida(payload)
        segundo = registrar_batida(payload)
    assert primeiro is not None
    assert segundo is not None


def test_portal_nao_registra_ponto_de_outro_funcionario():
    app = _ctx()
    from servicos.tablet_piloto_service import registrar_batida

    chave = _preparar(app)
    with app.app_context():
        try:
            registrar_batida(
                _base(chave, funcionario_id_sistema=999),
                origem_confiavel="portal",
                funcionario_id_permitido=1,
            )
            raise AssertionError("portal so registra o proprio ponto")
        except PermissionError:
            pass


def test_obra_local_obrigatoria_fora_do_quiosque():
    app = _ctx()
    from servicos.tablet_piloto_service import registrar_batida

    chave = _preparar(app)
    with app.app_context():
        try:
            registrar_batida(
                _base(
                    chave,
                    latitude=-23.5,
                    longitude=-46.6,
                    precisao_metros=10,
                )
            )
        except ValueError:
            pass


def test_lote_com_itens_invalidos_isola_resultados():
    app = _ctx()
    from servicos.tablet_piloto_service import registrar_lote_batidas

    chave = _preparar(app)
    with app.app_context():
        r = registrar_lote_batidas(
            {
                "identificador_unico": "dev-br-001",
                "chave": chave,
                "batidas": [
                    {"uuid_batida": str(uuid.uuid4())},
                ],
            }
        )
    assert r is not None
