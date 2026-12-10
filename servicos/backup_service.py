import configparser
import contextlib
import hashlib
import hmac
import json
import logging
import os
import sqlite3
import tempfile
import threading
import time
import uuid
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from nucleo import paths
from nucleo.database import get_current_backup_dir, get_current_db_path

logger = logging.getLogger(__name__)


def _manifest_validation_ok(manifest: dict[str, Any] | None) -> bool:
    if not manifest:
        return False
    validation = manifest.get("validation")
    if not isinstance(validation, dict):
        return False
    return bool(cast(dict[str, Any], validation).get("ok"))


def _current_backup_dir() -> str:
    path = get_current_backup_dir()
    if not path:
        raise RuntimeError("Diretorio de backup nao configurado.")
    return str(path)


def _current_db_path() -> str:
    path = get_current_db_path()
    if not path:
        raise RuntimeError("Caminho do banco principal nao configurado.")
    return str(path)


def _config_secret():
    config_path = paths.config_file()
    cfg = configparser.ConfigParser()
    cfg.read(config_path, encoding="utf-8")
    return cfg.get("server", "backup_key", fallback="").strip()


def _backup_secret():
    secret = (os.getenv("FOLHA_PONTO_BACKUP_KEY") or "").strip() or _config_secret()
    if secret in ("", "sua_chave_secreta_aqui", "troque-esta-chave-antes-de-subir"):
        return ""
    return secret


def backup_encryption_configured():
    return bool(_backup_secret())


def _fernet():
    """Fernet direto SOMENTE para chave Fernet válida (44 chars, 32 bytes).

    DB-06/S-09: nenhuma derivacao sha256 sem salt aqui. Frase de operador vai
    pelo KDF scrypt + salt por arquivo de ``servicos.backup_crypto``
    (encrypt_backup/decrypt_backup). Chave que nao e Fernet retorna None; a
    decisao de criptografar ou nao usa ``_backup_secret()``, nao este helper.
    """
    secret = _backup_secret()
    if not secret:
        return None

    try:
        from cryptography.fernet import Fernet
    except ImportError as exc:
        raise RuntimeError(
            "cryptography não instalado. Instale as dependências para usar backup criptografado."
        ) from exc

    try:
        return Fernet(secret.encode("utf-8"))
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "backup_service", "etapa": "fernet"})
        return None


def _is_encrypted_backup(path: Any):
    return str(path).lower().endswith(".db.enc")


def _normalize_destination(destino: Any, encrypted: Any):
    if not encrypted:
        return destino
    if destino.endswith(".db.enc"):
        return destino
    if destino.endswith(".db"):
        return destino + ".enc"
    return destino + ".db.enc"


def _ensure_backup_dir():
    os.makedirs(_current_backup_dir(), exist_ok=True)
    staging = _secure_staging_dir(_current_backup_dir())
    _cleanup_staging_dir(staging)


