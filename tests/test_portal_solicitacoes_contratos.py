"""Solicitações/comprovantes: persistência cifrada, transações e isolamento HTTP.

O histórico de documentos é uma projeção sintética sem validade de assinatura;
nenhum teste cria aceite por administrador ou usa fotos/arquivos operacionais.
"""

import copy
import os
import re
import sqlite3
from contextlib import closing
from itertools import count

import pytest

from modelos.auditoria_model import verify_audit_chain
from modelos.funcionarios_model import add_funcionario, get_funcionario
from modelos.usuarios_model import add_usuario
from nucleo.access_scope import replace_user_scopes
from nucleo.database import get_conn, init_db, set_current_session, set_db_path_for_testing
from nucleo.field_crypto import blind_index, decrypt_text
from nucleo.security_integrity import sign_user
from servicos import portal_solicitacoes_service as service

VALUES = {
    "telefone": "+55 11 90000-0000",
    "email": "pessoa.sintetica@example.invalid",
    "endereco": "Rua de Teste, numero 123",
    "pix": "pix.sintetico@example.invalid",
    "contato_emergencia": "Contato de teste 90000-0001",
}
PASSWORD = os.environ["FOLHA_PONTO_SENHA_TESTE"]
CLIENT_SEQUENCE = count(1)


@pytest.fixture(scope="module")
def portal_seed(tmp_path_factory, sqlite_test_directory):
    import app as app_module
    import nucleo.database as database
    import nucleo.field_crypto as crypto

    root = tmp_path_factory.mktemp("portal-requests-seed")
    sqlite_test_directory(root)
    cfg = root / "synthetic.ini"
    cfg.write_text("[server]\nsecret_key=synthetic-portal-requests\n", encoding="utf-8")
    path = root / "seed.db"
    with pytest.MonkeyPatch.context() as patch:
        for module in (app_module, database, crypto):
            patch.setattr(module, "_CONFIG_PATH", str(cfg))
        set_db_path_for_testing(str(path))
        init_db()
        set_current_session("admin", "admin", None)
        ids = []
        for name, cpf, department in [("Pessoa A", "11144477735", "Operacao"),
                                      ("Pessoa B", "52998224725", "Projetos")]:
            ids.append(add_funcionario(nome=name, cpf=cpf, cnpj_terc="", pix="pix.anterior@example.invalid",
                                       cargo="Cargo", valor_hora=20, data_admissao="2025-01-01",
                                       status="Ativo", departamento=department))
        for username, fid in [("portal.a", ids[0]), ("portal.b", ids[1]), ("portal.gestor", None)]:
            add_usuario(username, PASSWORD, "padrao", fid)
        with get_conn() as conn:
            replace_user_scopes(conn, "portal.gestor", [{"tipo": "setor", "valor": "Operacao"}])
            conn.execute("UPDATE usuarios SET must_change_password=0")
            for row in conn.execute("SELECT id FROM usuarios").fetchall():
                sign_user(conn, row["id"])
        app = app_module.create_app({"TESTING": True})
    set_current_session(None, None, None)
    return path, app, ids


@pytest.fixture
def portal_db(tmp_path, portal_seed):
    seed, app, ids = portal_seed
    path = tmp_path / "portal.db"
    with closing(sqlite3.connect(f"file:{seed}?mode=ro", uri=True)) as src, closing(sqlite3.connect(path)) as dst:
        src.backup(dst)
    set_db_path_for_testing(str(path))
    init_db()
    original_config = app.config
    config = copy.deepcopy(dict(original_config))
    set_current_session("admin", "admin", None)
    # O monitor HTTP atualiza seu timestamp em app.config. As rotas são
    # compartilhadas, mas a configuração mutável de cada cenário é independente.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(app, "config", copy.deepcopy(original_config))
        with get_conn() as conn:
            assert conn.execute("PRAGMA database_list").fetchone()[2] == str(path)
        # Não manter app_context externo: cada requisição precisa de g/CSRF
        # próprios, inclusive após a rotação de sessão feita pelo login.
        yield app, ids[0], ids[1]
    assert app.config is original_config and dict(app.config) == config
    set_current_session(None, None, None)
    with closing(sqlite3.connect(f"file:{seed}?mode=ro", uri=True)) as conn:
        assert conn.execute("SELECT count(*) FROM portal_solicitacoes_cadastrais").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM portal_comprovantes").fetchone()[0] == 0


