"""Banco-modelo da suite: bootstrap fresco uma vez, copia por teste (Etapa 1).

A aplicacao nao e alterada. Somente o processo de teste envolve
``nucleo.database.init_db`` (e a referencia ``app.init_db``) para copiar um
banco-modelo ja migrado quando o alvo e um banco sintetico vazio e nao ha
monkeypatch que mude o bootstrap. Qualquer situacao fora do contrato cai no
``init_db`` original, preservando o comportamento anterior.

Regras preservadas:

- cada teste continua com banco proprio e ``set_db_path_for_testing``;
- nenhum hash e acelerado e nenhuma validacao e desligada;
- a copia passa pelo ``SQLiteTestBoundary`` (audit hook do processo);
- o modelo e construido pelo ``init_db`` real, portanto o caminho de bootstrap
  continua sendo exercitado (e medido pela cobertura) uma vez por processo;
- o modelo e construido com o ambiente deterministico do ``conftest`` e nunca
  reaproveita dados de execucoes anteriores (raiz temporaria por processo);
- a copia usa a API de backup do SQLite (nao troca o inode do arquivo), para
  nao invalidar conexoes que o proprio teste ja tenha aberto no alvo.
"""

from __future__ import annotations

import collections
import contextlib
import hashlib
import inspect
import json
import os
import sqlite3
import sys
import time
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

_SOURCE_FILES = (
    "nucleo/database.py",
    "nucleo/field_crypto.py",
    "nucleo/migrations.py",
    "nucleo/migrations_support.py",
    "nucleo/ponto_integrity.py",
    "nucleo/security_integrity.py",
)
_OPT_OUT_VALUES = {"0", "false", "no", "off"}
_REPORT_ENV = "FOLHA_PONTO_MODEL_DB_REPORT"
_OPT_OUT_ENV = "FOLHA_PONTO_SUITE_FAST_INIT_DB"


def _module_originals() -> dict[str, Any]:
    """Captura as funcoes/constantes originais antes de qualquer monkeypatch."""
    import nucleo.database as database
    import nucleo.field_crypto as field_crypto
    import nucleo.migrations as migrations
    import nucleo.ponto_integrity as ponto_integrity
    import nucleo.security_integrity as security_integrity

    return {
        "database.init_db": database.init_db,
        "database.get_conn": database.get_conn,
        "database.generate_password_hash": database.generate_password_hash,
        "database.is_demo_mode_enabled": database.is_demo_mode_enabled,
        "database._migrate": database._migrate,
        "database._ensure_default_permissions": database._ensure_default_permissions,
        "migrations.run_migrations": migrations.run_migrations,
        "migrations.utc_now_iso": migrations.utc_now_iso,
        "migrations.MIGRATIONS": migrations.MIGRATIONS,
        "migrations._retry_locked": migrations._retry_locked,
        "security_integrity.migrate_security_integrity": (
            security_integrity.migrate_security_integrity
        ),
        "security_integrity.sign_user": security_integrity.sign_user,
        "security_integrity.sign_permission": security_integrity.sign_permission,
        "field_crypto.migrate_sensitive_fields": field_crypto.migrate_sensitive_fields,
        "ponto_integrity.migrate_ponto_integrity": ponto_integrity.migrate_ponto_integrity,
    }


class _State:
    """Estado unico do processo de teste (um modelo por raiz temporaria)."""

    def __init__(self, root: Path, boundary: Any, project_root: Path) -> None:
        self.root = Path(root)
        self.boundary = boundary
        self.project_root = Path(project_root)
        self.enabled = True
        self.building = False
        self.built = False
        self.installed = False
        self.build_error = ""
        self.build_seconds = 0.0
        self.seeded = 0
        self.fallbacks = 0
        self.failures = 0
        self.fallback_reasons: collections.Counter[str] = collections.Counter()
        self.fingerprint = ""
        self.password = ""
        self.field_key_hash = b""
        self.expected_migrations = 0
        self.model_path = self.root / "model-db" / "model.db"
        self.marker_path = self.model_path.with_suffix(".ok")
        self.originals: dict[str, Any] = {}
        self.wrapper: Callable[[], Any] | None = None


_STATE: _State | None = None


