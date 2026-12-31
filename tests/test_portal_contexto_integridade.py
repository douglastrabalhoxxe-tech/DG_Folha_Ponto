"""Contexto assinado de navegador não é credencial e não autoriza batida sozinho."""

import copy
import hashlib
import hmac

import pytest
from flask import Flask

from servicos import portal_ponto_service as portal

BROWSER = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"


@pytest.fixture
def token_context():
    app = Flask(__name__)
    app.secret_key = "segredo-sintetico-portal"
    with app.app_context():
        yield app


@pytest.fixture
def portal_db(tmp_path):
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "portal.db"))
    init_db()
    app = create_app({"TESTING": True})
    with app.app_context():
        context = portal.criar_contexto_portal({})
        yield app, context


@pytest.mark.parametrize("value", [None, 1, "", "a" * 37, "nao-e-uuid", BROWSER.upper(), "{" + BROWSER + "}"])
def test_uuid_exige_representacao_canonica(value):
    with pytest.raises(ValueError, match="Identificador do navegador invalido"):
        portal._browser_uuid(value)


def test_segredo_e_dominio_criptografico(token_context):
    app = token_context
    assert portal._browser_uuid(BROWSER) == BROWSER
    for secret in ("segredo", b"segredo"):
        app.config["SECRET_KEY"] = secret
        assert portal._secret() == b"segredo"
        expected = hmac.new(b"segredo", ("portal-ponto-internal-device-v1:" + BROWSER).encode("ascii"), hashlib.sha256).hexdigest()
        assert portal._credential(BROWSER, legacy=True) == expected
        assert portal._credential(BROWSER) != expected
        assert portal._credential(BROWSER) == portal._credential(BROWSER)
    for secret in (None, "", 123):
        app.config["SECRET_KEY"] = secret
        with pytest.raises(RuntimeError, match="Chave de sessao"):
            portal._secret()


@pytest.mark.parametrize("token", [None, 1, "", "x" * 1025, "assinatura-invalida"])
def test_prova_invalida_nunca_vira_nova_identidade(token_context, token):
    with pytest.raises(PermissionError, match="Contexto do Portal"):
        portal._browser_from_proof(token)


@pytest.mark.parametrize(
    "payload",
    [[], {"v": 1}, {"v": 1, "browser_id": BROWSER, "extra": True},
     {"v": True, "browser_id": BROWSER}, {"v": 2, "browser_id": BROWSER},
     {"v": "1", "browser_id": BROWSER}, {"v": 1, "browser_id": BROWSER.upper()}],
)
def test_assinatura_valida_nao_substitui_validacao_do_schema(token_context, payload):
    token = portal._serializer().dumps(payload)
    with pytest.raises(PermissionError, match="Contexto do Portal invalido"):
        portal._browser_from_proof(token)


def test_contexto_recuperado_e_token_nao_expoem_credencial(portal_db):
    from servicos.tablet_piloto_db import get_tablet_conn

    _app, context = portal_db
    proof = context["contexto_portal"]
    browser_id = portal._browser_from_proof(proof)
    decoded = portal._serializer().loads(proof)
    assert decoded == {"v": 1, "browser_id": browser_id}
    assert set(context["dispositivo"]) == {"id", "nome", "identificador_unico", "status", "gps_modo", "modo_kiosk"}
    recovered = portal.criar_contexto_portal({"contexto_portal": proof})
    assert recovered["dispositivo"] == context["dispositivo"]
    with get_tablet_conn() as conn:
        before = conn.execute("SELECT count(*) FROM tablet_dispositivos").fetchone()[0]
    with pytest.raises(PermissionError):
        portal.criar_contexto_portal({"contexto_portal": proof + "corrompido"})
    with get_tablet_conn() as conn:
        assert conn.execute("SELECT count(*) FROM tablet_dispositivos").fetchone()[0] == before == 1


