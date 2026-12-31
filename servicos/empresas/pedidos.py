"""Lista das empresas e fila de trabalho do supervisor.

Usa a tabela ``tenant_provisioning_requests``. A senha provisória fica cifrada
só até o supervisor usá-la; depois é apagada.
"""

from __future__ import annotations

import secrets
import socket
import sqlite3
from typing import Any

from modelos.auditoria_model import log_acao
from nucleo.database import get_conn
from nucleo.field_crypto import decrypt_text, encrypt_text
from nucleo.time_utils import utc_now_iso
from servicos.empresas import configuracao

PENDENTE = "na_fila"
PROCESSANDO = "preparando"
CONCLUIDO = "concluido"
ERRO = "erro"
NOVA_SENHA = "nova_senha"
SUSPENSA = "suspensa"
INSTALADAS = (CONCLUIDO, NOVA_SENHA)
# Pedidos da tela antiga: só viram empresa se o dono confirmar.
ANTIGOS = ("pendente", "processando")

NOME_MAXIMO = 120
_LETRAS = "abcdefghjkmnpqrstuvwxyz"
_NUMEROS = "23456789"


def _senha_provisoria() -> str:
    """Senha fácil de ditar: sem letras parecidas, como 'kfwt-7392-hmqa'."""
    def grupo(simbolos: str) -> str:
        return "".join(secrets.choice(simbolos) for _ in range(4))

    return f"{grupo(_LETRAS)}-{grupo(_NUMEROS)}-{grupo(_LETRAS)}"


def _porta_livre(conn: sqlite3.Connection) -> int:
    usadas = {int(linha["port"]) for linha in conn.execute("SELECT port FROM tenant_provisioning_requests")}
    for porta in range(configuracao.PORTA_INICIAL, configuracao.PORTA_FINAL + 1):
        if porta in usadas:
            continue
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as teste:
            try:
                teste.bind(("127.0.0.1", porta))
            except OSError:
                continue
        return porta
    raise ValueError("Não há mais espaço para empresas neste servidor.")


