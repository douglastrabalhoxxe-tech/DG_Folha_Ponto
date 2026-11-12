#!/usr/bin/env python3
"""Agente privilegiado para processar solicitacoes de tenants.

Roda como root, fora do processo Flask. A interface web apenas enfileira
solicitacoes; este agente executa o provisionamento controlado e semeia os
dados da empresa na instancia isolada.
"""

from __future__ import annotations

import fcntl
import grp
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

TENANT_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-zA-Z0-9-]{1,63}\.)+[a-zA-Z]{2,63}$")
LOCK_FILE = Path("/run/lock/folha-ponto-provisioner.lock")
POLL_SECONDS = int(os.getenv("FOLHA_PONTO_PROVISIONER_INTERVAL", "5"))
APP_ROOT = Path(
    os.getenv("FOLHA_PONTO_APP_ROOT", str(Path(__file__).resolve().parents[2]))
).resolve()
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))
TENANTS_ROOT = Path(
    os.getenv("FOLHA_PONTO_TENANTS_ROOT", "/var/lib/folha-ponto/tenants")
)
ENV_DIR = Path(os.getenv("FOLHA_PONTO_ENV_DIR", "/etc/folha-ponto"))
SERVICE_USER = os.getenv("FOLHA_PONTO_SERVICE_USER", "folhaponto")
SERVICE_GROUP = os.getenv("FOLHA_PONTO_SERVICE_GROUP", SERVICE_USER)
PROVISION_SCRIPT = APP_ROOT / "deploy" / "oracle" / "provision-tenant.sh"
SEED_SCRIPT = APP_ROOT / "deploy" / "oracle" / "seed-tenant.py"
UPLOAD_ROOT = APP_ROOT / "runtime" / "tenant_uploads"
TENANT_REDIS_URL = os.getenv(
    "FOLHA_PONTO_TENANT_REDIS_URL", "redis://127.0.0.1:6379/0"
)
TENANT_RATELIMIT_STORAGE_URI = os.getenv(
    "FOLHA_PONTO_TENANT_RATELIMIT_STORAGE_URI", "redis://127.0.0.1:6379/1"
)


