"""Cadastro cifrado, etapas ate o pagamento, telas, permissoes e portal da folha."""

from __future__ import annotations

import csv
import io
import json
import os
import re
from datetime import date

import pytest

from modelos.usuarios_model import add_usuario, replace_access_policy
from nucleo.database import get_conn, set_current_session
from nucleo.security_integrity import sign_user
from rotas.folha import calculos as rotas_calculos
from rotas.folha import portal as rotas_portal
from servicos import privacidade_service
from servicos.folha import cadastro, configuracao, documentos, registro, rescisao, tabelas
from servicos.folha.comum import Bloqueio
from tests import _folha as apoio
from tests._folha import (
    cancelar,
    clt,
    folha_db,  # noqa: F401
    gravar,
    lancar,
    marcar_ferias,
    opcoes,
)

pytestmark = pytest.mark.usefixtures("folha_db")

IRRF_NOVA = {
    "tipo": "irrf", "inicio": "2028-01", "fonte": "Lei sintetica",
    **{f"limite_{n}": str(n * 1000) for n in range(1, 5)}, **{f"aliquota_{n}": str(n * 5) for n in range(1, 6)},
    **{f"deducao_{n}": str(n * 10) for n in range(2, 6)}, "dependente": "190", "simplificado": "600",
    "reducao_ate": "5000", "reducao_maximo": "300", "reducao_limite": "7000", "reducao_constante": "900",
    "fator": "0,13",
}


def _linha(tabela, registro_id=1):
    with get_conn() as conn:
        return dict(conn.execute(f"SELECT * FROM {tabela} WHERE rowid=?", (registro_id,)).fetchone())


def _tudo_conferido(*tipos):
    configuracao.ligar(True, usuario="u")
    for tipo in tipos or configuracao.TIPOS:
        configuracao.aprovar_tipo(tipo, {"observacao": "casos sinteticos"}, usuario="contador")
    for tabela in tabelas.listar():
        if not tabela["conferido_em"]:
            tabelas.conferir(tabela["id"], usuario="contador")


def _avancar(calculo_id, acao, ator=None, **dados):
    return registro.avancar(calculo_id, acao, dados, usuario="u", ator_id=ator)


# --- Cadastro -----------------------------------------------------------------


def test_dados_de_pessoas_ficam_cifrados_no_banco():
    fid = clt(salario="3000,00", matricula="M-77")
    cadastro.salvar_dependente(fid, {"nome": "Filha Ficticia", "nascimento": "2020-01-01", "inicio": "2026-01",
                                     "irrf": "1"}, usuario="u")
    lancar(fid, "5220", "150")
    calculo = gravar(fid, "mensal", "2026-01")
    cifrados = [
        _linha("folha_fichas", fid)["dados"], _linha("folha_salarios")["valor"],
        _linha("folha_dependentes")["dados"], _linha("folha_lancamentos")["dados"],
        _linha("folha_calculos", calculo)["resultado"], _linha("folha_calculos", calculo)["parametros"],
    ]
    assert all(valor.startswith("enc:v1:") for valor in cifrados)
    with get_conn() as conn:
        auditoria = " ".join(str(tuple(linha)) for linha in conn.execute("SELECT * FROM auditoria_log"))
    assert "Filha" not in auditoria and "3000" not in auditoria


@pytest.mark.parametrize("campos,erro", [
    ({"clt": ""}, "contrato CLT"), ({"categoria": "999"}, "categoria"), ({"insalubridade": "15"}, "insalubridade"),
    ({"cbo": "123"}, "CBO"), ({"periculosidade": "1", "insalubridade": "10"}, "as duas"),
])
def test_ficha_invalida(campos, erro):
    with pytest.raises(ValueError, match=erro):
        clt(**campos)


