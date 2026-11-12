"""Cobertura dos helpers puros de servicos/tablet_piloto_service.py.

Nao toca dados reais: todo cenario usa banco sintetico em tmpdir.
"""

import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _ctx(chave_secreta="segredo-de-teste"):
    from flask import Flask
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    app = Flask(__name__)
    if chave_secreta is not None:
        app.config["SECRET_KEY"] = chave_secreta
    return app


def _tabela_simples(conn, nome, colunas):
    conn.execute(f"CREATE TABLE {nome} ({', '.join(colunas)})")


# ---------------------------------------------------------------- sqlite/util
def test_sqlite_esta_ocupado_reconhece_codigos_e_mensagens():
    from servicos.tablet_piloto_service import _sqlite_esta_ocupado

    class ErroBusy(Exception):
        sqlite_errorname = "SQLITE_BUSY_TIMEOUT"

    class ErroLocked(Exception):
        sqlite_errorname = "SQLITE_LOCKED"

    assert _sqlite_esta_ocupado(ErroBusy("qualquer")) is True
    assert _sqlite_esta_ocupado(ErroLocked("qualquer")) is True
    assert _sqlite_esta_ocupado(Exception("database is locked")) is True
    assert _sqlite_esta_ocupado(Exception("Database Is Busy")) is True
    assert _sqlite_esta_ocupado(Exception("constraint failed")) is False
    assert _sqlite_esta_ocupado(Exception("")) is False


def test_float_or_none_e_normalizacoes_basicas():
    from servicos.tablet_piloto_service import (
        _float_or_none,
        _join_unique_notes,
        _normalizar_apk_tipo,
        _normalizar_obra_local,
        _normalizar_prova_vida_info,
        _prova_vida_desativada,
        _slot_label,
        _sha256,
        _now_iso,
    )

    assert _float_or_none(None) is None
    assert _float_or_none("") is None
    assert _float_or_none("1,5") is None
    assert _float_or_none("2.75") == 2.75

    info = _normalizar_prova_vida_info(
        {"status": " ok ", "motivo": " vivo ", "acao": "piscar", "confianca": "0.9"}
    )
    assert info["status"] == "ok"
    assert info["motivo"] == "vivo"
    assert info["acao"] == "piscar"
    assert info["confianca"] == 0.9
    assert info["movimento"] is None
    assert _normalizar_prova_vida_info(None)["status"] == ""

    desativada = _prova_vida_desativada()
    assert desativada["status"] == "nao_exigida"
    assert desativada["motivo"] == "desativada"

    assert _normalizar_apk_tipo("portal") == "portal"
    assert _normalizar_apk_tipo(" PONTO ") == "ponto"
    assert _normalizar_apk_tipo("outro") == "ponto"
    assert _normalizar_apk_tipo(None) == "ponto"

    assert _normalizar_obra_local("  Obra   Central  ") == "Obra Central"
    assert _normalizar_obra_local(None) == ""
    assert len(_normalizar_obra_local("x" * 300)) == 120

    assert _join_unique_notes("a | B", "b | c", None, "") == "a | B | c"

    assert _slot_label("entrada1")
    assert _slot_label("slot_desconhecido") == "slot_desconhecido"

    assert len(_sha256("abc")) == 64
    assert _sha256(None) == _sha256("")
    assert "T" in _now_iso()


# ------------------------------------------------------------ token facial
def test_reconhecimento_serializer_exige_secret_key():
    import pytest

    from servicos.tablet_piloto_service import _reconhecimento_serializer

    app = _ctx(chave_secreta=None)
    with app.app_context(), pytest.raises(RuntimeError):
        _reconhecimento_serializer()

    app2 = _ctx()
    with app2.app_context():
        assert _reconhecimento_serializer() is not None


