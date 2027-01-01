"""LGPD: aviso, copia dos dados, anexos cifrados, exclusao e descarte. Dados sinteticos."""

from __future__ import annotations

import sqlite3

import pytest
from werkzeug.security import generate_password_hash

from modelos.funcionarios_model import (
    add_funcionario,
    delete_funcionario,
    excluir_foto_funcionario,
    get_funcionario,
)
from modelos.ponto_model import upsert_registro
from modelos.vales_model import add_vale
from nucleo import anexos_seguranca, field_crypto
from nucleo.database import get_conn, set_current_session
from nucleo.migrations import _migration_036_cifrar_valores
from nucleo.security_integrity import sign_user
from rotas import auditoria_rotas, tablet_rotas
from servicos import privacidade_service as privacidade
from servicos import push_notification_service as push
from servicos.tablet_piloto_db import get_tablet_conn, init_tablet_piloto_db
from tests.test_kiosk_offline_referencias import provisionado as provisionado
from tests.test_portal_solicitacoes_contratos import PASSWORD, login
from tests.test_portal_solicitacoes_contratos import portal_db as portal_db
from tests.test_portal_solicitacoes_contratos import portal_seed as portal_seed

PDF = b"%PDF-1.4 atestado sintetico"


def _acoes():
    with get_conn() as conn:
        return [r[0] for r in conn.execute("SELECT acao FROM auditoria_log ORDER BY id")]


def test_aviso_publico_ciencia_e_copia_dos_dados(portal_db):
    app, fid, _outro = portal_db
    publico = app.test_client().get("/privacidade").get_data(as_text=True)
    assert "Aviso de privacidade" in publico and "privacidade-ciente" not in publico
    set_current_session("admin", "admin", None)
    upsert_registro(fid, "2026-01-05", "08:00", "12:00", "", "", "", "")
    add_vale(fid, "2026-01-05", 50, "vale sintetico", 1, 2026)
    with get_conn() as conn:
        conn.execute("INSERT INTO escalas_funcionarios(funcionario_id,saida1,inicio) VALUES(?,'12:00','2026-02-01')", (fid,))
        conn.commit()

    client, headers = login(app)
    assert 'id="privacidade-ciente"' in client.get("/privacidade").get_data(as_text=True)
    url = "/api/v1/portal/privacidade/ciencia"
    primeira = client.post(url, headers=headers).get_json()["data"]["ciente_em"]
    assert client.post(url, headers=headers).get_json()["data"]["ciente_em"] == primeira
    assert _acoes().count("CIENCIA_AVISO_PRIVACIDADE") == 1
    assert "Você confirmou a leitura" in client.get("/privacidade").get_data(as_text=True)

    assert client.get("/api/v1/portal/meus-dados").status_code == 403
    client.post("/api/v1/portal/privacidade", json={"senha": PASSWORD}, headers=headers)
    resposta = client.get("/api/v1/portal/meus-dados")
    assert resposta.status_code == 200 and "no-store" in resposta.headers["Cache-Control"]
    dados = resposta.get_json()
    assert dados["cadastro"]["nome"] and not dados["cadastro"]["nome"].startswith("enc:")
    assert [r["data"] for r in dados["ponto"]] == ["2026-01-05"]
    assert [(h["inicio"], h["saida1"]) for h in dados["horarios"]] == [("2026-02-01", "12:00")]
    assert dados["vales"][0]["valor"] == 50.0 and dados["vales"][0]["descricao"] == "vale sintetico"
    assert "COPIA_MEUS_DADOS" in _acoes()


def test_rotas_do_portal_recusam_gestor(portal_db):
    app, _fid, _outro = portal_db
    client, headers = login(app, "admin", _senha_admin())
    assert client.post("/api/v1/portal/privacidade/ciencia", headers=headers).status_code == 403
    assert client.get("/api/v1/portal/meus-dados").status_code == 403


def test_anexo_cifrado_volta_igual_e_legado_continua_legivel(portal_db, tmp_path, monkeypatch):
    arquivo = tmp_path / "atestado.pdf"
    arquivo.write_bytes(PDF)
    assert anexos_seguranca.ler_anexo(arquivo) == PDF
    assert anexos_seguranca.cifrar_anexo(arquivo) is True
    assert PDF not in arquivo.read_bytes()
    assert anexos_seguranca.ler_anexo(arquivo) == PDF
    assert anexos_seguranca.cifrar_anexo(arquivo) is False
    arquivo.write_bytes(PDF)

    def disco_cheio(*_args):
        raise OSError("disco sintetico")

    monkeypatch.setattr(anexos_seguranca.os, "replace", disco_cheio)
    with pytest.raises(OSError, match="disco"):
        anexos_seguranca.cifrar_anexo(arquivo)
    assert arquivo.read_bytes() == PDF and len(list(tmp_path.glob(".*.tmp"))) == 0


