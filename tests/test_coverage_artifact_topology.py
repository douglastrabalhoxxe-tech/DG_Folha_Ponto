"""O runner deve manter o datafile de cobertura dentro de seu TMPDIR próprio."""

from pathlib import Path

import pytest

from tests._sqlite_safety import SQLiteTestBoundary


@pytest.mark.parametrize("inside", [False, True])
def test_datafile_e_sufixos_precisam_pertencer_ao_tmpdir(tmp_path, monkeypatch, inside):
    temporary = tmp_path / "runner" / "tmp"
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(temporary))
    data = (temporary if inside else temporary.parent) / "coverage.data"
    boundary = SQLiteTestBoundary(temporary / "bootstrap", Path(__file__).resolve().parents[1], data)
    for suffix in ("", ".synthetic.pid123.suffix", ".journal"):
        candidate = Path(str(data) + suffix)
        assert boundary.permits_database(candidate) is inside
        assert not candidate.exists()
    # Um datafile próprio nunca libera toda a pasta nem prefixos parecidos.
    assert boundary.permits_database(data.parent / "unowned.db") is False
    assert boundary.permits_database(data.parent / "coverage.data-unowned") is False