def criar(nome: str, usuario: str) -> tuple[int, str]:
    """Põe a empresa na fila e devolve o número dela e a senha provisória."""
    nome = " ".join(nome.split())
    if len(nome) > NOME_MAXIMO:
        raise ValueError(f"Use no máximo {NOME_MAXIMO} letras no nome.")
    identificador = configuracao.identificador_do_nome(nome)
    host = configuracao.host(identificador)
    senha = _senha_provisoria()
    agora = utc_now_iso()
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute(
            "SELECT 1 FROM tenant_provisioning_requests WHERE tenant = ?", (identificador,)
        ).fetchone():
            raise ValueError("Já existe uma empresa com esse nome.")
        cursor = conn.execute(
            """
            INSERT INTO tenant_provisioning_requests
                (tenant, domain, port, status, created_by, created_at, updated_at,
                 empresa_nome, admin_password_enc)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                identificador, host, _porta_livre(conn), PENDENTE,
                usuario, agora, agora, nome, encrypt_text(senha),
            ),
        )
        empresa_id = int(cursor.lastrowid or 0)
        log_acao(
            usuario, "CRIAR_EMPRESA", "tenant_provisioning_requests", empresa_id,
            {"identificador": identificador}, conn=conn,
        )
        conn.commit()
    return empresa_id, senha


def _situacao(conn: sqlite3.Connection, empresa_id: int) -> str:
    linha = conn.execute(
        "SELECT status FROM tenant_provisioning_requests WHERE id = ?", (empresa_id,)
    ).fetchone()
    return str(linha["status"]) if linha else ""


def _confirmar_antigo(conn: sqlite3.Connection, empresa_id: int) -> None:
    """Refaz nome, endereço e porta do pedido antigo pelas regras de hoje."""
    linha = conn.execute(
        "SELECT tenant, empresa_nome FROM tenant_provisioning_requests WHERE id = ?", (empresa_id,)
    ).fetchone()
    nome = str(linha["empresa_nome"]).strip() or str(linha["tenant"])
    identificador = configuracao.identificador_do_nome(nome)
    if conn.execute(
        "SELECT 1 FROM tenant_provisioning_requests WHERE tenant = ? AND id <> ?",
        (identificador, empresa_id),
    ).fetchone():
        raise ValueError("Já existe uma empresa com esse nome. Descarte este pedido.")
    conn.execute(
        """
        UPDATE tenant_provisioning_requests
        SET tenant = ?, domain = ?, port = ?, empresa_nome = ? WHERE id = ?
        """,
        (identificador, configuracao.host(identificador), _porta_livre(conn), nome, empresa_id),
    )


def novo_acesso(empresa_id: int, usuario: str) -> str:
    """Gera outra senha provisória.

    Também tenta de novo a criação que falhou e confirma o pedido antigo.
    """
    senha = _senha_provisoria()
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        situacao = _situacao(conn, empresa_id)
        if situacao in ANTIGOS:
            _confirmar_antigo(conn, empresa_id)
            proximo = PENDENTE
        elif situacao in (ERRO, CONCLUIDO):
            proximo = PENDENTE if situacao == ERRO else NOVA_SENHA
        else:
            raise ValueError("Esta empresa não pode receber nova senha agora.")
        conn.execute(
            """
            UPDATE tenant_provisioning_requests
            SET status = ?, message = '', admin_password_enc = ?, updated_at = ?
            WHERE id = ?
            """,
            (proximo, encrypt_text(senha), utc_now_iso(), empresa_id),
        )
        log_acao(
            usuario, "NOVO_ACESSO_EMPRESA", "tenant_provisioning_requests", empresa_id, conn=conn
        )
        conn.commit()
    return senha


def _mudar(
    empresa_id: int, usuario: str, de: tuple[str, ...], para: str, acao: str, recusa: str
) -> None:
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if _situacao(conn, empresa_id) not in de:
            raise ValueError(recusa)
        if para:
            conn.execute(
                """
                UPDATE tenant_provisioning_requests
                SET status = ?, message = '', updated_at = ? WHERE id = ?
                """,
                (para, utc_now_iso(), empresa_id),
            )
        else:
            conn.execute("DELETE FROM tenant_provisioning_requests WHERE id = ?", (empresa_id,))
        log_acao(usuario, acao, "tenant_provisioning_requests", empresa_id, conn=conn)
        conn.commit()


def suspender(empresa_id: int, usuario: str) -> None:
    """Tira a empresa do ar; nada é apagado."""
    _mudar(
        empresa_id, usuario, (CONCLUIDO,), SUSPENSA, "SUSPENDER_EMPRESA",
        "Só dá para suspender uma empresa pronta.",
    )


def reativar(empresa_id: int, usuario: str) -> None:
    _mudar(
        empresa_id, usuario, (SUSPENSA,), CONCLUIDO, "REATIVAR_EMPRESA",
        "Esta empresa não está suspensa.",
    )


def descartar(empresa_id: int, usuario: str) -> None:
    """Tira da lista um pedido que nunca virou empresa."""
    _mudar(
        empresa_id, usuario, (*ANTIGOS, ERRO), "", "DESCARTAR_PEDIDO_EMPRESA",
        "Só dá para descartar um pedido que não virou empresa.",
    )


def reservar_restaurada(identificador: str, nome: str) -> dict[str, Any]:
    """Põe na lista, suspensa, a empresa que vai voltar de um backup."""
    agora = utc_now_iso()
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        linha = conn.execute(
            "SELECT id, status FROM tenant_provisioning_requests WHERE tenant = ?", (identificador,)
        ).fetchone()
        if linha is None:
            conn.execute(
                """
                INSERT INTO tenant_provisioning_requests
                    (tenant, domain, port, status, created_by, created_at, updated_at, empresa_nome)
                VALUES (?, ?, ?, ?, 'restauracao', ?, ?, ?)
                """,
                (
                    identificador, configuracao.host(identificador), _porta_livre(conn),
                    SUSPENSA, agora, agora, nome,
                ),
            )
        elif linha["status"] != SUSPENSA:
            raise ValueError("Suspenda a empresa na tela antes de restaurar o backup dela.")
        log_acao(
            "servidor", "RESTAURAR_EMPRESA", "tenant_provisioning_requests",
            detalhes={"identificador": identificador}, conn=conn,
        )
        conn.commit()
    return next(item for item in listar() if item["tenant"] == identificador)


def listar(*situacoes: str) -> list[dict[str, Any]]:
    """Empresas em ordem de criação, sem a senha."""
    with get_conn() as conn:
        linhas = conn.execute(
            """
            SELECT id, tenant, port, status, message, created_at, empresa_nome
            FROM tenant_provisioning_requests ORDER BY id
            """
        ).fetchall()
    return [dict(linha) for linha in linhas if not situacoes or linha["status"] in situacoes]


def senha_guardada(empresa_id: int) -> str:
    with get_conn() as conn:
        linha = conn.execute(
            "SELECT admin_password_enc FROM tenant_provisioning_requests WHERE id = ?",
            (empresa_id,),
        ).fetchone()
    return decrypt_text(linha["admin_password_enc"]) if linha else ""


def marcar(empresa_id: int, situacao: str, mensagem: str = "") -> None:
    """Registra o andamento; ao terminar, com ou sem sucesso, apaga a senha."""
    agora = utc_now_iso()
    terminou = situacao in (CONCLUIDO, ERRO)
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE tenant_provisioning_requests
            SET status = ?, message = ?, updated_at = ?,
                started_at = CASE WHEN started_at = '' THEN ? ELSE started_at END,
                finished_at = CASE WHEN ? THEN ? ELSE '' END,
                admin_password_enc = CASE WHEN ? THEN '' ELSE admin_password_enc END
            WHERE id = ?
            """,
            (situacao, mensagem[:500], agora, agora, terminou, agora, terminou, empresa_id),
        )
        conn.commit()
