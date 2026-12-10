"""Web Push + caixa de notificacoes do portal do funcionario."""
from __future__ import annotations

import base64
import contextlib
import ipaddress
import json
import logging
import os
import re
import socket
from datetime import datetime
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlencode, urlsplit, urlunsplit

from nucleo import paths
from nucleo.database import get_conn

logger = logging.getLogger(__name__)

_BASE_DIR = Path(__file__).resolve().parent.parent
_VAPID_PATH = paths.vapid_key_file()
_PUSH_ALLOWED_HOSTS = {
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
    "web.push.apple.com",
    "notify.windows.com",
}

_PUSH_DEEP_LINKS: dict[str, tuple[str, str]] = {
    "aviso": ("/app/funcionario/mes", "avisos-rh"),
    "aviso_rh": ("/app/funcionario/mes", "avisos-rh"),
    "vale": ("/app/funcionario/mes", "vales-descontos"),
    "vale_lancado": ("/app/funcionario/mes", "vales-descontos"),
    "espelho": ("/app/funcionario/espelho", ""),
    "espelho_disponivel": ("/app/funcionario/espelho", ""),
    "ciencia": ("/app/funcionario/espelho", ""),
    "ciencia_espelho": ("/app/funcionario/espelho", ""),
    "contestacao": ("/app/funcionario/contestacoes", ""),
    "contestacao_atualizada": ("/app/funcionario/contestacoes", ""),
    "pendencia_ponto": ("/app/funcionario/ponto", ""),
}

_PUSH_TIPOS_COM_PERIODO = {
    "vale",
    "vale_lancado",
    "espelho",
    "espelho_disponivel",
    "ciencia",
    "ciencia_espelho",
    "pendencia_ponto",
}

_PUSH_TIPOS_CIENCIA = {
    "espelho",
    "espelho_disponivel",
    "ciencia",
    "ciencia_espelho",
}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _tipo_push_normalizado(tipo: str) -> str:
    return str(tipo or "").strip().lower().replace("-", "_").replace(" ", "_")


def _url_interna_segura(url: str) -> str:
    """Aceita apenas caminho relativo ao mesmo host; bloqueia URL externa/protocol-relative."""
    value = str(url or "").strip()
    if not value:
        return ""
    value_lower = value.lower()
    if (
        "\\" in value
        or "%5c" in value_lower
        or any(ord(char) < 0x20 or ord(char) == 0x7F for char in value)
    ):
        return ""
    try:
        parsed = urlsplit(value)
    except ValueError:
        return ""
    if parsed.scheme or parsed.netloc or not parsed.path.startswith("/"):
        return ""
    if parsed.path.startswith("//"):
        return ""
    return urlunsplit(("", "", parsed.path, parsed.query, parsed.fragment))


def _inteiro_meta(meta: dict[str, Any], key: str) -> int | None:
    try:
        return int(str(meta.get(key) or ""))
    except (TypeError, ValueError):
        return None


def resolver_deep_link_push(
    tipo: str,
    *,
    meta: dict[str, Any] | None = None,
    url_fallback: str = "/app/funcionario/",
) -> str:
    """Resolve tipo de notificacao para uma tela interna e previsivel do portal."""
    tipo_norm = _tipo_push_normalizado(tipo)
    target = _PUSH_DEEP_LINKS.get(tipo_norm)
    if target is None:
        return _url_interna_segura(url_fallback) or "/app/funcionario/"

    path, fragment = target
    metadata = meta if isinstance(meta, dict) else {}
    params: list[tuple[str, int]] = []

    mes = _inteiro_meta(metadata, "mes")
    ano = _inteiro_meta(metadata, "ano")
    if tipo_norm in {"vale", "vale_lancado"}:
        mes = mes if mes is not None else _inteiro_meta(metadata, "mes_desconto")
        ano = ano if ano is not None else _inteiro_meta(metadata, "ano_desconto")
    periodo_valido = (
        mes is not None
        and ano is not None
        and 1 <= mes <= 12
        and 2000 <= ano <= 2100
    )
    if (
        tipo_norm in _PUSH_TIPOS_COM_PERIODO
        and periodo_valido
        and mes is not None
        and ano is not None
    ):
        params.extend((("mes", mes), ("ano", ano)))
    elif (
        tipo_norm in {"contestacao", "contestacao_atualizada"}
        and ano is not None
        and 2000 <= ano <= 2100
    ):
        params.append(("ano", ano))

    contestacao_id = _inteiro_meta(metadata, "contestacao_id")
    if (
        tipo_norm in {"contestacao", "contestacao_atualizada"}
        and contestacao_id is not None
        and contestacao_id > 0
    ):
        params.append(("id", contestacao_id))

    if tipo_norm in _PUSH_TIPOS_CIENCIA:
        params.append(("aceitar", 1))

    query = urlencode(params)
    return urlunsplit(("", "", path, query, fragment))


