"""Privacidade temporária e autorização de arquivos exclusivamente sintéticos."""

import copy
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from nucleo.database import get_conn
from nucleo.documentos_vinculo import registrar_vinculo
from nucleo.field_crypto import blind_index, encrypt_text
from rotas import api_v1_portal_rotas as routes
from tests.test_portal_solicitacoes_contratos import (
    PASSWORD,
    login,
)
from tests.test_portal_solicitacoes_contratos import (
    portal_db as portal_db,
)
from tests.test_portal_solicitacoes_contratos import (
    portal_seed as portal_seed,
)


def document_root():
    root = Path(os.environ["FOLHA_PONTO_DOCUMENTACAO_DIR"])
    root.mkdir(parents=True, exist_ok=True)
    return root


def justification(fid, path):
    with get_conn() as conn:
        return conn.execute("INSERT INTO justificativas_ponto(funcionario_id,data,anexo_path) "
                            "VALUES (?, '2026-01-06', ?)", (fid, str(path))).lastrowid


def test_desbloqueio_exige_senha_real_expira_e_pode_ser_revogado(portal_db, monkeypatch):
    app, _fid, _other = portal_db
    client, headers = login(app)
    now = [2000000000.0]
    monkeypatch.setattr(routes, "time", SimpleNamespace(time=lambda: now[0]))
    url = "/api/v1/portal/privacidade"
    assert client.get(url).get_json()["data"] == {"desbloqueado": False, "segundos_restantes": 0}
    assert client.post(url, json={}, headers=headers).status_code == 400
    assert client.post(url, json={"senha": "senha-incorreta"}, headers=headers).status_code == 403
    assert client.get(url).get_json()["data"]["desbloqueado"] is False
    unlocked = client.post(url, json={"senha": PASSWORD}, headers=headers)
    assert unlocked.status_code == 200
    assert unlocked.get_json()["data"] == {"desbloqueado": True, "segundos_restantes": 300}
    now[0] += 1
    assert client.get(url).get_json()["data"] == {"desbloqueado": True, "segundos_restantes": 299}
    now[0] += 300
    assert client.get(url).get_json()["data"] == {"desbloqueado": False, "segundos_restantes": 0}
    assert client.post(url, json={"senha": PASSWORD}, headers=headers).status_code == 200
    assert client.delete(url, headers=headers).get_json()["data"] == {"desbloqueado": False}
    assert client.delete(url, headers=headers).get_json()["data"] == {"desbloqueado": False}
    with client.session_transaction() as sess:
        assert "portal_private_until" not in sess


def test_provedor_de_autenticacao_indisponivel_nao_desbloqueia_dados(portal_db, monkeypatch):
    import modelos.usuarios_model as users

    app, _fid, _other = portal_db
    client, headers = login(app)

    def unavailable(*_args, **_kwargs):
        raise RuntimeError("synthetic credential provider unavailable")

    monkeypatch.setattr(users, "verificar_login", unavailable)
    result = client.post("/api/v1/portal/privacidade", json={"senha": PASSWORD}, headers=headers)
    assert result.status_code == 403 and result.get_json()["error"]["code"] == "credencial_invalida"
    with client.session_transaction() as sess:
        assert "portal_private_until" not in sess


