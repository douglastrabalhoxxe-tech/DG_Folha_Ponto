"""Cobertura do ciclo de vida de dispositivos e comandos de sincronizacao.

Fonte: servicos/tablet_piloto_service.py (linhas 1321-2496).
Banco sintetico em tmpdir; nenhum dado operacional e tocado.
"""

import json
import os
import sys
import tempfile
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _ctx():
    from flask import Flask

    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _criar(app, **extra):
    from servicos.tablet_piloto_service import criar_dispositivo

    payload = {
        "nome": "Tablet Ciclo",
        "identificador_unico": "dev-ciclo",
        "local_instalacao": "Obra",
        "gps_modo": "sempre",
    }
    payload.update(extra)
    with app.app_context():
        return criar_dispositivo(payload)


# ------------------------------------------------------------- dispositivos
def test_criar_dispositivo_validacoes_e_idempotencia():
    import pytest

    from servicos.tablet_piloto_service import criar_dispositivo, listar_dispositivos

    app = _ctx()
    with app.app_context():
        with pytest.raises(ValueError):
            criar_dispositivo({"identificador_unico": "x"})
        with pytest.raises(ValueError):
            criar_dispositivo({"nome": "x"})
        with pytest.raises(ValueError):
            criar_dispositivo({"nome": "x", "identificador_unico": "y", "gps_modo": "lixo"})

        criado = criar_dispositivo(
            {
                "nome": "Primeiro",
                "identificador_unico": "dev-idem",
                "gps_modo": "fixo",
                "modo_kiosk": True,
            }
        )
        assert len(criado["codigo_pareamento"]) == 8  # 8 dígitos (F-04)
        qr = json.loads(criado["qr_payload"])
        assert qr["identificador_unico"] == "dev-idem"

        atualizado = criar_dispositivo(
            {"nome": "Segundo", "identificador_unico": "dev-idem"}
        )
        assert atualizado["dispositivo"]["nome"] == "Segundo"
        assert len(listar_dispositivos()) == 1

        sem_chave = criar_dispositivo(
            {"nome": "Sem chave", "identificador_unico": "dev-sem-chave"}
        )
        assert len(sem_chave["codigo_pareamento"]) == 8


def test_listar_dispositivos_monitoramento_completo():
    from nucleo.database import get_conn
    from servicos.tablet_piloto_service import listar_dispositivos

    app = _ctx()
    _criar(app)
    with app.app_context():
        from servicos.tablet_piloto_service import init_tablet_piloto_db

        init_tablet_piloto_db()
        with get_conn() as conn:
            did = int(
                conn.execute("SELECT id FROM tablet_dispositivos LIMIT 1").fetchone()[0]
            )
            conn.execute(
                """
                INSERT INTO tablet_comandos_dispositivo (
                    token, dispositivo_id, tipo, status, solicitado_em, atualizado_em
                ) VALUES ('tok-1', ?, 'sincronizar_pendentes', 'recebido',
                          '2026-01-01T10:00:00', '2026-01-01T10:00:00')
                """,
                (did,),
            )
            conn.execute(
                """
                INSERT INTO tablet_diagnosticos (
                    dispositivo_id, evento_id, evento, fila_pendente,
                    modo_conexao, recebido_em
                ) VALUES (?, 'ev-1', 'sync', 3, 'offline', '2026-01-01T10:05:00')
                """,
                (did,),
            )
            conn.execute(
                """
                INSERT INTO tablet_sync_log (
                    dispositivo_id, inicio_em, fim_em, total_enviado,
                    total_aceito, total_rejeitado, erro
                ) VALUES (?, '2026-01-01T10:00:00', '2026-01-01T10:00:10',
                          5, 4, 1, 'falha sintetica')
                """,
                (did,),
            )
            conn.execute(
                "UPDATE tablet_dispositivos SET ultimo_sync_em='2026-01-01T10:00:00' WHERE id=?",
                (did,),
            )
        itens = listar_dispositivos()
        assert len(itens) == 1
        item = itens[0]
        assert item["monitoramento"]["fila_pendente_reportada"] == 3
        assert item["monitoramento"]["modo_conexao_reportado"] == "offline"
        assert item["monitoramento"]["falhas_sync_consecutivas"] == 1
        assert item["monitoramento"]["ultimo_sync_resultado"]["total_enviado"] == 5
        assert item["ultimo_comando_sync"]["status"] == "recebido"