def test_cifrar_anexos_antigos_so_na_raiz(portal_db, tmp_path):
    _app, fid, _outro = portal_db
    raiz = tmp_path / "docs"
    raiz.mkdir()
    dentro, fora = raiz / "a.pdf", tmp_path / "b.pdf"
    for arquivo in (dentro, fora):
        arquivo.write_bytes(PDF)
    with get_conn() as conn:
        for caminho in (dentro, fora, raiz / "sumiu.pdf"):
            conn.execute(
                "INSERT INTO justificativas_ponto(funcionario_id,data,anexo_path) VALUES(?,'2026-01-06',?)", (fid, str(caminho))
            )
        conn.commit()
    assert privacidade.cifrar_anexos_antigos(raiz) == 1
    assert privacidade.cifrar_anexos_antigos(raiz) == 0
    assert fora.read_bytes() == PDF


def test_exclusao_respeita_prazo_e_limpa_o_rosto(portal_db, monkeypatch):
    app, fid, outro = portal_db
    hoje = privacidade.local_today()
    upsert_registro(fid, f"{hoje.year - 1}-03-02", "08:00", "12:00", "", "", "", "")
    client, headers = login(app, "admin", _senha_admin())
    resposta = client.delete(f"/api/v1/funcionarios/{fid}", headers=headers)
    assert resposta.status_code == 409 and "inativar" in resposta.get_data(as_text=True)
    delete_funcionario(outro)
    with get_conn() as conn:
        assert conn.execute("SELECT count(*) FROM funcionarios WHERE id=?", (outro,)).fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM funcionarios WHERE id=?", (fid,)).fetchone()[0] == 1
        limpeza = conn.execute("SELECT status FROM facial_cleanup_outbox WHERE funcionario_id=?", (outro,)).fetchone()
    assert limpeza["status"] == "concluido"


