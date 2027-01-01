"""Contas da folha CLT: INSS, imposto de renda, mes, 13º, ferias e rescisao. Dados sinteticos."""

from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import pytest

from nucleo.field_crypto import encrypt_decimal
from servicos.folha import (
    cadastro,
    comum,
    configuracao,
    contexto,
    decimo,
    ferias,
    legal,
    mensal,
    registro,
    rescisao,
    tabelas,
)
from servicos.folha.comum import Bloqueio
from tests import _folha as apoio
from tests._folha import (
    cancelar,
    clt,
    dia,
    folha_db,  # noqa: F401
    gravar,
    lancar,
    marcar_ferias,
    opcoes,
    verba,
)

pytestmark = pytest.mark.usefixtures("folha_db")


# --- Leis: valores conferidos com os exemplos publicados pela Receita ---------


@pytest.mark.parametrize("base,esperado", [
    ("0", "0.00"), ("1621.00", "121.58"), ("3000.00", "248.60"), ("3250.01", "278.60"),
    ("6000.00", "641.51"), ("8475.55", "988.09"), ("20000.00", "988.09"),
])
def test_inss_por_faixa_e_teto(base, esperado):
    assert legal.inss(D(base), tabelas.vigente("inss", "2026-12")["dados"]) == D(esperado)


@pytest.mark.parametrize("rendimento,inss,esperado", [
    ("3036.00", "0", "0.00"), ("4000.00", "0", "0.00"), ("5000.00", "0", "0.00"),
    ("6000.00", "649.60", "382.88"), ("7607.20", "0", "1016.27"), ("6000.00", "641.51", "385.10"),
])
def test_imposto_de_renda_com_os_exemplos_da_receita(rendimento, inss, esperado):
    imposto, texto = legal.irrf(
        D(rendimento), contribuicao=D(inss), dependentes=0, pensao=D(0),
        tabela=tabelas.vigente("irrf", "2026-12")["dados"],
    )
    assert imposto == D(esperado)
    assert "base" in texto


def test_dependentes_e_pensao_reduzem_a_base():
    tabela = tabelas.vigente("irrf", "2027-01")["dados"]
    imposto, texto = legal.irrf(D("9000"), contribuicao=D("988.09"), dependentes=2, pensao=D("500"), tabela=tabela)
    # 9000 - 988,09 - 379,18 - 500 = 7132,73 x 27,5% - 908,73; acima de 7.350 nao ha reducao.
    assert imposto == D("1052.77")
    assert "INSS, dependentes e pensão" in texto


def test_salario_familia_tem_limite():
    tabela = tabelas.vigente("salario_familia", "2026-05")["dados"]
    assert legal.salario_familia(D("1980.38"), 2, D(1), tabela) == D("135.08")
    assert legal.salario_familia(D("1980.39"), 2, D(1), tabela) == 0
    assert legal.salario_familia(D("1000"), 0, D(1), tabela) == 0


# --- Datas e valores ----------------------------------------------------------


def test_datas_e_dinheiro():
    assert comum.somar_meses(date(2026, 1, 31), 1) == date(2026, 3, 1)
    assert comum.somar_meses(date(2026, 12, 15), 2) == date(2027, 2, 15)
    assert comum.meses_entre("2026-11", "2027-01") == ["2026-11", "2026-12", "2027-01"]
    assert comum.dinheiro("1.500", "v") == D("1500")
    assert comum.dinheiro("1.500,75", "v") == D("1500.75")
    assert comum.dinheiro("", "v", zero=True) == 0
    for ruim in ("", "abc", "0", "-1", "NaN", "99999999"):
        with pytest.raises(ValueError):
            comum.dinheiro(ruim, "v")
    with pytest.raises(ValueError):
        comum.competencia("2026-13")
    assert comum.brl(D("1234567.8")) == "1.234.567,80"


