"""SEC-021 em SQLite/fotos/chaves novos: recuperação, autorização e falhas de I/O."""

import copy
import hashlib
import sqlite3
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from app import create_app
from modelos.funcionarios_model import add_funcionario
from nucleo.database import get_conn, init_db, set_db_path_for_testing
from nucleo.signature_photo_crypto import (
    LOGICAL_PHOTO_PREFIX,
    SignaturePhotoIntegrityError,
    provision_signature_photo_keyring,
    read_signature_photo_file,
)
from servicos import assinatura_foto_migration_service as migration


@dataclass
class PhotoCase:
    conn: object
    root: Path
    keyring: Path
    source: Path
    logical: str
    digest: str
    content: bytes

    def reference(self, *, logical=None, month=1, digest=None):
        self.conn.execute(
            "INSERT INTO assinaturas_espelho_log(funcionario_id,mes,ano,assinado_por,assinado_em,foto_hash,foto_path,assinatura_hash) "
            "VALUES (1,?,2026,'funcionario.sintetico','2026-01-10T10:00:00',?,?,'synthetic-historical-record')",
            (month, digest or self.digest, logical or self.logical),
        )
        self.conn.commit()

    def initialize(self, kind):
        if kind == "referenced":
            self.reference()

    def migrate(self, kind, conn=None, **overrides):
        method = migration.migrate_referenced_signature_photos if kind == "referenced" else migration.migrate_orphan_signature_photos
        return method(conn or self.conn, photo_root=self.root, keyring_path=self.keyring,
                      **{"retention_policy": "synthetic-policy", "retention_until": "indefinido",
                         "approval_reference": "TEST-APPROVAL", **overrides})

    def row(self):
        return dict(self.conn.execute("SELECT * FROM assinatura_foto_migracoes ORDER BY id LIMIT 1").fetchone())

    def envelope(self):
        return migration._resolve_logical_path(self.root, self.row()["encrypted_path"])

    def readback(self):
        row = self.row()
        return read_signature_photo_file(self.envelope(), funcionario_id=1, mes=1, ano=2026,
                                         foto_hash=self.digest, logical_path=row["encrypted_path"], keyring_path=self.keyring)

    def backup(self):
        path = self.root.parent / "verified-synthetic-source.backup"
        path.write_bytes(self.source.read_bytes())
        assert hashlib.sha256(path.read_bytes()).hexdigest() == self.digest
        return path

    def remove(self, kind, batch, conn=None, **overrides):
        method = migration.remove_migrated_plaintext_sources if kind == "referenced" else migration.remove_migrated_orphan_plaintext_sources
        return method(conn or self.conn, photo_root=self.root, keyring_path=self.keyring,
                      **{"backup_verified": True, "batch_id": batch, "approval_reference": "TEST-APPROVAL",
                         "actor": "synthetic-maintenance", **overrides})


@pytest.fixture(scope="module")
def photo_seed(tmp_path_factory, sqlite_test_directory):
    import app as app_module
    import nucleo.database as database
    import nucleo.field_crypto as crypto

    root = tmp_path_factory.mktemp("signature-seed")
    sqlite_test_directory(root)
    path = root / "immutable-seed.db"
    cfg = root / "synthetic-config.ini"
    cfg.write_text("[server]\nsecret_key=synthetic-signature-seed\n", encoding="utf-8")
    with pytest.MonkeyPatch.context() as patch:
        for module in (app_module, database, crypto):
            patch.setattr(module, "_CONFIG_PATH", str(cfg))
        set_db_path_for_testing(str(path))
        init_db()
        add_funcionario("Pessoa Sintetica", "11144477735", "", "", "Cargo", 20, "2025-01-01", "Ativo")
        app = create_app({"TESTING": True})
    return path, app


