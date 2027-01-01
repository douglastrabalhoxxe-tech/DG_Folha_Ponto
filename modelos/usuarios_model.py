from collections.abc import Iterable
from datetime import datetime
from typing import Any, cast

from werkzeug.security import check_password_hash, generate_password_hash

from nucleo.access_scope import get_user_scopes, replace_user_scopes
from nucleo.database import (
    get_conn,
    get_current_user,
    is_demo_mode_enabled,
    set_current_session,
)
from nucleo.field_crypto import decrypt_text
from nucleo.security_integrity import (
    LoginBlockedError,
    SecurityIntegrityError,
    is_login_origin_locked,
    is_user_locked,
    register_login_failure,
    register_login_success,
    sign_permission,
    sign_user,
    validate_password_policy,
    verify_permission_integrity,
    verify_user_integrity,
)
from nucleo.time_utils import utc_now_iso


def _invalidate_authorization(conn: Any, uid: Any, username: Any, reason: Any):
    """Versiona a politica e revoga sessoes na mesma transacao da mudanca."""
    clean_username = str(username or "").strip()
    clean_reason = str(reason or "authorization_changed")[:120]
    conn.execute(
        """
        UPDATE usuarios
        SET authz_version=COALESCE(authz_version, 1) + 1
        WHERE id=?
        """,
        (int(uid),),
    )
    session_rows = conn.execute(
        """
        SELECT id FROM sessoes_ativas
        WHERE username=? AND COALESCE(revoked_at, '')=''
        """,
        (clean_username,),
    ).fetchall()
    revoked_at = utc_now_iso()
    conn.execute(
        """
        UPDATE sessoes_ativas
        SET revoked_at=?, revoke_reason=?
        WHERE username=? AND COALESCE(revoked_at, '')=''
        """,
        (revoked_at, clean_reason, clean_username),
    )
    if session_rows:
        placeholders = ",".join("?" for _ in session_rows)
        conn.execute(
            f"""
            UPDATE sessoes_refresh
            SET revoked_at=?
            WHERE session_id IN ({placeholders})
              AND COALESCE(revoked_at, '')=''
            """,
            [revoked_at, *(int(row["id"]) for row in session_rows)],
        )


PORTAL_PONTO_PERMISSION = "portal.ponto.register"
PORTAL_OCULTAR_VALOR_MES_PERMISSION = "portal.month_value.hide"
RELATORIOS_ACEITE_FOTO_VIEW_PERMISSION = "relatorios.aceite_foto.view"
PONTO_SELF_ADJUST_PERMISSION = "ponto.self_adjust"


