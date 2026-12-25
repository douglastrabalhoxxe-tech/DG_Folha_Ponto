"""Helpers compartilhados pelos testes de cobertura.

Fornece uma sessao administrativa REAL (com sid persistido no banco), para que
os guards de autenticacao/liberao de permissao deixem a requisicao reaching o
corpo da rota.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PERMISSOES_ADMIN = [
    "logs.view",
    "logs.export",
    "logs.stats",
    "system.metrics",
    "ponto.view",
    "ponto.import",
    "contingencia.manage",
    "vales.manage",
    "relatorios.view",
    "relatorios.close",
    "fechamento.manage",
    "permissions.manage",
    "jobs.manage",
    "funcionarios.manage",
    "config.manage",
]


def sid_real(username: str = "admin") -> str:
    """Cria uma sessao persistida real (necessaria para passar dos guards).

    T-04/T-05 do plano: a sessao DEVE existir no servidor (tabela
    ``sessoes_ativas``). Nunca confia em cookie forjado pelo cliente. Retorna
    string vazia se o usuario nao existir no banco ativo ou se a sessao criada
    nao ficar ativa (alguma view pode trocar o caminho do banco durante o
    teste); quem exige sessao real obrigatoria usa ``sid_real_strict``.
    """
    from modelos.sessoes_model import create_session, is_session_active

    try:
        sid = create_session(
            username,
            funcionario_id=None,
            ip="127.0.0.1",
            user_agent="teste-cob",
            channel="web",
        )
    except Exception:
        return ""

    if not sid:
        return ""
    try:
        if not is_session_active(sid):
            return ""
    except Exception:
        return ""
    return sid


def sid_real_strict(*args, **kwargs) -> str:
    """Igual a sid_real(), mas falha alto em vez de seguir sem sessao real.

    T-04/T-05 do plano: sid vazio faria a rota ser exercitada SEM registro
    server-side, e a autorizacao persistida nao seria testada de verdade.
    """
    sid = sid_real(*args, **kwargs)
    assert sid, (
        "sessao real nao foi criada (sid vazio): a rota seria exercitada sem "
        "sessao server-side. Se o teste troca o banco no meio, use "
        "sessao_admin(..., strict=False) com o motivo documentado."
    )
    return sid


def sessao_persistida_cliente(client, username: str, funcionario_id=None) -> str:
    """Instala no cliente de teste um cookie ligado a uma sessao server-side."""
    from modelos.sessoes_model import create_session, is_session_active
    from nucleo.time_utils import utc_now_iso

    sid = create_session(
        username,
        funcionario_id=funcionario_id,
        ip="127.0.0.1",
        user_agent="teste-cookie-sintetico",
        channel="web",
    )
    assert sid, f"Não foi possível criar sessão sintética para {username}"
    assert is_session_active(sid), f"A sessão sintética de {username} não foi persistida"
    with client.session_transaction() as flask_session:
        flask_session.clear()
        flask_session.update(
            {
                "logged_in": True,
                "username": username,
                "sid": sid,
                "last_activity": utc_now_iso(),
                "auth_channel": "web",
            }
        )
        if funcionario_id is not None:
            flask_session["funcionario_id"] = funcionario_id
    return sid


def sessao_admin(
    app,
    *,
    username: str = "admin",
    role: str = "admin",
    fid=None,
    sid: str | None = None,
    strict: bool = True,
):
    """Preenche a sessao Flask com um administrador real.

    Por padrao (``strict=True``) exige um sid persistido de verdade: sem ele o
    teste passaria pelos guards de cliente sem exercitar a autorizacao do
    banco. Use ``strict=False`` SOMENTE em testes que trocam o caminho do banco
    no meio (o usuario pode nao existir na base ativa), com o motivo comentado.
    """
    from flask import session

    session["logged_in"] = True
    session["username"] = username
    session["role"] = role
    session["permissions"] = list(PERMISSOES_ADMIN)
    session["profile_key"] = ""
    if sid is not None:
        session["sid"] = sid
    else:
        session["sid"] = sid_real_strict(username) if strict else sid_real(username)
    session["last_activity"] = datetime.now().isoformat()
    if fid is not None:
        session["funcionario_id"] = fid
    return session


class SessaoAdminReutilizavel:
    """Uma sessão real por varredura, nunca compartilhada entre testes/bases.

    Verifica a persistência antes de reutilizar: logout, revogação e mudança de
    permissões continuam efetivos. Os guards da view não são substituídos.
    """

    def __init__(self):
        self.db_path: str | None = None
        self.sid = ""

    def __call__(self, app):
        from modelos.sessoes_model import is_session_active
        from nucleo.database import get_current_db_path

        path = get_current_db_path()
        if path != self.db_path or not self.sid or not is_session_active(self.sid):
            self.sid = sid_real()
            assert self.sid, "Não foi possível criar a sessão administrativa sintética"
            self.db_path = path
        return sessao_admin(app, sid=self.sid)