@pytest.fixture
def photo(tmp_path, photo_seed):
    seed, app = photo_seed
    path = tmp_path / "migration.db"
    with closing(sqlite3.connect(f"file:{seed}?mode=ro", uri=True)) as src, closing(sqlite3.connect(path)) as dst:
        src.backup(dst)
    set_db_path_for_testing(str(path))
    init_db()
    # Só os registros imutáveis de rotas são reutilizados; cada contexto/g,
    # conexão, banco de trabalho, foto e chaveiro é novo por teste.
    original_config = copy.deepcopy(dict(app.config))
    root = tmp_path / "photos"
    keyring = tmp_path / "synthetic-photo.keys.json"
    provision_signature_photo_keyring(keyring, photo_root=root)
    content = b"\xff\xd8\xff" + b"synthetic-not-a-person-photo" * 40 + b"\xff\xd9"
    digest = hashlib.sha256(content).hexdigest()
    source = root / "1" / f"2026-01-{digest[:12]}.jpg"
    source.parent.mkdir(parents=True)
    source.write_bytes(content)
    assert source.resolve().is_relative_to(tmp_path.resolve())
    logical = f"{LOGICAL_PHOTO_PREFIX}/1/{source.name}"
    with app.app_context(), get_conn() as conn:
        assert conn.execute("PRAGMA database_list").fetchone()[2] == str(path)
        yield PhotoCase(conn, root, keyring, source, logical, digest, content)
    assert dict(app.config) == original_config
    with closing(sqlite3.connect(f"file:{seed}?mode=ro", uri=True)) as conn:
        assert conn.execute("SELECT count(*) FROM assinatura_foto_migracoes").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM assinaturas_espelho_log").fetchone()[0] == 0


def test_copia_de_trabalho_nao_muda_seed_ou_config_compartilhada(photo, photo_seed):
    seed, app = photo_seed
    photo.reference()
    photo.migrate("referenced")
    assert photo.row()["status"] == "active"
    with closing(sqlite3.connect(f"file:{seed}?mode=ro", uri=True)) as conn:
        assert conn.execute("SELECT count(*) FROM assinatura_foto_migracoes").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM assinaturas_espelho_log").fetchone()[0] == 0
    assert app.config["TESTING"] is True


@pytest.mark.parametrize("kind", ["referenced", "orphan"])
def test_retomada_apos_escrita_interrompida_preserva_lote_e_readback(photo, kind, monkeypatch):
    photo.initialize(kind)
    original = migration.write_signature_photo_envelope

    def write_then_fail(*args, **kwargs):
        original(*args, **kwargs)
        raise OSError("synthetic failure after durable envelope")

    with monkeypatch.context() as patch:
        patch.setattr(migration, "write_signature_photo_envelope", write_then_fail)
        with pytest.raises(OSError, match="after durable envelope"):
            photo.migrate(kind)
    prepared = photo.row()
    assert prepared["status"] == "prepared"
    assert photo.source.read_bytes() == photo.content
    assert photo.readback().data == photo.content
    result = photo.migrate(kind)
    assert result.batch_id == prepared["batch_id"]
    assert (result.prepared, result.activated) == (0, 1)
    assert photo.row()["status"] == "active"
    assert photo.readback().encrypted is True
    assert photo.migrate(kind).already_active == 1
    assert photo.conn.execute("SELECT count(*) FROM assinatura_foto_migracoes").fetchone()[0] == 1


@pytest.mark.parametrize("kind", ["referenced", "orphan"])
def test_decisao_preparada_nao_muda_e_rollback_permite_novo_lote(photo, kind, monkeypatch):
    photo.initialize(kind)

    def fail(*_args, **_kwargs):
        raise OSError("synthetic unavailable writer")

    with monkeypatch.context() as patch:
        patch.setattr(migration, "write_signature_photo_envelope", fail)
        with pytest.raises(OSError):
            photo.migrate(kind)
    before = photo.row()
    for change in ({"retention_policy": "other"}, {"retention_until": "2030-01-01"}, {"approval_reference": "OTHER"}):
        with pytest.raises(migration.SignaturePhotoMigrationError, match="outra decisão"):
            photo.migrate(kind, **change)
        assert photo.row() == before
    assert migration.rollback_signature_photo_migration_before_source_removal(
        photo.conn, photo_root=photo.root, keyring_path=photo.keyring,
        batch_id=before["batch_id"], actor="synthetic-maintenance",
    ) == 1
    assert photo.row()["status"] == "rolled_back"
    result = photo.migrate(kind)
    assert (result.prepared, result.activated) == (1, 1)
    assert result.batch_id != before["batch_id"]
    assert photo.row()["encrypted_path"] != before["encrypted_path"]
    assert photo.source.read_bytes() == photo.readback().data == photo.content


