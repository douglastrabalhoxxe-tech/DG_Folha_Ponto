"""Cobertura administrativa do piloto: diagnosticos, divergencias, revisao,
recibos, comparacao com o ponto oficial e listagens operacionais."""

import os
import sys
import tempfile
import uuid
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")

PNG_1x1 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
    "z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _ctx():
    from flask import Flask

    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    add_funcionario("Admin Um", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo")
    add_funcionario("Admin Dois", "52998224725", "", "", "Op", 10, "2026-01-01", "Ativo")
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _preparar(app, modo_kiosk=False):
    from servicos.tablet_piloto_service import (
        autorizar_funcionario,
        criar_dispositivo,
        parear_dispositivo,
    )

    with app.app_context():
        autorizar_funcionario(1)
        autorizar_funcionario(2)
        dispositivo_criado = criar_dispositivo(
            {
                "nome": "Tablet Admin",
                "identificador_unico": "dev-admin",
                "gps_modo": "sempre",
                "modo_kiosk": modo_kiosk,
            }
        )
        codigo_pareamento = dispositivo_criado["codigo_pareamento"]
        cred = parear_dispositivo(
            {"identificador_unico": "dev-admin", "codigo": codigo_pareamento},
            ip_origem="10.0.0.9",
        )
    return cred["credencial_dispositivo"]


def _dispositivo_id(app):
    from nucleo.database import get_conn

    with app.app_context(), get_conn() as conn:
        return int(
            conn.execute("SELECT id FROM tablet_dispositivos LIMIT 1").fetchone()[0]
        )


def _batida(app, **extra):
    from nucleo.database import get_conn

    did = _dispositivo_id(app)
    dados = {
        "uuid_batida": str(uuid.uuid4()),
        "funcionario_id_sistema": 1,
        "dispositivo_id": did,
        "data_hora_local": datetime.now().isoformat(timespec="seconds"),
        "data_hora_servidor": datetime.now().isoformat(timespec="seconds"),
    }
    dados.update(extra)
    colunas = ", ".join(dados)
    marcadores = ", ".join("?" for _ in dados)
    with app.app_context(), get_conn() as conn:
        cur = conn.execute(
            f"INSERT INTO tablet_batidas ({colunas}) VALUES ({marcadores})",
            tuple(dados.values()),
        )
        return int(cur.lastrowid)


# ---------------------------------------------------------------- diagnostico
def test_diagnosticos_lote_ramos_e_listagem():
    import pytest

    from servicos.tablet_piloto_service import (
        listar_diagnosticos_dispositivo,
        listar_dispositivos,
        registrar_diagnosticos_dispositivo,
    )

    app = _ctx()
    chave = _preparar(app)
    base = {"identificador_unico": "dev-admin", "chave": chave}
    with app.app_context():
        with pytest.raises(ValueError, match="nao informado"):
            registrar_diagnosticos_dispositivo({})
        with pytest.raises(PermissionError):
            registrar_diagnosticos_dispositivo(
                {"identificador_unico": "dev-admin", "chave": "errada"}
            )
        with pytest.raises(ValueError, match="Lista"):
            registrar_diagnosticos_dispositivo(dict(base, eventos="x"))
        with pytest.raises(ValueError, match="100"):
            registrar_diagnosticos_dispositivo(
                dict(base, eventos=[{"evento_id": str(i), "evento": "e"} for i in range(101)])
            )

        resultado = registrar_diagnosticos_dispositivo(
            dict(
                base,
                eventos=[
                    "ignorado",
                    {"evento": "sem-id"},
                    {"evento_id": "sem-evento"},
                    {
                        "evento_id": "ev-1",
                        "evento": "sync",
                        "detalhes": "texto simples",
                        "fila_pendente": "3",
                        "modo_conexao": "offline",
                        "nivel": "warning",
                    },
                    {
                        "evento_id": "ev-2",
                        "evento": "sync",
                        "detalhes": {
                            "chave": "segredo",
                            "foto_data_url": "x",
                            "offline_pacote": "x",
                            "mensagem": "ok",
                        },
                        "fila_pendente": "",
                    },
                    # Duplicado: INSERT OR IGNORE mantem apenas um.
                    {"evento_id": "ev-1", "evento": "sync"},
                ],
            )
        )
        assert resultado["total_aceito"] == 3
        assert resultado["evento_ids"] == ["ev-1", "ev-2", "ev-1"]

        itens = listar_diagnosticos_dispositivo()
        assert len(itens) == 2
        detalhes = {item["evento_id"]: item["detalhes"] for item in itens}
        assert detalhes["ev-1"] == {"mensagem": "texto simples"}
        assert detalhes["ev-2"] == {"mensagem": "ok"}
        assert all(item["dispositivo_nome"] == "Tablet Admin" for item in itens)

        monitorado = listar_dispositivos()[0]
        assert monitorado["monitoramento"]["fila_pendente_reportada"] == 3


def test_diagnosticos_com_coluna_criptografada(tmp_path, monkeypatch):
    from nucleo.database import get_conn
    from nucleo.tablet_data_crypto import provision_tablet_data_keyring
    from servicos.tablet_piloto_service import (
        listar_diagnosticos_dispositivo,
        registrar_diagnosticos_dispositivo,
    )

    keyring = tmp_path / "tablet.keys.json"
    monkeypatch.setenv("FOLHA_PONTO_TABLET_DATA_KEY_FILE", str(keyring))
    provision_tablet_data_keyring(keyring)

    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        with get_conn() as conn:
            colunas = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(tablet_diagnosticos)")
            }
            if "detalhes_criptografados" not in colunas:
                conn.execute(
                    "ALTER TABLE tablet_diagnosticos "
                    "ADD COLUMN detalhes_criptografados TEXT DEFAULT ''"
                )
        resultado = registrar_diagnosticos_dispositivo(
            {
                "identificador_unico": "dev-admin",
                "chave": chave,
                "eventos": [
                    {
                        "evento_id": "ev-crypto",
                        "evento": "sync",
                        "detalhes": {"mensagem": "cifrada", "token": "abc"},
                    }
                ],
            }
        )
        assert resultado["total_aceito"] == 1
        itens = listar_diagnosticos_dispositivo()
        assert itens[0]["detalhes"]["mensagem"] == "cifrada"


