import sqlite3
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta
from functools import wraps
from typing import ParamSpec, cast

from flask import (
    Flask,
    current_app,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask.typing import ResponseReturnValue

from modelos.usuarios_model import (
    PONTO_SELF_ADJUST_PERMISSION,
    PORTAL_OCULTAR_VALOR_MES_PERMISSION,
    PORTAL_PONTO_PERMISSION,
    get_user_permissions,
)

PORTAL_EMPLOYEE_PERMISSIONS = {
    PORTAL_PONTO_PERMISSION,
    PORTAL_OCULTAR_VALOR_MES_PERMISSION,
    PONTO_SELF_ADJUST_PERMISSION,
}

P = ParamSpec("P")


class PortalSessionInvalidError(PermissionError):
    """A sessao alegava ser do portal, mas nao corresponde mais ao servidor."""


def wants_json_response() -> bool:
    """True para APIs / clientes que preferem JSON em vez de HTML."""
    path = request.path or ""
    if (
        path.startswith("/api/")
        or path.startswith("/apispec")
        or path == "/apispec.json"
    ):
        return True
    # fetch/XHR costuma marcar explicitamente
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return True
    # So JSON se o cliente preferir application/json *acima* de text/html.
    # Navegacao normal (text/html ou */*) deve receber a pagina amigavel.
    accept = request.accept_mimetypes
    json_q = accept["application/json"]
    html_q = accept["text/html"]
    return bool(json_q and json_q > html_q)


def access_denied(
    message: str | None = None,
    *,
    detail: str | None = None,
    error_code: str = "Acesso negado",
) -> ResponseReturnValue:
    """
    Resposta 403 amigavel para navegacao HTML (logo da empresa + texto)
    e JSON para rotas /api/.
    """
    title = message or "O usuário não tem permissão para isso"
    help_text = detail or "Contate o setor de RH/Admin para obter acesso."

    if wants_json_response():
        from nucleo.api_response import api_error

        # T4: schema padrao { ok, error, message, detail }
        return api_error(
            str(error_code or "acesso_negado"),
            title,
            status=403,
            detail=help_text,
        )

    empresa: dict[str, object] = {}
    try:
        from modelos.empresa_model import get_empresa

        empresa = get_empresa() or {}
    except Exception:
        empresa = {}

    return (
        render_template(
            "acesso_negado.html",
            empresa=empresa,
            message=title,
            detail=help_text,
        ),
        403,
    )


def extract_bearer_token() -> str | None:
    """Extrai token do header Authorization: Bearer <token>."""
    auth = (request.headers.get("Authorization") or "").strip()
    if not auth:
        return None
    parts = auth.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def _hydrate_session_from_server_row(
    row: Mapping[str, object], *, via: str = "cookie", presented_token: str = ""
) -> bool:
    """
    Popula session Flask a partir de sessoes_ativas (cookie sid ou Bearer).

    Permite que is_admin/has_permission/etc. continuem lendo session.*
    """
    username = str(row.get("username") or "").strip()
    sid = str(presented_token or session.get("sid") or "").strip()
    if not username or not sid:
        return False

    role = "padrao"
    funcionario_id = row.get("funcionario_id")
    user: sqlite3.Row | None = None
    try:
        from nucleo.database import get_conn

        with get_conn() as conn:
            user = conn.execute(
                """
                SELECT username, role, funcionario_id, profile_key,
                       must_change_password
                FROM usuarios WHERE username=?
                """,
                (username,),
            ).fetchone()
        if not user:
            return False
        role = str(user["role"] or "padrao")
        if funcionario_id in (None, "", 0, "0"):
            funcionario_id = user["funcionario_id"]
    except Exception:
        return False

    permissions = get_user_permissions(username) or []
    session["logged_in"] = True
    session["username"] = username
    session["role"] = role
    session["funcionario_id"] = funcionario_id
    session["permissions"] = permissions
    session["profile_key"] = str(user["profile_key"] or "")
    session["must_change_password"] = bool(user["must_change_password"])
    # O valor persistido é um digest e nunca pode virar credencial/cookie.
    session["sid"] = sid
    session["last_activity"] = datetime.now().isoformat()
    session["auth_via"] = via
    session["auth_channel"] = str(row.get("channel") or "api").strip().lower()
    session["client_name"] = str(row.get("client_name") or "")[:120]
    # O before_request sincroniza o escopo antes de o decorator autenticar
    # Bearer. Atualize tambem o contexto thread-local aqui para que consultas
    # da mesma requisicao usem o usuario que acabou de ser autenticado.
    from nucleo.database import set_current_session

    session_employee = session.get("funcionario_id")
    set_current_session(
        username,
        role,
        session_employee if isinstance(session_employee, (int, str)) else None,
    )
    g.auth_via = via
    g.auth_channel = session["auth_channel"]
    g.client_name = session["client_name"]
    g.session_id = row.get("id")
    return True


def try_authenticate_bearer() -> bool:
    """
    Se houver Authorization: Bearer valido, hidrata session e retorna True.
    Token invalido/expirado/revogado -> False (caller devolve 401).
    Sem header Bearer -> False sem erro (deixa cookie).
    """
    token = extract_bearer_token()
    if not token:
        return False
    try:
        from modelos.sessoes_model import (
            get_session_row_by_token,
            is_access_token_valid,
            touch_session,
        )

        row = get_session_row_by_token(token)
        if not row or not is_access_token_valid(row):
            return False
        if not _hydrate_session_from_server_row(
            row,
            via="bearer",
            presented_token=token,
        ):
            return False
        touch_session(token)
        return True
    except Exception:
        current_app.logger.exception("Falha ao autenticar Bearer")
        return False


def _api_unauthorized(
    message: str = "Não autenticado", error: str = "nao_autenticado"
) -> ResponseReturnValue:
    from nucleo.api_response import api_error

    return api_error(error, message, status=401)


def _invalidate_revoked_session() -> ResponseReturnValue | None:
    """Invalida cookie se a sessao server-side foi revogada (outro aparelho).

    R-02: cookie sem ``sid`` nao representa sessao persistida e nao pode mais
    ser aceito. Qualquer login valido cria a sessao no servidor antes de
    autenticar o cookie; um cookie sem ``sid`` e, portanto, legado ou forjado.
    Credenciais de dispositivo (Bearer) nao passam por este caminho.
    """
    token = session.get("sid")
    if not token:
        session.clear()
        if request.path.startswith("/api/"):
            return _api_unauthorized(
                "Sessão expirada. Faça novo login.",
                error="sessao_sem_registro",
            )
        if request.path.startswith("/app/funcionario") or request.path.startswith(
            "/meu-ponto"
        ):
            return redirect(url_for("funcionario_app_login"))
        return redirect(url_for("login"))
    try:
        from modelos.sessoes_model import is_session_active, touch_session

        if not is_session_active(token):
            session.clear()
            if request.path.startswith("/api/"):
                return _api_unauthorized(
                    "Sessão encerrada neste aparelho",
                    error="sessao_revogada",
                )
            if request.path.startswith("/app/funcionario") or request.path.startswith(
                "/meu-ponto"
            ):
                return redirect(url_for("funcionario_app_login"))
            return redirect(url_for("login"))
        touch_session(token)
    except Exception:
        # Autorizacao e revogacao sao controles de seguranca: uma falha no
        # SQLite nao pode transformar a sessao em implicitamente valida.
        current_app.logger.exception("Falha ao validar a sessao server-side")
        if request.path.startswith("/api/"):
            from nucleo.api_response import api_error

            return api_error(
                "sessao_indisponivel",
                "Não foi possível validar sua sessão. Tente novamente.",
                status=503,
            )
        return (
            render_template(
                "error.html",
                message="Não foi possível validar sua sessão. Tente novamente em instantes.",
            ),
            503,
        )
    return None


def login_required[**P](
    f: Callable[P, ResponseReturnValue],
) -> Callable[P, ResponseReturnValue]:
    @wraps(f)
    def decorated(*args: P.args, **kwargs: P.kwargs) -> ResponseReturnValue:
        # T7: Authorization Bearer tem prioridade sobre cookie de sessao.
        if extract_bearer_token():
            if not try_authenticate_bearer():
                return _api_unauthorized(
                    "Access token inválido, expirado ou revogado",
                    error="token_invalido",
                )
            # Access TTL em sessoes_ativas.access_expires_at; sem timeout de cookie.
            forced = _enforce_password_change()
            return forced if forced is not None else f(*args, **kwargs)

        if "logged_in" not in session:
            if request.path.startswith("/api/"):
                return _api_unauthorized()
            if request.path.startswith("/app/funcionario"):
                return redirect(url_for("funcionario_app_login"))
            return redirect(url_for("login"))

        revoked = _invalidate_revoked_session()
        if revoked is not None:
            return revoked

        last_activity = session.get("last_activity")
        if last_activity:
            try:
                last = datetime.fromisoformat(str(last_activity))
                is_funcionario_app = (
                    request.path.startswith("/app/funcionario")
                    or request.path.startswith("/meu-ponto")
                ) and not is_admin()
                config = cast(Mapping[str, object], current_app.config)
                timeout_value = (
                    config.get(
                        "FUNCIONARIO_APP_SESSION_TIMEOUT_MINUTES",
                        config.get("SESSION_TIMEOUT_MINUTES", 10),
                    )
                    if is_funcionario_app
                    else config.get("SESSION_TIMEOUT_MINUTES", 10)
                )
                timeout_minutes = int(str(timeout_value))
                if datetime.now() - last > timedelta(minutes=timeout_minutes):
                    try:
                        from modelos.sessoes_model import revoke_session

                        revoke_session(session.get("sid") or "", reason="timeout")
                    except Exception:
                        pass
                    session.clear()
                    if request.path.startswith("/api/"):
                        return _api_unauthorized(
                            "Sessão expirada por inatividade",
                            error="sessao_expirada",
                        )
                    if request.path.startswith(
                        "/app/funcionario"
                    ) or request.path.startswith("/meu-ponto"):
                        return redirect(url_for("funcionario_app_login"))
                    return redirect(url_for("login"))
            except Exception:
                pass

        session["last_activity"] = datetime.now().isoformat()
        session.setdefault("auth_via", "cookie")
        session.setdefault("auth_channel", "web")
        g.auth_via = session.get("auth_via") or "cookie"
        g.auth_channel = session.get("auth_channel") or "web"
        g.client_name = session.get("client_name") or ""
        forced = _enforce_password_change()
        return forced if forced is not None else f(*args, **kwargs)

    return decorated


def _enforce_password_change():
    # A troca obrigatoria fica reservada a senha inicial do admin tecnico.
    # Senhas definidas pelo administrador para outras contas sao permanentes.
    if not session.get("must_change_password") or not is_super_admin():
        return None
    allowed = {"/logout", "/conta/seguranca", "/api/v1/conta/senha"}
    if request.path in allowed or request.path.startswith("/static/"):
        return None
    if request.path.startswith("/api/"):
        from nucleo.api_response import api_error

        return api_error(
            "troca_senha_obrigatoria",
            "Troque a senha temporaria antes de continuar.",
            status=428,
        )
    return redirect(url_for("conta_seguranca"))


def is_admin() -> bool:
    return str(session.get("role") or "").strip().lower() == "admin"


def is_super_admin() -> bool:
    return is_admin() and str(session.get("username") or "").lower() == "admin"


def is_reserved_admin_username(username: object) -> bool:
    """Identifica o nome técnico do superadministrador sem aceitar aliases."""
    return str(username or "").strip().casefold() == "admin"


def can_change_privileged_role(
    current_role: object | None,
    requested_role: object | None,
) -> bool:
    """Somente um ator com role admin altera qualquer lado da fronteira admin."""
    roles = {
        str(role or "").strip().casefold()
        for role in (current_role, requested_role)
        if role is not None
    }
    return "admin" not in roles or is_admin()


def can_delegate_permissions(requested_permissions: Iterable[object]) -> bool:
    """Limita o gestor delegado a um conjunto estritamente inferior ao seu."""
    if is_admin():
        return True
    if is_portal_employee():
        return False

    username = str(session.get("username") or "").strip()
    if not username:
        return False
    actor_permissions = {
        str(permission).strip()
        for permission in get_user_permissions(username)
        if str(permission).strip()
    }
    if "permissions.manage" not in actor_permissions:
        return False

    # A autoridade de delegar nunca pode ser replicada por um gestor padrao.
    actor_permissions.discard("permissions.manage")
    requested = {
        str(permission).strip()
        for permission in requested_permissions
        if str(permission).strip()
    }
    return requested <= actor_permissions


def deny_privilege_change(
    operation: str,
    *,
    target_user_id: int | str | None = None,
    current_role: object | None = None,
    requested_role: object | None = None,
    requested_permissions: Iterable[object] | None = None,
    reason: str = "privilege_boundary",
) -> ResponseReturnValue:
    """Audita e nega uma tentativa de atravessar a fronteira administrativa."""
    from modelos.auditoria_model import log_acao
    from nucleo.api_response import api_error

    permissions = {
        str(permission).strip()
        for permission in (requested_permissions or [])
        if str(permission).strip()
    }
    technical_target_id: int | str | None = target_user_id
    try:
        if target_user_id not in (None, ""):
            technical_target_id = int(str(target_user_id))
    except (TypeError, ValueError):
        technical_target_id = None

    try:
        logged = log_acao(
            str(session.get("username") or "desconhecido"),
            "DENY_PRIVILEGE_CHANGE",
            "usuarios",
            registro_id=technical_target_id,
            detalhes={
                "operation": str(operation or "unknown")[:64],
                "reason": str(reason or "privilege_boundary")[:64],
                "current_role": str(current_role or "").strip().casefold()[:16],
                "requested_role": str(requested_role or "").strip().casefold()[:16],
                "requested_permission_count": len(permissions),
            },
            raise_on_error=True,
        )
        if not logged:
            raise RuntimeError("A auditoria recusou o evento de negacao.")
    except Exception:
        current_app.logger.exception(
            "Tentativa privilegiada bloqueada, mas a auditoria esta indisponivel"
        )
        return api_error(
            "auditoria_indisponivel",
            "Operação bloqueada porque a auditoria não está disponível.",
            status=503,
        )
    return access_denied(
        "Alteração administrativa não autorizada",
        detail="Somente um administrador pode alterar administradores ou delegar autoridade equivalente/superior.",
        error_code="privilege_change_denied",
    )


def get_session_funcionario_id() -> int | None:
    raw = session.get("funcionario_id")
    if raw in (None, "", 0, "0"):
        return None
    try:
        return int(str(raw))
    except (TypeError, ValueError):
        return None


def is_portal_employee() -> bool:
    """
    Usuario padrao vinculado a um funcionario.

    Regra de produto: esse perfil NUNCA acessa o painel administrativo
    (desktop, mobile ou APK). So portal do funcionario + bater ponto.
    """
    if not session.get("logged_in"):
        return False
    if is_admin():
        return False
    return get_session_funcionario_id() is not None


def portal_home_url(funcionario_id: int | str | None = None) -> str | None:
    fid = funcionario_id if funcionario_id is not None else get_session_funcionario_id()
    if not fid:
        return None
    return url_for("funcionario_app_home", fid=int(fid))


def redirect_to_portal(
    funcionario_id: int | str | None = None,
) -> ResponseReturnValue:
    dest = portal_home_url(funcionario_id)
    if dest:
        return redirect(dest)
    return redirect(url_for("funcionario_app_login"))


def redirect_after_login() -> ResponseReturnValue:
    """Destino pos-login unificado para /login e APK."""
    if session.get("must_change_password") and is_super_admin():
        return redirect(url_for("conta_seguranca"))
    if is_admin():
        return redirect(url_for("dashboard"))
    if is_portal_employee():
        return redirect_to_portal()

    # Todo operador com acesso dedicado recebe uma home coerente com seu perfil.
    if get_permissions():
        return redirect(url_for("trabalho_home"))
    # Sem destino valido: nao liberar dashboard admin.
    session.clear()
    return redirect(url_for("login"))


def _path_allowed_for_portal_employee(path: str) -> bool:
    if not path:
        return False

    exact_allowed = {
        "/",
        "/login",
        "/logout",
        "/conta/seguranca",
        "/api/v1/conta/senha",
        "/health",
        "/api/health",
        "/favicon.ico",
    }
    if path in exact_allowed:
        return True

    prefixes = (
        "/static/",
        "/app/funcionario",
        "/meu-ponto",
        "/portal-funcionario",
        "/tablet/ponto",
        "/api/tablet-piloto",
        "/api/portal/",
        "/api/auth/",
        "/api/v1/auth/",
        "/api/v1/funcionarios",
        "/api/v1/dispositivos",
        "/api/v1/ponto",
        "/api/v1/portal",
        "/api/v1/relatorios",
        "/api/sessoes",
        "/api/v1/sessoes",
        "/api/v1/vales",
        "/api/v1/system/health",
        "/relatorio/imprimir/",
        "/api/relatorio/assinatura/",
        "/recibo/vale/",
        "/comprovante/",
    )
    return any(path == p.rstrip("/") or path.startswith(p) for p in prefixes)


def enforce_portal_employee_isolation() -> ResponseReturnValue | None:
    """
    Bloqueia painel admin para usuario padrao com funcionario vinculado.

    Deve ser registrado em before_request da aplicacao.
    """
    # T7: Bearer precisa hidratar session antes do guard (before_request
    # roda antes de login_required). Token invalido nao bloqueia aqui —
    # login_required devolve 401 na view.
    if extract_bearer_token() and not session.get("logged_in"):
        try_authenticate_bearer()

    if not is_portal_employee():
        return None

    path = request.path or "/"

    # Ja logado no portal: login admin nao deve reabrir o painel.
    if path in ("/login", "/") or path.startswith("/dashboard"):
        return redirect_to_portal()

    if _path_allowed_for_portal_employee(path):
        return None

    if path.startswith("/api/"):
        from nucleo.api_response import api_error

        return api_error(
            "portal_isolado",
            "Acesso restrito. Usuarios padrao devem usar o portal do funcionario.",
            status=403,
        )

    return redirect_to_portal()


def register_access_guards(app: Flask) -> None:
    def _portal_employee_guard() -> ResponseReturnValue | None:
        # Não acessar session para arquivos estáticos (evita Vary: Cookie em Flask 3.1+)
        if request.path.startswith("/static/"):
            return None
        return enforce_portal_employee_isolation()

    app.before_request(_portal_employee_guard)


def can_access_analytics() -> bool:
    return has_permission("analytics.view")


def get_permissions() -> set[str]:
    cached_permissions = session.get("permissions")
    if cached_permissions is not None:
        values = cast(Iterable[object], cached_permissions)
        return {str(value) for value in values}

    username = str(session.get("username") or "").strip()
    if not username:
        return set()

    permissions = get_user_permissions(username) or []
    session["permissions"] = permissions
    return {str(permission) for permission in permissions}


def has_permission(permission: str) -> bool:
    if is_super_admin():
        return True
    # O funcionario do portal continua isolado das permissoes administrativas.
    # Somente permissoes explicitamente destinadas ao portal podem ser usadas.
    if is_portal_employee() and permission not in PORTAL_EMPLOYEE_PERMISSIONS:
        return False
    return permission in get_permissions()


def has_current_permission(permission: str) -> bool:
    """Consulta a permissao persistida, sem confiar no cache da sessao."""
    if is_super_admin():
        return True
    if is_portal_employee() and permission not in PORTAL_EMPLOYEE_PERMISSIONS:
        return False
    username = str(session.get("username") or "").strip()
    if not username:
        return False
    return permission in set(get_user_permissions(username) or [])


def require_validated_session_permission(permission: str) -> ResponseReturnValue | None:
    """Autoriza ramos administrativos de rotas que tambem aceitam dispositivos.

    Diferentemente de has_permission, exige uma sessao persistida ativa e
    atualiza a identidade antes de avaliar qualquer privilegio do cookie.
    """
    from modelos.sessoes_model import (
        get_session_row_by_token,
        is_access_token_valid,
        revoke_session,
        touch_session,
    )
    from nucleo.api_response import api_error
    from nucleo.database import get_conn
    from nucleo.security_integrity import verify_user_integrity

    authorization = (request.headers.get("Authorization") or "").strip()
    bearer_present = bool(authorization and authorization.split(None, 1)[0].lower() == "bearer")
    bearer = extract_bearer_token()
    token = bearer if bearer_present else str(session.get("sid") or "").strip()
    cookie_username = str(session.get("username") or "").strip()

    def unauthorized() -> ResponseReturnValue:
        # Um Bearer invalido nunca pode aproveitar o cookie; tambem nao precisa
        # apagar uma sessao cookie independente que ainda seja valida.
        if not bearer_present:
            session.clear()
        return _api_unauthorized(
            "Sessao invalida, expirada ou revogada. Entre novamente.",
            error="sessao_invalida",
        )

    if not token or (not bearer_present and (not session.get("logged_in") or not cookie_username)):
        return unauthorized()
    try:
        row = get_session_row_by_token(token)
        if not row or not is_access_token_valid(row):
            return unauthorized()
        username = str(row.get("username") or "").strip()
        if not username or (not bearer_present and username != cookie_username):
            return unauthorized()

        with get_conn() as conn:
            user = conn.execute(
                "SELECT * FROM usuarios WHERE username=?", (username,),
            ).fetchone()
        if not user or not verify_user_integrity(user)["ok"]:
            return unauthorized()

        if not bearer_present:
            try:
                last_seen = datetime.fromisoformat(str(row.get("last_seen_at") or ""))
            except ValueError:
                return unauthorized()
            timeout = int(str(current_app.config.get("SESSION_TIMEOUT_MINUTES", 10)))
            if datetime.now(last_seen.tzinfo) - last_seen > timedelta(minutes=timeout):
                revoke_session(token, reason="timeout")
                return unauthorized()

        # O vinculo atual prevalece sobre o snapshot antigo da sessao.
        identity = dict(row)
        employee_id = user["funcionario_id"]
        identity["funcionario_id"] = None if employee_id in (None, "", 0, "0") else employee_id
        if not _hydrate_session_from_server_row(
            identity, via="bearer" if bearer_present else "cookie", presented_token=token,
        ):
            return api_error(
                "sessao_indisponivel", "Nao foi possivel validar sua sessao. Tente novamente.",
                status=503,
            )
        # Reconfere revogacao/authz_version depois das leituras da identidade.
        if not touch_session(token):
            return unauthorized()
        forced = _enforce_password_change()
        if forced is not None:
            return forced
        if not has_current_permission(permission):
            return access_denied()
        return None
    except Exception:
        current_app.logger.exception("Falha ao validar sessao administrativa")
        return api_error(
            "sessao_indisponivel", "Nao foi possivel validar sua sessao. Tente novamente.",
            status=503,
        )


def get_validated_portal_funcionario_id() -> int | None:
    """Valida SID, expiracao e vinculo persistido da sessao do portal."""
    if not is_portal_employee():
        return None

    sid = str(session.get("sid") or "").strip()
    username = str(session.get("username") or "").strip()
    funcionario_id = get_session_funcionario_id()
    if not sid or not username or funcionario_id is None:
        session.clear()
        raise PortalSessionInvalidError("Sessao do portal invalida ou expirada.")

    try:
        from modelos.sessoes_model import (
            get_session_row_by_token,
            is_access_token_valid,
            revoke_session,
            touch_session,
        )
        from nucleo.database import get_conn

        row = get_session_row_by_token(sid)
        if not row or not is_access_token_valid(row):
            session.clear()
            raise PortalSessionInvalidError("Sessao do portal invalida ou expirada.")

        user: sqlite3.Row | None = None
        with get_conn() as conn:
            user = conn.execute(
                """
                SELECT username, role, funcionario_id
                FROM usuarios
                WHERE username=?
                """,
                (username,),
            ).fetchone()

        row_map = cast(Mapping[str, object], row)
        row_funcionario_id = row_map.get("funcionario_id")
        user_funcionario_id = cast(object, user["funcionario_id"]) if user else None
        vinculo_valido = bool(
            user
            and str(row_map.get("username") or "").strip() == username
            and str(cast(object, user["role"]) or "").strip().lower() != "admin"
            and row_funcionario_id not in (None, "", 0, "0")
            and user_funcionario_id not in (None, "", 0, "0")
            and int(str(row_funcionario_id)) == funcionario_id
            and int(str(user_funcionario_id)) == funcionario_id
        )
        if not vinculo_valido:
            session.clear()
            raise PortalSessionInvalidError("Vinculo atual do portal nao e valido.")

        config = cast(Mapping[str, object], current_app.config)
        timeout_minutes = int(str(
            config.get(
                "FUNCIONARIO_APP_SESSION_TIMEOUT_MINUTES",
                config.get("SESSION_TIMEOUT_MINUTES", 10),
            )
        ))
        last_seen_at = datetime.fromisoformat(str(row_map.get("last_seen_at") or ""))
        if datetime.now() - last_seen_at > timedelta(minutes=timeout_minutes):
            revoke_session(sid, reason="timeout")
            session.clear()
            raise PortalSessionInvalidError("Sessao do portal expirada por inatividade.")
        if not touch_session(sid):
            session.clear()
            raise PortalSessionInvalidError("Sessao do portal invalida ou expirada.")
    except PortalSessionInvalidError:
        raise
    except Exception as exc:
        session.clear()
        raise PortalSessionInvalidError(
            "Nao foi possivel validar a sessao do portal."
        ) from exc

    session["last_activity"] = datetime.now().isoformat()
    return int(funcionario_id)


def permission_required(
    permission: str,
) -> Callable[[Callable[P, ResponseReturnValue]], Callable[P, ResponseReturnValue]]:
    def decorator(
        f: Callable[P, ResponseReturnValue],
    ) -> Callable[P, ResponseReturnValue]:
        @wraps(f)
        @login_required
        def decorated(*args: P.args, **kwargs: P.kwargs) -> ResponseReturnValue:
            if is_super_admin() or has_permission(permission):
                return f(*args, **kwargs)
            return access_denied(
                "O usuário não tem permissão para isso",
                detail="Contate o setor de RH/Admin para obter acesso.",
                error_code=f"Sem permissão: {permission}",
            )

        return decorated

    return decorator


def admin_required[**P](
    f: Callable[P, ResponseReturnValue],
) -> Callable[P, ResponseReturnValue]:
    """Exige role admin (nao apenas permissao dedicada)."""

    @wraps(f)
    @login_required
    def decorated(*args: P.args, **kwargs: P.kwargs) -> ResponseReturnValue:
        if is_admin():
            return f(*args, **kwargs)
        if wants_json_response():
            return access_denied(
                "Acesso restrito a administradores",
                error_code="Acesso restrito a administradores",
            )
        if is_portal_employee():
            return redirect_to_portal()
        return access_denied(
            "O usuário não tem permissão para isso",
            detail="Contate o setor de RH/Admin para obter acesso.",
            error_code="Acesso restrito a administradores",
        )

    return decorated


def update_activity() -> None:
    if "logged_in" in session:
        session["last_activity"] = datetime.now().isoformat()