@pytest.mark.parametrize("kind", ["referenced", "orphan"])
def test_trigger_recusa_ativacao_sem_ativar_journal(photo, kind):
    photo.initialize(kind)
    photo.conn.execute("CREATE TRIGGER reject_activate BEFORE UPDATE OF status ON assinatura_foto_migracoes "
                       "WHEN NEW.status='active' BEGIN SELECT RAISE(IGNORE); END")
    photo.conn.commit()
    with pytest.raises(migration.SignaturePhotoMigrationError, match="concorrente"):
        photo.migrate(kind)
    assert photo.row()["status"] == "prepared"
    assert photo.source.read_bytes() == photo.content
    assert photo.readback().data == photo.content
    assert not photo.conn.in_transaction
    photo.conn.execute("DROP TRIGGER reject_activate")
    photo.conn.commit()
    assert photo.migrate(kind).activated == 1


@pytest.mark.parametrize("kind", ["referenced", "orphan"])
def test_trigger_recusa_retomada_rolled_back(photo, kind):
    photo.initialize(kind)
    result = photo.migrate(kind)
    migration.rollback_signature_photo_migration_before_source_removal(
        photo.conn, photo_root=photo.root, keyring_path=photo.keyring, batch_id=result.batch_id, actor="synthetic",
    )
    before = photo.row()
    photo.conn.execute("CREATE TRIGGER reject_resume BEFORE UPDATE OF status ON assinatura_foto_migracoes "
                       "WHEN OLD.status='rolled_back' AND NEW.status='prepared' BEGIN SELECT RAISE(IGNORE); END")
    photo.conn.commit()
    with pytest.raises(migration.SignaturePhotoMigrationError, match="concorrente"):
        photo.migrate(kind)
    assert photo.row() == before
    assert photo.source.read_bytes() == photo.content


@pytest.mark.parametrize("kind", ["referenced", "orphan"])
def test_cipher_adulterado_bloqueia_reuso_e_remocao(photo, kind):
    photo.initialize(kind)
    result = photo.migrate(kind)
    backup = photo.backup()
    envelope = bytearray(photo.envelope().read_bytes())
    envelope[-1] ^= 1
    photo.envelope().write_bytes(envelope)
    with pytest.raises(SignaturePhotoIntegrityError):
        photo.migrate(kind)
    with pytest.raises(SignaturePhotoIntegrityError):
        photo.remove(kind, result.batch_id)
    assert photo.source.read_bytes() == backup.read_bytes() == photo.content
    assert photo.row()["legacy_removed"] == 0


@pytest.mark.parametrize("kind", ["referenced", "orphan"])
def test_journal_nao_pode_ativar_arquivo_plaintext_como_envelope(photo, kind):
    photo.initialize(kind)
    result = photo.migrate(kind)
    photo.conn.execute("UPDATE assinatura_foto_migracoes SET encrypted_path=?", (photo.logical,))
    photo.conn.commit()
    with pytest.raises(migration.SignaturePhotoMigrationError, match="não cifrado|ativo falhou"):
        photo.migrate(kind)
    photo.backup()
    with pytest.raises(migration.SignaturePhotoMigrationError, match="não está cifrad"):
        photo.remove(kind, result.batch_id)
    assert photo.source.read_bytes() == photo.content
    assert photo.row()["legacy_removed"] == 0


@pytest.mark.parametrize("kind", ["referenced", "orphan"])
def test_remocao_exige_aprovacao_exata_e_confirma_journal_sem_fonte(photo, kind):
    photo.initialize(kind)
    result = photo.migrate(kind)
    backup = photo.backup()
    with pytest.raises(migration.SignaturePhotoMigrationError, match="aprovação não corresponde"):
        photo.remove(kind, result.batch_id, approval_reference="OTHER")
    assert photo.source.exists()
    # Simula origem já removida pela etapa operacional anterior, somente da fixture.
    photo.source.unlink()
    assert photo.remove(kind, result.batch_id) == 1
    assert photo.row()["legacy_removed"] == 1
    assert photo.row()["legacy_removed_by"] == "synthetic-maintenance"
    assert photo.readback().data == backup.read_bytes() == photo.content
    assert photo.remove(kind, result.batch_id) == 0