def test_salario_e_dependente_invalidos():
    fid = clt()
    with pytest.raises(ValueError, match="dia 1º"):
        cadastro.registrar_salario(fid, {"vigencia": "2026-05-15", "valor": "1", "motivo": "teste"}, usuario="u")
    base = {"nome": "Filho Ficticio", "inicio": "2026-01"}
    with pytest.raises(ValueError, match="futuro"):
        cadastro.salvar_dependente(fid, {**base, "nascimento": "2999-01-01", "irrf": "1"}, usuario="u")
    with pytest.raises(ValueError, match="Marque"):
        cadastro.salvar_dependente(fid, {**base, "nascimento": "2020-01-01"}, usuario="u")
    pj = apoio.pessoa(cnpj="11.444.777/0001-61")
    with pytest.raises(ValueError, match="só para funcionário CLT"):
        lancar(pj, "5220", "10")


def test_encerrar_e_cancelar_registros():
    fid = clt()
    cadastro.salvar_dependente(fid, {"nome": "Filho Ficticio", "nascimento": "2020-01-01", "inicio": "2026-02",
                                     "irrf": "1"}, usuario="u")
    with pytest.raises(ValueError, match="igual ou depois"):
        cadastro.encerrar_dependente(1, {"fim": "2026-01"}, usuario="u")
    cadastro.encerrar_dependente(1, {"fim": "2026-03"}, usuario="u")
    lista = cadastro.dependentes(fid)
    assert [cadastro.contar_dependentes(lista, m)[0] for m in ("2026-01", "2026-03", "2026-04")] == [0, 1, 0]
    with pytest.raises(ValueError, match="não encontrado"):
        cadastro.encerrar_dependente(9, {"fim": "2026-03"}, usuario="u")
    lancar(fid, "5220", "10", repete="1")
    cadastro.encerrar_lancamento(1, {"fim": "2026-02"}, usuario="u")
    assert [len(cadastro.lancamentos_do_mes(fid, m)) for m in ("2026-02", "2026-03")] == [1, 0]
    cadastro.cancelar_lancamento(1, usuario="u")
    assert cadastro.lancamentos_do_mes(fid, "2026-02") == []
    with pytest.raises(ValueError, match="já cancelado"):
        cadastro.cancelar_lancamento(1, usuario="u")


def test_tipo_do_vale_precisa_combinar():
    fid = clt()
    numero = apoio.vale(fid, "2026-05-10", 100)
    pedido = {"mes": "2026-05", "origem": "vale", "origem_id": numero}
    with pytest.raises(ValueError, match="tipo de verba"):
        cadastro.classificar(fid, {**pedido, "verba": "1300"}, usuario="u")  # vale nao pode virar valor a receber
    with pytest.raises(ValueError, match="não encontrado"):
        cadastro.classificar(fid, {**pedido, "mes": "2026-06", "verba": "5210"}, usuario="u")


# --- Tabelas e configuracao ---------------------------------------------------


def test_tabelas_novas():
    inss = {"tipo": "inss", "inicio": "2027-01", "fim": "2027-12", "fonte": "Portaria sintetica",
            **{f"limite_{n}": str(n * 1000) for n in range(1, 5)}, **{f"aliquota_{n}": "10" for n in range(1, 5)}}
    novo = tabelas.cadastrar(inss, usuario="u")
    assert tabelas.vigente("inss", "2027-03")["id"] == novo
    tabelas.cadastrar(IRRF_NOVA, usuario="u")
    assert tabelas.vigente("irrf", "2028-02")["dados"]["reducao"]["fator"] == "0.13"
    assert tabelas.vigente("irrf", "2027-12")["dados"]["dependente"] == "189.59"
    for tipo, campos in (("salario_minimo", {"valor": "1800"}), ("salario_familia", {"cota": "70", "limite": "2000"})):
        tabelas.cadastrar({"tipo": tipo, "inicio": "2028-01", "fim": "2028-12", "fonte": "Lei sintetica", **campos},
                          usuario="u")
    tabelas.conferir(novo, usuario="u")
    with pytest.raises(ValueError, match="já conferida"):
        tabelas.conferir(novo, usuario="u")


@pytest.mark.parametrize("troca,erro", [
    ({"tipo": "outra"}, "tipo da tabela"), ({"fim": "2027-01"}, "depois do início"),
    ({"tipo": "inss"}, "último mês"), ({"limite_2": "500"}, "crescentes"), ({"aliquota_1": "x"}, "percentual"),
    ({"aliquota_1": "101"}, "de 0 a 100"), ({"fator": "x"}, "inválido"), ({"fator": "2"}, "entre 0 e 1"),
])
def test_tabela_invalida(troca, erro):
    with pytest.raises(ValueError, match=erro):
        tabelas.cadastrar({**IRRF_NOVA, **troca}, usuario="u")


