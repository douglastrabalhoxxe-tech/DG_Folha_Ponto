"""Registro server-side de sessoes ativas (multi-dispositivo) + tokens API (T7)."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta
from typing import Any

from nucleo.database import get_conn
from nucleo.time_utils import UTC, parse_stored_datetime, utc_now, utc_now_iso

# Access token (Bearer = session_token) e refresh
ACCESS_TTL_SECONDS = int(os.getenv("FOLHA_PONTO_API_ACCESS_TTL", str(30 * 60)))
REFRESH_TTL_SECONDS = int(os.getenv("FOLHA_PONTO_API_REFRESH_TTL", str(14 * 24 * 3600)))


def _now() -> str:
    """Timestamp atual UTC-aware (ISO-8601, sufixo Z)."""
    return utc_now_iso()


def _now_dt() -> datetime:
    """Datetime atual UTC-aware."""
    return utc_now()


def _now_naive() -> str:
    """Timestamp legado naive (horario local) para `last_seen_at`.

    `nucleo.auth` le `last_seen_at` com `datetime.fromisoformat(...)` e subtrai
    de `datetime.now()`/`datetime.now(tz)` naive; manter formato naive evita
    misturar datetimes aware com naive.
    """
    return datetime.now().isoformat(timespec="seconds")


def _ua_short(user_agent: str, limit: int = 180) -> str:
    text = " ".join(str(user_agent or "").split())
    return text[:limit]


def _hash_token(plain: str) -> str:
    return hashlib.sha256(str(plain or "").encode("utf-8")).hexdigest()


def _stored_token_matches(stored: object, token: str) -> bool:
    """Confere somente o digest; o valor persistido nunca é uma credencial."""
    value = str(stored or "")
    return hmac.compare_digest(value, _hash_token(token))


def _parse_iso(value: str) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        return parse_stored_datetime(raw)
    except (ValueError, TypeError):
        return None


def utc_iso(moment: datetime) -> str:
    """Formata um datetime como ISO-8601 UTC-aware com sufixo Z."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def create_session(
    username: str,
    *,
    funcionario_id: int | None = None,
    ip: str = "",
    user_agent: str = "",
    channel: str = "web",
    client_name: str = "",
    with_refresh: bool = False,
    access_ttl_seconds: int | None = None,
) -> Any:
    """
    Cria sessao server-side.

    - Web/TWA: retorna str session_token (compatível com callers existentes).
    - API (with_refresh=True): retorna dict com access/refresh/expires.
    """
    token = secrets.token_urlsafe(32)
    now = _now()
    channel = str(channel or "web").strip().lower()[:20] or "web"
    client_name = str(client_name or "")[:120]
    access_ttl = int(
        access_ttl_seconds if access_ttl_seconds is not None else ACCESS_TTL_SECONDS
    )
    access_expires = ""
    if with_refresh or channel == "api":
        access_expires = utc_iso(_now_dt() + timedelta(seconds=access_ttl))

    with get_conn() as conn:
        user = conn.execute(
            "SELECT authz_version FROM usuarios WHERE username=?",
            (str(username or "").strip(),),
        ).fetchone()
        if not user:
            raise ValueError("Usuario nao encontrado para criar sessao.")
        authz_version = int(user["authz_version"] or 1)
        cur = conn.execute(
            """
            INSERT INTO sessoes_ativas (
                session_token, username, funcionario_id,
                created_at, last_seen_at, ip, user_agent,
                channel, client_name, access_expires_at, authz_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _hash_token(token),
                str(username or "").strip(),
                (
                    int(str(funcionario_id))
                    if funcionario_id not in (None, "", 0, "0")
                    else None
                ),
                now,
                _now_naive(),
                str(ip or "")[:80],
                _ua_short(user_agent),
                channel,
                client_name,
                access_expires,
                authz_version,
            ),
        )
        if cur.lastrowid is None:
            raise RuntimeError("A sessao foi inserida sem identificador.")
        session_id = int(cur.lastrowid)
        refresh_plain = ""
        refresh_expires_in = 0
        if with_refresh:
            refresh_plain = secrets.token_urlsafe(48)
            refresh_ttl = REFRESH_TTL_SECONDS
            refresh_expires = utc_iso(_now_dt() + timedelta(seconds=refresh_ttl))
            conn.execute(
                """
                INSERT INTO sessoes_refresh (
                    session_id, token_hash, created_at, expires_at
                ) VALUES (?, ?, ?, ?)
                """,
                (session_id, _hash_token(refresh_plain), now, refresh_expires),
            )
            refresh_expires_in = refresh_ttl
        conn.commit()

    if not with_refresh:
        return token

    return {
        "access_token": token,
        "refresh_token": refresh_plain,
        "token_type": "Bearer",
        "expires_in": access_ttl,
        "refresh_expires_in": refresh_expires_in,
        "session_id": session_id,
        "channel": channel,
    }


def get_session_row_by_token(token: str) -> dict[str, Any] | None:
    """Retorna linha ativa (nao revogada). Nao checa expiracao de access."""
    if not token:
        return None
    token_hash = _hash_token(token)
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT sa.*, u.authz_version AS current_authz_version
            FROM sessoes_ativas sa
            JOIN usuarios u ON u.username=sa.username
            WHERE sa.session_token=?
              AND (sa.revoked_at IS NULL OR sa.revoked_at='')
            """,
            (token_hash,),
        ).fetchone()
    if not row or not _stored_token_matches(row["session_token"], token):
        return None
    return dict(row)


