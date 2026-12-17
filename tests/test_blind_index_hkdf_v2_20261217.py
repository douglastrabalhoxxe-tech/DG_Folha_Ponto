"""SA-11: indice cego com subchave HKDF e migracao 26 em banco sintetico."""

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

import nucleo.field_crypto as fc

CPF, CNPJ, PIX = "123.456.789-09", "11.222.333/0001-81", "Pessoa@Sintetica.Test"
TELEFONE, EMAIL = "(11) 90000-0000", "contato@empresa-sintetica.test"


@pytest.fixture
def sem_hmac_dedicada(monkeypatch, tmp_path):
    monkeypatch.setattr(fc, "_CONFIG_PATH", str(tmp_path / "ausente.ini"))
    monkeypatch.delenv("FOLHA_PONTO_HMAC_KEY", raising=False)
    for name in ("_key_bytes_cache", "_fernet_instance", "_hmac_key_cache"):
        monkeypatch.setattr(fc, name, None)


def _antigo(value, kind):
    # Derivacao anterior: HMAC direto com a chave de campos (sem HKDF).
    return fc.keyed_hmac(fc.normalize_for_hash(value, kind), kind, key=fc._key_bytes())


def test_hkdf_rfc5869_deterministica_e_diferente_da_chave_antiga(sem_hmac_dedicada):
    # RFC 5869, caso 3 (salt e info vazios): primeiros 32 bytes do OKM.
    assert fc._hkdf_sha256(b"\x0b" * 22, b"").hex() == (
        "8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec3454e5f3c738d2d"
    )
    base = fc._key_bytes()
    derivada = fc._hkdf_sha256(base, b"blind-index-v2")
    esperado = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"blind-index-v2").derive(base)
    assert derivada == esperado == fc._hkdf_sha256(base, b"blind-index-v2")
    assert derivada != base
    assert fc._blind_index_key_bytes() == derivada


def test_sem_hmac_dedicada_indice_usa_derivacao_nova(sem_hmac_dedicada):
    novo = fc.keyed_hmac(fc.normalize_for_hash(CPF, "cpf"), "cpf", key=fc._hkdf_sha256(fc._key_bytes(), b"blind-index-v2"))
    assert fc.blind_index(CPF, "cpf") == novo
    assert fc.blind_index(CPF, "cpf") != _antigo(CPF, "cpf")
    # Assinaturas de integridade (keyed_hmac sem key) seguem com a chave anterior.
    assert fc._hmac_key_bytes() == fc._key_bytes()


