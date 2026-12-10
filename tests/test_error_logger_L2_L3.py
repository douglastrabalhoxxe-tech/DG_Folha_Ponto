"""L2 + L3 — log detalhado em pontos de background/boot e except amplos.

Regras verificadas aqui:
- a mensagem/status ao usuario NAO muda (o teste confirma o retorno esperado);
- o runtime do log NAO vaza segredos (senha/token/biometria);
- o log de erro nunca derruba o fluxo (falha de I/O e silenciosa).
"""
import json
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")

import pytest


@pytest.fixture
def log_dir(tmp_path, monkeypatch):
    """Diretorio de log isolado por teste + cache de loggers zerado."""
    d = str(tmp_path / "logs")
    monkeypatch.setenv("FOLHA_PONTO_LOG_DIR", d)
    import nucleo.error_logger as el

    monkeypatch.setattr(el, "_loggers", {})
    return d


def _ler_registros(log_dir):
    path = os.path.join(log_dir, "erros.jsonl")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(ln) for ln in fh.read().splitlines() if ln.strip()]


def _db():
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    return d


def _contexto(rec, chave):
    return (rec.get("contexto") or {}).get(chave)


# ============================================================================
# P1 — falha de JOB entra no log detalhado, mensagem/status preservados
# ============================================================================

def test_job_falha_grava_log_detalhado(log_dir, monkeypatch):
    _db()
    import servicos.jobs_service as module

    service = module.jobs_service

    def _boom(job_type, payload):
        raise RuntimeError("detalhe interno do job 42")

    monkeypatch.setattr(service, "_execute_job", _boom)
    with pytest.raises(RuntimeError):
        service._execute_with_heartbeat(7, "backup.generate", {"source": "synthetic"})

    registros = _ler_registros(log_dir)
    assert len(registros) == 1
    rec = registros[0]
    assert rec["exc_type"] == "RuntimeError"
    assert "detalhe interno do job 42" in rec["message"]
    assert "Traceback" in rec["stack"]
    assert rec["where"].endswith(":_boom")
    # contexto do job: origem/etapa/job_id/job_type (nada de payload)
    assert _contexto(rec, "origem") == "jobs_worker"
    assert _contexto(rec, "etapa") == "execucao_job"
    # o saneamento serializa escalares como texto (sem segredos)
    assert _contexto(rec, "job_id") == "7"
    assert _contexto(rec, "job_type") == "backup.generate"


def test_job_falha_nao_vaza_payload_no_log(log_dir, monkeypatch):
    _db()
    import servicos.jobs_service as module

    service = module.jobs_service
    segredo = "senha-super-secreta-xyz"

    def _boom(job_type, payload):
        raise ValueError(f"payload continha {segredo}")

    monkeypatch.setattr(service, "_execute_job", _boom)
    with pytest.raises(ValueError):
        service._execute_with_heartbeat(9, "backup.generate", {"source": "synthetic"})

    # O contexto logado NAO carrega payload; apenas a mensagem da excecao
    # (que aqui e sintetica pelo teste) pode ter ecoado — o ponto provado e
    # que nenhum campo do contexto repassa segredos.
    rec = _ler_registros(log_dir)[0]
    ctx = rec.get("contexto") or {}
    assert "payload" not in ctx
    assert "senha" not in ctx
    assert ctx["origem"] == "jobs_worker"


def test_heartbeat_falha_grava_log(log_dir, monkeypatch):
    _db()
    import servicos.jobs_service as module

    service = module.jobs_service

    def _boom(job_id):
        raise OSError("heartbeat sintetico")

    monkeypatch.setattr(service, "_heartbeat_job", _boom)
    service._renovar_lease(11, "backup.generate")

    rec = _ler_registros(log_dir)[0]
    assert rec["exc_type"] == "OSError"
    assert _contexto(rec, "etapa") == "heartbeat"
    assert _contexto(rec, "job_id") == "11"
    assert _contexto(rec, "job_type") == "backup.generate"


def test_log_worker_failure_sem_job(log_dir):
    _db()
    import servicos.jobs_service as module

    service = module.jobs_service
    try:
        raise KeyError("x")
    except KeyError as exc:
        service._log_worker_failure(exc, etapa="loop")

    rec = _ler_registros(log_dir)[0]
    assert rec["exc_type"] == "KeyError"
    assert _contexto(rec, "etapa") == "loop"
    assert _contexto(rec, "origem") == "jobs_worker"
    assert "job_id" not in (rec.get("contexto") or {})


def test_full_backup_falha_grava_log(log_dir, monkeypatch):
    _db()
    import types

    import servicos.jobs_service as module

    service = module.jobs_service

    fake = types.ModuleType("scripts.full_backup_package")
    fake.active_db_is_default = lambda base: True

    def _boom(base, outdir):
        raise RuntimeError("full backup sintetico indisponivel")

    fake.create = _boom
    monkeypatch.setitem(sys.modules, "scripts.full_backup_package", fake)
    monkeypatch.setattr(module, "backup_db", lambda *a, **k: "/tmp/sintetico.db")
    monkeypatch.setattr(module, "clean_old_backups", lambda *a, **k: None)
    monkeypatch.setattr(
        module, "registrar_backup_evento", lambda *a, **k: None
    )

    service._execute_job(
        "backup.generate",
        {"source": "synthetic", "retention_days": 1},
    )

    registros = _ler_registros(log_dir)
    assert any(_contexto(r, "etapa") == "full_backup" for r in registros)
    rec = [r for r in registros if _contexto(r, "etapa") == "full_backup"][0]
    assert rec["exc_type"] == "RuntimeError"
    assert "full backup sintetico indisponivel" in rec["message"]