def test_contexto_inexistente_e_conflitos_nao_reconfiguram_dispositivo(portal_db):
    from servicos.tablet_piloto_db import get_tablet_conn

    _app, context = portal_db
    browser_id = portal._browser_from_proof(context["contexto_portal"])
    with pytest.raises(PermissionError):
        portal._device(BROWSER)
    mutations = [("status", "revogado"), ("modo_kiosk", 1), ("gps_modo", "fixo"),
                 ("codigo_pareamento", "1234"), ("chave_hash", "adulterado"),
                 ("credencial_forte_hash", "adulterado")]
    identifier = context["dispositivo"]["identificador_unico"]
    for field, invalid in mutations:
        with get_tablet_conn() as conn:
            old = conn.execute(f"SELECT {field} FROM tablet_dispositivos WHERE identificador_unico=?", (identifier,)).fetchone()[0]
            conn.execute(f"UPDATE tablet_dispositivos SET {field}=? WHERE identificador_unico=?", (invalid, identifier))
        with pytest.raises(PermissionError, match="Contexto do Portal invalido"):
            portal._device(browser_id, create=True)
        with get_tablet_conn() as conn:
            assert conn.execute(f"SELECT {field} FROM tablet_dispositivos WHERE identificador_unico=?", (identifier,)).fetchone()[0] == invalid
            conn.execute(f"UPDATE tablet_dispositivos SET {field}=? WHERE identificador_unico=?", (old, identifier))


def test_injecao_de_autoridade_em_lote_nao_muta_payload_original(portal_db):
    from servicos.tablet_piloto_db import get_tablet_conn

    _app, context = portal_db
    token = context["contexto_portal"]
    identifier = context["dispositivo"]["identificador_unico"]
    payload = {"identificador_unico": identifier, "chave": token, "origem": "kiosk", "modo_kiosk": True,
               "batidas": [{"funcionario_id_sistema": idx, "horario": "08:00"} for idx in range(1, 11)]}
    original = copy.deepcopy(payload)
    prepared = portal.preparar_payload_portal(payload)
    assert payload == original
    assert prepared["origem"] == "portal"
    assert prepared["modo_kiosk"] is False
    assert prepared["chave"] != token
    assert len(prepared["batidas"]) == 10
    for idx, item in enumerate(prepared["batidas"], 1):
        assert item["funcionario_id_sistema"] == idx
        assert item["identificador_unico"] == identifier
        assert item["chave"] == prepared["chave"]
        assert item["origem"] == "portal" and item["modo_kiosk"] is False
    with get_tablet_conn() as conn:
        assert conn.execute("SELECT count(*) FROM tablet_batidas").fetchone()[0] == 0


def test_lotes_invalidos_ou_contexto_divergente_nao_gravam_ponto(portal_db):
    from servicos.tablet_piloto_db import get_tablet_conn

    _app, context = portal_db
    base = {"identificador_unico": context["dispositivo"]["identificador_unico"], "chave": context["contexto_portal"]}
    with pytest.raises(PermissionError, match="dispositivo nao corresponde"):
        portal.preparar_payload_portal({**base, "identificador_unico": "outro"})
    for items in (None, {}, [], [{}] * 11):
        with pytest.raises(ValueError, match="1 a 10 batidas"):
            portal.preparar_payload_portal({**base, "batidas": items})
    with pytest.raises(ValueError, match="objeto JSON"):
        portal.preparar_payload_portal({**base, "batidas": ["nao-objeto"]})
    for item in ({"identificador_unico": "outro"}, {"chave": "outro-token"}):
        with pytest.raises(PermissionError, match="contexto do lote"):
            portal.preparar_payload_portal({**base, "batidas": [item]})
    # Contexto repetido em item é válido; campo não obrigatório permanece ausente.
    prepared = portal.preparar_payload_portal({**base, "batidas": [base, {}]})
    assert len(prepared["batidas"]) == 2
    assert portal.preparar_payload_portal(base)["origem"] == "portal"
    with get_tablet_conn() as conn:
        assert conn.execute("SELECT count(*) FROM tablet_batidas").fetchone()[0] == 0


def test_urls_de_foto_sao_canonicas_sem_mutar_resultado():
    employee = {"funcionario_id_sistema": 8, "foto_url": "/caminho-interno/sintetico", "nome": "Pessoa Sintetica"}
    assert portal._portal_photo_url(employee)["foto_url"] == "/api/v1/portal/ponto/foto/8"
    result = {"aprovado": True, "funcionario": employee}
    wrapped = portal.resultado_reconhecimento_portal(result)
    assert wrapped["funcionario"]["foto_url"] == "/api/v1/portal/ponto/foto/8"
    assert result["funcionario"]["foto_url"] == "/caminho-interno/sintetico"
    assert portal.resultado_reconhecimento_portal({"funcionario": None}) == {"funcionario": None}
    assert portal._portal_photo_url({"funcionario_id_sistema": 8}) == {"funcionario_id_sistema": 8}


