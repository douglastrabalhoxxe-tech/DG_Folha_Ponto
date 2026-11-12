"""Migracao SEC-021 das fotos de aceite: ciclo completo com arquivos sinteticos."""

import hashlib
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _jpeg():
    return b"\xff\xd8\xff" + bytes(range(256)) * 8 + b"\xff\xd9"


def _ctx():
    from flask import Flask

    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario("Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo")
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _criar_foto_legada(raiz: Path, nome: str, fid: int):
    jpeg = _jpeg()
    digest = hashlib.sha256(jpeg).hexdigest()
    pasta = raiz / str(fid)
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / nome).write_bytes(jpeg)
    return digest


def _registrar_aceite(conn, fid: int, foto_hash: str, foto_path: str):
    conn.execute(
        """
        INSERT INTO assinaturas_espelho_ponto (
            funcionario_id, mes, ano, assinatura_hash, assinado_por,
            assinado_em, foto_hash, foto_path
        ) VALUES (?, 1, 2026, ?, 'admin', '2026-01-10T10:00:00', ?, ?)
        """,
        (fid, "hash-aceite", foto_hash, foto_path),
    )
    conn.commit()


def test_ciclo_completo_migracao_e_remocao():
    app = _ctx()
    from nucleo.database import get_conn
    from nucleo.signature_photo_crypto import LOGICAL_PHOTO_PREFIX
    from servicos.assinatura_foto_migration_service import (
        SignaturePhotoMigrationError,
        collect_signature_photo_references,
        inventory_signature_photos,
        migrate_orphan_signature_photos,
        migrate_referenced_signature_photos,
        remove_migrated_orphan_plaintext_sources,
        remove_migrated_plaintext_sources,
        rollback_signature_photo_migration_before_source_removal,
    )

    raiz = Path(tempfile.mkdtemp())
    keyring = raiz / "keyring.json"

    with app.app_context():
        from nucleo.signature_photo_crypto import provision_signature_photo_keyring

        provision_signature_photo_keyring(keyring, photo_root=raiz / "fotos")

        with get_conn() as conn:
            digest = _criar_foto_legada(raiz, f"2026-01-{'a' * 12}.jpg", 1)
            nome_legado = sorted(raiz.rglob("*.jpg"))[0].name
            digest = hashlib.sha256((raiz / "1" / nome_legado).read_bytes()).hexdigest()
            logical = f"{LOGICAL_PHOTO_PREFIX}/1/{nome_legado}"
            _registrar_aceite(conn, 1, digest, logical)
            # Referencia invalida: hash curto demais.
            conn.execute(
                """
                INSERT INTO assinaturas_espelho_log (
                    funcionario_id, mes, ano, foto_hash, foto_path, assinado_em
                ) VALUES (1, 2, 2026, 'curto', 'x', '2026-02-10T10:00:00')
                """
            )
            conn.commit()

            refs, invalid = collect_signature_photo_references(conn)
            assert invalid == 1
            assert len(refs) == 1

            inv = inventory_signature_photos(conn, photo_root=raiz)
            assert inv.database_references == 1
            assert inv.unique_referenced_paths == 1

            # Referencia invalida bloqueia o lote.
            try:
                migrate_referenced_signature_photos(
                    conn,
                    photo_root=raiz,
                    keyring_path=keyring,
                    retention_policy="pol",
                    retention_until="indefinido",
                    approval_reference="APR-1",
                )
                raise AssertionError("lote com referencia invalida deveria falhar")
            except SignaturePhotoMigrationError:
                pass

            # Remove a referencia invalida.
            conn.execute("DELETE FROM assinaturas_espelho_log WHERE mes=2")
            conn.commit()

            resultado = migrate_referenced_signature_photos(
                conn,
                photo_root=raiz,
                keyring_path=keyring,
                retention_policy="pol",
                retention_until="indefinido",
                approval_reference="APR-1",
            )
            assert resultado.activated == 1
            assert resultado.batch_id

            # Reexecutar: lote ja ativo e contabilizado como tal.
            resultado2 = migrate_referenced_signature_photos(
                conn,
                photo_root=raiz,
                keyring_path=keyring,
                retention_policy="pol",
                retention_until="indefinido",
                approval_reference="APR-1",
            )
            assert resultado2.already_active == 1

            removidos = remove_migrated_plaintext_sources(
                conn,
                photo_root=raiz,
                keyring_path=keyring,
                backup_verified=True,
                batch_id=resultado.batch_id,
                approval_reference="APR-1",
                actor="teste",
            )
            assert removidos == 1

    # Orfao nao referenciado: nao ha aceite apontando para ele.
    app2 = _ctx()
    with app2.app_context():
        from nucleo.signature_photo_crypto import provision_signature_photo_keyring

        with get_conn() as conn:
            jpeg_orfao = _jpeg()
            digest_orfao = hashlib.sha256(jpeg_orfao).hexdigest()
            nome_orfao = f"2026-03-{digest_orfao[:12]}.jpg"
            pasta = raiz / "1"
            pasta.mkdir(parents=True, exist_ok=True)
            (pasta / nome_orfao).write_bytes(jpeg_orfao)

            provision_signature_photo_keyring(raiz / "keyring-orfao.json", photo_root=raiz / "fotos")
            resultado_orfao = migrate_orphan_signature_photos(
                conn,
                photo_root=raiz,
                keyring_path=raiz / "keyring-orfao.json",
                retention_policy="pol",
                retention_until="indefinido",
                approval_reference="APR-2",
            )
            assert resultado_orfao.activated >= 1
            removidos_orfao = remove_migrated_orphan_plaintext_sources(
                conn,
                photo_root=raiz,
                keyring_path=raiz / "keyring-orfao.json",
                backup_verified=True,
                batch_id=resultado_orfao.batch_id,
                approval_reference="APR-2",
                actor="teste",
            )
            assert removidos_orfao >= 1
            rollback = rollback_signature_photo_migration_before_source_removal(
                conn,
                photo_root=raiz,
                keyring_path=raiz / "keyring-orfao.json",
                batch_id="lote-inexistente",
                actor="teste",
            )
            assert rollback == 0

    # Rollback antes da remocao: so funciona com fontes ainda presentes.
    app3 = _ctx()
    with app3.app_context():
        from nucleo.signature_photo_crypto import provision_signature_photo_keyring

        with get_conn() as conn:
            provision_signature_photo_keyring(raiz / "keyring3.json", photo_root=raiz / "fotos")
            digest3 = _criar_foto_legada(raiz, "2026-04-0123456789ab.jpg", 1)
            logical3 = f"{LOGICAL_PHOTO_PREFIX}/1/2026-04-0123456789ab.jpg"
            _registrar_aceite(conn, 1, digest3, logical3)
            resultado3 = migrate_referenced_signature_photos(
                conn,
                photo_root=raiz,
                keyring_path=raiz / "keyring3.json",
                retention_policy="pol",
                retention_until="indefinido",
                approval_reference="APR-3",
            )
            assert resultado3.activated == 1
            # Fonte legado ainda existe: rollback deve restaurar.
            n = rollback_signature_photo_migration_before_source_removal(
                conn,
                photo_root=raiz,
                keyring_path=raiz / "keyring3.json",
                batch_id=resultado3.batch_id,
                actor="teste",
            )
            assert n == 1

    # Remocao exige backup confirmado.
    app4 = _ctx()
    with app4.app_context(), get_conn() as conn:
        try:
            remove_migrated_plaintext_sources(
                conn,
                photo_root=raiz,
                keyring_path=raiz / "keyring4.json",
                backup_verified=False,
                batch_id="qualquer",
                approval_reference="APR-4",
                actor="teste",
            )
            raise AssertionError("remocao sem backup deveria falhar")
        except SignaturePhotoMigrationError:
            pass