# -------------------------------------------------------------- reconhecimento
def test_reconhecimento_rosto_ramos(monkeypatch):
    import pytest

    import servicos.tablet_piloto_service as svc

    app = _ctx()
    chave = _preparar(app)
    base = {"identificador_unico": "dev-admin", "chave": chave}
    with app.app_context():
        svc.init_tablet_piloto_db()
        from nucleo.database import get_conn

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

        with pytest.raises(ValueError):
            svc.reconhecer_rosto_piloto({})
        with pytest.raises(PermissionError):
            svc.reconhecer_rosto_piloto(
                {"identificador_unico": "dev-admin", "chave": "errada"}
            )

        invalida = svc.reconhecer_rosto_piloto(dict(base, foto_data_url="nao-e-foto"))
        assert invalida["aprovado"] is False
        assert invalida["motivo"] == "foto_invalida"

        monkeypatch.setattr(
            svc,
            "comparar_rosto",
            lambda foto, refs: {
                "aprovado": True,
                "funcionario_id_sistema": 1,
                "confianca": 0.91,
            },
        )
        aprovada = svc.reconhecer_rosto_piloto(
            dict(
                base,
                foto_data_url=f"data:image/png;base64,{PNG_1x1}",
                funcionario_id_sistema=1,
                uuid_batida=str(uuid.uuid4()),
                data_hora_local=datetime.now().isoformat(timespec="seconds"),
            )
        )
        assert aprovada["aprovado"] is True
        assert aprovada["funcionario_id_sistema"] == 1
        assert aprovada["reconhecimento_token"]

        monkeypatch.setattr(
            svc,
            "comparar_rosto",
            lambda foto, refs: {
                "aprovado": True,
                "funcionario_id_sistema": 999,
                "confianca": 0.8,
            },
        )
        nao_autorizado = svc.reconhecer_rosto_piloto(
            dict(base, foto_data_url=f"data:image/png;base64,{PNG_1x1}")
        )
        assert nao_autorizado["aprovado"] is False
        assert nao_autorizado["motivo"] == "funcionario_nao_autorizado"