@pytest.mark.parametrize("kind", ["referenced", "orphan"])
def test_recupera_journal_se_confirmacao_da_remocao_falha(photo, kind):
    photo.initialize(kind)
    result = photo.migrate(kind)
    backup = photo.backup()
    photo.conn.execute("CREATE TRIGGER reject_remove BEFORE UPDATE OF legacy_removed ON assinatura_foto_migracoes "
                       "WHEN NEW.legacy_removed=1 BEGIN SELECT RAISE(IGNORE); END")
    photo.conn.commit()
    with pytest.raises(migration.SignaturePhotoMigrationError, match="antes da confirmação"):
        photo.remove(kind, result.batch_id)
    assert photo.row()["legacy_removed"] == 0
    assert photo.readback().data == backup.read_bytes() == photo.content
    photo.conn.execute("DROP TRIGGER reject_remove")
    photo.conn.commit()
    assert photo.remove(kind, result.batch_id) == 1
    assert photo.row()["legacy_removed"] == 1


class BeforeBegin:
    """Intercala uma mudança real de DB na janela anterior à tomada do lock."""

    def __init__(self, connection, callback, nth=1):
        self.connection = connection
        self.callback = callback
        self.nth = nth
        self.begins = 0

    def execute(self, sql, *args):
        if sql.strip() == "BEGIN IMMEDIATE":
            self.begins += 1
            if self.callback is not None and self.begins == self.nth:
                callback, self.callback = self.callback, None
                callback()
        return self.connection.execute(sql, *args)

    def __getattr__(self, name):
        return getattr(self.connection, name)


@pytest.mark.parametrize("kind", ["referenced", "orphan"])
def test_mudanca_de_inventario_antes_do_lock_impede_preparacao(photo, kind):
    photo.initialize(kind)
    callback = photo.reference if kind == "referenced" else photo.source.unlink
    with pytest.raises(migration.SignaturePhotoMigrationError, match="mudaram|mudou"):
        photo.migrate(kind, conn=BeforeBegin(photo.conn, callback))
    assert photo.conn.execute("SELECT count(*) FROM assinatura_foto_migracoes").fetchone()[0] == 0
    assert not photo.conn.in_transaction


@pytest.mark.parametrize("kind", ["referenced", "orphan"])
def test_referencia_nova_durante_escrita_impede_ativacao(photo, kind, monkeypatch):
    photo.initialize(kind)
    original = migration.write_signature_photo_envelope

    def write_and_reference(*args, **kwargs):
        original(*args, **kwargs)
        photo.reference()

    with monkeypatch.context() as patch:
        patch.setattr(migration, "write_signature_photo_envelope", write_and_reference)
        with pytest.raises(migration.SignaturePhotoMigrationError, match="referências.*antes da ativação|referência antes da ativação"):
            photo.migrate(kind)
    assert photo.row()["status"] == "prepared"
    assert photo.source.read_bytes() == photo.content
    assert not photo.conn.in_transaction


def test_referencia_fpae_existente_e_validada_sem_remigrar(photo):
    photo.reference()
    photo.migrate("referenced")
    encrypted = photo.row()["encrypted_path"]
    photo.conn.execute("UPDATE assinaturas_espelho_log SET foto_path=?", (encrypted,))
    photo.conn.commit()
    result = photo.migrate("referenced")
    assert result.prepared == result.activated == 0
    assert photo.readback().data == photo.content


def test_preflight_bloqueia_formato_ausencia_e_multiplos_contextos(photo):
    photo.reference(logical=photo.logical + ".unsupported")
    target = photo.source.with_name(photo.source.name + ".unsupported")
    target.write_bytes(photo.content)
    with pytest.raises(migration.SignaturePhotoMigrationError, match="formato não suportado"):
        photo.migrate("referenced")
    photo.conn.execute("UPDATE assinaturas_espelho_log SET foto_path=?", (photo.logical,))
    photo.conn.commit()
    photo.reference(month=2)
    with pytest.raises(migration.SignaturePhotoMigrationError, match="mais de um contexto"):
        photo.migrate("referenced")
    photo.conn.execute("DELETE FROM assinaturas_espelho_log WHERE mes=2")
    photo.conn.commit()
    photo.source.unlink()
    with pytest.raises(migration.SignaturePhotoMigrationError, match="ausentes"):
        photo.migrate("referenced")
    assert photo.conn.execute("SELECT count(*) FROM assinatura_foto_migracoes").fetchone()[0] == 0