def test_dia_de_pagamento():
    # Janeiro de 2027: 1º e feriado, 3 e domingo; 2, 4, 5, 6 e 7 sao os cinco uteis.
    apoio.feriado("2027-01-01")
    assert mensal.dia_de_pagamento("2026-12", "quinto_util") == date(2027, 1, 7)
    assert mensal.dia_de_pagamento("2026-05", "ultimo_util") == date(2026, 5, 30)
    assert decimo.prazo("decimo1", 2026) == date(2026, 11, 30)
    assert decimo.prazo("decimo2", 2026) == date(2026, 12, 19)
    assert decimo.prazo("decimo3", 2026) == date(2027, 1, 9)


# --- Folha do mes -------------------------------------------------------------


def test_mes_completo_sem_ocorrencias():
    fid = clt(salario="3000,00", vt_custo="300")
    r = mensal.calcular(fid, "2026-05")
    assert verba(r, "1000") == "3000.00"
    assert verba(r, "5000") == "248.60"
    assert verba(r, "5010") is None
    assert verba(r, "5200") == "180.00"
    assert (r["liquido"], r["fgts"], r["bloqueios"]) == ("2571.40", "240.00", [])


def test_salario_alto_paga_imposto():
    r = mensal.calcular(clt(salario="6000,00"), "2026-05")
    assert (verba(r, "5000"), verba(r, "5010"), r["liquido"]) == ("641.51", "385.10", "4973.39")


def test_extras_noturno_e_descanso_do_ponto():
    fid = clt(salario="2200,00")
    dia(fid, "2026-05-04", "08:00", "12:00", "13:00", "19:00")  # 2h a mais
    r = mensal.calcular(fid, "2026-05")
    # Hora de 10,00; maio de 2026 tem 5 domingos e 26 dias uteis.
    assert verba(r, "1100") == "30.00"
    assert verba(r, "1150") == "5.77"
    opcoes(dsr_das_extras="nao")
    assert verba(mensal.calcular(fid, "2026-05"), "1150") is None


def test_sabado_em_dobro_e_opcao():
    fid = clt(salario="2200,00")
    dia(fid, "2026-05-09", "08:00", "10:00")
    assert verba(mensal.calcular(fid, "2026-05"), "1100") == "30.00"
    opcoes(sabado="100")
    r = mensal.calcular(fid, "2026-05")
    assert (verba(r, "1100"), verba(r, "1110")) == (None, "40.00")


def test_falta_por_horas_ou_por_um_trinta_avos():
    fid = clt(salario="3300,00")
    dia(fid, "2026-05-05", status="Falta")
    apoio.feriado("2026-05-08")
    r = mensal.calcular(fid, "2026-05")
    assert (verba(r, "5100"), verba(r, "5110")) == ("120.00", None)  # 8h x 15,00
    opcoes(falta_dia="dia30", dsr_na_falta="sim")
    r = mensal.calcular(fid, "2026-05")
    # Um dia de 110,00; perde o domingo e o feriado da mesma semana.
    assert (verba(r, "5100"), verba(r, "5110")) == ("110.00", "220.00")
    assert r["fgts_base"] == "2970.00"


@pytest.mark.parametrize("regra,esperado", [("30", "1600.00"), ("calendario", "1645.16")])
def test_admissao_no_meio_do_mes(regra, esperado):
    fid = clt(salario="3000,00", admissao="2026-05-15")
    opcoes(proporcional=regra)
    assert verba(mensal.calcular(fid, "2026-05"), "1000") == esperado


def test_dias_pagos_nas_pontas():
    def d(ano, mes, a, b):
        return mensal._dias_pagos(date(ano, mes, a), date(ano, mes, b), 0, "30")[0]

    assert d(2026, 2, 1, 28) == 30
    assert d(2026, 5, 31, 31) == 1
    assert d(2026, 5, 1, 10) == 10
    # Ferias de 30 dias num mes de 31: sobra um dia trabalhado.
    assert mensal._dias_pagos(date(2026, 5, 1), date(2026, 5, 31), 30, "30")[0] == 1
    assert mensal._dias_pagos(date(2026, 2, 1), date(2026, 2, 28), 28, "30")[0] == 2