def test_emitir_token_reconhecimento_validacoes():
    import pytest

    from servicos.tablet_piloto_service import _emitir_token_reconhecimento

    app = _ctx()
    agora = datetime.now()
    with app.app_context():
        token = _emitir_token_reconhecimento("dev-1", 7)
        assert isinstance(token, str) and token

        token_v2 = _emitir_token_reconhecimento(
            "dev-1",
            7,
            uuid_batida="uuid-1",
            data_hora_local=agora.isoformat(timespec="seconds"),
        )
        assert isinstance(token_v2, str) and token_v2

        with pytest.raises(ValueError):
            _emitir_token_reconhecimento("dev-1", 7, uuid_batida="uuid-1")
        with pytest.raises(ValueError):
            _emitir_token_reconhecimento(
                "dev-1", 7, uuid_batida="x" * 101, data_hora_local=agora.isoformat()
            )
        with pytest.raises(ValueError):
            _emitir_token_reconhecimento(
                "dev-1", 7, uuid_batida="uuid-1", data_hora_local="nao-e-data"
            )
        antiga = (agora - timedelta(minutes=10)).isoformat(timespec="seconds")
        with pytest.raises(ValueError):
            _emitir_token_reconhecimento(
                "dev-1", 7, uuid_batida="uuid-1", data_hora_local=antiga
            )


def test_validar_token_reconhecimento_caminhos():
    import pytest
    from itsdangerous import BadSignature

    from servicos.tablet_piloto_service import (
        _emitir_token_reconhecimento,
        _validar_token_reconhecimento,
    )

    app = _ctx()
    agora = datetime.now()
    horario = agora.isoformat(timespec="seconds")
    with app.app_context():
        with pytest.raises(ValueError, match="ausente"):
            _validar_token_reconhecimento("", "dev-1", 7)
        with pytest.raises(ValueError, match="invalida"):
            _validar_token_reconhecimento("token-que-nao-assina", "dev-1", 7)

        token_v2 = _emitir_token_reconhecimento(
            "dev-1", 7, uuid_batida="uuid-1", data_hora_local=horario
        )
        payload = _validar_token_reconhecimento(
            token_v2, "dev-1", 7, uuid_batida="uuid-1", data_hora_local=horario
        )
        assert payload["entrega_tardia_segura"] is True
        assert payload["uuid_batida"] == "uuid-1"

        with pytest.raises(ValueError, match="nao corresponde"):
            _validar_token_reconhecimento(
                token_v2, "dev-outro", 7, uuid_batida="uuid-1", data_hora_local=horario
            )
        with pytest.raises(ValueError, match="nao corresponde"):
            _validar_token_reconhecimento(
                token_v2, "dev-1", 8, uuid_batida="uuid-1", data_hora_local=horario
            )
        with pytest.raises(ValueError, match="nao corresponde"):
            _validar_token_reconhecimento(
                token_v2, "dev-1", 7, uuid_batida="", data_hora_local=horario
            )
        with pytest.raises(ValueError, match="nao corresponde"):
            _validar_token_reconhecimento(
                token_v2, "dev-1", 7, uuid_batida="uuid-1", data_hora_local=""
            )
        with pytest.raises(ValueError, match="nao corresponde"):
            _validar_token_reconhecimento(
                token_v2,
                "dev-1",
                7,
                uuid_batida="uuid-2",
                data_hora_local=horario,
            )
        # Token v2 cujo horario da batida nao casa com o instante de emissao.
        serializer = _serializer_for(app)
        horario_antigo = (agora - timedelta(minutes=30)).isoformat(timespec="seconds")
        token_dessincronizado = serializer.dumps(
            {
                "versao": 2,
                "identificador_unico": "dev-1",
                "funcionario_id_sistema": 7,
                "uuid_batida": "uuid-1",
                "data_hora_local": horario_antigo,
            }
        )
        with pytest.raises(ValueError, match="Horario da batida"):
            _validar_token_reconhecimento(
                token_dessincronizado,
                "dev-1",
                7,
                uuid_batida="uuid-1",
                data_hora_local=horario_antigo,
            )
        token_horario_lixo = serializer.dumps(
            {
                "versao": 2,
                "identificador_unico": "dev-1",
                "funcionario_id_sistema": 7,
                "uuid_batida": "uuid-1",
                "data_hora_local": "lixo",
            }
        )
        with pytest.raises(ValueError, match="Horario da batida"):
            _validar_token_reconhecimento(
                token_horario_lixo,
                "dev-1",
                7,
                uuid_batida="uuid-1",
                data_hora_local="lixo",
            )

        token_v1 = _emitir_token_reconhecimento("dev-1", 7)
        payload_v1 = _validar_token_reconhecimento(token_v1, "dev-1", 7)
        assert payload_v1["identificador_unico"] == "dev-1"
        assert payload_v1["funcionario_id_sistema"] == 7

        # Emissao nao-datetime: payload adulterado assinado corretamente.
        serializer = _serializer_for(app)
        token_ruim = serializer.dumps(
            {"identificador_unico": "dev-1", "funcionario_id_sistema": 7}
        )
        app.config["SECRET_KEY"] = "outra-chave"
        with pytest.raises((ValueError, BadSignature)):
            _validar_token_reconhecimento(token_ruim, "dev-1", 7)