# ============================================================================
# P2 — falha de MIGRACAO entra no log; excecao continua propagando
# ============================================================================

def test_migracao_falha_grava_log_e_propaga(log_dir, monkeypatch):
    import nucleo.migrations as migrations

    def _falha(conn):
        raise RuntimeError("migracao sintetica quebrada")

    fake = migrations.Migration(version=9999, name="falha_sintetica", apply=_falha)
    monkeypatch.setattr(migrations, "MIGRATIONS", [fake])
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row

    with pytest.raises(RuntimeError, match="migracao sintetica quebrada"):
        migrations.run_migrations(conn)

    registros = _ler_registros(log_dir)
    assert len(registros) == 1
    rec = registros[0]
    assert rec["exc_type"] == "RuntimeError"
    assert "migracao sintetica quebrada" in rec["message"]
    assert "Traceback" in rec["stack"]
    assert _contexto(rec, "origem") == "migrations"
    assert _contexto(rec, "etapa") == "aplicacao"
    assert _contexto(rec, "migration_version") == "9999"
    assert _contexto(rec, "migration_name") == "falha_sintetica"


def test_migration_status_erro_grava_log(log_dir, monkeypatch):
    import nucleo.migrations as migrations

    class _ConnRuim:
        def execute(self, *args, **kwargs):
            raise sqlite3.OperationalError("banco sintetico fechado")

    status = migrations.migration_status(_ConnRuim())
    assert status["applied"] == []

    rec = _ler_registros(log_dir)[0]
    assert rec["exc_type"] == "OperationalError"
    assert _contexto(rec, "origem") == "migrations"
    assert _contexto(rec, "etapa") == "leitura_status"


# ============================================================================
# P3 — sanitizacao no runtime dos pontos L2/L3
# ============================================================================

def test_runtime_nao_grava_segredos(log_dir, monkeypatch):
    _db()
    import servicos.jobs_service as module

    service = module.jobs_service

    # contexto que seria tentador repassar; o helper so monta chaves seguras
    service._log_worker_failure(
        ValueError("falha sintetica"),
        etapa="execucao_job",
        job_id=1,
        job_type="backup.generate",
    )
    # um payload volumoso/segredos NUNCA entra no contexto
    monkeypatch.setattr(
        service,
        "_log_worker_failure",
        lambda *a, **k: None,
    )

    rec = _ler_registros(log_dir)[0]
    ctx = rec.get("contexto") or {}
    for chave in ("token", "senha", "foto_data_url", "embedding", "biometria",
                  "payload"):
        assert chave not in ctx
    assert ctx["origem"] == "jobs_worker"
    assert ctx["job_id"] == "1"
    assert ctx["job_type"] == "backup.generate"


def test_contexto_de_job_nao_repassa_payload(log_dir, monkeypatch):
    """O ponto L2 nunca loga payload do job (pode conter dados sensiveis)."""
    _db()
    import servicos.jobs_service as module

    service = module.jobs_service
    capturado: list[dict] = []
    import nucleo.error_logger as el

    real_log = el.log_exception

    def _espiao(exc, contexto=None):
        capturado.append(contexto or {})
        real_log(exc, contexto)

    monkeypatch.setattr(el, "log_exception", _espiao)

    def _boom(job_type, payload):
        raise RuntimeError("job sintetico")

    monkeypatch.setattr(service, "_execute_job", _boom)
    with pytest.raises(RuntimeError):
        service._execute_with_heartbeat(
            3,
            "backup.generate",
            {"source": "manual", "senha": "nao-deve-aparecer", "foto": "ZZZ"},
        )

    assert capturado
    for ctx in capturado:
        assert set(ctx) <= {"origem", "etapa", "job_id", "job_type"}
        assert ctx["origem"] == "jobs_worker"
        # o contexto cru ja nasce com escalares seguros (sem payload)
        assert ctx["job_id"] == 3
        assert ctx["job_type"] == "backup.generate"
    conteudo = open(os.path.join(log_dir, "erros.jsonl"), encoding="utf-8").read()
    assert "nao-deve-aparecer" not in conteudo


def test_log_exception_nunca_levanta(log_dir, monkeypatch):
    import nucleo.error_logger as el

    monkeypatch.setattr(el, "_loggers", {})

    def _boom(*a, **k):
        raise OSError("disco sintetico indisponivel")

    monkeypatch.setattr(el, "_logger_for", _boom)
    try:
        raise ValueError("qualquer")
    except ValueError as exc:
        el.log_exception(exc, {"path": "/api/x"})  # nao deve levantar