def test_adicionais_fixos_e_minimo():
    perigoso = clt(salario="2000,00", periculosidade="1")
    assert verba(mensal.calcular(perigoso, "2026-05"), "1010") == "600.00"
    insalubre = clt(salario="1500,00", insalubridade="20")
    r = mensal.calcular(insalubre, "2026-05")
    assert verba(r, "1020") == "324.20"
    assert not any("abaixo do mínimo" in a for a in r["avisos"])
    baixo = clt(salario="1000,00")
    assert any("abaixo do mínimo" in a for a in mensal.calcular(baixo, "2026-05")["avisos"])


def test_vale_sem_tipo_bloqueia_e_com_tipo_desconta():
    fid = clt(salario="3000,00")
    vale = apoio.vale(fid, "2026-05-10", 200)
    ajuste = apoio.ajuste(fid, 5, 2026, "credito", 50)
    r = mensal.calcular(fid, "2026-05")
    assert len(r["bloqueios"]) == 2
    for origem, numero, codigo in (("vale", vale, "5210"), ("ajuste", ajuste, "1300")):
        cadastro.classificar(fid, {"mes": "2026-05", "origem": origem, "origem_id": numero, "verba": codigo},
                             usuario="u")
    r = mensal.calcular(fid, "2026-05")
    assert (r["bloqueios"], verba(r, "5210"), verba(r, "1300")) == ([], "200.00", "50.00")
    assert r["fgts_base"] == "3000.00"


def test_lancamentos_consignado_e_descontos_demais():
    fid = clt(salario="3000,00")
    lancar(fid, "5240", "1000", repete="1")
    r = mensal.calcular(fid, "2026-06")
    assert any("35%" in a for a in r["avisos"])
    lancar(fid, "5270", "2500", inicio="2026-06")
    assert any("passam dos valores" in b for b in mensal.calcular(fid, "2026-06")["bloqueios"])


def test_salario_familia_e_dependente_no_mes():
    fid = clt(salario="1800,00")
    cadastro.salvar_dependente(fid, {
        "nome": "Filho Ficticio", "nascimento": "2012-05-20", "inicio": "2026-01", "salario_familia": "1",
        "irrf": "1",
    }, usuario="u")
    assert verba(mensal.calcular(fid, "2026-05"), "1400") == "67.54"
    assert verba(mensal.calcular(fid, "2026-06"), "1400") is None  # fez 14 anos em maio


def test_aprendiz_tem_fgts_de_dois_por_cento():
    assert mensal.calcular(clt(salario="2000,00", categoria="103"), "2026-05")["fgts"] == "40.00"


def test_quem_nao_pode_ser_calculado():
    fid = clt(salario="3000,00")
    with pytest.raises(Bloqueio, match="INSS do empregado válida para 01/2027"):
        mensal.calcular(fid, "2027-01")
    with pytest.raises(Bloqueio, match="admissão é depois"):
        mensal.calcular(clt(admissao="2026-06-01"), "2026-05")
    with pytest.raises(Bloqueio, match="salário em vigor"):
        mensal.calcular(clt(salario=""), "2026-05")
    with pytest.raises(Bloqueio, match="Complete a ficha"):
        mensal.calcular(apoio.pessoa(), "2026-05")
    with pytest.raises(Bloqueio, match="só para funcionário CLT"):
        mensal.calcular(apoio.pessoa(cnpj="11.444.777/0001-61"), "2026-05")
    sem_data = clt()
    apoio.sql("UPDATE funcionarios SET data_admissao='' WHERE id=?", sem_data)
    with pytest.raises(Bloqueio, match="data de admissão"):
        mensal.calcular(sem_data, "2026-05")


def test_muitos_dias_de_atestado_bloqueiam():
    fid = clt()
    for numero in range(1, 17):
        dia(fid, f"2026-05-{numero:02d}", status="Atestado")
    assert any("atestado" in b for b in mensal.calcular(fid, "2026-05")["bloqueios"])