PERMISSION_CATALOG = [
    {
        "key": "logs.view",
        "label": "Visualizar logs",
        "description": "Acessa a tela e a API de logs administrativos.",
        "category": "Logs",
    },
    {
        "key": "logs.export",
        "label": "Exportar logs",
        "description": "Permite exportar logs em CSV.",
        "category": "Logs",
    },
    {
        "key": "logs.stats",
        "label": "Estatísticas de logs",
        "description": "Libera indicadores agregados da trilha de auditoria.",
        "category": "Logs",
    },
    {
        "key": "system.metrics",
        "label": "Métricas do sistema",
        "description": "Acessa métricas de runtime, saúde e latência por rota.",
        "category": "Sistema",
    },
    {
        "key": "ponto.view",
        "label": "Visualizar registro de ponto",
        "description": "Acessa a tela de registro de ponto sem liberar importacao do relogio.",
        "category": "Ponto",
    },
    {
        "key": "ponto.import",
        "label": "Importar ponto eletrônico",
        "description": "Permite enviar arquivo do relógio, pré-visualizar e aplicar registros de ponto.",
        "category": "Ponto",
    },
    {
        "key": PONTO_SELF_ADJUST_PERMISSION,
        "label": "Ajustar próprio ponto",
        "description": "Autoriza o funcionário vinculado a este usuário a editar/ajustar o próprio registro de ponto (horários e status) sem precisar de permissão administrativa de importação, desde que o administrador conceda esta permissão.",
        "category": "Ponto",
    },
    {
        "key": PORTAL_PONTO_PERMISSION,
        "label": "Bater ponto pelo portal",
        "description": "Autoriza abrir a tela de batida no Portal, sem codigo de pareamento. Qualquer funcionario cadastrado pode bater pela foto no telefone em que este usuario esta conectado. Desmarcar bloqueia o acesso e novas batidas pelo Portal.",
        "category": "Ponto",
    },
    {
        "key": PORTAL_OCULTAR_VALOR_MES_PERMISSION,
        "label": "Ocultar valor do mês no portal",
        "description": "Remove do portal deste funcionário o valor mensal estimado e os detalhes desse cálculo.",
        "category": "Ponto",
    },
    {
        "key": "funcionarios.manage",
        "label": "Gerenciar funcionários",
        "description": "Permite cadastrar, editar, inativar e consultar funcionários.",
        "category": "Funcionários",
    },
    {
        "key": "contingencia.manage",
        "label": "Gerenciar contingência de ponto",
        "description": "Permite registrar, acompanhar e revisar ocorrências de contingência operacional.",
        "category": "Ponto",
    },
    {
        "key": "vales.manage",
        "label": "Gerenciar vales",
        "description": "Permite consultar todos os vales e lançar, editar ou excluir descontos.",
        "category": "Financeiro",
    },
    {
        "key": "relatorios.view",
        "label": "Ver relatórios financeiros",
        "description": "Permite consultar espelhos e relatórios financeiros de todos os funcionários.",
        "category": "Financeiro",
    },
    {
        "key": "relatorios.close",
        "label": "Fechar relatórios mensais",
        "description": "Permite marcar fechamento como pago, transferir saldo e baixar pacote mensal.",
        "category": "Financeiro",
    },
    {
        "key": "relatorios.sign",
        "label": "Acompanhar aceite de espelho",
        "description": "Permite consultar status de aceite digital sem assinar em nome do funcionário.",
        "category": "Financeiro",
    },
    {
        "key": RELATORIOS_ACEITE_FOTO_VIEW_PERMISSION,
        "label": "Ver foto do aceite",
        "description": "Permite abrir a foto facial sensivel do aceite, com auditoria especifica.",
        "category": "Permissoes",
    },
    {
        "key": "fechamento.manage",
        "label": "Fechamento mensal guiado",
        "description": "Permite conferir checklist, registrar etapas e finalizar o fechamento mensal.",
        "category": "Financeiro",
    },
    {
        "key": "folha.manage",
        "label": "Folha de pagamento",
        "description": "Permite ver salários, manter a ficha da folha, calcular e liberar demonstrativos.",
        "category": "Financeiro",
    },
    {
        "key": "folha.approve",
        "label": "Conferência da folha (contador)",
        "description": "Permite ligar a folha, conferir tabelas, definir regras e aprovar cada tipo de cálculo.",
        "category": "Financeiro",
    },
    {
        "key": "analytics.view",
        "label": "Analytics",
        "description": "Acessa dashboards analíticos, impactos, gestão avançada e relatórios estratégicos.",
        "category": "Analytics",
    },
    {
        "key": "config.manage",
        "label": "Configurações gerais",
        "description": "Permite alterar empresa, feriados, backups, atalhos, segurança e parâmetros operacionais.",
        "category": "Sistema",
    },
    {
        "key": "tablet.manage",
        "label": "Ponto facial e APKs",
        "description": "Gerencia dispositivos, biometria facial, pareamento, APKs e operação do terminal fixo.",
        "category": "Sistema",
    },
    {
        "key": "permissions.manage",
        "label": "Gerenciar permissões",
        "description": "Concede e revoga permissões dedicadas de usuários.",
        "category": "Permissões",
    },
    {
        "key": "jobs.manage",
        "label": "Gerenciar jobs",
        "description": "Enfileira e acompanha jobs em background.",
        "category": "Jobs",
    },
]

