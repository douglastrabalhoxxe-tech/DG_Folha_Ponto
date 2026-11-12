"""Migração reversível SEC-021 das fotos legadas de aceite.

O módulo não é executado no boot. A ativação mantém as referências históricas
imutáveis e registra, em journal próprio, o caminho cifrado que substitui a
leitura do arquivo legado. A remoção do plaintext é uma etapa operacional
separada e exige confirmação explícita de backup e aprovação.
"""

from __future__ import annotations

import hmac
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from nucleo.signature_photo_crypto import (
    LOGICAL_PHOTO_PREFIX,
    SignaturePhotoIntegrityError,
    read_unreferenced_legacy_signature_photo,
    read_signature_photo_file,
    write_signature_photo_envelope,
)
from nucleo.time_utils import utc_now_iso


_LEGACY_SUFFIXES = {".jpg", ".jpeg", ".png"}
RETENTION_INDEFINITE = "indefinido"
_ORPHAN_NAME_RE = re.compile(
    r"^(?P<ano>\d{4})-(?P<mes>\d{2})-(?P<hash_prefix>[0-9a-fA-F]{12})"
    r"\.(?:jpg|jpeg|png)$"
)


class SignaturePhotoMigrationError(RuntimeError):
    """Bloqueia o lote antes de produzir estado operacional ambíguo."""


@dataclass(frozen=True)
class SignaturePhotoReference:
    legacy_path: str
    funcionario_id: int
    mes: int
    ano: int
    foto_hash: str
    reference_count: int


@dataclass(frozen=True)
class SignaturePhotoMigrationInventory:
    filesystem_files: int
    legacy_files: int
    encrypted_files: int
    database_references: int
    unique_referenced_paths: int
    missing_referenced_files: int
    orphan_legacy_files: int
    multi_context_paths: int
    invalid_references: int
    unsupported_references: int


@dataclass(frozen=True)
class SignaturePhotoMigrationResult:
    batch_id: str
    batch_ids: tuple[str, ...]
    prepared: int
    activated: int
    already_active: int
    references_covered: int


def _normalize_logical_path(value: object) -> str:
    return str(value or "").strip().replace("\\", "/")


def _valid_digest(value: object) -> str:
    digest = str(value or "").strip().lower()
    if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
        raise SignaturePhotoMigrationError("Referência facial com hash inválido.")
    return digest


def _validate_retention(
    retention_policy: str,
    retention_until: str,
    approval_reference: str,
) -> str:
    if not str(retention_policy or "").strip():
        raise SignaturePhotoMigrationError(
            "A migração exige uma política de retenção aprovada."
        )
    if not str(approval_reference or "").strip():
        raise SignaturePhotoMigrationError(
            "A migração exige a referência da aprovação humana."
        )
    retention_value = str(retention_until or "").strip().lower()
    if retention_value in {"indefinido", "indeterminado"}:
        return RETENTION_INDEFINITE
    try:
        date.fromisoformat(retention_value)
    except ValueError as exc:
        raise SignaturePhotoMigrationError(
            "A migração exige uma data ISO de retenção válida."
        ) from exc
    return retention_value


def _resolve_logical_path(root: Path, logical_path: str) -> Path:
    normalized = _normalize_logical_path(logical_path)
    prefix = LOGICAL_PHOTO_PREFIX + "/"
    if not normalized.startswith(prefix) or ".." in normalized:
        raise SignaturePhotoMigrationError("Caminho facial fora da raiz aprovada.")
    parts = normalized[len(prefix) :].split("/")
    if not parts or any(not part or part in {".", ".."} for part in parts):
        raise SignaturePhotoMigrationError("Caminho facial inválido.")
    resolved_root = root.resolve()
    target = resolved_root.joinpath(*parts).resolve()
    try:
        target.relative_to(resolved_root)
    except ValueError as exc:
        raise SignaturePhotoMigrationError(
            "Caminho facial escapou da raiz aprovada."
        ) from exc
    return target