def _serializer_for(app):
    from itsdangerous import URLSafeTimedSerializer

    return URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="tablet-piloto-reconhecimento-v1")


def test_validar_token_expirado_e_emissao_invalida(monkeypatch):
    import pytest
    from itsdangerous import SignatureExpired

    import servicos.tablet_piloto_service as svc

    app = _ctx()

    class SerializerExpirado:
        def loads(self, *args, **kwargs):
            raise SignatureExpired("expirou")

        def dumps(self, *_args, **_kwargs):
            return "token"

    with app.app_context():
        monkeypatch.setattr(svc, "_reconhecimento_serializer", lambda: SerializerExpirado())
        with pytest.raises(ValueError, match="expirada"):
            svc._validar_token_reconhecimento("token", "dev-1", 7)

    class SerializerEmissaoInvalida:
        def loads(self, *args, **kwargs):
            return ({"identificador_unico": "dev-1", "funcionario_id_sistema": 7}, "agora")

    with app.app_context():
        monkeypatch.setattr(
            svc, "_reconhecimento_serializer", lambda: SerializerEmissaoInvalida()
        )
        with pytest.raises(ValueError, match="Data de emissao"):
            svc._validar_token_reconhecimento("token", "dev-1", 7)


# ------------------------------------------------------- row dict / merge
def test_row_dict_e_required_row_dict():
    import pytest

    from servicos.tablet_piloto_service import _required_row_dict, _row_dict

    assert _row_dict(None) is None
    assert _row_dict({"a": 1}) == {"a": 1}
    with pytest.raises(TypeError):
        _row_dict(42)
    with pytest.raises(ValueError):
        _required_row_dict(None)
    assert _required_row_dict({"b": 2}) == {"b": 2}


def test_tablet_data_protection_enabled_sem_coluna_e_com_versao():
    from nucleo.database import get_conn
    from servicos.tablet_piloto_service import _tablet_data_protection_enabled

    with get_conn() as conn:
        _tabela_simples(conn, "tablet_batidas", ["id INTEGER"])
        assert _tablet_data_protection_enabled(conn) is False
        conn.execute("DROP TABLE tablet_batidas")
        _tabela_simples(
            conn, "tablet_batidas", ["id INTEGER", "dados_sensiveis_criptografados TEXT"]
        )
        _tabela_simples(conn, "tablet_configuracoes", ["chave TEXT", "valor TEXT"])
        assert _tablet_data_protection_enabled(conn) is False
        conn.execute(
            "INSERT INTO tablet_configuracoes (chave, valor) VALUES ('versao_schema', '14')"
        )
        assert _tablet_data_protection_enabled(conn) is False
        conn.execute("UPDATE tablet_configuracoes SET valor='lixo'")
        assert _tablet_data_protection_enabled(conn) is False
        conn.execute("UPDATE tablet_configuracoes SET valor='15'")
        assert _tablet_data_protection_enabled(conn) is True
        conn.execute("DROP TABLE tablet_batidas")
        conn.execute("DROP TABLE tablet_configuracoes")