def test_pagamento_atrasado_e_salario_diferente_avisam():
    fid = clt(salario="3000,00")
    apoio.sql("UPDATE funcionarios SET salario_mensal=? WHERE id=?", encrypt_decimal(2900), fid)
    avisos = " ".join(mensal.calcular(fid, "2026-05", date(2026, 6, 20))["avisos"])
    assert "quinto dia útil" in avisos and "diferente do cadastro" in avisos


# --- 13º ----------------------------------------------------------------------


def test_decimo_em_duas_parcelas():
    fid = clt(salario="6000,00")
    primeira = decimo.calcular("decimo1", fid, 2026)
    assert (primeira["liquido"], primeira["fgts"]) == ("3000.00", "240.00")
    gravar(fid, "decimo1", "2026")
    segunda = decimo.calcular("decimo2", fid, 2026)
    assert (verba(segunda, "3010"), verba(segunda, "5300")) == ("6000.00", "3000.00")
    assert (verba(segunda, "5020"), verba(segunda, "5030")) == ("641.51", "385.10")
    assert (segunda["liquido"], segunda["fgts"]) == ("1973.39", "240.00")
    gravar(fid, "decimo2", "2026")
    with pytest.raises(Bloqueio, match="Não há diferença"):
        decimo.calcular("decimo3", fid, 2026)


def test_decimo_com_extras_de_dezembro_gera_diferenca():
    fid = clt(salario="2200,00")
    gravar(fid, "decimo1", "2026")
    gravar(fid, "decimo2", "2026")
    opcoes(dsr_das_extras="nao")
    dia(fid, "2026-12-01", "08:00", "12:00", "13:00", "21:00")
    r = decimo.calcular("decimo3", fid, 2026)
    # 4h extras a 15,00 = 60,00 em 12 meses: 5,00 de media.
    assert verba(r, "3010") == "2205.00"
    assert verba(r, "5300") == "2200.00"
    assert r["data_pagamento"] == "2027-01-09"


def test_decimo_de_quem_entrou_no_ano_e_faltas():
    fid = clt(salario="1200,00", admissao="2026-08-17")
    # Agosto tem exatamente 15 dias; ate 30/11 sao 4 meses.
    assert verba(decimo.calcular("decimo1", fid, 2026), "3000") == "200.00"
    dia(fid, "2026-08-20", status="Falta")
    assert verba(decimo.calcular("decimo1", fid, 2026), "3000") == "150.00"
    r = decimo.calcular("decimo2", fid, 2026)
    assert verba(r, "3010") == "400.00"
    assert any("primeira parcela gravada" in a for a in r["avisos"])


def test_decimo_que_nao_pode_ser_calculado():
    novo = clt(admissao="2026-11-20")
    with pytest.raises(Bloqueio, match="15 dias"):
        decimo.calcular("decimo1", novo, 2026)
    with pytest.raises(Bloqueio, match="não trabalhava"):
        decimo.calcular("decimo2", novo, 2025)
    with pytest.raises(Bloqueio, match="paga dentro"):
        decimo.calcular("decimo1", clt(), 2026, date(2027, 1, 5))


def test_decimo_atrasado_com_pensao_avisa():
    fid = clt(admissao="2026-12-01")
    lancar(fid, "5250", "300", repete="1")
    avisos = " ".join(decimo.calcular("decimo2", fid, 2026, date(2026, 12, 28))["avisos"])
    assert "prazo desta parcela" in avisos and "pensão alimentícia" in avisos


def test_media_pelos_valores_da_epoca():
    fid = clt(salario="2200,00")
    dia(fid, "2026-01-05", "08:00", "12:00", "13:00", "21:00")
    cadastro.registrar_salario(fid, {"vigencia": "2026-06-01", "valor": "4400", "motivo": "reajuste"}, usuario="u")
    opcoes(dsr_das_extras="nao")
    # 11 meses de janeiro a novembro.
    assert verba(decimo.calcular("decimo2", fid, 2026), "3010") == "4410.91"
    opcoes(dsr_das_extras="nao", media="epoca")
    assert verba(decimo.calcular("decimo2", fid, 2026), "3010") == "4405.45"


# --- Ferias -------------------------------------------------------------------


