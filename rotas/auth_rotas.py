from typing import Any, cast
import logging
import os
import traceback
from datetime import datetime
from flask import (
    render_template,
    request,
    redirect,
    url_for,
    session,
    jsonify,
    make_response,
)
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from nucleo.auth import (
    access_denied,
    can_change_privileged_role,
    can_delegate_permissions,
    deny_privilege_change,
    login_required,
    is_super_admin,
    has_permission,
    is_portal_employee,
    is_reserved_admin_username,
    redirect_after_login,
    redirect_to_portal,
    extract_bearer_token,
)
from nucleo.api_response import api_error, api_ok, api_v1_error, api_v1_ok
from modelos.empresa_model import get_empresa
from modelos.usuarios_model import (
    verificar_login,
    add_usuario,
    update_usuario,
    get_usuarios,
    delete_usuario,
    get_permission_catalog,
    get_permission_profile,
    get_permission_profiles,
    get_usuario_by_id,
    get_user_permissions,
    replace_permissions,
    change_own_password,
)
from modelos.auditoria_model import log_acao
from nucleo.security_integrity import (
    LoginBlockedError,
    PasswordPolicyError,
    SecurityIntegrityError,
)
from nucleo.utils import rows_to_list

logger = logging.getLogger(__name__)

# Limiter é inicializado sem app; será vinculado em init_auth_routes
_limiter = None


def get_limiter():
    return _limiter


def _resolve_rate_limit_storage_uri():
    return os.getenv("RATELIMIT_STORAGE_URI") or os.getenv("REDIS_URL") or "memory://"


def _csrf_presente_e_valido() -> bool:
    """Informa se a requisição traz um token CSRF válido (R-06)."""
    token = request.headers.get("X-CSRFToken") or request.form.get("csrf_token")
    if not token:
        data = cast(dict[str, Any], request.get_json(silent=True) or {})
        token = str(data.get("csrf_token") or "").strip()
    if not token:
        return False
    try:
        from flask_wtf.csrf import validate_csrf

        validate_csrf(token)
    except Exception:
        return False
    return True