def test_merge_tablet_protected_sem_token_remove_campo():
    from servicos.tablet_piloto_service import _merge_tablet_protected

    item = {"id": 1, "dados_sensiveis_criptografados": ""}
    out = _merge_tablet_protected(
        item,
        table="tablet_batidas",
        record=1,
        token_field="dados_sensiveis_criptografados",
        field="dados_sensiveis",
    )
    assert "dados_sensiveis_criptografados" not in out


def test_tablet_batida_row_dict_e_sync_log_row_dict():
    import pytest

    from servicos.tablet_piloto_service import (
        _required_sync_log_row_dict,
        _required_tablet_batida_row_dict,
        _sync_log_row_dict,
        _tablet_batida_row_dict,
    )

    assert _tablet_batida_row_dict(None) is None
    assert _tablet_batida_row_dict({}) is None
    item = _tablet_batida_row_dict(
        {"id": 3, "uuid_batida": "u", "integridade_mac": "abc", "dados_sensiveis_criptografados": ""}
    )
    assert item == {
        "id": 3,
        "uuid_batida": "u",
        "dados_sensiveis_criptografados": "",
    }

    assert _sync_log_row_dict(None) is None
    assert _sync_log_row_dict({}) is None
    assert _sync_log_row_dict({"id": 1, "detalhes_criptografados": ""}) == {"id": 1}

    with pytest.raises(ValueError):
        _required_tablet_batida_row_dict(None)
    with pytest.raises(ValueError):
        _required_sync_log_row_dict(None)


def test_hydrate_funcionario_identity():
    from modelos.funcionarios_model import add_funcionario
    from servicos.tablet_piloto_service import _hydrate_funcionario_identity

    app = _ctx()
    with app.app_context():
        fid = add_funcionario(
            "Hidratado", "11144477735", "", "", "Analista", 10, "2026-01-01", "Ativo"
        )
        assert _hydrate_funcionario_identity({"id": 1}) == {"id": 1}
        preservado = {"funcionario_id_sistema": fid, "nome": "Ja tem"}
        assert _hydrate_funcionario_identity(dict(preservado)) == preservado

        item = _hydrate_funcionario_identity({"funcionario_id_sistema": fid})
        assert item["nome"] == "Hidratado"
        assert item["funcionario_nome"] == "Hidratado"
        assert "cargo" in item and "departamento" in item

        inexistente = _hydrate_funcionario_identity({"funcionario_id_sistema": 999999})
        assert "nome" not in inexistente


def test_comando_sincronizacao_row_dict():
    from servicos.tablet_piloto_service import _comando_sincronizacao_row_dict

    assert _comando_sincronizacao_row_dict(None) is None
    item = _comando_sincronizacao_row_dict(
        {
            "id": 1,
            "dispositivo_id": 9,
            "solicitado_por": "admin",
            "status": "erro",
            "finalizado_em": "2026-01-01T10:00:00",
            "total_enviado": "4",
            "total_aceito": "3",
            "total_rejeitado": "1",
            "total_pendente": "0",
        }
    )
    assert "dispositivo_id" not in item
    assert item["concluido_em"] == "2026-01-01T10:00:00"
    assert item["erro_em"] == "2026-01-01T10:00:00"
    assert item["resultado"]["enviados"] == 4
    assert item["resultado"]["batidas_sincronizadas"] == 3

    sem_auditoria = _comando_sincronizacao_row_dict(
        {"id": 2, "solicitado_por": "admin", "status": "pendente"}, incluir_auditoria=False
    )
    assert "solicitado_por" not in sem_auditoria
    assert sem_auditoria["erro_em"] == ""
    assert sem_auditoria["resultado"]["pendentes"] == 0