PERMISSION_PROFILES = [
    {
        "key": "rh",
        "label": "RH",
        "description": "Rotina de ponto do RH, com importacao do relogio e tratamento de pendencias.",
        "permissions": [
            "funcionarios.manage",
            "ponto.view",
            "ponto.import",
            "contingencia.manage",
            "relatorios.view",
            "relatorios.sign",
            RELATORIOS_ACEITE_FOTO_VIEW_PERMISSION,
        ],
    },
    {
        "key": "gestor_setor",
        "label": "Gestor de setor",
        "description": "Apoio operacional ao ponto do setor sem acesso a logs administrativos.",
        "permissions": ["ponto.view", "ponto.import", "contingencia.manage"],
    },
    {
        "key": "financeiro",
        "label": "Financeiro",
        "description": "Vales, espelhos financeiros, fechamento mensal e pacote de conferencia.",
        "permissions": [
            "vales.manage",
            "relatorios.view",
            "relatorios.close",
            "relatorios.sign",
            "fechamento.manage",
        ],
    },
    {
        "key": "suporte_tecnico",
        "label": "Suporte tecnico",
        "description": "Saude tecnica, diagnostico de suporte e jobs operacionais.",
        "permissions": [
            "system.metrics",
            "jobs.manage",
            # SA-04: config.manage (restaurar banco/backups) nao e padrao do
            # perfil; o admin concede individualmente quando necessario.
            "tablet.manage",
        ],
    },
    {
        "key": "auditoria",
        "label": "Auditoria",
        "description": "Consulta e exportacao de logs, estatisticas e saude tecnica.",
        "permissions": ["logs.view", "logs.export", "logs.stats", "system.metrics"],
    },
    {
        "key": "administrador_geral",
        "label": "Administrador geral",
        "description": "Todas as permissoes dedicadas disponiveis, sem alterar o role do usuario.",
        "permissions": [item["key"] for item in PERMISSION_CATALOG],
    },
]


def _normalize_role(role: object) -> str:
    normalized = str(role or "padrao").strip().casefold()
    if normalized not in {"admin", "padrao"}:
        raise ValueError("Role deve ser admin ou padrao.")
    return normalized


def _assert_safe_admin_username(
    username: object,
    *,
    current_username: object | None = None,
) -> str:
    normalized = str(username or "").strip()
    if normalized.casefold() != "admin":
        return normalized
    if str(current_username or "").strip() == "admin" and normalized == "admin":
        return normalized
    raise ValueError("O nome reservado do administrador nao pode ser criado ou renomeado.")


def _assert_user_integrity(row: Any):
    integrity = verify_user_integrity(row)
    if integrity["status"] == "missing":
        raise SecurityIntegrityError("Usuario nao encontrado.")
    if integrity["status"] in {"tampered", "invalid"}:
        raise SecurityIntegrityError("Integridade do usuario invalida.")
    if integrity["status"] == "unsigned":
        raise SecurityIntegrityError("Usuario sem assinatura de integridade.")


_DUMMY_PASSWORD_HASH = generate_password_hash("folha-ponto-invalid-login-sentinel")


