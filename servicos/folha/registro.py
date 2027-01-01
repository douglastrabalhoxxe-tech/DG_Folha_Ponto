"""Grava cada calculo como um retrato com versao e cuida das etapas ate o pagamento.

conferencia -> aprovado -> pago. Uma correcao cria outra versao; a anterior fica guardada.
"""

from __future__ import annotations

import threading
from datetime import date
from decimal import Decimal
from typing import Any

from modelos.auditoria_model import log_acao
from modelos.funcionarios_model import get_funcionarios
from nucleo.database import get_conn
from nucleo.field_crypto import decrypt_text, encrypt_text
from nucleo.jornada import aplica_horario_fixo
from nucleo.time_utils import local_today, utc_now_iso
from nucleo.validacao import parse_date_arg
from servicos.folha import cadastro, configuracao, decimo, ferias, mensal, rescisao, tabelas
from servicos.folha.comum import Bloqueio, comp, competencia, limites
from servicos.folha.contexto import calculos_ativos
from servicos.ponto_service import periodo_esta_fechado
from servicos.rh_comum_service import Payload, funcionario, identificador, texto

_TRAVA = threading.Lock()
# Estes campos mudam sem mudar a conta.
FORA_DA_COMPARACAO = ("avisos", "memoria", "tabelas", "cargo")


def _refazer(tipo: str, funcionario_id: int, referencia: str, parametros: dict[str, str], dia: date | None
             ) -> dict[str, Any]:
    if tipo == "mensal":
        return mensal.calcular(funcionario_id, referencia, dia)
    if tipo == "ferias":
        return ferias.calcular(int(referencia), dia)
    if tipo == "rescisao":
        return rescisao.calcular(funcionario_id, parametros, dia)
    return decimo.calcular(tipo, funcionario_id, int(referencia), dia)


def _pedido(payload: Payload) -> tuple[str, int, str, dict[str, str], date | None]:
    """Le o que a tela pediu para calcular."""
    tipo = str(payload.get("tipo") or "")
    if tipo not in configuracao.TIPOS:
        raise ValueError("Tipo de cálculo inválido.")
    funcionario_id = identificador(payload, "funcionario_id")
    funcionario(funcionario_id)
    parametros: dict[str, str] = {}
    if tipo == "mensal":
        referencia = competencia(payload.get("referencia"))
    elif tipo == "rescisao":
        referencia, parametros = "saida", rescisao.ler_parametros(payload)
    elif tipo == "ferias":
        referencia = str(identificador(payload, "referencia"))
        registro = ferias.carregar("ferias", int(referencia))
        if registro["funcionario_id"] != funcionario_id:
            raise ValueError("Estas férias são de outra pessoa.")
    else:
        referencia = competencia(f"{payload.get('referencia')}-12", "Ano")[:4]
    dia = parse_date_arg("data_pagamento", fonte=payload)
    return tipo, funcionario_id, referencia, parametros, date.fromisoformat(dia) if dia else None


def simular(payload: Payload) -> dict[str, Any]:
    """Calcula sem gravar. Caso que nao da para calcular volta com o motivo."""
    tipo, funcionario_id, referencia, parametros, dia = _pedido(payload)
    return _simular(tipo, funcionario_id, referencia, parametros, dia)


def _simular(tipo: str, funcionario_id: int, referencia: str, parametros: dict[str, str], dia: date | None
             ) -> dict[str, Any]:
    try:
        resultado = _refazer(tipo, funcionario_id, referencia, parametros, dia)
    except Bloqueio as exc:
        resultado = {"bloqueios": [str(exc)], "linhas": []}
    return {**resultado, "tipo": tipo, "funcionario_id": funcionario_id, "referencia": referencia}


def _vigente(funcionario_id: int, tipo: str, referencia: str) -> dict[str, Any] | None:
    return next(
        (c for c in calculos_ativos(funcionario_id) if (c["tipo"], c["referencia"]) == (tipo, referencia)), None
    )