def ensure_vapid_keys() -> dict[str, str]:
    """Gera/carrega par VAPID em dados/vapid_keys.json."""
    env_pub = (os.getenv("FOLHA_PONTO_VAPID_PUBLIC") or "").strip()
    env_priv = (os.getenv("FOLHA_PONTO_VAPID_PRIVATE") or "").strip()
    env_mail = (os.getenv("FOLHA_PONTO_VAPID_CONTACT") or "mailto:admin@localhost").strip()
    if env_pub and env_priv:
        return {"public_key": env_pub, "private_key": env_priv, "contact": env_mail}

    if _VAPID_PATH.exists():
        try:
            data = json.loads(_VAPID_PATH.read_text(encoding="utf-8"))
            if data.get("public_key") and data.get("private_key"):
                data.setdefault("contact", env_mail)
                return data
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "push", "etapa": "leitura_vapid"})
            logger.exception("Falha ao ler VAPID keys; regenerando.")

    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec

        private_key = ec.generate_private_key(ec.SECP256R1())
        priv_bytes = private_key.private_numbers().private_value.to_bytes(32, "big")
        pub_bytes = private_key.public_key().public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint,
        )
        data = {
            "public_key": _b64url(pub_bytes),
            "private_key": _b64url(priv_bytes),
            "contact": env_mail,
        }
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "push", "etapa": "geracao_vapid"})
        logger.exception("Nao foi possivel gerar VAPID; push desabilitado.")
        return {"public_key": "", "private_key": "", "contact": env_mail}

    _VAPID_PATH.parent.mkdir(parents=True, exist_ok=True)
    _VAPID_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
    with contextlib.suppress(OSError):
        os.chmod(_VAPID_PATH, 0o600)
    return data


def get_vapid_public_key() -> str:
    return ensure_vapid_keys().get("public_key") or ""


def _validate_push_endpoint(endpoint: str) -> str:
    """Valida destino Web Push e seus endereços resolvidos antes da conexão."""
    value = str(endpoint or "").strip()
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Endpoint de push invalido.") from exc
    if (
        parsed.scheme.lower() != "https"
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or port not in (None, 443)
    ):
        raise ValueError("Endpoint de push invalido.")
    try:
        normalized_host = hostname.rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise ValueError("Endpoint de push invalido.") from exc
    if not any(
        normalized_host == allowed
        or normalized_host.endswith("." + allowed)
        for allowed in _PUSH_ALLOWED_HOSTS
    ):
        raise ValueError("Provedor de push nao autorizado.")
    try:
        infos = socket.getaddrinfo(
            normalized_host,
            443,
            type=socket.SOCK_STREAM,
        )
    except OSError as exc:
        raise ValueError("Nao foi possivel validar o provedor de push.") from exc
    addresses = {str(info[4][0]) for info in infos if info[4]}
    if not addresses:
        raise ValueError("Nao foi possivel validar o provedor de push.")
    for address in addresses:
        try:
            resolved = ipaddress.ip_address(address)
        except ValueError as exc:
            raise ValueError("Endereco de push invalido.") from exc
        if not resolved.is_global:
            raise ValueError("Endpoint de push aponta para endereco nao publico.")
    return value


