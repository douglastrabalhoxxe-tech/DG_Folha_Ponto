"""Prova de bloqueio antes da abertura; nunca tenta abrir banco operacional."""

import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from uuid import uuid4

import pytest
from _pytest.outcomes import Failed

from tests._sqlite_safety import SQLiteTestBoundary


@pytest.fixture(scope="module")
def module_database(tmp_path_factory, sqlite_test_directory):
    directory = tmp_path_factory.mktemp("module-owned-sqlite")
    sqlite_test_directory(directory)
    return directory / "module.db"


def test_fixture_de_modulo_registra_somente_sua_pasta(module_database):
    with closing(sqlite3.connect(module_database)) as conn:
        assert conn.execute("SELECT 4").fetchone()[0] == 4


def test_conexao_nao_aprovada_bloqueada_antes_de_criar_arquivo():
    candidate = Path(tempfile.gettempdir()) / f"dg-ponto-unapproved-{uuid4().hex}.db"
    assert not candidate.exists()
    caught_as_normal_exception = False
    with pytest.raises(Failed, match="SQLite fora das areas sinteticas"):
        try:
            sqlite3.connect(candidate)
        except Exception:
            caught_as_normal_exception = True
    assert not caught_as_normal_exception
    assert not candidate.exists()


def test_mkdtemp_real_e_memory_sao_permitidos():
    with tempfile.TemporaryDirectory(prefix="dg-ponto-owned-") as directory, closing(sqlite3.connect(Path(directory) / "owned.db")) as conn:
        conn.execute("CREATE TABLE marker(value TEXT)")
        conn.execute("INSERT INTO marker VALUES ('synthetic')")
        assert conn.execute("SELECT value FROM marker").fetchone()[0] == "synthetic"
    with closing(sqlite3.connect(":memory:")) as conn:
        assert conn.execute("SELECT 1").fetchone()[0] == 1
    with closing(sqlite3.connect("file::memory:?cache=shared", uri=True)) as conn:
        assert conn.execute("SELECT 2").fetchone()[0] == 2


def test_politica_resolve_uri_e_nao_aprova_raiz_operacional(tmp_path):
    project = tmp_path / "fake-project"
    owned = tmp_path / "owned"
    policy = SQLiteTestBoundary(owned, project, owned / "coverage.data")
    assert policy.permits_database(owned / "db.sqlite")
    assert policy.permits_database((owned / "db.sqlite").as_uri() + "?mode=ro")
    assert not policy.permits_database("file://remote-host/owned/db.sqlite")
    assert not policy.permits_database(tmp_path / "unapproved.sqlite")
    for root in (project, project / "dados", project / "backups", project / "documentação"):
        with pytest.raises(ValueError, match="Raiz operacional"):
            policy.approve_directory(root)
    policy.approve_directory(tmp_path / "second-owned")
    assert policy.permits_database(tmp_path / "second-owned" / "db.sqlite")
    # Mesmo um metadado de coverage não pode abrir o diretório de dados.
    unsafe = SQLiteTestBoundary(owned, project, project / "dados" / "coverage.data")
    assert not unsafe.permits_database(project / "dados" / "coverage.data")
    assert not unsafe.permits_database((project / "dados" / "never-open.db").as_uri() + "?mode=memory")


def test_mkstemp_real_e_acompanhado_e_tipos_invalidos_nao_abrem_arquivos():
    fd, filename = tempfile.mkstemp(prefix="dg-ponto-owned-", suffix=".db")
    os.close(fd)
    try:
        with closing(sqlite3.connect(filename)) as conn:
            assert conn.execute("SELECT 3").fetchone()[0] == 3
    finally:
        Path(filename).unlink()
    with pytest.raises(TypeError):
        sqlite3.connect(None)


def test_checagem_por_ancestrais_preserva_todas_as_decisoes(tmp_path):
    policy = SQLiteTestBoundary(tmp_path / "bootstrap", tmp_path / "project")
    roots = [tmp_path / f"owned-{number}" for number in range(12)]
    for root in roots:
        policy.approve_directory(root)
    single = tmp_path / "single-owned.db"
    policy.files.add(single)
    cases = [single, tmp_path / "outside.db", *roots]
    for root in roots:
        cases.extend([root / "db.sqlite", root / "sub" / "deep" / "db.sqlite", Path(str(root) + "-not-owned") / "db.sqlite"])
    for path in cases:
        expected = path in policy.files or any(path.is_relative_to(root) for root in policy.roots)
        assert policy._owned(path) is expected
    # A otimização não elimina a resolução de symlinks anterior à checagem.
    owned = roots[0]
    outside = tmp_path / "outside-dir"
    owned.mkdir()
    outside.mkdir()
    (owned / "link").symlink_to(outside, target_is_directory=True)
    assert not policy.permits_database(owned / "link" / "never-opened.db")


def test_migracao_legada_so_usa_fixture_e_backup_temporarios(tmp_path):
    from nucleo.database import init_db, set_db_path_for_testing
    from servicos import tablet_piloto_db as tablet

    target = tmp_path / "target.db"
    source = tmp_path / "legacy-tablet-synthetic.db"
    assert source == tablet.LEGACY_TABLET_DB_PATH
    assert tmp_path == tablet.BASE_DIR
    set_db_path_for_testing(str(target))
    init_db()
    tablet.init_tablet_piloto_db()
    absent = tablet.migrate_legacy_tablet_db()
    assert absent["source"] == str(source)
    assert absent["migrated"] is False
    tablet.init_tablet_piloto_db(source)
    with tablet.get_tablet_conn(source) as conn:
        conn.execute("INSERT INTO tablet_dispositivos(nome, identificador_unico, chave_hash) VALUES ('Dispositivo Sintetico', 'synthetic-legacy-device', 'synthetic-hash')")
    assert source.is_relative_to(tmp_path)
    result = tablet.migrate_legacy_tablet_db()
    assert result["migrated"] is True
    assert result["copied"]["tablet_dispositivos"] == 1
    assert source.exists()
    assert tablet.migrate_legacy_tablet_db()["already_migrated"] is True
    # Arquivar é intencional somente nesta origem recém-criada e comprovada.
    archived = tablet.migrate_legacy_tablet_db(source, archive=True)
    assert archived["legacy_removed"] is True
    assert Path(archived["archived_to"]).is_relative_to(tmp_path / "dados" / "backup")
    assert Path(archived["archived_to"]).is_file()
