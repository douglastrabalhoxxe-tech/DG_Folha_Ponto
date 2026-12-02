"""Evidência do lote G3 — validação de caminho/identificador e boot restaurado.

Data: 2026-12-02. Lote G3 (extração coesa de validação de banco).

Implementado:
- ``nucleo/database_validation.py`` concentra o grupo coeso de validação
  (``validate_managed_path``, ``validate_sql_identifier`` e o helper interno
  ``_approved_path_roots``).
- ``nucleo/database.py`` reexporta as funções públicas e mantém exposto o
  helper interno ``_approved_path_roots`` (delegando), preservando o contrato
  de monkeypatch no namespace ``nucleo.database``.
- Correção de regressão: literal do conjunto de separadores absolutos;
  caminho relativo continua sendo recusado, como no contrato original.

Inspecionado:
- HEAD ``nucleo/database.py`` (bloco de validação) era o contrato correto
  (16 ocorrências de barra no guard de prefixo UNC/device; separador absoluto
  com barra única).
- O working tree mantinha o literal corrompido (barra dupla) e não resolvia
  caminho relativo antes da checagem de absoluto.

Testado:
- Ver detalhes em ``docs/EVIDENCIAS_G3_DATABASE_VALIDATION_2026-12-02.md``.

Limites:
- Suíte alvo: este arquivo + recortes de banco (database cobertura, unitários,
  lifecycle, boot). Nenhuma suíte global foi executada neste lote.
"""

import os
import subprocess
import sys

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _import_env() -> dict:
    env = os.environ.copy()
    for key in (
        "FOLHA_PONTO_DB",
        "FOLHA_PONTO_BACKUP_DIR",
        "FOLHA_PONTO_ALLOWED_PATH_ROOTS",
    ):
        env.pop(key, None)
    return env


def _run_import(code: str, env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=90,
    )


def test_boot_import_nucleo_database_com_caminho_padrao_ok():
    """Import de nucleo.database (resolve caminho padrao) nao deve rejeitar."""
    result = _run_import("import nucleo.database", _import_env())
    assert result.returncode == 0, f"stdout={result.stdout}\nstderr={result.stderr}"
    assert "O caminho deve ser absoluto" not in result.stderr


def test_boot_import_nucleo_database_com_caminho_absoluto_com_barra(tmp_path):
    """Import com FOLHA_PONTO_DB absoluto (barra) nao deve rejeitar."""
    env = _import_env()
    env["FOLHA_PONTO_DB"] = str(tmp_path / "g3_boot.db")
    env["FOLHA_PONTO_ALLOWED_PATH_ROOTS"] = str(tmp_path)
    result = _run_import("import nucleo.database", env)
    assert result.returncode == 0, f"stdout={result.stdout}\nstderr={result.stderr}"
    assert "O caminho deve ser absoluto" not in result.stderr


def test_validate_managed_path_rejeita_caminho_relativo(tmp_path, monkeypatch):
    from nucleo.database import validate_managed_path

    monkeypatch.setenv("FOLHA_PONTO_ALLOWED_PATH_ROOTS", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="deve ser absoluto"):
        validate_managed_path("dados/g3.db", kind="database")


def test_validate_managed_path_rejeita_traversal():
    from nucleo.database import validate_managed_path

    with pytest.raises(ValueError, match="traversal"):
        validate_managed_path("../etc/passwd", kind="database")


def test_validate_managed_path_rejeita_fora_das_raizes(tmp_path, monkeypatch):
    from nucleo.database import validate_managed_path

    monkeypatch.setenv("FOLHA_PONTO_ALLOWED_PATH_ROOTS", str(tmp_path))
    with pytest.raises(ValueError, match="fora das raizes"):
        validate_managed_path(str(tmp_path.parent / "outside.db"), kind="database")


def test_validate_managed_path_aponta_para_diretorio_quando_banco(tmp_path, monkeypatch):
    from nucleo.database import validate_managed_path

    monkeypatch.setenv("FOLHA_PONTO_ALLOWED_PATH_ROOTS", str(tmp_path))
    alvo = tmp_path / "adir"
    alvo.mkdir()
    with pytest.raises(ValueError, match="deve apontar para um arquivo"):
        validate_managed_path(str(alvo), kind="database")


def test_validate_sql_identifier():
    from nucleo.database import validate_sql_identifier

    assert validate_sql_identifier("col_1", kind="coluna") == "col_1"
    with pytest.raises(ValueError, match="Identificador SQL invalido"):
        validate_sql_identifier("1abc", kind="coluna")


def test_exports_paridade_database_database_validation():
    import nucleo.database as database
    import nucleo.database_validation as database_validation

    assert database.validate_managed_path is database_validation.validate_managed_path
    assert database.validate_sql_identifier is database_validation.validate_sql_identifier


def test_approved_path_roots_patch_via_database_efetivo(tmp_path, monkeypatch):
    """Helper interno permanece consultado via nucleo.database (contrato)."""
    from nucleo import database as database_module

    monkeypatch.setenv("FOLHA_PONTO_ALLOWED_PATH_ROOTS", str(tmp_path))
    roots = database_module._approved_path_roots()
    assert len(roots) == 1

    monkeypatch.setattr(database_module, "_approved_path_roots", lambda: ())
    with pytest.raises(ValueError, match="fora das raizes"):
        database_module.validate_managed_path(str(tmp_path / "ok.db"), kind="database")
    with pytest.raises(ValueError, match="fora das raizes"):
        database_module.validate_managed_path(str(tmp_path / "ok.db"), kind="backup")


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