def save_subscription(
    *,
    username: str,
    funcionario_id: int | None,
    endpoint: str,
    p256dh: str,
    auth: str,
    user_agent: str = "",
) -> int:
    endpoint = _validate_push_endpoint(endpoint)
    p256dh = str(p256dh or "").strip()
    auth = str(auth or "").strip()
    if not p256dh or not auth:
        raise ValueError("Chaves de assinatura push incompletas.")
    now = _now()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO push_subscriptions (
                username, funcionario_id, endpoint, p256dh, auth,
                user_agent, created_at, last_seen_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(endpoint) DO UPDATE SET
                username=excluded.username,
                funcionario_id=excluded.funcionario_id,
                p256dh=excluded.p256dh,
                auth=excluded.auth,
                user_agent=excluded.user_agent,
                last_seen_at=excluded.last_seen_at
            """,
            (
                str(username or "").strip(),
                int(funcionario_id) if funcionario_id not in (None, "", 0, "0") else None,
                endpoint,
                p256dh,
                auth,
                str(user_agent or "")[:180],
                now,
                now,
            ),
        )
        row = conn.execute(
            "SELECT id FROM push_subscriptions WHERE endpoint=?",
            (endpoint,),
        ).fetchone()
        conn.commit()
        return int(row["id"])


def remove_subscription(endpoint: str, username: str = "") -> bool:
    with get_conn() as conn:
        if username:
            cur = conn.execute(
                "DELETE FROM push_subscriptions WHERE endpoint=? AND username=?",
                (endpoint, username),
            )
        else:
            cur = conn.execute(
                "DELETE FROM push_subscriptions WHERE endpoint=?",
                (endpoint,),
            )
        conn.commit()
        return cur.rowcount > 0


def criar_notificacao_portal(
    *,
    funcionario_id: int | None,
    username: str = "",
    tipo: str,
    titulo: str,
    corpo: str,
    url: str = "/app/funcionario/",
    meta: dict[str, Any] | None = None,
) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO notificacoes_portal (
                funcionario_id, username, tipo, titulo, corpo, url,
                lida, meta_json, criada_em
            ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                int(funcionario_id) if funcionario_id not in (None, "", 0, "0") else None,
                str(username or "").strip(),
                str(tipo or "info")[:60],
                str(titulo or "")[:160],
                str(corpo or "")[:500],
                str(url or "/app/funcionario/")[:300],
                json.dumps(meta or {}, ensure_ascii=False),
                _now(),
            ),
        )
        nid = int(cur.lastrowid or 0)
        conn.commit()
    return nid


def _meta_aviso_id(meta_json: Any) -> int | None:
    """Extrai aviso_id do meta_json da notificacao (robusto a formatos)."""
    if meta_json in (None, "", "{}", "null"):
        return None
    data = meta_json
    if isinstance(meta_json, str):
        try:
            data = json.loads(meta_json)
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "push", "etapa": "parse_meta"})
            return None
    if not isinstance(data, dict):
        return None
    raw = cast(dict[str, Any], data).get("aviso_id")
    if raw in (None, "", 0, "0"):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def purgar_notificacoes_aviso_orfaos(
    *,
    funcionario_id: int | None = None,
) -> int:
    """
    Remove da caixa notificacoes de aviso_rh cujo aviso foi excluido/desativado
    ou que nunca tiveram meta.aviso_id e ja nao ha aviso com o mesmo titulo.
    Corrige 'fantasmas' como 'Enviar a Nota' apos o RH apagar o aviso.
    """
    with get_conn() as conn:
        avisos = conn.execute(
            "SELECT id, titulo, COALESCE(ativo, 0) AS ativo FROM avisos_portal"
        ).fetchall()
        ativos_ids = {int(r["id"]) for r in avisos if int(r["ativo"] or 0) == 1}
        titulos_ativos = {
            str(r["titulo"] or "").strip()
            for r in avisos
            if int(r["ativo"] or 0) == 1 and str(r["titulo"] or "").strip()
        }

        q = "SELECT id, titulo, meta_json FROM notificacoes_portal WHERE tipo='aviso_rh'"
        params: list[Any] = []
        if funcionario_id is not None:
            q += " AND funcionario_id=?"
            params.append(int(funcionario_id))
        rows = conn.execute(q, params).fetchall()

        ids_remover: list[int] = []
        for row in rows:
            aid = _meta_aviso_id(row["meta_json"])
            titulo = str(row["titulo"] or "").strip()
            if aid is not None:
                # Aviso sumiu ou foi desativado => some da caixa
                if aid not in ativos_ids:
                    ids_remover.append(int(row["id"]))
                continue
            # Meta antiga sem aviso_id: so mantem se ainda existe aviso ativo com mesmo titulo
            if titulo and titulo not in titulos_ativos or not titulo:
                ids_remover.append(int(row["id"]))

        if not ids_remover:
            return 0
        placeholders = ",".join("?" * len(ids_remover))
        cur = conn.execute(
            f"DELETE FROM notificacoes_portal WHERE id IN ({placeholders})",
            ids_remover,
        )
        conn.commit()
        total = int(cur.rowcount or 0)
        if total:
            logger.info(
                "Purgadas %s notificacoes orfas de aviso_rh (fid=%s)",
                total,
                funcionario_id,
            )
        return total


def listar_notificacoes_portal(
    *,
    funcionario_id: int | None = None,
    username: str = "",
    apenas_nao_lidas: bool = False,
    limit: int = 30,
) -> list[dict[str, Any]]:
    # Garante que aviso apagado/desativado nao continue na caixa do portal
    try:
        purgar_notificacoes_aviso_orfaos(funcionario_id=funcionario_id)
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "push", "etapa": "purga_orfaos"})
        logger.exception("Falha ao purgar notificacoes orfas de aviso_rh")

    q = ["SELECT * FROM notificacoes_portal WHERE 1=1"]
    params: list[Any] = []
    if funcionario_id is not None:
        q.append(" AND funcionario_id=?")
        params.append(int(funcionario_id))
    if username:
        q.append(" AND (username=? OR username='' OR username IS NULL)")
        params.append(username)
    if apenas_nao_lidas:
        q.append(" AND COALESCE(lida, 0)=0")
    q.append(" ORDER BY id DESC LIMIT ?")
    params.append(int(limit))
    with get_conn() as conn:
        rows = conn.execute("".join(q), params).fetchall()
    return [dict(r) for r in rows]


def marcar_notificacao_lida(notif_id: int, *, funcionario_id: int | None = None, username: str = "") -> bool:
    with get_conn() as conn:
        q = "UPDATE notificacoes_portal SET lida=1 WHERE id=?"
        params: list[Any] = [int(notif_id)]
        if funcionario_id is not None:
            q += " AND funcionario_id=?"
            params.append(int(funcionario_id))
        if username:
            q += " AND (username=? OR username='' OR username IS NULL)"
            params.append(username)
        cur = conn.execute(q, params)
        conn.commit()
        return cur.rowcount > 0


def excluir_notificacoes_por_aviso(aviso_id: int) -> int:
    """Remove da caixa as notificacoes geradas por um aviso do RH."""
    aid = int(aviso_id)
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, meta_json FROM notificacoes_portal WHERE tipo='aviso_rh'"
        ).fetchall()
        ids = [int(r["id"]) for r in rows if _meta_aviso_id(r["meta_json"]) == aid]
        total = 0
        if ids:
            placeholders = ",".join("?" * len(ids))
            cur = conn.execute(
                f"DELETE FROM notificacoes_portal WHERE id IN ({placeholders})",
                ids,
            )
            total = int(cur.rowcount or 0)
        # Meta legada não JSON: comparar tokens inteiros, nunca prefixos (1/12).
        # JSON válido continua tendo somente seu aviso_id de primeiro nível.
        if total == 0:
            legacy_ids = []
            for row in rows:
                raw = row["meta_json"]
                try:
                    json.loads(raw)
                except (TypeError, ValueError):
                    candidates = re.findall(
                        r'"aviso_id"\s*:\s*(?:"(-?\d+)"|(-?\d+))(?=\s*(?:[,}]|$))',
                        str(raw or ""),
                    )
                    try:
                        candidate_ids = {int(quoted or number) for quoted, number in candidates}
                    except ValueError:
                        continue  # Inteiro legado inválido/excessivo não autoriza exclusão.
                    if candidate_ids == {aid}:
                        legacy_ids.append(int(row["id"]))
            if legacy_ids:
                placeholders = ",".join("?" * len(legacy_ids))
                cur = conn.execute(
                    f"DELETE FROM notificacoes_portal WHERE id IN ({placeholders})",
                    legacy_ids,
                )
                total = int(cur.rowcount or 0)
        conn.commit()
    return total


def excluir_notificacoes_aviso_por_titulo(
    titulo: str,
    funcionario_id: int | None = None,
    *,
    corpo: str = "",
) -> int:
    """
    Remove notificacoes aviso_rh pelo titulo (e opcionalmente corpo).
    Sem funcionario_id: limpa de todos (aviso 'todos' ou meta antiga sem id).
    """
    titulo = str(titulo or "").strip()
    if not titulo:
        return 0
    corpo = str(corpo or "").strip()
    with get_conn() as conn:
        total = 0
        if funcionario_id is not None:
            cur = conn.execute(
                """
                DELETE FROM notificacoes_portal
                WHERE tipo='aviso_rh' AND titulo=? AND funcionario_id=?
                """,
                (titulo[:160], int(funcionario_id)),
            )
            total += int(cur.rowcount or 0)
            # Meta antiga sem aviso_id: tambem limpa pelo titulo em qualquer funcionario
            # apenas quando o aviso individual ja foi apagado e restou fantasma
        # Sempre tenta limpeza global por titulo (aviso pode ter ido a varios)
        cur = conn.execute(
            """
            DELETE FROM notificacoes_portal
            WHERE tipo='aviso_rh' AND titulo=?
            """,
            (titulo[:160],),
        )
        total += int(cur.rowcount or 0)
        if corpo:
            cur = conn.execute(
                """
                DELETE FROM notificacoes_portal
                WHERE tipo='aviso_rh' AND titulo=? AND corpo=?
                """,
                (titulo[:160], corpo[:500]),
            )
            total += int(cur.rowcount or 0)
        conn.commit()
        return total


def _subscriptions_for_funcionario(
    funcionario_id: int,
) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT * FROM push_subscriptions
            WHERE funcionario_id=?
            ORDER BY last_seen_at DESC
            """,
            (int(funcionario_id),),
        ).fetchall()
    return [dict(r) for r in rows]


