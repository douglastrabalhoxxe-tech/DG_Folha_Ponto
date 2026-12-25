"""Auditoria 2026-12-17: SA-02 (prova do Portal com validade) e SA-03 (fotos)."""

import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")

import test_portal_offline_provisionamento_s2 as s2
import test_tablet_rotas_cobertura as base
from flask import Flask
from itsdangerous.timed import TimestampSigner

from servicos import portal_ponto_service as portal

BROWSER = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"


@pytest.fixture
def token_context():
    app = Flask(__name__)
    app.secret_key = "segredo-sintetico-portal-32-caracteres!"
    with app.app_context():
        yield app


def _token_emitido_ha(monkeypatch, segundos):
    original = TimestampSigner.get_timestamp
    monkeypatch.setattr(TimestampSigner, "get_timestamp", lambda self: int(time.time()) - segundos)
    token = portal._serializer().dumps({"v": 1, "browser_id": BROWSER})
    monkeypatch.setattr(TimestampSigner, "get_timestamp", original)
    return token


def test_prova_valida_dentro_do_prazo_e_expirada_e_recusada(token_context, monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_PORTAL_CONTEXTO_DIAS", "30")
    recente = _token_emitido_ha(monkeypatch, 29 * 86400)
    assert portal.prova_contexto_valida(recente) is True
    assert portal._browser_from_proof(recente) == BROWSER
    expirada = _token_emitido_ha(monkeypatch, 31 * 86400)
    assert portal.prova_contexto_valida(expirada) is False
    with pytest.raises(PermissionError, match="Contexto do Portal invalido"):
        portal._browser_from_proof(expirada)


def test_prazo_configuravel_e_limitado(monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_PORTAL_CONTEXTO_DIAS", "2")
    assert portal.contexto_max_age() == 2 * 86400
    monkeypatch.setenv("FOLHA_PONTO_PORTAL_CONTEXTO_DIAS", "9999")
    assert portal.contexto_max_age() == 90 * 86400
    monkeypatch.setenv("FOLHA_PONTO_PORTAL_CONTEXTO_DIAS", "invalido")
    assert portal.contexto_max_age() == 30 * 86400


def test_prova_legada_sem_validade_so_vale_com_sessao(token_context):
    legada = portal._legacy_serializer().dumps({"v": 1, "browser_id": BROWSER})
    # Sem sessao (fallback offline) a prova v1 nao autoriza nada.
    assert portal.prova_contexto_valida(legada) is False
    with pytest.raises(PermissionError):
        portal._browser_from_proof(legada, legacy=False)
    # Com sessao, recupera o mesmo aparelho para emitir a prova com validade.
    assert portal._browser_from_proof(legada) == BROWSER


def test_prova_usa_subchave_hkdf_e_nao_a_secret_key(token_context):
    from itsdangerous import BadSignature, URLSafeTimedSerializer

    token = portal._serializer().dumps({"v": 1, "browser_id": BROWSER})
    raw = URLSafeTimedSerializer(portal._secret(), salt=portal._TIMED_TOKEN_SALT)
    with pytest.raises(BadSignature):
        raw.loads(token)


def test_contexto_reusa_prova_recente_e_renova_na_segunda_metade(monkeypatch):
    app = base._nova_app()
    base._funcionario(app)
    with app.app_context():
        ctx = portal.criar_contexto_portal({})
        proof = ctx["contexto_portal"]
        browser_id = portal._browser_from_proof(proof)
        assert portal.criar_contexto_portal({"contexto_portal": proof})["contexto_portal"] == proof
        original = TimestampSigner.get_timestamp
        monkeypatch.setattr(
            TimestampSigner, "get_timestamp", lambda self: int(time.time()) - 20 * 86400,
        )
        antiga = portal._serializer().dumps({"v": 1, "browser_id": browser_id})
        monkeypatch.setattr(TimestampSigner, "get_timestamp", original)
        renovada = portal.criar_contexto_portal({"contexto_portal": antiga})["contexto_portal"]
        assert renovada != antiga
        assert portal._browser_from_proof(renovada) == browser_id
        legada = portal._legacy_serializer().dumps({"v": 1, "browser_id": browser_id})
        migrada = portal.criar_contexto_portal({"contexto_portal": legada})
        assert migrada["dispositivo"]["identificador_unico"] == ctx["dispositivo"]["identificador_unico"]
        assert portal.prova_contexto_valida(migrada["contexto_portal"]) is True


def test_fallback_sem_sessao_recusa_prova_expirada_e_legada(monkeypatch):
    import rotas.portal_ponto_rotas as modulo

    app = base._nova_app()
    fid = base._funcionario(app)
    c = base._portal_web(app, fid, com_permissao=True)
    r = c.post("/api/v1/portal/ponto/contexto", json={"contexto_portal": ""})
    assert r.status_code == 200, r.get_data(as_text=True)
    identificador = r.get_json()["dispositivo"]["identificador_unico"]
    browser_id = identificador.removeprefix(portal.PORTAL_DEVICE_PREFIX)

    monkeypatch.setattr(modulo, "is_portal_employee", lambda: False)
    monkeypatch.setattr(modulo, "get_validated_portal_funcionario_id", lambda: None)
    monkeypatch.setattr(modulo, "registrar_batida", lambda payload, origem_confiavel: {})

    with app.app_context():
        original = TimestampSigner.get_timestamp
        monkeypatch.setattr(
            TimestampSigner, "get_timestamp", lambda self: int(time.time()) - 31 * 86400,
        )
        expirada = portal._serializer().dumps({"v": 1, "browser_id": browser_id})
        monkeypatch.setattr(TimestampSigner, "get_timestamp", original)
        legada = portal._legacy_serializer().dumps({"v": 1, "browser_id": browser_id})
        valida = portal._serializer().dumps({"v": 1, "browser_id": browser_id})
    for token in (expirada, legada):
        r = c.post(
            "/api/v1/portal/ponto/batidas",
            json={"identificador_unico": identificador, "chave": token, "uuid_batida": "u-1"},
        )
        assert r.status_code == 401
        assert r.get_json()["code"] == "sessao_portal_invalida"
    r = c.post(
        "/api/v1/portal/ponto/batidas",
        json={"identificador_unico": identificador, "chave": valida, "uuid_batida": "u-1"},
    )
    assert r.status_code == 200, r.get_data(as_text=True)
    # Foto e provisionamento nao entram no fallback offline.
    r = c.get(
        f"/api/v1/portal/ponto/foto/{fid}",
        headers={"X-Device-Id": identificador, "X-Device-Credential": valida},
    )
    assert r.status_code == 401
    r = c.post(
        "/api/v1/portal/ponto/offline/provisionar",
        json={"identificador_unico": identificador, "chave": valida},
    )
    assert r.status_code == 401


def test_portal_nao_entrega_foto_de_colega(monkeypatch):
    import rotas.portal_ponto_rotas as modulo

    app = base._nova_app()
    fid = base._funcionario(app)
    c = base._portal_web(app, fid, com_permissao=True)
    r = c.post("/api/v1/portal/ponto/contexto", json={"contexto_portal": ""})
    data = r.get_json()
    headers = {
        "X-Device-Id": data["dispositivo"]["identificador_unico"],
        "X-Device-Credential": data["contexto_portal"],
    }
    monkeypatch.setattr(modulo, "funcionario_autorizado_piloto", lambda _fid: True)
    monkeypatch.setattr(
        modulo, "ler_foto_funcionario",
        lambda _fid: {"data": b"\xff\xd8sintetico", "mimetype": "image/jpeg"},
    )
    r = c.get(f"/api/v1/portal/ponto/foto/{fid + 1}", headers=headers)
    assert r.status_code == 404
    assert r.get_json()["code"] == "nao_encontrada"
    r = c.get(f"/api/v1/portal/ponto/foto/{fid}", headers=headers)
    assert r.status_code == 200


def test_contexto_e_reconhecimento_so_expoem_foto_propria(monkeypatch):
    app = base._nova_app()
    base._funcionario(app)
    roster = [
        {"funcionario_id_sistema": 7, "nome": "Proprio", "foto_url": "/interno/7"},
        {"funcionario_id_sistema": 8, "nome": "Colega", "foto_url": "/interno/8"},
    ]
    monkeypatch.setattr(portal, "listar_funcionarios_terminal", lambda: roster)
    with app.app_context():
        ctx = portal.criar_contexto_portal({}, funcionario_id=7)
    fotos = {item["funcionario_id_sistema"]: item["foto_url"] for item in ctx["funcionarios"]}
    assert fotos == {7: "/api/v1/portal/ponto/foto/7", 8: ""}
    colega = portal.resultado_reconhecimento_portal({"funcionario": roster[1]}, 7)
    assert colega["funcionario"]["foto_url"] == ""
    sem_sessao = portal.resultado_reconhecimento_portal({"funcionario": roster[0]}, 0)
    assert sem_sessao["funcionario"]["foto_url"] == ""


def test_provisionamento_portal_entrega_so_referencia_propria(monkeypatch):
    app, device, kofs = s2._setup(monkeypatch)
    jwk = s2._public_jwk_p256()
    with app.app_context():
        result = kofs.provisionar_portal_offline(device, {"chave_publica_jwk": jwk}, funcionario_id=1)
        assert [ref["funcionario_id_sistema"] for ref in result["referencias"]] == [1]
        with pytest.raises(ValueError, match="Nenhuma biometria"):
            kofs.provisionar_portal_offline(device, {"chave_publica_jwk": jwk}, funcionario_id=2)


def test_perfil_suporte_tecnico_nao_inclui_config_manage():
    """SA-04: restaurar banco/backups nao vem por padrao no perfil de suporte."""
    from modelos.usuarios_model import PERMISSION_PROFILES

    perfil = next(item for item in PERMISSION_PROFILES if item["key"] == "suporte_tecnico")
    assert "config.manage" not in perfil["permissions"]
    admin = next(item for item in PERMISSION_PROFILES if item["key"] == "administrador_geral")
    assert "config.manage" in admin["permissions"]


@pytest.mark.parametrize("fraca", ["curta-demais", "changeme", "<gere-uma-chave-estavel-aqui-com-32-chars>"])
def test_secret_key_fraca_recusada_fora_de_teste(monkeypatch, fraca):
    """PT-02: secret_key exige >=32 caracteres e rejeita placeholders."""
    import app as app_module

    cfg = app_module._cp.ConfigParser()
    monkeypatch.delenv("FOLHA_PONTO_TESTING", raising=False)
    monkeypatch.setenv("FOLHA_PONTO_SECRET", fraca)
    with pytest.raises(RuntimeError, match="secret_key fraca"):
        app_module._resolve_secret(cfg, {})
    forte = "s3gr3d0-sintetico-forte-com-mais-de-32-chars"
    monkeypatch.setenv("FOLHA_PONTO_SECRET", forte)
    assert app_module._resolve_secret(cfg, {}) == forte


def test_login_anonimo_nao_expoe_commit_nem_branch(monkeypatch):
    """PT-01: rodape anonimo mostra so a versao."""
    import app as app_module

    app = base._nova_app()
    monkeypatch.setattr(app_module, "APP_VERSION", "9.9.9")
    monkeypatch.setattr(app_module, "APP_BRANCH", "branch-sintetica")
    monkeypatch.setattr(app_module, "APP_COMMIT_SHORT", "abc1234")
    monkeypatch.setattr(app_module, "APP_WORKTREE_STATE", "dirty")
    html = app.test_client().get("/login").get_data(as_text=True)
    assert "v9.9.9" in html
    assert "abc1234" not in html
    assert "branch-sintetica" not in html
    assert "alterações locais" not in html
    assert "iniciado" not in html


def test_sessao_portal_padrao_sete_dias(monkeypatch):
    """SA-15: inatividade padrao do Portal reduzida para 7 dias."""
    monkeypatch.delenv("FOLHA_PONTO_FUNCIONARIO_APP_SESSION_DAYS", raising=False)
    app = base._nova_app()
    assert app.config["FUNCIONARIO_APP_SESSION_TIMEOUT_MINUTES"] == 7 * 24 * 60