def test_rollback_recusa_fontes_ausentes_e_falha_de_estado(photo):
    photo.reference()
    result = photo.migrate("referenced")
    backup = photo.backup()
    photo.source.unlink()
    kwargs = dict(photo_root=photo.root, keyring_path=photo.keyring, batch_id=result.batch_id, actor="synthetic")
    with pytest.raises(migration.SignaturePhotoMigrationError, match="origens legadas presentes"):
        migration.rollback_signature_photo_migration_before_source_removal(photo.conn, **kwargs)
    assert photo.row()["status"] == "active" and photo.envelope().exists()
    photo.source.write_bytes(backup.read_bytes())
    photo.conn.execute("CREATE TRIGGER reject_rollback BEFORE UPDATE OF status ON assinatura_foto_migracoes "
                       "WHEN NEW.status='rolled_back' BEGIN SELECT RAISE(IGNORE); END")
    photo.conn.commit()
    with pytest.raises(migration.SignaturePhotoMigrationError, match="antes do rollback"):
        migration.rollback_signature_photo_migration_before_source_removal(photo.conn, **kwargs)
    assert photo.row()["status"] == "active" and photo.envelope().exists()


def test_erros_de_cleanup_do_envelope_nao_desfazem_rollback(photo, monkeypatch):
    photo.reference()
    result = photo.migrate("referenced")
    envelope = photo.envelope()
    unlink = Path.unlink

    def fail_envelope(path, *args, **kwargs):
        if path == envelope:
            raise OSError("synthetic unavailable cleanup")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", fail_envelope)
        assert migration.rollback_signature_photo_migration_before_source_removal(
            photo.conn, photo_root=photo.root, keyring_path=photo.keyring,
            batch_id=result.batch_id, actor="synthetic",
        ) == 1
    assert photo.row()["status"] == "rolled_back"
    assert photo.source.exists() and envelope.exists()


@pytest.mark.parametrize("relative,message", [("nested/1/2026-01-aaaaaaaaaaaa.jpg", "Estrutura"),
    ("not-an-id/2026-01-aaaaaaaaaaaa.jpg", "Diretório"), ("0/2026-01-aaaaaaaaaaaa.jpg", "Nome"),
    ("1/2026-13-aaaaaaaaaaaa.jpg", "Competência"), ("1/2026-01-aaaaaaaaaaaa.jpg", "Hash abreviado")])
def test_orfaos_malformados_sao_recusados_sem_journal(photo, relative, message):
    path = photo.root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(photo.content)
    with pytest.raises(migration.SignaturePhotoMigrationError, match=message):
        migration._read_orphan_reference(photo.root, path)
    assert photo.conn.execute("SELECT count(*) FROM assinatura_foto_migracoes").fetchone()[0] == 0


def test_resolucao_de_path_e_guardas_de_confirmacao(photo, tmp_path):
    with pytest.raises(migration.SignaturePhotoMigrationError, match="fora da raiz"):
        migration._resolve_logical_path(photo.root, "synthetic-outside/file.jpg")
    with pytest.raises(migration.SignaturePhotoMigrationError, match="inválido"):
        migration._resolve_logical_path(photo.root, LOGICAL_PHOTO_PREFIX + "//file.jpg")
    
    # Test symlink escape detection (skip on Windows where symlinks require admin)
    import sys
    if sys.platform != "win32":
        outside = tmp_path / "synthetic-outside"
        outside.mkdir()
        (photo.root / "escape").symlink_to(outside, target_is_directory=True)
        with pytest.raises(migration.SignaturePhotoMigrationError, match="escapou"):
            migration._resolve_logical_path(photo.root, LOGICAL_PHOTO_PREFIX + "/escape/file.jpg")
        with pytest.raises(migration.SignaturePhotoMigrationError, match="fora da raiz"):
            migration._read_orphan_reference(photo.root, outside / "file.jpg")
    
    for kind in ("referenced", "orphan"):
        with pytest.raises(migration.SignaturePhotoMigrationError, match="obrigatórios"):
            photo.remove(kind, "", backup_verified=False)
    with pytest.raises(migration.SignaturePhotoMigrationError, match="obrigatórios"):
        migration.rollback_signature_photo_migration_before_source_removal(photo.conn, photo_root=photo.root,
                                                                          keyring_path=photo.keyring, batch_id="", actor="")


class AfterCommit:
    """Muta dados/arquivos próprios após um commit real, sem condição de timing."""

    def __init__(self, connection, callback, nth=1):
        self.connection, self.callback, self.nth = connection, callback, nth
        self.commits = 0

    def commit(self):
        self.connection.commit()
        self.commits += 1
        if self.callback is not None and self.commits == self.nth:
            callback, self.callback = self.callback, None
            callback()

    def __getattr__(self, name):
        return getattr(self.connection, name)