def test_hmac_dedicada_mantem_comportamento(sem_hmac_dedicada, monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_HMAC_KEY", "chave-hmac-sintetica-dedicada-32-chars")
    assert fc._blind_index_key_bytes() == fc._hmac_key_bytes() != fc._key_bytes()
    assert fc.blind_index(CPF, "cpf") == fc.keyed_hmac(fc.normalize_for_hash(CPF, "cpf"), "cpf")


@pytest.fixture
def banco(sem_hmac_dedicada, tmp_path):
    from nucleo import database
    from nucleo.database import get_conn, init_db, set_db_path_for_testing

    # Restaura o banco ativo ao fim do teste: o rollback deixa uma linha inválida
    # neste arquivo, e os testes seguintes (ex.: boot) não podem herdá-la.
    anterior = database._active_db_path
    set_db_path_for_testing(str(tmp_path / "blind.db"))
    init_db()
    conn = get_conn()
    func = fc.encrypt_funcionario_payload("Pessoa Sintetica", CPF, CNPJ, PIX)
    conn.execute(
        "INSERT INTO funcionarios (id, nome, nome_hash, cpf, cpf_hash, cnpj_terceirizado, "
        "cnpj_terceirizado_hash, pix, pix_hash, cargo) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, 'Cargo')",
        (func["nome"], _antigo("Pessoa Sintetica", "name"), func["cpf"], _antigo(CPF, "cpf"),
         func["cnpj_terceirizado"], _antigo(CNPJ, "cnpj"), func["pix"], _antigo(PIX, "pix")),
    )
    emp = fc.encrypt_empresa_payload(CNPJ, TELEFONE, EMAIL)
    conn.execute(
        "INSERT OR REPLACE INTO empresa (id, cnpj, cnpj_hash, telefone, telefone_hash, email, email_hash) "
        "VALUES (1, ?, ?, ?, ?, ?, ?)",
        (emp["cnpj"], _antigo(CNPJ, "cnpj"), emp["telefone"], _antigo(TELEFONE, "phone"),
         emp["email"], _antigo(EMAIL, "email")),
    )
    vale = fc.encrypt_vale_payload("10.50", "Vale sintetico")
    conn.execute(
        "INSERT INTO vales (id, funcionario_id, data, valor, valor_hash, descricao, descricao_hash) "
        "VALUES (1, 1, '2026-12-01', ?, ?, ?, ?)",
        (vale["valor"], _antigo("10.50", "money"), vale["descricao"], _antigo("Vale sintetico", "text")),
    )
    conn.execute("DELETE FROM schema_migrations WHERE version=26")
    conn.commit()
    yield conn
    if anterior:
        set_db_path_for_testing(anterior)
    conn.close()


def _hashes(conn):
    return (
        tuple(conn.execute("SELECT nome_hash, cpf_hash, cnpj_terceirizado_hash, pix_hash FROM funcionarios").fetchone()),
        tuple(conn.execute("SELECT cnpj_hash, telefone_hash, email_hash FROM empresa").fetchone()),
        tuple(conn.execute("SELECT valor_hash, descricao_hash FROM vales").fetchone()),
    )


def test_migracao_recalcula_hashes_e_buscas_funcionam(banco):
    from nucleo.migrations import run_migrations

    antes = _hashes(banco)
    assert [r["version"] for r in run_migrations(banco)] == [26]
    depois = _hashes(banco)
    antigos, novos = sum(antes, ()), sum(depois, ())
    assert len(antigos) == len(novos) == 9
    assert all(a != d for a, d in zip(antigos, novos, strict=True))
    for coluna, valor, kind in (("cpf_hash", CPF, "cpf"), ("cnpj_terceirizado_hash", CNPJ, "cnpj"), ("pix_hash", PIX, "pix")):
        assert banco.execute(f"SELECT id FROM funcionarios WHERE {coluna}=?", (fc.blind_index(valor, kind),)).fetchone()[0] == 1
    for coluna, valor, kind in (("cnpj_hash", CNPJ, "cnpj"), ("telefone_hash", TELEFONE, "phone"), ("email_hash", EMAIL, "email")):
        assert banco.execute(f"SELECT id FROM empresa WHERE {coluna}=?", (fc.blind_index(valor, kind),)).fetchone()[0] == 1
    assert banco.execute("SELECT id FROM vales WHERE valor_hash=?", (fc.blind_index("10.50", "money"),)).fetchone()[0] == 1

    # Idempotente: o marcador impede reexecucao e recalcular de novo nao muda nada.
    assert run_migrations(banco) == []
    fc.rehash_blind_indexes(banco)
    assert _hashes(banco) == depois


def test_esquema_legado_parcial_e_pulado_sem_erro(sem_hmac_dedicada):
    import sqlite3

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE empresa (id INTEGER PRIMARY KEY, cnpj TEXT, cnpj_hash TEXT)")
    conn.execute("INSERT INTO empresa VALUES (1, ?, 'antigo')", (fc.encrypt_text(CNPJ),))
    fc.rehash_blind_indexes(conn)
    assert conn.execute("SELECT cnpj_hash FROM empresa").fetchone()[0] == "antigo"
    conn.close()


def test_falha_no_meio_faz_rollback_completo(banco):
    from nucleo.migrations import run_migrations

    antes = _hashes(banco)
    banco.execute("UPDATE vales SET descricao=?", (fc.ENC_PREFIX + "token-invalido",))
    banco.commit()
    with pytest.raises(RuntimeError, match="descriptografar"):
        run_migrations(banco)
    assert _hashes(banco)[:2] == antes[:2]
    assert banco.execute("SELECT 1 FROM schema_migrations WHERE version=26").fetchone() is None


def test_troca_de_hmac_no_mesmo_processo_tem_efeito_imediato(sem_hmac_dedicada, monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_HMAC_KEY", "chave-hmac-sintetica-um-32-caracteres!")
    primeira = fc._hmac_key_bytes()
    monkeypatch.setenv("FOLHA_PONTO_HMAC_KEY", "chave-hmac-sintetica-dois-32-caracteres")
    assert fc._hmac_key_bytes() != primeira


def test_hmac_dedicada_invalida_levanta_erro(sem_hmac_dedicada, monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_HMAC_KEY", "curta")
    with pytest.raises(RuntimeError, match="FOLHA_PONTO_HMAC_KEY invalida"):
        fc._hmac_key_bytes()


def test_tabela_parcial_e_pulada_com_aviso(sem_hmac_dedicada, caplog):
    import sqlite3

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    # empresa sem a coluna telefone: presente, mas incompleta.
    conn.execute("CREATE TABLE empresa (id INTEGER, cnpj TEXT, cnpj_hash TEXT, email TEXT, email_hash TEXT)")
    with caplog.at_level("WARNING", logger=fc.logger.name):
        fc.rehash_blind_indexes(conn)
    assert any("empresa" in rec.getMessage() and "telefone" in rec.getMessage() for rec in caplog.records)