def create(fid, field="email", **overrides):
    payload = {"campo": field, "valor": VALUES[field], "justificativa": "Atualizacao sintetica", **overrides}
    return service.create_profile_request(fid, payload, actor="portal.a")


def counts():
    with get_conn() as conn:
        return tuple(conn.execute(sql).fetchone()[0] for sql in (
            "SELECT count(*) FROM portal_solicitacoes_cadastrais",
            "SELECT count(*) FROM portal_comprovantes",
            "SELECT count(*) FROM auditoria_log",
            "SELECT count(*) FROM funcionario_dados_cadastrais",
        ))


def login(app, username="portal.a", password=PASSWORD):
    client = app.test_client()
    # A app de rotas é reutilizada, mas clientes de cenários independentes não
    # compartilham o bucket real de 8 requests/minuto de /login. Não desliga o
    # limiter, não muda seu limite e não interfere em repetição no mesmo cliente.
    client.environ_base["REMOTE_ADDR"] = f"192.0.2.{next(CLIENT_SEQUENCE)}"
    page = client.get("/login")
    assert page.status_code == 200
    token = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    assert token
    response = client.post("/login", data={"username": username, "password": password, "csrf_token": token.group(1)})
    assert response.status_code == 302
    target = "/app/funcionario" if username in ("portal.a", "portal.b") else "/usuarios"
    page = client.get(target)
    assert page.status_code == 200
    token = re.search(r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True))
    assert token
    with client.session_transaction() as sess:
        assert sess["sid"]
    return client, {"X-CSRFToken": token.group(1)}


@pytest.mark.parametrize("field", list(VALUES))
def test_aprovacao_aplica_so_o_campo_cifrado_e_audita_atomicamente(portal_db, field):
    _app, fid, other = portal_db
    original = get_funcionario(fid, force_all=True)
    other_before = get_funcionario(other, force_all=True)
    item = create(fid, field, campo=f" {field.upper()} ", valor=f" {VALUES[field]} ")
    assert item["campo"] == field and item["valor"] == VALUES[field]
    assert item["status"] == "pendente" and item["campo_label"] == service.ALLOWED_FIELDS[field]
    assert re.fullmatch(r"FP-\d{8}-[A-F0-9]{8}", item["protocolo"])
    assert "valor_solicitado" not in item
    assert get_funcionario(fid, force_all=True) == original
    before = service.get_profile_request_detail(item["id"])
    assert before["funcionario_nome"] == "Pessoa A"
    assert before["valor_atual"] == (original["pix"] if field == "pix" else "")
    assert service.get_profile_request(item["id"], reveal_value=False)["valor"] == ""
    with get_conn() as conn:
        raw = conn.execute("SELECT valor_solicitado FROM portal_solicitacoes_cadastrais WHERE id=?", (item["id"],)).fetchone()[0]
        assert raw != VALUES[field] and decrypt_text(raw) == VALUES[field]
    analysis = service.decide_profile_request(item["id"], " EM_ANALISE ", actor="admin")
    assert analysis["status"] == "em_analise" and analysis["decidido_em"] == ""
    approved = service.decide_profile_request(item["id"], "aprovada", actor="admin")
    assert approved["status"] == approved["decisao"] == "aprovada"
    assert approved["responsavel"] == "admin" and approved["decidido_em"]
    detail = service.get_profile_request_detail(item["id"])
    assert detail["valor_atual"] == VALUES[field]
    assert detail["criado_em_label"] and detail["decidido_em_label"]
    with get_conn() as conn:
        if field == "pix":
            stored = conn.execute("SELECT pix, pix_hash FROM funcionarios WHERE id=?", (fid,)).fetchone()
            assert stored["pix"] != VALUES[field] and decrypt_text(stored["pix"]) == VALUES[field]
            assert stored["pix_hash"] == blind_index(VALUES[field], "pix")
            assert service.get_employee_contact_data(fid) == dict.fromkeys(("telefone", "email", "endereco", "contato_emergencia"), "")
        else:
            stored = dict(conn.execute("SELECT * FROM funcionario_dados_cadastrais WHERE funcionario_id=?", (fid,)).fetchone())
            contact = service.get_employee_contact_data(fid)
            assert stored[field] != VALUES[field] and contact[field] == VALUES[field]
            assert all(not contact[key] for key in VALUES if key not in (field, "pix"))
            assert contact["atualizado_por"] == "admin"
        actions = conn.execute("SELECT acao FROM auditoria_log WHERE tabela='portal_solicitacoes_cadastrais' ORDER BY id").fetchall()
        assert [r[0] for r in actions] == ["PORTAL_SOLICITACAO_CADASTRAL_CRIADA", "PORTAL_SOLICITACAO_CADASTRAL_DECIDIDA", "PORTAL_SOLICITACAO_CADASTRAL_DECIDIDA"]
        assert verify_audit_chain(conn)["ok"] is True
    assert get_funcionario(other, force_all=True) == other_before
    assert service.list_profile_requests(other) == []
    assert service.list_profile_requests(fid)[0]["comprovante_token"] == item["comprovante_token"]