@pytest.mark.parametrize("kind", ["referenced", "orphan"])
def test_journal_removido_depois_da_preparacao_nao_permite_ativacao(photo, kind):
    photo.initialize(kind)

    def remove_journal():
        photo.conn.execute("DELETE FROM assinatura_foto_migracoes")
        photo.conn.commit()

    with pytest.raises(migration.SignaturePhotoMigrationError, match="incompleto"):
        photo.migrate(kind, conn=AfterCommit(photo.conn, remove_journal))
    assert photo.source.read_bytes() == photo.content
    assert not list(photo.root.rglob("*.fpae"))


@pytest.mark.parametrize("kind", ["referenced", "orphan"])
def test_journal_mudou_antes_do_lock_de_remocao(photo, kind):
    photo.initialize(kind)
    result = photo.migrate(kind)
    backup = photo.backup()

    def change():
        photo.conn.execute("UPDATE assinatura_foto_migracoes SET status='rolled_back'")
        photo.conn.commit()

    with pytest.raises(migration.SignaturePhotoMigrationError, match="mudou durante a remoção"):
        photo.remove(kind, result.batch_id, conn=BeforeBegin(photo.conn, change))
    assert photo.source.read_bytes() == backup.read_bytes() == photo.content
    assert photo.row()["status"] == "rolled_back"
    assert photo.row()["legacy_removed"] == 0


@pytest.mark.parametrize("kind", ["referenced", "orphan"])
def test_classificacao_da_origem_mudou_antes_da_remocao(photo, kind):
    photo.initialize(kind)
    result = photo.migrate(kind)
    photo.backup()
    if kind == "referenced":
        photo.conn.execute("DELETE FROM assinaturas_espelho_log")
        photo.conn.commit()
    else:
        photo.reference()
    with pytest.raises(migration.SignaturePhotoMigrationError, match="deixou de ter referência|recebeu referência"):
        photo.remove(kind, result.batch_id)
    assert photo.source.read_bytes() == photo.readback().data == photo.content
    assert photo.row()["legacy_removed"] == 0


def test_referencia_malformada_ou_sem_envelope_bloqueia_remocao(photo):
    photo.reference()
    result = photo.migrate("referenced")
    photo.backup()
    photo.reference(month="invalid")
    references, invalid = migration.collect_signature_photo_references(photo.conn)
    assert invalid == 1 and len(references) == 1
    assert migration._reference_count(photo.conn, references[0]) == 1
    with pytest.raises(migration.SignaturePhotoMigrationError, match="inválida bloqueou"):
        photo.remove("referenced", result.batch_id)
    with pytest.raises(migration.SignaturePhotoMigrationError, match="inválida impede classificar"):
        migration._orphan_legacy_paths(photo.conn, photo.root)
    photo.conn.execute("UPDATE assinaturas_espelho_log SET mes=0 WHERE mes='invalid'")
    photo.conn.commit()
    assert migration.collect_signature_photo_references(photo.conn)[1] == 1
    photo.conn.execute("DELETE FROM assinaturas_espelho_log WHERE mes=0")
    photo.conn.commit()
    photo.reference(month=2)
    with pytest.raises(migration.SignaturePhotoMigrationError, match="Nem todas as referências"):
        photo.remove("referenced", result.batch_id)
    assert photo.source.exists() and photo.row()["legacy_removed"] == 0


def test_journal_orfao_nao_aceita_classificacao_referenciada(photo, monkeypatch):
    def fail(*_args, **_kwargs):
        raise OSError("synthetic unavailable writer")

    with monkeypatch.context() as patch:
        patch.setattr(migration, "write_signature_photo_envelope", fail)
        with pytest.raises(OSError):
            photo.migrate("orphan")
    photo.conn.execute("UPDATE assinatura_foto_migracoes SET source_kind='referenced'")
    photo.conn.commit()
    with pytest.raises(migration.SignaturePhotoMigrationError, match="conflita"):
        photo.migrate("orphan")
    assert photo.source.exists() and photo.row()["status"] == "prepared"


