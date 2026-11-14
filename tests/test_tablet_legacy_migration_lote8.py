"""Lote 8 — migração legada tablet (esquema antigo → completo)."""

import os
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _fresh_db():
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    return d, db


def _create_legacy_tablet_db(path: str | Path) -> None:
    """Cria um DB tablet 'antigo': schema completo com exceção das colunas migradas."""
    import servicos.tablet_piloto_db as modulo

    modulo.init_tablet_piloto_db(str(path))
    conn = sqlite3.connect(str(path))
    try:
        # remove as colunas que a "migração do schema antigo" sabe reconstituir
        for column in (
            "prova_vida_acao",
            "prova_vida_confianca",
            "prova_vida_movimento",
        ):
            conn.execute(f"ALTER TABLE tablet_biometrias DROP COLUMN {column}")
        for table, column in [
            ("tablet_offline_provisionamentos", "gps_fixo_hash"),
            ("tablet_comandos_dispositivo", "total_pendente"),
            ("tablet_dispositivos", "apk_versao"),
        ]:
            conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
        conn.execute("DELETE FROM tablet_dispositivos")
        conn.execute("DELETE FROM tablet_funcionarios")
        conn.execute("DELETE FROM tablet_biometrias")
        conn.execute("DELETE FROM tablet_configuracoes WHERE chave <> 'migracao_banco_tablet_principal'")
        conn.execute("DELETE FROM tablet_batidas")
        conn.execute("DELETE FROM tablet_sync_log")
        conn.execute("DELETE FROM tablet_auditoria")
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa, codigo_pareamento)
               VALUES ('Kiosque Legado', 'dev-legacy-1', 'chave-1', 'ativo',
                       'Sede Legada', -23.0, -46.0, 'ABC123')"""
        )
        conn.execute(
            """INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, cargo, departamento, autorizado_piloto)
               VALUES (1, 'Ana Legada', 'Operador', 'Operacao', 1)"""
        )
        conn.execute(
            """INSERT INTO tablet_biometrias (funcionario_id_sistema, versao_modelo, status)
               VALUES (1, 'v1', 'ativo')"""
        )
        conn.execute(
            "INSERT INTO tablet_configuracoes (chave, valor, descricao) VALUES ('versao_schema', '14', 'schema antigo')"
        )
        conn.execute(
            """INSERT INTO tablet_batidas (uuid_batida, funcionario_id_sistema, dispositivo_id,
               data_hora_local, latitude, longitude, precisao_metros)
               VALUES ('uuid-mig-1', 1, 1, '2026-01-05T08:00:00', -23.0, -46.0, 10.0)"""
        )
        conn.execute(
            """INSERT INTO tablet_sync_log (dispositivo_id, inicio_em, total_enviado, total_aceito, total_rejeitado, erro, ip_origem)
               VALUES (1, '2026-01-05T09:00:00', 1, 1, 0, '', '192.0.2.1')"""
        )
        # replica da tabela de auditoria do banco principal, vazia, para o
        # backfill de revisões tablet rodar durante o init
        conn.execute(
            """CREATE TABLE auditoria_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                usuario TEXT, acao TEXT, tabela TEXT,
                registro_id TEXT, detalhes TEXT, data_hora TEXT NOT NULL DEFAULT ''
            )"""
        )
        conn.execute(
            """INSERT INTO tablet_auditoria (entidade, entidade_id, acao, detalhes_json, origem)
               VALUES ('auditoria_revisao', '1', 'atualizar_revisao', '{}', 'admin')"""
        )
        # batida revisada com aprovação pendente de replay no auditoria_log
        conn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local,
                latitude, longitude, precisao_metros, status_revisao, revisado_por,
                revisado_em, obra_local)
               VALUES ('uuid-rev-1', 1, 1, '2026-01-06T08:00:00', -23.0, -46.0, 10.0,
                       'revisado', 'admin', '2026-01-07T00:00:00', 'Obra A')"""
        )
        conn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local,
                latitude, longitude, precisao_metros, status_revisao, revisado_por,
                revisado_em, obra_local)
               VALUES ('uuid-rev-2', 1, 1, '2026-01-07T08:00:00', -23.0, -46.0, 10.0,
                       'revisado', 'admin', '2026-01-08T00:00:00', 'Obra B')"""
        )
        b2 = conn.execute(
            "SELECT id FROM tablet_batidas WHERE uuid_batida='uuid-rev-2'"
        ).fetchone()[0]
        conn.execute(
            """INSERT INTO tablet_auditoria (entidade, entidade_id, acao, detalhes_json, origem)
               VALUES ('batida', ?, 'atualizar_revisao', 'not-json{', 'admin')""",
            (str(b2),),
        )

        b_id = conn.execute(
            "SELECT id FROM tablet_batidas WHERE uuid_batida='uuid-rev-1'"
        ).fetchone()[0]
        import json as _json

        conn.execute(
            """INSERT INTO tablet_auditoria (entidade, entidade_id, acao, detalhes_json, origem)
               VALUES ('batida', ?, 'atualizar_revisao', ?, 'admin')""",
            (
                str(b_id),
                _json.dumps(
                    {
                        "funcionario_id_sistema": 1,
                        "obra_local": "Obra A",
                        "status_revisao": "revisado",
                    }
                ),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    # permite que _init_tablet_piloto_db_uncached rode novamente no teste
    modulo._INITIALIZED_DB_PATHS.clear()


def test_tablet_db_path_sem_banco_configurado(monkeypatch):
    monkeypatch.delenv("FOLHA_PONTO_TABLET_DB", raising=False)
    import servicos.tablet_piloto_db as modulo

    monkeypatch.setattr(
        "nucleo.database.get_current_db_path",
        lambda: None,
    )
    import pytest

    with pytest.raises(RuntimeError, match="principal"):
        modulo.tablet_db_path()


def test_tablet_db_ensure_parent_memory():
    import servicos.tablet_piloto_db as modulo

    assert modulo._ensure_parent_dir(":memory:") is None


def test_tablet_db_init_cache_key_memory():
    import servicos.tablet_piloto_db as modulo

    assert modulo._init_cache_key(":memory:") is None


def test_tablet_db_init_cache_key_fallback_oserror(monkeypatch, tmp_path):
    import servicos.tablet_piloto_db as modulo

    class _FakePath:
        def __init__(self):
            pass

        def resolve(self):
            raise OSError("resolve indisponivel")

        def absolute(self):
            return str(tmp_path / "x.db")

        def __str__(self):
            return str(tmp_path / "x.db")

    monkeypatch.setattr(modulo, "Path", lambda *_args: _FakePath())
    assert modulo._init_cache_key("foo.db") == str(tmp_path / "x.db")


def test_init_tablet_piloto_db_cache_hita_na_segunda_chamada(tmp_path):
    import servicos.tablet_piloto_db as modulo

    alvo = str(tmp_path / "tablet-hit.db")
    modulo.init_tablet_piloto_db(alvo)
    modulo.init_tablet_piloto_db(alvo)  # segunda chamada bate no cache


def test_migrations_do_schema_antigo():
    d, db = _fresh_db()
    legacy = Path(tempfile.mkdtemp()) / "legacy.db"
    _create_legacy_tablet_db(legacy)

    import servicos.tablet_piloto_db as modulo

    # init em cima do legado adicionando as colunas que faltam
    modulo.init_tablet_piloto_db(str(legacy))

    conn = sqlite3.connect(str(legacy))
    try:
        biometria_cols = {row[1] for row in conn.execute("PRAGMA table_info(tablet_biometrias)")}
        assert "prova_vida_confianca" in biometria_cols
        provision_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(tablet_offline_provisionamentos)")
        }
        assert "gps_fixo_hash" in provision_cols
        comando_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(tablet_comandos_dispositivo)")
        }
        assert "total_pendente" in comando_cols

        # codigo de pareamento em claro deve ter sido cifrado na migração
        row = conn.execute("SELECT codigo_pareamento FROM tablet_dispositivos WHERE id=1").fetchone()
        from nucleo.field_crypto import is_encrypted

        assert is_encrypted(row[0])

        assert any(
            chave == "aplicacao_producao_habilitada"
            for chave, in conn.execute("SELECT chave FROM tablet_configuracoes")
        )
    finally:
        conn.close()


def test_insert_compatible_sem_valores():
    d, db = _fresh_db()
    import servicos.tablet_piloto_db as modulo

    with modulo.get_tablet_conn() as conn:
        # tabela existe mas row sem chave útil → 0
        assert modulo._insert_compatible(conn, "tablet_biometrias", {"id": 999}) == 0


def test_table_columns_tabela_inexistente():
    d, db = _fresh_db()
    import servicos.tablet_piloto_db as modulo

    with modulo.get_tablet_conn() as conn:
        assert modulo._table_columns(conn, "tabela_que_nao_existe") == []


def test_migracao_legada_completa(tmp_path):
    d, db = _fresh_db()
    legacy = tmp_path / "legacy.db"
    _create_legacy_tablet_db(legacy)

    import servicos.tablet_piloto_db as modulo

    resultado = modulo.migrate_legacy_tablet_db(str(legacy), archive=False)
    assert resultado["migrated"] is True
    assert resultado["copied"]["tablet_dispositivos"] == 1
    assert resultado["copied"]["tablet_funcionarios"] == 1
    assert resultado["copied"]["tablet_batidas"] == 3
    assert resultado["copied"]["tablet_sync_log"] == 1
    assert resultado["copied"]["tablet_auditoria"] == 3

    # segunda chamada → already_migrated
    resultado = modulo.migrate_legacy_tablet_db(str(legacy), archive=False)
    assert resultado["already_migrated"] is True


def test_migracao_legada_falha_batida_sem_dispositivo(tmp_path):
    d, db = _fresh_db()
    legacy = tmp_path / "legacy.db"
    _create_legacy_tablet_db(legacy)

    # remove o dispositivo da base legada: a batida não pode ser mapeada
    conn = sqlite3.connect(str(legacy))
    try:
        conn.execute("DELETE FROM tablet_batidas")
        conn.execute(
            """INSERT INTO tablet_batidas (uuid_batida, funcionario_id_sistema, dispositivo_id,
               data_hora_local, latitude, longitude, precisao_metros)
               VALUES ('uuid-orfa', 1, 9999, '2026-01-05T08:00:00', -23.0, -46.0, 10.0)"""
        )
        conn.commit()
    finally:
        conn.close()

    import pytest

    import servicos.tablet_piloto_db as modulo

    with pytest.raises(RuntimeError, match="nao foi migrado"):
        modulo.migrate_legacy_tablet_db(str(legacy), archive=False)


def test_migracao_sem_biometrias_pula_tabela(tmp_path):
    d, db = _fresh_db()
    legacy = tmp_path / "legacy-nobio.db"
    _create_legacy_tablet_db(legacy)

    conn = sqlite3.connect(str(legacy))
    try:
        conn.execute("DROP TABLE tablet_biometrias")
        conn.commit()
    finally:
        conn.close()

    import servicos.tablet_piloto_db as modulo

    resultado = modulo.migrate_legacy_tablet_db(str(legacy), archive=False)
    assert resultado["migrated"] is True


def test_migracao_codigo_pareamento_sem_chave(monkeypatch, tmp_path):
    d, db = _fresh_db()
    legacy = tmp_path / "legacy-semchave.db"
    _create_legacy_tablet_db(legacy)

    import servicos.tablet_piloto_db as modulo

    modulo._INITIALIZED_DB_PATHS.clear()

    def _boom(value):
        raise RuntimeError("sem chave")

    monkeypatch.setattr("nucleo.field_crypto.encrypt_text", _boom, raising=False)
    monkeypatch.setattr("nucleo.field_crypto.is_encrypted", lambda *_args, **_kw: False, raising=False)
    modulo.init_tablet_piloto_db(str(legacy))
