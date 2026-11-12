"""Vinculo controlado pelo servidor entre anexo, justificativa e funcionario.

O cliente nunca informa o caminho final do arquivo. O servidor registra o
vinculo em ``justificativa_anexos`` no momento em que grava o upload e usa
esse registro para autorizar a leitura posterior.

Registros legados sem vinculo nao sao apagados: a leitura so e liberada quando
a propriedade ainda pode ser demonstrada (pasta exclusiva do funcionario).
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from pathlib import Path
from typing import Any

from werkzeug.utils import secure_filename


def _slug_nome(valor: Any, fallback: Any = "") -> str:
    """Slug estavel do nome, compativel com o gravador do Portal."""
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    texto = texto.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", texto)[:40].strip("_")
    return slug or f"func_{fallback}"


def _slug_documento(valor: Any, fallback: Any = "") -> str:
    """Slug estavel do nome, compativel com o gravador do Analytics."""
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    texto = texto.encode("ascii", "ignore").decode("ascii")
    slug = secure_filename(texto).strip("._-")
    return slug or f"funcionario_{fallback}"


def registrar_vinculo(
    conn: sqlite3.Connection,
    justificativa_id: Any,
    funcionario_id: Any,
    caminho: Any,
) -> None:
    """Registra o vinculo servidor -> arquivo -> justificativa -> funcionario."""
    rel = str(caminho or "").strip()
    if not rel:
        return
    conn.execute(
        """
        INSERT INTO justificativa_anexos (
            justificativa_id, funcionario_id, caminho, criado_em
        ) VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(justificativa_id) DO UPDATE SET
            funcionario_id=excluded.funcionario_id,
            caminho=excluded.caminho,
            criado_em=CURRENT_TIMESTAMP
        """,
        (int(justificativa_id), int(funcionario_id), rel),
    )


def vinculo_registrado(
    conn: sqlite3.Connection, justificativa_id: Any, caminho: Any
) -> bool:
    """Informa se o servidor registrou este arquivo para a justificativa."""
    rel = str(caminho or "").strip()
    if not rel:
        return False
    row = conn.execute(
        "SELECT caminho FROM justificativa_anexos WHERE justificativa_id=?",
        (int(justificativa_id),),
    ).fetchone()
    if not row:
        return False
    return str(row[0] or "").strip() == rel


def _caminho_dentro(pasta: Path, destino: Path) -> bool:
    try:
        destino.relative_to(pasta)
    except ValueError:
        return False
    return True


def _pastas_do_funcionario(
    raiz: Path, funcionario_id: Any, nome: Any
) -> tuple[Path, ...]:
    fid = int(funcionario_id)
    slug_portal = f"{_slug_nome(nome, fid)}_{fid}"
    return (
        raiz / slug_portal,
        raiz / _slug_documento(nome, fid),
    )


def _slug_documento_unico(conn: sqlite3.Connection, nome: Any) -> bool:
    """Informa se o slug de documento pertence a um unico funcionario."""
    alvo = _slug_documento(nome)
    # _slug_documento sempre retorna um slug ou o fallback não vazio.
    from nucleo.field_crypto import decrypt_text

    linhas = conn.execute("SELECT nome FROM funcionarios WHERE ativo=1").fetchall()
    # Contar pessoas, não nomes distintos: um set ocultaria os homônimos.
    slugs = []
    for linha in linhas:
        try:
            nome_func = decrypt_text(linha[0])
        except Exception:
            nome_func = str(linha[0] or "")
        slugs.append(_slug_documento(nome_func))
    return sum(1 for slug in slugs if slug == alvo) == 1


def anexo_pertenece_ao_funcionario(
    conn: sqlite3.Connection,
    justificativa_id: Any,
    funcionario_id: Any,
    caminho_relativo: Any,
    raiz_documentacao: Path,
    nome_funcionario: Any = "",
) -> bool:
    """Autoriza a leitura do anexo.

    Accepta o vinculo registrado pelo servidor. Para registros legados sem
    vinculo, aceita somente quando o arquivo esta na pasta exclusiva do
    funcionario (formato do Portal) ou em pasta de documento sem colisao de
    nome (formato do Analytics).
    """
    rel = str(caminho_relativo or "").strip()
    if not rel:
        return False
    if vinculo_registrado(conn, justificativa_id, rel):
        return True

    base = Path(rel)
    destino = (base if base.is_absolute() else Path.cwd() / base).resolve()
    raiz = Path(raiz_documentacao).resolve()
    if not _caminho_dentro(raiz, destino):
        return False

    pastas = _pastas_do_funcionario(raiz, funcionario_id, nome_funcionario)
    if any(_caminho_dentro(pasta, destino) for pasta in pastas):
        pasta_documento = pastas[1]
        if destino.parent == pasta_documento:
            return _slug_documento_unico(conn, nome_funcionario)
        return True
    return False