def test_mudar_regra_derruba_aprovacoes():
    assert not configuracao.ativa()
    configuracao.aprovar_tipo("ferias", {"observacao": "casos sinteticos"}, usuario="u")
    assert configuracao.salvar_opcoes(configuracao.carregar()["opcoes"], usuario="u") is False
    assert "ferias" in configuracao.carregar()["aprovados"]
    opcoes(sabado="100")
    assert configuracao.carregar()["aprovados"] == {}
    with pytest.raises(ValueError, match="escolha uma opção"):
        opcoes(sabado="75")
    with pytest.raises(ValueError, match="inválido"):
        configuracao.aprovar_tipo("outro", {}, usuario="u")
    with pytest.raises(ValueError, match="não está aprovado"):
        configuracao.retirar_aprovacao("ferias", usuario="u")


# --- Etapas do calculo --------------------------------------------------------


def test_do_calculo_ao_pagamento(monkeypatch):
    fid = clt()
    calculo = gravar(fid, "mensal", "2026-05")
    faltas = registro.pendencias_para_aprovar(registro.abrir(calculo))
    assert any("contador" in f for f in faltas) and any("conferir a tabela" in f for f in faltas)
    assert any("não foi finalizado" in f for f in faltas)
    with pytest.raises(Bloqueio):
        _avancar(calculo, "aprovar")
    _tudo_conferido()
    monkeypatch.setattr(registro, "periodo_esta_fechado", lambda _mes, _ano: True)
    with pytest.raises(PermissionError):
        _avancar(calculo, "aprovar", ator=fid)
    assert _avancar(calculo, "aprovar")["status"] == "aprovado"
    with pytest.raises(ValueError, match="futuro"):
        _avancar(calculo, "pagar", pago_em="2999-01-01")
    with pytest.raises(Bloqueio, match="mudou de mês"):
        _avancar(calculo, "pagar", pago_em="2026-07-01")
    assert _avancar(calculo, "pagar")["status"] == "pago"
    with pytest.raises(ValueError, match="não vale"):
        _avancar(calculo, "cancelar", motivo="tarde demais")

    pedido = {"funcionario_id": fid, "tipo": "mensal", "referencia": "2026-05"}
    with pytest.raises(ValueError, match="motivo"):
        registro.gravar(pedido, usuario="u", ator_id=None)
    novo = registro.gravar({**pedido, "motivo": "hora esquecida"}, usuario="u", ator_id=None)
    assert novo["versao"] == 2 and "já foi paga" in novo["avisos"][0]
    assert registro.abrir(calculo)["status"] == "substituido"
    assert registro.abrir(novo["id"])["motivo"] == "hora esquecida"


def test_mudanca_depois_de_gravar_aparece():
    fid = clt()
    calculo = registro.abrir(gravar(fid, "mensal", "2026-05"))
    assert not registro.mudou(calculo)
    lancar(fid, "1200", "100", inicio="2026-05")
    assert registro.mudou(calculo)
    assert any("Grave de novo" in f for f in registro.pendencias_para_aprovar(calculo))


def test_pedidos_invalidos():
    fid, outro = clt(), clt()
    with pytest.raises(ValueError, match="Tipo de cálculo"):
        gravar(fid, "outro", "2026")
    with pytest.raises(PermissionError, match="Outra pessoa"):
        registro.gravar({"funcionario_id": fid, "tipo": "mensal", "referencia": "2026-05"}, usuario="u", ator_id=fid)
    numero = marcar_ferias(fid, "2025-01-10", "2026-05-04", 30)
    with pytest.raises(ValueError, match="outra pessoa"):
        gravar(outro, "ferias", str(numero))
    with pytest.raises(ValueError, match="não encontrado"):
        registro.abrir(99)
    lancar(fid, "5270", "9999", inicio="2026-01")
    with pytest.raises(Bloqueio, match="passam dos valores"):
        gravar(fid, "mensal", "2026-01")


