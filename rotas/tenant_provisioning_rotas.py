from __future__ import annotations

import os
import re
import secrets
import socket
import sqlite3
import time
import unicodedata
from pathlib import Path

from flask import flash, redirect, render_template, request, url_for
from werkzeug.utils import secure_filename

from nucleo.auth import is_admin, login_required
from nucleo.field_crypto import encrypt_text
from nucleo.security_integrity import PasswordPolicyError, validate_password_policy
from servicos.tenant_provisioning_service import (
    create_request,
    list_requests,
    used_ports,
)

BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_ROOT = BASE_DIR / "runtime" / "tenant_uploads"
ALLOWED_LOGO_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
MAX_LOGO_BYTES = 2 * 1024 * 1024
_TENANT_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
_LOGO_INVALIDA = "Logo invalida. Use PNG, JPG, GIF ou WEBP."


def _slugify(text: str) -> str:
    normalized = (
        unicodedata.normalize("NFKD", text or "")
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    slug = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")
    return (slug[:32].strip("-") or "empresa")


def _find_free_port(start: int = 5001) -> int:
    reserved = used_ports()
    for port in range(start, 65535):
        if port in reserved:
            continue
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
        return port
    raise ValueError("Nenhuma porta livre encontrada.")


def _validar_tenant(tenant: str) -> str:
    """Impede que o tenant seja usado como caminho (traversal/absoluto/vazio)."""
    valor = str(tenant or "").strip().lower()
    if not _TENANT_PATTERN.fullmatch(valor):
        raise ValueError("Tenant invalido. Use letras, numeros, '-' e '_'.")
    return valor


def _logo_magic_valido(sample: bytes, extension: str) -> bool:
    """Confere os magic bytes reais, sem confiar somente na extensao."""
    if extension == "png":
        return sample.startswith(b"\x89PNG\r\n\x1a\n")
    if extension in {"jpg", "jpeg"}:
        return sample.startswith(b"\xff\xd8\xff")
    if extension == "gif":
        return sample.startswith((b"GIF87a", b"GIF89a"))
    if extension == "webp":
        return sample.startswith(b"RIFF") and sample[8:12] == b"WEBP"
    return False


def _save_logo(tenant: str, upload) -> str:
    tenant = _validar_tenant(tenant)
    filename = secure_filename(upload.filename or "")
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension not in ALLOWED_LOGO_EXTENSIONS:
        raise ValueError(_LOGO_INVALIDA)

    stream = getattr(upload, "stream", None)
    if stream is None:
        raise ValueError(_LOGO_INVALIDA)
    try:
        sample = stream.read(MAX_LOGO_BYTES + 1)
        stream.seek(0)
    except (OSError, ValueError):
        raise ValueError(_LOGO_INVALIDA) from None
    if len(sample) > MAX_LOGO_BYTES:
        raise ValueError("Logo excede o limite de 2 MB.")
    if not _logo_magic_valido(sample, extension):
        raise ValueError(_LOGO_INVALIDA)

    target_dir = UPLOAD_ROOT / tenant
    target_dir.mkdir(parents=True, exist_ok=True)
    # Nome unico: timestamp + aleatoriedade evitam substituir logo anterior
    # e impedem colisao entre tenants que enviam o mesmo nome de arquivo.
    stored_name = f"{int(time.time())}_{secrets.token_hex(8)}_{filename}"
    upload.save(target_dir / stored_name)
    return stored_name


def init_tenant_provisioning_routes(app) -> None:
    @app.route("/admin/tenants", methods=["GET", "POST"])
    @login_required
    def admin_tenants():
        if not is_admin():
            return "Acesso negado.", 403

        if request.method == "POST":
            domain = request.form.get("domain", "").strip().lower()
            port_raw = request.form.get("port", "").strip()
            emitir_https = request.form.get("emitir_https") == "1"
            usar_redis = request.form.get("usar_redis") == "1"
            admin_username = "admin"
            admin_password = request.form.get("admin_password", "")
            empresa = {
                "empresa_nome": request.form.get("empresa_nome", ""),
                "empresa_cnpj": request.form.get("empresa_cnpj", ""),
                "empresa_endereco": request.form.get("empresa_endereco", ""),
                "empresa_cidade": request.form.get("empresa_cidade", ""),
                "empresa_estado": request.form.get("empresa_estado", ""),
                "empresa_cep": request.form.get("empresa_cep", ""),
                "empresa_telefone": request.form.get("empresa_telefone", ""),
                "empresa_email": request.form.get("empresa_email", ""),
            }
            tenant = (
                request.form.get("tenant", "").strip().lower()
                or _slugify(empresa["empresa_nome"])
            )
            logo_filename = ""
            try:
                tenant = _validar_tenant(tenant)
                if not empresa["empresa_nome"].strip():
                    raise ValueError("Informe o nome da empresa.")
                if not domain:
                    raise ValueError("Informe o dominio da empresa.")
                if any(char in admin_password for char in "\r\n\x00"):
                    raise ValueError("A senha inicial nao pode conter quebras de linha.")
                validate_password_policy(admin_password)
                port = int(port_raw) if port_raw else _find_free_port()
                logo = request.files.get("logo")
                if logo is not None and logo.filename:
                    logo_filename = _save_logo(tenant, logo)
                request_id = create_request(
                    tenant,
                    domain,
                    port,
                    emitir_https=emitir_https,
                    created_by=str(request.form.get("created_by") or ""),
                    empresa=empresa,
                    logo_filename=logo_filename,
                    admin_username=admin_username,
                    admin_password_enc=encrypt_text(admin_password),
                    usar_redis=usar_redis,
                )
                flash(
                    f"Solicitacao #{request_id} criada para {empresa['empresa_nome'] or tenant}. "
                    "O agente de provisionamento configurara a empresa automaticamente.",
                    "success",
                )
            except PasswordPolicyError as exc:
                flash(str(exc), "danger")
            except sqlite3.IntegrityError:
                flash("Ja existe uma empresa com este tenant ou dominio.", "danger")
            except (ValueError, TypeError, OSError) as exc:
                flash(str(exc), "danger")
            return redirect(url_for("admin_tenants"))

        return render_template(
            "admin_tenants.html",
            requests=list_requests(),
        )