def test_dispositivo_row_dict_sem_token():
    from servicos.tablet_piloto_service import (
        _dispositivo_row_dict,
        _required_dispositivo_row_dict,
    )

    assert _dispositivo_row_dict(None) is None
    assert _dispositivo_row_dict({}) is None
    item = _dispositivo_row_dict(
        {
            "id": 1,
            "identificador_unico": "dev",
            "chave_hash": "x",
            "credencial_forte_hash": "y",
            "offline_chave_publica_fingerprint": "z",
            "codigo_pareamento": "",
            "dados_sensiveis_criptografados": "",
        }
    )
    assert "chave_hash" not in item
    assert "credencial_forte_hash" not in item
    assert "offline_chave_publica_fingerprint" not in item
    assert item["codigo_pareamento"] == ""
    assert item["apk_status"]["tipo"] == "ponto"
    assert "apk_status" in item and "apk_publicado" in item


def test_required_dispositivo_row_dict_erro():
    import pytest

    from servicos.tablet_piloto_service import _required_dispositivo_row_dict

    with pytest.raises(ValueError):
        _required_dispositivo_row_dict(None)


# --------------------------------------------------------- regras de batida
def test_funcionario_principal_ativo_e_aprovacoes():
    from servicos.tablet_piloto_service import (
        _dispositivo_aplica_direto,
        _funcionario_principal_ativo,
        _validacao_facial_aprovada,
    )

    assert _funcionario_principal_ativo(None) is False
    assert _funcionario_principal_ativo({"ativo": 1, "status": "Ativo"}) is True
    assert _funcionario_principal_ativo({"ativo": "0", "status": "Ativo"}) is False
    assert _funcionario_principal_ativo({"status": "Inativo"}) is False

    assert _validacao_facial_aprovada("aprovado") is True
    assert _validacao_facial_aprovada("aprovado_offline") is True
    assert _validacao_facial_aprovada("pendente") is False
    assert _validacao_facial_aprovada(None) is False

    assert _dispositivo_aplica_direto({"modo_kiosk": 1}) is True
    assert _dispositivo_aplica_direto({"modo_kiosk": 0}) is False
    assert _dispositivo_aplica_direto(None) is False


def test_batida_pode_aplicar_principal_matriz():
    from servicos.tablet_piloto_service import _batida_pode_aplicar_principal

    assert _batida_pode_aplicar_principal(None) is False
    assert _batida_pode_aplicar_principal({"validacao_status": "pendente"}) is False
    assert (
        _batida_pode_aplicar_principal(
            {"validacao_status": "aprovado", "status_revisao": "rejeitada"}
        )
        is False
    )
    assert (
        _batida_pode_aplicar_principal(
            {"validacao_status": "aprovado", "status_aplicacao": "aplicado"}
        )
        is False
    )
    assert (
        _batida_pode_aplicar_principal(
            {"validacao_status": "aprovado", "origem": "portal", "horario_suspeito": 0}
        )
        is True
    )
    assert (
        _batida_pode_aplicar_principal(
            {"validacao_status": "aprovado", "origem": "portal", "horario_suspeito": 1}
        )
        is False
    )
    assert (
        _batida_pode_aplicar_principal(
            {"validacao_status": "aprovado", "status_revisao": "aprovada"}
        )
        is True
    )
    assert (
        _batida_pode_aplicar_principal(
            {"validacao_status": "aprovado"}, dispositivo={"modo_kiosk": 1}
        )
        is True
    )
    assert (
        _batida_pode_aplicar_principal(
            {"validacao_status": "aprovado", "horario_suspeito": 1},
            dispositivo={"modo_kiosk": 1},
        )
        is False
    )
    assert _batida_pode_aplicar_principal({"validacao_status": "aprovado"}) is False


def test_exigir_recibo_oficial_portal():
    from servicos.tablet_piloto_service import (
        AplicacaoPontoPrincipalError,
        _exigir_recibo_oficial_portal,
    )

    ok = {
        "origem": "portal",
        "validacao_status": "aprovado",
        "status_aplicacao": "aplicado",
        "registro_ponto_id": 10,
        "campo_ponto": "entrada1",
    }
    assert _exigir_recibo_oficial_portal(ok) == ok

    sem_recibo = dict(ok, registro_ponto_id=None)
    try:
        _exigir_recibo_oficial_portal(sem_recibo)
        raise AssertionError("deveria exigir recibo oficial")
    except AplicacaoPontoPrincipalError:
        pass

    fora_do_portal = {"origem": "tablet", "validacao_status": "aprovado"}
    assert _exigir_recibo_oficial_portal(fora_do_portal) == fora_do_portal


