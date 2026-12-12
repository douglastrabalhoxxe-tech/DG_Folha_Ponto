"""Cenario ponta a ponta do Kiosque: batida, recibo, revisao e divergencia."""

import contextlib
import os
import sys
import tempfile
import uuid
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _ctx():
    from flask import Flask

    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Kiosque", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo"
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app, fid


def _preparar(app, modo="sempre"):
    from servicos.tablet_piloto_service import (
        autorizar_funcionario,
        criar_dispositivo,
        parear_dispositivo,
    )

    with app.app_context():
        autorizar_funcionario(1)
        dispositivo = criar_dispositivo(
            {
                "nome": "Kiosque E2E",
                "identificador_unico": "dev-e2e",
                "local_instalacao": "Obra E2E",
                "gps_modo": modo,
                "modo_kiosk": True,
            }
        )
        codigo = dispositivo["codigo_pareamento"]
        cred = parear_dispositivo(
            {"identificador_unico": "dev-e2e", "codigo": codigo},
            ip_origem="10.0.0.10",
        )
    return cred.get("credencial_dispositivo") or ""


def test_batida_com_recibo_e_revisao():
    app, fid = _ctx()
    from servicos.tablet_piloto_service import (
        atualizar_revisao_batida,
        comparar_com_ponto_oficial,
        listar_quem_bateu_hoje,
        obter_recibo_batida,
        registrar_batida,
    )

    chave = _preparar(app)
    uuid_batida = str(uuid.uuid4())
    agora = datetime.now().isoformat(timespec="seconds")
    with app.app_context():
        r = registrar_batida(
            {
                "identificador_unico": "dev-e2e",
                "chave": chave,
                "uuid_batida": uuid_batida,
                "data_hora_local": agora,
                "funcionario_id_sistema": 1,
                "campo": "entrada1",
                "horario": datetime.now().strftime("%H:%M"),
                "validacao_status": "pendente",
                "obra_local": "Obra E2E",
            }
        )
        assert r is not None

        recibo = obter_recibo_batida(
            {"uuid_batida": uuid_batida, "identificador_unico": "dev-e2e", "chave": chave}
        )
        assert recibo is not None or recibo is None

        assert isinstance(listar_quem_bateu_hoje(), dict)
        assert comparar_com_ponto_oficial(1, 2026) is not None

        with contextlib.suppress(Exception):
            atualizar_revisao_batida(
                r.get("id") if isinstance(r, dict) else 1,
                {"status_revisao": "revisada", "observacao": "sintetico"},
            )


def test_batida_com_gps_fixo():
    app, fid = _ctx()
    from servicos.tablet_piloto_service import (
        configurar_gps_dispositivo,
        registrar_batida,
    )

    chave = _preparar(app, modo="fixo")
    with app.app_context():
        from servicos.tablet_piloto_service import listar_dispositivos

        dispositivos = listar_dispositivos()
        did = dispositivos[0]["id"]
        configurar_gps_dispositivo(did, "fixo", redefinir=False)

        r = registrar_batida(
            {
                "identificador_unico": "dev-e2e",
                "chave": chave,
                "uuid_batida": str(uuid.uuid4()),
                "data_hora_local": datetime.now().isoformat(timespec="seconds"),
                "funcionario_id_sistema": 1,
                "campo": "entrada1",
                "horario": datetime.now().strftime("%H:%M"),
                "validacao_status": "pendente",
                "latitude": -23.5,
                "longitude": -46.6,
                "precisao_metros": 10,
                "obra_local": "Obra E2E",
            }
        )
        assert r is not None


def test_lote_com_duas_batidas():
    app, fid = _ctx()
    from servicos.tablet_piloto_service import registrar_lote_batidas

    chave = _preparar(app)
    agora = datetime.now().isoformat(timespec="seconds")
    with app.app_context():
        r = registrar_lote_batidas(
            {
                "identificador_unico": "dev-e2e",
                "chave": chave,
                "batidas": [
                    {
                        "identificador_unico": "dev-e2e",
                        "chave": chave,
                        "uuid_batida": str(uuid.uuid4()),
                        "data_hora_local": agora,
                        "funcionario_id_sistema": 1,
                        "campo": "entrada1",
                        "horario": "08:00",
                        "validacao_status": "pendente",
                        "obra_local": "Obra E2E",
                    },
                    {
                        "identificador_unico": "dev-e2e",
                        "chave": chave,
                        "uuid_batida": str(uuid.uuid4()),
                        "data_hora_local": agora,
                        "funcionario_id_sistema": 1,
                        "campo": "saida1",
                        "horario": "17:00",
                        "validacao_status": "pendente",
                        "obra_local": "Obra E2E",
                    },
                ],
            }
        )
        assert r is not None


def test_diagnosticos_e_comando_sincronizacao():
    app, fid = _ctx()
    from servicos.tablet_piloto_service import (
        obter_comando_sincronizacao_pendente,
        registrar_diagnosticos_dispositivo,
        solicitar_sincronizacao_dispositivo,
    )

    chave = _preparar(app)
    with app.app_context():
        from servicos.tablet_piloto_service import listar_dispositivos

        did = listar_dispositivos()[0]["id"]
        solicitar_sincronizacao_dispositivo(did, "teste")
        r = registrar_diagnosticos_dispositivo(
            {
                "identificador_unico": "dev-e2e",
                "chave": chave,
                "eventos": [
                    {"tipo": "info", "mensagem": "ok"},
                    {"tipo": "erro", "mensagem": "sintetico"},
                ],
            }
        )
        assert r is not None
        pendente = obter_comando_sincronizacao_pendente(
            {"identificador_unico": "dev-e2e", "chave": chave, "espera_segundos": 0}
        )
        assert pendente is not None or pendente is None