def db_path() -> str:
    value = os.getenv("FOLHA_PONTO_DB", "").strip()
    if not value:
        raise RuntimeError("FOLHA_PONTO_DB nao configurado para o agente.")
    return value


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(db_path(), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def _redis_endpoint() -> tuple[str, int]:
    parsed = urlsplit(TENANT_REDIS_URL)
    return parsed.hostname or "127.0.0.1", parsed.port or 6379


def _redis_available() -> bool:
    try:
        import redis
    except ImportError:
        return False
    for url in (TENANT_REDIS_URL, TENANT_RATELIMIT_STORAGE_URI):
        try:
            client = redis.Redis.from_url(
                url,
                socket_connect_timeout=1.0,
                socket_timeout=1.0,
            )
            if not client.ping():
                return False
        except Exception:
            return False
    return True


def update_status(request_id: int, status: str, message: str) -> None:
    now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
    with connect() as conn:
        conn.execute(
            """
            UPDATE tenant_provisioning_requests
            SET status = ?, message = ?, updated_at = ?,
                started_at = CASE WHEN started_at = '' THEN ? ELSE started_at END,
                finished_at = CASE WHEN ? IN ('concluido', 'erro') THEN ? ELSE finished_at END
            WHERE id = ?
            """,
            (status, message[:1000], now, now, status, now, request_id),
        )
        conn.commit()


def next_request() -> sqlite3.Row | None:
    with connect() as conn:
        return conn.execute(
            """
            SELECT id, tenant, domain, port, emitir_https, usar_redis,
                   empresa_nome, empresa_cnpj, empresa_endereco, empresa_cidade,
                   empresa_estado, empresa_cep, empresa_telefone, empresa_email,
                   logo_filename, admin_username, admin_password_enc
            FROM tenant_provisioning_requests
            WHERE status = 'pendente'
            ORDER BY id
            LIMIT 1
            """
        ).fetchone()


def _decrypt_admin_password(value: object) -> str:
    text = str(value or "")
    if not text:
        return ""
    from nucleo.field_crypto import decrypt_text

    return decrypt_text(text)


def _read_env_file(env_path: Path) -> dict[str, str]:
    existing: dict[str, str] = {}
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return existing
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        existing[name.strip()] = value.strip()
    return existing


def write_env(
    tenant: str,
    domain: str,
    port: int,
    secure_https: bool = True,
    usar_redis: bool = False,
) -> Path:
    data_root = TENANTS_ROOT / tenant
    env_path = ENV_DIR / f"{tenant}.env"
    env_path.parent.mkdir(parents=True, exist_ok=True)
    existing = _read_env_file(env_path)

    values = {
        "FLASK_ENV": "production",
        "FOLHA_PONTO_HOST": "127.0.0.1",
        "FOLHA_PONTO_PORT": str(port),
        "FOLHA_PONTO_DB": str(data_root / "dados" / "folha_ponto.db"),
        "FOLHA_PONTO_BACKUP_DIR": str(data_root / "dados" / "backup"),
        "FOLHA_PONTO_ALLOWED_PATH_ROOTS": str(data_root),
        "FOLHA_PONTO_AUDIT_LOG_DIR": str(data_root / "runtime" / "audit"),
        "FOLHA_PONTO_BRANDING_DIR": str(data_root / "branding"),
        "FOLHA_PONTO_DOCUMENTACAO_DIR": str(data_root / "documentacao"),
        "FOLHA_PONTO_SIGNATURE_PHOTO_DIR": str(data_root / "assinaturas_espelho"),
        "FOLHA_PONTO_SECRET": existing.get("FOLHA_PONTO_SECRET") or secrets.token_urlsafe(48),
        "FOLHA_PONTO_FIELD_KEY": existing.get("FOLHA_PONTO_FIELD_KEY") or secrets.token_urlsafe(48),
        "FOLHA_PONTO_BACKUP_KEY": existing.get("FOLHA_PONTO_BACKUP_KEY") or secrets.token_urlsafe(48),
        "FOLHA_PONTO_AUDIT_KEY": existing.get("FOLHA_PONTO_AUDIT_KEY") or secrets.token_urlsafe(48),
        "FOLHA_PONTO_TRUST_PROXY": "1",
        "FOLHA_PONTO_COOKIE_SECURE": "1" if secure_https else "0",
        "FOLHA_PONTO_FORCE_HTTPS": "0",
        "FOLHA_PONTO_FORCE_HSTS": "1" if secure_https else "0",
        "FOLHA_PONTO_TRUSTED_HOSTS": domain,
        "WAITRESS_THREADS": "4",
        "FOLHA_PONTO_USE_WAITRESS": "1",
        "FOLHA_PONTO_ENABLE_JOBS": "1",
        "FOLHA_PONTO_ENABLE_SCHEDULER": "1",
        "FOLHA_PONTO_JOB_POLL_SECONDS": "5",
        "FOLHA_PONTO_DEMO_MODE": "0",
    }
    if usar_redis:
        values["FOLHA_PONTO_DISABLE_REDIS"] = "0"
        values["REDIS_URL"] = TENANT_REDIS_URL
        values["RATELIMIT_STORAGE_URI"] = TENANT_RATELIMIT_STORAGE_URI
    else:
        values["FOLHA_PONTO_DISABLE_REDIS"] = "1"
        values["FOLHA_PONTO_ALLOW_MEMORY_RATELIMIT"] = "1"
    content = "".join(f"{key}={value}\n" for key, value in values.items())

    fd, temporary = tempfile.mkstemp(prefix=f".{tenant}.env.", dir=str(env_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chown(temporary, 0, 0)
        os.chmod(temporary, 0o600)
        os.replace(temporary, env_path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return env_path


def _copy_logo(tenant: str, logo_filename: str) -> str:
    name = Path(str(logo_filename or "")).name
    if not name:
        return ""
    source = UPLOAD_ROOT / tenant / name
    if not source.is_file():
        return ""
    data_root = TENANTS_ROOT / tenant
    branding_dir = data_root / "branding"
    branding_dir.mkdir(parents=True, exist_ok=True)
    destination = branding_dir / name
    shutil.copyfile(source, destination)
    try:
        import pwd

        group = grp.getgrnam(SERVICE_GROUP).gr_gid
        owner = pwd.getpwnam(SERVICE_USER).pw_uid
        os.chown(branding_dir, owner, group)
        os.chmod(branding_dir, 0o750)
        os.chown(destination, 0, group)
        os.chmod(destination, 0o640)
    except (KeyError, ImportError):
        os.chmod(destination, 0o600)
    return f"/tenant-logo/{name}"


def _write_seed_file(tenant: str, payload: dict[str, Any]) -> Path:
    seed_path = ENV_DIR / f"{tenant}.seed.json"
    seed_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{tenant}.seed.", dir=str(seed_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, seed_path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return seed_path


def provision(request_id: int, row: sqlite3.Row) -> None:
    tenant = str(row["tenant"])
    domain = str(row["domain"])
    port = int(row["port"])
    emitir_https = bool(row["emitir_https"])
    usar_redis = bool(row["usar_redis"])

    if not TENANT_RE.fullmatch(tenant):
        raise ValueError("Tenant invalido.")
    if not DOMAIN_RE.fullmatch(domain):
        raise ValueError("Dominio invalido.")
    if port < 1024 or port > 65535:
        raise ValueError("Porta invalida.")
    if port == 5000:
        raise ValueError("A porta 5000 e reservada ao painel de controle.")
    if usar_redis and not _redis_available():
        host, redis_port = _redis_endpoint()
        raise ValueError(
            f"Redis solicitado, mas nao esta acessivel em {host}:{redis_port}."
        )

    admin_password = _decrypt_admin_password(row["admin_password_enc"])
    if not admin_password:
        raise ValueError("Senha inicial do admin ausente ou invalida.")

    update_status(request_id, "processando", "Gerando configuracao da empresa e do tenant.")
    write_env(tenant, domain, port, emitir_https, usar_redis)
    logo_path = _copy_logo(tenant, str(row["logo_filename"] or ""))

    seed_payload = {
        "tenant": tenant,
        "domain": domain,
        "empresa_nome": str(row["empresa_nome"] or tenant),
        "empresa_cnpj": str(row["empresa_cnpj"] or ""),
        "empresa_endereco": str(row["empresa_endereco"] or ""),
        "empresa_cidade": str(row["empresa_cidade"] or ""),
        "empresa_estado": str(row["empresa_estado"] or ""),
        "empresa_cep": str(row["empresa_cep"] or ""),
        "empresa_telefone": str(row["empresa_telefone"] or ""),
        "empresa_email": str(row["empresa_email"] or ""),
        "logo_path": logo_path,
        "admin_password": admin_password,
    }
    seed_path = _write_seed_file(tenant, seed_payload)

    environment = os.environ.copy()
    environment["FOLHA_PONTO_TENANT_SEED"] = str(seed_path)
    environment["FOLHA_PONTO_TENANT_SEED_SCRIPT"] = str(SEED_SCRIPT)
    try:
        subprocess.run(
            [str(PROVISION_SCRIPT), tenant, domain, str(port)],
            check=True,
            text=True,
            capture_output=True,
            timeout=300,
            env=environment,
        )
    finally:
        try:
            seed_path.unlink()
        except OSError:
            pass

    if emitir_https:
        email = os.getenv("FOLHA_PONTO_CERTBOT_EMAIL", "").strip()
        command = ["certbot", "--nginx", "-d", domain, "--non-interactive", "--agree-tos", "--redirect"]
        if email:
            command.extend(["-m", email])
        else:
            command.append("--register-unsafely-without-email")
        result = subprocess.run(command, text=True, capture_output=True, timeout=300)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "falha desconhecida").strip()
            write_env(tenant, domain, port, False, usar_redis)
            subprocess.run(
                ["systemctl", "restart", f"folha-ponto@{tenant}"],
                check=False,
                text=True,
                capture_output=True,
                timeout=60,
            )
            update_status(
                request_id,
                "concluido",
                f"Empresa criada em http://{domain}. HTTPS nao emitido: {detail}",
            )
            return

    scheme = "https" if emitir_https else "http"
    update_status(request_id, "concluido", f"Empresa disponivel em {scheme}://{domain}")


def main() -> None:
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    lock = open(LOCK_FILE, "w", encoding="utf-8")
    try:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return

    for stale in ENV_DIR.glob("*.seed.json"):
        try:
            stale.unlink()
        except OSError:
            pass

    now = __import__("datetime").datetime.now(
        __import__("datetime").timezone.utc
    ).isoformat()
    with connect() as conn:
        conn.execute(
            """
            UPDATE tenant_provisioning_requests
            SET status = 'pendente',
                message = 'Reprocessando apos reinicio do agente.',
                updated_at = ?
            WHERE status = 'processando'
            """,
            (now,),
        )
        conn.commit()

    while True:
        try:
            row = next_request()
            if row is not None:
                provision(int(row["id"]), row)
        except Exception as exc:  # noqa: BLE001 - o agente deve continuar vivo.
            try:
                if "row" in locals() and row is not None:
                    update_status(int(row["id"]), "erro", str(exc))
            except Exception:
                pass
            print(f"Erro no provisionamento: {exc}", flush=True)
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