def gravar(payload: Payload, *, usuario: str, ator_id: int | None) -> dict[str, Any]:
    tipo, funcionario_id, referencia, parametros, dia = _pedido(payload)
    if ator_id == funcionario_id:
        raise PermissionError("Outra pessoa precisa calcular a sua folha.")
    with _TRAVA:
        resultado = _refazer(tipo, funcionario_id, referencia, parametros, dia)
        if resultado["bloqueios"]:
            raise Bloqueio(" ".join(resultado["bloqueios"]))
        anterior = _vigente(funcionario_id, tipo, referencia)
        motivo = texto(payload, "motivo", 300, 5) if anterior and anterior["status"] != "conferencia" else ""
        if anterior and anterior["status"] == "pago":
            resultado["avisos"].append(
                f"A versão anterior já foi paga, com líquido de R$ {anterior['resultado']['liquido']}. "
                "Acerte só a diferença."
            )
        with get_conn() as conn:
            versao = conn.execute(
                "SELECT COALESCE(MAX(versao), 0) + 1 FROM folha_calculos "
                "WHERE funcionario_id=? AND tipo=? AND referencia=?", (funcionario_id, tipo, referencia),
            ).fetchone()[0]
            if anterior:
                conn.execute("UPDATE folha_calculos SET status='substituido' WHERE id=?", (anterior["id"],))
            novo = conn.execute(
                "INSERT INTO folha_calculos (funcionario_id, tipo, referencia, competencia, data_pagamento, versao, "
                "status, parametros, resultado, motivo, criado_por, criado_em) "
                "VALUES (?, ?, ?, ?, ?, ?, 'conferencia', ?, ?, ?, ?, ?)",
                (funcionario_id, tipo, referencia, resultado["competencia"], resultado["data_pagamento"], versao,
                 cadastro.cifrar(parametros), cadastro.cifrar(resultado), encrypt_text(motivo), usuario,
                 utc_now_iso()),
            ).lastrowid
            log_acao(usuario, "FOLHA_CALCULO_GRAVADO", "folha_calculos", registro_id=novo,
                     detalhes={"tipo": tipo, "referencia": referencia, "versao": versao}, conn=conn)
            conn.commit()
    return {"id": novo, "versao": versao, "avisos": resultado["avisos"]}