def test_batida_exige_obra_local():
    from servicos.tablet_piloto_service import _batida_exige_obra_local

    assert _batida_exige_obra_local(None, {"status": "obtida"}) is False
    assert (
        _batida_exige_obra_local({"modo_kiosk": 1, "gps_modo": "sempre"}, {"status": "obtida"})
        is False
    )
    assert (
        _batida_exige_obra_local({"modo_kiosk": 0, "gps_modo": "fixo"}, {"status": "obtida"})
        is False
    )
    assert (
        _batida_exige_obra_local({"modo_kiosk": 0, "gps_modo": "sempre"}, {"status": "obtida"})
        is True
    )
    assert (
        _batida_exige_obra_local({"modo_kiosk": 0, "gps_modo": "sempre"}, {"status": "negada"})
        is False
    )


# ------------------------------------------------------ apk/localizacao
def test_apk_publicado_info_trata_tipo_invalido(monkeypatch):
    import servicos.tablet_piloto_service as svc

    chamadas = []

    def fake_info(tipo):
        chamadas.append(tipo)
        if tipo == "ponto":
            return {"version": "1.0"}
        raise ValueError("tipo invalido")

    monkeypatch.setattr(svc, "android_apk_info", fake_info)
    assert svc._apk_publicado_info("inexistente") == {"version": "1.0"}
    assert chamadas == ["ponto"]


def test_apk_status_dispositivo_status_possiveis(monkeypatch):
    import servicos.tablet_piloto_service as svc

    monkeypatch.setattr(
        svc,
        "_apk_publicado_info",
        lambda tipo: {
            "version": "2.0",
            "available": True,
            "sha256": "abc",
            "responsavel": "dev",
            "publicado_em": "2026-01-01",
        },
    )
    assert svc._apk_status_dispositivo("ponto", "")["status"] == "nao_informado"
    assert svc._apk_status_dispositivo("ponto", "1.0")["status"] == "desatualizado"
    assert svc._apk_status_dispositivo("ponto", "2.0")["status"] == "atualizado"

    monkeypatch.setattr(
        svc, "_apk_publicado_info", lambda tipo: {"version": "", "available": False}
    )
    assert svc._apk_status_dispositivo("ponto", "")["status"] == "nao_informado"
    assert (
        svc._apk_status_dispositivo("ponto", "1.0")["status"] == "publicacao_indisponivel"
    )


def test_localizacao_fixa_dispositivo():
    from servicos.tablet_piloto_service import _localizacao_fixa_dispositivo

    assert _localizacao_fixa_dispositivo(None) is None
    assert _localizacao_fixa_dispositivo({"gps_modo": "sempre"}) is None
    assert (
        _localizacao_fixa_dispositivo({"gps_modo": "fixo", "gps_latitude_fixa": None})
        is None
    )
    assert (
        _localizacao_fixa_dispositivo(
            {"gps_modo": "fixo", "gps_latitude_fixa": "", "gps_longitude_fixa": "-1"}
        )
        is None
    )
    assert (
        _localizacao_fixa_dispositivo(
            {"gps_modo": "fixo", "gps_latitude_fixa": "invalida", "gps_longitude_fixa": "2"}
        )
        is None
    )
    assert (
        _localizacao_fixa_dispositivo(
            {"gps_modo": "fixo", "gps_latitude_fixa": "91", "gps_longitude_fixa": "2"}
        )
        is None
    )
    ok = _localizacao_fixa_dispositivo(
        {
            "gps_modo": "fixo",
            "gps_latitude_fixa": "-23.5",
            "gps_longitude_fixa": "-46.6",
            "gps_precisao_fixa": "12",
            "gps_localizacao_fixa_em": "2026-01-01T10:00:00",
        }
    )
    assert ok["latitude"] == -23.5
    assert ok["longitude"] == -46.6
    assert ok["precisao_metros"] == 12.0
    assert ok["status"] == "obtida"
    sem_precisao = _localizacao_fixa_dispositivo(
        {"gps_modo": "fixo", "gps_latitude_fixa": "1", "gps_longitude_fixa": "2"}
    )
    assert sem_precisao["precisao_metros"] is None


