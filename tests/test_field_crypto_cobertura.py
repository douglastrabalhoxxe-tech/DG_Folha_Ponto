"""Cobertura direta de nucleo/field_crypto.py — helpers de criptografia de campos."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_FIELD_KEY", "synthetic-field-key-2026-test-32chars-ok")

import nucleo.field_crypto as fc


def test_load_key_material_sem_chave(monkeypatch):
    monkeypatch.delenv("FOLHA_PONTO_FIELD_KEY", raising=False)
    monkeypatch.delenv("FOLHA_PONTO_BACKUP_KEY", raising=False)
    monkeypatch.delenv("FOLHA_PONTO_SECRET", raising=False)
    monkeypatch.setattr(fc, "_CONFIG_PATH", "/tmp/inexistente-fc-test.ini")
    fc._key_bytes_cache = None
    fc._fernet_instance = None
    try:
        fc._load_key_material()
        raise AssertionError()
    except RuntimeError as exc:
        assert "FIELD_KEY" in str(exc)


def test_encrypt_decrypt_roundtrip():
    texto = "Segredo Sintético 123"
    cifrado = fc.encrypt_text(texto)
    assert fc.is_encrypted(cifrado)
    assert fc.decrypt_text(cifrado) == texto


def test_encrypt_texto_none_e_vazio():
    assert fc.encrypt_text(None) == ""
    assert fc.encrypt_text("") == ""


def test_decrypt_texto_none_e_vazio():
    assert fc.decrypt_text(None) == ""
    assert fc.decrypt_text("") == ""
    assert fc.decrypt_text("texto-cru") == "texto-cru"


def test_keep_or_encrypt_encrypted_nao_recifra():
    original = fc.encrypt_text("valor seguro")
    assert fc._keep_or_encrypt_text(original) == original
    cifrado_decimal = fc.encrypt_text("10.50")
    assert fc.is_encrypted(fc._keep_or_encrypt_decimal(cifrado_decimal))


def test_encrypt_decimal_ja_cifrado():
    cifrado = fc.encrypt_text("10.50")
    assert fc.encrypt_decimal(cifrado) == cifrado


def test_encrypt_decimal_invalido():
    cifra = fc.encrypt_decimal("não-é-número")
    assert fc.decrypt_decimal(cifra) == 0.0


def test_encrypt_json_none_e_encrypted():
    assert fc.encrypt_json(None) is None
    assert fc.encrypt_json("") is None
    original = fc.encrypt_text('{"chave": "valor"}')
    assert fc.encrypt_json(original) == original


def test_decrypt_json_text_branches():
    assert fc.decrypt_json_text(None) is None
    assert fc.decrypt_json_text("") is None
    assert fc.decrypt_json_text("texto-cru") == "texto-cru"
    assert fc.decrypt_json_text(fc.encrypt_text('{"a": 1}')) == '{"a": 1}'


def test_decrypt_json_invalido(default=None):
    assert fc.decrypt_json("texto-cru-invalido") == {}
    assert fc.decrypt_json("texto-cru-invalido", default="padrao") == "padrao"


def test_decrypt_funcionario_row():
    row = {
        "nome": fc.encrypt_text("Ana"),
        "cpf": fc.encrypt_text("111"),
        "cnpj_terceirizado": "",
        "pix": fc.encrypt_text("pix"),
        "cargo": "Analista",
    }
    resultado = fc.decrypt_funcionario(row)
    assert resultado["nome"] == "Ana"
    assert resultado["cpf"] == "111"
    assert resultado["pix"] == "pix"
    assert fc.decrypt_funcionario(None) is None


def test_decrypt_funcionario_row_vazia():
    assert fc.decrypt_funcionario({}) == {}


def test_blind_index_e_hmac():
    h = fc.blind_index("texto-a", "text")
    assert h.startswith("hmac:v1:")
    assert fc.blind_index("", "text") == ""
    assert fc.keyed_hmac(None, "text").startswith("hmac:v1:")
    assert fc.keyed_hmac("v", "cnpj") != fc.keyed_hmac("v", "cpf")


def test_migrate_empresa_roundtrip(tmp_path):
    import sqlite3

    from nucleo.database import set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "m.db"))
    from nucleo.database import init_db

    init_db()
    conn = sqlite3.connect(str(tmp_path / "m.db"))
    conn.row_factory = sqlite3.Row
    conn.execute("INSERT INTO empresa(cnpj, telefone, email) VALUES (?, ?, ?)",
                 ("12345678000199", "11999999999", "a@b.c"))
    conn.commit()
    fc._migrate_empresa(conn)
    conn.commit()
    row = conn.execute("SELECT * FROM empresa WHERE cnpj_hash != '' ORDER BY id DESC LIMIT 1").fetchone()
    conn.close()
    assert row["email_hash"].startswith("hmac:v1:")
    assert row["telefone_hash"].startswith("hmac:v1:")
    assert row["cnpj_hash"].startswith("hmac:v1:")


def test_migrate_vales_roundtrip(tmp_path):
    import sqlite3

    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "v.db"))
    init_db()
    conn = sqlite3.connect(str(tmp_path / "v.db"))
    conn.row_factory = sqlite3.Row
    conn.execute("INSERT INTO vales(funcionario_id, data, valor, descricao) VALUES (1, '2026-11-13', ?, ?)",
                 (fc.encrypt_text("100.5"), fc.encrypt_text("vale")))
    conn.commit()
    fc._migrate_vales(conn)
    conn.close()


def test_migrate_funcionarios_roundtrip(tmp_path):
    import sqlite3

    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "f.db"))
    init_db()
    conn = sqlite3.connect(str(tmp_path / "f.db"))
    conn.row_factory = sqlite3.Row
    conn.execute(
        "INSERT INTO funcionarios(nome, cpf, cnpj_terceirizado, pix, cargo, valor_hora, status, departamento) "
        "VALUES (?, ?, ?, ?, ?, 50, 'Ativo', 'Operacao')",
        ("Ana Nome", "11144477735", "", "pix-ana", "Analista"),
    )
    conn.commit()
    fc._migrate_funcionarios(conn)
    conn.close()


def test_migrate_audit_logs_roundtrip(tmp_path):
    import sqlite3

    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "a.db"))
    init_db()
    conn = sqlite3.connect(str(tmp_path / "a.db"))
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS logs_auditoria (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            details TEXT
        )
        """)
    conn.execute(
        "INSERT INTO auditoria_log(usuario, acao, tabela, detalhes, data_hora) "
        "VALUES (?, ?, ?, ?, ?)",
        ("admin", "CRIAR", "teste", '{"x": 1}', "2026-11-13T10:00:00"),
    )
    conn.execute(
        "INSERT INTO logs_auditoria(username, event_type, resource, action, details, timestamp) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        ("admin", "teste", "teste", "create", '{"y": 2}', "2026-11-13T10:00:00"),
    )
    conn.commit()
    fc._migrate_audit_logs(conn)
    conn.close()