# --------------------------------------------------------------------- recibo
def test_recibo_batida_e_cursor_eventos():
    import pytest

    from servicos.tablet_piloto_service import (
        AplicacaoPontoPrincipalError,
        listar_eventos_batidas_desde,
        obter_cursor_eventos_batidas,
        obter_recibo_batida,
    )

    app = _ctx()
    chave = _preparar(app)
    base = {"identificador_unico": "dev-admin", "chave": chave}
    id_ok = _batida(app, uuid_batida="uuid-recibo-ok")
    id_portal = _batida(
        app,
        uuid_batida="uuid-recibo-portal",
        origem="portal",
        validacao_status="aprovado",
        status_aplicacao="pendente",
        horario_suspeito=1,
    )
    with app.app_context():
        with pytest.raises(ValueError):
            obter_recibo_batida({})
        with pytest.raises(ValueError, match="UUID"):
            obter_recibo_batida(base)
        with pytest.raises(PermissionError):
            obter_recibo_batida(
                {"identificador_unico": "dev-admin", "chave": "x", "uuid_batida": "x"}
            )
        assert obter_recibo_batida(dict(base, uuid_batida="inexistente")) is None
        assert (
            obter_recibo_batida(
                dict(base, uuid_batida="uuid-recibo-ok"), funcionario_id_permitido=2
            )
            is None
        )

        recibo = obter_recibo_batida(dict(base, uuid_batida="uuid-recibo-ok"))
        assert recibo["id"] == id_ok

        with pytest.raises(AplicacaoPontoPrincipalError):
            obter_recibo_batida(dict(base, uuid_batida="uuid-recibo-portal"))

        cursor = obter_cursor_eventos_batidas()
        assert cursor >= id_portal
        assert listar_eventos_batidas_desde(cursor) == []
        eventos = listar_eventos_batidas_desde(0, 10)
        assert len(eventos) == 2
        assert eventos[0]["status_revisao"]


# --------------------------------------------------------------- divergencias
def _registro_oficial(app, data, **slots):
    from modelos.ponto_model import upsert_registro

    base = {"entrada1": "", "saida1": "", "entrada2": "", "saida2": "", "entrada3": "", "saida3": ""}
    base.update(slots)
    with app.app_context():
        upsert_registro(
            1,
            data,
            base["entrada1"],
            base["saida1"],
            base["entrada2"],
            base["saida2"],
            base["entrada3"],
            base["saida3"],
            status_dia="Trabalho",
            usuario="teste",
        )


def test_divergencias_listar_confirmar_e_resolver():
    import pytest

    from servicos.tablet_piloto_service import (
        listar_batidas,
        listar_divergencias_mapeamento,
        resolver_divergencia_mapeamento,
    )

    app = _ctx()
    _preparar(app)
    dia = datetime.now().date().isoformat()
    horario = f"{dia}T10:00:00"
    _registro_oficial(app, dia, entrada2="11:00:00")
    bid = _batida(
        app,
        data_hora_local=horario,
        mapeamento_status="divergente",
        status_aplicacao="pendente_aprovacao",
    )

    with app.app_context():
        assert len(listar_batidas(dias=1)) == 1
        assert listar_batidas(dias=0)[0]["uuid_batida"]
        divergencias = listar_divergencias_mapeamento()
        assert len(divergencias) == 1
        assert divergencias[0]["campos_oficiais"]["entrada2"] == "11:00:00"
        assert divergencias[0]["funcionario_nome"] == "Admin Um"

        with pytest.raises(ValueError, match="campo oficial"):
            resolver_divergencia_mapeamento(bid, "invalido")
        assert resolver_divergencia_mapeamento(999999, "entrada1") is None

        with pytest.raises(ValueError, match="outro campo"):
            resolver_divergencia_mapeamento(bid, "entrada2")

        resolvida = resolver_divergencia_mapeamento(bid, "entrada1", usuario="gestor")
        assert resolvida["mapeamento_status"] == "mapeado"
        assert resolvida["campo_ponto"] == "entrada1"
        assert resolvida["status_aplicacao"] == "aplicado"
        assert resolvida["registro_ponto_id"]


def test_divergencia_sem_funcionario_e_data_invalida():
    import pytest

    from servicos.tablet_piloto_service import resolver_divergencia_mapeamento

    app = _ctx()
    _preparar(app)
    sem_funcionario = _batida(
        app,
        funcionario_id_sistema=None,
        mapeamento_status="divergente",
    )
    data_invalida = _batida(
        app,
        data_hora_local="data-invalida",
        mapeamento_status="divergente",
    )
    with app.app_context():
        with pytest.raises(ValueError, match="funcion"):
            resolver_divergencia_mapeamento(sem_funcionario, "entrada1")
        with pytest.raises(ValueError, match="data/hora"):
            resolver_divergencia_mapeamento(data_invalida, "entrada1")


