"""Busca cadastral de CNPJ/CEP: serviço e rotas, sem acessar a rede real."""

from __future__ import annotations

import io
import json
import os
import urllib.error

import pytest

from servicos import busca_cadastral_service as svc
from servicos.busca_cadastral_service import BuscaCadastralError, buscar_cep, buscar_cnpj, cnpj_valido
from tests._partes import trocar_nas_partes

CNPJ_OK = "11222333000181"  # exemplo sintético clássico com dígitos válidos
CEP_OK = "01001000"

RESP_CNPJ = {
    "razao_social": "EMPRESA SINTETICA LTDA",
    "nome_fantasia": "SINTETICA",
    "descricao_tipo_de_logradouro": "RUA",
    "logradouro": "DAS FLORES",
    "numero": "10",
    "complemento": "",
    "bairro": "CENTRO",
    "municipio": "CIDADE TESTE",
    "uf": "sp",
    "cep": "01001-000",
    "ddd_telefone_1": "1100000000",
    "email": "CONTATO@EXEMPLO.INVALID",
}
RESP_CEP = {"logradouro": "Praça Teste", "complemento": "lado ímpar", "bairro": "Sé", "localidade": "São Paulo", "uf": "SP"}


def _fetch(resposta):
    chamadas = []

    def fetch(url):
        chamadas.append(url)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    fetch.chamadas = chamadas
    return fetch


@pytest.fixture(autouse=True)
def sem_rede(monkeypatch):
    def proibido(*_a, **_k):
        raise AssertionError("teste tentou acessar a rede real")

    monkeypatch.setattr(svc.urllib.request, "urlopen", proibido)


# ---------------------------------------------------------------- serviço


def test_cnpj_valido_e_invalidos():
    assert cnpj_valido(CNPJ_OK)
    assert not cnpj_valido("11222333000182")  # 2º dígito errado
    assert not cnpj_valido("11222333000191")  # 1º dígito errado
    assert not cnpj_valido("11111111111111")
    assert not cnpj_valido("123")


def test_buscar_cnpj_invalido_nao_chama_rede():
    fetch = _fetch(RESP_CNPJ)
    with pytest.raises(BuscaCadastralError) as err:
        buscar_cnpj("11.222.333/0001-82", fetch_json=fetch)
    assert (err.value.code, err.value.status) == ("cnpj_invalido", 400)
    assert fetch.chamadas == []


def test_buscar_cnpj_normaliza_e_envia_somente_cnpj():
    fetch = _fetch(RESP_CNPJ)
    dados = buscar_cnpj("11.222.333/0001-81", fetch_json=fetch)
    assert fetch.chamadas == [f"https://brasilapi.com.br/api/cnpj/v1/{CNPJ_OK}"]
    assert dados == {
        "cnpj": CNPJ_OK,
        "nome": "EMPRESA SINTETICA LTDA",
        "endereco": "RUA DAS FLORES, 10, CENTRO",
        "cidade": "CIDADE TESTE",
        "estado": "SP",
        "cep": "01001000",
        "telefone": "1100000000",
        "email": "contato@exemplo.invalid",
    }


def test_buscar_cnpj_campos_ausentes_viram_vazio_e_usa_fantasia():
    dados = buscar_cnpj(CNPJ_OK, fetch_json=_fetch({"nome_fantasia": "SO FANTASIA", "cep": None}))
    assert dados["nome"] == "SO FANTASIA"
    assert dados["endereco"] == dados["cidade"] == dados["estado"] == dados["cep"] == ""
    assert dados["telefone"] == dados["email"] == ""


def test_buscar_cnpj_404_vira_nao_encontrado():
    erro = urllib.error.HTTPError("https://x.invalid", 404, "Not Found", {}, None)
    with pytest.raises(BuscaCadastralError) as err:
        buscar_cnpj(CNPJ_OK, fetch_json=_fetch(erro))
    assert (err.value.code, err.value.status) == ("nao_encontrado", 404)


@pytest.mark.parametrize(
    "falha",
    [
        TimeoutError("timed out"),
        urllib.error.URLError("sem rede"),
        urllib.error.HTTPError("https://x.invalid", 500, "Erro", {}, None),
        json.JSONDecodeError("invalido", "<html>", 0),
    ],
)
def test_falhas_de_rede_viram_erro_de_dominio_sem_vazar_detalhe(falha, caplog):
    with pytest.raises(BuscaCadastralError) as err:
        buscar_cnpj(CNPJ_OK, fetch_json=_fetch(falha))
    assert (err.value.code, err.value.status) == ("servico_indisponivel", 502)
    assert "<html>" not in err.value.message
    assert CNPJ_OK not in caplog.text  # log mascarado
    assert "1122**********" in caplog.text