def _secure_staging_dir(backup_dir: str | None = None) -> str:
    base = backup_dir or _current_backup_dir()
    staging = os.path.join(base, ".staging")
    os.makedirs(staging, mode=0o700, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(staging, 0o700)
    return staging


def _cleanup_staging_dir(staging: str, *, max_age_seconds: int = 3600) -> None:
    cutoff = time.time() - max_age_seconds
    try:
        names = os.listdir(staging)
    except OSError:
        return
    for name in names:
        path = os.path.join(staging, name)
        try:
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            if os.stat(path).st_mtime >= cutoff:
                continue
            os.remove(path)
        except OSError:
            logger.warning("Falha ao limpar temporario de backup: %s", path)


def _sha256_file(path: Any):
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _manifest_path(backup_path: Any):
    return f"{backup_path}.manifest.json"


def _write_json_atomic(path: Any, payload: Any):
    destination_dir = os.path.dirname(os.path.abspath(path))
    staging_dir = _secure_staging_dir(destination_dir)
    fd, temp_path = tempfile.mkstemp(
        prefix=".backup_manifest_", suffix=".json", dir=staging_dir
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            json.dump(payload, output, ensure_ascii=False, indent=2, sort_keys=True)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temp_path, path)
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


def _write_backup_manifest(backup_path: Any, validation: Any) -> dict[str, object]:
    stat = os.stat(backup_path)
    payload: dict[str, object] = {
        "schema_version": 1,
        "created_at_utc": datetime.now(UTC).isoformat(),
        "filename": os.path.basename(backup_path),
        "size_bytes": stat.st_size,
        "sha256": _sha256_file(backup_path),
        "encrypted": _is_encrypted_backup(backup_path),
        "validation": validation,
    }
    _write_json_atomic(_manifest_path(backup_path), payload)
    return payload


def backup_db(destino: Any=None):
    _ensure_backup_dir()
    # Qualquer segredo configurado criptografa (Fernet direta ou KDF scrypt
    # com salt via backup_crypto, que recusa frase fraca em fail-closed).
    encrypted = bool(_backup_secret())
    allow_plaintext = str(
        os.getenv("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP") or ""
    ).lower() in {"1", "true", "yes", "on"}
    if not encrypted and not allow_plaintext:
        raise RuntimeError(
            "Backup bloqueado: configure FOLHA_PONTO_BACKUP_KEY com uma chave dedicada."
        )
    if destino is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        destino = os.path.join(
            _current_backup_dir(), f"backup_folha_{ts}_{uuid.uuid4().hex}.db"
        )
    destino = os.path.abspath(_normalize_destination(destino, encrypted))
    if os.path.exists(destino) or os.path.exists(_manifest_path(destino)):
        raise FileExistsError(f"Backup de destino ja existe: {destino}")
    destination_dir = os.path.dirname(destino)
    os.makedirs(destination_dir, exist_ok=True)
    staging_dir = _secure_staging_dir(destination_dir)

    temp_plain: str | None = None
    temp_encrypted: str | None = None
    published = False

    try:
        fd, plain_path = tempfile.mkstemp(
            prefix=".backup_plain_", suffix=".db", dir=staging_dir
        )
        temp_plain = plain_path
        os.close(fd)
        with (
            closing(sqlite3.connect(_current_db_path(), timeout=20.0)) as src,
            closing(sqlite3.connect(plain_path, timeout=20.0)) as dst,
        ):
            src.backup(dst)
        # O arquivo so se torna um backup aceito depois de passar pelas
        # verificacoes estruturais. Isso evita publicar copias truncadas.
        _validate_sqlite_file(plain_path)
        if encrypted:
            fd, temp_encrypted = tempfile.mkstemp(
                prefix=".backup_encrypted_", suffix=".db.enc", dir=staging_dir
            )
            os.close(fd)
            from servicos.backup_crypto import encrypt_backup

            with open(plain_path, "rb") as plain:
                encrypted_bytes = encrypt_backup(plain.read(), _backup_secret())
            with open(temp_encrypted, "wb") as out:
                out.write(encrypted_bytes)
                out.flush()
                os.fsync(out.fileno())
            os.replace(temp_encrypted, destino)
            temp_encrypted = None
            published = True
        else:
            os.replace(plain_path, destino)
            temp_plain = None
            published = True

        # Confere tambem o artefato final; para .enc isso exercita a
        # descriptografia com a chave que sera necessaria na restauracao.
        validation = validate_backup(destino)
        _write_backup_manifest(destino, validation)
        return destino
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "backup_service", "etapa": "validacao"})
        rejected_artifacts = (destino, _manifest_path(destino)) if published else ()
        for artifact in rejected_artifacts:
            if os.path.exists(artifact):
                try:
                    os.remove(artifact)
                except OSError:
                    logger.exception("Falha ao remover backup reprovado: %s", artifact)
        raise
    finally:
        for temp_path in (temp_plain, temp_encrypted):
            if temp_path and os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    logger.exception(
                        "Falha ao remover temporario de backup: %s", temp_path
                    )


# Politica de retencao pedida pelo operador: poucos backups recentes, sem
# acumular historico indefinido no disco. Pode ser ajustada por ambiente, mas
# nunca fica sem nenhum backup (o mais recente e sempre preservado).
BACKUP_RETENTION_COUNT = max(1, int(os.getenv("FOLHA_PONTO_BACKUP_RETENTION_COUNT", "3")))
BACKUP_RETENTION_DAYS = max(1, int(os.getenv("FOLHA_PONTO_BACKUP_RETENTION_DAYS", "3")))