def test_migrate_fato_vales_roundtrip(tmp_path):
    import sqlite3

    conn = sqlite3.connect(str(tmp_path / "fv.db"))
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE fato_vales (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            funcionario_id INTEGER NOT NULL,
            mes INTEGER NOT NULL,
            ano INTEGER NOT NULL,
            valor_concedido TEXT DEFAULT '0',
            valor_utilizado TEXT DEFAULT '0',
            saldo_restante TEXT DEFAULT '0'
        )
        """)
    conn.execute(
        "INSERT INTO fato_vales(funcionario_id, mes, ano, valor_concedido, valor_utilizado, saldo_restante) "
        "VALUES (1, 11, 2026, '150.5', '50.25', '100.25')"
    )
    conn.commit()
    fc._migrate_fato_vales(conn)
    row = conn.execute("SELECT valor_concedido FROM fato_vales WHERE id=1").fetchone()
    conn.close()
    assert fc.decrypt_decimal(row["valor_concedido"]) == 150.5


def test_migrate_audit_logs_ignora_ja_cifrado(tmp_path):
    import sqlite3

    from nucleo.database import init_db, set_db_path_for_testing

    set_db_path_for_testing(str(tmp_path / "a2.db"))
    init_db()
    conn = sqlite3.connect(str(tmp_path / "a2.db"))
    conn.row_factory = sqlite3.Row
    cifrado = fc.encrypt_json({"already": "encrypted"})
    conn.execute(
        "INSERT INTO auditoria_log(usuario, acao, detalhes, data_hora) VALUES (?, ?, ?, ?)",
        ("admin", "CRIAR", cifrado, "2026-11-13T10:00:00"),
    )
    conn.commit()
    fc._migrate_audit_logs(conn)
    row = conn.execute("SELECT detalhes FROM auditoria_log WHERE usuario='admin'").fetchone()
    conn.close()
    assert row["detalhes"] == cifrado
