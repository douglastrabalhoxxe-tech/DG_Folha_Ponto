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

    Retorna string vazia se o usuario nao existir no banco ativo (alguma view
    pode trocar o caminho do banco durante o teste).
    """
    from modelos.sessoes_model import create_session

    try:
        return create_session(
            username,
            funcionario_id=None,
            ip="127.0.0.1",
            user_agent="teste-cob",
            channel="web",
        )
    except Exception:
        return ""


def sessao_admin(app, *, username: str = "admin", role: str = "admin", fid=None, sid: str | None = None):
    """Preenche a sessao Flask com um administrador real."""
    from flask import session

    session["logged_in"] = True
    session["username"] = username
    session["role"] = role
    session["permissions"] = list(PERMISSOES_ADMIN)
    session["profile_key"] = ""
    session["sid"] = sid_real(username) if sid is None else sid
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