def is_access_token_valid(row: dict[str, Any]) -> bool:
    """Access expirado so se access_expires_at preenchido (canal API)."""
    if not row:
        return False
    try:
        if int(row.get("authz_version") or 0) != int(
            row.get("current_authz_version") or 0
        ):
            return False
    except (TypeError, ValueError):
        return False
    exp = _parse_iso(row.get("access_expires_at") or "")
    if exp is None:
        return True
    return _now_dt() <= exp


def touch_session(token: str) -> bool:
    if not token:
        return False
    token_hash = _hash_token(token)
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT sa.id, sa.session_token, sa.revoked_at, sa.authz_version,
                   u.authz_version AS current_authz_version
            FROM sessoes_ativas sa
            JOIN usuarios u ON u.username=sa.username
            WHERE sa.session_token=?
            """,
            (token_hash,),
        ).fetchone()
        if (
            not row
            or not _stored_token_matches(row["session_token"], token)
            or row["revoked_at"]
            or int(row["authz_version"] or 0) != int(row["current_authz_version"] or 0)
        ):
            return False
        conn.execute(
            "UPDATE sessoes_ativas SET last_seen_at=? WHERE id=?",
            (_now_naive(), row["id"]),
        )
        conn.commit()
        return True


def is_session_active(token: str) -> bool:
    row = get_session_row_by_token(token)
    if not row:
        return False
    return is_access_token_valid(row)


def _revoke_refresh_for_session(
    conn: Any, session_id: int, reason: str = "revogada"
) -> None:
    conn.execute(
        """
        UPDATE sessoes_refresh
        SET revoked_at=?
        WHERE session_id=? AND (revoked_at IS NULL OR revoked_at='')
        """,
        (_now(), int(session_id)),
    )


def revoke_session(token: str, *, reason: str = "logout") -> bool:
    if not token:
        return False
    token_hash = _hash_token(token)
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, session_token FROM sessoes_ativas WHERE session_token=?",
            (token_hash,),
        ).fetchone()
        if not row or not _stored_token_matches(row["session_token"], token):
            return False
        cur = conn.execute(
            """
            UPDATE sessoes_ativas
            SET revoked_at=?, revoke_reason=?
            WHERE id=? AND (revoked_at IS NULL OR revoked_at='')
            """,
            (_now(), str(reason or "logout")[:120], int(row["id"])),
        )
        _revoke_refresh_for_session(conn, int(row["id"]), reason)
        conn.commit()
        return cur.rowcount > 0


def revoke_session_by_id(
    session_id: int, username: str, *, reason: str = "revogada"
) -> bool:
    with get_conn() as conn:
        cur = conn.execute(
            """
            UPDATE sessoes_ativas
            SET revoked_at=?, revoke_reason=?
            WHERE id=? AND username=? AND (revoked_at IS NULL OR revoked_at='')
            """,
            (_now(), str(reason or "revogada")[:120], int(session_id), username),
        )
        if cur.rowcount:
            _revoke_refresh_for_session(conn, int(session_id), reason)
        conn.commit()
        return cur.rowcount > 0


def revoke_all_sessions(
    username: str, *, except_token: str = "", reason: str = "logout_all"
) -> int:
    with get_conn() as conn:
        if except_token:
            token_hash = _hash_token(except_token)
            current = conn.execute(
                "SELECT id FROM sessoes_ativas WHERE username=? AND session_token=?",
                (username, token_hash),
            ).fetchone()
            except_id = int(current["id"]) if current else None
            rows = conn.execute(
                """
                SELECT id FROM sessoes_ativas
                WHERE username=?
                  AND (? IS NULL OR id!=?)
                  AND (revoked_at IS NULL OR revoked_at='')
                """,
                (username, except_id, except_id),
            ).fetchall()
            cur = conn.execute(
                """
                UPDATE sessoes_ativas
                SET revoked_at=?, revoke_reason=?
                WHERE username=?
                  AND (? IS NULL OR id!=?)
                  AND (revoked_at IS NULL OR revoked_at='')
                """,
                (
                    _now(),
                    str(reason or "logout_all")[:120],
                    username,
                    except_id,
                    except_id,
                ),
            )
        else:
            rows = conn.execute(
                """
                SELECT id FROM sessoes_ativas
                WHERE username=? AND (revoked_at IS NULL OR revoked_at='')
                """,
                (username,),
            ).fetchall()
            cur = conn.execute(
                """
                UPDATE sessoes_ativas
                SET revoked_at=?, revoke_reason=?
                WHERE username=? AND (revoked_at IS NULL OR revoked_at='')
                """,
                (_now(), str(reason or "logout_all")[:120], username),
            )
        for row in rows:
            _revoke_refresh_for_session(conn, int(row["id"]), reason)
        conn.commit()
        return int(cur.rowcount or 0)


def rotate_refresh_token(refresh_plain: str) -> dict[str, Any]:
    """
    Valida refresh, rotaciona access+refresh.
    Reuso de refresh ja revogado → revoga sessao inteira (deteccao de roubo).
    """
    if not refresh_plain:
        raise ValueError("Refresh token ausente.")
    th = _hash_token(refresh_plain)
    now = _now()
    with get_conn() as conn:
        ref = conn.execute(
            "SELECT * FROM sessoes_refresh WHERE token_hash=?",
            (th,),
        ).fetchone()
        if not ref:
            raise ValueError("Refresh token invalido.")

        ref = dict(ref)
        sess = conn.execute(
            """
            SELECT sa.*, u.authz_version AS current_authz_version
            FROM sessoes_ativas sa
            JOIN usuarios u ON u.username=sa.username
            WHERE sa.id=?
            """,
            (int(ref["session_id"]),),
        ).fetchone()
        if not sess:
            raise ValueError("Sessao nao encontrada.")
        sess = dict(sess)

        # Reuso de token ja revogado: kill session
        if ref.get("revoked_at"):
            conn.execute(
                """
                UPDATE sessoes_ativas
                SET revoked_at=?, revoke_reason=?
                WHERE id=? AND (revoked_at IS NULL OR revoked_at='')
                """,
                (now, "refresh_reuse", int(sess["id"])),
            )
            _revoke_refresh_for_session(conn, int(sess["id"]), "refresh_reuse")
            conn.commit()
            raise ValueError(
                "Refresh token reutilizado. Sessao encerrada por seguranca."
            )

        if sess.get("revoked_at"):
            raise ValueError("Sessao ja revogada.")

        if int(sess.get("authz_version") or 0) != int(
            sess.get("current_authz_version") or 0
        ):
            conn.execute(
                """
                UPDATE sessoes_ativas
                SET revoked_at=?, revoke_reason='authorization_changed'
                WHERE id=? AND COALESCE(revoked_at, '')=''
                """,
                (now, int(sess["id"])),
            )
            _revoke_refresh_for_session(conn, int(sess["id"]), "authorization_changed")
            conn.commit()
            raise ValueError("Permissoes alteradas. Entre novamente.")

        exp = _parse_iso(ref.get("expires_at") or "")
        if exp is not None and _now_dt() > exp:
            conn.execute(
                "UPDATE sessoes_refresh SET revoked_at=? WHERE id=?",
                (now, int(ref["id"])),
            )
            conn.commit()
            raise ValueError("Refresh token expirado.")

        # Rotaciona access token
        new_access = secrets.token_urlsafe(32)
        access_ttl = ACCESS_TTL_SECONDS
        access_expires = utc_iso(_now_dt() + timedelta(seconds=access_ttl))
        conn.execute(
            """
            UPDATE sessoes_ativas
            SET session_token=?, last_seen_at=?, access_expires_at=?
            WHERE id=?
            """,
            (_hash_token(new_access), _now_naive(), access_expires, int(sess["id"])),
        )

        # Revoga refresh atual e cria novo
        new_refresh = secrets.token_urlsafe(48)
        refresh_ttl = REFRESH_TTL_SECONDS
        refresh_expires = utc_iso(_now_dt() + timedelta(seconds=refresh_ttl))
        cur_new = conn.execute(
            """
            INSERT INTO sessoes_refresh (
                session_id, token_hash, created_at, expires_at
            ) VALUES (?, ?, ?, ?)
            """,
            (int(sess["id"]), _hash_token(new_refresh), now, refresh_expires),
        )
        if cur_new.lastrowid is None:
            raise RuntimeError("O refresh token foi inserido sem identificador.")
        new_ref_id = int(cur_new.lastrowid)
        conn.execute(
            """
            UPDATE sessoes_refresh
            SET revoked_at=?, last_used_at=?, replaced_by_id=?
            WHERE id=?
            """,
            (now, now, new_ref_id, int(ref["id"])),
        )
        conn.commit()

    return {
        "access_token": new_access,
        "refresh_token": new_refresh,
        "token_type": "Bearer",
        "expires_in": ACCESS_TTL_SECONDS,
        "refresh_expires_in": REFRESH_TTL_SECONDS,
        "session_id": int(sess["id"]),
        "username": sess.get("username") or "",
        "funcionario_id": sess.get("funcionario_id"),
        "channel": sess.get("channel") or "api",
    }


def list_active_sessions(
    username: str, current_token: str = ""
) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, username, funcionario_id, created_at, last_seen_at, ip, user_agent,
                   channel, client_name, access_expires_at
            FROM sessoes_ativas
            WHERE username=? AND (revoked_at IS NULL OR revoked_at='')
            ORDER BY last_seen_at DESC, id DESC
            """,
            (username,),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["atual"] = False
        item["channel"] = item.get("channel") or "web"
        item["client_name"] = item.get("client_name") or ""
        out.append(item)
    if current_token:
        token_hash = _hash_token(current_token)
        with get_conn() as conn:
            cur = conn.execute(
                "SELECT id FROM sessoes_ativas WHERE session_token=?",
                (token_hash,),
            ).fetchone()
            current_id = int(cur["id"]) if cur else None
        if current_id is not None:
            for item in out:
                if int(item["id"]) == current_id:
                    item["atual"] = True
    return out