def verificar_login(username: Any, password: Any, *, origin: str = ""):
    with get_conn() as conn:
        clean_username = str(username or "").strip()
        user = conn.execute(
            "SELECT * FROM usuarios WHERE username=?", (clean_username,)
        ).fetchone()
        if not user:
            # Mantem custo semelhante para reduzir enumeracao temporal; o
            # rate-limit das rotas limita tentativas por origem.
            check_password_hash(_DUMMY_PASSWORD_HASH, str(password or ""))
            return False

        if _demo_credential_expired(conn, clean_username):
            return False

        _assert_user_integrity(user)
        if is_login_origin_locked(conn, clean_username, origin):
            raise LoginBlockedError("Credenciais invalidas.")
        if not origin:
            locked, _until = is_user_locked(user)
            if locked:
                raise LoginBlockedError("Credenciais invalidas.")

        if check_password_hash(user["password"], password):
            register_login_success(
                conn,
                user["id"],
                username=clean_username,
                origin=origin,
            )
            fresh_user = conn.execute(
                "SELECT * FROM usuarios WHERE id=?", (user["id"],)
            ).fetchone()
            set_current_session(
                username, fresh_user["role"], fresh_user["funcionario_id"]
            )
            user_data = dict(fresh_user)
            user_data["permissions"] = get_user_permissions(clean_username)
            user_data["access_scopes"] = get_user_scopes(conn, username)
            return user_data

        _count, locked_until = register_login_failure(conn, user, origin=origin)
        if locked_until:
            conn.commit()
            raise LoginBlockedError("Credenciais invalidas.")
        return False


def _demo_credential_expired(conn: Any, username: str) -> bool:
    if not is_demo_mode_enabled() or username.strip().lower() != "demo_admin":
        return False
    try:
        row = conn.execute(
            "SELECT credential_expires_at FROM demo_seed_meta WHERE id=1"
        ).fetchone()
    except Exception:
        return False
    if not row or not row["credential_expires_at"]:
        return False
    try:
        return datetime.fromisoformat(str(row["credential_expires_at"])) <= datetime.now()
    except (TypeError, ValueError):
        return True