def test_painel_e_gravacao_do_mes():
    pronta, pendente = clt(nome="Ana Ficticia"), clt(nome="Bia Ficticia", salario="")
    clt(nome="Caio Ficticio", admissao="2026-06-01")
    saiu = clt(nome="Davi Ficticio")
    apoio.sql("UPDATE funcionarios SET status='Inativo', ativo=0 WHERE id=?", saiu)
    itens = registro.painel("2026-05")
    assert {i["funcionario_id"] for i in itens} == {pronta, pendente}
    totais = registro.totais(itens)
    assert (totais["pessoas"], totais["pendentes"], str(totais["fgts"])) == (1, 1, "240.00")
    feito = registro.gravar_todos("2026-05", {}, usuario="u", ator_id=None)
    assert feito["feitos"] == ["Ana Ficticia"] and "Bia Ficticia" in feito["pendentes"][0]
    assert registro.gravar_todos("2026-05", {}, usuario="u", ator_id=None)["feitos"] == []
    apoio.sql("UPDATE folha_calculos SET status='aprovado'")
    lancar(pronta, "1200", "100", inicio="2026-05")
    assert "já aprovada" in registro.gravar_todos("2026-05", {}, usuario="u", ator_id=None)["pendentes"][0]


# --- Documentos ---------------------------------------------------------------


def test_holerite_e_planilha():
    fid = clt(nome="=Ana & Ficticia")
    numero = marcar_ferias(fid, "2025-01-10", "2026-05-04", 30)
    parametros = rescisao.ler_parametros({
        "saida": "2026-07-10", "motivo_saida": "sem_justa_causa", "aviso": "trabalhado", "saldo_fgts": "1000",
    })
    ids = [gravar(fid, "ferias", str(numero)), gravar(fid, "rescisao", "saida", **parametros)]
    for calculo_id in ids:
        assert documentos.holerite_pdf(registro.abrir(calculo_id)).startswith(b"%PDF")
    calculo = registro.abrir(ids[0])
    assert documentos.titulo(calculo).startswith("Demonstrativo")
    pago = {**calculo, "status": "pago", "pago_em": "2026-05-02"}
    assert documentos.titulo(pago).startswith("Recibo")
    assert documentos.holerite_pdf(pago).startswith(b"%PDF")
    texto = documentos.planilha_do_contador(registro.do_mes("2026-05")).decode("utf-8-sig")
    linhas = list(csv.reader(io.StringIO(texto), delimiter=";"))
    assert linhas[1][5] == "'=Ana & Ficticia"  # nao vira formula
    assert linhas[1][9] == "3000,00"
    assert linhas[-2][7] == "Líquido"


# --- LGPD ---------------------------------------------------------------------


def test_copia_dos_dados_e_guarda():
    fid = clt()
    cadastro.salvar_dependente(fid, {"nome": "Filho Ficticio", "nascimento": "2020-01-01", "inicio": "2026-01",
                                     "irrf": "1"}, usuario="u")
    lancar(fid, "5220", "150")
    with get_conn() as conn:
        privacidade_service.exigir_exclusao_permitida(conn, fid)
    gravar(fid, "mensal", "2026-05")
    folha = privacidade_service.copia_dos_dados(fid)["folha"]
    assert folha["dependentes"][0]["nome"] == "Filho Ficticio"
    assert folha["salarios"][0]["valor"] == "3000.00"
    assert folha["lancamentos"][0]["valor"] == "150.00"
    assert folha["calculos"][0]["situacao"] == "conferencia"
    json.dumps(folha)
    with get_conn() as conn, pytest.raises(ValueError, match="inativar"):
        privacidade_service.exigir_exclusao_permitida(conn, fid)


# --- Telas, permissao e portal ------------------------------------------------