def cleanup_expired_sessions(*, purge_revoked_after_days: int = 30) -> dict[str, int]:
    """
    Manutencao leve:
    - revoga refresh tokens ja expirados;
    - revoga sessoes API com access_expires_at no passado (e seus refresh);
    - apaga linhas revogadas antigas (sessoes + refresh) apos N dias.
    """
    now = _now()
    now_dt = _now_dt()
    purge_before = utc_iso(
        now_dt - timedelta(days=max(1, int(purge_revoked_after_days)))
    )
    stats = {
        "refresh_expirados": 0,
        "sessoes_access_expiradas": 0,
        "refresh_purgados": 0,
        "sessoes_purgadas": 0,
    }
    with get_conn() as conn:
        # Refresh expirados ainda ativos
        cur = conn.execute(
            """
            UPDATE sessoes_refresh
            SET revoked_at=?
            WHERE (revoked_at IS NULL OR revoked_at='')
              AND expires_at IS NOT NULL AND expires_at != ''
              AND expires_at < ?
            """,
            (now, now),
        )
        stats["refresh_expirados"] = int(cur.rowcount or 0)

        # Sessoes API com access expirado
        rows = conn.execute(
            """
            SELECT id FROM sessoes_ativas
            WHERE (revoked_at IS NULL OR revoked_at='')
              AND access_expires_at IS NOT NULL AND access_expires_at != ''
              AND access_expires_at < ?
            """,
            (now,),
        ).fetchall()
        for row in rows:
            sid = int(row["id"])
            conn.execute(
                """
                UPDATE sessoes_ativas
                SET revoked_at=?, revoke_reason=?
                WHERE id=? AND (revoked_at IS NULL OR revoked_at='')
                """,
                (now, "access_expirado", sid),
            )
            _revoke_refresh_for_session(conn, sid, "access_expirado")
            stats["sessoes_access_expiradas"] += 1

        cur = conn.execute(
            """
            DELETE FROM sessoes_refresh
            WHERE revoked_at IS NOT NULL AND revoked_at != ''
              AND revoked_at < ?
            """,
            (purge_before,),
        )
        stats["refresh_purgados"] = int(cur.rowcount or 0)

        cur = conn.execute(
            """
            DELETE FROM sessoes_ativas
            WHERE revoked_at IS NOT NULL AND revoked_at != ''
              AND revoked_at < ?
            """,
            (purge_before,),
        )
        stats["sessoes_purgadas"] = int(cur.rowcount or 0)
        conn.commit()
    return stats
