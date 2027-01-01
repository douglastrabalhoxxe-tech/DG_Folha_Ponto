"""Configuração das empresas, igual no Windows e no Linux.

Variáveis do ``.env`` do servidor (todas opcionais):

- ``FOLHA_PONTO_EMPRESAS_DIR``: pasta das empresas, fora do repositório.
- ``FOLHA_PONTO_EMPRESAS_DOMINIO``: site próprio; cada empresa vira
  ``<empresa>.<site>``. Sem ele, o endereço só abre no próprio servidor.
- ``FOLHA_PONTO_EMPRESAS_CADDY``: programa Caddy, que entrega cada endereço à
  empresa certa. Só é usado com o site configurado.
- ``FOLHA_PONTO_EMPRESAS_HTTPS``: ``tunel`` (padrão, atrás do Cloudflare
  Tunnel) ou ``caddy`` (servidor na nuvem com as portas 80 e 443 abertas).
"""

from __future__ import annotations

import os
import re
import time
import unicodedata
from pathlib import Path

from nucleo import paths

PORTA_INICIAL = 5101
PORTA_FINAL = 5999
PORTA_DO_TUNEL = 5100
# O painel é um sistema à parte, com pasta, banco, chaves e login próprios.
# "_" no começo nunca é nome de empresa.
PAINEL = "_painel"
PORTA_DO_PAINEL = 5098
SINAL_VALIDO_SEGUNDOS = 180

_DOMINIO_RE = re.compile(r"(?=.{4,200}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
_TIPOS_DE_EMPRESA = {"ltda", "me", "mei", "epp", "eireli", "sa", "ss"}
# Nomes que o Windows não aceita como pasta ou que confundem o endereço.
_RESERVADOS = {
    "admin", "api", "app", "localhost", "mail", "painel", "smtp", "www",
    "aux", "con", "nul", "prn",
    *(f"com{n}" for n in range(10)),
    *(f"lpt{n}" for n in range(10)),
}


def pasta_das_empresas() -> Path:
    configurada = os.getenv("FOLHA_PONTO_EMPRESAS_DIR", "").strip()
    if configurada:
        return Path(configurada).expanduser().resolve()
    raiz = paths.project_root()
    return raiz.parent / f"{raiz.name}_empresas"


def dominio() -> str:
    valor = os.getenv("FOLHA_PONTO_EMPRESAS_DOMINIO", "").strip().lower()
    if valor and not _DOMINIO_RE.fullmatch(valor):
        raise ValueError(
            "FOLHA_PONTO_EMPRESAS_DOMINIO inválido. Use só o site, como meusite.com.br."
        )
    return valor


def host(identificador: str) -> str:
    return f"{identificador.lstrip('_')}.{dominio() or 'localhost'}"


def endereco(identificador: str, porta: int) -> str:
    if dominio():
        return f"https://{host(identificador)}"
    return f"http://{host(identificador)}:{porta}"


def endereco_do_painel() -> str:
    """Vazio enquanto o painel não foi instalado neste servidor."""
    if not (pasta_das_empresas() / PAINEL).is_dir():
        return ""
    return endereco(PAINEL, PORTA_DO_PAINEL)


def identificador_do_nome(nome: str) -> str:
    """'Padaria do João LTDA' vira 'padaria-do-joao'."""
    texto = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode("ascii").lower()
    palavras = re.findall(r"[a-z0-9]+", re.sub(r"\bs[./]\s*a\b", "sa", texto))
    while len(palavras) > 1 and palavras[-1] in _TIPOS_DE_EMPRESA:
        palavras.pop()
    identificador = "-".join(palavras)[:32].strip("-")
    if not identificador:
        raise ValueError("Informe o nome da empresa com letras ou números.")
    if identificador in _RESERVADOS:
        return f"empresa-{identificador}"
    return identificador


def _arquivo_de_sinal() -> Path:
    return paths.data_path("empresas_supervisor.txt")


def sinalizar_supervisor() -> None:
    arquivo = _arquivo_de_sinal()
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(str(int(time.time())), encoding="ascii")


def supervisor_ligado() -> bool:
    try:
        ultimo = int(_arquivo_de_sinal().read_text(encoding="ascii"))
    except (OSError, ValueError):
        return False
    return time.time() - ultimo < SINAL_VALIDO_SEGUNDOS