def test_normalizar_gps_modo_e_apk_versao_payload():
    import pytest

    from servicos.tablet_piloto_service import _apk_versao_payload, _normalizar_gps_modo

    assert _normalizar_gps_modo("SEMpre") == "sempre"
    assert _normalizar_gps_modo(None) == "sempre"
    assert _normalizar_gps_modo("fixo") == "fixo"
    with pytest.raises(ValueError):
        _normalizar_gps_modo("aleatorio")

    assert _apk_versao_payload({"apk_version": "1.2"}) == "1.2"
    assert _apk_versao_payload({"app_version": " 2.3 "}) == "2.3"
    assert _apk_versao_payload({"versao_apk": "3.4"}) == "3.4"
    assert _apk_versao_payload(None) == ""
    assert len(_apk_versao_payload({"apk_version": "9" * 200})) == 80


# --------------------------------------------------- localizacao / datas
def test_normalizar_localizacao_ramos():
    import pytest

    from servicos.tablet_piloto_service import _normalizar_localizacao

    vazio = _normalizar_localizacao({})
    assert vazio["status"] == "nao_informada"
    assert vazio["latitude"] is None

    assert _normalizar_localizacao({"localizacao_status": "negada"})["status"] == "negada"

    with pytest.raises(ValueError, match="sem coordenadas"):
        _normalizar_localizacao({"localizacao_status": "obtida"})

    with pytest.raises(ValueError, match="juntas"):
        _normalizar_localizacao({"latitude": "1"})
    with pytest.raises(ValueError, match="juntas"):
        _normalizar_localizacao({"longitude": "1"})
    with pytest.raises(ValueError, match="invalidas"):
        _normalizar_localizacao({"latitude": "x", "longitude": "1"})
    with pytest.raises(ValueError, match="Latitude"):
        _normalizar_localizacao({"latitude": "91", "longitude": "1"})
    with pytest.raises(ValueError, match="Longitude"):
        _normalizar_localizacao({"latitude": "1", "longitude": "181"})
    with pytest.raises(ValueError, match="Precisao"):
        _normalizar_localizacao({"latitude": "1", "longitude": "2", "precisao_metros": "x"})
    with pytest.raises(ValueError, match="Precisao"):
        _normalizar_localizacao({"latitude": "1", "longitude": "2", "precisao_metros": "-1"})
    with pytest.raises(ValueError, match="Data/hora"):
        _normalizar_localizacao(
            {"latitude": "1", "longitude": "2", "localizacao_capturada_em": "lixo"}
        )

    ok = _normalizar_localizacao(
        {
            "latitude": "-23.1",
            "longitude": "-46.2",
            "precisao_metros": "5",
            "localizacao_capturada_em": "2026-01-01T10:00:00",
            "localizacao_erro": "nenhum",
        }
    )
    assert ok["status"] == "obtida"
    assert ok["precisao_metros"] == 5.0
    assert ok["erro"] == ""