def _senha_admin():
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET password=? WHERE username='admin'", (generate_password_hash(PASSWORD),))
        sign_user(conn, conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        conn.commit()
    return PASSWORD


def test_descarte_do_rosto_so_depois_do_prazo(provisionado):
    _app, provisao, *_resto = provisionado
    alvo = (provisao["provision_id"],)
    init_tablet_piloto_db()
    contar = "SELECT count(*) FROM tablet_offline_referencias_snapshot WHERE provision_id=?"
    assert privacidade.descartar_referencias_faciais_antigas() == 0
    with get_tablet_conn() as conn:
        antes = conn.execute(contar, alvo).fetchone()[0]
        assert antes
        conn.execute("UPDATE tablet_offline_provisionamentos SET expira_em=datetime('now','-40 days') WHERE provision_id=?", alvo)
    assert privacidade.descartar_referencias_faciais_antigas() == antes
    with get_tablet_conn() as conn:
        assert conn.execute(contar, alvo).fetchone()[0] == 0
    assert "DESCARTE_REFERENCIA_FACIAL" in _acoes()


def test_push_nao_leva_o_detalhe_para_a_tela_bloqueada(portal_db, monkeypatch):
    _app, fid, _outro = portal_db
    enviados = []
    monkeypatch.setattr(push, "_subscriptions_for_funcionario", lambda _fid: [{"id": 1}])
    monkeypatch.setattr(push, "_send_web_push", lambda _sub, payload: enviados.append(payload) or True)
    push.notify_vale_lancado(fid, 50.0, "vale sintetico")
    with get_conn() as conn:
        assert "50.00" in str([tuple(r) for r in conn.execute("SELECT * FROM notificacoes_portal")])
    assert len(enviados) == 1 and "50.00" not in str(enviados) and "vale sintetico" not in str(enviados)


def test_pedido_lgpd_aprovado_nao_mexe_no_cadastro(portal_db):
    from servicos import portal_solicitacoes_service as solicitacoes

    _app, fid, _outro = portal_db
    antes = solicitacoes.get_employee_contact_data(fid)
    pedido = solicitacoes.create_profile_request(
        fid, {"campo": "privacidade", "valor": "Quero a copia das fotos", "justificativa": "Pedido sintetico"}, actor="portal.a"
    )
    decidido = solicitacoes.decide_profile_request(pedido["id"], "aprovada", actor="admin")
    assert decidido["status"] == "aprovada"
    assert solicitacoes.get_employee_contact_data(fid) == antes


def test_funcionario_inexistente_responde_404(portal_db):
    """A exclusao agora e bloqueada; o 404 precisa de prova propria."""
    app, _fid, _outro = portal_db
    client, headers = login(app, "admin", _senha_admin())
    fechamento = "/api/v1/relatorios/987654/1/2026/fechamento"
    for url in (
        f"{fechamento}/pago",
        f"{fechamento}/liberacao-aceite",
        f"{fechamento}/revogacao-aceite",
        f"{fechamento}/transferencia",
    ):
        assert client.post(url, json={}, headers=headers).status_code == 404, url
    assert client.delete("/api/v1/funcionarios/987654/foto", headers=headers).status_code == 404
    for url in ("/relatorio/imprimir/987654/1/2026", "/api/v1/relatorios/987654/1/2026/jornada"):
        assert client.get(url).status_code == 404, url
    assert excluir_foto_funcionario(987654) is False
    delete_funcionario(987654)
    assert "DELETE" not in _acoes()
    log = {"id": 1, "detalhes": '{"funcionario_id": 987654}'}
    assert auditoria_rotas._enriquecer_logs_com_funcionario([log])[0]["id"] == 1


def test_foto_facial_audita_a_pessoa_e_nao_o_aparelho(portal_db, monkeypatch):
    app, fid, _outro = portal_db
    monkeypatch.setattr(tablet_rotas, "validar_dispositivo_pareado", lambda *_a: True)
    monkeypatch.setattr(
        tablet_rotas, "ler_foto_biometria", lambda _fid: {"data": b"x", "mimetype": "image/jpeg"}
    )
    url = f"/api/v1/dispositivos/biometrias/{fid}/foto"
    aparelho = {"X-Device-Id": "sintetico", "X-Device-Credential": "sintetica"}
    assert app.test_client().get(url, headers=aparelho).status_code == 200
    assert "VISUALIZACAO_FOTO_FACIAL" not in _acoes()
    client, _headers = login(app, "admin", _senha_admin())
    assert client.get(url).status_code == 200
    assert _acoes().count("VISUALIZACAO_FOTO_FACIAL") == 1


def test_migracao_cifra_salario_e_textos_sem_mudar_o_valor(portal_db):
    _app, fid, outro = portal_db
    with get_conn() as conn:
        # Volta ao formato antigo, com os gatilhos que so aceitavam numero.
        conn.execute("DROP TRIGGER trg_funcionarios_chk_upd_salario_mensal")
        conn.execute(
            "CREATE TRIGGER trg_funcionarios_chk_upd_salario_mensal BEFORE UPDATE OF salario_mensal ON funcionarios "
            "WHEN NEW.salario_mensal > 1e12 BEGIN SELECT RAISE(ABORT, 'antigo'); END"
        )
        conn.execute(
            "UPDATE funcionarios SET salario_mensal=3210.55, salario_mensal_centavos=321055, "
            "valor_hora=17.9, valor_hora_centavos=0 WHERE id=?", (fid,)
        )
        conn.execute(
            "INSERT INTO justificativas_ponto(funcionario_id,data,descricao,latitude) VALUES(?,'2026-01-06','consulta','-1.5')",
            (fid,),
        )
        _migration_036_cifrar_valores(conn)
        _migration_036_cifrar_valores(conn)
        conn.commit()
        linha = conn.execute("SELECT * FROM funcionarios WHERE id=?", (fid,)).fetchone()
        assert linha["salario_mensal"].startswith("enc:v1:") and linha["salario_mensal_centavos"] == 0
        assert linha["valor_hora"].startswith("enc:v1:")
        assert conn.execute(
            "SELECT abrir_valor(salario_mensal) + abrir_valor(valor_hora) + abrir_valor(1) FROM funcionarios WHERE id=?", (fid,)
        ).fetchone()[0] == pytest.approx(3229.45)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE funcionarios SET salario_mensal=-1 WHERE id=?", (fid,))
        parcial = conn.execute("SELECT salario_mensal FROM funcionarios WHERE id=?", (fid,)).fetchone()
        assert field_crypto.decrypt_funcionario(parcial) == {"salario_mensal": 3210.55}
        guardada = conn.execute("SELECT * FROM justificativas_ponto").fetchone()
        assert guardada["descricao"].startswith("enc:v1:") and guardada["longitude"] == ""
        aberta = field_crypto.abrir_textos("justificativas_ponto", guardada)
        assert (aberta["descricao"], aberta["latitude"]) == ("consulta", "-1.5")
    func = get_funcionario(fid, system_access=True)
    assert (func["salario_mensal"], func["salario_mensal_centavos"], func["valor_hora"]) == (3210.55, 321055, 17.9)
    dados = privacidade.copia_dos_dados(fid)
    assert dados["cadastro"]["salario_mensal"] == 3210.55
    assert dados["justificativas"][0]["descricao"] == "consulta"
    assert get_funcionario(outro, system_access=True)["salario_mensal"] >= 0


@pytest.mark.parametrize("salario", [-1, 1e13])
def test_salario_fora_da_faixa_continua_recusado(portal_db, salario):
    with pytest.raises(sqlite3.IntegrityError, match="salario_mensal"):
        add_funcionario("Sintetica", "", "", "", "Vigia", 1, "2026-01-01", "Ativo", salario_mensal=salario)