def test_confirmar_divergencias_historicas():
    from nucleo.database import get_conn
    from servicos.tablet_piloto_service import confirmar_divergencias_historicas

    app = _ctx()
    _preparar(app)
    antiga = _batida(
        app,
        data_hora_local="2025-12-01T08:00:00",
        mapeamento_status="divergente",
    )
    recente = _batida(
        app,
        data_hora_local=datetime.now().isoformat(timespec="seconds"),
        mapeamento_status="divergente",
    )
    with app.app_context():
        total = confirmar_divergencias_historicas("2025-12-31", usuario="auditor")
        assert total == 1
        with get_conn() as conn:
            antiga_row = conn.execute(
                "SELECT mapeamento_status, status_aplicacao FROM tablet_batidas WHERE id=?",
                (antiga,),
            ).fetchone()
            recente_row = conn.execute(
                "SELECT mapeamento_status FROM tablet_batidas WHERE id=?",
                (recente,),
            ).fetchone()
        assert antiga_row["mapeamento_status"] == "confirmado_historico"
        assert antiga_row["status_aplicacao"] == "confirmado_historico"
        assert recente_row["mapeamento_status"] == "divergente"


# ----------------------------------------------------------- revisao/exclusao
def test_revisao_rejeitada_remove_ponto_oficial():
    from nucleo.database import get_conn
    from servicos.tablet_piloto_service import atualizar_revisao_batida

    app = _ctx()
    _chave = _preparar(app)
    dia = datetime.now().date().isoformat()
    _registro_oficial(app, dia, entrada1="08:00:00")
    with app.app_context():
        with get_conn() as conn:
            registro_id = int(
                conn.execute("SELECT id FROM registros_ponto LIMIT 1").fetchone()[0]
            )
        bid = _batida(
            app,
            data_hora_local=f"{dia}T08:00:00",
            registro_ponto_id=registro_id,
            validacao_status="aprovado",
            status_aplicacao="aplicado",
            status_revisao="aprovada",
            campo_ponto="entrada1",
        )
        with get_conn() as conn:
            conn.execute(
                "UPDATE tablet_batidas SET uuid_batida='uuid-revisao' WHERE id=?",
                (bid,),
            )

    with app.app_context():
        import pytest

        with pytest.raises(ValueError, match="Status"):
            atualizar_revisao_batida(bid, {"status_revisao": "x"})
        assert atualizar_revisao_batida(999999, {"status_revisao": "revisada"}) is None

        revisada = atualizar_revisao_batida(
            bid,
            {"status_revisao": "rejeitada", "motivo_rejeicao": "fora do local"},
            origem="gestor",
        )
        assert revisada["status_revisao"] == "rejeitada"
        assert revisada["registro_ponto_id"] in (None, "")
        assert revisada["status_aplicacao"] == "nao_aplicavel"
        with get_conn() as conn:
            oficial = conn.execute(
                "SELECT entrada1 FROM registros_ponto LIMIT 1"
            ).fetchone()
        # O ponto oficial e removido quando nao restam marcacoes.
        assert oficial is None or oficial["entrada1"] == ""


def test_excluir_batida_regras():
    import pytest

    from servicos.tablet_piloto_service import excluir_batida

    app = _ctx()
    _preparar(app)
    pendente = _batida(app)
    aplicada = _batida(app, status_aplicacao="aplicado")
    with app.app_context():
        assert excluir_batida(999999) is None
        with pytest.raises(ValueError, match="evidencia"):
            excluir_batida(aplicada)
        removida = excluir_batida(pendente, origem="gestor")
        assert removida["id"] == pendente