def test_atualizar_regenerar_configurar_e_revogar():
    from servicos.tablet_piloto_service import (
        atualizar_dispositivo,
        configurar_gps_dispositivo,
        configurar_modo_terminal,
        regenerar_codigo_pareamento,
        revogar_dispositivo,
    )

    app = _ctx()
    criado = _criar(app)
    did = criado["dispositivo"]["id"]
    with app.app_context():
        import pytest

        with pytest.raises(ValueError):
            atualizar_dispositivo(did, {"nome": ""})
        assert atualizar_dispositivo(999999, {"nome": "x"}) is None
        atualizado = atualizar_dispositivo(
            did, {"nome": "Renomeado", "local_instalacao": "Nova obra"}
        )
        assert atualizado["nome"] == "Renomeado"

        assert regenerar_codigo_pareamento(999999, "1111") is None
        regenerado = regenerar_codigo_pareamento(did)
        assert len(regenerado["codigo_pareamento"]) == 8  # 8 dígitos (F-04)
        assert json.loads(regenerado["qr_payload"])["codigo"] == regenerado["codigo_pareamento"]
        assert len(regenerado["codigo_pareamento"]) == 8

        assert configurar_gps_dispositivo(999999, "fixo") is None
        com_gps = configurar_gps_dispositivo(did, "fixo", redefinir=True)
        assert com_gps["gps_modo"] == "fixo"
        fixo_novamente = configurar_gps_dispositivo(did, "fixo")
        assert fixo_novamente["gps_modo"] == "fixo"

        assert configurar_modo_terminal(999999, True) is None
        kiosk = configurar_modo_terminal(did, True)
        assert kiosk["modo_kiosk"] == 1
        nao_kiosk = configurar_modo_terminal(did, 0)
        assert nao_kiosk["modo_kiosk"] == 0

        assert revogar_dispositivo(999999) is False
        assert revogar_dispositivo(did) is True