def _env_flag(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def fingerprint(project_root: Path, *, password: str, field_key_hash: bytes) -> str:
    """Hash das fontes/ambiente que determinam o conteudo do banco-modelo."""
    digest = hashlib.sha256()
    for relative in _SOURCE_FILES:
        path = Path(project_root) / relative
        digest.update(relative.encode("utf-8"))
        digest.update(path.read_bytes())
    digest.update(sys.version.encode("utf-8"))
    digest.update(sqlite3.sqlite_version.encode("utf-8"))
    digest.update(_env_flag("FOLHA_PONTO_TESTING").encode("utf-8"))
    digest.update(password.encode("utf-8"))
    digest.update(field_key_hash)
    return digest.hexdigest()


def _field_key_hash() -> bytes:
    import nucleo.field_crypto as field_crypto

    return hashlib.sha256(field_crypto._load_key_material()).digest()


def _state() -> _State | None:
    return _STATE


def install(boundary: Any, root: Path, project_root: Path | None = None) -> None:
    """Instala o wrapper de ``init_db`` no processo de teste (idempotente)."""
    global _STATE
    if _STATE is not None:
        return
    import nucleo.database as database

    state = _State(
        root,
        boundary,
        project_root or Path(__file__).resolve().parents[1],
    )
    state.originals = _module_originals()
    state.expected_migrations = len(state.originals["migrations.MIGRATIONS"])
    state.password = _env_flag("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD")
    try:
        state.field_key_hash = _field_key_hash()
    except Exception:
        state.enabled = False
        state.build_error = traceback.format_exc(limit=3)
    if _env_flag(_OPT_OUT_ENV).lower() in _OPT_OUT_VALUES:
        state.enabled = False
    if database.is_demo_mode_enabled():
        # O modelo e sempre construido no modo operacional (sem demo); testes
        # em demo caem no init_db real.
        state.enabled = False
    state.fingerprint = fingerprint(
        state.project_root,
        password=state.password,
        field_key_hash=state.field_key_hash,
    )
    state.model_path = state.root / "model-db" / f"model-{state.fingerprint[:16]}.db"
    state.marker_path = state.model_path.with_suffix(".ok")
    _STATE = state

    wrapper = _make_wrapper(state)
    state.wrapper = wrapper
    database.init_db = wrapper
    app_module = sys.modules.get("app")
    if app_module is not None and app_module.init_db is state.originals["database.init_db"]:
        app_module.init_db = wrapper
    state.installed = True


def _same_target(current: Any, original: Any) -> bool:
    """Compara funcoes enxergando wrappers transparentes de instrumentacao.

    Plugins de medicao (ex.: ``perf_phase_plugin``) embrulham funcoes e expoem
    ``__wrapped__``; isso nao altera o bootstrap. Qualquer monkeypatch de teste
    (lambda/def sem ``__wrapped__``) continua sendo detectado e cai no
    ``init_db`` real.
    """
    try:
        return inspect.unwrap(current) is inspect.unwrap(original)
    except Exception:
        return current is original


def _make_wrapper(state: _State) -> Callable[[], Any]:
    original = state.originals["database.init_db"]

    def _fast_init_db() -> Any:
        if not state.enabled or state.building:
            return original()
        try:
            reason = _ineligibility(state)
        except Exception:
            state.failures += 1
            state.fallback_reasons["erro_na_verificacao"] += 1
            return original()
        if reason:
            state.fallbacks += 1
            state.fallback_reasons[reason] += 1
            return original()
        try:
            _seed(state, _target_path())
        except Exception:
            state.failures += 1
            state.fallback_reasons["falha_na_copia"] += 1
            return original()
        state.seeded += 1
        return original()

    return _fast_init_db


def _ineligibility(state: _State) -> str:
    """Retorna o motivo para nao usar o modelo; string vazia quando elegivel."""
    import nucleo.database as database
    import nucleo.field_crypto as field_crypto
    import nucleo.migrations as migrations
    import nucleo.ponto_integrity as ponto_integrity
    import nucleo.security_integrity as security_integrity

    checks = (
        ("database.get_conn", database.get_conn),
        ("database.generate_password_hash", database.generate_password_hash),
        ("database.is_demo_mode_enabled", database.is_demo_mode_enabled),
        ("database._migrate", database._migrate),
        ("database._ensure_default_permissions", database._ensure_default_permissions),
        ("migrations.run_migrations", migrations.run_migrations),
        ("migrations.utc_now_iso", migrations.utc_now_iso),
        ("migrations.MIGRATIONS", migrations.MIGRATIONS),
        ("migrations._retry_locked", migrations._retry_locked),
        (
            "security_integrity.migrate_security_integrity",
            security_integrity.migrate_security_integrity,
        ),
        ("security_integrity.sign_user", security_integrity.sign_user),
        ("security_integrity.sign_permission", security_integrity.sign_permission),
        ("field_crypto.migrate_sensitive_fields", field_crypto.migrate_sensitive_fields),
        ("ponto_integrity.migrate_ponto_integrity", ponto_integrity.migrate_ponto_integrity),
    )
    for name, current in checks:
        if not _same_target(current, state.originals[name]):
            return f"monkeypatch:{name}"
    if not _model_valid(state):
        return "modelo_indisponivel"
    if _env_flag("FOLHA_PONTO_TESTING") != "1":
        return "testing_desligado"
    if _env_flag("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD") != state.password:
        return "senha_admin_diferente"
    try:
        if _field_key_hash() != state.field_key_hash:
            return "chave_de_campos_diferente"
    except Exception:
        return "chave_de_campos_indisponivel"
    if database.is_demo_mode_enabled():
        return "modo_demo"
    target = _target_path()
    if not target or target == ":memory:" or target.startswith("file:"):
        return "alvo_especial"
    if not os.path.isabs(target):
        target = os.path.abspath(target)
    if os.path.abspath(target) == os.path.abspath(state.model_path):
        return "alvo_e_o_modelo"
    if not state.boundary.permits_database(target):
        return "fora_das_raizes_aprovadas"
    if _has_user_tables(target):
        return "alvo_ja_tem_tabelas"
    return ""


def _target_path() -> str:
    import nucleo.database as database

    return database.get_current_db_path()


def _has_user_tables(path: str) -> bool:
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return False
    try:
        conn = sqlite3.connect(
            Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=2.0
        )
    except sqlite3.Error:
        return True
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchone()
    except sqlite3.Error:
        return True
    finally:
        conn.close()
    return bool(row and row[0])


def _model_valid(state: _State) -> bool:
    if not state.built or not state.model_path.exists() or not state.marker_path.exists():
        return False
    try:
        meta = json.loads(state.marker_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return (
        meta.get("fingerprint") == state.fingerprint
        and int(meta.get("migrations", -1)) == state.expected_migrations
        and int(meta.get("admin", 0)) == 1
    )


def _seed(state: _State, target: str) -> None:
    """Copia o modelo para o alvo via API de backup (mesmo inode do arquivo)."""
    if not _model_valid(state):
        raise RuntimeError("banco-modelo indisponivel")
    destination = os.path.abspath(target)
    os.makedirs(os.path.dirname(destination), exist_ok=True)
    source = sqlite3.connect(str(state.model_path), timeout=20.0)
    target_conn = sqlite3.connect(destination, timeout=20.0)
    try:
        source.backup(target_conn)
    finally:
        target_conn.close()
        source.close()


def _inspect_model(state: _State) -> dict[str, Any]:
    conn = sqlite3.connect(str(state.model_path), timeout=20.0)
    try:
        tables = int(
            conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        )
        migrations = int(conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0])
        admin = int(conn.execute("SELECT COUNT(*) FROM usuarios WHERE username='admin'").fetchone()[0])
        permissions = int(conn.execute("SELECT COUNT(*) FROM usuario_permissoes").fetchone()[0])
        integrity = conn.execute(
            "SELECT integridade_hash FROM usuarios WHERE username='admin'"
        ).fetchone()
        integrity_hash = str(integrity[0] or "") if integrity else ""
    finally:
        conn.close()
    if tables < 20:
        raise RuntimeError(f"banco-modelo incompleto: {tables} tabelas")
    if migrations != state.expected_migrations:
        raise RuntimeError(
            f"banco-modelo com {migrations} migracoes; esperado {state.expected_migrations}"
        )
    if admin != 1 or not integrity_hash:
        raise RuntimeError("banco-modelo sem admin assinado")
    return {
        "fingerprint": state.fingerprint,
        "tables": tables,
        "migrations": migrations,
        "admin": admin,
        "permissions": permissions,
        "created_at": time.time(),
    }


def _build_model(state: _State) -> None:
    import nucleo.database as database

    model = state.model_path
    model.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        with contextlib.suppress(OSError):
            Path(str(model) + suffix).unlink()
    with contextlib.suppress(OSError):
        state.marker_path.unlink()
    current = database.get_current_db_path()
    state.building = True
    started = time.perf_counter()
    try:
        database.set_db_path_for_testing(str(model))
        # Caminho fresco real: paga o bootstrap uma vez por sessao.
        state.originals["database.init_db"]()
    finally:
        try:
            database.set_db_path_for_testing(current)
        finally:
            state.building = False
    state.build_seconds = time.perf_counter() - started
    meta = _inspect_model(state)
    state.marker_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    state.built = True


def start_session(*, collectonly: bool = False) -> None:
    """Constroi/reutiliza o modelo no inicio da sessao pytest."""
    state = _STATE
    if state is None or not state.enabled or collectonly:
        return
    try:
        if _model_valid(state):
            state.built = True
            return
        _build_model(state)
    except Exception:
        state.enabled = False
        state.built = False
        state.build_error = traceback.format_exc(limit=5)


def finish_session() -> None:
    """Grava o relatorio de uso quando ``FOLHA_PONTO_MODEL_DB_REPORT`` existe."""
    destination = _env_flag(_REPORT_ENV)
    if not destination:
        return
    with contextlib.suppress(OSError):
        Path(destination).write_text(json.dumps(stats(), indent=2), encoding="utf-8")


def eligibility_reason() -> str:
    """Motivo atual para nao usar o modelo; '' quando o proximo init_db copia."""
    state = _STATE
    if state is None:
        return "nao_instalado"
    if not state.enabled:
        return "desabilitado"
    return _ineligibility(state)


def stats() -> dict[str, Any]:
    state = _STATE
    if state is None:
        return {"installed": False, "enabled": False, "built": False}
    return {
        "installed": state.installed,
        "enabled": state.enabled,
        "built": state.built,
        "fingerprint": state.fingerprint,
        "model_path": str(state.model_path),
        "expected_migrations": state.expected_migrations,
        "build_seconds": state.build_seconds,
        "seeded": state.seeded,
        "fallbacks": state.fallbacks,
        "failures": state.failures,
        "fallback_reasons": dict(state.fallback_reasons),
        "build_error": state.build_error,
    }


def original_init_db() -> Any:
    """Executa o ``init_db`` original (caminho fresco) para testes de equivalencia."""
    state = _STATE
    if state is None:
        raise RuntimeError("banco-modelo nao instalado")
    return state.originals["database.init_db"]()


# --- Compatibilidade fase12: copia explicita do banco-modelo -----------------
# Alguns testes (fase12) chamam ``copy_model_to(dst)`` diretamente em vez de
# depender do wrapper de ``init_db``. Mantemos as duas APIs sobre o mesmo modelo.
def get_model_db() -> str:
    """Retorna o caminho do banco-modelo, construindo se necessario."""
    state = _state()
    if state is None:
        raise RuntimeError("banco-modelo nao instalado")
    start_session()
    if not _model_valid(state):
        _build_model(state)
    if not state.built or not state.model_path.exists():
        raise RuntimeError(f"banco-modelo indisponivel: {state.build_error}")
    return str(state.model_path)


def copy_model_to(dst_path: str) -> str:
    """Copia o banco-modelo (com WAL) para ``dst_path`` via backup SQLite."""
    src = get_model_db()
    dst = Path(dst_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    src_conn = sqlite3.connect(src)
    try:
        dst_conn = sqlite3.connect(dst_path)
        try:
            with dst_conn:
                src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
    finally:
        src_conn.close()
    return dst_path


def expected_migrations() -> int:
    """Numero de migracoes esperadas no modelo construido."""
    state = _state()
    return state.expected_migrations if state is not None else 0