def clean_old_backups(days: Any = None, keep: Any = None, preserve_latest: bool = False) -> list[str]:
    """Remove backups excedentes por IDADE e por QUANTIDADE.

    Um arquivo sai quando tem mais de ``days`` dias OU quando esta alem dos
    ``keep`` mais recentes. Os manifestos acompanham o arquivo removido.
    Com ``preserve_latest=True`` (politica de retencao do agendamento), o backup
    MAIS RECENTE nunca sai, mesmo vencido: ficar sem nenhuma copia seria pior
    do que manter uma copia antiga. O padrao historico e' preservado.
    Retorna os nomes removidos (apenas log/auditoria; falhas nao interrompem).
    """
    _ensure_backup_dir()
    max_days = BACKUP_RETENTION_DAYS if days is None else max(1, int(days))
    max_keep = BACKUP_RETENTION_COUNT if keep is None else max(1, int(keep))
    cutoff = datetime.now() - timedelta(days=max_days)
    backup_dir = _current_backup_dir()

    candidates = []
    for filename in os.listdir(backup_dir):
        if filename.startswith("backup_") and (
            filename.endswith(".db") or filename.endswith(".db.enc")
        ):
            filepath = os.path.join(backup_dir, filename)
            try:
                mtime = os.stat(filepath).st_mtime
            except OSError:
                logger.exception("Falha ao inspecionar backup: %s", filepath)
                continue
            candidates.append((filepath, mtime))

    candidates.sort(key=lambda item: item[1], reverse=True)
    removed: list[str] = []
    for index, (filepath, mtime) in enumerate(candidates):
        if preserve_latest and index == 0:
            continue  # retencao do agendamento nunca deixa sem copia alguma
        expired = datetime.fromtimestamp(mtime) < cutoff
        overflow = index >= max_keep
        if not (expired or overflow):
            continue
        try:
            os.remove(filepath)
            manifest_path = _manifest_path(filepath)
            if os.path.exists(manifest_path):
                os.remove(manifest_path)
            removed.append(os.path.basename(filepath))
        except OSError:
            logger.exception("Falha ao remover backup excedente: %s", filepath)
    if removed:
        logger.info(
            "Retencao de backups (%s dias, %s arquivos): removidos %s",
            max_days,
            max_keep,
            ", ".join(removed),
        )
    return removed


def list_backups() -> list[dict[str, object]]:
    _ensure_backup_dir()
    backups: list[dict[str, object]] = []
    backup_dir = _current_backup_dir()
    for f in sorted(os.listdir(backup_dir), reverse=True):
        if f.startswith("backup_folha_") and (
            f.endswith(".db") or f.endswith(".db.enc")
        ):
            stat = os.stat(os.path.join(backup_dir, f))
            manifest: dict[str, Any] | None = None
            manifest_path = _manifest_path(os.path.join(backup_dir, f))
            if os.path.exists(manifest_path):
                try:
                    with open(manifest_path, encoding="utf-8") as source:
                        manifest = cast(dict[str, Any], json.load(source))
                except (OSError, ValueError):
                    logger.exception("Manifesto de backup invalido: %s", manifest_path)
            backups.append(
                {
                    "filename": f,
                    "filepath": os.path.join(backup_dir, f),
                    "size": stat.st_size,
                    "mtime": stat.st_mtime,
                    "encrypted": f.endswith(".db.enc"),
                    "validated": _manifest_validation_ok(manifest),
                    "sha256": (manifest or {}).get("sha256"),
                }
            )
    return backups


_restore_lock = threading.RLock()
_REQUIRED_TABLES = {"usuarios", "funcionarios", "registros_ponto", "auditoria_log"}


def _validate_sqlite_file(path: Any) -> dict[str, object]:
    uri = f"file:{os.path.abspath(path).replace(os.sep, '/')}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=10.0)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if str(integrity).lower() != "ok":
            raise RuntimeError(f"Backup reprovado no integrity_check: {integrity}")
        fk_errors = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk_errors:
            raise RuntimeError(
                f"Backup reprovado no foreign_key_check: {len(fk_errors)} inconsistencia(s)."
            )
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        missing = sorted(_REQUIRED_TABLES - tables)
        if missing:
            raise RuntimeError(
                f'Backup incompativel; tabelas ausentes: {", ".join(missing)}.'
            )
        return {
            "ok": True,
            "integrity": "ok",
            "foreign_key_errors": 0,
            "tables": len(tables),
        }
    finally:
        conn.close()


def _prepare_restore_source(backup_filepath: Any):
    restore_source = backup_filepath
    temp_plain = None
    if _is_encrypted_backup(backup_filepath):
        from servicos.backup_crypto import decrypt_backup

        if not _backup_secret():
            raise RuntimeError(
                "Chave de backup não configurada para restaurar arquivo criptografado."
            )
        fd, temp_plain = tempfile.mkstemp(
            prefix=".restore_plain_",
            suffix=".db",
            dir=_secure_staging_dir(),
        )
        os.close(fd)
        with open(backup_filepath, "rb") as encrypted:
            plain_bytes = decrypt_backup(encrypted.read(), _backup_secret())
        with open(temp_plain, "wb") as plain:
            plain.write(plain_bytes)
        restore_source = temp_plain

    return restore_source, temp_plain


def validate_backup(backup_filepath: Any) -> dict[str, object]:
    restore_source, temp_plain = _prepare_restore_source(backup_filepath)
    try:
        return _validate_sqlite_file(restore_source)
    finally:
        if temp_plain and os.path.exists(temp_plain):
            os.remove(temp_plain)