def test_ferias_divididas_em_dois_meses_e_folha_de_cada_mes():
    fid = clt(salario="3000,00", admissao="2025-01-10")
    numero = marcar_ferias(fid, "2025-01-10", "2026-05-22", 20, abono=10)
    with_bloqueio = mensal.calcular(fid, "2026-05")
    assert any("recibo das férias" in b for b in with_bloqueio["bloqueios"])
    r = ferias.calcular(numero)
    assert (verba(r, "2000"), verba(r, "2010")) == ("2000.00", "666.67")
    assert (verba(r, "2020"), verba(r, "2030")) == ("1000.00", "333.33")
    assert r["por_mes"]["2026-05"]["base"] == "1333.34"
    assert r["por_mes"]["2026-06"]["base"] == "1333.33"
    assert verba(r, "5000") == "200.00"
    assert (r["liquido"], r["data_pagamento"], r["fgts"]) == ("3800.00", "2026-05-20", "0.00")
    gravar(fid, "ferias", str(numero))
    maio = mensal.calcular(fid, "2026-05")
    assert verba(maio, "1000") == "2000.00"  # 20 dias
    # INSS de 3.333,34 = 288,60, menos 100,00 ja descontado no recibo.
    assert verba(maio, "5000") == "188.60"
    assert maio["fgts_base"] == "3333.34"


def test_ferias_recusadas():
    fid = clt(admissao="2024-01-10")
    vencida = marcar_ferias(fid, "2024-01-10", "2026-05-01", 30)
    with pytest.raises(Bloqueio, match="dobro"):
        ferias.calcular(vencida)
    pendente = marcar_ferias(fid, "2025-01-10", "2026-08-03", 15, status="pendente")
    with pytest.raises(Bloqueio, match="aprovadas"):
        ferias.calcular(pendente)


def test_ferias_pagas_no_mesmo_mes_somam_para_o_imposto():
    fid = clt(salario="9000,00", admissao="2025-01-10")
    a = marcar_ferias(fid, "2025-01-10", "2026-05-04", 15)
    b = marcar_ferias(fid, "2025-01-10", "2026-05-25", 5)
    ra = ferias.calcular(a, date(2026, 5, 1))
    gravar(fid, "ferias", str(a), data_pagamento="2026-05-01")
    rb = ferias.calcular(b, date(2026, 5, 24))
    assert any("prazo para pagar" in x for x in rb["avisos"])
    assert any("Já havia 1 pagamento" in m for m in rb["memoria"])
    juntos, _ = legal.irrf(
        D("8000"), contribuicao=D(ra["irrf"]["ferias"]["inss"]) + D(rb["irrf"]["ferias"]["inss"]),
        dependentes=0, pensao=D(0), tabela=tabelas.vigente("irrf", "2026-05")["dados"],
    )
    assert D(verba(ra, "5010")) + D(verba(rb, "5010")) == juntos


# --- Rescisao -----------------------------------------------------------------


def _pedido(**campos):
    base = {"saida": "2026-05-20", "motivo_saida": "sem_justa_causa", "aviso": "indenizado", "saldo_fgts": "5000"}
    return rescisao.ler_parametros({**base, **campos})


def test_rescisao_sem_justa_causa():
    fid = clt(salario="3000,00", admissao="2024-05-21")
    marcar_ferias(fid, "2024-05-21", "2025-08-04", 30, historico=1)
    r = rescisao.calcular(fid, _pedido())
    # Dois anos completos: 36 dias de aviso, contando ate 25/06/2026.
    assert verba(r, "1000") == "2000.00"
    assert verba(r, "4000") == "3600.00"
    assert verba(r, "3010") == "1500.00"  # 6/12 com a projecao
    assert verba(r, "4010") == "3000.00"  # periodo de 05/2025 a 05/2026
    assert verba(r, "4030") == "250.00"  # 1/12, com 36 dias corridos
    assert verba(r, "4040") == "1083.33"
    assert verba(r, "5000") == "155.69"  # so o saldo de salario
    assert verba(r, "5020") == "112.50"  # so o 13º
    assert r["fgts"] == "568.00"  # 7.100,00 x 8%
    assert r["multa_fgts"] == "2112.00"  # 40% de 5.000 + 280, sem o aviso
    assert r["data_pagamento"] == "2026-05-30"


