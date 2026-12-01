"""Cobertura da migracao de fotos faciais (assinaturas) e relatorios."""

import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _app():
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario("Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return create_app({"TESTING": True})


def _login(c):
    page = c.get("/login").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', page)
    c.post(
        "/login",
        data={
            "username": "admin",
            "password": "TempTest-2026-A9!",
            "csrf_token": m.group(1) if m else "",
        },
    )
    for path in ("/funcionarios", "/configuracoes"):
        body = c.get(path).get_data(as_text=True)
        m2 = re.search(r'name="csrf_token" value="([^"]+)"', body)
        if m2:
            return m2.group(1)
    return ""


def test_validate_retention():
    from servicos.assinatura_foto_migration_service import (
        RETENTION_INDEFINITE,
        SignaturePhotoMigrationError,
        _validate_retention,
    )

    assert _validate_retention("politica", "indefinido", "APR-1") == RETENTION_INDEFINITE
    assert _validate_retention("politica", "2030-01-01", "APR-1") == "2030-01-01"
    for args in (
        ("", "2030-01-01", "APR-1"),
        ("politica", "2030-01-01", ""),
        ("politica", "nao-data", "APR-1"),
    ):
        try:
            _validate_retention(*args)
            raise AssertionError(f"deveria falhar: {args}")
        except SignaturePhotoMigrationError:
            pass


def test_resolve_logical_path():
    from servicos.assinatura_foto_migration_service import (
        LOGICAL_PHOTO_PREFIX,
        SignaturePhotoMigrationError,
        _resolve_logical_path,
    )

    raiz = Path(tempfile.mkdtemp())
    ok = _resolve_logical_path(raiz, f"{LOGICAL_PHOTO_PREFIX}/a/b.fpae")
    assert str(ok).startswith(str(raiz.resolve()))
    for caminho in ("fora/raiz.fpae", f"{LOGICAL_PHOTO_PREFIX}/../escape.fpae"):
        try:
            _resolve_logical_path(raiz, caminho)
            raise AssertionError(f"deveria falhar: {caminho}")
        except SignaturePhotoMigrationError:
            pass


def test_migracao_exige_aprovacao():
    # _app() prepara a base sintetica; o fluxo testado usa get_conn diretamente.
    _app()
    from nucleo.database import get_conn
    from servicos.assinatura_foto_migration_service import (
        SignaturePhotoMigrationError,
        migrate_referenced_signature_photos,
    )

    raiz = Path(tempfile.mkdtemp())
    keyring = raiz / "keyring.json"
    with get_conn() as conn:
        try:
            migrate_referenced_signature_photos(
                conn,
                photo_root=raiz,
                keyring_path=keyring,
                retention_policy="",
                retention_until="",
                approval_reference="",
            )
            raise AssertionError("deveria exigir aprovacao")
        except SignaturePhotoMigrationError:
            pass


def test_migracao_orfaos_e_remocao():
    # _app() prepara a base sintetica; o fluxo testado usa get_conn diretamente.
    _app()
    from nucleo.database import get_conn
    from servicos.assinatura_foto_migration_service import (
        migrate_orphan_signature_photos,
        remove_migrated_orphan_plaintext_sources,
        remove_migrated_plaintext_sources,
        rollback_signature_photo_migration_before_source_removal,
    )

    raiz = Path(tempfile.mkdtemp())
    keyring = raiz / "keyring.json"
    with get_conn() as conn:
        r = migrate_orphan_signature_photos(
            conn,
            photo_root=raiz,
            keyring_path=keyring,
            retention_policy="politica",
            retention_until="indefinido",
            approval_reference="APR-1",
        )
        assert r is not None
        assert remove_migrated_plaintext_sources(
            conn,
            photo_root=raiz,
            keyring_path=keyring,
            backup_verified=True,
            batch_id="lote-sintetico",
            approval_reference="APR-1",
            actor="teste",
        ) is not None
        assert remove_migrated_orphan_plaintext_sources(
            conn,
            photo_root=raiz,
            keyring_path=keyring,
            backup_verified=True,
            batch_id="lote-sintetico",
            approval_reference="APR-1",
            actor="teste",
        ) is not None
        assert rollback_signature_photo_migration_before_source_removal(
            conn,
            photo_root=raiz,
            keyring_path=keyring,
            batch_id="lote-sintetico",
            actor="teste",
        ) is not None


def test_relatorios_rotas():
    app = _app()
    c = app.test_client()
    _login(c)
    # Paginas HTML respondem 200; APIs legadas /api/relatorio/* estao
    # aposentadas do mapa publico (404 intencional, sem ENABLE_RETIRED_*).
    esperados = {
        "/relatorios": 200,
        "/relatorios/fechamento": 200,
        "/aceites-eletronicos": 200,
        "/api/relatorio/termo-ciencia": 404,
        "/api/relatorio/aceites-eletronicos": 404,
        "/api/relatorio/fechamento/pacote": 404,
        "/api/relatorio/fechamento-guiado": 404,
        "/relatorio/imprimir/1/1/2026": 200,
    }
    for p, esperado in esperados.items():
        r = c.get(p)
        assert r.status_code == esperado, (
            f"{p}: esperado {esperado}, obtido {r.status_code}"
        )


def test_todas_apis_relatorio_sem_500():
    app = _app()
    c = app.test_client()
    _login(c)
    rotas = sorted(
        {
            str(r.rule)
            for r in app.url_map.iter_rules()
            if "GET" in r.methods and str(r.rule).startswith("/api/relatorio")
        }
    )
    falhas = []
    for rule in rotas:
        path = re.sub(r"<[^>]+>", "1", rule)
        r = c.get(path)
        if r.status_code == 500:
            falhas.append(path)
    assert not falhas, f"Relatorio GET com 500: {falhas}"