def test_dispositivo_com_credencial_v1_migra_para_v2_sem_perder_contexto(portal_db):
    from servicos.tablet_piloto_db import get_tablet_conn

    _app, context = portal_db
    proof = context["contexto_portal"]
    browser_id = portal._browser_from_proof(proof)
    identifier = context["dispositivo"]["identificador_unico"]
    v1 = portal._credential_digest(browser_id, legacy=True)
    v2 = portal._credential_digest(browser_id)
    assert v1 != v2
    with get_tablet_conn() as conn:
        conn.execute(
            "UPDATE tablet_dispositivos SET chave_hash=?, credencial_forte_hash=? WHERE identificador_unico=?",
            (v1, v1, identifier),
        )
    assert portal.criar_contexto_portal({"contexto_portal": proof})["dispositivo"] == context["dispositivo"]
    with get_tablet_conn() as conn:
        row = conn.execute(
            "SELECT chave_hash, credencial_forte_hash FROM tablet_dispositivos WHERE identificador_unico=?",
            (identifier,),
        ).fetchone()
    assert tuple(row) == (v2, v2)
    prepared = portal.preparar_payload_portal({"identificador_unico": identifier, "chave": proof})
    assert prepared["chave"] == portal._credential(browser_id)
    # Credencial v1 parcial (so um dos hashes) continua recusada e nao e migrada.
    with get_tablet_conn() as conn:
        conn.execute("UPDATE tablet_dispositivos SET chave_hash=? WHERE identificador_unico=?", (v1, identifier))
    with pytest.raises(PermissionError, match="Contexto do Portal invalido"):
        portal._device(browser_id)


def test_troca_da_chave_de_sessao_migra_o_aparelho_com_login(portal_db, monkeypatch):
    app, antigo = portal_db
    velha, prova = app.config["SECRET_KEY"], antigo["contexto_portal"]
    # portal_db usa a app de modulo: devolve a configuracao no fim do teste.
    monkeypatch.setitem(app.config, "SECRET_KEY", "nova-chave-sintetica")
    with pytest.raises(PermissionError):
        portal.criar_contexto_portal({"contexto_portal": prova})
    monkeypatch.setenv("FOLHA_PONTO_SECRET_ANTERIOR", velha)
    # Sem sessao, a prova assinada com a chave trocada nao vale.
    assert portal.prova_contexto_valida(prova) is False
    novo = portal.criar_contexto_portal({"contexto_portal": prova})
    assert novo["dispositivo"] == antigo["dispositivo"]
    assert novo["contexto_portal"] != prova
    monkeypatch.delenv("FOLHA_PONTO_SECRET_ANTERIOR")
    assert portal.prova_contexto_valida(novo["contexto_portal"]) is True
    assert portal.criar_contexto_portal({"contexto_portal": novo["contexto_portal"]})["dispositivo"] == antigo["dispositivo"]


def test_prova_da_chave_anterior_vencida_ou_alheia_e_recusada(portal_db, monkeypatch):
    app, antigo = portal_db
    velha = app.config["SECRET_KEY"]
    monkeypatch.setitem(app.config, "SECRET_KEY", "nova-chave-sintetica")
    monkeypatch.setenv("FOLHA_PONTO_SECRET_ANTERIOR", "chave-que-nunca-foi-usada")
    with pytest.raises(PermissionError):
        portal.criar_contexto_portal({"contexto_portal": antigo["contexto_portal"]})
    monkeypatch.setenv("FOLHA_PONTO_SECRET_ANTERIOR", velha)
    monkeypatch.setattr(portal, "contexto_max_age", lambda: -1)
    with pytest.raises(PermissionError):
        portal.criar_contexto_portal({"contexto_portal": antigo["contexto_portal"]})


def test_token_do_quiosque_emitido_antes_da_troca(token_context, monkeypatch):
    from itsdangerous import BadSignature

    from servicos import kiosk_offline_facial_service as offline

    app = token_context
    token = offline._serializer().dumps({"a": 1})
    velha = app.config["SECRET_KEY"]
    assert offline._carregar_token_provisionamento(token) == {"a": 1}
    app.config["SECRET_KEY"] = "nova-chave-sintetica"
    with pytest.raises(BadSignature):
        offline._carregar_token_provisionamento(token)
    monkeypatch.setenv("FOLHA_PONTO_SECRET_ANTERIOR", velha)
    assert offline._carregar_token_provisionamento(token) == {"a": 1}