def abrir(calculo_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        linha = conn.execute("SELECT * FROM folha_calculos WHERE id=?", (calculo_id,)).fetchone()
    if not linha:
        raise ValueError("Cálculo não encontrado.")
    funcionario(linha["funcionario_id"])
    return {
        **dict(linha), "resultado": cadastro.decifrar(linha["resultado"]),
        "parametros": cadastro.decifrar(linha["parametros"]), "motivo": decrypt_text(linha["motivo"]),
        "titulo": configuracao.TIPOS[linha["tipo"]],
    }


def _comparavel(resultado: dict[str, Any]) -> dict[str, Any]:
    return {campo: valor for campo, valor in resultado.items() if campo not in FORA_DA_COMPARACAO}


def mudou(calculo: dict[str, Any]) -> bool:
    """O ponto, a ficha ou uma regra mudou depois que este calculo foi gravado."""
    atual = _simular(calculo["tipo"], calculo["funcionario_id"], calculo["referencia"], calculo["parametros"],
                     date.fromisoformat(calculo["data_pagamento"]))
    for campo in ("tipo", "funcionario_id", "referencia"):
        atual.pop(campo)
    return _comparavel(atual) != _comparavel(calculo["resultado"])


def pendencias_para_aprovar(calculo: dict[str, Any]) -> list[str]:
    faltas: list[str] = []
    if calculo["tipo"] not in configuracao.carregar()["aprovados"]:
        faltas.append("O contador ainda não aprovou este tipo de cálculo.")
    conferidas = {str(t["id"]) for t in tabelas.listar() if t["conferido_em"]}
    faltas += [
        f"Falta conferir a tabela: {nome}."
        for numero, nome in calculo["resultado"]["tabelas"].items() if numero not in conferidas
    ]
    mes = calculo["competencia"]
    if calculo["tipo"] == "mensal" and not periodo_esta_fechado(int(mes[5:]), int(mes[:4])):
        faltas.append("O ponto do mês ainda não foi finalizado.")
    if mudou(calculo):
        faltas.append("Algum dado mudou depois deste cálculo. Grave de novo.")
    return faltas


def avancar(calculo_id: int, acao: str, payload: Payload, *, usuario: str, ator_id: int | None) -> dict[str, Any]:
    """Aprova, registra o pagamento ou cancela."""
    with _TRAVA:
        calculo = abrir(calculo_id)
        if ator_id == calculo["funcionario_id"]:
            raise PermissionError("Outra pessoa precisa decidir a sua folha.")
        campos: dict[str, str]
        if acao == "aprovar" and calculo["status"] == "conferencia":
            faltas = pendencias_para_aprovar(calculo)
            if faltas:
                raise Bloqueio(" ".join(faltas))
            campos = {"status": "aprovado", "aprovado_por": usuario, "aprovado_em": utc_now_iso()}
        elif acao == "pagar" and calculo["status"] == "aprovado":
            pago = parse_date_arg("pago_em", fonte=payload) or calculo["data_pagamento"]
            if pago > local_today().isoformat():
                raise ValueError("A data do pagamento está no futuro.")
            if pago[:7] != calculo["data_pagamento"][:7]:
                raise Bloqueio("O pagamento mudou de mês e o imposto pode mudar. Grave o cálculo com a nova data.")
            campos = {"status": "pago", "pago_por": usuario, "pago_em": pago}
        elif acao == "cancelar" and calculo["status"] in ("conferencia", "aprovado"):
            campos = {"status": "cancelado", "motivo": encrypt_text(texto(payload, "motivo", 300, 5))}
        else:
            raise ValueError("Esta ação não vale para a situação atual do cálculo.")
        nomes = ", ".join(f"{campo}=?" for campo in campos)
        with get_conn() as conn:
            # A trava vale neste processo; conferir a situacao no banco cobre os outros.
            if not conn.execute(
                f"UPDATE folha_calculos SET {nomes} WHERE id=? AND status=?",
                (*campos.values(), calculo_id, calculo["status"]),
            ).rowcount:
                raise ValueError("A situação do cálculo mudou. Abra de novo.")
            log_acao(usuario, f"FOLHA_CALCULO_{campos['status'].upper()}", "folha_calculos",
                     registro_id=calculo_id, detalhes={"tipo": calculo["tipo"]}, conn=conn)
            conn.commit()
    return {"id": calculo_id, "status": campos["status"], "funcionario_id": calculo["funcionario_id"],
            "titulo": calculo["titulo"]}


def do_funcionario(funcionario_id: int, *, so_liberados: bool = False) -> list[dict[str, Any]]:
    """Calculos da pessoa, do mais novo para o mais antigo; o portal so ve os liberados."""
    funcionario(funcionario_id)
    filtro = " AND status IN ('aprovado', 'pago')" if so_liberados else ""
    with get_conn() as conn:
        linhas = conn.execute(
            f"SELECT * FROM folha_calculos WHERE funcionario_id=?{filtro} ORDER BY competencia DESC, id DESC",
            (funcionario_id,),
        ).fetchall()
    return [
        {**dict(linha), "titulo": configuracao.TIPOS[linha["tipo"]],
         "liquido": cadastro.decifrar(linha["resultado"])["liquido"]}
        for linha in linhas
    ]


def do_mes(mes: str) -> list[dict[str, Any]]:
    """Calculos em vigor com competencia no mes, no escopo de quem acessa."""
    return [
        c for func in equipe(com_inativos=True) for c in calculos_ativos(func["id"]) if c["competencia"] == mes
    ]


def equipe(*, com_inativos: bool = False) -> list[dict[str, Any]]:
    """CLT mensalistas no escopo de quem acessa."""
    return [
        dict(func) for func in get_funcionarios(apenas_ativos=not com_inativos, force_all=True)
        if aplica_horario_fixo(func)
    ]


def painel(mes: str) -> list[dict[str, Any]]:
    """Folha do mes de cada pessoa: a gravada, ou o calculo do momento."""
    fim = limites(mes)[1].isoformat()
    saida: list[dict[str, Any]] = []
    for func in equipe(com_inativos=True):
        gravado = _vigente(func["id"], "mensal", mes)
        ativo = str(func.get("status") or "").strip().lower() == "ativo"
        if not gravado and (not ativo or str(func.get("data_admissao") or "")[:10] > fim):
            continue
        saida.append({
            "funcionario_id": func["id"], "nome": func["nome"], "calculo": gravado,
            "mudou": bool(gravado) and mudou(gravado),
            "resultado": gravado["resultado"] if gravado else _simular("mensal", func["id"], mes, {}, None),
        })
    return saida


def gravar_todos(mes: str, payload: Payload, *, usuario: str, ator_id: int | None) -> dict[str, list[str]]:
    """Grava a folha de quem esta pronto; quem tem pendencia fica de fora com o motivo."""
    feitos: list[str] = []
    pendentes: list[str] = []
    for item in painel(competencia(mes)):
        if item["calculo"] and not item["mudou"]:
            continue
        if item["calculo"] and item["calculo"]["status"] != "conferencia":
            pendentes.append(f"{item['nome']}: já aprovada, corrija pela tela da pessoa.")
            continue
        pedido = {"tipo": "mensal", "funcionario_id": item["funcionario_id"], "referencia": mes,
                  "data_pagamento": payload.get("data_pagamento")}
        try:
            gravar(pedido, usuario=usuario, ator_id=ator_id)
            feitos.append(item["nome"])
        except (ValueError, PermissionError) as exc:
            pendentes.append(f"{item['nome']}: {exc}")
    return {"feitos": feitos, "pendentes": pendentes}


def totais(itens: list[dict[str, Any]]) -> dict[str, Any]:
    prontos = [i["resultado"] for i in itens if not i["resultado"]["bloqueios"]]
    return {
        campo: sum((Decimal(r[campo]) for r in prontos), Decimal("0.00"))
        for campo in ("proventos", "descontos", "liquido", "fgts")
    } | {"pessoas": len(prontos), "pendentes": len(itens) - len(prontos)}


def mes_padrao() -> str:
    return comp(local_today())