@pytest.mark.parametrize("motivo,aviso,aviso_pago,decimo_pago,proporcionais,descontado", [
    ("pedido", "descontado", None, "1000.00", True, "2400.00"),
    ("pedido", "dispensado", None, "1000.00", True, None),
    ("acordo", "indenizado", "1320.00", "1200.00", True, None),
    ("justa_causa", "nenhum", None, None, False, None),
    ("termino", "nenhum", None, "1000.00", True, None),
])
def test_verbas_por_motivo(motivo, aviso, aviso_pago, decimo_pago, proporcionais, descontado):
    fid = clt(salario="2400,00", admissao="2025-05-01")
    r = rescisao.calcular(fid, _pedido(motivo_saida=motivo, aviso=aviso))
    assert verba(r, "4000") == aviso_pago
    assert verba(r, "3010") == decimo_pago
    assert (verba(r, "4030") is not None) is proporcionais
    assert verba(r, "4010") == "2400.00"
    assert verba(r, "5310") == descontado
    assert bool(r["multa_fgts"]) is (motivo == "acordo")


def test_rescisao_com_ferias_em_dobro_e_aviso_no_ano_seguinte():
    fid = clt(salario="3000,00", admissao="2024-01-10")
    r = rescisao.calcular(fid, _pedido(saida="2026-12-20"))
    # 01/2024 a 01/2025 venceu em 09/01/2026 e dobra. O terceiro periodo se completa no aviso.
    assert (verba(r, "4010"), verba(r, "4020")) == ("9000.00", "3000.00")
    assert verba(r, "4030") == "250.00"
    # 12 meses de 2026 e 1 de janeiro de 2027 (aviso ate 25/01/2027).
    assert verba(r, "3010") == "3250.00"


def test_rescisao_com_banco_de_horas():
    fid = clt(salario="2100,00", admissao="2026-10-01", banco=True)
    dia(fid, "2026-12-17", "08:00", "12:00", "13:00", "19:00")
    r = rescisao.calcular(fid, _pedido(saida="2026-12-18", motivo_saida="pedido", aviso="dispensado"))
    assert verba(r, "1130") == "30.00"  # 2h a 10,00 com 50%
    dia(fid, "2026-12-17", status="Falta")
    r = rescisao.calcular(fid, _pedido(saida="2026-12-18", motivo_saida="pedido", aviso="dispensado"))
    assert verba(r, "1130") is None
    assert any("devedor" in a for a in r["avisos"])


def test_rescisao_bloqueada_ou_com_aviso():
    fid = clt(salario="3000,00", admissao="2024-01-10")
    with pytest.raises(Bloqueio, match="antes da admissão"):
        rescisao.calcular(fid, _pedido(saida="2023-01-01"))
    marcar_ferias(fid, "2025-01-10", "2026-08-03", 30)
    lancar(fid, "5270", "3500", inicio="2026-05")
    r = rescisao.calcular(fid, _pedido(aviso="trabalhado", saldo_fgts=""), date(2026, 7, 1))
    juntos = " ".join(r["bloqueios"])
    assert "férias pedidas ou marcadas" in juntos
    assert "saldo do FGTS" in juntos
    assert "art. 477, § 5º" in juntos
    assert any("36 dias" in a for a in r["avisos"])
    assert any("art. 477" in a for a in r["avisos"])


def test_rescisao_e_folha_do_mes_nao_se_repetem():
    fid = clt(salario="3000,00")
    folha = gravar(fid, "mensal", "2026-05")
    with pytest.raises(Bloqueio, match="Já existe folha mensal"):
        rescisao.calcular(fid, _pedido())
    cancelar(folha)
    gravar(fid, "rescisao", "saida", **_pedido(motivo_saida="pedido", aviso="dispensado"))
    for chamada in (lambda: mensal.calcular(fid, "2026-05"), lambda: decimo.calcular("decimo2", fid, 2026)):
        with pytest.raises(Bloqueio, match="rescisão gravada"):
            chamada()
    assert "nome" in mensal.calcular(fid, "2026-04")


