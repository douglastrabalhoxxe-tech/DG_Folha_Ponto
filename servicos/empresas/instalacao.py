"""Cria a pasta, as chaves e o banco de uma empresa.

Tudo o que é da empresa fica em ``<pasta das empresas>/<identificador>``. Para
levá-la a outro servidor, basta levar essa pasta inteira.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from nucleo import paths
from scripts.full_backup_package import protect_private_directory
from servicos.empresas import configuracao

_CHAVES = (
    "FOLHA_PONTO_SECRET",
    "FOLHA_PONTO_FIELD_KEY",
    "FOLHA_PONTO_HMAC_KEY",
    "FOLHA_PONTO_BACKUP_KEY",
    "FOLHA_PONTO_AUDIT_KEY",
    "FOLHA_PONTO_PAIRING_KEY",
)
# Ambiente da instalação principal que nunca passa para outra empresa.
_PREFIXOS_DO_PAINEL = ("FOLHA_PONTO_", "RATELIMIT_", "EXTERNAL_HEALTHCHECK_")
_NOMES_DO_PAINEL = {"REDIS_URL", "FLASK_ENV", "WAITRESS_THREADS", "NOTIFY_SOCKET"}
_AJUSTES = "FOLHA_PONTO_EMPRESAS_"
_EM_INSTALACAO = ".em_instalacao"
PAINEL = {
    "tenant": configuracao.PAINEL,
    "port": configuracao.PORTA_DO_PAINEL,
    "empresa_nome": "Painel de empresas",
}


def senha_provisoria() -> str:
    """Senha fácil de ditar: sem letras parecidas, como 'kfwt-7392-hmqa'."""
    def grupo(simbolos: str) -> str:
        return "".join(secrets.choice(simbolos) for _ in range(4))

    letras, numeros = "abcdefghjkmnpqrstuvwxyz", "23456789"
    return f"{grupo(letras)}-{grupo(numeros)}-{grupo(letras)}"


class InstalacaoError(RuntimeError):
    """Falha com mensagem pronta para a tela."""


def pasta(identificador: str) -> Path:
    raiz = configuracao.pasta_das_empresas()
    destino = (raiz / identificador).resolve()
    if destino.parent != raiz:
        raise InstalacaoError("Identificador de empresa inválido.")
    return destino


def _arquivo_de_chaves(home: Path) -> Path:
    return home / "config" / "chaves.json"


def ambiente_limpo() -> dict[str, str]:
    """Ambiente do servidor sem as chaves e os ajustes da instalação principal."""
    return {
        nome: valor
        for nome, valor in os.environ.items()
        if not nome.startswith(_PREFIXOS_DO_PAINEL) and nome not in _NOMES_DO_PAINEL
    }


def ambiente(empresa: dict[str, Any]) -> dict[str, str]:
    """Ambiente completo do processo da empresa, sem nada do sistema principal."""
    home = pasta(empresa["tenant"])
    chaves = json.loads(_arquivo_de_chaves(home).read_text(encoding="utf-8"))
    if any(not chaves.get(nome) for nome in _CHAVES):
        raise InstalacaoError("O arquivo de chaves da empresa está incompleto.")
    com_site = bool(configuracao.dominio())
    env = ambiente_limpo()
    modelos_faciais = os.getenv("FOLHA_PONTO_FACE_MODELS_DIR", "").strip() or str(
        paths.data_path("modelos_face")
    )
    env.update(
        {
            "FLASK_ENV": "production",
            "FOLHA_PONTO_TENANT": empresa["tenant"],
            "FOLHA_PONTO_HOME": str(home),
            "FOLHA_PONTO_BRANDING_DIR": str(home / "branding"),
            "FOLHA_PONTO_DOCUMENTACAO_DIR": str(home / "documentacao"),
            "FOLHA_PONTO_LOG_DIR": str(home / "runtime" / "logs"),
            # Programa de reconhecimento, igual para todas; não tem dado pessoal.
            "FOLHA_PONTO_FACE_MODELS_DIR": modelos_faciais,
            "FOLHA_PONTO_HOST": "127.0.0.1",
            "FOLHA_PONTO_PORT": str(empresa["port"]),
            "FOLHA_PONTO_TRUSTED_HOSTS": configuracao.host(empresa["tenant"]),
            "FOLHA_PONTO_TRUST_PROXY": "1" if com_site else "0",
            "FOLHA_PONTO_COOKIE_SECURE": "1" if com_site else "0",
            "FOLHA_PONTO_FORCE_HSTS": "1" if com_site else "0",
            # O redirecionamento para HTTPS é feito na entrada (Caddy/Cloudflare).
            "FOLHA_PONTO_FORCE_HTTPS": "0",
            # Um processo por empresa: cache e limite de tentativas ficam nele.
            "FOLHA_PONTO_DISABLE_REDIS": "1",
            "FOLHA_PONTO_ALLOW_MEMORY_RATELIMIT": "1",
            "FOLHA_PONTO_ENABLE_JOBS": "1",
            "FOLHA_PONTO_ENABLE_SCHEDULER": "1",
            "PYTHONIOENCODING": "utf-8",
        }
    )
    env.update({nome: str(chaves[nome]) for nome in _CHAVES})
    if empresa["tenant"] == configuracao.PAINEL:
        # Só o painel conhece as outras empresas.
        env.update({nome: os.environ[nome] for nome in os.environ if nome.startswith(_AJUSTES)})
        env["FOLHA_PONTO_EMPRESAS_DIR"] = str(configuracao.pasta_das_empresas())
    return env


def gravar_privado(arquivo: Path, conteudo: bytes) -> None:
    """Grava um arquivo novo que só a conta do serviço lê."""
    modo = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(arquivo, modo, 0o600), "wb") as saida:
        saida.write(conteudo)


def criar_pastas(home: Path) -> None:
    if os.name != "nt":
        home.chmod(0o700)
    for nome in ("branding", "config", "dados", "documentacao", "runtime"):
        (home / nome).mkdir()
    protect_private_directory(home / "config")


def _criar_chaves(home: Path) -> None:
    chaves = {nome: secrets.token_urlsafe(48) for nome in _CHAVES}
    gravar_privado(_arquivo_de_chaves(home), json.dumps(chaves, indent=2).encode("utf-8"))


def preparar(empresa: dict[str, Any], senha: str, acao: str) -> None:
    """Roda o preparo em outro processo, já com o ambiente da empresa.

    A senha vai pela entrada padrão para não aparecer na lista de processos.
    """
    pedido = {"acao": acao, "nome": empresa["empresa_nome"], "senha": senha}
    resultado = subprocess.run(
        [sys.executable, str(paths.project_root() / "scripts" / "empresas.py"), "preparar"],
        input=json.dumps(pedido),
        cwd=paths.project_root(),
        env=ambiente(empresa),
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        check=False,
    )
    if resultado.returncode != 0:
        raise InstalacaoError(f"Falha ao preparar o banco: {resultado.stderr.strip()[-300:]}")


def instalar(empresa: dict[str, Any], senha: str) -> None:
    """Cria a empresa do zero; nunca aproveita nem apaga uma pasta que já existia."""
    if not senha:
        raise InstalacaoError("Senha provisória ausente. Clique em Tentar de novo.")
    home = pasta(empresa["tenant"])
    if home.exists():
        if not (home / _EM_INSTALACAO).exists():
            raise InstalacaoError("Já existe uma pasta com esse nome no servidor. Nada foi alterado.")
        desfazer(empresa)
    home.mkdir(parents=True)
    (home / _EM_INSTALACAO).touch()
    criar_pastas(home)
    _criar_chaves(home)
    preparar(empresa, senha, "criar")


def confirmar(empresa: dict[str, Any]) -> None:
    """A partir daqui a pasta tem dados da empresa e não é mais desfeita."""
    (pasta(empresa["tenant"]) / _EM_INSTALACAO).unlink()


def painel_instalado() -> bool:
    home = pasta(configuracao.PAINEL)
    return home.is_dir() and not (home / _EM_INSTALACAO).exists()


def instalar_painel() -> str:
    """Cria o painel e devolve a senha provisória do ``admin`` dele."""
    senha = senha_provisoria()
    instalar(PAINEL, senha)
    confirmar(PAINEL)
    return senha


def desfazer(empresa: dict[str, Any]) -> None:
    """Remove só uma instalação que não terminou."""
    home = pasta(empresa["tenant"])
    if (home / _EM_INSTALACAO).exists():
        shutil.rmtree(home)


def recolocar(empresa: dict[str, Any], provisoria: Path) -> Path | None:
    """Põe a pasta restaurada no lugar e devolve para onde foi a que existia.

    A pasta anterior nunca é apagada. Se a restaurada não passar na
    conferência, tudo volta a ser como antes.
    """
    home = pasta(empresa["tenant"])
    anterior = None
    if home.exists():
        anterior = home.with_name(f"_antes_{empresa['tenant']}_{secrets.token_hex(4)}")
        home.rename(anterior)
    try:
        provisoria.rename(home)
        preparar(empresa, "", "conferir")
    except BaseException:
        shutil.rmtree(home if home.exists() else provisoria)
        if anterior is not None:
            anterior.rename(home)
        raise
    return anterior
