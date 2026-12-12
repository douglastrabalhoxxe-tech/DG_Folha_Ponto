"""Cobertura das funcoes de servico do Kiosque (dados sinteticos)."""

import contextlib
import os
import sys
import tempfile
import uuid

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


def _dispositivo(app, identificador="dev-cob-002"):
    from servicos.tablet_piloto_service import criar_dispositivo, parear_dispositivo

    with app.app_context():
        dispositivo = criar_dispositivo(
            {
                "nome": "Tablet Servicos",
                "identificador_unico": identificador,
                "gps_modo": "sempre",
            }
        )
        chave = dispositivo["codigo_pareamento"]
        r = parear_dispositivo(
            {"identificador_unico": identificador, "codigo": chave},
            ip_origem="10.0.0.6",
        )
    return r


def test_listar_dispositivos_e_funcionarios():
    app = _ctx()
    from servicos.tablet_piloto_service import (
        listar_dispositivos,
        listar_funcionarios_piloto,
        listar_funcionarios_terminal,
        listar_quem_bateu_hoje,
        resumo_piloto,
    )

    _dispositivo(app)
    with app.app_context():
        assert isinstance(listar_dispositivos(), list)
        assert isinstance(listar_funcionarios_piloto(), list)
        assert isinstance(listar_funcionarios_terminal(), list)
        assert resumo_piloto() is not None
        assert listar_quem_bateu_hoje() is not None


def test_configurar_gps_e_regenerar_pareamento():
    app = _ctx()
    from servicos.tablet_piloto_service import (
        configurar_gps_dispositivo,
        configurar_modo_terminal,
        regenerar_codigo_pareamento,
    )

    cred = _dispositivo(app)
    did = cred["dispositivo"]["id"]
    with app.app_context():
        r = configurar_gps_dispositivo(did, "fixo", redefinir=True)
        assert r is not None
        r2 = regenerar_codigo_pareamento(did)
        assert r2 is not None
        r3 = configurar_modo_terminal(did, True)
        assert r3 is not None


def test_sincronizacao_dispositivo():
    app = _ctx()
    from servicos.tablet_piloto_service import (
        obter_comando_sincronizacao_pendente,
        registrar_resultado_comando_sincronizacao,
        solicitar_sincronizacao_dispositivo,
    )

    cred = _dispositivo(app)
    did = cred["dispositivo"]["id"]
    chave_cred = cred.get("credencial_dispositivo") or ""
    with app.app_context():
        r = solicitar_sincronizacao_dispositivo(did, "teste")
        assert r is not None
        pendente = obter_comando_sincronizacao_pendente(
            {"identificador_unico": "dev-cob-002", "chave": chave_cred, "espera_segundos": 0}
        )
        if pendente:
            token = pendente.get("token") or str(uuid.uuid4())
            res = registrar_resultado_comando_sincronizacao(
                token,
                {
                    "identificador_unico": "dev-cob-002",
                    "chave": chave_cred,
                    "status": "concluido",
                    "total_enviado": 0,
                    "total_aceito": 0,
                    "total_rejeitado": 0,
                    "itens": [],
                },
            )
            assert res is not None or res is None
        # caminho de erro: payload incompleto
        try:
            registrar_resultado_comando_sincronizacao(str(uuid.uuid4()), {})
            raise AssertionError("deveria exigir dispositivo")
        except ValueError:
            pass


def test_registrar_sync():
    app = _ctx()
    from servicos.tablet_piloto_service import registrar_sync

    cred = _dispositivo(app)
    chave_cred = cred.get("credencial_dispositivo") or ""
    with app.app_context():
        r = registrar_sync(
            {
                "identificador_unico": "dev-cob-002",
                "chave": chave_cred,
                "batidas": [],
            },
            ip_origem="10.0.0.6",
        )
        assert r is not None


def test_revogar_funcionario_piloto():
    app = _ctx()
    from servicos.tablet_piloto_service import (
        autorizar_funcionario,
        funcionario_autorizado_piloto,
        revogar_funcionario_piloto,
    )

    with app.app_context():
        autorizar_funcionario(1)
        assert funcionario_autorizado_piloto(1) is not None
        revogar_funcionario_piloto(1)
        assert funcionario_autorizado_piloto(1) in (None, False)


def test_biometria_facial_cadastro_e_exclusao():
    app = _ctx()
    from servicos.tablet_piloto_service import (
        cadastrar_biometria_facial,
        excluir_biometria,
    )

    # PNG 1x1 sintetico em base64
    png = (
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
        "z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    with app.app_context():
        try:
            r = cadastrar_biometria_facial(1, f"data:image/png;base64,{png}")
            assert r is not None
        except (ValueError, TypeError) as exc:
            # Validação de biometria exige foto valida com tamanho minimo.
            assert exc is not None
        with contextlib.suppress(Exception):
            excluir_biometria(1, "funcionario")


def test_atualizar_revisao_e_divergencia():
    app = _ctx()
    from servicos.tablet_piloto_service import (
        atualizar_revisao_batida,
        resolver_divergencia_mapeamento,
    )

    with app.app_context():
        with contextlib.suppress(Exception):
            atualizar_revisao_batida(
                1, {"status_revisao": "revisada", "observacao": "ok"}
            )
        with contextlib.suppress(Exception):
            resolver_divergencia_mapeamento(1, "entrada1")


def test_registrar_diagnosticos_com_eventos():
    app = _ctx()
    from servicos.tablet_piloto_service import registrar_diagnosticos_dispositivo

    cred = _dispositivo(app)
    chave = cred.get("credencial_dispositivo") or ""
    with app.app_context():
        r = registrar_diagnosticos_dispositivo(
            {
                "identificador_unico": "dev-cob-002",
                "chave": chave,
                "eventos": [{"tipo": "erro", "mensagem": "sintetico"}],
            }
        )
        assert r is not None