def test_salario_e_rescisao_no_mesmo_mes_somam_para_o_imposto():
    fid = clt(salario="6000,00")
    gravar(fid, "mensal", "2026-04", data_pagamento="2026-05-07")
    r = rescisao.calcular(fid, _pedido(motivo_saida="pedido", aviso="dispensado"))
    assert any("Já havia 1 pagamento" in m for m in r["memoria"])
    # Sozinhos, os 4.000,00 do saldo nao pagariam imposto.
    assert D(verba(r, "5010")) > 0


def test_parametros_da_rescisao():
    with pytest.raises(ValueError, match="motivo"):
        _pedido(motivo_saida="outro")
    with pytest.raises(ValueError, match="trabalhado ou"):
        _pedido(motivo_saida="pedido", aviso="indenizado")
    assert rescisao.dias_de_aviso(date(2000, 1, 1), date(2026, 1, 1)) == 90
    assert rescisao.dias_de_aviso(date(2026, 1, 1), date(2026, 12, 31)) == 33
    assert rescisao.avos_de_ferias(date(2026, 1, 1), date(2026, 1, 14)) == 0
    assert rescisao.avos_de_ferias(date(2026, 1, 1), date(2026, 2, 15)) == 2


def test_aprovacao_antiga_cai_quando_a_conta_muda(monkeypatch):
    configuracao.aprovar_tipo("mensal", {"observacao": "caso sintetico"}, usuario="u")
    assert "mensal" in configuracao.carregar()["aprovados"]
    monkeypatch.setattr(configuracao, "VERSAO_CALCULO", 2)
    assert configuracao.carregar()["aprovados"] == {}


def test_media_ignora_meses_antes_da_admissao():
    fid = clt(admissao="2026-05-10")
    ctx = contexto.abrir("mensal", "2026-05", fid)
    assert contexto.media(ctx, ["2026-03", "2026-04"], D("3000")) == 0
    assert registro.mes_padrao()[:2] == "20"


# --- revisao do PR ------------------------------------------------------------


def test_gravar_de_novo_com_outra_data_nao_soma_a_versao_anterior_no_imposto():
    fid = clt(salario="9000,00")
    primeira = apoio.gravar(fid, "mensal", "2026-05", data_pagamento="2026-06-03")
    segunda = apoio.gravar(fid, "mensal", "2026-05", data_pagamento="2026-06-05")
    antes, depois = (registro.abrir(c)["resultado"] for c in (primeira, segunda))
    assert D(antes["irrf"]["mensal"]["imposto"]) > 0
    assert depois["irrf"] == antes["irrf"]
    assert not registro.mudou(registro.abrir(segunda))


def test_lancamento_cancelado_nao_e_encerrado():
    fid = clt()
    apoio.lancar(fid, "5210", "50,00", repete="1")
    item = cadastro.lancamentos(fid)[0]["id"]
    cadastro.encerrar_lancamento(item, {"fim": "2026-06"}, usuario="rh")
    cadastro.cancelar_lancamento(item, usuario="rh")
    with pytest.raises(ValueError, match="já cancelado"):
        cadastro.encerrar_lancamento(item, {"fim": "2026-07"}, usuario="rh")
    assert cadastro.lancamentos(fid)[0]["fim"] == "2026-06"


def test_cancelado_por_outro_processo_nao_volta_a_valer(monkeypatch):
    calculo = gravar(clt(), "mensal", "2026-05")
    lido = registro.abrir(calculo)
    cancelar(calculo)
    monkeypatch.setattr(registro, "abrir", lambda _id: lido)
    monkeypatch.setattr(registro, "pendencias_para_aprovar", lambda _calculo: [])
    with pytest.raises(ValueError, match="mudou"):
        registro.avancar(calculo, "aprovar", {}, usuario="u", ator_id=None)
    monkeypatch.undo()
    assert registro.abrir(calculo)["status"] == "cancelado"
