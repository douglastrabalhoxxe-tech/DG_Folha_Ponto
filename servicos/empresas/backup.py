"""Backup completo de cada empresa, com as chaves em arquivo separado.

Cada backup são dois arquivos com o mesmo nome, em pastas diferentes:

- ``.dados``: banco, fotos, documentos, logo e ajustes, cifrados com uma chave
  sorteada só para aquele backup;
- ``.chaves``: essa chave e as chaves da empresa, fechadas para o código de
  recuperação do dono do sistema.

O servidor guarda só a parte pública do código: consegue fechar um backup, mas
não consegue abri-lo. Quem levar os dois arquivos sem o código não lê nada.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import os
import re
import shutil
import tarfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from scripts.full_backup_package import (
    decrypt_archive,
    encrypt_archive,
    private_temp_dir,
    protect_private_directory,
    regular_only,
    snapshot_sqlite,
)
from servicos.empresas import configuracao, instalacao

logger = logging.getLogger("folha_ponto.empresas")

INTERVALO = timedelta(hours=24)
QUANTIDADE = 7

_MARCA = b"FPCHAV1\0"
_CABECALHO = len(_MARCA) + 32 + 32 + 12
_CARIMBO = "%Y%m%dT%H%M%SZ"
_NOME_RE = re.compile(r"\d{8}T\d{6}Z")
_PASTAS_DE_DADOS = ("dados", "branding", "documentacao")
# Cópias antigas do banco: já são backup e só fariam o pacote crescer.
_FORA = (Path("dados/backup"), Path("dados/full_backups"))
_CHAVES_FORA_DO_CONFIG = Path("dados/vapid_keys.json")


class BackupError(RuntimeError):
    """Falha com mensagem pronta para quem está restaurando."""


# --- código de recuperação ---------------------------------------------------


def _pasta(variavel: str, padrao: str) -> Path:
    configurada = os.getenv(variavel, "").strip()
    if configurada:
        return Path(configurada).expanduser().resolve()
    # "_" no começo nunca é nome de empresa.
    return configuracao.pasta_das_empresas() / padrao


def pasta_dos_dados() -> Path:
    return _pasta("FOLHA_PONTO_EMPRESAS_BACKUP_DIR", "_backups")


def pasta_das_chaves() -> Path:
    return _pasta("FOLHA_PONTO_EMPRESAS_BACKUP_CHAVES_DIR", "_chaves")


def _criar_pasta_privada(pasta: Path) -> None:
    if not pasta.exists():
        pasta.mkdir(parents=True)
        protect_private_directory(pasta)


def _arquivo_publico() -> Path:
    return pasta_das_chaves() / "codigo_de_recuperacao.pub"


def _chave_publica() -> bytes | None:
    try:
        return bytes.fromhex(_arquivo_publico().read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None


def tem_codigo() -> bool:
    return _chave_publica() is not None


def gerar_codigo() -> str:
    """Cria o código, guarda só a parte pública e devolve o código uma única vez."""
    privada = X25519PrivateKey.generate()
    _criar_pasta_privada(pasta_das_chaves())
    provisorio = _arquivo_publico().with_suffix(".novo")
    provisorio.write_text(privada.public_key().public_bytes_raw().hex(), encoding="ascii")
    os.replace(provisorio, _arquivo_publico())
    texto = base64.b32encode(privada.private_bytes_raw()).decode("ascii").rstrip("=")
    return "-".join(texto[inicio : inicio + 4] for inicio in range(0, len(texto), 4))


def _ler_codigo(codigo: str) -> X25519PrivateKey:
    texto = re.sub(r"[\s-]", "", codigo).upper()
    try:
        return X25519PrivateKey.from_private_bytes(base64.b32decode(texto + "=" * (-len(texto) % 8)))
    except (binascii.Error, ValueError) as exc:
        raise BackupError("Código de recuperação inválido. Confira se foi digitado inteiro.") from exc


def _cifra(segredo: bytes, cabecalho: bytes) -> AESGCM:
    chave = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=None, info=b"empresas-backup-v1" + cabecalho
    ).derive(segredo)
    return AESGCM(chave)


def _fechar(conteudo: bytes, publica: bytes) -> bytes:
    avulsa = X25519PrivateKey.generate()
    nonce = os.urandom(12)
    cabecalho = _MARCA + publica + avulsa.public_key().public_bytes_raw() + nonce
    segredo = avulsa.exchange(X25519PublicKey.from_public_bytes(publica))
    return cabecalho + _cifra(segredo, cabecalho).encrypt(nonce, conteudo, cabecalho)


def _abrir(fechado: bytes, codigo: str) -> bytes:
    privada = _ler_codigo(codigo)
    cabecalho = fechado[:_CABECALHO]
    if len(fechado) <= _CABECALHO or not cabecalho.startswith(_MARCA):
        raise BackupError("O arquivo de chaves não é um backup de empresa.")
    publica, avulsa, nonce = cabecalho[8:40], cabecalho[40:72], cabecalho[72:]
    if privada.public_key().public_bytes_raw() != publica:
        raise BackupError("Este backup foi feito com outro código de recuperação.")
    segredo = privada.exchange(X25519PublicKey.from_public_bytes(avulsa))
    try:
        return _cifra(segredo, cabecalho).decrypt(nonce, fechado[_CABECALHO:], cabecalho)
    except InvalidTag as exc:
        raise BackupError("O arquivo de chaves está danificado ou foi alterado.") from exc


# --- criar --------------------------------------------------------------------


def _par(identificador: str, nome: str) -> tuple[Path, Path]:
    return (
        pasta_dos_dados() / identificador / f"{nome}.dados",
        pasta_das_chaves() / identificador / f"{nome}.chaves",
    )


def _completos(identificador: str) -> list[str]:
    """Nomes dos backups com os dois arquivos, do mais novo para o mais antigo."""
    pasta = pasta_dos_dados() / identificador
    nomes = [item.stem for item in pasta.glob("*.dados") if _NOME_RE.fullmatch(item.stem)]
    return sorted((nome for nome in nomes if _par(identificador, nome)[1].is_file()), reverse=True)


def ultimo(identificador: str) -> datetime | None:
    nomes = _completos(identificador)
    return datetime.strptime(nomes[0], _CARIMBO).replace(tzinfo=UTC) if nomes else None


def precisa(identificador: str) -> bool:
    """Um por dia, e logo depois de trocar o código de recuperação."""
    publica = _chave_publica()
    if publica is None:
        return False
    nomes = _completos(identificador)
    if not nomes:
        return True
    feito = datetime.strptime(nomes[0], _CARIMBO).replace(tzinfo=UTC)
    if datetime.now(UTC) - feito >= INTERVALO:
        return True
    with _par(identificador, nomes[0])[1].open("rb") as arquivo:
        return arquivo.read(40)[8:] != publica


def _arquivos(home: Path) -> list[Path]:
    encontrados = [Path("config.ini")] if (home / "config.ini").is_file() else []
    for nome in _PASTAS_DE_DADOS:
        for item in sorted((home / nome).rglob("*")):
            relativo = item.relative_to(home)
            if item.is_symlink() or not item.is_file():
                continue
            if relativo == _CHAVES_FORA_DO_CONFIG or any(p in relativo.parents for p in _FORA):
                continue
            encontrados.append(relativo)
    return encontrados


def _chaves(home: Path) -> dict[str, str]:
    arquivos = [item for item in sorted((home / "config").rglob("*")) if item.is_file()]
    if (home / _CHAVES_FORA_DO_CONFIG).is_file():
        arquivos.append(home / _CHAVES_FORA_DO_CONFIG)
    return {
        item.relative_to(home).as_posix(): base64.b64encode(item.read_bytes()).decode("ascii")
        for item in arquivos
    }


def _resumo(arquivo: Path) -> str:
    with arquivo.open("rb") as aberto:
        return hashlib.file_digest(aberto, "sha256").hexdigest()


def _empacotar(home: Path, area: Path) -> Path:
    pacote = area / "dados.tar.gz"
    todos = _arquivos(home)
    # O banco primeiro: tudo o que ele cita já está gravado quando os arquivos
    # são copiados. -wal e -shm não vão, porque a cópia do banco já os inclui.
    bancos = [item for item in todos if item.suffix == ".db"]
    outros = [item for item in todos if not item.name.endswith((".db", ".db-wal", ".db-shm"))]
    with tarfile.open(pacote, "w:gz") as tar:
        for relativo in bancos:
            copia = area / "bancos" / relativo
            snapshot_sqlite(home / relativo, copia)
            tar.add(copia, arcname=relativo.as_posix(), filter=regular_only)
        for relativo in outros:
            try:
                tar.add(home / relativo, arcname=relativo.as_posix(), filter=regular_only)
            except FileNotFoundError:
                logger.info("Arquivo apagado durante o backup: %s", relativo.name)
    return pacote


def criar(empresa: dict[str, Any]) -> str:
    """Faz um backup com a empresa no ar e devolve o nome dele."""
    publica = _chave_publica()
    if publica is None:
        raise BackupError("Gere o código de recuperação antes do primeiro backup.")
    identificador = empresa["tenant"]
    home = instalacao.pasta(identificador)
    nome = datetime.now(UTC).strftime(_CARIMBO)
    dados, chaves = _par(identificador, nome)
    for pasta in (pasta_dos_dados(), pasta_das_chaves(), dados.parent, chaves.parent):
        _criar_pasta_privada(pasta)
    # Sobra de uma queda no meio de outro backup.
    sem_par = [item for item in chaves.parent.glob("*.chaves") if not _par(identificador, item.stem)[0].is_file()]
    for sobra in (*dados.parent.glob("*.parcial"), *chaves.parent.glob("*.parcial"), *sem_par):
        sobra.unlink()
    parcial = dados.with_suffix(".parcial")
    chaves_parcial = chaves.with_suffix(".parcial")
    chave_do_pacote = os.urandom(32)
    try:
        with private_temp_dir("fp_empresa_") as area:
            encrypt_archive(_empacotar(home, area), parcial, chave_do_pacote)
        conteudo = {
            "empresa": identificador,
            "nome": empresa["empresa_nome"],
            "chave_do_pacote": base64.b64encode(chave_do_pacote).decode("ascii"),
            "sha256": _resumo(parcial),
            "arquivos": _chaves(home),
        }
        chaves_parcial.write_bytes(_fechar(json.dumps(conteudo).encode("utf-8"), publica))
        # O backup só conta quando existem os dois; o de dados aparece por último.
        os.replace(chaves_parcial, chaves)
        os.replace(parcial, dados)
    finally:
        parcial.unlink(missing_ok=True)
        chaves_parcial.unlink(missing_ok=True)
    for antigo in _completos(identificador)[QUANTIDADE:]:
        for arquivo in _par(identificador, antigo):
            arquivo.unlink()
    logger.info("Backup da empresa %s concluído: %s.", identificador, nome)
    return nome


# --- restaurar -----------------------------------------------------------------


def _destino_seguro(raiz: Path, relativo: str) -> Path:
    destino = (raiz / relativo).resolve()
    if raiz.resolve() not in destino.parents:
        raise BackupError("O backup tem um arquivo com caminho inválido.")
    destino.parent.mkdir(parents=True, exist_ok=True)
    return destino


def _extrair(pacote: Path, raiz: Path) -> None:
    with tarfile.open(pacote, "r:gz") as tar:
        for membro in tar:
            origem = tar.extractfile(membro) if membro.isfile() else None
            if origem is None:
                raise BackupError("O backup tem um item que não é arquivo.")
            with origem, _destino_seguro(raiz, membro.name).open("xb") as saida:
                shutil.copyfileobj(origem, saida)


def restaurar(dados: Path, chaves: Path, codigo: str) -> dict[str, Any]:
    """Recria a empresa em uma pasta provisória e devolve o que foi lido.

    Quem chama confere a empresa e só então a põe no lugar definitivo.
    """
    conteudo = json.loads(_abrir(chaves.read_bytes(), codigo))
    if _resumo(dados) != conteudo["sha256"]:
        raise BackupError("O arquivo de dados não é o par deste arquivo de chaves ou está danificado.")
    instalacao.pasta(conteudo["empresa"])  # recusa identificador fora da pasta
    raiz = configuracao.pasta_das_empresas()
    raiz.mkdir(parents=True, exist_ok=True)
    provisoria = raiz / f"_restaurando_{uuid.uuid4().hex}"
    provisoria.mkdir()
    try:
        instalacao.criar_pastas(provisoria)
        with private_temp_dir("fp_empresa_") as area:
            pacote = area / "dados.tar.gz"
            decrypt_archive(dados, pacote, base64.b64decode(conteudo["chave_do_pacote"]))
            _extrair(pacote, provisoria)
        for relativo, valor in conteudo["arquivos"].items():
            instalacao.gravar_privado(
                _destino_seguro(provisoria, relativo), base64.b64decode(valor)
            )
    except BaseException:
        shutil.rmtree(provisoria)
        raise
    return {"tenant": conteudo["empresa"], "nome": conteudo["nome"], "home": provisoria}