def test_referencia_adicionada_apos_commit_final_exige_retomada(photo):
    photo.reference()
    with pytest.raises(migration.SignaturePhotoMigrationError, match="durante a ativação"):
        photo.migrate("referenced", conn=AfterCommit(photo.conn, photo.reference, nth=2))
    assert photo.row()["status"] == "active"
    result = photo.migrate("referenced")
    assert result.already_active == 1 and result.references_covered == 2
    assert photo.source.read_bytes() == photo.readback().data == photo.content


def test_novo_orfao_apos_commit_final_exige_retomada(photo):
    new_source = photo.root / "2" / photo.source.name

    def new_orphan():
        new_source.parent.mkdir()
        new_source.write_bytes(photo.content)

    with pytest.raises(migration.SignaturePhotoMigrationError, match="durante a ativação"):
        photo.migrate("orphan", conn=AfterCommit(photo.conn, new_orphan, nth=2))
    result = photo.migrate("orphan")
    assert (result.already_active, result.prepared, result.activated) == (1, 1, 1)
    assert new_source.exists() and photo.source.exists()


@pytest.mark.parametrize("moment", ["after_prepare", "before_activate"])
def test_origem_orfa_redirecionada_por_symlink_e_recusada(photo, moment):
    import sys
    # Skip symlink test on Windows (requires admin privileges)
    if sys.platform == "win32" and moment == "before_activate":
        pytest.skip("Symlink creation requires admin privileges on Windows")
    
    destination = photo.root / "2" / photo.source.name

    def redirect():
        destination.parent.mkdir()
        destination.write_bytes(photo.content)
        photo.source.unlink()
        photo.source.symlink_to(destination)

    proxy = AfterCommit(photo.conn, redirect) if moment == "after_prepare" else BeforeBegin(photo.conn, redirect, nth=2)
    with pytest.raises(migration.SignaturePhotoMigrationError, match="Origem do órfão mudou"):
        photo.migrate("orphan", conn=proxy)
    assert photo.row()["status"] == "prepared"
    assert destination.read_bytes() == photo.content


@pytest.mark.parametrize("kind,read_number", [("referenced", 1), ("orphan", 1), ("orphan", 2)])
def test_readback_defeituoso_do_provedor_nao_ativa_journal(photo, kind, read_number, monkeypatch):
    """Fault injection de I/O após cripto real; não afirma colisão de SHA/AES."""
    photo.initialize(kind)
    original = migration.read_signature_photo_file
    calls = [0]

    def inconsistent_read(path, **kwargs):
        content = original(path, **kwargs)
        if path.suffix == ".fpae":
            calls[0] += 1
            if calls[0] == read_number:
                return replace(content, data=b"synthetic faulty provider output")
        return content

    with monkeypatch.context() as patch:
        patch.setattr(migration, "read_signature_photo_file", inconsistent_read)
        with pytest.raises((migration.SignaturePhotoMigrationError, SignaturePhotoIntegrityError), match="Readback"):
            photo.migrate(kind)
    assert photo.row()["status"] == "prepared"
    assert photo.source.read_bytes() == photo.readback().data == photo.content
    assert photo.migrate(kind).activated == 1


def test_origem_orfa_modificada_apos_ativacao_nao_e_removida(photo):
    result = photo.migrate("orphan")
    backup = photo.backup()
    modified = b"\xff\xd8\xffsynthetic-other-photo\xff\xd9"
    photo.source.write_bytes(modified)
    with pytest.raises(migration.SignaturePhotoMigrationError, match="Origem e destino do órfão divergem"):
        photo.remove("orphan", result.batch_id)
    assert photo.source.read_bytes() == modified
    assert photo.readback().data == backup.read_bytes() == photo.content
    assert photo.row()["legacy_removed"] == 0


def test_rollback_recusa_journal_que_aponta_envelope_como_origem(photo):
    photo.reference()
    result = photo.migrate("referenced")
    photo.conn.execute("UPDATE assinatura_foto_migracoes SET legacy_path=encrypted_path")
    photo.conn.commit()
    with pytest.raises(migration.SignaturePhotoMigrationError, match="Origem do rollback não é legada"):
        migration.rollback_signature_photo_migration_before_source_removal(
            photo.conn, photo_root=photo.root, keyring_path=photo.keyring, batch_id=result.batch_id, actor="synthetic",
        )
    assert photo.row()["status"] == "active" and photo.source.exists()


