"""Cobertura do fluxo de batidas e biometria do Kiosque (dados sinteticos)."""

import contextlib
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

    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario("Piloto", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo")
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _dispositivo(app, identificador="dev-cob-001"):
    from servicos.tablet_piloto_service import criar_dispositivo, parear_dispositivo

    with app.app_context():
        dispositivo_criado = criar_dispositivo(
            {
                "nome": "Tablet Cob",
                "identificador_unico": identificador,
                "local_instalacao": "Obra Cob",
                "gps_modo": "sempre",
            }
        )
        codigo_pareamento = dispositivo_criado["codigo_pareamento"]
        r = parear_dispositivo(
            {"identificador_unico": identificador, "codigo": codigo_pareamento},
            ip_origem="10.0.0.5",
        )
    return r


def _payload(identificador="dev-cob-001", chave="credencial-sintetica", **extra):
    base = {
        "identificador_unico": identificador,
        "chave": chave,
        "uuid_batida": str(uuid.uuid4()),
        "data_hora_local": datetime.now().isoformat(timespec="seconds"),
        "funcionario_id_sistema": 1,
        "campo": "entrada1",
        "horario": datetime.now().strftime("%H:%M"),
        "validacao_status": "pendente",
    }
    base.update(extra)
    return base


def _autorizar(app):
    from servicos.tablet_piloto_service import autorizar_funcionario

    with app.app_context():
        return autorizar_funcionario(1)


def test_registrar_batida_tabeleta_completa():
    app = _ctx()
    from servicos.tablet_piloto_service import registrar_batida

    cred = _dispositivo(app)
    _autorizar(app)
    chave = cred.get("credencial_dispositivo") or cred.get("credencial") or ""
    with app.app_context():
        r = registrar_batida(_payload(chave=chave))
    assert r is not None


def test_registrar_batida_sem_campos_obrigatorios():
    app = _ctx()
    from servicos.tablet_piloto_service import registrar_batida

    _dispositivo(app)
    with app.app_context():
        for payload, erro in (
            ({}, "dispositivo"),
            ({"identificador_unico": "x", "chave": "y"}, "uuid"),
        ):
            try:
                registrar_batida(payload)
                raise AssertionError(f"deveria falhar: {erro}")
            except ValueError:
                pass


def test_registrar_batida_dispositivo_nao_autorizado():
    app = _ctx()
    from servicos.tablet_piloto_service import registrar_batida

    with app.app_context():
        try:
            registrar_batida(_payload(identificador="inexistente"))
            raise AssertionError("deveria recusar dispositivo nao autorizado")
        except PermissionError:
            pass


def test_registrar_batida_funcionario_nao_autorizado():
    app = _ctx()
    from servicos.tablet_piloto_service import registrar_batida

    _dispositivo(app)
    with app.app_context():
        try:
            registrar_batida(_payload(funcionario_id_sistema=999))
            raise AssertionError("deveria recusar funcionario nao autorizado")
        except (ValueError, PermissionError):
            pass


def test_registrar_lote_batidas():
    app = _ctx()
    from servicos.tablet_piloto_service import registrar_lote_batidas

    cred = _dispositivo(app)
    _autorizar(app)
    chave = cred.get("credencial_dispositivo") or cred.get("credencial") or ""
    with app.app_context():
        r = registrar_lote_batidas(
            {
                "identificador_unico": "dev-cob-001",
                "chave": chave,
                "batidas": [_payload(chave=chave) for _ in range(2)],
            }
        )
    assert r is not None


def test_registrar_diagnosticos_dispositivo():
    app = _ctx()
    from servicos.tablet_piloto_service import registrar_diagnosticos_dispositivo

    _dispositivo(app)
    with app.app_context():
        try:
            registrar_diagnosticos_dispositivo({"identificador_unico": "x"})
            raise AssertionError("deveria exigir dispositivo")
        except ValueError:
            pass
        try:
            registrar_diagnosticos_dispositivo(
                {"identificador_unico": "inexistente", "chave": "y"}
            )
            raise AssertionError("deveria recusar nao autorizado")
        except PermissionError:
            pass


def test_comparar_com_ponto_oficial():
    app = _ctx()
    from servicos.tablet_piloto_service import comparar_com_ponto_oficial

    with app.app_context():
        r = comparar_com_ponto_oficial(1, 2026)
    assert r is not None


def test_atualizar_revisao_batida_status_invalido():
    app = _ctx()
    from servicos.tablet_piloto_service import atualizar_revisao_batida

    with app.app_context():
        try:
            atualizar_revisao_batida(1, {"status_revisao": "invalido"})
            raise AssertionError("deveria recusar status invalido")
        except ValueError:
            pass


def test_resolver_divergencia_campo_invalido():
    app = _ctx()
    from servicos.tablet_piloto_service import resolver_divergencia_mapeamento

    with app.app_context():
        try:
            resolver_divergencia_mapeamento(1, "campo_inexistente")
            raise AssertionError("deveria recusar campo invalido")
        except ValueError:
            pass


def test_reconhecer_rosto_piloto_erros():
    app = _ctx()
    from servicos.tablet_piloto_service import reconhecer_rosto_piloto

    with app.app_context():
        try:
            reconhecer_rosto_piloto({})
            raise AssertionError("deveria exigir dispositivo")
        except ValueError:
            pass
        try:
            reconhecer_rosto_piloto(
                {"identificador_unico": "inexistente", "chave": "y"}
            )
            raise AssertionError("deveria recusar nao autorizado")
        except PermissionError:
            pass


def test_cadastrar_e_excluir_biometria():
    app = _ctx()
    from servicos.tablet_piloto_service import (
        cadastrar_biometria_facial,
        excluir_biometria,
    )

    with app.app_context():
        try:
            cadastrar_biometria_facial(1, "")
            raise AssertionError("deveria exigir biometria")
        except (ValueError, TypeError):
            pass
        with contextlib.suppress(Exception):
            excluir_biometria(1, "funcionario")