def _cliente(app, nome, fid=None, permissoes=(), escopo=("global", "*")):
    senha = os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD" if nome == "admin" else "FOLHA_PONTO_SENHA_TESTE"]
    set_current_session("admin", "admin", None)
    if nome != "admin":
        add_usuario(nome, senha, "padrao", fid)
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username=?", (nome,))
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username=?", (nome,)).fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    if permissoes:
        replace_access_policy(uid, list(permissoes), profile_key="custom",
                              scopes=[{"tipo": escopo[0], "valor": escopo[1]}])
    cliente = app.test_client()
    pagina = cliente.get("/login").get_data(as_text=True)
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', pagina).group(1)
    cliente.post("/login", data={"username": nome, "password": senha, "csrf_token": csrf})
    pagina = cliente.get("/", follow_redirects=True).get_data(as_text=True)
    token = re.search(r'name="csrf-token" content="([^"]+)"', pagina)
    cliente.environ_base["HTTP_X_CSRFTOKEN"] = token.group(1) if token else csrf
    return cliente


def _html(resposta, status=200):
    assert resposta.status_code == status, resposta.get_data(as_text=True)[:2000]
    return resposta.get_data(as_text=True)


def test_modulo_desligado_por_padrao(app):
    admin = _cliente(app, "admin")
    assert "desligada" in _html(admin.get("/folha", follow_redirects=True))
    assert "está desligada" in _html(admin.get("/folha/planilha.csv?mes=2026-05"), 403)
    assert admin.post("/api/v1/folha/mes", json={"mes": "2026-05"}).status_code == 403
    assert "Folha ligada" in admin.post("/api/v1/folha/configuracao/ligar", json={}).get_json()["message"]
    assert "Funcionários em" in _html(admin.get("/folha"))
    assert "desligada" in admin.post("/api/v1/folha/configuracao/desligar", json={}).get_json()["message"]