def _send_web_push(
    subscription: dict[str, Any], payload: dict[str, Any]
) -> bool:
    try:
        endpoint = _validate_push_endpoint(str(subscription.get("endpoint") or ""))
    except ValueError as exc:
        logger.warning("Assinatura Web Push rejeitada antes do envio: %s", exc)
        return False
    keys = ensure_vapid_keys()
    if not keys.get("public_key") or not keys.get("private_key"):
        logger.warning("VAPID ausente; push em background desabilitado.")
        return False
    try:
        from pywebpush import webpush  # pyright: ignore[reportMissingTypeStubs]
    except ImportError:
        logger.warning("pywebpush nao instalado; web push ignorado (caixa portal ativa).")
        return False

    claims: dict[str, str | int] = {
        "sub": keys.get("contact") or "mailto:admin@localhost"
    }
    requests_session: Any = None
    try:
        import requests  # pyright: ignore[reportMissingTypeStubs]

        requests_session = requests.Session()
        requests_session.max_redirects = 0
    except ImportError:
        pass
    try:
        webpush(
            subscription_info={
                "endpoint": endpoint,
                "keys": {
                    "p256dh": subscription["p256dh"],
                    "auth": subscription["auth"],
                },
            },
            data=json.dumps(payload, ensure_ascii=False),
            vapid_private_key=keys["private_key"],
            vapid_claims=claims,
            ttl=86400,
            timeout=12,
            requests_session=requests_session,
        )
        return True
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "push", "etapa": "envio"})
        msg = str(exc)
        if "410" in msg or "404" in msg or "expired" in msg.lower() or "unsubscribed" in msg.lower():
            remove_subscription(subscription.get("endpoint") or "")
        logger.warning(
            "Falha web push endpoint=%s: %s",
            (subscription.get("endpoint") or "")[:80],
            exc,
        )
        return False
    finally:
        if requests_session is not None:
            requests_session.close()


