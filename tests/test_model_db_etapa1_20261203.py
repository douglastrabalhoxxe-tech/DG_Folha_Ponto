"""Regressoes da Etapa 1: banco-modelo migrado 1x + copia por teste.

Contratos verificados:

- o modelo tem o mesmo schema/versao/dados de bootstrap do ``init_db`` fresco;
- cada alvo recebe copia propria (sem compartilhar dados entre testes);
- a copia nao invalida conexao que o teste ja tinha aberto no alvo;
- qualquer monkeypatch/ambiente que mude o bootstrap cai no ``init_db`` real;
- o contador comprova uso efetivo do modelo no caminho feliz;
- ``:memory:`` e opt-out continuam funcionando.

Somente dados sinteticos; nenhum banco/config operacional e lido.
"""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from types import SimpleNamespace

from werkzeug.security import check_password_hash

from nucleo import database, migrations
from tests import _model_db

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _sqlite(path):
    return sqlite3.connect(str(path), timeout=20.0)


def _schema(path):
    conn = _sqlite(path)
    try:
        return {
            (row[0], row[1], row[2] or "")
            for row in conn.execute(
                "SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
            )
        }
    finally:
        conn.close()


def _migration_versions(path):
    conn = _sqlite(path)
    try:
        return [
            tuple(row)
            for row in conn.execute("SELECT version, name FROM schema_migrations ORDER BY version")
        ]
    finally:
        conn.close()


def _admin_password(path):
    conn = _sqlite(path)
    try:
        row = conn.execute("SELECT password FROM usuarios WHERE username='admin'").fetchone()
        return row[0] if row else ""
    finally:
        conn.close()


def _reason(reason):
    return _model_db.stats()["fallback_reasons"].get(reason, 0)


def _seeded():
    return _model_db.stats()["seeded"]


def _fresh_target(tmp_path, name="alvo.db"):
    path = tmp_path / name
    database.set_db_path_for_testing(str(path))
    return path


# ---------------------------------------------------------------------------
# Modelo == bootstrap fresco
# ---------------------------------------------------------------------------


def test_modelo_equivale_ao_bootstrap_fresco(tmp_path):
    stats = _model_db.stats()
    assert stats["built"] is True
    assert stats["expected_migrations"] == len(migrations.MIGRATIONS)
    model = Path(stats["model_path"])
    assert model.exists()

    fresh = _fresh_target(tmp_path, "fresco.db")
    _model_db.original_init_db()

    assert _schema(model) == _schema(fresh)
    assert _migration_versions(model) == _migration_versions(fresh)
    assert _migration_versions(model) == [
        (migration.version, migration.name) for migration in migrations.MIGRATIONS
    ]

    for path in (model, fresh):
        conn = _sqlite(path)
        try:
            assert conn.execute("SELECT COUNT(*) FROM usuarios WHERE username='admin'").fetchone()[0] == 1
            assert conn.execute("SELECT id, nome FROM empresa WHERE id=1").fetchone() == (
                1,
                "Minha Empresa",
            )
            permissions = {
                tuple(row)
                for row in conn.execute("SELECT username, permissao FROM usuario_permissoes")
            }
            assert permissions
        finally:
            conn.close()


def test_modelo_tem_admin_com_senha_do_ambiente(tmp_path):
    model = Path(_model_db.stats()["model_path"])
    assert check_password_hash(
        _admin_password(model), os.environ["FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD"]
    )


# ---------------------------------------------------------------------------
# Copia por teste: isolamento e conexao aberta
# ---------------------------------------------------------------------------


def test_dois_alvos_nao_compartilham_dados(tmp_path):
    primeiro = _fresh_target(tmp_path, "primeiro.db")
    database.init_db()
    with database.get_conn() as conn:
        conn.execute("INSERT INTO empresa (id, nome) VALUES (2, 'Empresa A')")
        conn.commit()

    _fresh_target(tmp_path, "segundo.db")
    database.init_db()
    with database.get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM empresa WHERE id=2").fetchone()[0] == 0

    database.set_db_path_for_testing(str(primeiro))
    with database.get_conn() as conn:
        assert conn.execute("SELECT nome FROM empresa WHERE id=2").fetchone()[0] == "Empresa A"


def test_copia_nao_invalida_conexao_ja_aberta(tmp_path):
    alvo = _fresh_target(tmp_path, "conexao.db")
    conn = database.get_conn()  # cria o arquivo vazio e fica no cache da thread
    assert conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0] == 0

    before = _seeded()
    database.init_db()
    assert _seeded() == before + 1

    # A copia usa a API de backup (mesmo inode), portanto a conexao ja aberta
    # enxerga o schema semeado.
    assert conn.execute("SELECT COUNT(*) FROM usuarios WHERE username='admin'").fetchone()[0] == 1
    assert (
        conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
        == len(migrations.MIGRATIONS)
    )
    assert alvo.exists()