def test_resposta_que_nao_e_objeto_e_invalida():
    with pytest.raises(BuscaCadastralError) as err:
        buscar_cep(CEP_OK, fetch_json=_fetch(["lista"]))
    assert err.value.code == "resposta_invalida"


def test_buscar_cep_invalido_nao_chama_rede():
    fetch = _fetch(RESP_CEP)
    with pytest.raises(BuscaCadastralError) as err:
        buscar_cep("0100-100", fetch_json=fetch)
    assert (err.value.code, err.value.status) == ("cep_invalido", 400)
    assert fetch.chamadas == []


def test_buscar_cep_normaliza():
    fetch = _fetch(RESP_CEP)
    assert buscar_cep("01001-000", fetch_json=fetch) == {
        "cep": CEP_OK,
        "endereco": "Praça Teste, lado ímpar, Sé",
        "cidade": "São Paulo",
        "estado": "SP",
    }
    assert fetch.chamadas == [f"https://viacep.com.br/ws/{CEP_OK}/json/"]


def test_buscar_cep_inexistente():
    with pytest.raises(BuscaCadastralError) as err:
        buscar_cep(CEP_OK, fetch_json=_fetch({"erro": True}))
    assert (err.value.code, err.value.status) == ("cep_nao_encontrado", 404)


def test_fetch_padrao_usa_urllib_com_timeout(monkeypatch):
    capturado = {}

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def urlopen(req, timeout):
        capturado.update(url=req.full_url, timeout=timeout, headers=dict(req.header_items()))
        return Resp(json.dumps(RESP_CEP).encode("utf-8"))

    monkeypatch.setattr(svc.urllib.request, "urlopen", urlopen)
    assert buscar_cep(CEP_OK)["cidade"] == "São Paulo"
    assert capturado["url"] == f"https://viacep.com.br/ws/{CEP_OK}/json/"
    assert capturado["timeout"] == svc.TIMEOUT_SEGUNDOS
    # Nenhum cookie/token/credencial sai do servidor.
    assert {k.lower() for k in capturado["headers"]} <= {"user-agent", "accept"}


def test_resposta_acima_do_limite_vira_erro_502(monkeypatch):
    """SA-12: o corpo do provedor e lido com limite; excesso vira erro de dominio."""

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    grande = json.dumps({**RESP_CEP, "pad": "x" * svc.MAX_RESPOSTA_BYTES}).encode("utf-8")
    monkeypatch.setattr(svc.urllib.request, "urlopen", lambda req, timeout: Resp(grande))
    with pytest.raises(BuscaCadastralError) as err:
        buscar_cep(CEP_OK)
    assert (err.value.code, err.value.status) == ("servico_indisponivel", 502)


# ---------------------------------------------------------------- rotas


def _app(tmp_path, monkeypatch, *, rate=None, online=True, usuario_sem_config=False):
    from app import create_app
    from modelos.usuarios_model import add_usuario, replace_permissions
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    if rate:
        monkeypatch.setenv("FOLHA_PONTO_BUSCA_CADASTRAL_RATE", rate)
    set_db_path_for_testing(str(tmp_path / "busca.db"))
    init_db()
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        sign_user(conn, int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0]))
        conn.commit()
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})
    app.config["ENABLE_ONLINE_FEATURES"] = online
    usuario, senha = "admin", os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"]
    if usuario_sem_config:
        usuario, senha = "sem.config", os.environ["FOLHA_PONTO_SENHA_TESTE"]
        with app.app_context():
            add_usuario(usuario, senha, "padrao", None)
            replace_permissions(usuario, ["ponto.view"])
            with get_conn() as conn:
                uid = conn.execute("SELECT id FROM usuarios WHERE username=?", (usuario,)).fetchone()[0]
                conn.execute("UPDATE usuarios SET must_change_password=0 WHERE id=?", (uid,))
                sign_user(conn, int(uid))
                conn.commit()
    cliente = app.test_client()
    return app, cliente, (usuario, senha)


def _login(cliente, credenciais):
    usuario, senha = credenciais
    r = cliente.post("/login", data={"username": usuario, "password": senha})
    assert r.status_code in (200, 302)