def test_excluir_dispositivo_regras_de_historico():
    import pytest

    from nucleo.database import get_conn
    from servicos.tablet_piloto_service import excluir_dispositivo

    app = _ctx()
    criado = _criar(app)
    did = criado["dispositivo"]["id"]
    with app.app_context():
        assert excluir_dispositivo(did) is True
        assert excluir_dispositivo(999999) is False

    criado2 = _criar(app, identificador_unico="dev-historico")
    did2 = criado2["dispositivo"]["id"]
    with app.app_context():
        with get_conn() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO tablet_funcionarios (
                    funcionario_id_sistema, nome, autorizado_piloto
                ) VALUES (99, 'Sintetico', 0)
                """
            )
            conn.execute(
                """
                INSERT INTO tablet_batidas (
                    uuid_batida, funcionario_id_sistema, dispositivo_id,
                    data_hora_local, data_hora_servidor
                ) VALUES ('u-x', 99, ?, '2026-01-01T10:00:00', '2026-01-01T10:00:00')
                """,
                (did2,),
            )
        with pytest.raises(ValueError, match="historico"):
            excluir_dispositivo(did2)


def test_excluir_dispositivo_com_provisionamento():
    import pytest

    from nucleo.database import get_conn
    from servicos.tablet_piloto_service import excluir_dispositivo

    app = _ctx()
    criado = _criar(app)
    did = criado["dispositivo"]["id"]
    with app.app_context():
        with get_conn() as conn:
            colunas = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(tablet_offline_provisionamentos)")
            }
            assert colunas, "tabela de provisionamento deve existir"
            conn.execute(
                """
                INSERT INTO tablet_offline_provisionamentos (
                    provision_id, dispositivo_id, chave_publica_jwk,
                    chave_publica_fingerprint, referencias_hash, manifesto_hash,
                    emitido_em, expira_em, status
                ) VALUES ('prov-1', ?, '{}', 'fp', 'ref', 'man',
                          '2026-01-01T00:00:00', '2030-01-01T00:00:00', 'ativo')
                """,
                (did,),
            )
        with pytest.raises(ValueError, match="provisionamento"):
            excluir_dispositivo(did)


# -------------------------------------------------- sincronizacao/comandos
def _comando_pendente(app, device_id):
    from servicos.tablet_piloto_service import solicitar_sincronizacao_dispositivo

    return solicitar_sincronizacao_dispositivo(device_id, solicitado_por="admin")


def test_solicitar_sincronizacao_ramos():
    import pytest

    from servicos.tablet_piloto_service import (
        ComandoSincronizacaoConflitoError,
        revogar_dispositivo,
        solicitar_sincronizacao_dispositivo,
    )

    app = _ctx()
    did = _criar(app)["dispositivo"]["id"]
    with app.app_context():
        with pytest.raises(ValueError):
            solicitar_sincronizacao_dispositivo("invalido")
        assert solicitar_sincronizacao_dispositivo(999999) is None

        primeiro = solicitar_sincronizacao_dispositivo(did, solicitado_por="  admin  ")
        assert primeiro["reutilizado"] is False
        assert primeiro["comando"]["solicitado_por"] == "admin"

        segundo = solicitar_sincronizacao_dispositivo(did)
        assert segundo["reutilizado"] is True
        assert segundo["comando"]["token"] == primeiro["comando"]["token"]

        revogar_dispositivo(did)
        with pytest.raises(ComandoSincronizacaoConflitoError):
            solicitar_sincronizacao_dispositivo(did)


def test_obter_comando_sincronizacao_pendente():
    import pytest

    from servicos.tablet_piloto_service import (
        criar_dispositivo,
        obter_comando_sincronizacao_pendente,
        parear_dispositivo,
    )

    app = _ctx()
    _criar(app)
    with app.app_context():
        dispositivo_criado = criar_dispositivo(
            {
                "nome": "Ciclo Dispositivo",
                "identificador_unico": "dev-ciclo",
                "gps_modo": "sempre",
            }
        )
        codigo_pareamento = dispositivo_criado["codigo_pareamento"]
        cred = parear_dispositivo(
            {"identificador_unico": "dev-ciclo", "codigo": codigo_pareamento}
        )
        chave = cred["credencial_dispositivo"]
        with pytest.raises(ValueError):
            obter_comando_sincronizacao_pendente({})
        with pytest.raises(PermissionError):
            obter_comando_sincronizacao_pendente(
                {"identificador_unico": "dev-ciclo", "chave": "errada"}
            )

        base = {"identificador_unico": "dev-ciclo", "chave": chave}
        assert obter_comando_sincronizacao_pendente(base) is None

        await_cmd = dict(base, aguardar_segundos=0)
        with pytest.raises(ValueError):
            obter_comando_sincronizacao_pendente(dict(base, aguardar_segundos=True))
        with pytest.raises(ValueError):
            obter_comando_sincronizacao_pendente(dict(base, aguardar_segundos="x"))
        with pytest.raises(ValueError):
            obter_comando_sincronizacao_pendente(dict(base, aguardar_segundos=11))

        from servicos.tablet_piloto_service import solicitar_sincronizacao_dispositivo

        solicitacao = solicitar_sincronizacao_dispositivo(1)
        assert solicitacao is not None
        recebido = obter_comando_sincronizacao_pendente(await_cmd)
        assert recebido["token"] == solicitacao["comando"]["token"]
        novamente = obter_comando_sincronizacao_pendente(base)
        assert novamente["token"] == solicitacao["comando"]["token"]


def test_registrar_resultado_comando_ramos():
    import pytest

    from servicos.tablet_piloto_service import (
        ComandoSincronizacaoConflitoError,
        criar_dispositivo,
        obter_comando_sincronizacao_pendente,
        parear_dispositivo,
        registrar_resultado_comando_sincronizacao,
        solicitar_sincronizacao_dispositivo,
    )

    app = _ctx()
    _criar(app)
    with app.app_context():
        dispositivo_criado = criar_dispositivo(
            {
                "nome": "Ciclo Dispositivo",
                "identificador_unico": "dev-ciclo",
                "gps_modo": "sempre",
            }
        )
        codigo_pareamento = dispositivo_criado["codigo_pareamento"]
        cred = parear_dispositivo(
            {"identificador_unico": "dev-ciclo", "codigo": codigo_pareamento}
        )
        chave = cred["credencial_dispositivo"]
        comando = solicitar_sincronizacao_dispositivo(1)
        token = comando["comando"]["token"]
        obter_comando_sincronizacao_pendente(
            {"identificador_unico": "dev-ciclo", "chave": chave}
        )
        base = {"identificador_unico": "dev-ciclo", "chave": chave, "status": "concluido"}

        with pytest.raises(ValueError):
            registrar_resultado_comando_sincronizacao(token, {})
        with pytest.raises(ValueError):
            registrar_resultado_comando_sincronizacao("nao-uuid", base)
        with pytest.raises(ValueError):
            registrar_resultado_comando_sincronizacao(
                token, dict(base, status="outro")
            )
        with pytest.raises(ValueError):
            registrar_resultado_comando_sincronizacao(
                token,
                dict(base, total_enviado=1, total_aceito=1, total_rejeitado=1),
            )
        with pytest.raises(ValueError):
            registrar_resultado_comando_sincronizacao(
                token, dict(base, total_enviado=True)
            )
        with pytest.raises(PermissionError):
            registrar_resultado_comando_sincronizacao(
                token, dict(base, chave="errada")
            )
        with pytest.raises(ValueError):
            registrar_resultado_comando_sincronizacao(token, base, comando_id="x")
        assert (
            registrar_resultado_comando_sincronizacao(
                token, base, comando_id=999999
            )
            is None
        )
        assert (
            registrar_resultado_comando_sincronizacao(str(uuid.uuid4()), base) is None
        )

        concluido = registrar_resultado_comando_sincronizacao(
            token,
            dict(base, total_enviado=2, total_aceito=2, total_pendente=0),
        )
        assert concluido["status"] == "concluido"
        assert concluido["total_aceito"] == 2

        repetido = registrar_resultado_comando_sincronizacao(
            token,
            dict(base, total_enviado=2, total_aceito=2, total_pendente=0),
        )
        assert repetido["status"] == "concluido"
        with pytest.raises(ComandoSincronizacaoConflitoError):
            registrar_resultado_comando_sincronizacao(
                token, dict(base, total_enviado=1, total_aceito=1)
            )

    with app.app_context():
        comando_erro = solicitar_sincronizacao_dispositivo(1)
    with app.app_context():
        resultado_erro = registrar_resultado_comando_sincronizacao(
            comando_erro["comando"]["token"],
            {"identificador_unico": "dev-ciclo", "chave": chave, "status": "erro"},
        )
        assert resultado_erro is not None
        assert resultado_erro["erro"] == "Falha de sincronizacao informada pelo dispositivo."


# -------------------------------------------------- funcionarios do piloto
def test_autorizar_listar_e_revogar_funcionarios():
    import pytest

    from modelos.funcionarios_model import add_funcionario
    from servicos.tablet_piloto_service import (
        autorizar_funcionario,
        funcionario_autorizado_piloto,
        listar_funcionarios_piloto,
        listar_funcionarios_terminal,
        revogar_funcionario_piloto,
    )

    app = _ctx()
    with app.app_context():
        fid = add_funcionario(
            "Piloto Um", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo"
        )
        inativo = add_funcionario(
            "Piloto Inativo", "52998224725", "", "", "Op", 10, "2026-01-01", "Inativo"
        )
        with pytest.raises(ValueError):
            autorizar_funcionario(999999)
        with pytest.raises(ValueError):
            autorizar_funcionario(inativo)

        autorizado = autorizar_funcionario(fid)
        assert autorizado["autorizado_piloto"] == 1
        assert autorizado["nome"] == "Piloto Um"

        assert autorizado["nome"]
        assert funcionario_autorizado_piloto(fid) is True
        assert funcionario_autorizado_piloto(inativo) is False
        assert funcionario_autorizado_piloto(999999) is False

        assert any(
            item["funcionario_id_sistema"] == fid for item in listar_funcionarios_piloto()
        )
        terminais = listar_funcionarios_terminal()
        assert terminais and terminais[0]["funcionario_id_sistema"] == fid

        revogado = revogar_funcionario_piloto(fid, actor="admin", motivo="teste")
        assert revogado["autorizado_piloto"] == 0
        assert revogado["status"] == "Revogado"
        assert revogado["exige_novo_cadastro_facial"] is True

        inativado = revogar_funcionario_piloto(
            fid, motivo="funcionario_inativado"
        )
        assert inativado["status"] == "Inativo"

        sem_registro = revogar_funcionario_piloto(999999)
        assert sem_registro["funcionario_id_sistema"] == 999999
        assert sem_registro["nome"] == ""

        reautorizado = autorizar_funcionario(fid)
        assert reautorizado["autorizado_piloto"] == 1


def test_pareamento_validacao_e_autoridade():
    import pytest

    from servicos.tablet_piloto_service import (
        _aplicacao_principal_habilitada,
        _buscar_dispositivo_autorizado,
        _validar_autoridade_dispositivo,
        criar_dispositivo,
        parear_dispositivo,
        validar_dispositivo_pareado,
        validar_dispositivo_quiosque_fixo,
    )

    app = _ctx()
    _criar(app, modo_kiosk=True)
    with app.app_context():
        dispositivo_criado = criar_dispositivo(
            {
                "nome": "Tablet Pareamento",
                "identificador_unico": "dev-pareamento",
                "gps_modo": "sempre",
                "modo_kiosk": True,
            }
        )
        codigo_pareamento = dispositivo_criado["codigo_pareamento"]
        with pytest.raises(ValueError):
            parear_dispositivo({})
        with pytest.raises(ValueError):
            parear_dispositivo({"identificador_unico": "dev-pareamento"})
        with pytest.raises(PermissionError):
            parear_dispositivo({"identificador_unico": "dev-pareamento", "codigo": "0000"})

        cred = parear_dispositivo(
            {"identificador_unico": "dev-pareamento", "codigo": codigo_pareamento}, ip_origem="10.0.0.1"
        )
        chave = cred["credencial_dispositivo"]
        assert chave
        assert cred["dispositivo"]["modo_kiosk"] is True

        # Tentar parear novamente com o código de pareamento original deve falhar
        # (já foi consumido e expirou)
        with pytest.raises(PermissionError, match="Codigo de pareamento expirado"):
            parear_dispositivo(
                {"identificador_unico": "dev-pareamento", "codigo": codigo_pareamento}
            )

        # Tentar parear com a credencial forte também deve falhar
        # (parear_dispositivo espera o código de pareamento, não a credencial forte)
        with pytest.raises(PermissionError):
            parear_dispositivo(
                {"identificador_unico": "dev-pareamento", "codigo": chave}
            )

        # Validações usando a credencial forte (via headers)
        assert validar_dispositivo_pareado("dev-pareamento", chave) is True
        assert validar_dispositivo_pareado("dev-pareamento", "errada") is False
        assert validar_dispositivo_quiosque_fixo("dev-pareamento", chave) is True
        assert validar_dispositivo_quiosque_fixo("dev-pareamento", "errada") is False
        assert _buscar_dispositivo_autorizado("dev-pareamento", "errada") == {}

        _validar_autoridade_dispositivo({"modo_kiosk": 1}, exigir_modo_kiosk=True)
        with pytest.raises(PermissionError):
            _validar_autoridade_dispositivo({"modo_kiosk": 0}, exigir_modo_kiosk=True)

        assert _aplicacao_principal_habilitada() is True


def test_pareamento_codigo_ja_utilizado_em_corrida(monkeypatch):
    import pytest

    import servicos.tablet_piloto_service as svc

    app = _ctx()
    _criar(app)
    with app.app_context():
        dispositivo_criado = svc.criar_dispositivo(
            {
                "nome": "Ciclo Dispositivo",
                "identificador_unico": "dev-ciclo",
                "gps_modo": "sempre",
            }
        )
        codigo_pareamento = dispositivo_criado["codigo_pareamento"]

    class _ZeroCursor:
        rowcount = 0

    class _Proxy:
        def __init__(self, conn):
            self._conn = conn

        def execute(self, sql, params=()):
            if "SET chave_hash=?, credencial_forte_hash=?" in sql:
                # Simula outro terminal que consumiu o codigo entre a leitura
                # e o UPDATE condicional.
                return _ZeroCursor()
            return self._conn.execute(sql, params)

        def __getattr__(self, item):
            return getattr(self._conn, item)

    class _Ctx:
        def __init__(self, ctx):
            self._ctx = ctx

        def __enter__(self):
            return _Proxy(self._ctx.__enter__())

        def __exit__(self, *exc):
            return self._ctx.__exit__(*exc)

    original_conn = svc.get_tablet_conn
    monkeypatch.setattr(svc, "get_tablet_conn", lambda: _Ctx(original_conn()))
    with app.app_context(), pytest.raises(PermissionError, match="ja foi utilizado"):
        svc.parear_dispositivo(
            {"identificador_unico": "dev-ciclo", "codigo": codigo_pareamento}
        )