def init_auth_routes(app: Any):
    global _limiter
    storage_uri = _resolve_rate_limit_storage_uri()
    production = str(os.getenv("FLASK_ENV") or "").lower() == "production"
    allow_memory = str(
        os.getenv("FOLHA_PONTO_ALLOW_MEMORY_RATELIMIT") or ""
    ).lower() in {
        "1",
        "true",
        "yes",
    }
    if production and storage_uri.startswith("memory://") and not allow_memory:
        raise RuntimeError(
            "Produção exige rate limit persistente/distribuído. Configure REDIS_URL "
            "ou RATELIMIT_STORAGE_URI."
        )
    _limiter = Limiter(
        get_remote_address,
        app=app,
        default_limits=[],
        storage_uri=storage_uri,
        swallow_errors=not production,
        in_memory_fallback_enabled=not production,
    )

    @app.route("/login", methods=["GET", "POST"])
    @_limiter.limit(os.getenv("FOLHA_PONTO_LOGIN_RATE", "8 per minute"))
    def login():
        # Sessao ja autenticada: nunca mostrar o login admin ao funcionario do portal
        if request.method == "GET" and session.get("logged_in"):
            return redirect_after_login()

        error = None
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = (
                request.form.get("password", "").strip()
                or request.form.get("senha", "").strip()
            )
            if not username or not password:
                error = "Usuário e senha são obrigatórios."
            else:
                try:
                    user_data = verificar_login(
                        username,
                        password,
                        origin=request.remote_addr or "",
                    )
                    if user_data:
                        # R-02: a sessao persistida e criada e confirmada antes
                        # de o cookie ser considerado autenticado. Se a criacao
                        # falhar, nenhum estado autenticado permanece.
                        try:
                            from modelos.sessoes_model import create_session

                            sid = create_session(
                                username,
                                funcionario_id=user_data.get("funcionario_id"),
                                ip=request.remote_addr or "",
                                user_agent=request.headers.get("User-Agent", ""),
                                channel="web",
                            )
                        except Exception:
                            logger.exception(
                                "Falha ao registrar sessao ativa no login admin"
                            )
                            session.clear()
                            error = (
                                "Não foi possível registrar sua sessão. "
                                "Tente novamente em instantes."
                            )
                            return (
                                render_template(
                                    "login.html",
                                    error=error,
                                    empresa=get_empresa(),
                                ),
                                503,
                            )
                        session.clear()
                        session.permanent = True
                        session["logged_in"] = True
                        session["username"] = username
                        session["role"] = user_data.get("role", "padrao")
                        session["funcionario_id"] = user_data.get("funcionario_id")
                        session["permissions"] = user_data.get("permissions", [])
                        session["profile_key"] = user_data.get("profile_key", "")
                        session["must_change_password"] = bool(
                            user_data.get("must_change_password")
                        )
                        session["last_activity"] = datetime.now().isoformat()
                        session["sid"] = sid
                        logger.info(
                            "Login bem-sucedido: user=%s role=%s fid=%s ip=%s",
                            username,
                            session.get("role"),
                            session.get("funcionario_id"),
                            request.remote_addr,
                        )
                        log_acao(
                            username,
                            "LOGIN",
                            "usuarios",
                            detalhes={"ip": request.remote_addr},
                        )
                        return redirect_after_login()
                    logger.warning(
                        "Falha de login: user=%s ip=%s", username, request.remote_addr
                    )
                    error = "Usuário ou senha inválidos."
                except LoginBlockedError:
                    logger.warning(
                        "Login bloqueado: user=%s ip=%s", username, request.remote_addr
                    )
                    error = "Usuario ou senha invalidos."
                except SecurityIntegrityError:
                    logger.critical(
                        "Login bloqueado por integridade invalida: user=%s ip=%s",
                        username,
                        request.remote_addr,
                    )
                    error = "Conta bloqueada por falha de integridade. Verifique os alertas de segurança."
        response = make_response(
            render_template("login.html", error=error, empresa=get_empresa())
        )
        response.headers["Cache-Control"] = (
            "no-store, no-cache, must-revalidate, max-age=0"
        )
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        return response

    @app.route("/logout", methods=["POST"])
    def logout():
        username = session.get("username")
        logger.info("Logout: user=%s ip=%s", username, request.remote_addr)
        try:
            from modelos.sessoes_model import revoke_session

            revoke_session(session.get("sid") or "", reason="logout")
        except Exception:
            pass
        if username:
            log_acao(username, "LOGOUT", "usuarios")
        session.clear()
        return redirect(url_for("login"))

    # ------------------------------------------------------------------
    # T7 — Auth API (Bearer opaco + refresh); web/TWA continua no cookie
    # ------------------------------------------------------------------
    @app.route("/api/v1/auth/login", methods=["POST"])
    @app.route("/api/auth/login", methods=["POST"])
    @_limiter.limit(os.getenv("FOLHA_PONTO_API_LOGIN_RATE", "8 per minute"))
    def api_auth_login():
        """
        Login JSON com tokens opacos.
        ---
        tags:
          - Autenticação API
        parameters:
          - in: body
            name: body
            required: true
            schema:
              type: object
              required: [username, password]
              properties:
                username: {type: string}
                password: {type: string}
                client_name: {type: string, description: Nome do app/cliente}
        responses:
          200:
            description: Tokens emitidos
          401:
            description: Credenciais inválidas
        """
        data = cast(dict[str, Any], request.get_json(silent=True) or {})
        username = str(data.get("username") or "").strip()
        password = str(data.get("password") or data.get("senha") or "").strip()
        client_name = str(data.get("client_name") or data.get("client") or "")[:120]
        if not username or not password:
            return api_error(
                "campos_obrigatorios",
                "Usuário e senha são obrigatórios.",
                status=400,
            )
        try:
            user_data = verificar_login(
                username,
                password,
                origin=request.remote_addr or "",
            )
        except LoginBlockedError:
            return api_error(
                "credenciais_invalidas",
                "Usuario ou senha invalidos.",
                status=401,
            )
        except SecurityIntegrityError:
            return api_error(
                "integridade_invalida",
                "Conta bloqueada por falha de integridade.",
                status=403,
            )
        if not user_data:
            return api_error(
                "credenciais_invalidas",
                "Usuário ou senha inválidos.",
                status=401,
            )

        role = user_data.get("role", "padrao")
        funcionario_id = user_data.get("funcionario_id")
        permissions = user_data.get("permissions", [])
        profile_key = user_data.get("profile_key", "")
        must_change_password = bool(user_data.get("must_change_password"))
        try:
            from modelos.sessoes_model import create_session

            tokens = create_session(
                username,
                funcionario_id=funcionario_id,
                ip=request.remote_addr or "",
                user_agent=request.headers.get("User-Agent", ""),
                channel="api",
                client_name=client_name,
                with_refresh=True,
            )
        except Exception:
            logger.exception("Falha ao criar sessao API no login")
            return api_error(
                "sessao_falhou",
                "Não foi possível criar a sessão.",
                status=500,
            )

        log_acao(
            username,
            "LOGIN_API",
            "usuarios",
            detalhes={
                "ip": request.remote_addr,
                "client_name": client_name,
                "channel": "api",
            },
        )
        logger.info(
            "Login API: user=%s role=%s fid=%s client=%s ip=%s",
            username,
            role,
            funcionario_id,
            client_name or "-",
            request.remote_addr,
        )
        return api_ok(
            {
                "access_token": tokens["access_token"],
                "refresh_token": tokens["refresh_token"],
                "token_type": tokens.get("token_type") or "Bearer",
                "expires_in": tokens["expires_in"],
                "refresh_expires_in": tokens.get("refresh_expires_in"),
                "session_id": tokens.get("session_id"),
                "user": {
                    "username": username,
                    "role": role,
                    "funcionario_id": funcionario_id,
                    "permissions": permissions,
                    "profile_key": profile_key,
                    "must_change_password": must_change_password,
                },
            }
        )

    @app.route("/api/v1/auth/refresh", methods=["POST"])
    @app.route("/api/auth/refresh", methods=["POST"])
    @_limiter.limit(os.getenv("FOLHA_PONTO_API_REFRESH_RATE", "20 per minute"))
    def api_auth_refresh():
        """
        Rotaciona access + refresh a partir do refresh_token.
        Reuso de refresh revogado encerra a sessão inteira.
        ---
        tags:
          - Autenticação API
        parameters:
          - in: body
            name: body
            required: true
            schema:
              type: object
              required: [refresh_token]
              properties:
                refresh_token: {type: string}
        responses:
          200:
            description: Novos tokens
          401:
            description: Refresh inválido/expirado/reutilizado
        """
        data = cast(dict[str, Any], request.get_json(silent=True) or {})
        refresh_token = str(data.get("refresh_token") or "").strip()
        if not refresh_token:
            return api_error(
                "refresh_ausente",
                "refresh_token é obrigatório.",
                status=400,
            )
        try:
            from modelos.sessoes_model import rotate_refresh_token

            tokens = rotate_refresh_token(refresh_token)
        except ValueError as exc:
            return api_error(
                "refresh_invalido",
                str(exc),
                status=401,
            )
        except Exception:
            logger.exception("Falha no refresh de token")
            return api_error(
                "refresh_falhou",
                "Não foi possível renovar a sessão.",
                status=500,
            )
        return api_ok(
            {
                "access_token": tokens["access_token"],
                "refresh_token": tokens["refresh_token"],
                "token_type": tokens.get("token_type") or "Bearer",
                "expires_in": tokens["expires_in"],
                "refresh_expires_in": tokens.get("refresh_expires_in"),
                "session_id": tokens.get("session_id"),
            }
        )

    @app.route("/api/v1/auth/logout", methods=["POST"])
    @app.route("/api/auth/logout", methods=["POST"])
    def api_auth_logout():
        """
        Revoga a sessão API (Bearer) ou cookie se autenticado.
        Aceita também refresh_token no body para encerrar sem access válido.
        ---
        tags:
          - Autenticação API
        responses:
          200:
            description: Sessão revogada
        """
        from modelos.sessoes_model import (
            get_session_row_by_token,
            revoke_session,
            revoke_session_by_id,
        )
        from nucleo.database import get_conn
        import hashlib

        username = session.get("username")
        revoked = False
        bearer = extract_bearer_token()
        if bearer:
            row = get_session_row_by_token(bearer)
            if row:
                username = username or row.get("username")
            revoked = revoke_session(bearer, reason="logout_api") or revoked

        sid_cookie = session.get("sid") or ""
        if sid_cookie and sid_cookie != bearer:
            # R-06: a revogacao da sessao por cookie exige CSRF. Um cliente
            # Bearer nao depende de cookie e continua funcionando sem token;
            # quando Bearer e cookie chegam juntos, o cookie so e revogado
            # se o CSRF for valido.
            if _csrf_presente_e_valido():
                revoked = revoke_session(sid_cookie, reason="logout_api") or revoked
            else:
                logger.warning(
                    "Logout API recusou revogacao por cookie sem CSRF valido."
                )

        data = cast(dict[str, Any], request.get_json(silent=True) or {})
        refresh_plain = str(data.get("refresh_token") or "").strip()
        if refresh_plain:
            th = hashlib.sha256(refresh_plain.encode("utf-8")).hexdigest()
            try:
                with get_conn() as conn:
                    ref = conn.execute(
                        "SELECT session_id FROM sessoes_refresh WHERE token_hash=?",
                        (th,),
                    ).fetchone()
                if ref:
                    # Descobre username se ainda não souber
                    with get_conn() as conn:
                        sess_row = conn.execute(
                            "SELECT id, username FROM sessoes_ativas WHERE id=?",
                            (int(ref["session_id"]),),
                        ).fetchone()
                    if sess_row:
                        username = username or sess_row["username"]
                        revoked = (
                            revoke_session_by_id(
                                int(sess_row["id"]),
                                sess_row["username"],
                                reason="logout_api",
                            )
                            or revoked
                        )
            except Exception:
                logger.exception("Falha ao revogar via refresh no logout API")

        if username:
            log_acao(username, "LOGOUT_API", "usuarios", detalhes={"revoked": revoked})
        session.clear()
        return api_ok({"revoked": bool(revoked)})

    @app.route("/api/v1/auth/me", methods=["GET"])
    @app.route("/api/auth/me", methods=["GET"])
    @login_required
    def api_auth_me():
        """Retorna o usuario autenticado (cookie ou Bearer)."""
        return api_ok(
            {
                "user": {
                    "username": session.get("username"),
                    "role": session.get("role"),
                    "funcionario_id": session.get("funcionario_id"),
                    "permissions": list(session.get("permissions") or []),
                    "auth_via": session.get("auth_via") or "cookie",
                }
            }
        )

    @app.route("/api/sessoes", methods=["GET"])
    @login_required
    def api_sessoes_list():
        from modelos.sessoes_model import list_active_sessions

        username = session.get("username") or ""
        items = list_active_sessions(username, current_token=session.get("sid") or "")
        return api_ok({"sessoes": items})

    @app.route("/api/sessoes/<int:sid>/revogar", methods=["POST"])
    @login_required
    def api_sessoes_revogar(sid: Any):
        from modelos.sessoes_model import revoke_session_by_id

        username = session.get("username") or ""
        ok = revoke_session_by_id(sid, username, reason="revogada_usuario")
        if not ok:
            return jsonify({"error": "Sessão não encontrada ou já encerrada."}), 404
        log_acao(username, "SESSAO_REVOGADA", "sessoes_ativas", registro_id=sid)
        return jsonify({"ok": True})

    @app.route("/api/sessoes/revogar-outras", methods=["POST"])
    @login_required
    def api_sessoes_revogar_outras():
        from modelos.sessoes_model import revoke_all_sessions

        username = session.get("username") or ""
        count = revoke_all_sessions(
            username,
            except_token=session.get("sid") or "",
            reason="logout_outros_aparelhos",
        )
        log_acao(
            username,
            "SESSOES_REVOGADAS_OUTRAS",
            "sessoes_ativas",
            detalhes={"quantidade": count},
        )
        return jsonify({"ok": True, "revogadas": count})

    @app.route("/api/sessoes/revogar-todas", methods=["POST"])
    @login_required
    def api_sessoes_revogar_todas():
        from modelos.sessoes_model import revoke_all_sessions

        username = session.get("username") or ""
        count = revoke_all_sessions(username, reason="logout_todos")
        log_acao(
            username,
            "SESSOES_REVOGADAS_TODAS",
            "sessoes_ativas",
            detalhes={"quantidade": count},
        )
        session.clear()
        return jsonify({"ok": True, "revogadas": count, "logout": True})

    @app.route("/api/v1/sessoes", methods=["GET"])
    @login_required
    def api_v1_sessoes_list():
        """Lista as sessoes ativas do usuario autenticado.
        ---
        tags: [Sessoes v1]
        security:
          - CookieSession: []
          - BearerAuth: []
        responses:
          200: {description: Lista de sessoes no envelope v1}
          401: {description: Nao autenticado}
        """
        from modelos.sessoes_model import list_active_sessions

        username = session.get("username") or ""
        items = list_active_sessions(
            username,
            current_token=session.get("sid") or "",
        )
        return api_v1_ok(items, meta={"count": len(items)})

    @app.route("/api/v1/sessoes/<int:sid>", methods=["DELETE"])
    @login_required
    def api_v1_sessoes_delete(sid: Any):
        """Revoga uma sessao pertencente ao usuario autenticado.
        ---
        tags: [Sessoes v1]
        security:
          - CookieSession: []
          - BearerAuth: []
        parameters:
          - {name: sid, in: path, type: integer, required: true}
        responses:
          200: {description: Sessao revogada}
          404: {description: Sessao inexistente ou fora do escopo}
        """
        from modelos.sessoes_model import revoke_session_by_id

        username = session.get("username") or ""
        revoked = revoke_session_by_id(
            sid,
            username,
            reason="revogada_usuario",
        )
        if not revoked:
            return api_v1_error(
                "sessao_nao_encontrada",
                "Sessao nao encontrada ou ja encerrada.",
                status=404,
            )
        log_acao(
            username,
            "SESSAO_REVOGADA",
            "sessoes_ativas",
            registro_id=sid,
        )
        return api_v1_ok(
            {"id": sid, "revogada": True},
            message="Sessao encerrada.",
        )

    @app.route("/api/v1/sessoes", methods=["DELETE"])
    @login_required
    def api_v1_sessoes_delete_collection():
        """Revoga outras sessoes ou todas as sessoes do usuario.
        ---
        tags: [Sessoes v1]
        security:
          - CookieSession: []
          - BearerAuth: []
        parameters:
          - name: escopo
            in: query
            type: string
            required: true
            enum: [outras, todas]
        responses:
          200: {description: Sessoes revogadas}
          400: {description: Escopo invalido}
        """
        from modelos.sessoes_model import revoke_all_sessions

        scope = str(request.args.get("escopo") or "").strip().lower()
        if scope not in {"outras", "todas"}:
            return api_v1_error(
                "escopo_invalido",
                "Informe escopo=outras ou escopo=todas.",
                status=400,
            )

        username = session.get("username") or ""
        current_token = session.get("sid") or ""
        if scope == "outras":
            count = revoke_all_sessions(
                username,
                except_token=current_token,
                reason="logout_outros_aparelhos",
            )
            action = "SESSOES_REVOGADAS_OUTRAS"
            logout = False
        else:
            count = revoke_all_sessions(username, reason="logout_todos")
            action = "SESSOES_REVOGADAS_TODAS"
            logout = True

        log_acao(
            username,
            action,
            "sessoes_ativas",
            detalhes={"quantidade": count},
        )
        response = api_v1_ok(
            {
                "revogadas": count,
                "escopo": scope,
                "logout": logout,
            },
            message="Sessoes encerradas.",
        )
        if logout:
            session.clear()
        return response

    @app.route("/usuarios")
    @login_required
    def usuarios():
        if is_portal_employee():
            return redirect_to_portal()
        if not (is_super_admin() or has_permission("permissions.manage")):
            return access_denied()
        return render_template("usuarios.html", active="usuarios")

    @app.route("/conta/sessoes")
    @login_required
    def conta_sessoes():
        """Qualquer usuario autenticado (painel) revisa e encerra sessoes."""
        if is_portal_employee():
            return redirect_to_portal()
        return render_template("conta_sessoes.html", active="conta_sessoes")

    @app.route("/conta/seguranca")
    @login_required
    def conta_seguranca():
        return render_template(
            "conta_seguranca.html",
            active="conta_seguranca",
            obrigatoria=bool(session.get("must_change_password")) and is_super_admin(),
        )

    @app.route("/api/v1/conta/senha", methods=["PUT"])
    @login_required
    def api_v1_conta_senha():
        data = cast(dict[str, Any], request.get_json(silent=True) or {})
        try:
            change_own_password(
                session.get("username"),
                data.get("senha_atual") or "",
                data.get("nova_senha") or "",
                actor=session.get("username"),
            )
            from modelos.sessoes_model import revoke_all_sessions

            username = str(session.get("username") or "")
            if not username:
                return api_v1_error(
                    "sessao_invalida",
                    "Sessao sem usuario autenticado.",
                    status=401,
                )
            revoke_all_sessions(
                username,
                except_token=session.get("sid") or "",
                reason="senha_alterada",
            )
            session["must_change_password"] = False
            return api_v1_ok(
                {"changed": True},
                message="Senha alterada e outras sessoes encerradas.",
            )
        except PasswordPolicyError as exc:
            return api_v1_error("senha_invalida", str(exc), status=400)
        except ValueError as exc:
            return api_v1_error("senha_atual_invalida", str(exc), status=400)

    @app.route("/api/usuarios_list", methods=["GET"])
    @login_required
    def api_usuarios_list():
        if not (is_super_admin() or has_permission("permissions.manage")):
            return access_denied()
        usuarios = [
            usuario for usuario in rows_to_list(get_usuarios())
        ]
        for usuario in usuarios:
            permissions_csv = usuario.pop("permissions_csv", "") or ""
            usuario["permissions"] = [
                item for item in permissions_csv.split("|") if item
            ]
        return jsonify(usuarios)

    @app.route("/api/usuarios", methods=["POST"])
    @login_required
    def api_usuarios_post():
        if not (is_super_admin() or has_permission("permissions.manage")):
            return access_denied()
        d = cast(dict[str, Any], request.json or {})
        requested_role = d.get("role", "padrao")
        if not can_change_privileged_role(None, requested_role):
            return deny_privilege_change(
                "legacy_create_user",
                requested_role=requested_role,
            )
        try:
            add_usuario(
                str(d.get("username", "")).strip(),
                d.get("password", ""),
                d.get("role", "padrao"),
                d.get("funcionario_id"),
            )
            return jsonify({"ok": True, "message": "Usuário criado."})
        except PasswordPolicyError as e:
            return jsonify({"error": str(e)}), 400
        except Exception as e:
            logger.error(
                "Erro ao criar usuário: %s\n%s", str(e), traceback.format_exc()
            )
            return jsonify({"error": "Erro. Talvez ele já exista."}), 400

    @app.route("/api/usuarios", methods=["PUT"])
    @login_required
    def api_usuarios_put():
        if not (is_super_admin() or has_permission("permissions.manage")):
            return access_denied()
        d = cast(dict[str, Any], request.json or {})
        current = get_usuario_by_id(d.get("id"))
        if not current:
            return jsonify({"error": "Usuario nao encontrado"}), 404
        requested_role = d.get("role", "padrao")
        if not can_change_privileged_role(current.get("role"), requested_role):
            return deny_privilege_change(
                "legacy_update_user",
                target_user_id=d.get("id"),
                current_role=current.get("role"),
                requested_role=requested_role,
            )
        try:
            update_usuario(
                d.get("id"),
                str(d.get("username", "")).strip(),
                d.get("password", ""),
                d.get("role", "padrao"),
                d.get("funcionario_id"),
            )
            return jsonify({"ok": True, "message": "Usuário atualizado."})
        except PasswordPolicyError as e:
            return jsonify({"error": str(e)}), 400
        except SecurityIntegrityError as e:
            return jsonify({"error": str(e)}), 409
        except Exception as e:
            logger.error(
                "Erro ao atualizar usuário: %s\n%s", str(e), traceback.format_exc()
            )
            return jsonify({"error": "Erro."}), 400

    @app.route("/api/usuarios", methods=["DELETE"])
    @login_required
    def api_usuarios_delete():
        if not (is_super_admin() or has_permission("permissions.manage")):
            return access_denied()
        payload = cast(dict[str, Any], request.json or {})
        uid = int(payload.get("id", 0))
        current = get_usuario_by_id(uid)
        if not current:
            return jsonify({"error": "Usuario nao encontrado"}), 404
        if not can_change_privileged_role(current.get("role"), None):
            return deny_privilege_change(
                "legacy_delete_user",
                target_user_id=uid,
                current_role=current.get("role"),
            )
        delete_usuario(uid)
        return jsonify({"ok": True})

    @app.route("/api/permissoes/catalogo", methods=["GET"])
    @login_required
    def api_permissoes_catalogo():
        if not (is_super_admin() or has_permission("permissions.manage")):
            return access_denied()
        return jsonify(get_permission_catalog())

    @app.route("/api/perfis-permissao/catalogo", methods=["GET"])
    @login_required
    def api_perfis_permissao_catalogo():
        if not (is_super_admin() or has_permission("permissions.manage")):
            return access_denied()
        return jsonify(get_permission_profiles())

    @app.route("/api/usuarios/<int:uid>/permissions", methods=["GET", "PUT"])
    @login_required
    def api_usuario_permissions(uid: Any):
        if not (is_super_admin() or has_permission("permissions.manage")):
            return access_denied()

        usuario = get_usuario_by_id(uid)
        if not usuario:
            return jsonify({"error": "Usuario nao encontrado"}), 404
        if is_reserved_admin_username(usuario["username"]):
            return (
                jsonify(
                    {
                        "error": "O usuario admin nao pode ser alterado por esta interface."
                    }
                ),
                400,
            )

        if request.method == "GET":
            return jsonify(
                {
                    "user": usuario,
                    "permissions": get_user_permissions(usuario["username"]),
                    "catalog": get_permission_catalog(),
                }
            )

        catalog_keys = {item["key"] for item in get_permission_catalog()}
        payload = cast(dict[str, Any], request.json or {}) if request.is_json else {}
        requested = cast(list[str], payload.get("permissions", []))
        invalid = [
            permission for permission in requested if permission not in catalog_keys
        ]
        if invalid:
            return (
                jsonify({"error": f'Permissoes invalidas: {", ".join(invalid)}'}),
                400,
            )

        if not can_change_privileged_role(usuario.get("role"), usuario.get("role")):
            return deny_privilege_change(
                "legacy_replace_permissions",
                target_user_id=uid,
                current_role=usuario.get("role"),
                requested_permissions=requested,
            )
        if not can_delegate_permissions(requested):
            return deny_privilege_change(
                "legacy_replace_permissions",
                target_user_id=uid,
                current_role=usuario.get("role"),
                requested_permissions=requested,
                reason="permission_not_delegable",
            )

        try:
            updated_permissions = replace_permissions(usuario["username"], requested)
        except SecurityIntegrityError as exc:
            return jsonify({"error": str(exc)}), 409
        log_acao(
            session.get("username", "admin"),
            "UPDATE_PERMISSIONS",
            "usuarios",
            detalhes={
                "target_user": usuario["username"],
                "permissions": updated_permissions,
            },
        )

        if session.get("username") == usuario["username"]:
            session["permissions"] = updated_permissions

        return jsonify(
            {
                "ok": True,
                "message": "Permissoes atualizadas com sucesso.",
                "permissions": updated_permissions,
            }
        )

    @app.route("/api/usuarios/<int:uid>/permission-profile", methods=["PUT"])
    @login_required
    def api_usuario_permission_profile(uid: Any):
        if not (is_super_admin() or has_permission("permissions.manage")):
            return access_denied()

        usuario = get_usuario_by_id(uid)
        if not usuario:
            return jsonify({"error": "Usuario nao encontrado"}), 404
        if is_reserved_admin_username(usuario["username"]):
            return (
                jsonify(
                    {
                        "error": "O usuario admin nao pode ser alterado por esta interface."
                    }
                ),
                400,
            )

        payload = cast(dict[str, Any], request.json or {}) if request.is_json else {}
        profile_key = payload.get("profile_key", "")
        profile = get_permission_profile(profile_key)
        if not profile:
            return jsonify({"error": "Perfil de permissao invalido."}), 400

        if not can_change_privileged_role(usuario.get("role"), usuario.get("role")):
            return deny_privilege_change(
                "legacy_apply_permission_profile",
                target_user_id=uid,
                current_role=usuario.get("role"),
                requested_permissions=profile["permissions"],
            )
        if not can_delegate_permissions(profile["permissions"]):
            return deny_privilege_change(
                "legacy_apply_permission_profile",
                target_user_id=uid,
                current_role=usuario.get("role"),
                requested_permissions=profile["permissions"],
                reason="permission_not_delegable",
            )

        try:
            updated_permissions = replace_permissions(
                usuario["username"], profile["permissions"]
            )
        except SecurityIntegrityError as exc:
            return jsonify({"error": str(exc)}), 409

        log_acao(
            session.get("username", "admin"),
            "APPLY_PERMISSION_PROFILE",
            "usuarios",
            detalhes={
                "target_user": usuario["username"],
                "profile_key": profile["key"],
                "permissions": updated_permissions,
            },
        )

        if session.get("username") == usuario["username"]:
            session["permissions"] = updated_permissions

        return jsonify(
            {
                "ok": True,
                "message": "Perfil aplicado com sucesso.",
                "profile": profile,
                "permissions": updated_permissions,
            }
        )
# pyright: reportUnusedFunction=false