def register_external_backup(backup_filepath: Any) -> dict[str, object]:
    """Valida um backup trazido de fora e emite o manifesto de restauracao.

    Usado quando o operador escolhe um arquivo do proprio computador ou um
    caminho do servidor (backup feito manualmente). A exigencia de manifesto
    do restore NAO e' afrouxada: o arquivo so' entra depois de passar pelo
    integrity_check, foreign_key_check e verificacao das tabelas obrigatorias.
    """
    validation = validate_backup(backup_filepath)
    manifest = _write_backup_manifest(backup_filepath, validation)
    return {"validation": validation, "manifest": manifest}


def validate_backup_manifest(backup_filepath: Any):
    manifest_file = _manifest_path(backup_filepath)
    allow_legacy = str(
        os.getenv("FOLHA_PONTO_ALLOW_LEGACY_BACKUP_RESTORE") or ""
    ).lower() in {"1", "true", "yes", "on"}
    if not os.path.isfile(manifest_file):
        if allow_legacy:
            return {"legacy": True, "ok": True}
        raise RuntimeError("Backup sem manifesto de validação; restauração bloqueada.")
    with open(manifest_file, encoding="utf-8") as source:
        manifest = cast(dict[str, Any], json.load(source))
    expected_name = os.path.basename(str(backup_filepath))
    if manifest.get("filename") != expected_name:
        raise RuntimeError("Manifesto não corresponde ao arquivo selecionado.")
    if int(manifest.get("size_bytes") or -1) != os.path.getsize(backup_filepath):
        raise RuntimeError("Tamanho do backup diverge do manifesto.")
    digest = _sha256_file(backup_filepath)
    if not hmac.compare_digest(str(manifest.get("sha256") or ""), digest):
        raise RuntimeError("Checksum do backup diverge do manifesto.")
    if not _manifest_validation_ok(manifest):
        raise RuntimeError("Manifesto não comprova restauração validada.")
    return manifest


def _copy_database(source_path: Any, destination_path: Any):
    src = sqlite3.connect(source_path, timeout=20.0)
    dst = sqlite3.connect(destination_path, timeout=20.0)
    try:
        src.backup(dst)
        dst.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        dst.close()
        src.close()


def restore_db(
    backup_filepath: Any, *, actor: Any = "system"
) -> tuple[str, dict[str, object]]:
    from nucleo.maintenance import maintenance_window

    with _restore_lock, maintenance_window("restauracao_backup"):
        manifest = validate_backup_manifest(backup_filepath)
        restore_source, temp_plain = _prepare_restore_source(backup_filepath)
        try:
            validation = _validate_sqlite_file(restore_source)
            current_backup = backup_db(
                os.path.join(
                    _current_backup_dir(),
                    f"backup_before_restore_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db",
                )
            )
            _copy_database(restore_source, _current_db_path())
            try:
                from nucleo.migrations import run_migrations

                restored_conn = sqlite3.connect(_current_db_path(), timeout=20.0)
                restored_conn.row_factory = sqlite3.Row
                try:
                    restored_conn.execute("PRAGMA foreign_keys=ON")
                    run_migrations(restored_conn)
                    from modelos.auditoria_model import log_acao

                    restored_conn.execute("BEGIN IMMEDIATE")
                    log_acao(
                        actor,
                        "RESTORE_DATABASE",
                        "database",
                        detalhes={
                            "backup_file": os.path.basename(str(backup_filepath)),
                            "pre_restore_backup": os.path.basename(str(current_backup)),
                            "validation": validation,
                            "manifest_sha256": manifest.get("sha256", ""),
                        },
                        conn=restored_conn,
                        raise_on_error=True,
                    )
                    from modelos.backup_model import registrar_backup_evento

                    registrar_backup_evento(
                        "restore",
                        arquivo=str(backup_filepath),
                        arquivo_anterior=str(current_backup),
                        usuario=actor,
                        origem="manual",
                        detalhes={
                            "filename": os.path.basename(str(backup_filepath)),
                            "previous_backup": os.path.basename(str(current_backup)),
                            "validation": validation,
                            "manifest_sha256": manifest.get("sha256", ""),
                        },
                        conn=restored_conn,
                    )
                    restored_conn.commit()
                finally:
                    restored_conn.close()
                _validate_sqlite_file(_current_db_path())
            except Exception as exc:
                # L3: log detalhado do erro (mensagem ao usuario preservada).
                from nucleo.error_logger import log_exception
                log_exception(exc, {"origem": "backup_service", "etapa": "restore"})
                rollback_source, rollback_temp = _prepare_restore_source(current_backup)
                try:
                    _validate_sqlite_file(rollback_source)
                    _copy_database(rollback_source, _current_db_path())
                finally:
                    if rollback_temp and os.path.exists(rollback_temp):
                        os.remove(rollback_temp)
                raise
            return current_backup, validation
        finally:
            if temp_plain and os.path.exists(temp_plain):
                os.remove(temp_plain)
