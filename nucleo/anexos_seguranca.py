"""Gravacao segura de anexos: nome unico e validacao de formato real (R-05).

Antes, o nome do arquivo era ``timestamp_segundo_nome_original``: dois envios
com o mesmo nome no mesmo segundo colidiam, e a validacao confiava apenas na
extensao informada pelo cliente.

Aqui:
- o nome final usa um sufixo aleatorio, com criacao exclusiva (sem
  sobrescrita);
- o formato e conferido pela assinatura binaria do conteudo (magic bytes),
  e nao apenas pela extensao;
- os formatos aceitos continuam os necessarios ao Portal e ao Analytics.
"""

from __future__ import annotations

import base64
import contextlib
import os
import secrets
from pathlib import Path
from typing import Any

# Assinaturas binarias aceitas por categoria de formato.
_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    "pdf": (b"%PDF-",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "webp": (b"RIFF",),
    "heic": (b"ftyp",),
}

# Formatos de conteudo textual aceitos (verificacao simples).
_TEXT_EXTENSIONS = {"txt", "doc", "docx", "xls", "xlsx"}


class AnexoInvalido(ValueError):
    """Conteudo ou extensao nao aceitos para anexo."""


def extensao_normalizada(nome_original: Any) -> str:
    """Extensao em minusculas do nome enviado pelo cliente."""
    nome = str(nome_original or "").strip().lower()
    if "." not in nome:
        return ""
    return nome.rsplit(".", 1)[-1]


def validar_conteudo(caminho: Path, extensao: str) -> None:
    """Confere o formato real do arquivo gravado."""
    ext = str(extensao or "").lower()
    if not ext:
        raise AnexoInvalido("Tipo de arquivo não permitido.")
    try:
        tamanho = caminho.stat().st_size
    except OSError as exc:
        raise AnexoInvalido("Arquivo não pôde ser lido.") from exc
    if tamanho <= 0:
        raise AnexoInvalido("Arquivo vazio.")

    if ext in _SIGNATURES:
        try:
            with open(caminho, "rb") as fonte:
                cabecalho = fonte.read(16)
        except OSError as exc:
            raise AnexoInvalido("Arquivo não pôde ser lido.") from exc
        assinaturas = _SIGNATURES[ext]
        if not any(cabecalho.startswith(sig) for sig in assinaturas):
            raise AnexoInvalido(
                "O conteúdo do arquivo não corresponde ao formato informado."
            )
        if ext == "webp" and cabecalho[:4] == b"RIFF":
            # RIFF exige o marcador WEBP na posicao 8.
            try:
                with open(caminho, "rb") as fonte:
                    marca = fonte.read(12)[8:12]
            except OSError as exc:
                raise AnexoInvalido("Arquivo não pôde ser lido.") from exc
            if marca != b"WEBP":
                raise AnexoInvalido(
                    "O conteúdo do arquivo não corresponde ao formato informado."
                )
        return

    if ext in _TEXT_EXTENSIONS:
        # Formatos de container do Office sao ZIP; texto puro nao tem
        # assinatura propria, entao apenas a sanidade binaria e verificada.
        try:
            with open(caminho, "rb") as fonte:
                cabecalho = fonte.read(4)
        except OSError as exc:
            raise AnexoInvalido("Arquivo não pôde ser lido.") from exc
        if ext in {"docx", "xlsx"} and not cabecalho.startswith(b"PK\x03\x04"):
            raise AnexoInvalido(
                "O conteúdo do arquivo não corresponde ao formato informado."
            )
        if ext in {"doc", "xls"} and not (
            cabecalho.startswith(b"\xd0\xcf\x11\xe0")
            or cabecalho.startswith(b"PK\x03\x04")
        ):
            raise AnexoInvalido(
                "O conteúdo do arquivo não corresponde ao formato informado."
            )
        if ext == "txt":
            try:
                fonte_texto = caminho.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                raise AnexoInvalido(
                    "O conteúdo do arquivo não corresponde ao formato informado."
                ) from exc
            if "\x00" in fonte_texto:
                raise AnexoInvalido(
                    "O conteúdo do arquivo não corresponde ao formato informado."
                )
        return

    raise AnexoInvalido("Tipo de arquivo não permitido.")


def nome_unico(pasta: Path, extensao: str, nome_original: Any = "") -> Path:
    """Nome final unico dentro da pasta, com criacao exclusiva.

    Nao sobrescreve arquivo existente e nao depende do instante de gravacao.
    """
    ext = str(extensao or "").lower()
    base = "anexo"
    sufixo = secrets.token_hex(8)
    candidato = pasta / f"{base}_{sufixo}.{ext}"
    tentativas = 0
    while True:
        try:
            with open(candidato, "xb"):
                return candidato
        except FileExistsError:
            sufixo = secrets.token_hex(8)
            candidato = pasta / f"{base}_{sufixo}.{ext}"
            tentativas += 1
            if tentativas > 10:  # pragma: no cover - colisao estatisticamente impossivel
                raise AnexoInvalido(
                    "Não foi possível gerar um nome único para o anexo."
                ) from None


def permissao_restrita(caminho: Path) -> None:
    """Restringe a permissao do arquivo gravado."""
    with contextlib.suppress(OSError):
        os.chmod(caminho, 0o600)


def cifrar_anexo(caminho: Path) -> bool:
    """Cifra o anexo no proprio lugar (atestado e dado de saude). Repetir nao muda nada.

    A troca e atomica e so ocorre depois de conferir que o conteudo volta igual.
    """
    from nucleo.field_crypto import decrypt_text, encrypt_text, is_encrypted

    conteudo = caminho.read_bytes()
    if is_encrypted(conteudo.decode("ascii", "ignore")):
        return False
    codificado = base64.b64encode(conteudo).decode("ascii")
    cifrado = encrypt_text(codificado)
    if decrypt_text(cifrado) != codificado:
        raise RuntimeError("A cifra do anexo nao foi confirmada.")
    temporario = caminho.with_name(f".{caminho.name}.{secrets.token_hex(4)}.tmp")
    try:
        temporario.write_text(cifrado, encoding="ascii")
        permissao_restrita(temporario)
        os.replace(temporario, caminho)
    finally:
        temporario.unlink(missing_ok=True)
    return True


def ler_anexo(caminho: Path) -> bytes:
    """Conteudo original do anexo, cifrado ou gravado antes da cifra."""
    from nucleo.field_crypto import decrypt_text, is_encrypted

    conteudo = caminho.read_bytes()
    texto = conteudo.decode("ascii", "ignore")
    return base64.b64decode(decrypt_text(texto)) if is_encrypted(texto) else conteudo