def test_telas_da_folha(app, monkeypatch):
    configuracao.ligar(True, usuario="u")
    fid = apoio.pessoa(nome="Ana Ficticia")
    apoio.feriado("2026-05-01")
    vale = apoio.vale(fid, "2026-05-10", 100)
    numero = marcar_ferias(fid, "2025-01-10", "2026-08-03", 20, abono=10)
    admin = _cliente(app, "admin")

    def post(url, status=200, **dados):
        resposta = admin.post(f"/api/v1/folha/{url}", json=dados)
        assert resposta.status_code == status, resposta.get_data(as_text=True)
        return resposta.get_json()

    ficha = f"/folha/funcionario/{fid}?mes=2026-05"
    pagina = _html(admin.get(ficha))
    assert "Nenhum salário informado" in pagina and "Nenhum cálculo gravado" in pagina
    pessoa = f"funcionarios/{fid}"
    post(f"{pessoa}/ficha", clt="1", categoria="101", insalubridade="0", vt_custo="300")
    post(f"{pessoa}/salario", vigencia="2025-01-10", valor="3.000,00", motivo="admissao")
    post(f"{pessoa}/dependente", nome="Filho Ficticio", nascimento="2020-01-01", inicio="2026-01", irrf="1",
         salario_familia="1")
    post(f"{pessoa}/lancamento", verba="5220", valor="50", inicio="2026-01", descricao="plano sintetico", repete="1")
    post(f"{pessoa}/lancamento", verba="1300", valor="50", inicio="2026-01", descricao="lancamento errado")
    post(f"{pessoa}/classificar", mes="2026-05", origem="vale", origem_id=vale, verba="5210")
    post(f"{pessoa}/outra", 400)
    pagina = _html(admin.get(ficha))
    assert "Filho Ficticio" in pagina and "plano sintetico" in pagina and "03/08/2026 a 22/08/2026" in pagina
    post("lancamentos/1/encerrar", fim="2026-06")
    post("lancamentos/2/cancelar")
    post("lancamentos/2/outra", 400)
    post("dependentes/1/encerrar", fim="2026-12")
    assert "até 06/2026" in _html(admin.get(ficha))

    form = {"tipo": "mensal", "funcionario_id": fid, "referencia": "2026-05"}
    pagina = _html(admin.post("/folha/simular", data=form))
    assert "Gravar este cálculo" in pagina and "Ver como foi calculado" in pagina and "2.421,40" in pagina
    assert "Falta a tabela" in _html(admin.post("/folha/simular", data={**form, "referencia": "2027-02"}))
    assert "Tipo de cálculo inválido" in _html(admin.post("/folha/simular", data={"tipo": "x"}), 400)
    saida = {"tipo": "rescisao", "funcionario_id": fid, "saida": "2026-12-30", "motivo_saida": "sem_justa_causa",
             "aviso": "indenizado", "saldo_fgts": "1000"}
    assert "Estimativa da multa" in _html(admin.post("/folha/simular", data=saida))
    assert "Férias" in _html(admin.post("/folha/simular", data={**form, "tipo": "ferias", "referencia": numero}))

    assert post("calculos", **form)["message"] == "Cálculo gravado, versão 1."
    atrasado = post("calculos", **{**form, "referencia": "2026-04", "data_pagamento": "2026-05-30"})
    assert "Atenção:" in atrasado["message"]
    assert "1 cálculo" in post("mes", mes="2026-06")["message"]
    pagina = _html(admin.get("/folha/calculos/1"))
    assert "Antes de liberar" in pagina and "Cancelar cálculo" in pagina
    assert admin.get("/folha/calculos/99").status_code == 400
    pdf = admin.get("/folha/calculos/1/holerite.pdf")
    assert pdf.data.startswith(b"%PDF") and "no-store" in pdf.headers["Cache-Control"]
    assert "Ana Ficticia" in admin.get("/folha/planilha.csv?mes=2026-05").get_data(as_text=True)

    for tabela in tabelas.listar():
        post(f"tabelas/{tabela['id']}/conferir")
    post("tabelas", tipo="salario_minimo", inicio="2028-01", fim="2028-12", valor="1800", fonte="Lei sintetica")
    regras = configuracao.carregar()["opcoes"]
    assert post("configuracao/regras", **regras)["message"] == "Regras salvas."
    assert "refeitas" in post("configuracao/regras", **{**regras, "sabado": "100"})["message"]
    post("configuracao/aprovar", tipo="mensal", observacao="casos sinteticos")
    post("configuracao/aprovar", tipo="ferias", observacao="casos sinteticos")
    post("configuracao/reprovar", tipo="ferias")
    post("configuracao/outra", 400)
    pagina = _html(admin.get("/folha/configuracao"))
    assert "Aprovado por admin" in pagina and "Conferida por admin" in pagina and "Cadastrar INSS" in pagina

    lancar(fid, "1200", "10", inicio="2026-05")
    clt(nome="Bia Ficticia", salario="")
    pagina = _html(admin.get("/folha?mes=2026-05"))
    assert "Algum dado mudou" in pagina and "Informe na ficha" in pagina
    assert "Atenção: 1 pessoa(s)" in post("mes", mes="2026-05")["message"]
    calculo = next(c["id"] for c in registro.do_funcionario(fid) if (c["competencia"], c["status"])
                   == ("2026-05", "conferencia"))
    monkeypatch.setattr(registro, "periodo_esta_fechado", lambda _mes, _ano: True)
    assert "Liberar ao funcionário" in _html(admin.get(f"/folha/calculos/{calculo}"))
    post(f"calculos/{calculo}/aprovar")
    with get_conn() as conn:
        aviso = dict(conn.execute("SELECT * FROM notificacoes_portal WHERE tipo='holerite'").fetchone())
    assert aviso["url"] == "/app/funcionario/holerites" and "R$" not in aviso["corpo"]
    assert "Já foi pago" in _html(admin.get(f"/folha/calculos/{calculo}"))
    post(f"calculos/{calculo}/pagar", pago_em="2026-06-05")
    assert "Pago em 05/06/2026" in _html(admin.get(f"/folha/calculos/{calculo}"))
    assert "Estimativa sem INSS" in _html(admin.get(f"/relatorio/imprimir/{fid}/5/2026"))


def test_falha_no_aviso_nao_desfaz(app, monkeypatch):
    fid = clt()
    _tudo_conferido()
    calculo = gravar(fid, "decimo1", "2026")

    def quebra(*_args, **_kwargs):
        raise RuntimeError("push fora do ar")

    monkeypatch.setattr(rotas_calculos, "notify_funcionario", quebra)
    admin = _cliente(app, "admin")
    assert admin.post(f"/api/v1/folha/calculos/{calculo}/aprovar", json={}).status_code == 200