def add_usuario(
    username: Any,
    password: Any,
    role: Any="padrao",
    funcionario_id: Any=None,
    *,
    actor: Any=None,
    must_change_password: Any=False,
):
    from modelos.auditoria_model import log_acao

    username = _assert_safe_admin_username(username)
    role = _normalize_role(role)
    validate_password_policy(password)
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        hashed_password = generate_password_hash(password)
        cur = conn.execute(
            """
            INSERT INTO usuarios (
                username, password, role, funcionario_id, password_changed_at,
                must_change_password
            ) VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP, ?)
            """,
            (
                username,
                hashed_password,
                role,
                funcionario_id,
                1 if must_change_password else 0,
            ),
        )
        if cur.lastrowid is None:
            raise RuntimeError("O usuario foi inserido sem identificador.")
        usuario_id = int(cur.lastrowid)
        sign_user(conn, usuario_id)
        log_acao(
            actor or get_current_user() or "system",
            "CREATE_USER",
            "usuarios",
            registro_id=usuario_id,
            detalhes={
                "target_user": username,
                "role": role,
                "funcionario_id": funcionario_id,
                "must_change_password": bool(must_change_password),
            },
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
        return usuario_id


def update_usuario(
    uid: Any,
    username: Any,
    password: Any=None,
    role: Any="padrao",
    funcionario_id: Any=None,
    *,
    actor: Any=None,
):
    from modelos.auditoria_model import log_acao

    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        current = conn.execute("SELECT * FROM usuarios WHERE id=?", (uid,)).fetchone()
        _assert_user_integrity(current)
        previous_username = current["username"]
        username = _assert_safe_admin_username(
            username,
            current_username=previous_username,
        )
        role = _normalize_role(role)
        permission_names: list[str] = []
        scopes: list[dict[str, object]] = []
        if username != previous_username:
            permission_names = [
                row["permissao"]
                for row in conn.execute(
                    "SELECT permissao FROM usuario_permissoes WHERE username=?",
                    (previous_username,),
                ).fetchall()
            ]
            scopes = [
                {"tipo": item["escopo_tipo"], "valor": item["escopo_valor"]}
                for item in get_user_scopes(conn, previous_username)
            ]
            conn.execute(
                "DELETE FROM usuario_permissoes WHERE username=?", (previous_username,)
            )
            conn.execute(
                "DELETE FROM usuario_escopos WHERE username=?", (previous_username,)
            )
        if password:
            validate_password_policy(password)
            hashed_password = generate_password_hash(password)
            conn.execute(
                """
                UPDATE usuarios
                SET username=?,
                    password=?,
                    role=?,
                    funcionario_id=?,
                    must_change_password=0,
                    failed_login_count=0,
                    failed_login_first_at='',
                    locked_until='',
                    password_changed_at=CURRENT_TIMESTAMP
                WHERE id=?
                """,
                (username, hashed_password, role, funcionario_id, uid),
            )
        else:
            conn.execute(
                "UPDATE usuarios SET username=?, role=?, funcionario_id=? WHERE id=?",
                (username, role, funcionario_id, uid),
            )
        if username != previous_username:
            for permission in permission_names:
                cur = conn.execute(
                    "INSERT INTO usuario_permissoes (username, permissao) VALUES (?, ?)",
                    (username, permission),
                )
                sign_permission(conn, cur.lastrowid)
            replace_user_scopes(
                conn, username, scopes, actor=actor or previous_username
            )
        authorization_changed = (
            bool(password)
            or username != previous_username
            or str(role or "") != str(current["role"] or "")
            or funcionario_id != current["funcionario_id"]
        )
        if authorization_changed:
            _invalidate_authorization(
                conn,
                uid,
                previous_username,
                "password_reset_admin" if password else "access_policy_changed",
            )
        sign_user(conn, uid)
        log_acao(
            actor or get_current_user() or "system",
            "UPDATE_USER",
            "usuarios",
            registro_id=int(uid),
            detalhes={
                "target_user_before": previous_username,
                "target_user_after": username,
                "role_before": current["role"],
                "role_after": role,
                "funcionario_id_before": current["funcionario_id"],
                "funcionario_id_after": funcionario_id,
                "password_changed": bool(password),
            },
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()


def change_own_password(username: Any, current_password: Any, new_password: Any, *, actor: Any=None):
    from modelos.auditoria_model import log_acao

    validate_password_policy(new_password)
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        user = conn.execute(
            "SELECT * FROM usuarios WHERE username=?",
            (str(username or ""),),
        ).fetchone()
        _assert_user_integrity(user)
        if not check_password_hash(user["password"], str(current_password or "")):
            raise ValueError("Senha atual incorreta.")
        if check_password_hash(user["password"], new_password):
            raise ValueError("A nova senha deve ser diferente da atual.")
        conn.execute(
            """
            UPDATE usuarios
            SET password=?, password_changed_at=CURRENT_TIMESTAMP,
                must_change_password=0, failed_login_count=0,
                failed_login_first_at='', locked_until=''
            WHERE id=?
            """,
            (generate_password_hash(new_password), int(user["id"])),
        )
        sign_user(conn, int(user["id"]))
        log_acao(
            actor or username,
            "CHANGE_OWN_PASSWORD",
            "usuarios",
            registro_id=int(user["id"]),
            detalhes={"target_user": username, "revogar_outras_sessoes": True},
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
    return True


def get_usuario_by_func(funcionario_id: Any):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, username, role FROM usuarios WHERE funcionario_id=? LIMIT 1",
            (funcionario_id,),
        ).fetchone()
        return dict(row) if row else None


def get_usuarios():
    with get_conn() as conn:
        rows = conn.execute("""
            SELECT
                u.id,
                u.username,
                u.role,
                u.funcionario_id,
                u.profile_key,
                u.must_change_password,
                f.nome as func_nome,
                GROUP_CONCAT(up.permissao, '|') as permissions_csv,
                COUNT(up.id) as permissions_count
            FROM usuarios u
            LEFT JOIN funcionarios f ON f.id = u.funcionario_id
            LEFT JOIN usuario_permissoes up ON up.username = u.username
            WHERE LOWER(TRIM(u.username)) != 'admin'
            GROUP BY u.id, u.username, u.role, u.funcionario_id, u.profile_key,
                     u.must_change_password, f.nome
            ORDER BY u.username
            """).fetchall()
        usuarios: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["func_nome"] = decrypt_text(item.get("func_nome", ""))
            raw_user = conn.execute(
                "SELECT * FROM usuarios WHERE id=?", (item["id"],)
            ).fetchone()
            item["integridade_status"] = verify_user_integrity(raw_user)["status"]
            usuarios.append(item)
        return usuarios


def get_usuario_by_id(uid: Any):
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT id, username, role, funcionario_id
                 , profile_key, must_change_password
            FROM usuarios
            WHERE id = ?
            LIMIT 1
            """,
            (uid,),
        ).fetchone()
        return dict(row) if row else None


def get_usuario_by_username(username: str):
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.username, u.role, u.funcionario_id
                 , u.profile_key, u.must_change_password
                 , f.nome as func_nome
            FROM usuarios u
            LEFT JOIN funcionarios f ON u.funcionario_id = f.id
            WHERE u.username = ?
            LIMIT 1
            """,
            (username,),
        ).fetchone()
        return dict(row) if row else None


def delete_usuario(uid: Any):
    return delete_usuario_audited(
        uid,
        actor=get_current_user() or "system",
    )


def delete_usuario_audited(uid: Any, *, actor: Any):
    from modelos.auditoria_model import log_acao

    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        user = conn.execute(
            "SELECT id, username, role, funcionario_id, profile_key FROM usuarios WHERE id=?",
            (int(uid),),
        ).fetchone()
        if not user or str(user["username"] or "").strip().casefold() == "admin":
            raise ValueError("Usuario nao encontrado.")
        log_acao(
            actor,
            "DELETE_USER",
            "usuarios",
            registro_id=int(uid),
            detalhes={
                "target_user": user["username"],
                "role": user["role"],
                "profile_key": user["profile_key"],
            },
            conn=conn,
            raise_on_error=True,
        )
        conn.execute("DELETE FROM usuarios WHERE id=?", (int(uid),))
        conn.commit()


def get_user_permissions(username: str) -> list[str]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM usuario_permissoes WHERE username=? ORDER BY permissao",
            (username,),
        ).fetchall()
        permissions: list[str] = []
        for row in rows:
            if verify_permission_integrity(row)["ok"]:
                permissions.append(str(row["permissao"]))
        return permissions


