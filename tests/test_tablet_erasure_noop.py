"""Zero linhas eliminadas não pode remover foto nem criar auditoria de exclusão."""

import sqlite3

import pytest

from servicos import tablet_piloto_service as tablet
from tests.test_tablet_privacy_read_contracts import active_db as active_db
from tests.test_tablet_privacy_read_contracts import biometrics
from tests.test_tablet_privacy_read_contracts import legacy_db as legacy_db
from tests.test_tablet_privacy_read_contracts import protection_seed as protection_seed
from tests.test_tablet_sensitive_protection_contracts import official, rows


@pytest.mark.parametrize("separate", [False, True])
@pytest.mark.parametrize("photo", ["present", "missing", "empty"])
def test_update_ignorado_preserva_foto_e_estado(active_db, tmp_path, monkeypatch, separate, photo):
    with biometrics(active_db, tmp_path, monkeypatch, separate=separate, photo=photo) as case:
        assert isinstance(case.conn, sqlite3.Connection)
        case.conn.execute("CREATE TRIGGER synthetic_ignore_erasure BEFORE UPDATE ON tablet_biometrias "
                          "BEGIN SELECT RAISE(IGNORE); END")
        case.conn.commit()
        before = rows(case.conn, "tablet_biometrias")
        original_official = official(active_db.conn)
        original_audit = rows(case.conn, "tablet_auditoria")
        assert tablet.excluir_biometria(1) is False
        assert rows(case.conn, "tablet_biometrias") == before
        assert official(active_db.conn) == original_official
        assert rows(case.conn, "tablet_auditoria") == original_audit
        assert case.photo.exists() is (photo == "present")
        if photo == "present":
            assert case.photo.read_bytes() == case.content
        assert list(case.directory.glob(".*.delete-*")) == []


def test_biometria_rejeita_symlink_sintetico_sem_efeitos(active_db, tmp_path, monkeypatch):
    with biometrics(active_db, tmp_path, monkeypatch, photo="outside") as case:
        link = case.directory / "symlink.png"
        link.symlink_to(case.photo)
        case.conn.execute("UPDATE tablet_biometrias SET foto_cadastro_path=? WHERE funcionario_id_sistema=1", (str(link),))
        case.conn.commit()
        before = rows(case.conn, "tablet_biometrias")
        original_official = official(active_db.conn)
        assert tablet.ler_foto_biometria(1) is None
        with pytest.raises(RuntimeError, match="fora do diretorio permitido"):
            tablet.excluir_biometria(1)
        assert case.photo.read_bytes() == case.content and link.is_symlink()
        assert rows(case.conn, "tablet_biometrias") == before and official(active_db.conn) == original_official