@pytest.mark.parametrize("payload,reason", [
    ({"campo": "role", "valor": "admin"}, "não permitido"),
    ({"campo": "email", "valor": "ab"}, "valor válido"),
    ({"campo": "email", "valor": "a" * 501}, "valor válido"),
    ({"campo": "email", "valor": "abc", "justificativa": "x" * 1001}, "justificativa"),
])
def test_payload_invalido_nao_cria_pedido_recibo_ou_auditoria(portal_db, payload, reason):
    before = counts()
    with pytest.raises(ValueError, match=reason):
        service.create_profile_request(portal_db[1], payload, actor="portal.a")
    assert counts() == before


@pytest.mark.parametrize("length", [3, 500])
def test_limites_validos_e_justificativa_maxima(portal_db, length):
    item = create(portal_db[1], valor="v" * length, justificativa="j" * 1000)
    assert len(item["valor"]) == length and len(item["justificativa"]) == 1000


@pytest.mark.parametrize("status", ["pendente", "em_analise"])
def test_duplicado_ativo_e_recusado_sem_nova_gravacao(portal_db, status):
    fid = portal_db[1]
    item = create(fid)
    if status == "em_analise":
        service.decide_profile_request(item["id"], status, actor="admin")
    before = counts()
    with pytest.raises(ValueError, match="Já existe"):
        create(fid, valor="outro@example.invalid")
    assert counts() == before
    assert service.get_profile_request(item["id"])["valor"] == VALUES["email"]
    assert create(fid, "telefone")["campo"] == "telefone"


@pytest.mark.parametrize("status", ["aprovada", "recusada", "cancelada"])
def test_decisao_final_nao_pode_ser_reescrita_e_novo_pedido_e_permitido(portal_db, status):
    fid = portal_db[1]
    item = create(fid)
    if status == "cancelada":
        # Estado persistido legado; não inventa endpoint de cancelamento.
        with get_conn() as conn:
            conn.execute("UPDATE portal_solicitacoes_cadastrais SET status='cancelada' WHERE id=?", (item["id"],))
    else:
        service.decide_profile_request(item["id"], status, actor="admin")
    before = service.get_profile_request(item["id"])
    tally = counts()
    with pytest.raises(ValueError, match="finalizada"):
        service.decide_profile_request(item["id"], "aprovada", actor="admin")
    assert service.get_profile_request(item["id"]) == before and counts() == tally
    if status != "aprovada":
        assert service.get_employee_contact_data(fid)["email"] == ""
    assert create(fid, valor="novo@example.invalid")["id"] != item["id"]