def _reference_rows(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT funcionario_id, mes, ano, foto_hash, foto_path
        FROM assinaturas_espelho_ponto
        WHERE TRIM(COALESCE(foto_path, '')) != ''
        UNION ALL
        SELECT funcionario_id, mes, ano, foto_hash, foto_path
        FROM assinaturas_espelho_log
        WHERE TRIM(COALESCE(foto_path, '')) != ''
        """
    ).fetchall()


def collect_signature_photo_references(
    conn: sqlite3.Connection,
) -> tuple[list[SignaturePhotoReference], int]:
    grouped: dict[tuple[str, int, int, int, str], int] = {}
    invalid = 0
    for row in _reference_rows(conn):
        try:
            logical_path = _normalize_logical_path(row[4])
            digest = _valid_digest(row[3])
            funcionario_id = int(row[0])
            mes = int(row[1])
            ano = int(row[2])
            if not logical_path or funcionario_id <= 0 or mes not in range(1, 13):
                raise ValueError
        except (TypeError, ValueError, SignaturePhotoMigrationError):
            invalid += 1
            continue
        key = (logical_path, funcionario_id, mes, ano, digest)
        grouped[key] = grouped.get(key, 0) + 1
    references = [
        SignaturePhotoReference(
            legacy_path=key[0],
            funcionario_id=key[1],
            mes=key[2],
            ano=key[3],
            foto_hash=key[4],
            reference_count=count,
        )
        for key, count in sorted(grouped.items())
    ]
    return references, invalid


def inventory_signature_photos(
    conn: sqlite3.Connection,
    *,
    photo_root: Path,
) -> SignaturePhotoMigrationInventory:
    references, invalid = collect_signature_photo_references(conn)
    contexts_by_path: dict[str, set[tuple[int, int, int, str]]] = {}
    missing = 0
    referenced_files: set[Path] = set()
    for reference in references:
        contexts_by_path.setdefault(reference.legacy_path, set()).add(
            (
                reference.funcionario_id,
                reference.mes,
                reference.ano,
                reference.foto_hash,
            )
        )
        path = _resolve_logical_path(photo_root, reference.legacy_path)
        referenced_files.add(path)
        if not path.is_file():
            missing += 1

    files = {
        path.resolve()
        for path in photo_root.resolve().rglob("*")
        if path.is_file() and path.suffix.lower() in {*_LEGACY_SUFFIXES, ".fpae"}
    }
    legacy_files = {path for path in files if path.suffix.lower() in _LEGACY_SUFFIXES}
    supported_suffixes = {*_LEGACY_SUFFIXES, ".fpae"}
    return SignaturePhotoMigrationInventory(
        filesystem_files=len(files),
        legacy_files=len(legacy_files),
        encrypted_files=sum(1 for path in files if path.suffix.lower() == ".fpae"),
        database_references=sum(item.reference_count for item in references),
        unique_referenced_paths=len(contexts_by_path),
        missing_referenced_files=missing,
        orphan_legacy_files=len(legacy_files - referenced_files),
        multi_context_paths=sum(
            1 for contexts in contexts_by_path.values() if len(contexts) > 1
        ),
        invalid_references=invalid,
        unsupported_references=sum(
            1
            for reference in references
            if Path(reference.legacy_path).suffix.lower() not in supported_suffixes
        ),
    )


def _new_encrypted_path(reference: SignaturePhotoReference) -> str:
    parent = reference.legacy_path.rsplit("/", 1)[0]
    return f"{parent}/sec021-{secrets.token_hex(16)}.fpae"


def _count_path_references(conn: sqlite3.Connection, logical_path: str) -> int:
    normalized = _normalize_logical_path(logical_path)
    return sum(
        1
        for row in _reference_rows(conn)
        if _normalize_logical_path(row[4]) == normalized
    )


def _orphan_legacy_paths(
    conn: sqlite3.Connection,
    photo_root: Path,
) -> list[Path]:
    references, invalid = collect_signature_photo_references(conn)
    if invalid:
        raise SignaturePhotoMigrationError(
            "Referência facial inválida impede classificar arquivos órfãos."
        )
    referenced = {
        _resolve_logical_path(photo_root, reference.legacy_path)
        for reference in references
    }
    return sorted(
        path.resolve()
        for path in photo_root.resolve().rglob("*")
        if path.is_file()
        and path.suffix.lower() in _LEGACY_SUFFIXES
        and path.resolve() not in referenced
    )


def _read_orphan_reference(
    photo_root: Path,
    path: Path,
) -> tuple[SignaturePhotoReference, bytes, str]:
    root = photo_root.resolve()
    try:
        relative = path.resolve().relative_to(root)
    except ValueError as exc:
        raise SignaturePhotoMigrationError(
            "Arquivo facial órfão fora da raiz aprovada."
        ) from exc
    if len(relative.parts) != 2:
        raise SignaturePhotoMigrationError(
            "Estrutura do arquivo facial órfão não é reconhecida."
        )
    try:
        funcionario_id = int(relative.parts[0])
    except ValueError as exc:
        raise SignaturePhotoMigrationError(
            "Diretório do arquivo facial órfão é inválido."
        ) from exc
    match = _ORPHAN_NAME_RE.fullmatch(relative.name)
    if funcionario_id <= 0 or match is None:
        raise SignaturePhotoMigrationError(
            "Nome do arquivo facial órfão não é reconhecido."
        )
    mes = int(match.group("mes"))
    ano = int(match.group("ano"))
    if mes not in range(1, 13):
        raise SignaturePhotoMigrationError("Competência do órfão facial é inválida.")
    content, digest = read_unreferenced_legacy_signature_photo(path)
    if not hmac.compare_digest(digest[:12], match.group("hash_prefix").lower()):
        raise SignaturePhotoMigrationError(
            "Hash abreviado do órfão facial não confere."
        )
    logical_path = f"{LOGICAL_PHOTO_PREFIX}/{relative.as_posix()}"
    return (
        SignaturePhotoReference(
            legacy_path=logical_path,
            funcionario_id=funcionario_id,
            mes=mes,
            ano=ano,
            foto_hash=digest,
            reference_count=0,
        ),
        content.data,
        content.mimetype,
    )


def _reference_count(conn: sqlite3.Connection, reference: SignaturePhotoReference) -> int:
    count = 0
    for row in _reference_rows(conn):
        try:
            matches = (
                _normalize_logical_path(row[4]) == reference.legacy_path
                and int(row[0]) == reference.funcionario_id
                and int(row[1]) == reference.mes
                and int(row[2]) == reference.ano
                and str(row[3] or "").strip().lower() == reference.foto_hash
            )
        except (TypeError, ValueError):
            matches = False
        if matches:
            count += 1
    return count


def _journal_row(
    conn: sqlite3.Connection,
    reference: SignaturePhotoReference,
) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT id, encrypted_path, status, batch_id, retention_policy,
               retention_until, approval_reference
        FROM assinatura_foto_migracoes
        WHERE legacy_path=? AND funcionario_id=? AND mes=? AND ano=? AND foto_hash=?
        """,
        (
            reference.legacy_path,
            reference.funcionario_id,
            reference.mes,
            reference.ano,
            reference.foto_hash,
        ),
    ).fetchone()