def test_parse_iso_e_partes_de_data():
    from servicos.tablet_piloto_service import (
        _date_part,
        _parse_iso,
        _time_part,
        _time_to_min,
        _valid_month_year,
    )
    import pytest

    assert _parse_iso(None) is None
    assert _parse_iso("") is None
    assert _parse_iso("lixo") is None
    assert _parse_iso("2026-01-01T10:00:00") == datetime(2026, 1, 1, 10, 0, 0)
    assert _parse_iso("2026-01-01 10:00:00") == datetime(2026, 1, 1, 10, 0, 0)
    assert _parse_iso("2026-01-01T10:00:00Z") is not None
    assert _parse_iso("2026-01-01T10:00:00+00:00") is not None

    assert _date_part("2026-01-01T10:00:00") == "2026-01-01"
    assert _date_part("2026-01-01") == "2026-01-01"
    assert _date_part("curto") == ""
    assert _time_part("2026-01-01T10:11:12") == "10:11:12"
    assert _time_part("2026-01-01T10:11:12.123") == "10:11:12"
    assert _time_part("curto") == ""
    assert _time_to_min("") == 0
    assert _time_to_min("08:30") == 510
    assert _time_to_min("lixo") == 0

    mes, ano = _valid_month_year(None, None)
    assert 1 <= mes <= 12 and ano >= 2026
    assert _valid_month_year("12", "2100") == (12, 2100)
    with pytest.raises(ValueError):
        _valid_month_year(13, 2026)
    with pytest.raises(ValueError):
        _valid_month_year(1, 1999)
    with pytest.raises(ValueError):
        _valid_month_year(1, 2101)


def test_slots_from_times_distribui_manha_tarde_e_extras():
    from servicos.tablet_piloto_service import SLOTS_PONTO, _slots_from_times

    resultado = _slots_from_times(["08:00", "12:00", "14:00", "18:00", "07:00", "19:00"])
    assert set(resultado) == set(SLOTS_PONTO)
    assert resultado["entrada1"] == "07:00"
    assert resultado["saida1"] == "08:00"
    assert resultado["entrada2"] == "14:00"
    assert resultado["saida2"] == "18:00"
    assert resultado["entrada3"] == "12:00"
    assert resultado["saida3"] == "19:00"
    assert _slots_from_times([]) == {slot: "" for slot in SLOTS_PONTO}


def test_horario_suspeito():
    from servicos.tablet_piloto_service import _horario_suspeito

    assert _horario_suspeito(None) == 1
    agora = datetime.now().isoformat(timespec="seconds")
    assert _horario_suspeito(agora) == 0
    antigo = (datetime.now() - timedelta(days=40)).isoformat(timespec="seconds")
    assert _horario_suspeito(antigo) == 1
    local = datetime.now() - timedelta(minutes=30)
    servidor = datetime.now()
    assert (
        _horario_suspeito(local.isoformat(timespec="seconds"), servidor.isoformat(timespec="seconds"))
        == 1
    )


def test_batida_recente_funcionario():
    from nucleo.database import get_conn
    from servicos.tablet_piloto_db import init_tablet_piloto_db
    from servicos.tablet_piloto_service import _batida_recente_funcionario

    app = _ctx()
    with app.app_context():
        init_tablet_piloto_db()
        with get_conn() as conn:
            assert _batida_recente_funcionario(conn, None, "2026-01-01T10:00:00") is None
            assert _batida_recente_funcionario(conn, 1, "lixo") is None
            assert _batida_recente_funcionario(conn, 1, "2026-01-01T10:00:00") is None
            conn.execute(
                """
                INSERT INTO tablet_dispositivos (
                    nome, identificador_unico, chave_hash
                ) VALUES ('dev', 'dev-unico', 'hash')
                """
            )
            dispositivo_id = int(
                conn.execute(
                    "SELECT id FROM tablet_dispositivos "
                    "WHERE identificador_unico='dev-unico'"
                ).fetchone()[0]
            )
            conn.execute(
                """
                INSERT INTO tablet_funcionarios (
                    funcionario_id_sistema, nome
                ) VALUES (1, 'Sintetico')
                """
            )
            conn.executemany(
                """
                INSERT INTO tablet_batidas (
                    uuid_batida, funcionario_id_sistema, dispositivo_id,
                    data_hora_local, data_hora_servidor
                ) VALUES (?, 1, ?, ?, '2026-01-01T10:00:00')
                """,
                [
                    ("u-1", dispositivo_id, "2026-01-01T10:00:00"),
                    ("u-2", dispositivo_id, "lixo"),
                ],
            )
            encontrada = _batida_recente_funcionario(conn, 1, "2026-01-01T10:01:00")
            assert encontrada is not None
            assert encontrada["id"] == 1
            assert _batida_recente_funcionario(conn, 1, "2026-01-01T12:00:00") is None
