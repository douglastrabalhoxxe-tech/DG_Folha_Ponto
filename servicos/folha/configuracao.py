"""Liga o modulo, guarda as regras escolhidas e a aprovacao do contador por tipo de calculo."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from functools import wraps
from typing import Any

from modelos.auditoria_model import log_acao
from nucleo.database import get_conn
from nucleo.time_utils import utc_now_iso
from servicos.rh_comum_service import Payload, texto

_TRAVA = threading.Lock()

# Some 1 quando uma conta mudar: a aprovacao do contador precisa ser refeita.
VERSAO_CALCULO = 1

TIPOS = {
    "mensal": "Folha mensal",
    "decimo1": "13º, primeira parcela",
    "decimo2": "13º, segunda parcela",
    "decimo3": "13º, diferença",
    "ferias": "Férias",
    "rescisao": "Rescisão",
}

# Regras sem resposta da empresa ou do contador: a primeira opcao e a usada ate decidirem.
OPCOES: dict[str, tuple[str, tuple[tuple[str, str], ...]]] = {
    "falta_dia": ("Falta de dia inteiro", (
        ("horas", "Descontar pelas horas da jornada"), ("dia30", "Descontar 1/30 do salário"))),
    "dsr_na_falta": ("Descanso da semana com falta sem justificativa", (
        ("nao", "Não descontar"), ("sim", "Descontar o descanso"))),
    "dsr_das_extras": ("Descanso semanal sobre horas extras e adicional noturno", (
        ("sim", "Pagar"), ("nao", "Não pagar"))),
    "sabado": ("Hora extra no sábado", (("50", "Com 50%"), ("100", "Em dobro (100%)"))),
    "proporcional": ("Mês de entrada ou saída", (
        ("30", "Salário dividido por 30"), ("calendario", "Salário dividido pelos dias do mês"))),
    "media": ("Média das extras em férias, 13º e rescisão", (
        ("hora_atual", "Horas feitas pelo valor da hora atual"), ("epoca", "Valores da época"))),
    "pagamento": ("Dia de pagamento da folha mensal", (
        ("quinto_util", "Quinto dia útil do mês seguinte"), ("ultimo_util", "Último dia útil do mês"))),
}


def carregar() -> dict[str, Any]:
    with get_conn() as conn:
        linha = conn.execute("SELECT * FROM folha_config WHERE id=1").fetchone()
    dados = dict(linha) if linha else {"ativo": 0, "opcoes": "{}", "aprovados": "{}"}
    gravadas = json.loads(dados["opcoes"])
    opcoes = {chave: gravadas.get(chave, valores[0][0]) for chave, (_nome, valores) in OPCOES.items()}
    aprovados = {
        tipo: item for tipo, item in json.loads(dados["aprovados"]).items()
        if item["versao"] == VERSAO_CALCULO
    }
    return {"ativo": bool(dados["ativo"]), "opcoes": opcoes, "aprovados": aprovados}


def ativa() -> bool:
    return bool(carregar()["ativo"])


def _uma_por_vez[**P, R](funcao: Callable[P, R]) -> Callable[P, R]:
    """Ler, mudar e gravar sem outra mudanca no meio, para nao aprovar uma regra que acabou de mudar."""
    @wraps(funcao)
    def protegida(*args: P.args, **kwargs: P.kwargs) -> R:
        with _TRAVA:
            return funcao(*args, **kwargs)
    return protegida


def _gravar(config: dict[str, Any], usuario: str, acao: str, detalhes: dict[str, Any]) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO folha_config (id, ativo, opcoes, aprovados, atualizado_por, atualizado_em) "
            "VALUES (1, ?, ?, ?, ?, ?)",
            (int(config["ativo"]), json.dumps(config["opcoes"]), json.dumps(config["aprovados"]),
             usuario, utc_now_iso()),
        )
        log_acao(usuario, acao, "folha_config", registro_id=1, detalhes=detalhes, conn=conn)
        conn.commit()


@_uma_por_vez
def ligar(ligado: bool, *, usuario: str) -> None:
    config = carregar()
    config["ativo"] = ligado
    _gravar(config, usuario, "FOLHA_LIGADA" if ligado else "FOLHA_DESLIGADA", {})


@_uma_por_vez
def salvar_opcoes(payload: Payload, *, usuario: str) -> bool:
    """Mudar uma regra derruba as aprovacoes: o contador aprovou a conta anterior."""
    config = carregar()
    novas: dict[str, str] = {}
    for chave, (nome, valores) in OPCOES.items():
        escolha = str(payload.get(chave) or "")
        if escolha not in dict(valores):
            raise ValueError(f"{nome}: escolha uma opção.")
        novas[chave] = escolha
    mudou = novas != config["opcoes"]
    if mudou:
        config["aprovados"] = {}
    config["opcoes"] = novas
    _gravar(config, usuario, "FOLHA_REGRAS_ALTERADAS", novas)
    return mudou


@_uma_por_vez
def aprovar_tipo(tipo: str, payload: Payload, *, usuario: str) -> None:
    if tipo not in TIPOS:
        raise ValueError("Tipo de cálculo inválido.")
    config = carregar()
    config["aprovados"][tipo] = {
        "por": usuario, "em": utc_now_iso(), "versao": VERSAO_CALCULO,
        "observacao": texto(payload, "observacao", 300, 5),
    }
    _gravar(config, usuario, "FOLHA_TIPO_APROVADO", {"tipo": tipo})


@_uma_por_vez
def retirar_aprovacao(tipo: str, *, usuario: str) -> None:
    config = carregar()
    if not config["aprovados"].pop(tipo, None):
        raise ValueError("Este tipo não está aprovado.")
    _gravar(config, usuario, "FOLHA_TIPO_REPROVADO", {"tipo": tipo})
