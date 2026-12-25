"""Busca cadastral online de CNPJ (BrasilAPI) e CEP (ViaCEP).

Somente o CNPJ/CEP informado é enviado aos provedores; nenhum dado de sessão,
usuário ou cookie sai do servidor. O navegador chama apenas o endpoint local,
preservando a CSP ``connect-src 'self'``.
"""
from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)

CNPJ_URL = "https://brasilapi.com.br/api/cnpj/v1/{}"
CEP_URL = "https://viacep.com.br/ws/{}/json/"
TIMEOUT_SEGUNDOS = 5
MAX_RESPOSTA_BYTES = 64 * 1024

FetchJson = Callable[[str], Any]


class BuscaCadastralError(Exception):
    """Falha de domínio na busca cadastral; a mensagem é segura para o usuário."""

    def __init__(self, code: str, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _fetch_json_urllib(url: str) -> Any:
    req = urllib.request.Request(
        url, headers={"User-Agent": "DG-Folha-Ponto/1.0", "Accept": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_SEGUNDOS) as resp:
        corpo = resp.read(MAX_RESPOSTA_BYTES + 1)
    if len(corpo) > MAX_RESPOSTA_BYTES:
        raise ValueError("Resposta do provedor excede o limite.")
    return json.loads(corpo.decode("utf-8"))


def _digitos(valor: Any) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def _mascarar(valor: str) -> str:
    return valor[:4] + "*" * (len(valor) - 4)


def cnpj_valido(cnpj: str) -> bool:
    if len(cnpj) != 14 or len(set(cnpj)) == 1:
        return False
    nums = [int(c) for c in cnpj]
    for tamanho in (12, 13):
        pesos = list(range(tamanho - 7, 1, -1)) + list(range(9, 1, -1))
        resto = sum(n * p for n, p in zip(nums[:tamanho], pesos, strict=True)) % 11
        if nums[tamanho] != (0 if resto < 2 else 11 - resto):
            return False
    return True


def _consultar(url: str, rotulo: str, chave: str, fetch_json: FetchJson | None) -> dict[str, Any]:
    try:
        dados = (fetch_json or _fetch_json_urllib)(url)
    except Exception as exc:
        if isinstance(exc, urllib.error.HTTPError) and exc.code == 404:
            raise BuscaCadastralError("nao_encontrado", f"{rotulo} não encontrado.", status=404) from None
        # Não registra o corpo nem a URL completa (contém o identificador).
        logger.warning("Falha na busca de %s %s: %s", rotulo, _mascarar(chave), type(exc).__name__)
        raise BuscaCadastralError(
            "servico_indisponivel",
            f"Não foi possível consultar o {rotulo} agora. Tente novamente ou preencha manualmente.",
        ) from None
    if not isinstance(dados, dict):
        raise BuscaCadastralError("resposta_invalida", f"Resposta inválida do serviço de {rotulo}.")
    return dados


def _texto(dados: dict[str, Any], chave: str) -> str:
    return str(dados.get(chave) or "").strip()


def buscar_cnpj(cnpj: Any, fetch_json: FetchJson | None = None) -> dict[str, str]:
    numero = _digitos(cnpj)
    if not cnpj_valido(numero):
        raise BuscaCadastralError("cnpj_invalido", "CNPJ inválido.", status=400)
    dados = _consultar(CNPJ_URL.format(numero), "CNPJ", numero, fetch_json)
    endereco = ", ".join(
        p for p in (
            " ".join(p for p in (_texto(dados, "descricao_tipo_de_logradouro"), _texto(dados, "logradouro")) if p),
            _texto(dados, "numero"),
            _texto(dados, "complemento"),
            _texto(dados, "bairro"),
        ) if p
    )
    return {
        "cnpj": numero,
        "nome": _texto(dados, "razao_social") or _texto(dados, "nome_fantasia"),
        "endereco": endereco,
        "cidade": _texto(dados, "municipio"),
        "estado": _texto(dados, "uf").upper(),
        "cep": _digitos(dados.get("cep")),
        "telefone": _texto(dados, "ddd_telefone_1"),
        "email": _texto(dados, "email").lower(),
    }


def buscar_cep(cep: Any, fetch_json: FetchJson | None = None) -> dict[str, str]:
    numero = _digitos(cep)
    if len(numero) != 8:
        raise BuscaCadastralError("cep_invalido", "CEP inválido. Informe 8 números.", status=400)
    dados = _consultar(CEP_URL.format(numero), "CEP", numero, fetch_json)
    if dados.get("erro"):
        raise BuscaCadastralError("cep_nao_encontrado", "CEP não encontrado.", status=404)
    endereco = ", ".join(
        p for p in (_texto(dados, "logradouro"), _texto(dados, "complemento"), _texto(dados, "bairro")) if p
    )
    return {
        "cep": numero,
        "endereco": endereco,
        "cidade": _texto(dados, "localidade"),
        "estado": _texto(dados, "uf").upper(),
    }