def test_sync_logs_alertas_e_apk():
    from nucleo.database import get_conn
    from servicos.tablet_piloto_service import (
        listar_alertas_operacionais_fila,
        listar_apk_historico,
        listar_sync_logs,
    )

    app = _ctx()
    _preparar(app)
    did = _dispositivo_id(app)
    with app.app_context():
        with get_conn() as conn:
            conn.execute(
                """
                INSERT INTO tablet_sync_log (
                    dispositivo_id, inicio_em, fim_em, total_enviado,
                    total_aceito, total_rejeitado, erro
                ) VALUES (?, '2026-01-01T10:00:00', '2026-01-01T10:00:05',
                          1, 1, 0, '')
                """,
                (did,),
            )
            conn.execute(
                """
                INSERT INTO tablet_diagnosticos (
                    dispositivo_id, evento_id, evento, uuid_batida, recebido_em
                ) VALUES (?, 'bloq-1',
                          'sincronizacao_batida_bloqueada_para_regularizacao',
                          'uuid-bloqueada', '2026-01-01T10:00:00')
                """,
                (did,),
            )
            conn.execute(
                """
                INSERT INTO tablet_apk_historico (
                    dispositivo_id, apk_tipo, versao_anterior, versao_nova,
                    versao_publicada, sha256_publicado, responsavel, status, origem
                ) VALUES (?, 'ponto', '1.0', '1.1', '1.1', 'hash', 'sistema',
                          'desatualizado', 'sync')
                """,
                (did,),
            )
        assert listar_sync_logs()[0]["total_enviado"] == 1
        alertas = listar_alertas_operacionais_fila()
        assert alertas["total"] == 1
        assert alertas["itens"][0]["motivo"] == "pendencia_bloqueada_no_quiosque"
        assert len(listar_apk_historico()) == 1
        assert listar_apk_historico(did)[0]["versao_nova"] == "1.1"
        assert listar_apk_historico(999999) == []


def test_quem_bateu_hoje():
    from servicos.tablet_piloto_service import listar_quem_bateu_hoje

    app = _ctx()
    _preparar(app)
    agora = datetime.now().isoformat(timespec="seconds")
    _batida(app, data_hora_local=agora)
    _batida(
        app,
        data_hora_local=agora,
        funcionario_id_sistema=2,
        uuid_batida=str(uuid.uuid4()),
    )
    _batida(
        app,
        data_hora_local=(datetime.now() - timedelta(days=3)).isoformat(timespec="seconds"),
        uuid_batida=str(uuid.uuid4()),
    )
    with app.app_context():
        resultado = listar_quem_bateu_hoje()
        assert resultado["total_pessoas"] == 2
        assert resultado["total_batidas"] == 2
        assert resultado["pessoas"][0]["horarios_batidas"]


# ----------------------------------------------------- comparacao com oficial
def test_comparar_simular_e_aplicar_mescla():
    import pytest

    from nucleo.database import get_conn
    from servicos.tablet_piloto_service import (
        aplicar_mescla_controlada_piloto,
        comparar_com_ponto_oficial,
        simular_mescla_piloto,
    )

    app = _ctx()
    _preparar(app)
    hoje = datetime.now().date()
    dia = hoje.isoformat()
    _registro_oficial(app, dia, entrada1="08:00:00", entrada2="12:00:00")
    _batida(app, data_hora_local=f"{dia}T08:00:00", validacao_status="aprovado")
    _batida(app, data_hora_local=f"{dia}T12:05:00", validacao_status="aprovado")
    _batida(
        app,
        data_hora_local=f"{dia}T13:00:00",
        funcionario_id_sistema=2,
        validacao_status="aprovado",
    )
    antigo = (hoje.replace(day=1) - timedelta(days=40)).isoformat()
    _batida(
        app,
        data_hora_local=f"{antigo}T09:00:00",
        validacao_status="aprovado",
        status_revisao="aprovada",
        modo="offline",
        horario_suspeito=1,
    )
    with app.app_context():
        comparacao = comparar_com_ponto_oficial(hoje.month, hoje.year)
        assert comparacao["mes"] == hoje.month
        statuses = {item["status"] for item in comparacao["itens"]}
        assert "conflito" in statuses or "oficial_incompleto" in statuses

        simulado = simular_mescla_piloto(hoje.month, hoje.year)
        assert simulado["resumo"]["bloqueios_sobrescrita"] >= 0
        assert "acoes" in simulado

        with pytest.raises(PermissionError):
            aplicar_mescla_controlada_piloto()

        with get_conn() as conn:
            conn.execute(
                "UPDATE tablet_configuracoes SET valor='1' "
                "WHERE chave='aplicacao_producao_habilitada'"
            )
        with pytest.raises(PermissionError, match="ainda nao foi liberada"):
            aplicar_mescla_controlada_piloto()
