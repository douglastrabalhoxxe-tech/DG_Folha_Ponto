"""Fix 10/12 — Portal offline continua autorizado pela prova do dispositivo.

Cobre o relato "acesso negado para essa sessão / wifi desligado não faz nada":
quando a sessao do Portal expira (401), a prova assinada persistida no
navegador (mesma autoridade do quiosque pareado) deve continuar autorizando as
rotas de ponto offline. A permissao continua sendo exigida com sessao valida.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")

import test_tablet_rotas_cobertura as base


def _contexto(c):
    r = c.post("/api/v1/portal/ponto/contexto", json={"contexto_portal": ""})
    assert r.status_code == 200, r.get_data(as_text=True)
    data = r.get_json()
    return data["contexto_portal"], data["dispositivo"]["identificador_unico"]


def _receipt(uuid="uuid-offline-1", fid=1):
    return {
        "uuid_batida": uuid,
        "funcionario_id_sistema": fid,
        "data_hora_local": "2026-12-10T08:00:00",
        "data_hora_servidor": "2026-12-10T08:00:01",
        "status_revisao": "pendente",
        "origem": "portal",
        "horario_suspeito": False,
        "status_aplicacao": "pendente",
        "registro_ponto_id": None,
        "campo_ponto": None,
        "mapeamento_observacao": "",
        "erro_aplicacao": "",
    }


def test_prova_contexto_valida_somente_token_assinado():
    app = base._nova_app()
    base._funcionario(app)
    from servicos.portal_ponto_service import criar_contexto_portal, prova_contexto_valida

    with app.app_context():
        ctx = criar_contexto_portal({})
        assert ctx["contexto_portal"]
        assert ctx["dispositivo"]["identificador_unico"].startswith("portal-web-")
        assert prova_contexto_valida(ctx["contexto_portal"]) is True
        assert prova_contexto_valida("token-invalido") is False
        assert prova_contexto_valida("") is False
        assert prova_contexto_valida(None) is False


def test_batida_offline_aceita_prova_do_dispositivo_sem_sessao(monkeypatch):
    import rotas.portal_ponto_rotas as modulo

    app = base._nova_app()
    fid = base._funcionario(app)
    c = base._portal_web(app, fid, com_permissao=True)
    proof, identificador = _contexto(c)

    monkeypatch.setattr(modulo, "is_portal_employee", lambda: False)
    monkeypatch.setattr(modulo, "get_validated_portal_funcionario_id", lambda: None)

    captured = {}

    def _registrar(payload, origem_confiavel="portal"):
        captured.update(payload)
        captured["_origem_confiavel"] = origem_confiavel
        return _receipt(fid=fid)

    monkeypatch.setattr(modulo, "registrar_batida", _registrar)
    r = c.post(
        "/api/v1/portal/ponto/batidas",
        json={
            "identificador_unico": identificador,
            "chave": proof,
            "uuid_batida": "uuid-offline-1",
            "funcionario_id_sistema": fid,
            "data_hora_local": "2026-12-10T08:00:00",
            "modo": "offline",
        },
    )
    assert r.status_code == 200, r.get_data(as_text=True)
    # A prova do navegador nao entra como credencial: o servico injeta a
    # credencial real do dispositivo do Portal.
    assert captured["identificador_unico"] == identificador
    assert captured["origem"] == "portal"
    assert captured["chave"] != proof
    assert captured["_origem_confiavel"] == "portal"
    assert r.get_json()["batida"]["status_aplicacao"] == "pendente"


def test_batida_sem_prova_valida_continua_401(monkeypatch):
    import rotas.portal_ponto_rotas as modulo

    app = base._nova_app()
    fid = base._funcionario(app)
    c = base._portal_web(app, fid, com_permissao=True)
    monkeypatch.setattr(modulo, "is_portal_employee", lambda: False)
    monkeypatch.setattr(modulo, "get_validated_portal_funcionario_id", lambda: None)

    r = c.post("/api/v1/portal/ponto/batidas", json={})
    assert r.status_code == 401
    assert r.get_json()["code"] == "sessao_portal_invalida"

    r = c.post(
        "/api/v1/portal/ponto/batidas",
        json={"identificador_unico": "portal-web-x", "chave": "prova-invalida"},
    )
    assert r.status_code == 401
    assert r.get_json()["code"] == "sessao_portal_invalida"


def test_diagnosticos_portal_usam_mesma_prova_do_dispositivo(monkeypatch):
    import rotas.portal_ponto_rotas as modulo

    app = base._nova_app()
    fid = base._funcionario(app)
    c = base._portal_web(app, fid, com_permissao=True)
    proof, identificador = _contexto(c)

    monkeypatch.setattr(modulo, "is_portal_employee", lambda: False)
    monkeypatch.setattr(modulo, "get_validated_portal_funcionario_id", lambda: None)

    captured = {}

    def _registrar(payload):
        captured.update(payload)
        return {"evento_ids": ["ev-1"], "total_aceito": 1}

    monkeypatch.setattr(modulo, "registrar_diagnosticos_dispositivo", _registrar)
    r = c.post(
        "/api/v1/portal/ponto/diagnosticos",
        json={
            "identificador_unico": identificador,
            "chave": proof,
            "eventos": [{"evento_id": "ev-1", "evento": "conexao_offline", "nivel": "warning"}],
        },
    )
    assert r.status_code == 200, r.get_data(as_text=True)
    assert captured["identificador_unico"] == identificador
    assert captured["chave"] != proof
    assert captured["eventos"][0]["evento"] == "conexao_offline"
    assert r.get_json()["evento_ids"] == ["ev-1"]


def test_ponto_principal_indisponivel_expoe_batida_registrada(monkeypatch):
    import rotas.portal_ponto_rotas as modulo
    from servicos.tablet_piloto_service import AplicacaoPontoPrincipalError

    app = base._nova_app()
    fid = base._funcionario(app)
    c = base._portal_web(app, fid, com_permissao=True)
    proof, identificador = _contexto(c)

    def _indisponivel(*args, **kwargs):
        exc = AplicacaoPontoPrincipalError("O registro principal ja possui todas as marcacoes do dia.")
        exc.batida = {
            **_receipt(fid=fid),
            "status_aplicacao": "erro",
            "erro_aplicacao": "O registro principal ja possui todas as marcacoes do dia.",
            "mapeamento_observacao": "dia completo",
        }
        raise exc

    monkeypatch.setattr(modulo, "registrar_batida", _indisponivel)
    r = c.post(
        "/api/v1/portal/ponto/batidas",
        json={
            "identificador_unico": identificador,
            "chave": proof,
            "uuid_batida": "uuid-dia-completo",
            "funcionario_id_sistema": fid,
            "data_hora_local": "2026-12-10T18:00:00",
        },
    )
    assert r.status_code == 503
    body = r.get_json()
    assert body["code"] == "ponto_principal_indisponivel"
    assert body["batida_registrada"] is True
    assert body["batida"]["status_aplicacao"] == "erro"
    assert "todas as marcacoes" in body["batida"]["erro_aplicacao"]