def test_init_db_idempotente_apos_copia(tmp_path):
    _fresh_target(tmp_path, "idempotente.db")
    database.init_db()
    before = _reason("alvo_ja_tem_tabelas")
    database.init_db()
    assert _reason("alvo_ja_tem_tabelas") == before + 1

    with database.get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM usuarios WHERE username='admin'").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM empresa WHERE id=1").fetchone()[0] == 1
        assert (
            conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
            == len(migrations.MIGRATIONS)
        )


def test_contador_comprova_uso_do_modelo(tmp_path):
    _fresh_target(tmp_path, "contador.db")
    before = _seeded()
    database.init_db()
    assert _seeded() == before + 1
    with database.get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM usuarios WHERE username='admin'").fetchone()[0] == 1


# ---------------------------------------------------------------------------
# Fallbacks obrigatorios para o init_db real
# ---------------------------------------------------------------------------


def test_senha_diferente_cai_no_init_db_real(tmp_path, monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "OutraSenha-2026-A9!")
    before = _reason("senha_admin_diferente")
    alvo = _fresh_target(tmp_path, "senha.db")
    database.init_db()
    assert _reason("senha_admin_diferente") == before + 1
    assert check_password_hash(_admin_password(alvo), "OutraSenha-2026-A9!")


def test_modo_demo_cai_no_init_db_real(tmp_path, monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_DEMO_MODE", "1")
    monkeypatch.setenv("FOLHA_PONTO_DEMO_ROOT", str(tmp_path))
    monkeypatch.setenv("FOLHA_PONTO_DEMO_DB", str(tmp_path / "demo.db"))
    before = _reason("modo_demo")
    alvo = _fresh_target(tmp_path, "demo.db")
    database.init_db()
    assert _reason("modo_demo") == before + 1
    assert _admin_password(alvo)


def test_schema_parcial_preserva_dados_e_cria_admin(tmp_path):
    alvo = tmp_path / "parcial.db"
    conn = _sqlite(alvo)
    try:
        conn.executescript(
            """
            CREATE TABLE empresa (id INTEGER PRIMARY KEY, nome TEXT);
            CREATE TABLE marcador_sintetico (id INTEGER PRIMARY KEY);
            """
        )
        conn.execute("INSERT INTO empresa (id, nome) VALUES (1, 'Empresa Preexistente')")
        conn.commit()
    finally:
        conn.close()

    database.set_db_path_for_testing(str(alvo))
    before = _reason("alvo_ja_tem_tabelas")
    database.init_db()
    assert _reason("alvo_ja_tem_tabelas") == before + 1

    conn = _sqlite(alvo)
    try:
        assert conn.execute("SELECT COUNT(*) FROM usuarios WHERE username='admin'").fetchone()[0] == 1
        assert conn.execute("SELECT nome FROM empresa WHERE id=1").fetchone()[0] == "Empresa Preexistente"
        assert conn.execute("SELECT COUNT(*) FROM marcador_sintetico").fetchone()[0] == 0
    finally:
        conn.close()


def test_monkeypatch_de_run_migrations_cai_no_init_db_real(tmp_path, monkeypatch):
    original = migrations.run_migrations
    chamadas = []

    def spy(conn):
        chamadas.append(1)
        return original(conn)

    monkeypatch.setattr(migrations, "run_migrations", spy)
    before = _reason("monkeypatch:migrations.run_migrations")
    _fresh_target(tmp_path, "migracoes.db")
    database.init_db()
    assert _reason("monkeypatch:migrations.run_migrations") == before + 1
    assert chamadas


def test_wrapper_transparente_de_instrumentacao_nao_desliga_o_modelo(tmp_path, monkeypatch):
    # Plugins de medicao embrulham funcoes expondo __wrapped__; isso nao muda o
    # bootstrap e nao pode forcar o fallback (senao a medicao desliga o modelo).
    original = migrations.run_migrations
    chamadas = []

    def counting(conn):
        chamadas.append(1)
        return original(conn)

    counting.__wrapped__ = original
    monkeypatch.setattr(migrations, "run_migrations", counting)
    before = _seeded()
    before_fallback = _reason("monkeypatch:migrations.run_migrations")
    _fresh_target(tmp_path, "instrumentado.db")
    database.init_db()
    assert _seeded() == before + 1
    assert _reason("monkeypatch:migrations.run_migrations") == before_fallback
    assert chamadas  # o init_db pos-copia executou o wrapper normalmente


def test_monkeypatch_utc_now_iso_aplica_migracoes_com_hora_fixa(tmp_path, monkeypatch):
    monkeypatch.setattr(migrations, "utc_now_iso", lambda *a, **k: "2026-12-03T00:00:00Z")
    before = _reason("monkeypatch:migrations.utc_now_iso")
    alvo = _fresh_target(tmp_path, "hora.db")
    database.init_db()
    assert _reason("monkeypatch:migrations.utc_now_iso") == before + 1

    conn = _sqlite(alvo)
    try:
        aplicadas = {row[0] for row in conn.execute("SELECT applied_at FROM schema_migrations")}
    finally:
        conn.close()
    assert aplicadas == {"2026-12-03T00:00:00Z"}


def test_memoria_continua_usando_init_db_real(tmp_path):
    before = _reason("alvo_especial")
    database.set_db_path_for_testing(":memory:")
    database.init_db()
    assert _reason("alvo_especial") == before + 1
    conn = database.get_conn()
    assert conn.execute("SELECT COUNT(*) FROM usuarios WHERE username='admin'").fetchone()[0] == 1


def test_alvo_fora_das_raizes_aprovadas_nao_e_semeado(tmp_path):
    # mkdir nao e auto-aprovado pelo boundary (apenas tempfile.mkdtemp/mkstemp).
    fora = Path(tempfile.gettempdir()) / f"modelo-nao-aprovado-{uuid.uuid4().hex}" / "x.db"
    fora.parent.mkdir(parents=True)
    try:
        database.set_db_path_for_testing(str(fora))
        assert _model_db.eligibility_reason() == "fora_das_raizes_aprovadas"
    finally:
        import shutil

        shutil.rmtree(fora.parent, ignore_errors=True)


# ---------------------------------------------------------------------------
# Fingerprint / marcador / opt-out
# ---------------------------------------------------------------------------


def test_fingerprint_depende_de_senha_e_chave():
    base = _model_db.fingerprint(PROJECT_ROOT, password="a", field_key_hash=b"1")
    assert base == _model_db.fingerprint(PROJECT_ROOT, password="a", field_key_hash=b"1")
    assert base != _model_db.fingerprint(PROJECT_ROOT, password="b", field_key_hash=b"1")
    assert base != _model_db.fingerprint(PROJECT_ROOT, password="a", field_key_hash=b"2")


def test_marcador_com_fingerprint_divergente_e_recusado(tmp_path):
    state = SimpleNamespace(
        built=True,
        model_path=tmp_path / "modelo.db",
        marker_path=tmp_path / "modelo.ok",
        fingerprint="fingerprint-atual",
        expected_migrations=3,
    )
    state.model_path.write_bytes(b"")
    state.marker_path.write_text(
        json.dumps({"fingerprint": "outro", "migrations": 3, "admin": 1}),
        encoding="utf-8",
    )
    assert _model_db._model_valid(state) is False

    state.marker_path.write_text(
        json.dumps({"fingerprint": "fingerprint-atual", "migrations": 3, "admin": 1}),
        encoding="utf-8",
    )
    assert _model_db._model_valid(state) is True

    state.marker_path.write_text(
        json.dumps({"fingerprint": "fingerprint-atual", "migrations": 2, "admin": 1}),
        encoding="utf-8",
    )
    assert _model_db._model_valid(state) is False


def test_opt_out_por_ambiente_desabilita_wrapper(tmp_path):
    env = os.environ.copy()
    env.pop("FOLHA_PONTO_MODEL_DB_REPORT", None)
    env["FOLHA_PONTO_SUITE_FAST_INIT_DB"] = "0"
    codigo = (
        "import tests.conftest as conftest\n"
        "from tests import _model_db\n"
        "assert conftest is not None\n"
        "print(_model_db.stats()['enabled'])\n"
    )
    resultado = subprocess.run(
        [sys.executable, "-c", codigo],
        cwd=str(PROJECT_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert resultado.returncode == 0, resultado.stderr
    assert resultado.stdout.strip().splitlines()[-1] == "False"


def test_relatorio_de_uso_e_escrito_quando_pedido(tmp_path, monkeypatch):
    # ``stats`` nunca lanca e o relatorio so e escrito quando pedido.
    assert _model_db.stats()["installed"] is True
    relatorio = tmp_path / "modelo.json"
    monkeypatch.setenv("FOLHA_PONTO_MODEL_DB_REPORT", str(relatorio))
    _model_db.finish_session()
    dados = json.loads(relatorio.read_text(encoding="utf-8"))
    assert dados["built"] is True
    assert dados["seeded"] >= 1