@pytest.mark.parametrize("kind", ["referenced", "orphan"])
def test_contagem_inconsistente_do_repositorio_falha_fechada(photo, kind, monkeypatch):
    """Fault injection do resultado de leitura, não uma alegação de violar o lock SQLite."""
    photo.initialize(kind)
    name = "_reference_count" if kind == "referenced" else "_count_path_references"
    original = getattr(migration, name)

    def inconsistent(*args):
        return original(*args) + 1

    monkeypatch.setattr(migration, name, inconsistent)
    with pytest.raises(migration.SignaturePhotoMigrationError, match="preflight"):
        photo.migrate(kind)
    assert photo.conn.execute("SELECT count(*) FROM assinatura_foto_migracoes").fetchone()[0] == 0
    assert not list(photo.root.rglob("*.fpae"))
    assert photo.source.read_bytes() == photo.content


@pytest.mark.parametrize("kind", ["referenced", "orphan"])
def test_estado_persistido_corrompido_nao_e_ativado(photo, kind):
    photo.initialize(kind)
    photo.migrate(kind)
    # Representa corrupção pré-existente. As constraints estão novamente ativas
    # antes de chamar a aplicação; não altera schema ou validação de produção.
    photo.conn.execute("PRAGMA ignore_check_constraints=ON")
    photo.conn.execute("UPDATE assinatura_foto_migracoes SET status='synthetic-corrupt-state'")
    photo.conn.commit()
    photo.conn.execute("PRAGMA ignore_check_constraints=OFF")
    with pytest.raises(migration.SignaturePhotoMigrationError, match="concorrente"):
        photo.migrate(kind)
    assert photo.row()["status"] == "synthetic-corrupt-state"
    assert photo.source.read_bytes() == photo.content


@pytest.mark.parametrize("mode", ["encrypted-reference", "legacy-source", "mapped-output", "own-output", "source-data"])
def test_flags_inconsistentes_do_provedor_bloqueiam_caminhos_defensivos(photo, mode, monkeypatch):
    """Codec real é executado; só depois injeta violação de contrato do provedor."""
    photo.reference()
    result = photo.migrate("referenced")
    photo.backup()
    envelope_logical = photo.row()["encrypted_path"]
    if mode == "encrypted-reference":
        photo.conn.execute("UPDATE assinaturas_espelho_log SET foto_path=?", (envelope_logical,))
        photo.conn.commit()
    if mode == "legacy-source":
        photo.conn.execute("UPDATE assinatura_foto_migracoes SET status='prepared'")
        photo.conn.commit()
    reader = migration.read_signature_photo_file
    encrypted_reads = [0]

    def faulty(path, **kwargs):
        content = reader(path, **kwargs)
        if path.suffix == ".fpae":
            encrypted_reads[0] += 1
            if mode in {"encrypted-reference", "mapped-output"} or (mode == "own-output" and encrypted_reads[0] == 2):
                return replace(content, encrypted=False)
        elif mode == "legacy-source":
            return replace(content, encrypted=True)
        elif mode == "source-data":
            return replace(content, data=b"synthetic faulty plaintext-provider output")
        return content

    monkeypatch.setattr(migration, "read_signature_photo_file", faulty)
    with pytest.raises(migration.SignaturePhotoMigrationError):
        if mode in {"encrypted-reference", "legacy-source"}:
            photo.migrate("referenced")
        else:
            photo.remove("referenced", result.batch_id)
    assert photo.source.read_bytes() == photo.content
    assert photo.row()["legacy_removed"] == 0


def test_validacoes_de_retencao_e_rollback_vazio_nao_criam_journal(photo):
    photo.reference(digest="invalid")
    with pytest.raises(migration.SignaturePhotoMigrationError, match="inválidas"):
        photo.migrate("referenced")
    photo.conn.execute("DELETE FROM assinaturas_espelho_log")
    photo.conn.commit()
    for values, message in [({"retention_policy": ""}, "política"),
                            ({"approval_reference": ""}, "aprovação"),
                            ({"retention_until": "invalid"}, "data ISO")]:
        with pytest.raises(migration.SignaturePhotoMigrationError, match=message):
            photo.migrate("referenced", **values)
    assert migration.rollback_signature_photo_migration_before_source_removal(
        photo.conn, photo_root=photo.root, keyring_path=photo.keyring,
        batch_id="synthetic-nonexistent", actor="synthetic",
    ) == 0
    assert photo.source.exists()