def migrate_referenced_signature_photos(
    conn: sqlite3.Connection,
    *,
    photo_root: Path,
    keyring_path: Path,
    retention_policy: str,
    retention_until: str,
    approval_reference: str,
) -> SignaturePhotoMigrationResult:
    """Cria/ativa envelopes; mantém o plaintext até a etapa operacional separada."""
    normalized_retention = _validate_retention(
        retention_policy,
        retention_until,
        approval_reference,
    )
    references, invalid = collect_signature_photo_references(conn)
    inventory = inventory_signature_photos(conn, photo_root=photo_root)
    if invalid or inventory.invalid_references:
        raise SignaturePhotoMigrationError("Há referências faciais inválidas.")
    if inventory.unsupported_references:
        raise SignaturePhotoMigrationError(
            "Há referências faciais com formato não suportado."
        )
    if inventory.missing_referenced_files:
        raise SignaturePhotoMigrationError("Há fotos referenciadas ausentes.")
    if inventory.multi_context_paths:
        raise SignaturePhotoMigrationError(
            "Um arquivo facial possui mais de um contexto; o lote foi bloqueado."
        )

    encrypted_references = [
        reference
        for reference in references
        if Path(reference.legacy_path).suffix.lower() == ".fpae"
    ]
    for reference in encrypted_references:
        encrypted = read_signature_photo_file(
            _resolve_logical_path(photo_root, reference.legacy_path),
            funcionario_id=reference.funcionario_id,
            mes=reference.mes,
            ano=reference.ano,
            foto_hash=reference.foto_hash,
            logical_path=reference.legacy_path,
            keyring_path=keyring_path,
        )
        if not encrypted.encrypted:
            raise SignaturePhotoMigrationError(
                "Referência .fpae não contém envelope facial válido."
            )

    candidates = [
        reference
        for reference in references
        if Path(reference.legacy_path).suffix.lower() in _LEGACY_SUFFIXES
    ]
    now = utc_now_iso()
    batch_id = "sec021-" + secrets.token_hex(16)
    operation_batch_ids: set[str] = set()
    active_batch_ids: set[str] = set()
    prepared = 0
    already_active = 0
    conn.execute("BEGIN IMMEDIATE")
    try:
        locked_references, locked_invalid = collect_signature_photo_references(conn)
        if locked_invalid or locked_references != references:
            raise SignaturePhotoMigrationError(
                "As referências faciais mudaram antes da preparação do lote."
            )
        for reference in candidates:
            if _reference_count(conn, reference) != reference.reference_count:
                raise SignaturePhotoMigrationError(
                    "As referências faciais mudaram durante o preflight."
                )
            row = _journal_row(conn, reference)
            if row is not None:
                if str(row[2]) == "active":
                    already_active += 1
                    active_batch_ids.add(str(row[3]))
                    continue
                if str(row[2]) == "prepared":
                    if (
                        str(row[4]) != retention_policy.strip()
                        or str(row[5]) != normalized_retention
                        or not hmac.compare_digest(
                            str(row[6]), approval_reference.strip()
                        )
                    ):
                        raise SignaturePhotoMigrationError(
                            "Lote preparado possui outra decisão de retenção. "
                            "Conclua ou reverta esse lote antes de continuar."
                        )
                    operation_batch_ids.add(str(row[3]))
                    continue
                if str(row[2]) == "rolled_back":
                    encrypted_path = _new_encrypted_path(reference)
                    changed = conn.execute(
                        """
                        UPDATE assinatura_foto_migracoes
                        SET batch_id=?, encrypted_path=?, envelope_version=1,
                            status='prepared', legacy_removed=0,
                            retention_policy=?, retention_until=?,
                            approval_reference=?, legacy_removed_at='',
                            legacy_removed_by='', rolled_back_at='',
                            rolled_back_by='', activated_at='', updated_at=?
                        WHERE id=? AND status='rolled_back'
                        """,
                        (
                            batch_id,
                            encrypted_path,
                            retention_policy.strip(),
                            normalized_retention,
                            approval_reference.strip(),
                            now,
                            int(row[0]),
                        ),
                    ).rowcount
                    if changed != 1:
                        raise SignaturePhotoMigrationError(
                            "Retomada facial concorrente."
                        )
                    prepared += 1
                    operation_batch_ids.add(batch_id)
                continue
            encrypted_path = _new_encrypted_path(reference)
            conn.execute(
                """
                INSERT INTO assinatura_foto_migracoes (
                    batch_id, legacy_path, encrypted_path, funcionario_id, mes, ano,
                    foto_hash, envelope_version, status, legacy_removed,
                    retention_policy, retention_until, approval_reference,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, 'prepared', 0, ?, ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    reference.legacy_path,
                    encrypted_path,
                    reference.funcionario_id,
                    reference.mes,
                    reference.ano,
                    reference.foto_hash,
                    retention_policy.strip(),
                    normalized_retention,
                    approval_reference.strip(),
                    now,
                    now,
                ),
            )
            prepared += 1
            operation_batch_ids.add(batch_id)
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    activated = 0
    covered = 0
    for reference in candidates:
        row = _journal_row(conn, reference)
        if row is None:
            raise SignaturePhotoMigrationError("Journal facial incompleto.")
        encrypted_logical_path = str(row[1])
        encrypted_path = _resolve_logical_path(photo_root, encrypted_logical_path)
        if str(row[2]) == "active":
            readback = read_signature_photo_file(
                encrypted_path,
                funcionario_id=reference.funcionario_id,
                mes=reference.mes,
                ano=reference.ano,
                foto_hash=reference.foto_hash,
                logical_path=encrypted_logical_path,
                keyring_path=keyring_path,
            )
            if not readback.encrypted:
                raise SignaturePhotoMigrationError(
                    "Journal ativo aponta para arquivo facial não cifrado."
                )
            covered += reference.reference_count
            continue

        legacy_path = _resolve_logical_path(photo_root, reference.legacy_path)
        legacy = read_signature_photo_file(
            legacy_path,
            funcionario_id=reference.funcionario_id,
            mes=reference.mes,
            ano=reference.ano,
            foto_hash=reference.foto_hash,
            logical_path=reference.legacy_path,
            keyring_path=keyring_path,
        )
        if legacy.encrypted:
            raise SignaturePhotoMigrationError(
                "Arquivo legado já contém envelope em caminho incompatível."
            )
        if not encrypted_path.exists():
            write_signature_photo_envelope(
                encrypted_path,
                legacy.data,
                mimetype=legacy.mimetype,
                funcionario_id=reference.funcionario_id,
                mes=reference.mes,
                ano=reference.ano,
                foto_hash=reference.foto_hash,
                logical_path=encrypted_logical_path,
                keyring_path=keyring_path,
            )
        readback = read_signature_photo_file(
            encrypted_path,
            funcionario_id=reference.funcionario_id,
            mes=reference.mes,
            ano=reference.ano,
            foto_hash=reference.foto_hash,
            logical_path=encrypted_logical_path,
            keyring_path=keyring_path,
        )
        if not readback.encrypted or not hmac.compare_digest(readback.data, legacy.data):
            raise SignaturePhotoIntegrityError("Readback do lote facial falhou.")

        activated_at = utc_now_iso()
        conn.execute("BEGIN IMMEDIATE")
        try:
            if _reference_count(conn, reference) != reference.reference_count:
                raise SignaturePhotoMigrationError(
                    "As referências faciais mudaram antes da ativação."
                )
            changed = conn.execute(
                """
                UPDATE assinatura_foto_migracoes
                SET status='active', activated_at=?, updated_at=?
                WHERE id=? AND status='prepared'
                """,
                (activated_at, activated_at, int(row[0])),
            ).rowcount
            if changed != 1:
                raise SignaturePhotoMigrationError("Ativação facial concorrente.")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        activated += 1
        covered += reference.reference_count

    final_references, final_invalid = collect_signature_photo_references(conn)
    if final_invalid or final_references != references:
        raise SignaturePhotoMigrationError(
            "As referências faciais mudaram durante a ativação; retome o lote."
        )
    result_batch_ids = tuple(
        sorted(operation_batch_ids if operation_batch_ids else active_batch_ids)
    )
    return SignaturePhotoMigrationResult(
        batch_id=result_batch_ids[0] if len(result_batch_ids) == 1 else "",
        batch_ids=result_batch_ids,
        prepared=prepared,
        activated=activated,
        already_active=already_active,
        references_covered=covered,
    )


def migrate_orphan_signature_photos(
    conn: sqlite3.Connection,
    *,
    photo_root: Path,
    keyring_path: Path,
    retention_policy: str,
    retention_until: str,
    approval_reference: str,
) -> SignaturePhotoMigrationResult:
    """Preserva órfãos em envelope próprio, sem torná-los acessíveis por rota."""
    normalized_retention = _validate_retention(
        retention_policy,
        retention_until,
        approval_reference,
    )
    orphan_paths = _orphan_legacy_paths(conn, photo_root)
    orphan_items = [
        _read_orphan_reference(photo_root, path) for path in orphan_paths
    ]
    now = utc_now_iso()
    new_batch_id = "sec021-orphan-" + secrets.token_hex(16)
    operation_batch_ids: set[str] = set()
    active_batch_ids: set[str] = set()
    prepared = 0
    already_active = 0

    conn.execute("BEGIN IMMEDIATE")
    try:
        if _orphan_legacy_paths(conn, photo_root) != orphan_paths:
            raise SignaturePhotoMigrationError(
                "O inventário de órfãos mudou antes da preparação."
            )
        for reference, _data, _mimetype in orphan_items:
            if _count_path_references(conn, reference.legacy_path):
                raise SignaturePhotoMigrationError(
                    "Arquivo antes órfão recebeu referência durante o preflight."
                )
            row = _journal_row(conn, reference)
            if row is not None:
                kind = conn.execute(
                    "SELECT source_kind FROM assinatura_foto_migracoes WHERE id=?",
                    (int(row[0]),),
                ).fetchone()
                if kind is None or str(kind[0]) != "orphan":
                    raise SignaturePhotoMigrationError(
                        "Journal facial conflita com o inventário de órfãos."
                    )
                if str(row[2]) == "active":
                    already_active += 1
                    active_batch_ids.add(str(row[3]))
                    continue
                if str(row[2]) == "prepared":
                    if (
                        str(row[4]) != retention_policy.strip()
                        or str(row[5]) != normalized_retention
                        or not hmac.compare_digest(
                            str(row[6]), approval_reference.strip()
                        )
                    ):
                        raise SignaturePhotoMigrationError(
                            "Órfão preparado possui outra decisão de retenção."
                        )
                    operation_batch_ids.add(str(row[3]))
                    continue
                if str(row[2]) == "rolled_back":
                    encrypted_path = _new_encrypted_path(reference)
                    changed = conn.execute(
                        """
                        UPDATE assinatura_foto_migracoes
                        SET batch_id=?, source_kind='orphan', encrypted_path=?,
                            envelope_version=1, status='prepared', legacy_removed=0,
                            retention_policy=?, retention_until=?,
                            approval_reference=?, legacy_removed_at='',
                            legacy_removed_by='', rolled_back_at='',
                            rolled_back_by='', activated_at='', updated_at=?
                        WHERE id=? AND status='rolled_back'
                        """,
                        (
                            new_batch_id,
                            encrypted_path,
                            retention_policy.strip(),
                            normalized_retention,
                            approval_reference.strip(),
                            now,
                            int(row[0]),
                        ),
                    ).rowcount
                    if changed != 1:
                        raise SignaturePhotoMigrationError(
                            "Retomada do órfão facial foi concorrente."
                        )
                    prepared += 1
                    operation_batch_ids.add(new_batch_id)
                continue

            encrypted_path = _new_encrypted_path(reference)
            conn.execute(
                """
                INSERT INTO assinatura_foto_migracoes (
                    batch_id, source_kind, legacy_path, encrypted_path,
                    funcionario_id, mes, ano, foto_hash, envelope_version,
                    status, legacy_removed, retention_policy, retention_until,
                    approval_reference, created_at, updated_at
                ) VALUES (?, 'orphan', ?, ?, ?, ?, ?, ?, 1, 'prepared', 0,
                          ?, ?, ?, ?, ?)
                """,
                (
                    new_batch_id,
                    reference.legacy_path,
                    encrypted_path,
                    reference.funcionario_id,
                    reference.mes,
                    reference.ano,
                    reference.foto_hash,
                    retention_policy.strip(),
                    normalized_retention,
                    approval_reference.strip(),
                    now,
                    now,
                ),
            )
            prepared += 1
            operation_batch_ids.add(new_batch_id)
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    activated = 0
    for reference, data, mimetype in orphan_items:
        legacy_path = _resolve_logical_path(photo_root, reference.legacy_path)
        current_reference, current_data, current_mimetype = _read_orphan_reference(
            photo_root,
            legacy_path,
        )
        if (
            current_reference != reference
            or current_mimetype != mimetype
            or not hmac.compare_digest(current_data, data)
        ):
            raise SignaturePhotoMigrationError(
                "Origem do órfão mudou depois do inventário."
            )
        row = _journal_row(conn, reference)
        if row is None:
            raise SignaturePhotoMigrationError("Journal do órfão facial incompleto.")
        encrypted_logical_path = str(row[1])
        encrypted_path = _resolve_logical_path(photo_root, encrypted_logical_path)
        if str(row[2]) == "active":
            readback = read_signature_photo_file(
                encrypted_path,
                funcionario_id=reference.funcionario_id,
                mes=reference.mes,
                ano=reference.ano,
                foto_hash=reference.foto_hash,
                logical_path=encrypted_logical_path,
                keyring_path=keyring_path,
            )
            if not readback.encrypted or not hmac.compare_digest(readback.data, data):
                raise SignaturePhotoMigrationError(
                    "Readback do órfão facial ativo falhou."
                )
            continue
        if not encrypted_path.exists():
            write_signature_photo_envelope(
                encrypted_path,
                data,
                mimetype=mimetype,
                funcionario_id=reference.funcionario_id,
                mes=reference.mes,
                ano=reference.ano,
                foto_hash=reference.foto_hash,
                logical_path=encrypted_logical_path,
                keyring_path=keyring_path,
            )
        readback = read_signature_photo_file(
            encrypted_path,
            funcionario_id=reference.funcionario_id,
            mes=reference.mes,
            ano=reference.ano,
            foto_hash=reference.foto_hash,
            logical_path=encrypted_logical_path,
            keyring_path=keyring_path,
        )
        if not readback.encrypted or not hmac.compare_digest(readback.data, data):
            raise SignaturePhotoMigrationError("Readback do órfão facial falhou.")

        activated_at = utc_now_iso()
        conn.execute("BEGIN IMMEDIATE")
        try:
            if _count_path_references(conn, reference.legacy_path):
                raise SignaturePhotoMigrationError(
                    "Órfão recebeu referência antes da ativação."
                )
            locked_reference, locked_data, locked_mimetype = _read_orphan_reference(
                photo_root,
                legacy_path,
            )
            if (
                locked_reference != reference
                or locked_mimetype != mimetype
                or not hmac.compare_digest(locked_data, data)
            ):
                raise SignaturePhotoMigrationError(
                    "Origem do órfão mudou antes da ativação."
                )
            locked_readback = read_signature_photo_file(
                encrypted_path,
                funcionario_id=reference.funcionario_id,
                mes=reference.mes,
                ano=reference.ano,
                foto_hash=reference.foto_hash,
                logical_path=encrypted_logical_path,
                keyring_path=keyring_path,
            )
            if not locked_readback.encrypted or not hmac.compare_digest(
                locked_readback.data, locked_data
            ):
                raise SignaturePhotoMigrationError(
                    "Readback final do órfão facial falhou."
                )
            changed = conn.execute(
                """
                UPDATE assinatura_foto_migracoes
                SET status='active', activated_at=?, updated_at=?
                WHERE id=? AND source_kind='orphan' AND status='prepared'
                """,
                (activated_at, activated_at, int(row[0])),
            ).rowcount
            if changed != 1:
                raise SignaturePhotoMigrationError(
                    "Ativação do órfão facial foi concorrente."
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        activated += 1

    if _orphan_legacy_paths(conn, photo_root) != orphan_paths:
        raise SignaturePhotoMigrationError(
            "O inventário de órfãos mudou durante a ativação; retome o lote."
        )
    result_batch_ids = tuple(
        sorted(operation_batch_ids if operation_batch_ids else active_batch_ids)
    )
    return SignaturePhotoMigrationResult(
        batch_id=result_batch_ids[0] if len(result_batch_ids) == 1 else "",
        batch_ids=result_batch_ids,
        prepared=prepared,
        activated=activated,
        already_active=already_active,
        references_covered=0,
    )


def remove_migrated_plaintext_sources(
    conn: sqlite3.Connection,
    *,
    photo_root: Path,
    keyring_path: Path,
    backup_verified: bool,
    batch_id: str,
    approval_reference: str,
    actor: str,
) -> int:
    """Remove somente duplicados legados, nunca o envelope preservado."""
    approval = str(approval_reference or "").strip()
    removed_by = str(actor or "").strip()
    batch = str(batch_id or "").strip()
    if not backup_verified or not batch or not approval or not removed_by:
        raise SignaturePhotoMigrationError(
            "Backup, lote, aprovação explícita e ator são obrigatórios."
        )
    rows = conn.execute(
        """
        SELECT id
        FROM assinatura_foto_migracoes
        WHERE batch_id=? AND source_kind='referenced'
          AND status='active' AND legacy_removed=0
        ORDER BY id
        """,
        (batch,),
    ).fetchall()
    removed = 0
    for summary_row in rows:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute(
                """
                SELECT id, legacy_path, encrypted_path, funcionario_id, mes, ano,
                       foto_hash, approval_reference
                FROM assinatura_foto_migracoes
                WHERE id=? AND batch_id=? AND source_kind='referenced'
                  AND status='active' AND legacy_removed=0
                """,
                (int(summary_row[0]), batch),
            ).fetchone()
            if row is None:
                raise SignaturePhotoMigrationError(
                    "Journal facial mudou durante a remoção."
                )
            if not hmac.compare_digest(str(row[7]), approval):
                raise SignaturePhotoMigrationError(
                    "A aprovação não corresponde ao lote facial."
                )

            legacy_logical_path = str(row[1])
            all_references, invalid_references = collect_signature_photo_references(conn)
            if invalid_references:
                raise SignaturePhotoMigrationError(
                    "Referência facial inválida bloqueou a remoção."
                )
            path_references = [
                reference
                for reference in all_references
                if reference.legacy_path == legacy_logical_path
            ]
            if not path_references:
                raise SignaturePhotoMigrationError(
                    "A origem facial deixou de ter referência; decisão de órfão exigida."
                )
            for path_reference in path_references:
                mapping = conn.execute(
                    """
                    SELECT encrypted_path
                    FROM assinatura_foto_migracoes
                    WHERE legacy_path=? AND funcionario_id=? AND mes=? AND ano=?
                      AND foto_hash=? AND status='active'
                    """,
                    (
                        legacy_logical_path,
                        path_reference.funcionario_id,
                        path_reference.mes,
                        path_reference.ano,
                        path_reference.foto_hash,
                    ),
                ).fetchone()
                if mapping is None:
                    raise SignaturePhotoMigrationError(
                        "Nem todas as referências faciais possuem envelope ativo."
                    )
                mapped_path = str(mapping[0])
                mapped = read_signature_photo_file(
                    _resolve_logical_path(photo_root, mapped_path),
                    funcionario_id=path_reference.funcionario_id,
                    mes=path_reference.mes,
                    ano=path_reference.ano,
                    foto_hash=path_reference.foto_hash,
                    logical_path=mapped_path,
                    keyring_path=keyring_path,
                )
                if not mapped.encrypted:
                    raise SignaturePhotoMigrationError(
                        "Referência facial ativa não está cifrada."
                    )

            encrypted_logical_path = str(row[2])
            encrypted = read_signature_photo_file(
                _resolve_logical_path(photo_root, encrypted_logical_path),
                funcionario_id=int(row[3]),
                mes=int(row[4]),
                ano=int(row[5]),
                foto_hash=str(row[6]),
                logical_path=encrypted_logical_path,
                keyring_path=keyring_path,
            )
            if not encrypted.encrypted:
                raise SignaturePhotoMigrationError("Destino facial não está cifrado.")

            legacy_path = _resolve_logical_path(photo_root, legacy_logical_path)
            if legacy_path.exists():
                legacy = read_signature_photo_file(
                    legacy_path,
                    funcionario_id=int(row[3]),
                    mes=int(row[4]),
                    ano=int(row[5]),
                    foto_hash=str(row[6]),
                    logical_path=legacy_logical_path,
                    keyring_path=keyring_path,
                )
                if legacy.encrypted or not hmac.compare_digest(
                    legacy.data, encrypted.data
                ):
                    raise SignaturePhotoMigrationError(
                        "Origem e destino facial divergem; remoção bloqueada."
                    )
                legacy_path.unlink()
            removed_at = utc_now_iso()
            changed = conn.execute(
                """
                UPDATE assinatura_foto_migracoes
                SET legacy_removed=1, legacy_removed_at=?, legacy_removed_by=?,
                    updated_at=?
                WHERE id=? AND batch_id=? AND source_kind='referenced'
                  AND status='active' AND legacy_removed=0
                """,
                (
                    removed_at,
                    removed_by[:120],
                    removed_at,
                    int(row[0]),
                    batch,
                ),
            ).rowcount
            if changed != 1:
                raise SignaturePhotoMigrationError(
                    "Journal facial mudou antes da confirmação da remoção."
                )
            conn.commit()
            removed += 1
        except Exception:
            conn.rollback()
            raise
    return removed


def remove_migrated_orphan_plaintext_sources(
    conn: sqlite3.Connection,
    *,
    photo_root: Path,
    keyring_path: Path,
    backup_verified: bool,
    batch_id: str,
    approval_reference: str,
    actor: str,
) -> int:
    """Remove plaintext órfão só após preservar e validar seu envelope."""
    batch = str(batch_id or "").strip()
    approval = str(approval_reference or "").strip()
    removed_by = str(actor or "").strip()
    if not backup_verified or not batch or not approval or not removed_by:
        raise SignaturePhotoMigrationError(
            "Backup, lote, aprovação e ator do órfão são obrigatórios."
        )
    rows = conn.execute(
        """
        SELECT id
        FROM assinatura_foto_migracoes
        WHERE batch_id=? AND source_kind='orphan'
          AND status='active' AND legacy_removed=0
        ORDER BY id
        """,
        (batch,),
    ).fetchall()
    removed = 0
    for summary_row in rows:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute(
                """
                SELECT id, legacy_path, encrypted_path, funcionario_id, mes, ano,
                       foto_hash, approval_reference
                FROM assinatura_foto_migracoes
                WHERE id=? AND batch_id=? AND source_kind='orphan'
                  AND status='active' AND legacy_removed=0
                """,
                (int(summary_row[0]), batch),
            ).fetchone()
            if row is None:
                raise SignaturePhotoMigrationError(
                    "Journal do órfão mudou durante a remoção."
                )
            if not hmac.compare_digest(str(row[7]), approval):
                raise SignaturePhotoMigrationError(
                    "A aprovação não corresponde ao lote de órfãos."
                )
            legacy_logical_path = str(row[1])
            if _count_path_references(conn, legacy_logical_path):
                raise SignaturePhotoMigrationError(
                    "Órfão recebeu referência; remoção específica foi bloqueada."
                )
            encrypted_logical_path = str(row[2])
            encrypted = read_signature_photo_file(
                _resolve_logical_path(photo_root, encrypted_logical_path),
                funcionario_id=int(row[3]),
                mes=int(row[4]),
                ano=int(row[5]),
                foto_hash=str(row[6]),
                logical_path=encrypted_logical_path,
                keyring_path=keyring_path,
            )
            if not encrypted.encrypted:
                raise SignaturePhotoMigrationError(
                    "Destino do órfão facial não está cifrado."
                )
            legacy_path = _resolve_logical_path(photo_root, legacy_logical_path)
            if legacy_path.exists():
                legacy, digest = read_unreferenced_legacy_signature_photo(legacy_path)
                if not hmac.compare_digest(digest, str(row[6])) or not hmac.compare_digest(
                    legacy.data, encrypted.data
                ):
                    raise SignaturePhotoMigrationError(
                        "Origem e destino do órfão divergem."
                    )
                legacy_path.unlink()
            removed_at = utc_now_iso()
            changed = conn.execute(
                """
                UPDATE assinatura_foto_migracoes
                SET legacy_removed=1, legacy_removed_at=?, legacy_removed_by=?,
                    updated_at=?
                WHERE id=? AND batch_id=? AND source_kind='orphan'
                  AND status='active' AND legacy_removed=0
                """,
                (
                    removed_at,
                    removed_by[:120],
                    removed_at,
                    int(row[0]),
                    batch,
                ),
            ).rowcount
            if changed != 1:
                raise SignaturePhotoMigrationError(
                    "Journal do órfão mudou antes da confirmação."
                )
            conn.commit()
            removed += 1
        except Exception:
            conn.rollback()
            raise
    return removed


def rollback_signature_photo_migration_before_source_removal(
    conn: sqlite3.Connection,
    *,
    photo_root: Path,
    keyring_path: Path,
    batch_id: str,
    actor: str,
) -> int:
    """Volta o lote ao legado somente enquanto todas as origens ainda existem."""
    batch = str(batch_id or "").strip()
    rolled_back_by = str(actor or "").strip()
    if not batch or not rolled_back_by:
        raise SignaturePhotoMigrationError("Lote e ator do rollback são obrigatórios.")
    rows: list[sqlite3.Row] = []
    conn.execute("BEGIN IMMEDIATE")
    try:
        rows = conn.execute(
            """
            SELECT id, legacy_path, encrypted_path, funcionario_id, mes, ano,
                   foto_hash, status
            FROM assinatura_foto_migracoes
            WHERE batch_id=? AND status IN ('prepared', 'active')
              AND legacy_removed=0
            ORDER BY id
            """,
            (batch,),
        ).fetchall()
        if not rows:
            conn.commit()
            return 0
        for row in rows:
            legacy_path = _resolve_logical_path(photo_root, str(row[1]))
            if not legacy_path.is_file():
                raise SignaturePhotoMigrationError(
                    "Rollback exige todas as origens legadas presentes."
                )
            legacy = read_signature_photo_file(
                legacy_path,
                funcionario_id=int(row[3]),
                mes=int(row[4]),
                ano=int(row[5]),
                foto_hash=str(row[6]),
                logical_path=str(row[1]),
                keyring_path=keyring_path,
            )
            if legacy.encrypted:
                raise SignaturePhotoMigrationError("Origem do rollback não é legada.")

        rolled_back_at = utc_now_iso()
        changed = conn.execute(
            """
            UPDATE assinatura_foto_migracoes
            SET status='rolled_back', rolled_back_at=?, rolled_back_by=?,
                updated_at=?
            WHERE batch_id=? AND status IN ('prepared', 'active')
              AND legacy_removed=0
            """,
            (rolled_back_at, rolled_back_by[:120], rolled_back_at, batch),
        ).rowcount
        if changed != len(rows):
            raise SignaturePhotoMigrationError(
                "O lote facial mudou antes do rollback."
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    for row in rows:
        encrypted_path = _resolve_logical_path(photo_root, str(row[2]))
        try:
            encrypted_path.unlink(missing_ok=True)
        except OSError:
            # O journal já faz o leitor voltar ao legado; o envelope órfão pode
            # ser removido em manutenção sem afetar disponibilidade.
            pass
    return len(rows)