def test_contador_confere_mas_nao_mexe_no_cadastro(app):
    configuracao.ligar(True, usuario="u")
    fid = clt()
    calculo = gravar(fid, "mensal", "2026-05")
    contador = _cliente(app, "contador", permissoes=["folha.approve"])
    pagina = _html(contador.get("/folha?mes=2026-05"))
    assert "Ver cálculo" in pagina and "Abrir ficha" not in pagina
    assert "Cancelar cálculo" not in _html(contador.get(f"/folha/calculos/{calculo}"))
    assert contador.get(f"/folha/funcionario/{fid}").status_code == 403
    assert contador.post(f"/api/v1/folha/calculos/{calculo}/cancelar", json={}).status_code == 403
    assert contador.post("/api/v1/folha/configuracao/aprovar",
                         json={"tipo": "mensal", "observacao": "conferi dois meses"}).status_code == 200
    gestor = _cliente(app, "gestor", permissoes=["folha.manage"])
    assert "Em conferência" in _html(gestor.get("/folha/configuracao"))
    assert gestor.post("/api/v1/folha/configuracao/desligar", json={}).status_code == 403
    rh = _cliente(app, "rh", permissoes=["funcionarios.manage", "relatorios.view"])
    for url in ("/folha", "/folha/configuracao", f"/folha/funcionario/{fid}", f"/folha/calculos/{calculo}"):
        assert rh.get(url).status_code == 403


def test_portal_mostra_so_o_que_foi_liberado(app, monkeypatch):
    fid, outro = clt(nome="Ana Ficticia"), clt(nome="Bia Ficticia")
    _tudo_conferido()
    meu, dela = gravar(fid, "decimo1", "2026"), gravar(outro, "decimo1", "2026")
    ana = _cliente(app, "ana.portal", fid)
    assert "Meus demonstrativos" in _html(ana.get("/app/funcionario/rh"))
    assert "Nenhum demonstrativo liberado" in _html(ana.get("/app/funcionario/holerites"))
    assert ana.get(f"/app/funcionario/holerites/{meu}.pdf").status_code == 403
    set_current_session("admin", "admin", None)
    _avancar(meu, "aprovar")
    _avancar(dela, "aprovar")
    assert "13º, primeira parcela" in _html(ana.get("/app/funcionario/holerites"))
    assert ana.get(f"/app/funcionario/holerites/{meu}.pdf").data.startswith(b"%PDF")
    assert ana.get(f"/app/funcionario/holerites/{dela}.pdf").status_code == 403
    assert ana.post(f"/api/v1/folha/calculos/{meu}/cancelar", json={}).status_code == 403
    assert ana.get("/folha").status_code in (302, 403)
    monkeypatch.setattr(rotas_portal, "_build_funcionario_app_context", lambda _fid: None)
    assert ana.get("/app/funcionario/holerites").status_code == 403


def test_gestor_nao_ve_quem_esta_fora_do_seu_setor(app):
    configuracao.ligar(True, usuario="u")
    fid = clt()
    apoio.sql("UPDATE funcionarios SET departamento='Loja' WHERE id=?", apoio.pessoa())
    calculo = gravar(fid, "mensal", "2026-05")
    gestor = _cliente(app, "gestor.loja", permissoes=["folha.manage"], escopo=("setor", "Loja"))
    assert gestor.get(f"/folha/calculos/{calculo}").status_code == 403
    assert gestor.post(f"/api/v1/folha/funcionarios/{fid}/salario",
                       json={"vigencia": "2026-01-01", "valor": "1", "motivo": "teste"}).status_code == 403


def test_cancelado_some_do_vigente():
    fid = clt()
    calculo = gravar(fid, "mensal", "2026-05")
    cancelar(calculo)
    assert registro.do_mes("2026-05") == []
    assert registro.do_funcionario(fid)[0]["status"] == "cancelado"
    assert date.fromisoformat(registro.abrir(calculo)["data_pagamento"]) == date(2026, 6, 5)