def test_privacidade_e_documentos_exigem_funcionario_na_sessao(portal_db):
    app, _fid, _other = portal_db
    client, headers = login(app, "admin", os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"])
    for method in (client.get, lambda url: client.post(url, json={"senha": "x"}, headers=headers),
                   lambda url: client.delete(url, headers=headers)):
        assert method("/api/v1/portal/privacidade").status_code == 403
    assert client.get("/api/v1/portal/documentos/justificativas/999999").status_code == 403


@pytest.mark.parametrize("corrupt_name", [False, True])
def test_download_vinculado_pelo_servidor_so_entrega_bytes_ao_titular(portal_db, corrupt_name):
    app, fid, other = portal_db
    root = document_root()
    path = root / "synthetic-linked.txt"
    content = b"synthetic attachment; no personal document"
    path.write_bytes(content)
    jid = justification(fid, path)
    with get_conn() as conn:
        registrar_vinculo(conn, jid, fid, path)
    client, _headers = login(app)
    if corrupt_name:
        # Corrupção real do envelope do nome, depois de autenticar. O vínculo
        # servidor-arquivo continua determinante; não usa nome como autorização.
        with get_conn() as conn:
            conn.execute("UPDATE funcionarios SET nome='enc:v1:invalid-synthetic-token' WHERE id=?", (fid,))
    url = f"/api/v1/portal/documentos/justificativas/{jid}"
    with client.get(url) as result:
        assert result.status_code == 200
        assert result.data == content
        assert "attachment" in result.headers["Content-Disposition"]
    foreign_client, _headers = login(app, "portal.b")
    assert foreign_client.get(url).status_code == 404
    assert fid != other and path.read_bytes() == content


@pytest.mark.parametrize("kind", ["blank", "absent-file", "outside", "unlinked", "symlink"])
def test_documentos_recusam_caminhos_sem_propriedade_sem_tocar_origem(portal_db, tmp_path, kind):
    app, fid, _other = portal_db
    root = document_root()
    outside = tmp_path / "outside-document-root.txt"
    outside.write_bytes(b"synthetic outside content")
    candidate = root / "synthetic.txt"
    if kind == "blank":
        value = ""
    elif kind == "outside":
        value = str(outside)
    elif kind == "symlink":
        candidate.symlink_to(outside)
        value = str(candidate)
    else:
        value = str(candidate)
        if kind == "unlinked":
            candidate.write_bytes(b"synthetic unowned content")
    jid = justification(fid, value)
    client, _headers = login(app)
    assert client.get(f"/api/v1/portal/documentos/justificativas/{jid}").status_code == 404
    assert client.get("/api/v1/portal/documentos/justificativas/999999").status_code == 404
    assert outside.read_bytes() == b"synthetic outside content"


@pytest.mark.parametrize("other_name", ["Pessoa A", "Pessoa Á"])
def test_pasta_legada_homonima_nao_comprova_propriedade_do_documento(portal_db, other_name):
    app, fid, other = portal_db
    root = document_root()
    path = root / "Pessoa_A" / "synthetic-other-person.txt"
    path.parent.mkdir()
    path.write_bytes(b"synthetic other employee document")
    with get_conn() as conn:
        conn.execute("UPDATE funcionarios SET nome=?, nome_hash=? WHERE id=?",
                     (encrypt_text(other_name), blind_index(other_name, "nome"), other))
    owned_by_other = justification(other, path)
    with get_conn() as conn:
        registrar_vinculo(conn, owned_by_other, other, path)
    # O pedido forjado usa uma referência legada sem vínculo, com nome/pasta
    # iguais aos de outra pessoa. Só o nome não pode provar a propriedade.
    forged = justification(fid, path)
    client, _headers = login(app)
    assert client.get(f"/api/v1/portal/documentos/justificativas/{forged}").status_code == 404
    titular, _headers = login(app, "portal.b")
    with titular.get(f"/api/v1/portal/documentos/justificativas/{owned_by_other}") as response:
        assert response.status_code == 200 and response.data == b"synthetic other employee document"
    assert path.read_bytes() == b"synthetic other employee document"


@pytest.mark.parametrize("folder", ["Pessoa_A", "Pessoa_A_1"])
def test_pasta_legada_exclusiva_preserva_download_legitimo(portal_db, folder):
    app, fid, _other = portal_db
    root = document_root()
    path = root / folder / "synthetic-own.txt"
    path.parent.mkdir()
    path.write_bytes(b"synthetic exclusive legacy attachment")
    jid = justification(fid, path)
    client, _headers = login(app)
    with client.get(f"/api/v1/portal/documentos/justificativas/{jid}") as response:
        assert response.status_code == 200 and response.data == path.read_bytes()


def test_vinculo_vazio_e_metadados_ilegíveis_nao_autorizam_nome_inexistente(portal_db):
    from nucleo.documentos_vinculo import (
        _slug_documento,
        _slug_documento_unico,
        anexo_pertenece_ao_funcionario,
        vinculo_registrado,
    )

    _app, fid, other = portal_db
    with get_conn() as conn:
        before = conn.total_changes
        registrar_vinculo(conn, 999999, fid, "")
        assert conn.total_changes == before
        assert vinculo_registrado(conn, 999999, "") is False
        assert anexo_pertenece_ao_funcionario(conn, 999999, fid, "", document_root(), "Pessoa A") is False
        assert _slug_documento(None) == _slug_documento("") == "funcionario_"
        assert _slug_documento_unico(conn, "") is False
        conn.execute("UPDATE funcionarios SET nome='enc:v1:invalid-synthetic-token' WHERE id=?", (other,))
        assert _slug_documento_unico(conn, "Nome Sintetico Ausente") is False


@pytest.mark.parametrize("payload", [[], {"links": None}, {"links": {}},
    {"funcionario": {"id": 1}, "periodo": {"mes": 1}, "links": {}},
    {"funcionario": {"id": 1}, "periodo": {"mes": 1, "ano": 2026}, "links": {"outro": "preservar"}}])
def test_adapter_versiona_links_sem_inventar_identidade_ou_periodo(portal_db, monkeypatch, payload):
    from flask import jsonify

    app, _fid, _other = portal_db
    client, _headers = login(app)
    original = copy.deepcopy(payload)

    def handler_provider(_app, endpoint):
        assert endpoint == "api_portal_espelho"
        return lambda: jsonify(copy.deepcopy(payload))

    # Contrato do adaptador: a camada de aplicação pode retornar envelopes
    # parciais/listas. Auth, publicação v1 e transformação continuam reais.
    monkeypatch.setattr(routes, "application_handler", handler_provider)
    response = client.get("/api/v1/portal/espelho")
    assert response.status_code == 200
    data = response.get_json()["data"]
    if isinstance(payload, dict) and payload.get("periodo", {}).get("ano"):
        expected = copy.deepcopy(payload)
        expected["links"].update(challenge="/api/v1/relatorios/1/1/2026/assinatura/challenge",
                                 assinar="/api/v1/relatorios/1/1/2026/assinatura")
        assert data == expected
    else:
        assert data == payload
    assert payload == original


def test_leituras_canonicas_do_portal_mantem_envelope_v1(portal_db):
    app, _fid, _other = portal_db
    client, _headers = login(app)
    for resource in ("home", "mes", "espelho", "perfil", "onboarding", "notificacoes", "avisos",
                     "banco-horas", "contestacoes", "contestacoes/periodo", "vales/ciencia"):
        response = client.get(f"/api/v1/portal/{resource}?mes=1&ano=2026")
        assert response.status_code == 200, (resource, response.get_json())
        assert response.get_json()["ok"] is True and response.get_json()["meta"]["api_version"] == "v1"


def test_acoes_canonicas_delegam_validacao_e_persistencia_sem_enviar_push(portal_db, tmp_path):
    from servicos import push_notification_service as push

    app, fid, _other = portal_db
    client, headers = login(app)
    # PJ/horista pede ajuste de horario; atestado segue so para CLT (POST)
    leitura = client.get("/api/v1/portal/justificativas")
    assert leitura.status_code == 200 and leitura.get_json()["data"]["somente_clt"] is False
    invalid = client.post("/api/v1/portal/solicitacoes-cadastrais", json={"campo": "role", "valor": "admin"}, headers=headers)
    assert invalid.status_code == 400 and invalid.get_json()["error"]["code"] == "solicitacao_invalida"
    assert client.post("/api/v1/portal/vales/ciencia", json={}, headers=headers).status_code == 400
    onboarding = client.patch("/api/v1/portal/onboarding", json={"acao": "pular"}, headers=headers)
    assert onboarding.status_code == 200 and onboarding.get_json()["data"]["onboarding"]["status"] == "pulado"
    assert tmp_path / "vapid-keys.json" == push._VAPID_PATH
    key = client.get("/api/v1/portal/push/chave-publica")
    assert key.status_code == 200 and key.get_json()["data"]["publicKey"]
    assert "private_key" not in str(key.get_json())
    assert client.post("/api/v1/portal/push/inscricoes", json={}, headers=headers).status_code == 400
    removed = client.delete("/api/v1/portal/push/inscricoes", json={"endpoint": "https://example.invalid/synthetic"}, headers=headers)
    assert removed.status_code == 200 and removed.get_json()["data"]["ok"] is False
    notification = client.patch("/api/v1/portal/notificacoes/999999", json={}, headers=headers)
    assert notification.status_code == 200 and notification.get_json()["data"]["ok"] is False
    contest = client.post("/api/v1/portal/contestacoes", json={"mes": 1, "ano": 2026,
                          "motivo": "Contestacao sintetica pelo titular"}, headers=headers)
    assert contest.status_code == 200 and contest.get_json()["data"]["contestacao"]["funcionario_id"] == fid