def test_rotas_sucesso_cnpj_e_cep(tmp_path, monkeypatch):
    _, cliente, cred = _app(tmp_path, monkeypatch)
    _login(cliente, cred)
    respostas = {"brasilapi": RESP_CNPJ, "viacep": RESP_CEP}
    urls = []

    def fake(url):
        urls.append(url)
        return respostas["brasilapi" if "brasilapi" in url else "viacep"]

    monkeypatch.setattr(svc, "_fetch_json_urllib", fake)

    r = cliente.post("/api/v1/configuracao/busca-cnpj", json={"cnpj": "11.222.333/0001-81"})
    assert r.status_code == 200
    corpo = r.get_json()
    assert corpo["ok"] is True and corpo["data"]["nome"] == "EMPRESA SINTETICA LTDA"

    r = cliente.post("/api/v1/configuracao/busca-cep", json={"cep": "01001-000"})
    assert r.status_code == 200
    assert r.get_json()["data"]["cidade"] == "São Paulo"
    assert len(urls) == 2


def test_rota_erro_de_dominio_formato_padrao(tmp_path, monkeypatch):
    _, cliente, cred = _app(tmp_path, monkeypatch)
    _login(cliente, cred)
    monkeypatch.setattr(svc, "_fetch_json_urllib", _fetch({"erro": True}))

    r = cliente.post("/api/v1/configuracao/busca-cnpj", json={"cnpj": "123"})
    assert r.status_code == 400
    assert r.get_json()["error"]["code"] == "cnpj_invalido"

    r = cliente.post("/api/v1/configuracao/busca-cep", json={})
    assert r.status_code == 400

    r = cliente.post("/api/v1/configuracao/busca-cep", json={"cep": CEP_OK})
    assert r.status_code == 404
    assert r.get_json()["ok"] is False


def test_rota_erro_inesperado_vira_erro_padrao_502(tmp_path, monkeypatch):
    _, cliente, cred = _app(tmp_path, monkeypatch)
    _login(cliente, cred)
    def _quebra(*_a, **_k):
        raise RuntimeError("falha interna simulada")
    trocar_nas_partes(monkeypatch, "rotas.config_rotas", "buscar_cnpj", _quebra)
    r = cliente.post("/api/v1/configuracao/busca-cnpj", json={"cnpj": CNPJ_OK})
    assert r.status_code == 502
    assert r.get_json()["error"]["code"] == "servico_indisponivel"
    assert "falha interna" not in r.get_data(as_text=True)


def test_rota_flag_desligada_nao_chama_rede(tmp_path, monkeypatch):
    _, cliente, cred = _app(tmp_path, monkeypatch, online=False)
    _login(cliente, cred)
    fetch = _fetch(RESP_CNPJ)
    monkeypatch.setattr(svc, "_fetch_json_urllib", fetch)

    for url, corpo in (("busca-cnpj", {"cnpj": CNPJ_OK}), ("busca-cep", {"cep": CEP_OK})):
        r = cliente.post(f"/api/v1/configuracao/{url}", json=corpo)
        assert r.status_code == 503
        assert r.get_json()["error"]["code"] == "online_desativado"
    assert fetch.chamadas == []


def test_rota_sem_login(tmp_path, monkeypatch):
    _, cliente, _cred = _app(tmp_path, monkeypatch)
    r = cliente.post("/api/v1/configuracao/busca-cnpj", json={"cnpj": CNPJ_OK})
    assert r.status_code in (302, 401)


def test_rota_sem_permissao_config(tmp_path, monkeypatch):
    _, cliente, cred = _app(tmp_path, monkeypatch, usuario_sem_config=True)
    _login(cliente, cred)
    fetch = _fetch(RESP_CNPJ)
    monkeypatch.setattr(svc, "_fetch_json_urllib", fetch)
    r = cliente.post("/api/v1/configuracao/busca-cnpj", json={"cnpj": CNPJ_OK})
    assert r.status_code == 403
    assert fetch.chamadas == []


def test_rota_rate_limit(tmp_path, monkeypatch):
    _, cliente, cred = _app(tmp_path, monkeypatch, rate="2 per minute")
    _login(cliente, cred)
    monkeypatch.setattr(svc, "_fetch_json_urllib", _fetch(RESP_CEP))
    codigos = [cliente.post("/api/v1/configuracao/busca-cep", json={"cep": CEP_OK}).status_code for _ in range(3)]
    assert codigos == [200, 200, 429]
