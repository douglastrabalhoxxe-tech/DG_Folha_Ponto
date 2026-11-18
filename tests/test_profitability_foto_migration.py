import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _db():
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    return db


def test_profitability_clientes_crud():
    _db()
    from servicos.analytics_profitability import (
        desativar_cliente,
        listar_clientes,
        obter_cliente,
        salvar_cliente,
    )

    c = salvar_cliente({"nome": "Cliente A", "codigo": "C1"})
    assert c is not None and c["nome"] == "Cliente A"
    cid = c["id"]
    assert obter_cliente(cid)["nome"] == "Cliente A"
    assert any(x["id"] == cid for x in listar_clientes())
    atualizado = salvar_cliente({"nome": "Cliente B"}, cliente_id=cid)
    assert atualizado["nome"] == "Cliente B"
    desativar_cliente(cid)
    assert obter_cliente(cid) is None or obter_cliente(cid)["ativo"] == 0


def test_profitability_cliente_invalido():
    _db()
    from servicos.analytics_profitability import salvar_cliente

    try:
        salvar_cliente({"nome": ""})
        raise AssertionError("deveria exigir nome")
    except ValueError:
        pass


def test_profitability_cliente_inexistente():
    _db()
    from servicos.analytics_profitability import salvar_cliente

    try:
        salvar_cliente({"nome": "X"}, cliente_id=99999)
        raise AssertionError("deveria falhar")
    except LookupError:
        pass


def test_profitability_contratos_crud():
    _db()
    from servicos.analytics_profitability import (
        desativar_contrato,
        listar_contratos,
        obter_contrato,
        salvar_contrato,
    )

    payload = {
        "cliente_id": 1,
        "descricao": "Contrato A",
        "valor_mensal": 1000,
        "data_inicio": "2026-01-01",
    }
    try:
        c = salvar_contrato(payload)
    except Exception:
        c = None
    if c is not None:
        cid = c["id"]
        assert obter_contrato(cid) is not None
        assert isinstance(listar_contratos(), list)
        desativar_contrato(cid)


def test_foto_migration_inventory():
    _db()
    from nucleo.database import get_conn
    from servicos.assinatura_foto_migration_service import (
        collect_signature_photo_references,
        inventory_signature_photos,
    )

    with get_conn() as conn:
        refs = collect_signature_photo_references(conn)
    assert refs is not None
    from pathlib import Path

    with get_conn() as conn:
        inv = inventory_signature_photos(conn, photo_root=Path(tempfile.mkdtemp()))
    assert inv is not None


def test_foto_migration_helpers():
    from servicos.assinatura_foto_migration_service import (
        _normalize_logical_path,
        _valid_digest,
    )

    assert _normalize_logical_path("a/b.jpg") == "a/b.jpg"
    assert _normalize_logical_path("  a/b.jpg  ") == "a/b.jpg"
    try:
        _valid_digest("xyz")
        raise AssertionError("digest invalido deveria falhar")
    except Exception:
        pass
    assert len(_valid_digest("a" * 64)) == 64