def test_decisao_invalida_e_identificador_ausente_nao_mutam(portal_db):
    before = counts()
    with pytest.raises(ValueError, match="Decisão inválida"):
        service.decide_profile_request(999999, "cancelada", actor="admin")
    with pytest.raises(ValueError, match="não encontrada"):
        service.decide_profile_request(999999, "aprovada", actor="admin")
    assert service.get_profile_request(999999) is None
    assert service.get_profile_request_detail(999999) is None
    assert counts() == before


def test_campo_legado_sem_destino_nao_aplica_sql_dinamico(portal_db):
    fid = portal_db[1]
    item = create(fid)
    with get_conn() as conn:
        conn.execute("UPDATE portal_solicitacoes_cadastrais SET campo='role' WHERE id=?", (item["id"],))
    before = counts()
    original = get_funcionario(fid, force_all=True)
    with pytest.raises(ValueError, match="sem destino oficial"):
        service.decide_profile_request(item["id"], "aprovada", actor="admin")
    assert counts() == before and get_funcionario(fid, force_all=True) == original
    assert service.get_profile_request(item["id"])["status"] == "pendente"
    assert service.verify_protocol(item["protocolo"])["campo_label"] == "Cadastro"


@pytest.mark.parametrize("operation,field", [("create", "email"), ("approve", "email"), ("approve", "pix")])
def test_falha_real_de_auditoria_reverte_solicitacao_recibo_e_cadastro(portal_db, operation, field):
    fid = portal_db[1]
    item = create(fid, field) if operation == "approve" else None
    before = counts()
    contact = service.get_employee_contact_data(fid)
    employee = get_funcionario(fid, force_all=True)
    with get_conn() as conn:
        conn.execute("CREATE TRIGGER reject_portal_audit BEFORE INSERT ON auditoria_log "
                     "WHEN NEW.tabela='portal_solicitacoes_cadastrais' "
                     "BEGIN SELECT RAISE(ABORT, 'synthetic audit failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match="synthetic audit failure"):
        if operation == "create":
            create(fid)
        else:
            service.decide_profile_request(item["id"], "aprovada", actor="admin")
    assert counts() == before and service.get_employee_contact_data(fid) == contact
    assert get_funcionario(fid, force_all=True) == employee
    if item:
        assert service.get_profile_request(item["id"])["status"] == "pendente"
    with get_conn() as conn:
        conn.execute("DROP TRIGGER reject_portal_audit")
        assert not conn.in_transaction
        assert verify_audit_chain(conn)["ok"] is True
    if item:
        assert service.decide_profile_request(item["id"], "aprovada", actor="admin")["status"] == "aprovada"
    else:
        assert create(fid)["status"] == "pendente"


def test_comprovante_idempotente_participa_da_transacao_do_chamador(portal_db):
    fid = portal_db[1]
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        receipt = service.create_receipt(conn, tipo="justificativa", referencia_id=777, funcionario_id=fid)
        assert service.create_receipt(conn, tipo="justificativa", referencia_id=777, funcionario_id=fid) == receipt
        assert re.fullmatch(r"JU-\d{8}-[A-F0-9]{8}", receipt["protocolo"])
        conn.rollback()
    assert service.verify_receipt(receipt["token"]) is None
    assert counts()[1] == 0


@pytest.mark.parametrize("kind,exists", [("cadastro", True), ("cadastro", False), ("justificativa", True),
    ("justificativa", False), ("contestacao", True), ("contestacao", False), ("documento", False)])
def test_recibos_publicos_so_revelam_metadados_e_status_da_origem(portal_db, kind, exists):
    fid = portal_db[1]
    reference = 999999
    if kind == "cadastro" and exists:
        item = create(fid)
        reference = item["id"]
    with get_conn() as conn:
        if kind == "justificativa" and exists:
            reference = conn.execute("INSERT INTO justificativas_ponto(funcionario_id,data,descricao,status) "
                                     "VALUES (?, '2026-01-05', 'motivo privado sintetico', 'aprovada')", (fid,)).lastrowid
        if kind == "contestacao" and exists:
            reference = conn.execute("INSERT INTO contestacoes_espelho(funcionario_id,mes,ano,motivo,status,criado_em,atualizado_em) "
                                     "VALUES (?, 1, 2026, 'motivo privado sintetico', 'aberta', '2026-01-01', '2026-01-01')", (fid,)).lastrowid
        receipt = service.create_receipt(conn, tipo=kind, referencia_id=reference, funcionario_id=fid)
    result = service.verify_receipt(f" {receipt['token']} ")
    assert set(result) == {"protocolo", "tipo", "status", "criado_em", "valido"}
    expected = "registrado" if kind == "documento" else (
        {"cadastro": "pendente", "justificativa": "aprovada", "contestacao": "aberta"}[kind] if exists else "indisponivel")
    assert result["status"] == expected and result["valido"] is True
    assert result["tipo"] == kind and result["protocolo"] == receipt["protocolo"]


def test_verificacao_publica_normaliza_protocolo_sem_expor_pessoa_ou_valor(portal_db):
    item = create(portal_db[1])
    public = service.verify_protocol(f" {item['protocolo'].lower()} ")
    assert set(public) == {"protocolo", "status", "criado_em", "atualizado_em", "tipo", "campo_label"}
    assert public["campo_label"] == "E-mail" and public["tipo"] == "solicitacao_cadastral"
    for invalid in ("", "OUT-123", "FP-" + "x" * 41, "FP-NAO-EXISTE"):
        assert service.verify_protocol(invalid) is None
    for token in ("", "x" * 15, "x" * 81, "not-existing-token-0000"):
        assert service.verify_receipt(token) is None


@pytest.mark.parametrize("value,expected", [("2026-01-05T12:00:00Z", "05/01/2026 09:00"),
    ("2026-01-05T12:00:00", "05/01/2026 12:00"), ("invalid-timestamp-T-long", "invalid-timestam"), (None, "")])
def test_labels_respeitam_fuso_e_erro_legado(value, expected):
    assert service._local_label(value) == expected


def test_listagem_limita_e_isola_pessoas(portal_db):
    _app, fid, other = portal_db
    first = create(fid)
    second = create(fid, "telefone")
    create(other, "endereco")
    with get_conn() as conn:
        conn.execute("UPDATE portal_solicitacoes_cadastrais SET criado_em='2026-01-01T12:00:00Z' WHERE id=?", (first["id"],))
        conn.execute("UPDATE portal_solicitacoes_cadastrais SET criado_em='2026-01-02T12:00:00Z' WHERE id=?", (second["id"],))
    assert [item["id"] for item in service.list_profile_requests(fid, limit=0)] == [second["id"]]
    assert [item["id"] for item in service.list_profile_requests(fid, limit=999)] == [second["id"], first["id"]]
    assert len(service.list_profile_requests(other)) == 1


def test_operador_com_escopo_nao_le_nem_decide_pedido_alheio(portal_db):
    from servicos.central_trabalho_service import decide_profile_request_scoped, get_profile_request_scoped

    _app, fid, other = portal_db
    own, foreign = create(fid), create(other)
    set_current_session("portal.gestor", "padrao", None)
    before = counts()
    for operation in (lambda: get_profile_request_scoped(foreign["id"]),
                      lambda: decide_profile_request_scoped(foreign["id"], "aprovada", actor="portal.gestor")):
        with pytest.raises(PermissionError, match="fora do escopo"):
            operation()
    assert counts() == before and service.get_employee_contact_data(other)["email"] == ""
    assert get_profile_request_scoped(own["id"])["valor"] == VALUES["email"]
    assert decide_profile_request_scoped(own["id"], "recusada", actor="portal.gestor")["status"] == "recusada"


def test_http_id_da_sessao_prevalece_sobre_mass_assignment_e_filtros(portal_db):
    app, fid, other = portal_db
    foreign = create(other)
    client, headers = login(app)
    response = client.post("/api/v1/portal/solicitacoes-cadastrais", json={"campo": "email", "valor": VALUES["email"],
                           "funcionario_id": other, "status": "aprovada", "responsavel": "admin"}, headers=headers)
    assert response.status_code == 201, response.get_json()
    item = response.get_json()["data"]
    assert item["funcionario_id"] == fid and item["status"] == "pendente" and item["responsavel"] == ""
    response = client.get(f"/api/v1/portal/solicitacoes-cadastrais?funcionario_id={other}&fid={other}")
    assert [row["id"] for row in response.get_json()["data"]["solicitacoes"]] == [item["id"]]
    hub = client.get(f"/api/v1/portal/central?fid={other}").get_json()["data"]
    assert [row["protocolo"] for row in hub["solicitacoes"]] == [item["protocolo"]]
    before = service.get_profile_request(foreign["id"])
    for method in (client.get, lambda url: client.patch(url, json={"status": "aprovada"}, headers=headers)):
        assert method(f"/api/v1/trabalho/solicitacoes-cadastrais/{foreign['id']}").status_code == 403
    assert service.get_profile_request(foreign["id"]) == before
    assert service.get_employee_contact_data(other)["email"] == ""


def test_http_administrador_nao_cria_solicitacao_em_nome_do_funcionario(portal_db):
    app, fid, _other = portal_db
    client, headers = login(app, "admin", os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"])
    before = counts()
    for url in ("/api/v1/portal/central", "/api/v1/portal/solicitacoes-cadastrais"):
        assert client.get(url).status_code == 403
    assert client.post("/api/v1/portal/solicitacoes-cadastrais", json={"funcionario_id": fid,
                       "campo": "pix", "valor": VALUES["pix"]}, headers=headers).status_code == 403
    assert counts() == before


def test_aprovacoes_sucessivas_preservam_outros_contatos(portal_db):
    fid = portal_db[1]
    for field in ("telefone", "email"):
        item = create(fid, field)
        service.decide_profile_request(item["id"], "aprovada", actor="admin")
    result = service.get_employee_contact_data(fid)
    assert result["telefone"] == VALUES["telefone"] and result["email"] == VALUES["email"]
    assert result["endereco"] == result["contato_emergencia"] == ""
    with get_conn() as conn:
        assert conn.execute("SELECT count(*) FROM funcionario_dados_cadastrais WHERE funcionario_id=?", (fid,)).fetchone()[0] == 1


def test_hub_historico_sintetico_ordena_isola_e_nao_valida_assinatura(portal_db):
    _app, fid, other = portal_db
    assert service.build_portal_hub(fid) == {"solicitacoes": [], "documentos": [], "solicitacoes_abertas": 0}
    request = create(fid)
    create(other, "telefone")
    with get_conn() as conn:
        conn.execute("UPDATE portal_solicitacoes_cadastrais SET criado_em='2026-01-01T12:00:00Z' WHERE id=?", (request["id"],))
        for owner in (fid, other):
            # Projeção histórica: exercita leitura/escopo, não os comandos de
            # assinatura ou validação de atestado. Não existe arquivo pessoal.
            for day, status, attachment in [("2026-01-02", "pendente", ""), ("2026-01-03", "aprovada", "synthetic-history.pdf")]:
                jid = conn.execute("INSERT INTO justificativas_ponto(funcionario_id,data,tipo,status,anexo_path,criado_em,atualizado_em) "
                                   "VALUES (?, ?, 'atestado_medico', ?, ?, ?, ?)",
                                   (owner, day, status, attachment, day + "T12:00:00Z", day + "T12:00:00Z")).lastrowid
                if attachment:
                    service.create_receipt(conn, tipo="justificativa", referencia_id=jid, funcionario_id=owner)
            for month, status, reviewer in [(1, "aberta", ""), (2, "aceita", "rh.sintetico")]:
                cid = conn.execute("INSERT INTO contestacoes_espelho(funcionario_id,mes,ano,motivo,status,tratado_por,parecer_rh,criado_em,atualizado_em) "
                                   "VALUES (?, ?, 2026, 'Motivo sintetico', ?, ?, 'Parecer sintetico', ?, ?)",
                                   (owner, month, status, reviewer, f"2026-01-0{month + 3}T12:00:00Z", f"2026-01-0{month + 3}T12:00:00Z")).lastrowid
                if reviewer:
                    service.create_receipt(conn, tipo="contestacao", referencia_id=cid, funcionario_id=owner)
            conn.execute("INSERT INTO assinaturas_espelho_ponto(funcionario_id,mes,ano,assinatura_hash,assinado_por,assinado_em,termo_versao) "
                         "VALUES (?, 1, 2026, 'synthetic-historical-projection-not-a-valid-signature', 'portal.employee', '2026-02-01T12:00:00Z', 'synthetic')", (owner,))
        conn.commit()
        initial = conn.total_changes
        hub = service.build_portal_hub(fid)
        assert conn.total_changes == initial
    assert hub["solicitacoes_abertas"] == 3
    timeline = hub["solicitacoes"]
    assert len(timeline) == 5
    assert [entry["aberto_em"] for entry in timeline] == sorted([entry["aberto_em"] for entry in timeline], reverse=True)
    assert [entry["responsavel"] for entry in timeline[:4]] == ["rh.sintetico", "Fila do RH", "RH", "Fila do RH"]
    assert timeline[1]["protocolo"].startswith("CE-") and timeline[3]["protocolo"].startswith("JP-")
    assert all("valor" not in entry and "motivo" not in entry and "funcionario_nome" not in entry for entry in timeline)
    assert len(hub["documentos"]) == 2
    assert hub["documentos"][0]["url"] == f"/relatorio/imprimir/{fid}/1/2026"
    assert hub["documentos"][1]["titulo"] == "Atestado Medico · 2026-01-03"
    assert hub["documentos"][1]["url"].startswith("/api/v1/portal/documentos/justificativas/")
    own_protocols = {entry["protocolo"] for entry in timeline}
    assert own_protocols.isdisjoint({entry["protocolo"] for entry in service.build_portal_hub(other)["solicitacoes"]})


def test_limite_superior_real_da_listagem_e_200(portal_db):
    from nucleo.field_crypto import encrypt_text

    fid = portal_db[1]
    encrypted = encrypt_text(VALUES["email"])
    with get_conn() as conn:
        # Histórico já encerrado, sem executar 201 aprovações artificiais.
        conn.executemany("INSERT INTO portal_solicitacoes_cadastrais(protocolo,funcionario_id,campo,valor_solicitado,status,criado_em,atualizado_em) "
                         "VALUES (?, ?, 'email', ?, 'recusada', '2026-01-01T12:00:00Z', '2026-01-01T12:00:00Z')",
                         [(f"FP-20260101-{i:08X}", fid, encrypted) for i in range(201)])
    assert len(service.list_profile_requests(fid, limit=10000)) == 200
    assert len(service.list_profile_requests(fid)) == 100
    assert len(service.list_profile_requests(fid, limit=-1)) == 1


@pytest.mark.parametrize("payload", [None, [], ["email"], "email", 1, True])
def test_http_json_nao_objeto_recebe_400_sem_gravacao(portal_db, payload):
    app, _fid, _other = portal_db
    client, headers = login(app)
    before = counts()
    response = client.post("/api/v1/portal/solicitacoes-cadastrais", json=payload, headers=headers)
    assert response.status_code == 400, response.get_json()
    assert response.get_json()["error"]["code"] == "solicitacao_invalida"
    assert counts() == before