def user_has_permission(username: Any, permission: Any):
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT *
            FROM usuario_permissoes
            WHERE username=? AND permissao=?
            LIMIT 1
            """,
            (username, permission),
        ).fetchone()
        return row is not None and verify_permission_integrity(row)["ok"]


def grant_permission(username: Any, permission: Any):
    with get_conn() as conn:
        user = conn.execute(
            "SELECT * FROM usuarios WHERE username=?", (username,)
        ).fetchone()
        _assert_user_integrity(user)
        conn.execute(
            """
            INSERT OR IGNORE INTO usuario_permissoes (username, permissao)
            VALUES (?, ?)
            """,
            (username, permission),
        )
        row = conn.execute(
            "SELECT id FROM usuario_permissoes WHERE username=? AND permissao=?",
            (username, permission),
        ).fetchone()
        if row:
            sign_permission(conn, row["id"])
        _invalidate_authorization(conn, int(user["id"]), username, "permission_changed")
        sign_user(conn, int(user["id"]))
        conn.commit()


def revoke_permission(username: Any, permission: Any):
    with get_conn() as conn:
        user = conn.execute(
            "SELECT * FROM usuarios WHERE username=?", (username,)
        ).fetchone()
        _assert_user_integrity(user)
        conn.execute(
            "DELETE FROM usuario_permissoes WHERE username=? AND permissao=?",
            (username, permission),
        )
        _invalidate_authorization(conn, int(user["id"]), username, "permission_changed")
        sign_user(conn, int(user["id"]))
        conn.commit()


def replace_permissions(username: Any, permissions: Any):
    permission_values = cast(Iterable[object], permissions or [])
    normalized = sorted(
        {
            str(permission).strip()
            for permission in permission_values
            if str(permission).strip()
        }
    )
    with get_conn() as conn:
        user = conn.execute(
            "SELECT * FROM usuarios WHERE username=?", (username,)
        ).fetchone()
        _assert_user_integrity(user)
        conn.execute(
            "DELETE FROM usuario_permissoes WHERE username=?",
            (username,),
        )
        if normalized:
            for permission in normalized:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO usuario_permissoes (username, permissao)
                    VALUES (?, ?)
                    """,
                    (username, permission),
                )
                if cur.lastrowid:
                    sign_permission(conn, cur.lastrowid)
                else:
                    row = conn.execute(
                        """
                        SELECT id
                        FROM usuario_permissoes
                        WHERE username=? AND permissao=?
                        """,
                        (username, permission),
                    ).fetchone()
                    if row:
                        sign_permission(conn, row["id"])
        _invalidate_authorization(
            conn, int(user["id"]), username, "permission_set_changed"
        )
        sign_user(conn, int(user["id"]))
        conn.commit()
    return normalized