def notify_funcionario(
    funcionario_id: int,
    *,
    tipo: str,
    titulo: str,
    corpo: str,
    url: str = "/app/funcionario/",
    username: str = "",
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Cria notificacao na caixa e tenta Web Push (app fechado) nas inscricoes."""
    metadata: dict[str, Any] = dict(meta) if isinstance(meta, dict) else {}
    deep_link = resolver_deep_link_push(
        tipo,
        meta=metadata,
        url_fallback=url,
    )
    nid = criar_notificacao_portal(
        funcionario_id=funcionario_id,
        username=username,
        tipo=tipo,
        titulo=titulo,
        corpo=corpo,
        url=deep_link,
        meta=metadata,
    )
    payload: dict[str, Any] = {
        "title": titulo,
        "body": corpo,
        "url": deep_link,
        "tipo": tipo,
        "meta": metadata,
        "notif_id": nid,
        "tag": f"folha-{tipo}-{nid}",
        "requireInteraction": True,
    }
    subs = _subscriptions_for_funcionario(funcionario_id)
    sent = 0
    for sub in subs:
        if _send_web_push(sub, payload):
            sent += 1
    if not subs:
        logger.info(
            "Sem inscricao push para funcionario_id=%s (usuario precisa abrir o portal e ativar notificacoes).",
            funcionario_id,
        )
    return {"notif_id": nid, "push_sent": sent, "subscriptions": len(subs)}


def notify_vale_lancado(
    funcionario_id: int,
    valor: float,
    descricao: str = "",
    *,
    mes_desconto: int | None = None,
    ano_desconto: int | None = None,
) -> None:
    """Push + caixa do portal ao lancar vale (ciencia de vales e opcional)."""
    desc = (descricao or "Adiantamento").strip()
    url = "/app/funcionario/mes"
    try:
        if mes_desconto and ano_desconto:
            url = (
                f"/app/funcionario/mes?fid={int(funcionario_id)}"
                f"&mes={int(mes_desconto)}&ano={int(ano_desconto)}"
            )
    except (TypeError, ValueError):
        pass
    notify_funcionario(
        int(funcionario_id),
        tipo="vale",
        titulo="Novo vale lançado",
        corpo=(
            f"Foi lançado um vale de R$ {float(valor):.2f} ({desc}). "
            "Abra o menu Mês no portal para conferir e confirmar ciência."
        ),
        url=url,
        meta={
            "valor": float(valor),
            "descricao": desc,
            "mes": mes_desconto,
            "ano": ano_desconto,
            "mes_desconto": mes_desconto,
            "ano_desconto": ano_desconto,
        },
    )


def notify_espelho_disponivel(funcionario_id: int, mes: int, ano: int) -> None:
    notify_funcionario(
        int(funcionario_id),
        tipo="espelho",
        titulo="Espelho disponivel para ciencia",
        corpo=f"Seu espelho de {int(mes):02d}/{int(ano)} esta disponivel para conferencia.",
        url=f"/relatorio/imprimir/{int(funcionario_id)}/{int(mes)}/{int(ano)}",
        meta={"mes": int(mes), "ano": int(ano)},
    )


def notify_contestacao_atualizada(
    funcionario_id: int,
    mes: int,
    ano: int,
    status: str,
    parecer: str = "",
    *,
    contestacao_id: int | None = None,
) -> None:
    notify_funcionario(
        int(funcionario_id),
        tipo="contestacao",
        titulo=f"Contestacao do espelho: {status}",
        corpo=(parecer or f"Sua contestacao de {int(mes):02d}/{int(ano)} foi atualizada.")[:300],
        url="/app/funcionario/",
        meta={
            "mes": int(mes),
            "ano": int(ano),
            "status": status,
            "contestacao_id": contestacao_id,
        },
    )


def notify_pendencia_ponto(funcionario_id: int, mensagem: str) -> None:
    notify_funcionario(
        int(funcionario_id),
        tipo="pendencia_ponto",
        titulo="Pendencia de ponto",
        corpo=mensagem or "Ha pendencias no seu ponto. Procure o RH.",
        url="/app/funcionario/",
    )