def replace_access_policy(
    uid: Any, permissions: Any, *, profile_key: Any="", scopes: Any=None, actor: Any="system"
):
    """Atualiza permissões, perfil, escopos e auditoria na mesma transação."""
    from modelos.auditoria_model import log_acao

    permission_values = cast(Iterable[object], permissions or [])
    normalized = sorted(
        {
            str(permission).strip()
            for permission in permission_values
            if str(permission).strip()
        }
    )
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        user = conn.execute("SELECT * FROM usuarios WHERE id=?", (int(uid),)).fetchone()
        _assert_user_integrity(user)
        if str(user["username"] or "").strip().casefold() == "admin":
            raise ValueError(
                "O usuario admin nao pode ser alterado por esta interface."
            )

        username = user["username"]
        conn.execute("DELETE FROM usuario_permissoes WHERE username=?", (username,))
        for permission in normalized:
            cur = conn.execute(
                "INSERT INTO usuario_permissoes (username, permissao) VALUES (?, ?)",
                (username, permission),
            )
            sign_permission(conn, cur.lastrowid)

        clean_profile = str(profile_key or "").strip().lower()
        conn.execute(
            "UPDATE usuarios SET profile_key=? WHERE id=?",
            (clean_profile, int(uid)),
        )
        normalized_scopes = replace_user_scopes(
            conn,
            username,
            scopes or [],
            actor=actor,
        )
        if clean_profile == "gestor_setor" and (
            not normalized_scopes
            or any(item["tipo"] != "setor" for item in normalized_scopes)
        ):
            raise ValueError(
                "Gestor de setor exige ao menos um setor e nao aceita escopo global."
            )
        _invalidate_authorization(conn, int(uid), username, "access_policy_changed")
        sign_user(conn, int(uid))
        log_acao(
            actor,
            "UPDATE_ACCESS_POLICY",
            "usuarios",
            registro_id=int(uid),
            detalhes={
                "target_user": username,
                "profile_key": clean_profile,
                "permissions": normalized,
                "scopes": normalized_scopes,
            },
            conn=conn,
            raise_on_error=True,
        )
        conn.commit()
    return {
        "permissions": normalized,
        "profile_key": clean_profile,
        "scopes": normalized_scopes,
    }


def get_permission_catalog():
    return list(PERMISSION_CATALOG)


def get_permission_profiles():
    return [dict(profile) for profile in PERMISSION_PROFILES]


def get_permission_profile(profile_key: Any):
    key = str(profile_key or "").strip().lower()
    for profile in PERMISSION_PROFILES:
        if profile["key"] == key:
            return dict(profile)
    return None
